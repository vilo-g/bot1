#!/usr/bin/env python3
"""
forteresses.py : module d'attaque des FORTERESSES (royaumes 1 sables, 2 glacier, 3 feu).

Lancement : outils\\lancer_bot_forteresses.bat   (ou : py src\\forteresses.py)

Au PREMIER lancement, un assistant pose les questions de configuration (config.json, rubrique "forteresses") :
  [A] commandants PROPRES a ce module (ex. 1;3;4;6)   [B] royaumes (1;2;3)
  puis, POUR CHAQUE royaume : mode P (preselections) ou R (remplissage automatique), preselection de chaque vague ou cotes
  F / FF / A / AF / AFF, cheval C / F / CF, DISTANCE MAXIMALE (cases, du chateau a la forteresse).

Remplissage automatique : seulement le soldat le PLUS RAPIDE du chateau (champ speed des unites), pas d'echelles.
Les forteresses viennent DIRECTEMENT de la carte du jeu (demande gaa, comme pour les tours) : chaque forteresse y est donnee
avec son minuteur personnel (secondes avant qu'elle soit attaquable ; 0 = attaquable maintenant). Les positions des forteresses
sont fixes : la 1re lecture parcourt la carte jusqu'a la distance maximale (zones du CERCLE seulement, les plus proches du
chateau d'abord, par petits morceaux entre deux attaques : les attaques commencent pendant la lecture ; une seule fois, memorisee
dans captures/carte_forteresses.json), ensuite seules les zones qui contiennent une forteresse sont relues (toutes les 5 minutes).
Distance maximale agrandie (30/11) : la carte deja lue est gardee (minuteurs relus d'abord, en quelques secondes) et seule la
bande nouvelle est lue (ex. de 250 a 350 cases : environ la moitie des zones).
Avant chaque envoi, le bot demande `abi` au jeu (stock, niveau, minuteur) et laisse de cote une forteresse que le jeu dit pas
encore attaquable. La plus proche d'abord, tous royaumes confondus.
Reservation de commandants : si un commandant est aussi dans la liste du module tours, l'assistant propose de le garder pour les
forteresses pendant N secondes avant qu'elles soient attaquables (un par forteresse, au plus M a la fois). Pendant une lecture
complete de la carte (1re lecture, distance agrandie, lecture ratee), tous les commandants communs revenus sont gardes (au plus
M) : une forteresse trouvee pendant la lecture est attaquee tout de suite (30/11). Elle ne sert que lorsque les deux modules
tournent dans la meme session : lanceur commun, outils\\lancer_bot.bat (src/bot.py).
Options : --simulation, --max-attaques N, --duree 3h, --reconfigurer, --apprendre-cheval C|F, --avec-bonus, --oui.
"""
import argparse
import asyncio
import copy
import json
import time
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cases            # noqa: E402
import combat  # noqa: E402
import tours   # noqa: E402
from tours import (ArretModule, CibleEnAttente, PlusDeSoldats, ROYAUMES, demander, analyser_commandants,  # noqa: E402
                   analyser_mode, analyser_cotes, analyser_cheval, analyser_entier_positif,
                   analyser_oui_non, duree)

T = tours.T
RUBRIQUE = "forteresses"
FICHIER_JOURNAL = os.path.join(tours.DOSSIER_CAPTURES, "journal_forteresses.txt")
FICHIER_CARTE = os.path.join(tours.DOSSIER_CAPTURES, "carte_forteresses.json")
CARTES_GARDEES = 24                    # cartes memorisees (une par chateau de depart : plusieurs comptes, plusieurs royaumes)
ROYAUMES_FORTERESSES = (1, 2, 3)      # le royaume vert (0) n'a pas de forteresse
REFRAICHIR = 300                      # secondes entre deux relectures des minuteurs sur la carte
BIENTOT_LIBRE = 600                   # relecture du demarrage : une forteresse dont le delai garde finit dans moins de 10 min est relue d'abord
ZONES_PAR_PASSAGE = 16                # relecture des minuteurs par petits morceaux (2 lots, environ 1 s) : les autres modules ne sont pas bloques
PAR_LOT = tours.LOT_ZONES             # zones de carte demandees d'un coup, sans attendre chaque reponse (8, comme le jeu)
ZONES_LECTURE_PAR_PASSAGE = 16        # 1re lecture de la carte par morceaux de 16 zones (2 lots, environ 1 s) entre deux attaques
LECTURE_PAR_MORCEAUX = True           # False : la 1re lecture est faite en entier au demarrage, avant toute attaque (ancien mode)
PAUSE_LECTURE = 0.3                   # pause entre deux morceaux : les autres modules (tours) passent entre deux
ESSAIS_PAR_COMMANDANT = 8             # forteresses essayees au plus pour un commandant et un passage
GARDER_REFUSEE = 10                   # 27/12 : s de refus (code 95) pendant lesquelles les tours laissent encore la place a une forteresse
OUVERTURE_PROCHE = 4                  # 27/12 : s avant une attaque : les minuteurs sont relus apres elle, pas avant
CARTE_DEFAUT = object()               # "utiliser FICHIER_CARTE" (None = ne rien memoriser, pour les tests)
ESSAIS_ZONE = 3                       # une zone sans reponse est retentee a 3 lectures de suite, puis a 3 relectures, puis laissee...
OUBLI_ABANDON = 3600                  # ... pendant 1 h (26/12 ; avant : jusqu'au prochain lancement)
REPRISES_MAX = 3                      # 1re lecture incomplete : zones manquantes redemandees 3 fois, puis la carte est gardee telle quelle
RESERVE_MAX_SECONDES = 3600           # reservation des commandants : au plus 1 h avant qu'une forteresse soit attaquable


# ============================================================================== assistant de configuration
def analyser_royaumes_forteresses(texte):
    res = tours.analyser_royaumes(texte)
    if 0 in res:
        raise ValueError("Le royaume 0 (vert) n'a pas de forteresse : choisis 1 (sables), 2 (glacier) ou 3 (feu).")
    return res


def analyser_secondes_reserve(texte):
    """Secondes avant qu'une forteresse soit attaquable : entier de 1 a 3600 (chiffres seulement)."""
    t = texte.strip()
    if not (t.isascii() and t.isdigit()) or not 1 <= int(t) <= RESERVE_MAX_SECONDES:
        raise ValueError("Ecris un nombre de secondes entier entre 1 et %d (exemple : 900 = 15 minutes)." % RESERVE_MAX_SECONDES)
    return int(t)


def analyseur_reserve_max(n):
    """Nombre de commandants gardes en meme temps : entier de 1 a n (n = commandants communs aux deux modules)."""
    def analyser(texte):
        t = texte.strip()
        if not (t.isascii() and t.isdigit()) or not 1 <= int(t) <= n:
            raise ValueError("Ecris un nombre entier entre 1 et %d." % n)
        return int(t)
    return analyser


def autres_commandants(chemin=None):
    """Commandants choisis dans la configuration du module tours (liste vide s'il n'y en a pas)."""
    tout = tours.lire_config(chemin)
    rubrique = tout.get("tours") if isinstance(tout, dict) else None
    c = rubrique.get("commandants") if isinstance(rubrique, dict) else None
    return [p for p in c if isinstance(p, int) and not isinstance(p, bool) and p >= 1] if isinstance(c, list) else []


def commandants_communs(miens, autres):
    """Commandants de ce module qui sont aussi dans la liste de l'autre module (ordre de ce module)."""
    return [p for p in miens if p in set(autres or [])]


def lignes_reserve(cfg, communs, active=False):
    """Etat de la reservation au demarrage (rien a dire s'il n'y a aucun commandant commun avec un autre module).
    active : True dans le lanceur commun (les autres modules tournent dans la meme session)."""
    if not communs:
        return []
    r = cfg.get("reserve") or {}
    liste = ";".join(str(p) for p in communs)
    l = ["", "RESERVATION DES COMMANDANTS :", "  - commandants communs avec %s : %s" % ("les autres modules lances" if active else "le module tours", liste)]
    if r.get("secondes", 0) > 0:
        l.append("  - reservation : gardes %d s avant qu'une forteresse soit attaquable, %d au maximum ; pendant une lecture complete "
                 "de la carte, tous les communs revenus sont gardes (%d au maximum)" % (r["secondes"], r["max"], r["max"]))
        if active:
            l.append("  - ACTIVE : les autres modules ne prendront pas un commandant garde.")
        else:
            l.append("  - INACTIVE dans ce lancement : le module tours ne tourne pas ici. Pour les deux ensemble : outils\\lancer_bot.bat")
    else:
        l.append("  - reservation desactivee (--reconfigurer pour l'activer)")
    return l


def reserve_valide(r):
    """Reglage "reserve" : absent (= pas de reservation) ou {"secondes": 0..3600, "max": >= 1}."""
    if r is None:
        return True
    try:
        s, m = r["secondes"], r["max"]
    except (KeyError, TypeError):
        return False
    return all(isinstance(v, int) and not isinstance(v, bool) for v in (s, m)) and 0 <= s <= RESERVE_MAX_SECONDES and m >= 1


def duree_lecture(n):
    """Secondes estimees pour lire n zones de la carte (PAR_LOT a la fois)."""
    return math.ceil(n / PAR_LOT) * (T.PAUSE_ENTRE_GAA + 0.35)


def estimation_premiere_lecture(distance_max, x=None, y=None):
    """(nombre de zones de 13x13 cases, secondes) pour lire toute la carte jusqu'a distance_max cases du chateau.
    Avec la position du chateau : zones du cercle seulement (celles que le bot lit vraiment)."""
    if x is None or y is None:
        n = math.ceil((2 * distance_max + 1) / 13) ** 2
    else:
        n = len(zones_cercle(x, y, distance_max))
    return n, duree_lecture(n)


def questions_royaume(lire, sortie, kid, ancien=None):
    """Reglages d'UN royaume : mode, presets ou cotes, cheval, distance maximale -> dict."""
    ancien = ancien or {}
    b = {"echelles": False, "soldat": "rapide"}          # pas d'echelles ; soldat le plus rapide (choisi a chaque attaque)
    nom = "%d (%s)" % (kid, ROYAUMES[kid])
    sortie("")
    sortie("-" * 66)
    sortie(" REGLAGES DU ROYAUME %s" % nom.upper())
    sortie("-" * 66)
    sortie("")
    sortie("[1] MODE D'ATTAQUE - royaume %s" % nom)
    sortie("    P = preselections (celles enregistrees dans le jeu)")
    sortie("    R = remplissage automatique (soldat le plus rapide seulement, pas d'echelles)")
    b["mode"] = demander(lire, sortie, "    > ", analyser_mode)
    sortie("")
    if b["mode"] == "presets":
        sortie("[2] PRESELECTION DE CHAQUE VAGUE - royaume %s" % nom)
        sortie("    Quel numero de preselection pour chaque vague ?")
        sortie("    (si un commandant a plus de %d vagues, la preselection de la vague %d sert aussi pour les suivantes)"
               % (tours.NB_PRESELECTIONS_DEMANDEES, tours.NB_PRESELECTIONS_DEMANDEES))
        sortie("    Une vague dont la preselection n'a aucun soldat disponible est remplie avec le soldat le plus rapide,")
        sortie("    sur les memes cotes que la preselection (sans echelles).")
        b["presets"] = [demander(lire, sortie, "    Vague %d : preselection numero " % (i + 1), tours.analyser_preselection)
                        for i in range(tours.NB_PRESELECTIONS_DEMANDEES)]
    else:
        sortie("[2] COTES A REMPLIR - royaume %s" % nom)
        for ligne in tours.QUESTION_COTES:
            sortie(ligne)
        b["cotes"] = demander(lire, sortie, "    > ", analyser_cotes)
    sortie("")
    sortie("[3] CHEVAL - royaume %s" % nom)
    sortie("    C  = pieces")
    sortie("    F  = plumes")
    sortie("    CF = pieces jusqu'a une certaine distance de la forteresse, puis plumes")
    b["cheval"] = demander(lire, sortie, "    > ", analyser_cheval)
    if b["cheval"] == "CF":
        sortie("    A partir de quelle distance (en cases, du chateau a la forteresse) utiliser les plumes ?  Exemple : 100")
        b["distance_plumes"] = demander(lire, sortie, "    Distance > ", analyser_entier_positif)
    sortie("")
    sortie("[4] DISTANCE MAXIMALE - royaume %s" % nom)
    sortie("    Distance maximale (en cases, du chateau a la forteresse) : les forteresses plus loin sont ignorees.")
    sortie("    (il y a environ une forteresse tous les 20 a 40 cases ; plus la distance est grande, plus la 1re lecture de la")
    sortie("    carte est longue : environ 1 min pour 60 cases, 4 min pour 120 cases, 10 min pour 200 cases ; une seule fois)")
    anc = ancien.get("distance_max")
    b["distance_max"] = demander(lire, sortie, "    Distance maximale%s > " % (" (Entree = %s)" % anc if anc else ""),
                                 analyser_entier_positif, anc)
    if ancien.get("par_direction") and distances_valides(ancien.get("distances")):
        b["par_direction"], b["distances"] = True, dict(ancien["distances"])     # reglee dans l'interface (02/12) : gardee
        sortie("    (distance par direction activee dans l'interface : %s cases ; cette distance sert quand tu la decoches)"
               % texte_portee(portee_reglages(b)))
    if b["cheval"] == "CF" and b["distance_plumes"] > max(portee_reglages(b)):
        sortie("    ATTENTION : les plumes commencent a %s cases mais le module n'attaque pas au-dela de %s : les plumes ne"
               % (b["distance_plumes"], max(portee_reglages(b))))
        sortie("    serviront jamais.")
    sortie("")
    sortie("[5] NOMBRE DE VAGUES A REMPLIR - royaume %s" % nom)
    sortie("    1, 2 ou 3 = seulement ces vagues (les suivantes partent vides) ; 4 = toutes (avec les vagues en plus du commandant).")
    sortie("    Chaque vague remplie recoit le MAXIMUM de soldats permis par la forteresse : le soldat le plus rapide d'abord,")
    sortie("    complete par le suivant le plus rapide s'il n'y en a pas assez (l'armee va alors a la vitesse du plus lent).")
    anc = ancien.get("vagues_remplies")
    anc = anc if anc in (1, 2, 3, 4) and not isinstance(anc, bool) else None
    b["vagues_remplies"] = demander(lire, sortie, "    Vagues%s > " % (" (Entree = %s)" % anc if anc else ""), analyser_vagues, anc)
    return b


