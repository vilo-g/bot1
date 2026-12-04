#!/usr/bin/env python3
"""
bot.py : LANCEUR COMMUN. Une seule connexion au compte, et les modules choisis tournent ensemble.

Lancement : outils\\lancer_bot.bat   (ou : py src\\bot.py)
            outils\\lancer_bot.bat --modules tours            (seulement les tours)
            outils\\lancer_bot.bat --modules forteresses      (seulement les forteresses)
            outils\\lancer_bot.bat --modules tours;forteresses

Sans --modules, le lanceur demande quels modules activer (Entree = le dernier choix, garde dans config.json, rubrique
"lanceur"). Chaque module garde sa propre configuration (rubriques "tours", "forteresses"...).

Les modules ne sont PAS relies entre eux : chacun ne connait que l'objet commun `Partage` (tours.py) :
  - retour des commandants (un commandant pris par un module est absent pour les autres),
  - 4 s minimum entre deux attaques, tous modules confondus,
  - reservations (ex. le module forteresses garde des commandants communs avant qu'une forteresse soit attaquable),
  - messages de retour des armees (cat) donnes a tous les modules.
Les modules tournent chacun a leur tour (jamais deux demandes au jeu en meme temps) : le lanceur fait passer le module
dont l'heure est venue, puis attend le suivant.

PRIORITE : chaque module a un LANCEUR_PRIORITE (forteresses 0 = le plus prioritaire, tours 10). Si plusieurs modules sont
prets, le plus prioritaire passe d'abord. Un module qui a une methode urgence() (ex. forteresses : une forteresse attaquable et
un commandant libre) est appele tout de suite, et les modules moins prioritaires s'interrompent entre deux attaques pour lui
laisser la place (via le Partage, sans se connaitre).

AJOUTER UN MODULE : un fichier src/<nom>.py avec LANCEUR_NOM, LANCEUR_ETIQUETTE, LANCEUR_CLE (= NOM_MODULE de sa classe),
LANCEUR_PRIORITE (facultatif), lanceur_config(args, lire, sortie),
lanceur_ressources(cfg, sortie), async lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie, lire) -> objet avec
cycle() (renvoie les secondes a attendre), nb_attaques, cfg["commandants"] ; puis l'ajouter a la liste MODULES ci-dessous.

Options : --modules, --simulation, --max-attaques N (au total), --duree 3h, --reconfigurer, --oui, --avec-bonus, --pseudo,
--sans-ecran-allume (par defaut, l'ecran et le PC restent allumes pendant que le bot travaille),
--relancer-apres-coupure (case de l'interface) : apres une coupure de la connexion internet (wifi...), le bot attend qu'elle
revienne puis se reconnecte et relance les memes modules, dans la meme session (pieces et rubis comptes ensemble). Jamais apres
un arret demande (interface, Ctrl+C), ni quand le jeu ferme la connexion alors qu'internet marche (joueur qui se connecte).
Arret : Ctrl+C (deconnexion propre du compte).
"""
import argparse
import asyncio
import collections
import json
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tours        # noqa: E402
import eveil        # noqa: E402
import forteresses  # noqa: E402
import achats       # noqa: E402
import defense      # noqa: E402
import transferts   # noqa: E402
import recrutement  # noqa: E402
import materiaux    # noqa: E402
import montee       # noqa: E402
import evenements   # noqa: E402
import khan         # noqa: E402
from tours import ArretModule, demander, duree  # noqa: E402

MODULES = [tours, forteresses, achats, defense, transferts, recrutement, materiaux, montee, evenements, khan]  # ordre = numero affiche (1 tours, 2 forteresses, 3 achats, 4 defense, 5 transferts)
# montee = "Tours lev max" (monter une tour au niveau max) : module a part, seul ou avec les autres.
# Un module avec LANCEUR_PARENT (aucun pour l'instant) ne serait pas propose au choix : il demarrerait avec son parent.
RUBRIQUE = "lanceur"
VERIF_SESSION = 10                      # secondes max entre deux verifications que la connexion est vivante (30/11 : 30 -> 10 s,
                                        # pour voir vite une coupure de connexion)
PRIORITE_DEFAUT = 50                    # module sans LANCEUR_PRIORITE (plus petit = plus prioritaire)
URGENCE_SANS_EFFET = 30                 # un module appele en urgence qui n'attaque pas : urgence ignoree pendant 30 s
PAUSE_MAX_ARRET = 2                     # avec l'interface : arret demande vu en 2 s au plus
FICHIER_CONSOLE = os.path.join(tours.DOSSIER_CAPTURES, "journal_bot.txt")    # tout ce que le lanceur affiche (lu par l'interface)
FICHIER_ETAT = os.path.join(tours.DOSSIER_CAPTURES, "bot_etat.json")         # en marche ? modules, attaques (lu par l'interface)
FICHIER_ARRET = os.path.join(tours.DOSSIER_CAPTURES, "arret_demande")        # cree par l'interface : arret propre

