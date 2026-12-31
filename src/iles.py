#!/usr/bin/env python3
"""
iles.py : module "Iles" (iles orageuses, royaume 4), 29/12.

Reglages (interface, page Iles) : rubrique "iles" de config.json
  {"attaque":  {"actif", "commandants": [n], "forts": [types d'ile], "manuel": [types regles case par case], "grilles": {type: grille de cases.py
                + "cour": [[soldat, nombre]]}, "distance": cases, "pertes_max": %},
   "recharge": {"actif", "depart": chateau du vert, "soldats": [ids, le prefere d'abord], "garder": soldats sur l'ile},
   "hydromel": {"actif", "soldats": [ids], "seuil": % de la reserve sous lequel de l'hydromel est renvoye},
   "chateau":  {"actif", "preparer": bool, "niveau_max": 1 a 10},
   "passes":   {"codes": ["MS1"... "MS7"], "envois": bool, "preparation": bool, "cargos": bool, "cargos_niveau": n},
   "objectif": points (0 : aucun)}

Choix du joueur (29/12) :
  - forts coches seulement, les faibles d'abord, puis les plus proches ; l'attaque est choisie par le bot (attaque_auto.py) ;
  - pour chaque fort : attaque choisie par le bot, ou reglee case par case ;
  - toujours en plumes ; quand il n'y en a plus, en pieces ;
  - soldats et engins renvoyes tout seuls depuis le vert ; ressources aussi, d'un autre chateau si celui de depart manque de nourriture ;
  - chateau prepare comme lui : batiments inutiles demolis, grenier monte, agrandissements, rangement, puis cargos partout ;
    31/12 : quand les longs travaux (TRAVAIL_LONG, passe-temps retires) prendraient plus du tiers du temps qui reste, ils passent APRES les
    cargos possibles, sinon la seule place de construction reste prise sans un cargo (une nuit entiere sur un compte). Si des passe-temps
    finissent les cargos, ils rattrapent tout a la fin : seulement quand les travaux prendraient les trois quarts du temps. Sinon l'ordre
    d'avant rapporte plus (essaye : 2 jours +60 %, 5 jours -4 %) ;
  - objectif atteint : tout s'arrete, et les soldats rentrent si la nourriture ne suffit pas ; sinon les cargos montent au maximum, puis
    seulement les forts.
Choix du joueur (30/12), soldats a l'hydromel : la place pour l'hydromel (MRMEAD) vient du heros du bailli de l'ile, 0 sans lui. L'hydromel part
d'abord, les soldats une fois qu'il est arrive ; ils servent avant les soldats pain, qui completent. Plus d'hydromel nulle part : ils rentrent au vert.
Jamais de rubis : fin gratuite, passe-temps et ressources seulement.

Messages du jeu (capture du 29/12, details dans docs/protocole.md) :
  carte gaa, type 25 : [25, x, y, 4, espion, type d'ile, notre delai (s), victoires, secondes avant le retour] ; apres 10 victoires le fort
  coule et revient au meme endroit. adi -> S garnison, gui.I soldats presents ; cra comme une tour ; cat : G butin, "IAP" = points.
  kpi : UL[4].KRS secondes avant la fin de la saison ; UT / RT envois de soldats / de ressources en route (1 h 36).
  sii -> AP points ; sce [["IAP", n]] points en direct. Un niveau de cargo REMPLACE les points du niveau d'avant (50, puis 100...).
  jca {"CID", "KID": 4} entre au chateau (les constructions se font dans le chateau ouvert) ; edo demolit (la moitie du temps de construction),
  sob range une decoration, ebe agrandit, emo deplace, ebu / eup construit / monte, msb passe-temps, fco fin gratuite, etc coffre.
"""
import asyncio
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import attaque_auto as auto   # noqa: E402
import berimond               # noqa: E402
import cases                  # noqa: E402
import combat                 # noqa: E402
import montee                 # noqa: E402
import tours                  # noqa: E402
import transferts             # noqa: E402
from tours import ArretModule, duree   # noqa: E402

T = tours.T
RUBRIQUE = "iles"
KID = 4
TYPE_FORT = 25
# type d'ile -> niveau, faible, mur, porte, fosse, aigue-marine et points (environ), butin total au plus (items.json, isles) ; ordre = priorite
FORTS = {
    9: {"niveau": 80, "faible": True, "mur": 120, "porte": 110, "fosse": 30, "aqua": 7500, "points": 140, "butin": 11200},
    8: {"niveau": 70, "faible": True, "mur": 115, "porte": 100, "fosse": 30, "aqua": 5500, "points": 100, "butin": 9500},
    7: {"niveau": 60, "faible": True, "mur": 110, "porte": 90, "fosse": 30, "aqua": 3000, "points": 50, "butin": 7600},
    14: {"niveau": 80, "faible": False, "mur": 100, "porte": 100, "fosse": 30, "aqua": 6190, "points": 180, "butin": 9800},
    13: {"niveau": 70, "faible": False, "mur": 100, "porte": 100, "fosse": 30, "aqua": 4130, "points": 120, "butin": 7900},
    12: {"niveau": 60, "faible": False, "mur": 100, "porte": 80, "fosse": 20, "aqua": 2060, "points": 60, "butin": 6300},
    11: {"niveau": 50, "faible": False, "mur": 80, "porte": 80, "fosse": 20, "aqua": 940, "points": 27, "butin": 5700},
    10: {"niveau": 40, "faible": False, "mur": 60, "porte": 60, "fosse": 20, "aqua": 375, "points": 12, "butin": 6100},
}
ORDRE_FORTS = tuple(FORTS)
FACTEUR_BUTIN = 5              # bonus de butin du joueur (30 556 pour 6 192 le 29/12) : les vagues doivent pouvoir le porter
DISTANCE_MAX = 100
PASSES, NOMS_PASSES = montee.PASSES, montee.NOMS_PASSES
PASSES_PERMIS = tuple(PASSES)
PASSES_ENVOI = tuple(c for c in PASSES if c in transferts.PASSES)      # le jeu ne propose pas 5 h et 24 h pour un envoi (1 h 36)
GROS_PASSES = ("MS7", "MS6")   # 24 h, 5 h : seulement s'ils servent en entier
SOLDATS = berimond.SOLDATS_PAIN                # ils mangent du pain
HYDROMEL = tuple(w for w in tours.IDS_UNITES_TOURS if berimond.REGIMES.get(w, ("", 0))[0] == "MEAD")      # seulement si le joueur l'a active
A_HYDROMEL = frozenset(tours.deplier(HYDROMEL))         # tous leurs niveaux
BOIT = 2                       # hydromel par soldat et par heure (items.json : meadSupply)
SEUIL_HYDROMEL_MAX = 80        # %
RETOUR_HYDROMEL = 3            # h : plus personne ne peut en envoyer et il en reste moins que ca : ces soldats rentrent
REPRISE_HYDROMEL = 24          # h : apres une penurie, ils repartent quand un chateau peut les nourrir une journee
ENGINS = tuple(w for w in cases.ENGINS_TOURS if w != 256)
NB_SOLDATS_MAX = 6
GARDER_MAX, POINTS_MAX = 100000, 100000000

# chateau
CARGO = tuple(range(35, 45))
POINTS_CARGO = (50, 100, 150, 250, 400, 750, 1400, 2500, 3500, 4250)
# ce que le joueur a demoli ou demande de demolir le 29/12, rien d'autre
INUTILES = {"Woodcutter": "bucheron", "Quarry": "carriere", "Farm": "ferme", "Mill": "moulin", "Workshop": "atelier de siege", "Dworkshop": "atelier de defense",
            "Lumbermill": "scierie", "Stonemason": "tailleur de pierre", "Market": "marche", "Dwelling": "habitation", "Pdwelling": "demeure"}
DONJON, GRENIER, CASERNE, DECORATION = "Keep", "Storehouse", "Barracks", "Deco"
NIVEAU_GRENIER = 7             # 80 000 de bois et de pierre : le prix du dernier agrandissement
NIVEAU_GRENIER_LENT = 3        # sans passe-temps : les niveaux suivants (20 a 34 h chacun) bloqueraient la file des cargos plus d'une semaine
ATTENTE_GRENIER = 5 * 3600      # s : ce qui peut rester a attendre apres les passe-temps (seulement ceux de 24 h et 5 h coches)
EXTENSIONS = ((105, 88), (162, 146), (3081, 3081), (3258, 3258), (4251, 4251), (5124, 5124), (5914, 5914), (7183, 7183), (9725, 9725),
              (13285, 13285), (18107, 18107), (23500, 23500), (30798, 32652), (38000, 38000), (58000, 58750), (80000, 80000))
DEPLACEMENTS_MAX = 200         # par heure : au-dela, quelque chose cloche, plus rien ne bouge pendant 1 h
FINI, EN_POSE, EN_DEMOLITION, EN_AMELIORATION = 4, 2, 6, 13

LIRE_ETAT = 60
ETAT_FRAIS = 3                 # s : au-dela, les stocks sont relus juste avant un envoi (30/12 : les tours prennent des soldats toutes les 4 s)
LIRE_CARTE = 1200              # s entre deux lectures de la carte (retours et niveaux des forts)
ZONES_PAR_PASSAGE, ZONES_PAR_LOT = 30, 5
CHERCHER_CHATEAU = 900         # s : pas de chateau sur les iles (nouvelle saison) : regarde de nouveau
SEUIL_RECHARGE = 0.8           # renfort quand il reste moins de 80 % des soldats voulus (engins : 50 %)
SEUIL_ENGINS = 0.5
NOURRITURE_MINI = 0.2          # part du grenier des iles : en dessous, envoi de nourriture, assez pour le remplir (choix du joueur, 29/12)
MARGE_TRAJET = 1.2             # la nourriture qui reste doit tenir le trajet, plus 20 %
ATTAQUES_ENGINS = 4            # engins gardes sur l'ile : de quoi faire 4 attaques par commandant
PENURIE = 24                   # heures : un chateau du vert qui a moins de nourriture que ca devant lui est en penurie, il n'en envoie pas
GARDER_PART = 0.1              # part du grenier qu'un chateau du vert garde toujours, pour chaque ressource
PART_NOURRIE = 0.7             # le grenier ne nourrit que ce qu'un envoi (un seul a la fois, 1 h 36) peut remplir : marge comprise
ARRIVE = 0.9                   # part des ressources qui arrive (taxe du transfert, vue le 29/12)
TRAJET = 5760
PAUSE_REFUS = 600
AVANT_FORT = 600               # s : les commandants rendus aux autres modules sont repris 10 min avant le prochain fort attaquable
ATTENTE_RENFORTS = 3600        # s : les soldats attendent au plus 1 h que le grenier des iles soit assez grand pour tous
CODE_AILLEURS = 53             # travaux pas envoyes : le compte est dans un autre chateau (test_envoi.py, DANS_LE_CHATEAU)
PAUSES_ATTAQUE = (30, 60, 300, 900)
ESSAIS_PAR_PASSAGE = 3         # forts regardes au plus par passage (une attaque au plus)
DEFAITES_MAX = 3
ETAPES_CHATEAU = 10
MARGE_FIN = 600                # s : un cargo doit etre fini au moins 10 min avant la fin de la saison
TRAVAIL_LONG = 1800            # s : demolition ou grenier plus long que ca, passe-temps compris : les cargos d'abord
FIN_PROCHE = 24 * 3600         # s avant la fin de la saison : un long travail ne prend plus la place tant qu'un cargo peut encore etre pose
NOMS_MONDES = {1: "les sables", 2: "le glacier", 3: "les pics du feu"}
FICHIER_ETAT = os.path.join(tours.DOSSIER_CAPTURES, "etat_iles.json")

entier, fmt = berimond.entier, berimond.fmt


def nom_fort(t):
    f = FORTS.get(t)
    return "fort ?" if f is None else "fort %d%s" % (f["niveau"], " faible" if f["faible"] else "")


# ============================================================================== reglages
def _liste(l, permis, maxi):
    return isinstance(l, list) and 1 <= len(l) <= maxi and len(set(l)) == len(l) and all(entier(x) is not None and x in permis for x in l)


def automatiques(a):
    """Forts coches ou le bot choisit l'attaque."""
    return [t for t in a["forts"] if t not in (a.get("manuel") or [])]


def hydromel_actif(c):
    """Les soldats a l'hydromel ont besoin des envois du bot : seulement avec les attaques et les renforts."""
    return bool((c.get("hydromel") or {}).get("actif") and c["attaque"]["actif"] and c["recharge"]["actif"])


def soldats_permis(c):
    return SOLDATS + HYDROMEL if hydromel_actif(c) else SOLDATS


def grille_valide(g, permis=SOLDATS):
    return cases.valide(g, permis, ENGINS) and isinstance(g.get("cour", []), list) and len(g.get("cour", [])) <= combat.CASES_COUR and all(
        isinstance(p, list) and len(p) == 2 and p[0] in permis and entier(p[1]) is not None and 0 <= p[1] <= cases.NOMBRE_MAX for p in g.get("cour", []))


def grilles(a):
    """{type de fort: grille} des forts coches et regles par le joueur."""
    return {t: a["grilles"][str(t)] for t in a["forts"] if t in (a.get("manuel") or [])}


def config_valide(c):
    try:
        a, r, h, p = c["attaque"], c["recharge"], c["chateau"], c["passes"]
        if not (a["actif"] or h["actif"]) or not 0 <= entier(c.get("objectif", 0)) <= POINTS_MAX:
            return False
        if a["actif"] and not (tours.commandants_valides(a["commandants"]) and _liste(a["forts"], FORTS, len(FORTS))
                               and 1 <= entier(a["distance"]) <= DISTANCE_MAX and 1 <= entier(a["pertes_max"]) <= 100
                               and all(grille_valide(g, soldats_permis(c)) for g in grilles(a).values())):
            return False
        if hydromel_actif(c) and not (_liste(c["hydromel"]["soldats"], HYDROMEL, NB_SOLDATS_MAX) and 1 <= entier(c["hydromel"]["seuil"]) <= SEUIL_HYDROMEL_MAX):
            return False
        # tout est regle case par case : les soldats sont ceux des grilles
        if (r["actif"] or a["actif"]) and not _liste(r["soldats"], SOLDATS, NB_SOLDATS_MAX) and (r["soldats"] or not a["actif"] or automatiques(a)):
            return False
        if r["actif"] and not 1 <= entier(r["garder"]) <= GARDER_MAX:
            return False
        if h["actif"] and not 1 <= entier(h["niveau_max"]) <= len(CARGO):
            return False
        return all(x in PASSES_PERMIS for x in p["codes"]) and 1 <= entier(p["cargos_niveau"]) <= len(CARGO)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def resume_config(c):
    a, r, h, p, l = c["attaque"], c["recharge"], c["chateau"], c["passes"], []
    if a["actif"]:
        l.append("attaques : %s ; jusqu'a %d cases ; commandants %s ; pertes prevues au plus %d %%"
                 % (", ".join(nom_fort(t) for t in ORDRE_FORTS if t in a["forts"]), a["distance"], ";".join(map(str, a["commandants"])), a["pertes_max"]))
        for t, g in grilles(a).items():
            l.append("%s, regle case par case : %s" % (nom_fort(t), " | ".join(cases.resume(g, tours.nom_unite))))
    else:
        l.append("attaques : non")
    l.append("renforts : garder %s soldats sur l'ile (%s), avec les engins qu'il faut" % (
        fmt(r["garder"]), ", ".join(tours.nom_unite(w) for w in r["soldats"]) or "ceux des attaques reglees") if r["actif"] else "renforts : non")
    if hydromel_actif(c):
        l.append("hydromel : %s d'abord, si le bailli de l'ile peut en stocker ; reserve remplie sous %d %%" % (
            ", ".join(tours.nom_unite(w) for w in c["hydromel"]["soldats"]), c["hydromel"]["seuil"]))
    l.append("chateau : %scargos jusqu'au niveau %d, %s"
             % ("demolir les batiments inutiles, agrandir, ranger, puis " if h["preparer"] else "", h["niveau_max"],
                "tous au niveau 1, puis tous au niveau 2, etc." if h.get("par_niveau", True) else "un seul a la fois jusqu'au bout")
             if h["actif"] else "chateau : non")
    ou = [n for n, k in (("envois", "envois"), ("preparation du chateau", "preparation"), ("cargos jusqu'au niveau %d" % p["cargos_niveau"], "cargos")) if p[k]]
    l.append("passe-temps : %s pour %s" % (", ".join(NOMS_PASSES[x] for x in p["codes"]), ", ".join(ou)) if p["codes"] and ou else "passe-temps : aucun")
    l.append("objectif : %s points, puis tout s'arrete" % fmt(c["objectif"]) if c.get("objectif") else "objectif : aucun, jusqu'a la fin de la saison")
    return l


