#!/usr/bin/env python3
"""
berimond.py : module BERIMOND - la Bataille de Berimond (evenement 3, royaume 10), de bout en bout (demande du 22/12).

Trois parties, chacune cochee ou non dans la page Berimond de l'interface :
  - CAMP : tentes normales et tentes premium (nombre + niveau vise), un niveau pour chaque autre batiment ; le bot pose ce qui
    manque, ameliore, finit avec les passe-temps choisis (gratuit quand le jeu le permet), et agrandit le camp (bois et pierre
    seulement) quand il n'y a plus de place. Ou bien le bot refait le DESSIN du joueur (camp fictif de l'interface) : chaque
    batiment a sa place, les batiments deja construits sont deplaces. Rubis : jamais plus que le total affiche dans la page au moment d'enregistrer ;
  - RECHARGE : quand il reste moins de X soldats au camp, envoi des soldats choisis depuis le chateau choisi, jamais plus que la
    place libre annoncee par le jeu, accelere avec les passe-temps choisis. Chaque envoi emporte aussi TOUS les engins de Berimond du
    chateau, et de quoi tenir pour les engins de base utilises (rachetes en pieces s'il n'y en a plus) ;
  - ATTAQUES : la tour attaquable de la voie choisie (milieu = rubis et points, haut / bas = points), en boucle, puis la suivante
    quand elle tombe. Armee : remplissage automatique, vague par vague (chaque case choisie) ou preselections du jeu. Objectif de points (facultatif, voir _plan) : rubis
    au milieu, puis les points voulus quand la derniere tour du milieu est la, avec une deuxieme armee.
Avant l'evenement, le module attend ; des qu'il commence, il y entre (camp de depart paye en bois et pierre). Au DEBUT, tant que le camp a
moins de 700 soldats (reglable) : tours du haut ou du bas avec tous les soldats presents, caserne d'abord, auxiliaires recrutes. Le camp n'a ni
hydromel ni boeuf avant la premiere tour du milieu : seuls des soldats PAIN partent tant que sa reserve ne nourrit pas les autres.

Messages du jeu (capture du 22/12 + code du jeu) :
  sei {} -> E : [{"EID":3, "RS": secondes restantes, "OP":[points], "FN":{"MC": camp, "FID": 0 bleu / 1 rouge}, "AC":[tours
            attaquables : specialcampID]}] ; afd : meme liste AC, envoyee par le jeu quand elle change
  jaa {"PX","PY","KID":10} -> gca du camp : BG sols, BD batiments [wod, id, x, y, sens, secondes faites, etat, ..., cible]
            (etat 4 fini, 2 en construction, 13 en amelioration), scl {"OIDL": -1 libre, -2 bloque, sinon id du batiment}
  ebu {"WID","X","Y","R","PWR":0,"PO":-1,"DOID":-1} pose ; eup {"OID","PWR":0,"PO":-1} ameliore ; ebe {"X","Y","R","CT":1}
            agrandit (CT 1 = bois et pierre) ; emo {"OID","X","Y","R"} deplace ou tourne (gratuit, tout de suite) ; etc {"OID"} ramasse le coffre d'un nouveau terrain ; PWR 1 paierait les ressources
            manquantes en rubis : le bot ne l'envoie jamais
  achat en rubis (tente premium...) : 1re reponse code 440 {..., "CC2T": prix} ; renvoyer la demande avec "cmdID" et "CC2T"
  msb {"OID","MST"} passe-temps ; fco {"OID","FS":1} finir gratuitement (le jeu refuse, code 287, si ce n'est pas encore gratuit)
  fuc {"CID": camp} -> {"FUC": place libre} ; kut {"SCID","SKID","TKID":10,"CID":-1,"A":[[soldat, nombre]]} envoi de soldats ;
            msk {"MST","KID":"10","TT":"1"} passe-temps sur cet envoi (TT 1 = soldats)
  pep {"EID":3,"OP":[points],"OR":[rang]} : nos points, envoye par le jeu quand ils changent (forme vue sur d'autres evenements)
  aci {"SX","SY","TX","TY","KID":10} infos d'attaque (comme adi) ; cra attaque ; cat retour (G : butin, C2 = rubis)
            les engins voyagent dans la meme liste "A" ; ils ne comptent pas dans la place, mais il faut au moins un soldat
  fsc {"ID","PWR":0,"OC2":0,"SID":10} choix du camp de depart (vu seulement dans le code du jeu)
  spl3 (dans jaa) : file de la caserne du camp ; bup {"LID":3,"WID": 13 / 14,"AMT","SID":10,"AID": camp...} recrute des auxiliaires (code du
            jeu ; meme message que les autres casernes) ; gpa.AUS : places des auxiliaires (gpa.US : places des tentes)
  sbp achat d'engins en pieces (armurier), dans le chateau choisi avec jca
"""
import asyncio
import copy
import heapq
import itertools
import json
import math
import os
import random
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import achats       # noqa: E402
import cases        # noqa: E402
import combat       # noqa: E402
import evenements   # noqa: E402
import montee       # noqa: E402
import recrutement  # noqa: E402
import tours        # noqa: E402
import transferts   # noqa: E402
from tours import ArretModule, duree  # noqa: E402

T = tours.T
RUBRIQUE = "berimond"
KID = 10                       # royaume de Berimond
EVENEMENT = 3                  # la Bataille (l'Invasion est un autre evenement)
TYPE_CAMP, TYPE_TOUR = 15, 17
VOIES = ("milieu", "haut", "bas")
# tours a attaquer : specialcampID (items.json, specialcamps) selon la faction du joueur (0 bleu attaque les rouges, 1 l'inverse)
TOURS_VOIE = {0: {"milieu": range(4, 20), "haut": range(20, 34), "bas": range(34, 48)},
              1: {"milieu": range(48, 64), "haut": range(64, 78), "bas": range(78, 92)}}
# niveau des tours de chaque voie, dans l'ordre des numeros (dungeonlevel ; les memes pour les deux factions)
NIVEAUX_TOURS = {"milieu": (50, 54, 57, 61, 64, 67, 70, 74, 78, 82, 87, 93, 99, 106, 114, 120),
                 "haut": (50, 50, 50, 52, 52, 52, 52, 55, 55, 55, 55, 60, 60, 60), "bas": (50, 50, 50, 52, 52, 52, 52, 55, 55, 55, 55, 60, 60, 60)}
NOMS_VOIES = {"milieu": "tours du milieu", "haut": "tours du haut", "bas": "tours du bas"}
VOIE_FINIE = 300               # s sans aucune tour attaquable sur une voie (liste du jeu relue entre-temps) : toutes ses tours sont tombees
POINTS_MAX = 100000000
LIGNES_VOIE = {"milieu": (39, 91), "haut": (0, 39), "bas": (91, 117)}   # premiers et derniers y des zones de 13 cases a lire
HAUTEUR_CARTE = 130
ZONES_PAR_PASSAGE = 30         # zones de carte lues au plus par passage (les autres modules passent entre deux)
ZONES_PAR_LOT = 5
LARGEUR_CARTE = 312            # cases : au-dela, la tour cherchee n'est pas de ce cote

PASSES, NOMS_PASSES = montee.PASSES, montee.NOMS_PASSES
SOLDATS_CAMP = (13, 14)        # auxiliaires donnes par le camp : attaquent, mais ne viennent pas d'un chateau
NOMS_SOLDATS_CAMP = {13: "Auxiliaire de melee (du camp)", 14: "Auxiliaire a distance (du camp)"}
NB_SOLDATS_MAX = 6
# soldats qui ne mangent pas du pain : reserve du camp (champ du jeu), quantite par soldat et par heure (items.json : meadSupply, beefSupply)
REGIMES = {216: ("MEAD", 2), 215: ("MEAD", 2), 483: ("MEAD", 2), 484: ("MEAD", 2),
           545: ("BEEF", 2), 556: ("BEEF", 2), 534: ("BEEF", 2), 523: ("BEEF", 2),
           **{w: ("MEAD", 2) for w in (494, 495, 498, 499, 485, 486, 479, 480, 15, 358, 288, 299, 477, 478)}}      # 31/12
PAS_AU_CAMP = (1270,)          # Vierge a bouclier niveau 11 : le jeu ne la laisse pas aller a Berimond (items.json : allowedToTravel)
REGIMES_NIVEAUX = {w: r for base, r in REGIMES.items() for w in tours.niveaux_unite(base)}
SOLDATS_PAIN = tuple(w for w in tours.IDS_UNITES_TOURS if w not in REGIMES)
NOMS_RESERVES = {"MEAD": "d'hydromel", "BEEF": "de boeuf"}
HEURES_RESERVE = 6             # h : ces soldats partent seulement si la reserve du camp les nourrit au moins ce temps
CASES_ENGINS = {"flanc": 2, "centre": 3}
VAGUES_MAX = 20
SEUIL_MAX = 100000
SOLDATS_CASE_MAX = 100000      # vague par vague : soldats au plus dans une case (quantite 0 = au maximum)
CHEVAUX = ("C", "F")           # cheval paye en pieces, ou en plumes ("N", a pied : ancien reglage, lu comme "C")
# cheval paye en PIECES de chaque niveau d'ecurie du camp (items.json : FactionStable.unlockHorses, horses.costFactorC1 = 1). Les deux
# autres chevaux de chaque niveau se paient en RUBIS : ne jamais les mettre ici.
CHEVAUX_PIECES = {1: 1021, 2: 1039, 3: 1024, 4: 1042, 5: 1027}
ECURIE = "FactionStable"
RELIRE_ECURIE = 1800           # secondes : au-dela, le camp est rouvert pour relire le niveau de l'ecurie
# engins : numero -> effet (items.json) ; ceux de Berimond ne servent que la-bas
ENGINS = {
    776: ("wall", 25), 775: ("gate", 25), 777: ("moat", 20), 778: ("shield", 20),
    582: ("wall", 25), 509: ("gate", 25), 599: ("moat", 20), 600: ("shield", 20),
    681: ("wall", 25), 621: ("gate", 25), 682: ("moat", 20), 683: ("shield", 20),
    178: ("points", 1), 16: ("points", 2), 17: ("points", 3), 241: ("points", 5), 242: ("points", 6), 780: ("points", 25),
    614: ("wall", 10), 611: ("gate", 10), 620: ("shield", 5), 651: ("shield", 15),
}
ENGINS_BASE = (614, 611, 620, 651)         # engins ordinaires : le bot n'en envoie que ce qui sert ; tous les autres sont ceux de Berimond
MAX_PAR_VAGUE = {780: 1}                   # amountPerWave du jeu, tous cotes confondus
REMPLACANTS = {651: 620}                   # mantelets 15 % (en rubis chez l'armurier : jamais achetes) epuises : des 5 % (en pieces)
# l'engin 779 (gloire +4 %) n'attaque que les camps de joueurs et ne peut pas revenir au vert : le bot ne l'envoie pas
NOMS_ENGINS = {776: "echelle de Berimond", 582: "echelle de Berimond 2", 681: "echelle de Berimond 3", 775: "belier de Berimond",
               509: "belier de Berimond 2", 621: "belier de Berimond 3", 777: "fagots de Berimond", 599: "fagots de Berimond 2",
               682: "fagots de Berimond 3", 778: "boucliers de Berimond", 600: "boucliers de Berimond 2", 683: "boucliers de Berimond 3",
               178: "bonus de points +1 %", 16: "bonus de points +2 %", 17: "bonus de points +3 %", 241: "bonus de points +5 %",
               242: "bonus de points +6 %", 780: "bonus de points +25 %", 614: "echelle", 611: "belier", 620: "mantelet 5 %",
               651: "mantelet 15 % (mur de boucliers)"}
CHAMPS_ENGINS = {"wall": "wallBonus", "gate": "gateBonus", "moat": "moatBonus", "shield": "defRangeBonus", "points": "pointBonus"}
ENGINS_CENTRE = (775, 509, 621, 611)       # beliers : la porte est au centre seulement (slotTypes 1,9)
QUANTITE_MAX = 200
ENGINS_POINTS = tuple(sorted((w for w, e in ENGINS.items() if e[0] == "points" and w not in MAX_PAR_VAGUE), key=lambda w: -ENGINS[w][1]))      # le plus fort d'abord

# batiments : un tuple par niveau (numero, bois, pierre, rubis, secondes) ; items.json, s'il est la, met ces prix a jour
BATIMENTS = {
    "FactionUnittent": ((242, 1458, 1498, 0, 900), (11, 2130, 2462, 0, 1530), (243, 4121, 4452, 0, 2170), (12, 7952, 8397, 0, 2800),
                        (4476, 24990, 24990, 0, 3430), (4477, 99990, 99990, 0, 4070), (4478, 0, 0, 3990, 4700), (4479, 0, 0, 11990, 5330),
                        (4480, 0, 0, 29990, 5970), (4481, 0, 0, 59990, 6600)),
    "FactionPUnittent": ((244, 0, 0, 790, 1800), (13, 0, 0, 1490, 2530), (245, 0, 0, 2290, 3270), (14, 0, 0, 3390, 4000),
                         (4482, 0, 0, 3990, 4730), (4483, 0, 0, 5990, 5470), (4484, 0, 0, 13990, 6200), (4485, 0, 0, 27990, 6930),
                         (4486, 0, 0, 44990, 7670), (4487, 0, 0, 69990, 8400)),
    "FactionBarracks": ((627, 0, 0, 0, 0), (628, 2800, 2500, 0, 600), (629, 9900, 9000, 0, 1200), (630, 16500, 15000, 0, 1800),
                        (631, 25300, 23000, 0, 2400), (4493, 0, 0, 240, 3600), (4494, 0, 0, 1490, 5400), (4495, 0, 0, 2490, 8100),
                        (4496, 0, 0, 4990, 12150), (4497, 0, 0, 9990, 18225)),
    "FactionUnitCamp": ((622, 0, 0, 0, 800), (623, 500, 450, 0, 1600), (624, 9900, 9000, 0, 2400), (625, 16400, 14900, 0, 3200),
                        (626, 24800, 22500, 0, 4000), (4488, 0, 0, 490, 6000), (4489, 0, 0, 2990, 9000), (4490, 0, 0, 4990, 13500),
                        (4491, 0, 0, 9990, 20250), (4492, 0, 0, 19990, 30375)),
    "FactionHospital": ((468, 450, 450, 0, 800), (20, 1900, 1800, 0, 1600), (21, 9900, 9500, 0, 2400), (22, 0, 0, 450, 3200),
                        (23, 0, 0, 950, 4000), (80, 0, 0, 2900, 4800), (308, 0, 0, 6500, 5600), (309, 0, 0, 9500, 6400),
                        (311, 0, 0, 14500, 7200), (312, 0, 0, 19500, 8000)),
    "FactionStable": ((247, 457, 671, 0, 2100), (15, 0, 0, 3100, 2800), (293, 0, 0, 6300, 3600), (16, 0, 0, 9100, 4200),
                      (294, 0, 0, 12000, 6900)),
    "FactionWatchtower": ((17, 0, 0, 950, 3000), (18, 0, 0, 3900, 4500), (268, 0, 0, 4900, 6000), (19, 0, 0, 8900, 7500),
                          (295, 0, 0, 14900, 9000)),
    "FactionHuntertent": ((269, 0, 0, 9990, 1200), (7, 0, 0, 15990, 3600), (270, 0, 0, 23990, 6500), (8, 0, 0, 36990, 7200),
                          (271, 0, 0, 55990, 10800)),
}
# autres batiments du camp, a un seul niveau : poses et deplaces seulement avec un dessin
SUPPLEMENTS = {
    "FactionMaintent": ((233, 3211, 3312, 0, 2900),), "FactionStorage": ((246, 1337, 1389, 0, 3600),),
    "FactionMarket": ((249, 14789, 15288, 0, 9000),), "FactionGuardpost": ((248, 5485, 5554, 0, 6600),),
    "FactionArmory": ((336, 0, 0, 990, 900),), "FactionFieldkitchen": ((337, 0, 0, 4990, 1500),),
    "FactionFlag": ((338, 788, 875, 0, 1800),), "FactionTrainingground": ((339, 1566, 1605, 0, 3000),),
}
TENTE, PREMIUM = "FactionUnittent", "FactionPUnittent"
PLACES = {TENTE: (5, 8, 10, 12, 99, 164, 657, 1641, 3282, 5469), PREMIUM: (8, 12, 16, 20, 141, 234, 938, 2344, 4688, 7813)}   # soldats par niveau
AUTRES = tuple(n for n in BATIMENTS if n not in (TENTE, PREMIUM))
NOMS_BATIMENTS = {TENTE: "tente", PREMIUM: "tente premium", "FactionBarracks": "caserne",
                  "FactionUnitCamp": "camp des auxiliaires", "FactionHospital": "hopital", "FactionStable": "ecurie",
                  "FactionWatchtower": "tour de guet", "FactionHuntertent": "tente de chasse",
                  "FactionMaintent": "grande tente", "FactionStorage": "reserve", "FactionMarket": "marche",
                  "FactionGuardpost": "poste de garde", "FactionArmory": "armurerie (deco)", "FactionFieldkitchen": "cuisine (deco)",
                  "FactionFlag": "drapeau (deco)", "FactionTrainingground": "terrain d'entrainement (deco)"}
TAILLES = {n: (5, 10) if n in ("FactionBarracks", "FactionUnitCamp") else (5, 5) for n in BATIMENTS}
TAILLES.update({"FactionMaintent": (6, 6), "FactionStorage": (4, 6), "FactionMarket": (6, 9), "FactionGuardpost": (6, 6),
                "FactionArmory": (3, 3), "FactionFieldkitchen": (4, 5), "FactionFlag": (3, 3), "FactionTrainingground": (4, 5)})
TAILLES_AUTRES = {499: (3, 3), 500: (3, 3), 3211: (5, 5)}
NOMBRE_MAX = dict({n: 1 for n in AUTRES}, FactionMaintent=1, FactionMarket=1, FactionStorage=10)     # au plus dans un camp (items.json)
DECORATIONS = {"FactionTrainingground": 6, "FactionFlag": 3}     # moral donne ; payees en bois et en pierre (l'armurerie et la cuisine : en rubis, jamais posees seules)
COFFRES = range(514, 530)      # coffres des nouveaux terrains (4 x 4) : a ramasser, ils prennent de la place
TAILLE_INCONNUE = (10, 10)     # batiment jamais vu : on lui laisse beaucoup de place plutot que de construire dessus
SOL_DEPART, SOL_EXTENSION = 200, 201
EXTENSIONS = ((1305, 1352), (2062, 2227), (3204, 3545), (4699, 5272), (6527, 7384), (8675, 9864), (11129, 12698), (13881, 15877),
              (16923, 19390), (20248, 23231), (23850, 27391), (27724, 31866), (31866, 36649), (36270, 41736), (40934, 47123),
              (45853, 52805))  # bois, pierre de la 1re a la 16e extension
NB_TENTES_MAX = 100
PRIX_CAMP = {1: 900, 2: 9000}                 # bois, et autant de pierre
PRIX_AUXILIAIRE = 85                          # pieces (items.json, units.costC1)
CAMPS_DEPART = {0: "ne pas rejoindre", 1: "900 bois et 900 pierre", 2: "9 000 bois et 9 000 pierre"}   # le 3e coute 49 000 rubis : jamais
DEPART_DEFAUT = 2
ESSAIS_ENTREE = 3              # refus du jeu a l'entree avant d'abandonner
FINI, EN_POSE, EN_AMELIORATION = 4, 2, 13

GRATUITS = (600, 300, 240)     # s : fin gratuite du jeu (240 pour tous, plus avec le VIP : 600 vu le 22/12) ; le jeu tranche
CODE_PAS_GRATUIT = 287
CODE_CONFIRMER_PRIX = 440      # achat en rubis : le jeu annonce le prix (CC2T) et attend la meme demande avec ce prix (capture du 22/12)
LIRE_ETAT = 60                 # s entre deux lectures des soldats et ressources (plus vite apres un retour)
RELIRE_ARRIVEE = 10            # s : un envoi vient d'arriver et le jeu ne compte pas encore ses soldats
LIRE_EVENEMENT = 120
PAUSE_REFUS_CAMP = 600         # s : construction refusee par le jeu, reessayee plus tard
ETAPES_CAMP = 10               # actions de construction au plus par passage
PLACES_VIDEES = 5             # dessin : le bot libere la place des prochains batiments a construire, pas de tous d'un coup
DEPLACEMENTS_MAX = 15          # batiments deplaces au plus d'affilee (dessin), les autres modules passent entre deux
MIN_RECHARGE = 10              # soldats : en dessous, pas d'envoi (un trajet pour si peu ne sert a rien)
PART_RECHARGE = 0.2            # camp plus petit que le nombre voulu : un envoi le remplit d'au moins 20 %
LOT_ENGINS, MAX_ENGINS = 3000, 10000       # engins de base : quantite visee au camp (au moins, au plus)
PAUSE_ENGINS = 1800            # s : le jeu a refuse l'envoi des engins, reessaye plus tard
PAUSE_ACHAT = 600
DEBUT_SOLDATS = 700            # soldats au camp a partir desquels on passe du haut ou du bas aux tours du milieu (choix du joueur, 22/12)
DEBUT_MINI = 100               # au debut : pas d'attaque avec moins de soldats que ca
DEBUT_RETOUR = 0.7             # retombe sous 70 % de ce nombre avant la premiere armee complete : retour en haut ou en bas
DEBUT_BATIMENTS = {"FactionBarracks": 2, "FactionUnitCamp": 2}        # construits en premier au debut (bois et pierre)
AUXILIAIRES = 3                # file de recrutement de la caserne du camp (LID)
PILES_CASERNE = (20, 28, 40, 60, 80, 115, 200, 320, 500, 800)         # auxiliaires par emplacement, selon le niveau de la caserne
PLACES_AUXILIAIRES = (500, 550, 650, 800, 1000, 3000, 7000, 14000, 26000, 50000)     # selon le niveau du camp des auxiliaires
RECRUTER = 600                 # s entre deux passages a la caserne du camp
ETAT_FRAIS = 3                 # s : au-dela, les stocks sont relus juste avant un envoi (30/12)
TRAJET_SOLDATS = 7200          # s : trajet au plus d'un envoi de soldats (1 h 36 vu)
PAUSES_REFUS = (30, 60, 300, 900)
DEFAITES_MAX = 2               # armees perdues de suite avant d'arreter les attaques
FICHIER_ETAT = os.path.join(tours.DOSSIER_CAPTURES, "etat_berimond.json")


def entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