# Relance apres une coupure de la connexion internet (30/11, case de l'interface)
HOTES_TEST = (("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443))   # internet marche si l'un d'eux repond (connexion TCP seule)
DELAI_TEST = 3                          # s : sans reponse d'aucun d'eux dans ce delai, pas d'internet
VEILLE_RESEAU = 5                       # s entre deux tests d'internet pendant que le bot travaille (coupures courtes)
FENETRE_COUPURE = 120                   # s : internet coupe dans les 2 min avant la fermeture du jeu = coupure de connexion
RESEAU_STABLE = 20                      # s de connexion revenue (sans nouvelle coupure) avant de relancer
RELANCES_MAX = 6                        # relances automatiques au plus en 1 h (wifi qui clignote : pas de boucle sans fin)
PAUSE_ATTENTE = 2                       # s entre deux tests d'internet pendant la coupure


# ============================================================================== choix des modules
def par_nom(modules=None):
    return {m.LANCEUR_NOM: m for m in (modules or MODULES)}


def a_choisir(modules=None):
    """Modules proposes au choix (sans les sous-modules, lances avec leur parent)."""
    return [m for m in (modules or MODULES) if not getattr(m, "LANCEUR_PARENT", None)]


def sous_modules(choix, modules=None):
    """Sous-modules a lancer avec les modules choisis : parent choisi et sous-module active dans ses reglages."""
    res = []
    for m in modules or MODULES:
        parent = getattr(m, "LANCEUR_PARENT", None)
        if parent and parent in choix and m.LANCEUR_NOM not in choix:
            try:
                if m.lanceur_actif():
                    res.append(m.LANCEUR_NOM)
            except Exception:
                pass
    return res


def analyseur_modules(modules=None):
    """'1;2' ou 'tours;forteresses' (melange possible) -> liste de noms, sans doublon, ordre conserve. ';' seulement."""
    modules = a_choisir(modules)
    noms = [m.LANCEUR_NOM for m in modules]

    def analyser(texte):
        parts = [p.strip().lower() for p in texte.strip().split(";")]
        if any(p == "" for p in parts):
            raise ValueError("Ecris des numeros separes par des ';', sans case vide (ex. 1 ou 2 ou 1;2).")
        res = []
        for p in parts:
            if p.isascii() and p.isdigit() and 1 <= int(p) <= len(noms):
                nom = noms[int(p) - 1]
            elif p in noms:
                nom = p
            else:
                raise ValueError("'%s' n'est pas un module : %s." % (p, ", ".join("%d = %s" % (i + 1, n) for i, n in enumerate(noms))))
            if nom not in res:
                res.append(nom)
        err = incompatibilites(res, modules)
        if err:
            raise ValueError(" ".join(err))
        return res
    return analyser


def incompatibilites(choix, modules=None):
    """Textes d'erreur pour les modules qui ne peuvent pas tourner ensemble (LANCEUR_INCOMPATIBLES d'un module)."""
    par_nom = {m.LANCEUR_NOM: m for m in a_choisir(modules)}
    err = []
    for n in choix:
        autres = [x for x in getattr(par_nom.get(n), "LANCEUR_INCOMPATIBLES", ()) if x in choix]
        if autres:
            err.append("le module %s ne tourne pas avec : %s (il garde le compte pour lui ; seuls defense, recrutement, materiaux, "
                       "achats et transferts peuvent tourner avec lui)." % (n, ", ".join(autres)))
    return err


def choisir_modules(args, lire=None, sortie=print, modules=None):
    """Modules a lancer : --modules, sinon question (Entree = dernier choix). Le choix est garde dans config.json."""
    modules = a_choisir(modules)
    analyser = analyseur_modules(modules)
    if getattr(args, "modules", None):
        try:
            choix = analyser(args.modules)
        except ValueError as e:
            raise ArretModule("--modules : %s" % e)
    else:
        lire = lire or input
        anc = (tours.lire_config().get(RUBRIQUE) or {}).get("modules") if isinstance(tours.lire_config(), dict) else None
        noms = [m.LANCEUR_NOM for m in modules]
        anc = [n for n in anc if n in noms] if isinstance(anc, list) and all(isinstance(n, str) for n in anc) else []
        sortie("")
        sortie("=" * 66)
        sortie(" MODULES A LANCER (une seule connexion, ils tournent ensemble)")
        sortie("=" * 66)
        for i, n in enumerate(noms):
            sortie("    %d = %s" % (i + 1, n))
        sortie("    Ecris les numeros separes par des ';'.   Exemples :  1   ou   2   ou   1;2")
        choix = demander(lire, sortie, "    Modules%s > " % (" (Entree = %s)" % ";".join(str(noms.index(n) + 1) for n in anc) if anc else ""),
                         analyser, anc or None)
    err = incompatibilites(choix, modules)
    if err:
        raise ArretModule("Modules : " + " ".join(err))
    tout = tours.lire_config()
    if not isinstance(tout, dict) or (tout.get(RUBRIQUE) or {}).get("modules") != choix:
        rub = dict(tout.get(RUBRIQUE) or {}) if isinstance(tout, dict) and isinstance(tout.get(RUBRIQUE), dict) else {}
        rub["modules"] = choix                       # les autres reglages du lanceur (interface) sont gardes
        tours.memoriser_config(rub, rubrique=RUBRIQUE)
    return choix


# ============================================================================== l'ordonnanceur
class Entree:
    def __init__(self, nom, etiquette, module, priorite=PRIORITE_DEFAUT, rang=0):
        self.nom, self.etiquette, self.module = nom, etiquette, module
        self.priorite, self.rang = priorite, rang       # plus petite priorite = passe en premier ; rang = ordre choisi
        self.prochain = 0.0
        self.arrete = None          # raison de l'arret de ce module
        self.arrete_t = None        # heure de cet arret (relance apres une coupure : un module arrete avant n'est pas relance)
        self.urgence_ignoree_jusqua = float("-inf")
        self.lents = 0              # reponses trop lentes de Chrome de suite (voir ordonnancer)

    def urgent(self, t):
        """Le module a une attaque a faire TOUT DE SUITE (ex. forteresse attaquable + commandant libre) ?"""
        f = getattr(self.module, "urgence", None)
        return f is not None and t >= self.urgence_ignoree_jusqua and bool(f())


def sortie_prefixee(etiquette, sortie=print):
    """Les lignes d'un module sont precedees de son nom : [TOURS] ..., [FORT] ... (lignes vides telles quelles)."""
    def ecrire(texte):
        sortie(("[%s] %s" % (etiquette, texte)) if str(texte).strip() else texte)
    return ecrire


def routeur_cat(entrees):
    """Un message de retour d'armee (cat) est donne a TOUS les modules : seul celui qui a envoye cette armee le reconnait."""
    def router(payload):
        for e in entrees:
            retour = getattr(e.module, "_retour", None)      # un module sans armee (achats) n'a rien a reconnaitre
            if retour is not None:
                retour(payload)
    return router


def texte_erreur(ex):
    """Erreur inattendue (bug) -> lignes lisibles pour la console et captures/journal_bot.txt (fichier et ligne du probleme)."""
    lignes = [l.rstrip() for l in traceback.format_exception(type(ex), ex, ex.__traceback__) for l in l.splitlines()]
    return [l for l in lignes if l.strip()][-12:]


LENTS_MAX = 5              # Chrome muet 5 passages de suite pour un module : ce module s'arrete
PAUSE_LENT = 10            # secondes avant de reprendre apres une reponse trop lente de Chrome
CHIEN_DE_GARDE = 120                    # secondes : un passage de module plus long est signale (et la connexion verifiee)


async def passage_surveille(e, vivante=None, sortie=print, arret=None, garde=None):
    """Fait passer le module ; si le passage dure plus de CHIEN_DE_GARDE s, le dit dans la console, verifie que la connexion
    est vivante (sinon : SESSION COUPEE) et laisse l'arret demande depuis l'interface interrompre le passage."""
    garde = garde or CHIEN_DE_GARDE
    tache = asyncio.ensure_future(e.module.cycle())
    debut = time.monotonic()
    try:
        while True:
            fait, _ = await asyncio.wait({tache}, timeout=garde)
            if fait:
                return tache.result()
            sortie("[%s] ATTENTION : ce passage dure depuis %d min sans finir (le bot attend le jeu ?) ; je verifie la connexion."
                   % (e.etiquette, round((time.monotonic() - debut) / 60)))
            if vivante is not None and not await vivante():
                raise ArretModule("SESSION COUPEE : la connexion au jeu ne repond plus (passage bloque). Tous les modules s'arretent.")
            if arret is not None and arret():
                return 0                     # l'arret demande est traite tout de suite par la boucle
    finally:
        if not tache.done():
            tache.cancel()
            try:
                await tache
            except (asyncio.CancelledError, Exception):
                pass


async def ordonnancer(entrees, horloge=time.time, dormir=asyncio.sleep, vivante=None, duree_max=None, max_attaques=None,
                      sortie=print, arret=None, battement=None):
    """Fait tourner les modules chacun a son tour jusqu'a Ctrl+C, la duree demandee, le nombre d'attaques demande,
    ou l'arret de tous les modules. Un module qui s'arrete (plus de soldat, refus du serveur...) n'arrete pas les autres.
    Renvoie la raison de la fin : "arret", "duree", "max_attaques" ou "plus_de_module" (connexion coupee : ArretModule
    "SESSION COUPEE ...")."""
    fin = horloge() + duree_max if duree_max else None
    if fin is not None:
        sortie("Duree demandee : %s (arret et deconnexion vers %s)."
               % (duree(duree_max), time.strftime("%H:%M", time.localtime(fin))))
    derniere_verif = float("-inf")
    while True:
        t = horloge()
        if battement is not None:
            battement(entrees)
        if arret is not None and arret():
            sortie("Arret demande depuis l'interface : arret et deconnexion du compte. Les armees deja parties reviennent seules.")
            return "arret"
        if vivante is not None and t - derniere_verif >= VERIF_SESSION:
            if not await vivante():
                raise ArretModule("SESSION COUPEE : le serveur a ferme la connexion (le joueur s'est probablement connecte). "
                                  "Tous les modules s'arretent.")
            derniere_verif = t
        if fin is not None and t >= fin:
            sortie("Duree demandee atteinte (%s) : arret et deconnexion du compte. Les armees deja parties reviennent seules."
                   % duree(duree_max))
            return "duree"
        total = sum(e.module.nb_attaques for e in entrees)
        if max_attaques and total >= max_attaques:
            sortie("Nombre d'attaques demande atteint (%d, tous modules confondus) : arret." % max_attaques)
            return "max_attaques"
        actives = [e for e in entrees if e.arrete is None]
        if not actives:
            sortie("Plus aucun module en marche : arret.")
            return "plus_de_module"
        # modules a faire passer maintenant : leur heure est venue, ou ils ont une urgence ; le plus prioritaire d'abord
        prets = [x for x in actives if x.prochain <= t or x.urgent(t)]
        # 16/11 : le module Khan est prioritaire et ne doit pas etre gene. Quand il a quelque chose a faire bientot (attaque du
        # Khan qui arrive, attaque du camp en route, declenchement, salve), seuls lui et le module defense passent ; les autres
        # (recrutement, materiaux, achats, transferts) travaillent dans les moments calmes.
        if prets and any(getattr(x.module, "occupe_bientot", None) and x.module.occupe_bientot() for x in actives):
            gardes = [x for x in prets if getattr(x.module, "occupe_bientot", None) or x.nom == "defense"]
            if not gardes:
                await dormir(min(2.0, max(0.2, min(x.prochain for x in actives) - t)))
                continue
            prets = gardes
        if not prets:
            prochain = min(x.prochain for x in actives)
            pause = min(prochain - t, VERIF_SESSION if arret is None else PAUSE_MAX_ARRET)
            if fin is not None:
                pause = min(pause, max(0.0, fin - t))
            await dormir(pause)
            continue
        e = min(prets, key=lambda x: (x.priorite, x.rang))
        en_urgence = e.prochain > t
        avant = e.module.nb_attaques
        if max_attaques:
            e.module.max_attaques = e.module.nb_attaques + (max_attaques - total)      # le module s'arrete pile au total demande
        try:
            attente = await passage_surveille(e, vivante, sortie, arret)
            e.lents = 0
        except asyncio.TimeoutError:
            # Chrome n'a pas repondu a temps (page du jeu occupee, PC charge) : ce n'est pas un bug du module. On verifie que
            # le jeu est toujours connecte, puis le module reprend ; il ne s'arrete que si ca se repete
            e.lents += 1
            if vivante is not None and not await vivante():
                raise ArretModule("SESSION COUPEE : Chrome ne repond plus ou le jeu est deconnecte. Tous les modules s'arretent.")
            if e.lents >= LENTS_MAX:
                texte = ("Chrome n'a pas repondu a temps %d fois de suite (page du jeu bloquee ?). Recharge la page du jeu "
                         "ou relance le bot." % e.lents)
                e.arrete, e.arrete_t = texte, horloge()
                sortie("")
                sortie("[%s] ARRET DE CE MODULE : %s" % (e.etiquette, texte))
                continue
            sortie("[%s] Chrome a mis plus de 20 s a repondre (page du jeu occupee ?) ; la connexion est bonne, le module "
                   "reprend dans %d s." % (e.etiquette, PAUSE_LENT))
            e.prochain = horloge() + PAUSE_LENT
            continue
        except tours.T.ErreurCDP:
            raise
        except Exception as ex:                       # bug dans un module : on le note en entier, ce module s'arrete, les autres continuent
            if tours.T.connexion_fermee(ex):
                # 04/12 : connexion fermee (Chrome, PC en veille...) : pas un bug du module, tout le bot se reconnecte et
                # TOUS les modules sont relances (avant : seuls ceux qui n'avaient rien demande a ce moment-la)
                raise tours.T.ConnexionChromePerdue("connexion a Chrome fermee (%s: %s)" % (type(ex).__name__, ex)) from ex
            if isinstance(ex, ArretModule):
                if ex.args and str(ex.args[0]).startswith("SESSION COUPEE"):
                    raise
                texte = str(ex)
            else:
                texte = "ERREUR INATTENDUE (%s: %s) - envoie ces lignes pour correction :" % (type(ex).__name__, ex)
            e.arrete, e.arrete_t = texte, horloge()
            sortie("")
            sortie("[%s] ARRET DE CE MODULE : %s" % (e.etiquette, texte))
            if not isinstance(ex, ArretModule):
                for ligne in texte_erreur(ex):
                    sortie("[%s]   %s" % (e.etiquette, ligne))
            restants = [x.etiquette for x in entrees if x.arrete is None]
            if restants:
                sortie("Les autres modules continuent : %s." % ", ".join(restants))
            continue
        e.prochain = horloge() + max(0.0, attente or 0.0)
        if en_urgence and e.module.nb_attaques == avant:
            e.urgence_ignoree_jusqua = horloge() + URGENCE_SANS_EFFET      # securite : pas de boucle sans fin sur une fausse urgence


# ============================================================================== lancement
def lire_args(argv=None):
    p = argparse.ArgumentParser(description="Lanceur commun : une connexion, plusieurs modules (voir l'en-tete du fichier).")
    p.add_argument("--modules", help="modules a lancer, separes par des ';' : tours, forteresses (ou 1;2)")
    p.add_argument("--reconfigurer", action="store_true", help="refaire les questions de configuration des modules choisis")
    p.add_argument("--simulation", action="store_true", help="tout faire sauf envoyer les attaques")
    p.add_argument("--max-attaques", type=int, default=None, help="s'arreter apres N attaques au total (test)")
    p.add_argument("--duree", type=tours.argument_duree, default=None, help="s'arreter apres cette duree : 90m, 3h, 2h30 (sinon : jusqu'a Ctrl+C)")
    p.add_argument("--oui", action="store_true", help="(sans effet : plus aucune confirmation par defaut)")
    p.add_argument("--confirmer", action="store_true", help="demander OUI avant la premiere attaque de chaque module (verification)")
    p.add_argument("--avec-bonus", action="store_true", help="applique le bonus de flanc/front du commandant (non verifie)")
    p.add_argument("--pseudo")
    p.add_argument("--sans-ecran-allume", action="store_true", help="laisser Windows mettre l'ecran en veille / verrouiller la session")
    p.add_argument("--relancer-apres-coupure", action="store_true",
                   help="apres une coupure de la connexion internet, attendre qu'elle revienne puis relancer (meme session)")
    p.add_argument("--config-ok", action="store_true", help="(interface) reprendre les configurations enregistrees sans les redemander")
    return p.parse_args(argv)


async def preparer(args, lire_sync=None, sortie=print, modules=None):
    """AVANT la connexion : modules choisis, configuration et fichiers de chacun -> [(module python, cfg, ressources)]."""
    choix = choisir_modules(args, lire_sync, sortie, modules)
    choix = choix + sous_modules(choix, modules)
    table = par_nom(modules)
    prets = []
    for nom in choix:
        m = table[nom]
        sortie("")
        sortie("#" * 66)
        sortie(" MODULE %s" % nom.upper())
        sortie("#" * 66)
        try:
            cfg = m.lanceur_config(args, lire_sync, sortie)
            prets.append((m, cfg, m.lanceur_ressources(cfg, sortie)))
        except ArretModule as ex:
            if len(choix) == 1:
                raise
            sortie("[%s] MODULE NON DEMARRE : %s" % (m.LANCEUR_ETIQUETTE, ex))   # les autres modules demarrent quand meme
    if not prets:
        raise ArretModule("Aucun module pret : arret.")
    return prets


async def demarrer(jeu, prets, args, sortie=print, lire=None):
    """APRES la connexion : demarre chaque module (dans l'ordre choisi) -> liste d'Entree pour l'ordonnanceur."""
    partage = tours.Partage()
    try:
        partage.compte = str(tours.lire_config().get("pseudo") or "")
    except Exception:
        pass
    for m, cfg, _ in prets:
        partage.commandants[m.LANCEUR_CLE] = list(cfg["commandants"])
        partage.priorites[m.LANCEUR_CLE] = getattr(m, "LANCEUR_PRIORITE", PRIORITE_DEFAUT)
    entrees = []
    for rang, (m, cfg, res) in enumerate(prets):
        sortie("")
        sortie("----- demarrage du module %s -----" % m.LANCEUR_NOM)
        try:
            module = await m.lanceur_demarrer(jeu, cfg, res, args, partage, sortie_prefixee(m.LANCEUR_ETIQUETTE, sortie), lire)
        except ArretModule as ex:                                # ex. preselection pas debloquee : les autres modules demarrent
            sortie("[%s] MODULE NON DEMARRE : %s" % (m.LANCEUR_ETIQUETTE, ex))
            partage.commandants.pop(m.LANCEUR_CLE, None)
            continue
        entrees.append(Entree(m.LANCEUR_NOM, m.LANCEUR_ETIQUETTE, module, partage.priorites[m.LANCEUR_CLE], rang))
        if getattr(module, "urgence", None) is not None:
            partage.urgences[m.LANCEUR_CLE] = module.urgence      # les modules moins prioritaires lui laissent la place
    if not entrees:
        raise ArretModule("Aucun module n'a pu demarrer (voir les messages ci-dessus) : arret.")
    partage.routeur = routeur_cat(entrees)
    await verifier_armees(entrees, sortie)
    communs = {}
    for e in entrees:
        for p in e.module.cfg["commandants"]:
            communs.setdefault(p, []).append(e.nom)
    partages = {p: n for p, n in communs.items() if len(n) > 1}
    sortie("")
    sortie("MODULES EN MARCHE : %s (Ctrl+C = arret + deconnexion du compte).%s"
           % (", ".join(e.nom for e in entrees), "  MODE SIMULATION : rien n'est envoye." if args.simulation else ""))
    if len(entrees) > 1:
        sortie("  - ordre de priorite : %s (un module prioritaire qui a une attaque a faire passe avant les autres)"
               % " > ".join(e.nom for e in sorted(entrees, key=lambda x: (x.priorite, x.rang))))
    for p in sorted(partages):
        sortie("  - commandant %d utilise par : %s (un seul a la fois, jamais deux attaques avec lui)" % (p, " et ".join(partages[p])))
    return entrees


async def verifier_armees(entrees, sortie=print):
    """Au lancement (18/11) : les armees que le lancement precedent avait notees en route le sont-elles encore ? Une attaque
    annulee dans le jeu pendant que le bot etait arrete laissait son commandant bloque (et sa cible de cote) jusqu'a l'heure
    prevue. Une seule lecture des mouvements du jeu, donnee a chaque module qui avait des armees en route."""
    mods = [e for e in entrees if hasattr(e.module, "verifier_en_route") and e.module.a_verifier()]
    if not mods:
        return
    try:
        armees = await mods[0].module.lire_armees_en_cours()
    except Exception as ex:                                       # (lecture seulement : jamais bloquant)
        armees, raison = None, "%s: %s" % (type(ex).__name__, ex)
    else:
        raison = "pas de reponse du jeu"
    if armees is None:
        sortie("  - armees en route du lancement precedent : liste des mouvements du jeu illisible (%s), gardees telles quelles."
               % raison)
        return
    for e in mods:
        e.module.verifier_en_route(armees)


def ecrire_console(texte, fichier=None):
    """Affiche ET garde la ligne dans captures/journal_bot.txt (avec l'heure) : l'interface la montre en direct."""
    print(texte)
    try:
        chemin = fichier or FICHIER_CONSOLE
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "a", encoding="utf-8") as f:
            for ligne in str(texte).split("\n"):
                f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), ligne))
    except OSError:
        pass