# ============================================================================== le chateau (calculs purs)
def catalogue(chemin=None):
    """Batiments du jeu (items.json) : {numero: {"nom", "niveau", "taille", "bois", "pierre", "aqua", "duree", "suivant"}}."""
    with open(chemin or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        d = json.load(f)
    n = lambda b, k: int(float(b.get(k) or 0))                                # noqa: E731
    return {int(b["wodID"]): {"nom": b.get("name"), "niveau": n(b, "level"), "taille": (n(b, "width"), n(b, "height")), "bois": n(b, "costWood"),
                              "pierre": n(b, "costStone"), "aqua": n(b, "costAquamarine"), "rubis": n(b, "costC2"), "duree": n(b, "buildDuration"),
                              "suivant": n(b, "upgradeWodID")} for b in d["buildings"]}


def lire_chateau(d, ident):
    """Reponse jaa du chateau des iles -> batiments, terrains, file de construction, ressources ; None si c'est un autre chateau."""
    g = (d or {}).get("gca") if isinstance(d, dict) else None
    try:
        if g["A"][3] != ident:
            return None
        bats = [{"wod": b[0], "oid": b[1], "x": b[2], "y": b[3], "sens": b[4], "fait": b[5], "etat": b[6], "cible": b[16] if len(b) > 16 else -1}
                for b in g["BD"]]
        res = {"id": ident, "batiments": bats, "sols": [list(b[:5]) for b in g["BG"]], "emplacements": list((g.get("scl") or {}).get("OIDL") or [])}
    except (KeyError, TypeError, IndexError):
        return None
    grc, gpa = d.get("grc") or {}, d.get("gpa") or {}
    res.update(bois=float(grc.get("W") or 0), pierre=float(grc.get("S") or 0), aqua=float(grc.get("A") or 0),
               max_bois=float(gpa.get("MRW") or 0), max_pierre=float(gpa.get("MRS") or 0), max_aqua=float(gpa.get("MRA") or 0))
    return res


def taille(wod, sens, cat):
    t = (4, 4) if wod in berimond.COFFRES else cat[wod]["taille"] if wod in cat and all(cat[wod]["taille"]) else berimond.TAILLE_INCONNUE
    return t[::-1] if sens % 2 else t


def cases_de(x, y, t):
    return {(i, j) for i in range(x, x + t[0]) for j in range(y, y + t[1])}


def cases_libres(ch, cat, sauf=None):
    libres = berimond.cases_sol(ch)
    for b in ch["batiments"]:
        if b["oid"] != sauf:
            libres -= cases_de(b["x"], b["y"], taille(b["wod"], b["sens"], cat))
    return libres


def coin(ch):
    """Coin du terrain complet (60 x 60 autour du terrain de depart), ou None."""
    s = next((s for s in ch["sols"] if s[0] == berimond.SOL_DEPART), None)
    return None if s is None else (s[2] - 20, s[3] - 20)


def places_cargos(libres, refus=()):
    """Places de cargos (5 x 10, ou 10 x 5 tournes) dans ces cases : plusieurs facons de remplir, la meilleure -> [(x, y, sens)]. Refait apres
    chaque pose : chaque facon suit un ordre fixe, le total ne peut donc pas baisser."""
    formes, mieux = {0: (5, 10), 1: (10, 5)}, []
    for coins in (sorted(libres), sorted(libres, key=lambda c: (c[1], c[0]))):
        for passes in ([[0], [1]], [[1], [0]], [[0, 1]], [[1, 0]]):
            reste, plan = set(libres), []
            for groupe in passes:
                for x, y in coins:
                    if (x, y) not in reste:
                        continue
                    for s in groupe:
                        c = cases_de(x, y, formes[s])
                        if (x, y, s) not in refus and c <= reste:
                            reste -= c
                            plan.append((x, y, s))
                            break
            if len(plan) > len(mieux):
                mieux = plan
    return mieux


def niveau_cargo(b):
    """Niveau d'un cargo a la fin de ses travaux (0 : pas un cargo)."""
    w = b["cible"] if b["etat"] == EN_AMELIORATION else b["wod"]
    return CARGO.index(w) + 1 if w in CARGO else 0


def preparation(ch, cat, refus=(), grenier_max=NIVEAU_GRENIER):
    """Etapes de preparation qui restent, dans l'ordre du joueur : demolir et ranger les decorations, grenier, agrandissements.
    -> [{"genre", ...}] (les agrandissements et le grenier : tout ce qui reste a payer, pour l'envoi des ressources)."""
    res = []
    for b in ch["batiments"]:
        nom = (cat.get(b["wod"]) or {}).get("nom")
        if b["etat"] == FINI and nom in INUTILES:
            res.append({"genre": "demolir", "oid": b["oid"], "wod": b["wod"], "nom": INUTILES[nom], "bois": 0, "pierre": 0, "file": True})
        elif b["etat"] == FINI and nom == DECORATION:
            res.append({"genre": "deco", "oid": b["oid"], "wod": b["wod"], "bois": 0, "pierre": 0})
    grenier = max((b for b in ch["batiments"] if (cat.get(b["wod"]) or {}).get("nom") == GRENIER), key=lambda b: cat[b["wod"]]["niveau"], default=None)
    monte = False
    if grenier is not None:
        monte = grenier["etat"] != FINI
        w = grenier["cible"] if grenier["etat"] == EN_AMELIORATION and grenier["cible"] in cat else grenier["wod"]
        for _ in range(NIVEAU_GRENIER):
            s = cat.get(cat[w]["suivant"])
            if s is None or s["niveau"] > grenier_max or s["rubis"] or s["nom"] != GRENIER:
                break
            monte = True
            res.append({"genre": "grenier", "oid": grenier["oid"], "wod": cat[w]["suivant"], "niveau": s["niveau"], "bois": s["bois"],
                        "pierre": s["pierre"], "file": True, "attend": grenier["etat"] != FINI})
            w = cat[w]["suivant"]
    n = berimond.nb_extensions(ch)
    ou = [e for e in berimond.extensions_possibles(ch) if e not in refus]
    possibles = [i for i in range(n, len(EXTENSIONS)) if monte or EXTENSIONS[i][0] <= ch["max_bois"] and EXTENSIONS[i][1] <= ch["max_pierre"]]
    for i in possibles:
        res.append({"genre": "agrandir", "bois": EXTENSIONS[i][0], "pierre": EXTENSIONS[i][1], "numero": i + 1, "ou": ou[0] if ou and i == n else None})
    return res


def _forme(sens):
    return (10, 5) if sens % 2 else (5, 10)


def _remplir(region, deja, c):
    """Places de cargos dans ces cases. Chaque carre de 10 x 10 entierement libre en prend 2 sans rien perdre, dans le sens ou il y en a deja le
    plus (moins de deplacements) ; le reste est rempli au mieux."""
    places, reste = [], set(region)
    for x in range(c[0], c[0] + 80, 10):
        for y in range(c[1], c[1] + 80, 10):
            if (x, y) in reste and cases_de(x, y, (10, 10)) <= reste:
                places += max(([(x, y, 0), (x + 5, y, 0)], [(x, y, 1), (x, y + 5, 1)]), key=lambda p: sum(q in deja for q in p))
                reste -= cases_de(x, y, (10, 10))
    return places + (places_cargos(reste) if len(reste) >= 50 else [])


def _carre(x, y, donjon, caserne):
    """Donjon, caserne et 2 places de cargos dans un carre de 20 x 20 : le moins de place perdue possible (verifie en essayant tout sur 20 x 20,
    20 x 60 et 30 x 30). Les 2 places sont sur un cote ; le donjon et la caserne ne bougent pas s'ils tiennent deja dans le reste.
    -> [(place du donjon, place de la caserne, les 2 places)]"""
    res = []
    for bande, zone in (([(x, y + 15, 1), (x + 10, y + 15, 1)], (x, y, 20, 15)), ([(x, y, 1), (x + 10, y, 1)], (x, y + 5, 20, 15)),
                        ([(x + 15, y, 0), (x + 15, y + 10, 0)], (x, y, 15, 20)), ([(x, y, 0), (x, y + 10, 0)], (x + 5, y, 15, 20))):
        zx, zy, l, h = zone
        coins = lambda n: [(zx, zy), (zx + l - n, zy), (zx, zy + h - n), (zx + l - n, zy + h - n)]                          # noqa: E731
        dans = lambda p, n: zx <= p[0] <= zx + l - n and zy <= p[1] <= zy + h - n                                           # noqa: E731
        for d in [p for p in [donjon] if dans(p, 12)] or coins(12):
            pris = cases_de(*d, (12, 12))
            k = next((p for p in [caserne] + coins(6) if dans(p, 6) and not cases_de(*p, (6, 6)) & pris), None)
            if k is not None:
                res.append((d, k, bande))
    return res


def rangement(ch, cat, ranger, refus=(), restent=(), secondes=0.6):
    """Le plus de cargos possible sur le terrain d'aujourd'hui, rotations comprises. Un agrandissement ajoute 2 carres de 10 x 10, donc 4 cargos,
    sans rien deranger : inutile de prevoir le terrain final.
    -> {"places": places des cargos, "suite": [(oid, (x, y, sens))] deplacements a faire dans cet ordre}. ranger False : rien ne bouge.
    restent : batiments a demolir qui ne le seront pas."""
    nom = lambda b: (cat.get(b["wod"]) or {}).get("nom")                      # noqa: E731
    ici = lambda b: (b["x"], b["y"], b["sens"] % 2)                           # noqa: E731
    la = lambda b: cases_de(b["x"], b["y"], taille(b["wod"], b["sens"], cat))             # noqa: E731
    bats = [b for b in ch["batiments"] if b["wod"] not in berimond.COFFRES or ("coffre", b["oid"]) in refus]
    if ranger:                                            # ceux qui vont partir ne comptent pas
        bats = [b for b in bats if b["oid"] in restent or b["oid"] in refus or nom(b) not in INUTILES and nom(b) != DECORATION]
    cargos = [b for b in bats if niveau_cargo(b)]
    sol = berimond.cases_sol(ch)
    libres = sol.difference(*(la(b) for b in bats))
    rester = {"places": [ici(b) for b in cargos] + places_cargos(libres, refus), "suite": []}
    c = coin(ch)
    if not ranger or c is None:
        return rester
    mobiles = [b for b in cargos if b["oid"] not in refus]
    trio = [next((b for b in bats if nom(b) == n and b["oid"] not in refus and taille(b["wod"], 0, cat) == t), None)
            for n, t in ((DONJON, (12, 12)), (CASERNE, (6, 6)), (GRENIER, (5, 10)))]
    donjon, caserne, grenier = trio
    mobiles += [grenier] if grenier else []
    fixes = [b for b in bats if b not in mobiles and b not in (donjon, caserne)]
    sol = sol.difference(*(la(b) for b in fixes))
    deja, choix = {ici(b) for b in mobiles}, []
    garde = [p for b in fixes if niveau_cargo(b) for p in [ici(b)]]

    def noter(places, buts):
        places = [p for p in places if p not in refus]
        bouge = sum(ici(b)[:2] != buts[b["oid"]][:2] for b in (donjon, caserne) if b and b["oid"] in buts)
        if len(places) >= len(mobiles):                   # tous les cargos d'aujourd'hui doivent y tenir
            choix.append((len(places) - bool(grenier) + len(garde), -(bouge * 2 + len(mobiles) - len(deja & set(places))), len(choix), places, buts))
    noter(_remplir(sol.difference(*(la(b) for b in (donjon, caserne) if b)), deja, c), {})
    if donjon and caserne:
        for x in range(c[0], c[0] + 70, 10):
            for y in range(c[1], c[1] + 70, 10):
                carre = cases_de(x, y, (20, 20))
                if not carre <= sol:
                    continue
                autour = _remplir(sol - carre, deja, c)
                for d, k, bande in _carre(x, y, ici(donjon)[:2], ici(caserne)[:2]):
                    noter(autour + bande, {donjon["oid"]: (*d, donjon["sens"] % 2), caserne["oid"]: (*k, caserne["sens"] % 2)})
    # seulement si on y gagne des cargos, et si une suite de deplacements y mene (les meilleurs d'abord, puis les moins longs)
    for nb, _, _, places, buts in sorted(choix, key=lambda e: (-e[0], -e[1], e[2]))[:10]:
        if nb <= len(rester["places"]):
            break
        buts, libre = dict(buts), [p for p in places if p not in deja]
        for b in mobiles:
            if ici(b) in places:
                buts[b["oid"]] = ici(b)
        for b in sorted((b for b in mobiles if b["oid"] not in buts), key=lambda b: (b is not grenier, b["oid"])):
            p = min(libre, key=lambda p: (abs(p[0] - b["x"]) + abs(p[1] - b["y"]), p))
            libre.remove(p)
            buts[b["oid"]] = p
        suite = _suite(ch, cat, bats, buts, [b["oid"] for b in fixes], secondes)
        if suite is not None:
            g = buts[grenier["oid"]] if grenier else None
            return {"places": garde + [p for p in places if p != g], "suite": suite}
    return rester


def _suite(ch, cat, bats, buts, fixes, secondes):
    """Deplacements, dans l'ordre, qui menent tous ces batiments a leur but ; None si rien n'est trouve. Meme recherche que le camp Berimond."""
    camp = {"sols": ch["sols"], "batiments": [dict(b, etat=FINI) for b in bats]}
    ox, oy = berimond.origine(camp)
    dessin = {"batiments": [["#", 1, x - ox, y - oy, s] for x, y, s in buts.values()], "terrains": []}
    tailles = {"niveaux": {}, "tailles": {b["wod"]: taille(b["wod"], 0, cat) for b in bats}}
    suite = berimond.plan_deplacements(camp, dessin, tailles, {o: i for i, o in enumerate(buts)}, fixes, secondes)
    fin = {b["oid"]: (b["x"], b["y"], b["sens"] % 2) for b in bats}
    fin.update(suite)
    return suite if all(fin[o] == p for o, p in buts.items()) else None


def cargos_possibles(ch, cat, niveau_max, places, par_niveau=True, bougent=()):
    """Prochains cargos a poser ou a monter, dans l'ordre choisi par le joueur. places : celles du plan. bougent : cargos qui attendent d'etre
    deplaces (pas en travaux, sinon le jeu refuse ; et rien de neuf n'est pose en attendant).
    par_niveau : tous les cargos au niveau 1, puis tous au niveau 2, etc. Sinon : un cargo jusqu'au niveau maximum, puis le suivant."""
    res = [{"genre": "monter", "oid": b["oid"], "wod": CARGO[niveau_cargo(b)], "niveau": niveau_cargo(b) + 1}
           for b in ch["batiments"] if b["etat"] == FINI and 0 < niveau_cargo(b) < niveau_max and b["oid"] not in bougent]
    libres = cases_libres(ch, cat)
    ou = None if bougent else next((p for p in places if cases_de(p[0], p[1], _forme(p[2])) <= libres), None)
    if ou:
        res.append({"genre": "poser", "wod": CARGO[0], "niveau": 1, "ou": ou})
    for a in res:
        a.update(aqua=cat[a["wod"]]["aqua"], duree=cat[a["wod"]]["duree"], file=True)
    return sorted(res, key=lambda a: (a["niveau"] if par_niveau else a["genre"] == "poser" or -a["niveau"], a.get("oid", 0)))


def points_cargos(ch):
    return sum(POINTS_CARGO[CARGO.index(b["wod"])] for b in ch["batiments"] if b["wod"] in CARGO and b["etat"] in (FINI, EN_AMELIORATION))


# ============================================================================== le module
class ManqueArmee(Exception):
    """Il manque des soldats ou des engins pour l'attaque reglee par le joueur."""


class ModuleIles:
    DUREE_ETAPE = 4
    NOM_MODULE = "ILES"
    # memes outils que le module Berimond (messages, demandes au jeu, passe-temps)
    _noter, _dire, _arret_demande = berimond.ModuleBerimond._noter, berimond.ModuleBerimond._dire, berimond.ModuleBerimond._arret_demande
    _demander, _accelerer = berimond.ModuleBerimond._demander, berimond.ModuleBerimond._accelerer
    _demander_suite, _attendre_envoi = berimond.ModuleBerimond._demander_suite, berimond.ModuleBerimond._attendre_envoi
    _json, _code = staticmethod(berimond.ModuleBerimond._json), staticmethod(berimond.ModuleBerimond._code)

    def __init__(self, jeu, cfg, source, partage=None, sortie=print, horloge=time.time, dormir=None, simulation=False, tables=None, cat=None,
                 fiches_outils=None, fichier_etat=FICHIER_ETAT, verts=None):
        self.jeu, self.cfg, self.source, self.sortie, self.horloge, self.simulation = jeu, cfg, source, sortie, horloge, simulation
        self.dormir = dormir or asyncio.sleep
        self.partage = partage or tours.Partage()
        self.tables = tables or auto.charger(tours.FICHIER_ITEMS)
        self.cat = cat or catalogue()
        self.fiches_outils = fiches_outils
        self.fichier_etat = fichier_etat
        self.nb_attaques, self.max_attaques, self.fini = 0, None, False
        self.dits, self.stock_passes, self.passes_refuses = {}, {}, set()
        self.ile, self.lu_ile, self.fin, self.points = None, float("-inf"), None, None
        self.niveau_joueur, self.debut = None, horloge()
        self.verts = verts or ([dict(source, nom="chateau de depart")] if source else [])      # chateaux du vert qui peuvent envoyer des ressources
        self.grilles = grilles(cfg["attaque"]) if cfg["attaque"]["actif"] else {}
        self.ecurie = None                   # niveau de l'ecurie du chateau des iles (None : pas encore lu)
        # etat du chateau des iles et du chateau de depart
        self.stocks, self.lu_etat, self.etat_rate = {}, float("-inf"), 0
        self.fin_envoi = self.fin_ressources = 0
        self.ressources_pressees = False     # l'envoi de ressources en route merite des passe-temps (bois et pierre des travaux)
        self.pause_presser = self.pause_recharge = self.pause_ressources = self.pause_engins = 0
        # soldats a l'hydromel
        self.hydro = cfg.get("hydromel") if hydromel_actif(cfg) else None
        self.hydro_attendu = 0               # hydromel qu'il faut sur l'ile avant d'envoyer les soldats
        self.hydro_sec = self.hydro_refuse = self.hydro_retour = False      # plus personne ne peut en envoyer ; le jeu refuse ; ils rentrent
        self.envoi_hydro, self.envoi_pain = 0, None      # soldats en route vers l'ile (None : pas connu, bot relance)
        self.ressources_hydromel = False     # l'envoi de ressources en route est de l'hydromel
        self.pause_hydro = self.pause_retour = 0
        self.nourriture_avant = False        # la nourriture ne tiendrait pas jusqu'apres un envoi d'hydromel : elle part d'abord
        self.besoin = None                   # (bois, pierre) voulus au chateau pour la preparation ; mini : le prochain achat
        # chateau
        self.prochain_chateau, self.gratuit, self.refus, self.refus_places = 0, berimond.GRATUITS[0], {}, set()
        self.travaux, self.cargos, self.chateau_fini, self.attente_chateau = None, {}, False, None
        # forts
        self.forts, self.zones, self.lu_carte, self.carte_ratee = {}, [], float("-inf"), 0      # (x, y) -> {"type", "dispo", "victoires"}
        self.ecartes, self.en_route, self.rentrent = {}, {}, {}
        self.refus_commandant, self.gros_refuses = {}, {}       # commandant -> refus de suite ; passe-temps de 5 h ou 24 h refuse -> nouvel essai
        self.pause_attaques, self.refus_suite, self.defaites, self.attaques_arretees = 0, 0, 0, None
        self.absents, self.sans_bonus, self.sans_cour, self.sans_renforts, self.marges = set(), set(), set(), set(), {}
        self.butins, self.manque = {}, None       # butins : position -> butin recu / butin normal du fort
        self.libere = 0                      # jusque-la, rien a attaquer : les commandants servent aux autres modules
        self.places = {}                     # position -> (places en plus au centre, sur un flanc, vagues en plus)
        self.plan, self.bouges = None, []                    # rangement du chateau, et ou en sont ses deplacements ; heures des deplacements
        self.grenier, self.debut_grenier = None, None        # {"niveau", "vise", "reste" (s)} ; debut de l'attente des renforts
        self.sans_stock = []                 # soldats choisis qu'il n'y a ni au chateau de depart ni sur l'ile
        self.pertes = self.points_gagnes = self.aqua_gagnee = 0
        self._charger()
        if isinstance(getattr(jeu, "ecouteurs", None), list):
            jeu.ecouteurs.append(self._ecouter)

    # ---------------------------------------------------------------- etat garde d'un lancement a l'autre
    def _charger(self):
        try:
            with open(self.fichier_etat, encoding="utf-8") as f:
                d = json.load(f)
            t, self.sans_stock = self.horloge(), list(d.get("sans_stock") or [])
            if float(d.get("fin") or 0) <= t:                 # une autre saison
                return
            self.fin = float(d["fin"])
            self.sans_renforts = {int(p) for p in d.get("sans_renforts") or []}
            self.marges = {int(k): float(v) for k, v in (d.get("marges") or {}).items()}
            for p, v in (d.get("libre_a") or {}).items():
                self.partage.libre_a[int(p)] = max(float(v), self.partage.libre_a.get(int(p), 0))
            for lid, e in (d.get("en_route") or {}).items():
                e = dict(e, soldats={int(w): int(q) for w, q in e["soldats"].items()}, fort=tuple(e["fort"]), reprise=True)
                if float(e["arrivee"]) > t:
                    self.en_route[int(lid)] = e
                elif float(e["arrivee"]) + float(e["tt"]) > t:
                    self.rentrent[int(lid)] = float(e["arrivee"]) + float(e["tt"])
            for lid, fin in (d.get("rentrent") or {}).items():
                if float(fin) > t:
                    self.rentrent[int(lid)] = float(fin)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass

    def _sauver(self):
        if not self.fichier_etat:
            return
        t = self.horloge()
        d = {"fin": self.fin, "sans_renforts": sorted(self.sans_renforts), "marges": self.marges,
             "en_route": {str(k): dict(e, fort=list(e["fort"])) for k, e in self.en_route.items()},
             "rentrent": {str(k): v for k, v in self.rentrent.items() if v > t}, "sans_stock": self.sans_stock,
             "libre_a": {str(p): v for p, v in self.partage.libre_a.items() if v > t and p in self.cfg["commandants"]}}
        try:
            os.makedirs(os.path.dirname(self.fichier_etat), exist_ok=True)
            with open(self.fichier_etat + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(self.fichier_etat + ".tmp", self.fichier_etat)
        except OSError:
            pass

    def reprendre(self, avant):
        """Relance apres une coupure : attaques arretees apres trop de defaites : toujours arretees."""
        self.defaites, self.attaques_arretees = avant.defaites, avant.attaques_arretees

    # ---------------------------------------------------------------- messages du jeu
    def _ecouter(self, msg):
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
        except (TypeError, IndexError):
            return
        if code != 0 or cmd not in ("cat", "sce", "sii", "gcu", "gxp"):
            return
        if cmd == "cat":
            return self._retour(payload)
        d = T.json_ou_none(payload)
        if cmd == "sce":
            for e in d if isinstance(d, list) else []:
                if isinstance(e, list) and len(e) == 2 and entier(e[1]) is not None:
                    if e[0] in PASSES:
                        self.stock_passes[e[0]] = e[1]
                    elif e[0] == "IAP":
                        self.points = e[1]
        elif not isinstance(d, dict):
            return
        elif cmd == "sii" and entier(d.get("AP")) is not None:
            self.points = d["AP"]
        elif cmd == "gxp" and entier(d.get("LVL")) is not None:
            self.niveau_joueur = d["LVL"] + (entier(d.get("LL")) or 0)
        elif cmd == "gcu":
            if isinstance(d.get("C1"), (int, float)):
                self.partage.pieces = int(d["C1"])
            if isinstance(d.get("C2"), (int, float)):
                self.partage.rubis = int(d["C2"])

    async def _trouver_ile(self):
        """Notre chateau sur les iles (liste des chateaux du compte)."""
        self.lu_ile = self.horloge()
        d = self._json(await self._demander("jca", {"CID": -1, "KID": 0}, "jaa", 15))
        try:
            o = d["gca"]["O"]
            if entier(o.get("L")) is not None:
                self.niveau_joueur = o["L"] + (entier(o.get("LL")) or 0)
            lignes = [y for x in o["AP"] if isinstance(x, list) for y in (x if x and isinstance(x[0], list) else [x])]
            e = next((x for x in lignes if len(x) >= 4 and x[0] == KID), None)
        except (KeyError, TypeError):
            self._dire("ile", "le jeu n'a pas donne la liste de tes chateaux ; nouvel essai dans 1 min.")
            self.lu_ile = self.horloge() - CHERCHER_CHATEAU + 60
            return False
        if e is None:
            self.ile = None
            self._dire("ile", "pas de chateau sur les iles : pose-le dans le jeu, le bot regarde de nouveau toutes les 15 min.")
            return False
        if self.ile is None or self.ile["id"] != e[1]:
            self.ile, self.forts, self.lu_carte, self.zones = {"id": int(e[1]), "x": int(e[2]), "y": int(e[3])}, {}, float("-inf"), []
        self._dire("ile", None)
        return True

    def _noter_envois(self, d):
        """Reponse kpi / kut / kgt / msk : envois en route vers les iles, fin de la saison."""
        d = d.get("kpi") if isinstance(d.get("kpi"), dict) else d
        t = self.horloge()
        rs = lambda cle: next((e.get("RS") or 0 for e in d.get(cle) or [] if isinstance(e, dict) and e.get("KID") == KID), 0)   # noqa: E731
        self.fin_envoi, self.fin_ressources = t + rs("UT") if rs("UT") else 0, t + rs("RT") if rs("RT") else 0
        if not self.fin_envoi:
            self.envoi_hydro = self.envoi_pain = 0
        g = next((e.get("G") for e in d.get("RT") or [] if isinstance(e, dict) and e.get("KID") == KID), None)
        if isinstance(g, list) or not self.fin_ressources:
            self.ressources_hydromel = any(isinstance(x, list) and x and x[0] == "MEAD" for x in g or [])
        krs = next((e.get("KRS") for e in d.get("UL") or [] if isinstance(e, dict) and e.get("KID") == KID), None)
        if isinstance(krs, (int, float)) and krs > 0:
            if self.fin is not None and t + krs > self.fin + 86400:       # nouvelle saison
                self.sans_renforts, self.marges = set(), {}
            self.fin = t + krs
        return rs

    async def _lire_etat(self, force=False):
        t = self.horloge()
        arrive = any(self.lu_etat < f <= t for f in (self.fin_envoi, self.fin_ressources))
        if not force and t < self.lu_etat + LIRE_ETAT and not arrive:
            return True
        d = self._json(await self._demander("dcl", {"CD": 1}, delai=15))
        stocks = {}
        for k in (d or {}).get("C") or []:
            for x in (k.get("AI") or []) if isinstance(k, dict) else []:
                if isinstance(x, dict) and entier(x.get("AID")) is not None:
                    piles = lambda cle: combat.inventaire_depuis_adi([p for p in x.get(cle) or [] if isinstance(p, list) and len(p) == 2])   # noqa: B023,E731
                    stocks[x["AID"]] = dict(x, royaume=k.get("KID"), soldats=piles("AC"), dehors=piles("TU"))
        if not stocks:
            self._dire("dcl", "le jeu n'a pas donne l'etat des chateaux ; nouvel essai bientot.")
            self.etat_rate += 1
            return False
        self._dire("dcl", None)
        if self.ile["id"] not in stocks:
            self.ile = None                                # la saison a change : le chateau n'existe plus
            self.lu_ile = float("-inf")
            return False
        self.stocks, self.lu_etat, self.etat_rate = stocks, self.horloge(), 0
        rentres = [k for k, v in self.rentrent.items() if v <= self.lu_etat]
        for k in rentres:
            del self.rentrent[k]
        if rentres:
            self._soldats_arrives()
        self._regarder_stock()
        d = self._json(await self._demander("kpi", {}))
        if d is not None:
            self._noter_envois(d)
        if self.points is None:
            self._ecouter(await self._demander("sii", {}) or ())
        if arrive:
            self.prochain_chateau = 0
            self.pause_attaques = min(self.pause_attaques, self.horloge())
            self._soldats_arrives()
        return True

    def _perime(self):
        return self.horloge() - self.lu_etat > ETAT_FRAIS

    def _soldats_arrives(self):
        """Des soldats sont revenus ou arrives : les forts mis de cote faute de soldats sont regardes de nouveau, et les commandants repris."""
        self.ecartes = {k: v for k, v in self.ecartes.items() if v[1] != "soldats"}
        self.libere = 0

    def _regarder_stock(self):
        """Soldats choisis qu'il n'y a nulle part : dit au lancement, et garde pour la page."""
        if not self.cfg["attaque"]["actif"] or not self._source():
            return
        ici, chez = self._ici(), self._source()["soldats"]
        absents = [w for w in self.cfg["soldats"] if not any(ici["soldats"].get(x, 0) + ici["dehors"].get(x, 0) + chez.get(x, 0) for x in tours.deplier([w]))
                   and not any(e["soldats"].get(x) for e in self.en_route.values() for x in tours.deplier([w]))]
        if self.fin_envoi <= self.horloge():
            self._dire("stock", "ATTENTION : dans ton chateau de depart et sur l'ile, il n'y a aucun de ces soldats : %s."
                       % ", ".join(tours.nom_unite(w) for w in absents) if absents else None)
            if absents != self.sans_stock:
                self.sans_stock = absents
                self._sauver()

    def _ici(self):
        return self.stocks.get(self.ile["id"]) or {}

    def _source(self):
        return self.stocks.get(self.source["id"]) if self.source else None

    def _heures_nourriture(self, objectif=False):
        """Heures de nourriture au chateau des iles (None : pas de baisse), en comptant les renforts en route."""
        g = self._ici().get("gpa") or {}
        n = lambda v: float(v) if isinstance(v, (int, float)) else 0.0        # noqa: E731
        mange = n(g.get("DFC")) / 10 * n(g.get("FCR", 100)) / 100
        if self.cfg["recharge"]["actif"] and self.fin_envoi > self.horloge() and not self.fini and not objectif:
            mange = max(mange, (self._a_garder() if not self.hydro or self.envoi_pain is None else self._la(False) + self.envoi_pain) * self._mange())
        net = mange - n(g.get("DF")) / 10
        return (n(self._ici().get("F")) / net, net) if net > 0 else (None, 0)

    @staticmethod
    def _disponible(c, cle):
        """Ce qu'un chateau du vert peut envoyer : tout, sauf un fond de grenier, et 24 h de sa propre nourriture s'il en mange plus qu'il n'en
        produit (en dessous, il est en penurie : 0)."""
        g, n = c.get("gpa") or {}, lambda v: float(v) if isinstance(v, (int, float)) else 0.0
        garde = GARDER_PART * n(g.get("MR" + cle))
        if cle in ("F", "MEAD"):
            gagne, mange, taux = ("DF", "DFC", "FCR") if cle == "F" else ("DMEAD", "DMEADC", "MEADCR")
            garde = max(garde, PENURIE * (n(g.get(mange)) / 10 * n(g.get(taux, 100)) / 100 - n(g.get(gagne)) / 10))
        return max(0, int(n(c.get(cle)) - garde))

    def _mange(self):
        """Nourriture par heure d'un des soldats choisis : le plus gourmand (5 pour les meilleurs ; items.json et capture du 29/12)."""
        return max([self.tables["unites"][w]["mange"] for w in tours.deplier(self.cfg["soldats"]) if w in self.tables["unites"]] or [0]) or 5

    def _a_garder(self):
        """Soldats a garder sur l'ile : le reglage, sans depasser ce que le grenier peut nourrir (un envoi de nourriture a la fois)."""
        voulu, g = self.cfg["recharge"]["garder"], self._ici().get("gpa") or {}
        if not isinstance(g.get("MRF"), (int, float)) or not g["MRF"]:
            return voulu
        pain = (g["MRF"] * PART_NOURRIE / (TRAJET / 3600) + float(g.get("DF") or 0) / 10) / self._mange()
        if not self.hydro:
            return min(voulu, int(pain))
        if not self._hydromel_possible():
            return min(voulu, int(pain) + (0 if self.hydro_retour else self._la(True)))
        return min(voulu, self._hydro_maxi() + int(pain / 2))      # un seul envoi de ressources a la fois, pour la nourriture ou pour l'hydromel

    # ---------------------------------------------------------------- soldats a l'hydromel
    def _la(self, hydro):
        """Soldats choisis sur l'ile ou en attaque : ceux a l'hydromel, ou les autres."""
        ici = self._ici()
        return sum(ici["soldats"].get(w, 0) + ici["dehors"].get(w, 0) for w in tours.deplier(self.cfg["soldats"]) if (w in A_HYDROMEL) == hydro)

    def _utilisables(self):
        return [w for w in tours.deplier(self.cfg["soldats"]) if not (self.hydro_retour and w in A_HYDROMEL)]

    def _hydromel(self):
        """-> (place sur l'ile, reserve, heures devant elle ou None, baisse par heure)"""
        ici, n = self._ici(), lambda v: float(v) if isinstance(v, (int, float)) else 0.0       # noqa: E731
        g = ici.get("gpa") or {}
        boit = n(g.get("DMEADC")) / 10 * n(g.get("MEADCR", 100)) / 100
        if self.envoi_hydro:
            boit = max(boit, (self._la(True) + self.envoi_hydro) * BOIT)
        net, reste = boit - n(g.get("DMEAD")) / 10, n(ici.get("MEAD"))
        return n(g.get("MRMEAD")), reste, reste / net if net > 0 else None, max(0, net)

    def _hydromel_possible(self):
        return bool(self.hydro and self._hydromel()[0] and not (self.hydro_sec or self.hydro_refuse or self.hydro_retour))

    def _hydro_maxi(self):
        """Soldats a l'hydromel qu'on peut avoir sur l'ile : ceux qui existent, sans depasser ce que la reserve peut nourrir entre deux envois."""
        chez = self._source()["soldats"] if self._source() else {}
        return min(self._la(True) + sum(q for w, q in chez.items() if w in self._choisis_hydro()), int(self._hydromel()[0] * PART_NOURRIE / 2 / (TRAJET / 3600) / BOIT))

    def _choisis_hydro(self):
        return [w for w in tours.deplier(self.cfg["soldats"]) if w in A_HYDROMEL]

    def _donneurs_hydromel(self):
        """[(ce qu'il peut envoyer, chateau, nom)] : celui de depart, les autres du vert, puis les autres mondes. Un monde attaque attend."""
        bloques = getattr(self.partage, "royaumes_bloques", None) or ()
        noms = {v["id"]: v["nom"] for v in self.verts}
        rang = {v["id"]: i for i, v in enumerate(self.verts)}
        l = [(rang.get(i, len(rang) + (s.get("royaume") or 0)), i, s) for i, s in self.stocks.items()
             if (i in rang or s.get("royaume") in (1, 2, 3)) and s.get("royaume") not in bloques]
        return [(self._disponible(s, "MEAD"), s, noms.get(i) or NOMS_MONDES[s["royaume"]]) for _, i, s in sorted(l, key=lambda x: x[:2])]

    async def _ramener(self, soldats):
        """Soldats de l'ile vers le chateau de depart -> reponse du jeu."""
        rep = None
        for cid in (self.source["id"], -1):               # au vert, il faut dire quel chateau
            rep = await self._demander("kut", {"SCID": self.ile["id"], "SKID": KID, "TKID": 0, "CID": cid, "A": soldats}, delai=15)
            if rep and rep[1] == 0:
                break
        return rep

    async def _rentrer_hydromel(self, heures):
        t, ici = self.horloge(), self._ici()
        soldats = [[w, q] for w, q in ici["soldats"].items() if q > 0 and w in A_HYDROMEL]
        if not soldats or t < self.pause_retour or not self.source:
            return
        self.pause_retour = t + 300
        if self._perime():                                # une attaque vient peut-etre de partir avec une partie d'entre eux
            if not await self._lire_etat(True):
                self.pause_retour = t + 30
                return
            ici = self._ici()
            soldats = [[w, q] for w, q in ici["soldats"].items() if q > 0 and w in A_HYDROMEL]
            if not soldats:
                self.pause_retour = t + 30
                return
        nb, reste = sum(q for _, q in soldats), "il en reste pour %s" % duree(heures * 3600)
        if self.simulation:
            self.pause_retour = t + 3600
            return self._noter("[SIMULATION] RETOUR : %s soldats hydromel, %s." % (fmt(nb), reste))
        rep = await self._ramener(soldats)
        if not rep or rep[1] != 0:
            return self._dire("retour", "ATTENTION : le jeu refuse le retour des soldats hydromel (%s) ; nouvel essai toutes les 5 min. Ramene-les toi-meme avant "
                              "la penurie." % self._code(rep))
        self._dire("retour", None)
        for w, _ in soldats:
            ici["soldats"][w] = 0
        self._noter("RETOUR : %s soldats hydromel rentrent au chateau de depart, plus assez d'hydromel (%s)." % (fmt(nb), reste))

    async def _ravitailler_hydromel(self, frais=False):
        """Reserve d'hydromel de l'ile : remplie avant l'arrivee des soldats, puis sous le seuil du joueur. Plus personne pour en envoyer : ils rentrent."""
        t = self.horloge()
        if not self.hydro or self.lu_etat == float("-inf"):
            return
        place, reste, heures, net = self._hydromel()
        la, trajet = self._la(True), TRAJET / 3600
        self._dire("bailli", None if place else "ATTENTION : aucune place pour l'hydromel sur l'ile. Mets-y le bailli avec le heros qui stocke l'hydromel. "
                   "En attendant, le bot continue avec les autres soldats.")
        court = heures is not None and heures < self._heures_avance()
        voulu = bool(place) and bool((la or self.envoi_hydro) and (reste < place * self.hydro["seuil"] / 100 or court) or reste < self.hydro_attendu)
        besoin = math.ceil(max(0, place - max(0, reste - net * trajet)) / ARRIVE)
        mini = min(besoin, max(NOURRITURE_MINI * place, net * trajet * MARGE_TRAJET))      # jamais de petit envoi : un seul trajet a la fois
        donneurs = self._donneurs_hydromel()
        dispo, source, nom = next((d for d in donneurs if d[0] >= besoin), None) or max(donneurs, key=lambda d: d[0], default=(0, None, ""))
        if self.hydro_sec:
            mini = min(besoin, max(mini, REPRISE_HYDROMEL * BOIT * self.cfg["recharge"]["garder"]))
        en_route = self.ressources_hydromel and self.fin_ressources > t
        if source is not None and place and dispo >= mini:
            self.hydro_sec = False
        elif voulu and not en_route and donneurs:         # aucun donneur : tous les mondes sont attaques, on attend
            self.hydro_sec = True
        self._dire("hydromel", "plus assez d'hydromel dans tes chateaux : les soldats hydromel ne partent plus%s." % (
            ", et ceux de l'ile rentreront quand il restera moins de %d h" % RETOUR_HYDROMEL if la else "") if self.hydro_sec else None)
        self.hydro_retour = bool(la and not en_route and heures is not None and heures < RETOUR_HYDROMEL and (self.hydro_sec or self.hydro_refuse or not place))
        if self.hydro_retour:
            return await self._rentrer_hydromel(heures)
        if not voulu or self.hydro_sec or source is None or t < self.pause_hydro or self.fin_ressources > t:
            return
        if self._trop_tard():
            return self._dire("envoi-hydromel", "plus d'envoi d'hydromel : il arriverait apres la fin de la saison.")
        # un seul envoi a la fois : la nourriture doit tenir pendant celui-ci et le suivant
        pain, g = self._heures_nourriture()[0], self._ici().get("gpa") or {}
        if pain is not None and pain < self._heures_avance() and (heures is None or pain < heures):
            plein = float(self._ici().get("F") or 0) >= (1 - NOURRITURE_MINI) * float(g.get("MRF") or 0)
            if not (plein and la):                        # grenier plein et trop de soldats pain : pas de soldats a l'hydromel en plus
                self.nourriture_avant = True
                return
        if not frais and self._perime():
            return await self._lire_etat(True) and await self._ravitailler_hydromel(True)
        q, self.pause_hydro = min(besoin, dispo), t + 300
        texte = "%s hydromel%s" % (fmt(q), "" if source["AID"] == self.source["id"] else " depuis : %s" % nom)
        if self.simulation:
            self.pause_hydro = t + 3600
            return self._noter("[SIMULATION] RESSOURCES : %s." % texte)
        rep = await self._demander("kgt", {"SCID": source["AID"], "SKID": source["royaume"], "TKID": KID, "G": [["MEAD", q]]}, delai=15)
        d = self._json(rep)
        self.hydro_refuse = d is None
        if d is None:
            return self._dire("envoi-hydromel", "envoi d'hydromel refuse par le jeu (%s) : %s ; nouvel essai toutes les 5 min, avec les autres soldats en attendant."
                              % (self._code(rep), texte))
        self._dire("envoi-hydromel", None)
        self._noter_envois(d)
        self.fin_ressources, self.ressources_hydromel, self.ressources_pressees = self.fin_ressources or self.horloge() + TRAJET, True, False
        source["MEAD"] = float(source.get("MEAD") or 0) - q
        self._noter("RESSOURCES : %s ; %s." % (texte, await self._presser("2", self.fin_ressources)))

    def _heures_avance(self):
        """Heures de reserve en dessous desquelles un envoi part : un trajet, ou deux si nourriture et hydromel doivent partir l'un apres l'autre
        (pas avec les passe-temps d'un trajet entier : l'envoi arrive tout de suite)."""
        deux = self._la(True) and self._la(False) and not (self._codes_envoi() and self._reste_apres(TRAJET, self._codes_envoi()) <= 0)
        return TRAJET / 3600 * MARGE_TRAJET * (2 if deux else 1)

    async def _envoyer_ressources(self):
        """Un seul envoi de ressources a la fois : l'hydromel d'abord, sauf si la nourriture manque plus tot."""
        ordre, self.nourriture_avant = [self._ravitailler_hydromel, self._ravitailler], False
        if self.hydro and self.ile and self.stocks:
            pain, hydro = self._heures_nourriture()[0], self._hydromel()[2]
            if self._la(True) and pain is not None and pain < self._heures_avance() and (hydro is None or pain < hydro):
                self.nourriture_avant = True
                ordre.reverse()
        for f in ordre:
            await f()

    def _attend_grenier(self):
        """Le grenier des iles va etre agrandi dans l'heure : les soldats attendent, pour partir tous en un seul envoi."""
        h, t = self.cfg["chateau"], self.horloge()
        if not (h["actif"] and h["preparer"]):
            return False
        self.debut_grenier = self.debut_grenier or t
        if self.grenier is None:                          # chateau pas encore lu
            return t < self.debut_grenier + 120
        return t < self.debut_grenier + ATTENTE_RENFORTS and self.grenier["niveau"] < self.grenier["vise"] and self.grenier["reste"] <= ATTENTE_RENFORTS

    # ---------------------------------------------------------------- envois depuis le vert
    def _vert_bloque(self):
        return 0 in (getattr(self.partage, "royaumes_bloques", None) or ())

    async def _passe_envoi(self, sorte):
        async def passe(code, restant):
            rep = await self._demander("msk", {"MST": code, "KID": str(KID), "TT": sorte})
            if rep and rep[1] == tours.CODE_PLUS_DE_PASSE:
                tours.noter_passe_vide(self.jeu, self.stock_passes, code)
            d = self._json(rep)
            return None if d is None else self._noter_envois(d)("UT" if sorte == "1" else "RT")
        return passe

    def _codes_envoi(self):
        return [c for c in self.cfg["passes"]["codes"] if c in PASSES_ENVOI] if self.cfg["passes"]["envois"] else []

    def _reste_apres(self, secondes, codes):
        """Ce qui reste d'une attente une fois utilises les passe-temps `codes` qu'il y a EN STOCK (stock pas connu : aucun)."""
        tours.stock_passes(self.jeu, self.stock_passes, codes)
        for c in GROS_PASSES:
            if c in codes:
                secondes -= PASSES[c] * min(int(max(0, secondes - self.gratuit) // PASSES[c]), max(0, self.stock_passes.get(c, 0)))
        return max(0, secondes - sum(PASSES[c] * max(0, self.stock_passes.get(c, 0)) for c in codes if c not in GROS_PASSES))

    def _trop_tard(self, marge=0):
        """Un envoi parti maintenant arriverait-il apres la fin de la saison (passe-temps en stock compris) ?"""
        return self.fin is not None and self.horloge() + self._reste_apres(TRAJET, self._codes_envoi()) + marge > self.fin

    async def _presser_en_route(self):
        """Envoi deja en route (relance du bot, passe-temps recus depuis) : raccourci s'il y a des passe-temps en stock."""
        t, codes = self.horloge(), self._codes_envoi()
        if not codes or t < self.pause_presser or self.simulation:
            return
        self.pause_presser = t + 300
        for sorte, fin, nom in (("1", self.fin_envoi, "renforts"), ("2", self.fin_ressources, "ressources")):
            if fin > t + 60 and (sorte == "1" or self._ressources_urgentes()) and self._reste_apres(fin - t, codes) < fin - t:
                self._noter("PASSE-TEMPS pour les %s en route : %s." % (nom, await self._presser(sorte, fin)))

    async def _presser(self, sorte, fin):
        restant, codes = max(0, fin - self.horloge()), self._codes_envoi()
        if codes and restant > 0:
            restant = await self._accelerer(restant, codes, await self._passe_envoi(sorte))
        if restant <= 0:                                  # arrive : tout est relu
            self.lu_etat = float("-inf")
            self.prochain_chateau = self.pause_attaques = 0
            self._soldats_arrives()
        return "arrivee : tout de suite" if restant <= 0 else "arrivee dans %s" % duree(restant)

    def _engins_voulus(self):
        """Engins a garder sur l'ile. -> ([(sorte, % a annuler par ces engins)], {engin: nombre} des attaques reglees par le joueur)."""
        a, fois = self.cfg["attaque"], ATTAQUES_ENGINS * len(self.cfg["commandants"])
        if not a["actif"]:
            return [], {}
        forts, exacts = [FORTS[t] for t in automatiques(a)], {}
        sortes = [(n, fois * cotes * max(f[n] if n != "distance" else 0 if f["faible"] else 175 for f in forts))
                  for n, cotes in (("mur", 3), ("porte", 1), ("fosse", 3), ("distance", 3))] if forts else []
        for t, g in self.grilles.items():
            compte, niveau = {}, FORTS[t]["niveau"]
            for v in cases.vagues_de(g, max(1, self.cfg["vagues_base"])):
                for c in "LMR":
                    for w, q in v[c]["T"]:
                        compte[w] = compte.get(w, 0) + (q or (combat.outils_front(niveau) if c == "M" else combat.outils_flanc(niveau)))
            for w, q in compte.items():
                exacts[w] = max(exacts.get(w, 0), q * fois)
        return [x for x in sortes if x[1] > 0], exacts

    def _engins_a_envoyer(self, ici, chez):
        """-> {engin: (nombre a envoyer, il en reste moins de la moitie)}"""
        la = lambda w: ici["soldats"].get(w, 0) + ici["dehors"].get(w, 0)      # noqa: E731
        sortes, exacts = self._engins_voulus()
        res = {w: (min(n - la(w), chez.get(w, 0)), la(w) < n * SEUIL_ENGINS) for w, n in exacts.items() if la(w) < n}
        for sorte, besoin in sortes:
            fiches = sorted(((self.tables["engins"][w][sorte], w) for w in ENGINS if self.tables["engins"].get(w, {}).get(sorte)), reverse=True)
            a = sum(e * la(w) for e, w in fiches)
            manque, peu = besoin - a, a < besoin * SEUIL_ENGINS
            for e, w in fiches:                           # les plus forts d'abord : ils prennent moins de place dans l'attaque
                deja = res.get(w, (0, False))
                q = min(math.ceil(max(0, manque) / e), chez.get(w, 0) - deja[0])
                if q > 0:
                    res[w] = (deja[0] + q, deja[1] or peu)
                    manque -= q * e
        return res

    def _noter_places(self, cmds, bonus):
        for p, b in bonus.items():
            self.places[p] = (int(b[auto.PLACES_CENTRE]), int(b[auto.PLACES_FLANC]), int(b[auto.VAGUES]))

    async def _lire_places(self):
        """Places et vagues en plus de chaque commandant (equipement), avant le premier envoi : sans elles, il partirait trop peu de soldats."""
        if self.places or not self.grilles:
            return
        d = self._json(await self._demander("gli", {}, delai=10))
        cmds = tours.positions_commandants({"gli": d}) if isinstance((d or {}).get("C"), list) else []
        self._noter_places(cmds, {p: auto.bonus(cmds[p - 1], self.tables) for p in self.cfg["commandants"] if p <= len(cmds)})

    def _soldats_exacts(self):
        """Soldats des attaques reglees par le joueur : de quoi en faire une par commandant, avec les places de chacun."""
        res = {}
        for t, g in self.grilles.items():
            compte, niveau = {}, FORTS[t]["niveau"]
            for p in self.cfg["commandants"]:
                centre, flanc, plus = self.places.get(p, (0, 0, 0))
                for v in cases.vagues_de(g, max(1, self.cfg["vagues_base"] + plus)):
                    for c in "LMR":
                        place = combat.soldats_centre(niveau, centre) if c == "M" else combat.soldats_flanc(niveau, flanc)
                        for w, q in cases._voulus(cases.fusionner(v[c]["U"]), place, lambda w: place)[0].items():       # noqa: B023
                            compte[w] = compte.get(w, 0) + q
                for w, q in g.get("cour", []):
                    compte[w] = compte.get(w, 0) + q
            for w, q in compte.items():
                res[w] = max(res.get(w, 0), q)
        return res

    async def _recharger(self, frais=False):
        """Soldats et engins : ce qui manque pour en garder assez sur l'ile."""
        r, t = self.cfg["recharge"], self.horloge()
        if not r["actif"] or t < self.pause_recharge or self.fin_envoi > t or not self._source() or self.lu_etat == float("-inf"):
            return
        ici, chez = self._ici(), self._source()["soldats"]
        choisis = self._utilisables()
        total = sum(ici["soldats"].get(w, 0) + ici["dehors"].get(w, 0) for w in choisis)
        engins = self._engins_a_envoyer(ici, chez) if t >= self.pause_engins else {}
        presse = any(q and u for q, u in engins.values())
        garder, voulus, possible = self._a_garder(), r["garder"], self._hydromel_possible()
        if not possible:
            self.hydro_attendu = 0
        soldats = total < garder * SEUIL_RECHARGE or self.manque and total < garder
        if garder < voulus and total < garder and self._attend_grenier():
            return self._dire("recharge", "renforts en attente : le grenier des iles grandit d'abord, puis les %s soldats partent ensemble." % fmt(voulus))
        self._dire("nourris", "renforts limites a %s soldats : le grenier des iles ne peut pas en nourrir plus pour l'instant." % fmt(garder)
                   if garder < voulus else None)
        if not soldats and not presse:
            return self._dire("recharge", None)
        if self._vert_bloque():
            return self._dire("recharge", "renforts en attente : la defense protege tes chateaux du vert.")
        if self._trop_tard(TRAJET):
            return self._dire("recharge", "plus de renforts : la saison finit bientot.")
        if not frais and self._perime():
            return await self._lire_etat(True) and await self._recharger(True)
        voulu, envoi, permis = max(1, garder - total), [], {False: 10 ** 9, True: 0}
        if possible:                                      # l'hydromel d'abord : ces soldats partent quand il est sur l'ile
            la = self._la(True)
            permis[True] = min(voulu, max(0, self._hydro_maxi() - la), sum(q for w, q in chez.items() if w in A_HYDROMEL and w in choisis))
            if permis[True]:
                place, reste, _, _ = self._hydromel()
                besoin = min(0.95 * place, max(place * self.hydro["seuil"] / 100, (la + permis[True]) * BOIT * TRAJET / 3600 * MARGE_TRAJET))
                if reste < besoin:
                    self.hydro_attendu = besoin
                    return self._dire("recharge", "renforts en attente : l'hydromel arrive d'abord sur l'ile, puis les soldats partent.")
            permis[False] = voulu - permis[True]
        self.hydro_attendu = 0
        self.pause_recharge = t + 300
        await self._lire_places()
        if self.hydro:
            choisis = sorted(choisis, key=lambda w: w not in A_HYDROMEL)
        exacts = [(x, n) for w, n in self._soldats_exacts().items() for x in tours.deplier([w])[:1]]
        exacts = [(w, n - ici["soldats"].get(w, 0) - ici["dehors"].get(w, 0)) for w, n in exacts]
        for w, n in exacts + [(w, voulu) for w in choisis]:       # d'abord ceux des attaques reglees, puis le prefere
            deja = next((p for p in envoi if p[0] == w), None)
            q = min(voulu, n, chez.get(w, 0) - (deja[1] if deja else 0), permis[w in A_HYDROMEL])
            if q > 0:
                if deja:
                    deja[1] += q
                else:
                    envoi.append([w, q])
                voulu -= q
                permis[w in A_HYDROMEL] -= q
        engins = {w: q for w, (q, _) in engins.items() if q > 0}
        if not envoi:                                     # le jeu veut au moins un soldat avec les engins
            return self._dire("recharge", "renforts impossibles : plus aucun des soldats choisis dans le chateau de depart.")
        texte = ", ".join("%s soldats (%s)" % (fmt(q), tours.nom_unite(w)) for w, q in envoi) + (" et %s engins" % fmt(sum(engins.values())) if engins else "")
        if self.simulation:
            self.pause_recharge = t + 3600
            return self._noter("[SIMULATION] RENFORTS : %s." % texte)
        demande = {"SCID": self.source["id"], "SKID": 0, "TKID": KID, "CID": -1}
        rep = await self._demander("kut", dict(demande, A=envoi + [[w, q] for w, q in engins.items()]), delai=15)
        if engins and rep and rep[1] != 0:
            self.pause_engins = self.horloge() + berimond.PAUSE_ENGINS
            self._noter("   le jeu refuse l'envoi avec les engins (%s) : les soldats partent sans." % self._code(rep))
            rep = await self._demander("kut", dict(demande, A=envoi), delai=15)
        d = self._json(rep)
        if d is None:
            return self._dire("recharge", "renforts refuses par le jeu (%s) : %s ; nouvel essai dans 5 min." % (self._code(rep), texte))
        self._dire("recharge", None)
        self._noter_envois(d)
        self.fin_envoi = self.fin_envoi or self.horloge() + TRAJET
        self.envoi_hydro = sum(q for w, q in envoi if w in A_HYDROMEL)
        self.envoi_pain = sum(q for _, q in envoi) - self.envoi_hydro
        self.manque = None
        self._noter("RENFORTS : %s ; %s." % (texte, await self._presser("1", self.fin_envoi)))

    async def _ravitailler(self, frais=False):
        """Nourriture des soldats, bois et pierre de la preparation : un seul envoi a la fois (regle du jeu)."""
        t, ici, verts = self.horloge(), self._ici(), [v for v in self.verts if v["id"] in self.stocks]
        if t < self.pause_ressources or self.fin_ressources > t or not verts or self.lu_etat == float("-inf"):
            return
        gpa = ici.get("gpa") or {}
        heures, net = self._heures_nourriture()
        trajet, grenier, reste = TRAJET / 3600, float(gpa.get("MRF") or 0), float(ici.get("F") or 0)
        # moins de 20 % du grenier, ou plus tot si ce qui reste ne tient pas le temps du trajet : pas besoin de passe-temps.
        # Trop de soldats (meme un grenier plein ne tient pas un trajet) et des passe-temps pour tout le trajet : 20 %, le moins d'envois possible
        trop = heures is not None and net * trajet * MARGE_TRAJET > grenier > 0
        presse = trop and self._codes_envoi() and self._reste_apres(TRAJET, self._codes_envoi()) <= 0
        self._dire("trop", "ATTENTION : trop de soldats pour le grenier des iles : meme plein, il ne tient pas le temps d'un envoi (%s). %s" % (
            duree(TRAJET), "Chaque envoi coute des passe-temps : agrandis le grenier ou ramene des soldats." if presse
            else "Des soldats peuvent deserter : agrandis le grenier ou ramene des soldats.") if trop and self.cfg["recharge"]["actif"] else None)
        voulus, mini, faim = {}, {}, self.cfg["recharge"]["actif"] and heures is not None and (reste < NOURRITURE_MINI * grenier
                                                                                              or heures < trajet * MARGE_TRAJET and not presse)
        if self.cfg["recharge"]["actif"] and heures is not None and (faim or self.besoin or self.nourriture_avant):
            voulus["F"], mini["F"] = grenier, 0
        if self.besoin:
            for cle, maxi, i in (("W", "MRW", 0), ("S", "MRS", 1)):
                voulus[cle], mini[cle] = min(float(gpa.get(maxi) or 0), self.besoin["voulu"][i]), self.besoin["mini"][i]

        def plan(chateau):
            """Ce que ce chateau peut envoyer -> (envoi, nourriture qui manque, ressources qui manquent)"""
            g, court, manque = {}, 0, []
            for cle, v in voulus.items():
                a = float(ici.get(cle) or 0)
                if cle == "F":
                    a = max(0, a - net * trajet)              # ce qui sera mange pendant le trajet
                besoin = math.ceil(max(0, v - a) / ARRIVE)
                q = min(besoin, self._disponible(chateau, cle))
                if cle == "F" and q < NOURRITURE_MINI * grenier:
                    q = 0                                 # jamais de petit envoi : un seul trajet a la fois
                if cle == "F" and q < besoin and (faim or heures < 2 * trajet * MARGE_TRAJET):      # l'envoi suivant viendrait trop tard
                    court = besoin - q
                if a + q * ARRIVE < mini[cle] - 1:
                    manque.append({"W": "de bois", "S": "de pierre"}[cle])
                if q >= 100:
                    g[cle] = q
            if manque:                                    # pas de quoi payer la prochaine etape : ni bois ni pierre envoyes pour rien
                g = {k: q for k, q in g.items() if k == "F"}
            return g, court, manque
        plans = [(plan(self.stocks[v["id"]]), i, v) for i, v in enumerate(verts)]
        (g, _, manque), rang, depart = min(plans, key=lambda x: (x[0][1], bool(x[0][2]), x[1]))      # celui de depart, sinon le 1er qui a tout
        source = self.stocks[depart["id"]]
        self._dire("ressources", "pas assez %s dans tes chateaux du vert pour la suite du chateau des iles." % " et ".join(manque) if manque else None)
        if faim and heures < 2 and "F" not in g:
            self._dire("faim", "ATTENTION : moins de 2 h de nourriture sur l'ile et rien a envoyer : des soldats vont deserter.")
        elif not faim or "F" in g:
            self._dire("faim", None)
        self.pause_ressources = t + 300
        if not g:
            if not manque and not faim:
                self.pause_ressources = t + LIRE_ETAT     # rien a envoyer : le grenier est regarde a chaque lecture
            return
        if self._vert_bloque():
            return self._dire("ressources", "envoi de ressources en attente : la defense protege tes chateaux du vert.")
        if self._trop_tard():
            return self._dire("ressources", "plus d'envoi de ressources : il arriverait apres la fin de la saison.")
        if not frais and self._perime():
            self.pause_ressources = 0
            return await self._lire_etat(True) and await self._ravitailler(True)
        noms = {"W": "bois", "S": "pierre", "F": "nourriture"}
        texte = ", ".join("%s %s" % (fmt(g[k]), noms[k]) for k in "WSF" if k in g) + (" depuis : %s" % depart["nom"] if rang else "")
        if self.simulation:
            self.pause_ressources = t + 3600
            return self._noter("[SIMULATION] RESSOURCES : %s." % texte)
        rep = await self._demander("kgt", {"SCID": depart["id"], "SKID": 0, "TKID": KID, "G": [[k, g[k]] for k in "WSF" if k in g]}, delai=15)
        d = self._json(rep)
        if d is None:
            return self._dire("ressources", "envoi de ressources refuse par le jeu (%s) : %s ; nouvel essai dans 5 min." % (self._code(rep), texte))
        self._noter_envois(d)
        self.fin_ressources = self.fin_ressources or self.horloge() + TRAJET
        self.pause_ressources, self.ressources_hydromel = 0, False
        for k, q in g.items():
            source[k] = float(source.get(k) or 0) - q
        # passe-temps : pour le bois et la pierre des travaux ; pour la nourriture, seulement si elle manquerait avant l'arrivee
        self.ressources_pressees = "W" in g or "S" in g
        suite = await self._presser("2", self.fin_ressources) if self._ressources_urgentes() else "arrivee dans %s" % duree(self.fin_ressources - self.horloge())
        self._noter("RESSOURCES : %s ; %s." % (texte, suite))

    def _ressources_urgentes(self):
        heures, _ = self._heures_nourriture()
        depuis = (self.horloge() - self.lu_etat) / 3600 if self.lu_etat > float("-inf") else 0
        return self.ressources_pressees or self.ressources_hydromel or heures is not None and heures - depuis < (self.fin_ressources - self.horloge()) / 3600

    # ---------------------------------------------------------------- le chateau
    async def _ouvrir(self):
        rep = await self._demander("jca", {"CID": self.ile["id"], "KID": KID}, "jaa", 15)
        ch = lire_chateau(self._json(rep), self.ile["id"])
        self._dire("ouvrir", None if ch else "chateau des iles pas lu (%s) ; nouvel essai dans 1 min." % self._code(rep))
        if ch:
            self.ecurie = max((n for w, (n, _) in tours.ECURIES.items() if any(b["wod"] == w and b["etat"] == FINI for b in ch["batiments"])), default=0)
            n = [niveau_cargo(b) for b in ch["batiments"] if niveau_cargo(b)]
            self.cargos = {"nb": len(n), "niveaux": {str(k): n.count(k) for k in sorted(set(n))}, "points": points_cargos(ch), "aqua": int(ch["aqua"])}
        return ch

    def _passes_pour(self, b):
        p = self.cfg["passes"]
        n = niveau_cargo(b)
        return p["codes"] if (p["cargos"] and n <= p["cargos_niveau"] if n else p["preparation"]) else []

    async def _finir(self, b):
        """Travaux en cours : passe-temps permis, puis fin gratuite. -> secondes a attendre (0 : fini)."""
        fiche = self.cat.get(b["cible"] if b["etat"] == EN_AMELIORATION else b["wod"])
        if fiche is None or self.simulation:
            return 300
        restant = max(0, (fiche["duree"] / 2 if b["etat"] == EN_DEMOLITION else fiche["duree"]) - b["fait"])

        async def passe(code, reste):
            rep = await self._demander("msb", {"OID": b["oid"], "MST": code})
            if rep and rep[1] == tours.CODE_PLUS_DE_PASSE:
                tours.noter_passe_vide(self.jeu, self.stock_passes, code)
            return max(0, reste - PASSES[code]) if rep and rep[1] == 0 else None
        for _ in range(len(berimond.GRATUITS) + 1):
            if restant > self.gratuit:
                codes = self._passes_pour(b)
                tours.stock_passes(self.jeu, self.stock_passes, codes)
                for code in GROS_PASSES:
                    while code in codes and restant - self.gratuit >= PASSES[code] and self.stock_passes.get(code, 1) > 0 \
                            and self.gros_refuses.get(code, 0) <= self.horloge():
                        neuf = await passe(code, restant)
                        if neuf is None:                  # plus en stock, ou refuse : pas redemande avant 1 h
                            self.gros_refuses[code] = self.horloge() + 3600
                            self._noter("   passe-temps %s refuse par le jeu%s." % (NOMS_PASSES[code], " : plus en stock" if self.stock_passes.get(code, 1) <= 0 else ""))
                            break
                        restant = neuf
                restant = await self._accelerer(restant, [c for c in codes if c not in GROS_PASSES], passe, self.gratuit)
                if restant > self.gratuit:
                    return max(3, restant - self.gratuit + 2)
            if restant <= 0:
                return 3
            if not self.gratuit:
                return restant + 2
            avant = self.partage.rubis
            rep = await self._demander("fco", {"OID": b["oid"], "FS": 1})
            if rep and rep[1] == 0:
                if avant is not None and self.partage.rubis is not None and self.partage.rubis < avant:
                    self.gratuit = 0
                    self._noter("   ATTENTION : la fin gratuite a coute %d rubis : le bot ne l'utilise plus." % (avant - self.partage.rubis))
                return 0
            if rep and rep[1] == berimond.CODE_PAS_GRATUIT:
                self.gratuit = next((g for g in berimond.GRATUITS if g < min(self.gratuit, restant + 1)), 0)
                continue
            return 5
        return max(3, restant + 2)

    def _duree_reelle(self, a):
        """Duree d'un cargo une fois retires les passe-temps permis et en stock."""
        p = self.cfg["passes"]
        if not p["cargos"] or a["niveau"] > p["cargos_niveau"]:
            return a["duree"]
        return self._reste_apres(a["duree"], p["codes"])

    def _grenier_max(self, ch):
        """Niveau du grenier a viser : sans passe-temps, le 3e ; plus haut seulement si le stock couvre la duree des travaux (a moins de 5 h pres)."""
        p, res = self.cfg["passes"], NIVEAU_GRENIER_LENT
        b = max((b for b in ch["batiments"] if (self.cat.get(b["wod"]) or {}).get("nom") == GRENIER), key=lambda b: self.cat[b["wod"]]["niveau"], default=None)
        if b is None or not p["preparation"] or not p["codes"]:
            return res
        w, total = b["cible"] if b["etat"] == EN_AMELIORATION and b["cible"] in self.cat else b["wod"], 0
        res = max(res, self.cat[w]["niveau"])
        while res < NIVEAU_GRENIER and self.cat[w]["suivant"] in self.cat:
            w = self.cat[w]["suivant"]
            total += self.cat[w]["duree"]
            if self.cat[w]["niveau"] > NIVEAU_GRENIER_LENT:
                if self._reste_apres(total, p["codes"]) > ATTENTE_GRENIER:
                    break
                res = self.cat[w]["niveau"]
        self._dire("grenier", None if res >= NIVEAU_GRENIER else "CHATEAU : pas assez de passe-temps en stock pour monter le grenier plus haut que le "
                                                                 "niveau %d ; le bot fait les cargos sans attendre." % res)
        return res

    def _suivre_grenier(self, ch, vise):
        """Niveau du grenier et temps qu'il faut encore pour celui vise, passe-temps compris (les renforts l'attendent s'il est proche)."""
        b = max((b for b in ch["batiments"] if (self.cat.get(b["wod"]) or {}).get("nom") == GRENIER), key=lambda b: self.cat[b["wod"]]["niveau"], default=None)
        if b is None:
            self.grenier = {"niveau": 0, "vise": 0, "reste": 0}
            return
        w, reste = b["wod"], 0
        niveau = self.cat[w]["niveau"]
        while self.cat[w]["niveau"] < vise and self.cat[w]["suivant"] in self.cat:
            w = self.cat[w]["suivant"]
            reste += self.cat[w]["duree"]
        if b["etat"] == EN_AMELIORATION:
            reste -= b["fait"]
        if self.grenier and self.grenier["niveau"] != niveau:       # il vient de grandir : la place est relue avant l'envoi des soldats
            self.lu_etat = float("-inf")
        p = self.cfg["passes"]
        self.grenier = {"niveau": niveau, "vise": vise, "reste": self._reste_apres(max(0, reste), p["codes"] if p["preparation"] else [])}

    def _plan(self, ch, restent=()):
        """Rangement du chateau ; recalcule seulement quand le terrain ou un batiment a change autrement que prevu."""
        ranger = self.cfg["chateau"]["preparer"] and len([h for h in self.bouges if h > self.horloge() - 3600]) < DEPLACEMENTS_MAX
        ou = {b["oid"]: (b["x"], b["y"], b["sens"] % 2) for b in ch["batiments"] if b["wod"] not in berimond.COFFRES}
        cle = (ranger, tuple(map(tuple, ch["sols"])), frozenset(self.refus_places), tuple(sorted(restent)))
        p = self.plan
        if p and p["cle"] == cle:
            if p["suite"] and ou == {**p["ou"], p["suite"][0][0]: p["suite"][0][1]}:          # le deplacement prevu est fait
                p["suite"], p["ou"] = p["suite"][1:], ou
            if ou == p["ou"]:
                return p
            if not p["suite"]:                            # un cargo pose a sa place, un batiment demoli : le rangement tient toujours
                neufs = {b["oid"] for b in ch["batiments"] if niveau_cargo(b)} - set(p["ou"])
                if all(ou[o] in p["places"] for o in neufs) and all(o in neufs or p["ou"].get(o) == v for o, v in ou.items()):
                    p["ou"] = ou
                    return p
        self.plan = dict(rangement(ch, self.cat, ranger, self.refus_places, restent), cle=cle, ou=ou)
        return self.plan

    def _choisir(self, ch, libre):
        """Prochaine action au chateau, ou None ; fixe self.besoin (bois, pierre) et self.attente_chateau."""
        c, t = self.cfg["chateau"], self.horloge()
        self.besoin, self.attente_chateau, self.chateau_fini = None, None, False
        refuse = lambda a: max(self.refus.get((a["genre"], a.get("oid")), 0), self.refus.get(("pause", a["genre"]), 0)) > t      # noqa: E731
        etapes = []
        if c["preparer"]:
            vise = self._grenier_max(ch)
            self._suivre_grenier(ch, vise)
            etapes = preparation(ch, self.cat, self.refus_places, vise)
        bois, pierre = ch["bois"], ch["pierre"]
        codes = self.cfg["passes"]["codes"] if self.cfg["passes"]["preparation"] else []

        def reste(a):
            fiche = self.cat[a["wod"]]["duree"]
            return self._reste_apres(fiche / 2 if a["genre"] == "demolir" else fiche, codes)

        def finie_a_temps(a):
            return not a.get("file") or self.fin is None or t + reste(a) + MARGE_FIN < self.fin
        partent = [a for a in etapes if a["genre"] in ("demolir", "deco")]
        etapes = [a for a in etapes if finie_a_temps(a)]
        for a in etapes:
            if a["genre"] in ("demolir", "grenier") and reste(a) - self.gratuit > TRAVAIL_LONG:
                a["longue"] = reste(a)
        en_cours = {b["oid"]: self.cat[b["wod"]]["duree"] / 2 - b["fait"] for b in ch["batiments"] if b["etat"] == EN_DEMOLITION and b["wod"] in self.cat}
        en_cours = {o: s for o, s in en_cours.items() if s - self.gratuit > TRAVAIL_LONG}
        cargo = self._duree_reelle({"niveau": 1, "duree": self.cat[CARGO[0]]["duree"]})
        if self.fin is None or (3 if cargo > self.gratuit else 4 / 3) * (sum(a.get("longue", 0) for a in etapes) + sum(en_cours.values())) < self.fin - t:
            en_cours = {}                                 # largement le temps : tout preparer d'abord
            longues = []
        else:
            longues, etapes = [a for a in etapes if a.get("longue")], [a for a in etapes if not a.get("longue")]
        # ce qui ne partira pas, ou pas tout de suite, reste a sa place dans le plan : des cargos vont deja autour
        restent = [a["oid"] for a in partent if a not in etapes] + list(en_cours)
        plan = self._plan(ch, restent)
        # ranger : apres les demolitions, avant ce qui se paie, et seulement si un cargo de plus peut encore etre fini
        suite = plan["suite"] if finie_a_temps({"file": True, "genre": "poser", "wod": CARGO[0]}) else []
        if suite and not any(a in etapes for a in partent) and not any(b["etat"] == EN_DEMOLITION and b["oid"] not in restent for b in ch["batiments"]):
            b = next(b for b in ch["batiments"] if b["oid"] == suite[0][0])
            if b["etat"] == FINI:
                etapes.insert(0, {"genre": "deplacer", "oid": b["oid"], "wod": b["wod"], "ou": suite[0][1], "bois": 0, "pierre": 0})
        def premiere(liste):
            nonlocal bois, pierre
            for a in liste:
                if refuse(a) or a.get("attend") or a["genre"] == "agrandir" and not a["ou"]:
                    continue
                if a["bois"] > ch["max_bois"] or a["pierre"] > ch["max_pierre"]:
                    continue                              # il faut d'abord un plus grand grenier
                if a["bois"] > bois or a["pierre"] > pierre:
                    payables = [e for e in etapes + longues if e["bois"] <= ch["max_bois"] and e["pierre"] <= ch["max_pierre"]]
                    self.besoin = self.besoin or {"mini": (a["bois"] + ch["bois"] - bois, a["pierre"] + ch["pierre"] - pierre),
                                                  "voulu": (sum(e["bois"] for e in payables), sum(e["pierre"] for e in payables))}
                    self.attente_chateau = self.attente_chateau or "attend %s bois et %s pierre" % (fmt(a["bois"]), fmt(a["pierre"]))
                    return None
                if a.get("file") and not libre:           # la file est prise : ses ressources lui sont gardees
                    if a["genre"] == "grenier" and bois == ch["bois"]:
                        bois, pierre = bois - a["bois"], pierre - a["pierre"]
                    continue
                return a
        a = premiere(etapes)
        if a is not None:
            return a
        if not libre:
            return None
        suite = cargos_possibles(ch, self.cat, c["niveau_max"], plan["places"], c.get("par_niveau", True), {o for o, _ in suite})
        a_temps = [a for a in suite if self.fin is None or t + self._duree_reelle(a) + MARGE_FIN < self.fin]
        a_temps = [a for a in a_temps if a["aqua"] <= ch["max_aqua"]] or a_temps      # grenier trop petit pour l'un : les autres d'abord
        a = next((a for a in a_temps if not refuse(a)), None)
        # les cargos passent avant un long travail : un nouveau, ou un niveau vite fini, ou n'importe lequel si la saison finit bientot ;
        # aucun de possible tout de suite : le long travail, sauf si la saison finit bientot et qu'il reste de la place pour un cargo
        proche = self.fin is not None and self.fin - t < FIN_PROCHE
        if a is not None and a["aqua"] <= ch["aqua"] and (not longues or proche or a["genre"] == "poser" or self._duree_reelle(a) <= TRAVAIL_LONG):
            return a
        place = any(e["genre"] == "poser" and e["aqua"] <= ch["max_aqua"] and not refuse(e) for e in a_temps)
        suivant = cargo + MARGE_FIN
        longue = premiere([e for e in longues if self.fin is None or t + e["longue"] + (FIN_PROCHE if place else suivant) < self.fin])
        if longue is not None:
            return longue
        if a is not None and a["aqua"] <= ch["aqua"]:
            return a
        if a is not None:
            self.attente_chateau = self.attente_chateau or ("attend %s aigues-marines pour un cargo niveau %d" % (fmt(a["aqua"]), a["niveau"])
                                                            if a["aqua"] <= ch["max_aqua"] else "grenier trop petit pour un cargo niveau %d" % a["niveau"])
        elif suite and not a_temps:
            self.attente_chateau = self.attente_chateau or "plus aucun cargo ne serait fini avant la fin de la saison"
        elif not suite and not etapes and not longues:
            self.chateau_fini = not any(b["etat"] != FINI for b in ch["batiments"])
        return None

    async def _faire(self, a):
        """Envoie l'action choisie -> True si le jeu l'accepte."""
        g, prix = a["genre"], "%s bois et %s pierre" % (fmt(a.get("bois", 0)), fmt(a.get("pierre", 0)))
        if g == "demolir":
            cmd, d, quoi = "edo", {"OID": a["oid"]}, "demolition : %s" % a["nom"]
        elif g == "deco":
            cmd, d, quoi = "sob", {"OID": a["oid"]}, "decoration rangee dans l'inventaire"
        elif g == "grenier":
            cmd, d, quoi = "eup", {"OID": a["oid"], "PWR": 0, "PO": -1}, "grenier niveau %d, %s" % (a["niveau"], prix)
        elif g == "agrandir":
            cmd, d, quoi = "ebe", {"X": a["ou"][0], "Y": a["ou"][1], "R": a["ou"][2], "CT": 1}, "agrandissement %d sur %d, %s" % (a["numero"], len(EXTENSIONS), prix)
        elif g == "deplacer":
            cmd, d, quoi = "emo", {"OID": a["oid"], "X": a["ou"][0], "Y": a["ou"][1], "R": a["ou"][2]}, "%s deplace pour faire de la place" % ("cargo" if a["wod"] in CARGO else "batiment")
        elif g == "poser":
            cmd, d = "ebu", {"WID": a["wod"], "X": a["ou"][0], "Y": a["ou"][1], "R": a["ou"][2], "PWR": 0, "PO": -1, "DOID": -1}
            quoi = "nouveau cargo, %s aigues-marines" % fmt(a["aqua"])
        else:
            cmd, d = "eup", {"OID": a["oid"], "PWR": 0, "PO": -1}
            quoi = "cargo niveau %d, %s aigues-marines" % (a["niveau"], fmt(a["aqua"]))
        if self.simulation:
            self._dire("simu", "[SIMULATION] CHATEAU : %s." % quoi)
            return False
        rep = await self._demander(cmd, d, delai=15)
        if rep and rep[1] == 0:
            self.travaux = quoi if a.get("file") else self.travaux
            self.refus.pop(("nb", g), None)
            if g == "deplacer":                           # une ligne pour tout le rangement
                self.bouges = [h for h in self.bouges if h > self.horloge() - 3600] + [self.horloge()]
                if not self.plan.get("dit"):
                    self.plan["dit"] = True
                    self._noter("CHATEAU : rangement en %d deplacement(s), de la place pour %d cargos." % (len(self.plan["suite"]), len(self.plan["places"])))
                return True
            self._noter("CHATEAU : %s%s." % (quoi, "" if not a.get("longue") else ", %s%s" % (
                duree(a["longue"]), "" if self.cfg["passes"]["preparation"] else " (passe-temps pas coches pour la preparation du chateau)")))
            return True
        if rep and rep[1] == CODE_AILLEURS:               # le joueur regarde un autre de ses chateaux : rien n'est parti, plus tard
            self._dire("ailleurs", "CHATEAU : tu as ouvert un autre chateau dans le jeu ; le bot reprend celui des iles dans 1 min.")
            self.prochain_chateau = self.horloge() + 60
            return None
        if rep and a.get("ou"):                           # une autre place la prochaine fois
            self.refus_places.add(a["oid"] if g == "deplacer" else tuple(a["ou"]))
        n = self.refus[("nb", g)] = self.refus.get(("nb", g), 0) + 1
        if not a.get("ou") or not rep:
            self.refus[(g, a.get("oid"))] = self.horloge() + PAUSE_REFUS
        if n >= 3 or not rep:                             # toujours refuse : de moins en moins souvent, 1 h au plus
            self.refus[("pause", g)] = self.horloge() + PAUSE_REFUS * min(6, max(1, n - 2))
        self._noter("   refuse par le jeu (%s) : %s." % (self._code(rep), quoi))
        return False

    async def _construire(self):
        for _ in range(ETAPES_CHATEAU):
            if self._arret_demande():
                return
            ch = await self._ouvrir()
            if ch is None:
                self.prochain_chateau = self.horloge() + 60
                return
            coffre = next((b for b in ch["batiments"] if b["wod"] in berimond.COFFRES and ("coffre", b["oid"]) not in self.refus_places), None)
            if coffre is not None and not self.simulation:
                rep = await self._demander("etc", {"OID": coffre["oid"]})
                if not rep or rep[1] != 0:
                    self.refus_places.add(("coffre", coffre["oid"]))
                continue
            attentes = [await self._finir(b) for b in ch["batiments"] if b["etat"] in (EN_POSE, EN_AMELIORATION, EN_DEMOLITION)]
            if attentes and min(attentes) <= 5:
                if min(attentes) > 0:
                    self.prochain_chateau = self.horloge() + min(attentes)
                    return
                self.travaux = None
                continue
            a = await asyncio.to_thread(self._choisir, ch, any(e == -1 for e in ch["emplacements"]))       # le rangement se calcule a cote
            fait = await self._faire(a) if a is not None else False
            if fait:
                self._dire("ailleurs", None)
                continue
            if fait is None:
                return
            if not attentes:
                self.travaux = None
            self._dire("chateau", None if a is not None or attentes else "CHATEAU : tous les cargos sont au niveau voulu." if self.chateau_fini
                       else "CHATEAU : %s." % self.attente_chateau if self.attente_chateau else None)
            self.prochain_chateau = self.horloge() + min(attentes + [3 if a is not None and not self.simulation else 300])
            return
        self.prochain_chateau = self.horloge() + 1

    # ---------------------------------------------------------------- les forts
    def _distance(self, xy):
        return math.hypot(xy[0] - self.ile["x"], xy[1] - self.ile["y"])

    def _noter_fort(self, e):
        """[25, x, y, 4, espion, type, notre delai, victoires, secondes avant le retour]"""
        try:
            attente = max(float(e[6]), float(e[8]), 0)
            self.forts[(e[1], e[2])] = {"type": int(e[5]), "dispo": self.horloge() + attente, "victoires": e[7]}
        except (TypeError, ValueError, IndexError):
            pass

    async def _lire_carte(self):
        """Lecture par petits lots -> False si le jeu ne repond pas."""
        t, d = self.horloge(), self.cfg["attaque"]["distance"]
        if not self.zones:
            if t < self.lu_carte + LIRE_CARTE:
                return True
            x0, y0 = self.ile["x"] - d, self.ile["y"] - d
            self.zones = sorted(((x, y) for x in range(x0, self.ile["x"] + d + 1, 13) for y in range(y0, self.ile["y"] + d + 1, 13) if x >= 0 and y >= 0),
                                key=lambda z: self._distance((z[0] + 6, z[1] + 6)))
        for _ in range(ZONES_PAR_PASSAGE // ZONES_PAR_LOT):
            lot, self.zones[:ZONES_PAR_LOT] = self.zones[:ZONES_PAR_LOT], []
            if not lot:
                break
            for x, y in lot[:-1]:
                await self.jeu.envoyer("gaa", {"KID": KID, "AX1": x, "AY1": y, "AX2": x + 12, "AY2": y + 12})
            x, y = lot[-1]
            rep = await self._demander_suite("gaa", {"KID": KID, "AX1": x, "AY1": y, "AX2": x + 12, "AY2": y + 12}, len(lot))
            if not rep:
                self.zones[:0] = lot
                self.carte_ratee += 1
                self.pause_attaques = t + (5, 30, 60, 120, 300)[min(self.carte_ratee, 5) - 1]
                return False
            self.carte_ratee = 0
            for r in rep:
                for e in (r.get("AI") or []) if r.get("KID") == KID else []:
                    if isinstance(e, list) and len(e) >= 9 and e[0] == TYPE_FORT:
                        self._noter_fort(e)
            if self._arret_demande():
                break
        if not self.zones:
            self.lu_carte = self.horloge()
        return True

    def _candidats(self):
        """Forts coches et attaquables, les faibles d'abord, puis les plus proches."""
        a, t = self.cfg["attaque"], self.horloge()
        vises = {e["fort"] for e in self.en_route.values()}
        l = [(ORDRE_FORTS.index(f["type"]) if FORTS[f["type"]]["faible"] else len(ORDRE_FORTS), self._distance(xy), xy) for xy, f in self.forts.items()
             if f["type"] in a["forts"] and f["dispo"] <= t and xy not in vises and self.ecartes.get(xy, (0, ""))[0] <= t]
        return [xy for _, d, xy in sorted(l) if d <= a["distance"]]

    def _libres(self):
        t, gardes = self.horloge(), self.partage.gardes_par_les_autres(self.NOM_MODULE)
        return [p for p in self.cfg["commandants"] if p not in self.absents and p not in gardes and self.partage.libre_a.get(p, 0) <= t]

    def _pris_a_la_main(self, cmd):
        """Le joueur vient de l'envoyer lui-meme (le lanceur ne l'a pas encore note)."""
        return any(e.get("lid") == cmd.get("ID") for e in getattr(self.jeu, "envois_joueur", None) or [])

    async def _cheval(self):
        """Toujours en plumes ; plus de plumes : en pieces, avec le cheval de l'ecurie des iles s'il y en a une."""
        if not tours.sans_plumes(self.jeu):
            self._dire("plumes", None)
            return {"HBW": -1, "PTT": 1}
        if self.ecurie is None:
            await self._ouvrir()
        cheval = next((h for n, h in tours.ECURIES.values() if n == self.ecurie), None)
        self._dire("plumes", "PLUS DE PLUMES : les attaques partent en pieces%s, jusqu'a ce que tu aies de nouveau des plumes."
                   % ("" if cheval else ", sans cheval (pas d'ecurie sur l'ile)"))
        return {"HBW": cheval, "PTT": 0} if cheval else dict(tours.A_PIED)

    def _pause(self, texte):
        self.refus_suite += 1
        pause = PAUSES_ATTAQUE[min(self.refus_suite, len(PAUSES_ATTAQUE)) - 1]
        self.pause_attaques = self.horloge() + pause
        self._noter("   REFUS : %s ; nouvel essai dans %s." % (texte, duree(pause)))
        return pause

    async def _attaquer(self):
        """Une attaque au plus -> secondes avant de repasser."""
        t, c = self.horloge(), self.cfg["attaque"]
        if not c["actif"] or self.attaques_arretees or self.partage.limite_atteinte() or self.max_attaques is not None and self.nb_attaques >= self.max_attaques:
            return 60
        if t < self.pause_attaques:
            return self.pause_attaques - t
        if self.lu_etat > float("-inf") and not any(q for w, q in self._ici()["soldats"].items() if w in self._utilisables()):
            self.libere = t + PAUSE_REFUS                 # repris des que des soldats arrivent ou reviennent
            if not self.en_route and not any(v > t for v in self.rentrent.values()):       # sinon : ils sont juste en voyage
                self.manque = "plus de soldats choisis sur l'ile"
                self._dire("soldats", "attaques en attente : %s." % self.manque)
            return 60                                     # l'etat est relu toutes les minutes et a chaque retour d'armee
        self._dire("soldats", None)
        libres = self._libres()
        if not libres:
            return max(1, min([r for r in (self.partage.libre_a.get(p, 0) - t for p in self.cfg["commandants"] if p not in self.absents) if r > 0] or [5]))
        if not await self._lire_carte():
            self._dire("carte", "le jeu ne donne pas la carte ; le bot reessaie tout seul.")
            return 5
        self._dire("carte", None)
        candidats = self._candidats()
        if not candidats:
            if self.zones:
                return 1
            suivants = [f["dispo"] for xy, f in self.forts.items() if f["type"] in c["forts"] and self._distance(xy) <= c["distance"]]
            suivants += [e[0] for e in self.ecartes.values()]
            faute = [e[0] for e in self.ecartes.values() if e[1] == "soldats" and e[0] > t]
            if not faute:
                self._dire("forts", "aucun fort attaquable pour l'instant dans la distance choisie.")
            # rien a attaquer : les commandants servent aux autres modules en attendant
            self.libere = max(self.libere, t + PAUSE_REFUS if self.libere <= t else 0) if faute else min([s for s in suivants if s > t] + [self.lu_carte + LIRE_CARTE]) - AVANT_FORT
            self._dire("libere", "commandants laisses aux autres modules : aucune attaque possible sur les iles pour l'instant."
                       if self.libere > t and len(self.partage.reservations) > 1 else None)
            return max(2, min([s - t for s in suivants if s > t] + [LIRE_CARTE / 4]))
        self._dire("forts", None)
        attente = self.partage.dernier_envoi + tours.DELAI_MIN_ATTAQUES - self.horloge()
        if attente > 0:
            return attente
        if self._arret_demande():
            return 2
        if self.partage.place_a_laisser(self.NOM_MODULE, self.horloge()):
            return 1
        for xy in candidats[:ESSAIS_PAR_PASSAGE]:
            if self.ecartes.get(xy, (0, ""))[0] > t:      # mis de cote avec un fort pareil, juste avant
                continue
            n, raison = await self._attaquer_fort(xy, libres)
            if n is not None:
                return n
            if raison:
                self.manque = "%s : %s" % (nom_fort(self.forts[xy]["type"]), raison)
                self._dire_fort(self.forts[xy]["type"], raison)
        return 2

    def _dire_fort(self, type_, raison):
        """Pourquoi ce type de fort attend : une ligne, redite seulement si la raison change (pas les nombres)."""
        sans = lambda x: "".join(c for c in x if not c.isdigit())             # noqa: E731
        cle = "fort-%d" % type_
        if raison is None or cle not in self.dits or sans(self.dits[cle]) != sans("%s en attente : %s." % (nom_fort(type_), raison)):
            self._dire(cle, None if raison is None else "%s en attente : %s." % (nom_fort(type_), raison))

    def _composer(self, pos, adi, f, b, presents, cour, permis):
        """Attaque de ce commandant sur ce fort -> (attaque, texte), ou (None, raison). Fort regle par le joueur : son attaque exacte ; s'il
        manque des soldats, la meme avec d'autres soldats choisis du meme genre, si elle gagne ; sinon celle que le bot choisit."""
        fort, c = FORTS[f["type"]], self.cfg["attaque"]
        vagues_max, sans_bonus = self.cfg["vagues_base"] + int(b[auto.VAGUES]), pos in self.sans_bonus
        cour, marge = 0 if pos in self.sans_cour else cour, self.marges.get(f["type"], auto.MARGE)
        renforts = pos not in self.sans_renforts
        ordre = sorted((w for w in self._utilisables() if w in self.tables["unites"]),
                       key=lambda w: (bool(self.hydro) and w not in A_HYDROMEL, -self.tables["unites"][w]["attaque"]))      # l'hydromel d'abord
        g, raison = self.grilles.get(f["type"]), None
        if g is not None:
            attaque, raison = self._attaque_reglee(g, fort, b, presents, vagues_max, sans_bonus, cour)
            if attaque is not None:
                return attaque, raison
            u = self.tables["unites"]
            pareils = lambda w: tours.deplier([w]) + [x for x in ordre if x not in tours.deplier([w]) and w in u and u[x]["melee"] == u[w]["melee"]]   # noqa: E731
            attaque, _ = self._attaque_reglee(g, fort, b, presents, vagues_max, sans_bonus, cour, pareils)
            pertes = None if attaque is None else auto.prevoir(adi, fort, b, self.tables, attaque, marge, b["renforts"] if renforts else 0)
            if pertes is not None and pertes * 100 <= attaque["envoyes"] * c["pertes_max"]:
                return dict(attaque, regle=False), "ton reglage avec d'autres soldats (%s)" % raison.split(" : ", 1)[-1]
        attaque, texte = auto.choisir(adi, fort, b, self.tables, presents, ordre, vagues_max, permis, cour, marge, renforts, sans_bonus,
                                      fort["butin"] * min(FACTEUR_BUTIN, self.butins.get(pos, FACTEUR_BUTIN) * 1.15), c["pertes_max"])
        if g is None:
            return attaque, texte
        if attaque is None:
            return None, "%s ; et sans ton reglage : %s" % (raison, texte)
        return attaque, "choisie par le bot (%s), %s" % (raison, texte)

    async def _attaquer_fort(self, xy, libres):
        """-> (secondes avant de repasser, None) si on s'arrete la, (None, raison) si ce fort ne convient pas."""
        fort = FORTS[self.forts[xy]["type"]]
        rep = await self._demander("adi", {"SX": self.ile["x"], "SY": self.ile["y"], "TX": xy[0], "TY": xy[1], "KID": KID}, delai=15)
        adi = self._json(rep)
        ai = ((adi or {}).get("gaa") or {}).get("AI")
        if not isinstance(ai, list) or len(ai) < 9 or ai[0] != TYPE_FORT:
            self.ecartes[xy] = (self.horloge() + PAUSE_REFUS, "infos")
            return self._pause("%s (%d,%d) pas lu (%s)" % (nom_fort(self.forts[xy]["type"]), xy[0], xy[1], self._code(rep))), None
        self._noter_fort(ai)
        f = self.forts[xy]
        if f["dispo"] > self.horloge() or f["type"] not in self.cfg["attaque"]["forts"]:
            return None, None                             # un autre joueur l'a coule, ou il est revenu avec un autre niveau
        fort = FORTS[f["type"]]
        cmds = tours.positions_commandants(adi)
        presents = combat.inventaire_depuis_adi((adi.get("gui") or {}).get("I") or [])
        if self.hydro_retour:                             # ils rentrent au vert
            presents = {w: q for w, q in presents.items() if w not in A_HYDROMEL}
        libres = [p for p in libres if p <= len(cmds)]
        if not libres:
            self.absents |= set(self.cfg["commandants"]) - set(range(1, len(cmds) + 1))
            return 5, None
        libres = [p for p in libres if p in self._libres() and not self._pris_a_la_main(cmds[p - 1])]       # l'un d'eux a pu partir depuis
        if not libres:
            return 1, None
        bonus = {p: auto.bonus(cmds[p - 1], self.tables, adi.get("AE")) for p in libres}
        self._noter_places(cmds, bonus)
        # fort bien defendu : un commandant qui amene des renforts ; fort faible : on garde ceux-la pour les autres
        libres.sort(key=lambda p: (-1 if not fort["faible"] else 1) * (0 if p in self.sans_renforts else bonus[p]["renforts"]))
        permis = lambda w: combat.outil_utilisable(self.fiches_outils, w, KID, TYPE_FORT)       # noqa: E731
        cour = combat.places_cour(self.niveau_joueur, fort["niveau"]) if self.niveau_joueur else 0
        essai = lambda p: self._composer(p, adi, f, bonus[p], presents, cour, permis)           # noqa: E731
        pos = next((p for p in libres if essai(p)[0] is not None), libres[0])     # le 1er qui peut gagner
        b, cmd = bonus[pos], cmds[pos - 1]
        for _ in range(4):
            attaque, texte = essai(pos)
            if attaque is None:                           # les forts pareils (meme type, memes victoires : memes soldats) attendent aussi
                for k, x in self.forts.items():
                    if k == xy or (x["type"], x["victoires"]) == (f["type"], f["victoires"]):
                        self.ecartes[k] = max(self.ecartes.get(k, (0, "")), (self.horloge() + PAUSE_REFUS, "soldats"))
                return None, texte
            if self.simulation:
                self._noter("[SIMULATION] commandant %d -> %s (%d,%d) : %d soldats, %s." % (pos, nom_fort(f["type"]), xy[0], xy[1], attaque["envoyes"], texte))
                self.nb_attaques += 1
                self.partage.libre_a[pos] = self.horloge() + 120
                f["dispo"] = self.horloge() + 3600
                return 5, None
            if self._arret_demande() or self.partage.limite_atteinte():
                return 2, None
            cra = T.construire_cra(self.ile["x"], self.ile["y"], xy[0], xy[1], KID, cmd["ID"], 0, 0, 0)
            cra["A"] = [combat.vers_paquet(v) for v in attaque["vagues"]]
            cra["RW"] = attaque["cour"] + [[-1, 0]] * (combat.CASES_COUR - len(attaque["cour"]))
            cra.update(await self._cheval())
            if tours.pieces_manquantes(self.jeu, self.partage, cra):
                self._dire("pieces", "pas assez de pieces pour attaquer : rien n'est envoye, les attaques repartent des qu'il y en a assez.")
                self.pause_attaques = self.horloge() + tours.PAUSE_SANS_PIECES
                return tours.PAUSE_SANS_PIECES, None
            self._dire("pieces", None)
            await self._attendre_envoi()
            # derniere verification : pendant la lecture du fort, le joueur ou un autre module a pu prendre ce commandant
            if self._arret_demande() or self.partage.limite_atteinte() or self.partage.place_a_laisser(self.NOM_MODULE, self.horloge()):
                return 2, None
            if pos not in self._libres() or self._pris_a_la_main(cmd):
                self._noter("   commandant %d : parti ailleurs entre-temps, rien n'est envoye." % pos)
                return 1, None
            rep = await self._demander("cra", cra, delai=15)
            self.partage.dernier_envoi = self.horloge()
            d = T.json_ou_none(rep[2]) if rep else None
            if rep and rep[1] == 0 and isinstance(d, dict) and "AAM" in d:
                return self._partie(pos, cmd, xy, f, attaque, texte, ((d["AAM"] or {}).get("M") or {}).get("TT") or 300), None
            code = rep[1] if rep else None
            if code == tours.CODE_TROP_DE_SOLDATS and attaque["cour"] and pos not in self.sans_cour:
                self.sans_cour.add(pos)
                continue
            if code == tours.CODE_TROP_DE_SOLDATS and attaque["au_dessus"] and pos not in self.sans_bonus:
                self.sans_bonus.add(pos)
                self._noter("   commandant %d : trop de soldats pour le jeu ; ses attaques partent sans compter son bonus de places." % pos)
                continue
            if code == tours.CODE_COMMANDANT_PRIS:
                self.partage.libre_a[pos] = self.horloge() + tours.COMMANDANT_PRIS
                self._dire("pris-%d" % pos, "   commandant %d : le jeu dit qu'il est deja utilise ; mis de cote %s." % (pos, duree(tours.COMMANDANT_PRIS)))
                return 1, None
            if code == tours.CODE_SANS_MONNAIE and cra.get("PTT") and not tours.sans_plumes(self.jeu):
                tours.noter_sans_plumes(self.jeu)
                if tours.sans_plumes(self.jeu):
                    continue
            self.ecartes[xy] = (self.horloge() + PAUSE_REFUS, "refus")
            self.refus_commandant[pos] = self.refus_commandant.get(pos, 0) + 1
            if rep is None or self.refus_commandant[pos] >= 2:        # pas de reponse : il est peut-etre parti ; 2 refus de suite : pas au chateau
                self.refus_commandant.pop(pos)
                self.partage.libre_a[pos] = self.horloge() + tours.COMMANDANT_REFUSE
                self._noter("   commandant %d : mis de cote %s." % (pos, duree(tours.COMMANDANT_REFUSE)))
            return self._pause("commandant %d -> %s (%d,%d) (%s)" % (pos, nom_fort(f["type"]), xy[0], xy[1], self._code(rep))), None
        self.ecartes[xy] = (self.horloge() + PAUSE_REFUS, "refus")
        return self._pause("le jeu refuse encore le nombre de soldats du commandant %d" % pos), None

    @staticmethod
    def _attaque_reglee(g, fort, b, presents, nb, sans_bonus, places_cour, niveaux=lambda w: tours.deplier([w])):
        """Attaque reglee case par case par le joueur -> (attaque, texte), ou (None, ce qui manque). niveaux : soldat choisi -> ceux a utiliser."""
        niveau = fort["niveau"]
        places = {c: combat.soldats_centre(niveau, 0 if sans_bonus else int(b[auto.PLACES_CENTRE])) if c == "M"
                  else combat.soldats_flanc(niveau, 0 if sans_bonus else int(b[auto.PLACES_FLANC])) for c in "LMR"}
        outils = {c: combat.outils_front(niveau) if c == "M" else combat.outils_flanc(niveau) for c in "LMR"}
        try:
            vagues, reste = cases.remplir(g, presents, nb, places, outils, niveaux, ManqueArmee, "attaque reglee")
        except ManqueArmee as e:
            return None, str(e).rstrip(".")
        dans_cour = []
        if g.get("cour") and places_cour:
            dans_cour, _ = cases.remplir_soldats(g["cour"], reste, combat.CASES_COUR, places_cour, niveaux, g.get("secours") or ())
            manque = min(places_cour, sum(q for _, q in g["cour"])) - sum(q for _, q in dans_cour)
            if manque > 0:                                # les nombres ecrits ; « max » : ce qu'il reste
                return None, "attaque reglee : il manque %d soldat(s) (cour)" % manque
        cases.controler(vagues, places, outils)
        cotes = [c for c in auto.COTES if any(v[c]["U"] for v in vagues)]
        return {"vagues": vagues, "cour": dans_cour, "cotes": cotes, "regle": True, "au_dessus": cases.au_dessus(vagues, niveau),
                "envoyes": sum(q for v in vagues for c in "LMR" for _, q in v[c]["U"]) + sum(q for _, q in dans_cour)}, "ton reglage"

    def _partie(self, pos, cmd, xy, f, attaque, texte, tt):
        t, soldats = self.horloge(), {}
        for v in attaque["vagues"]:
            for c in auto.COTES:
                for w, q in v[c]["U"]:
                    soldats[w] = soldats.get(w, 0) + q
        for w, q in attaque["cour"]:
            soldats[w] = soldats.get(w, 0) + q
        self.nb_attaques += 1
        self.refus_suite, self.manque = 0, None
        self._dire_fort(f["type"], None)
        self.refus_commandant.pop(pos, None)
        self._dire("pris-%d" % pos, None)
        self.partage.libre_a[pos] = t + 2 * tt + 15
        self.partage.module_du_commandant[pos] = self.NOM_MODULE
        self.en_route[cmd["ID"]] = {"pos": pos, "arrivee": t + tt, "tt": tt, "soldats": soldats, "bilan": tours.bilan_commandant(cmd), "fort": xy,
                                    "type": f["type"], "seul": bool(attaque.get("seul")), "regle": bool(attaque.get("regle"))}
        self._noter("ATTAQUE %d : commandant %d -> %s (%d,%d), %s soldats en %d vague(s), %s, trajet %s."
                    % (self.nb_attaques, pos, nom_fort(f["type"]), xy[0], xy[1], fmt(attaque["envoyes"]), len(attaque["vagues"]), texte, duree(tt)))
        self._sauver()
        return tours.DELAI_MIN_ATTAQUES

    def _retour(self, payload):
        """Message cat : notre armee a combattu et rentre (M.D 1). A = soldats restants, G = butin, M.SA = le fort apres le combat."""
        d = T.json_ou_none(payload)
        a = d.get("A") if isinstance(d, dict) else None
        m = a.get("M") if isinstance(a, dict) else None
        if not isinstance(m, dict) or m.get("KID") != KID or m.get("D") != 1:
            return
        chef = (a.get("UM") or {}).get("L") or {}
        e = self.en_route.pop(chef.get("ID"), None)
        if e is None:
            return
        t, tt = self.horloge(), m.get("TT") if isinstance(m.get("TT"), (int, float)) else e["tt"]
        sa = m.get("SA")
        if isinstance(sa, list) and len(sa) >= 9 and sa[0] == TYPE_FORT:
            self._noter_fort(sa)
        rentres = sum(p[1] for p in a.get("A") or [] if isinstance(p, list) and len(p) == 2 and p[0] in e["soldats"])
        partis = sum(e["soldats"].values())
        butin = {g[0]: int(g[1]) for g in a.get("G") or [] if isinstance(g, list) and len(g) == 2 and isinstance(g[1], (int, float))}
        self.aqua_gagnee += butin.get("A", 0)
        if butin.get("A") and e["type"] in FORTS:
            self.butins[e["pos"]] = max(1, butin["A"] / FORTS[e["type"]]["aqua"])
        self.points_gagnes += butin.get("IAP", 0)
        self.pertes += max(0, partis - rentres)
        self.partage.libre_a[e["pos"]] = t + tt + 1
        self.rentrent[chef.get("ID")] = t + tt
        self.lu_etat = min(self.lu_etat, t + tt + 1 - LIRE_ETAT)
        self.prochain_chateau = min(self.prochain_chateau, t + tt + 2) if butin.get("A") else self.prochain_chateau
        bilan = tours.bilan_commandant(chef)
        perdu = rentres == 0 or bool(bilan and e["bilan"] and bilan[2] > e["bilan"][2])
        self._noter("   commandant %d : %s %s, %s soldats perdus sur %s%s ; retour dans %s."
                    % (e["pos"], nom_fort(e["type"]), "PAS vaincu" if perdu else "vaincu", fmt(max(0, partis - rentres)), fmt(partis),
                       ", +%s aigues-marines, +%s points" % (fmt(butin.get("A", 0)), fmt(butin.get("IAP", 0))) if butin.get("A") else "", duree(tt)))
        self._combat(perdu, e)
        self._sauver()

    def _combat(self, perdu, e):
        if not perdu:
            self.defaites = 0
            return
        self.defaites += 1
        if e.get("regle"):
            self._noter("   %s : c'est ton attaque reglee ; change-la, ou laisse le bot choisir (page Iles)." % nom_fort(e["type"]))
        elif e.get("seul"):
            self.sans_renforts.add(e["pos"])
            self._noter("   commandant %d : ses renforts n'ont pas suffi ; il attaquera avec plus de cotes." % e["pos"])
        else:
            self.marges[e["type"]] = min(auto.MARGE_MAX, self.marges.get(e["type"], auto.MARGE) + 0.75)
            self._noter("   %s : le bot attaquera plus fort la prochaine fois." % nom_fort(e["type"]))
        if self.defaites >= DEFAITES_MAX and not self.attaques_arretees:
            self.attaques_arretees = "%d attaques perdues de suite" % self.defaites
            self._noter("ATTAQUES ARRETEES : %s. Decoche les forts les plus forts ou change les soldats dans la page Iles, puis relance."
                        % self.attaques_arretees)

    def _armees_perdues(self):
        t = self.horloge()
        for lid, e in list(self.en_route.items()):
            if t > e["arrivee"] + 60:
                del self.en_route[lid]
                self.lu_etat = float("-inf")
                if e.get("reprise"):
                    self._noter("   commandant %d : combat pas vu a cause de la relance." % e["pos"])
                    continue
                self.pertes += sum(e["soldats"].values())
                self._noter("   commandant %d : pas de retour annonce, l'armee est sans doute perdue (%s soldats)." % (e["pos"], fmt(sum(e["soldats"].values()))))
                self._combat(True, e)

    def cible_du_joueur(self, env):
        """Attaque lancee a la main sur un fort : le bot le laisse au joueur."""
        if env.get("kid") == KID and env.get("type") == TYPE_FORT:
            self.ecartes[(env.get("x"), env.get("y"))] = (self.horloge() + 2 * (env.get("tt") or 300), "joueur")
            return True
        return False

    # ---------------------------------------------------------------- objectif
    async def _terminer(self):
        """Objectif atteint : plus rien ne part ; armees rentrees, les soldats quittent l'ile si la nourriture ne suffit pas jusqu'au bout."""
        t = self.horloge()
        self._dire("objectif", "OBJECTIF ATTEINT : %s points sur %s. Plus aucune attaque ni construction." % (fmt(self.points), fmt(self.cfg["objectif"])))
        dehors = [e["arrivee"] + e["tt"] for e in self.en_route.values()] + [v for v in self.rentrent.values() if v > t]
        if dehors or self.fin_envoi > t:
            return max(2, min(60, max(dehors + [self.fin_envoi]) - t + 2))
        if not await self._lire_etat(True):
            return 30
        heures = min((h for h in (self._heures_nourriture(True)[0], self._hydromel()[2]) if h is not None), default=None)
        soldats = [[w, q] for w, q in self._ici()["soldats"].items() if q > 0]
        reste = (self.fin - t) / 3600 if self.fin else 0
        fin = "Module arrete."
        if heures is not None and heures < reste and any(w in self.tables["unites"] for w, _ in soldats) and self.source and not self.simulation:
            rep = await self._ramener(soldats)
            if rep and rep[1] == 0:
                fin = "Nourriture pour %d h seulement : les soldats rentrent au chateau de depart. Module arrete." % heures
            else:
                fin = ("ATTENTION : nourriture pour %d h seulement, et le jeu refuse le retour des soldats (%s) : ramene-les toi-meme. Module arrete."
                       % (heures, self._code(rep)))
        self.fini = True
        self._sauver()
        raise ArretModule("Objectif des iles atteint (%s points). %s" % (fmt(self.points), fin))

    # ---------------------------------------------------------------- lanceur commun
    def commandants_gardes(self):
        if self.fini or self.ile is None or not self.cfg["attaque"]["actif"] or self.attaques_arretees or self.libere > self.horloge():
            return set()
        return set(self.cfg["commandants"]) - self.partage.gardes_de("FORTERESSES")

    def progres(self):
        t = self.horloge()
        s = self._ici() if self.ile and self.stocks else {}
        choisis = tours.deplier(self.cfg["soldats"])
        place, reste, heures, _ = self._hydromel() if s and self.hydro else (None, 0, None, 0)
        return {"hydromel": None if place is None else {"place": int(place), "reste": int(reste), "heures": heures if self._la(True) else None},
                "attend": self.ile is None, "attaques": self.nb_attaques, "points": self.points, "points_gagnes": self.points_gagnes, "aqua": self.aqua_gagnee,
                "pertes": self.pertes, "soldats": sum(s["soldats"].get(w, 0) for w in choisis) if s else None,
                "dehors": sum(s["dehors"].get(w, 0) for w in choisis) if s else 0, "cargos": self.cargos, "travaux": self.travaux,
                "attente_chateau": self.attente_chateau, "chateau_fini": self.chateau_fini, "fin": max(0, self.fin - t) if self.fin else None,
                "envoi": max(0, self.fin_envoi - t), "ressources": max(0, self.fin_ressources - t), "objectif": self.cfg.get("objectif") or None,
                "pause": self.attaques_arretees or next((self.dits[k] for k in ("ile", "soldats", "bailli", "retour", "envoi-hydromel", "hydromel", "recharge", "faim", "ressources") if k in self.dits), None)
                or ("en attente : %s." % self.manque if self.manque else None)}

    async def cycle(self):
        if self.partage.en_pause(self.NOM_MODULE):
            return 2
        self._armees_perdues()
        t = self.horloge()
        if self.ile is None:
            if t < self.lu_ile + CHERCHER_CHATEAU:
                return min(60, self.lu_ile + CHERCHER_CHATEAU - t)
            if not await self._trouver_ile():
                return 60
        if self.cfg.get("objectif") and self.points is not None and self.points >= self.cfg["objectif"]:
            return await self._terminer()
        if not await self._lire_etat():
            return min(60, 5 * max(1, self.etat_rate))
        attente = await self._attaquer()
        if self._arret_demande():
            return 2
        await self._presser_en_route()
        await self._recharger()
        if self.cfg["chateau"]["actif"] and self.horloge() >= self.prochain_chateau and not self._arret_demande():
            await self._construire()
        if not self._arret_demande():
            await self._envoyer_ressources()
        t = self.horloge()
        prochains = [attente, self.lu_etat + LIRE_ETAT - t, 60] + [f - t for f in (self.fin_envoi, self.fin_ressources) if f > t]
        if self.cfg["chateau"]["actif"]:
            prochains.append(self.prochain_chateau - t)
        return max(0.5, min(prochains))

    async def preparer(self):
        if await self._trouver_ile() and await self._lire_etat():
            fin = "" if self.fin is None else " ; fin de la saison dans %d j %d h" % divmod(int(self.fin - self.horloge()) // 3600, 24)
            self._noter("ILES : %s points%s." % (fmt(self.points or 0), fin))


def soldats_absents(cfg, chemin=None):
    """Pour la page : soldats choisis qu'il n'y avait nulle part la derniere fois que le module a regarde."""
    try:
        with open(chemin or FICHIER_ETAT, encoding="utf-8") as f:
            vus = json.load(f).get("sans_stock") or []
        return [tours.nom_unite(w) for w in config_module({RUBRIQUE: cfg})["soldats"] if w in vus]
    except (OSError, ValueError, TypeError, AttributeError, KeyError, ArretModule):
        return []


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "iles"
LANCEUR_ETIQUETTE = "ILES"
LANCEUR_CLE = ModuleIles.NOM_MODULE
LANCEUR_PRIORITE = 6           # apres Berimond, avant les tours


def config_module(tout):
    c = tout.get(RUBRIQUE) if isinstance(tout, dict) else None
    if not config_valide(c):
        raise ArretModule("Module Iles : reglages incomplets. Regle-le dans l'interface (page Iles), puis relance.")
    cfg = json.loads(json.dumps(c))
    cfg["commandants"] = list(cfg["attaque"]["commandants"]) if cfg["attaque"]["actif"] else []
    if cfg["attaque"]["actif"]:
        cfg["soldats"] = list(dict.fromkeys(cfg["recharge"]["soldats"] + [w for g in grilles(cfg["attaque"]).values()
                                                                         for w in cases.soldats_de(g) + [w for w, _ in g.get("cour", [])]]))
    else:
        cfg["soldats"] = list(cfg["recharge"]["soldats"])
    if hydromel_actif(cfg):
        cfg["soldats"] = list(dict.fromkeys(cfg["hydromel"]["soldats"] + cfg["soldats"]))
    ct = tout.get("tours") if isinstance(tout.get("tours"), dict) else {}
    cfg["vagues_base"] = ct.get("vagues_base", tours.NB_VAGUES_BASE)
    return cfg


def lanceur_config(args, lire=None, sortie=print):
    cfg = config_module(tours.lire_config())
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume_config(cfg):
        sortie("  - " + ligne)
    return cfg


def lanceur_ressources(cfg, sortie=print):
    if not os.path.exists(tours.FICHIER_ITEMS):
        raise ArretModule("Module Iles : le fichier des donnees du jeu (captures/items.json) est introuvable. Mets le bot a jour, puis relance.")
    return {"tables": auto.charger(tours.FICHIER_ITEMS), "cat": catalogue(), "fiches_outils": tours.charger_fiches_outils(sortie)}


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    chateaux = await tours.lire_chateaux(jeu, sortie)
    if not chateaux:
        raise ArretModule("Je n'ai pas pu lire la liste de tes chateaux : relance le module Iles.")
    tours.noter_chateaux(chateaux)
    source, message = tours.chateau_depart(chateaux, 0, cfg["recharge"].get("depart"), "Iles")
    if message:
        sortie(message)
    sortie("CHATEAU QUI ENVOIE LES SOLDATS ET LES RESSOURCES : %s" % tours.nom_chateau(source))
    aps = tours.avant_postes(chateaux)
    verts = [dict(tours.chateau_principal(chateaux, 0), nom="chateau principal")] + [dict(c, nom="avant-poste %d" % n) for n, c in enumerate(aps, 1)]
    verts.sort(key=lambda c: c["id"] != source["id"])     # celui de depart d'abord
    module = ModuleIles(jeu, cfg, source, verts=verts, partage=partage, sortie=sortie, simulation=args.simulation, tables=ressources["tables"], cat=ressources["cat"],
                        fiches_outils=ressources["fiches_outils"])
    partage.reservations[LANCEUR_CLE] = module.commandants_gardes
    await module.preparer()
    return module