def analyser_vagues(texte):
    t = texte.strip()
    if t not in ("1", "2", "3", "4"):
        raise ValueError("Reponds 1, 2, 3 ou 4.")
    return int(t)


def question_reserve(lire, sortie, communs, ancienne):
    """Reservation des commandants communs aux deux modules -> {"secondes": n, "max": m} (secondes = 0 : pas de reservation)."""
    anc = ancienne.get("reserve") if reserve_valide(ancienne.get("reserve")) else None
    sortie("")
    sortie("[A2] RESERVATION DES COMMANDANTS COMMUNS AUX DEUX MODULES")
    sortie("    Le(s) commandant(s) %s sont aussi dans la liste du module tours." % ";".join(str(p) for p in communs))
    sortie("    Sans reservation, le module tours peut les envoyer juste avant qu'une forteresse devienne attaquable :")
    sortie("    ils seraient alors absents au moment d'attaquer.")
    sortie("    Avec la reservation, quand une forteresse devient attaquable dans moins de N secondes, le module tours ne")
    sortie("    prend plus ces commandants (un par forteresse attaquable, au plus M a la fois). Un commandant qui revient")
    sortie("    est garde tout de suite. Les autres commandants du module tours ne sont pas touches. Pendant une lecture")
    sortie("    complete de la carte (1re lecture, distance agrandie), tous les communs revenus sont gardes (au plus M).")
    sortie("    Activer la reservation ? (O/N)")
    actif = demander(lire, sortie, "    > ", analyser_oui_non, None if anc is None else anc["secondes"] > 0)
    if not actif:
        return {"secondes": 0, "max": 1}
    sortie("    Combien de secondes AVANT qu'une forteresse soit attaquable le module tours ne doit-il plus utiliser ces")
    sortie("    commandants ? (1 a %d ; exemples : 900 = 15 min, 1800 = 30 min)" % RESERVE_MAX_SECONDES)
    ds = anc["secondes"] if anc and anc["secondes"] > 0 else None
    secondes = demander(lire, sortie, "    Secondes%s > " % (" (Entree = %s)" % ds if ds else ""), analyser_secondes_reserve, ds)
    if len(communs) == 1:
        sortie("    Un seul commandant commun : 1 commandant garde au maximum.")
        return {"secondes": secondes, "max": 1}
    sortie("    Combien de commandants garder au maximum en meme temps ? (1 a %d)" % len(communs))
    dm = anc["max"] if anc and 1 <= anc["max"] <= len(communs) else None
    maximum = demander(lire, sortie, "    Maximum%s > " % (" (Entree = %s)" % dm if dm else ""), analyseur_reserve_max(len(communs)), dm)
    return {"secondes": secondes, "max": maximum}


def assistant_config(lire=None, sortie=print, ancienne=None, autres=None):
    """Pose les questions et renvoie la configuration (dict). `ancienne` : valeurs deja enregistrees (Entree les conserve).
    `autres` : commandants du module tours (lus dans config.json si absents) pour la question de reservation."""
    lire = lire or input
    ancienne = ancienne or {}
    cfg = {}
    sortie("")
    sortie("=" * 66)
    sortie(" MODULE FORTERESSES - CONFIGURATION")
    sortie(" (une seule fois ; tu pourras la refaire avec --reconfigurer)")
    sortie("=" * 66)
    sortie("")
    sortie("[A] COMMANDANTS (propres a ce module, communs a tous ses royaumes)")
    sortie("    Avec quels commandants attaquer les forteresses ? Numeros dans la liste des commandants du jeu")
    sortie("    (le 1er = 1), separes par des ';'.   Exemple : 1;3;4;6")
    sortie("    Si un commandant est aussi dans la liste du module tours, on te proposera de le reserver avant les forteresses.")
    cfg["commandants"] = demander(lire, sortie, "    > ", analyser_commandants, None)
    communs = commandants_communs(cfg["commandants"], autres_commandants() if autres is None else autres)
    cfg["reserve"] = question_reserve(lire, sortie, communs, ancienne) if communs else {"secondes": 0, "max": 1}
    sortie("")
    sortie("[B] ROYAUMES A ATTAQUER")
    sortie("    1 = sables, 2 = glacier, 3 = feu   (le vert n'a pas de forteresse)")
    sortie("    Ecris les numeros separes par des ';'.   Exemples :  3   ou   1;3   ou   1;2;3")
    sortie("    Tes chateaux / avant-postes sont lus tout seuls sur ton compte. Le bot attaque toujours la forteresse")
    sortie("    attaquable la PLUS PROCHE, tous royaumes confondus, avec le premier commandant libre.")
    sortie("    Les reglages (mode, soldats, cheval, distance maximale) te seront demandes royaume par royaume.")
    anc = [k for k in (ancienne.get("royaumes") or []) if k in ROYAUMES_FORTERESSES] or None
    cfg["royaumes"] = demander(lire, sortie, "    Royaumes%s > " % (" (Entree = %s)" % ";".join(str(k) for k in anc) if anc else ""),
                               analyser_royaumes_forteresses, anc)
    cfg["reglages"] = {}
    premier = None
    for kid in cfg["royaumes"]:
        anciens = (ancienne.get("reglages") or {}).get(str(kid)) or {}
        if premier is not None:
            sortie("")
            sortie("Royaume %d (%s) : utiliser les MEMES reglages que le royaume %d (%s) ? (O/N)"
                   % (kid, ROYAUMES[kid], premier, ROYAUMES[premier]))
            if demander(lire, sortie, "    > ", analyser_oui_non):
                cfg["reglages"][str(kid)] = copy.deepcopy(cfg["reglages"][str(premier)])
                continue
        cfg["reglages"][str(kid)] = questions_royaume(lire, sortie, kid, anciens)
        premier = kid if premier is None else premier
    cfg["chateaux"] = dict(ancienne.get("chateaux") or {})
    if ancienne.get("chateaux_manuels"):
        cfg["chateaux_manuels"] = dict(ancienne["chateaux_manuels"])
    cfg["vagues_base"] = ancienne.get("vagues_base", tours.NB_VAGUES_BASE)
    cfg["avec_bonus"] = ancienne.get("avec_bonus", False)
    cfg["niveau_min"] = 0
    return cfg


def lignes_reglages(b):
    l = []
    if b["mode"] == "presets":
        p = b["presets"]
        l.append("mode : PRESELECTIONS  (vague 1 : %d, vague 2 : %d, vague 3 : %d, vague 4 et suivantes : %d)" % tuple(p[:4]))
        l.append("si une preselection n'a aucun soldat disponible : vague remplie avec le soldat le plus rapide, memes cotes")
    elif b["mode"] == cases.MODE:
        l.append("mode : CASE PAR CASE")
        l += ["   " + x for x in cases.resume(b["grille"], tours.nom_unite)]
    else:
        l.append("mode : REMPLISSAGE AUTOMATIQUE, cotes : %s, soldat le plus rapide, sans echelles" % combat.texte_cotes(b["cotes"]))
    if b["cheval"] == "CF":
        l.append("cheval : pieces puis plumes a partir de %s cases" % b["distance_plumes"])
    else:
        l.append("cheval : %s" % ("pieces" if b["cheval"] == "C" else "plumes"))
    if b.get("par_direction") and distances_valides(b.get("distances")):
        l.append("distance maximale par direction : %s cases du chateau" % texte_portee(portee_reglages(b)))
    else:
        l.append("distance maximale : %s cases du chateau" % b["distance_max"])
    if b["mode"] == cases.MODE:
        return l
    vr = b.get("vagues_remplies", 4)
    l.append("vagues remplies : %s (maximum de soldats, le plus rapide d'abord puis les suivants)"
             % ("toutes" if vr >= 4 else "%d, les autres vides" % vr))
    p = petes_actives(b)
    if p:
        l.append("vagues pete-engin : %s (1 seul soldat, le meme que les vagues pleines, sur chaque cote choisi)"
                 % ", ".join("4 et suivantes" if n == 4 else str(n) for n in p))
    return l


def petes_actives(b):
    """07/12 : vagues pete-engin qui servent (remplissage automatique, parmi les vagues remplies)."""
    p = b.get("petes")
    if b.get("mode") != "auto" or not isinstance(p, list):
        return []
    vr = b.get("vagues_remplies", 4)
    return sorted(n for n in set(p) if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= min(vr, 4))


def petes_valides(b):
    """Reglage "petes" : liste de numeros 1 a 4 sans doublon ; il doit rester au moins une vague pleine."""
    p = b.get("petes", [])
    if not isinstance(p, list) or len(set(p)) != len(p) or not all(
            isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 4 for n in p):
        return False
    return len(petes_actives(b)) < min(b.get("vagues_remplies", 4), 4)


def resume_config(cfg):
    l = ["commandants (propres au module forteresses) : " + ";".join(str(c) for c in cfg["commandants"])]
    l.append("royaumes : %s (forteresse la plus proche attaquee en premier)" % ", ".join("%d (%s)" % (k, ROYAUMES[k]) for k in cfg["royaumes"]))
    for kid in cfg["royaumes"]:
        l.append("ROYAUME %d (%s) :" % (kid, ROYAUMES[kid]))
        l += ["    " + x for x in lignes_reglages(cfg["reglages"][str(kid)])]
    l.append("forteresses lues directement sur la carte du jeu (minuteur personnel de chaque forteresse)")
    r = cfg.get("reserve") or {}
    communs = commandants_communs(cfg["commandants"], autres_commandants())
    if r.get("secondes", 0) > 0:
        l.append("reservation des commandants communs avec le module tours (%s) : gardes %d s avant qu'une forteresse soit "
                 "attaquable, %d au maximum" % (";".join(str(p) for p in communs) or "aucun pour l'instant", r["secondes"], r["max"]))
    elif communs:
        l.append("reservation des commandants communs avec le module tours (%s) : NON" % ";".join(str(p) for p in communs))
    return l


def reglages_valides(b):
    try:
        if b["mode"] not in ("auto", "presets", cases.MODE) or b["distance_max"] <= 0:
            return False
        if b["mode"] == cases.MODE and not cases.valide(b.get("grille"), tours.IDS_UNITES_FORTERESSES, cases.ENGINS_TOURS):
            return False
        if b.get("par_direction") and not distances_valides(b.get("distances")):
            return False
        if "vagues_remplies" in b and (b["vagues_remplies"] not in (1, 2, 3, 4) or isinstance(b["vagues_remplies"], bool)):
            return False
        if "petes" in b and not petes_valides(b):
            return False
        if b["mode"] == "auto" and b["cotes"] not in combat.COTES:
            return False
        if b["mode"] == "presets" and not tours.preselections_valides(b["presets"]):
            return False
        return b["cheval"] in ("C", "F", "CF") and not (b["cheval"] == "CF" and not b.get("distance_plumes"))
    except (KeyError, TypeError):
        return False


def config_valide(cfg):
    try:
        if not tours.commandants_valides(cfg["commandants"]) or not cfg["royaumes"] or len(set(cfg["royaumes"])) != len(cfg["royaumes"]):
            return False
        if not reserve_valide(cfg.get("reserve")):
            return False
        if not all(k in ROYAUMES_FORTERESSES for k in cfg["royaumes"]):
            return False
        return all(reglages_valides(cfg["reglages"].get(str(k))) for k in cfg["royaumes"])
    except (KeyError, TypeError, AttributeError):
        return False


# ============================================================================== la carte
def forteresse_libre(e):
    """Entree de la carte [11, x, y, -1, niveau, minuteur, ...] -> (x, y, niveau, minuteur en secondes) si c'est une forteresse
    sans proprietaire, sinon None. Un minuteur illisible compte pour 0 : c'est `abi` qui tranchera avant l'envoi."""
    if not (isinstance(e, list) and len(e) >= 6 and e[0] == 11 and e[3] == -1):
        return None
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in e[1:3]):
        return None
    niveau = e[4] if isinstance(e[4], int) and not isinstance(e[4], bool) else 0
    minuteur = e[5] if isinstance(e[5], (int, float)) and not isinstance(e[5], bool) and e[5] > 0 else 0
    return e[1], e[2], niveau, minuteur