def ecrire_etat(etat, fichier=None):
    try:
        chemin = fichier or FICHIER_ETAT
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        tmp = chemin + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(etat, f, ensure_ascii=False)
        os.replace(tmp, chemin)
    except OSError:
        pass


def battement_etat(modules, debut, horloge=time.time, fichier=None, tous_les=3, compteur=None):
    """Fonction appelee a chaque tour de l'ordonnanceur : met a jour captures/bot_etat.json (au plus toutes les 3 s)
    et l'historique des sessions (pieces et rubis gagnes)."""
    dernier = [float("-inf")]

    def battre(entrees):
        t = horloge()
        if compteur is not None:
            compteur.sauver()
        if t - dernier[0] < tous_les:
            return
        dernier[0] = t
        pieces = next((getattr(e.module.partage, "pieces", None) for e in entrees if getattr(e.module, "partage", None)), None)
        ecrire_etat({"etat": "en_marche", "pid": os.getpid(), "modules": modules, "debut": debut, "maj": t, "pieces": pieces,
                     "achats": {e.nom: e.module.nb_achats for e in entrees if hasattr(e.module, "nb_achats")},
                     "montee": {e.nom: e.module.progres() for e in entrees if hasattr(e.module, "progres") and e.nom not in ("evenements", "khan")},
                     "evenements": {e.nom: e.module.progres() for e in entrees if hasattr(e.module, "progres") and e.nom in ("evenements", "khan")},
                     "attaques": {e.nom: e.module.nb_attaques for e in entrees if not hasattr(e.module, "nb_achats")
                                  and not hasattr(e.module, "progres")
                                  and not hasattr(e.module, "nb_abris") and not hasattr(e.module, "nb_transferts")
                                  and not hasattr(e.module, "nb_recrutements") and not hasattr(e.module, "nb_fabrications")},
                     "attaques_royaumes": {e.nom: e.module.attaques_par_royaume() for e in entrees
                                           if hasattr(e.module, "attaques_par_royaume") and not hasattr(e.module, "progres")},
                     "fabrications": {e.nom: e.module.nb_fabrications for e in entrees if hasattr(e.module, "nb_fabrications")},
                     "recrutements": {e.nom: e.module.nb_recrutements for e in entrees if hasattr(e.module, "nb_recrutements")},
                     "transferts": {e.nom: e.module.nb_transferts for e in entrees if hasattr(e.module, "nb_transferts")},
                     "defense": {e.nom: [e.module.nb_detectees, e.module.nb_abris] for e in entrees if hasattr(e.module, "nb_abris")},
                     "arretes": {e.nom: e.arrete for e in entrees if e.arrete}}, fichier)
    return battre


