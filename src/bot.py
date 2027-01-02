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
import re
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tours        # noqa: E402
import comptes      # noqa: E402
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
import berimond     # noqa: E402
import iles         # noqa: E402
import daimyo       # noqa: E402
import chateaux_direct  # noqa: E402
import roue as roue_richesses  # noqa: E402
import limite_attaques  # noqa: E402
import connexion_auto  # noqa: E402  (dossier outils, mis dans le chemin par tours)
from tours import ArretModule, demander, duree  # noqa: E402

MODULES = [tours, forteresses, achats, defense, transferts, recrutement, materiaux, montee, evenements, khan, berimond, iles, daimyo]  # ordre = numero affiche (1 tours, 2 forteresses, 3 achats, 4 defense, 5 transferts)
# montee = "Tours lev max" (monter une tour au niveau max) : module a part, seul ou avec les autres.
# Un module avec LANCEUR_PARENT (aucun pour l'instant) ne serait pas propose au choix : il demarrerait avec son parent.
RUBRIQUE = "lanceur"
VERIF_SESSION = 10                      # secondes max entre deux verifications que la connexion est vivante (30/11 : 30 -> 10 s,
                                        # pour voir vite une coupure de connexion)
PRIORITE_DEFAUT = 50                    # module sans LANCEUR_PRIORITE (plus petit = plus prioritaire)
URGENCE_SANS_EFFET = (1, 3, 10, 30)     # s : un module appele en urgence qui n'attaque pas : urgence ignoree 1 s, puis de plus en plus (27/12 :
                                        # 30 s des la 1re fois ; une forteresse refusee en faisait attendre une autre, deja ouverte)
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
CHROME_STABLE = 3                       # 23/12 : la meme attente quand c'est Chrome qui a lache (internet, lui, marche)
RELANCES_MAX = 6                        # relances automatiques au plus en 1 h (wifi qui clignote : pas de boucle sans fin)
RECONNEXIONS_RATEES_MAX = 3             # 10/12 : relance qui echoue alors qu'internet marche : nouvel essai, 3 fois de suite au plus
ATTENTE_RECONNEXION = 30                # secondes avant ce nouvel essai
PAUSE_ATTENTE = 2                       # s entre deux tests d'internet pendant la coupure

# 30/12 : la page du jeu prenait de plus en plus de memoire (serveur : 1,3 -> 2,1 Go en 8 h), presque toute vide : Chrome la garde pour lui.
MENAGE = 20 * 60                        # s entre deux demandes a Chrome de la rendre (le jeu reste ouvert et connecte)
MENAGE_CALME = 2.0                      # s sans rien a faire devant soi : la page s'arrete une fraction de seconde
MENAGE_DELAI = 15                       # s laissees a Chrome pour repondre

JOURS_JOURNAL = 7                       # 26/12 : jours gardes dans les journaux (captures/journal_*.txt)
DATE_JOURNAL = re.compile(rb"\d{4}-\d\d-\d\d$")
_jour_console = [None]                  # jour de la derniere ligne ecrite

# Pause quand le joueur joue dans la fenetre du jeu (04/12)
PAUSE_JOUEUR = 60                       # s sans clic ni touche du joueur dans la page du jeu avant la reprise des modules
PAUSE_JOUEUR_MIN, PAUSE_JOUEUR_MAX = 10, 3600   # reglable (interface) : 10 s au moins, que l'action du joueur soit finie
MODULES_PENDANT_PAUSE = ("khan",)       # continue pendant la pause (Khan a l'heure). La defense attend aussi (le joueur
                                        # defend lui-meme), sauf une attaque qui apparait au dernier moment (reprend_la_main)
REGARD_PAUSE = 1.0                      # s au plus entre deux regards (clics du joueur, attaques lancees a la main)
LISTE_COMMANDANTS_VALIDE = 600          # s : liste des commandants du jeu (gli) relue au plus toutes les 10 min
SOUTIEN_DEFAUT = 12 * 3600              # soutien envoye a la main dont le jeu n'a pas donne le stationnement : 12 h
NOMS_TYPES_CIBLES = {2: "tour", 11: "forteresse", 21: "camp", 25: "fort des iles", 34: "camp", 37: "chateau de Daimyo"}
NOMS_TYPES_CHATEAUX = {**tours.TYPES_CHATEAU, 4: "avant-poste"}
NOMS_EN_PAUSE = {"defense": "la defense", "khan": "le Khan"}


def texte_continuent(noms, entrees=()):
    """["khan"] -> " (le Khan continue)" ; [] -> "" ; + ce que chaque module dit de lui pendant la pause (texte_pause :
    defense, 04/12)."""
    morceaux = []
    if noms:
        morceaux.append("%s continue%s" % (" et ".join(NOMS_EN_PAUSE.get(n, n) for n in noms), "nt" if len(noms) > 1 else ""))
    for e in entrees:
        f = getattr(e.module, "texte_pause", None)
        if f is not None and e.arrete is None:
            try:
                t = f()
            except Exception:
                t = None
            if t:
                morceaux.append(t)
    return " (%s)" % " ; ".join(morceaux) if morceaux else ""


def reprend_la_main(e):
    """Pendant que le joueur joue : le module doit-il quand meme passer ? (defense : attaque apparue au dernier moment)"""
    f = getattr(e.module, "reprend_la_main", None)
    if f is None or e.arrete is not None:
        return False
    try:
        return bool(f())
    except Exception:
        return False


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


PARTAGENT = ("tours", "forteresses")       # les seuls qui peuvent avoir des commandants en commun (reservation des forteresses)


def commandants_du_module(tout, nom):
    """Commandants choisis dans les reglages d'un module qui attaque ; vide pour les autres."""
    d = lambda x, k: x.get(k) if isinstance(x, dict) and isinstance(x.get(k), dict) else {}      # noqa: E731
    if nom in ("iles", "berimond"):
        c = d(d(tout, nom), "attaque")
        c = c if c.get("actif") else {}
    elif nom == "daimyo":
        c = {"commandants": daimyo.commandants(d(tout, "daimyo"))}
    elif nom == "khan":
        c = d(d(tout, "evenements"), "khan")
    elif nom == "evenements":
        c = d(d(tout, "evenements"), evenements.sous_module(d(tout, "evenements")))
    else:
        c = d(tout, nom) if nom in PARTAGENT + ("montee",) else {}
    c = c.get("commandants")
    return [p for p in c if isinstance(p, int) and not isinstance(p, bool)] if isinstance(c, list) else []


def commandants_en_double(tout, choix):
    """31/12 : [(module, autre module, commandants)] quand deux modules a lancer ont le meme commandant, tours et forteresses a part.
    Refuse par l'interface et le site au lancement ; un redemarrage tout seul (coupure, mise a jour) continue et previent."""
    listes, res = [(n, commandants_du_module(tout, n)) for n in choix], []
    for i, (a, la) in enumerate(listes):
        for b, lb in listes[i + 1:]:
            communs = sorted(set(la) & set(lb))
            if communs and not (a in PARTAGENT and b in PARTAGENT):
                res.append((a, b, communs))
    return res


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
    for a, b, l in commandants_en_double(tout, choix):
        seul = next((n for n in ("iles", "berimond", "khan", "evenements", "daimyo", "montee") if n in (a, b)), a)
        sortie("ATTENTION : commandant(s) %s choisi(s) dans %s et dans %s : seulement pour %s. Enleve-les d'une des deux pages."
               % (";".join(str(p) for p in l), a, b, seul))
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
        self.sans_effet = 0         # 27/12 : passages urgents de suite sans aucune attaque
        self.lents = 0              # reponses trop lentes de Chrome de suite (voir ordonnancer)
        self.tenace = bool(getattr(module, "JAMAIS_ARRETE", False))     # 26/12 : defense : aucune erreur ne l'arrete
        self.erreurs = {}           # texte d'une erreur imprevue -> heure ou elle a ete ecrite
        self.plantages = []         # 26/12 : heures des passages arretes par une erreur imprevue (voir ERREURS_MAX)
        self.repos_jusqua = float("-inf")       # 26/12 : le module attend jusque-la apres une erreur
        self.sortie = print

    def urgent(self, t):
        """Le module a une attaque a faire TOUT DE SUITE (ex. forteresse attaquable + commandant libre) ?"""
        f = getattr(self.module, "urgence", None)
        if f is None or t < self.repos_jusqua or not (t >= self.urgence_ignoree_jusqua or self.tenace):
            return False
        return bool(self.demander(f, False))

    def demander(self, f, defaut):
        """26/12 : question posee au module par le lanceur (urgence, etat...) : une erreur est ecrite, elle n'arrete pas le bot."""
        try:
            return f()
        except Exception as ex:
            self.noter_erreur(ex)
            return defaut

    def noter_erreur(self, ex):
        """Erreur imprevue ecrite en entier, la meme une fois par heure au plus."""
        sortie, t = self.sortie, time.time()
        texte = "%s: %s" % (type(ex).__name__, ex)
        if t - self.erreurs.get(texte, float("-inf")) < 3600:
            return
        self.erreurs[texte] = t
        sortie("[%s] ERREUR INATTENDUE (%s), le module continue - envoie ces lignes pour correction :" % (self.etiquette, texte))
        for ligne in texte_erreur(ex):
            sortie("[%s]   %s" % (self.etiquette, ligne))

    def reposer(self, t, secondes):
        """Le module attend `secondes` : d'ici la, ni ses urgences ni sa priorite ne font attendre les autres."""
        self.prochain = self.repos_jusqua = t + secondes
        partage, cle = getattr(self.module, "partage", None), getattr(self.module, "NOM_MODULE", None)
        if isinstance(getattr(partage, "au_repos", None), dict) and cle is not None:
            partage.au_repos[cle] = time.time() + secondes

    def occupe_bientot(self, t):
        f = getattr(self.module, "occupe_bientot", None)
        return f is not None and t >= self.repos_jusqua and bool(self.demander(f, False))