# ============================================================================== resultat a l'arrivee (01/12)
DELAI_AUTRES_JOUEURS = 86400          # delai d'une forteresse battue pour les joueurs qui ne l'ont pas battue (1 jour)
MARGE_DELAI = 600                     # au-dela de 1 jour + 10 min, le delai lu est le delai personnel (5 jours) : c'est nous qui l'avons battue


def delai_forteresse(sa):
    """Minuteur (secondes) de la forteresse dans le message cat (SA = [11, x, y, -1, niveau, minuteur, ...]) ; 0 si illisible."""
    m = sa[5] if isinstance(sa, list) and len(sa) >= 6 else 0
    return m if isinstance(m, (int, float)) and not isinstance(m, bool) and m > 0 else 0


def issue_combat(sa, avant=None, apres=None):
    """Que s'est-il passe a l'arrivee sur la forteresse ? (message cat)
    - avant / apres = (identifiant, victoires, defaites) du commandant au depart (adi) et a l'arrivee (cat, champ UM.L) :
      le jeu ajoute 1 victoire ou 1 defaite a chaque vrai combat. Rien de change : l'armee n'a pas combattu, la forteresse
      venait d'etre battue par un autre joueur (pas de rubis).
    - sinon (commandant inconnu, ex. lancement precedent) : le minuteur. Plus de 1 jour (120 h) = notre delai personnel,
      donc c'est nous qui l'avons battue ; moins de 1 jour (23 h 5x) = delai laisse par la victoire d'un autre joueur
      quelques minutes avant ; 0 = toujours attaquable, combat perdu.
    -> "gagne", "perdu", "sans_combat", ou None (pas une forteresse libre)."""
    if not (isinstance(sa, list) and len(sa) >= 6 and sa[0] == 11 and sa[3] == -1):
        return None
    if avant and apres and avant[0] == apres[0]:
        if apres[1] > avant[1]:
            return "gagne"
        if apres[2] > avant[2]:
            return "perdu"
        return "sans_combat"
    minu = delai_forteresse(sa)
    if minu > DELAI_AUTRES_JOUEURS + MARGE_DELAI:
        return "gagne"
    return "sans_combat" if minu > 0 else "perdu"


def dans_carre(carre, x, y):
    return carre[0] <= x <= carre[2] and carre[1] <= y <= carre[3]


def distance_zone(carre, x, y):
    """Distance (cases) entre le chateau (x, y) et la case de la zone la plus proche de lui (0 si le chateau est dedans)."""
    return math.hypot(max(carre[0] - x, 0, x - carre[2]), max(carre[1] - y, 0, y - carre[3]))


def distance_zone_loin(carre, x, y):
    """Distance (cases) entre le chateau (x, y) et la case de la zone la plus eloignee de lui."""
    return math.hypot(max(abs(carre[0] - x), abs(carre[2] - x)), max(abs(carre[1] - y), abs(carre[3] - y)))


def chevauche(a, b):
    """True si les zones a et b (x1, y1, x2, y2, bornes incluses) ont au moins une case en commun."""
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def zones_cercle(x, y, distance_max):
    """Zones de 13x13 cases qui touchent le CERCLE de rayon distance_max autour du chateau (les coins du carre ne peuvent
    contenir aucune forteresse a portee : environ 20 % de zones en moins), la plus proche du chateau d'abord."""
    return zones_portee(x, y, (distance_max,) * 4)


# ============================================================================== distance par direction (02/12)
# La carte est coupee en 4 quarts par une ligne verticale et une ligne horizontale qui passent par le chateau ; chaque quart a
# sa distance maximale. Sur la carte du jeu, y grandit vers le BAS (haut = y plus petit que celui du chateau). Option decochee :
# les 4 distances valent la distance maximale (le cercle habituel, exactement comme avant).
QUARTS = ("hg", "hd", "bg", "bd")
NOMS_QUARTS = {"hg": "haut gauche", "hd": "haut droite", "bg": "bas gauche", "bd": "bas droite"}
DISTANCE_MAX_REGLAGE = 500


def distances_valides(q):
    """Reglage "distances" : {"hg": n, "hd": n, "bg": n, "bd": n}, entiers de 1 a 500."""
    return isinstance(q, dict) and all(isinstance(q.get(k), int) and not isinstance(q.get(k), bool)
                                       and 1 <= q[k] <= DISTANCE_MAX_REGLAGE for k in QUARTS)


def portee_reglages(b):
    """(haut gauche, haut droite, bas gauche, bas droite) : distance maximale de chaque quart. Option "par_direction"
    decochee (ou distances illisibles) : les 4 = distance_max."""
    if b.get("par_direction") and distances_valides(b.get("distances")):
        return tuple(b["distances"][k] for k in QUARTS)
    return (b["distance_max"],) * 4


def en_portee(p):
    """Portee lue dans un fichier ou un reglage : entier (cercle) ou 4 entiers -> tuple de 4 ; 0 / None / illisible -> None."""
    if isinstance(p, (list, tuple)) and len(p) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p):
        return tuple(int(v) for v in p) if max(p) > 0 else None
    if isinstance(p, (int, float)) and not isinstance(p, bool) and p > 0:
        return (int(p),) * 4
    return None


def indice_quart(cx, cy, x, y):
    """0 haut gauche, 1 haut droite, 2 bas gauche, 3 bas droite (la case du chateau compte en bas a droite)."""
    return (0 if y < cy else 2) + (0 if x < cx else 1)


def quart(cx, cy, x, y):
    return QUARTS[indice_quart(cx, cy, x, y)]


def dans_portee(portee, cx, cy, x, y):
    """True si (x, y) est a moins de la distance maximale de SON quart."""
    return math.hypot(x - cx, y - cy) <= portee[indice_quart(cx, cy, x, y)]


def morceaux_quarts(carre, cx, cy):
    """[(indice du quart, partie de la zone dans ce quart)] : une zone a cheval sur les lignes est coupee en 2 ou 4."""
    x1, y1, x2, y2 = carre
    res = []
    for iy, (ya, yb) in enumerate(((y1, min(y2, cy - 1)), (max(y1, cy), y2))):
        for ix, (xa, xb) in enumerate(((x1, min(x2, cx - 1)), (max(x1, cx), x2))):
            if xa <= xb and ya <= yb:
                res.append((2 * iy + ix, (xa, ya, xb, yb)))
    return res


def zone_touche(carre, cx, cy, portee):
    """True si au moins une case de la zone est dans la portee (meme regle que le cercle quand les 4 distances sont egales)."""
    return any(distance_zone(z, cx, cy) <= portee[i] for i, z in morceaux_quarts(carre, cx, cy))


def zone_nouvelle(carre, cx, cy, lue, voulue):
    """True si la zone contient des cases dans la portee voulue mais pas dans celle deja lue (bande nouvelle, a lire). Un quart
    dont la distance n'a pas grandi n'oblige a relire aucune zone. Cercle : meme regle qu'avant (zone qui depasse l'ancien cercle)."""
    return any(voulue[i] > lue[i] and distance_zone(z, cx, cy) <= voulue[i] and distance_zone_loin(z, cx, cy) > lue[i]
               for i, z in morceaux_quarts(carre, cx, cy))


def couvre(lue, voulue):
    """True si la carte lue jusqu'a `lue` (4 distances) couvre la portee voulue dans les 4 quarts."""
    return bool(lue) and all(a >= b for a, b in zip(lue, voulue))


def zones_portee(x, y, portee):
    """Zones de 13x13 cases qui touchent la portee (un quart de cercle par quart de carte), la plus proche du chateau d'abord.
    Grille posee comme avant (T.carres, rayon = la plus grande des 4 distances)."""
    zs = [c for c in T.carres(x, y, max(portee)) if zone_touche(c, x, y, portee)]
    zs.sort(key=lambda c: (distance_zone(c, x, y), math.hypot((c[0] + c[2]) / 2 - x, (c[1] + c[3]) / 2 - y)))
    return zs


def texte_portee(p):
    """'350' (cercle) ou '(haut gauche 300, haut droite 250, bas gauche 200, bas droite 200)' ; suivi de ' cases' par l'appelant."""
    if len(set(p)) == 1:
        return "%d" % p[0]
    return "(" + ", ".join("%s %d" % (NOMS_QUARTS[k], v) for k, v in zip(QUARTS, p)) + ")"