# ============================================================================== coupure de la connexion internet (30/11)
async def _essai_tcp(hote, port, delai):
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(hote, port), delai)
    except (OSError, asyncio.TimeoutError):
        return False
    try:
        w.close()
    except Exception:
        pass
    return True


async def internet_ok(delai=DELAI_TEST, hotes=HOTES_TEST):
    """True si l'un des serveurs de test repond (simple connexion TCP, rien n'est envoye) : internet marche."""
    res = await asyncio.gather(*[_essai_tcp(h, port, delai) for h, port in hotes], return_exceptions=True)
    return any(r is True for r in res)


class VeilleurReseau:
    """Teste internet toutes les VEILLE_RESEAU s pendant que le bot travaille et garde l'heure des tests rates : une coupure
    courte (wifi coupe quelques secondes) est encore connue quand le bot voit, un peu plus tard, la connexion du jeu fermee."""

    def __init__(self, test=None, horloge=time.time, dormir=asyncio.sleep, tous_les=None):
        self.test, self.horloge, self.dormir = test or internet_ok, horloge, dormir
        self.tous_les = VEILLE_RESEAU if tous_les is None else tous_les
        self.pannes = collections.deque(maxlen=500)
        self.tache = None

    async def _boucle(self):
        while True:
            try:
                if not await self.test():
                    self.pannes.append(self.horloge())
            except Exception:
                pass
            await self.dormir(self.tous_les)

    def demarrer(self):
        self.tache = asyncio.ensure_future(self._boucle())
        return self

    def arreter(self):
        if self.tache is not None:
            self.tache.cancel()
            self.tache = None

    def panne_entre(self, a, b):
        """Heure du dernier test rate entre a et b, ou None."""
        return next((t for t in reversed(self.pannes) if a <= t <= b), None)