def retenu(e):
    """27/12 : une forteresse s'ouvre avant la fin d'une etape de ce module (DUREE_ETAPE) et son commandant est la : il passe juste apres."""
    f = getattr(getattr(e.module, "partage", None), "depart_bientot", None)
    return f is not None and bool(e.demander(lambda: f(getattr(e.module, "NOM_MODULE", None)), False))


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
                e.demander(lambda: retour(payload), None)      # 26/12 : une erreur chez l'un ne prive pas les autres du message
    return router


def texte_erreur(ex):
    """Erreur inattendue (bug) -> lignes lisibles pour la console et captures/journal_bot.txt (fichier et ligne du probleme)."""
    lignes = [l.rstrip() for l in traceback.format_exception(type(ex), ex, ex.__traceback__) for l in l.splitlines()]
    return [l for l in lignes if l.strip()][-12:]


LENTS_MAX = 5              # Chrome muet 5 passages de suite pour un module : ce module s'arrete
PAUSE_LENT = 10            # secondes avant de reprendre apres une reponse trop lente de Chrome
PAUSES_ERREUR = (10, 30, 60, 300)       # 26/12 : erreur imprevue dans un passage : le module reprend apres cette attente...
ERREURS_MAX = len(PAUSES_ERREUR) + 1    # ... et ne s'arrete qu'a la 5e erreur en FENETRE_ERREURS s
FENETRE_ERREURS = 3600
PAUSE_TENACE = 2           # ... et pour la defense (aussi apres une erreur imprevue)
CHIEN_DE_GARDE = 120                    # secondes : un passage de module plus long est signale
GRACE_ARRET = 15                        # secondes laissees au passage en cours pour finir quand l'arret est demande


async def passage_surveille(e, vivante=None, sortie=print, arret=None, garde=None, a_couper=None):
    """Fait passer le module et surveille pendant ce temps. 23/12 : la connexion est verifiee toutes les VERIF_SESSION s (avant :
    une coupure pendant un passage n'etait vue qu'au bout de 2 min) et l'arret demande depuis l'interface laisse GRACE_ARRET s au
    passage pour finir (avant : jusqu'a 2 min). Passage plus long que CHIEN_DE_GARDE s : dit dans la console.
    a_couper (26/12) : fonction () -> True si ce passage doit laisser la place tout de suite (la defense attend trop)."""
    garde = garde or CHIEN_DE_GARDE
    tache = asyncio.ensure_future(e.module.cycle())
    debut = dit = verif = time.monotonic()
    partage = getattr(e.module, "partage", None)
    envoi = getattr(partage, "dernier_envoi", None)
    arret_vu = None
    try:
        while True:
            fait, _ = await asyncio.wait({tache}, timeout=min(garde, 1))
            if fait:
                return tache.result()
            t = time.monotonic()
            if arret is not None and arret():
                arret_vu = arret_vu or t
                if t - arret_vu >= GRACE_ARRET:
                    return 0                 # l'arret demande est traite tout de suite par la boucle
            if a_couper is not None and a_couper() and not tache.done():
                sortie("[%s] passage coupe : une attaque arrive, la defense passe d'abord." % e.etiquette)
                return 1
            if getattr(partage, "dernier_envoi", None) != envoi:      # 01/01 : des attaques partent (31 tours = 2 min) : rien d'anormal
                envoi, debut, dit = partage.dernier_envoi, t, t
            if t - dit >= garde:
                dit = t
                sortie("[%s] ATTENTION : ce passage dure depuis %d min sans finir (le bot attend le jeu ?)."
                       % (e.etiquette, round((t - debut) / 60)))
            if vivante is not None and t - verif >= min(garde, VERIF_SESSION):
                if not await vivante() and not tache.done():
                    raise ArretModule("SESSION COUPEE : la connexion au jeu est fermee (passage en cours). Tous les modules s'arretent.")
                verif = time.monotonic()
    finally:
        if not tache.done():
            tache.cancel()
            try:
                await tache
            except (asyncio.CancelledError, Exception):
                pass


