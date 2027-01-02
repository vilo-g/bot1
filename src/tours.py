#!/usr/bin/env python3
"""
tours.py : module d'attaque des TOURS.

Lancement : outils\\lancer_bot_tours.bat   (ou : py src\\tours.py)

Au PREMIER lancement, un assistant pose les questions de configuration (enregistrees dans config.json, rubrique
"tours") ; ensuite la configuration est reprise (Entree) ou refaite (N, ou option --reconfigurer).

Questions : 1) commandants (ex. 1;3;4;6)   2) preselections (P) ou remplissage automatique (R)
            3) preselection de chaque vague  OU  cotes F / FF / A / AF / AFF   4) echelles en bois (remplissage auto)
            5) soldat (unite 216 pour l'instant)   6) cheval : C pieces / F plumes / CF (pieces puis plumes a partir
            d'une distance)   7) royaumes a attaquer (ex. 3 ou 1;3 ou 0;2;3)   8) rayon de recherche.

Les chateaux (avant-postes) de depart sont lus automatiquement sur le compte pour chaque royaume (le serveur envoie
leur liste) : plus aucune coordonnee a taper ; au vert, l'avant-poste de depart se choisit dans l'interface (sinon :
chateau principal). Le bot se connecte (session.py), scanne les tours libres autour du
chateau de chaque royaume choisi, et attaque TOUJOURS la tour libre la plus proche, tous royaumes confondus, avec
le premier commandant libre (les commandants sont partages entre les royaumes). Il se deconnecte proprement a
l'arret (Ctrl+C).
Options utiles : --simulation (ne rien envoyer), --max-attaques N, --duree 3h (s'arrete et se deconnecte apres 3 h), --reconfigurer, --apprendre-cheval C|F.
"""
import argparse
import asyncio
import copy
import json
import math
import os
import re
import sys
import time
import unicodedata

RACINE = os.environ.get("GGE_DOSSIER") or os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))      # un dossier par compte (comptes.py)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")), "outils"))
import cases            # noqa: E402
import combat           # noqa: E402
import test_envoi as T  # noqa: E402
import vente            # noqa: E402

CONFIG = os.path.join(RACINE, "config.json")
DOSSIER_CAPTURES = os.path.join(RACINE, "captures")
FICHIER_ITEMS = os.environ.get("GGE_ITEMS") or os.path.join(DOSSIER_CAPTURES, "items.json")
FICHIER_CHEVAUX = os.path.join(DOSSIER_CAPTURES, "chevaux.json")
FICHIER_JOURNAL = os.path.join(DOSSIER_CAPTURES, "journal_tours.txt")


def dans_le_bot(chemin):
    """Chemin dans le dossier du bot ?"""
    try:
        c, r = os.path.normcase(os.path.abspath(chemin)), os.path.normcase(RACINE)
        return c == r or c.startswith(r + os.sep)
    except (TypeError, ValueError):
        return False


def texte_ecriture_refusee(e, console=False):
    """18/12 : sur un PC, Windows ("Dossiers controles" de Securite Windows, dossier du bot dans Documents / OneDrive)
    empechait python de CREER un fichier dans captures ; Python l'affiche "[Errno 2] No such file or directory". Message
    clair a la place (None si ce n'est pas ce cas). console : texte sans accents."""
    nom = getattr(e, "filename", None)
    if not isinstance(e, (FileNotFoundError, PermissionError)) or not isinstance(nom, str) or not dans_le_bot(nom):
        return None
    fichier = os.path.relpath(nom, RACINE)
    if console:
        return ("ATTENTION : Windows empeche le bot de creer des fichiers dans son dossier (%s). En general c'est la protection "
                "\"Dossiers controles\" de Securite Windows, parce que le dossier du bot est dans Documents ou OneDrive. Le plus "
                "simple : deplace le dossier du bot hors de Documents et de OneDrive (par exemple C:\\bot) et relance. Sinon : "
                "Securite Windows > Protection contre les virus et menaces > Gerer la protection contre les ransomwares > "
                "Autoriser une application via l'acces controle aux dossiers > ajoute %s" % (fichier, sys.executable))
    return ("Windows empêche le bot de créer des fichiers dans son dossier (%s). En général c'est la protection « Dossiers "
            "contrôlés » de Sécurité Windows, parce que le dossier du bot est dans Documents ou OneDrive. Le plus simple : "
            "déplace le dossier du bot hors de Documents et de OneDrive (par exemple C:\\bot) et relance l'interface. Sinon : "
            "Sécurité Windows → Protection contre les virus et menaces → Gérer la protection contre les ransomwares → Autoriser "
            "une application via l'accès contrôlé aux dossiers → ajoute %s" % (fichier, sys.executable))


def test_ecriture():
    """Le bot peut-il creer un fichier dans captures ? None si oui, sinon le message (console) a afficher."""
    essai = os.path.join(DOSSIER_CAPTURES, ".essai_ecriture")
    try:
        os.makedirs(DOSSIER_CAPTURES, exist_ok=True)
        with open(essai, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(essai)
        return None
    except OSError as e:
        return texte_ecriture_refusee(e, console=True) or "ATTENTION : le bot ne peut pas ecrire dans %s (%s)." % (
            DOSSIER_CAPTURES, e)

ID_SOLDAT = 216                 # unite par defaut (Valkyrie pisteuse, du plus haut niveau en stock au plus bas)
# Unites proposees pour les tours : (numero dans le jeu, nom, type, vitesse, attaque) ; numeros trouves dans items.json et dans le
# stock du chateau (adi). Images : src/images/unites/<numero>.png. Plusieurs unites : la 1re d'abord, completee par la suivante.
# Soldats a niveaux (NIVEAUX_UNITES) : le numero de la liste est celui du niveau 10 (vitesse et attaque de ce niveau).
UNITES_TOURS = (
    (216, "Valkyrie pisteuse", "distance", 34, 310),
    (215, "Vierge a bouclier", "corps a corps", 34, 325),
    (545, "Gardien ecaille-lige", "corps a corps", 54, 500),          # 27/12 : ces 6 soldats, demande du joueur
    (556, "Tireur de la dure ecaille", "distance", 54, 480),
    (534, "Berserker souffle-flammes", "corps a corps", 40, 440),
    (523, "Archer aile de verre", "distance", 40, 420),
    (483, "Damoiselle perdue", "corps a corps", 34, 390),
    (484, "Pisteuse esseulee", "distance", 34, 372),
    (2069, "Guerrier a arc court relique", "distance", 30, 200),
    (2029, "Guerrier a hache relique", "corps a corps", 30, 214),
    (6, "Frondeur veteran", "distance", 28, 139),
    (35, "Lanceur de kunai renegat", "distance", 50, 148),
    (10, "Horreur mortelle veteran", "distance", 30, 175),
    (9, "Horreur demoniaque veteran", "corps a corps", 30, 200),
    # 31/12 : 18 soldats choisis par le joueur (les autres soldats d'attaque du jeu : refuses, ne pas les reproposer)
    (494, "Guerrier de Noel", "corps a corps", 34, 390),
    (495, "Archer de Noel", "distance", 34, 372),
    (498, "Guerrier festif", "corps a corps", 34, 390),
    (499, "Archer festif", "distance", 34, 372),
    (485, "Guerrier amazonien glaciaire", "corps a corps", 34, 390),
    (486, "Archer amazonien glacial", "distance", 34, 372),
    (479, "Ecraseur de chopes", "corps a corps", 34, 390),
    (480, "Fut tireur d'elite", "distance", 34, 372),
    (15, "Pirate des fruits", "corps a corps", 34, 390),
    (358, "Chasseresse estivale", "distance", 34, 372),
    (288, "Championne de Paques", "corps a corps", 34, 390),
    (299, "Valkyrie pisteuse de Paques", "distance", 34, 372),
    (477, "Protecteur de canne en sucre", "corps a corps", 34, 325),
    (478, "Sniper en pain d'epices", "distance", 34, 310),
    (714, "Horreur demoniaque", "corps a corps", 28, 185),
    (715, "Horreur mortelle", "distance", 28, 162),
    (725, "Garde du Khan", "corps a corps", 28, 175),
    (5, "Sabreur veteran", "corps a corps", 28, 149),
)
IDS_UNITES_TOURS = tuple(u[0] for u in UNITES_TOURS)
# Soldats rapides (27/12) : proposes seulement aux forteresses, en case par case (le remplissage automatique les prend deja tout seul)
UNITES_RAPIDES = (
    (277, "Loup feroce", "corps a corps", 100, 97),
)
IDS_UNITES_FORTERESSES = tuple(u[0] for u in UNITES_RAPIDES) + IDS_UNITES_TOURS
# Soldats a niveaux (demande du 17/11) : numeros de chaque niveau dans items.json (champ type), du PLUS HAUT au plus bas. Choisir
# l'unite = l'attaque part avec le plus haut niveau en stock, completee par le niveau en dessous, etc. ; quand plus aucun niveau
# n'est en stock, c'est comme pour les autres unites (unite suivante choisie, sinon cote incomplet).
NIVEAUX_UNITES = {
    216: (508, 216, 214, 213, 212, 211, 210, 209, 208, 207, 206, 205),     # MeadRanger : niveau 11 (gloire), 10 ... 0
    215: (1270, 215, 204, 203, 202, 201, 200, 199, 198, 197, 196, 195),    # MeadShieldMaiden : niveau 11 (31/12), 10 ... 0
    2069: (2069, 2068, 2067, 2066, 2065, 2064, 2063, 2062, 2061, 2060, 149),   # RelicShortBow : niveau 10 ... 0
    2029: (2029, 2028, 2027, 2026, 2025, 2024, 2023, 2022, 2021, 2020, 148),   # RelicAxe : niveau 10 ... 0
    545: tuple(range(545, 534, -1)),                                       # ScaleBoundGuardian : niveau 10 ... 0
    556: (507,) + tuple(range(556, 545, -1)),                              # ScaleShardMarksman : niveau 11, 10 ... 0
    534: tuple(range(534, 523, -1)),                                       # FlameBreathBerserker : niveau 10 ... 0
    523: tuple(range(523, 512, -1)),                                       # GlassWingArcher : niveau 10 ... 0
}
# Meme soldat (meme nom dans le jeu) sous plusieurs numeros, sans niveau : du plus fort au plus faible, utilises de la meme facon.
VERSIONS_UNITES = {483: (483, 502, 472), 484: (484, 503, 473), 277: (277, 49)}
NB_SOLDATS_MAX = 4              # unites choisies au plus par royaume (2 au plus par flanc dans une vague, cases du jeu)
ID_ECHELLE = 614                # echelle en bois (valide dans une attaque reelle)
NB_ECHELLES = 10                # sur la 1re vague de chaque cote choisi
NB_VAGUES_BASE = 4              # vagues debloquees pour ce compte (+ vagues supplementaires du commandant)
NB_COMMANDANTS_MAX = 50         # 35 commandants, jusqu'a 50 avec une recherche du jeu (18/12) ; pas debloques : commandants_verrouilles
NB_PRESELECTIONS_MAX = 30       # preselections du jeu : numeros 1 a 30
NB_PRESELECTIONS_DEMANDEES = 4  # on demande la preselection des vagues 1 a 4 ; la 4e sert pour les suivantes
CHAMPS_CHEVAL = ("HBW", "PTT")  # champs du paquet cra qui dependent du cheval (jeu : HBW = ..., PTT = ...)
ROYAUMES = {0: "vert", 1: "sables", 2: "glacier", 3: "feu"}
ATTENTE_LIMITE = 30              # s : limite d'attaques du jour atteinte, un module d'attaque repasse voir si le jour a change
DELAI_MIN_ATTAQUES = 4.2         # le serveur ignore une attaque partie moins de 4 s apres la precedente (+ 0,2 s de marge)
ECHECS_MAX = 3                  # refus consecutifs du serveur avant arret du module
ZONES_RATEES_MAX = 3            # relectures de la carte sans reponse de suite avant une pause (et un message)
PAUSE_ZONES_RATEES = 30
REPRENDRE_ZONE = 600            # secondes avant de redemander une zone restee sans reponse (26/12 ; avant : jamais redemandee)
RELIRE_TOURS = 60               # secondes : une zone deja lue est relue (si un commandant est libre) apres ce delai -> tour accelere vue
ZONES_RELUES_PAR_PASSAGE = 3    # zones relues au plus par passage (les plus proches du chateau d'abord) : jamais long
# 27/12 : passages juste a temps (avant : 3 a 5 s fixes entre deux, meme si un commandant etait deja rentre)
PREPARER = 2                    # s : un passage commence ce temps avant le prochain envoi permis (cible relue, infos demandees)
ENTRE_PASSAGES = 0.5            # s laissees aux autres modules entre deux passages, au moins
RELIRE_ECART = 8                # s entre deux relectures des zones proches, au moins : pas plus de demandes au jeu qu'avant ...
RELIRE_CALME = 3                # ... et seulement si personne ne repart d'ici la, sauf si la derniere date de RELIRE_TOURS s
VERIFS_MAX_PAR_PASSAGE = 10     # tours verifiees (relues) au plus par passage : au-dela, pause courte et message (jamais de boucle sans fin)
LARGEUR_CRAN = 13              # cases : la carte est lue par couronnes de cette largeur autour du chateau (= une zone gaa)
LOT_ZONES = 8                  # zones de carte demandees d'un coup, sans attendre chaque reponse (le jeu en demande 8 a 12 a la fois)
SANS_INFO_PAUSES = (60, 300, 900, 1800)   # cible dont le jeu ne donne pas les infos : laissee de cote 1 min, 5, 15, puis 30 min
# Deplacement accelere (option "deplacement_accelere" du module tours) : effet global +50 % de vitesse, 2500 rubis, une fois par
# jour (il s'arrete a 8h30). usg -> {"SGE": [effets achetables]} ; achat agb {"GEID": 2} -> code 440 + prix (CC2T) -> confirmation
# agb {"cmdID": "agb", "GEID": 2, "CC2T": prix} -> code 0 (capture du 11/11)
# Deja achete (03/12) : le jeu envoie bie {"GE": [effets boostes]} (connexion, achat a la main ou par le bot, 8h29 : GE vide) ;
# et la demande de prix agb {"GEID": 2} repond code 1 quand il est deja actif (journaux du 28/11 au 03/12 : achat a la main).
# Dans les deux cas : plus rien a faire jusqu'a 8h30 (ni prix redemande toutes les 5 min).
EFFET_DEPLACEMENT = 2
PRIX_DEPLACEMENT_MAX = 2500
VERIF_DEPLACEMENT = 300           # verification toutes les 5 min tant qu'il n'est pas achete
RESET_DEPLACEMENT = (8, 30)       # heure locale de fin de l'effet (nouvelle journee d'achat)

# Vente automatique de l'equipement (option "vente_equipement" du module tours, 09/12). Code du jeu (Game.bundle.js) :
#   gei {} -> {"I": [objet, ...]} : l'inventaire (les objets portes par les commandants n'y sont pas) ; objet = [0 id,
#   1 emplacement (6 = heros), 2 type de commandant, 3 rarete, 4 image, 5 bonus, 6 id unique, 7 ensemble, 8 amelioration,
#   9 duree, 10 gemme (-1 = aucune), 11 type (1 = unique, 3 = relique)]
#   rarete (BasicEquipmentVO.parseRarityID) : 1/11 commun, 2/12 rare, 3/13 epique, 4/14 legendaire, 5 relique, autre unique
#   heros (emplacement 6, EquipmentConst de ggs.dll) : 10 unique, 11 commun, 12 rare, 13 epique, 14 legendaire, 15 relique
#   (affiche relique par le jeu) ; un heros de commandant ou de bailli se vend comme une piece (11/12, option "vente_heros")
#   seq {"EID": id, "LID": -1, "EX": 0, "LFID": -1} : vend un objet de l'inventaire -> {"gli", "gcu" (pieces), "esl"}
RARETES_EQUIPEMENT = ("relique", "unique", "legendaire", "epique", "rare", "commun")     # l'ordre des cases du jeu
NOMS_RARETES = {"relique": "relique", "unique": "unique", "legendaire": "legendaire", "epique": "epique", "rare": "rare",
                "commun": "commun"}
# 24/12 : vendu quand l'inventaire est presque plein (vente.py), par lots : les attaques passent entre deux
VENTE_INTERVALLE = 600          # presque plein mais rien a vendre, ou refus du jeu : nouvel essai 10 min apres
VENTE_PAUSE = 0.5               # secondes entre deux ventes
VENTE_LOT = 15                  # ventes par passage
VENTE_SUITE = 30                # secondes avant le lot suivant
VENTE_RELIRE = 3600             # place libre redemandee au jeu une fois par heure (une annonce peut se perdre)
# 27/12 : un lot prend 15 a 20 s sans aucune attaque : seulement quand personne ne repart bientot
VENTE_CALME = 5                 # s sans depart prevu pour commencer un lot (il s'arrete des qu'un commandant doit repartir) ...
VENTE_PATIENCE = 120            # ... ou, si ce moment ne vient pas en 2 min, VENTE_PRESSEE objets quand meme (plein : butin perdu)
VENTE_PRESSEE = 3
VENTE_DUREE = 1.2               # s pour vendre un objet


def rarete_equipement(e):
    """Objet de l'inventaire (gei) -> rarete, comme le jeu ; type 3 = relique."""
    if len(e) >= 12 and e[11] == 3:
        return "relique"
    return {1: "commun", 11: "commun", 2: "rare", 12: "rare", 3: "epique", 13: "epique", 4: "legendaire", 14: "legendaire",
            5: "relique", 15: "relique"}.get(e[3] if len(e) > 3 else None, "unique")


def est_heros(e):
    """Heros (de commandant ou de bailli) : emplacement 6."""
    return isinstance(e, list) and len(e) > 1 and e[1] == 6


def vendre_heros(cfg):
    """11/12 : les heros des raretes cochees sont vendus aussi (oui par defaut)."""
    return cfg.get("vente_heros", True) is not False


def a_vendre(e, raretes, heros=True):
    """Objet de l'inventaire a vendre ? Rarete cochee ; heros seulement si heros ; jamais un objet avec une gemme ou un
    objet ameliore."""
    if not isinstance(e, list) or len(e) < 4 or not isinstance(e[0], int) or isinstance(e[0], bool):
        return False
    if est_heros(e) and not heros:
        return False
    if vente.gemme_posee(e):                                        # 24/12 : aussi la gemme relique d'une relique
        return False
    if len(e) > 8 and isinstance(e[8], int) and e[8] > 0:           # ameliore
        return False
    return rarete_equipement(e) in raretes


CODE_PLUS_DE_PASSE = 335        # refus du jeu : plus aucun passe-temps de cette sorte (NO_TIME_SKIP_LEFT)


def stock_passes(jeu, vus, codes):
    """23/12 : passe-temps que le compte possede, d'apres le jeu (stock complet donne a la connexion, puis tenu a jour) ;
    `vus` {code: nombre} est complete. Un passe-temps a 0 n'est pas essaye : aucune demande refusee."""
    monnaie = getattr(jeu, "monnaie", None)
    for c in codes if monnaie is not None else ():
        n = monnaie(c)
        if n is not None:
            vus[c] = n
    return vus


def noter_passe_vide(jeu, vus, code):
    """Le jeu dit qu'il n'y en a plus : 0 pour tous les modules, jusqu'a ce qu'il en annonce de nouveaux."""
    vus[code] = 0
    if isinstance(getattr(jeu, "monnaies", None), dict):
        jeu.monnaies[code] = 0


# ---- 26/12 : de quoi payer le voyage ? (plumes, pieces) : regarde avant chaque attaque
CODE_SANS_PIECES = 10           # refus du jeu : NOT_ENOUGH_CURRENCY1
CODE_SANS_RUBIS = 11            # refus du jeu : pas assez de rubis (vu le 29/12 : demande du prix du deplacement accelere)
CODE_SANS_MONNAIE = 327         # refus du jeu : NOT_ENOUGH_SPECIAL_CURRENCY (pour une attaque : les plumes)
CODE_ARMEE_IMPOSSIBLE = 90      # refus du jeu : CANT_START_NEW_ARMIES : passager (l'attaque suivante, 4 s apres, passait), la cible n'y est pour rien
PLUMES = "PTT"                  # stock de plumes du compte (Jeu.monnaies) ; une attaque en coute une
PAUSE_SANS_PIECES = 60          # s avant de regarder de nouveau s'il y a assez de pieces
PAUSES_90 = (5, 15, 30, 60)     # s avant de reessayer apres un, deux, trois... refus 90 de suite
ESSAIS_90 = 4                   # refus 90 de la MEME cible avant de la laisser de cote CIBLE_90 s
CIBLE_90 = 300


def sans_plumes(jeu):
    """True si le jeu a dit qu'il ne reste plus de plumes ; stock pas connu : False (le jeu le dira au 1er refus)."""
    n = (getattr(jeu, "monnaies", None) or {}).get(PLUMES)
    return n is not None and n <= 0


def noter_sans_plumes(jeu):
    if isinstance(getattr(jeu, "monnaies", None), dict):
        jeu.monnaies[PLUMES] = 0         # jusqu'a ce que le jeu en annonce de nouvelles (sce)


def prix_voyage(cra, nb=0, seuil=0, hausse=0.0):
    """Pieces d'une attaque, au plus : TravelConst.getAttackTravelCostC1 (sans les reductions du commandant) + le cheval en pieces."""
    n = sum(q for v in cra.get("A") or [] for c in "LMR" for g in ("U", "T") for _, q in (v.get(c) or {}).get(g) or [] if q > 0)
    n += sum(q for _, q in cra.get("RW") or [] if q > 0)
    x = n * math.log(math.hypot(cra["TX"] - cra["SX"], cra["TY"] - cra["SY"]) + 1) / math.log(2.3)
    voyage = math.ceil(0.6 * x)
    trop = math.exp(min(700.0, hausse * (nb - seuil))) - 1 if nb > seuil else 0
    cheval = math.ceil(0.2 * x) if cra.get("HBW", -1) != -1 and not cra.get("PTT") else 0
    return int(min(2147483647, trop * voyage + voyage) + cheval)


def pieces_manquantes(jeu, partage, cra):
    """-> (pieces du compte, prix) s'il n'y a pas de quoi payer cette attaque, sinon None (ou pieces pas connues)."""
    pieces = (getattr(jeu, "monnaies", None) or {}).get("C1", getattr(partage, "pieces", None))
    if pieces is None:
        return None
    jour = getattr(partage, "limite_jour", None)
    prix = prix_voyage(cra, *((jour.nb, jour.seuil, jour.hausse) if jour is not None else ()))
    return (pieces, prix) if pieces < prix else None


def chateau_ouvert(rep, cid):
    """La reponse jaa est-elle bien celle du chateau `cid` ? (gca.A = [type, x, y, identifiant, ...])"""
    d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
    try:
        return cid is not None and d["gca"]["A"][3] == cid
    except (KeyError, TypeError, IndexError):
        return False


async def ouvrir_chateau(jeu, vider, cid, kid):
    """26/12 : ouvre le chateau `cid` avant un achat (il arrive dans le chateau ouvert). -> True seulement si le jeu l'a confirme."""
    if cid is None:
        return False
    for _ in range(2):
        await vider()                          # celui du module : aucun message en attente n'est perdu
        await jeu.envoyer("jca", {"CID": cid, "KID": kid})
        if chateau_ouvert(await jeu.attendre("jaa", 10), cid):
            return True
    return False


def royaumes_attaques(partage):
    """10/12 : royaumes ou une vraie attaque est en cours (module defense). Pendant un canto programme, seuls les modules qui
    envoient des soldats sont en pause (royaumes_bloques) : recrutement, achats, materiaux et transferts continuent."""
    r = getattr(partage, "royaumes_attaques", None)
    return r if r is not None else (getattr(partage, "royaumes_bloques", None) or ())


def vente_valide(v):
    return v is None or (isinstance(v, list) and len(set(v)) == len(v) and all(r in RARETES_EQUIPEMENT for r in v))


# Vente automatique des gemmes (options "vente_gemmes" et "vente_gemmes_niveaux" du module tours, 20/12). Code du jeu :
#   ggm {} -> {"GEM": [[numero de gemme, quantite], ...], "RGEM": [[id, type, categorie, puissance, bonus, amelioration], ...]} :
#   l'inventaire (les gemmes serties sur un objet n'y sont pas) ; GEM = uniques et normales, RGEM = reliques
#   niveau d'une gemme de GEM : items.json, "gems" -> gemLevelID (0 = unique, 1 a 13 = normale)
#   sge {"GID": numero ou id, "RGEM": 1 si relique sinon 0, "LFID": -1} : vend UNE gemme, contre des pieces (une relique :
#   contre des fragments de relique)
RARETES_GEMMES = ("relique", "unique")
NIVEAUX_GEMMES = tuple(range(1, 14))
ORDRE_GEMMES = NIVEAUX_GEMMES + ("unique", "relique")     # ordre de vente : les petits niveaux d'abord


def vente_gemmes_valide(raretes, niveaux):
    """Cases cochees : listes sans doublon (None = jamais regle : rien n'est vendu)."""
    return all(v is None or (isinstance(v, list) and all(type(x) is genre and x in permis for x in v) and len(set(v)) == len(v))
               for v, genre, permis in ((raretes, str, RARETES_GEMMES), (niveaux, int, NIVEAUX_GEMMES)))


def gemmes_a_vendre(inventaire, raretes, niveaux, tables, garder=None):
    """Reponse ggm -> ([(numero ou id, sorte), ...], nombre de gemmes gardees pour leur bonus) : une entree par gemme a vendre
    (sorte : 1 a 13, "unique" ou "relique"), dans l'ordre ORDRE_GEMMES. Jamais une relique amelioree, ni une gemme absente de
    items.json (`tables` = vente.charger ; None = fichier illisible)."""
    res, gardees = [], 0
    for e in inventaire.get("GEM") or []:
        if isinstance(e, list) and len(e) >= 2 and type(e[0]) is int and type(e[1]) is int:
            niveau = tables["niveaux"].get(e[0]) if tables else None
            if niveau == 0 and "unique" in raretes and vente.garder_gemme(e[0], "unique", garder, tables):
                gardees += e[1]
            elif niveau in niveaux or (niveau == 0 and "unique" in raretes):
                res += [(e[0], niveau or "unique")] * e[1]
    for e in (inventaire.get("RGEM") or []) if "relique" in raretes else []:
        if isinstance(e, list) and len(e) >= 6 and type(e[0]) is int and e[5] == 0:
            if vente.garder_gemme(e[0], "relique", garder, tables, e[4]):
                gardees += 1
            else:
                res.append((e[0], "relique"))
    return sorted(res, key=lambda g: ORDRE_GEMMES.index(g[1])), gardees


# Achat automatique d'echelles en bois (option "achat_echelles" du module tours) : message sbp, comme l'armurier du jeu
ECHELLES_SEUIL = 3000           # en dessous, le bot en rachete dans le chateau de depart du royaume
ECHELLES_REDIRE = 3600          # « plus d'echelles » : redit au plus une fois par heure
ECHELLES_LOT = 10000            # quantite rachetee d'un coup...
ACHAT_PAR_MESSAGE = 1000        # ... par paquets de 1000 (comme l'interface du jeu)
PIECES_RESERVE = 5000000        # jamais d'achat qui ferait descendre les pieces sous 5 millions
PAQUET_ECHELLES = 28            # paquet de l'armurier "Scaling ladder" (items.json : packages)
PRIX_ECHELLE = 220              # pieces par echelle (items.json : packagePriceC1 du paquet 28)
PAUSE_ACHAT = 600               # secondes avant de reessayer un achat refuse / sans assez de pieces
COMMANDANT_REFUSE = 180         # secondes : commandant refuse 2 fois de suite (sans doute pas au chateau) laisse de cote
REFUS_MAX = 5                   # refus de suite (avec au moins 3 commandants differents) avant l'arret du module
CODE_COMMANDANT_PRIS = 256       # LORD_IS_USED (code du jeu, ggs.dll) : le commandant est deja parti (a la main, autre appareil...)
CODES_COMMANDANT_PRIS = (CODE_COMMANDANT_PRIS, 218)  # 23/12 : pour un envoi de soldats (cds), le jeu dit 218 (COMMANDER_IS_USED)
COMMANDANT_PRIS = 600            # il est alors mis de cote 10 min ; la cible, elle, reste attaquable par les autres
GAM_SUITE = 1.5             # s : la liste des mouvements est complete quand plus aucun message gam n'arrive pendant ce temps (29/12)
CIBLE_REFUSEE = (1800, 10800)   # cible ignoree par le serveur : laissee de cote 30 min, puis 3 h si elle est encore refusee
ESSAIS_PAR_PASSAGE = 8          # cibles essayees au plus par passage (une cible refusee ne bloque pas le commandant)
CODE_PAS_PRETE = 95             # abi/adi refuse alors que la carte la dit libre : un autre joueur vient de la battre, ou pas encore ouverte
CODE_TROP_DE_SOLDATS = 313      # cra refuse : trop de soldats (ici : la cour) ; le commandant repart aussitot sans cour (30/11)
COUR_REFUSEE_MAX = 3            # refus de la cour pour 3 commandants differents : cour laissee vide pour tout ce lancement
NIVEAU_REESSAI = 300            # s avant de redemander le niveau du joueur au jeu s'il ne l'a pas donne
ESSAI_RAPIDE = 3                # code 95 : nouvel essai toutes les 3 s ...
ESSAI_TRES_RAPIDE = 1           # ... et toutes les secondes pendant les 15 premieres secondes
DUREE_TRES_RAPIDE = 15
RETARDS_GARDES = 9             # retards du jeu retenus (voir retard_jeu)
RETARD_NORMAL = 0.5            # 27/12 : s apres la fin du minuteur (donne en secondes entieres) : le jeu accepte presque toujours
REPONSE_NORMALE = 1            # 27/12 : s ; une reponse de la carte plus lente a tarde a arriver, elle n'a pas ete calculee plus tard
ETAPE = 5                      # 27/12 : s d'une etape d'un module sans DUREE_ETAPE (voir Partage.depart_bientot) ...
RETENU_MAX = 120               # ... et attente au plus d'un module retenu ainsi sans arret
DIRE_REFUS = 2                 # 27/12 : s de refus avant de le dire dans le journal (un refus d'une seconde est normal)
CARTE_APRES = 15                # la carte n'est relue (prise par un autre joueur ?) qu'apres 15 s de refus, puis toutes les 30 s
OUVERTE_DEPUIS = 20             # 27/12 : ouverte depuis plus longtemps que ca d'apres la carte : relue des le 1er refus
ESSAIS_RAPIDES_MAX = 240        # ... pendant 4 min au plus, puis 1 min, 5, 15, 30 min comme les autres refus
PAUSE_GARDES = 20               # 31/12 : secondes avant de regarder de nouveau quand les soldats sont gardes pour un evenement
PAUSE_SANS_STOCK = 300          # secondes pendant lesquelles un royaume sans soldat 216 est laisse de cote
TYPES_CHATEAU = {1: "chateau", 4: "avant-poste", 12: "avant-poste"}   # types vus dans la liste des chateaux du compte (autres : "type N")
TYPES_PRINCIPAUX = (1, 12)      # chateau principal (grand empire) / chateau d'un royaume
TYPE_AVANT_POSTE = 4            # avant-poste du grand empire (vert)
AVANT_POSTES = (1, 2, 3)        # numerotes par ordre de creation (identifiant)
DEPARTS_VERT = ("principal", "ap1", "ap2", "ap3")   # chateau de depart du vert, choisi dans la page de chaque module (21/12)
FICHIER_CHATEAUX = os.path.join(DOSSIER_CAPTURES, "chateaux.json")     # chateaux du vert vus au dernier lancement (interface)


JOURNAL_DEFAUT = object()     # journal = fichier par defaut (None = pas de journal)


class ArretModule(Exception):
    """Arret volontaire du module (message deja pret pour l'utilisateur)."""


class CibleEnAttente(Exception):
    """La cible n'est pas attaquable maintenant (minuteur du jeu, ou ce n'est pas ce qu'on croyait) : on la laisse de cote."""
    def __init__(self, secondes, texte=""):
        super().__init__(texte)
        self.secondes, self.texte = secondes, texte


class PlusDeSoldats(ArretModule):
    """Le chateau de depart n'a plus de soldat de l'unite choisie (les armees sont propres a chaque chateau)."""


class SoldatsGardes(PlusDeSoldats):
    """31/12 : il y a des soldats, mais ils sont gardes pour la prochaine attaque d'un evenement (Partage.soldats_a_garder)."""


def retirer_soldats(adi, listes):
    """31/12 : copie de la reponse adi sans les soldats gardes -> (adi, nombre garde). `listes` : [[unites dans l'ordre ou elles seront prises,
    nombre voulu], ...]."""
    stock, garde = combat.inventaire_depuis_adi((adi.get("gui") or {}).get("I", [])), 0
    for unites, voulu in listes:
        for w in unites:
            q = min(voulu, stock.get(w, 0))
            if q > 0:
                stock[w] -= q
                voulu, garde = voulu - q, garde + q
    return dict(adi, gui=dict(adi.get("gui") or {}, I=[[w, q] for w, q in stock.items()])), garde


def soldats_des_vagues(cra):
    return sum(q for v in cra["A"] for c in "LMR" for _, q in v[c]["U"] if q > 0)


def texte_cour(info):
    """'996 soldat(s) dans la cour (sur 2064 places : ...)' : dit pourquoi elle n'est pas pleine."""
    n, places = info.get("cour") or 0, info.get("cour_places") or 0
    return "%d soldat(s) dans la cour%s" % (n, " (sur %d places : %s)" % (places, "le reste est garde pour l'evenement" if info.get("cour_gardee")
                                               else "plus assez de soldats au chateau") if n < places else "")


# ============================================================================== assistant de configuration
def sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFD", texte) if unicodedata.category(c) != "Mn")


def _entier(texte):
    """Entier ecrit uniquement avec les chiffres 0-9 (pas de signe, pas d'espace, pas de virgule) ; sinon None."""
    t = texte.strip()
    return int(t) if t.isascii() and t.isdigit() else None


def analyser_commandants(texte):
    """'1;3;4;6' -> [1, 3, 4, 6] (positions 1-based dans la liste du jeu, sans doublon, ordre conserve).
    Seul le ';' est accepte comme separateur ; aucune case vide."""
    parts = [p.strip() for p in texte.strip().split(";")]
    if any(p == "" for p in parts):
        raise ValueError("Ecris des numeros separes par des ';', sans case vide (ex. 1;3;4;6).")
    res = []
    for p in parts:
        n = _entier(p)
        if n is None or not 1 <= n <= NB_COMMANDANTS_MAX:
            raise ValueError("'%s' n'est pas un numero valide. Ecris des numeros de 1 a %d separes par des ';' (ex. 1;3;4;6)."
                             % (p, NB_COMMANDANTS_MAX))
        if n not in res:
            res.append(n)
    return res


def analyser_mode(texte):
    t = sans_accents(texte).strip().upper()
    if t == "P":
        return "presets"
    if t == "R":
        return "auto"
    raise ValueError("Reponds exactement P (preselections) ou R (remplissage automatique).")


QUESTION_COTES = ("    Ecris les cotes ou mettre les soldats, une lettre par cote (un ou plusieurs) :",
                  "    G = flanc gauche   C = centre   D = flanc droit      ex. G, D, GD, GC, GCD")


def analyser_cotes(texte):
    """G / C / D (gauche, centre, droit), combinables ; les anciens codes F, FF, A, AF, AFF restent acceptes."""
    t = sans_accents(texte).strip().upper()
    code = combat.normaliser_cotes(t) if t in combat.ANCIENS_COTES else \
        combat.normaliser_cotes(t.translate(str.maketrans("GCD", "LMR"))) if set(t) <= set("GCD") else None
    if code is None:
        raise ValueError("Reponds avec G (flanc gauche), C (centre) et/ou D (flanc droit), ex. GD ou GCD.")
    return code


def analyser_oui_non(texte):
    t = sans_accents(texte).strip().upper()
    if t in ("O", "OUI"):
        return True
    if t in ("N", "NON"):
        return False
    raise ValueError("Reponds exactement O (oui) ou N (non).")


def analyser_confirmation(texte):
    """Questions avec Entree = oui : Entree / O / OUI -> True ; N / NON -> False ; tout le reste est refuse."""
    t = sans_accents(texte).strip().upper()
    if t in ("", "O", "OUI"):
        return True
    if t in ("N", "NON"):
        return False
    raise ValueError("Reponds Entree (ou O) pour oui, N pour non.")


def analyser_cheval(texte):
    t = sans_accents(texte).strip().upper()
    if t not in ("C", "F", "CF"):
        raise ValueError("Reponds exactement C (pieces), F (plumes) ou CF (pieces puis plumes).")
    return t


def analyser_entier_positif(texte):
    """Nombre > 0 : chiffres, avec une partie decimale facultative (ex. 20 ou 20.5)."""
    t = texte.strip().replace(",", ".")
    ent, _, dec = t.partition(".")
    if not (ent.isascii() and ent.isdigit() and (dec == "" or (dec.isascii() and dec.isdigit()))) or float(t) <= 0:
        raise ValueError("Ecris un nombre superieur a 0 (ex. 20).")
    v = float(t)
    return int(v) if v == int(v) else v


def analyser_distance_dizaines(texte):
    """Distance maximale en cases : un multiple de 10 (10, 20, 30... 500)."""
    t = texte.strip()
    if not (t.isascii() and t.isdigit()) or int(t) % 10 or not 10 <= int(t) <= 500:
        raise ValueError("Ecris un multiple de 10 entre 10 et 500 (exemples : 20, 50, 100).")
    return int(t)


def analyser_soldats(texte):
    """'216' ou '216;215' -> liste d'unites de UNITES_TOURS, sans doublon, ordre conserve (1 a NB_SOLDATS_MAX)."""
    parts = [p.strip() for p in texte.strip().split(";")]
    if any(p == "" for p in parts):
        raise ValueError("Ecris des numeros d'unite separes par des ';' (ex. 216 ou 216;215).")
    res = []
    for p in parts:
        n = _entier(p)
        if n not in IDS_UNITES_TOURS:
            raise ValueError("'%s' n'est pas une unite proposee : %s." % (p, ", ".join(str(i) for i in IDS_UNITES_TOURS)))
        if n not in res:
            res.append(n)
    if len(res) > NB_SOLDATS_MAX:
        raise ValueError("%d unites au plus." % NB_SOLDATS_MAX)
    return res


def analyser_soldat_unique(texte):
    res = analyser_soldats(texte)
    if len(res) != 1:
        raise ValueError("Une seule unite de remplacement (ex. 216).")
    return res


def soldats_de(b):
    """Unites choisies pour un royaume, dans l'ordre (ancienne configuration : la seule unite 'soldat')."""
    s = b.get("soldats")
    if isinstance(s, list) and s and all(isinstance(x, int) and not isinstance(x, bool) for x in s):
        return list(s)
    return [b.get("soldat", ID_SOLDAT)]


def niveaux_unite(wid):
    """Numeros a utiliser pour une unite choisie : tous ses niveaux du plus haut au plus bas (soldat a niveaux), sinon elle seule."""
    return NIVEAUX_UNITES.get(wid) or VERSIONS_UNITES.get(wid) or (wid,)


def deplier(ordre):
    """Unites choisies (dans l'ordre) -> numeros reels a utiliser : chaque soldat a niveaux remplace par ses niveaux, du plus
    haut au plus bas ; sans doublon, ordre conserve."""
    res = []
    for wid in ordre or []:
        for w in niveaux_unite(wid):
            if w not in res:
                res.append(w)
    return res


def niveau_de(wid):
    """(unite choisie, niveau) pour un numero de soldat a niveaux, sinon None."""
    for base, ids in NIVEAUX_UNITES.items():
        if wid in ids:
            return base, len(ids) - 1 - ids.index(wid)
    return None


def nom_unite(wid):
    nv = niveau_de(wid)
    if nv and nv[0] != wid:
        return next(("%d %s niv. %d" % (wid, u[1], nv[1]) for u in UNITES_TOURS if u[0] == nv[0]), "unite %s" % wid)
    base = next((b for b, ids in VERSIONS_UNITES.items() if wid in ids), wid)
    return next(("%d %s" % (wid, u[1]) for u in UNITES_TOURS + UNITES_RAPIDES if u[0] == base), "unite %s" % wid)


def analyser_preselection(texte):
    """Numero de preselection : 1 a NB_PRESELECTIONS_MAX (les preselections du jeu)."""
    n = _entier(texte)
    if n is None or not 1 <= n <= NB_PRESELECTIONS_MAX:
        raise ValueError("Ecris un numero de preselection de 1 a %d (chiffres seulement)." % NB_PRESELECTIONS_MAX)
    return n


def commandants_valides(liste):
    return (isinstance(liste, list) and bool(liste) and len(set(liste)) == len(liste)
            and all(isinstance(c, int) and not isinstance(c, bool) and 1 <= c <= NB_COMMANDANTS_MAX for c in liste))


def preselections_valides(liste):
    return (isinstance(liste, list) and len(liste) >= NB_PRESELECTIONS_DEMANDEES
            and all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= NB_PRESELECTIONS_MAX for n in liste))