async def lire_fermeture(jeu):
    """Ce que la page a note sur la fermeture du socket du jeu (outils/test_envoi.py) : {"f": {"t", "code", "propre", "enLigne"}
    ou None, "h": heure de la derniere perte du reseau vue par Chrome (ms) ou None, "l": Chrome en ligne maintenant}."""
    try:
        r = await asyncio.wait_for(jeu._eval(
            "JSON.stringify({f: globalThis.__ggeFerme || null, h: globalThis.__ggeHorsLigne || null, l: navigator.onLine})"), 5)
        d = json.loads(r.get("result", {}).get("value") or "{}")
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _heure(t):
    return time.strftime("%H:%M:%S", time.localtime(t))


async def diagnostiquer_coupure(jeu, veilleur=None, test=None, horloge=time.time, lire=None):
    """Connexion du jeu fermee : coupure de la connexion internet, ou fermeture par le jeu alors qu'internet marche (joueur qui
    se connecte au compte, serveur) ? -> {"reseau": bool, "raisons": [textes], "code": code de fermeture ou None, "t": heure}.
    Coupure de connexion si : pas d'internet maintenant, ou Chrome hors ligne a la fermeture, ou Chrome / le test d'internet ont vu
    le reseau coupe dans les FENETRE_COUPURE s avant la fermeture (le wifi peut etre deja revenu quand le bot s'en rend compte)."""
    test, lire = test or internet_ok, lire or lire_fermeture
    t = horloge()
    info = await lire(jeu)
    f = info.get("f") if isinstance(info.get("f"), dict) else {}
    t_ferme = f["t"] / 1000.0 if isinstance(f.get("t"), (int, float)) and abs(f["t"] / 1000.0 - t) < 3600 else t
    raisons = []
    if not await test():
        raisons.append("pas d'internet en ce moment")
    if f.get("enLigne") is False or info.get("l") is False:
        raisons.append("Chrome hors ligne")
    h = info.get("h")
    if isinstance(h, (int, float)) and t_ferme - FENETRE_COUPURE <= h / 1000.0 <= t + 5:
        raisons.append("Chrome a perdu le reseau a %s" % _heure(h / 1000.0))
    p = veilleur.panne_entre(t_ferme - FENETRE_COUPURE, t + 5) if veilleur is not None else None
    if p is not None:
        raisons.append("internet coupe a %s" % _heure(p))
    return {"reseau": bool(raisons), "raisons": raisons, "code": f.get("code"), "t": t_ferme}