class PauseJoueur:
    """04/12 : le joueur joue dans la fenetre du jeu (clic, toucher, touche, molette dans la page) : les modules s'arretent
    entre deux actions et reprennent PAUSE_JOUEUR s apres son dernier geste ; le Khan continue ; la defense attend aussi,
    sauf pour une attaque qui apparait au dernier moment (option de la defense : le bot reprend la main pour ce chateau).
      - au debut de la pause, le serveur est remis sur le chateau affiche dans le jeu (le bot ouvre d'autres chateaux, ou lit la carte :
        decorations, recrutement du joueur allaient dans le dernier chateau ouvert par le bot), et de nouveau apres un
        passage de la defense ou du Khan qui en a ouvert un autre ;
      - une attaque lancee a la main (pendant la pause ou non) est reconnue : son commandant n'est plus pris par le bot
        jusqu'a son retour (une reservation des forteresses passe a un autre commandant), et sa cible est laissee au joueur ;
      - des soldats envoyes a la main dans un de tes chateaux / avant-postes (deplacement) : comme une attaque, commandant
        pris jusqu'a son retour (pas de cible laissee : c'est ton chateau) ;
      - un soutien envoye a la main aussi : son commandant n'est plus pris par le bot jusqu'a ce que le joueur le rappelle
        (ou la fin du stationnement choisi dans le jeu). Le bot ne rappelle JAMAIS un soutien qu'il n'a pas envoye lui-meme
        (la defense et le Khan ne rappellent que les mouvements de leurs propres envois)."""

    def __init__(self, jeu, partage, sortie=print, horloge=time.time, delai=PAUSE_JOUEUR, permis=MODULES_PENDANT_PAUSE):
        self.jeu, self.partage, self.sortie, self.horloge, self.duree = jeu, partage, sortie, horloge, delai
        self.permis = set(permis)
        self.active = False
        self.debut = None
        self.nb = 0                      # pauses depuis le lancement
        self.lids = {}                   # identifiant d'un commandant dans le jeu -> son numero (ordre de la liste du jeu)
        self.lids_lus = float("-inf")
        self.manuels = {}                # (royaume, x, y) -> numero du commandant envoye a la main (son retour : message cat)
        self.arrivees = {}               # meme cle que manuels -> heure d'arrivee prevue
        self.soutiens = {}               # mouvement (MID) d'un soutien envoye a la main -> numero de son commandant (rappel)
        self.rouverts = 0                # chateau du jeu rouvert pendant cette pause (dit une seule fois)
        self.remettre_apres = float("-inf")
        partage.pause_joueur = self.en_pause
        partage.fin_pause = lambda: self.fin_prevue() if self.active else None
        partage.delai_pause = delai
        ancien = getattr(partage, "routeur", None)

        def router(payload):
            if ancien is not None:
                ancien(payload)
            self._retour(payload)
        partage.routeur = router
        jeu.suivre_joueur = True

    def reprendre(self, avant):
        """29/12, relance apres une coupure : attaques et soutiens envoyes a la main avant elle (leur retour, leur rappel)."""
        if avant is not None:
            t = self.horloge()                         # arrivee pendant la coupure : son message ne viendra plus
            self.manuels.update({k: p for k, p in avant.manuels.items() if avant.arrivees.get(k, 0) > t})
            self.arrivees.update(avant.arrivees)
            self.soutiens.update(avant.soutiens)

    def en_pause(self):
        g = getattr(self.jeu, "geste", None)
        return g is not None and self.horloge() - g < self.duree

    def fin_prevue(self):
        g = getattr(self.jeu, "geste", None)
        return None if g is None else g + self.duree

    async def demarrer(self):
        """Au lancement des modules : les clics faits par le bot pour la connexion ne comptent pas."""
        try:
            await self.jeu.oublier_gestes()
        except (asyncio.TimeoutError, tours.T.ErreurCDP):
            pass

    async def regarder(self, entrees):
        """A chaque tour de l'ordonnanceur -> True si les modules (sauf le Khan) sont en pause."""
        try:
            if self.active or getattr(self.jeu, "envois_joueur", None):
                await self.jeu.relever()        # gestes, attaques lancees a la main, messages du jeu
            else:
                await self.jeu.lire_geste()
        except asyncio.TimeoutError:
            return self.active
        pause = self.en_pause()
        if pause and not self.active:
            self.active, self.debut = True, self.horloge()
            self.nb += 1
            self.jeu.nb_jca = getattr(self.jeu, "nb_jca", 0) + 1     # le joueur peut changer de chateau
            continuent = [e.nom for e in entrees if e.nom in self.permis and e.arrete is None]
            self.sortie("")
            self.sortie("PAUSE : tu joues dans la fenetre du jeu. Les modules s'arretent%s ; reprise %s apres ton dernier clic."
                        % (texte_continuent(continuent, entrees), duree(self.duree)))
            self.rouverts = 0
            await self.rouvrir()
        elif not pause and self.active:
            self.active = False
            self.jeu.nb_jca = getattr(self.jeu, "nb_jca", 0) + 1
            self.sortie("REPRISE : plus de clic dans la fenetre du jeu depuis %s, les modules reprennent (pause de %s)."
                        % (duree(self.duree), duree(self.horloge() - self.debut)))
        if getattr(self.jeu, "envois_joueur", None):
            await self.traiter_envois(entrees)
        await self._noter_refus()
        return self.active

    # 26/12 : refus que le jeu ignore lui-meme, sans rien afficher : la page demande une liste (spl : caserne, atelier, hopital ;
    # gui : soldats) alors que, pour le serveur, le compte n'est pas dans un de ses chateaux (53). Rien de perdu : pas de ligne.
    # La page l'evite elle-meme apres une lecture de la carte (test_envoi.JS_TROUVER) ; s'il arrive quand meme, le chateau affiche
    # est rouvert ici, entre deux passages, et la liste redemandee : une fois toutes les REMETTRE s au plus.
    REFUS_SANS_GRAVITE = (("spl", 53), ("gui", 53))
    REMETTRE = 60

    async def _noter_refus(self):
        """04/12 : une demande faite dans la page du jeu a ete refusee par le serveur (ex. message d'erreur du jeu) : une ligne
        dans le journal, pour savoir quelle demande et quel code (aide a corriger), sauf REFUS_SANS_GRAVITE."""
        refus = getattr(self.jeu, "refus_jeu", None)
        if not refus:
            return
        listes = False
        for x in list(refus):
            if (x.get("c"), x.get("code")) in self.REFUS_SANS_GRAVITE:
                listes = True
                continue
            self.sortie("   JEU : le serveur a refuse une demande faite dans la page du jeu : %s (code %s) %s"
                        % (x.get("c"), x.get("code"), str(x.get("d") or "")[:160]))
        del refus[:]
        if listes and self.horloge() >= self.remettre_apres:
            self.remettre_apres = self.horloge() + self.REMETTRE
            try:
                await self.jeu.remettre_chateau()
            except asyncio.TimeoutError:
                pass

    async def apres_passage(self, e):
        """Pendant la pause, le Khan ou la defense (attaque au dernier moment) ont pu ouvrir un autre chateau : on rouvre celui
        du jeu."""
        if self.active:
            await self.rouvrir()

    async def rouvrir(self):
        try:
            r = await self.jeu.rouvrir_chateau_du_joueur()
        except asyncio.TimeoutError:
            r = {"ok": False, "kid": None, "defaut": False}
        if r is None or r.get("carte") and r.get("ok"):
            return                                         # le bot n'a pas ouvert d'autre chateau (carte lue : remis sans le dire)
        quoi = "ton chateau principal" if r.get("defaut") else "le chateau affiche dans le jeu"
        if r.get("kid") in tours.ROYAUMES:
            quoi += " (%s)" % tours.ROYAUMES[r["kid"]]
        if r.get("ok"):
            self.rouverts += 1
            if self.rouverts == 1:
                self.sortie("   le serveur est remis sur %s : ce que tu y fais va bien dans ce chateau." % quoi)
        else:
            self.sortie("   ATTENTION : %s n'a pas pu etre rouvert (pas de reponse du jeu) : change de chateau dans le jeu et "
                        "reviens, pour etre sur d'etre au bon endroit." % quoi)

    def _gardes(self, nom=None):
        """Commandants gardes par le module `nom`, ou par tous les modules sauf la defense (dont la reservation ne passe pas a un
        autre commandant)."""
        res = set()
        for autre, f in list(getattr(self.partage, "reservations", {}).items()):
            if autre == nom or nom is None and autre != "DEFENSE":
                try:
                    res |= set(f())
                except Exception:
                    pass
        return res

    def _garde_par_la_defense(self, num):
        if num in self._gardes("DEFENSE"):               # 20/12 : choisi pour un chateau attaque, ou dont le canto a commence
            self.sortie("   il etait garde par la defense pour mettre des soldats a l'abri : pour un canto ils attendent son "
                        "retour, pour une attaque ils partent avec un autre s'il ne rentre pas a temps.")

    async def _numero(self, lid):
        """Numero du commandant (1er de la liste du jeu = 1) a partir de son identifiant ; liste relue si besoin (gli)."""
        if lid in self.lids and self.horloge() - self.lids_lus < LISTE_COMMANDANTS_VALIDE:
            return self.lids[lid]
        try:
            await self.jeu.relever()
            self.jeu.recus[:] = [m for m in self.jeu.recus if m[0] != "gli"]
            await self.jeu.envoyer("gli", {})
            rep = await self.jeu.attendre("gli", 10)
        except asyncio.TimeoutError:
            rep = None
        d = tours.T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        if isinstance(d, dict) and isinstance(d.get("C"), list):
            self.lids = {c.get("ID"): i + 1 for i, c in enumerate(tours.positions_commandants({"gli": d})) if isinstance(c, dict)}
            self.lids_lus = self.horloge()
        return self.lids.get(lid)

    async def traiter_envois(self, entrees):
        """Attaques lancees a la main (Jeu.envois_joueur) : commandant pris jusqu'a son retour, cible laissee au joueur.
        Soutiens et rappels faits a la main : voir _soutien."""
        envois = list(self.jeu.envois_joueur)
        del self.jeu.envois_joueur[:]
        for env in envois:
            t = self.horloge()
            if env.get("genre") in ("soutien", "rappel"):
                await self._soutien(env, t)
                continue
            tt = env.get("tt") or 0
            depl = env.get("genre") == "deplacement"          # 05/12 : soldats envoyes dans un de TES chateaux / avant-postes
            noms = NOMS_TYPES_CHATEAUX if depl else NOMS_TYPES_CIBLES
            cible = "%s %s (%s,%s)" % (noms.get(env.get("type"), "chateau" if depl else "cible"),
                                       tours.ROYAUMES.get(env.get("kid"), "?"), env.get("x"), env.get("y"))
            titre = "SOLDATS ENVOYES A LA MAIN" if depl else "ATTAQUE LANCEE A LA MAIN"
            num = await self._numero(env.get("lid"))
            if num is None:
                self.sortie("%s -> %s : commandant introuvable dans la liste du jeu (le bot le verra pris "
                            "s'il essaie de l'envoyer)." % (titre, cible))
            else:
                avant = self._gardes()
                # aller + (attente choisie dans le jeu) + retour ; le vrai retour : message cat a l'arrivee
                fin = env.get("t", t) + 2 * tt + (env.get("twd") or 0) + 15
                self.partage.libre_a[num] = max(self.partage.libre_a.get(num, 0), fin)
                self.manuels[(env.get("kid"), env.get("x"), env.get("y"))] = num
                self.arrivees[(env.get("kid"), env.get("x"), env.get("y"))] = env.get("t", t) + (env.get("tt") or 0)
                utilise = sorted(nom.lower() for nom, cs in getattr(self.partage, "commandants", {}).items() if num in cs)
                self.sortie("%s : commandant %d -> %s, trajet %s. %s" % (
                    titre, num, cible, duree(tt),
                    "Le bot ne le prend plus jusqu'a son retour (dans %s environ)." % duree(max(0, fin - t)) if utilise
                    else "(commandant pas utilise par le bot)"))
                self._garde_par_la_defense(num)
                if num in avant:
                    apres = self._gardes()               # la reservation des forteresses passe a un autre commandant (affiche)
                    self.sortie("   il etait garde pour les forteresses : %s" % (
                        "commandant(s) %s garde(s) a sa place." % ";".join(str(p) for p in sorted(apres - avant)) if apres - avant
                        else "un autre commandant sera garde a sa place des qu'il y en aura un de libre."))
            if depl:
                continue                                   # ton propre chateau : pas une cible des modules
            for e in entrees:
                f = getattr(e.module, "cible_du_joueur", None)
                if f is not None and e.arrete is None:
                    try:
                        f(env)
                    except Exception:
                        pass

    async def _soutien(self, env, t):
        """Soutien envoye a la main : le commandant reste pris jusqu'a la fin du stationnement choisi dans le jeu (aller +
        stationnement + retour), ou jusqu'a son retour si le joueur le rappelle avant. Le bot ne le rappelle jamais."""
        if env.get("genre") == "rappel":
            num = self.soutiens.pop(env.get("mid"), None)
            if num is None:
                return                                     # rappel d'un autre soutien (envoye par le bot, ou avant le lancement)
            tt = env.get("tt") or 0
            self.partage.libre_a[num] = t + tt + 2
            self.partage.sauver_etats()                    # 29/12 : sinon l'ancienne heure revenait apres une relance
            self.sortie("   commandant %d (soutien envoye a la main) : rappele, de nouveau libre dans %s." % (num, duree(tt + 2)))
            return
        tt, twd = env.get("tt") or 0, env.get("twd") or 0
        sta = twd or SOUTIEN_DEFAUT                       # stationnement inconnu : 12 h (les heures gratuites du jeu)
        cible = "chateau %s (%s,%s)" % (tours.ROYAUMES.get(env.get("kid"), "?"), env.get("x"), env.get("y"))
        num = await self._numero(env.get("lid"))
        if num is None:
            self.sortie("SOUTIEN ENVOYE A LA MAIN -> %s : commandant introuvable dans la liste du jeu (le bot le verra pris s'il "
                        "essaie de l'envoyer). Le bot ne rappelle jamais un soutien envoye a la main." % cible)
            return
        avant = self._gardes()
        fin = env.get("t", t) + 2 * tt + sta + 15        # aller + stationnement + retour (plus tot si tu le rappelles)
        self.partage.libre_a[num] = max(self.partage.libre_a.get(num, 0), fin)
        if env.get("mid") is not None:
            self.soutiens[env["mid"]] = num
        utilise = any(num in cs for cs in getattr(self.partage, "commandants", {}).values())
        self.sortie("SOUTIEN ENVOYE A LA MAIN : commandant %d -> %s, trajet %s%s. Le bot ne le rappelle jamais%s." % (
            num, cible, duree(tt), ", stationnement %s" % duree(twd) if twd else "",
            " et ne le prend plus jusqu'a son retour (quand tu le rappelles%s)" % (
                ", ou fin du stationnement dans %s%s" % (duree(max(0, fin - t)), "" if twd else " au plus tard")) if utilise
            else " (commandant pas utilise par le bot)"))
        self._garde_par_la_defense(num)
        if num in avant:
            apres = self._gardes()
            self.sortie("   il etait garde pour les forteresses : %s" % (
                "commandant(s) %s garde(s) a sa place." % ";".join(str(p) for p in sorted(apres - avant)) if apres - avant
                else "un autre commandant sera garde a sa place des qu'il y en aura un de libre."))

    def _retour(self, payload):
        """Message cat (armee arrivee) d'une attaque lancee a la main : le commandant est libre a la fin de son vrai retour."""
        if not self.manuels:
            return
        d = tours.T.json_ou_none(payload) or {}
        m = (d.get("A") or {}).get("M") or {} if isinstance(d, dict) else {}
        sa = m.get("SA") or []
        tt = m.get("TT")
        if m.get("D") != 1 or len(sa) < 3 or not isinstance(tt, (int, float)):
            return
        kid = m.get("KID", sa[6] if len(sa) == 7 else sa[7] if len(sa) >= 8 else None)
        cle = next((c for c in self.manuels if c[1:] == (sa[1], sa[2]) and kid in (None, c[0])), None)
        if cle is None:
            return
        num = self.manuels.pop(cle)
        self.partage.libre_a[num] = self.horloge() + tt + 1
        self.sortie("   commandant %d (envoye a la main) : arrive a destination, de nouveau libre dans %s." % (num, duree(tt + 1)))