# ============================================================================== le module
class ModuleForteresses(tours.ModuleTours):
    """Meme boucle que le module tours (commandants, retours `cat`, cheval, presets), mais : cibles lues sur la carte (type 11,
    minuteur personnel), demande `abi`, soldat le plus rapide, pas d'echelles, forteresse reattaquable 3 h apres l'arrivee."""
    CMD_INFO = "abi"
    NOM_CIBLE = "forteresse"
    NOM_MODULE = "FORTERESSES"
    ATTENTE_APRES_ATTAQUE = 10800 + 30    # 3 h de delai personnel apres l'arrivee (+ 30 s de marge), comme l'ancien bot
    TYPES_CIBLES = (11,)                  # attaque lancee a la main sur une forteresse : voir cible_du_joueur (04/12)

    def __init__(self, jeu, cfg, sources, effets=None, appris=None, unites=None, journal=tours.JOURNAL_DEFAUT,
                 fichier_carte=CARTE_DEFAUT, communs=None, **kw):
        super().__init__(jeu, cfg, sources, effets, appris,
                         journal=FICHIER_JOURNAL if journal is tours.JOURNAL_DEFAUT else journal, **kw)
        self.unites = unites if unites is not None else {}
        self.communs = list(communs or [])      # commandants de ce module qui sont aussi dans la liste d'un autre module
        self._gardes_vus = ()                   # derniers commandants gardes (pour n'afficher que les changements)
        self.gagnees = {}                       # royaume -> vrais combats gagnes (ceux qui rapportent des rubis ; 01/12)
        self.perdues = {}                       # royaume -> vrais combats perdus (forteresse toujours attaquable)
        self.sans_combat = {}                   # royaume -> arrivees sans combat (deja battue par un autre joueur : pas de rubis)
        self.quarts = {}                        # (royaume, quart, "att"/"rubis"/"sans"/"perdus") -> nombre (taux de reussite par quart, 02/12)
        self._gardes_lecture = False            # ... et s'ils l'etaient pour la lecture de la carte
        self.fichier_carte = FICHIER_CARTE if fichier_carte is CARTE_DEFAUT else fichier_carte
        self.carte = {}              # royaume -> {(x, y): niveau} : positions connues (elles ne bougent pas)
        self.lu_jusqua = {}          # royaume -> portee (4 distances : hg, hd, bg, bd) jusqu'a laquelle la carte a ete lue en entier
        self.manquantes = {}         # royaume -> {zone: relectures deja ratees} : zones que le jeu n'a pas voulu donner
        self.fins = {}               # 04/12 : royaume -> {(x, y): heure de fin du delai lu sur la carte} (toutes les zones lues)
        self._longues_ecrites = {}   # royaume -> derniere liste "longues" ecrite dans le fichier de la carte
        self.abandonnees = {}        # royaume -> {zone} : zones qui ne repondent jamais (plus relues pendant OUBLI_ABANDON s)
        self._oubli_t = None         # instant ou elles seront redemandees
        self._reste = {}             # 26/12 : royaume -> 1re lecture incomplete (voir _finir_lecture) : seules ses zones manquantes sont relues
        self.raison = ""             # pourquoi la derniere zone n'a pas ete lue
        self.fort = {}               # (royaume, x, y) -> {"niveau": n, "dispo": instant ou elle est attaquable}
        self.releve_t = None         # instant de la derniere lecture des minuteurs
        self._a_relire = []          # [(royaume, zone)] : relecture des minuteurs en cours, quelques zones par passage
        self._releve_initiale = False  # minuteurs des positions memorisees en cours de relecture (demarrage)
        self._ignorees_dites = set()   # zones laissees de cote deja dites
        self._pressees = set()       # 23/12 : zones de cette relecture ou une forteresse est peut-etre libre (relues d'abord)
        self._lecture = {}           # royaume -> 1re lecture de la carte EN COURS (par morceaux, entre deux attaques)

    # ---------------------------------------------------------------- construction (soldat le plus rapide, zone forteresse)
    def _construire(self, adi, pos, tour, kid, chateau):
        ai = (adi.get("gaa") or {}).get("AI")
        if isinstance(ai, list) and len(ai) >= 6:
            if ai[0] != 11:
                raise CibleEnAttente(1800, "ce n'est pas une forteresse (type %s)" % ai[0])
            if isinstance(ai[5], (int, float)) and ai[5] > 0:
                raise CibleEnAttente(int(ai[5]), "le jeu dit qu'elle n'est pas encore attaquable (encore %s)" % duree(ai[5]))
        stock = combat.inventaire_depuis_adi(adi.get("gui", {}).get("I", []))
        ordre = combat.soldats_par_vitesse(stock, self.unites, kid)
        if not ordre:
            raise PlusDeSoldats("Plus aucun soldat offensif autorise dans le royaume %s." % kid)
        bloc = tours.cfg_royaume(self.cfg, kid)
        # le plus rapide d'abord ; s'il n'y en a pas assez, complete par le suivant le plus rapide (le maximum permis)
        bloc.update(soldat=ordre[0], soldats_ordre=ordre, echelles=False,
                    vagues_base=combat.vagues_de_base(bloc.get("vagues_base", tours.NB_VAGUES_BASE), self.niveau_joueur))
        return tours.construire_attaque(bloc, adi, pos, ai if isinstance(ai, list) and len(ai) >= 5 else tour, kid, chateau,
                                        self.effets, self._chevaux(kid), cheval_inconnu_ok=self.simulation, presets=self.presets,
                                        fiches_outils=self.fiches_outils, zone=combat.ZONE_FORTERESSE, unites=self.unites,
                                        sans_bonus=pos in self.cases_sans_bonus)

    def _verifier_stock(self):
        if not self._royaumes_avec_stock():
            if self._soldats_en_route():                 # des soldats reviennent d'attaque : le module attend leur retour
                t = self.horloge()
                retour = min(v for v in self.libre_a.values() if v > t)
                self._attente_msg("sans-soldats", "Plus de soldats disponibles pour l'instant : le module attend le retour des "
                                  "soldats partis en attaque (premier retour dans %s)." % duree(retour - t))
                return self._attente_stock()
            self.attend_soldats = True
            self._attente_msg("aucun-soldat", "Plus aucun soldat offensif utilisable dans le chateau de depart d'aucun des royaumes "
                              "choisis : le module attend et repart des qu'il y en a.", 3600)      # 26/12 (avant : arret du module)
            return self._attente_stock()
        return None

    def _portee(self, kid):
        """(haut gauche, haut droite, bas gauche, bas droite) : distance maximale de chaque quart du royaume (02/12)."""
        return portee_reglages(self._reglages(kid))

    def _dans_portee(self, kid, x, y):
        src = self.sources[kid]
        return dans_portee(self._portee(kid), src["x"], src["y"], x, y)

    def _royaumes_carte(self):
        """Royaumes dont la carte est lue : tous ceux choisis, meme sans soldats pour le moment (sauf attaque en cours)."""
        bloques = getattr(self.partage, "royaumes_bloques", None) or ()
        return [k for k in self.cfg["royaumes"] if k not in bloques]

    # ---------------------------------------------------------------- carte memorisee (positions seulement)
    @staticmethod
    def cle_carte(kid, src):
        """Une carte memorisee PAR CHATEAU de depart (royaume + position) : changer de compte ne refait pas le scan complet."""
        return "%d:%d:%d" % (kid, src["x"], src["y"])

    def _charger_carte(self):
        if not self.fichier_carte:
            return
        try:
            with open(self.fichier_carte, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict):
            return
        for kid in self.cfg["royaumes"]:
            try:
                src = self.sources[kid]
                b = d.get(self.cle_carte(kid, src)) or d.get(str(kid))      # ancien fichier : une carte par royaume
                if not b or b["chateau"] != [src["x"], src["y"]]:
                    continue
                lue = en_portee(b.get("portee")) or en_portee(b["rayon"])     # "portee" : 4 distances (02/12) ; avant : un cercle
                if lue and (couvre(lue, self._portee(kid)) or LECTURE_PAR_MORCEAUX):
                    # carte plus petite que la distance choisie (distance agrandie, 30/11) : gardee jusqu'a sa portee, et seule
                    # la bande nouvelle sera lue (releve -> _demarrer_lecture(kid, depuis=portee lue))
                    self.carte[kid] = {(int(x), int(y)): int(n) for x, y, n in b["forteresses"]}
                    self.lu_jusqua[kid] = lue
                    self.manquantes[kid] = {tuple(int(v) for v in z): 0 for z in b.get("manquantes", []) if len(z) == 4}
                    # 23/12 : fins de delai deja lues (ancien fichier : seulement les longs delais) : elles disent quelles
                    # forteresses relire d'abord (_ranger_relecture) ; la relecture les remplace
                    self.fins[kid] = {(int(x), int(y)): int(f) for x, y, f in b.get("fins") or b.get("longues") or []
                                      if (int(x), int(y)) in self.carte[kid]}
            except (KeyError, TypeError, ValueError, AttributeError):
                continue

    def _sauver_carte(self):
        if not self.fichier_carte:
            return
        try:
            with open(self.fichier_carte, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except (OSError, ValueError):
            d = {}
        for k in [k for k in d if ":" not in k]:           # ancien format (une carte par royaume) : converti
            b = d.pop(k)
            try:
                d.setdefault("%s:%d:%d" % (k, b["chateau"][0], b["chateau"][1]), b)
            except (KeyError, TypeError, IndexError):
                pass
        for kid in self.lu_jusqua:
            src = self.sources[kid]
            lue = self.lu_jusqua[kid]
            longues = self._longues(kid)
            self._longues_ecrites[kid] = longues
            d[self.cle_carte(kid, src)] = {"chateau": [src["x"], src["y"]], "rayon": min(lue), "portee": list(lue), "maj": int(time.time()),
                                           "forteresses": [[x, y, n] for (x, y), n in sorted(self.carte.get(kid, {}).items())],
                                           "manquantes": [list(z) for z in sorted(self.manquantes.get(kid, {}))],
                                           "longues": longues, "fins": self._fins_fichier(kid)}
        if len(d) > CARTES_GARDEES:                         # on garde les cartes les plus recentes
            for k in sorted(d, key=lambda k: (d[k].get("maj", 0) if isinstance(d[k], dict) else 0))[:len(d) - CARTES_GARDEES]:
                del d[k]
        try:
            os.makedirs(os.path.dirname(self.fichier_carte), exist_ok=True)
            tmp = self.fichier_carte + ".tmp"            # (l'interface lit ce fichier : jamais a moitie ecrit)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, self.fichier_carte)
        except OSError:
            pass

    def _longues(self, kid):
        """04/12 : forteresses du royaume dont le delai lu sur la carte depasse 24 h (battues par toi ces derniers jours) :
        [[x, y, heure de fin], ...] pour la carte de l'interface (elle change leur couleur tant que le delai depasse 24 h)."""
        t = self.horloge()
        return [[x, y, int(f)] for (x, y), f in sorted(self.fins.get(kid, {}).items()) if f - t > DELAI_AUTRES_JOUEURS + MARGE_DELAI]

    def _fins_fichier(self, kid):
        """[[x, y, heure de fin du delai], ...] de toutes les forteresses lues du royaume (23/12)."""
        return [[x, y, int(f)] for (x, y), f in sorted(self.fins.get(kid, {}).items())]

    def _sauver_delais(self, tout=False):
        """Apres une relecture des zones : met a jour la liste des longs delais dans le fichier de la carte (seulement si elle
        a change ; les positions et le reste du fichier ne bougent pas). tout : relecture finie, toutes les fins de delai sont
        ecrites (toutes les 5 min) : au prochain demarrage, le bot sait lesquelles sont peut-etre libres."""
        if not self.fichier_carte:
            return
        nouvelles = {kid: self._longues(kid) for kid in self.lu_jusqua}

        def pareil(a, b):                                # (fin relue a la seconde pres : pas une vraie difference)
            return a is not None and len(a) == len(b) and all(x[:2] == y[:2] and abs(x[2] - y[2]) <= 60 for x, y in zip(a, b))
        if not tout and all(pareil(self._longues_ecrites.get(kid), v) for kid, v in nouvelles.items()):
            return
        try:
            with open(self.fichier_carte, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict):
            return
        change = False
        for kid, longues in nouvelles.items():
            b = d.get(self.cle_carte(kid, self.sources[kid]))
            if isinstance(b, dict):
                b["longues"] = longues
                b["fins"] = self._fins_fichier(kid)
                b["delais_maj"] = int(time.time())
                change = True
            self._longues_ecrites[kid] = longues
        if change:
            try:
                tmp = self.fichier_carte + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(d, f)
                os.replace(tmp, self.fichier_carte)
            except OSError:
                pass

    # ---------------------------------------------------------------- lecture de la carte (gaa)
    async def _lire_carres(self, kid, carres, delai=10):
        """Plusieurs zones demandees par lots (voir _demander_zones dans tours.py) -> {zone: forteresses libres
        [(x, y, niveau, minuteur)] ou None si pas lue (raison dans self.raisons[zone])}."""
        return {c: None if ai is None else [f for f in (forteresse_libre(e) for e in ai) if f]
                for c, ai in (await self._demander_zones(kid, carres, delai)).items()}

    async def _lire_carre(self, kid, carre, delai=10):
        """Une seule zone -> forteresses libres, ou None (raison dans self.raison)."""
        fs = (await self._lire_carres(kid, [carre], delai))[carre]
        if fs is None:
            self.raison = self.raisons.get(carre, "?")
        return fs

    async def _lire_royaume(self, kid, complet):
        """Lit la carte du royaume : en entier (toutes les zones jusqu'a la distance maximale) ou seulement les zones qui
        contiennent une forteresse connue (+ les zones deja ratees). Une zone sans reponse est retentee 2 fois de suite.
        Renvoie {(x, y): (niveau, minuteur, instant de lecture)}, [zones toujours sans reponse], nombre de zones lues, {zone: raison}."""
        src = self.sources[kid]
        carres = zones_portee(src["x"], src["y"], self._portee(kid))
        if not complet:
            connues, rates, laissees = self.carte.get(kid, {}), self.manquantes.get(kid, {}), self.abandonnees.get(kid, ())
            carres = [c for c in carres if c not in laissees and (c in rates or any(dans_carre(c, x, y) for (x, y) in connues))]
        vues, echecs, raisons, prochain = {}, [], {}, 0.25

        def noter(c, fs):
            for (x, y, niv, minu) in fs:
                vues[(x, y)] = (niv, minu, self._heure_ouverture((kid, x, y), c, minu) - minu)

        for i in range(0, len(carres), PAR_LOT):
            lu = await self._lire_carres(kid, carres[i:i + PAR_LOT])
            for c, fs in lu.items():
                if fs is None:
                    echecs.append(c)
                    raisons[c] = self.raisons.get(c, "?")
                else:
                    noter(c, fs)
            fait = min(i + PAR_LOT, len(carres))
            if complet and len(carres) >= 40 and fait / len(carres) >= prochain and fait < len(carres):
                self._noter("   ... %d %% de la carte du royaume %d (%s) lue, %d forteresse(s) trouvee(s)."
                            % (round(100 * fait / len(carres)), kid, ROYAUMES[kid], len(vues)))
                while prochain <= fait / len(carres):
                    prochain += 0.25
        for _ in range(2):                                  # zones sans reponse : on les retente tout de suite, 2 fois
            if not echecs:
                break
            await self.dormir(1)
            encore = []
            for c, fs in (await self._lire_carres(kid, echecs, delai=6)).items():
                if fs is None:
                    encore.append(c)
                    raisons[c] = self.raisons.get(c, "?")
                else:
                    noter(c, fs)
            echecs = encore
        return vues, echecs, len(carres), raisons

    async def releve(self):
        """Lit (ou relit) les minuteurs des forteresses de tous les royaumes actifs et met a jour self.fort."""
        lus = set()
        nouveau = {}
        gardees = []
        for kid in self._royaumes_carte():
            src, portee = self.sources[kid], self._portee(kid)
            nom = "royaume %d (%s)" % (kid, ROYAUMES[kid])
            if kid in self._lecture:
                continue                                # 1re lecture deja en cours (par morceaux)
            complet = kid not in self.carte or not couvre(self.lu_jusqua.get(kid), portee)
            if complet:
                depuis = (self.lu_jusqua.get(kid) or 0) if kid in self.carte else 0
                self._demarrer_lecture(kid, depuis)      # lue par morceaux entre deux attaques : les attaques commencent tout de suite
                if depuis and LECTURE_PAR_MORCEAUX:
                    # distance agrandie : les forteresses deja connues (jusqu'a `depuis` cases) restent attaquables ; leurs
                    # minuteurs sont relus d'abord (quelques secondes, prioritaire), la bande nouvelle ensuite
                    bande = set(self._lecture[kid]["liste"])
                    connues = self.carte.get(kid, {})
                    zones = [(kid, c) for c in zones_portee(src["x"], src["y"], portee)
                             if c not in bande and any(dans_carre(c, x, y) for (x, y) in connues)]
                    self._a_relire += zones
                    self._releve_initiale = self._releve_initiale or bool(zones)
                continue
            if LECTURE_PAR_MORCEAUX and self.releve_t is None:
                # demarrage avec les positions memorisees : les minuteurs sont relus a cote (par lots, quelques secondes),
                # sans bloquer le demarrage des autres modules
                connues, rates = self.carte.get(kid, {}), self.manquantes.get(kid, {})
                laissees = self.abandonnees.get(kid, ())
                self._a_relire += [(kid, c) for c in zones_portee(src["x"], src["y"], portee)
                                   if c not in laissees and (c in rates or any(dans_carre(c, x, y) for (x, y) in connues))]
                self._releve_initiale = True
                continue
            vues, echecs, nb_zones, raisons = await self._lire_royaume(kid, False)
            rates = self.manquantes.setdefault(kid, {})
            laissees = self.abandonnees.setdefault(kid, set())
            for z in echecs[:3]:
                self._noter("   zone x %d a %d, y %d a %d sans reponse apres 3 essais : %s" % (z[0], z[2], z[1], z[3], raisons.get(z, "?")))
            if echecs:
                self._noter("   %s : %d zone(s) sur %d sans reponse du jeu." % (nom, len(echecs), nb_zones))
            if not vues and self.carte.get(kid) and not echecs:
                self.carte.pop(kid, None)           # plus rien aux positions memorisees : on relit toute la carte (par morceaux)
                self.lu_jusqua.pop(kid, None)
                self._demarrer_lecture(kid)
            else:
                for pos, v in vues.items():
                    self.carte.setdefault(kid, {})[pos] = v[0]
                for z in list(rates):                  # zones ratees : lue = oubliee ; encore ratee = on compte, puis on abandonne
                    if z not in echecs:
                        del rates[z]
                    else:
                        rates[z] += 1
                        if rates[z] >= ESSAIS_ZONE:
                            del rates[z]
                            laissees.add(z)
                            self._noter("   %s : la zone x %d a %d, y %d a %d ne repond jamais : elle est ignoree." % (nom, z[0], z[2], z[1], z[3]))
                for z in echecs:
                    if z not in laissees:
                        rates.setdefault(z, 1)
            lus.add(kid)
            for (x, y), (niv, minu, t) in vues.items():
                if dans_portee(portee, src["x"], src["y"], x, y):
                    nouveau[(kid, x, y)] = {"niveau": niv, "dispo": t + minu}
            # une forteresse dans une zone qui n'a pas repondu garde sa derniere valeur connue (le minuteur est une heure absolue)
            non_lues = set(echecs) | laissees
            gardees += [k for k in self.fort if k[0] == kid and any(dans_carre(z, k[1], k[2]) for z in non_lues)]
        anciens = self.fort
        self.fort = {k: v for k, v in anciens.items() if k[0] not in lus}
        self.fort.update(nouveau)
        for k in gardees:
            if k not in self.fort:
                self.fort[k] = anciens[k]
        self.releve_t = self.horloge()
        if self._releve_initiale and self._a_relire:
            self._ranger_relecture()
        if not LECTURE_PAR_MORCEAUX:
            await self.finir_lecture()               # ancien mode : la 1re lecture d'un coup

    def _ranger_relecture(self):
        """Ordre de la relecture du demarrage (23/12), d'apres les fins de delai gardees dans le fichier de la carte. D'abord les
        zones (self._pressees) ou une forteresse est peut-etre libre : celles dont le delai finit le plus pres de maintenant
        (liberee depuis peu = le plus de chances qu'aucun joueur ne l'ait deja prise), puis celles dont la fin n'est pas connue.
        Ensuite toutes les autres : leur delai court encore, les autres modules n'ont pas a attendre leur relecture."""
        t = self.horloge()
        contenu = {}                                     # (royaume, zone) -> fins de delai de ses forteresses (None : pas connue)
        coins = {}                                       # royaume -> {coin de la zone: zone} (zones de 13x13 posees en grille)
        for kid, c in self._a_relire:
            coins.setdefault(kid, {})[(c[0], c[1])] = c
        for kid, grille in coins.items():
            fins, decalages = self.fins.get(kid, {}), {(a % 13, b % 13) for a, b in grille}
            for x, y in self.carte.get(kid, {}):
                for dx, dy in decalages:
                    z = grille.get((x - (x - dx) % 13, y - (y - dy) % 13))
                    if z is not None:
                        contenu.setdefault((kid, z), []).append(fins.get((x, y)))
        files, autres = {}, []
        for rang, (kid, c) in enumerate(self._a_relire):
            fins = contenu.get((kid, c), [])
            libres = [abs(t - f) for f in fins if f is not None and f <= t + BIENTOT_LIBRE]
            if libres:
                files.setdefault(kid, []).append((0, min(libres), rang, c))
            elif None in fins:
                files.setdefault(kid, []).append((1, 0, rang, c))
            else:
                autres.append((kid, c))
        res = []
        for f in files.values():
            f.sort()
        while any(files.values()):                       # par lots d'un meme royaume (une demande = un royaume)
            kid = min((k for k in files if files[k]), key=lambda k: files[k][0])
            res += [(kid, c) for _, _, _, c in files[kid][:PAR_LOT]]
            del files[kid][:PAR_LOT]
        self._pressees = set(res)
        self._a_relire = res + autres

    def relecture_demarrage(self):
        """True pendant la relecture du demarrage : les tours attaquent entre deux morceaux (Partage.a_laisser_passer, 23/12)."""
        return self._minuteurs_en_cours() and not self.partage.limite_atteinte()

    def _minuteurs_en_cours(self):
        """Relecture du demarrage a continuer maintenant (carte muette : elle attend, les autres modules passent ; 26/12)."""
        return bool(self._releve_initiale and self._a_relire) and not self.carte_muette()

    # ---------------------------------------------------------------- reservation des commandants communs
    def _reglage_reserve(self):
        """(secondes, maximum) de la reservation ; (0, 0) si elle est desactivee."""
        r = self.cfg.get("reserve")
        if not reserve_valide(r) or not r or r["secondes"] <= 0:
            return 0, 0
        return r["secondes"], r["max"]

    def reserve_active(self):
        return bool(self.communs) and self._reglage_reserve()[0] > 0

    def _cible_suivie(self, cle):
        """Forteresse connue du module (dans la distance choisie) : une attaque lancee a la main dessus la retire des cibles, et
        le commandant garde pour elle est rendu s'il n'est plus utile (forteresses_dues ne la compte plus)."""
        return cle in self.fort

    def forteresses_dues(self):
        """Forteresses (royaumes actifs, pas deja engagees) attaquables maintenant ou dans moins de `secondes` secondes. 27/12 : celle
        que le jeu refuse encore (code 95, un essai par seconde) compte aussi : son commandant partait sur une tour entre deux essais."""
        secondes = self._reglage_reserve()[0]
        t = self.horloge()
        actifs = set(self._royaumes_actifs())
        return sum(1 for k, f in self.fort.items() if k[0] in actifs and f["dispo"] - t <= secondes
                   and (self.engagees.get(k, 0) <= t or k in self.pas_prete))

    def _resultat_combat(self, cle, sa, avant=None, apres=None):
        """Armee arrivee sur la forteresse (message cat) : vrai combat gagne (rubis), perdu, ou pas de combat du tout parce
        qu'un autre joueur l'a battue juste avant (voir issue_combat). -> "gagne", "perdu", "sans_combat" ou None."""
        issue = issue_combat(sa, avant, apres)
        if issue is None:
            return None
        kid, x, y = cle
        minu = delai_forteresse(sa)
        nom = "forteresse %s (%d,%d)" % (ROYAUMES.get(kid, "?"), x, y)
        self._compter_quart(cle, {"gagne": "rubis", "perdu": "perdus"}.get(issue, "sans"))
        f = self.fort.get(cle)
        if f is not None and minu > 0:
            f["dispo"] = max(f["dispo"], self.horloge() + minu)
        if issue == "gagne":
            self.gagnees[kid] = self.gagnees.get(kid, 0) + 1
            self._noter("   %s : COMBAT GAGNE, rubis gagnes%s." % (
                nom, " (de nouveau attaquable pour toi dans %s)" % duree(minu) if minu > 0 else ""))
        elif issue == "perdu":
            self.perdues[kid] = self.perdues.get(kid, 0) + 1
            self._noter("   %s : COMBAT PERDU (toujours attaquable)." % nom)
        else:
            self.sans_combat[kid] = self.sans_combat.get(kid, 0) + 1
            self._noter("   %s : PAS DE COMBAT, deja battue par un autre joueur juste avant ton arrivee (pas de rubis%s)." % (
                nom, " ; de nouveau attaquable dans %s" % duree(minu) if minu > 0 else ""))
        return issue

    def _compter_quart(self, cle, champ):
        """Taux de reussite par quart (02/12) : le quart de la forteresse, vu de SON chateau de depart."""
        kid, x, y = cle
        src = self.sources.get(kid)
        if src is None:
            return
        k = (kid, quart(src["x"], src["y"], x, y), champ)
        self.quarts[k] = self.quarts.get(k, 0) + 1

    def _compter(self, kid, cle):
        super()._compter(kid, cle)
        self._compter_quart(cle, "att")

    def attaques_par_royaume(self):
        """Tableau de bord : {royaume: [attaques envoyees, forteresses differentes, combats gagnes (rubis), combats perdus,
        en route, arrivees sans combat, {quart: [attaques, avec rubis, sans combat, perdus]}]} (01/12 ; quarts 02/12)."""
        return {str(k): [n, len(c), self.gagnees.get(k, 0), self.perdues.get(k, 0), sum(1 for e in self.en_route if e[0] == k),
                         self.sans_combat.get(k, 0),
                         {q: [self.quarts.get((k, q, ch), 0) for ch in ("att", "rubis", "sans", "perdus")] for q in QUARTS}]
                for k, (n, c) in sorted(self.par_royaume.items())}

    def commandants_reserves(self):
        """Commandants communs que l'AUTRE module n'a pas le droit de prendre maintenant : un par forteresse attaquable bientot,
        au plus `max`, parmi les commandants communs deja revenus (un commandant qui revient est garde des son retour).
        Pendant une lecture complete de la carte (1re lecture, distance agrandie, lecture ratee), les forteresses des zones pas
        encore lues sont inconnues : TOUS les communs revenus sont gardes (au plus `max`), pour attaquer tout de suite une
        forteresse trouvee pendant la lecture ; les autres modules prennent leurs autres commandants (30/11). Pas pendant la
        relecture des minuteurs toutes les 5 minutes (minuteurs connus : la reservation normale suffit).
        Publie dans le partage de la session (partage.reservations["FORTERESSES"]) par le lanceur commun."""
        if not self.reserve_active():
            return set()
        secondes, maximum = self._reglage_reserve()
        t = self.horloge()
        lecture = self._lecture_en_cours()
        dues = maximum if lecture else self.forteresses_dues()
        pris = self.partage.gardes_exclusifs()                # 31/12 : iles, evenements... : leurs commandants ne servent qu'a eux
        dispo = [p for p in self.communs if p not in self.absents and p not in pris and self.libre_a.get(p, 0) <= t]
        gardes = set(dispo[:min(maximum, dues)])
        vus = tuple(sorted(gardes))
        if vus != self._gardes_vus or (vus and lecture != self._gardes_lecture):
            famille = "reservation-lecture" if vus and lecture else "reservation" if vus else "reservation-levee"
            if not self._routine_a_dire(famille):
                pass                                       # 26/12 : la reserve change a chaque commandant qui rentre
            elif vus and lecture:
                self._noter("   reservation : commandant(s) %s gardes pour les forteresses pendant la lecture de la carte (%d %% lus) : "
                            "les autres modules prennent leurs autres commandants." % (";".join(str(p) for p in vus),
                                                                                       self.avancement_lecture() or 0))
            elif vus:
                self._noter("   reservation : commandant(s) %s gardes pour les forteresses (%d attaquable(s) dans moins de %s)."
                            % (";".join(str(p) for p in vus), dues, duree(secondes)))
            else:
                self._noter("   reservation levee%s : les autres modules peuvent de nouveau utiliser ces commandants."
                            % (" (lecture de la carte terminee)" if self._gardes_lecture and not lecture else ""))
        self._gardes_vus, self._gardes_lecture = vus, lecture
        return gardes

    def _lecture_complete_a_refaire(self):
        """Royaume dont la carte n'a jamais ete lue en entier jusqu'a la distance maximale (1re lecture ratee), hors lecture en cours."""
        return [k for k in self._royaumes_carte() if k not in self._lecture
                and (k not in self.carte or not couvre(self.lu_jusqua.get(k), self._portee(k)))]

    # ---------------------------------------------------------------- 1re lecture de la carte, par morceaux
    def _demarrer_lecture(self, kid, depuis=0):
        """Prepare la lecture complete du royaume : zones de la portee (cercle, ou un quart de cercle par direction, 02/12), la
        plus proche du chateau d'abord. La lecture elle-meme se fait par morceaux (_lire_morceau), entre deux attaques : les
        forteresses trouvees sont attaquables tout de suite.
        depuis (distance agrandie, 30/11 ; nombre ou 4 distances) : la carte est deja lue jusque-la ; seules les zones qui
        depassent (bande nouvelle) sont lues, plus celles qui recouvrent une zone sans reponse de l'ancienne lecture."""
        src, portee = self.sources[kid], self._portee(kid)
        depuis = en_portee(depuis)
        tout = zones_portee(src["x"], src["y"], portee)
        zs = tout
        reste = self._reste.get(kid)
        if reste and (reste["portee"], reste["depuis"]) != (tuple(portee), depuis or 0):
            del self._reste[kid]
            reste = None                                 # distance changee : l'ancienne lecture ne compte plus
        if reste:
            self._lecture[kid] = {"zones": [(c, 0) for c in reste["zones"]], "total": len(reste["zones"]), "vues": reste["vues"],
                                  "echecs": [], "raisons": {}, "debut": self.horloge(), "faites": 0, "prochain": 0.25,
                                  "depuis": depuis or 0, "liste": reste["liste"]}
            self._noter("Carte du royaume %d (%s) : %d zone(s) sans reponse redemandee(s) (essai %d sur %d)."
                        % (kid, ROYAUMES[kid], len(reste["zones"]), reste["essais"], REPRISES_MAX))
            return
        if depuis:
            anciennes = list(self.manquantes.get(kid, {}))
            zs = [c for c in tout if zone_nouvelle(c, src["x"], src["y"], depuis, portee) or any(chevauche(c, z) for z in anciennes)]
        sec = duree_lecture(len(zs))
        self._lecture[kid] = {"zones": [(c, 0) for c in zs], "total": len(zs), "vues": {}, "echecs": [], "raisons": {},
                              "debut": self.horloge(), "faites": 0, "prochain": 0.25, "depuis": depuis or 0, "liste": list(zs)}
        self.abandonnees.setdefault(kid, set()).clear()
        forme = "cercle" if len(set(portee)) == 1 else "4 directions"
        if depuis:
            n = sum(1 for (x, y) in self.carte.get(kid, {}) if dans_portee(depuis, src["x"], src["y"], x, y))
            self._noter("Distance agrandie dans le royaume %d (%s) : carte deja lue jusqu'a %s cases (%d forteresse(s), toujours "
                        "attaquables) ; lecture de la bande de %s a %s cases seulement : %d zones au lieu de %d, environ %s. "
                        "Les plus proches d'abord, par petits morceaux : les attaques continuent pendant la lecture."
                        % (kid, ROYAUMES[kid], texte_portee(depuis), n, texte_portee(depuis), texte_portee(portee), len(zs),
                           len(tout), duree(sec)))
        else:
            self._noter("Lecture de la carte du royaume %d (%s) jusqu'a %s cases : %d zones (%s), environ %s, une seule fois. "
                        "Les plus proches d'abord, par petits morceaux : les attaques commencent pendant la lecture."
                        % (kid, ROYAUMES[kid], texte_portee(portee), len(zs), forme, duree(sec)))

    def _lecture_en_cours(self):
        """True s'il reste des zones a lire dans un royaume actif (1re lecture par morceaux). Carte muette : non, la lecture attend
        (les commandants ne sont pas gardes pour rien, 26/12)."""
        if self.carte_muette():
            return False
        actifs = set(self._royaumes_carte())
        return any(k in actifs and st["zones"] for k, st in self._lecture.items())

    def avancement_lecture(self):
        """Pourcentage deja lu de la 1re lecture en cours (tous royaumes), ou None s'il n'y en a pas."""
        if not self._lecture:
            return None
        total = sum(st["total"] for st in self._lecture.values())
        faites = sum(st["faites"] + len(st["echecs"]) for st in self._lecture.values())
        return round(100 * faites / total) if total else 100

    async def _lire_morceau(self, nb=None):
        """Lit au plus `nb` zones de la 1re lecture (tous royaumes : la zone la plus proche de SON chateau d'abord). Une zone sans
        reponse est remise a la fin (ESSAIS_ZONE essais en tout). Royaume termine : carte memorisee (voir _finir_lecture)."""
        faites = 0
        while faites < (nb or ZONES_LECTURE_PAR_PASSAGE) and not self.carte_muette():
            if faites and nb is None and self._attaque_proche():
                break                                    # 27/12 : l'attaque d'abord, la suite au passage suivant
            actifs = set(self._royaumes_carte())
            prets = [k for k, st in self._lecture.items() if k in actifs and st["zones"]]
            if not prets:
                break
            kid = min(prets, key=lambda k: distance_zone(self._lecture[k]["zones"][0][0], self.sources[k]["x"], self.sources[k]["y"]))
            st = self._lecture[kid]
            lot = [st["zones"].pop(0) for _ in range(min(PAR_LOT, len(st["zones"]), (nb or ZONES_LECTURE_PAR_PASSAGE) - faites))]
            faites += len(lot)
            try:
                lus = await self._lire_carres(kid, [c for c, _ in lot], delai=10 if all(e == 0 for _, e in lot) else 6)
            except BaseException:                        # 26/12 : passage interrompu : ces zones restent a lire
                st["zones"][:0] = lot
                raise
            if self.carte_muette():                      # le jeu ne repond plus : ces zones ne sont pas en cause
                st["zones"][:0] = [z for z in lot if lus.get(z[0]) is None]
                lot = [z for z in lot if lus.get(z[0]) is not None]
            src, portee = self.sources[kid], self._portee(kid)
            for c, essais in lot:
                fs = lus.get(c)
                if fs is None:
                    st["raisons"][c] = self.raisons.get(c, "?")
                    if essais + 1 < ESSAIS_ZONE:
                        st["zones"].append((c, essais + 1))  # retentee a la fin de la lecture
                    else:
                        st["echecs"].append(c)
                    continue
                st["faites"] += 1
                for (x, y, niv, minu) in fs:
                    st["vues"][(x, y)] = niv
                    self.carte.setdefault(kid, {})[(x, y)] = niv
                    fin = self.fins.setdefault(kid, {})[(x, y)] = self._heure_ouverture((kid, x, y), c, minu)
                    if dans_portee(portee, src["x"], src["y"], x, y):
                        self.fort[(kid, x, y)] = {"niveau": niv, "dispo": fin}
            part = (st["faites"] + len(st["echecs"])) / st["total"] if st["total"] else 1
            if st["total"] >= 40 and part >= st["prochain"] and st["zones"]:
                quoi = ("de la bande de %s a %s cases" % (texte_portee(st["depuis"]), texte_portee(portee)) if st.get("depuis")
                        else "de la carte")
                self._noter("   ... %d %% %s du royaume %d (%s) lue, %d forteresse(s) trouvee(s)."
                            % (round(100 * part), quoi, kid, ROYAUMES[kid], len(st["vues"])))
                while st["prochain"] <= part:
                    st["prochain"] += 0.25
            if not st["zones"]:
                self._finir_lecture(kid)

    def _phrase_rayon(self, kid):
        """Bilan du rayon apres une lecture (02/12) : 'N forteresse(s) dans la distance maximale (D cases) : X deja battue(s)
        par toi ces derniers jours (delai de plus de 24 h), Y attaquable(s) maintenant'. Plus de 24 h de delai sur la carte =
        ton delai personnel (celui laisse par la victoire d'un autre joueur ne depasse pas 1 jour). Une forteresse battue par
        toi dont il reste moins de 24 h n'est pas comptee (rien de plus a garder en memoire)."""
        src, portee, t = self.sources[kid], self._portee(kid), self.horloge()
        fs = [f for k, f in self.fort.items() if k[0] == kid and dans_portee(portee, src["x"], src["y"], k[1], k[2])]
        par_toi = sum(1 for f in fs if f["dispo"] - t > DELAI_AUTRES_JOUEURS + MARGE_DELAI)
        dispo = sum(1 for f in fs if f["dispo"] <= t + 1)
        return ("%d forteresse(s) dans la distance maximale (%s cases) : %d deja battue(s) par toi ces derniers jours (delai de "
                "plus de 24 h), %d attaquable(s) maintenant" % (len(fs), texte_portee(portee), par_toi, dispo))

    def _finir_lecture(self, kid):
        st = self._lecture.pop(kid)
        src, portee = self.sources[kid], self._portee(kid)
        nom = "royaume %d (%s)" % (kid, ROYAUMES[kid])
        echecs, nb, vues = st["echecs"], len(st.get("liste") or ()) or st["total"], st["vues"]
        reste = self._reste.pop(kid, None)
        essais = reste["essais"] + 1 if reste else 1
        depuis = en_portee(st.get("depuis", 0))
        grille = set(zones_portee(src["x"], src["y"], portee))
        lues = set(st["liste"]) if "liste" in st else grille
        for z in echecs[:3]:
            self._noter("   zone x %d a %d, y %d a %d sans reponse apres %d essais : %s"
                        % (z[0], z[2], z[1], z[3], ESSAIS_ZONE, st["raisons"].get(z, "?")))
        if echecs:
            self._noter("   %s : %d zone(s) sur %d sans reponse du jeu." % (nom, len(echecs), nb))
        if depuis:
            # bande seule (distance agrandie) : les positions deja connues hors des zones lues sont gardees
            carte = {p: n for p, n in self.carte.get(kid, {}).items() if not any(dans_carre(z, p[0], p[1]) for z in lues)}
            carte.update(vues)
            self.carte[kid] = carte
        else:
            self.carte[kid] = dict(vues)
        for k in [k for k in self.fort if k[0] == kid and (k[1], k[2]) not in vues
                  and (not depuis or any(dans_carre(z, k[1], k[2]) for z in lues))
                  and not any(dans_carre(z, k[1], k[2]) for z in echecs)]:
            del self.fort[k]                       # plus rien a cette position (ancienne lecture)
        self.fins[kid] = {p: f for p, f in self.fins.get(kid, {}).items() if p in self.carte[kid]}
        rates = self.manquantes.setdefault(kid, {})
        if len(echecs) <= max(3, nb // 20) or essais > REPRISES_MAX:
            # carte (presque) complete : memorisee, les zones ratees seront retentees ; bande seule : ce qui etait deja lu
            # plus loin dans un quart (distance reduite d'un cote, agrandie de l'autre) reste connu
            self.lu_jusqua[kid] = tuple(max(a, b) for a, b in zip(depuis, portee)) if depuis else portee
            gardees = {z: v for z, v in rates.items() if z in grille and z not in lues}   # zones pas relues ici (bande seule)
            rates.clear()
            rates.update(gardees)
            rates.update({z: 0 for z in echecs})
            self._sauver_carte()
        else:
            self._reste[kid] = {"portee": tuple(portee), "depuis": depuis or 0, "zones": list(echecs), "vues": dict(vues),
                                "liste": list(lues), "essais": essais}
            self._noter("   %s : trop de zones sans reponse (%d sur %d) : elles seront redemandees dans %s."
                        % (nom, len(echecs), nb, duree(REFRAICHIR)))
        proches = sum(1 for (x, y) in self.carte[kid] if dans_portee(portee, src["x"], src["y"], x, y))
        tp = texte_portee(portee)
        if depuis:
            self._noter("   %s : lecture de la bande de %s a %s cases terminee, %d forteresse(s) trouvee(s) dans la bande ; %d en "
                        "tout a moins de %s cases, en %s." % (nom, texte_portee(depuis), tp, len(vues), proches, tp,
                                                               duree(self.horloge() - st["debut"])))
        else:
            self._noter("   %s : lecture de la carte terminee, %d forteresse(s) trouvee(s) (dont %d a moins de %s cases) en %s."
                        % (nom, len(vues), proches, tp, duree(self.horloge() - st["debut"])))
        self._noter("   %s : %s." % (nom, self._phrase_rayon(kid)))
        self.releve_t = self.horloge()               # prochaine relecture des minuteurs dans REFRAICHIR secondes

    async def finir_lecture(self):
        """Lit d'un coup tout ce qui reste de la 1re lecture (tests, ou module seul sans rien d'autre a faire)."""
        while self._lecture_en_cours():
            await self._lire_morceau()

    async def _rafraichir(self):
        """Relecture des minuteurs PAR MORCEAUX : au plus ZONES_PAR_PASSAGE zones par passage (environ 1 s), pour ne jamais
        bloquer les autres modules du lanceur (un commandant de retour repart tout de suite). Toutes les REFRAICHIR secondes,
        la liste des zones a relire est refaite : zones qui contiennent une forteresse connue + zones deja ratees."""
        t = self.horloge()
        if self.carte_muette():
            return                                       # 26/12 : la relecture reprendra ou elle en etait
        if self._oubli_t is not None and t >= self._oubli_t:
            self._oubli_t = None                         # zones laissees de cote depuis 1 h : une nouvelle chance
            for kid, laissees in self.abandonnees.items():
                self.manquantes.setdefault(kid, {}).update({z: 0 for z in laissees})
                laissees.clear()
        if not self._a_relire:
            if t - self.releve_t < REFRAICHIR:
                return
            for kid in self._royaumes_carte():
                if kid in self._lecture:
                    continue                             # 1re lecture en cours : ses minuteurs sont tout frais
                src = self.sources[kid]
                connues, rates = self.carte.get(kid, {}), self.manquantes.get(kid, {})
                laissees = self.abandonnees.get(kid, ())
                self._a_relire += [(kid, c) for c in zones_portee(src["x"], src["y"], self._portee(kid))
                                   if c not in laissees and (c in rates or any(dans_carre(c, x, y) for (x, y) in connues))]
            self.releve_t = t
        faites = 0
        while self._a_relire and faites < ZONES_PAR_PASSAGE and not self.carte_muette():
            if faites and self._attaque_proche():
                break                                    # 27/12 : l'attaque d'abord, la suite au passage suivant
            kid = self._a_relire[0][0]
            lot = []
            while self._a_relire and self._a_relire[0][0] == kid and len(lot) < min(PAR_LOT, ZONES_PAR_PASSAGE - faites):
                lot.append(self._a_relire.pop(0)[1])
            faites += len(lot)
            if kid not in self._royaumes_carte():
                continue
            try:
                lus = await self._lire_carres(kid, lot, delai=6)
            except BaseException:                        # passage interrompu : ces zones restent a relire
                self._a_relire[:0] = [(kid, c) for c in lot]
                raise
            if self.carte_muette():                      # le jeu ne repond plus : ces zones ne sont pas en cause
                self._a_relire[:0] = [(kid, c) for c in lot if lus.get(c) is None]
                lus = {c: fs for c, fs in lus.items() if fs is not None}
            for c, fs in lus.items():
                self._zone_relue(kid, c, fs)
        if faites:
            self._sauver_delais(tout=not self._a_relire)   # 04/12 : la carte de l'interface montre les delais de plus de 24 h
        if not self._a_relire and self._releve_initiale:
            self._releve_initiale = False
            for kid in self._royaumes_carte():
                n = sum(1 for k in self.fort if k[0] == kid)
                dispo = sum(1 for k, f in self.fort.items() if k[0] == kid and f["dispo"] <= self.horloge() + 1)
                if kid not in self._lecture:
                    self._noter("   minuteurs relus : royaume %d (%s), %s." % (kid, ROYAUMES[kid], self._phrase_rayon(kid)))
                elif self._lecture[kid].get("depuis"):
                    self._noter("   minuteurs relus : royaume %d (%s), %d forteresse(s) deja connue(s) jusqu'a %s cases, %d "
                                "attaquable(s) maintenant ; la lecture de la bande continue."
                                % (kid, ROYAUMES[kid], n, texte_portee(self._lecture[kid]["depuis"]), dispo))

    def _zone_relue(self, kid, c, fs):
        rates = self.manquantes.setdefault(kid, {})
        if fs is None:                                   # pas de reponse : on garde les dernieres valeurs connues
            rates[c] = rates.get(c, 0) + 1
            if rates[c] >= ESSAIS_ZONE:
                del rates[c]
                self.abandonnees.setdefault(kid, set()).add(c)
                if self._oubli_t is None:
                    self._oubli_t = self.horloge() + OUBLI_ABANDON
                if (kid, c) not in self._ignorees_dites:
                    self._ignorees_dites.add((kid, c))
                    self._noter("   royaume %d (%s) : la zone x %d a %d, y %d a %d ne repond pas : redemandee une fois par heure."
                                % (kid, ROYAUMES[kid], c[0], c[2], c[1], c[3]))
            return
        rates.pop(c, None)
        self._appliquer_zone(kid, c, fs)

    def _heure_ouverture(self, cle, zone, minu):
        """27/12 : heure d'ouverture d'une forteresse, sa zone vient d'etre lue. Le minuteur est en secondes entieres et la reponse peut
        tarder : tant que les lectures vont ensemble, la plus tot est la bonne (avant : la derniere, jusqu'a 6 s trop tard)."""
        demandee, recue = self.lues_a.get(zone) or (self.horloge(),) * 2
        fin, connue = self._heure_lecture(zone) + minu, self.fort.get(cle, {}).get("dispo")
        if connue is None or minu and abs(fin - connue) > 1.5 + recue - demandee:
            return fin                                   # pas encore connue, ou nouveau delai (battue depuis)
        return connue if recue - demandee > tours.REPONSE_NORMALE and minu else min(fin, connue)

    def _appliquer_zone(self, kid, c, fs):
        """Zone relue : minuteurs a jour ; une forteresse connue qui n'y est plus libre (prise par un joueur) est retiree."""
        src, portee = self.sources[kid], self._portee(kid)
        libres = set()
        fins = self.fins.setdefault(kid, {})
        for (x, y, niv, minu) in fs:
            libres.add((x, y))
            self.carte.setdefault(kid, {})[(x, y)] = niv
            fins[(x, y)] = self._heure_ouverture((kid, x, y), c, minu)
            if dans_portee(portee, src["x"], src["y"], x, y):
                self.fort[(kid, x, y)] = {"niveau": niv, "dispo": fins[(x, y)]}
        for k in [k for k in self.fort if k[0] == kid and dans_carre(c, k[1], k[2]) and (k[1], k[2]) not in libres]:
            del self.fort[k]                         # plus libre (proprietaire) : on ne la propose plus
        for p in [p for p in fins if dans_carre(c, p[0], p[1]) and p not in libres]:
            del fins[p]

    async def _apres_sans_info(self, cle):
        """Le jeu n'a pas donne les infos de la forteresse : on relit TOUT DE SUITE sa zone de la carte. Si elle n'y est plus
        libre (prise par un joueur) ou qu'elle a un delai, on le sait sans attendre la relecture des 5 minutes."""
        kid, x, y = cle
        c = next((z for z in zones_portee(self.sources[kid]["x"], self.sources[kid]["y"], self._portee(kid))
                  if dans_carre(z, x, y)), None)
        if c is None:
            return None
        fs = await self._lire_carre(kid, c, delai=6)
        if fs is None:
            return None
        self._appliquer_zone(kid, c, fs)
        f = self.fort.get(cle)
        if f is None:
            return "prise par un autre joueur, retiree de la liste"
        reste = f["dispo"] - self.horloge()
        if reste > 1:
            self.engagees[cle] = f["dispo"]
            if DELAI_AUTRES_JOUEURS / 2 < reste <= DELAI_AUTRES_JOUEURS + MARGE_DELAI:      # delai laisse par la victoire d'un autre
                return "deja battue par un autre joueur, de nouveau attaquable dans %s" % duree(reste)
            return "pas encore attaquable, reprise dans %s" % duree(reste)
        return None

    # ---------------------------------------------------------------- cibles
    def _mises_de_cote(self, t):
        """Texte : forteresses attaquables maintenant mais dans un royaume laisse de cote (plus de soldats, attaque en cours)."""
        actifs = set(self._royaumes_actifs())
        n = {}
        for (kid, x, y), f in self.fort.items():
            if kid not in actifs and f["dispo"] <= t + 1 and (kid, x, y) not in self.engagees:
                n[kid] = n.get(kid, 0) + 1
        morceaux, cles = [], []
        for kid in sorted(n):
            if self.sans_stock.get(kid, 0) > t:
                why = "plus de soldats dans son chateau, nouvel essai dans %s" % duree(self.sans_stock[kid] - t)
            elif kid in (getattr(self.partage, "royaumes_bloques", None) or ()):
                why = "attaque en cours sur ce royaume"
            else:
                continue
            morceaux.append("%d attaquable(s) au %s mais %s" % (n[kid], ROYAUMES.get(kid, kid), why))
            cles.append("%s:%d" % (kid, n[kid]))
        return ((" (" + " ; ".join(morceaux) + ")") if morceaux else ""), "-".join(cles)

    def _candidats(self):
        """[(distance, royaume, entree)] : forteresses attaquables maintenant, dans la distance maximale de LEUR royaume,
        pas deja engagees, la plus proche d'abord."""
        t = self.horloge()
        actifs, r = set(self._royaumes_actifs()), self.retard_jeu()
        res = []
        for (kid, x, y), f in self.fort.items():
            if kid not in actifs or f["dispo"] + r > t + 0.05 or (kid, x, y) in self.engagees:
                continue
            src = self.sources[kid]
            res.append((math.hypot(x - src["x"], y - src["y"]), kid, [11, x, y, -1, f["niveau"], 0, 0, kid]))
        res.sort(key=lambda c: c[0])
        return res

    def urgence(self):
        """True si une forteresse est attaquable MAINTENANT et qu'un commandant de ce module est libre (commandants gardes par la
        reservation compris) : le lanceur fait alors passer ce module tout de suite, les autres s'interrompent."""
        if self.partage.limite_atteinte():
            return False                                 # 23/12 : plus d'attaque aujourd'hui, les autres modules passent
        if self._envoi_en_pause():
            return False                                 # 26/12 : pas de quoi payer, ou refus passager du jeu
        if self._minuteurs_en_cours() and self._a_relire[0] in self._pressees:
            return True                                  # demarrage : d'abord les forteresses peut-etre libres
        if not self._libres():
            return False
        t = self.horloge()
        actifs = set(self._royaumes_actifs())
        r = self.retard_jeu()
        return any(k[0] in actifs and self.engagees.get(k, 0) <= t and f["dispo"] + r <= t + 0.05 for k, f in self.fort.items())

    def prochain_envoi(self):
        """27/12, pour les modules moins prioritaires (Partage.departs) : secondes avant la prochaine attaque prevue, ou None : une
        forteresse s'ouvre (ou l'est deja) et un commandant est au chateau, ou y revient. Refusee par le jeu depuis plus de
        GARDER_REFUSEE s : elle ne fait plus attendre personne."""
        if self.partage.limite_atteinte() or self._envoi_en_pause():
            return None
        t, interdits, actifs, r = self.horloge(), self._reserves(), set(self._royaumes_actifs()), self.retard_jeu()
        retours = [self.libre_a.get(p, 0) for p in self.cfg["commandants"] if p not in self.absents and p not in interdits]
        if not retours or not actifs:
            return None
        pret = min(retours)
        d = (max(f["dispo"] + r, self.engagees.get(k, 0), pret) - t for k, f in self.fort.items()
             if k[0] in actifs and t - self.pas_prete.get(k, t) <= GARDER_REFUSEE)
        return min((x for x in d if x > 0), default=None)      # 0 : c'est deja une urgence

    def _attaque_proche(self):
        """27/12 : forteresse ouverte, ou qui s'ouvre dans OUVERTURE_PROCHE s, avec un commandant au chateau : la carte est lue apres."""
        if self._envoi_en_pause() or self.partage.limite_atteinte():
            return False
        reste = self.prochain_envoi()
        return reste is not None and reste <= OUVERTURE_PROCHE or bool(self._libres() and self._candidats())

    def _prochaine(self):
        """Secondes avant la prochaine forteresse attaquable (d'apres les minuteurs lus), ou None."""
        t = self.horloge()
        actifs = set(self._royaumes_actifs())
        r = self.retard_jeu()
        d = [max(f["dispo"] + r, self.engagees.get(k, 0)) - t for k, f in self.fort.items() if k[0] in actifs]
        return min(d) if d else None

    async def preparer_carte(self):
        """Premiere lecture de la carte (au demarrage, avant la boucle) : positions memorisees ou lecture complete."""
        self._charger_carte()
        await self.releve()
        for kid in self._royaumes_carte():
            src, portee = self.sources[kid], self._portee(kid)
            tp = texte_portee(portee)
            if kid in self._lecture:
                st = self._lecture[kid]
                if st.get("depuis"):
                    n = sum(1 for (x, y) in self.carte.get(kid, {}) if dans_portee(st["depuis"], src["x"], src["y"], x, y))
                    td = texte_portee(st["depuis"])
                    self.sortie("  - royaume %d (%s) : carte deja lue jusqu'a %s cases (%d forteresse(s), minuteurs relus d'abord) ; "
                                "lecture de la bande de %s a %s cases en cours (%d zones) : les forteresses trouvees sont "
                                "attaquees pendant la lecture." % (kid, ROYAUMES[kid], td, n, td, tp, st["total"]))
                else:
                    self.sortie("  - royaume %d (%s) : lecture de la carte jusqu'a %s cases en cours (%d zones) : les forteresses "
                                "trouvees sont attaquees pendant la lecture." % (kid, ROYAUMES[kid], tp, st["total"]))
                continue
            if any(k == kid for k, _ in self._a_relire):
                n = sum(1 for (x, y) in self.carte.get(kid, {}) if dans_portee(portee, src["x"], src["y"], x, y))
                nz = sum(1 for k, _ in self._a_relire if k == kid)
                np = sum(1 for k, _ in self._pressees if k == kid)
                self.sortie("  - royaume %d (%s) : %d forteresse(s) connue(s) dans la distance maximale (%s cases) ; minuteurs relus "
                            "a cote (%d zones, environ %s ; d'abord les %d ou une forteresse est peut-etre libre), les autres modules "
                            "demarrent tout de suite."
                            % (kid, ROYAUMES[kid], n, tp, nz, duree(math.ceil(nz / PAR_LOT) * (T.PAUSE_ENTRE_GAA + 0.35)), np))
                continue
            n = sum(1 for k, f in self.fort.items() if k[0] == kid)
            dispo = sum(1 for k, f in self.fort.items() if k[0] == kid and f["dispo"] <= self.horloge() + 1)
            self.sortie("  - royaume %d (%s) : %d forteresse(s) dans la distance maximale (%s cases), %d attaquable(s) maintenant"
                        % (kid, ROYAUMES[kid], n, tp, dispo))

    async def cycle(self):
        """Un passage : renvoie le nombre de secondes a attendre avant le suivant."""
        await self._absorber()
        t = self.horloge()
        self.en_route = {k: v for k, v in self.en_route.items() if v[1] > t - 3600}
        self.bilans = {k: v for k, v in self.bilans.items() if k in self.en_route}
        self.engagees = {k: v for k, v in self.engagees.items() if v > t}
        # 27/12 : refus 95 dont la forteresse a recu un nouveau delai (battue) : oublies, sinon ils comptaient encore a sa prochaine ouverture
        self.pas_prete = {k: d for k, d in self.pas_prete.items() if k in self.fort and self.fort[k]["dispo"] <= t + 1}
        self.refus_dits &= set(self.pas_prete)
        if self.partage.limite_atteinte():
            return tours.ATTENTE_LIMITE                  # 23/12 : limite d'attaques du jour
        sans_soldats = self._verifier_stock()        # secondes a attendre (la carte, elle, continue d'etre lue), sinon None
        libres = self._libres()
        if self.reserve_active():
            libres.sort(key=lambda p: p in self.communs)     # les commandants propres d'abord : les communs restent libres pour l'autre module
        if not libres:
            restants = [self.libre_a.get(p, 0) for p in self.cfg["commandants"] if p not in self.absents]
            if not restants:
                raise ArretModule("Aucun des commandants choisis n'existe dans ta liste : arret.")
            attente = max(5, min(restants) - t)
            if not sans_soldats:
                self._attente_msg("commandants", "En attente : un commandant revient au plus tard dans %s." % duree(attente))
            if self._minuteurs_en_cours():
                await self._rafraichir()
                return 0.1
            if self._lecture_en_cours():
                await self._lire_morceau()           # la lecture de la carte continue pendant que les commandants sont partis
                return PAUSE_LECTURE
            if self._a_relire:
                await self._rafraichir()
                return 0.1 if self._minuteurs_en_cours() else self._prochain_depart(2)
            return self._prochain_depart(3)
        if self.releve_t is None or (self._lecture_complete_a_refaire() and t - self.releve_t >= REFRAICHIR):
            await self.releve()                      # au demarrage, ou si la 1re lecture a rate : (re)lance la lecture par morceaux
        apres = False
        if self._minuteurs_en_cours():
            await self._rafraichir()                 # demarrage : minuteurs des positions memorisees d'abord (quelques secondes)
        elif self._lecture_en_cours():
            await self._lire_morceau()               # 1re lecture : quelques zones, puis on attaque ce qui a ete trouve
        elif self._attaque_proche():
            apres = True                             # 27/12 : l'attaque d'abord (avant, elle attendait 1 a 2 s cette relecture)
        else:
            await self._rafraichir()                 # minuteurs : quelques zones par passage seulement
        t = self.horloge()
        cands = self._candidats()
        if sans_soldats and not cands and not self._lecture_en_cours() and not self._minuteurs_en_cours():
            return min(sans_soldats, 2) if self._a_relire and not self.carte_muette() else sans_soldats
        if not cands:
            proch = self._prochaine()
            if self._lecture_en_cours():
                self._attente_msg("lecture", "Lecture de la carte en cours (%d %%) : rien d'attaquable pour l'instant "
                                  "(%d commandant(s) pret(s))." % (self.avancement_lecture(), len(libres)))
                return PAUSE_LECTURE
            if self.carte_muette():
                attente = self._attendre_carte()     # une forteresse deja connue qui se libere avant est quand meme attaquee
                return attente if proch is None else max(0.5, min(attente, proch))
            if self._minuteurs_en_cours():
                self._attente_msg("minuteurs", "Lecture des minuteurs des forteresses en cours (%d zone(s) restante(s))."
                                  % len(self._a_relire))
                return 0.1
            if proch is None:
                self._attente_msg("aucune-forteresse", "Aucune forteresse dans la distance choisie (%d commandant(s) pret(s)) : "
                                  "nouvelle lecture de la carte dans %s." % (len(libres), duree(REFRAICHIR - (t - self.releve_t))))
            else:
                texte, cle = self._mises_de_cote(t)
                self._attente_msg("prochaine-%d%s" % (int(proch) // 600, cle),
                                  "Aucune forteresse attaquable pour le moment (%d commandant(s) pret(s)) : la prochaine dans %s.%s"
                                  % (len(libres), duree(proch), texte))
            attente = min(max(proch, 0.5), 60) if proch is not None else 60   # reveil a la seconde ou la prochaine devient attaquable
            return min(attente, 2) if self._a_relire else attente               # relecture en cours : on continue bientot
        par_royaume = ", ".join("%s %d" % (ROYAUMES[k], sum(1 for c in cands if c[1] == k)) for k in sorted({c[1] for c in cands}))
        self._attente_msg("forteresses-%s" % par_royaume, "%d forteresse(s) attaquable(s) (%s), %d commandant(s) pret(s)."
                          % (len(cands), par_royaume, len(libres)))
        essayees = set()
        for pos in libres:
            if self.partage.en_pause(self.NOM_MODULE) or self.partage.limite_atteinte():
                return 1                              # 04/12 : le joueur joue dans la fenetre du jeu : la suite apres la pause
            for _ in range(ESSAIS_PAR_COMMANDANT):
                if self.partage.en_pause(self.NOM_MODULE):
                    return 1
                if self._envoi_en_pause():               # 26/12
                    return max(0.5, min(5, self.pause_envoi - self.horloge()))
                cand = next((c for c in cands if self.sans_stock.get(c[1], 0) <= self.horloge()), None)
                if cand is None:
                    break
                cands.remove(cand)
                essayees.add((cand[1], cand[2][1], cand[2][2]))
                ok = await self.attaquer(pos, cand[2], cand[1])
                if ok or pos in self.absents:
                    break
            if self.max_attaques and self.nb_attaques >= self.max_attaques:
                return 0
        if self._lecture_en_cours() or self.relecture_demarrage():
            return PAUSE_LECTURE
        if apres and not self._attaque_proche():
            await self._rafraichir()
        if not self._libres():
            return self._prochain_depart(5)
        if len(essayees) < ESSAIS_PAR_COMMANDANT and any((c[1], c[2][1], c[2][2]) not in essayees for c in self._candidats()):
            return 0.2                                   # 27/12 : une autre s'est ouverte pendant ce passage : tout de suite, pas dans 5 s
        t, proch = self.horloge(), self._prochaine()     # 27/12 : la suivante s'ouvre dans 2 s : dans 2 s, pas dans 5
        essais = [self.engagees.get(k, 0) - t for k in self.pas_prete]      # ouverte a l'instant mais encore refusee : un essai par seconde
        return max(0.2, min([5] + [a for a in essais + [proch or 0] if a > 0]))      # (0 : essai rate, pas en boucle)


# ============================================================================== lancement
# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "forteresses"
LANCEUR_ETIQUETTE = "FORT"
LANCEUR_CLE = ModuleForteresses.NOM_MODULE   # cle du module dans le partage (reservations, commandants)
LANCEUR_PRIORITE = 0           # le plus prioritaire : passe avant tous les autres modules


def lanceur_config(args, lire=None, sortie=print):
    """AVANT la connexion : configuration du module (reprise ou assistant)."""
    cfg = tours.preparer_config(args, lire, sortie, rubrique=RUBRIQUE, assistant=assistant_config, valide=config_valide,
                                resume=resume_config)
    if getattr(args, "avec_bonus", False):
        cfg["avec_bonus"] = True
    return cfg


def lanceur_ressources(cfg, sortie=print):
    """AVANT la connexion : effets des commandants, unites (soldat le plus rapide), fiches des outils."""
    unites = combat.charger_unites(tours.FICHIER_ITEMS) if os.path.exists(tours.FICHIER_ITEMS) else None
    if not unites:
        raise ArretModule("Le fichier %s est introuvable : je ne peux pas savoir quel soldat est le plus rapide. "
                          "Lance outils\\lancer_items.bat d'abord." % tours.FICHIER_ITEMS)
    return {"effets": tours.charger_effets(sortie), "unites": unites,
            "fiches_outils": tours.charger_fiches_outils(sortie) if tours.royaumes_en_presets(cfg) else None}


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    """APRES la connexion : chateaux, preselections, cheval, carte ; publie la reservation dans le partage ; renvoie le module."""
    sources = await tours.determiner_sources(jeu, cfg, sortie, lire, rubrique=RUBRIQUE)
    sortie("")
    sortie("CHATEAUX DE DEPART :")
    for ligne in tours.lignes_sources(sources):
        sortie("  - " + ligne)
    presets = None
    if tours.royaumes_en_presets(cfg):
        presets = await tours.lire_presets(jeu, sortie)
        tours.verifier_presets(cfg, presets)
        sortie("")
        sortie("PRESELECTIONS UTILISEES (lues sur ton compte) :")
        for ligne in tours.lignes_presets(cfg, presets):
            sortie("  - " + ligne)
        if not presets:
            raise ArretModule("Mode preselections : les preselections du compte ne sont pas chargees.")
    await tours.assurer_chevaux(jeu, cfg, sortie, lire, args.simulation)
    autres = [p for nom, liste in partage.commandants.items() if nom != ModuleForteresses.NOM_MODULE for p in liste]
    communs = commandants_communs(cfg["commandants"], autres)
    module = ModuleForteresses(jeu, cfg, sources, ressources["effets"], unites=ressources["unites"], sortie=sortie, lire=lire,
                               simulation=args.simulation, confirmer=getattr(args, "confirmer", False), presets=presets,
                               fiches_outils=ressources["fiches_outils"], communs=communs, partage=partage)
    if module.reserve_active():
        partage.reservations[ModuleForteresses.NOM_MODULE] = module.commandants_reserves
    for ligne in lignes_reserve(cfg, communs, active=True):
        sortie(ligne)
    sortie("")
    sortie("CARTE DES FORTERESSES (lue sur le jeu) :")
    await module.preparer_carte()
    return module


def lire_args(argv=None):
    p = argparse.ArgumentParser(description="Module d'attaque des forteresses (voir l'en-tete du fichier).")
    p.add_argument("--reconfigurer", action="store_true", help="refaire les questions de configuration")
    p.add_argument("--simulation", action="store_true", help="tout faire sauf envoyer les attaques")
    p.add_argument("--max-attaques", type=int, default=None, help="s'arreter apres N attaques (test)")
    p.add_argument("--duree", type=tours.argument_duree, default=None, help="s'arreter apres cette duree : 90m, 3h, 2h30 (sinon : jusqu'a Ctrl+C)")
    p.add_argument("--oui", action="store_true", help="(sans effet : plus aucune confirmation par defaut)")
    p.add_argument("--confirmer", action="store_true", help="demander OUI avant la premiere attaque (verification)")
    p.add_argument("--avec-bonus", action="store_true", help="applique le bonus de flanc/front du commandant (non verifie)")
    p.add_argument("--apprendre-cheval", choices=("C", "F"), help="enregistrer les reglages du cheval pieces (C) ou plumes (F)")
    p.add_argument("--pseudo")
    p.add_argument("--sans-ecran-allume", action="store_true", help="laisser Windows mettre l'ecran en veille / verrouiller la session")
    return p.parse_args(argv)


async def principal(args):
    from session import SessionBot
    import connexion_bot

    async def lire_async(invite):
        return await asyncio.to_thread(input, invite)

    try:
        cfg = None if args.apprendre_cheval else tours.preparer_config(
            args, rubrique=RUBRIQUE, assistant=assistant_config, valide=config_valide, resume=resume_config)
        if cfg and args.avec_bonus:
            cfg["avec_bonus"] = True
        effets = tours.charger_effets() if cfg else None
        presets_utilises = bool(cfg) and bool(tours.royaumes_en_presets(cfg))
        fiches_outils = tours.charger_fiches_outils() if presets_utilises else None
        unites = combat.charger_unites(tours.FICHIER_ITEMS) if cfg and os.path.exists(tours.FICHIER_ITEMS) else None
        if cfg and not unites:
            raise ArretModule("Le fichier %s est introuvable : je ne peux pas savoir quel soldat est le plus rapide. "
                              "Lance outils\\lancer_items.bat d'abord." % tours.FICHIER_ITEMS)
        import eveil
        eveil.console_sans_selection()                 # un clic dans la fenetre du bot ne le met plus en pause
        if not getattr(args, "sans_ecran_allume", False):
            eveil.GarderEveille(print).__enter__()     # ecran et PC allumes ; Windows reprend ses reglages a la fin du programme
        async with SessionBot(demander_identifiants=lambda: connexion_bot.demander_identifiants_ecran(args.pseudo)) as jeu:
            async def vivante():
                return await connexion_bot._vivante(jeu)
            try:
                if args.apprendre_cheval:
                    await tours.apprendre_cheval(jeu, args.apprendre_cheval, print, lire_async)
                    return
                sources = await tours.determiner_sources(jeu, cfg, print, lire_async, rubrique=RUBRIQUE)
                print("")
                print("CHATEAUX DE DEPART :")
                for ligne in tours.lignes_sources(sources):
                    print("  - " + ligne)
                presets = None
                if presets_utilises:
                    presets = await tours.lire_presets(jeu, print)
                    tours.verifier_presets(cfg, presets)
                    print("")
                    print("PRESELECTIONS UTILISEES (lues sur ton compte) :")
                    for ligne in tours.lignes_presets(cfg, presets):
                        print("  - " + ligne)
                await tours.assurer_chevaux(jeu, cfg, print, lire_async, args.simulation)
                communs = commandants_communs(cfg["commandants"], autres_commandants())
                module = ModuleForteresses(jeu, cfg, sources, effets, unites=unites, sortie=print, lire=lire_async,
                                           vivante=vivante, simulation=args.simulation, max_attaques=args.max_attaques,
                                           confirmer=getattr(args, "confirmer", False), presets=presets, fiches_outils=fiches_outils,
                                           duree_max=args.duree, communs=communs)
                for ligne in lignes_reserve(cfg, communs):
                    print(ligne)
                print("")
                print("CARTE DES FORTERESSES (lue sur le jeu) :")
                await module.preparer_carte()
                await module.lancer()
            except ArretModule as e:
                print("\n" + str(e))
    except ArretModule as e:
        print("\n" + str(e))
    except tours.T.ErreurCDP as e:
        print("ERREUR :", e)
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nArret demande.")


if __name__ == "__main__":
    try:
        asyncio.run(principal(lire_args()))
    except KeyboardInterrupt:
        print("\nArret.")