async def attendre_reseau(sortie=print, arret=None, test=None, horloge=time.time, dormir=asyncio.sleep, battement=None,
                          fin=None, stable=None):
    """Apres une coupure : attend que la connexion internet revienne et tienne `stable` s. -> True (relancer) ; False si l'arret
    est demande (interface) ou si la duree demandee est atteinte pendant la coupure."""
    test = test or internet_ok
    stable = RESEAU_STABLE if stable is None else stable
    debut = dernier_msg = horloge()
    revenue = None
    while True:
        if arret is not None and arret():
            sortie("Arret demande depuis l'interface pendant la coupure : pas de relance.")
            return False
        if fin is not None and horloge() >= fin:
            sortie("Duree demandee atteinte pendant la coupure : pas de relance.")
            return False
        ok = await test()
        t = horloge()
        if ok:
            if revenue is None:
                revenue = t
                sortie("   connexion internet revenue (%s) : relance dans %d s si elle tient." % (_heure(t), stable))
            elif t - revenue >= stable:
                return True
        elif revenue is not None:
            revenue = None
            sortie("   connexion de nouveau coupee (%s) : j'attends encore." % _heure(t))
        if t - dernier_msg >= 300:
            dernier_msg = t
            sortie("   toujours pas de connexion internet (coupure depuis %s)." % duree(t - debut))
        if battement is not None:
            battement()
        await dormir(PAUSE_ATTENTE)