def liberer(e):
    """23/12 : un module arrete ne garde plus de commandants et ne fait plus attendre les autres (avant : une forteresse libre
    pouvait faire attendre les tours sans fin alors que le module forteresses etait arrete) ; plus rien n'est envoye pour lui."""
    partage = getattr(e.module, "partage", None)
    if hasattr(e.module, "fini"):
        e.module.fini = True                             # 26/12 : arret apres plusieurs erreurs : ses commandants sont rendus
        getattr(partage, "cibles_gardees", set()).discard(getattr(e.module, "cle", None))
    for nom in ("urgences", "relectures", "departs", "salves", "reservations", "besoins", "soldats"):
        d = getattr(partage, nom, None) or {}
        for cle in [c for c, f in d.items() if getattr(f, "__self__", None) is e.module]:
            del d[cle]


def _pause_en_panne(pause, ex, sortie):
    """Erreur dans la pause du joueur : Chrome perdu -> relance comme ailleurs ; bug -> la pause s'arrete, pas le bot."""
    if tours.T.connexion_fermee(ex):
        raise tours.T.ConnexionChromePerdue("connexion a Chrome fermee (%s: %s)" % (type(ex).__name__, ex)) from ex
    sortie("ATTENTION : erreur dans la pause quand tu joues (%s: %s) : plus de pause pour ce lancement, les modules continuent."
           % (type(ex).__name__, ex))
    for ligne in texte_erreur(ex):
        sortie("   " + ligne)
    try:
        pause.partage.pause_joueur = lambda: False
        pause.partage.fin_pause = lambda: None
    except Exception:
        pass
    return None


class MenagePage:
    """30/12 : demande de temps en temps a Chrome de rendre la memoire que la page du jeu n'utilise plus. Rien n'est envoye au jeu.
    Jamais bloquant : si Chrome refuse, le bot marche comme avant."""

    def __init__(self, jeu, horloge=time.time):
        self.jeu, self.horloge = jeu, horloge
        self.prochain = horloge() + MENAGE
        self.faits = 0

    async def passer(self, calme):
        """calme : secondes avant la prochaine chose a faire, tous modules confondus."""
        if calme < MENAGE_CALME or self.horloge() < self.prochain:
            return
        self.prochain = self.horloge() + MENAGE
        try:
            await self.jeu.nav.call("HeapProfiler.collectGarbage", {}, self.jeu.session, timeout=MENAGE_DELAI)
            self.faits += 1
        except tours.T.ConnexionChromePerdue:
            raise
        except (tours.T.ErreurCDP, asyncio.TimeoutError):
            pass