# ============================================================================== prix et tailles
def catalogue(chemin=None):
    """{"batiments": {nom: ((numero, bois, pierre, rubis, secondes), ...)}, "extensions": ((bois, pierre), ...), "engins": {numero:
    [effet, valeur, % de points en plus]}} : tables ci-dessus, mises a jour avec items.json quand il a ces lignes."""
    res = {"batiments": {n: [list(x) for x in l] for n, l in {**BATIMENTS, **SUPPLEMENTS}.items()}, "extensions": [list(x) for x in EXTENSIONS],
           "engins": {w: [e[0], e[1], e[1] if e[0] == "points" else 0] for w, e in ENGINS.items()}, "tailles": {}}
    try:
        with open(chemin or tours.FICHIER_ITEMS, encoding="utf-8") as f:
            d = json.load(f)
        par_num = {int(b["wodID"]): b for b in d.get("buildings") or []}
        n = lambda x, k: int(float(x.get(k) or 0))      # noqa: E731
        for niveaux in res["batiments"].values():
            for l in niveaux:
                b = par_num.get(l[0])
                if b:
                    l[1:] = [n(b, "costWood"), n(b, "costStone"), n(b, "costC2"), n(b, "buildDuration")]
        for w, b in par_num.items():
            if n(b, "width") and n(b, "height"):
                res["tailles"][w] = (n(b, "width"), n(b, "height"))
        for e in d.get("expansions") or []:
            if "10" in str(e.get("spaceIDs", "")).split(",") and 1 <= n(e, "expansionLevel") <= len(res["extensions"]):
                res["extensions"][n(e, "expansionLevel") - 1] = [n(e, "costWood"), n(e, "costStone")]
        for u in d.get("units") or []:
            w = int(u["wodID"])
            if w in res["engins"]:
                res["engins"][w] = [res["engins"][w][0], n(u, CHAMPS_ENGINS[res["engins"][w][0]]), n(u, "pointBonus")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    res["niveaux"] = {l[0]: (nom, i) for nom, niveaux in res["batiments"].items() for i, l in enumerate(niveaux, 1)}
    return res


def cout_rubis(camp, etat, cat):
    """Rubis au plus pour atteindre les objectifs. etat : {"tentes": [niveaux], "premium": [niveaux], "batiments": {nom: niveau}}
    d'apres le camp lu par le bot (constructions en cours comptees a leur niveau d'arrivee), ou None : camp vide (le plus cher)."""
    etat = etat if isinstance(etat, dict) else {}
    if camp.get("mode") == "dessin":
        return cout_dessin(camp.get("dessin"), etat.get("dessin"), cat)
    total = 0

    def monter(nom, de, vers):
        return sum(l[3] for l in cat["batiments"][nom][de:vers])
    for cle, nom in (("tentes", TENTE), ("premium", PREMIUM)):
        o = camp.get(cle) or {}
        nb, niveau = o.get("nb") or 0, o.get("niveau") or 0
        if nb and niveau:
            pris = sorted(etat.get(cle) or [], reverse=True)[:nb]
            total += sum(monter(nom, n, niveau) for n in pris + [0] * (nb - len(pris)))
    for nom, niveau in (camp.get("batiments") or {}).items():
        total += monter(nom, (etat.get("batiments") or {}).get(nom, 0), niveau)
    return total


# ============================================================================== reglages
def camp_valide(c, cat=None):
    b = cat["batiments"] if cat else BATIMENTS
    if not isinstance(c, dict) or not isinstance(c.get("actif"), bool):
        return False
    if not c["actif"]:
        return True
    if c.get("mode") == "dessin":
        return (erreur_dessin(c.get("dessin")) is None and _passes_valides(c.get("passes")) and c.get("depart", 0) in CAMPS_DEPART
                and entier(c.get("rubis_max")) is not None and c["rubis_max"] >= 0)
    for cle, nom in (("tentes", TENTE), ("premium", PREMIUM)):
        o = c.get(cle)
        if not isinstance(o, dict):
            return False
        nb, niv = entier(o.get("nb")), entier(o.get("niveau"))
        if nb is None or niv is None or not 0 <= nb <= NB_TENTES_MAX or not 0 <= niv <= len(b[nom]) or (nb > 0) != (niv > 0):
            return False
    autres = c.get("batiments")
    if not isinstance(autres, dict) or not all(n in AUTRES and entier(v) is not None and 1 <= v <= len(b[n]) for n, v in autres.items()):
        return False
    return (isinstance(c.get("agrandir"), bool) and isinstance(c.get("decorations", False), bool) and _passes_valides(c.get("passes")) and c.get("depart", 0) in CAMPS_DEPART
            and entier(c.get("rubis_max")) is not None and c["rubis_max"] >= 0 and isinstance(c.get("id"), (int, float)))


def _passes_valides(p):
    return isinstance(p, list) and all(x in PASSES for x in p)


def _soldats_valides(s, permis):
    return isinstance(s, list) and 1 <= len(s) <= NB_SOLDATS_MAX and len(set(map(str, s))) == len(s) and all(x in permis for x in s)


def pain_a_choisir(cfg):
    """La recharge envoie des soldats a l'hydromel (ou au boeuf) et le joueur n'a pas encore choisi ses soldats pain du depart ?"""
    r = cfg.get("recharge") if isinstance(cfg, dict) else None
    return (isinstance(r, dict) and r.get("actif") is True and isinstance(r.get("soldats"), list) and any(w in REGIMES for w in r["soldats"])
            and not r.get("pain"))


def recharge_valide(r):
    if isinstance(r, dict) and r.get("actif") and (pain_a_choisir({"recharge": r}) or r.get("pain") and not _soldats_valides(r["pain"], SOLDATS_PAIN)):
        return False
    return (isinstance(r, dict) and isinstance(r.get("actif"), bool) and isinstance(r.get("rachat", True), bool)
            and (not r["actif"] or (r.get("depart") in tours.DEPARTS_VERT and _soldats_valides(r.get("soldats"), tours.IDS_UNITES_TOURS)
                                    and entier(r.get("seuil")) is not None and 1 <= r["seuil"] <= SEUIL_MAX and _passes_valides(r.get("passes"))
                                    and all(p in transferts.PASSES for p in r["passes"]))))


def engins_valides(e):
    for genre, cases in CASES_ENGINS.items():
        l = e.get(genre) if isinstance(e, dict) else None
        if not isinstance(l, list) or len(l) > cases:
            return False
        for p in l:
            if (not isinstance(p, list) or len(p) != 2 or p[0] not in ENGINS or entier(p[1]) is None
                    or not 1 <= p[1] <= MAX_PAR_VAGUE.get(p[0], QUANTITE_MAX)
                    or genre == "flanc" and p[0] in ENGINS_CENTRE):
                return False
    return True


def cotes_attaque(a):
    """Cotes a remplir, dans l'ordre L (flanc gauche), M (centre), R (flanc droit) ; les 3 si rien n'est regle."""
    return combat.normaliser_cotes(a.get("cotes", "LMR"))


def en_presets(a):
    return a.get("mode") == "presets"


def en_vagues(a):
    return a.get("mode") == "vagues"


def objectif(a):
    """Reglage « rubis puis points » s'il est actif, sinon None."""
    o = a.get("objectif")
    return o if isinstance(o, dict) and o.get("actif") is True else None


def armees(a):
    """Armees qui vont servir : [(nom, armee)] ; une seule sans objectif de points."""
    o = objectif(a)
    return [("rubis", a), ("points", o["armee"])] if o else [("", a)]


def _cases_valides(l, nb, permis, maxi):
    return (isinstance(l, list) and len(l) <= nb
            and all(isinstance(p, list) and len(p) == 2 and p[0] in permis and entier(p[1]) is not None and 0 <= p[1] <= maxi for p in l))


def grille_valide(g):
    """Attaque vague par vague : {"vagues": [{"L" | "M" | "R": {"T": [[engin, nombre]...], "U": [[soldat, nombre]...]}}...],
    "cour": [[soldat, nombre]...], "secours": [engins de points], "suite": la derniere vague sert aussi pour les suivantes (26/12),
    "soutien": [soldat de secours]} ; nombre 0 = au maximum. Pas d'engins sans soldat sur un cote."""
    if not isinstance(g, dict) or not isinstance(g.get("vagues"), list) or not 1 <= len(g["vagues"]) <= VAGUES_MAX:
        return False
    permis = tours.IDS_UNITES_TOURS + SOLDATS_CAMP
    for v in g["vagues"]:
        for c in "LMR":
            s = v.get(c) if isinstance(v, dict) else None
            engins = tuple(w for w in ENGINS if c == "M" or w not in ENGINS_CENTRE)
            if (not isinstance(s, dict) or not _cases_valides(s.get("T"), combat.NB_CASES[(c, "T")], engins, QUANTITE_MAX)
                    or not _cases_valides(s.get("U"), combat.NB_CASES[(c, "U")], permis, SOLDATS_CASE_MAX) or s["T"] and not s["U"]):
                return False
    return (any(g["vagues"][0][c]["U"] for c in "LMR") and _cases_valides(g.get("cour"), combat.CASES_COUR, permis, SOLDATS_CASE_MAX)
            and isinstance(g.get("secours"), list) and all(w in ENGINS_POINTS for w in g["secours"])
            and isinstance(g.get("suite", False), bool) and isinstance(g.get("soutien", []), list) and len(g.get("soutien", [])) <= 1
            and all(w in permis for w in g.get("soutien", [])))


def armee_valide(a):
    """Une armee : preselections (et unite de remplacement), vague par vague (grille) ou remplissage automatique (cotes, soldats, vagues,
    engins) ; cheval."""
    if not isinstance(a, dict) or a.get("cheval") not in CHEVAUX + ("N",) or a.get("mode", "auto") not in ("auto", "vagues", "presets"):
        return False
    permis = tours.IDS_UNITES_TOURS + SOLDATS_CAMP
    if en_vagues(a):
        return grille_valide(a.get("grille"))
    if en_presets(a):
        return (tours.preselections_valides(a.get("presets")) and _soldats_valides(a.get("remplacement"), permis) and len(a["remplacement"]) == 1
                and entier(a.get("vagues_presets")) is not None and 0 <= a["vagues_presets"] <= VAGUES_MAX)
    return bool(cotes_attaque(a) and _soldats_valides(a.get("soldats"), permis)
                and all(entier(a.get(k)) is not None and mini <= a[k] <= VAGUES_MAX for k, mini in (("vagues_engins", 0), ("vagues", 1)))
                and engins_valides(a.get("engins")))


def debut_valide(d):
    return d is None or (isinstance(d, dict) and isinstance(d.get("actif"), bool) and entier(d.get("soldats")) is not None
                         and DEBUT_MINI <= d["soldats"] <= SEUIL_MAX)


def attaque_valide(a):
    if not isinstance(a, dict) or not isinstance(a.get("actif"), bool):
        return False
    if not a["actif"]:
        return True
    if not debut_valide(a.get("debut")) or not isinstance(a.get("auxiliaires", True), bool):
        return False
    o = objectif(a)
    return (tours.commandants_valides(a.get("commandants")) and a.get("voie") in VOIES and armee_valide(a)
            and (o is None or entier(o.get("points")) is not None and 1 <= o["points"] <= POINTS_MAX and o.get("voie") in VOIES
                 and isinstance(o.get("continuer"), bool) and armee_valide(o.get("armee"))))


def lire_etat(fichier=FICHIER_ETAT, maintenant=None):
    """Etat garde par le bot (pour la page) : {} s'il n'a encore rien lu ; evenement fini : seulement les rubis deja depenses avec ces
    reglages (ils comptent encore si le bot entre tout seul dans l'evenement suivant)."""
    try:
        with open(fichier, encoding="utf-8") as f:
            d = json.load(f)
        return d if float(d.get("fin") or 0) > (maintenant or time.time()) else {k: d[k] for k in ("id", "depense") if k in d}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def config_valide(cfg):
    try:
        e = cfg.get("entree")
        return (camp_valide(cfg.get("camp")) and recharge_valide(cfg.get("recharge")) and attaque_valide(cfg.get("attaque"))
                and (e is None or e["depart"] in CAMPS_DEPART and entier(e["depart"]) is not None)
                and any(cfg[k]["actif"] for k in ("camp", "recharge", "attaque")))
    except (AttributeError, KeyError, TypeError):
        return False


def texte_passes(p):
    return ", ".join(NOMS_PASSES[x] for x in PASSES if x in p) or "aucun"


def camp_depart(cfg):
    """Camp de depart choisi pour entrer dans l'evenement (0 : le joueur rejoint lui-meme). Ancien reglage : dans la rubrique « camp », ou
    0 voulait surtout dire « pas regle »."""
    e = cfg.get("entree")
    if isinstance(e, dict):
        return e["depart"]
    c = cfg.get("camp")
    return (c.get("depart") if isinstance(c, dict) else 0) or DEPART_DEFAUT


def seuil_debut(a):
    """Nombre de soldats a partir duquel on attaque le milieu (0 : pas de debut particulier)."""
    d = a.get("debut")
    return DEBUT_SOLDATS if d is None else d["soldats"] if d["actif"] else 0


def nom_soldat(w):
    for base in tours.IDS_UNITES_TOURS:
        if w in tours.niveaux_unite(base):
            return next(u[1] for u in tours.UNITES_TOURS if u[0] == base)
    return NOMS_SOLDATS_CAMP.get(w, "soldat %s" % w)


def textes_grille(g):
    """Une ligne par vague ; les vagues identiques qui se suivent sont regroupees."""
    def pile(p, nom):
        return "%s %s" % ("max" if p[1] == 0 else fmt(p[1]), nom)

    def cote(s):
        return " + ".join([pile(p, nom_soldat(p[0])) for p in s["U"]] + [pile(p, NOMS_ENGINS[p[0]]) for p in s["T"]])
    lignes, i, v = [], 0, g["vagues"]
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[j + 1] == v[i]:
            j += 1
        lignes.append("%s : %s" % ("vagues %d et suivantes" % (i + 1) if g.get("suite") and j == len(v) - 1 else "vagues %d a %d" % (i + 1, j + 1) if j > i else "vague %d" % (i + 1),
                                   " ; ".join("%s %s" % (combat.NOMS_COTES[c], cote(v[i][c])) for c in "LMR" if v[i][c]["U"]) or "vide"))
        i = j + 1
    if g["cour"]:
        lignes.append("cour : " + " + ".join(pile(p, nom_soldat(p[0])) for p in g["cour"]))
    lignes.append("soldat de secours : %s" % (nom_soldat(g["soutien"][0]) if g.get("soutien") else "aucun (s'il manque des soldats, le bot attend)"))
    return lignes


def texte_armee(a):
    if en_vagues(a):
        return "CASE PAR CASE, %d vague(s) reglee(s)" % len(a["grille"]["vagues"])
    if en_presets(a):
        p = a["presets"]
        return ("PRESELECTIONS (vague 1 : %d, vague 2 : %d, vague 3 : %d, vague 4 et suivantes : %d), %s ; soldats manquants : %s"
                % (tuple(p[:4]) + ("%d vague(s) par attaque" % a["vagues_presets"] if a["vagues_presets"] else "toutes les vagues",
                                   nom_soldat(a["remplacement"][0]))))
    return "cotes : %s, soldats %s, %d vague(s) par attaque" % (combat.texte_cotes(cotes_attaque(a)), ", ".join(nom_soldat(w) for w in a["soldats"]),
                                                                 a["vagues"])


def resume_config(cfg):
    c, r, a = cfg["camp"], cfg["recharge"], cfg["attaque"]
    d = camp_depart(cfg)
    lignes = ["entree : si l'evenement n'a pas commence, le bot attend ; sans camp, %s"
              % ("il entre avec le camp a %s (chateau principal)" % CAMPS_DEPART[d] if d else "il attend que tu rejoignes toi-meme")]
    if c["actif"] and c.get("mode") == "dessin":
        n = niveaux_dessin(c["dessin"])
        lignes.append("camp : ton dessin, %d batiments (%d tentes, %d premium), %d agrandissement(s)"
                      % (len(c["dessin"]["batiments"]), len(n.get(TENTE, ())), len(n.get(PREMIUM, ())), len(c["dessin"]["terrains"])))
        lignes.append("rubis pour le camp : %s au plus ; passe-temps : %s" % (fmt(c["rubis_max"]), texte_passes(c["passes"])))
    elif c["actif"]:
        o = ["%d %s(s) au niveau %d" % (c[k]["nb"], NOMS_BATIMENTS[n], c[k]["niveau"])
             for k, n in (("tentes", TENTE), ("premium", PREMIUM)) if c[k]["nb"]]
        o += ["%s au niveau %d" % (NOMS_BATIMENTS[n], v) for n, v in c["batiments"].items()]
        lignes.append("camp : %s ; %s%s" % (", ".join(o) or "rien a construire",
                                            "agrandi avec du bois et de la pierre s'il manque de la place" if c["agrandir"] else "jamais agrandi",
                                            " ; decorations dans la place libre ensuite" if c.get("decorations") else ""))
        lignes.append("rubis pour le camp : %s au plus ; passe-temps : %s" % (fmt(c["rubis_max"]), texte_passes(c["passes"])))
    else:
        lignes.append("camp : le bot n'y construit rien")
    if r["actif"]:
        lignes.append("recharge : en dessous de %s soldats au camp, envoi de %s ; passe-temps : %s"
                      % (fmt(r["seuil"]), ", ".join(nom_soldat(w) for w in r["soldats"]), texte_passes(r["passes"])))
        if any(w in REGIMES for w in r["soldats"]):
            lignes.append("soldats pain au depart : %s, tant que le camp n'a pas de quoi nourrir les autres %d h (hydromel gagne aux tours du milieu)"
                          % (", ".join(nom_soldat(w) for w in r["pain"]), HEURES_RESERVE))
        lignes.append("engins : tous ceux de Berimond partent avec les soldats ; engins de base %s"
                      % ("rachetes en pieces quand il n'y en a plus (reserve de %s pieces gardee)" % fmt(tours.PIECES_RESERVE)
                         if r.get("rachat", True) else "jamais rachetes"))
    else:
        lignes.append("recharge : non (tu envoies les soldats toi-meme)")
    if a["actif"]:
        o = objectif(a)
        lignes.append("attaques : %s, commandants %s" % (
            "rubis aux tours du milieu, puis %s points (%s) quand la derniere tour du milieu est la" % (fmt(o["points"]), NOMS_VOIES[o["voie"]]) if o
            else NOMS_VOIES[a["voie"]] + (" (rubis et points)" if a["voie"] == "milieu" else ""), ";".join(map(str, a["commandants"]))))
        if seuil_debut(a):
            lignes.append("debut : %s avec tous les soldats presents jusqu'a %s soldats au camp%s" % (
                NOMS_VOIES[a["voie"]] if a["voie"] != "milieu" and not o else "tours du haut ou du bas", fmt(seuil_debut(a)),
                " ; auxiliaires recrutes a la caserne du camp (pieces)" if a.get("auxiliaires", True) else ""))
        if o:
            lignes.append("si la derniere tour du milieu tombe avant les %s points : %s" % (
                fmt(o["points"]), "le bot continue en haut ou en bas, sur la tour du plus haut niveau" if o["continuer"] else "le bot arrete les attaques"))
        for nom, x in armees(a):
            lignes.append("armee%s : %s" % (" " + nom if nom else "", texte_armee(x)))
            if en_vagues(x):
                lignes += ["   " + l for l in textes_grille(x["grille"])]
    else:
        lignes.append("attaques : non")
    return lignes


# ============================================================================== le camp : lecture, place libre, choix de la construction
def taille(wod, sens, cat):
    niv = cat["niveaux"].get(wod)
    w, h = TAILLES[niv[0]] if niv else (4, 4) if wod in COFFRES else cat["tailles"].get(wod) or TAILLES_AUTRES.get(wod) or TAILLE_INCONNUE
    return (h, w) if sens % 2 else (w, h)


def lire_camp(d):
    """Reponse jaa (ou ebe) du camp -> {"batiments": [{"oid","wod","x","y","sens","fait","etat","cible"}], "sols": [...],
    "emplacements": [...], "bois", "pierre", "max_bois", "max_pierre"}, ou None si ce n'est pas le camp."""
    g = (d or {}).get("gca") if isinstance(d, dict) else None
    try:
        a = g["A"]
        if a[0] != TYPE_CAMP:
            return None
        bats = [{"wod": b[0], "oid": b[1], "x": b[2], "y": b[3], "sens": b[4], "fait": b[5], "etat": b[6],
                 "cible": b[16] if len(b) > 16 else -1} for b in g["BD"]]
        res = {"id": a[3], "batiments": bats, "sols": [list(b[:5]) for b in g["BG"]],
               "emplacements": list((g.get("scl") or {}).get("OIDL") or [])}
    except (KeyError, TypeError, IndexError):
        return None
    grc, gpa = d.get("grc") or {}, d.get("gpa") or {}
    res["bois"], res["pierre"] = float(grc.get("W") or 0), float(grc.get("S") or 0)
    res["max_bois"], res["max_pierre"] = float(gpa.get("MRW") or 0), float(gpa.get("MRS") or 0)
    return res


def niveau_final(b, cat):
    """(nom, niveau a la fin des travaux) d'un batiment du camp, ou None s'il n'est pas gere par le bot."""
    return cat["niveaux"].get(b["cible"] if b["etat"] == EN_AMELIORATION and b["cible"] in cat["niveaux"] else b["wod"])


def niveau_ecurie(camp, cat):
    """Niveau de l'ecurie utilisable au camp (pendant une amelioration : l'ancien niveau), 0 s'il n'y en a pas."""
    niveaux = [cat["niveaux"].get(b["wod"]) for b in camp["batiments"] if b["etat"] != EN_POSE]
    return max([n[1] for n in niveaux if n and n[0] == ECURIE], default=0)


def champs_cheval(choix, ecurie):
    """Champs du cheval dans le paquet d'attaque. Plumes : le jeu prend lui-meme le meilleur cheval du camp (capture du 22/12)."""
    if choix == "F":
        return {"HBW": -1, "PTT": 1}
    return {"HBW": CHEVAUX_PIECES[ecurie], "PTT": 0} if ecurie in CHEVAUX_PIECES else dict(tours.A_PIED)


def resume_camp(camp, cat):
    """Camp lu -> niveaux (pour les objectifs et la page) : {"tentes": [...], "premium": [...], "batiments": {nom: niveau}}."""
    res = {"tentes": [], "premium": [], "batiments": {}}
    for b in camp["batiments"]:
        n = niveau_final(b, cat)
        if n is None:
            continue
        if n[0] == TENTE:
            res["tentes"].append(n[1])
        elif n[0] == PREMIUM:
            res["premium"].append(n[1])
        elif n[0] in AUTRES:
            res["batiments"][n[0]] = max(n[1], res["batiments"].get(n[0], 0))
    res["tentes"].sort(reverse=True)
    res["premium"].sort(reverse=True)
    return res


def cases_sol(camp):
    """Cases du camp ou l'on peut construire."""
    sol = set()
    for w, _, x, y, sens in camp["sols"]:
        l, h = (20, 20) if w == SOL_DEPART else (20, 10) if sens % 2 else (10, 20)
        sol |= {(i, j) for i in range(x, x + l) for j in range(y, y + h)}
    return sol


def cases_prises(camp, cat):
    prises = set()
    for b in camp["batiments"]:
        l, h = taille(b["wod"], b["sens"], cat)
        prises |= {(i, j) for i in range(b["x"], b["x"] + l) for j in range(b["y"], b["y"] + h)}
    return prises


def place_libre(camp, nom, cat, refus=()):
    """(x, y, sens) d'une place libre pour ce batiment, ou None. Places rangees par 5 cases d'abord (tentes bien serrees)."""
    libres = cases_sol(camp) - cases_prises(camp, cat)
    if not libres:
        return None
    w, h = TAILLES[nom]
    coins = sorted(libres, key=lambda c: ((c[0] % 5 != 0) + (c[1] % 5 != 0), c[1], c[0]))
    for sens, (l, m) in ((0, (w, h)), (1, (h, w)))[:1 if w == h else 2]:
        for x, y in coins:
            if (x, y, sens) not in refus and all((i, j) in libres for i in range(x, x + l) for j in range(y, y + m)):
                return x, y, sens
    return None


def decorations(camp, cat, refus=()):
    """[(nom, (x, y, sens))] : les decorations qui donnent le plus de moral dans la place libre du camp. Plusieurs facons de remplir sont
    essayees. Le calcul est refait apres chaque pose : chaque facon pose dans un ordre fixe, donc le total ne peut pas baisser."""
    libres, mieux, total = cases_sol(camp) - cases_prises(camp, cat), [], 0
    formes = {(n, s): (TAILLES[n][::-1] if s else TAILLES[n]) for n in DECORATIONS for s in ((0, 1) if TAILLES[n][0] != TAILLES[n][1] else (0,))}
    grands, petits = [f for f in formes if f[0] != "FactionFlag"], [f for f in formes if f[0] == "FactionFlag"]
    for coins in (sorted(libres), sorted(libres, key=lambda c: (c[1], c[0]))):
        for ordre in (grands + petits, grands[::-1] + petits, petits + grands):
            for passes in ([[f] for f in ordre], [ordre]):            # une forme apres l'autre, ou toutes a chaque case
                reste, plan = set(libres), []
                for groupe in passes:
                    for x, y in coins:
                        if (x, y) not in reste:
                            continue
                        for f in groupe:
                            l, m = formes[f]
                            cases = [(i, j) for i in range(x, x + l) for j in range(y, y + m)]
                            if (x, y, f[1]) not in refus and all(p in reste for p in cases):
                                reste.difference_update(cases)
                                plan.append((f[0], (x, y, f[1])))
                                break
                moral = sum(DECORATIONS[n] for n, _ in plan)
                if moral > total:
                    mieux, total = plan, moral
    return mieux


def nb_extensions(camp):
    return sum(1 for s in camp["sols"] if s[0] == SOL_EXTENSION)


def extensions_possibles(camp):
    """Places ou le jeu propose d'agrandir le camp, [(x, y, sens)] : meme calcul que lui (terrains de 10 x 20 colles au camp,
    IsoDataObjectGroupExpansion.createExpansionObjects), les plus proches du centre d'abord."""
    depart = next((s for s in camp["sols"] if s[0] == SOL_DEPART), None)
    if depart is None:
        return []
    sol, (x0, y0) = cases_sol(camp), depart[2:4]
    n = nb_extensions(camp) + 1
    xs, ys, xf, yf = x0 - 20, y0 - 20, x0 + 40 + (10 if n >= 17 else 0), y0 + 40
    res = []
    for x in range(xs, xf, 20):                       # terrains couches (20 x 10)
        for y in range(ys, yf, 10):
            if (x, y) in sol:
                continue
            haut = (x, y - 1) in sol and (x + 19, y - 1) in sol
            bas = (x, y + 11) in sol and (x + 19, y + 11) in sol
            if haut and not bas:
                res.append((x, y, 1))
            elif bas:
                res.append((x, y, 3))
    for y in range(ys, yf, 20):                       # terrains debout (10 x 20)
        for x in range(xs, xf, 10):
            if (x, y) in sol:
                continue
            gauche = (x - 1, y) in sol and (x - 1, y + 19) in sol
            droite = (x + 11, y) in sol and (x + 11, y + 19) in sol
            if gauche and not droite:
                res.append((x, y, 0))
            elif droite:
                res.append((x, y, 2))
    libre = lambda e: not any((i, j) in sol for i in range(e[0], e[0] + (20 if e[2] % 2 else 10))       # noqa: E731
                              for j in range(e[1], e[1] + (10 if e[2] % 2 else 20)))
    centre = lambda e: math.hypot(e[0] + (10 if e[2] % 2 else 5) - x0 - 10, e[1] + (5 if e[2] % 2 else 10) - y0 - 10)   # noqa: E731
    return sorted((e for e in res if libre(e)), key=centre)


def objectifs(c, camp, cat):
    """Constructions encore a faire, dans l'ordre : tentes normales, tentes premium, autres batiments ; dans chaque sorte, ce qui
    manque d'abord, puis le plus bas niveau. Les N tentes gardees sont les plus avancees. Celles en travaux ne sont pas proposees."""
    res = []
    for cle, nom in (("tentes", TENTE), ("premium", PREMIUM)):
        nb, vise = c[cle]["nb"], c[cle]["niveau"]
        if not nb:
            continue
        siens = sorted(((niveau_final(b, cat)[1], b) for b in camp["batiments"] if (niveau_final(b, cat) or ("",))[0] == nom),
                       key=lambda x: (-x[0], x[1]["oid"]))[:nb]
        res += [{"genre": "poser", "nom": nom, "niveau": 1}] * min(1, nb - len(siens))
        res += [{"genre": "ameliorer", "nom": nom, "niveau": n + 1, "oid": b["oid"]}
                for n, b in sorted(siens, key=lambda x: (x[0], x[1]["oid"])) if n < vise and b["etat"] == FINI]
    for nom in AUTRES:
        vise = c["batiments"].get(nom)
        if not vise:
            continue
        sien = max(((niveau_final(b, cat)[1], b["oid"], b) for b in camp["batiments"] if (niveau_final(b, cat) or ("",))[0] == nom),
                   default=None, key=lambda x: x[:2])
        if sien is None:
            res.append({"genre": "poser", "nom": nom, "niveau": 1})
        elif sien[0] < vise and sien[2]["etat"] == FINI:
            res.append({"genre": "ameliorer", "nom": nom, "niveau": sien[0] + 1, "oid": sien[1]})
    for a in res:
        a["wod"], a["bois"], a["pierre"], a["rubis"], a["duree"] = cat["batiments"][a["nom"]][a["niveau"] - 1]
    return res


def texte_action(a):
    return ("%s niveau %d" if a["genre"] == "ameliorer" else "nouvelle construction : %s (niveau %d)") % (NOMS_BATIMENTS[a["nom"]], a["niveau"])


# ============================================================================== l'attaque
class PlusDeSoldats(Exception):
    pass


# ============================================================================== le dessin du joueur (camp fictif de l'interface)
# {"terrains": [[x, y, couche]], "batiments": [[nom, niveau, x, y, sens]], "tailles": {"#numero": [largeur, hauteur]}} ; cases comptees
# depuis le coin du terrain de depart ; couche 0 : terrain de 10 x 20, 1 : 20 x 10 ; sens 0 ou 1 (tourne). "#numero" : batiment que le
# bot ne sait pas construire (deco speciale...) : deplace seulement. L'ordre des listes est l'ordre de construction.
TERRAINS_MAX = len(EXTENSIONS)
BATIMENTS_DESSIN_MAX = 300


def taille_dessin(nom, sens, tailles=None):
    w, h = TAILLES.get(nom) or (tailles or {}).get(nom) or TAILLE_INCONNUE
    return (h, w) if sens % 2 else (w, h)


def cases_dessin(b, tailles=None, x0=0, y0=0):
    l, h = taille_dessin(b[0], b[4], tailles)
    return {(i, j) for i in range(x0 + b[2], x0 + b[2] + l) for j in range(y0 + b[3], y0 + b[3] + h)}


def terrains_ordonnes(terrains):
    """Memes agrandissements, dans un ordre ou le jeu les accepte (chacun touche deja le camp), ou None si c'est impossible."""
    camp, reste, res = {"sols": [[SOL_DEPART, 0, 0, 0, 0]]}, [tuple(t) for t in terrains], []
    while reste:
        possibles = {(x, y, s % 2) for x, y, s in extensions_possibles(camp)}
        t = next((t for t in reste if t in possibles), None)
        if t is None:
            return None
        reste.remove(t)
        res.append(list(t))
        camp["sols"].append([SOL_EXTENSION, 0, *t])
    return res


def erreur_dessin(d):
    """None si le bot peut faire ce dessin, sinon : "format", "vide", "terrain", "niveau", "nombre", "dehors" ou "chevauche"."""
    if not isinstance(d, dict) or not isinstance(d.get("terrains"), list) or not isinstance(d.get("batiments"), list):
        return "format"
    tailles = d.get("tailles", {})
    if (not isinstance(tailles, dict) or len(d["batiments"]) > BATIMENTS_DESSIN_MAX or len(d["terrains"]) > TERRAINS_MAX
            or not all(isinstance(v, list) and len(v) == 2 and all(entier(n) is not None and 1 <= n <= 20 for n in v) for v in tailles.values())
            or not all(isinstance(t, list) and len(t) == 3 and all(entier(n) is not None and abs(n) <= 60 for n in t) for t in d["terrains"])):
        return "format"
    if not d["batiments"]:
        return "vide"
    if terrains_ordonnes(d["terrains"]) is None:
        return "terrain"
    sol = cases_sol({"sols": [[SOL_DEPART, 0, 0, 0, 0]] + [[SOL_EXTENSION, 0, *t] for t in d["terrains"]]})
    prises, nombres = set(), {}
    for b in d["batiments"]:
        if (not isinstance(b, list) or len(b) != 5 or not isinstance(b[0], str) or not all(entier(n) is not None for n in b[1:])
                or b[4] not in (0, 1) or not (b[0] in TAILLES or b[0][:1] == "#" and b[0][1:].isdigit() and b[0] in tailles)):
            return "format"
        if not 1 <= b[1] <= len(BATIMENTS.get(b[0]) or (0,)):
            return "niveau"
        nombres[b[0]] = nombres.get(b[0], 0) + 1
        if nombres[b[0]] > NOMBRE_MAX.get(b[0], BATIMENTS_DESSIN_MAX):
            return "nombre"
        cases = cases_dessin(b, tailles)
        if not cases <= sol:
            return "dehors"
        if cases & prises:
            return "chevauche"
        prises |= cases
    return None


def origine(camp):
    """Coin du terrain de depart (x, y) dans le jeu."""
    s = next((s for s in camp["sols"] if s[0] == SOL_DEPART), None)
    return (s[2], s[3]) if s else None


def nom_dessin(b, cat):
    """Batiment du camp lu -> (nom, niveau) dans un dessin."""
    return niveau_final(b, cat) or ("#%d" % b["wod"], 1)


def dessin_du_camp(camp, cat):
    """Camp lu -> dessin, ou None (terrain de depart inconnu)."""
    o = origine(camp)
    if o is None:
        return None
    terrains = [[s[2] - o[0], s[3] - o[1], s[4] % 2] for s in camp["sols"] if s[0] == SOL_EXTENSION]
    bats, tailles = [], {}
    for b in sorted(camp["batiments"], key=lambda b: b["oid"]):
        if b["wod"] in COFFRES:
            continue
        nom, niveau = nom_dessin(b, cat)
        if nom[0] == "#":
            tailles[nom] = list(taille(b["wod"], 0, cat))
        bats.append([nom, niveau, b["x"] - o[0], b["y"] - o[1], b["sens"] % 2])
    return {"terrains": terrains_ordonnes(terrains) or terrains, "batiments": bats, "tailles": tailles}


def niveaux_dessin(d):
    """{nom: [niveaux, du plus haut au plus bas]}."""
    res = {}
    for b in (d or {}).get("batiments") or []:
        res.setdefault(b[0], []).append(b[1])
    return {n: sorted(l, reverse=True) for n, l in res.items()}


def cout_dessin(d, vu, cat):
    """Rubis au plus pour passer du camp vu par le bot (dessin_du_camp, ou None : camp vide) au dessin."""
    ont, total = niveaux_dessin(vu), 0
    for nom, vises in niveaux_dessin(d).items():
        l, siens = cat["batiments"].get(nom, []), ont.get(nom, [])
        total += sum(sum(x[3] for x in l[(siens[i] if i < len(siens) else 0):n]) for i, n in enumerate(vises))
    return total


def associer(camp, d, cat, paires):
    """Quel batiment du camp devient quel batiment du dessin -> {oid: rang dans le dessin}. Ceux deja poses prennent les plus hauts niveaux du
    dessin (les plus avances d'abord), puis le moins de deplacements. `paires` : choix deja faits, gardes (sinon le bot changerait d'avis en route)."""
    cibles, (x0, y0) = d["batiments"], origine(camp)
    bats = {b["oid"]: (b, nom_dessin(b, cat)) for b in camp["batiments"] if b["wod"] not in COFFRES}
    paires = {o: i for o, i in paires.items() if o in bats and i < len(cibles) and cibles[i][0] == bats[o][1][0]}
    pris = set(paires.values())
    for nom in {c[0] for c in cibles}:
        cumul = [0]
        for x in cat["batiments"].get(nom, []):
            cumul.append(cumul[-1] + x[3] * 1000000 + x[1] + x[2])
        siens = sorted(((n[1], b) for o, (b, n) in bats.items() if n[0] == nom and o not in paires), key=lambda x: (-x[0], x[1]["oid"]))
        vises = sorted(((c[1], i) for i, c in enumerate(cibles) if c[0] == nom and i not in pris), key=lambda x: (-x[0], x[1]))
        n = max(len(siens), len(vises))
        siens, vises = siens + [None] * (n - len(siens)), vises + [None] * (n - len(vises))

        def prix(e, v):
            return 0 if v is None or nom[0] == "#" else max(0, cumul[v[0]] - (cumul[e[0]] if e else 0))

        def exact(e, v):
            if e is None or v is None or (e[1]["x"] - x0, e[1]["y"] - y0) != tuple(cibles[v[1]][2:4]):
                return 0
            return 2 if e[1]["sens"] % 2 == cibles[v[1]][4] else 1
        # a prix egal, echange permis seulement s'il laisse les plus hauts niveaux aux batiments deja poses
        permis = lambda i, j: siens[i] and siens[j] or vises[i] and vises[j] and vises[i][0] == vises[j][0]      # noqa: E731
        change = True
        while change:
            change = False
            for i in range(n):
                for j in range(i + 1, n):
                    a, b = prix(siens[i], vises[i]) + prix(siens[j], vises[j]), prix(siens[i], vises[j]) + prix(siens[j], vises[i])
                    if b < a or b == a and permis(i, j) and (exact(siens[i], vises[j]) + exact(siens[j], vises[i])
                                            > exact(siens[i], vises[i]) + exact(siens[j], vises[j])):
                        vises[i], vises[j], change = vises[j], vises[i], True
        paires.update({e[1]["oid"]: v[1] for e, v in zip(siens, vises) if e and v})
    return paires


def _etat_dessin(camp, d, cat, paires):
    """-> (sol, {case: batiment}, [(rang, batiment du camp ou None, cases visees, batiments qui genent)])."""
    (x0, y0), sol, occupant = origine(camp), cases_sol(camp), {}
    for b in camp["batiments"]:
        l, h = taille(b["wod"], b["sens"], cat)
        occupant.update({(i, j): b["oid"] for i in range(b["x"], b["x"] + l) for j in range(b["y"], b["y"] + h)})
    bats, rangs, res = {b["oid"]: b for b in camp["batiments"]}, {i: o for o, i in paires.items()}, []
    for i, c in enumerate(d["batiments"]):
        b, zone = bats.get(rangs.get(i)), cases_dessin(c, d.get("tailles"), x0, y0)
        genes = sorted({occupant[k] for k in zone if k in occupant} - {b["oid"] if b else None})
        res.append((i, b, zone, [bats[o] for o in genes]))
    return sol, occupant, res


class _Demenagement:
    """Cherche une suite de deplacements qui met chaque batiment a sa place. Le camp est un tableau de cases : -1 hors du terrain,
    0 libre, n + 1 le batiment n. Essais avec des choix differents tant qu'il reste des batiments mal places."""

    def __init__(self, camp, d, cat, paires, figes, fin):
        ox, oy = origine(camp)
        sol = cases_sol(camp)
        bats = camp["batiments"]
        self.fin, self.oids = fin, [b["oid"] for b in bats]
        self.x0, self.y0 = min(x for x, _ in sol), min(y for _, y in sol)
        self.L, self.H = max(x for x, _ in sol) - self.x0 + 1, max(y for _, y in sol) - self.y0 + 1
        self.depart = [-1] * (self.L * self.H)
        self.cases = sorted(self._case(x, y) for x, y in sol)
        for c in self.cases:
            self.depart[c] = 0
        self.dims = [(taille(b["wod"], 0, cat), taille(b["wod"], 1, cat)) for b in bats]
        self.decal = {t: [j * self.L + i for j in range(t[1]) for i in range(t[0])] for ds in self.dims for t in ds}
        self.mobiles = [b["etat"] == FINI and b["oid"] not in figes and b["wod"] not in COFFRES for b in bats]
        self.pos0 = []
        for k, b in enumerate(bats):                        # un batiment qui depasse (jamais vu) : on ne touche a rien
            if not self._dedans(b["x"], b["y"], self.dims[k][b["sens"] % 2]):
                raise ValueError("batiment hors du terrain")
            p, s = self._case(b["x"], b["y"]), b["sens"] % 2
            self.pos0.append((p, s))
            for o in self.decal[self.dims[k][s]]:
                self.depart[p + o] = k + 1
        rang = {o: k for k, o in enumerate(self.oids)}
        self.buts, self.zones = [None] * len(bats), []        # zones : places a vider pour les prochains batiments a construire
        faits = set()
        for o, i in paires.items():
            nom, _, x, y, sens = d["batiments"][i]
            faits.add(i)
            if o in rang and self._dedans(ox + x, oy + y, self.dims[rang[o]][sens]):
                self.buts[rang[o]] = (self._case(ox + x, oy + y), sens)
        for i, c in enumerate(d["batiments"]):
            if len(self.zones) < PLACES_VIDEES and i not in faits and c[0][0] != "#" and self._dedans(ox + c[2], oy + c[3], taille_dessin(c[0], c[4])):
                t = taille_dessin(c[0], c[4])
                self.decal.setdefault(t, [j * self.L + k for j in range(t[1]) for k in range(t[0])])
                self.zones.append([self._case(ox + c[2], oy + c[3]) + o for o in self.decal[t]])

    def _case(self, x, y):
        return (y - self.y0) * self.L + x - self.x0

    def _dedans(self, x, y, t):
        x, y = x - self.x0, y - self.y0
        return (x >= 0 and y >= 0 and x + t[0] <= self.L and y + t[1] <= self.H
                and all(self.depart[(y + j) * self.L + x + i] >= 0 for i in range(t[0]) for j in range(t[1])))

    # ------------------------------------------------ le camp pendant un essai
    def _trop_tard(self):
        return time.monotonic() > self.fin

    def _tient(self, k, p, s):
        t = self.dims[k][s]
        if p % self.L + t[0] > self.L or p // self.L + t[1] > self.H:
            return False
        g, moi = self.g, k + 1
        for o in self.decal[t]:
            if g[p + o] and g[p + o] != moi:
                return False
        return True

    def _mettre(self, k, p, s):
        q, z = self.pos[k]
        for o in self.decal[self.dims[k][z]]:
            self.g[q + o] = 0
        for o in self.decal[self.dims[k][s]]:
            self.g[p + o] = k + 1
        self.pos[k] = (p, s)
        if self.mobiles[k] and self.buts[k] not in (None, (p, s)):
            self.reste.add(k)
        else:
            self.reste.discard(k)

    def _bouger(self, k, p, s):
        self.suite.append((k, self.pos[k], (p, s)))
        self._mettre(k, p, s)

    def _defaire(self, n):
        while len(self.suite) > n:                          # d'abord tout enlever : a l'envers, chaque place rendue est libre
            k, (p, s), _ = self.suite.pop()
            self._mettre(k, p, s)

    def _cote(self, k):
        """Une place libre ou mettre k de cote : hors des places du dessin si possible. -> (case, sens) ou None."""
        meilleur, s0 = None, self.pos[k][1]
        a, b = self.dims[k]
        for s in ((s0,) if a == b else (s0, 1 - s0)):
            zone = self.decal[self.dims[k][s]]
            for p in (self.cases if self.sens > 0 else reversed(self.cases)):
                if self.g[p] not in (0, k + 1) or not self._tient(k, p, s) or (p, s) == self.pos[k]:
                    continue
                if any(self.interdit[p + o] for o in zone):
                    continue
                n = sum(self.vises[p + o] for o in zone)
                if meilleur is None or n < meilleur[0]:
                    meilleur = (n, p, s)
                    if n == 0:
                        return p, s
        return meilleur and meilleur[1:]

    def _creuser(self, k, fond):
        """Aucune place pour k : en faire une, en poussant de petits batiments ailleurs."""
        choix, s0 = [], self.pos[k][1]
        a, b = self.dims[k]
        aire = [x[0][0] * x[0][1] + (0 if self.mobiles[n] else 9999) + (30 if self.buts[n] == self.pos[n] else 0) for n, x in enumerate(self.dims)]
        # prix de chaque case, en sommes cumulees : le prix d'une place se lit d'un coup, seules les meilleures sont regardees de pres
        L, cout = self.L, [0.0] + [v / (x[0][0] * x[0][1]) for v, x in zip(aire, self.dims)]
        cout[k + 1] = 0.0
        S = [0.0] * ((L + 1) * (self.H + 1))
        for y in range(self.H):
            t = 0.0
            for x in range(L):
                g = self.g[y * L + x]
                t += 9999.0 if g < 0 or self.interdit[y * L + x] else cout[g]
                S[(y + 1) * (L + 1) + x + 1] = S[y * (L + 1) + x + 1] + t
        for s in ((s0,) if a == b else (s0, 1 - s0)):
            t = self.dims[k][s]
            zone = self.decal[t]
            if self._trop_tard():
                return None
            places = []
            for p in self.cases:
                x, y = p % L, p // L
                if x + t[0] <= L and y + t[1] <= self.H:
                    h, m = y * (L + 1) + x, (y + t[1]) * (L + 1) + x
                    v = S[m + t[0]] - S[m] - S[h + t[0]] + S[h]
                    if v < 9000:
                        places.append((v, p))
            for _, p in heapq.nsmallest(40, places):
                qui = {self.g[p + o] for o in zone}
                if -1 in qui or any(self.interdit[p + o] for o in zone):
                    continue
                prix = sum(aire[n - 1] for n in qui if n and n != k + 1)
                if prix < 9999:
                    choix.append((prix + self.hasard.random() * 12, p, s))
        for _, p, s in sorted(choix)[:5]:
            n = len(self.suite)
            if self._vider([p + o for o in self.decal[self.dims[k][s]]], k, fond):
                return p, s
            self._defaire(n)
        return None

    def _vider(self, zone, sauf, fond):
        """Enleve tout ce qui occupe ces cases (sauf un batiment) -> True si c'est fait."""
        qui = {self.g[c] - 1 for c in zone if self.g[c]} - {sauf}
        if not all(self.mobiles[k] for k in qui) or self._trop_tard():
            return False
        ancien = self.interdit
        self.interdit = bytearray(ancien)
        for c in zone:
            self.interdit[c] = 1
        try:
            for k in sorted(qui, key=lambda k: (-self.dims[k][0][0] * self.dims[k][0][1], k)):
                if not any(self.g[c] == k + 1 for c in zone):
                    continue                                # deja parti (pousse en faisant de la place a un autre)
                ou = self._cote(k) or (self._creuser(k, fond - 1) if fond else None)
                if ou is None:
                    return False
                if self._tient(k, *ou):
                    self._bouger(k, *ou)
                else:
                    return False
            return not any(self.g[c] and self.g[c] != sauf + 1 for c in zone)
        finally:
            self.interdit = ancien

    def _mal(self):
        return len(self.reste) + sum(any(self.g[c] for c in z) for z in self.zones)

    def essai(self, graine):
        """-> (nombre de places encore mauvaises, suite)."""
        self.hasard, self.sens = random.Random(graine), 1 if graine % 2 == 0 else -1
        self.g, self.pos, self.suite, self.interdit = list(self.depart), list(self.pos0), [], bytearray(len(self.depart))
        self.reste = {k for k, b in enumerate(self.buts) if b and self.mobiles[k] and b != self.pos0[k]}
        meilleur = (self._mal(), 0)
        while len(self.suite) < 400:
            encore = True
            while encore:                                   # tout ce qui peut aller directement a sa place
                encore = False
                for k in sorted(self.reste):
                    if self._tient(k, *self.buts[k]):
                        self._bouger(k, *self.buts[k])
                        encore = True
            mal = self._mal()
            if mal < meilleur[0]:
                meilleur = (mal, len(self.suite))
            if not mal or self._trop_tard():
                break
            self.vises = bytearray(len(self.g))
            cibles = [([self.buts[k][0] + o for o in self.decal[self.dims[k][self.buts[k][1]]]], k) for k in sorted(self.reste)]
            cibles += [(z, -1) for z in self.zones if any(self.g[c] for c in z)]
            for z in [z for z, _ in cibles] + self.zones:
                for c in z:
                    self.vises[c] = 1
            self.hasard.shuffle(cibles)
            fait = False
            for fond in (0, 1, 2):
                for zone, k in cibles:
                    n = len(self.suite)
                    if self._vider(zone, k, fond) and (k < 0 or self._tient(k, *self.buts[k])):
                        if k >= 0 and self.pos[k] != self.buts[k]:
                            self._bouger(k, *self.buts[k])
                        fait = True
                        break
                    self._defaire(n)
                if fait:
                    break
            if not fait:
                break
        return meilleur[0], self.suite[:meilleur[1]]


def plan_deplacements(camp, d, cat, paires, figes=(), secondes=3.0):
    """Suite de deplacements [(oid, (x, y, sens))] qui met les batiments du camp a leur place dans le dessin, preparee en entier avant de
    commencer (le bot ne tourne pas en rond). [] : tout est en place, ou rien ne peut etre ameliore."""
    try:
        m = _Demenagement(camp, d, cat, paires, set(figes), time.monotonic() + secondes)
    except ValueError:
        return []
    meilleur, graine = None, 0
    while meilleur is None or meilleur[0] and time.monotonic() < m.fin:
        mal, suite = m.essai(graine)
        if meilleur is None or (mal, len(suite)) < (meilleur[0], len(meilleur[1])):
            meilleur = mal, suite
        graine += 1
    return [(m.oids[k], (p % m.L + m.x0, p // m.L + m.y0, s)) for k, _, (p, s) in meilleur[1]]


def prochain_terrain(d, camp, cat):
    """-> (nombre d'agrandissements du dessin qui manquent, achat du prochain, ou None s'il n'est pas possible dans ce camp)."""
    x0, y0 = origine(camp)
    ont = {(s[2], s[3], s[4] % 2) for s in camp["sols"] if s[0] == SOL_EXTENSION}
    manquants = [t for t in ((x0 + x, y0 + y, c) for x, y, c in d["terrains"]) if t not in ont]
    possibles, n = {(x, y, s % 2): (x, y, s) for x, y, s in extensions_possibles(camp)}, nb_extensions(camp)
    terrain = next((possibles[t] for t in manquants if t in possibles), None)
    if terrain is None or n >= len(cat["extensions"]):
        return len(manquants), None
    bois, pierre = cat["extensions"][n]
    return len(manquants), {"genre": "agrandir", "nom": None, "wod": SOL_EXTENSION, "bois": bois, "pierre": pierre, "rubis": 0, "ou": terrain,
                            "numero": n + 1, "fixe": True}


def objectifs_depart(d, camp, cat, paires, refus=()):
    """Dessin, tant qu'il manque des agrandissements (ordre choisi par le joueur, 22/12) : les batiments deja poses montent la ou ils sont au niveau
    qu'ils auront dans le dessin, puis tous les agrandissements ; rien n'est deplace avant. Les tentes d'abord, la plus avancee en premier (le
    niveau 5 donne 99 places). Caserne et camp des auxiliaires : poses tout de suite s'il n'y en a pas. « attendre » : le bois et la pierre sont gardes
    pour cette construction. -> liste d'actions, ou None : plus d'agrandissement a acheter (ou impossible, ou trop cher pour les entrepots)."""
    _, terrain = prochain_terrain(d, camp, cat)
    if terrain is None or camp["max_bois"] and (terrain["bois"] > camp["max_bois"] or terrain["pierre"] > camp["max_pierre"]):
        return None
    bats, res, en_cours = {b["oid"]: b for b in camp["batiments"]}, [], False
    for oid, i in paires.items():
        b, nom = bats.get(oid), d["batiments"][i][0]
        if b is None or nom[0] == "#" or nom_dessin(b, cat)[1] >= d["batiments"][i][1]:
            continue
        niveau = nom_dessin(b, cat)[1] + 1
        if b["etat"] == FINI:
            res.append({"genre": "ameliorer", "nom": nom, "niveau": niveau, "oid": oid})
        else:                                             # en travaux, et il montera encore : les agrandissements attendent
            en_cours = en_cours or not cat["batiments"][nom][niveau - 1][3]
    res.sort(key=lambda a: (a["nom"] != TENTE, a["nom"] != PREMIUM, -a["niveau"], a["oid"]))
    poses = []
    for nom in DEBUT_BATIMENTS:
        if any(c[0] == nom for c in d["batiments"]) and not any(nom_dessin(b, cat)[0] == nom for b in camp["batiments"]):
            ou = place_libre(camp, nom, cat, refus)
            if ou is not None:
                poses.append({"genre": "poser", "nom": nom, "niveau": 1, "ou": ou, "fixe": True})
    res = poses + res
    for a in res:
        a["wod"], a["bois"], a["pierre"], a["rubis"], a["duree"] = cat["batiments"][a["nom"]][a["niveau"] - 1]
    return [dict(a, attendre=True) for a in res + ([] if en_cours else [terrain])]


def objectifs_dessin(d, camp, cat, paires):
    """-> (constructions encore a faire, dans l'ordre du dessin ; ce qui bloque, ou None)."""
    (x0, y0), (sol, _, etats) = origine(camp), _etat_dessin(camp, d, cat, paires)
    manquants, terrain = prochain_terrain(d, camp, cat)
    res, bloque = [], None
    if manquants and terrain is None:
        bloque = "un agrandissement de ton dessin n'est pas possible dans ton camp : ouvre le camp fictif et repars de ton camp actuel"

    def agrandir():
        if terrain is not None and not any(a["genre"] == "agrandir" for a in res):
            res.append(terrain)
    en_trop = mal_places = 0
    for i, b, zone, genes in etats:
        nom, niveau, x, y, sens = d["batiments"][i]
        if b is not None and (b["x"], b["y"], b["sens"] % 2) != (x0 + x, y0 + y, sens):
            if zone <= sol:
                mal_places += b["etat"] == FINI
            else:
                agrandir()
        if nom[0] == "#":
            continue
        a = None
        if b is None:
            if not zone <= sol:
                agrandir()
            elif genes:
                en_trop += 1
            else:
                a = {"genre": "poser", "nom": nom, "niveau": 1, "ou": (x0 + x, y0 + y, sens), "fixe": True}
        elif nom_dessin(b, cat)[1] < niveau and b["etat"] == FINI:
            a = {"genre": "ameliorer", "nom": nom, "niveau": nom_dessin(b, cat)[1] + 1, "oid": b["oid"]}
        if a is not None:
            a["wod"], a["bois"], a["pierre"], a["rubis"], a["duree"] = cat["batiments"][nom][a["niveau"] - 1]
            res.append(a)
    agrandir()
    if en_trop:
        bloque = bloque or ("%d batiment(s) de ton dessin attendent : des batiments en trop occupent leur place et il n'y a pas d'autre "
                            "place libre" % en_trop)
    elif mal_places:
        bloque = bloque or ("%d batiment(s) pas encore a leur place (deplacement refuse, ou pas assez de place libre pour les echanger)" % mal_places)
    return res, bloque


def engins_dispo(piles, reste, places, limites, manques=None):
    """Engins voulus sur un cote -> engins a poser, d'apres le stock : mantelets 15 % epuises, des 5 % a la place ; bonus de points +25 %, un seul
    par vague (limites : ce qui reste permis dans la vague, diminue), et l'attaque part sans quand il n'y en a plus."""
    res, manques = [], [] if manques is None else manques
    for w, q in piles:
        if w in limites:
            q = min(q or limites[w], limites[w], reste.get(w, 0))
            if q <= 0:
                if limites[w] > 0:
                    manques.append("plus de %s au camp, l'attaque part quand meme" % NOMS_ENGINS[w])
                continue
            limites[w] -= q
        autre = REMPLACANTS.get(w)
        if autre and reste.get(w, 0) < (q or places) and reste.get(autre, 0) > reste.get(w, 0):
            manques.append("%s : plus assez, %s a la place" % (NOMS_ENGINS[w], NOMS_ENGINS[autre]))
            w = autre
        pile = next((p for p in res if p[0] == w), None)
        if pile is None:
            res.append([w, q])
        else:
            pile[1] = pile[1] + q if pile[1] and q else 0
    return res


def modele_vagues(a, nb, presets=None, outil_ok=None):
    """Cotes attaques et engins de chaque vague, quel que soit le mode de l'armee : [{cote: [[engin, nombre (0 = au maximum)]...]}...]"""
    if en_vagues(a):
        return [{c: v[c]["T"] for c in "LMR" if v[c]["U"]} for v in cases.vagues_de(a["grille"], nb)]
    if en_presets(a):
        res = []
        for i in range(min(a["vagues_presets"] or VAGUES_MAX, nb)):
            num = tours.preselection_pour_vague(a, i)
            fiche = (presets or {}).get(num - 1)
            if fiche is None:
                raise ArretModule("Preselection numero %d introuvable (ou pas debloquee) : arret du module." % num)
            engins = {c: entrees for (c, genre), entrees in zip(combat.GROUPES_PRESELECTION, fiche["groupes"]) if genre == "T"}
            res.append({c: [[w, q] for w, q in engins[c] if outil_ok is None or outil_ok(w)] for c in combat.cotes_de_preselection(fiche["groupes"])})
        return res
    return [{c: a["engins"]["centre" if c == "M" else "flanc"] if i < a["vagues_engins"] else [] for c in cotes_attaque(a)}
            for i in range(min(a["vagues"], nb))]


def soldats_armee(a, presets=None):
    """Soldats dont cette armee se sert (choix du joueur, sans les niveaux), dans l'ordre."""
    if en_vagues(a):
        res = [w for v in a["grille"]["vagues"] for c in "MLR" for w, _ in v[c]["U"]] + [w for w, _ in a["grille"]["cour"]] + a["grille"].get("soutien", [])
    elif en_presets(a):
        fiches = [(presets or {}).get(n - 1) for n in a["presets"]]
        res = [w for f in fiches if f for (_, genre), entrees in zip(combat.GROUPES_PRESELECTION, f["groupes"]) if genre == "U" for w, _ in entrees]
        res += a["remplacement"]
    else:
        res = a["soldats"]
    return list(dict.fromkeys(res))


def besoin_engins(a, nb, presets=None):
    """Engins d'une attaque de cette armee : {engin: nombre} (au plus : tours de niveau 70 et plus)."""
    res = {}
    for v in modele_vagues(a, nb, presets):
        for c, piles in v.items():
            places = combat.outils_front(82) if c == "M" else combat.outils_flanc(82)
            for w, q in piles:
                res[w] = res.get(w, 0) + min(q or places, places, MAX_PAR_VAGUE.get(w, places))
    return res


def remplir_presets(a, presets, stock, nb, soldats_max, outils_max, niveau, unites=None, outil_ok=None):
    """Vagues remplies avec les preselections du jeu (vague 1, 2, 3, puis la 4e pour toutes les suivantes). Soldats manquants : unite de
    remplacement, puis les plus fortes a distance, puis au corps a corps (comme les autres modules). Une vague incomplete, ou une 1re vague
    sans tous ses engins, perd pour rien : PlusDeSoldats, le bot attend. -> (vagues, engins manquants aux vagues suivantes, remplacements)"""
    reste, vagues, manques, ajouts, permises = dict(stock), [], [], [], combat.cases_permises(niveau)
    for i in range(nb):
        num = tours.preselection_pour_vague(a, i)
        fiche = (presets or {}).get(num - 1)
        if fiche is None:
            raise ArretModule("Preselection numero %d introuvable (ou pas debloquee) : arret du module." % num)
        vague, cotes = {c: {"T": [], "U": []} for c in ("L", "R", "M")}, combat.cotes_de_preselection(fiche["groupes"])
        limites = dict(MAX_PAR_VAGUE)
        for (c, genre), entrees in zip(combat.GROUPES_PRESELECTION, fiche["groupes"]):
            if c not in cotes:                            # engins sans soldats sur ce cote : ils ne servent a rien
                continue
            libre, pose = (soldats_max if genre == "U" else outils_max)[c], vague[c][genre]
            if genre == "T":
                entrees = engins_dispo(entrees, reste, libre, limites, manques)
            voulus = min(libre, sum(q for _, q in entrees))
            for w, q in entrees:
                if len(pose) >= permises[(c, genre)] or libre <= 0:
                    break
                if genre == "T" and outil_ok is not None and not outil_ok(w):
                    manques.append("preselection %d : %s interdit contre les tours de Berimond, ignore" % (num, NOMS_ENGINS.get(w, "engin %d" % w)))
                    continue
                q = min(q, libre)
                a_nous = min(q, reste.get(w, 0))
                if genre == "T" and a_nous < q:
                    texte = "%s : %d voulus par la preselection %d (vague %d), %s au camp" % (NOMS_ENGINS.get(w, "engin %d" % w), q, num, i + 1, fmt(a_nous))
                    if i == 0:
                        raise PlusDeSoldats("plus assez d'engins (%s)" % texte)
                    manques.append(texte)
                if a_nous > 0:
                    reste[w] -= a_nous
                    libre -= a_nous
                    pose.append([w, a_nous])
            if genre != "U":
                continue
            manque, presents = voulus - sum(q for _, q in pose), [w for w, _ in pose]
            ordre = (list(combat.ordre_complement(reste, unites, None, tours.niveaux_unite(a["remplacement"][0]))) + tours.deplier(a.get("complement"))
                     if manque > 0 else ())
            for w, q in combat.repartir(reste, ordre, manque, permises[(c, "U")] - len(presents), deja=presents) if manque > 0 else ():
                pile = next((p for p in pose if p[0] == w), None)
                reste[w] -= q
                manque -= q
                if pile is None:
                    pose.append([w, q])
                else:
                    pile[1] += q
                ajouts.append((i + 1, w, q))
            if manque > 0:
                raise PlusDeSoldats("pas assez de soldats au camp pour la preselection %d (vague %d, %s : il en manque %s)"
                                    % (num, i + 1, combat.NOMS_COTES[c], fmt(manque)))
        vagues.append(vague)
    return vagues, manques, ajouts


def _remplir_engins(piles, reste, places, secours, ou, premiere, manques, limites=None, nb_cases=None):
    """Les engins d'un cote, comme _remplir_soldats. Bonus de points epuise : le plus fort des bonus de secours, et l'attaque part toujours.
    Autre engin : a la 1re vague l'attaque attend (PlusDeSoldats), ensuite elle part avec ce qu'il reste."""
    pose = []
    piles = engins_dispo(piles, reste, places, dict(MAX_PAR_VAGUE) if limites is None else limites, manques)
    piles = cases.fusionner(piles)[:nb_cases]             # cases ouvertes contre cette cible (31/12)
    fixe = sum(q for _, q in piles)
    maxi = [w for w, q in piles if not q]                 # « au maximum » : parts egales de la place qui reste
    libre = max(0, places - fixe)
    parts = cases.partager(libre, [max(reste.get(s, 0) for s in ([w] + list(secours) if w in ENGINS_POINTS else [w])) for w in maxi])
    if maxi:
        parts[0] += libre - sum(parts)                    # il en manque : dit (ou attendu) plus bas
        parts = dict(zip(maxi, parts))
    for w, q in sorted(piles, key=lambda p: p[1] == 0):
        voulu = min(q or parts[w], places - sum(n for _, n in pose))
        if voulu <= 0:
            continue
        choisi = w
        if w in ENGINS_POINTS and reste.get(w, 0) < voulu:
            choix = [w] + [s for s in ENGINS_POINTS if s in secours and s != w]
            choisi = next((s for s in choix if reste.get(s, 0) >= voulu), max(choix, key=lambda s: reste.get(s, 0)))
        n = min(voulu, reste.get(choisi, 0))
        if n < voulu:
            texte = "%s, %s : %d voulus, %s au camp" % (ou, NOMS_ENGINS.get(choisi, "engin %d" % choisi), voulu, fmt(n))
            if premiere and w not in ENGINS_POINTS:
                raise PlusDeSoldats("plus assez d'engins (%s)" % texte)
            manques.append("plus assez d'engins (%s), l'attaque part quand meme" % texte)
        elif choisi != w:
            manques.append("%s : plus assez, %s a la place" % (NOMS_ENGINS[w], NOMS_ENGINS[choisi]))
        if n > 0:
            reste[choisi] -= n
            pile = next((p for p in pose if p[0] == choisi), None)
            if pile is None:
                pose.append([choisi, n])
            else:
                pile[1] += n
    return pose


def remplir_grille(g, stock, nb, place, outils_max, places_cour, niveau, complement=()):
    """Attaque vague par vague. nb : vagues du commandant ; place : soldats permis par cote (jamais plus : 26/12, demande du joueur) ;
    places_cour None : inconnues ; complement : soldats pain du depart encore au camp, ils prennent la place de ceux qui manquent.
    -> (vagues, cour, manques)"""
    reste, vagues, manques, permises = dict(stock), [], [], combat.cases_permises(niveau)
    secours = list(g.get("soutien") or []) + list(complement)
    for i, v in enumerate(cases.vagues_de(g, nb)):
        vague, limites = {c: {"T": [], "U": []} for c in ("L", "R", "M")}, dict(MAX_PAR_VAGUE)
        for c in "LMR":
            if not v[c]["U"]:
                continue
            ou = "vague %d, %s" % (i + 1, combat.NOMS_COTES[c])
            vague[c]["U"], manque = cases.remplir_soldats(v[c]["U"], reste, permises[(c, "U")], place[c], tours.niveaux_unite, secours)
            if manque:
                raise PlusDeSoldats("pas assez de soldats au camp : %s, il en manque %s" % (ou, fmt(manque)))
            vague[c]["T"] = _remplir_engins(v[c]["T"], reste, outils_max[c], g["secours"], ou, i == 0, manques, limites, permises[(c, "T")])
        vagues.append(vague)
    if not g.get("suite") and any(v[c]["U"] for v in g["vagues"][nb:] for c in "LMR"):
        manques.append("ce commandant n'a que %d vague(s) : les suivantes ne partent pas" % nb)
    texte = cases.manque_minimum(vagues, niveau)
    if texte:
        raise PlusDeSoldats(texte)
    cour = []
    if g["cour"] and places_cour is None:
        manques.append("cour vide : le jeu n'a pas encore donne ton niveau")
    elif g["cour"] and places_cour > 0:
        cour, manque = cases.remplir_soldats(g["cour"], reste, combat.CASES_COUR, places_cour, tours.niveaux_unite)
        if manque:
            manques.append("cour pas pleine : plus assez de soldats une fois les vagues remplies")
    return vagues, cour, manques


def remplir_reduite(modele, stock, ordre, plafond, extra, sur, places, secours, mini, niveau):
    """Armee du debut : tous les soldats presents, en une seule armee, sans attendre des vagues completes (centre d'abord, puis les flancs, vague
    apres vague). modele : voir modele_vagues ; ordre : soldats a prendre, dans l'ordre ; mini : pas d'attaque avec moins.
    -> (vagues, manques, apprend : une place pas encore acceptee par le jeu est essayee, appris : elle l'est en entier)"""
    reste, vagues, manques, apprend, appris = dict(stock), [], [], False, False
    dispo, permises = sum(stock.get(w, 0) for w in ordre), combat.cases_permises(niveau)
    if dispo < mini:
        raise PlusDeSoldats("%s soldats au camp, le bot en attend au moins %s pour attaquer" % (fmt(dispo), fmt(mini)))
    for i, cotes in enumerate(modele):
        vague, limites = {c: {"T": [], "U": []} for c in ("L", "R", "M")}, dict(MAX_PAR_VAGUE)
        for c in ("M", "L", "R"):
            if c not in cotes:
                continue
            n = 0
            for w, q in combat.repartir(reste, ordre, plafond(c, extra), permises[(c, "U")]):
                reste[w] -= q
                n += q
                vague[c]["U"].append([w, q])
            if not n:
                continue
            apprend, appris = apprend or n > plafond(c, sur), appris or plafond(c, sur) < n == plafond(c, extra)
            vague[c]["T"] = _remplir_engins(cotes[c], reste, places[c], secours, "vague %d, %s" % (i + 1, combat.NOMS_COTES[c]), i == 0, manques, limites,
                                            permises[(c, "T")])
        vagues.append(vague)
    return vagues, manques, apprend, appris


def construire_attaque(a, aci, pos, tour, camp, effets, types_effets=None, extra=0, extra_sur=None, vagues_base=tours.NB_VAGUES_BASE,
                      ecurie=None, presets=None, unites=None, fiches_outils=None, avec_bonus=True, cour=True,
                      niveau_joueur=None, reduite=None):
    """Paquet cra du commandant numero `pos` sur une tour [17, x, y, faction, detruite, protecteurs, espion, niveau, ...].
    a : l'armee (reglages). Preselections : elles disent combien de soldats, au plus la place connue (avec_bonus False : place sans bonus).
    extra : % de soldats en plus essayes (appris du jeu, refus 313), extra_sur : % deja acceptes (vague pleine = ce plafond-la).
    reduite : (soldats a prendre, minimum) pour l'armee du debut (voir remplir_reduite), None : armee complete.
    -> (cra, infos). ValueError : commandant absent ; PlusDeSoldats : pas assez de soldats ou d'engins."""
    cmds = tours.positions_commandants(aci)
    if not 1 <= pos <= len(cmds):
        raise ValueError(tours.texte_verrouille(pos, len(cmds)))
    cmd, niv = cmds[pos - 1], max(1, entier(tour[7]) or 1)
    base = {e: (combat.bonus_commandant(cmd, effets, TYPE_TOUR, e) if effets else 0) + evenements.bonus_chateau(aci, types_effets, e, TYPE_TOUR)
            for e in (combat.EFFET_FLANC, combat.EFFET_FRONT)}
    if en_vagues(a):                                      # jamais plus que ce que le jeu a deja accepte ; refuse quand meme : sans bonus
        extra = min(extra, extra if extra_sur is None else extra_sur) if avec_bonus else 0
        base = base if avec_bonus else dict.fromkeys(base, 0)
    sur, cotes = extra if extra_sur is None else min(extra, extra_sur), cotes_attaque(a)
    plafond = lambda c, e: (combat.soldats_centre(niv, base[combat.EFFET_FRONT] + e) if c == "M"            # noqa: E731
                            else combat.soldats_flanc(niv, base[combat.EFFET_FLANC] + e))
    nb = combat.vagues_de_base(vagues_base, niveau_joueur) + (combat.vagues_supplementaires(cmd, effets, TYPE_TOUR) if effets else 0)
    stock = combat.inventaire_depuis_adi((aci.get("gui") or {}).get("I", []))
    pain = tours.deplier(a.get("complement"))             # soldats pain du depart encore au camp : apres les soldats choisis
    places = {"L": combat.outils_flanc(niv), "R": combat.outils_flanc(niv), "M": combat.outils_front(niv)}
    permis = {c: plafond(c, extra) for c in "LMR"}, places
    if reduite is not None:
        modele = modele_vagues(a, nb, presets, lambda w: combat.outil_utilisable(fiches_outils, w, KID, TYPE_TOUR))
        vagues, manques, apprend, appris = remplir_reduite(modele, stock, reduite[0], plafond, extra, sur, places,
                                                           a["grille"]["secours"] if en_vagues(a) else (), reduite[1], niv)
        cra, info = _paquet(a, cmd, niv, tour, camp, ecurie, vagues, len(vagues), manques, [], " ; ".join(
            "%s %s" % (combat.NOMS_COTES[c], "/".join(str(sum(q for _, q in v[c]["U"])) for v in vagues if v[c]["U"])) for c in "LMR" if any(v[c]["U"] for v in vagues)), permis)
        return cra, dict(info, apprend=apprend, appris=appris, reduite=True)
    if en_vagues(a):
        places_cour = combat.places_cour_commandant(cmd, effets, TYPE_TOUR, niveau_joueur, niv) if niveau_joueur else None
        g = a["grille"] if cour else dict(a["grille"], cour=[])
        vagues, dans_cour, manques = remplir_grille(g, stock, nb, permis[0], places, places_cour, niv, pain)
        cra, info = _paquet(a, cmd, niv, tour, camp, ecurie, vagues, len(vagues), manques, [], " ; ".join(
            "%s %s" % (combat.NOMS_COTES[c], "/".join(str(sum(q for _, q in v[c]["U"])) for v in vagues)) for c in "LMR" if any(v[c]["U"] for v in vagues)), permis)
        cra["RW"] = dans_cour + [[-1, 0]] * (combat.CASES_COUR - len(dans_cour))
        for w, q in dans_cour:
            info["soldats"][w] = info["soldats"].get(w, 0) + q
        return cra, dict(info, cour=sum(q for _, q in dans_cour), apprend=False)
    nb = min((a["vagues_presets"] or VAGUES_MAX) if en_presets(a) else a["vagues"], nb)
    if en_presets(a):
        extra = sur = 0
        base = base if avec_bonus else dict.fromkeys(base, 0)
        permis = {c: plafond(c, 0) for c in "LMR"}, places
        vagues, manques, utilisees = remplir_presets(a, presets, stock, nb, {c: plafond(c, 0) for c in "LRM"}, places, niv, unites,
                                                     lambda w: combat.outil_utilisable(fiches_outils, w, KID, TYPE_TOUR))
        return _paquet(a, cmd, niv, tour, camp, ecurie, vagues, nb, manques, utilisees,
                       ", ".join("%s %d" % (combat.NOMS_COTES[c], sum(q for _, q in vagues[0][c]["U"])) for c in ("L", "M", "R") if vagues[0][c]["U"]), permis)
    ordre = tours.deplier(list(a["soldats"]) + pain)
    vagues, reste, _, utilisees = combat.remplir_cotes_complets(
        stock, ordre, cotes, niv, nb, base[combat.EFFET_FLANC] + extra, base[combat.EFFET_FRONT] + extra, 0)
    pleines = 0
    for v in vagues:
        if any(sum(q for _, q in v[c]["U"]) < plafond(c, sur) for c in cotes):
            break
        pleines += 1
    if pleines < nb:                                      # toutes les vagues demandees completes : sinon l'armee perd pour rien
        raise PlusDeSoldats("pas assez de soldats choisis au camp : %s, il en faut %s pour %d vague(s) complete(s)"
                            % (fmt(sum(stock.get(w, 0) for w in ordre)), fmt(nb * sum(plafond(c, sur) for c in cotes)), nb))
    manques = []
    for i, v in enumerate(vagues[:a["vagues_engins"]]):
        limites = dict(MAX_PAR_VAGUE)
        for c in cotes:
            genre = "centre" if c == "M" else "flanc"
            if not v[c]["U"]:
                continue
            choisis = engins_dispo(a["engins"][genre], reste, places[c], limites, manques)
            for wid, voulu, reste_engins in evenements._poser_outils(v, c, choisis, combat.cases_permises(niv)[(c, "T")], places[c], reste):
                texte = "%s : %d %s voulus, %s au camp" % (NOMS_ENGINS[wid], voulu, "au centre" if c == "M" else "par flanc", fmt(reste_engins))
                if i == 0:
                    raise PlusDeSoldats("plus assez d'engins (%s)" % texte)
                manques.append(texte)
    return _paquet(a, cmd, niv, tour, camp, ecurie, vagues, pleines, manques, utilisees,
                   ", ".join("%s %d" % (combat.NOMS_COTES[c], plafond(c, extra)) for c in cotes), permis)


def _paquet(a, cmd, niv, tour, camp, ecurie, vagues, pleines, manques, utilisees, texte_cotes, permis):
    """permis : (soldats, engins) au plus par cote ; recompte juste avant l'envoi."""
    while len(vagues) > 1 and not any(vagues[-1][c]["U"] for c in "LRM"):
        vagues.pop()
    manques = cases.controler(vagues, *permis, niv) + list(manques)
    cra = T.construire_cra(camp[0], camp[1], tour[1], tour[2], KID, cmd["ID"], 0, 0, 0)
    cra["A"] = [combat.vers_paquet(v) for v in vagues]
    cra.update(champs_cheval(a["cheval"], ecurie))
    soldats = {}
    for v in vagues:
        for c in "LRM":
            for w, q in v[c]["U"]:
                soldats[w] = soldats.get(w, 0) + q
    return cra, {"lid": cmd["ID"], "nom": cmd.get("N", ""), "niveau": niv, "vagues": len(vagues), "pleines": pleines, "soldats": soldats,
                 "cotes": texte_cotes, "manques": manques, "utilisees": utilisees, "cour": 0, "au_dessus": cases.au_dessus(vagues, niv), "apprend": not en_presets(a),
                 "bilan": tours.bilan_commandant(cmd)}


# ============================================================================== le module
class ModuleBerimond:
    DUREE_ETAPE = 4              # 27/12 : s (une demande) ; pas commence si une forteresse s'ouvre avant (Partage.depart_bientot)
    NOM_MODULE = "BERIMOND"

    def __init__(self, jeu, cfg, source=None, camp=None, partage=None, sortie=print, horloge=time.time, dormir=None, simulation=False,
                 effets=None, types_effets=None, cat=None, fichier_etat=FICHIER_ETAT, vagues_base=tours.NB_VAGUES_BASE, presets=None,
                 unites=None, fiches_outils=None):
        self.jeu, self.cfg, self.sortie, self.horloge, self.simulation = jeu, cfg, sortie, horloge, simulation
        self.dormir = dormir or asyncio.sleep
        self.partage = partage or tours.Partage()
        self.source, self.camp = source, camp                    # chateau des soldats {"id","x","y"} ; notre camp {"id","x","y"} ou None
        self.effets, self.types_effets, self.cat = effets, types_effets, cat or catalogue()
        self.vagues_base = vagues_base
        self.presets, self.unites, self.fiches_outils = presets, unites, fiches_outils      # armees en preselections
        self.fichier_etat = fichier_etat
        self.nb_attaques, self.max_attaques, self.fini = 0, None, False
        self.dits = {}                       # messages deja affiches (cle -> texte) : pas de repetition
        # evenement
        self.faction, self.id_camp, self.fin, self.points, self.attaquables = None, None, None, None, []
        self.lu_evenement = float("-inf")
        self.vu, self.attend = False, False  # evenement vu depuis le lancement ; pas encore commence : le module attend
        self.entre, self.essais_entree = False, 0            # le jeu a accepte notre entree ; essais rates
        # debut de l'evenement : assez de soldats pour le milieu ; une armee complete y est deja partie ; soldats au moins pour attaquer
        self.lance, self.complet, self.mini = False, False, DEBUT_MINI
        # camp
        self.prochain_camp, self.gratuit, self.refus_camp, self.refus_places = 0, GRATUITS[0], {}, set()
        self.nb_refus_camp = {}
        self.paires, self.figes = {}, {}     # dessin : batiment du camp -> rang dans le dessin ; oid -> pas deplacable avant cette heure
        self.suite, self.suite_vue = [], None      # deplacements deja prevus ; camp pour lequel ils ont ete calcules
        self.etape_camp, self._camp_vu = None, None        # dessin : etape annoncee (monter, agrandir, finir) ; dernier camp lu
        self.travaux, self.besoin, self.camp_lu, self.camp_pret = None, None, None, False
        self.deco_dit = False                             # decorations dans la place libre : deja annonce
        self.ecurie = None                                # (niveau de l'ecurie du camp, heure de lecture) : cheval en pieces
        self.depense, self.rubis_bloques = 0, False
        self.stock_passes, self.passes_refuses = {}, set()
        # soldats et ressources
        self.lu_etat, self.stocks, self.fin_envoi, self.pause_recharge = float("-inf"), {}, 0, 0
        self.arrivee, self.pause_engins, self.achat_pause, self._prix = float("-inf"), 0, {}, None      # dernier envoi : arrive a cette heure
        self.faim = None                     # reserve du camp trop petite (MEAD, BEEF) : des soldats pain partent
        self.attendus = None                 # soldats que le camp doit avoir une fois l'envoi arrive (verifie), ou None
        self.file_aux, self.places_aux, self.prochain_recrutement, self.refus_aux = None, None, 0, 0    # auxiliaires de la caserne du camp
        # attaques
        self.tours_vues, self.a_lire, self.cible = {}, None, None
        self.carte_ratee = 0         # 26/12 : lectures de la carte sans reponse, de suite
        self.armee, self.voie, self.temps = cfg["attaque"], cfg["attaque"].get("voie"), None       # ce qui sert maintenant (voir _plan)
        self.sans_tour, self.lu_attaquables = {}, float("-inf")     # voie -> depuis quand elle n'a plus de tour ; heure de la derniere liste
        self.niveau_joueur = None            # niveau + niveau legendaire (liste des chateaux, puis gxp) : places de la cour
        self.cours_ok, self.sans_cour = set(), set()       # vague par vague : ce que le jeu a refuse ou accepte
        self.sans_bonus = set()              # preselections : commandants dont le jeu refuse les soldats en plus du bonus
        self.en_route, self.rentrent, self.extras = {}, {}, {}   # lid -> armee ; lid -> (heure du retour, soldats)
        self.pause_attaques, self.refus_suite, self.defaites, self.attaques_arretees = 0, 0, 0, None
        self.manque = None                   # soldats ou engins qui manquent au camp pour attaquer
        self.rubis_gagnes, self.pertes, self.absents = 0, 0, set()
        self._charger()
        if isinstance(getattr(jeu, "ecouteurs", None), list):
            jeu.ecouteurs.append(self._ecouter)

    # ---------------------------------------------------------------- petites choses
    def _noter(self, texte):
        self.sortie(texte)

    def _dire(self, cle, texte):
        """Message affiche une seule fois tant qu'il ne change pas ; texte None : la situation est finie."""
        if texte is None:
            self.dits.pop(cle, None)
        elif self.dits.get(cle) != texte:
            self.dits[cle] = texte
            self.sortie(texte)

    def _charger(self):
        """Etat du lancement precedent : tours reperees, rubis depenses, bonus appris, armees en route."""
        try:
            with open(self.fichier_etat, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(d, dict):
            return
        t = self.horloge()
        try:
            self.extras = {str(k): [float(v[0]), None if v[1] is None else float(v[1])] for k, v in (d.get("extras") or {}).items()}
            if d.get("id") == self.cfg["camp"].get("id"):        # meme a l'evenement suivant : jamais plus que le total accepte dans la page
                self.depense = int(d.get("depense") or 0)
            if float(d.get("fin") or 0) > t:                     # meme evenement
                self.fin = float(d["fin"])
                self.lance, self.complet = bool(d.get("lance")), bool(d.get("complet"))
                self.tours_vues = {int(k): [int(v[0]), int(v[1])] for k, v in (d.get("tours") or {}).items()}
                for p, v in (d.get("libre_a") or {}).items():
                    self.partage.libre_a[int(p)] = max(float(v), self.partage.libre_a.get(int(p), 0))
                self._reprendre_armees(d, t)
                self.camp_lu = d.get("camp")
                p = d.get("paires") or {}
                if p.get("dessin") == self._signature():         # chaque tente garde sa place et son niveau du dessin, meme apres une relance
                    self.paires = {int(o): int(i) for o, i in p["oids"].items()}
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            pass

    def _reprendre_armees(self, d, t):
        """29/12 : armees parties avant la relance (avant : oubliees, la recharge envoyait trop de soldats). Deja arrivees : elles rentrent."""
        noms = dict(armees(self.cfg["attaque"]))
        for lid, e in (d.get("en_route") or {}).items():
            e = dict(e, soldats={int(w): int(q) for w, q in e["soldats"].items()}, armee=noms.get(e.get("armee")), reprise=True)
            if float(e["arrivee"]) > t:
                self.en_route[int(lid)] = e
            elif float(e["arrivee"]) + float(e["tt"]) > t:
                self.rentrent[int(lid)] = (float(e["arrivee"]) + float(e["tt"]), e["soldats"])
        for lid, (fin, soldats) in (d.get("rentrent") or {}).items():
            if float(fin) > t:
                self.rentrent[int(lid)] = (float(fin), {int(w): int(q) for w, q in soldats.items()})

    def reprendre(self, avant):
        """29/12, relance apres une coupure : attaques arretees apres trop de defaites : toujours arretees (un lancement a la main, lui, repart
        de zero : le joueur a change ses reglages)."""
        for nom in ("defaites", "attaques_arretees", "mini", "voie", "armee", "temps"):
            setattr(self, nom, getattr(avant, nom))
        if self.attaques_arretees:
            self._noter("attaques toujours arretees : %s (avant la coupure)." % self.attaques_arretees)

    def _signature(self):
        """Empreinte du dessin : les associations gardees ne valent que pour lui."""
        d = self.cfg["camp"].get("dessin")
        return zlib.crc32(json.dumps(d["batiments"]).encode()) if self.cfg["camp"].get("mode") == "dessin" and isinstance(d, dict) else None

    def _sauver(self):
        if not self.fichier_etat:
            return
        t = self.horloge()
        noms = {id(a): nom for nom, a in armees(self.cfg["attaque"])}
        d = {"en_route": {str(k): dict(e, armee=noms.get(id(e["armee"]))) for k, e in self.en_route.items()},
             "rentrent": {str(k): v for k, v in self.rentrent.items() if v[0] > t},
             "fin": self.fin, "id": self.cfg["camp"].get("id"), "depense": self.depense, "extras": self.extras,
             "lance": self.lance, "complet": self.complet,
             "tours": {str(k): v for k, v in self.tours_vues.items()}, "camp": self.camp_lu,
             "paires": {"dessin": self._signature(), "oids": {str(o): i for o, i in self.paires.items()}},
             "libre_a": {str(p): v for p, v in self.partage.libre_a.items() if v > t and p in self.cfg["commandants"]}}
        try:
            os.makedirs(os.path.dirname(self.fichier_etat), exist_ok=True)
            tmp = self.fichier_etat + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, self.fichier_etat)
        except OSError:
            pass

    def _arret_demande(self):
        return self.partage.en_pause(self.NOM_MODULE) or self.partage.urgence_prioritaire(self.NOM_MODULE)

    def _ecouter(self, msg):
        """Chaque message du jeu, meme vide par un autre module."""
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
        except (TypeError, IndexError):
            return
        if code != 0 or cmd not in ("cat", "sce", "sei", "afd", "gcu", "pep", "gxp"):
            return
        if cmd == "cat":
            return self._retour(payload)
        d = T.json_ou_none(payload)
        if cmd == "sce":
            for e in d if isinstance(d, list) else []:
                if isinstance(e, list) and len(e) == 2 and e[0] in PASSES and entier(e[1]) is not None:
                    self.stock_passes[e[0]] = e[1]
        elif cmd == "sei":
            self._lire_sei(d)
        elif cmd == "afd" and isinstance(d, dict) and isinstance(d.get("AC"), list):
            self._noter_attaquables(d["AC"])
        elif cmd == "pep" and isinstance(d, dict) and d.get("EID") == EVENEMENT:
            self._noter_points(d.get("OP"))
        elif cmd == "gxp" and isinstance(d, dict) and entier(d.get("LVL")) is not None:
            self.niveau_joueur = d["LVL"] + (entier(d.get("LL")) or 0)
        elif cmd == "gcu" and isinstance(d, dict):
            if isinstance(d.get("C1"), (int, float)):
                self.partage.pieces = int(d["C1"])
            if isinstance(d.get("C2"), (int, float)):
                self.partage.rubis = int(d["C2"])

    async def _demander(self, cmd, donnees, attendu=None, delai=10):
        """Demande au jeu et attend la reponse ; les messages deja recus sont lus avant (retours d'armees : a tous les modules)."""
        self.partage.signe_de_vie()
        rel = getattr(self.jeu, "relever", None)
        if rel is not None:
            await rel()
        ecoute = isinstance(getattr(self.jeu, "ecouteurs", None), list)
        for m in list(self.jeu.recus):
            if m[0] == "cat" and self.partage.routeur is not None:
                self.partage.routeur(m[2])
            elif not ecoute:
                self._ecouter(m)
        self.jeu.recus.clear()
        await self.jeu.envoyer(cmd, donnees)
        rep = await self.jeu.attendre(attendu or cmd, delai)
        if not ecoute:
            for m in list(self.jeu.recus) + ([rep] if rep else []):
                self._ecouter(m)
        return rep

    @staticmethod
    def _json(rep):
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        return d if isinstance(d, dict) else None

    @staticmethod
    def _code(rep):
        return "code %s" % rep[1] if rep else "pas de reponse"

    # ---------------------------------------------------------------- l'evenement
    def _lire_sei(self, d):
        """Message sei -> True (la Bataille est en cours), False (pas dans la liste), None (illisible)."""
        if not isinstance(d, dict) or not isinstance(d.get("E"), list):
            return None
        e = next((x for x in d["E"] if isinstance(x, dict) and x.get("EID") == EVENEMENT), None)
        if e is None:
            return False
        fn = e.get("FN") if isinstance(e.get("FN"), dict) else {}
        self.faction = fn.get("FID") if fn.get("FID") in (0, 1) else None
        self.id_camp = entier(fn.get("MC"))
        if isinstance(e.get("RS"), (int, float)):
            fin = self.horloge() + e["RS"]
            if self.fin is None or abs(fin - self.fin) > 7200:   # autre evenement : les tours ont change de place
                self.tours_vues, self.camp_lu, self.ecurie, self.points, self.sans_tour = {}, None, None, None, {}
                self.lance, self.complet = False, False
            self.fin = fin
        if isinstance(e.get("AC"), list):
            self._noter_attaquables(e["AC"])
        self._noter_points(e.get("OP"))
        return True

    def _noter_points(self, op):
        p = op[0] if isinstance(op, list) and op else op
        if entier(p) is not None:
            self.points = p

    def _noter_attaquables(self, liste):
        """Tours attaquables annoncees par le jeu ; une voie sans aucune tour est notee avec l'heure (voir _voie_finie)."""
        t = self.lu_attaquables = self.horloge()
        self.attaquables = [i for i in liste if entier(i) is not None]
        for voie, ids in TOURS_VOIE.get(self.faction, {}).items():
            if any(i in ids for i in self.attaquables):
                self.sans_tour.pop(voie, None)
            else:
                self.sans_tour.setdefault(voie, t)

    async def _evenement(self, force=False):
        """L'evenement est-il en cours ? Pas encore commence depuis le lancement : le module attend (self.attend). Fini : ArretModule."""
        if not force and self.horloge() - self.lu_evenement < LIRE_EVENEMENT:
            return not self.attend
        rep = await self._demander("sei", {}, delai=15)
        en_cours = self._lire_sei(self._json(rep))
        if en_cours is None:
            self._dire("sei", "le jeu n'a pas donne la liste des evenements (%s) ; nouvel essai dans 30 s." % self._code(rep))
            return False
        self._dire("sei", None)
        self.lu_evenement = self.horloge()
        if not en_cours:
            if self.vu:
                self.fini = True
                raise ArretModule("La Bataille de Berimond est finie : le module Berimond s'arrete (les autres modules continuent).")
            self.attend = True
            self._dire("attend", "BERIMOND : l'evenement n'a pas encore commence ; le bot regarde toutes les 2 min et entrera des qu'il commence.")
            return False
        if self.attend:
            self._noter("BERIMOND : l'evenement commence !")
        self.vu, self.attend = True, False
        return True

    async def _rejoindre(self):
        """Pas encore de camp : le bot entre dans l'evenement avec le camp de depart choisi (bois et pierre du chateau principal). Jamais vu
        en vrai (code du jeu seulement). -> secondes a attendre (0 : le camp est la)."""
        choix, a_nous = camp_depart(self.cfg), bool(self.id_camp and self.id_camp > 0)
        if choix or a_nous or not self.dits.get("entrer"):   # la liste lue au demarrage etait peut-etre incomplete
            self.camp = await lire_notre_camp(self.jeu)
        if self.camp:
            return await self._entre()
        if a_nous or self.entre:
            self.essais_entree += 1
            if self.essais_entree > 5:
                raise ArretModule("Tu as un camp a Berimond mais le bot n'arrive pas a lire sa position : relance le module.")
            return 30
        if not choix:
            self._dire("entrer", "pas encore de camp a Berimond : rejoins l'evenement dans le jeu, le bot continue des que ton camp est la.")
            return LIRE_EVENEMENT
        if self.simulation:
            raise ArretModule("[SIMULATION] le bot entrerait a Berimond avec le camp a %s." % CAMPS_DEPART[choix])
        payables = await self._camps_payables(choix)
        if not payables:
            self._dire("entrer", "BERIMOND : pas assez de bois et de pierre au chateau principal pour entrer (camp a %s) ; le bot regarde toutes les 10 min."
                       % CAMPS_DEPART[1])
            return 600
        for n in payables:                                   # refuse (pas assez de bois ou de pierre ?) : le camp moins cher
            self._noter("Pas encore de camp a Berimond : j'entre avec le camp a %s." % CAMPS_DEPART[n])
            rep = await self._demander("fsc", {"ID": n, "PWR": 0, "OC2": 0, "SID": KID}, delai=15)
            self.entre = bool(rep and rep[1] == 0)
            for _ in range(3 if self.entre else 0 if rep else 1):      # pas de reponse : la demande est peut-etre passee quand meme
                self.camp = await lire_notre_camp(self.jeu)
                if self.camp:
                    return await self._entre()
                await self.dormir(2)
            if self.entre or not rep:
                break
            self._noter("   le jeu refuse ce camp de depart (%s)." % self._code(rep))
        if self.entre:
            return 30
        self.essais_entree += 1
        if self.essais_entree >= ESSAIS_ENTREE:
            raise ArretModule("Le jeu refuse l'entree a Berimond (%s) : assez de bois et de pierre dans ton chateau principal ? Rejoins "
                              "l'evenement dans le jeu, puis relance." % self._code(rep))
        return 60 if not rep else 600

    async def _camps_payables(self, choix):
        """Camps de depart a demander, du plus cher au moins cher : pas ceux qu'aucun chateau du vert ne peut payer. Stocks pas lus : tous."""
        tous = list(range(choix, 0, -1))
        d = self._json(await self._demander("dcl", {"CD": 1}, delai=15))
        a = [min(float(x.get("W") or 0), float(x.get("S") or 0)) for k in (d or {}).get("C") or [] if isinstance(k, dict) and k.get("KID") == 0
             for x in k.get("AI") or [] if isinstance(x, dict)]
        return [n for n in tous if PRIX_CAMP[n] <= max(a)] if a else tous

    async def _entre(self):
        """Le camp est la : faction, tours et soldats sont relus tout de suite."""
        await self._evenement(force=True)
        self.lu_etat = float("-inf")
        self._dire("entrer", None)
        self._noter("Camp de Berimond en (%d,%d)." % (self.camp["x"], self.camp["y"]))
        c = self.cfg["camp"]
        if c["actif"] and c.get("rubis_max") and self.depense >= c["rubis_max"]:
            self._noter("   les rubis acceptes dans la page (%s) sont deja depenses : pour en permettre d'autres, enregistre de nouveau la page Berimond."
                        % fmt(c["rubis_max"]))
        return 0

    # ---------------------------------------------------------------- soldats et ressources
    async def _lire_etat(self, force=False):
        """Soldats, ressources et nourriture du camp et du chateau qui envoie les soldats (dcl), envoi en route (kpi)."""
        t = self.horloge()
        if not force and t < self.lu_etat + (RELIRE_ARRIVEE if self.attendus and self.fin_envoi <= t else LIRE_ETAT) and not self.lu_etat < self.arrivee <= t:        # un envoi vient d'arriver : relu tout de suite
            return True
        rep = await self._demander("dcl", {"CD": 1}, delai=15)
        stocks = {}
        for k in (self._json(rep) or {}).get("C") or []:
            for x in (k.get("AI") or []) if isinstance(k, dict) else []:
                if isinstance(x, dict) and entier(x.get("AID")) is not None:
                    x["soldats"] = combat.inventaire_depuis_adi([p for p in x.get("AC") or [] if isinstance(p, list) and len(p) == 2])
                    x["royaume"] = k.get("KID")
                    stocks[x["AID"]] = x
        if self.camp["id"] not in stocks:
            self._dire("dcl", "le jeu n'a pas donne l'etat du camp (%s) ; nouvel essai bientot." % self._code(rep))
            return False
        self._dire("dcl", None)
        self.stocks, self.lu_etat = stocks, self.horloge()
        self.rentrent = {k: v for k, v in self.rentrent.items() if v[0] > self.lu_etat}    # les autres sont dans les stocks lus
        self._surveiller_nourriture(stocks[self.camp["id"]])
        if self.cfg["recharge"]["actif"]:
            rep = await self._demander("kpi", {})
            if self._json(rep) is not None:
                self._noter_envoi(self._json(rep))
        self._verifier_arrivee()
        return True

    def _verifier_arrivee(self):
        """Envoi arrive : les soldats sont-ils bien comptes au camp ? (22/12 : 0 soldat lu 8 s apres une arrivee) Relu toutes les 10 s pendant 1 min."""
        t = self.horloge()
        if not self.attendus or self.fin_envoi > t or self.lu_etat < self.arrivee:
            return
        la = sum(self._soldats_camp())
        if la < self.attendus / 2 and t < self.arrivee + LIRE_ETAT:
            return
        if la < self.attendus / 2:
            self._noter("ATTENTION : %s soldats attendus au camp apres l'envoi, le jeu n'en compte que %s. Regarde ton camp dans le jeu (nourriture, "
                        "hydromel) : sans eux, des soldats desertent." % (fmt(self.attendus), fmt(la)))
        self.attendus = None

    def _noter_envoi(self, d):
        """Reponse kpi / kut / msk : secondes restantes de l'envoi de soldats vers Berimond (0 : aucun)."""
        d = d.get("kpi") if isinstance(d.get("kpi"), dict) else d
        rs, t = next((e.get("RS") or 0 for e in d.get("UT") or [] if isinstance(e, dict) and e.get("KID") == KID), 0), self.horloge()
        self.fin_envoi = t + rs if rs > 0 else 0
        self.arrivee = t + rs if rs > 0 else min(self.arrivee, t + 2)
        return rs

    def _surveiller_nourriture(self, x):
        """Previent quand le camp n'a bientot plus de quoi nourrir les soldats (ils desertent)."""
        g = x.get("gpa") if isinstance(x.get("gpa"), dict) else {}
        n = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0       # noqa: E731
        for nom, stock, prod, conso, taux in (("de nourriture", "F", "DF", "DFC", "FCR"), ("d'hydromel", "MEAD", "DMEAD", "DMEADC", "MEADCR"),
                                              ("de boeuf", "BEEF", "DBEEF", "DBEEFC", "BEEFCR")):
            net = n(g.get(prod)) / 10 - n(g.get(conso)) / 10 * n(g.get(taux, 100)) / 100
            heures = n(x.get(stock)) / -net if net < 0 else None
            if heures is not None and heures < 2:
                self._dire("faim-" + nom, "ATTENTION : le camp n'a plus assez %s pour 2 h ; sans ca, les soldats desertent. Envoies-en "
                                          "au camp." % nom)
            elif heures is None or heures > 3:
                self._dire("faim-" + nom, None)

    def _choisis(self):
        """Soldats choisis pour les attaques (toutes les armees) et la recharge, dans l'ordre, niveaux compris."""
        a, r = self.cfg["attaque"], self.cfg["recharge"]
        l = [w for _, x in (armees(a) if a["actif"] else []) for w in soldats_armee(x, self.presets)]
        return tours.deplier(l + list((r.get("soldats") if r["actif"] else None) or []) + self._pain())

    def _pain(self):
        """Soldats pain choisis pour le depart (aucun si les soldats de la recharge mangent tous du pain)."""
        r = self.cfg["recharge"]
        return list(r.get("pain") or []) if r["actif"] and any(w in REGIMES for w in r["soldats"]) else []

    def _nourris(self, reserve, ration):
        """Combien de soldats DE PLUS la reserve du camp (MEAD, BEEF) peut nourrir pendant HEURES_RESERVE heures. Compte tous ceux qui en mangent deja,
        au camp et dehors."""
        x = self.stocks.get(self.camp["id"]) or {}
        g = x.get("gpa") if isinstance(x.get("gpa"), dict) else {}
        n = lambda v: float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0       # noqa: E731
        taux = n(g.get(reserve + "CR", 100)) / 100
        if taux <= 0:                                     # bonus du joueur : ils ne mangent rien
            return SEUIL_MAX
        la = [x.get("soldats") or {}] + [e["soldats"] for e in self.en_route.values()] + [v[1] for v in self.rentrent.values()]
        mangent = sum(q * REGIMES_NIVEAUX[w][1] for s in la for w, q in s.items() if w in REGIMES_NIVEAUX and REGIMES_NIVEAUX[w][0] == reserve)
        libre = n(x.get(reserve)) / HEURES_RESERVE + n(g.get("D" + reserve)) / 10 - mangent * taux
        return min(SEUIL_MAX, max(0, int(libre / (ration * taux))))

    def _soldats_a_envoyer(self, place):
        """-> (soldats du prochain envoi [[numero, nombre]], unites choisies pour lui, reserve qui manque ou None). Les soldats a l'hydromel partent
        seulement si la reserve du camp les nourrit ; sinon, et toujours au depart (reserve vide), ce sont les soldats pain."""
        r, chez = self.cfg["recharge"], (self.stocks.get(self.source["id"]) or {}).get("soldats", {})
        limites, manque = {}, None
        for reserve, ration in dict.fromkeys(REGIMES[w] for w in r["soldats"] if w in REGIMES):
            limites[reserve] = n = self._nourris(reserve, ration)
            dispo = sum(chez.get(w, 0) for b in r["soldats"] if REGIMES.get(b, ("",))[0] == reserve for w in tours.niveaux_unite(b) if w not in PAS_AU_CAMP)
            if n < MIN_RECHARGE:
                limites[reserve] = 0
            if n < min(place, max(dispo, MIN_RECHARGE)):
                manque = reserve
        ordre = list(r["soldats"])
        if manque:                                        # ceux que la reserve nourrit, puis les soldats pain choisis
            ordre = list(dict.fromkeys([w for w in ordre if w in REGIMES] + self._pain() + ordre))
        envoi, reste = [], place
        for w in tours.deplier(ordre):
            if w in PAS_AU_CAMP:
                continue
            reserve = REGIMES_NIVEAUX.get(w, (None,))[0]
            q = min(reste, chez.get(w, 0), limites.get(reserve, reste))
            if q > 0:
                envoi.append([w, q])
                reste -= q
                if reserve:
                    limites[reserve] -= q
        return envoi, [w for w in ordre if not manque or limites.get(REGIMES.get(w, (None,))[0], 1) > 0], manque

    def _compter(self, choisis, surs=False):
        """(au camp, partis attaquer et qui vont revenir) pour ces soldats. surs : sans les armees sur le retour (leur heure exacte n'est pas
        connue : elles sont parfois deja dans le compte du camp)."""
        choisis = set(choisis)
        compte = lambda s: sum(q for w, q in s.items() if w in choisis)            # noqa: E731
        return (compte((self.stocks.get(self.camp["id"]) or {}).get("soldats", {})),
                sum(compte(e["soldats"]) for e in self.en_route.values()) + (0 if surs else sum(compte(v[1]) for v in self.rentrent.values())))

    def _soldats_camp(self):
        return self._compter(self._choisis())

    def _tous(self):
        """Tous les soldats qui peuvent servir au debut : ceux choisis, puis les auxiliaires du camp."""
        return list(dict.fromkeys(self._choisis() + list(SOLDATS_CAMP)))

    # ---------------------------------------------------------------- engins
    def _besoin_engins(self):
        """Engins d'une attaque, l'armee la plus gourmande : {engin: nombre}. Mantelets 15 % en trop petit nombre : comptes aussi en 5 %."""
        a, res = self.cfg["attaque"], {}
        for _, x in armees(a) if a["actif"] and not self.attaques_arretees else []:
            for w, q in besoin_engins(x, self.vagues_base + 4, self.presets).items():
                res[w] = max(res.get(w, 0), q)
        for w, autre in REMPLACANTS.items():
            if w in res and sum((self.stocks.get(c["id"]) or {}).get("soldats", {}).get(w, 0) for c in (self.camp, self.source)) < res[w] * 2:
                res[autre] = res.get(autre, 0) + res[w]
        return res

    def _engins_a_envoyer(self):
        """-> (engins a mettre dans le prochain envoi {engin: nombre}, engins a racheter avant {engin: nombre}, urgent : le camp va en manquer).
        Engins de Berimond : tous ceux du chateau, ils reviennent au vert a la fin. Engins de base : de quoi tenir plusieurs attaques."""
        if self.horloge() < self.pause_engins or self.source["id"] not in self.stocks:
            return {}, {}, False
        chez, ici = ((self.stocks.get(c["id"]) or {}).get("soldats", {}) for c in (self.source, self.camp))
        besoin, fois = self._besoin_engins(), max(2, len(self.cfg["commandants"]))
        envoi, achat, urgent = {}, {}, False
        for w in ENGINS:
            if w not in ENGINS_BASE and chez.get(w, 0) > 0:
                envoi[w] = chez[w]
                urgent = urgent or ici.get(w, 0) < besoin.get(w, 0) * fois
        for w in ENGINS_BASE:
            vise = min(MAX_ENGINS, max(LOT_ENGINS, 2 * besoin.get(w, 0) * fois)) if w in besoin else 0
            manque = vise - ici.get(w, 0)
            if manque <= 0:
                continue
            pris, rachat = min(manque, chez.get(w, 0)), w in achats.ENGINS and self.cfg["recharge"].get("rachat", True)
            if pris:
                envoi[w] = pris
            if pris < manque and rachat and self.achat_pause.get(w, 0) <= self.horloge():
                achat[w] = manque - pris
            urgent = urgent or (w in envoi or w in achat) and ici.get(w, 0) < min(besoin[w] * fois, vise // 2)
        return envoi, achat, urgent

    async def _racheter(self, achat, envoi):
        """Engins de base epuises au chateau qui envoie : rachetes en PIECES chez l'armurier, par 1000, en gardant la reserve de 5 millions
        (jamais en rubis). Complete `envoi`."""
        prix = self._prix = self._prix or achats.prix_engins()
        chez, choisi = self.stocks[self.source["id"]]["soldats"], False
        for w, manque in achat.items():
            n, t = 0, self.horloge()
            while n < manque and not self._arret_demande():
                if self.partage.pieces is None:
                    await self._demander("gcu", {})
                pieces = self.partage.pieces
                if pieces is None or pieces - prix[w] * tours.ACHAT_PAR_MESSAGE < tours.PIECES_RESERVE:
                    self.achat_pause[w] = t + PAUSE_ACHAT
                    self._dire("achat-%d" % w, "   ENGINS : plus assez de pieces pour racheter %s (le bot garde %s pieces)."
                               % (NOMS_ENGINS[w], fmt(tours.PIECES_RESERVE)))
                    break
                if not choisi:                               # l'achat arrive dans le chateau choisi
                    rep = await self._demander("jca", {"CID": self.source["id"], "KID": 0}, "jaa", 10)
                    if not tours.chateau_ouvert(rep, self.source["id"]):      # sinon les engins arriveraient dans un autre chateau
                        self.achat_pause[w] = t + PAUSE_ACHAT
                        break
                    choisi = True
                rep = await self._demander("sbp", {"PID": achats.ENGINS[w][1], "BT": 0, "TID": 27, "AMT": tours.ACHAT_PAR_MESSAGE, "KID": 0,
                                                   "AID": -1, "PC2": -1, "BA": 0, "PWR": 0, "_PO": -1})
                d = self._json(rep)
                if d is None:
                    self.achat_pause[w] = t + PAUSE_ACHAT
                    self._dire("achat-%d" % w, "   ENGINS : achat de %s refuse par le jeu (%s) ; nouvel essai dans 10 min." % (NOMS_ENGINS[w], self._code(rep)))
                    break
                n += tours.ACHAT_PAR_MESSAGE
                c1 = (d.get("gcu") or {}).get("C1") if isinstance(d.get("gcu"), dict) else None
                self.partage.pieces = int(c1) if isinstance(c1, (int, float)) else pieces - prix[w] * tours.ACHAT_PAR_MESSAGE
            if n:
                self._dire("achat-%d" % w, None)
                self._noter("ENGINS : %s %s rachete(s) en pieces au chateau de depart." % (fmt(n), NOMS_ENGINS[w]))
                chez[w] = chez.get(w, 0) + n
                envoi[w] = envoi.get(w, 0) + min(n, manque)

    def _engins_ailleurs(self):
        """Des engins de Berimond attendent dans un autre chateau du vert que celui qui envoie : le bot ne peut pas les prendre."""
        n = sum(x["soldats"].get(w, 0) for c, x in self.stocks.items() if x.get("royaume") == 0 and c != self.source["id"]
                for w in ENGINS if w not in ENGINS_BASE)
        self._dire("ailleurs", "ATTENTION : des engins de Berimond sont dans un autre chateau que celui qui envoie les soldats : le bot ne les "
                               "envoie pas (choisis ce chateau dans la page Berimond, partie recharge)." if n else None)

    async def _recharger(self, frais=False):
        r, t = self.cfg["recharge"], self.horloge()
        if not r["actif"] or t < self.pause_recharge or self.source is None:
            return
        if self.fin_envoi > t or self.lu_etat < self.arrivee:             # en route, ou arrive mais pas encore compte
            return
        ici, dehors = self._soldats_camp()
        self._engins_ailleurs()
        engins, achat, urgent = self._engins_a_envoyer()
        recharge = ici + dehors < r["seuil"]
        if not recharge and not urgent:
            return
        if 0 in (getattr(self.partage, "royaumes_bloques", None) or ()):      # attaque ou canto programme (module defense)
            return self._dire("recharge", "recharge en attente : la defense protege tes chateaux du vert (attaque ou canto), les soldats y restent.")
        if self.fin is not None and self.fin - t < TRAJET_SOLDATS and not r["passes"]:
            return self._dire("recharge", "plus de recharge : l'evenement finit dans moins de 2 h, les soldats n'arriveraient pas a temps.")
        if not frais and t - self.lu_etat > ETAT_FRAIS:     # une attaque vient peut-etre de prendre des soldats au chateau de depart
            return await self._lire_etat(True) and await self._recharger(True)
        self.pause_recharge = t + LIRE_ETAT
        rep = await self._demander("fuc", {"CID": self.camp["id"]})
        place = (self._json(rep) or {}).get("FUC")
        if not isinstance(place, (int, float)):
            return self._dire("recharge", "recharge : le jeu n'a pas donne la place libre du camp (%s) ; nouvel essai dans 1 min." % self._code(rep))
        place = int(place)
        # camp trop petit pour atteindre le nombre voulu : pas un trajet (et ses passe-temps) a chaque fois que 10 soldats sont perdus
        total = ici + dehors + place
        # (sauf si l'attaque suivante attend justement ces soldats, tout le monde etant rentre)
        attendu = (self.manque and (self.complet or not seuil_debut(self.cfg["attaque"]) or ici < self.mini)
                   and not self.en_route and not any(v[0] > t for v in self.rentrent.values()))
        mini = max(MIN_RECHARGE, int(total * PART_RECHARGE)) if total < r["seuil"] and not attendu else MIN_RECHARGE
        recharge = recharge and place >= mini
        if not recharge and (not urgent or place < 1):
            return self._dire("recharge", "camp plein ou presque : prochain envoi quand il y aura de la place pour %s soldats." % fmt(mini))
        # engins seuls : juste quelques soldats avec eux (regle du jeu)
        envoi, choisis, faim = self._soldats_a_envoyer(place if recharge else min(place, MIN_RECHARGE))
        total = sum(q for _, q in envoi)
        if total < (1 if urgent else MIN_RECHARGE):
            self.pause_recharge = t + 300
            return self._dire("recharge", "recharge impossible : plus de soldats choisis dans le chateau de depart (%s) ; nouvel essai toutes "
                              "les 5 min." % (", ".join(nom_soldat(w) for w in choisis) + (" ; pas encore assez %s au camp pour les autres" % NOMS_RESERVES[faim]
                                                                                           if faim else "")))
        texte = ", ".join("%s %s" % (fmt(q), nom_soldat(w)) for w, q in envoi)
        if self.simulation:
            self.pause_recharge = t + 3600
            return self._noter("[SIMULATION] recharge : %s%s." % (texte, " ; engins : %s" % self._texte_engins(engins, achat) if engins or achat else ""))
        if achat:
            await self._racheter(achat, engins)
        if self._arret_demande():
            self.pause_recharge = 0
            return
        if not recharge and not engins:                      # rien n'a pu etre rachete : pas de trajet pour rien
            return
        demande = {"SCID": self.source["id"], "SKID": 0, "TKID": KID, "CID": -1}
        rep = await self._demander("kut", dict(demande, A=envoi + [[w, q] for w, q in engins.items()]), delai=15)
        if engins and rep and rep[1] != 0:
            self.pause_engins = self.horloge() + PAUSE_ENGINS
            self._noter("   le jeu refuse l'envoi avec les engins (%s)%s" % (self._code(rep), " : les soldats partent sans." if recharge else " ; nouvel essai dans 30 min."))
            if not recharge:
                return
            engins, rep = {}, await self._demander("kut", dict(demande, A=envoi), delai=15)
        d = self._json(rep)
        if d is None:
            self.pause_recharge = t + 300
            return self._dire("recharge", "recharge refusee par le jeu (%s) : %s ; nouvel essai dans 5 min." % (self._code(rep), texte))
        self._dire("recharge", None)
        restant = self._noter_envoi(d)
        self.attendus = total + ici + dehors
        if self._pain() and faim != self.faim:
            self.faim = faim
            self._noter("   le camp n'a pas %s pour %d h : des soldats pain partent." % ("assez " + NOMS_RESERVES[faim], HEURES_RESERVE) if faim else
                        "   le camp a de quoi nourrir tes soldats habituels : ils partent de nouveau.")
        self._noter("RECHARGE : %s envoye(s) au camp (il restait %s soldats, place libre %s), arrivee dans %s."
                    % (texte, fmt(ici + dehors), fmt(place), duree(restant)))
        if engins:
            self._noter("   avec les engins : %s." % self._texte_engins(engins))
        if r["passes"] and restant > 0:
            restant = await self._accelerer(restant, r["passes"], self._passe_envoi)
            self._noter("   envoi accelere : %s." % ("arrive au camp" if restant <= 0 else "encore %s de trajet" % duree(restant)))
        if self.manque and restant <= 0:
            self.pause_attaques = 0
        self.lu_etat = float("-inf")                 # stocks a relire (soldats arrives ou en route)

    @staticmethod
    def _texte_engins(engins, achat=()):
        return ", ".join(["%s %s" % (fmt(q), NOMS_ENGINS[w]) for w, q in engins.items()] + ["%s %s a racheter" % (fmt(achat[w]), NOMS_ENGINS[w]) for w in achat])

    async def _recruter(self):
        """Auxiliaires : la caserne du camp en recrute, en pieces, tant que le camp des auxiliaires a de la place. Au debut de l'evenement, puis
        seulement si une armee s'en sert. Message des autres casernes, jamais vu a Berimond : 3 refus et le bot n'essaie plus."""
        a, t = self.cfg["attaque"], self.horloge()
        if (not self._attaques_possibles() or not a.get("auxiliaires", True) or self.temps == "fini" or t < self.prochain_recrutement or self.refus_aux >= 3
                or not (seuil_debut(a) and not self.complet and (self.temps == "debut" or self.nb_attaques)
                        or any(w in SOLDATS_CAMP for w in self._choisis()))):
            return
        self.prochain_recrutement = t + RECRUTER
        self.file_aux = None
        vu = await self._ouvrir_camp()
        if vu is None:
            return
        file, bats = recrutement.lire_file(self.file_aux), {self.cat["niveaux"].get(b["wod"], ("", 0)): b["etat"] for b in vu["batiments"]}
        caserne, camp = (max((i for (nom, i), etat in bats.items() if nom == n and etat != EN_POSE), default=0) for n in ("FactionBarracks", "FactionUnitCamp"))
        if caserne and bats[("FactionBarracks", caserne)] != FINI:      # caserne en travaux : juste apres
            self.prochain_recrutement = t + 120
            return
        if file is None or not caserne or not camp:
            return self._dire("auxiliaires", "auxiliaires : il faut une caserne et un camp des auxiliaires dans ton camp pour en recruter.")
        places = self.places_aux if self.places_aux is not None else PLACES_AUXILIAIRES[camp - 1]
        libre = places - sum(self._compter(SOLDATS_CAMP)) - sum(q for _, q in recrutement.lire_contenu(self.file_aux))
        pile, recrutes = PILES_CASERNE[caserne - 1], 0
        while file[0] > 0 and libre > 0 and not self._arret_demande():
            n = min(pile, libre)
            if self.simulation:
                self._dire("auxiliaires", "[SIMULATION] auxiliaires : jusqu'a %s recrutes a la caserne du camp." % fmt(libre))
                break
            if self.partage.pieces is not None and self.partage.pieces < n * PRIX_AUXILIAIRE:
                self._dire("auxiliaires", "auxiliaires : pas assez de pieces pour en recruter ; nouvel essai plus tard.")
                break
            rep = await self._demander("bup", {"LID": AUXILIAIRES, "WID": SOLDATS_CAMP[0], "AMT": n, "PO": -1, "PWR": 0, "SK": 73, "SID": KID,
                                               "AID": self.camp["id"]})
            neuve = recrutement.lire_file((self._json(rep) or {}).get("spl"))
            if neuve is None:
                self.refus_aux += 1
                self.prochain_recrutement = self.horloge() + 1800
                self._noter("   auxiliaires : recrutement refuse par le jeu (%s)%s." % (self._code(rep), " ; le bot n'essaie plus" if self.refus_aux >= 3 else ""))
                break
            self.refus_aux, recrutes, libre = 0, recrutes + n, libre - n
            if neuve[0] >= file[0]:                          # la file n'a pas bouge : on relira le camp au prochain passage
                break
            file = neuve
        if recrutes:
            self._dire("auxiliaires", None)
            self._noter("AUXILIAIRES : %s en recrutement a la caserne du camp (en pieces)." % fmt(recrutes))

    async def _passe_envoi(self, code, restant):
        rep = await self._demander("msk", {"MST": code, "KID": str(KID), "TT": "1"})
        d = self._json(rep)
        if rep and rep[1] == tours.CODE_PLUS_DE_PASSE:
            tours.noter_passe_vide(self.jeu, self.stock_passes, code)
        return None if d is None else self._noter_envoi(d)

    async def _accelerer(self, restant, passes, utiliser, gratuit=0):
        """Passe-temps choisis, le moins de temps gache, jusqu'a `gratuit` secondes restantes. utiliser(code, restant) -> nouveau
        temps restant, ou None (refuse : ce passe-temps est laisse pour cette fois). -> secondes restantes."""
        tours.stock_passes(self.jeu, self.stock_passes, passes)
        dispo = {c: PASSES[c] for c in passes if self.stock_passes.get(c, 1) > 0}
        if passes and restant > gratuit:
            self._dire("passes", None if dispo else "aucun des passe-temps choisis en stock (%s) : rien n'est essaye, repris quand tu "
                                                    "en auras." % ", ".join(NOMS_PASSES[c] for c in passes))
        for _ in range(transferts.MAX_PASSES_PAR_ENVOI * 2):
            plan = transferts.combinaison(restant - gratuit, dispo)
            if not plan:
                break
            code = plan[0]
            neuf = await utiliser(code, restant)
            if neuf is None:
                dispo.pop(code, None)
                if code not in self.passes_refuses:
                    self.passes_refuses.add(code)
                    self._noter("   passe-temps %s refuse par le jeu%s." % (NOMS_PASSES[code], " : plus en stock" if self.stock_passes.get(code, 1) <= 0 else ""))
                continue
            self.passes_refuses.discard(code)
            restant = neuf
            dispo = {c: v for c, v in dispo.items() if self.stock_passes.get(c, 1) > 0}
            if restant <= gratuit:
                break
        return restant

    # ---------------------------------------------------------------- le camp
    async def _ouvrir_camp(self):
        rep = await self._demander("jaa", {"PX": self.camp["x"], "PY": self.camp["y"], "KID": KID}, delai=15)
        camp = lire_camp(self._json(rep))
        if camp is None or camp["id"] != self.camp["id"]:
            self._dire("ouvrir", "camp pas lu (%s) ; nouvel essai dans 1 min." % self._code(rep))
            return None
        self._dire("ouvrir", None)
        self._noter_camp(camp)
        d = self._json(rep)
        self.file_aux, self.places_aux = d.get("spl3"), entier((d.get("gpa") if isinstance(d.get("gpa"), dict) else {}).get("AUS"))
        return camp

    def _noter_camp(self, camp):
        self.ecurie = (niveau_ecurie(camp, self.cat), self.horloge())
        self.camp_lu = dict(resume_camp(camp, self.cat), lu=self.horloge(), extensions=nb_extensions(camp), dessin=dessin_du_camp(camp, self.cat))

    def _restant(self, b):
        """Secondes de travaux restantes d'un batiment en construction, ou None (batiment que le bot ne connait pas)."""
        n = self.cat["niveaux"].get(b["cible"] if b["etat"] == EN_AMELIORATION else b["wod"])
        return None if n is None else max(0, self.cat["batiments"][n[0]][n[1] - 1][4] - b["fait"])

    async def _finir(self, b):
        """Travaux en cours : fin gratuite des que le jeu l'accepte, passe-temps choisis avant. -> secondes a attendre (0 : fini)."""
        restant = self._restant(b)
        if restant is None:
            return 120                                   # batiment inconnu lance par le joueur : on le laisse finir
        if self.simulation:
            return 3600

        async def passe(code, reste):
            rep = await self._demander("msb", {"OID": b["oid"], "MST": code})
            if rep and rep[1] == tours.CODE_PLUS_DE_PASSE:
                tours.noter_passe_vide(self.jeu, self.stock_passes, code)
            return max(0, reste - PASSES[code]) if rep and rep[1] == 0 else None
        for _ in range(len(GRATUITS) + 1):
            if restant > self.gratuit:
                deco = (niveau_final(b, self.cat) or ("",))[0] in DECORATIONS and not self._camp_dessine()      # rien ne presse : pas de passe-temps
                restant = await self._accelerer(restant, [] if deco else self.cfg["camp"]["passes"], passe, self.gratuit)
                if restant > self.gratuit:
                    return max(3, restant - self.gratuit + 2)
            if restant <= 0:
                return 3 if self.gratuit else 5          # couvert par les passe-temps : le jeu le finit tout seul
            if not self.gratuit:
                return restant + 2
            avant = self.partage.rubis
            rep = await self._demander("fco", {"OID": b["oid"], "FS": 1})
            if rep and rep[1] == 0:
                if avant is not None and self.partage.rubis is not None and self.partage.rubis < avant:
                    self.gratuit = 0                     # jamais vu : la fin "gratuite" aurait coute des rubis -> on n'y touche plus
                    self.depense += avant - self.partage.rubis
                    self._noter("   ATTENTION : la fin gratuite a coute %d rubis : le bot ne l'utilise plus." % (avant - self.partage.rubis))
                return 0
            if rep and rep[1] == CODE_PAS_GRATUIT:
                self.gratuit = next((g for g in GRATUITS if g < min(self.gratuit, restant + 1)), 0)
                continue
            return 5                                     # deja fini entre-temps, ou pas de reponse : on relit le camp
        return max(3, restant + 2)

    def _budget(self):
        """Rubis encore permis pour le camp : le total affiche a l'enregistrement, moins ce qui est deja depense."""
        if self.rubis_bloques:
            return 0
        reste = max(0, self.cfg["camp"]["rubis_max"] - self.depense)
        return reste if self.partage.rubis is None else min(reste, self.partage.rubis)

    def _refusee(self, a, t):
        """Construction refusee par le jeu il y a peu (ce batiment, ou toute cette sorte apres 3 refus) ?"""
        return max(self.refus_camp.get((a["genre"], a["wod"]), 0), self.refus_camp.get(a.get("oid"), 0),
                   self.refus_camp.get(("ou",) + tuple(a["ou"]), 0) if a.get("fixe") else 0) > t

    def _decorer(self, camp, liste, raisons):
        """Suite de la liste, calculee quand tout le reste a ete regarde : une decoration pour la place libre. Rien tant qu'une tente ou un
        batiment demande reste a poser (sauf s'il n'y a pas la place), attend du bois ou de la pierre, ou est en travaux."""
        if self._dessin(camp) or not self.cfg["camp"].get("decorations"):
            return
        if any(r[0] == "ressources" or a["genre"] != "ameliorer" and r[0] != "place" for a, r in zip(liste, raisons)):
            return
        if any(b["etat"] in (EN_POSE, EN_AMELIORATION) and (niveau_final(b, self.cat) or ("",))[0] not in DECORATIONS for b in camp["batiments"]):
            return
        plan = decorations(camp, self.cat, self.refus_places)
        if not plan:
            return
        self.camp_pret = False
        if not self.deco_dit:
            self.deco_dit = True
            self._noter("CAMP : %s ; le bot remplit la place libre avec des decorations (bois et pierre)."
                        % ("ce qui etait possible est construit" if liste else "tout ce que tu as demande est construit"))
        for nom in dict.fromkeys(nom for nom, _ in plan):          # l'autre sorte si la premiere est refusee ou trop chere pour l'instant
            wod, bois, pierre, rubis, duree = self.cat["batiments"][nom][0]
            yield {"genre": "poser", "nom": nom, "niveau": 1, "ou": next(ou for x, ou in plan if x == nom), "wod": wod, "bois": bois, "pierre": pierre,
                   "rubis": rubis, "duree": duree}

    def _choisir(self, camp):
        """Prochaine construction possible maintenant -> action, ou None (self.besoin : ce qu'on attend, ou None si tout est fait)."""
        c, t = self.cfg["camp"], self.horloge()
        self.besoin, raisons, bloque = None, [], None
        if self._dessin(camp):
            liste = objectifs_depart(c["dessin"], camp, self.cat, self.paires, self.refus_places)
            if liste is None:
                liste, bloque = objectifs_dessin(c["dessin"], camp, self.cat, self.paires)
        else:
            if self.temps == "debut":                     # caserne et camp des auxiliaires, meme pas demandes : ils donnent les premiers soldats
                c = dict(c, batiments={n: max(c["batiments"].get(n, 0), DEBUT_BATIMENTS.get(n, 0)) for n in {**DEBUT_BATIMENTS, **c["batiments"]}})
            liste = objectifs(c, camp, self.cat)
        if self.temps == "debut":
            liste.sort(key=lambda a: a["niveau"] > DEBUT_BATIMENTS.get(a["nom"], 0) if a["genre"] != "agrandir" else True)
        self.camp_pret = not liste and not bloque and not any(b["etat"] in (EN_POSE, EN_AMELIORATION) for b in camp["batiments"])
        for a in itertools.chain(liste, self._decorer(camp, liste, raisons)):
            if self._refusee(a, t):
                raisons.append(("refus", "%s : refuse par le jeu, reessaye plus tard"
                                % ("agrandir le camp" if a["genre"] == "agrandir" else texte_action(a)), None))
                continue
            if a["genre"] == "poser" and not a.get("ou"):
                place = place_libre(camp, a["nom"], self.cat, self.refus_places)
                if place is None:
                    if not c["agrandir"]:
                        raisons.append(("place", "plus de place pour : %s (agrandir le camp n'est pas coche)" % NOMS_BATIMENTS[a["nom"]], None))
                        continue
                    n = nb_extensions(camp)
                    ou = [e for e in extensions_possibles(camp) if e not in self.refus_places]
                    if n >= len(self.cat["extensions"]) or not ou:
                        raisons.append(("place", "plus de place pour : %s, et le camp ne peut plus s'agrandir" % NOMS_BATIMENTS[a["nom"]], None))
                        continue
                    bois, pierre = self.cat["extensions"][n]
                    a = {"genre": "agrandir", "nom": a["nom"], "wod": SOL_EXTENSION, "bois": bois, "pierre": pierre, "rubis": 0, "ou": ou[0], "numero": n + 1}
                    if self._refusee(a, t):
                        raisons.append(("refus", "agrandir le camp : refuse par le jeu, reessaye plus tard", None))
                        continue
                else:
                    a = dict(a, ou=place)
            quoi = "agrandir le camp" if a["genre"] == "agrandir" else texte_action(a)
            if a["rubis"] and a["rubis"] > self._budget():
                raisons.append(("rubis", "%s : %s rubis, il n'en reste que %s de permis" % (quoi, fmt(a["rubis"]), fmt(self._budget())), None))
                continue
            if camp["max_bois"] and (a["bois"] > camp["max_bois"] or a["pierre"] > camp["max_pierre"]):
                raisons.append(("entrepot", "%s : trop cher pour les entrepots du camp (%s bois, %s pierre ; ils contiennent %s)"
                                % (quoi, fmt(a["bois"]), fmt(a["pierre"]), fmt(min(camp["max_bois"], camp["max_pierre"]))), None))
                continue
            if a["bois"] > camp["bois"] or a["pierre"] > camp["pierre"]:
                raisons.append(("ressources", "%s : il faut %s bois et %s pierre au camp (il y a %s et %s)"
                                % (quoi, fmt(a["bois"]), fmt(a["pierre"]), fmt(camp["bois"]), fmt(camp["pierre"])), (a["bois"], a["pierre"])))
                if a.get("attendre"):                     # dessin, avant le rangement : rien d'autre ne prend ce bois et cette pierre
                    break
                continue
            return a
        if bloque:
            raisons.append(("dessin", bloque, None))
        if raisons:
            manque = [r for r in raisons if r[0] == "ressources"]
            self.besoin = {"texte": (manque or raisons)[0][1], "ressources": min((r[2] for r in manque), default=None)}
        return None

    async def _faire(self, a):
        """Envoie la construction choisie -> True si le jeu l'accepte."""
        if a["genre"] == "agrandir":
            quoi = "camp agrandi (extension %d, %s bois et %s pierre)" % (a["numero"], fmt(a["bois"]), fmt(a["pierre"]))
            cmd, d = "ebe", {"X": a["ou"][0], "Y": a["ou"][1], "R": a["ou"][2], "CT": 1}
        else:
            prix = "%s rubis" % fmt(a["rubis"]) if a["rubis"] else "%s bois et %s pierre" % (fmt(a["bois"]), fmt(a["pierre"]))
            quoi = "%s, %s" % (texte_action(a), prix)
            if a["genre"] == "poser":
                cmd, d = "ebu", {"WID": a["wod"], "X": a["ou"][0], "Y": a["ou"][1], "R": a["ou"][2], "PWR": 0, "PO": -1, "DOID": -1}
            else:
                cmd, d = "eup", {"OID": a["oid"], "PWR": 0, "PO": -1}
        if self.simulation:
            self._noter("[SIMULATION] CAMP : %s." % quoi)
            return False
        avant = self.partage.rubis
        rep = await self._demander(cmd, d, delai=15)
        if rep and rep[1] == CODE_CONFIRMER_PRIX:
            # le jeu fait confirmer un prix en rubis : oui seulement si c'est au plus le prix prevu, et s'il reste sous le total permis
            prix = (T.json_ou_none(rep[2]) or {}).get("CC2T")
            if entier(prix) is None or not 0 < prix <= min(a["rubis"], self._budget()):
                self.refus_camp[(a["genre"], a["wod"])] = self.horloge() + PAUSE_REFUS_CAMP
                self._noter("   CAMP : le jeu demande %s rubis au lieu de %s pour : %s. Pas confirme, rien n'est paye."
                            % (fmt(prix) if entier(prix) is not None else "?", fmt(a["rubis"]), texte_action(a) if a["genre"] != "agrandir" else quoi))
                return False
            rep = await self._demander(cmd, dict({"cmdID": cmd}, **d, CC2T=prix), delai=15)
        if rep and rep[1] == 0:
            c2 = ((self._json(rep) or {}).get("gcu") or {}).get("C2")
            reel = avant - int(c2) if avant is not None and isinstance(c2, (int, float)) else 0
            if reel > a["rubis"]:
                self.rubis_bloques = True
                self._noter("   ATTENTION : le jeu a pris %s rubis au lieu de %s : plus aucune depense de rubis jusqu'au prochain "
                            "lancement." % (fmt(reel), fmt(a["rubis"])))
            self.depense += max(a["rubis"], reel)
            self.travaux = quoi if a["genre"] != "agrandir" else None
            self._noter("CAMP : %s%s." % (quoi, " (%s sur %s rubis permis)" % (fmt(self.depense), fmt(self.cfg["camp"]["rubis_max"])) if a["rubis"] else ""))
            self._sauver()
            return True
        if a.get("fixe"):
            self.refus_camp[("ou",) + tuple(a["ou"])] = self.horloge() + PAUSE_REFUS_CAMP     # dessin : pas d'autre place possible
        elif a["genre"] in ("agrandir", "poser") and rep and len(self.refus_places) < 200:
            self.refus_places.add(tuple(a["ou"]))         # place refusee : une autre la prochaine fois
        cle, t = (a["genre"], a["wod"]), self.horloge()
        if a.get("oid"):
            self.refus_camp[a["oid"]] = t + PAUSE_REFUS_CAMP     # ce batiment-la : un autre de la meme sorte d'abord
        self.nb_refus_camp[cle] = self.nb_refus_camp.get(cle, 0) + 1
        if self.nb_refus_camp[cle] % 3 == 0:                     # 3 essais (places ou batiments differents), puis une pause
            self.refus_camp[cle] = t + PAUSE_REFUS_CAMP * (6 if a["nom"] in DECORATIONS and not self._camp_dessine() else 1)
        self._noter("   construction refusee par le jeu (%s) : %s." % (self._code(rep), quoi))
        return False

    def _camp_dessine(self):
        return self.cfg["camp"].get("mode") == "dessin"

    def _dessin(self, camp):
        """Le bot refait-il un dessin ? (et a-t-on de quoi : terrain de depart connu)"""
        return self._camp_dessine() and origine(camp) is not None

    async def _ranger(self, camp):
        """Dessin : met les batiments deja construits a leur place (gratuit et immediat). -> False s'il en reste pour le prochain passage."""
        d, t, n, refus = self.cfg["camp"]["dessin"], self.horloge(), 0, []
        if self.figes.get(None, 0) > t:                   # le jeu n'a pas repondu tout a l'heure : le reste du camp continue
            return True
        figes = {o for o, h in self.figes.items() if h > t}
        vu = lambda: (nb_extensions(camp), tuple(sorted((b["oid"], b["x"], b["y"], b["sens"] % 2, b["etat"]) for b in camp["batiments"])),   # noqa: E731
                      tuple(sorted(self.paires.items())), tuple(sorted(figes)))
        if self.suite_vue != vu():                        # le camp a change (ou premier passage) : tout est recalcule, a cote du reste du bot
            self.suite = await asyncio.to_thread(plan_deplacements, copy.deepcopy(camp), d, self.cat, dict(self.paires), figes)
            self.suite_vue = vu()
        if self.suite and self.simulation:
            self._dire("ranger", "[SIMULATION] CAMP : %d deplacement(s) a faire selon ton dessin." % len(self.suite))
            return True
        bats = {b["oid"]: b for b in camp["batiments"]}
        while self.suite and n < DEPLACEMENTS_MAX and not self._arret_demande():
            oid, (x, y, sens) = self.suite[0]
            rep = await self._demander("emo", {"OID": oid, "X": x, "Y": y, "R": sens}, delai=15)
            if not rep or rep[1] != 0:                    # refus : la suite est recalculee sans ce batiment ; pas de reponse : camp relu
                self.figes[oid if rep else None] = t + PAUSE_REFUS_CAMP
                self.suite_vue = None
                refus.append(self._code(rep))
                break
            self.suite.pop(0)
            bats[oid].update(x=x, y=y, sens=sens)
            self.suite_vue = vu()
            n += 1
        if n:
            self._noter("CAMP : %d batiment(s) deplace(s) selon ton dessin." % n)
            self._noter_camp(camp)
        if refus:
            self._dire("refus ranger", "CAMP : deplacement refuse par le jeu (%s) : ce batiment reste ou il est, reessaye dans 10 minutes." % refus[-1])
        elif not self.suite and not any(h > t for h in self.figes.values()):
            self._dire("refus ranger", None)
        return not self.suite and not refus

    def _annoncer_etape(self, liste):
        """Dessin : une ligne a chaque etape (niveaux, agrandissements, puis rangement et fin du camp)."""
        monter = sum(a["genre"] != "agrandir" and not a["rubis"] for a in liste or [])
        etape = "finir" if liste is None else "monter" if monter or not liste else "agrandir"
        if etape != self.etape_camp:
            manque = prochain_terrain(self.cfg["camp"]["dessin"], self._camp_vu, self.cat)[0]
            if etape == "monter":
                self._noter("CAMP, etape 1 : %d batiment(s) deja pose(s) a monter au niveau de ton dessin, sans les deplacer ; ensuite %d "
                            "agrandissement(s), puis le rangement." % (monter, manque))
            elif etape == "agrandir":
                self._noter("CAMP, etape 2 : %d agrandissement(s) a acheter ; les batiments seront deplaces apres le dernier." % manque)
            elif self.etape_camp:
                self._noter("CAMP, etape 3 : les batiments vont a leur place, puis le bot finit ton dessin.")
            self.etape_camp = etape

    async def _construire_camp(self):
        """Un passage au camp : coffres ramasses, travaux finis, constructions suivantes. Fixe self.prochain_camp."""
        for _ in range(ETAPES_CAMP):
            if self._arret_demande():
                return
            camp = await self._ouvrir_camp()
            if camp is None:
                self.prochain_camp = self.horloge() + 60
                return
            coffre = next((b for b in camp["batiments"] if b["wod"] in COFFRES and ("coffre", b["oid"]) not in self.refus_places), None)
            if coffre is not None and not self.simulation:
                rep = await self._demander("etc", {"OID": coffre["oid"]})
                if not rep or rep[1] != 0:
                    self.refus_places.add(("coffre", coffre["oid"]))
                continue
            if self._dessin(camp):
                d = self.cfg["camp"]["dessin"]
                self.paires, self._camp_vu = associer(camp, d, self.cat, self.paires), camp
                avant = objectifs_depart(d, camp, self.cat, self.paires, self.refus_places)
                self._annoncer_etape(avant)
                if avant is None and not await self._ranger(camp):      # jamais de deplacement avant le dernier agrandissement
                    self.prochain_camp = self.horloge() + 1
                    return
            attentes, refait = [], False
            for b in camp["batiments"]:
                if b["etat"] in (EN_POSE, EN_AMELIORATION):
                    n = await self._finir(b)
                    attentes.append(n)
                    refait = refait or n <= 5
            if refait:
                if min(attentes) > 0:                     # le jeu finit le batiment dans quelques secondes
                    self.prochain_camp = self.horloge() + min(attentes)
                    return
                self.travaux = None
                continue
            a = None
            if any(e == -1 for e in camp["emplacements"]):
                a = self._choisir(camp)
                if a is not None and await self._faire(a):
                    continue
            if a is None and not attentes:
                self.travaux = None
            t = self.horloge()
            self._dire("camp", None if a is not None or attentes else
                       "CAMP : tous les objectifs sont atteints." if self.camp_pret else
                       "CAMP : en attente. %s." % self.besoin["texte"] if self.besoin else None)
            self.prochain_camp = t + min(attentes + [3 if a is not None and not self.simulation else 600])
            self._sauver()
            return
        self.prochain_camp = self.horloge() + 1

    def _camp_a_faire(self):
        if not self.cfg["camp"]["actif"]:
            return False
        if self.horloge() >= self.prochain_camp:
            return True
        r = (self.besoin or {}).get("ressources")         # le bois et la pierre attendus sont arrives (butin des attaques)
        x = self.stocks.get(self.camp["id"]) or {}
        return bool(r and self.travaux is None and self.lu_etat > self.prochain_camp - 600
                    and float(x.get("W") or 0) >= r[0] and float(x.get("S") or 0) >= r[1])

    # ---------------------------------------------------------------- les tours
    def _attaquable(self, voie):
        """specialcampID de la tour attaquable de cette voie, ou None."""
        ids = TOURS_VOIE.get(self.faction, {}).get(voie, ())
        return next((i for i in self.attaquables if i in ids), None)

    def _tour_visee(self):
        return self._attaquable(self.voie)

    def _voie_finie(self, voie):
        """Plus aucune tour sur cette voie depuis un moment, et le jeu l'a confirme : elles sont toutes tombees."""
        depuis = self.sans_tour.get(voie)
        return depuis is not None and self.horloge() - depuis >= VOIE_FINIE and self.lu_attaquables > depuis

    def _voie_plus_haute(self, o):
        """Haut ou bas : la voie dont la tour attaquable a le plus haut niveau (a egalite : on ne change pas). None : plus de tours."""
        def note(v):
            ids = TOURS_VOIE[self.faction][v]
            return NIVEAUX_TOURS[v][self._attaquable(v) - ids[0]], v == self.voie, v == o["voie"], v == "haut"
        voies = [v for v in ("haut", "bas") if self._attaquable(v) is not None]
        if voies:
            return max(voies, key=note)
        return None if self._voie_finie("haut") and self._voie_finie("bas") else self.voie if self.voie in ("haut", "bas") else "haut"

    def _au_debut(self):
        """Pas encore assez de soldats au camp pour les tours du milieu ? Des qu'une armee complete y est partie, le debut est fini."""
        vise = seuil_debut(self.cfg["attaque"])
        if not vise or self.complet:
            return False
        if sum(self._compter(self._tous(), surs=True)) >= vise:
            self.lance = True
        elif self.lance and sum(self._compter(self._tous())) < vise * DEBUT_RETOUR:
            self.lance = False
        return not self.lance

    def _voie_facile(self):
        """Haut ou bas : la voie dont la tour attaquable a le plus bas niveau (a egalite : on ne change pas), ou None."""
        ids = TOURS_VOIE.get(self.faction, {})
        voies = [v for v in ("haut", "bas") if self._attaquable(v) is not None]
        return min(voies, key=lambda v: (NIVEAUX_TOURS[v][self._attaquable(v) - ids[v][0]], v != self.voie, v), default=None)

    def _plan(self):
        """Ce qu'il faut attaquer maintenant (voir _plan_normal), sauf au debut de l'evenement (temps « debut ») : pas encore assez de soldats
        pour le milieu, donc la tour la plus facile en haut ou en bas (ou la voie choisie, si c'est l'une des deux)."""
        voie, armee, temps = self._plan_normal()
        if temps in (None, "rubis") and self._au_debut():
            facile = voie if voie != "milieu" else self._voie_facile()
            if facile is not None:
                return facile, armee, "debut"
        return voie, armee, temps

    def _plan_normal(self):
        """Que faut-il attaquer maintenant ? -> (voie, armee, temps) ; voie None : attaques finies.
        Sans objectif : la voie choisie, tout le temps (temps None). Avec objectif (demande du 22/12) :
          rubis  : tours du milieu, jusqu'a ce que la derniere soit attaquable ;
          points : la voie choisie pour les points, avec l'armee des points, jusqu'au total voulu ;
          apres  : points faits, retour au milieu (armee des rubis) jusqu'a ce que la derniere tour tombe ;
          suite  : la derniere tour du milieu est tombee avant les points et « continuer » est coche : haut ou bas, au plus haut niveau ;
          fini   : plus rien a attaquer."""
        a = self.cfg["attaque"]
        o = objectif(a)
        if o is None:
            return a["voie"], a, None
        fait = self.points is not None and self.points >= o["points"]
        if self._voie_finie("milieu"):
            voie = self._voie_plus_haute(o) if o["continuer"] and not fait else None
            return (voie, o["armee"], "suite") if voie else (None, a, "fini")
        if fait:
            return "milieu", a, "apres"
        derniere = TOURS_VOIE.get(self.faction, {}).get("milieu", (None,))[-1]
        la = self._attaquable("milieu")
        if derniere is None or la != derniere and not (la is None and self.temps == "points"):       # tombee a l'instant : confirmation attendue
            return "milieu", a, "rubis"
        voie = o["voie"]
        if self._voie_finie(voie):                        # plus de tours en haut (ou en bas) : l'autre, sinon la derniere du milieu
            voie = self._voie_plus_haute(o) or "milieu"
        return voie, o["armee"], "points"

    def _suivre_plan(self):
        """Applique _plan, et annonce chaque changement. -> False : attaques finies."""
        voie, armee, temps = self._plan()
        if (voie, temps) != (self.voie, self.temps):
            if temps == "debut":
                self._noter("DEBUT : %s avec tous les soldats presents, jusqu'a %s soldats au camp (%s pour l'instant)."
                            % (NOMS_VOIES[voie], fmt(seuil_debut(self.cfg["attaque"])), fmt(sum(self._compter(self._tous())))))
            elif self.temps == "debut":
                self._noter("DEBUT FINI : %s soldats au camp." % fmt(sum(self._compter(self._tous(), surs=True))))
                self.manque, self.pause_attaques, self.defaites, self.mini = None, 0, 0, DEBUT_MINI
                self._dire("soldats", None)
            if temps not in (None, "debut"):
                o = objectif(self.cfg["attaque"])
                ou, but = NOMS_VOIES.get(voie), "%s points" % fmt(o["points"])
                self._noter({"rubis": "RUBIS : tours du milieu jusqu'a la derniere, puis %s." % but,
                             "points": "POINTS : la derniere tour du milieu est la ; %s jusqu'a %s (%s pour l'instant)." % (ou, but, fmt(self.points or 0)),
                             "apres": "OBJECTIF ATTEINT : %s sur %s ; retour aux tours du milieu jusqu'a ce que la derniere tombe." % (fmt(self.points or 0), but),
                             "suite": "la derniere tour du milieu est tombee ; %s (la tour du plus haut niveau) jusqu'a %s." % (ou, but),
                             "fini": "ATTAQUES FINIES : la derniere tour du milieu est tombee (%s points)." % fmt(self.points or 0)}[temps])
            if armee is not self.armee and self.manque:   # l'autre armee n'attend peut-etre pas les memes soldats
                self.manque, self.pause_attaques = None, 0
                self._dire("soldats", None)
            if armee is not self.armee:
                self.defaites = 0
            self._dire("voie", None)
        self.voie, self.armee, self.temps = voie, armee, temps
        return voie is not None

    def _zones_a_lire(self, vise):
        """Zones de carte (13 x 13) ou chercher la tour, dans l'ordre : sa voie d'abord, en partant de la derniere tour connue de
        la voie (ou du camp) vers l'adversaire, puis l'autre sens, puis les autres lignes."""
        voie = self.voie
        ids = TOURS_VOIE[self.faction][voie]
        sens = -1 if self.faction == 0 else 1
        connues = [(abs(i - vise), self.tours_vues[i]) for i in ids if i in self.tours_vues]
        x0 = min(connues)[1][0] if connues else self.camp["x"]
        y1, y2 = LIGNES_VOIE[voie]
        rangs = [y for y in range(0, HAUTEUR_CARTE, 13)]
        siens = [y for y in rangs if y1 <= y <= y2]
        zones = []
        for ys, largeur in ((siens, LARGEUR_CARTE), ([y for y in rangs if y not in siens], LARGEUR_CARTE)):
            for s in (sens, -sens):
                for pas in range(0, largeur, 13):
                    x = x0 + s * pas - 6
                    if x >= 0 and not (s == -sens and pas == 0):
                        zones += [(x, y) for y in ys]
        return zones

    async def _chercher_tour(self, vise):
        """Position de la tour `vise`, lue sur la carte (quelques zones par passage) -> [x, y] ou None (suite au passage d'apres)."""
        if vise in self.tours_vues:
            return self.tours_vues[vise]
        if not self.a_lire or self.a_lire[0] != vise:
            self.a_lire = [vise, self._zones_a_lire(vise)]
            self._noter("recherche de la tour sur la carte (voie : %s)." % self.voie)
        zones = self.a_lire[1]
        for _ in range(ZONES_PAR_PASSAGE // ZONES_PAR_LOT):
            lot, zones[:ZONES_PAR_LOT] = zones[:ZONES_PAR_LOT], []
            if not lot:
                self.a_lire = None
                self.pause_attaques = self.horloge() + 900
                self._dire("tour", "tour introuvable sur la carte ; nouvelle recherche dans 15 min.")
                return None
            for x, y in lot[:-1]:
                await self.jeu.envoyer("gaa", {"KID": KID, "AX1": x, "AY1": y, "AX2": x + 12, "AY2": y + 12})
            x, y = lot[-1]
            rep = await self._demander_suite("gaa", {"KID": KID, "AX1": x, "AY1": y, "AX2": x + 12, "AY2": y + 12}, len(lot))
            if not rep:
                zones[:0] = lot                           # pas de reponse : relues plus tard, de moins en moins souvent (26/12)
                self.carte_ratee += 1
                attente = (5, 30, 60, 120, 300)[min(self.carte_ratee, 5) - 1]
                self.pause_attaques = self.horloge() + attente
                if self.carte_ratee > 1:
                    self._dire("tour", "le jeu ne donne pas la carte ; le bot reessaie tout seul.")
                return None
            self.carte_ratee = 0
            for d in rep:
                for e in (d.get("AI") or []) if d.get("KID") == KID else []:
                    if isinstance(e, list) and len(e) >= 10 and e[0] == TYPE_TOUR and entier(e[9]) is not None:
                        self.tours_vues[e[9]] = [e[1], e[2]]
            if vise in self.tours_vues:
                self.a_lire = None
                self._dire("tour", None)
                self._sauver()
                return self.tours_vues[vise]
            if self._arret_demande():
                return None
        return None

    async def _demander_suite(self, cmd, donnees, nb):
        """Envoie la derniere demande d'un lot et attend `nb` reponses -> contenus lus (liste vide si aucune)."""
        self.partage.signe_de_vie()
        await self.jeu.envoyer(cmd, donnees)
        res = []
        for i in range(nb):
            rep = await self.jeu.attendre(cmd, 10 if i == 0 else 4)
            if not rep:
                break
            d = self._json(rep)
            if d is not None:
                res.append(d)
        return res

    # ---------------------------------------------------------------- les attaques
    def _cle_extra(self, pos, niveau):
        return "%d%s" % (pos, "h" if niveau >= evenements.NIVEAU_LEGENDAIRE else "b")

    def _extra(self, cle):
        """% de soldats en plus a essayer (comme les Corbeaux de sang : le jeu refuse, code 313, ce qui est de trop). Commandant
        jamais vu : on part de ce que le jeu a accepte pour un autre."""
        if cle not in self.extras:
            autres = [v[0] for k, v in self.extras.items() if k[-1] == cle[-1] and v[0] > 0]
            return max(autres) if autres else evenements.EXTRA_PAS
        bas, haut = self.extras[cle]
        if haut is None:
            return min(evenements.EXTRA_MAX, bas + evenements.EXTRA_PAS)
        return bas if haut - bas <= evenements.EXTRA_PRECISION else math.floor((bas + haut) / 2)

    def _noter_extra(self, cle, essai, accepte):
        bas, haut = self.extras.get(cle, [0, None])
        if accepte:
            bas = max(bas, essai)
            haut = None if haut is not None and haut <= bas else haut
        else:
            haut = essai if haut is None else min(haut, essai)
            if bas >= haut:
                bas = max(0, haut - evenements.EXTRA_PAS)
        self.extras[cle] = [bas, haut]

    def _libres(self):
        t, gardes = self.horloge(), self.partage.gardes_par_les_autres(self.NOM_MODULE)
        return [p for p in self.cfg["commandants"] if p not in self.absents and p not in gardes and self.partage.libre_a.get(p, 0) <= t]

    def _attaques_possibles(self):
        a = self.cfg["attaque"]
        if not a["actif"] or self.attaques_arretees or self.partage.limite_atteinte():
            return False
        return self.max_attaques is None or self.nb_attaques < self.max_attaques

    async def _attaquer(self):
        """Une attaque au plus -> secondes avant de repasser (attaques)."""
        t = self.horloge()
        if not self._attaques_possibles() or not self._suivre_plan():
            return 60
        if t < self.pause_attaques:
            return self.pause_attaques - t
        libres = self._libres()
        if not libres:
            retours = [self.partage.libre_a.get(p, 0) - t for p in self.cfg["commandants"] if p not in self.absents]
            return max(1, min([r for r in retours if r > 0] or [5]))
        vise = self._tour_visee()
        if vise is None:
            self._dire("voie", "aucune tour attaquable sur cette voie (%s) pour l'instant ; le bot regarde de nouveau toutes les 2 min."
                       % self.voie)
            return LIRE_EVENEMENT
        self._dire("voie", None)
        ou = await self._chercher_tour(vise)
        if ou is None:
            return 1
        attente = self.partage.dernier_envoi + tours.DELAI_MIN_ATTAQUES - self.horloge()
        if attente > 0:
            return attente
        if self._arret_demande():
            return 2
        if self.partage.place_a_laisser(self.NOM_MODULE, self.horloge()):
            return 1                                      # 27/12 : une forteresse s'ouvre dans quelques secondes : elle part d'abord
        if not await self._lire_ecurie():
            self.pause_attaques = self.horloge() + 60
            return 60
        pos = libres[0]
        rep = await self._demander("aci", {"SX": self.camp["x"], "SY": self.camp["y"], "TX": ou[0], "TY": ou[1], "KID": KID}, delai=15)
        aci = self._json(rep)
        tour = ((aci or {}).get("gaa") or {}).get("AI")
        if not isinstance(tour, list) or len(tour) < 10 or tour[0] != TYPE_TOUR:
            return await self._refus("le jeu ne donne pas les infos de la tour (%d,%d) (%s)" % (ou[0], ou[1], self._code(rep)))
        if tour[4] == 1:
            return await self._tour_tombee(vise)
        present = combat.inventaire_depuis_adi((aci.get("gui") or {}).get("I") or [])
        if present and self.camp["id"] in self.stocks:       # compte exact du moment : les armees deja rentrees y sont (pas comptees deux fois)
            self.stocks[self.camp["id"]]["soldats"] = present
            self.rentrent = {k: v for k, v in self.rentrent.items() if v[0] > self.horloge()}
        self.cible = {"id": vise, "x": ou[0], "y": ou[1], "niveau": tour[7], "reste": tour[8]}
        cle, sans_cour = self._cle_extra(pos, tour[7]), 0           # 1 : meme attaque, sans la cour ; 2 : autre chose a change depuis
        reduite = None                                    # debut : tous les soldats presents, sans attendre l'armee complete
        prudent = False                                   # pas assez de soldats pour essayer plus que la place connue : on s'en tient a elle
        refusee, envois = None, 0                         # vague par vague : attaque que le jeu vient de refuser (jamais renvoyee telle quelle)
        for _ in range(4 * evenements.ESSAIS_TROP):
            if envois >= evenements.ESSAIS_TROP:
                break
            sur = self.extras.get(cle, [0])[0]
            essai = sur if prudent or en_vagues(self.armee) else self._extra(cle)      # vague par vague : rien n'est essaye en plus
            try:
                cra, info = construire_attaque(dict(self.armee, complement=self._pain(), cheval=self._cheval()), aci, pos, tour, (self.camp["x"], self.camp["y"]), self.effets,
                                               self.types_effets, essai, sur, self.vagues_base,
                                               self.ecurie[0] if self.ecurie else None, self.presets, self.unites, self.fiches_outils,
                                               cle not in self.sans_bonus,
                                               not sans_cour and pos not in self.sans_cour,
                                               self.niveau_joueur or (self.camp or {}).get("joueur"), reduite)
            except ValueError as ex:
                self.absents.add(pos)
                self._noter("   %s : ce numero est ignore." % ex)
                return 1
            except PlusDeSoldats as ex:
                if not prudent and essai > sur:
                    prudent = True
                    continue
                if reduite is None and self._reduite_permise():
                    reduite, prudent = (self._tous(), self.mini), False
                    continue
                return self._attendre_soldats(str(ex))
            if self.simulation:
                self._noter("[SIMULATION] commandant %d -> tour (%d,%d) niveau %s : %s soldats en %d vague(s)."
                            % (pos, ou[0], ou[1], tour[7], fmt(sum(info["soldats"].values())), info["vagues"]))
                self.nb_attaques += 1
                self.partage.libre_a[pos] = self.horloge() + 120
                return 5
            if self.partage.en_pause(self.NOM_MODULE) or self.partage.limite_atteinte():
                return 2
            if (en_vagues(self.armee) or reduite) and refusee == [cra["A"], cra["RW"]] and self._trop_de_soldats(pos, tour[7], cle, essai, info, sans_cour):
                continue
            manque = tours.pieces_manquantes(self.jeu, self.partage, cra)      # 26/12
            if manque:
                self._dire("pieces", "pas assez de pieces pour attaquer : rien n'est envoye, les attaques repartent des qu'il y en a assez.")
                self.pause_attaques = self.horloge() + tours.PAUSE_SANS_PIECES
                return tours.PAUSE_SANS_PIECES
            self._dire("pieces", None)
            rep, envois, refusee = await self._demander("cra", cra, delai=15), envois + 1, [cra["A"], cra["RW"]]
            self.partage.dernier_envoi = self.horloge()
            d = T.json_ou_none(rep[2]) if rep else None
            if rep and rep[1] == 0 and isinstance(d, dict) and "AAM" in d:
                if info["cour"]:
                    self.cours_ok.add(pos)
                elif sans_cour == 1:
                    self.sans_cour.add(pos)
                    self._noter("   commandant %d : le jeu refuse les soldats de la cour ; ses attaques partent sans." % pos)
                return self._partie(pos, cle, essai if info.get("appris", info["apprend"]) else None, info, ((d["AAM"] or {}).get("M") or {}).get("TT") or 120, tour)
            if rep and rep[1] == evenements.CODE_TROP_DE_SOLDATS and self._trop_de_soldats(pos, tour[7], cle, essai, info, sans_cour):
                sans_cour = 2 if sans_cour else int(info["cour"] > 0 and pos not in self.cours_ok)
                await self._attendre_envoi()
                continue
            if rep and rep[1] == tours.CODE_COMMANDANT_PRIS:
                self.partage.libre_a[pos] = self.horloge() + tours.COMMANDANT_PRIS
                self._dire("pris-%d" % pos, "   commandant %d : le jeu dit qu'il est deja utilise ; mis de cote %s." % (pos, duree(tours.COMMANDANT_PRIS)))
                return 1
            if rep and rep[1] == tours.CODE_SANS_MONNAIE and cra.get("PTT") and not tours.sans_plumes(self.jeu):
                tours.noter_sans_plumes(self.jeu)
                if tours.sans_plumes(self.jeu):
                    return 1                              # 26/12 : aussitot avec le cheval en pieces
            self.ecurie = None                            # refus : peut-etre une ecurie amelioree entre-temps, elle sera relue
            return await self._refus("attaque du commandant %d refusee par le jeu (%s%s)"
                                     % (pos, self._code(rep), ", reponse %s" % rep[2][:120] if rep and rep[2] else ""))
        self._noter("   commandant %d : le jeu refuse encore le nombre de soldats ; nouvel essai dans 1 min." % pos)
        self.pause_attaques = self.horloge() + 60
        return 60

    def _trop_de_soldats(self, pos, niveau, cle, essai, info, sans_cour):
        """Refus 313 : retient ce qui etait de trop. -> True : un nouvel essai a un sens."""
        if en_presets(self.armee) and not info.get("reduite"):
            nouveau = cle not in self.sans_bonus
            self.sans_bonus.add(cle)
            return nouveau
        if info["cour"] and pos not in self.cours_ok and not sans_cour:
            return True                                   # d'abord la meme attaque sans la cour
        if en_vagues(self.armee):                         # une fois au plus, et seulement si le bonus a servi : jamais la meme attaque deux fois
            if not info["au_dessus"] or cle in self.sans_bonus:
                return False
            self.sans_bonus.add(cle)
            self._noter("   commandant %d : trop de soldats pour le jeu ; ses attaques suivantes partent sans compter son bonus." % pos)
            return True
        if info["apprend"]:
            self._noter_extra(cle, essai, False)
        return info["apprend"]

    def _reduite_permise(self):
        """Pas assez de soldats pour l'armee complete : attaquer quand meme avec tous ceux du camp ? Seulement au debut de l'evenement (le camp n'a
        pas encore la place pour une armee complete), quand personne n'est dehors et qu'aucun renfort n'arrive bientot au milieu."""
        t = self.horloge()
        if not seuil_debut(self.cfg["attaque"]) or self.complet or self.temps not in (None, "rubis", "debut"):
            return False
        if self.en_route or any(v[0] > t for v in self.rentrent.values()):
            return False
        return self.temps == "debut" or not t < self.fin_envoi < t + 600

    def _cheval(self):
        """Cheval choisi ; 26/12 : plus de plumes : celui en pieces, jusqu'a ce qu'il y en ait de nouveau."""
        choix = self.armee["cheval"]
        if choix == "F" and tours.sans_plumes(self.jeu):
            choix = "C"
            self._dire("plumes", "plus de plumes : cheval en pieces a la place, jusqu'a ce que tu en aies de nouveau.")
        else:
            self._dire("plumes", None)
        return choix

    async def _lire_ecurie(self):
        """Cheval en pieces : le jeu veut celui de l'ecurie du camp, son niveau est donc relu de temps en temps. -> False : camp pas lu."""
        if self._cheval() == "F":
            return True
        if self.ecurie is None or self.horloge() - self.ecurie[1] > RELIRE_ECURIE:
            if await self._ouvrir_camp() is None and self.ecurie is None:
                return False
        self._dire("ecurie", None if self.ecurie[0] else "le camp n'a pas d'ecurie : les armees partent a pied (trajets plus longs).")
        return True

    def _attendre_soldats(self, texte):
        """Pas assez de soldats (ou d'engins) au camp : on attend le prochain retour d'armee ou la recharge. Affiche seulement
        quand personne n'est en route : sinon c'est normal, tout le monde est parti attaquer."""
        t = self.horloge()
        self.manque = texte
        if not self.en_route and not self.rentrent and self.fin_envoi <= t:
            self._dire("soldats", "attaques en attente : %s." % texte)
        self.pause_attaques = min([t + (RELIRE_ARRIVEE if self.attendus else 60)] + [v[0] + 1 for v in self.rentrent.values() if v[0] > t] + ([self.fin_envoi + 1] if self.fin_envoi > t else []))
        return max(1, self.pause_attaques - t)

    async def _attendre_envoi(self):
        """Refus « trop de soldats » : le jeu veut quand meme 4 s entre deux demandes d'attaque."""
        await self.dormir(max(0, self.partage.dernier_envoi + tours.DELAI_MIN_ATTAQUES - self.horloge()))

    def _partie(self, pos, cle, essai, info, tt, tour):
        t = self.horloge()
        if essai is not None:                             # preselections : rien a apprendre
            self._noter_extra(cle, essai, True)
        self.nb_attaques += 1
        if self.temps != "debut" and not info.get("reduite"):
            self.complet = True                           # une armee complete est partie : le camp est lance
        self.refus_suite, self.manque = 0, None
        self._dire("soldats", None)
        self._dire("pris-%d" % pos, None)
        self.partage.libre_a[pos] = t + 2 * tt + 15
        self.en_route[info["lid"]] = {"pos": pos, "arrivee": t + tt, "tt": tt, "soldats": info["soldats"], "bilan": info["bilan"], "tour": tour[9], "armee": self.armee,
                                     "debut": self.temps == "debut"}
        s = (self.stocks.get(self.camp["id"]) or {}).get("soldats", {})      # partis : plus au camp (relu bientot)
        for w, q in info["soldats"].items():
            s[w] = max(0, s.get(w, 0) - q)
        self._dire("engins", "   ATTENTION : %s." % " ; ".join(list(dict.fromkeys(info["manques"]))[:3]) if info["manques"] else None)
        self._noter("ATTAQUE %d : commandant %d%s -> tour (%d,%d) niveau %s, %s soldats en %d vague(s) (par vague : %s%s), trajet %s."
                    % (self.nb_attaques, pos, " (%s)" % info["nom"] if info["nom"] else "", tour[1], tour[2], tour[7],
                       fmt(sum(info["soldats"].values())), info["vagues"], info["cotes"],
                       " ; cour %s" % fmt(info["cour"]) if info["cour"] else "", duree(tt)))
        self._sauver()
        return tours.DELAI_MIN_ATTAQUES

    async def _refus(self, texte):
        """Refus ou pas de reponse : pause de plus en plus longue, et la liste des tours attaquables est relue."""
        n = self.refus_suite = self.refus_suite + 1
        pause = PAUSES_REFUS[min(n, len(PAUSES_REFUS)) - 1]
        self.pause_attaques = self.horloge() + pause
        self._noter("   REFUS : %s ; nouvel essai dans %s." % (texte, duree(pause)))
        await self._evenement(force=True)
        return pause

    async def _tour_tombee(self, vise):
        """La tour est detruite : la liste du jeu est relue pour avoir la suivante."""
        await self._evenement(force=True)
        if vise == TOURS_VOIE[self.faction][self.voie][-1] and self._tour_visee() is None:       # la derniere : inutile d'attendre la confirmation
            self.sans_tour[self.voie] = self.horloge() - VOIE_FINIE
        if self._tour_visee() == vise:                    # le jeu n'a pas encore mis sa liste a jour
            self.pause_attaques = self.horloge() + 15
            return 15
        self._noter("la tour est tombee%s." % (" : tour suivante" if self._tour_visee() is not None else ""))
        return 1

    def _retour(self, payload):
        """Message cat : notre armee est arrivee sur la tour (M.D 1 : elle rentre) ; A = soldats restants, G = butin."""
        d = T.json_ou_none(payload)
        a = d.get("A") if isinstance(d, dict) else None
        m = a.get("M") if isinstance(a, dict) else None
        if not isinstance(m, dict) or m.get("KID") != KID or m.get("D") != 1:
            return
        chef = (a.get("UM") or {}).get("L") or {}
        e = self.en_route.pop(chef.get("ID"), None)
        if e is None:
            return
        t, tt = self.horloge(), m.get("TT") if isinstance(m.get("TT"), (int, float)) else 60
        restants = {p[0]: p[1] for p in a.get("A") or [] if isinstance(p, list) and len(p) == 2}
        rentres = sum(q for w, q in restants.items() if w in e["soldats"])
        partis = sum(e["soldats"].values())
        rubis = sum(int(g[1]) for g in a.get("G") or [] if isinstance(g, list) and len(g) == 2 and g[0] == "C2")
        self.rubis_gagnes += rubis
        self.pertes += max(0, partis - rentres)
        self.partage.libre_a[e["pos"]] = t + tt + 1
        self.rentrent[chef.get("ID")] = (t + tt, {w: q for w, q in restants.items() if w in e["soldats"]})
        self.lu_etat = min(self.lu_etat, t + tt + 1 - LIRE_ETAT)
        if self.manque:                              # attaques en attente de soldats : reprises des leur retour
            self.pause_attaques = min(self.pause_attaques, t + tt + 1)
        bilan = tours.bilan_commandant(chef)
        perdu = rentres == 0 or bool(bilan and e["bilan"] and bilan[2] > e["bilan"][2])
        self._noter("   commandant %d : tour %s, %s soldats perdus sur %s%s ; retour en %d s."
                    % (e["pos"], "PAS vaincue" if perdu else "battue", fmt(partis - rentres), fmt(partis), ", +%d rubis" % rubis if rubis else "", tt))
        self._combat(perdu, e)
        self._sauver()

    def _combat(self, perdu, e):
        if e["armee"] is not self.armee:                  # partie avec l'autre armee (rubis / points) : ne dit rien de celle-ci
            return
        self.defaites = self.defaites + 1 if perdu else 0
        if e.get("debut"):                                # battue avec ce nombre de soldats : le bot en attend plus avant de reessayer
            self.mini = max(self.mini, min(int(sum(e["soldats"].values()) * 1.5), seuil_debut(self.cfg["attaque"]))) if perdu else self.mini
        if self.defaites >= DEFAITES_MAX and not self.attaques_arretees:
            self.attaques_arretees = "%d attaques perdues de suite" % self.defaites
            self._noter("ATTAQUES ARRETEES : %d attaques perdues de suite, la tour est trop forte pour cette armee. Change la voie, les soldats "
                        "ou les engins dans la page Berimond, puis relance." % self.defaites)

    def _armees_perdues(self):
        """Une armee dont le jeu n'annonce jamais le retour a ete detruite (ou le message a ete perdu pendant une coupure)."""
        t = self.horloge()
        for lid, e in list(self.en_route.items()):
            if t > e["arrivee"] + 60:
                del self.en_route[lid]
                if e.get("reprise"):                      # 29/12 : message sans doute perdu dans la coupure : pas une defaite
                    self.lu_etat = float("-inf")
                    self._noter("   commandant %d : combat pas vu a cause de la relance ; le camp est relu." % e["pos"])
                    continue
                self.pertes += sum(e["soldats"].values())
                self.lu_etat = float("-inf")
                self._noter("   commandant %d : pas de retour annonce, l'armee est sans doute perdue (%s soldats)." % (e["pos"], fmt(sum(e["soldats"].values()))))
                self._combat(True, e)

    # ---------------------------------------------------------------- lanceur commun
    def commandants_gardes(self):
        """Commandants que les autres modules ne prennent pas pendant que Berimond attaque."""
        if self.fini or self.attend or not self.cfg["attaque"]["actif"] or self.attaques_arretees or self.temps == "fini":
            return set()
        return set(self.cfg["commandants"])

    def progres(self):
        """Pour l'interface (bot_etat.json) : sans rien demander au jeu."""
        t = self.horloge()
        ici, dehors = self._soldats_camp() if self.camp and self.stocks else (None, 0)
        c, a = self.cfg["camp"], self.cfg["attaque"]
        debut = {"soldats": sum(self._compter(self._tous())), "vise": seuil_debut(a)} if self.temps == "debut" and ici is not None else None
        return {"attend": self.attend, "debut": debut, "pain": bool(self.faim), "etape_camp": self.etape_camp, "temps": self.temps, "objectif": (objectif(a) or {}).get("points") if a["actif"] else None, "attaques": self.nb_attaques, "rubis": self.rubis_gagnes, "points": self.points, "pertes": self.pertes, "tour": self.cible,
                "voie": (self.voie or a.get("voie")) if a["actif"] else None, "soldats": ici, "dehors": dehors,
                "fin": max(0, self.fin - t) if self.fin else None, "envoi": max(0, self.fin_envoi - t), "travaux": self.travaux,
                "camp_pret": self.camp_pret, "attente_camp": (self.besoin or {}).get("texte") if c["actif"] and not self.travaux else None,
                "depense": self.depense, "rubis_max": c.get("rubis_max", 0) if c["actif"] else 0,
                "pause": self.attaques_arretees or self.dits.get("soldats") or self.dits.get("recharge") or self.dits.get("voie")}

    async def cycle(self):
        try:
            return await self._passage()
        except ArretModule:
            self.fini = True
            raise

    async def _passage(self):
        if self.partage.en_pause(self.NOM_MODULE):
            return 2
        if not await self._evenement():
            return LIRE_EVENEMENT if self.attend else 30
        if self.fin is not None and self.fin <= self.horloge():
            raise ArretModule("La Bataille de Berimond est finie : le module Berimond s'arrete (les autres modules continuent).")
        if self.camp is None:
            attente = await self._rejoindre()
            if attente:
                return attente
        rel = getattr(self.jeu, "relever", None)
        if rel is not None:
            await rel()                              # retours d'armees deja recus : lus avant de croire une armee perdue
        self._armees_perdues()
        if not await self._lire_etat():
            return 15
        await self._recharger()
        attente = await self._attaquer()
        await self._recruter()
        if self._camp_a_faire() and not self._arret_demande():
            await self._construire_camp()
        t = self.horloge()
        prochains = [attente, self.lu_etat + (RELIRE_ARRIVEE if self.attendus and self.fin_envoi <= t else LIRE_ETAT) - t, 60]
        if self.lu_etat < self.arrivee:                   # un envoi arrive : ses soldats sont comptes tout de suite
            prochains.append(self.arrivee - t)
        if self.cfg["camp"]["actif"]:
            prochains.append(self.prochain_camp - t)
        return max(0.5, min(prochains))

    async def preparer(self):
        await self._evenement(force=True)
        if self.attend:                                       # deja dit
            return
        reste = "" if self.fin is None else " : fin dans %s" % (
            "%d j %d h" % (self._reste_fin() // 86400, self._reste_fin() % 86400 // 3600) if self._reste_fin() >= 86400 else duree(self._reste_fin()))
        self._noter("BERIMOND%s ; %s%s." % (reste, "camp en (%d,%d)" % (self.camp["x"], self.camp["y"]) if self.camp else "pas encore de camp",
                                            ", %s points" % fmt(self.points) if isinstance(self.points, int) else ""))

    def _reste_fin(self):
        return max(0, int(self.fin - self.horloge()))


async def lire_notre_camp(jeu):
    """Notre camp a Berimond {"id","x","y"} (liste des chateaux du compte : reponse jaa a jca), ou None."""
    await jeu.vider()
    await jeu.envoyer("jca", {"CID": -1, "KID": 0})
    rep = await jeu.attendre("jaa", 15)
    d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
    try:
        # [royaume, id, x, y, type] ; celui de Berimond est dans une liste de plus : [[10, id, x, y]] (capture du 22/12)
        lignes = [y for x in d["gca"]["O"]["AP"] if isinstance(x, list) for y in (x if x and isinstance(x[0], list) else [x])]
        e = next(x for x in lignes if len(x) >= 4 and x[0] == KID)
        o = d["gca"]["O"]
        return {"id": int(e[1]), "x": int(e[2]), "y": int(e[3]), "joueur": o["L"] + (entier(o.get("LL")) or 0) if entier(o.get("L")) is not None else None}
    except (KeyError, TypeError, ValueError, StopIteration):
        return None


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "berimond"
LANCEUR_ETIQUETTE = "BERIMOND"
LANCEUR_CLE = ModuleBerimond.NOM_MODULE
LANCEUR_PRIORITE = 5           # apres la defense, les evenements et les forteresses ; avant les tours


def config_module(tout):
    """Rubrique berimond -> configuration du module (ArretModule si elle manque ou est incomplete)."""
    c = tout.get(RUBRIQUE) if isinstance(tout, dict) else None
    if pain_a_choisir(c):
        raise ArretModule("Module Berimond : choisis les soldats pain du depart (page Berimond, partie Recharge), enregistre, puis relance. Le camp n'a "
                          "pas d'hydromel avant la premiere tour du milieu.")
    if not config_valide(c):
        raise ArretModule("Module Berimond : reglages incomplets. Regle-le dans l'interface (page Berimond), puis relance.")
    cfg = json.loads(json.dumps(c))
    cfg["commandants"] = list(cfg["attaque"].get("commandants") or []) if cfg["attaque"]["actif"] else []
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


def _avec_presets(cfg):
    return cfg["attaque"]["actif"] and any(en_presets(a) for _, a in armees(cfg["attaque"]))


def lanceur_ressources(cfg, sortie=print):
    res = {"effets": tours.charger_effets(sortie), "types_effets": evenements.charger_types_effets(), "cat": catalogue(),
           "unites": None, "fiches_outils": None}
    if _avec_presets(cfg):
        res["fiches_outils"] = tours.charger_fiches_outils(sortie)
        if os.path.exists(tours.FICHIER_ITEMS):
            res["unites"] = combat.charger_unites(tours.FICHIER_ITEMS)
    return res


def verifier_presets(cfg, presets):
    """Arret clair si une preselection choisie n'existe pas sur le compte ou n'a aucun soldat. -> lignes a afficher."""
    if presets is None:
        raise ArretModule("Je n'ai pas pu lire tes preselections (le jeu n'a pas repondu) : relance le module Berimond.")
    dispo, lignes = ", ".join("%d (%s)" % (i + 1, presets[i]["nom"]) for i in sorted(presets)) or "aucune", []
    for nom, a in armees(cfg["attaque"]):
        if not en_presets(a):
            continue
        for i, num in enumerate(a["presets"][:min(a["vagues_presets"] or 4, 4)]):
            ou = "armee %s, vague %d" % (nom, i + 1) if nom else "vague %d" % (i + 1)
            fiche = presets.get(num - 1)
            if fiche is None:
                raise ArretModule("Berimond (%s) : la preselection numero %d n'existe pas ou n'est pas debloquee sur ce compte. Preselections "
                                  "disponibles : %s. Change-la dans la page Berimond." % (ou, num, dispo))
            if not combat.cotes_de_preselection(fiche["groupes"]):
                raise ArretModule("Berimond (%s) : la preselection numero %d (%s) n'a aucun soldat. Remplis-la dans le jeu ou choisis-en une autre."
                                  % (ou, num, fiche["nom"]))
            lignes.append("%s : preselection %d (%s)" % (ou, num, fiche["nom"]))
    return lignes


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    source = None
    if cfg["recharge"]["actif"]:
        chateaux = await tours.lire_chateaux(jeu, sortie)
        if not chateaux:
            raise ArretModule("Je n'ai pas pu lire la liste de tes chateaux : relance le module Berimond.")
        tours.noter_chateaux(chateaux)
        source, message = tours.chateau_depart(chateaux, 0, cfg["recharge"]["depart"], "Berimond")
        if message:
            sortie(message)
        sortie("CHATEAU QUI ENVOIE LES SOLDATS : %s" % tours.nom_chateau(source))
    presets = None
    if _avec_presets(cfg):
        presets = await tours.lire_presets(jeu, sortie)
        for ligne in verifier_presets(cfg, presets):
            sortie("  " + ligne)
    camp = await lire_notre_camp(jeu)
    module = ModuleBerimond(jeu, cfg, source, camp, partage=partage, sortie=sortie, simulation=args.simulation, effets=ressources["effets"],
                            types_effets=ressources["types_effets"], cat=ressources["cat"], vagues_base=cfg["vagues_base"],
                            presets=presets, unites=ressources["unites"], fiches_outils=ressources["fiches_outils"])
    partage.reservations[LANCEUR_CLE] = module.commandants_gardes
    await module.preparer()
    return module