COMPTEURS = ("nb_attaques", "nb_achats", "nb_fabrications", "nb_recrutements", "nb_transferts", "nb_detectees", "nb_abris",
             "victoires_gagnees", "tablettes_gagnees", "medailles_gagnees", "declenchements", "arrivees", "utilises", "par_royaume",
             "gagnees", "perdues", "sans_combat", "quarts")


def reprendre_compteurs(anciennes, entrees):
    """Relance apres une coupure : les compteurs de chaque module (attaques, achats, victoires, tablettes, passe-temps...)
    continuent ceux d'avant la coupure, comme si le bot ne s'etait pas arrete (limites d'attaques comprises)."""
    avant = {e.nom: e.module for e in anciennes}
    for e in entrees:
        m0 = avant.get(e.nom)
        if m0 is None:
            continue
        for nom in COMPTEURS:
            if not (hasattr(m0, nom) and hasattr(e.module, nom)):
                continue
            a, b = getattr(m0, nom), getattr(e.module, nom)
            if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool):
                setattr(e.module, nom, a + b)
            elif isinstance(a, dict) and isinstance(b, dict):
                for k, v in a.items():
                    w = b.get(k)
                    if isinstance(v, int) and (w is None or isinstance(w, int)):
                        b[k] = v + (w or 0)
                    elif isinstance(v, list) and len(v) == 2 and isinstance(v[1], set):      # par_royaume : [attaques, cibles]
                        w = w if isinstance(w, list) and len(w) == 2 else [0, set()]
                        b[k] = [v[0] + w[0], v[1] | w[1]]


def est_coupure(texte):
    return str(texte).startswith("SESSION COUPEE")