async def ordonnancer(entrees, horloge=time.time, dormir=asyncio.sleep, vivante=None, duree_max=None, max_attaques=None,
                      sortie=print, arret=None, battement=None, pause=None, menage=None, vue=None, roue=None):
    """Fait tourner les modules chacun a son tour jusqu'a Ctrl+C, la duree demandee, le nombre d'attaques demande,
    ou l'arret de tous les modules. Un module qui s'arrete (plus de soldat, refus du serveur...) n'arrete pas les autres.
    pause (PauseJoueur, 04/12) : quand le joueur joue dans la fenetre du jeu, seuls le Khan et un module qui reprend la main
    (defense : attaque apparue au dernier moment) passent. menage (MenagePage) et vue (fonction, page
    « Mes chateaux ») : faits seulement quand aucun module n'a rien a faire. roue (roue.Roue, 31/12) : pendant une serie de tours de la roue
    des richesses, seuls la defense et le Khan passent.
    Renvoie la raison de la fin : "arret", "duree", "max_attaques" ou "plus_de_module" (connexion coupee : ArretModule
    "SESSION COUPEE ...")."""
    fin = horloge() + duree_max if duree_max else None
    if fin is not None:
        sortie("Duree demandee : %s (arret et deconnexion vers %s)."
               % (duree(duree_max), time.strftime("%H:%M", time.localtime(fin))))
    derniere_verif = float("-inf")
    jour = next((e.module.partage.limite_jour for e in entrees if getattr(getattr(e.module, "partage", None), "limite_jour", None) is not None), None)
    for e in entrees:
        e.sortie = sortie
    while True:
        t = horloge()
        if battement is not None:
            battement(entrees)
        if jour is not None:
            jour.annoncer()                              # 23/12 : limite d'attaques du jour atteinte, ou prix qui monte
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
        en_pause = False
        if pause is not None:
            try:
                en_pause = await pause.regarder(entrees)     # le joueur joue dans la fenetre du jeu ? (04/12)
            except tours.T.ErreurCDP:
                raise
            except Exception as ex:
                pause = _pause_en_panne(pause, ex, sortie)
            t = horloge()
        possibles = [x for x in actives if x.nom in pause.permis or reprend_la_main(x)] if en_pause else actives
        tourne = roue is not None and roue.active()
        if tourne:
            possibles = [x for x in possibles if x.nom in roue_richesses.PASSENT]
        # modules a faire passer maintenant : leur heure est venue, ou ils ont une urgence ; le plus prioritaire d'abord
        prets = [x for x in possibles if x.prochain <= t or x.urgent(t)]
        # 16/11 : le module Khan est prioritaire et ne doit pas etre gene. Quand il a quelque chose a faire bientot (attaque du
        # Khan qui arrive, attaque du camp en route, declenchement, salve), seuls lui et le module defense passent ; les autres
        # (recrutement, materiaux, achats, transferts) travaillent dans les moments calmes.
        if prets and any(x.occupe_bientot(t) for x in actives):
            gardes = [x for x in prets if getattr(x.module, "occupe_bientot", None) or x.nom == "defense"]
            if not gardes:
                await dormir(min(2.0, max(0.2, min(x.prochain for x in actives) - t)))
                continue
            prets = gardes
        retenus = [x for x in prets if retenu(x)]
        prets = [x for x in prets if x not in retenus]
        if not prets and tourne:
            await roue.passer()
            await dormir(roue.pause())
            continue
        if not prets:
            if not en_pause and not retenus and not any(x.occupe_bientot(t) for x in actives):
                for calme in (menage and menage.passer, vue, roue and roue.calme):
                    if calme:
                        await calme(min(x.prochain for x in actives) - t)
                        t = horloge()
            prochain = min((x.prochain for x in possibles if x not in retenus), default=t + REGARD_PAUSE)
            sommeil = min([prochain - t, VERIF_SESSION if arret is None else PAUSE_MAX_ARRET] + [0.5] * bool(retenus))
            if pause is not None:
                sommeil = max(0.0, min(sommeil, REGARD_PAUSE))       # clics du joueur vus vite
            if fin is not None:
                sommeil = min(sommeil, max(0.0, fin - t))
            await dormir(sommeil)
            continue
        e = min(prets, key=lambda x: (x.priorite, x.rang))
        en_urgence = e.prochain > t
        if roue is not None:
            roue.passe = e.nom
        avant = e.module.nb_attaques
        if max_attaques:
            e.module.max_attaques = e.module.nb_attaques + (max_attaques - total)      # le module s'arrete pile au total demande
        try:
            coupeur = next((x for x in actives if x is not e and hasattr(x.module, "a_couper")), None)
            attente = await passage_surveille(e, vivante, sortie, arret, a_couper=None if coupeur is None else
                                              lambda: coupeur.demander(coupeur.module.a_couper, False))
            e.lents = 0
        except asyncio.TimeoutError:
            # Chrome n'a pas repondu a temps (page du jeu occupee, PC charge) : ce n'est pas un bug du module. On verifie que
            # le jeu est toujours connecte, puis le module reprend ; il ne s'arrete que si ca se repete
            e.lents += 1
            if vivante is not None and not await vivante():
                raise ArretModule("SESSION COUPEE : Chrome ne repond plus ou le jeu est deconnecte. Tous les modules s'arretent.")
            if e.lents >= LENTS_MAX and not e.tenace:
                texte = ("Chrome n'a pas repondu a temps %d fois de suite (page du jeu bloquee ?). Recharge la page du jeu "
                         "ou relance le bot." % e.lents)
                e.arrete, e.arrete_t = texte, horloge()
                liberer(e)
                sortie("")
                sortie("[%s] ARRET DE CE MODULE : %s" % (e.etiquette, texte))
                continue
            repos = PAUSE_TENACE if e.tenace else PAUSE_LENT
            sortie("[%s] Chrome a mis plus de 20 s a repondre (page du jeu occupee ?) ; la connexion est bonne, le module "
                   "reprend dans %d s." % (e.etiquette, repos))
            if e.tenace:
                e.prochain = horloge() + repos
            else:
                e.reposer(horloge(), repos)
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
            elif e.tenace:
                # 26/12 : la defense ne s'arrete JAMAIS sur une erreur : ecrite (une fois par heure), et nouveau passage
                e.noter_erreur(ex)
                e.prochain = horloge() + PAUSE_TENACE
                continue
            else:
                # 26/12 : une erreur isolee n'arrete plus le module : il reprend apres une attente de plus en plus longue
                t = horloge()
                e.plantages = [x for x in e.plantages if t - x < FENETRE_ERREURS] + [t]
                if len(e.plantages) < ERREURS_MAX:
                    repos = PAUSES_ERREUR[len(e.plantages) - 1]
                    e.noter_erreur(ex)
                    sortie("[%s] erreur dans ce passage (%d en moins d'une heure, arret a %d) : le module reprend dans %s."
                           % (e.etiquette, len(e.plantages), ERREURS_MAX, duree(repos)))
                    e.reposer(t, repos)
                    continue
                texte = "ERREUR INATTENDUE (%s: %s) - envoie ces lignes pour correction :" % (type(ex).__name__, ex)
            e.arrete, e.arrete_t = texte, horloge()
            liberer(e)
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
        if e.module.nb_attaques != avant:
            e.sans_effet = 0
        elif en_urgence:                                 # securite : pas de boucle sans fin sur une fausse urgence
            e.urgence_ignoree_jusqua = horloge() + URGENCE_SANS_EFFET[min(e.sans_effet, len(URGENCE_SANS_EFFET) - 1)]
            e.sans_effet += 1
        if pause is not None and pause.active:
            try:
                await pause.apres_passage(e)              # defense / Khan : le chateau du jeu est rouvert si besoin
            except tours.T.ErreurCDP:
                raise
            except Exception as ex:
                pause = _pause_en_panne(pause, ex, sortie)


# ============================================================================== lancement
def secondes_pause(texte):
    """--pause-joueur : nombre entier de secondes entre PAUSE_JOUEUR_MIN et PAUSE_JOUEUR_MAX."""
    try:
        v = int(texte)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("nombre de secondes entier attendu")
    if not PAUSE_JOUEUR_MIN <= v <= PAUSE_JOUEUR_MAX:
        raise argparse.ArgumentTypeError("entre %d et %d secondes" % (PAUSE_JOUEUR_MIN, PAUSE_JOUEUR_MAX))
    return v


def limite_jour(texte):
    """--limite-jour : nombre entier d'attaques entre 1 et LIMITE_MAX."""
    try:
        v = int(texte)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("nombre d'attaques entier attendu")
    if not 1 <= v <= limite_attaques.LIMITE_MAX:
        raise argparse.ArgumentTypeError("entre 1 et %d attaques" % limite_attaques.LIMITE_MAX)
    return v


def lire_args(argv=None):
    p = argparse.ArgumentParser(description="Lanceur commun : une connexion, plusieurs modules (voir l'en-tete du fichier).")
    p.add_argument("--modules", help="modules a lancer, separes par des ';' : tours, forteresses (ou 1;2)")
    p.add_argument("--reconfigurer", action="store_true", help="refaire les questions de configuration des modules choisis")
    p.add_argument("--simulation", action="store_true", help="tout faire sauf envoyer les attaques")
    p.add_argument("--max-attaques", type=int, default=None, help="s'arreter apres N attaques au total (test)")
    p.add_argument("--limite-jour", type=limite_jour, default=limite_attaques.LIMITE_DEFAUT,
                   help="(sans ce choix : %d) plus d'attaque apres N attaques dans la journee (tous modules, attaques a la main comprises) ; reprise le lendemain" % limite_attaques.LIMITE_DEFAUT)
    p.add_argument("--duree", type=tours.argument_duree, default=None, help="s'arreter apres cette duree : 90m, 3h, 2h30 (sinon : jusqu'a Ctrl+C)")
    p.add_argument("--oui", action="store_true", help="(sans effet : plus aucune confirmation par defaut)")
    p.add_argument("--confirmer", action="store_true", help="demander OUI avant la premiere attaque de chaque module (verification)")
    p.add_argument("--avec-bonus", action="store_true", help="applique le bonus de flanc/front du commandant (non verifie)")
    p.add_argument("--pseudo")
    p.add_argument("--sans-ecran-allume", action="store_true", help="laisser Windows mettre l'ecran en veille / verrouiller la session")
    p.add_argument("--relancer-apres-coupure", action="store_true",
                   help="apres une coupure de la connexion internet, attendre qu'elle revienne puis relancer (meme session)")
    p.add_argument("--config-ok", action="store_true", help="(interface) reprendre les configurations enregistrees sans les redemander")
    p.add_argument("--sans-bloqueur-pub", action="store_true", help="laisser les pubs dans l'onglet du jeu (bloqueur de pub coupe)")
    p.add_argument("--econome", action="store_true",
                   help="moins de memoire et de processeur : jeu affiche en tout petit et au ralenti (impossible d'y jouer)")
    p.add_argument("--sans-pause-joueur", action="store_true",
                   help="ne pas mettre les modules en pause quand le joueur clique dans la fenetre du jeu")
    p.add_argument("--pause-joueur", type=secondes_pause, default=PAUSE_JOUEUR,
                   help="secondes apres le dernier clic du joueur avant la reprise des modules (%d a %d, defaut %d)"
                        % (PAUSE_JOUEUR_MIN, PAUSE_JOUEUR_MAX, PAUSE_JOUEUR))
    return p.parse_args(argv)


async def preparer(args, lire_sync=None, sortie=print, modules=None, rates=None):
    """AVANT la connexion : modules choisis, configuration et fichiers de chacun -> [(module python, cfg, ressources)].
    rates (dict) : recoit les modules choisis qui ne peuvent pas demarrer -> raison (interface)."""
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
            if rates is not None:
                rates[nom] = str(ex)
    if not prets:
        raise ArretModule("Aucun module pret : arret.")
    return prets