def analyser_chateau(texte):
    morceaux = texte.split()
    x, y = (_entier(m) for m in morceaux) if len(morceaux) == 2 else (None, None)
    if x is None or y is None:
        raise ValueError("Ecris deux nombres entiers : X puis Y, separes par un espace (ex. 500 500).")
    return [x, y]


def analyser_royaumes(texte):
    """'3' ou '1;3' ou '0;2;3' -> liste de royaumes (0 vert, 1 sables, 2 glacier, 3 feu), sans doublon, ordre conserve.
    Seul le ';' est accepte comme separateur ; aucune case vide."""
    parts = [p.strip() for p in texte.strip().split(";")]
    if any(p == "" for p in parts):
        raise ValueError("Ecris des numeros separes par des ';', sans case vide (ex. 3 ou 1;3).")
    res = []
    for p in parts:
        if p not in ("0", "1", "2", "3"):
            raise ValueError("'%s' n'est pas un royaume valide : 0 (vert), 1 (sables), 2 (glacier) ou 3 (feu)." % p)
        if int(p) not in res:
            res.append(int(p))
    return res


def demander(lire, sortie, invite, analyseur, defaut=None):
    """Pose la question jusqu'a obtenir une reponse valide. Entree vide = `defaut` s'il y en a un."""
    while True:
        try:
            brut = lire(invite)
        except EOFError:
            raise ArretModule("Saisie interrompue.")
        if brut is None:
            raise ArretModule("Saisie interrompue.")
        if not brut.strip() and defaut is not None:
            return defaut
        try:
            return analyseur(brut)
        except ValueError as e:
            sortie("    -> %s" % e)


async def demander_async(lire, sortie, invite, analyseur, defaut=None):
    """Comme demander(), pour une fonction de lecture asynchrone (celle du module, pendant que le bot est connecte)."""
    while True:
        try:
            brut = await lire(invite)
        except EOFError:
            raise ArretModule("Saisie interrompue.")
        if brut is None:
            raise ArretModule("Saisie interrompue.")
        if not brut.strip() and defaut is not None:
            return defaut
        try:
            return analyseur(brut)
        except ValueError as e:
            sortie("    -> %s" % e)


REGLAGES_GLOBAUX = ("commandants", "royaumes", "chateaux", "chateaux_manuels", "niveau_min", "vagues_base", "avec_bonus",
                    "remplir_cour")


def questions_royaume(lire, sortie, kid, ancien=None):
    """Reglages propres a UN royaume (mode, preselections ou cotes, echelles, soldat, cheval, rayon) -> dict."""
    ancien = ancien or {}
    b = {}
    nom = "%d (%s)" % (kid, ROYAUMES[kid])
    sortie("")
    sortie("-" * 66)
    sortie(" REGLAGES DU ROYAUME %s" % nom.upper())
    sortie("-" * 66)

    sortie("")
    sortie("[1] MODE D'ATTAQUE - royaume %s" % nom)
    sortie("    P = preselections (celles enregistrees dans le jeu)")
    sortie("    R = remplissage automatique")
    b["mode"] = demander(lire, sortie, "    > ", analyser_mode)

    if b["mode"] == "presets":
        sortie("")
        sortie("[2] PRESELECTION DE CHAQUE VAGUE - royaume %s" % nom)
        sortie("    Quel numero de preselection pour chaque vague ?")
        sortie("    (si un commandant a plus de %d vagues, la preselection de la vague %d sert aussi pour les suivantes)"
               % (NB_PRESELECTIONS_DEMANDEES, NB_PRESELECTIONS_DEMANDEES))
        b["presets"] = [demander(lire, sortie, "    Vague %d : preselection numero " % (i + 1), analyser_preselection)
                        for i in range(NB_PRESELECTIONS_DEMANDEES)]
    else:
        sortie("")
        sortie("[2] COTES A REMPLIR - royaume %s" % nom)
        for ligne in QUESTION_COTES:
            sortie(ligne)
        b["cotes"] = demander(lire, sortie, "    > ", analyser_cotes)

    sortie("")
    sortie("[3] ECHELLES EN BOIS - royaume %s" % nom)
    if b["mode"] == "presets":
        sortie("    Quand une preselection n'a aucun soldat disponible pour sa vague, la vague est remplie automatiquement")
        sortie("    (voir [4]). Utiliser alors %d echelles en bois sur la vague 1 de chaque cote rempli ? (O/N)" % NB_ECHELLES)
    else:
        sortie("    Utiliser %d echelles en bois sur la premiere vague de chaque cote choisi ? (O/N)" % NB_ECHELLES)
    b["echelles"] = demander(lire, sortie, "    > ", analyser_oui_non)

    sortie("")
    sortie("[4] %s - royaume %s" % ("UNITE DE REMPLACEMENT" if b["mode"] == "presets" else "SOLDATS", nom))
    for u in UNITES_TOURS:
        sortie("    %3d = %s (%s, vitesse %d, attaque %d)" % u)
    anc = soldats_de(ancien) if ancien.get("soldats") or ancien.get("soldat") else None
    anc = anc if anc and all(x in IDS_UNITES_TOURS for x in anc) else None
    if b["mode"] == "presets":
        sortie("    Une seule unite : elle remplace les soldats qui manquent dans une preselection (meme en partie). S'il n'y en a plus")
        sortie("    non plus, le bot complete avec les unites a distance les plus fortes du chateau, puis celles de corps a corps.")
        anc = anc[:1] if anc else None
        b["soldats"] = demander(lire, sortie, "    Soldats (Entree = %s) > " % (anc or [ID_SOLDAT])[0], analyser_soldat_unique, anc or [ID_SOLDAT])
    else:
        sortie("    Numeros separes par des ';', dans l'ordre : la 1re unite d'abord, completee par la suivante s'il en manque.")
        b["soldats"] = demander(lire, sortie, "    Soldats (Entree = %s) > " % ";".join(str(x) for x in (anc or [ID_SOLDAT])),
                                analyser_soldats, anc or [ID_SOLDAT])
    b["soldat"] = b["soldats"][0]

    sortie("")
    sortie("[5] CHEVAL - royaume %s" % nom)
    sortie("    C  = pieces")
    sortie("    F  = plumes")
    sortie("    CF = pieces jusqu'a une certaine distance de la tour, puis plumes")
    b["cheval"] = demander(lire, sortie, "    > ", analyser_cheval)
    if b["cheval"] == "CF":
        sortie("    A partir de quelle distance (en cases, du chateau a la tour) utiliser les plumes ?  Exemple : 20")
        b["distance_plumes"] = demander(lire, sortie, "    Distance > ", analyser_entier_positif)

    sortie("")
    sortie("[6] DISTANCE MAXIMALE - royaume %s" % nom)
    sortie("    Les tours plus loin que cette distance (en cases, du chateau a la tour) ne sont jamais attaquees.")
    sortie("    Un multiple de 10 : 10, 20, 30... Le bot lit la carte couronne par couronne et ne s'elargit que s'il manque de tours libres.")
    ray = ancien.get("rayon")
    ray = ray if isinstance(ray, int) and not isinstance(ray, bool) and ray % 10 == 0 and 10 <= ray <= 500 else None
    b["rayon"] = demander(lire, sortie, "    Distance maximale%s > " % (" (Entree = %s)" % ray if ray else ""),
                          analyser_distance_dizaines, ray)
    if b["cheval"] == "CF" and b["distance_plumes"] > b["rayon"]:
        sortie("    ATTENTION : le bot n'attaque pas au-dela de %s cases, donc les plumes (a partir de %s) ne"
               % (b["rayon"], b["distance_plumes"]))
        sortie("    serviront jamais. Augmente le rayon (--reconfigurer) si tu veux attaquer des tours plus lointaines.")
    return b


def assistant_config(lire=None, sortie=print, ancienne=None):
    """Pose toutes les questions et renvoie la configuration (dict). `ancienne` : valeurs deja enregistrees
    (Entree les conserve pour les royaumes et le rayon).
    Globaux : commandants, royaumes. Par royaume (cfg["reglages"][str(kid)]) : mode, presets/cotes, echelles, soldat,
    cheval, rayon."""
    lire = lire or input
    ancienne = ancienne or {}
    cfg = {}
    sortie("")
    sortie("=" * 66)
    sortie(" MODULE TOURS - CONFIGURATION")
    sortie(" (une seule fois ; tu pourras la refaire avec --reconfigurer)")
    sortie("=" * 66)

    sortie("")
    sortie("[A] COMMANDANTS (communs a tous les royaumes)")
    sortie("    Avec quels commandants veux-tu attaquer ? Ecris leurs numeros dans la liste des")
    sortie("    commandants du jeu (le 1er = 1), separes par des ';'.   Exemple : 1;3;4;6")
    cfg["commandants"] = demander(lire, sortie, "    > ", analyser_commandants)

    sortie("")
    sortie("[B] ROYAUMES A ATTAQUER")
    sortie("    Dans quels royaumes attaquer les tours ?   0 = vert, 1 = sables, 2 = glacier, 3 = feu")
    sortie("    Ecris les numeros separes par des ';'.   Exemples :  3   ou   1;3   ou   0;2;3")
    sortie("    Tes chateaux / avant-postes sont lus tout seuls sur ton compte (rien a taper). Au vert, le bot part du")
    sortie("    chateau principal, ou de l'avant-poste choisi dans l'interface (page Tours). Il attaque")
    sortie("    toujours la tour libre la PLUS PROCHE, tous royaumes confondus, avec le premier commandant libre.")
    sortie("    Les reglages (mode, soldats, cheval, rayon...) te seront demandes royaume par royaume.")
    anc = ancienne.get("royaumes") or ([ancienne["royaume"]] if ancienne.get("royaume") in ROYAUMES else None)
    cfg["royaumes"] = demander(lire, sortie, "    Royaumes%s > " % (
        " (Entree = %s)" % ";".join(str(k) for k in anc) if anc else ""), analyser_royaumes, anc)

    cfg["reglages"] = {}
    premier = None
    for kid in cfg["royaumes"]:
        anciens = (ancienne.get("reglages") or {}).get(str(kid)) or ancienne      # ancienne config a plat : valeurs par defaut
        if premier is not None:
            sortie("")
            sortie("Royaume %d (%s) : utiliser les MEMES reglages que le royaume %d (%s) ? (O/N)"
                   % (kid, ROYAUMES[kid], premier, ROYAUMES[premier]))
            if demander(lire, sortie, "    > ", analyser_oui_non):
                cfg["reglages"][str(kid)] = copy.deepcopy(cfg["reglages"][str(premier)])
                continue
        cfg["reglages"][str(kid)] = questions_royaume(lire, sortie, kid, anciens)
        premier = kid if premier is None else premier

    # choix de chateau deja faits (identifiants) et coordonnees de secours : conserves, ils sont reverifies au lancement
    cfg["chateaux"] = dict(ancienne.get("chateaux") or {})
    if ancienne.get("chateaux_manuels"):
        cfg["chateaux_manuels"] = dict(ancienne["chateaux_manuels"])

    # reglages qui ne sont pas demandes (modifiables a la main dans config.json)
    cfg["niveau_min"] = ancienne.get("niveau_min", 0)
    cfg["vagues_base"] = ancienne.get("vagues_base", NB_VAGUES_BASE)
    cfg["avec_bonus"] = ancienne.get("avec_bonus", False)
    return cfg


def cfg_royaume(cfg, kid):
    """Configuration a utiliser pour un royaume : les reglages communs + ceux de ce royaume."""
    r = {k: v for k, v in cfg.items() if k in REGLAGES_GLOBAUX}
    r.update(cfg["reglages"][str(kid)])
    return r


def lignes_reglages(b):
    l = []
    if b["mode"] == "presets":
        p = b["presets"]
        n = nb_preselections(b)
        l.append("mode : PRESELECTIONS  (%s)" % ", ".join("vague %s : %d" % ("4 et suivantes" if i == 3 else i + 1, p[i]) for i in range(n))
                 + ("" if n == NB_PRESELECTIONS_DEMANDEES else " ; %d vague(s) par attaque" % n))
        l.append("soldats manquants d'une preselection : %s, puis unites a distance les plus fortes, puis corps a corps ; echelles : %s"
                 % (nom_unite(soldats_de(b)[0]), "oui (%d sur la vague 1 d'un cote sans soldat)" % NB_ECHELLES if b.get("echelles") else "non"))
    elif b["mode"] == cases.MODE:
        l.append("mode : CASE PAR CASE")
        l += ["   " + x for x in cases.resume(b["grille"], nom_unite)]
    else:
        cotes = b["cotes"]
        l.append("mode : REMPLISSAGE AUTOMATIQUE, cotes : %s" % combat.texte_cotes(cotes))
        l.append("echelles en bois : %s" % ("oui (%d sur la vague 1 de chaque cote)" % NB_ECHELLES if b.get("echelles") else "non"))
        l.append("soldats : %s" % ", puis ".join(nom_unite(x) for x in soldats_de(b)))
    if b["cheval"] == "CF":
        l.append("cheval : pieces puis plumes a partir de %s cases" % b["distance_plumes"])
    else:
        l.append("cheval : %s" % ("pieces" if b["cheval"] == "C" else "plumes"))
    l.append("rayon de recherche : %d cases autour du chateau" % b["rayon"])
    return l