async def principal(args):
    from session import SessionBot
    import connexion_bot

    async def lire_async(invite):
        return await asyncio.to_thread(input, invite)

    sortie = ecrire_console
    relancer = bool(getattr(args, "relancer_apres_coupure", False))

    def arret():
        return os.path.exists(FICHIER_ARRET)
    try:
        os.remove(FICHIER_ARRET)                     # une ancienne demande d'arret ne compte pas
    except OSError:
        pass
    debut = time.time()
    fin_voulue = debut + args.duree if args.duree else None
    eveille = None
    compteur = None
    coupures = []                                    # heures des coupures suivies d'une relance
    anciennes = []                                   # modules de la connexion precedente (leurs compteurs continuent)
    modules = []
    try:
        prets = await preparer(args, sortie=sortie)
        modules = [m.LANCEUR_NOM for m, _, _ in prets]
        ecrire_etat({"etat": "connexion", "pid": os.getpid(), "modules": modules, "debut": debut, "maj": time.time()})
        eveil.console_sans_selection()                         # un clic dans la fenetre du bot ne le met plus en pause
        if getattr(args, "sans_ecran_allume", False):
            sortie("Ecran : reglages normaux de Windows (veille et verrouillage possibles : le jeu peut se deconnecter).")
        else:
            eveille = eveil.GarderEveille(sortie).__enter__()  # ecran et PC allumes (sinon le verrouillage coupe le jeu)
        if relancer:
            sortie("Relance automatique apres une coupure de connexion : activee (case de l'interface).")
        compteur_premier = [True]                    # verification du test d'internet a la 1re connexion seulement

        async def une_connexion(a_lancer):
            """Une connexion au compte et les modules jusqu'a la fin -> None (fin : on s'arrete) ou le diagnostic d'une coupure
            de la connexion internet a relancer."""
            nonlocal compteur, anciennes, relancer
            veilleur = None
            entrees = []
            async with SessionBot(sortie=sortie,
                                  demander_identifiants=lambda: connexion_bot.demander_identifiants_ecran(args.pseudo)) as jeu:
                async def vivante():
                    return await connexion_bot._vivante(jeu)
                if not args.simulation:
                    import sessions
                    if compteur is None:                      # une seule session, meme apres une relance
                        compteur = sessions.Compteur(debut, str(tours.lire_config().get("pseudo") or ""))
                    if isinstance(getattr(jeu, "ecouteurs", None), list):
                        jeu.ecouteurs.append(compteur.ecouter)     # pieces et rubis du compte a chaque changement (gcu)
                    try:
                        await jeu.envoyer("gcu", {})              # valeurs du compte (apres une coupure : gains pendant la coupure)
                    except Exception:
                        pass
                if relancer and not coupures and compteur_premier[0]:
                    compteur_premier[0] = False
                    if not await internet_ok():               # le jeu marche mais les serveurs de test ne repondent pas
                        relancer = False
                        sortie("ATTENTION : le test de la connexion internet ne marche pas sur ce PC (serveurs de test injoignables) : "
                               "relance automatique apres une coupure desactivee pour ce lancement.")
                if relancer:
                    veilleur = VeilleurReseau().demarrer()
                coupee = None
                chrome_perdu = False
                try:
                    entrees = await demarrer(jeu, a_lancer, args, sortie, lire_async)
                    if anciennes:
                        reprendre_compteurs(anciennes, entrees)
                    battre = battement_etat(modules, debut, compteur=compteur)
                    if entrees:
                        entrees[0].module.partage.signe_de_vie = lambda: battre(entrees)   # aussi pendant un long passage
                    reste = None
                    if fin_voulue is not None:
                        reste = fin_voulue - time.time()
                        if reste <= 0:
                            sortie("Duree demandee atteinte : arret et deconnexion du compte.")
                            return None
                    raison = await ordonnancer(entrees, vivante=vivante, duree_max=reste, max_attaques=args.max_attaques,
                                               sortie=sortie, arret=arret, battement=battre)
                    if raison != "plus_de_module" or arret() or await vivante():
                        return None
                    coupee = "SESSION COUPEE : plus aucun module en marche et la connexion au jeu est fermee."
                except ArretModule as e:
                    if not est_coupure(e) or arret():
                        sortie("\n" + str(e))
                        return None
                    coupee = str(e)
                except tours.T.ErreurCDP as e:
                    if not relancer or arret():
                        raise
                    coupee = "ERREUR : %s" % e
                    chrome_perdu = isinstance(e, tours.T.ConnexionChromePerdue)
                finally:
                    if veilleur is not None:
                        veilleur.arreter()
                    anciennes = entrees or anciennes
                diag = await diagnostiquer_coupure(jeu, veilleur)
                if chrome_perdu and not diag["reseau"]:
                    # 04/12 : connexion du bot a Chrome fermee d'un coup alors qu'internet marche (PC sorti de veille, Chrome
                    # ferme ou plante) : on relance aussi, Chrome est rouvert et le compte reconnecte
                    diag["reseau"] = True
                    diag["chrome"] = True
                    diag["raisons"] = ["connexion du bot a Chrome perdue : PC en veille, Chrome ferme ou plante ?"]
                if not diag["reseau"]:
                    sortie("\n" + coupee + ("" if coupee.startswith("ERREUR") else
                                            " (internet marche : pas une coupure de connexion, pas de relance)" if relancer else ""))
                    return None
                quoi = "%s a %s (%s%s)" % (
                    "CONNEXION A CHROME PERDUE" if diag.get("chrome") else "COUPURE DE LA CONNEXION INTERNET",
                    _heure(diag["t"]), ", ".join(diag["raisons"]), ", code %s" % diag["code"] if diag["code"] is not None else "")
                if not relancer:
                    sortie("\nSESSION COUPEE : %s. Relance automatique desactivee (case sur le tableau de bord de l'interface) : le bot "
                           "s'arrete." % quoi)
                    return None
                sortie("\n%s : les modules s'arretent ; le bot se relance tout seul des que la connexion revient (meme session, "
                       "pieces et rubis comptes ensemble)." % quoi)
                return diag

        a_lancer = prets
        while True:
            try:
                coupure = await une_connexion(a_lancer)
            except tours.T.ErreurCDP as e:
                if not (relancer and coupures) or arret():
                    raise
                if isinstance(e, tours.T.ConnexionChromePerdue):          # 04/12 : Chrome perdu pendant la reconnexion
                    sortie("La reconnexion n'a pas abouti (%s) : nouvel essai." % e)
                elif await internet_ok():
                    raise
                else:
                    sortie("La reconnexion n'a pas abouti (%s) : internet est de nouveau coupe, j'attends qu'il revienne." % e)
                coupure = {"t": time.time()}
            if coupure is None:
                break
            t = time.time()
            if len([x for x in coupures if t - x < 3600]) >= RELANCES_MAX:
                sortie("%d coupures de connexion en moins d'une heure : la connexion est trop instable, le bot s'arrete "
                       "(relance-le quand elle sera revenue)." % RELANCES_MAX)
                break
            t_coupure = coupure["t"]

            def battre_coupure():
                if compteur is not None:
                    compteur.sauver()
                ecrire_etat({"etat": "coupure", "pid": os.getpid(), "modules": modules, "debut": debut, "maj": time.time(),
                             "coupure": t_coupure})
            battre_coupure()
            if not await attendre_reseau(sortie, arret, battement=battre_coupure, fin=fin_voulue):
                break
            coupures.append(time.time())
            # modules a relancer : ceux qui tournaient ; pas ceux arretes bien avant la coupure (niveau vise, plus de soldats...)
            garder = {e.nom for e in anciennes if e.arrete is None or (e.arrete_t or 0) >= t_coupure - FENETRE_COUPURE}
            for e in anciennes:
                if e.nom not in garder:
                    sortie("   module %s arrete avant la coupure (%s) : pas relance." % (e.nom, e.arrete))
            if anciennes:
                a_lancer = [x for x in prets if x[0].LANCEUR_NOM in garder]
            if not a_lancer:
                sortie("Aucun module a relancer : arret.")
                break
            sortie("")
            sortie("RELANCE APRES LA COUPURE DE CONNEXION (coupure de %s, relance %d) : reconnexion au compte..."
                   % (duree(time.time() - t_coupure), len(coupures)))
            ecrire_etat({"etat": "connexion", "pid": os.getpid(), "modules": modules, "debut": debut, "maj": time.time()})
    except ArretModule as e:
        sortie("\n" + str(e))
    except tours.T.ErreurCDP as e:
        sortie("ERREUR : %s" % e)
    except (KeyboardInterrupt, asyncio.CancelledError):
        sortie("\nArret demande.")
    except Exception as e:                                       # bug : jamais d'arret sans explication
        sortie("ERREUR INATTENDUE (%s: %s) : le bot s'arrete. Envoie ces lignes pour correction :" % (type(e).__name__, e))
        for ligne in texte_erreur(e):
            sortie("   " + ligne)
    finally:
        if compteur is not None:
            compteur.sauver(fin=True)
            s = compteur.session
            sortie("SESSION : %s, +%s pieces, +%s rubis%s." % (
                tours.duree(s["fin"] - s["debut"]), f"{s['pieces']:,}".replace(",", " "), s["rubis"],
                " (%d coupure(s) de connexion, relance automatique)" % len(coupures) if coupures else ""))
        if eveille is not None:
            eveille.__exit__(None, None, None)
        ecrire_etat({"etat": "arrete", "pid": os.getpid(), "maj": time.time()})
        try:
            os.remove(FICHIER_ARRET)
        except OSError:
            pass


if __name__ == "__main__":
    try:
        asyncio.run(principal(lire_args()))
    except KeyboardInterrupt:
        print("\nArret.")