async def retirer_verrouilles(jeu, prets, partage, sortie=print):
    """18/12 : commandants choisis mais pas debloques (35 au depart, jusqu'a 50 avec une recherche du jeu) : retires de la
    configuration de CE lancement (config.json garde le choix), avec un message d'erreur ; le module tourne avec les autres.
    Un module qui n'en a plus aucun ne demarre pas. Liste du jeu pas lue : rien n'est retire, chaque module le voit a sa
    premiere attaque avec ce numero (tours.texte_verrouille)."""
    if not any(cfg.get("commandants") for _, cfg, _ in prets):
        return prets
    nb = partage.nb_commandants = await tours.lire_nb_commandants(jeu)
    res = []
    for m, cfg, ressources in prets:
        verrouilles = tours.commandants_verrouilles(cfg.get("commandants") or [], nb)
        if verrouilles:
            partage.verrouilles[m.LANCEUR_NOM] = verrouilles
            gardes = [p for p in cfg["commandants"] if p not in verrouilles]
            sortie("[%s] ERREUR : commandant(s) %s pas debloque(s) : ton compte a %d commandants. Le bot n'attaque pas avec ; %s."
                   % (m.LANCEUR_ETIQUETTE, ";".join(map(str, verrouilles)), nb,
                      "il continue avec %s" % ";".join(map(str, gardes)) if gardes else "aucun autre commandant choisi"))
            if not gardes:
                sortie("[%s] MODULE NON DEMARRE : aucun des commandants choisis n'est debloque." % m.LANCEUR_ETIQUETTE)
                continue
            cfg = dict(cfg, commandants=gardes)               # copie : apres une relance, la liste du jeu est relue
        res.append((m, cfg, ressources))
    return res


async def demarrer(jeu, prets, args, sortie=print, lire=None):
    """APRES la connexion : demarre chaque module (dans l'ordre choisi) -> liste d'Entree pour l'ordonnanceur."""
    partage = tours.Partage()
    try:
        partage.compte = str(tours.lire_config().get("pseudo") or "")
    except Exception:
        pass
    jour = partage.limite_jour = limite_attaques.CompteurJour(getattr(args, "limite_jour", None), partage.compte, sortie=sortie)      # 23/12
    if isinstance(getattr(jeu, "ecouteurs", None), list):
        jeu.ecouteurs.append(jour.ecouter)
    prets = await retirer_verrouilles(jeu, prets, partage, sortie)
    for m, cfg, _ in prets:
        partage.commandants[m.LANCEUR_CLE] = list(cfg["commandants"])
        partage.priorites[m.LANCEUR_CLE] = getattr(m, "LANCEUR_PRIORITE", PRIORITE_DEFAUT)
        if m.LANCEUR_NOM in MODULES_PENDANT_PAUSE:
            partage.permis_en_pause.add(m.LANCEUR_CLE)        # continuent quand le joueur joue (04/12)
    entrees = []
    for rang, (m, cfg, res) in enumerate(prets):
        sortie("")
        sortie("----- demarrage du module %s -----" % m.LANCEUR_NOM)
        try:
            module = await m.lanceur_demarrer(jeu, cfg, res, args, partage, sortie_prefixee(m.LANCEUR_ETIQUETTE, sortie), lire)
        except ArretModule as ex:                                # ex. preselection pas debloquee : les autres modules demarrent
            sortie("[%s] MODULE NON DEMARRE : %s" % (m.LANCEUR_ETIQUETTE, ex))
            partage.non_demarres[m.LANCEUR_NOM] = str(ex)
            partage.commandants.pop(m.LANCEUR_CLE, None)
            continue
        except (tours.T.ErreurCDP, asyncio.TimeoutError):
            raise                                                # Chrome : toute la connexion est refaite
        except Exception as ex:                                  # 26/12 : bug au demarrage d'un module : les autres demarrent
            if tours.T.connexion_fermee(ex) or m.LANCEUR_NOM == "defense":
                raise                                            # (jamais de bot en marche sans la defense choisie)
            sortie("[%s] MODULE NON DEMARRE : ERREUR INATTENDUE (%s: %s) - envoie ces lignes pour correction :"
                   % (m.LANCEUR_ETIQUETTE, type(ex).__name__, ex))
            for ligne in texte_erreur(ex):
                sortie("[%s]   %s" % (m.LANCEUR_ETIQUETTE, ligne))
            partage.non_demarres[m.LANCEUR_NOM] = "erreur inattendue (%s: %s)" % (type(ex).__name__, ex)
            partage.commandants.pop(m.LANCEUR_CLE, None)
            partage.reservations.pop(m.LANCEUR_CLE, None)
            continue
        entrees.append(Entree(m.LANCEUR_NOM, m.LANCEUR_ETIQUETTE, module, partage.priorites[m.LANCEUR_CLE], rang))
        if getattr(module, "urgence", None) is not None:
            partage.urgences[m.LANCEUR_CLE] = module.urgence      # les modules moins prioritaires lui laissent la place
        if getattr(module, "relecture_demarrage", None) is not None:
            partage.relectures[m.LANCEUR_CLE] = module.relecture_demarrage      # 23/12 : les tours attaquent entre deux morceaux
        if getattr(module, "soldats_a_garder", None) is not None:
            partage.soldats[m.LANCEUR_CLE] = module.soldats_a_garder      # 31/12 : les tours laissent ceux de la prochaine attaque
        if getattr(module, "prochain_envoi", None) is not None:
            partage.departs[m.LANCEUR_CLE] = module.prochain_envoi      # 27/12 : aucune tour envoyee juste avant une forteresse
        if getattr(module, "prochain_depart_salve", None) is not None:
            partage.salves[m.LANCEUR_CLE] = module.prochain_depart_salve      # 01/01 : ses departs passent avant les tours
        partage.etapes[m.LANCEUR_CLE] = getattr(module, "DUREE_ETAPE", tours.ETAPE)
    if not entrees:
        raise ArretModule("Aucun module n'a pu demarrer (voir les messages ci-dessus) : arret.")
    par_cle = {getattr(e.module, "NOM_MODULE", None): e for e in entrees}
    for e in entrees:
        e.sortie = sortie

    def signaler(nom, ex):
        if nom in par_cle:
            par_cle[nom].noter_erreur(ex)
    partage.signaler = signaler
    partage.routeur = routeur_cat(entrees)
    partage.sauver_etats = lambda: sauver_etats(entrees)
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
    if jour.limite:
        sortie("  - limite d'attaques par jour : %d, tous modules et attaques a la main compris (%s)."
               % (jour.limite, "%d deja comptee(s) aujourd'hui" % jour.nb if jour.nb else "le jeu donne le compte du jour a la 1re attaque"))
    for p in sorted(partages):
        sortie("  - commandant %d utilise par : %s (un seul a la fois, jamais deux attaques avec lui)" % (p, " et ".join(partages[p])))
    return entrees


def sauver_etats(entrees):
    """29/12 : tous les modules ecrivent leur fichier (commandants partis, armees en route) : a la fin de chaque connexion, et quand un
    commandant est libere plus tot que prevu (soutien rappele). Avant : une vieille heure gardee par un seul fichier le bloquait."""
    for e in entrees:
        f = getattr(e.module, "_sauver_etat", None) or getattr(e.module, "_sauver", None)
        if f is not None:
            try:
                f()
            except Exception:                                     # (jamais bloquant)
                pass


async def verifier_armees(entrees, sortie=print):
    """Au lancement (18/11) : ou sont les commandants ? Une seule lecture des mouvements du jeu, donnee a chaque module d'attaque
    (voir ModuleTours.verifier_en_route). 29/12 : aussi quand le lancement precedent n'avait rien note."""
    mods = [e for e in entrees if hasattr(e.module, "verifier_en_route") and e.module.a_verifier()]
    if not mods:
        return
    try:
        en_vol = set().union(*(e.module.en_vol() for e in mods))
        armees = await mods[0].module.lire_armees_en_cours(en_vol)
    except Exception as ex:                                       # (lecture seulement : jamais bloquant)
        armees, raison = None, "%s: %s" % (type(ex).__name__, ex)
    else:
        raison = "pas de reponse du jeu"
    if armees is None:
        sortie("  - armees en route du lancement precedent : liste des mouvements du jeu illisible (%s), gardees telles quelles."
               % raison)
        return
    # toutes les armees en vol sont dans la liste (5 au moins, pour en etre sur) : elle est complete
    complete = len(en_vol) >= 5 and en_vol <= set(armees)
    for e in mods:
        e.demander(lambda: e.module.verifier_en_route(armees, complete), None)


def alleger_journal(chemin, jours=JOURS_JOURNAL):
    """26/12 : ne garde que les `jours` derniers jours ecrits dans ce journal (jours ou le bot a tourne). Renvoie les octets enleves."""
    dates, places, place = [], [], 0
    with open(chemin, "rb") as f:
        for ligne in f:
            d = ligne[:10]
            if DATE_JOURNAL.match(d) and (not dates or d > dates[-1]):
                dates.append(d)
                places.append(place)
            place += len(ligne)
        if len(dates) <= jours:
            return 0
        debut = places[-jours]
        f.seek(debut)
        reste = f.read()
    tmp = chemin + ".tmp"
    with open(tmp, "wb") as f:
        f.write(reste)
    os.replace(tmp, chemin)
    return debut


def alleger_journaux(dossier=None):
    """Tous les journaux de captures/ (journal_bot.txt, journal_tours.txt...). Un fichier occupe sera allege le lendemain."""
    dossier, enleve = dossier or tours.DOSSIER_CAPTURES, 0
    try:
        noms = os.listdir(dossier)
    except OSError:
        return 0
    for nom in noms:
        if nom.startswith("journal_") and nom.endswith(".txt"):
            try:
                enleve += alleger_journal(os.path.join(dossier, nom))
            except OSError:
                pass
    return enleve