def resume_config(cfg):
    """Lignes d'affichage de la configuration."""
    l = ["commandants (communs a tous les royaumes) : " + ";".join(str(c) for c in cfg["commandants"])]
    l.append("royaumes : %s (chateaux lus sur le compte ; tour la plus proche attaquee en premier)"
             % ", ".join("%d (%s)" % (k, ROYAUMES[k]) for k in cfg["royaumes"]))
    for kid in cfg["royaumes"]:
        l.append("ROYAUME %d (%s) :" % (kid, ROYAUMES[kid]))
        l += ["    " + x for x in lignes_reglages(cfg["reglages"][str(kid)])]
    if cfg.get("deplacement_accelere"):
        l.append("deplacement accelere (+50 %%, %d rubis) achete chaque jour des qu'il est disponible (fin a %dh%02d)"
                 % (PRIX_DEPLACEMENT_MAX, RESET_DEPLACEMENT[0], RESET_DEPLACEMENT[1]))
    if cfg.get("achat_echelles"):
        l.append("achat automatique d'echelles : moins de %d dans un royaume des tours -> %d achetees (si plus de %d M de pieces)"
                 % (ECHELLES_SEUIL, ECHELLES_LOT, PIECES_RESERVE // 1000000))
    if cfg.get("remplir_cour"):
        l.append("cour : remplie au maximum a chaque attaque, avec les soldats qui restent une fois les vagues pleines")
    if cfg.get("vente_equipement"):
        l.append("equipement vendu quand il reste moins de %d %% de place : %s ; %s ; jamais les objets avec une gemme ou "
                 "ameliores, ni ceux portes par les commandants et baillis" % (vente.SEUIL_PLACES, ", ".join(
                     vente.dire_garder(NOMS_RARETES[r], (cfg.get("vente_garder") or {}).get(r))
                     for r in RARETES_EQUIPEMENT if r in cfg["vente_equipement"]),
                     "heros (commandants et baillis) compris" if vendre_heros(cfg) else "pas les heros"))
    if cfg.get("vente_gemmes") or cfg.get("vente_gemmes_niveaux"):
        niveaux = cfg.get("vente_gemmes_niveaux") or []
        l.append("gemmes vendues quand il reste moins de %d %% de place : %s ; jamais les reliques ameliorees, ni les gemmes posees "
                 "sur un objet" % (vente.SEUIL_PLACES, ", ".join([vente.dire_garder(r, (cfg.get("vente_gemmes_garder") or {}).get(r))
                                                                  for r in RARETES_GEMMES if r in (cfg.get("vente_gemmes") or [])]
                                   + (["niveau " + ";".join(str(n) for n in sorted(niveaux))] if niveaux else []))))
    return l


def lire_config(chemin=None):
    try:
        with open(chemin or CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def memoriser_config(cfg_tours, chemin=None, rubrique="tours"):
    """Ajoute la rubrique ("tours" ou "forteresses") a config.json sans toucher au reste (le pseudo, jamais de mot de passe)."""
    chemin = chemin or CONFIG
    tout = lire_config(chemin)
    tout[rubrique] = cfg_tours
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(tout, f, indent=2, ensure_ascii=False)


def reglages_valides(b):
    try:
        if b["mode"] not in ("auto", "presets", cases.MODE) or "echelles" not in b:
            return False
        if b["mode"] == cases.MODE and not cases.valide(b.get("grille"), IDS_UNITES_TOURS, cases.ENGINS_TOURS):
            return False
        if b["mode"] == "auto" and b["cotes"] not in combat.COTES:
            return False
        if b["mode"] == "presets" and not preselections_valides(b["presets"]):
            return False
        if "vagues_remplies" in b and (b["vagues_remplies"] not in (1, 2, 3, 4) or isinstance(b["vagues_remplies"], bool)):
            return False
        if b["cheval"] not in ("C", "F", "CF") or (b["cheval"] == "CF" and not b.get("distance_plumes")):
            return False
        if "soldats" in b and (not isinstance(b["soldats"], list) or not 1 <= len(b["soldats"]) <= NB_SOLDATS_MAX
                               or any(isinstance(x, bool) or not isinstance(x, int) or x < 1 for x in b["soldats"])):
            return False
        return b["rayon"] >= 1
    except (KeyError, TypeError):
        return False


def config_valide(cfg):
    """Vrai si la configuration enregistree est complete (sinon on relance l'assistant)."""
    try:
        if not commandants_valides(cfg["commandants"]) or not cfg["royaumes"] or not all(k in ROYAUMES for k in cfg["royaumes"]):
            return False
        if len(set(cfg["royaumes"])) != len(cfg["royaumes"]):
            return False
        if not vente_valide(cfg.get("vente_equipement")) or not isinstance(cfg.get("vente_heros", True), bool):
            return False
        if not vente_gemmes_valide(cfg.get("vente_gemmes"), cfg.get("vente_gemmes_niveaux")):
            return False
        if not vente.garder_valide(cfg.get("vente_garder"), RARETES_EQUIPEMENT) or not vente.garder_valide(cfg.get("vente_gemmes_garder"), RARETES_GEMMES):
            return False
        return all(reglages_valides(cfg["reglages"].get(str(k))) for k in cfg["royaumes"])
    except (KeyError, TypeError, AttributeError):
        return False


def nb_preselections(b):
    """31/12 : preselections utiles : celles des vagues a envoyer (vagues_remplies ; absent ou 4 = toutes)."""
    return min(b.get("vagues_remplies") or NB_PRESELECTIONS_DEMANDEES, NB_PRESELECTIONS_DEMANDEES)


def preselection_pour_vague(cfg, i):
    """Numero de preselection de la vague i (0 = vague 1). Au-dela de la 4e vague : celle de la 4e."""
    p = cfg["presets"]
    return p[min(i, NB_PRESELECTIONS_DEMANDEES - 1)]


# ============================================================================== cheval (pieces / plumes)
def option_cheval(cfg, distance):
    """'C' ou 'F' pour une tour a cette distance (CF : pieces en dessous du seuil, plumes a partir du seuil)."""
    if cfg["cheval"] == "CF":
        return "F" if distance >= cfg["distance_plumes"] else "C"
    return cfg["cheval"]


def options_cheval_necessaires(cfg):
    """Options de cheval ('C', 'F') utilisees par au moins un royaume choisi."""
    res = []
    for kid in cfg["royaumes"]:
        c = cfg["reglages"][str(kid)]["cheval"]
        for o in (["C", "F"] if c == "CF" else [c]):
            if o not in res:
                res.append(o)
    return res


# Reglages du cheval, les memes pour tous les joueurs (lus sur de vraies attaques : C = cheval paye en pieces, F = en plumes).
# Plus besoin de lancer une attaque a la main la premiere fois. captures/chevaux.json (--apprendre-cheval C|F) les remplace
# s'il existe.
CHEVAUX_DEFAUT = {"C": {"HBW": 1007, "PTT": 0}, "F": {"HBW": -1, "PTT": 1}}
# 21/12 : le jeu ne propose que les chevaux de l'ecurie du chateau de depart, et un avant-poste a souvent une ecurie plus petite
# que le chateau principal (vu sur une capture : niveau 1, chevaux 1001 a 1003). Batiment -> (niveau, cheval paye en pieces),
# items.json (buildings.unlockHorses, horses.costFactorC1).
ECURIES = {214: (1, 1001), 215: (2, 1004), 226: (3, 1007)}
A_PIED = {"HBW": -1, "PTT": 0}         # aucun cheval choisi (chateau sans ecurie)


def charger_chevaux(chemin=None):
    """{"C": {"HBW":..,"PTT":..}, "F": {...}} : reglages connus d'avance (CHEVAUX_DEFAUT), remplaces par ceux appris pendant une
    attaque faite a la main (captures/chevaux.json) s'il y en a."""
    res = copy.deepcopy(CHEVAUX_DEFAUT)
    try:
        with open(chemin or FICHIER_CHEVAUX, encoding="utf-8") as f:
            lu = json.load(f)
    except (OSError, ValueError):
        return res
    for opt, champs in (lu.items() if isinstance(lu, dict) else ()):
        if opt in res and isinstance(champs, dict) and all(isinstance(champs.get(k), int) for k in CHAMPS_CHEVAL):
            res[opt] = {k: champs[k] for k in CHAMPS_CHEVAL}
    return res


def sauver_cheval(option, champs, chemin=None):
    chemin = chemin or FICHIER_CHEVAUX
    tout = charger_chevaux(chemin)
    tout[option] = {k: champs[k] for k in CHAMPS_CHEVAL if k in champs}
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(tout, f, indent=2)


def champs_non_armee(cra):
    return {k: v for k, v in cra.items() if k not in ("A", "SX", "SY", "TX", "TY", "KID", "LID")}


async def apprendre_cheval(jeu, option, sortie=print, lire=None, delai=600):
    """Enregistre les champs du cheval (HBW, PTT) a partir d'UNE attaque que le joueur lance dans le jeu
    avec l'option de cheval demandee ('C' pieces, 'F' plumes). Rien n'est envoye par le bot."""
    nom = "PIECES" if option == "C" else "PLUMES"
    sortie("")
    sortie("APPRENTISSAGE DU CHEVAL : %s" % nom)
    sortie("  Dans la fenetre Chrome du bot, lance UNE attaque normale sur n'importe quelle tour,")
    sortie("  en choisissant le cheval paye en %s (comme tu le ferais d'habitude)." % nom.lower())
    sortie("  J'attends jusqu'a %d minutes... (je n'envoie rien, je note seulement les reglages du cheval)" % (delai // 60))
    await jeu.vider()
    msg = await jeu.attendre_cra_joueur(delai)
    if not msg:
        sortie("  Aucune attaque detectee : rien enregistre.")
        return None
    m = re.match(r"^%xt%([^%]+)%cra%1%(.*)%$", msg, re.S)
    cra = T.json_ou_none(m.group(2)) if m else None
    if not cra:
        sortie("  Attaque detectee mais illisible : %s" % msg[:200])
        return None
    champs = champs_non_armee(cra)
    sauver_cheval(option, champs)
    sortie("  ENREGISTRE pour %s : %s  (fichier %s)" % (nom, {k: champs.get(k) for k in CHAMPS_CHEVAL}, FICHIER_CHEVAUX))
    modele = T.construire_cra(0, 0, 0, 0, 0, 0, 0, 0, 0)
    autres = {k: v for k, v in champs.items() if k not in CHAMPS_CHEVAL and modele.get(k) != v}
    if autres:
        sortie("  Attention : d'autres champs different de ceux que le bot envoie : %s" % json.dumps(autres, separators=(",", ":")))
        sortie("  (envoie-moi ce message, je verifierai s'ils dependent du cheval)")
    appris = charger_chevaux()
    if "C" in appris and "F" in appris:
        if appris["C"] == appris["F"]:
            sortie("  Attention : pieces et plumes ont les MEMES reglages enregistres. Verifie que l'attaque faite")
            sortie("  a la main utilisait bien deux options de cheval differentes.")
        else:
            sortie("  Pieces : %s | Plumes : %s" % (appris["C"], appris["F"]))
    rep = await jeu.attendre("cra", 15)
    if rep:
        d = T.json_ou_none(rep[2]) or {}
        mv = (d.get("AAM", {}) or {}).get("M", {}) or {}
        sortie("  Reponse du serveur : code %s, cheval retenu %s, trajet %s s" % (rep[1], mv.get("HBW"), mv.get("TT")))
    return champs


def ecurie_depuis_jaa(payload, cid):
    """Niveau de l'ecurie du chateau `cid` (0 : pas d'ecurie), lu dans la reponse jaa a son ouverture : gca.A = [type, x, y,
    identifiant, ...], gca.BD = [[batiment, ...], ...]. None : illisible, ou la reponse est celle d'un autre chateau."""
    d = T.json_ou_none(payload)
    try:
        if d["gca"]["A"][3] != cid:
            return None
        batiments = {b[0] for b in d["gca"]["BD"] if isinstance(b, list) and b}
    except (KeyError, TypeError, IndexError):
        return None
    return max((n for w, (n, _) in ECURIES.items() if w in batiments), default=0) if batiments else None


async def adapter_chevaux(jeu, sources, sortie=print):
    """21/12 : attaques qui partent d'un avant-poste. On l'ouvre (jca, comme le jeu) pour lire son ecurie : le cheval paye en
    pieces est celui de CE chateau (sources[0]["cheval"], voir ModuleTours._chevaux). En plumes, rien a changer : le jeu prend
    lui-meme le meilleur cheval du chateau. Sans ecurie, les armees partent a pied."""
    src = (sources or {}).get(0) or {}
    if not src.get("ap"):
        return
    niveau = None
    for _ in range(2):
        try:
            await jeu.vider()
            await jeu.envoyer("jca", {"CID": src["id"], "KID": 0})
            rep = await jeu.attendre("jaa", 15)
        except T.ErreurCDP:
            break
        niveau = ecurie_depuis_jaa(rep[2], src["id"]) if rep and rep[1] == 0 else None
        if niveau is not None:
            break
    if niveau is None:
        sortie("Ecurie de l'avant-poste %d pas lue (pas de reponse du jeu) : meme cheval que pour le chateau principal." % src["ap"])
    elif niveau == 0:
        src["cheval"] = {"C": dict(A_PIED), "F": dict(A_PIED)}
        sortie("L'avant-poste %d n'a pas d'ecurie : ses armees partent a pied (trajets plus longs)." % src["ap"])
    else:
        src["cheval"] = {"C": {"HBW": next(h for n, h in ECURIES.values() if n == niveau), "PTT": 0}}
        sortie("Ecurie de l'avant-poste %d : niveau %d (cheval en pieces de ce niveau)." % (src["ap"], niveau))


async def assurer_chevaux(jeu, cfg, sortie, lire, simulation=False, sources=None):
    """Verifie que les reglages de cheval necessaires sont connus ; sinon les apprend maintenant (sauf simulation).
    sources : chateaux de depart ; pour un avant-poste, le cheval est celui de son ecurie (adapter_chevaux)."""
    await adapter_chevaux(jeu, sources, sortie)
    for opt in options_cheval_necessaires(cfg):
        if opt in charger_chevaux():
            continue
        nom = "pieces" if opt == "C" else "plumes"
        if simulation:
            sortie("  (simulation) reglage du cheval '%s' pas encore appris : il sera demande avant un vrai envoi." % nom)
            continue
        sortie("")
        sortie("Je ne connais pas encore les reglages du cheval en %s (une seule fois)." % nom)
        while True:
            rep = (await lire("  Entree = je les apprends maintenant (tu lances une attaque a la main), S = stop > ")).strip().upper()
            if rep in ("", "S"):
                break
            sortie("    -> Reponds Entree (apprendre maintenant) ou S (stop).")
        if rep == "S":
            raise ArretModule("Reglages du cheval '%s' manquants. Relance avec : outils\\lancer_bot_tours.bat --apprendre-cheval %s"
                              % (nom, opt))
        if await apprendre_cheval(jeu, opt, sortie, lire) is None:
            raise ArretModule("Reglages du cheval '%s' non appris : arret." % nom)


def champs_pour_cheval(option, appris):
    """Champs a copier dans le paquet cra pour cette option ('C'/'F'), ou None si pas encore appris."""
    return appris.get(option)


# ============================================================================== chateaux du compte
def chateaux_depuis_jaa(payload):
    """Liste des chateaux / avant-postes du compte lue dans la reponse jaa a `jca` : gca.O.AP = [[royaume, id, x, y, type], ...].
    Renvoie [{"kid","id","x","y","type"}, ...] (royaumes 0 a 3 seulement), ou None si la reponse n'est pas celle de NOTRE
    compte (la reponse a ses propres donnees : le champ gui) ou si elle est illisible."""
    d = T.json_ou_none(payload)
    if not isinstance(d, dict) or "gui" not in d:
        return None
    try:
        ap = d["gca"]["O"]["AP"]
    except (KeyError, TypeError):
        return None
    res, vus = [], set()
    for e in ap if isinstance(ap, list) else []:
        if (isinstance(e, list) and len(e) >= 5 and all(isinstance(v, int) and not isinstance(v, bool) for v in e[:5])
                and e[0] in ROYAUMES and e[1] not in vus):
            vus.add(e[1])
            res.append({"kid": e[0], "id": e[1], "x": e[2], "y": e[3], "type": e[4]})
    res.sort(key=lambda c: (c["kid"], c["id"]))
    return res or None


async def lire_chateaux(jeu, sortie=print, essais=2):
    """Demande au serveur la liste des chateaux du compte (requete jca, la meme que celle du jeu a la connexion :
    CID -1 = le chateau courant). Renvoie la liste (voir chateaux_depuis_jaa) ou None si le serveur ne la donne pas."""
    for _ in range(essais):
        try:
            await jeu.vider()
            await jeu.envoyer("jca", {"CID": -1, "KID": 0})
            rep = await jeu.attendre("jaa", 15)
        except T.ErreurCDP as e:
            sortie("  (liste des chateaux : requete impossible : %s)" % e)
            return None
        res = chateaux_depuis_jaa(rep[2]) if rep and rep[1] == 0 else None
        if res:
            return res
    return None


def nom_chateau(c):
    return "%s%s (%d,%d)" % (TYPES_CHATEAU.get(c["type"], "type %s" % c["type"]), " %d" % c["ap"] if c.get("ap") else "", c["x"], c["y"])


def chateau_principal(chateaux, kid):
    """Chateau principal du royaume (a defaut : le premier chateau du royaume), ou None."""
    du = [c for c in chateaux if c["kid"] == kid]
    return next((c for c in du if c.get("type") in TYPES_PRINCIPAUX), du[0] if du else None)


def avant_postes(chateaux):
    """Avant-postes du grand empire, du plus ancien au plus recent (identifiant croissant)."""
    return sorted((c for c in chateaux if c["kid"] == 0 and c.get("type") == TYPE_AVANT_POSTE), key=lambda c: c["id"])


def noter_chateaux(chateaux, fichier=None):
    """Pour l'interface : chateau principal et avant-postes du vert (coordonnees affichees dans les pages)."""
    p = chateau_principal(chateaux, 0)
    d = {"principal": {k: p[k] for k in ("x", "y", "id")} if p else None,
         "avant_postes": [{"n": i, "x": c["x"], "y": c["y"], "id": c["id"]} for i, c in enumerate(avant_postes(chateaux), 1)]}
    try:
        with open(fichier or FICHIER_CHATEAUX, "w", encoding="utf-8") as f:
            json.dump(d, f)
    except OSError:
        pass


def chateaux_module(ct, c):
    """21/12 (demande du joueur) : chaque module a son chateau de depart au vert, choisi dans sa page ("depart" dans ses reglages
    `c`). Un module regle avant n'en a pas encore : celui du module tours (`ct`), comme avant. -> "chateaux" de sa configuration."""
    ch = dict(c.get("chateaux") or {})             # achats : ancien choix fait dans la console, si les tours n'en ont pas
    ch.update((ct or {}).get("chateaux") or {})
    if c.get("depart"):
        ch["0"] = c["depart"]
    return ch


def chateau_depart(chateaux, kid, choix=None, page="Tours"):
    """-> (chateau de depart du royaume, message ou None). choix : "principal" ; "ap1" a "ap3" (avant-poste du vert) ; un
    identifiant (choisi dans la console avant le 20/12) ; None : pas encore choisi. Pas de choix, ou choix absent du compte :
    chateau principal, avec un message (`page` : page de l'interface ou le changer). Le bot ne demande jamais rien.
    Un avant-poste porte aussi la position du chateau principal ("principal" : {"x", "y"})."""
    aps = avant_postes(chateaux) if kid == 0 else []
    p = dict(chateau_principal(chateaux, kid))
    for n, c in enumerate(aps, 1):
        if choix == "ap%d" % n or str(c["id"]) == str(choix):
            return dict(c, ap=n, principal={"x": p["x"], "y": p["y"]}), None
    c = next((c for c in chateaux if c["kid"] == kid and str(c["id"]) == str(choix)), None)
    if c is not None:
        return dict(c), None
    if choix == "principal" or choix is None and not aps:
        return p, None
    if choix is None:
        return p, ("Tu as %d avant-poste(s) au vert : ce module utilise le chateau principal. Pour changer : interface, page %s."
                   % (len(aps), page))
    quoi = "avant-poste %s choisi au vert mais le compte n'en a %s" % (
        choix[2:], "que %d" % len(aps) if aps else "aucun") if choix in DEPARTS_VERT else (
        "le chateau choisi pour le royaume %s n'est plus sur le compte" % ROYAUMES[kid])
    return p, "ERREUR DE REGLAGE : %s. Ce module utilise le chateau principal%s." % (
        quoi, " ; corrige la page %s de l'interface" % page if kid == 0 else "")


async def determiner_sources(jeu, cfg, sortie, lire, memoriser=True, rubrique="tours", page="Tours"):
    """Chateau de depart de chaque royaume choisi : {kid: {"x","y","id"(si lu sur le compte),"type"}}.
    - le chateau principal du royaume ; au vert, celui choisi dans la page `page` de l'interface : voir chateau_depart ;
    - liste illisible : coordonnees demandees une fois par royaume (secours, memorisees)."""
    chateaux = await lire_chateaux(jeu, sortie)
    sources, change = {}, False
    cfg.setdefault("chateaux", {})
    if chateaux is None:
        sortie("")
        sortie("Je n'ai pas pu lire la liste de tes chateaux sur le compte : j'ai besoin de leurs coordonnees")
        sortie("(une seule fois, elles sont ensuite memorisees).")
    else:
        noter_chateaux(chateaux)
    for kid in cfg["royaumes"]:
        nom = "%s (%s)" % (kid, ROYAUMES[kid])
        if chateaux is None:
            man = cfg.setdefault("chateaux_manuels", {})
            if str(kid) not in man:
                man[str(kid)] = await demander_async(
                    lire, sortie, "    Royaume %s : coordonnees de ton chateau X Y (ex. 500 500) > " % nom, analyser_chateau)
                change = True
            sources[kid] = {"x": man[str(kid)][0], "y": man[str(kid)][1]}
            continue
        if not any(c["kid"] == kid for c in chateaux):
            raise ArretModule("Tu n'as aucun chateau ni avant-poste dans le royaume %s sur ce compte. "
                              "Relance avec --reconfigurer et retire ce royaume." % nom)
        sources[kid], message = chateau_depart(chateaux, kid, cfg["chateaux"].get(str(kid)), page)
        if message:
            sortie("")
            sortie(message)
    if change and memoriser:       # on ne memorise que les coordonnees saisies (pas les options de la ligne de commande)
        stocke = dict(lire_config().get(rubrique) or cfg)
        stocke["chateaux_manuels"] = cfg["chateaux_manuels"]
        memoriser_config(stocke, rubrique=rubrique)
    return sources


def lignes_sources(sources):
    lignes = []
    for kid, s in sorted(sources.items()):
        lieu = nom_chateau(s) if "id" in s else "(%d,%d) (coordonnees saisies)" % (s["x"], s["y"])
        lignes.append("royaume %d (%s) : %s" % (kid, ROYAUMES[kid], lieu))
    return lignes


# ============================================================================== preselections du compte
async def lire_presets(jeu, sortie=print, essais=2):
    """Preselections enregistrees dans le jeu (commande gas, comme le jeu a l'ouverture de l'ecran d'attaque) :
    {index: {"nom": ..., "groupes": [...]}} (index 0 = preselection numero 1) ; None si le serveur ne repond pas."""
    for _ in range(essais):
        try:
            await jeu.vider()
            await jeu.envoyer("gas", {})
            rep = await jeu.attendre("gas", 15)
        except T.ErreurCDP as e:
            sortie("  (preselections : requete impossible : %s)" % e)
            return None
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        if isinstance(d, dict) and isinstance(d.get("S"), list):
            res = {}
            for e in d["S"]:
                try:
                    res[int(e["S"])] = {"nom": str(e.get("SN") or ""), "groupes": combat.decoder_preselection(e["A"])}
                except (KeyError, TypeError, ValueError) as err:
                    sortie("  (preselection %s ignoree : %s)" % (e.get("S") if isinstance(e, dict) else "?", err))
            return res
    return None


def royaumes_en_presets(cfg):
    """Royaumes choisis dont le mode est 'presets' (P)."""
    return [k for k in cfg["royaumes"] if cfg["reglages"][str(k)]["mode"] == "presets"]


def verifier_presets(cfg, presets):
    """Arret clair si une preselection choisie (pour un royaume quelconque) n'existe pas ou n'est pas debloquee sur le compte."""
    if presets is None:
        raise ArretModule("Je n'ai pas pu lire tes preselections (le serveur n'a pas repondu a gas). "
                          "Relance, ou choisis R (remplissage automatique) avec --reconfigurer.")
    dispo = ", ".join("%d (%s)" % (i + 1, presets[i]["nom"]) for i in sorted(presets)) or "aucune"
    for kid in royaumes_en_presets(cfg):
        for i in range(nb_preselections(cfg["reglages"][str(kid)])):
            num = cfg["reglages"][str(kid)]["presets"][i]
            if num - 1 not in presets:
                raise ArretModule("Royaume %d (%s) : la preselection numero %d (vague %d) n'existe pas ou n'est pas debloquee sur ce "
                                  "compte. Preselections disponibles : %s. Relance avec --reconfigurer."
                                  % (kid, ROYAUMES[kid], num, i + 1, dispo))
    return dispo


def lignes_presets(cfg, presets):
    res = []
    for kid in royaumes_en_presets(cfg):
        p = cfg["reglages"][str(kid)]["presets"]
        res += ["royaume %d (%s), vague %d : preselection %d (%s)" % (kid, ROYAUMES[kid], i + 1, p[i], presets[p[i] - 1]["nom"])
                for i in range(nb_preselections(cfg["reglages"][str(kid)]))]
    return res


# ============================================================================== construction de l'attaque
def bilan_commandant(lord):
    """(identifiant, victoires, defaites) d'un commandant (champs ID, W, D des fiches gli / adi / cat) ; None si illisible.
    Le jeu compte +1 victoire ou +1 defaite a chaque VRAI combat : compares au retour (message cat), ils disent si l'armee
    a combattu ou si elle est arrivee sur une cible deja battue par un autre joueur (aucun combat ; 01/12)."""
    if not isinstance(lord, dict):
        return None
    v = [lord.get(k) for k in ("ID", "W", "D")]
    if not all(isinstance(x, int) and not isinstance(x, bool) for x in v):
        return None
    return tuple(v)


def positions_commandants(adi):
    """Commandants dans l'ordre d'affichage du jeu (champ VIS, puis identifiant) : le 1er est le numero 1."""
    return sorted(adi.get("gli", {}).get("C", []), key=lambda c: (c.get("VIS", 10 ** 6), c.get("ID", 0)))


def texte_verrouille(pos, nb):
    return "ERREUR : commandant %d pas debloque (ton compte a %d commandants)" % (pos, nb)


def commandants_verrouilles(numeros, nb):
    """18/12 : numeros choisis que le joueur n'a pas debloques. Le jeu n'envoie que les commandants du joueur (35, jusqu'a 50
    avec la recherche) : un numero plus grand que leur nombre n'existe pas chez lui. nb None (liste pas lue) : aucun."""
    return [] if nb is None else [p for p in numeros if p > nb]


async def lire_nb_commandants(jeu):
    """Nombre de commandants du joueur (demande gli, 2 essais), ou None si le jeu ne repond pas."""
    for _ in range(2):
        try:
            jeu.recus[:] = [m for m in jeu.recus if m[0] != "gli"]
            await jeu.envoyer("gli", {})
            rep = await jeu.attendre("gli", 10)
        except asyncio.TimeoutError:
            rep = None
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        if isinstance(d, dict) and isinstance(d.get("C"), list) and d["C"]:
            return len(positions_commandants({"gli": d}))
    return None


def armees_du_joueur(jaa, gli, gam):
    """Reponses du jeu jaa (compte : notre identifiant), gli (commandants), gam (tous les mouvements visibles) -> nos armees
    en mouvement, par numero de commandant : {numero: [{"d", "kid", "ta", "sa", "reste"}]} ; None si une reponse est illisible.
    d = 1 : l'armee rentre au chateau (apres le combat, ou attaque annulee) ; reste = secondes avant la fin de ce trajet."""
    o = ((jaa or {}).get("gca") or {}).get("O") if isinstance(jaa, dict) else None
    oid = o.get("OID") if isinstance(o, dict) else None
    if (not isinstance(oid, int) or not isinstance(gli, dict) or not isinstance(gli.get("C"), list)
            or not isinstance(gam, dict) or not isinstance(gam.get("M"), list)):
        return None
    numero = {c.get("ID"): i + 1 for i, c in enumerate(positions_commandants({"gli": gli})) if isinstance(c, dict)}
    res = {}
    for e in gam["M"]:
        m = e.get("M") if isinstance(e, dict) else None
        if not isinstance(m, dict) or m.get("OID") != oid:
            continue                                      # mouvement d'un autre joueur (alliance, attaque recue...)
        um = e.get("UM")
        lord = um.get("L") if isinstance(um, dict) else None
        lid = lord.get("ID") if isinstance(lord, dict) else None
        if isinstance(lid, bool) or lid not in numero:
            continue
        tt, pt = m.get("TT"), m.get("PT") or 0
        ok = isinstance(tt, (int, float)) and isinstance(pt, (int, float))
        res.setdefault(numero[lid], []).append({
            "d": m.get("D"), "kid": m.get("KID"), "ta": m.get("TA") if isinstance(m.get("TA"), list) else [],
            "sa": m.get("SA") if isinstance(m.get("SA"), list) else [], "reste": max(0, tt - pt) if ok else 0, "lid": lid})
    return res


def vagues_pete_engin(cfg, nb_remplies):
    """07/12 : vagues « pete-engin » (index : 0 = vague 1). Reglage "petes" = numeros de vagues 1, 2, 3 et 4 (4 = vagues 4 et
    suivantes), en remplissage automatique seulement, parmi les vagues remplies. Une vague pete-engin part avec 1 seul soldat
    sur chaque cote choisi (pour faire partir les engins de la cible) ; il reste toujours au moins une vague pleine (sinon la
    derniere vague remplie est pleine)."""
    p = cfg.get("petes")
    if cfg.get("mode") in ("presets", cases.MODE) or not isinstance(p, list):
        return set()
    ok = {n for n in p if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= NB_VAGUES_BASE}
    idx = {i for i in range(nb_remplies) if min(i + 1, NB_VAGUES_BASE) in ok}
    if idx and len(idx) >= nb_remplies:
        idx.discard(nb_remplies - 1)
    return idx


def remplir_petes(stock, ordre, cotes, petes):
    """07/12 : vagues pete-engin : 1 soldat sur chaque cote choisi, le 1er de `ordre` encore en stock (le meme type que les
    vagues pleines). -> ({index: vague}, stock_restant, manques, unites_utilisees)."""
    stock = dict(stock)
    res, manques, utilisees = {}, [], []
    for i in sorted(petes):
        vague = {c: {"T": [], "U": []} for c in ("L", "R", "M")}
        for c in ("M", "L", "R"):
            if c not in cotes:
                continue
            wid = next((w for w in ordre if stock.get(w, 0) >= 1), None)
            if wid is None:
                manques.append("vague %d (pete-engin), %s : plus aucun soldat en stock" % (i + 1, combat.NOMS_COTES[c]))
                continue
            stock[wid] -= 1
            vague[c]["U"].append([wid, 1])
            if wid not in utilisees:
                utilisees.append(wid)
        res[i] = vague
    return res, stock, manques, utilisees


def assembler_vagues(nb_vagues, nb_remplies, petes, vagues_petes, pleines, manques_pleines):
    """07/12 : vagues dans l'ordre : pete-engin a leur place, pleines dans les autres vagues remplies, puis vides. Les numeros
    de vague des manques des vagues pleines (comptees 1, 2, ... entre elles) sont remis a leur vrai numero."""
    vagues, it, numeros = [], iter(pleines), []
    for i in range(nb_vagues):
        if i in petes:
            vagues.append(vagues_petes[i])
        elif i < nb_remplies:
            vagues.append(next(it, None) or {c: {"T": [], "U": []} for c in ("L", "R", "M")})
            numeros.append(i + 1)
        else:
            vagues.append({c: {"T": [], "U": []} for c in ("L", "R", "M")})
    def vrai(m):
        k = int(m.group(1))
        return "vague %d" % (numeros[k - 1] if 1 <= k <= len(numeros) else k)
    return vagues, [re.sub(r"^vague (\d+)", vrai, t) for t in manques_pleines]


def construire_attaque(cfg, adi, pos, tour, kid, chateau, effets, appris, cheval_inconnu_ok=False, presets=None, fiches_outils=None,
                       zone=combat.ZONE_TOUR, unites=None, niveau_joueur=None, cour=True, sans_bonus=False):
    """Prepare le paquet cra du commandant numero `pos` sur la tour `tour` (entree de carte [2,x,y,-1,niv,minuteur,kid]).
    `cfg` : la configuration complete (les reglages du royaume `kid` sont pris dans cfg["reglages"]) ou deja un bloc fusionne
    (voir cfg_royaume). Reglage "remplir_cour" (30/11) : la cour (ligne etoile) est remplie au maximum, comme pour les
    evenements, avec les soldats qui restent une fois les vagues pleines (ceux choisis, puis ceux des vagues) ; places : formule
    du jeu (combat.places_cour) avec niveau_joueur = niveau + niveau legendaire. cour=False : cour vide (refusee par le jeu).
    Case par case (26/12) : places avec le bonus du commandant, sauf sans_bonus (le jeu l'a refuse une fois).
    Retourne (cra, infos) ; leve ArretModule / ValueError si impossible."""
    if "reglages" in cfg:
        cfg = cfg_royaume(cfg, kid)
    cmds = positions_commandants(adi)
    if not 1 <= pos <= len(cmds):
        raise ValueError(texte_verrouille(pos, len(cmds)))
    cmd = cmds[pos - 1]
    tx, ty = tour[1], tour[2]
    distance = math.hypot(tx - chateau[0], ty - chateau[1])
    niv_brut = combat.niveau_cible(adi)
    if niv_brut is None:
        niv_brut = tour[4]
    ai = (adi.get("gaa") or {}).get("AI")
    type_cible = ai[0] if isinstance(ai, list) and ai else tour[0]
    victoires = niv_brut if type_cible == 2 and kid in combat.BASE_NIVEAU_TOURS else None   # tours : le champ = nombre de victoires
    niv = combat.niveau_effectif(combat.niveau_reel(kid, type_cible, niv_brut))
    extra = combat.vagues_supplementaires(cmd, effets, zone) if effets else 0
    nb_vagues = combat.vagues_de_base(cfg.get("vagues_base", NB_VAGUES_BASE), niveau_joueur) + extra
    # vagues a remplir (reglage "vagues_remplies", 1 a 4 ; absent ou 4 = toutes) : les suivantes partent vides
    vr = cfg.get("vagues_remplies")
    par_cases = cfg.get("mode") == cases.MODE
    nb_remplies = min(nb_vagues, vr) if not par_cases and isinstance(vr, int) and not isinstance(vr, bool) and 1 <= vr < NB_VAGUES_BASE else nb_vagues
    petes = vagues_pete_engin(cfg, nb_remplies)        # 07/12 : vagues pete-engin (1 soldat par cote choisi)
    vide = lambda: {c: {"T": [], "U": []} for c in ("L", "R", "M")}     # noqa: E731
    soldat_affiche = cfg.get("soldat", ID_SOLDAT)
    stock = combat.inventaire_depuis_adi(adi.get("gui", {}).get("I", []))
    bonus_f = bonus_a = 0
    if (cfg.get("avec_bonus") or par_cases) and effets and not (par_cases and sans_bonus):
        bonus_f = combat.bonus_commandant(cmd, effets, zone, combat.EFFET_FLANC)
        bonus_a = combat.bonus_commandant(cmd, effets, zone, combat.EFFET_FRONT)
    place_soldats = {"L": combat.soldats_flanc(niv, bonus_f), "R": combat.soldats_flanc(niv, bonus_f), "M": combat.soldats_centre(niv, bonus_a)}
    place_outils = {"L": combat.outils_flanc(niv), "R": combat.outils_flanc(niv), "M": combat.outils_front(niv)}
    if par_cases:
        vagues, stock = cases.remplir(cfg["grille"], stock, nb_vagues, place_soldats, place_outils, niveaux_unite, PlusDeSoldats,
                                      "royaume %s" % ROYAUMES.get(kid, kid), niv)
        manques, nb_vagues = [], len(vagues)
        nb_remplies = nb_vagues
        soldat_affiche = "+".join(str(w) for w in dict.fromkeys(w for v in vagues for c in "MLR" for w, _ in v[c]["U"]))
    elif cfg.get("mode") == "presets":
        vagues, manques = [], []
        outil_ok = lambda wid: combat.outil_utilisable(fiches_outils, wid, kid, zone)   # noqa: E731
        secours = []
        for i in range(nb_vagues):
            if i >= nb_remplies:
                vagues.append(vide())
                continue
            num = preselection_pour_vague(cfg, i)
            fiche = (presets or {}).get(num - 1)
            if fiche is None:
                raise ArretModule("Preselection numero %d introuvable (ou pas debloquee) : arret du module." % num)
            vague, stock_apres, avert = combat.appliquer_preselection(fiche["groupes"], stock, niv, outil_ok)
            # soldats manquants (meme en partie) : unite de remplacement choisie, puis distance la plus forte, puis corps a corps
            ordre = combat.ordre_complement(stock_apres, unites, kid, niveaux_unite(cfg.get("soldat", ID_SOLDAT)))
            vague, stock_apres, ajouts, reste = combat.completer_preselection(
                vague, fiche["groupes"], stock_apres, niv, ordre, NB_ECHELLES if cfg.get("echelles") and i == 0 else 0, ID_ECHELLE)
            if ajouts:
                secours.append("vague %d : preselection %d completee avec %s"
                               % (i + 1, num, ", ".join("%d x %d (%s)" % (q, w, combat.NOMS_COTES[c]) for c, w, q in ajouts)))
            outils_preset = {w for (c, g), entrees in zip(combat.GROUPES_PRESELECTION, fiche["groupes"]) if g == "T" for w, _ in entrees}
            avert = [a for a in avert if any(" x %d voulus" % w in a or "outil %d " % w in a for w in outils_preset)] + reste
            if not any(vague[c]["U"] for c in "LRM"):        # plus aucun soldat nulle part : vague vide, sans outils non plus
                stock_apres, avert = stock, []
                vague = {c: {"T": [], "U": []} for c in ("L", "R", "M")}
            for c in "LRM":                                  # 31/12 : cote sans soldat : ses engins restent au chateau
                if vague[c]["T"] and not vague[c]["U"]:
                    for w, q in vague[c]["T"]:
                        stock_apres[w] = stock_apres.get(w, 0) + q
                    vague[c]["T"] = []
            stock = stock_apres
            vagues.append(vague)
            manques += ["vague %d (preselection %d) : %s" % (i + 1, num, a) for a in avert]
        manques = secours + manques
        while len(vagues) > 1 and not any(vagues[-1][c]["U"] for c in "LRM"):
            vagues.pop()                      # vagues finales sans aucun soldat (stock epuise) : inutiles
        nb_vagues = len(vagues)
        manques += ["vague %d : aucun soldat disponible (ni dans la preselection ni en remplacement)" % (i + 1)
                    for i, vg in enumerate(vagues) if not any(vg[c]["U"] for c in "LRM")]
        if not any(vg[c]["U"] for vg in vagues for c in "LRM"):
            raise PlusDeSoldats("Plus aucun soldat disponible (preselections ni remplacement) dans le royaume %s." % kid)
    elif cfg.get("soldats_ordre") or len(deplier(soldats_de(cfg))) > 1:
        # plusieurs unites, la 1re d'abord, completee par les suivantes : forteresses (la plus rapide d'abord) ou tours (ordre choisi ;
        # un soldat a niveaux compte pour tous ses niveaux, le plus haut d'abord)
        ordre = cfg.get("soldats_ordre") or deplier(soldats_de(cfg))
        vp, stock, mp, up = remplir_petes(stock, ordre, combat.COTES[cfg["cotes"]], petes)
        pleines, stock, manques, utilisees = combat.remplir_cotes_complets(
            stock, ordre, combat.COTES[cfg["cotes"]], niv, nb_remplies - len(petes), bonus_f, bonus_a,
            NB_ECHELLES if cfg.get("echelles") else 0, ID_ECHELLE)
        vagues, manques = assembler_vagues(nb_vagues, nb_remplies, petes, vp, pleines, manques)
        manques = mp + manques
        if not any(vg[c]["U"] for vg in pleines for c in "LRM"):
            raise PlusDeSoldats("Plus aucun soldat offensif en stock dans le royaume %s." % kid)
        soldat_affiche = "+".join(str(u) for u in utilisees + [u for u in up if u not in utilisees])
    else:
        vp, stock, mp, _ = remplir_petes(stock, [cfg.get("soldat", ID_SOLDAT)], combat.COTES[cfg["cotes"]], petes)
        pleines, stock, manques = combat.remplir_cotes(
            stock, cfg.get("soldat", ID_SOLDAT), combat.COTES[cfg["cotes"]], niv, nb_remplies - len(petes),
            NB_ECHELLES if cfg.get("echelles") else 0, ID_ECHELLE, bonus_f, bonus_a)
        vagues, manques = assembler_vagues(nb_vagues, nb_remplies, petes, vp, pleines, manques)
        manques = mp + manques
        if not any(vg[c]["U"] for vg in pleines for c in "LRM"):
            raise PlusDeSoldats("Plus aucun soldat de l'unite %d en stock dans le royaume %s." % (cfg.get("soldat", ID_SOLDAT), kid))
    verifies = cases.controler(vagues, place_soldats, place_outils, niv)
    if verifies:
        manques = verifies + list(manques)
    # cour (30/11) : remplie au maximum, avec les soldats qui restent une fois les vagues pleines (jamais pris aux vagues)
    dans_cour, places = [], 0
    if cour and cfg.get("remplir_cour"):
        if niveau_joueur:
            places = combat.places_cour_commandant(cmd, effets, zone, niveau_joueur, niv)
            ordre = deplier(cases.soldats_de(cfg["grille"]) if par_cases else cfg.get("soldats_ordre") or soldats_de(cfg)) + [w for v in vagues for c in ("M", "L", "R") for w, _ in v[c]["U"]]
            dans_cour = combat.remplir_cour(stock, ordre, places)
            if not dans_cour:
                manques.append("cour vide : plus aucun des soldats choisis en stock une fois les vagues pleines")
        else:
            manques.append("cour pas remplie : le jeu n'a pas encore donne ton niveau")
    opt = option_cheval(cfg, distance)
    champs = champs_pour_cheval(opt, appris)
    cheval_inconnu = champs is None
    if cheval_inconnu:
        if not cheval_inconnu_ok:
            raise ArretModule("Reglages du cheval '%s' inconnus. Lance : outils\\lancer_bot_tours.bat --apprendre-cheval %s" % (opt, opt))
        champs = {}
    cra = T.construire_cra(chateau[0], chateau[1], tx, ty, kid, cmd["ID"], 0, 0, 0)
    cra["A"] = [combat.vers_paquet(v) for v in vagues]
    cra["RW"] = dans_cour + [[-1, 0]] * (combat.CASES_COUR - len(dans_cour))
    cra.update({k: champs[k] for k in CHAMPS_CHEVAL if k in champs})
    infos = {"pos": pos, "kid": kid, "lid": cmd["ID"], "nom": cmd.get("N", ""), "niveau": niv, "niveau_brut": niv_brut, "victoires": victoires,
             "bilan": bilan_commandant(cmd),
             "distance": distance, "cheval": champs.get("remplace", opt), "sans_plumes": "remplace" in champs, "cheval_inconnu": cheval_inconnu,
             "soldat": soldat_affiche, "vagues_remplies": nb_remplies, "petes": sorted(i + 1 for i in petes),
             "cases": par_cases, "bonus": bonus_f or bonus_a, "au_dessus": cases.au_dessus(vagues, niv),
             "mode": "case par case" if par_cases else "P (preselections)" if cfg.get("mode") == "presets" else "R %s" % cfg.get("cotes"), "vagues": nb_vagues, "vagues_en_plus": extra, "manques": manques,
             "plafond_flanc": place_soldats["L"], "plafond_front": place_soldats["M"],
             "cour": sum(q for _, q in dans_cour), "cour_places": places}
    return cra, infos


def texte_niveau(info):
    """'8 (11 victoires, encore 3 pour le niveau 9)' pour une tour du royaume vert ; sinon le niveau seul."""
    v = info.get("victoires")
    if v is None:
        return "%s" % info["niveau"]
    k = combat.victoires_avant_niveau_suivant(v)
    return "%s (%d victoire(s), encore %d pour le niveau %d)" % (info["niveau"], v, k, info["niveau"] + 1)


def texte_refus(rep):
    """Pourquoi le jeu a refuse : son code, ou pas de reponse du tout."""
    if not rep:
        return "attaque ignoree par le serveur (pas de reponse)"
    return "code %s, reponse %s" % (rep[1], str(rep[2])[:200])


def texte_armee(cra):
    """Soldats de chaque vague d'un paquet cra, pour le journal d'un refus : 'vague 1 : flanc gauche 5 x 216 + 4 x 212 ; ...'."""
    try:
        res = []
        for i, v in enumerate(cra["A"]):
            cotes = ["%s %s" % (combat.NOMS_COTES[c], " + ".join("%d x %d" % (q, w) for w, q in v[c]["U"] if q > 0))
                     for c in "LMR" if any(q > 0 for _, q in v[c]["U"])]
            if cotes:
                res.append("vague %d : %s" % (i + 1, ", ".join(cotes)))
        n = sum(q for _, q in cra.get("RW") or [] if q > 0)
        return (" ; ".join(res + (["cour %d" % n] if n else [])) or "aucun soldat")[:500]
    except (KeyError, IndexError, TypeError, ValueError):
        return "?"


def texte_vagues(info):
    """'4 vague(s)' ou '2 vague(s) remplie(s) sur 4'."""
    r = info.get("vagues_remplies", info["vagues"])
    t = "%d vague(s)" % info["vagues"] if r >= info["vagues"] else "%d vague(s) remplie(s) sur %d" % (r, info["vagues"])
    p = info.get("petes")
    return t + (" dont pete-engin : %s" % ",".join(str(n) for n in p) if p else "")


def analyser_duree(texte):
    """Duree de fonctionnement demandee : 90m, 45min, 3h, 2h30 -> secondes (de 1 minute a 72 h)."""
    t = texte.strip().lower().replace(" ", "")
    m = re.fullmatch(r"(\d{1,2})h(?:(\d{2})(?:m|min)?)?", t) or re.fullmatch(r"()(\d{1,4})(?:m|min)", t)
    if not m:
        raise ValueError("Ecris une duree comme 90m, 3h ou 2h30.")
    heures, minutes = int(m.group(1) or 0), int(m.group(2) or 0)
    if (m.group(1) and minutes > 59) or not 1 <= heures * 60 + minutes <= 72 * 60:
        raise ValueError("Duree entre 1 minute et 72 h (exemples : 90m, 3h, 2h30).")
    return (heures * 60 + minutes) * 60


def duree(secondes):
    s = int(max(0, secondes))
    if s >= 3600:
        return "%d h %02d min" % (s // 3600, (s % 3600) // 60)
    if s >= 60:
        return "%d min %02d s" % (s // 60, s % 60)
    return "%d s" % s


# ============================================================================== le module
class PasDeReponse(ArretModule):
    """26/12 : le jeu n'a pas repondu au demarrage du module : ce n'est pas un reglage faux, le module reessaie plus tard."""


class EvenementAbsent(PasDeReponse):
    """26/12 : le camp de l'evenement n'est pas la (pas encore commence ?) : le module regarde de nouveau de temps en temps."""


ATTENTE_EVENEMENT = 600                # secondes entre deux regards
ATTENTE_PREPARATION = (60, 120, 300)   # 26/12 : secondes avant un nouvel essai de demarrage quand le jeu n'a pas repondu


async def preparer_ou_attendre(module):
    """Demarrage d'un module qui doit lire le jeu (carte, evenement) : pas de reponse = il reessaie pendant que les autres tournent
    (avant le 26/12 : module pas demarre jusqu'au prochain lancement). Un reglage faux l'arrete toujours."""
    try:
        await module.preparer()
        module.a_preparer, module.preparer_dit = 0, None
        return None
    except PasDeReponse as ex:
        absent = isinstance(ex, EvenementAbsent)
        attente = ATTENTE_EVENEMENT if absent else ATTENTE_PREPARATION[min(module.a_preparer, len(ATTENTE_PREPARATION) - 1)]
        if module.preparer_dit != type(ex):               # dit une fois par raison
            module.preparer_dit = type(ex)
            module._noter("%s Le module attend et regarde de nouveau toutes les %s." % (ex, duree(attente)) if absent else
                          "%s : le module attend et reessaie tout seul." % ex)
        module.a_preparer += 1
        module.preparer_a = module.horloge() + attente
        return attente


class EtatCarte:
    """26/12 : le jeu ne repond plus aux demandes de carte (gaa). Commun a tous les modules de la session : au lieu d'insister (10 s
    d'attente a chaque demande) et de croire les zones perdues, plus aucune demande pendant 30 s, puis 1, 2 et 5 min."""
    PAUSES = (30, 60, 120, 300)
    ZONES_MIN = 3                      # zones differentes sans aucune reponse de suite avant de conclure (une zone seule peut manquer)

    def __init__(self):
        self.jusqua = self.debut = float("-inf")
        self.pauses, self.demandes, self.zones = 0, 0, set()
        self.temoin = None             # (royaume, zone) deja lue : redemandee pour savoir si c'est la carte ou seulement une zone
        self.derniere = float("-inf")  # fin de la derniere lecture (PAUSE_ENTRE_GAA avant la suivante)

    def muette(self, t):
        return t < self.jusqua

    def silence(self, zones, t):
        """Aucune reponse a ces zones -> True si c'est le debut d'un silence (a dire une fois)."""
        self.demandes += 1
        self.zones.update(zones)
        if not self.pauses and (self.demandes < 2 or len(self.zones) < self.ZONES_MIN):
            return False
        self.jusqua = t + self.PAUSES[min(self.pauses, len(self.PAUSES) - 1)]
        self.pauses += 1
        if self.pauses == 1:
            self.debut = t
        return self.pauses == 1

    def repond(self):
        """La carte repond -> True si elle etait muette (a dire)."""
        finie = self.pauses > 0
        self.jusqua = float("-inf")
        self.pauses, self.demandes = 0, 0
        self.zones.clear()
        return finie


class Partage:
    """Etat commun a tous les modules qui tournent dans la MEME session (lanceur commun, src/bot.py).
    Les modules ne se connaissent pas : ils passent seulement par cet objet.
      libre_a        : numero de commandant -> instant ou il revient (un commandant pris par un module est absent pour les autres)
      dernier_envoi  : instant du dernier paquet d'attaque, tous modules confondus (le serveur veut 4 s entre deux attaques)
      reservations   : nom du module -> fonction () -> commandants que CE module garde (les autres modules ne les prennent pas)
      commandants    : nom du module -> liste de ses commandants (pour savoir lesquels sont communs)
      verrouilles    : nom du lanceur -> commandants choisis mais pas debloques (retires au demarrage, affiches dans l'interface)
      routeur        : None, ou fonction(payload) qui donne chaque message de retour (cat) a tous les modules
      priorites      : nom du module -> priorite (plus petit = plus prioritaire ; forteresses avant tours)
      urgences       : nom du module -> fonction () -> True si ce module a une attaque a faire tout de suite
      besoins        : nom du module -> fonction async () -> ce qu'il va depenser (materiaux ; lu par les transferts, 23/12)
      arrivages      : royaume -> {ressource: (instant d'arrivee, quantite)}, tenu par les transferts (lu par materiaux, 23/12)
      relectures     : nom du module -> fonction () -> True pendant qu'il relit ses cibles au demarrage (forteresses, 23/12) : les
                       modules ALTERNENT attaquent entre deux morceaux de cette relecture au lieu d'attendre la fin
      departs        : nom du module -> fonction () -> secondes avant sa prochaine attaque deja prevue, ou None (forteresse qui
                       s'ouvre, 27/12) : les modules moins prioritaires n'envoient rien juste avant (place_a_laisser)
      salves         : nom du module -> fonction () -> secondes avant son prochain depart, ou None (evenements, Daimyo, Tours lev max, 01/01) :
                       seuls les modules MOINS prioritaires attendent (jamais deux modules l'un pour l'autre)
      soldats        : nom du module -> fonction () -> {"x", "y", "kid", "listes"} : soldats de sa prochaine attaque, toute proche (31/12,
                       evenements) ; le module tours les laisse dans ce chateau (voir soldats_a_garder)
      etapes         : nom du module -> duree d'une de ses etapes en s (27/12) : pas commencee si une attaque prevue tombe
                       pendant (depart_bientot)
      pause_joueur   : fonction () -> True quand le joueur joue dans la fenetre du jeu (lanceur, 04/12) : les modules
                       s'arretent entre deux actions, sauf ceux de permis_en_pause (Khan)"""
    ALTERNENT = ("TOURS",)
    # 31/12, choix du joueur : les commandants de ces modules ne servent qu'a eux (ni tours, ni forteresses) ; seule la defense peut en
    # prendre un. Le meme commandant dans deux d'entre eux (lancement refuse d'habitude, bot.commandants_en_double) : le 1er de la liste le garde
    EXCLUSIFS = ("ILES", "BERIMOND", "KHAN", "NOMADES", "DAIMYO", "MONTEE")

    def __init__(self):
        self.libre_a = {}
        self.dernier_envoi = float("-inf")
        self.reservations = {}
        self.commandants = {}
        self.verrouilles = {}
        self.module_du_commandant = {}     # 26/12 : commandant -> NOM_MODULE de sa derniere attaque (interface)
        self.non_demarres = {}             # lanceur (26/12) : module choisi mais pas demarre -> raison
        self.nb_commandants = None         # commandants du joueur, lu au demarrage (None : pas lu)
        self.routeur = None
        self.priorites = {}
        self.urgences = {}
        self.relectures = {}
        self.departs = {}
        self.salves = {}
        self.soldats = {}
        self.etapes = {}
        self.retenus = {}                  # 27/12 : module retenu pour une attaque prevue -> (depuis, derniere fois)
        self.horloge = time.time
        self.besoins = {}
        self.arrivages = {}
        self.royaumes_bloques = set()      # module defense : royaumes attaques (les autres modules y sont en pause)
        self.cibles_gardees = set()        # (royaume, x, y) : tour en montee (sous-module montee), le module tours n'y touche pas
        self.rubis = None                  # rubis du compte (gcu C2)
        self.compte = ""                   # pseudo du compte (achats une fois par jour notes par compte)
        self.pieces = None                 # pieces du compte (message gcu du jeu), None tant qu'on ne les a pas vues
        self.signe_de_vie = lambda: None   # lanceur : met a jour l'etat du bot pendant un long passage (l'interface le voit vivant)
        self.pause_joueur = lambda: False  # lanceur (04/12) : True tant que le joueur joue dans la fenetre du jeu
        self.fin_pause = lambda: None      # lanceur : heure prevue de la reprise (affichee dans l'interface), None hors pause
        self.permis_en_pause = set()       # NOM_MODULE des modules qui continuent pendant cette pause (Khan)
        self.limite_jour = None            # lanceur (23/12) : attaques du jour et limite choisie (limite_attaques.CompteurJour)
        self.au_repos = {}                 # lanceur (26/12) : module qui attend apres une erreur -> heure de sa reprise
        self.signaler = lambda nom, ex: None    # lanceur (26/12) : ecrit dans le journal l'erreur d'une question posee a un module
        self.sauver_etats = lambda: None   # lanceur (29/12) : chaque module ecrit son fichier (commandant libere plus tot que prevu)
        self.carte = EtatCarte()           # 26/12 : le jeu repond-il aux demandes de carte ?
        self._derniers_gardes = {}         # derniers commandants gardes connus (la question a echoue : on garde les memes)

    def _question(self, nom, f, defaut):
        """26/12 : f() d'un AUTRE module (urgence, reservation, relecture) : une erreur chez lui n'arrete pas celui qui demande."""
        try:
            return f()
        except Exception as ex:
            self.signaler(nom, ex)
            return defaut

    def urgent(self, nom):
        """Le module `nom` a-t-il quelque chose a faire tout de suite ? Non s'il attend apres une erreur : il ne passerait pas."""
        f = self.urgences.get(nom)
        return f is not None and self.au_repos.get(nom, 0) <= time.time() and bool(self._question(nom, f, False))

    def gardes_de(self, nom):
        """Commandants gardes en ce moment par le module `nom` (ensemble vide : aucun, ou module absent)."""
        f = self.reservations.get(nom)
        if f is None:
            return set()
        res = self._derniers_gardes[nom] = self._question(nom, lambda: set(f()), self._derniers_gardes.get(nom, set()))
        return set(res)

    def soldats_a_garder(self, nom, kid, x, y):
        """31/12 : [[unites, nombre], ...] a laisser dans ce chateau pour la prochaine attaque des modules plus prioritaires que `nom`."""
        res = []
        for autre, f in list(self.soldats.items()):
            if autre == nom or self.au_repos.get(autre, 0) > time.time() or self.priorites.get(autre, 0) >= self.priorites.get(nom, 0):
                continue
            d = self._question(autre, f, None)
            if d and (d["kid"], d["x"], d["y"]) == (kid, x, y):
                res += d["listes"]
        return res

    def limite_atteinte(self):
        """La limite d'attaques par jour est atteinte (23/12) : plus aucun module n'attaque avant le lendemain."""
        return self.limite_jour is not None and self.limite_jour.atteinte()

    def en_pause(self, nom=None):
        """Le joueur joue dans la fenetre du jeu (04/12) : le module `nom` s'arrete entre deux actions, sauf s'il fait partie
        de permis_en_pause."""
        if nom in self.permis_en_pause:
            return False
        try:
            return bool(self.pause_joueur())
        except Exception:
            return False

    def urgence_prioritaire(self, nom, prevu=True):
        """True si un module PLUS prioritaire que `nom` a une attaque a faire tout de suite (nom doit alors s'interrompre), ou dans
        quelques secondes (prevu, 27/12) : `nom` n'aurait pas fini son etape a temps.
        23/12 : un module ALTERNENT ne s'interrompt pas pour un module qui relit ses cibles au demarrage : il lui laisse la place
        apres chaque attaque (voir a_laisser_passer). Avant, les tours attendaient la fin de la relecture (2 a 3 min)."""
        if self.en_pause(nom):
            return True                    # le joueur joue : on s'arrete ici, la suite au passage d'apres la pause
        p = self.priorites.get(nom)
        if p is None:
            return False
        return any(self.priorites.get(autre, p) < p and self.urgent(autre) for autre in list(self.urgences)
                   if autre != nom and not (nom in self.ALTERNENT and self._relit(autre))) or (prevu and self.depart_bientot(nom))

    def avant_depart(self, nom, tous=False):
        """27/12 : secondes avant la prochaine attaque deja prevue d'un module plus prioritaire que `nom` (tous : de n'importe quel autre) :
        forteresse qui s'ouvre, avec un commandant au chateau. None : rien de prevu."""
        p = self.priorites.get(nom)
        if p is None:
            return None
        restes = [self._question(autre, f, None) for autre, f in list(self.departs.items()) if autre != nom
                  and (tous or self.priorites.get(autre, p) < p) and self.au_repos.get(autre, 0) <= time.time()]
        restes += [self._question(autre, f, None) for autre, f in list(self.salves.items()) if autre != nom
                   and self.priorites.get(autre, p) < p and self.au_repos.get(autre, 0) <= time.time()]
        return min((x for x in restes if x is not None), default=None)

    def depart_bientot(self, nom):
        """27/12 : une attaque prevue tomberait-elle pendant l'etape que `nom` allait commencer (etapes : sa duree) ? Il passe alors juste
        apres elle. Avant : un chateau de Recrutement ou un envoi de Transferts commence 1 s trop tot la retardait de 3 a 10 s."""
        reste = self.avant_depart(nom)
        if reste is None or reste >= self.etapes.get(nom, ETAPE):
            return False
        t = self.horloge()
        depuis, vu = self.retenus.get(nom, (t, t))
        if t - vu > 15:
            depuis = t
        self.retenus[nom] = (depuis, t)
        return t - depuis < RETENU_MAX       # securite : retenu sans arret depuis 2 min, il passe quand meme

    def place_a_laisser(self, nom, maintenant, tous=False):
        """27/12 : une attaque de `nom` envoyee maintenant (ou des que les 4 s sont passees) ferait-elle partir en retard l'attaque
        deja prevue d'un module plus prioritaire ? Forteresse qui s'ouvre dans 2 s : la tour part apres elle, pas juste avant."""
        reste = self.avant_depart(nom, tous)
        envoi = max(0.0, self.dernier_envoi + DELAI_MIN_ATTAQUES - maintenant)
        return reste is not None and reste < envoi + DELAI_MIN_ATTAQUES - 0.5

    def _relit(self, autre):
        f = self.relectures.get(autre)
        return f is not None and self.au_repos.get(autre, 0) <= time.time() and bool(self._question(autre, f, False))

    def a_laisser_passer(self, nom):
        """True si un module plus prioritaire que `nom` relit encore ses cibles (demarrage) : `nom` lui laisse la place apres
        chaque attaque. Le serveur veut 4 s entre deux attaques : un morceau de relecture tient dans cette attente."""
        p = self.priorites.get(nom)
        return p is not None and any(self.priorites.get(autre, p) < p and self._relit(autre) for autre in list(self.relectures)
                                     if autre != nom)

    def gardes_exclusifs(self):
        """Commandants des modules EXCLUSIFS qui attaquent en ce moment."""
        return set().union(*(self.gardes_de(nom) for nom in self.EXCLUSIFS))

    def gardes_par_les_autres(self, nom):
        """Commandants gardes par les modules autres que `nom`. Un module qui relit ses cibles au demarrage (23/12) garde tous ses
        commandants devant les modules ALTERNENT : une forteresse trouvee libre part tout de suite."""
        res = set()
        if nom in self.EXCLUSIFS:
            for autre in ("DEFENSE",) + self.EXCLUSIFS[:self.EXCLUSIFS.index(nom)]:
                res |= self.gardes_de(autre)
            return res
        for autre in list(self.reservations):
            if autre != nom:
                res |= self.gardes_de(autre)
        if nom in self.ALTERNENT:
            for autre in list(self.relectures):
                if autre != nom and self._relit(autre):
                    res |= set(self.commandants.get(autre, ()))
        return res


# 26/12 : ce que le module attend, pour l'interface (une ligne par module), et les lignes d'attente du journal : ces raisons-la
# changent sans arret (une ligne par tour libre en plus ou en moins), elles ne sont donc ecrites qu'une fois tous les REDIRE_ROUTINE
REDIRE_ROUTINE = 900
ATTENTES = {"commandants": "attend le retour d'un commandant", "gardes": "commandants gardés pour un autre module",
            "aucune-tour": "aucune tour libre pour l'instant", "tours-libres": "attaque", "forteresses": "attaque",
            "lecture": "lit la carte", "minuteurs": "lit la carte", "prochaine": "attend la prochaine forteresse",
            "aucune-forteresse": "aucune forteresse dans la distance choisie",
            "pause-prioritaire": "laisse passer un module prioritaire"}
AUTRES_ATTENTES = {"soldats-gardes": "soldats gardés pour l'événement", "sans-soldats": "attend des soldats", "aucun-soldat": "plus de soldats", "carte-muette": "attend la carte du jeu",
                   "defense": "château attaqué : attend", "khan_plein": "attend les attaques du Khan",
                   "khan_credit": "attend une attaque du Khan"}


def famille_attente(cle, familles):
    """"tours-libres-vert 3" -> "tours-libres" (None : pas une de ces familles)."""
    return next((f for f in familles if cle == f or cle.startswith(f + "-")), None)


class ModuleTours:
    CMD_INFO = "adi"               # demande d'infos avant l'attaque : adi (tour) ; abi (forteresse)
    NOM_CIBLE = "tour"             # mot affiche devant les coordonnees de la cible
    NOM_MODULE = "TOURS"           # nom du module dans le message de demarrage
    ATTENTE_APRES_ATTAQUE = 90     # secondes, apres le trajet aller, avant de relire la cible sur la carte
    CARTE_D_ABORD = False          # 27/12 : zones proches relues avant chaque attaque (camps qui changent de place), ou apres (tours)
    DUREE_ETAPE = 2                # 27/12 : s pendant lesquelles il peut ne pas laisser la place (Partage.depart_bientot)
    a_preparer = 0                 # 26/12 : essais de demarrage sans reponse du jeu (0 = demarre), voir preparer_ou_attendre
    preparer_a = 0
    preparer_dit = None            # derniere raison dite (classe de l'exception)

    def texte_preparation(self):
        """Pour l'interface : pourquoi le module n'a pas encore demarre ("" : il marche)."""
        return "" if not self.a_preparer else "l'événement n'a pas commencé" if self.preparer_dit is EvenementAbsent else (
            "le jeu ne répond pas")
    TYPES_CIBLES = (2,)            # types d'objets de la carte que ce module attaque (2 = tour) : voir cible_du_joueur

    def __init__(self, jeu, cfg, sources, effets=None, appris=None, sortie=print, lire=None, vivante=None,
                 simulation=False, max_attaques=None, confirmer=True, horloge=time.time, dormir=asyncio.sleep,
                 journal=JOURNAL_DEFAUT, presets=None, fiches_outils=None, duree_max=None, libre_a=None, partage=None,
                 fichier_etat=JOURNAL_DEFAUT):
        self.jeu, self.cfg, self.effets = jeu, cfg, effets
        jeu.a_garder = ("cat",)    # 27/12 : les arrivees attendent _absorber, meme si un autre module vide les messages avant
        self.duree_max, self.fin = duree_max, None          # secondes de fonctionnement demandees (None = jusqu'a Ctrl+C)
        self.presets, self.fiches_outils = presets, fiches_outils   # mode P : preselections du compte, fiches des outils
        self.sources = sources     # {royaume: {"x","y",...}} : chateau de depart de chaque royaume choisi
        self.appris = appris if appris is not None else charger_chevaux()
        self.sortie, self.lire, self.vivante = sortie, lire, vivante
        self.simulation, self.max_attaques = simulation, max_attaques
        self.a_confirmer = confirmer and not simulation
        self.horloge, self.dormir = horloge, dormir
        self.partage = partage if partage is not None else Partage()   # etat commun aux modules de la session
        self.journal = FICHIER_JOURNAL if journal is JOURNAL_DEFAUT else journal
        self.libre_a = libre_a if libre_a is not None else self.partage.libre_a   # numero de commandant -> instant ou il revient
        self.royaume_du_commandant = {}   # commandant -> royaume de sa derniere attaque (ses soldats y reviennent)
        self.deplacement_verif = float("-inf")
        self.deplacement_absent_note, self.deplacement_rubis = False, None
        self.deplacement_deja_note = None      # journee pour laquelle "deja actif aujourd'hui" est deja ecrit
        self.fichier_effets = os.path.join(DOSSIER_CAPTURES, "effets.json")
        self.zones_ratees = 0      # relectures de la carte ratees de suite (avant une attaque)
        self.unites = None         # fiches des unites (items.json) : complement des preselections par la plus forte attaque
        self.restriction = None    # None, ou fonction -> commandants que ce module n'a pas le droit de prendre (en plus des reservations du partage)
        self.engagees = {}      # (royaume, x, y) -> instant jusqu'auquel on ne retouche pas la tour
        self.absents = set()       # numeros absents de la liste du jeu
        self.en_route = {}         # (royaume, x, y) de la tour -> (numero de commandant, instant d'arrivee prevu)
        self.bilans = {}           # (royaume, x, y) -> (identifiant, victoires, defaites) du commandant au depart (combat ou pas, 01/12)
        self.attend_soldats = False    # plus de soldats nulle part, deja dit
        self.sans_stock_suite = {}     # royaume -> fois de suite sans soldats (remis a 0 par une attaque)
        self.gardes_fin = {}       # 31/12 : royaume -> fin de sa mise de cote quand les soldats sont gardes pour un evenement
        self.gardes_dits = {}      # royaume -> derniere fois que c'est ecrit dans le journal
        self.sans_stock = {}       # royaume -> instant jusqu'auquel on le laisse de cote (plus de soldat dans son chateau)
        self.refus_cibles = {}     # (royaume, x, y) -> nombre de fois ou le serveur a ignore une attaque sur cette cible
        self.sans_info = {}        # (royaume, x, y) -> demandes d'infos (adi/abi) restees sans reponse de suite
        self.pas_prete = {}        # (royaume, x, y) -> 1er refus code 95 (essais toutes les 3 s)
        self.retards = []          # retards du jeu sur le minuteur de la carte (secondes)
        self.refus_dits = set()    # 27/12 : cibles refusees (code 95) deja dites dans le journal
        self.pas_prete_carte = {}  # (royaume, x, y) -> derniere relecture de sa zone pendant ces essais
        self.nb_attaques = 0
        self.par_royaume = {}      # royaume -> [attaques lancees, cibles differentes touchees] (tableau de bord, 14/11)
        self.echecs = 0
        self._dernier_msg = ("", 0)
        self._routine = {}        # famille de messages d'attente -> heure ou elle a ete ecrite (REDIRE_ROUTINE)
        self.attend_quoi = ""     # ce que le module attend (interface)
        self.cache = {}            # royaume -> {zone: (instant de lecture, {(x, y): entree})} : zones deja lues (les tours ne bougent pas)
        self.cran = {}             # royaume -> nombre de couronnes deja lues
        self.proches_relues = float("-inf")    # 27/12 : derniere relecture des zones proches
        self.lues_a = {}           # 27/12 : zone de la derniere lecture -> (heure de la demande, heure de la reponse)
        self.calme_jusqua = float("inf")       # 27/12 : aucun commandant ne repart avant (ventes)
        self.zones_a_reprendre = {}    # 26/12 : (royaume, zone) sans reponse a la lecture de sa couronne -> instant ou la redemander
        self.raisons = {}          # zone -> pourquoi elle n'a pas ete lue (derniere lecture par lots)
        self._place_laissee = False    # passage arrete apres une attaque pour un module qui relit ses cibles : la suite aussitot
        self._suite = False            # ce passage est la suite du precedent (le nombre de tours libres a deja ete dit)
        self._crans = {}           # royaume -> [[zones de la couronne 0], [couronne 1], ...]
        self.refus_commandant = {}  # commandant -> cibles refusees de suite pour lui (2 = il n'est sans doute pas au chateau)
        self.deja_signale_pris = {}   # commandant -> deja signale "deja utilise" (code 256) : message une seule fois
        self.niveau_joueur = None  # niveau + niveau legendaire du joueur (jaa, puis messages gxp) : places de la cour (30/11)
        self._niveau_demande = float("-inf")
        self._ecoute_niveau = False
        self.sans_cour = set()     # commandants dont le jeu a refuse la cour remplie (ce lancement) : ils partent sans cour
        self.cour_refusee = False  # cour refusee pour COUR_REFUSEE_MAX commandants : cour vide pour tout ce lancement
        self.echelles = {}         # royaume -> echelles en bois dans le chateau de depart (lu dans adi / sbp)
        self.achat_pause = {}      # royaume -> instant avant lequel on ne retente pas d'acheter des echelles
        self.vente_prochaine = self.horloge()    # 09/12 : prochain essai de vente de l'equipement
        self.ventes_en_cours = set()     # 24/12 : "equipement", "gemmes" : lots commences, a finir meme si la place est revenue
        self.places_relire = 0      # heure ou redemander la place libre au jeu (au lancement, puis VENTE_RELIRE)
        self.tables_vente = False   # vente.charger, lu a la premiere vente (None = items.json illisible)
        self.objets_refuses = set()      # objets que le jeu a refuse de vendre : plus essayes pendant ce lancement
        self.pleins_dits = set()    # inventaires presque pleins sans rien a vendre, deja dits
        self.nb_vendus = 0
        self.gemmes_prochaine = self.horloge()   # 20/12 : prochain essai de vente des gemmes
        self.gemmes_refusees = set()     # gemmes que le jeu a refuse de vendre : plus essayees pendant ce lancement
        self.gemmes_inconnues_dites = False
        self.echelles_dites = {}   # royaume -> heure du dernier « plus d'echelles »
        self.refus_suite = []      # commandants des refus consecutifs (tous commandants confondus)
        # 26/12 : de quoi payer le voyage, et refus passagers du jeu (code 90)
        self.pause_envoi, self.pause_envoi_texte = 0, ""      # aucune attaque avant cet instant ; pourquoi (interface)
        self.pauses_dites = set()  # raisons deja ecrites (jusqu'a la prochaine attaque partie)
        self.suite_90, self.refus_90 = 0, {}      # refus 90 de suite ; par cible
        self.sans_plumes_dit = False
        self.cases_sans_bonus = set()       # case par case : commandants dont le jeu a refuse les soldats en plus du bonus
        self.a_pied = set()        # royaumes ou le cheval en pieces a ete refuse a la place des plumes : a pied
        # armees encore en route au lancement precedent : gardees dans captures/etat_<module>.json (pas de journal = tests : rien)
        if fichier_etat is JOURNAL_DEFAUT:
            fichier_etat = os.path.join(DOSSIER_CAPTURES, "etat_%s.json" % self.NOM_MODULE.lower()) if self.journal else None
        self.fichier_etat = fichier_etat
        self._charger_etat()

    # ---------------------------------------------------------------- armees en route : gardees d'un lancement a l'autre
    def _charger_etat(self):
        """Au demarrage : commandants encore partis, tours deja visees (lancement precedent arrete ou plante). Sans ce fichier,
        le bot croirait tous les commandants au chateau et le serveur ignorerait ses attaques."""
        if not self.fichier_etat:
            return
        try:
            with open(self.fichier_etat, encoding="utf-8") as f:
                d = json.load(f)
            t = self.horloge()
            if t - float(d.get("sauve", 0)) > 4 * 3600:
                return
            self._etat_lu = d
            partis = 0
            for p, v in (d.get("libre_a") or {}).items():
                p, v = int(p), float(v)
                if v > t and p in self.cfg.get("commandants", []):
                    self.libre_a[p] = max(self.libre_a.get(p, 0), v)
                    partis += 1
            for kid, x, y, pos, arr in d.get("en_route") or []:
                if float(arr) > t - 3600:
                    self.en_route[(int(kid), int(x), int(y))] = (int(pos), float(arr))
            for kid, x, y, v in d.get("engagees") or []:
                if float(v) > t:
                    self.engagees[(int(kid), int(x), int(y))] = float(v)
            for kid, x, y, lid, w, dd in d.get("bilans") or []:
                cle = (int(kid), int(x), int(y))
                if cle in self.en_route:
                    self.bilans[cle] = (int(lid), int(w), int(dd))
        except (OSError, ValueError, TypeError, KeyError):
            return
        if partis or self.engagees:
            self._noter("   reprise du lancement precedent : %d commandant(s) encore en route, %d cible(s) deja visees (laissees de cote)."
                        % (partis, len(self.engagees)))

    _etat_lu = None                # fichier du lancement precedent (4 h au plus), pour ce qu'un module y ajoute

    def _etat_en_plus(self):
        """29/12 : ce qu'un module garde en plus dans son fichier d'etat."""
        return {}

    def _sauver_etat(self):
        if not self.fichier_etat:
            return
        t = self.horloge()
        d = {"sauve": t,
             "libre_a": {str(p): v for p, v in self.libre_a.items() if v > t and p in self.cfg.get("commandants", [])},
             "en_route": [[k[0], k[1], k[2], pos, arr] for k, (pos, arr) in self.en_route.items()],
             "bilans": [[k[0], k[1], k[2]] + list(v) for k, v in self.bilans.items() if k in self.en_route],
             "engagees": [[k[0], k[1], k[2], v] for k, v in self.engagees.items() if v > t]}
        d.update(self._etat_en_plus())
        try:
            os.makedirs(os.path.dirname(self.fichier_etat), exist_ok=True)
            tmp = self.fichier_etat + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, self.fichier_etat)
        except OSError:
            pass

    # ---------------------------------------------------------------- armees en route : verifiees dans le jeu au lancement (18/11)
    def a_verifier(self):
        """True si ce module a des commandants a verifier dans le jeu. 29/12 : toujours, meme si le lancement precedent n'a rien note
        (attaque partie juste avant la coupure, ou a la main pendant que le bot etait arrete)."""
        return bool(self.en_route) or bool(self.cfg.get("commandants"))

    def en_vol(self):
        """Commandants dont l'armee n'est pas encore arrivee, d'apres le bot (verification au lancement, 29/12)."""
        t = self.horloge()
        return {pos for pos, arrivee in self.en_route.values() if arrivee > t + 5}

    async def _lire_gam(self):
        """Tous les mouvements du jeu : [elements de M], ou None. 29/12 : la liste peut arriver en plusieurs messages gam (le jeu les
        ajoute les uns aux autres) ; le bot ne lisait que le premier et croyait les autres commandants rentres."""
        await self._vider()
        await self.jeu.envoyer("gam", {})
        res, fin, r = None, self.horloge() + 15, await self.jeu.attendre("gam", 15)
        while r:
            d = T.json_ou_none(r[2]) if r[1] == 0 else None
            if isinstance(d, dict) and isinstance(d.get("M"), list):
                res = (res or []) + d["M"]
            r = await self.jeu.attendre("gam", GAM_SUITE) if self.horloge() < fin else None
        return res

    async def lire_armees_en_cours(self, attendus=()):
        """Nos armees en mouvement d'apres le jeu (voir armees_du_joueur) ; None si une reponse manque. attendus : commandants qui
        doivent y etre ; s'il en manque, la liste est demandee une 2e fois et completee."""
        reps = {}
        for cmd, params, attendu in (("jca", {"CID": -1, "KID": 0}, "jaa"), ("gli", {}, "gli")):
            await self._vider()
            await self.jeu.envoyer(cmd, params)
            r = await self.jeu.attendre(attendu, 15)
            if not r or r[1] != 0:
                return None
            reps[cmd] = T.json_ou_none(r[2])
        par_mid, armees = {}, None
        for _ in range(2):
            lus = await self._lire_gam()
            if lus is None:
                break
            for i, e in enumerate(lus):
                m = e.get("M") if isinstance(e, dict) else None
                mid = m.get("MID") if isinstance(m, dict) else None
                par_mid[mid if isinstance(mid, int) else ("?", len(par_mid), i)] = e       # le plus recent remplace
            armees = armees_du_joueur(reps["jca"], reps["gli"], {"M": list(par_mid.values())})
            if armees is None or not set(attendus) - set(armees):
                break
        return armees

    def _attaques_inconnues(self, armees, t):
        """29/12 : armees parties vers une cible de ce module sans que le bot l'ait note (reponse perdue dans la coupure, attaque a la
        main pendant l'arret) : cible laissee de cote, et retour du commandant lu a l'arrivee comme pour les autres."""
        for p, ms in armees.items():
            for m in ms:
                ta = m["ta"]
                if m["d"] == 1 or len(ta) < 3 or ta[0] not in self.TYPES_CIBLES:
                    continue
                cle = (m["kid"], ta[1], ta[2])
                if not all(isinstance(v, int) for v in cle) or cle in self.en_route or not self._cible_suivie(cle):
                    continue
                self.engagees[cle] = max(self.engagees.get(cle, 0), t + m["reste"] + self.ATTENTE_APRES_ATTAQUE)
                if p in self.cfg.get("commandants", []) and not any(pos == p for pos, _ in self.en_route.values()):
                    self.en_route[cle] = (p, t + m["reste"])

    def verifier_en_route(self, armees, complete=False):
        """Au lancement : ou sont les commandants, d'apres les mouvements du jeu ? armees : {numero: [mouvements]} (armees_du_joueur).
        Le jeu montre une armee qui rentre : libre a la fin de ce trajet (attaque annulee si elle n'etait pas arrivee, 18/11).
        29/12 : un commandant ABSENT de la liste n'est plus cru rentre (liste incomplete : "deja utilise" en serie apres une coupure) :
        il garde l'heure prevue. Seule exception : liste complete (toutes les armees en vol y sont) et la sienne etait arrivee.
        -> nombre de commandants dont l'etat a change."""
        t = self.horloge()
        changes, pas_vus = 0, []
        self._attaques_inconnues(armees, t)
        for p in sorted(set(self.cfg.get("commandants", []))):
            v = self.libre_a.get(p, 0)
            cibles = [k for k, (pos, _) in self.en_route.items() if pos == p]
            ms = armees.get(p, [])
            if v <= t and not cibles and not ms:
                continue
            aller = [m for m in ms if m["d"] != 1 and len(m["ta"]) >= 3]
            if not ms and not (complete and all(self.en_route[k][1] <= t for k in cibles)):
                if v > t:
                    pas_vus.append(p)
                continue
            if aller and (not cibles or any(m["ta"][1:3] == [k[1], k[2]] and m["kid"] in (None, k[0]) for k in cibles for m in aller)):
                fin = max(m["reste"] for m in aller)          # toujours en route : pris au moins jusqu'a son retour
                mini = t + (2 * fin + 15 if fin > 0 else COMMANDANT_PRIS)
                if v <= t or fin > 0 and v < mini:
                    self.libre_a[p] = mini
                    changes += 1
                    if v <= t:
                        self._noter("   commandant %d : deja en route d'apres le jeu, pris jusqu'a son retour." % p)
                continue
            annulees = []
            for k in cibles:
                self.bilans.pop(k, None)
                if self.en_route.pop(k)[1] > t:               # pas arrivee : attaque annulee, la cible redevient libre
                    self.engagees.pop(k, None)
                    annulees.append(k)
            fin = max((m["reste"] for m in ms), default=0)
            if not ms:
                self.libre_a.pop(p, None)
                etat = "au chateau d'apres le jeu, de nouveau libre"
            elif not aller:
                self.libre_a[p] = t + fin + 1
                etat = "il rentre au chateau, libre dans %s" % duree(fin + 1)
            else:
                self.libre_a[p] = max(v, t + 2 * fin + 15)    # parti ailleurs (a la main) : pris jusqu'a son retour
                etat = "parti ailleurs (en dehors du bot), pris jusqu'a son retour"
            changes += 1
            if not annulees and (not ms and v <= t or not cibles and abs(v - self.libre_a.get(p, 0)) < 5):
                continue                                      # rien de neuf (retour deja passe, ou deja dit par un autre module)
            if annulees:
                self._noter("   commandant %d : attaque annulee (%s) ; %s." % (
                    p, ", ".join("%s (%d,%d) de nouveau attaquable" % (self.NOM_CIBLE, k[1], k[2]) for k in annulees), etat))
            else:
                self._noter("   commandant %d : %s." % (p, etat))
        if pas_vus:
            self._noter("   commandant(s) %s : pas dans la liste du jeu, gardes comme partis jusqu'a l'heure prevue (le dernier dans %s)."
                        % (";".join(map(str, pas_vus)), duree(max(self.libre_a[p] for p in pas_vus) - t)))
        if changes:
            self._sauver_etat()
        return changes

    def cible_du_joueur(self, envoi):
        """04/12 : le joueur a lance une attaque A LA MAIN dans la page du jeu (envoi : voir Jeu.envois_joueur). Si c'est une
        cible de ce module, le bot ne l'attaque pas : elle est laissee de cote jusqu'a l'arrivee de cette armee, plus le delai
        habituel apres une attaque (forteresses : les 3 h de delai personnel). -> True si c'etait une cible de ce module."""
        kid, x, y = envoi.get("kid"), envoi.get("x"), envoi.get("y")
        if envoi.get("type") not in self.TYPES_CIBLES or not all(isinstance(v, int) for v in (kid, x, y)):
            return False
        cle = (kid, x, y)
        if not self._cible_suivie(cle):
            return False
        tt = envoi.get("tt") if isinstance(envoi.get("tt"), (int, float)) else 0
        jusqua = envoi.get("t", self.horloge()) + tt + self.ATTENTE_APRES_ATTAQUE
        self.engagees[cle] = max(self.engagees.get(cle, 0), jusqua)
        self._sauver_etat()
        self._noter("   %s %s (%d,%d) : attaque lancee a la main, le bot ne l'attaque pas (cible laissee de cote pendant %s)."
                    % (self.NOM_CIBLE, ROYAUMES.get(kid, "?"), x, y, duree(jusqua - self.horloge())))
        return True

    def _cible_suivie(self, cle):
        """La cible est-elle de celles que ce module attaque ? Tours : dans un des royaumes choisis."""
        return cle[0] in (self.cfg.get("royaumes") or ())

    @property
    def dernier_envoi(self):
        """Instant du dernier paquet cra envoye (par n'importe quel module de la session)."""
        return self.partage.dernier_envoi

    @dernier_envoi.setter
    def dernier_envoi(self, t):
        self.partage.dernier_envoi = t

    # ---------------------------------------------------------------- affichage / journal
    def _noter(self, texte):
        self.sortie(texte)
        if self.journal:
            try:
                os.makedirs(os.path.dirname(self.journal), exist_ok=True)
                with open(self.journal, "a", encoding="utf-8") as f:
                    f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.horloge())), texte.strip()))
            except OSError:
                pass

    def _manques_a_dire(self, info, nb):
        """31/12 : ce qui manque dans cette attaque (nb lignes au plus). Plus d'echelles : une fois par heure et par royaume, pas a chaque attaque."""
        autres = [m for m in info["manques"] if not m.endswith(combat.SANS_ECHELLES)]
        kid, t = info.get("kid"), self.horloge()
        if len(autres) < len(info["manques"]) and t - self.echelles_dites.get(kid, -ECHELLES_REDIRE) >= ECHELLES_REDIRE:
            self.echelles_dites[kid] = t
            autres.insert(0, "royaume %s : plus assez d'echelles en stock, des attaques partent sans (redit dans 1 h si ca dure)" % ROYAUMES.get(kid, kid))
        return autres[:nb]

    def _attente_msg(self, cle, texte, redire=300):
        """Affiche un message d'attente seulement quand la raison change (ou toutes les `redire` secondes)."""
        t = self.horloge()
        if self.attend_soldats and cle != "aucun-soldat":
            return                                        # 26/12 : deja dit ; ses essais toutes les 10 min n'ecrivent rien
        famille = famille_attente(cle, ATTENTES)
        if famille:
            self.attend_quoi = ATTENTES[famille]
            if self._routine_a_dire(famille):
                self.sortie(texte)
            return
        self.attend_quoi = AUTRES_ATTENTES.get(famille_attente(cle, AUTRES_ATTENTES), self.attend_quoi)
        if cle != self._dernier_msg[0] or t - self._dernier_msg[1] > redire:
            self.sortie(texte)
            self._dernier_msg = (cle, t)

    def _routine_a_dire(self, famille):
        """Cette famille de messages n'a pas ete ecrite depuis REDIRE_ROUTINE ? (et la note comme ecrite)"""
        t = self.horloge()
        if t - self._routine.get(famille, float("-inf")) < REDIRE_ROUTINE:
            return False
        self._routine[famille] = t
        return True

    def activite(self):
        """Pour l'interface (bot_etat.json) : {"dehors": commandants partis pour ce module, "retour": heure du 1er retour,
        "texte": ce que le module attend}. Ne demande rien au jeu."""
        t = self.horloge()
        a_moi = {p for p, nom in self.partage.module_du_commandant.items() if nom == self.NOM_MODULE}
        a_moi |= {pos for pos, _ in self.en_route.values()}
        retours = [self.libre_a[p] for p in a_moi if self.libre_a.get(p, 0) > t]
        return {"dehors": len(retours), "retour": min(retours) if retours else None,
                "texte": self.texte_preparation() or self._texte_pause() or self.attend_quoi}

    def _texte_pause(self):
        return self.pause_envoi_texte if self._envoi_en_pause() else ""

    # ---------------------------------------------------------------- retour des commandants
    def _compter(self, kid, cle):
        e = self.par_royaume.setdefault(kid, [0, set()])
        e[0] += 1
        e[1].add(cle)
        self.sans_stock_suite.pop(kid, None)              # une attaque est partie : il y a des soldats
        self.attend_soldats = False

    def attaques_par_royaume(self):
        """Pour le tableau de bord (bot_etat.json) : {royaume: [attaques, cibles differentes]}."""
        return {str(k): [n, len(c)] for k, (n, c) in sorted(self.par_royaume.items())}

    def _resultat_combat(self, cle, sa, avant=None, apres=None):
        """Message cat de l'armee arrivee sur la cible `cle` (SA = la cible apres le combat ; avant / apres = bilan_commandant
        au depart et a l'arrivee). Les forteresses comptent les vrais combats (01/12) ; rien pour les tours."""
        return None

    async def _vider(self):
        """Vide les messages recus, apres avoir lu ceux qui annoncent le retour d'un commandant (cat)."""
        self.partage.signe_de_vie()                 # chaque demande au jeu prouve que le bot travaille
        await self._absorber()
        await self.jeu.vider()

    async def _absorber(self):
        rel = getattr(self.jeu, "relever", None)
        if rel is not None:
            await rel()
        restant = []
        for m in list(self.jeu.recus):
            if m[0] == "cat":
                (self.partage.routeur or self._retour)(m[2])      # lanceur commun : chaque module reconnait ses armees
            else:
                if m[0] == "gcu" and m[1] == 0:
                    self._noter_pieces(T.json_ou_none(m[2]))
                restant.append(m)
        self.jeu.recus[:] = restant

    def _retour(self, payload):
        """Message cat : l'armee est arrivee sur la tour ; M.TT = duree REELLE du retour (D = 1), souvent plus courte
        que l'aller. Le commandant est libre a (arrivee prevue + TT du retour)."""
        d = T.json_ou_none(payload) or {}
        m = (d.get("A") or {}).get("M") or {}
        sa = m.get("SA") or []
        tt = m.get("TT")
        if m.get("D") != 1 or len(sa) < 3 or not isinstance(tt, (int, float)):
            return
        kid = m.get("KID", sa[6] if len(sa) == 7 else sa[7] if len(sa) >= 8 else None)   # royaume du combat (2 royaumes : memes x, y)
        cle = next((c for c in self.en_route if c[1:] == (sa[1], sa[2]) and kid in (None, c[0])), None)
        if cle is None:
            return
        pos, arrivee = self.en_route.pop(cle)
        self.libre_a[pos] = min(arrivee, self.horloge()) + tt + 1      # (27/12 : reponse lente a l'envoi : arrivee avant l'heure prevue)
        self._resultat_combat(cle, sa, self.bilans.pop(cle, None), bilan_commandant(((d.get("A") or {}).get("UM") or {}).get("L")))
        self._sauver_etat()
        self._noter("   commandant %d : arrive sur la tour %s (%d,%d), retour en %d s -> libre dans %s"
                    % (pos, ROYAUMES.get(cle[0], "?"), sa[1], sa[2], tt, duree(self.libre_a[pos] - self.horloge())))

    # ---------------------------------------------------------------- carte
    def _reglages(self, kid):
        """Reglages propres au royaume `kid` (mode, soldat, cheval, rayon...)."""
        return self.cfg["reglages"][str(kid)]

    def _royaumes_actifs(self):
        """Royaumes choisis qui ont encore des soldats (ceux en pause 'sans stock' sont laisses de cote) et ou il n'y a pas
        d'attaque en cours (module defense : pause sur ce royaume)."""
        bloques = getattr(self.partage, "royaumes_bloques", None) or ()
        return [k for k in self._royaumes_avec_stock() if k not in bloques]

    def _royaumes_avec_stock(self):
        self._reprendre_retours()
        t = self.horloge()
        return [k for k in self.cfg["royaumes"] if self.sans_stock.get(k, 0) <= t]

    def _reprendre_retours(self):
        """Royaume laisse de cote faute de soldats : des qu'un commandant parti de ce royaume est rentre (ses soldats avec lui),
        le royaume est repris tout de suite, sans attendre la fin des 5 minutes."""
        t = self.horloge()
        for kid, fin in list(self.sans_stock.items()):
            if fin <= t or self.gardes_fin.get(kid) == fin:
                continue
            debut = fin - self._pause_stock(kid)
            rentres = [p for p, k in self.royaume_du_commandant.items() if k == kid and debut < self.libre_a.get(p, 0) <= t]
            if rentres:
                del self.sans_stock[kid]
                self._noter("   soldats revenus au %s (commandant %s) : le royaume est repris."
                            % (ROYAUMES.get(kid, kid), ";".join(str(p) for p in sorted(rentres))))

    def _pause_stock(self, kid):
        """Duree de la mise de cote en cours : 5 min la 1re fois, puis 10 min tant qu'il n'y a pas de soldats (26/12)."""
        return PAUSE_SANS_STOCK * min(2, max(1, self.sans_stock_suite.get(kid, 1)))

    def _mettre_sans_stock(self, kid, raison):
        """Plus de soldats dans ce chateau : royaume laisse de cote. Dit la 1re fois seulement (jusqu'a la prochaine attaque)."""
        n = self.sans_stock_suite[kid] = self.sans_stock_suite.get(kid, 0) + 1
        self.sans_stock[kid] = self.horloge() + self._pause_stock(kid)
        if n == 1:
            self._noter("   %s Ce royaume est laisse de cote ; le bot regarde de nouveau toutes les 5 a 10 min." % raison)

    def _attendre_gardes(self, kid, raison):
        """31/12 : les soldats de ce chateau attendent l'attaque d'un evenement : nouvel essai tres vite (ceux en trop peuvent partir)."""
        t = self.horloge()
        self.sans_stock[kid] = self.gardes_fin[kid] = t + PAUSE_GARDES
        if t - self.gardes_dits.get(kid, float("-inf")) >= REDIRE_ROUTINE:
            self.gardes_dits[kid] = t
            self._noter("   %s" % raison)

    def _soldats_en_route(self):
        """True si au moins un commandant (de n'importe quel module) est parti et doit revenir avec ses soldats."""
        t = self.horloge()
        return any(v > t for v in self.libre_a.values())

    def _centre(self, kid):
        """Chateau autour duquel la carte est lue : celui de depart (les corbeaux de sang surchargent cette methode)."""
        return self.sources[kid]

    def _chevaux(self, kid):
        """Reglages du cheval, au depart du chateau de ce royaume (un avant-poste a sa propre ecurie : adapter_chevaux).
        26/12 : plus de plumes : le cheval en pieces a la place ("remplace"), jusqu'a ce qu'il y en ait de nouveau."""
        res = dict(self.appris, **(self.sources[kid].get("cheval") or {}))
        if not sans_plumes(self.jeu):
            self.sans_plumes_dit = False
        elif res.get("C") and (res.get("F") or {}).get("PTT"):
            res["F"] = dict(A_PIED, remplace="a pied") if kid in self.a_pied else dict(res["C"], remplace="C")
        return res

    # ---------------------------------------------------------------- 26/12 : attaque pas payable, ou refus passager
    def _envoi_en_pause(self):
        return self.horloge() < self.pause_envoi

    def _pauser_envoi(self, secondes, cle, texte, interface):
        """Aucune attaque pendant `secondes` ; ecrit une seule fois jusqu'a la prochaine attaque partie."""
        self.pause_envoi, self.pause_envoi_texte = self.horloge() + secondes, interface
        if cle not in self.pauses_dites:
            self.pauses_dites.add(cle)
            self._noter(texte)

    def _pas_payable(self, cra, info):
        """Juste avant l'envoi : True s'il n'y a pas assez de pieces (le module attend). Dit aussi le remplacement des plumes."""
        if info.get("sans_plumes") and not self.sans_plumes_dit:
            self.sans_plumes_dit = True
            self._noter("   PLUS DE PLUMES : %s, jusqu'a ce que tu en aies de nouveau."
                        % ("les armees partent a pied" if info.get("cheval") == "a pied" else "cheval en pieces a la place"))
        manque = pieces_manquantes(self.jeu, self.partage, cra)
        if manque is None:
            return False
        self._pauser_envoi(PAUSE_SANS_PIECES, "pieces", "   PAS ASSEZ DE PIECES pour attaquer (%s, il en faut jusqu'a %s) : rien n'est envoye, le "
                           "module repart des qu'il y en a assez." % tuple(f"{x:,}".replace(",", " ") for x in manque),
                           "pas assez de pièces pour attaquer")
        return True

    def _attaque_partie(self):
        self.suite_90 = 0
        self.refus_90.clear()
        self.pauses_dites.clear()

    def _refus_passager(self, rep, info, cle):
        """Attaque refusee pour une raison qui ne vient ni de la cible ni du commandant : True (cible et commandant restent libres)."""
        code = rep[1] if rep else None
        if code == CODE_SANS_MONNAIE and info.get("cheval") == "F":
            noter_sans_plumes(self.jeu)
            return sans_plumes(self.jeu)                  # aussitot avec le cheval en pieces
        if code in (CODE_SANS_PIECES, CODE_SANS_MONNAIE):
            self._pauser_envoi(PAUSE_SANS_PIECES, "pieces", "   PAS ASSEZ DE PIECES pour attaquer d'apres le jeu (code %s) : le module repart des "
                               "qu'il y en a assez." % code, "pas assez de pièces pour attaquer")
            return True
        if code == CODE_ARMEE_IMPOSSIBLE:
            self.suite_90 += 1
            n = self.refus_90[cle] = self.refus_90.get(cle, 0) + 1
            pause = PAUSES_90[min(self.suite_90, len(PAUSES_90)) - 1]
            self._pauser_envoi(pause, "90", "   le jeu ne laisse pas partir d'armee pour l'instant (code 90) : meme cible reessayee dans %s." % duree(pause),
                               "le jeu ne laisse pas partir d'armée pour l'instant")
            if n >= ESSAIS_90:
                self.refus_90.pop(cle)
                self.engagees[cle] = self.horloge() + CIBLE_90
                self._noter("   cible (%d,%d) : %d refus de suite (code 90), laissee de cote %s." % (cle[1], cle[2], n, duree(CIBLE_90)))
            return True
        if (rep and code and info.get("sans_plumes") and info.get("cheval") == "C" and cle[0] not in self.a_pied
                and code not in (CODE_PAS_PRETE, CODE_TROP_DE_SOLDATS) + CODES_COMMANDANT_PRIS):
            self.a_pied.add(cle[0])                       # ecurie trop petite pour ce cheval ?
            self._noter("   cheval en pieces refuse a la place des plumes (code %s) : essai a pied." % code)
            return True
        return False

    def _couronnes(self, kid):
        """Zones de 13x13 autour du chateau du royaume, rangees par couronnes de 13 cases (0 = autour du chateau, 1 = de 13 a 26...)."""
        if kid not in self._crans:
            src, rayon = self._centre(kid), self._reglages(kid)["rayon"]
            niveaux = {}
            for z in T.carres(src["x"], src["y"], rayon):
                dx = max(z[0] - src["x"], 0, src["x"] - z[2])
                dy = max(z[1] - src["y"], 0, src["y"] - z[3])
                d = math.hypot(dx, dy)
                if d <= rayon:
                    niveaux.setdefault(int(d // LARGEUR_CRAN), []).append((d, math.hypot((z[0] + z[2]) / 2 - src["x"], (z[1] + z[3]) / 2 - src["y"]), z))
            self._crans[kid] = [[z for _, _, z in sorted(niveaux.get(k, []))] for k in range(max(niveaux) + 1)] if niveaux else []
        return self._crans[kid]

    def carte_muette(self):
        """True tant qu'on ne redemande pas la carte au jeu (il ne repondait plus, 26/12)."""
        return self.partage.carte.muette(self.horloge())

    async def _temoin_repond(self):
        """Redemande une zone deja lue : True si le jeu donne toujours la carte."""
        kid, c = self.partage.carte.temoin
        await self._vider()
        await self.jeu.envoyer("gaa", {"KID": kid, "AX1": c[0], "AY1": c[1], "AX2": c[2], "AY2": c[3]})
        return bool(await self.jeu.attendre("gaa", 5))

    def _attendre_carte(self):
        """Carte muette, rien d'autre a faire : secondes avant le passage suivant (60 au plus)."""
        self._attente_msg("carte-muette", "En attente de la carte : le jeu ne la donne pas pour l'instant.")
        return min(60, max(1, self.partage.carte.jusqua - self.horloge()))

    async def _demander_zones(self, kid, carres, delai=10):
        """Plusieurs zones de 13x13 cases demandees d'un coup (LOT_ZONES a la fois, sans attendre chaque reponse, comme le jeu)
        -> {zone: objets de la carte, ou None si pas lue (raison dans self.raisons[zone])}.
        Chaque reponse est rattachee a sa zone par les positions des objets qu'elle contient (le jeu repond dans l'ordre et
        seulement avec les objets de la zone ; une reponse a une demande du jeu lui-meme, pour une autre zone, est ignoree)."""
        res, self.lues_a, demandees = {}, {}, {}
        for i in range(0, len(carres), LOT_ZONES):
            lot = list(carres[i:i + LOT_ZONES])
            if self.carte_muette():                      # 26/12 : le jeu ne repond plus : on n'insiste pas
                res.update((c, None) for c in lot)
                self.raisons.update((c, "le jeu ne donne plus la carte") for c in lot)
                continue
            recu, carte = False, self.partage.carte
            reste = carte.derniere + T.PAUSE_ENTRE_GAA - self.horloge()
            if 0 < reste <= T.PAUSE_ENTRE_GAA:           # 27/12 : avant la lecture suivante, plus apres celle-ci (l'attaque attendait)
                await self.dormir(reste)
            if carte.pauses and carte.temoin and not await self._temoin_repond():
                carte.silence(lot, self.horloge())       # toujours muette : 5 s perdues, pas 10 s par lot
                res.update((c, None) for c in lot)
                self.raisons.update((c, "le jeu ne donne plus la carte") for c in lot)
                continue
            await self._vider()
            for c in lot:
                demandees[c] = self.horloge()
                await self.jeu.envoyer("gaa", {"KID": kid, "AX1": c[0], "AY1": c[1], "AX2": c[2], "AY2": c[3]})
            attente, vides, mauvaise = list(lot), [], None
            for _ in range(len(lot) + 6):
                if not attente:
                    break
                rep = await self.jeu.attendre("gaa", delai)
                if not rep:
                    break
                recu = True
                d = T.json_ou_none(rep[2])
                if rep[1] != 0 or not isinstance(d, dict):
                    c = attente.pop(0)                   # erreur : le jeu repond dans l'ordre des demandes
                    res[c] = None
                    self.raisons[c] = "le jeu repond par une erreur (code %s) : %s" % (rep[1], str(rep[2])[:70])
                    continue
                ai = d.get("AI", [])
                if d.get("KID", kid) != kid or not isinstance(ai, list):
                    mauvaise = "reponse pour un autre royaume ou sans liste d'objets (KID %s)" % d.get("KID")
                    continue
                pos = [(e[1], e[2]) for e in ai if isinstance(e, list) and len(e) >= 3 and isinstance(e[1], int) and isinstance(e[2], int)]
                if pos:
                    score, c = max((sum(1 for x, y in pos if z[0] <= x <= z[2] and z[1] <= y <= z[3]), -n, z)
                                   for n, z in enumerate(attente))[0::2]
                    if score == 0:
                        continue                         # zone demandee par le jeu lui-meme (carte affichee) : pas a nous
                else:
                    c = attente[0]                       # zone vide : rien pour la reconnaitre, sauf l'ordre des reponses
                    vides.append(c)
                attente.remove(c)
                res[c] = ai
                self.lues_a[c] = (demandees[c], self.horloge())
            if attente:                                  # une reponse s'est perdue : on ne sait plus a qui sont les reponses vides
                attente += vides
            for c in attente:
                res[c] = None
                self.raisons[c] = mauvaise or "pas de reponse en %d s" % delai
            if recu:
                lue = next((c for c in lot if res.get(c) is not None), None)
                carte.temoin = carte.temoin if lue is None else (kid, lue)
            elif carte.demandes and carte.temoin:        # les zones de ce lot ne repondent pas ; et une zone deja lue ?
                recu = await self._temoin_repond()
            if recu:
                debut = carte.debut
                if carte.repond():
                    self._noter("   le jeu donne de nouveau la carte (silence de %s)." % duree(self.horloge() - debut))
            elif carte.silence(lot, self.horloge()):
                self._noter("   le jeu ne donne plus la carte : nouvel essai dans %s, puis de moins en moins souvent ; rien n'est "
                            "perdu, les autres actions continuent." % duree(carte.PAUSES[0]))
            carte.derniere = self.horloge()
        return res

    def _heure_lecture(self, z):
        """27/12 : heure des minuteurs d'une zone qui vient d'etre lue. Avant : l'heure ou tout le lot etait traite ; une seule reponse lente
        ou perdue (jusqu'a 6 s) decalait d'autant l'ouverture de toutes les forteresses du lot."""
        demandee, recue = self.lues_a.get(z) or (self.horloge(),) * 2
        return min(recue, demandee + REPONSE_NORMALE)

    def _garder_zone(self, kid, z, ai):
        """Zone lue -> cache. Seulement les objets DE la zone : une tour gardee dans deux zones garderait une copie perimee (cause
        du blocage du 03/11 : la copie la disait libre, la verification non)."""
        self.cache.setdefault(kid, {})[z] = (self._heure_lecture(z), {(e[1], e[2]): e for e in ai
                                                                    if isinstance(e, list) and len(e) >= 3
                                                                    and isinstance(e[1], int) and isinstance(e[2], int)
                                                                    and z[0] <= e[1] <= z[2] and z[1] <= e[2] <= z[3]})

    async def _lire_zone(self, kid, z):
        """Lit une zone de la carte ; met a jour le cache. Renvoie True si le jeu a repondu (2 essais)."""
        for essai in range(2):
            if essai and self.carte_muette():
                break
            ai = (await self._demander_zones(kid, [z], 10 if essai == 0 else 6))[z]
            if ai is not None:
                self._garder_zone(kid, z, ai)
                return True
            self.raison_zone = self.raisons.get(z, "pas de reponse du jeu")
        return False

    async def _lire_cran(self, kid):
        """Lit la couronne suivante (13 cases de plus autour du chateau) du royaume. 26/12 : la couronne n'est comptee lue qu'a la
        fin (passage interrompu, carte muette : la suite la prochaine fois) ; une zone sans reponse est redemandee plus tard."""
        k = self.cran.get(kid, 0)
        zones = [z for z in self._couronnes(kid)[k] if z not in self.cache.get(kid, {})]
        debut, ratees = self.horloge(), 0
        lues = await self._demander_zones(kid, zones)     # 23/12 : par lots de 8 (avant : une zone a la fois, 4 fois plus long)
        for z in zones:
            if lues.get(z) is not None:
                self._garder_zone(kid, z, lues[z])
        for z in zones:
            if lues.get(z) is None and not await self._lire_zone(kid, z):       # pas de reponse dans le lot : redemandee seule
                if self.carte_muette():
                    return
                ratees += 1
                self.zones_a_reprendre[(kid, z)] = self.horloge() + REPRENDRE_ZONE
        self.cran[kid] = k + 1
        if k > 0:
            self.sortie("   carte du royaume %d (%s) elargie jusqu'a %d cases (%d zone(s)%s, %s)."
                        % (kid, ROYAUMES[kid], (k + 1) * LARGEUR_CRAN, len(zones),
                           ", %d sans reponse du jeu" % ratees if ratees else "", duree(self.horloge() - debut)))

    async def _rafraichir_proches(self):
        """Relit quelques zones DEJA lues dont la lecture date de plus de RELIRE_TOURS secondes, les plus proches du chateau
        d'abord (couronne par couronne) : un minuteur de tour raccourci dans le jeu (acceleration) est ainsi vu en 1 a 2 min
        quand un commandant attend, sans relire toute la carte."""
        if self.partage.urgence_prioritaire(self.NOM_MODULE):
            return
        t = self.horloge()
        a_relire = []
        for kid in self._royaumes_actifs():
            lues = self.cache.get(kid, {})
            for rang, zones in enumerate(self._couronnes(kid)[:self.cran.get(kid, 0)]):
                for ordre, z in enumerate(zones):
                    if z in lues and t - lues[z][0] >= RELIRE_TOURS:
                        a_relire.append((rang, ordre, kid, z))
        for _, _, kid, z in sorted(a_relire)[:ZONES_RELUES_PAR_PASSAGE]:
            await self._lire_zone(kid, z)
        dues = [c for c, quand in self.zones_a_reprendre.items() if quand <= t]
        if dues and not self.carte_muette():
            kid = dues[0][0]                                  # un seul lot par passage (15 s au plus)
            lues = await self._demander_zones(kid, [z for k, z in dues if k == kid][:LOT_ZONES])
            for z, ai in lues.items():
                if ai is not None:
                    self._garder_zone(kid, z, ai)
                    del self.zones_a_reprendre[(kid, z)]
                elif not self.carte_muette():
                    self.zones_a_reprendre[(kid, z)] = self.horloge() + REPRENDRE_ZONE

    def _tours_libres(self):
        """[(distance, royaume, entree)] : tours libres dans les zones deja lues (minuteur ecoule depuis la lecture), pas engagees."""
        t, res = self.horloge(), []
        for kid, (lu, e) in self._tours_connues().items():
            src = self.sources[kid[0]]
            if (e[3] == -1 and combat.niveau_reel(kid[0], 2, e[4]) >= self.cfg.get("niveau_min", 0)
                    and lu + max(0, e[5]) <= t + 1 and kid not in self.engagees
                    and kid not in (getattr(self.partage, "cibles_gardees", None) or ())):
                res.append((math.hypot(e[1] - src["x"], e[2] - src["y"]), kid[0], e))
        res.sort(key=lambda c: c[0])          # la plus proche d'abord, peu importe le royaume
        return res

    def _tours_connues(self):
        """{(royaume, x, y): (instant de lecture, entree)} : chaque tour UNE seule fois (sa lecture la plus recente), dans le
        rayon de son royaume."""
        res = {}
        for kid in self._royaumes_actifs():
            src, rayon = self.sources[kid], self._reglages(kid)["rayon"]
            for lu, entrees in self.cache.get(kid, {}).values():
                for e in entrees.values():
                    if e[0] == 2 and len(e) >= 7 and math.hypot(e[1] - src["x"], e[2] - src["y"]) <= rayon:
                        cle = (kid, e[1], e[2])
                        if cle not in res or lu > res[cle][0]:
                            res[cle] = (lu, e)
        return res

    def texte_carte(self, kid, libres=None):
        """'vert : 7 libre(s) sur 108 connue(s), carte lue jusqu'a 26 cases sur 100'."""
        rayon = self._reglages(kid)["rayon"]
        lu = min(rayon, self.cran.get(kid, 0) * LARGEUR_CRAN)
        n = sum(1 for k, (_, e) in self._tours_connues().items() if k[0] == kid and e[3] == -1)
        return "%s : %s%d connue(s), carte lue jusqu'a %d cases sur %d" % (
            ROYAUMES[kid], "%d libre(s) sur " % libres if libres is not None else "", n, lu, rayon)

    def _prochaine_tour(self):
        """Secondes avant la prochaine tour qui se libere (zones deja lues ; memes conditions que _tours_libres), ou None."""
        t, mini = self.horloge(), self.cfg.get("niveau_min", 0)
        gardees = getattr(self.partage, "cibles_gardees", None) or ()
        d = [max(lu + max(0, e[5]), self.engagees.get(k, 0)) - t for k, (lu, e) in self._tours_connues().items()
             if e[3] == -1 and k not in gardees and combat.niveau_reel(k[0], 2, e[4]) >= mini]
        return min((x for x in d if x > 0), default=None)

    async def candidates(self, besoin):
        """Tours libres, la carte etant lue couronne par couronne autour du chateau : on n'elargit que s'il y a moins de
        tours libres que de commandants prets (`besoin`) et qu'il reste des zones a lire."""
        while True:
            cands = self._tours_libres()
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                return cands                                  # (urgence d'un module prioritaire : on n'elargit pas maintenant)
            # distance de la `besoin`-ieme tour libre la plus proche : un royaume dont la carte n'est pas lue jusque-la peut
            # cacher des tours plus proches -> on lit sa couronne suivante (tous les royaumes avancent ensemble)
            seuil = cands[besoin - 1][0] if len(cands) >= besoin else float("inf")
            suivants = [(self.cran.get(k, 0), k) for k in self._royaumes_actifs()
                        if self.cran.get(k, 0) < len(self._couronnes(k)) and self.cran.get(k, 0) * LARGEUR_CRAN < seuil]
            if not suivants:
                return cands
            await self._lire_cran(min(suivants)[1])           # le royaume dont la prochaine couronne est la plus proche
            if self.carte_muette():
                return self._tours_libres()

    async def _verifier_tour(self, cand):
        """Relit la zone de la tour juste avant l'attaque (elle a pu changer) : renvoie l'entree a jour, ou None si plus libre."""
        d, kid, e = cand
        z = next((z for z in self.cache.get(kid, {}) if z[0] <= e[1] <= z[2] and z[1] <= e[2] <= z[3]), None)
        if z is None or not await self._lire_zone(kid, z):
            self.engagees[(kid, e[1], e[2])] = self.horloge() + 60
            self.zones_ratees += 1
            self._noter("   tour %s (%d,%d) : la carte n'a pas pu etre relue (%s), tour sautee 1 min."
                        % (ROYAUMES.get(kid, kid), e[1], e[2], getattr(self, "raison_zone", "zone inconnue")))
            return None
        self.zones_ratees = 0
        frais = self.cache[kid][z][1].get((e[1], e[2]))
        if frais is None or frais[0] != 2 or frais[3] != -1 or frais[5] > 0:
            # pas libre : mise de cote jusqu'a la fin de son delai, meme si une autre lecture la disait libre ; delai pas connu : 2 min
            # (27/12 : avant, 2 min au moins, meme pour une tour qui se libere dans 1 s)
            delai = frais[5] if frais is not None and len(frais) > 5 and isinstance(frais[5], (int, float)) and frais[5] > 0 else 0
            self.engagees[(kid, e[1], e[2])] = self.horloge() + (max(1, delai) if delai and frais[0] == 2 and frais[3] == -1
                                                                 else max(120, delai))
            return None
        return frais

    # ---------------------------------------------------------------- une attaque
    async def _demander_infos(self, cx, cy, tx, ty, kid, vus):
        """Infos d'attaque de la cible (adi / abi) ; pas de reponse : un 2e essai (le jeu en perd parfois une)."""
        rep = None
        for essai in range(2):
            await self._vider()
            await self.jeu.envoyer(self.CMD_INFO, {"SX": cx, "SY": cy, "TX": tx, "TY": ty, "KID": kid})
            rep = await self.jeu.attendre(self.CMD_INFO, 15 if essai == 0 else 10)
            if rep:
                break
            vus |= {m[0] for m in self.jeu.recus}
        return rep

    def _noter_retard(self, cle, exact):
        """Retard du jeu sur la carte (liberation reelle - fin du minuteur), pour demander les infos juste au bon moment.
        exact : liberee apres des refus (retard mesure) ; sinon acceptee du premier coup : la prochaine sera demandee un peu plus tot."""
        f = getattr(self, "fort", {}).get(cle)
        if not f:
            return
        r, attendu = self.horloge() - f["dispo"], self.retard_jeu()
        if 0 <= r <= (60 if exact else attendu + 2):
            self.retards = (self.retards + [r if exact else max(RETARD_NORMAL, attendu - 1)])[-RETARDS_GARDES:]

    def retard_jeu(self):
        """Secondes a attendre apres la fin du minuteur de la carte : RETARD_NORMAL, ou plus si 8 des 9 dernieres se sont ouvertes en
        retard. Si c'est un peu tot, le jeu refuse et le bot reessaie 1 s plus tard. 27/12 : une seule en retard suffisait ; dans les
        8 lancements du journal, une des premieres forteresses s'ouvrait 2 a 7 s en retard et retardait toutes les suivantes."""
        z = sorted(self.retards + [RETARD_NORMAL] * (RETARDS_GARDES - len(self.retards)))
        return max(RETARD_NORMAL, min(30, z[1]))

    async def attaquer(self, pos, tour, kid):
        if self.partage.en_pause(self.NOM_MODULE):
            return False                   # 04/12 : le joueur joue dans la fenetre du jeu : rien n'est demande ni envoye
        cx, cy = self.sources[kid]["x"], self.sources[kid]["y"]
        tx, ty = tour[1], tour[2]
        cle = (kid, tx, ty)
        nom = "%s %s (%d,%d)" % (self.NOM_CIBLE, ROYAUMES[kid], tx, ty)
        vus, demande = set(), self.horloge()
        rep = await self._demander_infos(cx, cy, tx, ty, kid, vus)
        if rep and rep[1] == CODE_PAS_PRETE and not self.sans_info.get(cle):
            # la carte la dit libre, le jeu non. Ouverte a l'instant : le jeu a quelques secondes de retard, on redemande chaque
            # seconde pour partir au plus tot (premier arrive), sans bloquer les autres attaques ; carte relue apres 15 s, puis toutes
            # les 30 s. Ouverte depuis plus longtemps (27/12 : 42 fois sur 50) : un autre joueur l'a battue depuis la derniere
            # lecture de sa zone : elle est relue tout de suite
            t = self.horloge()
            debut = self.pas_prete.setdefault(cle, t)
            if t - debut < ESSAIS_RAPIDES_MAX:
                verdict, ouverte = None, getattr(self, "fort", {}).get(cle, {}).get("dispo", t)
                if ((t - debut >= CARTE_APRES or t - ouverte >= OUVERTE_DEPUIS)
                        and t - self.pas_prete_carte.get(cle, float("-inf")) >= 30):
                    self.pas_prete_carte[cle] = t
                    verdict = await self._apres_sans_info(cle)
                if verdict:
                    self.pas_prete.pop(cle, None)
                    self._noter("   %s : %s." % (nom, verdict))
                    self._sauver_etat()
                    return False
                self.engagees[cle] = max(t + 0.3, demande + (ESSAI_TRES_RAPIDE if t - debut < DUREE_TRES_RAPIDE else ESSAI_RAPIDE))
                if t - debut >= DIRE_REFUS and cle not in self.refus_dits:
                    self.refus_dits.add(cle)
                    self._noter("   %s : pas encore ouverte dans le jeu (code %d), nouvel essai toutes les secondes." % (nom, rep[1]))
                return False
            self.pas_prete.pop(cle, None)
            self.pas_prete_carte.pop(cle, None)
        if not rep or rep[1] != 0:
            # le jeu ne donne pas les infos d'une cible deja attaquee / prise par un autre joueur (la carte la dit encore libre
            # jusqu'a sa prochaine relecture) : 1 min, puis 5 min, 15 min, 30 min, pour ne pas bloquer les autres attaques
            n = self.sans_info[cle] = self.sans_info.get(cle, 0) + 1
            pause = SANS_INFO_PAUSES[min(n, len(SANS_INFO_PAUSES)) - 1]
            self.engagees[cle] = self.horloge() + pause
            verdict = await self._apres_sans_info(cle)      # forteresses : relecture immediate de sa zone de la carte
            if verdict:
                self.sans_info.pop(cle, None)
                self._noter("   %s : %s." % (nom, verdict))
                self._sauver_etat()
                return False
            if rep and rep[1] == CODE_PAS_PRETE:
                self._noter("   %s : toujours refusee par le jeu (code %d)%s : sans doute prise par un autre joueur ; nouvel "
                            "essai dans %s." % (nom, rep[1], " apres %s d'essais" % duree(ESSAIS_RAPIDES_MAX) if n == 1 else
                                                " (%de fois)" % n, duree(pause)))
                self._sauver_etat()
                return False
            self._noter("   %s : pas de reponse correcte aux infos d'attaque (%s)%s, on la saute %s."
                        % (nom, str(rep)[:120] if rep else "aucune reponse en 2 essais ; messages recus pendant l'attente : %s"
                           % (", ".join(sorted(vus)) or "aucun"),
                           " ; %de fois de suite : sans doute deja attaquee ou prise par un autre joueur" % n if n >= 2 else "",
                           duree(pause)))
            self._sauver_etat()
            return False
        self.sans_info.pop(cle, None)
        if cle in self.pas_prete:
            debut = self.pas_prete.pop(cle)
            if cle in self.refus_dits:
                self.refus_dits.discard(cle)
                self._noter("   %s : liberee par le jeu apres %s d'attente." % (nom, duree(self.horloge() - debut)))
            self.pas_prete_carte.pop(cle, None)
            self._noter_retard(cle, exact=True)
        else:
            self._noter_retard(cle, exact=False)
        adi = T.json_ou_none(rep[2]) or {}
        if isinstance((adi.get("gui") or {}).get("I"), list):
            self.echelles[kid] = combat.inventaire_depuis_adi(adi["gui"]["I"]).get(ID_ECHELLE, 0)
            # option achat d'echelles : stock trop bas -> achat AVANT de partir (sinon l'attaque partirait sans echelles),
            # puis infos relues pour construire l'attaque avec le nouveau stock
            if self.echelles[kid] < ECHELLES_SEUIL and await self._acheter_echelles([kid]):
                rep2 = await self._demander_infos(cx, cy, tx, ty, kid, set())
                adi2 = T.json_ou_none(rep2[2]) if rep2 and rep2[1] == 0 else None
                if isinstance(adi2, dict) and isinstance((adi2.get("gui") or {}).get("I"), list):
                    adi = adi2
                    self.echelles[kid] = combat.inventaire_depuis_adi(adi["gui"]["I"]).get(ID_ECHELLE, 0)
        await self._assurer_niveau()
        try:
            cra, info = self._construire(adi, pos, tour, kid, (cx, cy))
        except CibleEnAttente as e:
            self.engagees[cle] = self.horloge() + e.secondes + 30
            self._noter("   %s : %s, on la laisse de cote %s."
                        % (nom, e.texte or "pas attaquable pour le moment", duree(e.secondes + 30)))
            return False
        except SoldatsGardes as e:
            self._attendre_gardes(kid, e)
            return False
        except PlusDeSoldats as e:
            self._mettre_sans_stock(kid, e)
            return False
        except ValueError as e:
            self.absents.add(pos)
            self._noter("   %s : ce numero est ignore." % e)
            return False
        for m in self._manques_a_dire(info, 3):
            self._noter("   ATTENTION : " + m)
        if self.a_confirmer:
            await self._confirmer(cra, info, tour)
        if self.simulation:
            self._noter("[SIMULATION] commandant %d (%s) -> %s niv %s, dist %.1f, mode %s, soldat %s, cheval %s%s, %d vague(s) : paquet NON envoye"
                        % (pos, info["nom"], nom, info["niveau"], info["distance"], info["mode"], info["soldat"], info["cheval"],
                           " (reglage non appris)" if info["cheval_inconnu"] else "", info["vagues"]))
            self.libre_a[pos] = self.horloge() + 120
            self.engagees[cle] = self.horloge() + 3600
            self.nb_attaques += 1
            self._compter(kid, cle)
            return True
        reste = self.dernier_envoi + DELAI_MIN_ATTAQUES - self.horloge()
        if reste > 0:                      # script trop rapide : on attend juste ce qu'il manque pour avoir 4 s
            await self.dormir(reste)
            if self._ceder():
                return False               # un module prioritaire est devenu urgent pendant l'attente : il passe d'abord (rien n'est envoye)
        elif self.partage.place_a_laisser(self.NOM_MODULE, self.horloge()):
            return False                   # 27/12 : une forteresse s'ouvre dans moins de 4 s : elle d'abord
        if self.partage.en_pause(self.NOM_MODULE) or self.partage.limite_atteinte():
            return False                   # 04/12 : le joueur vient de se mettre a jouer (ou limite du jour, 23/12) : rien n'est envoye
        if self._pas_payable(cra, info):
            return False
        await self._vider()
        await self.jeu.envoyer("cra", cra)
        self.dernier_envoi = self.horloge()
        rep = await self.jeu.attendre("cra", 15)
        d = T.json_ou_none(rep[2]) if rep else None
        if rep and rep[1] == 0 and isinstance(d, dict) and "AAM" in d:
            tt = (d["AAM"].get("M") or {}).get("TT") or 60
            self._attaque_partie()
            self.echecs = 0
            self.nb_attaques += 1
            self._compter(kid, cle)
            # borne haute de securite (aller + retour identiques) ; remplacee par la vraie duree des l'arrivee (message cat)
            self.libre_a[pos] = self.horloge() + 2 * tt + 15
            self.royaume_du_commandant[pos] = kid
            self.partage.module_du_commandant[pos] = self.NOM_MODULE
            self.en_route[cle] = (pos, self.horloge() + tt)
            if info.get("bilan"):
                self.bilans[cle] = info["bilan"]
            else:
                self.bilans.pop(cle, None)
            self.engagees[cle] = self.horloge() + tt + self.ATTENTE_APRES_ATTAQUE
            self._noter("ATTAQUE %d : commandant %d (%s) -> %s niv %s, dist %.1f, mode %s, soldat %s, cheval %s, %s%s, trajet %s s"
                        % (self.nb_attaques, pos, info["nom"], nom, info["niveau"], info["distance"], info["mode"], info["soldat"], info["cheval"],
                           texte_vagues(info), ", " + texte_cour(info) if info.get("cour") else "", tt))
            self.refus_commandant.pop(pos, None)
            self.deja_signale_pris.pop(pos, None)
            self.refus_suite = []
            if kid in self.echelles:                    # echelles parties avec l'attaque (le prochain adi donne le vrai stock)
                try:
                    self.echelles[kid] -= sum(q for v in cra["A"] for c in ("L", "M", "R") for w, q in v[c]["T"] if w == ID_ECHELLE)
                except (KeyError, TypeError, ValueError):
                    pass
            self._sauver_etat()
            return True
        if rep and rep[1] == CODE_TROP_DE_SOLDATS and self._refus_du_bonus(pos, info):
            return await self.attaquer(pos, tour, kid)
        if rep and rep[1] == CODE_TROP_DE_SOLDATS and self._cour_refusee_par(pos, info):
            return await self.attaquer(pos, tour, kid)      # aussitot, sans cour (les vagues, elles, sont acceptees d'habitude)
        if rep and rep[1] == CODE_COMMANDANT_PRIS:
            # 16/11 : le jeu dit que CE commandant est deja utilise (parti a la main, depuis un autre appareil...) : la cible n'y
            # est pour rien. Avant, elle etait laissee de cote 30 min et le commandant retente aussitot ailleurs.
            self.engagees.pop(cle, None)
            self.refus_commandant.pop(pos, None)
            self.libre_a[pos] = self.horloge() + COMMANDANT_PRIS
            if not self.deja_signale_pris.get(pos):
                self._noter("   commandant %d : le jeu dit qu'il est deja utilise (parti en dehors du bot ?). Il est mis de cote %s puis "
                            "reessaye ; %s reste dans la liste pour les autres commandants." % (pos, duree(COMMANDANT_PRIS), nom))
            self.deja_signale_pris[pos] = True
            self._sauver_etat()
            return False
        if self._refus_passager(rep, info, cle):
            return False
        self.echecs += 1
        self.refus_suite.append(pos)
        deja = self.refus_commandant.setdefault(pos, [])
        deja.append(cle)
        if len(deja) >= 2:
            # 2 refus de suite pour le MEME commandant sur 2 cibles differentes : c'est lui qui n'est pas disponible (encore en
            # route, parti a la main...). On le met de cote 3 min et on rend ses cibles a la liste.
            for c in deja[:-1]:
                self.engagees.pop(c, None)
                if self.refus_cibles.get(c, 0) > 0:
                    self.refus_cibles[c] -= 1
            self.refus_commandant[pos] = []
            self.libre_a[pos] = self.horloge() + COMMANDANT_REFUSE
            self._noter("   REFUS : commandant %d -> %s : %s, 2e refus de suite pour ce commandant sur une autre cible%s. Armee : %s. "
                        "Commandant mis de cote %s, ses cibles sont remises dans la liste."
                        % (pos, nom, texte_refus(rep), "" if rep else " : il n'est sans doute pas au chateau (encore en route ?)",
                           texte_armee(cra), duree(COMMANDANT_REFUSE)))
            self._sauver_etat()
            return self._arret_si_trop_de_refus()
        # le probleme vient de la CIBLE (le meme refus pour tous les commandants) : on la laisse de cote, le commandant reste libre
        n = self.refus_cibles[cle] = self.refus_cibles.get(cle, 0) + 1
        pause = CIBLE_REFUSEE[min(n, len(CIBLE_REFUSEE)) - 1]
        self.engagees[cle] = self.horloge() + pause
        self._noter("   REFUS : commandant %d -> %s niv %s : %s. Armee : %s ; %s. Cible laissee de cote %s, le commandant "
                    "reste disponible pour une autre cible."
                    % (pos, nom, texte_niveau(info),
                       texte_refus(rep), texte_armee(cra), texte_vagues(info), duree(pause)))
        self._sauver_etat()
        return self._arret_si_trop_de_refus()

    def _arret_si_trop_de_refus(self):
        """Arret du module seulement si le serveur refuse tout : REFUS_MAX refus de suite, avec au moins 3 commandants differents."""
        if len(self.refus_suite) >= REFUS_MAX and len(set(self.refus_suite)) >= 3:
            raise ArretModule("%d refus de suite avec %d commandants differents : le module s'arrete pour ne pas insister. Regarde "
                              "les messages du serveur ci-dessus (ou captures/journal_tours.txt)." % (len(self.refus_suite), len(set(self.refus_suite))))
        return False

    def _noter_pieces(self, d):
        """Message gcu (ou bloc gcu d'une reponse) : {"C1": pieces, "C2": rubis}."""
        if isinstance(d, dict) and isinstance(d.get("C1"), (int, float)) and not isinstance(d.get("C1"), bool):
            self.partage.pieces = int(d["C1"])
        if isinstance(d, dict) and isinstance(d.get("C2"), (int, float)) and not isinstance(d.get("C2"), bool):
            self.partage.rubis = int(d["C2"])

    # ---------------------------------------------------------------- deplacement accelere (effet global, rubis)
    def _journee(self):
        """Journee d'achat du deplacement accelere : elle commence a 8h30 (heure du PC)."""
        h, m = RESET_DEPLACEMENT
        return time.strftime("%Y-%m-%d", time.localtime(self.horloge() - (h * 3600 + m * 60)))

    def _prochain_reset(self):
        """Prochain 8h30 (heure du PC) : avant, inutile de reverifier une fois l'achat fait."""
        h, m = RESET_DEPLACEMENT
        lt = time.localtime(self.horloge())
        r = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
        return r if r > self.horloge() else time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, h, m, 0, 0, 0, -1))

    def _effets(self):
        try:
            with open(self.fichier_effets, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _deplacement_fait(self, jour, cle, raison=None):
        """Deplacement accelere actif pour cette journee : note dans effets.json, plus de verification avant 8h30."""
        effets = self._effets()
        if effets.get(cle) != jour:
            effets[cle] = jour
            try:
                os.makedirs(os.path.dirname(self.fichier_effets), exist_ok=True)
                with open(self.fichier_effets, "w", encoding="utf-8") as f:
                    json.dump(effets, f)
            except OSError:
                pass
        self.deplacement_absent_note = False
        self.deplacement_verif = self._prochain_reset() + 30           # plus de verification avant 8h30
        if raison and self.deplacement_deja_note != jour:
            self.deplacement_deja_note = jour
            self._noter("   deplacement accelere deja actif aujourd'hui (%s) : je ne m'en occupe plus avant %dh%02d."
                        % (raison, RESET_DEPLACEMENT[0], RESET_DEPLACEMENT[1]))

    def _journee_de(self, t):
        h, m = RESET_DEPLACEMENT
        return time.strftime("%Y-%m-%d", time.localtime(t - (h * 3600 + m * 60)))

    async def _deplacement_accelere(self):
        """Option : achete le deplacement accelere (+50 %) une fois par journee, des que le jeu le propose. Verifie d'abord
        s'il est deja actif (achete par le bot, ou a la main : message bie du jeu, ou prix refuse code 1) : alors plus rien
        jusqu'a 8h30 (03/12)."""
        if not self.cfg.get("deplacement_accelere") or self.horloge() < self.deplacement_verif:
            return
        self.deplacement_verif = self.horloge() + VERIF_DEPLACEMENT
        jour, cle = self._journee(), str(getattr(self.partage, "compte", "") or "compte")
        if self._effets().get(cle) == jour:
            self._deplacement_fait(jour, cle, "achete par le bot")    # deja achete : plus rien a faire avant 8h30
            return
        boostes = getattr(self.jeu, "effets_boostes", None)          # (heure, [effets]) du dernier message bie
        if (isinstance(boostes, tuple) and EFFET_DEPLACEMENT in boostes[1]
                and self._journee_de(min(boostes[0], self.horloge())) == jour):
            self._deplacement_fait(jour, cle, "le jeu l'indique")
            return
        if self.partage.urgence_prioritaire(self.NOM_MODULE):
            self.deplacement_verif = self.horloge() + 30
            return
        try:
            await self._vider()
            await self.jeu.envoyer("usg", {})
            rep = await self.jeu.attendre("usg", 8)
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            if not isinstance(d, dict) or EFFET_DEPLACEMENT not in (d.get("SGE") or []):
                if not self.deplacement_absent_note:
                    self._noter("   deplacement accelere : pas encore disponible ; je reverifie toutes les %d min."
                                % (VERIF_DEPLACEMENT // 60))
                    self.deplacement_absent_note = True
                return
            if self.simulation:
                self._noter("[SIMULATION] le deplacement accelere serait achete (%d rubis)." % PRIX_DEPLACEMENT_MAX)
                return
            if self.deplacement_rubis is not None:            # 30/12 : pas assez de rubis la derniere fois : redemande quand il y en a plus
                if self.partage.rubis is None:
                    await self._demander_pieces()
                if self.partage.rubis is not None and self.partage.rubis <= self.deplacement_rubis:
                    return
                self.deplacement_rubis = None
            await self._vider()
            await self.jeu.envoyer("agb", {"GEID": EFFET_DEPLACEMENT})
            rep = await self.jeu.attendre("agb", 8)
            d = T.json_ou_none(rep[2]) if rep else None
            prix = d.get("CC2T") if isinstance(d, dict) else None
            if rep and rep[1] == 1:                    # deja actif (achete a la main) : le jeu refuse de redonner le prix
                self._deplacement_fait(jour, cle, "achete a la main ? le jeu refuse de donner le prix, code 1")
                return
            if rep and rep[1] == CODE_SANS_RUBIS:
                if self.partage.rubis is None:
                    await self._demander_pieces()
                self.deplacement_rubis = self.partage.rubis
                self._noter("   deplacement accelere NON achete : pas assez de rubis (%s) ; je redemande quand tu en as plus."
                            % ("?" if self.partage.rubis is None else self.partage.rubis))
                return
            if not rep or rep[1] != 440 or not isinstance(prix, int):
                self._noter("   deplacement accelere : le jeu ne donne pas le prix (%s) ; nouvel essai dans %d min."
                            % ("code %s" % rep[1] if rep else "pas de reponse", VERIF_DEPLACEMENT // 60))
                return
            if prix > PRIX_DEPLACEMENT_MAX:
                self._noter("   deplacement accelere NON achete : le jeu demande %d rubis (plus de %d)." % (prix, PRIX_DEPLACEMENT_MAX))
                return
            rubis = getattr(self.partage, "rubis", None)
            if rubis is None:
                await self._demander_pieces()
                rubis = getattr(self.partage, "rubis", None)
            if rubis is not None and rubis < prix:
                self.deplacement_rubis = prix - 1
                self._noter("   deplacement accelere NON achete : %d rubis, il en faut %d." % (rubis, prix))
                return
            await self._vider()
            await self.jeu.envoyer("agb", {"cmdID": "agb", "GEID": EFFET_DEPLACEMENT, "CC2T": prix})
            rep = await self.jeu.attendre("agb", 8)
            await self._absorber()
            if rep and rep[1] == 0:
                self._deplacement_fait(jour, cle)
                self.deplacement_deja_note = jour
                self._noter("DEPLACEMENT ACCELERE achete (+50 %% de vitesse, %d rubis ; rubis restants : %s). Prochain achat apres %dh%02d."
                            % (prix, getattr(self.partage, "rubis", "?"), RESET_DEPLACEMENT[0], RESET_DEPLACEMENT[1]))
            else:
                self._noter("   achat du deplacement accelere refuse par le jeu (%s) ; nouvel essai dans %d min."
                            % ("code %s" % rep[1] if rep else "pas de reponse", VERIF_DEPLACEMENT // 60))
        except T.ErreurCDP:
            pass

    # ---------------------------------------------------------------- vente automatique de l'equipement (09/12) et des gemmes (20/12)
    async def _vente_utile(self, genre):
        """24/12 : vrai si l'inventaire ("equipement" ou "gemmes") est presque plein, ou si une vente par lots est commencee. Le jeu
        annonce la place libre tout seul (esl) ; elle n'est demandee qu'au lancement et une fois par heure. Jeu muet : un passage
        toutes les 10 min, comme avant."""
        if genre in self.ventes_en_cours:
            return True
        if self.horloge() >= self.places_relire:
            self.places_relire = self.horloge() + VENTE_RELIRE
            await self._vider()
            await self.jeu.envoyer("esl", {})
            rep = await self.jeu.attendre("esl", 5)
            lues = vente.lire_places(T.json_ou_none(rep[2])) if rep and rep[1] == 0 else None
            self.jeu.places = lues or getattr(self.jeu, "places", None)
        places = getattr(self.jeu, "places", None)
        return places is None or vente.presque_plein(places[genre])

    def _compter_places(self, genre, occupees):
        """Inventaire lu : la place libre est connue exactement."""
        places = getattr(self.jeu, "places", None)
        if places is not None:
            places[genre] = (max(0, places[genre][1] - occupees), places[genre][1])

    def _moment_de_vendre(self, depuis):
        """27/12 : lot a vendre maintenant (0 : pas le moment). Personne n'attaque pendant une vente : seulement quand aucun commandant ne
        repart bientot, ou quelques objets si elle attend `depuis` plus de VENTE_PATIENCE s."""
        t = self.horloge()
        return VENTE_LOT if self.calme_jusqua - t >= VENTE_CALME else VENTE_PRESSEE if t - depuis >= VENTE_PATIENCE else 0

    def _arreter_vente(self, lot):
        """Entre deux objets : une attaque a faire passe d'abord, la suite un peu plus tard."""
        return (self.partage.urgence_prioritaire(self.NOM_MODULE)
                or lot == VENTE_LOT and self.horloge() + VENTE_DUREE > self.calme_jusqua)

    def _suite_vente(self, genre, vendus, reste, refus, gardes):
        """Apres un passage : secondes avant le suivant. Le dit une fois si c'est presque plein sans rien a vendre."""
        places = getattr(self.jeu, "places", None)
        if vendus:
            self.pleins_dits.discard(genre)
        if reste and not refus:
            self.ventes_en_cours.add(genre)
            return VENTE_SUITE
        self.ventes_en_cours.discard(genre)
        if not vendus and not refus and places is not None and vente.presque_plein(places[genre]) and genre not in self.pleins_dits:
            self.pleins_dits.add(genre)
            self._noter("INVENTAIRE PRESQUE PLEIN (%s) : %d place(s) libre(s) sur %d, et rien a vendre dans ce que tu as coche%s. "
                        "Fais de la place : sinon le butin risque d'etre perdu." % (genre, places[genre][0], places[genre][1],
                                                                                 " (%d garde(s) pour leur bonus)" % gardes if gardes else ""))
        return VENTE_INTERVALLE

    def _dire_places(self, genre):
        places = getattr(self.jeu, "places", None)
        return " ; places libres : %d sur %d" % places[genre] if places is not None else ""

    async def _vendre_un(self, commande, donnees):
        """Une vente (seq = un objet, sge = une gemme) -> code de la reponse du jeu (0 = vendu), None s'il ne repond pas."""
        await self._vider()
        await self.jeu.envoyer(commande, donnees)
        r = await self.jeu.attendre(commande, 10)
        if not r or r[1] != 0:
            return r[1] if r else None
        x = T.json_ou_none(r[2])
        if isinstance(x, dict):
            self._noter_pieces(x.get("gcu"))
        places, genre = getattr(self.jeu, "places", None), "equipement" if commande == "seq" else "gemmes"
        if places is not None:                      # la place exacte si la reponse la donne, sinon une de plus
            lues = vente.lire_places(x.get("esl") if isinstance(x, dict) else None)
            places[genre] = lues[genre] if lues else (min(places[genre][0] + 1, places[genre][1]), places[genre][1])
        await asyncio.sleep(VENTE_PAUSE)
        return 0

    async def _vendre_equipement(self):
        """Option "vente_equipement" (raretes cochees) : quand l'inventaire est presque plein, vend les objets de ces raretes, sauf
        ceux qui ont un bonus de "vente_garder" (heros de commandant et de bailli compris si "vente_heros" ; jamais un objet avec
        une gemme ou ameliore ; les objets portes ne sont pas dans l'inventaire), VENTE_LOT par passage. Jamais avant une attaque
        de forteresse ; jamais en simulation."""
        raretes = self.cfg.get("vente_equipement") if self.NOM_MODULE == "TOURS" else None
        if not raretes or self.simulation or self.horloge() < self.vente_prochaine:
            return
        lot = self._moment_de_vendre(self.vente_prochaine)
        if not lot:
            return
        try:
            if not await self._vente_utile("equipement"):
                return
            self.vente_prochaine = self.horloge() + VENTE_INTERVALLE
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                self.vente_prochaine = self.horloge() + VENTE_SUITE
                return
            garder = self.cfg.get("vente_garder")
            tables = self._tables_vente() if garder else None
            await self._vider()
            await self.jeu.envoyer("gei", {})
            rep = await self.jeu.attendre("gei", 10)
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            if not isinstance(d, dict) or not isinstance(d.get("I"), list):
                self._attente_msg("vente-gei", "   vente d'equipement : inventaire pas lu (pas de reponse du jeu), nouvel essai dans 10 min.")
                return
            self._compter_places("equipement", len(d["I"]))
            permis = [e for e in d["I"] if a_vendre(e, raretes, vendre_heros(self.cfg))]
            objets = [e for e in permis if not vente.garder_objet(e, rarete_equipement(e), garder, tables)]
            gardes = len(permis) - len(objets)
            objets = [e for e in objets if e[0] not in self.objets_refuses]
            vendus, avant, heros, refus = {}, self.partage.pieces, 0, False
            for e in objets[:lot]:
                if self._arreter_vente(lot):
                    break                    # une attaque d'abord : la suite un peu plus tard
                code = await self._vendre_un("seq", {"EID": e[0], "LID": -1, "EX": 0, "LFID": -1})
                if code != 0:
                    refus = True
                    if code is not None:
                        self.objets_refuses.add(e[0])     # un objet invendable ne bloque pas les suivants
                    self._attente_msg("vente-refus", "   vente d'equipement refusee par le jeu (%s) ; nouvel essai dans 10 min."
                                      % ("pas de reponse" if code is None else "code %s" % code))
                    break
                rarete = rarete_equipement(e)
                vendus[rarete] = vendus.get(rarete, 0) + 1
                heros += est_heros(e)
            n = sum(vendus.values())
            self.vente_prochaine = self.horloge() + self._suite_vente("equipement", n, len(objets) - n, refus, gardes)
            if n:
                self.nb_vendus += n
                apres = self.partage.pieces
                self._noter("EQUIPEMENT VENDU : %d objet(s) (%s%s)%s%s%s%s." % (n, ", ".join(
                    "%s %d" % (NOMS_RARETES[r], vendus[r]) for r in RARETES_EQUIPEMENT if r in vendus),
                    " ; dont %d heros" % heros if heros else "",
                    " ; pieces : %s" % f"{apres:,}".replace(",", " ") if isinstance(apres, int) and apres != avant else "",
                    " ; encore %d a vendre" % (len(objets) - n) if len(objets) > n else "",
                    " ; %d garde(s) pour leur bonus" % gardes if gardes else "", self._dire_places("equipement")))
        except T.ErreurCDP:
            pass

    def _tables_vente(self):
        if self.tables_vente is False:
            self.tables_vente = vente.charger(FICHIER_ITEMS)
        return self.tables_vente

    async def _vendre_gemmes(self):
        """Options "vente_gemmes" (relique, unique) et "vente_gemmes_niveaux" (normales, 1 a 13) : quand la place des gemmes est
        presque pleine, vend celles des cases cochees, sauf celles qui ont un bonus de "vente_gemmes_garder", VENTE_LOT par
        passage. Jamais avant une attaque de forteresse ; jamais en simulation."""
        raretes, niveaux = self.cfg.get("vente_gemmes") or [], self.cfg.get("vente_gemmes_niveaux") or []
        if (self.NOM_MODULE != "TOURS" or not (raretes or niveaux) or self.simulation
                or self.horloge() < self.gemmes_prochaine):
            return
        lot = self._moment_de_vendre(self.gemmes_prochaine)
        if not lot:
            return
        try:
            if not await self._vente_utile("gemmes"):
                return
            self.gemmes_prochaine = self.horloge() + VENTE_INTERVALLE
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                self.gemmes_prochaine = self.horloge() + VENTE_SUITE
                return
            tables = self._tables_vente()
            await self._vider()
            await self.jeu.envoyer("ggm", {})
            rep = await self.jeu.attendre("ggm", 10)
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            if not isinstance(d, dict) or not isinstance(d.get("GEM"), list):
                self._attente_msg("vente-ggm", "   vente des gemmes : inventaire pas lu (pas de reponse du jeu), nouvel essai dans 10 min.")
                return
            self._compter_places("gemmes", sum(e[1] for e in d["GEM"] if isinstance(e, list) and len(e) > 1 and type(e[1]) is int)
                                 + len(d.get("RGEM") or []))
            inconnues = sum(1 for e in d["GEM"] if isinstance(e, list) and e and e[0] not in (tables or {"niveaux": {}})["niveaux"])
            if inconnues and not self.gemmes_inconnues_dites:
                self.gemmes_inconnues_dites = True
                self.sortie("   vente des gemmes : %d sorte(s) de gemme absente(s) de captures\\items.json (trop recentes) : gardees." % inconnues)
            gemmes, gardees = gemmes_a_vendre(d, raretes, niveaux, tables, self.cfg.get("vente_gemmes_garder"))
            gemmes = [g for g in gemmes if g not in self.gemmes_refusees]
            vendues, avant, refus = {}, self.partage.pieces, False
            for numero, sorte in gemmes[:lot]:
                if self._arreter_vente(lot):
                    break                    # une attaque d'abord : la suite un peu plus tard
                code = await self._vendre_un("sge", {"GID": numero, "RGEM": 1 if sorte == "relique" else 0, "LFID": -1})
                if code != 0:
                    refus = True
                    if code is not None:
                        self.gemmes_refusees.add((numero, sorte))     # une gemme invendable ne bloque pas les suivantes
                    self._attente_msg("vente-gemmes-refus", "   vente de gemme refusee par le jeu (%s) ; nouvel essai dans 10 min."
                                      % ("pas de reponse" if code is None else "code %s" % code))
                    break
                vendues[sorte] = vendues.get(sorte, 0) + 1
            n = sum(vendues.values())
            reste = len(gemmes) - n
            self.gemmes_prochaine = self.horloge() + self._suite_vente("gemmes", n, reste, refus, gardees)
            if n:
                await self._absorber()       # les pieces peuvent arriver dans un message a part (gcu)
                apres = self.partage.pieces
                self._noter("GEMMES VENDUES : %d (%s)%s%s%s%s." % (n, ", ".join(
                    "%s : %d" % (s if isinstance(s, str) else "niveau %d" % s, vendues[s]) for s in ORDRE_GEMMES if s in vendues),
                    " ; pieces : %s" % f"{apres:,}".replace(",", " ") if isinstance(apres, int) and apres != avant else "",
                    " ; encore %d a vendre" % reste if reste else "",
                    " ; %d gardee(s) pour leur bonus" % gardees if gardees else "", self._dire_places("gemmes")))
        except T.ErreurCDP:
            pass

    # ---------------------------------------------------------------- achat automatique d'echelles en bois
    async def _acheter_echelles(self, royaumes=None):
        """Option "achat_echelles" : dans chaque royaume des tours ou le chateau de depart a moins de ECHELLES_SEUIL echelles,
        en achete ECHELLES_LOT (paquets de 1000), seulement si les pieces restent au-dessus de PIECES_RESERVE. Jamais avant
        une attaque de forteresse (module prioritaire) ; jamais en simulation. Renvoie le nombre d'echelles achetees."""
        total = 0
        if not self.cfg.get("achat_echelles") or self.simulation:
            return total
        actifs = self._royaumes_actifs()
        for kid in (actifs if royaumes is None else [k for k in royaumes if k in actifs]):
            t = self.horloge()
            n = self.echelles.get(kid)
            if n is None or n >= ECHELLES_SEUIL or self.achat_pause.get(kid, 0) > t:
                continue
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                return total                             # une forteresse d'abord : l'achat se fera au passage suivant
            if self.partage.pieces is None:
                await self._demander_pieces()
            nom = "royaume %d (%s)" % (kid, ROYAUMES[kid])
            if self.partage.pieces is None:
                self.achat_pause[kid] = t + 60
                self._attente_msg("pieces-inconnues", "   achat d'echelles (%s, %d en stock) : nombre de pieces pas encore connu, "
                                  "nouvel essai dans 1 min." % (nom, n))
                continue
            prix = PRIX_ECHELLE * ACHAT_PAR_MESSAGE
            if self.partage.pieces - prix < PIECES_RESERVE:
                self.achat_pause[kid] = t + PAUSE_ACHAT
                self._attente_msg("pieces-%d" % kid, "   achat d'echelles (%s, %d en stock) : pas assez de pieces (%s, il faut garder %s) : "
                                  "en attente." % (nom, n, f"{self.partage.pieces:,}".replace(",", " "), f"{PIECES_RESERVE:,}".replace(",", " ")))
                continue
            total += await self._acheter_lot(kid, n, nom)
        return total

    async def _demander_pieces(self):
        """Pieces pas encore vues (le jeu les envoie a chaque gain) : on les demande au jeu (gcu), sans rien changer."""
        try:
            await self._vider()
            await self.jeu.envoyer("gcu", {})
            rep = await self.jeu.attendre("gcu", 5)
            if rep and rep[1] == 0:
                self._noter_pieces(T.json_ou_none(rep[2]))
        except T.ErreurCDP:
            pass

    async def _acheter_lot(self, kid, n, nom):
        src = self.sources[kid]
        t0, avant_pieces = self.horloge(), self.partage.pieces
        # comme le jeu : on selectionne d'abord le chateau de depart du royaume (l'achat arrive dans le chateau selectionne)
        # 26/12 : ouverture pas confirmee par le jeu : pas d'achat (il arriverait dans un autre chateau)
        if not await ouvrir_chateau(self.jeu, self._vider, src.get("id"), kid):
            self.achat_pause[kid] = t0 + PAUSE_ACHAT
            self._noter("   achat d'echelles (%s) : le jeu n'a pas confirme l'ouverture du chateau : rien n'est achete, nouvel essai dans %s."
                        % (nom, duree(PAUSE_ACHAT)))
            return 0
        ouvert = getattr(self.jeu, "nb_jca", None)
        achete, avant = 0, n
        while achete < ECHELLES_LOT:
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                break                                    # une forteresse est devenue attaquable : elle passe d'abord
            if getattr(self.jeu, "nb_jca", None) != ouvert:
                break                                    # un autre chateau a ete ouvert entre-temps : la suite au passage suivant
            if self.partage.pieces - PRIX_ECHELLE * ACHAT_PAR_MESSAGE < PIECES_RESERVE:
                break
            await self._vider()
            await self.jeu.envoyer("sbp", {"PID": PAQUET_ECHELLES, "BT": 0, "TID": 27, "AMT": ACHAT_PAR_MESSAGE, "KID": kid, "AID": -1,
                                           "PC2": -1, "BA": 0, "PWR": 0, "_PO": -1})
            rep = await self.jeu.attendre("sbp", 10)
            d = T.json_ou_none(rep[2]) if rep else None
            if not rep or rep[1] != 0 or not isinstance(d, dict):
                self.achat_pause[kid] = self.horloge() + PAUSE_ACHAT
                self._noter("   ACHAT D'ECHELLES refuse (%s) : %s. Nouvel essai dans %s."
                            % (nom, "code %s : %s" % (rep[1], str(rep[2])[:120]) if rep else "pas de reponse du jeu", duree(PAUSE_ACHAT)))
                break
            achete += ACHAT_PAR_MESSAGE
            self._noter_pieces(d.get("gcu"))
            stock = combat.inventaire_depuis_adi((d.get("gui") or {}).get("I", []))
            self.echelles[kid] = stock.get(ID_ECHELLE, (self.echelles.get(kid) or 0) + ACHAT_PAR_MESSAGE)
            await self.dormir(0.5)
        if achete:
            self._noter("ACHAT : %d echelles en bois au %s (stock %d -> %d), pieces %s -> %s."
                        % (achete, nom, avant, self.echelles.get(kid, avant + achete),
                           f"{avant_pieces:,}".replace(",", " "), f"{self.partage.pieces:,}".replace(",", " ")))
        return achete

    async def _apres_sans_info(self, cle):
        """Cible dont le jeu n'a pas donne les infos : les modules peuvent verifier aussitot sur la carte (forteresses).
        Renvoie un texte si la cible n'est plus a prendre (elle est alors deja mise a jour), sinon None."""
        return None

    def _construire(self, adi, pos, tour, kid, chateau):
        """Paquet cra du commandant `pos` sur la cible (voir construire_attaque) ; les forteresses surchargent cette methode.
        31/12 : le module tours laisse au chateau les soldats de la prochaine attaque d'un evenement. Vagues moins remplies a cause de ca :
        l'attaque ne part pas (SoldatsGardes) ; seule la cour peut etre plus petite."""
        def faire(infos):
            return construire_attaque(self.cfg, infos, pos, tour, kid, chateau, self.effets, self._chevaux(kid),
                                      cheval_inconnu_ok=self.simulation, presets=self.presets, fiches_outils=self.fiches_outils,
                                      unites=getattr(self, "unites", None), niveau_joueur=self.niveau_joueur,
                                      cour=not self.cour_refusee and pos not in self.sans_cour, sans_bonus=pos in self.cases_sans_bonus)
        listes = self.partage.soldats_a_garder(self.NOM_MODULE, kid, chateau[0], chateau[1]) if self.NOM_MODULE == "TOURS" else None
        if not listes:
            return faire(adi)
        reste, garde = retirer_soldats(adi, listes)
        entier = faire(adi)                                   # plus aucun soldat du tout : PlusDeSoldats, comme d'habitude
        if not garde:
            return entier
        try:
            cra, info = faire(reste)
        except PlusDeSoldats:
            cra = None
        if cra is None or soldats_des_vagues(cra) < soldats_des_vagues(entier[0]):
            raise SoldatsGardes("%d soldats gardes au %s pour la prochaine attaque de l'evenement : les tours n'utilisent que ceux en trop."
                                % (garde, ROYAUMES.get(kid, kid)))
        info["cour_gardee"] = info["cour"] < entier[1]["cour"]
        return cra, info

    def _refus_du_bonus(self, pos, info):
        """Case par case, refus "trop de soldats" : ce commandant ne depasse plus les places SANS bonus. True : nouvel essai utile (jamais la
        meme attaque deux fois)."""
        if not info.get("cases") or not info.get("au_dessus") or pos in self.cases_sans_bonus:
            return False
        self.cases_sans_bonus.add(pos)
        self._noter("   commandant %d : trop de soldats pour le jeu ; ses attaques suivantes partent sans compter son bonus." % pos)
        return True

    # ---------------------------------------------------------------- cour : niveau du joueur (30/11)
    def _cour_voulue(self):
        return bool(self.cfg.get("remplir_cour")) and not self.cour_refusee

    def _ecouter_niveau(self, msg):
        """Messages gxp (experience) : niveau + niveau legendaire a jour, meme pendant le passage d'un autre module."""
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
        except (TypeError, IndexError):
            return
        if cmd == "gxp" and code == 0 and isinstance(payload, str):
            d = T.json_ou_none(payload)
            if isinstance(d, dict) and isinstance(d.get("LVL"), int) and not isinstance(d.get("LVL"), bool):
                ll = d.get("LL")
                self.niveau_joueur = d["LVL"] + (ll if isinstance(ll, int) and not isinstance(ll, bool) else 0)

    async def _assurer_niveau(self):
        """Vagues permises et cour remplie : niveau + niveau legendaire du joueur, demande au jeu (jca -> jaa : gca.O.L et LL, comme le jeu au
        lancement) s'il n'est pas encore connu, puis tenu a jour par les messages gxp. Renvoie le niveau ou None."""
        if not self._ecoute_niveau and isinstance(getattr(self.jeu, "ecouteurs", None), list):
            self.jeu.ecouteurs.append(self._ecouter_niveau)
            self._ecoute_niveau = True
        if self.niveau_joueur is not None or self.horloge() - self._niveau_demande < NIVEAU_REESSAI:
            return self.niveau_joueur
        self._niveau_demande = self.horloge()
        try:
            await self._vider()
            await self.jeu.envoyer("jca", {"CID": -1, "KID": 0})
            rep = await self.jeu.attendre("jaa", 15)
        except T.ErreurCDP:
            return None
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        o = ((d or {}).get("gca") or {}).get("O") if isinstance(d, dict) and "gui" in d else None   # gui : la reponse est la notre
        if isinstance(o, dict) and isinstance(o.get("L"), int) and not isinstance(o.get("L"), bool):
            ll = o.get("LL")
            self.niveau_joueur = o["L"] + (ll if isinstance(ll, int) and not isinstance(ll, bool) else 0)
        return self.niveau_joueur

    def _cour_refusee_par(self, pos, info):
        """Le jeu refuse l'attaque (trop de soldats) alors que la cour etait remplie : ce commandant repart sans cour (et, au bout
        de COUR_REFUSEE_MAX commandants, plus de cour du tout pour ce lancement). True si un nouvel essai sans cour a un sens."""
        if not info.get("cour") or pos in self.sans_cour:
            return False
        self.sans_cour.add(pos)
        if len(self.sans_cour) >= COUR_REFUSEE_MAX and not self.cour_refusee:
            self.cour_refusee = True
            self._noter("   le jeu refuse la cour remplie pour %d commandants : cour laissee vide pour tout ce lancement."
                        % len(self.sans_cour))
        else:
            self._noter("   commandant %d : le jeu refuse %d soldats dans la cour ; il repart sans cour." % (pos, info["cour"]))
        return True

    async def _confirmer(self, cra, info, tour):
        self.sortie("")
        self.sortie("PREMIERE ATTAQUE - verification (les suivantes partiront sans redemander) :")
        self.sortie("  commandant %d (%s), %s %s (%d,%d) niveau %s (retenu %s), distance %.1f, cheval %s"
                    % (info["pos"], info["nom"], self.NOM_CIBLE, ROYAUMES[info["kid"]], tour[1], tour[2], info["niveau_brut"], info["niveau"],
                       info["distance"], info["cheval"]))
        self.sortie("  %d vague(s)%s ; plafond par flanc %d, front %d (bonus du commandant %s)"
                    % (info["vagues"], " dont %d en plus grace au commandant" % info["vagues_en_plus"] if info["vagues_en_plus"] else "",
                       info["plafond_flanc"], info["plafond_front"], "applique" if info.get("bonus") else "ignore"))
        for ligne in T.resume_armee(cra):
            self.sortie("    " + ligne)
        while True:
            rep = sans_accents(await self.lire("  Lancer le module ? Tape OUI ou NON > ")).strip().upper()
            if rep in ("OUI", "NON"):
                break
            self.sortie("    -> Reponds exactement OUI ou NON.")
        if rep != "OUI":
            raise ArretModule("Annule : rien n'a ete envoye.")
        self.a_confirmer = False

    # ---------------------------------------------------------------- cycle et boucle
    def _reserves(self):
        """Commandants que ce module n'a pas le droit de prendre maintenant (gardes par un autre module), sinon ensemble vide."""
        res = self.partage.gardes_par_les_autres(self.NOM_MODULE)
        if self.restriction is not None:
            res |= set(self.restriction())
        return res

    def _libres(self):
        t = self.horloge()
        interdits = self._reserves()
        return [p for p in self.cfg["commandants"] if p not in self.absents and p not in interdits and self.libre_a.get(p, 0) <= t]

    def _prochain_depart(self, maxi):
        """27/12 : secondes avant le passage suivant, `maxi` au plus. Un commandant deja rentre (ou le prochain qui rentre, l'heure est
        connue) repart au premier envoi permis ; d'ici la, les autres modules passent."""
        t, interdits = self.horloge(), self._reserves()
        retours = [self.libre_a.get(p, 0) for p in self.cfg["commandants"] if p not in self.absents and p not in interdits]
        if not retours:
            return maxi
        return min(maxi, max(ENTRE_PASSAGES, max(min(retours), self.dernier_envoi + DELAI_MIN_ATTAQUES - PREPARER) - t))

    def _ceder(self):
        """Un module plus prioritaire a une attaque a faire tout de suite, ou dans quelques secondes (27/12)."""
        return (self.partage.urgence_prioritaire(self.NOM_MODULE)
                or self.partage.place_a_laisser(self.NOM_MODULE, self.horloge()))

    async def _relire_proches(self):
        await self._rafraichir_proches()
        if not self.partage.urgence_prioritaire(self.NOM_MODULE):      # (sinon elle a ete coupee : la suite au passage suivant)
            self.proches_relues = self.horloge()

    async def cycle(self):
        """Un passage : les attaques d'abord, puis (options) les achats et les ventes ; renvoie les secondes avant le suivant."""
        self._suite, self._place_laissee = self._place_laissee, False
        attente = await self._cycle()
        if self._place_laissee:                       # d'autres commandants attendent : les achats et les ventes viendront apres
            return attente
        t = self.horloge()
        reprise, self.calme_jusqua = t + attente, t + max(attente, self._prochain_depart(VENTE_PATIENCE))
        if not self.partage.limite_atteinte():        # plus d'attaque aujourd'hui : rien a acheter pour attaquer
            await self._deplacement_accelere()
            await self._acheter_echelles()
        await self._vendre_equipement()
        await self._vendre_gemmes()
        return max(min(attente, ENTRE_PASSAGES), reprise - self.horloge())      # 27/12 : leur duree ne s'ajoute plus a l'attente

    async def _cycle(self):
        await self._absorber()
        t = self.horloge()
        self.en_route = {k: v for k, v in self.en_route.items() if v[1] > t - 3600}
        self.bilans = {k: v for k, v in self.bilans.items() if k in self.en_route}
        if self.partage.limite_atteinte():
            return ATTENTE_LIMITE                      # 23/12 : limite d'attaques du jour (dite une fois par le lanceur)
        if self._envoi_en_pause():
            return max(0.5, min(5, self.pause_envoi - t))      # 26/12 : pas de quoi payer, ou refus passager du jeu
        attente = self._verifier_stock()
        if attente:
            return attente                             # 26/12 : pas de soldats : rien a attaquer pour l'instant
        libres = self._libres()
        if not libres:
            restants = [self.libre_a.get(p, 0) for p in self.cfg["commandants"] if p not in self.absents]
            if not restants:
                raise ArretModule("Aucun des commandants choisis n'existe dans ta liste : arret.")
            gardes = sorted(p for p in self._reserves() if p in self.cfg["commandants"] and p not in self.absents and self.libre_a.get(p, 0) <= t)
            if gardes:
                self._attente_msg("gardes-%s" % gardes, "En attente : commandant(s) %s gardes par un autre module (reservation)."
                                  % ";".join(str(p) for p in gardes))
                return self._prochain_depart(3)
            attente = max(5, min(restants) - t)
            self._attente_msg("commandants", "En attente : un commandant revient au plus tard dans %s." % duree(attente))
            return self._prochain_depart(3)      # 3 s au plus : le retour reel (cat) est plus court que l'estimation
        self.engagees = {k: v for k, v in self.engagees.items() if v > t}
        # une tour dont le delai a ete accelere dans le jeu est vue rapidement ; 27/12 : s'il y en a deja une de libre, apres les
        # attaques seulement (avant, chaque commandant attendait 2 a 3 s la fin de cette relecture)
        a_chercher = self.CARTE_D_ABORD or not self._tours_libres()
        if self.CARTE_D_ABORD or a_chercher and t - self.proches_relues >= RELIRE_ECART:
            await self._relire_proches()
        restants = list(libres)
        partis = 0
        essais_rates = 0
        verifs = 0
        cede = plus_de_tour = False
        while restants and not self.partage.limite_atteinte() and not self._envoi_en_pause():
            interdits = self._reserves()                   # la reserve a pu changer pendant la lecture de la carte
            restants = [p for p in restants if p not in interdits]
            if not restants:
                break
            if self._ceder():
                cede = True
                break
            cands = await self.candidates(len(restants))
            if self.carte_muette():                        # chaque cible est relue avant l'attaque : rien a faire sans la carte
                return self._attendre_carte()
            cand = next((c for c in cands if self.sans_stock.get(c[1], 0) <= self.horloge()), None)
            if cand is None:
                if not partis:
                    proch = self._prochaine_tour()
                    attente = min(max(proch if proch is not None else 60, 1), 60)   # 60 s au plus : une tour acceleree est vue vite
                    if self.en_route:
                        attente = min(attente, 10)      # des commandants reviennent : ne pas dormir longtemps
                    self._attente_msg("aucune-tour", "Aucune tour libre pour le moment (%d commandant(s) pret(s)) : nouvel essai dans %s."
                                      % (len(libres), duree(attente)))
                    return attente
                plus_de_tour = True
                break
            if verifs >= VERIFS_MAX_PAR_PASSAGE:
                self._noter("   %d tours relues dans ce passage etaient en fait occupees : pause de 10 s (%s)."
                            % (VERIFS_MAX_PAR_PASSAGE, " ; ".join(self.texte_carte(k) for k in self._royaumes_actifs())))
                return 10
            frais = await self._verifier_tour(cand)
            if frais is None:
                verifs += 1                             # seules comptent les tours qui n'etaient plus libres
                if self.zones_ratees >= ZONES_RATEES_MAX:      # le jeu ne repond plus a la carte : on ne tourne pas en rond
                    self._noter("   le jeu ne repond plus aux demandes de carte (%d de suite) : nouvel essai dans %d s."
                                % (self.zones_ratees, PAUSE_ZONES_RATEES))
                    self.zones_ratees = 0
                    return PAUSE_ZONES_RATEES
                continue                                # plus libre : on passe a la suivante
            interdits = self._reserves()                   # la lecture de la carte a pu prendre du temps : on reverifie la reserve
            restants = [p for p in restants if p not in interdits]
            if not restants:
                break
            if self._ceder():
                cede = True
                break
            if not partis and not self._suite:
                par_royaume = ", ".join("%s %d" % (ROYAUMES[k], sum(1 for c in cands if c[1] == k)) for k in sorted({c[1] for c in cands}))
                self._attente_msg("tours-libres-%s" % par_royaume, "%d tour(s) libre(s) (%s), %d commandant(s) pret(s)."
                                  % (len(cands), " ; ".join(self.texte_carte(k, sum(1 for c in cands if c[1] == k))
                                                           for k in self._royaumes_actifs()), len(libres)))
            partis += 1
            pos = restants.pop(0)
            if not await self.attaquer(pos, frais, cand[1]):
                essais_rates += 1
                # cible refusee / pas attaquable : le commandant n'est pas parti, il essaie la cible suivante
                if (essais_rates < ESSAIS_PAR_PASSAGE and pos not in self.absents and self.libre_a.get(pos, 0) <= self.horloge()
                        and pos not in self._reserves()):
                    restants.insert(0, pos)
            if self.max_attaques and self.nb_attaques >= self.max_attaques:
                return 0
            if restants and self.partage.a_laisser_passer(self.NOM_MODULE):
                self._place_laissee = True                 # demarrage : un morceau de la relecture des forteresses, puis l'attaque suivante
                return 0.1
        if cede:
            if self.partage.urgence_prioritaire(self.NOM_MODULE, prevu=False) and not self.partage.en_pause(self.NOM_MODULE):
                # (pause du joueur : le lanceur l'a deja dit ; place laissee quelques secondes : rien a dire)
                self._attente_msg("pause-prioritaire", "   pause : un module prioritaire (forteresses, defense ou combat de Tours lev max) "
                                  "a quelque chose a faire tout de suite, il passe d'abord ; reprise juste apres.")
            return 1
        ecart = self.horloge() - self.proches_relues
        if not a_chercher and (ecart >= RELIRE_TOURS or ecart >= RELIRE_ECART and self._prochain_depart(60) >= RELIRE_CALME):
            await self._relire_proches()
        if essais_rates or plus_de_tour:
            return 5 if essais_rates else min(5, max(1, self._prochaine_tour() or 5))
        return self._prochain_depart(5)

    def _attente_stock(self):
        """Secondes avant de regarder de nouveau s'il y a des soldats."""
        t = self.horloge()
        return max(1, min([10 if self._soldats_en_route() else 60] + [v - t for v in self.sans_stock.values() if v > t]))

    def _verifier_stock(self):
        """Plus de soldats dans aucun royaume : secondes a attendre, sinon None. 26/12 : le module attend des soldats (recrutement,
        transferts, retours) ; avant, il s'arretait jusqu'au prochain lancement."""
        if not self._royaumes_avec_stock():
            if any(self.sans_stock.get(k) == fin for k, fin in self.gardes_fin.items()):
                self._attente_msg("soldats-gardes", "En attente : soldats gardes pour la prochaine attaque de l'evenement.", REDIRE_ROUTINE)
                return self._attente_stock()
            if self._soldats_en_route():
                t = self.horloge()
                retour = min(v for v in self.libre_a.values() if v > t)
                self._attente_msg("sans-soldats", "Plus de soldats disponibles pour l'instant : le module attend le retour des "
                                  "soldats partis en attaque (premier retour dans %s)." % duree(retour - t))
                return self._attente_stock()
            blocs = [self._reglages(k) for k in self.cfg["royaumes"]]
            unites = "/".join(str(u) for u in sorted({x for b in blocs for x in soldats_de(b)}))
            modes = {b["mode"] for b in blocs}
            if modes == {"presets"}:
                quoi = "des preselections choisies (ni de l'unite %s du remplissage automatique)" % unites
            elif cases.MODE in modes:
                quoi = "des attaques reglees"
            elif modes == {"auto"}:
                quoi = "de l'unite %s" % unites
            else:
                quoi = "des preselections choisies ni de l'unite %s du remplissage automatique" % unites
            self.attend_soldats = True
            self._attente_msg("aucun-soldat", "Plus aucun soldat %s dans le chateau de depart d'aucun des royaumes choisis : "
                              "le module attend et repart des qu'il y en a." % quoi, 3600)
            return self._attente_stock()
        return None

    async def lancer(self):
        if royaumes_en_presets(self.cfg) and not self.presets:
            raise ArretModule("Mode preselections : les preselections du compte ne sont pas chargees.")
        self.sortie("")
        self.sortie("MODULE %s EN MARCHE (Ctrl+C = arret + deconnexion du compte).%s"
                    % (self.NOM_MODULE, "  MODE SIMULATION : rien n'est envoye." if self.simulation else ""))
        if self.duree_max:
            self.fin = self.horloge() + self.duree_max
            self.sortie("Duree demandee : %s (arret et deconnexion vers %s)."
                        % (duree(self.duree_max), time.strftime("%H:%M", time.localtime(self.fin))))
        while True:
            if self.vivante is not None and not await self.vivante():
                raise ArretModule("SESSION COUPEE : le serveur a ferme la connexion (le joueur s'est probablement connecte). "
                                  "Le module s'arrete.")
            if self.fin is not None and self.horloge() >= self.fin:
                self.sortie("Duree demandee atteinte (%s) : arret et deconnexion du compte. Les armees deja parties reviennent seules."
                            % duree(self.duree_max))
                return
            attente = await self.cycle()
            if self.max_attaques and self.nb_attaques >= self.max_attaques:
                self.sortie("Nombre d'attaques demande atteint (%d) : arret." % self.max_attaques)
                return
            if attente > 0:
                if self.fin is not None:
                    attente = min(attente, max(0.0, self.fin - self.horloge()))
                await self.dormir(attente)


# ============================================================================== lancement
def charger_effets(sortie=print):
    if not os.path.exists(FICHIER_ITEMS):
        sortie("ATTENTION : %s introuvable : vagues supplementaires des commandants ignorees (lance lancer_items.bat)." % FICHIER_ITEMS)
        return None
    return combat.effets_par_type(FICHIER_ITEMS)


def charger_unites_presets(cfg, sortie=print):
    """Fiches des unites (attaque, distance / corps a corps) : seulement s'il y a un royaume en mode preselections (complement)."""
    if not royaumes_en_presets(cfg):
        return None
    if not os.path.exists(FICHIER_ITEMS):
        sortie("ATTENTION : %s introuvable : une preselection incomplete ne sera completee qu'avec l'unite de remplacement." % FICHIER_ITEMS)
        return None
    return combat.charger_unites(FICHIER_ITEMS)


def charger_fiches_outils(sortie=print):
    """Fiches des outils (quels outils peuvent attaquer une tour) lues dans items.json ; None si le fichier manque."""
    if not os.path.exists(FICHIER_ITEMS):
        sortie("ATTENTION : %s introuvable : je ne peux pas verifier quels outils des preselections sont permis sur une tour "
               "(lance lancer_items.bat)." % FICHIER_ITEMS)
        return None
    return combat.charger_outils(FICHIER_ITEMS)


def preparer_config(args, lire=None, sortie=print, rubrique="tours", assistant=None, valide=None, resume=None):
    """Reprend la configuration enregistree (Entree) ou lance l'assistant. Par defaut celle du module tours ;
    le module forteresses passe sa rubrique et ses propres fonctions (assistant, valide, resume)."""
    lire = lire or input
    assistant, valide, resume = assistant or assistant_config, valide or config_valide, resume or resume_config
    cfg = lire_config().get(rubrique)
    if args.reconfigurer or not cfg or not valide(cfg):
        if cfg and not args.reconfigurer and not valide(cfg):
            sortie("La configuration enregistree est incomplete : on la refait.")
        cfg = assistant(lire, sortie, cfg)
        sortie("")
        sortie("RECAPITULATIF :")
        for ligne in resume(cfg):
            sortie("  - " + ligne)
        if not demander(lire, sortie, "Enregistrer et continuer ? (Entree ou O = oui, N = non) > ", analyser_confirmation):
            raise ArretModule("Configuration annulee.")
        memoriser_config(cfg, rubrique=rubrique)
        sortie("Configuration enregistree dans config.json.")
        return cfg
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume(cfg):
        sortie("  - " + ligne)
    if getattr(args, "config_ok", False):            # lance depuis l'interface : la configuration vient d'y etre verifiee
        return cfg
    if not demander(lire, sortie, "Utiliser cette configuration ? (Entree ou O = oui, N = la refaire) > ", analyser_confirmation):
        return preparer_config(argparse.Namespace(reconfigurer=True), lire, sortie, rubrique, assistant, valide, resume)
    return cfg


async def principal(args):
    from session import SessionBot
    import connexion_bot

    async def lire_async(invite):
        return await asyncio.to_thread(input, invite)

    try:
        cfg = None if args.apprendre_cheval else preparer_config(args)    # l'apprentissage n'a pas besoin de la config
        if cfg and args.avec_bonus:
            cfg["avec_bonus"] = True
        effets = charger_effets() if cfg else None
        fiches_outils = charger_fiches_outils() if cfg and royaumes_en_presets(cfg) else None
        import eveil
        eveil.console_sans_selection()                 # un clic dans la fenetre du bot ne le met plus en pause
        if not getattr(args, "sans_ecran_allume", False):
            eveil.GarderEveille(print).__enter__()     # ecran et PC allumes ; Windows reprend ses reglages a la fin du programme
        async with SessionBot(demander_identifiants=lambda: connexion_bot.demander_identifiants_ecran(args.pseudo)) as jeu:
            async def vivante():
                return await connexion_bot._vivante(jeu)
            try:
                if args.apprendre_cheval:
                    await apprendre_cheval(jeu, args.apprendre_cheval, print, lire_async)
                    return
                sources = await determiner_sources(jeu, cfg, print, lire_async)
                print("")
                print("CHATEAUX DE DEPART :")
                for ligne in lignes_sources(sources):
                    print("  - " + ligne)
                presets = None
                if royaumes_en_presets(cfg):
                    presets = await lire_presets(jeu, print)
                    verifier_presets(cfg, presets)
                    print("")
                    print("PRESELECTIONS UTILISEES (lues sur ton compte) :")
                    for ligne in lignes_presets(cfg, presets):
                        print("  - " + ligne)
                await assurer_chevaux(jeu, cfg, print, lire_async, args.simulation, sources)
                module = ModuleTours(jeu, cfg, sources, effets, sortie=print, lire=lire_async, vivante=vivante,
                                     simulation=args.simulation, max_attaques=args.max_attaques,
                                     confirmer=getattr(args, "confirmer", False), presets=presets, fiches_outils=fiches_outils,
                                     duree_max=args.duree)
                module.unites = charger_unites_presets(cfg)
                await module.lancer()
            except ArretModule as e:
                print("\n" + str(e))
    except ArretModule as e:
        print("\n" + str(e))
    except T.ErreurCDP as e:
        print("ERREUR :", e)
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nArret demande.")


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
# Chaque module fournit les memes 3 fonctions ; le lanceur ne connait rien d'autre du module.
LANCEUR_NOM = "tours"          # nom du module dans le lanceur (--modules) et dans config.json ("lanceur")
LANCEUR_ETIQUETTE = "TOURS"    # prefixe des lignes de ce module dans la console du lanceur
LANCEUR_CLE = ModuleTours.NOM_MODULE   # cle du module dans le partage (reservations, commandants)
LANCEUR_PRIORITE = 10          # apres les forteresses (0)


def lanceur_config(args, lire=None, sortie=print):
    """AVANT la connexion : configuration du module (reprise ou assistant). Renvoie la configuration."""
    cfg = preparer_config(args, lire, sortie)
    if getattr(args, "avec_bonus", False):
        cfg["avec_bonus"] = True
    return cfg


def lanceur_ressources(cfg, sortie=print):
    """AVANT la connexion : fichiers dont le module a besoin (leve ArretModule s'il en manque un indispensable)."""
    return {"effets": charger_effets(sortie),
            "fiches_outils": charger_fiches_outils(sortie) if royaumes_en_presets(cfg) else None,
            "unites": charger_unites_presets(cfg, sortie)}


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    """APRES la connexion : chateaux, preselections, cheval ; renvoie le module pret (le lanceur appelle ensuite cycle())."""
    sources = await determiner_sources(jeu, cfg, sortie, lire)
    sortie("")
    sortie("CHATEAUX DE DEPART :")
    for ligne in lignes_sources(sources):
        sortie("  - " + ligne)
    presets = None
    if royaumes_en_presets(cfg):
        presets = await lire_presets(jeu, sortie)
        verifier_presets(cfg, presets)
        sortie("")
        sortie("PRESELECTIONS UTILISEES (lues sur ton compte) :")
        for ligne in lignes_presets(cfg, presets):
            sortie("  - " + ligne)
    await assurer_chevaux(jeu, cfg, sortie, lire, args.simulation, sources)
    module = ModuleTours(jeu, cfg, sources, ressources["effets"], sortie=sortie, lire=lire, simulation=args.simulation,
                         confirmer=getattr(args, "confirmer", False), presets=presets, fiches_outils=ressources["fiches_outils"], partage=partage)
    module.unites = ressources.get("unites")
    if royaumes_en_presets(cfg) and not presets:
        raise ArretModule("Mode preselections : les preselections du compte ne sont pas chargees.")
    if cfg.get("remplir_cour"):
        niv = await module._assurer_niveau()
        sortie("")
        sortie("COUR : remplie au maximum a chaque attaque (soldats qui restent une fois les vagues pleines)%s."
               % (" ; ton niveau : %d (niveau + niveau legendaire)" % niv if niv else " ; ton niveau n'est pas encore connu : "
                  "la cour sera remplie des que le jeu l'aura donne"))
    return module


def argument_duree(texte):
    try:
        return analyser_duree(texte)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))


def lire_args(argv=None):
    p = argparse.ArgumentParser(description="Module d'attaque des tours (voir l'en-tete du fichier).")
    p.add_argument("--reconfigurer", action="store_true", help="refaire les questions de configuration")
    p.add_argument("--simulation", action="store_true", help="tout faire sauf envoyer les attaques")
    p.add_argument("--max-attaques", type=int, default=None, help="s'arreter apres N attaques (test)")
    p.add_argument("--duree", type=argument_duree, default=None, help="s'arreter apres cette duree : 90m, 3h, 2h30 (sinon : jusqu'a Ctrl+C)")
    p.add_argument("--oui", action="store_true", help="(sans effet : plus aucune confirmation par defaut)")
    p.add_argument("--confirmer", action="store_true", help="demander OUI avant la premiere attaque (verification)")
    p.add_argument("--avec-bonus", action="store_true", help="applique le bonus de flanc/front du commandant (non verifie)")
    p.add_argument("--apprendre-cheval", choices=("C", "F"), help="enregistrer les reglages du cheval pieces (C) ou plumes (F)")
    p.add_argument("--pseudo")
    p.add_argument("--sans-ecran-allume", action="store_true", help="laisser Windows mettre l'ecran en veille / verrouiller la session")
    return p.parse_args(argv)


if __name__ == "__main__":
    try:
        asyncio.run(principal(lire_args()))
    except KeyboardInterrupt:
        print("\nArret.")