def ecrire_console(texte, fichier=None):
    """Affiche ET garde la ligne dans captures/journal_bot.txt (avec l'heure) : l'interface la montre en direct."""
    print(texte)
    try:
        jour = time.strftime("%Y-%m-%d")
        if fichier is None and _jour_console[0] != jour:       # 26/12 : au lancement, puis une fois par jour
            _jour_console[0] = jour
            alleger_journaux(os.path.dirname(FICHIER_CONSOLE))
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


def commandants_vus(partage, t, abris=()):
    """Page « Mes chateaux » (31/12) : {"total", "libres", "prochain"} ; prochain : retour du premier parti (ceux qui gardent des soldats a
    l'abri, abris, reviennent au rappel : heure pas connue). None : nombre de commandants pas lu."""
    nb = getattr(partage, "nb_commandants", None)
    if not nb:
        return None
    partis = {p: v for p, v in partage.libre_a.items() if v > t and 1 <= p <= nb}
    return {"total": nb, "libres": nb - len(partis), "prochain": round(min((v for p, v in partis.items() if p not in abris), default=0)) or None}


def battement_etat(modules, debut, horloge=time.time, fichier=None, tous_les=3, compteur=None, rates=None, du_jour=None,
                   vue=None, roue=None):
    """Fonction appelee a chaque tour de l'ordonnanceur : met a jour captures/bot_etat.json (au plus toutes les 3 s)
    et l'historique des sessions (pieces et rubis gagnes) ; du_jour : bilan de la journee (bilan.py, 30/12) ;
    vue : page « Mes chateaux » (chateaux_direct.py) ; roue : page « Roue » (roue.py)."""
    dernier, connus = [float("-inf")], {}

    def lire(e, nom):
        """Etat donne par un module ; une erreur chez lui (26/12) : la derniere valeur connue, le bot continue."""
        connus[(e.nom, nom)] = e.demander(getattr(e.module, nom), connus.get((e.nom, nom)))
        return connus[(e.nom, nom)]

    def activite(e, t):
        """26/12 : ce que fait le module en ce moment : ses commandants partis, ce qu'il attend, son prochain passage."""
        a = dict(lire(e, "activite") or {}) if hasattr(e.module, "activite") else {}
        a["prochain"] = e.prochain if e.prochain > t else None
        a["repos"] = e.repos_jusqua if e.repos_jusqua > t else None
        return a

    def tous(nom, choix):
        res = {e.nom: lire(e, nom) for e in entrees_vues[0] if hasattr(e.module, nom) and choix(e)}
        return {k: v for k, v in res.items() if v is not None}
    entrees_vues = [()]

    def battre(entrees):
        entrees_vues[0] = entrees
        t = horloge()
        for c in (compteur, du_jour):
            if c is not None:
                c.sauver()
        if t - dernier[0] < tous_les:
            return
        dernier[0] = t
        pieces = next((getattr(e.module.partage, "pieces", None) for e in entrees if getattr(e.module, "partage", None)), None)
        partage = next((e.module.partage for e in entrees if getattr(e.module, "partage", None) is not None), None)
        try:
            pause = partage.fin_pause() if partage is not None else None     # 04/12 : le joueur joue : reprise prevue a...
        except Exception:
            pause = None
        if roue is not None:
            roue.sauver()
        if vue is not None:
            defense = next((e for e in entrees if hasattr(e.module, "cantos_vus") and not e.arrete), None)
            abris = {x["pos"] for l in (getattr(defense.module, "envois", None) or {}).values() for x in l} if defense else ()
            vue.sauver(lire(defense, "cantos_vus") if defense else None, commandants_vus(partage, t, abris))
        ecrire_etat({"etat": "en_marche", "pid": os.getpid(), "modules": modules, "debut": debut, "maj": t, "pieces": pieces,
                     "nb_commandants": getattr(partage, "nb_commandants", None), "verrouilles": getattr(partage, "verrouilles", None) or {},
                     "sans_commandant": [n for n in (getattr(partage, "verrouilles", None) or {}) if n not in {e.nom for e in entrees}],
                     "limite_jour": getattr(getattr(partage, "limite_jour", None), "limite", None),
                     "pause": pause, "pause_delai": getattr(partage, "delai_pause", None),
                     "achats": {e.nom: e.module.nb_achats for e in entrees if hasattr(e.module, "nb_achats")},
                     "montee": tous("progres", lambda e: e.nom not in ("evenements", "khan", "berimond", "iles", "daimyo")),
                     "evenements": tous("progres", lambda e: e.nom in ("evenements", "khan")),
                     "berimond": tous("progres", lambda e: e.nom == "berimond").get("berimond"),
                     "iles": tous("progres", lambda e: e.nom == "iles").get("iles"),
                     "daimyo": tous("progres", lambda e: e.nom == "daimyo").get("daimyo"),
                     "attaques": {e.nom: e.module.nb_attaques for e in entrees if not hasattr(e.module, "nb_achats")
                                  and not hasattr(e.module, "progres")
                                  and not hasattr(e.module, "nb_abris") and not hasattr(e.module, "nb_transferts")
                                  and not hasattr(e.module, "nb_recrutements") and not hasattr(e.module, "nb_fabrications")},
                     "attaques_royaumes": tous("attaques_par_royaume", lambda e: not hasattr(e.module, "progres")),
                     "fabrications": {e.nom: e.module.nb_fabrications for e in entrees if hasattr(e.module, "nb_fabrications")},
                     "recrutements": {e.nom: e.module.nb_recrutements for e in entrees if hasattr(e.module, "nb_recrutements")},
                     "transferts": {e.nom: e.module.nb_transferts for e in entrees if hasattr(e.module, "nb_transferts")},
                     "defense": {e.nom: [e.module.nb_detectees, e.module.nb_abris] for e in entrees if hasattr(e.module, "nb_abris")},
                     "activites": {e.nom: activite(e, t) for e in entrees if not e.arrete},
                     "non_demarres": {**(rates or {}), **(getattr(partage, "non_demarres", None) or {})},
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
    return {"reseau": bool(raisons), "raisons": raisons, "code": f.get("code"), "t": t_ferme, "texte": f.get("raison")}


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
        if hasattr(e.module, "reprendre"):
            e.module.reprendre(m0)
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
    from session import SessionBot, ArretDemande
    import connexion_bot

    async def lire_async(invite):
        return await asyncio.to_thread(input, invite)

    sortie = ecrire_console
    relancer = bool(getattr(args, "relancer_apres_coupure", False))
    probleme = tours.test_ecriture()                 # 18/12 : Windows peut bloquer l'ecriture (Documents / OneDrive)
    if probleme:
        sortie(probleme)

    def arret():
        return os.path.exists(FICHIER_ARRET)
    try:
        os.remove(FICHIER_ARRET)                     # une ancienne demande d'arret ne compte pas
    except OSError:
        pass
    debut = time.time()
    fin_voulue = debut + args.duree if args.duree else None
    eveille = None
    compteur = du_jour = vue = roue = None
    coupures = []                                    # heures des coupures suivies d'une relance
    pause_avant = None                               # attaques et soutiens a la main de la connexion precedente (PauseJoueur)
    anciennes = []                                   # modules de la connexion precedente (leurs compteurs continuent)
    modules = []
    try:
        import serveurs
        serveur = serveurs.choisi()                  # une fois pour toutes : une relance ne change jamais de serveur
        rates = {}
        prets = await preparer(args, sortie=sortie, rates=rates)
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

        def attendre_le_jeu(heure):                  # 29/12 : connexions trop rapprochees : la page dit quand le bot reessaie
            ecrire_etat({"etat": "connexion", "pid": os.getpid(), "modules": modules, "debut": debut, "maj": time.time(), "reessai": heure})

        async def une_connexion(a_lancer):
            """Une connexion au compte et les modules jusqu'a la fin -> None (fin : on s'arrete) ou le diagnostic d'une coupure
            de la connexion internet a relancer."""
            nonlocal compteur, du_jour, vue, roue, anciennes, relancer, pause_avant
            veilleur = None
            entrees = []
            # 29/12 : a l'arret, Chrome oublie le compte ; apres une coupure, il le garde (le bot revient sur le meme)
            connexion = SessionBot(sortie=sortie, bloquer_pubs=not getattr(args, "sans_bloqueur_pub", False), arret=arret, serveur=serveur,
                                   econome=bool(getattr(args, "econome", False)), compte=args.pseudo, garder=bool(coupures), prevenir=attendre_le_jeu,
                                   demander_identifiants=lambda: connexion_bot.demander_identifiants_ecran(args.pseudo))
            async with connexion as jeu:
                connexion.garder = False
                async def vivante():
                    ok = await connexion_bot._vivante(jeu)
                    if ok and relancer:                       # 26/12 : connexion ouverte mais jeu muet : le jeu est recharge
                        try:
                            muet = await connexion_bot.jeu_muet(jeu)
                        except asyncio.TimeoutError:          # Chrome lent : ce n'est pas le jeu, _vivante le verra
                            muet = False
                        if muet:
                            raise connexion_bot.PageMuette("le jeu ne repond plus a rien depuis %s"
                                                           % duree(time.time() - jeu.dernier_message))
                    return ok
                if not args.simulation:
                    import bilan
                    import sessions
                    if compteur is None:                      # une seule session, meme apres une relance
                        pseudo = str(tours.lire_config().get("pseudo") or "")
                        compteur = sessions.Compteur(debut, pseudo)
                        vue = chateaux_direct.Vue(pseudo)
                        roue = roue_richesses.Roue(pseudo, sortie)
                        du_jour = bilan.Compteur(pseudo, os.path.join(tours.DOSSIER_CAPTURES, bilan.NOM), lambda: bilan.lire_soldats(tours.FICHIER_ITEMS))
                    roue.brancher(jeu)
                    if isinstance(getattr(jeu, "ecouteurs", None), list):
                        jeu.ecouteurs.append(compteur.ecouter)     # pieces et rubis du compte a chaque changement (gcu)
                        jeu.ecouteurs.append(du_jour.ecouter)      # attaques, butin et pertes de la journee
                        jeu.ecouteurs.append(vue.ecouter)          # chateaux et armees en route (page « Mes chateaux »)
                        vue.apprendre(chateaux_direct.lire_noms(getattr(jeu, "liste_chateaux", None)))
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
                chrome_perdu = page_muette = False
                try:
                    entrees = await demarrer(jeu, a_lancer, args, sortie, lire_async)
                    if anciennes:
                        reprendre_compteurs(anciennes, entrees)
                    battre = battement_etat(modules, debut, compteur=compteur, rates=rates, du_jour=du_jour, vue=vue, roue=roue)
                    if entrees:
                        entrees[0].module.partage.signe_de_vie = lambda: battre(entrees)   # aussi pendant un long passage
                    pause = None
                    partage = next((e.module.partage for e in entrees if getattr(e.module, "partage", None) is not None), None)
                    if partage is not None and roue is not None:         # 31/12 : les modules finissent leur action et lui laissent la place
                        partage.priorites[roue_richesses.CLE] = roue_richesses.PRIORITE
                        partage.urgences[roue_richesses.CLE] = roue.urgence
                    if partage is not None and hasattr(jeu, "lire_geste") and hasattr(jeu, "rouvrir_chateau_du_joueur"):
                        # 04/12 : le joueur joue dans la fenetre du jeu (sans la pause : attaques a la main reconnues quand meme)
                        sans_pause = bool(getattr(args, "sans_pause_joueur", False))
                        delai_pause = getattr(args, "pause_joueur", PAUSE_JOUEUR) or PAUSE_JOUEUR
                        pause = PauseJoueur(jeu, partage, sortie, delai=0 if sans_pause else delai_pause)
                        pause.reprendre(pause_avant)
                        pause_avant = pause
                        await pause.demarrer()
                        continuent = [e.nom for e in entrees if e.nom in MODULES_PENDANT_PAUSE]
                        if getattr(args, "econome", False):
                            sortie("  - mode econome : pour jouer sur ce compte, arrete le bot ou decoche cette option.")
                        elif sans_pause:
                            sortie("  - pas de pause quand tu joues dans la fenetre du jeu (case de l'interface) ; tes attaques a la "
                                   "main sont reconnues.")
                        else:
                            sortie("  - tu peux jouer dans la fenetre du jeu : des ton 1er clic, les modules se mettent en pause%s et "
                                   "reprennent %s apres ton dernier clic ; tes attaques a la main sont reconnues."
                                   % (texte_continuent(continuent, entrees), duree(delai_pause)))
                    reste = None
                    if fin_voulue is not None:
                        reste = fin_voulue - time.time()
                        if reste <= 0:
                            sortie("Duree demandee atteinte : arret et deconnexion du compte.")
                            return None
                    raison = await ordonnancer(entrees, vivante=vivante, duree_max=reste, max_attaques=args.max_attaques,
                                               sortie=sortie, arret=arret, battement=battre, pause=pause,
                                               menage=MenagePage(jeu) if hasattr(jeu, "nav") else None,
                                               vue=(lambda calme: vue.passer(jeu, calme)) if vue is not None else None, roue=roue)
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
                    page_muette = isinstance(e, connexion_bot.PageMuette)
                finally:
                    if veilleur is not None:
                        veilleur.arreter()
                    sauver_etats(entrees)
                    anciennes = entrees or anciennes
                diag = await diagnostiquer_coupure(jeu, veilleur)
                if chrome_perdu and not diag["reseau"]:
                    # 04/12 : connexion du bot a Chrome fermee d'un coup alors qu'internet marche (PC sorti de veille, Chrome
                    # ferme ou plante) : on relance aussi, Chrome est rouvert et le compte reconnecte
                    diag["reseau"] = True
                    diag["chrome"] = True
                    diag["raisons"] = ["la page du jeu ne repond plus : elle va etre rouverte"] if page_muette else [
                        "connexion du bot a Chrome perdue : PC en veille, Chrome ferme ou plante ?"]
                if not diag["reseau"]:
                    sortie("\n" + coupee + ("" if coupee.startswith("ERREUR") else
                                            " (internet marche : pas une coupure de connexion, pas de relance)" if relancer else ""))
                    if diag["code"] is not None:              # 23/12 : pour reconnaitre un jour qui a ferme la connexion
                        sortie("   fermeture par le jeu a %s : code %s%s." % (
                            _heure(diag["t"]), diag["code"], " (%s)" % diag["texte"] if diag.get("texte") else ""))
                    return None
                quoi = "%s a %s (%s%s)" % (
                    "PAGE DU JEU BLOQUEE" if page_muette and diag.get("chrome") else
                    "CONNEXION A CHROME PERDUE" if diag.get("chrome") else "COUPURE DE LA CONNEXION INTERNET",
                    _heure(diag["t"]), ", ".join(diag["raisons"]), ", code %s" % diag["code"] if diag["code"] is not None else "")
                if not relancer:
                    sortie("\nSESSION COUPEE : %s. Relance automatique desactivee (case sur le tableau de bord de l'interface) : le bot "
                           "s'arrete." % quoi)
                    return None
                sortie("\n%s : les modules s'arretent ; le bot se relance tout seul des que la connexion revient (meme session, "
                       "pieces et rubis comptes ensemble)." % quoi)
                connexion.garder = True
                return diag

        a_lancer = prets
        ratees = 0                                                       # 10/12 : relances ratees de suite (internet marche)
        while True:
            try:
                coupure = await une_connexion(a_lancer)
                ratees = 0
            except (tours.T.ErreurCDP, asyncio.TimeoutError) as e:
                if not (relancer and coupures) or arret() or isinstance(e, ArretDemande):
                    if isinstance(e, asyncio.TimeoutError):
                        raise tours.T.ErreurCDP("Chrome ne repond pas (pas de reponse a temps).") from e
                    raise
                texte = str(e) or "pas de reponse de Chrome a temps"
                if isinstance(e, tours.T.ConnexionChromePerdue):          # 04/12 : Chrome perdu pendant la reconnexion
                    sortie("La reconnexion n'a pas abouti (%s) : nouvel essai." % texte)
                elif not await internet_ok():
                    sortie("La reconnexion n'a pas abouti (%s) : internet est de nouveau coupe, j'attends qu'il revienne." % texte)
                elif isinstance(e, (connexion_auto.ErreurMonde, connexion_auto.ErreurRefus)) or "refuse" in texte.lower():
                    raise                                                 # mauvais monde / mot de passe refuse : pas de nouvel essai
                else:
                    # 10/12 : internet marche mais la relance a echoue (Chrome lent, onglet du jeu qui ne repond pas) : nouvel
                    # essai au lieu d'arreter le bot, 3 fois de suite au plus
                    ratees += 1
                    if ratees > RECONNEXIONS_RATEES_MAX:
                        raise tours.T.ErreurCDP("la reconnexion a echoue %d fois de suite (%s)" % (ratees, texte)) from e
                    sortie("La reconnexion n'a pas abouti (%s) : nouvel essai dans %d s (%d/%d)."
                           % (texte, ATTENTE_RECONNEXION, ratees, RECONNEXIONS_RATEES_MAX))
                    await asyncio.sleep(ATTENTE_RECONNEXION)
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
            if not await attendre_reseau(sortie, arret, battement=battre_coupure, fin=fin_voulue,
                                         stable=CHROME_STABLE if coupure.get("chrome") else None):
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
            ecrire_etat({"etat": "connexion", "pid": os.getpid(), "modules": modules, "debut": debut, "maj": time.time(), "depuis": time.time()})
    except ArretModule as e:
        sortie("\n" + str(e))
    except ArretDemande:
        pass                                                     # deja dit pendant la connexion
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
            du_jour.sauver(fin=True)
            roue.fermer()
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
        comptes.nommer_fenetre()                       # 02/01 : plusieurs comptes : une fenetre noire chacun
        asyncio.run(principal(lire_args()))
    except KeyboardInterrupt:
        print("\nArret.")
