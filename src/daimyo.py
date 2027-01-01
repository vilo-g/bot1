#!/usr/bin/env python3
"""
daimyo.py : DAIMYOS (evenement des samourais, 01/01) : attaque des chateaux de Daimyo et defense des cantons.

Reglages (interface, page Daimyo) : rubrique "daimyo" de config.json
  {"attaque": {"actif", "depart", "passes", "ordre_passes", "max_combats", "max_points", "camps": {"1".."4": reglages d'un camp}},
   "defense": {"actif", "passes", "ordre_passes", "max_combats", "max_points", "incomplet", "camps": {"1".."4": {"actif",
               "soldats": [[type, nombre (0 = au maximum)]], "mur": {"L","M","R": {"cases","soldats","melee"}}, "secours", "cour"}}}}
Choix du joueur (01/01) : plusieurs camps a la fois, une attaque / une defense reglee pour chacun ; attaque et defense ensemble si les
deux sont cochees ; un combat perdu arrete CE camp, les autres continuent ; plus de passe-temps choisis : le bot attend la fin de la
recharge et le dit, jamais de rubis ; une limite (combats et / ou points shogun) pour l'attaque, une autre pour la defense.

Messages du jeu (capture du 01/01) :
  gda {} -> {"DC": [chateaux], "DT": [cantons]} ; chacun {"PX","PY","R": camp 1 a 4,"L": niveau,"SP": points du camp,"CD": recharge restante,
      "CDC": combats deja faits,"DDCID": identifiant du palier (items.json, eventAutoScalingCamps)} ;
  carte : [37 (chateau) ou 38 (canton), x, y, ?, -1, recharge restante, recharge totale, prix en rubis, DDCID, ...] ;
  attaque : adi, cra comme un camp samourai ; combat gagne : cat A.G contient ["SP", points de shogun] et ["SM", medailles] (rien : combat perdu) ;
  msd : saute la recharge (chateaux et cantons), comme pour une tour ;
  sdi {"TX","TY","SX","SY"} -> gui.I : soldats du chateau principal ; cdd {"SID": ce chateau,"TX","TY","A": [[soldat, nombre]]} : soldats mis
      tout de suite dans le canton, gratuits, jusqu'a la fin de l'evenement (on ne peut pas en mettre plus que unitCapacity) ;
  dfc / dfw / dfk avec la place du canton : sa defense (les engins viennent du chateau principal) ;
  ldt {"TX","TY","SMK": 0,"SPK": 0} : provoque le Daimyo ; son armee (mouvement T 27, TA = le canton) arrive quelques minutes apres.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import attaque_auto as auto    # noqa: E402
import cases            # noqa: E402
import combat           # noqa: E402
import defense          # noqa: E402
import difficulte       # noqa: E402
import evenements       # noqa: E402
import khan_defense     # noqa: E402
import montee           # noqa: E402
import tours            # noqa: E402
from tours import ArretModule, T, duree   # noqa: E402

RUBRIQUE = "daimyo"
GRADES = (1, 2, 3, 4)
KID = 0
ZONE_CHATEAU, ZONE_CANTON = 37, 38
EVENEMENT = 80                      # eventID des samourais (items.json)
MOUVEMENT_DAIMYO = 27               # champ T de l'armee d'un Daimyo qui attaque un canton
CAPACITES = {1: 1500, 2: 2500, 3: 4000, 4: 5000}      # soldats au plus dans un canton (items.json, toutes difficultes) ; le vrai : palier
DIFFICULTES = difficulte.NOMS
FICHIER_VU = os.path.join(tours.DOSSIER_CAPTURES, "daimyo.json")     # dernier etat lu dans le jeu (interface)
RELIRE = 600                        # s entre deux lectures de gda
ABSENCES_MAX = 2                    # lectures de suite sans aucun camp : evenement fini
APRES_ARRIVEE = 3                   # s apres l'arrivee du Daimyo avant de lire le resultat
RESULTAT_ESSAIS = 6
MANQUE_RELIRE = 300                 # s : soldats ou engins manquants : regarde de nouveau
REFUS_PAUSE, REFUS_MAX = 60, 5      # refus du jeu de suite pour un canton
TOLERANCE = 10                      # s de recharge attendues sans passe-temps (canton)
CALME = 8                           # s libres avant la prochaine arrivee d'une attaque pour s'occuper d'un canton
LOT_SOLDATS = 10                    # sortes de soldats par envoi
LIMITE_MAX = 10 ** 9
NOMBRE_MAX = 10000
TYPES_MAX = 12

# Soldats de defense proposes : numero -> (nom du jeu, genre, tous ses niveaux, le plus haut d'abord)
SOLDATS_DEF = {
    336: ("Gardien du printemps", "melee", (336,)),
    369: ("Briseur de fruits", "melee", (369,)),
    481: ("Gardien des pretzels", "melee", (481,)),
    487: ("Gardien Amazonien Glaciaire", "melee", (487,)),
    496: ("Gardien de Noël", "melee", (496,)),
    500: ("Gardien Festif", "melee", (500,)),
    813: ("Protecteur Abandonné", "melee", (813,)),
    347: ("Tireur d'élite céleste", "distance", (347,)),
    461: ("Tireur d'élite de l'été", "distance", (461,)),
    482: ("Brasseur bavarois", "distance", (482,)),
    488: ("Chasseresse amazonienne glaciaire", "distance", (488,)),
    497: ("Chasseresse de Noël", "distance", (497,)),
    501: ("Chasseresse festive", "distance", (501,)),
    814: ("Tireur Désolé", "distance", (814,)),
    217: ("Protecteur du nord", "melee", (489, 227, 226, 225, 224, 223, 222, 221, 220, 219, 218, 217)),
    228: ("Valkyrie franc-tireuse", "distance", (493, 238, 237, 236, 235, 234, 233, 232, 231, 230, 229, 228)),
    1210: ("Gardien du Manteau de Soie", "melee", (1219, 1218, 1217, 1216, 1215, 1214, 1213, 1212, 1211, 1210)),
    1230: ("Tireur d'élite au voile de soie", "distance", (1239, 1238, 1237, 1236, 1235, 1234, 1233, 1232, 1231, 1230)),
    150: ("Guerrier à masse relique", "melee", (2039, 2038, 2037, 2036, 2035, 2034, 2033, 2032, 2031, 2030, 150)),
    151: ("Archer long relique", "distance", (2079, 2078, 2077, 2076, 2075, 2074, 2073, 2072, 2071, 2070, 151)),
    11: ("Porteur de flamme vétéran", "melee", (11,)),
    743: ("Lancier", "melee", (909, 908, 907, 906, 905, 904, 903, 902, 901, 900, 743)),
    12: ("Archer composite vétéran", "distance", (12,)),
    744: ("Lanceur de javelots", "distance", (919, 918, 917, 916, 915, 914, 913, 912, 911, 910, 744)),
    189: ("Guerrier sauvage", "melee", (189,)),
    723: ("Porteur de flamme", "melee", (723,)),
    36: ("Guerrier katana renégat", "melee", (36,)),
    85: ("Gardienne des bois", "melee", (85,)),
    100: ("Chasseur du trèfle", "melee", (100,)),
    102: ("Chasseresse du printemps", "melee", (102,)),
    120: ("Squelette à faux", "melee", (120,)),
    134: ("Bagarreur en pain d'épices", "melee", (134,)),
    308: ("Hallebardier vétéran", "melee", (2009, 2008, 2007, 2006, 2005, 2004, 2003, 2002, 2001, 2000, 308)),
    190: ("Chasseur sauvage", "distance", (190,)),
    722: ("Archer composite", "distance", (722,)),
    37: ("Maître archer renégat", "distance", (37,)),
    86: ("Archer des bois", "distance", (86,)),
    101: ("Assassin du trèfle", "distance", (101,)),
    103: ("Archer du printemps", "distance", (103,)),
    119: ("Squelette chasseur", "distance", (119,)),
    135: ("Archer en pain d'épices", "distance", (135,)),
    187: ("Bagarreur sauvage", "melee", (187,)),
    146: ("Chevalier du prétendant au trône", "melee", (146,)),
    686: ("Sentinelle de la garde royale", "melee", (686,)),
    728: ("Lancier renégat", "melee", (728,)),
    311: ("Archer long vétéran", "distance", (2049, 2048, 2047, 2046, 2045, 2044, 2043, 2042, 2041, 2040, 311)),
    628: ("Piquier vétéran", "melee", (628,)),
    188: ("Frondeur sauvage", "distance", (188,)),
    147: ("Archer du prétendant au trône", "distance", (147,)),
    687: ("Éclaireur de la garde royale", "distance", (687,)),
    729: ("Lanceur de javelots renégat", "distance", (729,)),
    604: ("Hallebardier", "melee", (604,)),
    631: ("Archer léger vétéran", "distance", (631,)),
    610: ("Archer long", "distance", (610,)),
    606: ("Archer lourd", "distance", (606,)),
}
# Engins de defense : numero -> (nom du jeu, case "mur" / "porte", effet, niveaux du plus haut au plus bas)
ENGINS_DEF = {
    110: ("Archère cruciforme", "mur", "distance +70 %", (110,)),
    624: ("Meurtrière", "mur", "distance +70 %", (624,)),
    104: ("Flèches à pointe large", "mur", "distance +60 %", (104,)),
    731: ("Pointes de flèche bodkin", "mur", "distance +50 %", (939, 938, 937, 936, 935, 934, 933, 932, 931, 930, 731)),
    32: ("Pointes de flèche Karimata", "mur", "distance +50 %", (859, 858, 857, 856, 855, 854, 853, 852, 851, 850, 32)),
    645: ("Rempart", "mur", "distance +50 %", (645,)),
    629: ("Flèches enflammées", "mur", "distance +25 %", (629,)),
    105: ("Bombe de chaux vive", "mur", "mêlée +43 %", (105,)),
    730: ("Bombe à la chaux", "mur", "mêlée +33 %", (929, 928, 927, 926, 925, 924, 923, 922, 921, 920, 730)),
    33: ("Clous de lancer", "mur", "mêlée +33 %", (849, 848, 847, 846, 845, 844, 843, 842, 841, 840, 33)),
    109: ("Mâchicoulis de nomades", "mur", "mur +50 %", (109,)),
    627: ("Mâchicoulis", "mur", "mur +50 %", (627,)),
    647: ("Jarre de poix brûlante", "mur", "mur +40 %", (647,)),
    45: ("Chaudron bouillonnant", "mur", "mur +40 %", (45,)),
    637: ("Rochers", "mur", "mur +25 %", (637,)),
    111: ("Herse renforcée", "porte", "porte +75 %", (111,)),
    622: ("Herse", "porte", "porte +75 %", (622,)),
    644: ("Matelas isolant", "porte", "porte +60 %", (644,)),
    626: ("Porte du château renforcée", "porte", "porte +35 %", (626,)),
}
CASES = {"L": 4, "M": 6, "R": 4}    # cases reglables (la 5e case des flancs reste vide)


def entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


# ============================================================================== reglages
def _passes_valides(c):
    p = c.get("passes")
    return (isinstance(p, list) and all(x in montee.PASSES for x in p) and len(set(p)) == len(p)
            and c.get("ordre_passes", "forts") in montee.ORDRES_PASSES)


def _limites_valides(c):
    return all(entier(c.get(k, 0)) is not None and 0 <= c.get(k, 0) <= LIMITE_MAX for k in ("max_combats", "max_points"))


def camp_complet(c):
    """Reglages d'un camp + ce que le module Evenements attend (place, coffres, passe-temps : reglees ailleurs)."""
    return dict(c, x=0, y=0, coffres={"actif": False, "types": [], "ordre": "forts"}, passes=["MS3"], max_attaques=0, max_points=0)


def attaque_valide(c):
    try:
        if not (isinstance(c.get("actif"), bool) and _passes_valides(c) and _limites_valides(c)):
            return False
        actifs = [g for g in GRADES if (c["camps"].get(str(g)) or {}).get("actif")]
        return not c["actif"] or bool(actifs) and all(evenements.nomades_valides(camp_complet(c["camps"][str(g)]), "daimyo") for g in actifs)
    except (AttributeError, TypeError, KeyError):
        return False


def canton_valide(c):
    try:
        s = c["soldats"]
        if not (isinstance(s, list) and 1 <= len(s) <= TYPES_MAX and len({p[0] for p in s}) == len(s)
                and all(len(p) == 2 and p[0] in SOLDATS_DEF and entier(p[1]) is not None and 0 <= p[1] <= NOMBRE_MAX for p in s)):
            return False
        for cote, n in CASES.items():
            m = c["mur"][cote]
            if not (isinstance(m["cases"], list) and len(m["cases"]) == n
                    and all(x is None or len(x) == 2 and x[0] in ENGINS_DEF and ENGINS_DEF[x[0]][1] == khan_defense.genre_case(cote, i)
                            and entier(x[1]) is not None and 1 <= x[1] <= khan_defense.QUANTITE_CASE_MAX for i, x in enumerate(m["cases"]))
                    and all(entier(m[k]) is not None and 0 <= m[k] <= 100 for k in ("soldats", "melee"))):
                return False
        sec = c.get("secours") or {}
        return (sum(c["mur"][x]["soldats"] for x in CASES) == 100 and entier(c["cour"]) is not None and 0 <= c["cour"] <= 100
                and all(sec.get(g) is None or ENGINS_DEF[sec[g]][1] == g for g in ("mur", "porte")))
    except (AttributeError, TypeError, KeyError, IndexError):
        return False


def defense_valide(c):
    try:
        if not (isinstance(c.get("actif"), bool) and isinstance(c.get("incomplet", False), bool) and _passes_valides(c) and _limites_valides(c)):
            return False
        actifs = [g for g in GRADES if (c["camps"].get(str(g)) or {}).get("actif")]
        return not c["actif"] or bool(actifs) and all(canton_valide(c["camps"][str(g)]) for g in actifs)
    except (AttributeError, TypeError, KeyError):
        return False


def daimyo_valide(c):
    return (isinstance(c, dict) and isinstance(c.get("attaque"), dict) and isinstance(c.get("defense"), dict)
            and attaque_valide(c["attaque"]) and defense_valide(c["defense"]) and (c["attaque"]["actif"] or c["defense"]["actif"]))


def commandants(c):
    """Commandants choisis dans les camps a attaquer (rubrique daimyo de config.json)."""
    a = c.get("attaque") if isinstance(c, dict) else None
    res = []
    if isinstance(a, dict) and a.get("actif") and isinstance(a.get("camps"), dict):
        for g in GRADES:
            k = a["camps"].get(str(g))
            if isinstance(k, dict) and k.get("actif") and isinstance(k.get("commandants"), list):
                res += [p for p in k["commandants"] if entier(p) is not None and p not in res]
    return res


def config_module(tout):
    c = tout.get(RUBRIQUE) if isinstance(tout, dict) else None
    if not daimyo_valide(c):
        raise ArretModule("Daimyo : reglages invalides ou absents. Regle-les dans l'interface (page Daimyo).")
    a, d = c["attaque"], c["defense"]
    cfg = {"commandants": commandants(c), "royaumes": [KID], "attaque": None, "defense": None, "chateaux": {}}
    if a["actif"]:
        camps = {}
        for g in GRADES:
            k = a["camps"].get(str(g)) or {}
            if k.get("actif"):
                camps[g] = evenements.config_camp(tout, dict(camp_complet(k), depart=a.get("depart")), "daimyo")
                camps[g].update(passes=list(a["passes"]), ordre_passes=a.get("ordre_passes", "forts"))
        cfg["attaque"] = {"camps": camps, "max_combats": a.get("max_combats", 0), "max_points": a.get("max_points", 0), "passes": list(a["passes"])}
        premier = next(iter(camps.values()))
        cfg.update({k: premier[k] for k in ("chateaux", "chateaux_manuels") if k in premier})
    if d["actif"]:
        cfg["defense"] = {"camps": {g: json.loads(json.dumps(d["camps"][str(g)])) for g in GRADES if (d["camps"].get(str(g)) or {}).get("actif")},
                          "max_combats": d.get("max_combats", 0), "max_points": d.get("max_points", 0), "passes": list(d["passes"]),
                          "ordre_passes": d.get("ordre_passes", "forts"), "incomplet": bool(d.get("incomplet"))}
    return cfg


def _texte_limite(c, quoi):
    return " ou ".join(x for x in ("%d %s" % (c["max_combats"], quoi) if c["max_combats"] else "",
                                   "%d points shogun" % c["max_points"] if c["max_points"] else "") if x) or "aucune limite"


def resume_config(cfg):
    l = []
    for nom, quoi in (("attaque", "attaques"), ("defense", "defenses")):
        c = cfg[nom]
        if c:
            l.append("%s : camp(s) %s ; recharge sautee avec %s ; arret : %s" % (nom.upper(), ", ".join(map(str, c["camps"])),
                     montee.texte_passes(c["passes"]) if c["passes"] else "rien (le bot attend)", _texte_limite(c, quoi)))
    for g, c in (cfg["attaque"] or {"camps": {}})["camps"].items():
        l.append("camp %d : commandants %s" % (g, ";".join(map(str, c["commandants"]))))
    for g, c in (cfg["defense"] or {"camps": {}})["camps"].items():
        l.append("canton %d : %s" % (g, " + ".join("%s %s" % (n or "max", SOLDATS_DEF[w][0]) for w, n in c["soldats"])))
    return [tours.sans_accents(x) for x in l]


# ============================================================================== donnees du jeu
def charger_paliers(chemin=None):
    """Paliers des chateaux et des cantons (items.json) : {DDCID: {"zone","rang","niveau","difficulte","points","medailles","capacite",
    "recharge","plus","maxi"}} ; "blocage" et "tablettes" : noms attendus par evenements.py."""
    try:
        with open(chemin or tours.FICHIER_ITEMS, encoding="utf-8") as f:
            d = json.load(f)
        diff = {str(e["difficultyID"]): int(e.get("difficultyTypeID") or 0) for e in d.get("eventAutoScalingDifficulties") or []}
        res, n = {}, lambda e, k: int(e.get(k) or 0)
        for e in d.get("eventAutoScalingCamps") or []:
            if str(e.get("areaType")) in ("37", "38"):
                res[int(e["eventAutoScalingCampID"])] = {
                    "zone": int(e["areaType"]), "rang": n(e, "rank"), "niveau": n(e, "camplevel"), "difficulte": diff.get(str(e.get("difficultyID"))),
                    "points": n(e, "addShogunPoint"), "medailles": n(e, "addSamuraiMedal"), "capacite": n(e, "unitCapacity"),
                    "besoin": n(e, "shogunPointsNeededForLevelUp"), "recharge": n(e, "coolDown"), "plus": n(e, "cooldownIncrease"),
                    "maxi": n(e, "cooldownIncreaseCap"), "blocage": n(e, "coolDown"), "tablettes": n(e, "addSamuraiMedal")}
        for zone, liste in ((ZONE_CHATEAU, "daimyoCastles"), (ZONE_CANTON, "daimyoTownships")):      # mode classique : par niveau (gda), par numero (carte)
            for e in d.get(liste) or []:
                p = {"zone": zone, "rang": n(e, "rank"), "niveau": n(e, "level"), "difficulte": difficulte.CLASSIQUE, "points": n(e, "addShogunPoint"),
                     "medailles": n(e, "addSamuraiMedal"), "capacite": n(e, "unitCapacity"), "besoin": n(e, "shogunPointsNeededForLevelUp"),
                     "recharge": n(e, "coolDown"), "plus": n(e, "cooldownIncrease"), "maxi": n(e, "cooldownIncreaseCap"), "blocage": n(e, "coolDown"),
                     "tablettes": n(e, "addSamuraiMedal")}
                res[evenements.classique(zone, p["niveau"])] = res[evenements.classique(zone, n(e, "id"))] = p
        return res
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def lire_gda(payload):
    """Reponse gda -> ({camp: chateau}, {camp: canton}) ; None si ce n'est pas une reponse lisible."""
    d = T.json_ou_none(payload)
    if not isinstance(d, dict):
        return None
    res = []
    for cle, zone in (("DC", ZONE_CHATEAU), ("DT", ZONE_CANTON)):
        r = {}
        for e in d.get(cle) or []:
            try:
                palier = int(e.get("DDCID") or 0)               # mode classique : 0 ou -1, retrouve par le niveau
                r[int(e["R"])] = {"x": int(e["PX"]), "y": int(e["PY"]), "niveau": int(e.get("L") or 0), "points": int(e.get("SP") or 0),
                                  "recharge": max(0, float(e.get("CD") or 0)), "combats": int(e.get("CDC") or 0), "palier": palier if palier > 0 else evenements.classique(zone, int(e["L"]))}
            except (KeyError, TypeError, ValueError):
                continue
        res.append(r)
    return tuple(res)


def prochaines_recharges(palier, derniere, n):
    """Recharges (s, sans reduction) apres les n prochains combats : chaque combat allonge la suivante, jusqu'au maximum."""
    res = []
    for _ in range(n):
        derniere = max(palier["recharge"], min(palier["maxi"] or LIMITE_MAX, derniere + palier["plus"])) if derniere else palier["recharge"]
        res.append(derniere)
    return res


def _bonus_du_jeu(adi, pos, tables, effets, types_effets):
    """(flanc, centre) : % de soldats en plus que evenements.construire_attaque ne compte pas (gemmes, ensembles, plafonds du jeu).
    Verifie sur la capture du 01/01 : 173 et 504 soldats, comme dans le jeu."""
    cmds = tours.positions_commandants(adi)
    if not tables or not 1 <= pos <= len(cmds):
        return 0, 0
    b, res = auto.bonus(cmds[pos - 1], tables, adi.get("AE"), ZONE_CHATEAU), []
    for t in (combat.EFFET_FLANC, combat.EFFET_FRONT):
        connu = ((combat.bonus_commandant(cmds[pos - 1], effets, ZONE_CHATEAU, t) if effets else 0)
                 + evenements.bonus_chateau(adi, types_effets, t, ZONE_CHATEAU))
        res.append(b[t] - connu)
    return tuple(res)


# ============================================================================== attaque d'un chateau de Daimyo
DEFAITES_MAX = 2             # 01/01 : attaques de suite sans aucun survivant -> ce commandant est mis de cote


class CampDaimyo(evenements.ModuleNomades):
    """Un chateau (camp 1 a 4), attaque comme un camp samourai : recharge sautee a chaque combat. `chef` : le ModuleDaimyo."""
    NOM_MODULE = "DAIMYO"
    EN_CONTINU = True                # 01/01, demande du joueur : departs a la suite, puis chaque commandant repart des son retour
    TYPE_CIBLE = ZONE_CHATEAU
    GENRE = "daimyo"

    def __init__(self, chef, grade, jeu, cfg, sources, effets=None, tables=None, **kw):
        self.chef, self.grade = chef, grade
        self.NOM_CIBLE = "chateau %d" % grade
        self.LA_CIBLE = "le chateau %d" % grade
        self.NOM_PAUSE = "l'attaque du chateau %d" % grade
        if kw.get("journal"):
            kw["fichier_etat"] = os.path.join(tours.DOSSIER_CAPTURES, "etat_daimyo_%d.json" % grade)
        super().__init__(jeu, cfg, sources, effets, **kw)
        self.tables = tables
        self.derniere_recharge = 0       # recharge totale du dernier combat (elle grandit a chaque combat)
        self.reduction = 1.0             # part restante apres la reduction de l'alliance
        self.points = self.medailles = 0
        self.absent = True               # pas encore vu dans gda
        self.raison = None               # pourquoi ce camp est arrete
        self.passes_dits = False
        self.sans_gemmes, self.sans_cour_ev = set(), set()
        self.sans_message = []           # [(commandant, arrivee)] : arrives sans message de combat, a verifier dans le jeu
        self.defaites = {}               # commandant -> defaites de suite sans survivant
        self.ecartes = set()             # commandants mis de cote (ils perdent)
        self.dernier_signe = float("-inf")       # dernier combat annonce, ou dernier saut de recharge

    def _cle_vol(self):
        return ("daimyo", self.grade)

    def palier(self):
        return self.camps.get(self.camp_id) or {}

    def texte_niveau(self, v):
        return "niveau %s" % (self.niveau_camp() or "?")

    def _nom_cible(self, article=False):
        return "%schateau %d (%d,%d)" % ("le " if article else "", self.grade, self.x, self.y)

    def noter_gda(self, e):
        """Etat lu avec gda (None : ce camp n'y est pas)."""
        self.absent = e is None
        if e is None:
            return None
        self.x, self.y, self.camp_id = e["x"], e["y"], e["palier"]
        self.cle = (self.kid, self.x, self.y)
        p = self.palier()
        if p:
            self.derniere_recharge = (prochaines_recharges(p, 0, e["combats"]) or [0])[-1] if e["combats"] < 1000 else p["maxi"]
        entree = [ZONE_CHATEAU, self.x, self.y, -1, -1, e["recharge"], self.derniere_recharge, 0, e["palier"]]
        self._noter_entree(entree)
        if not self.combats:
            self._blocages_vus = self.nouveaux_blocages
        self.v_combat = -1
        return entree

    def _noter_entree(self, e):
        if len(e) > 6 and isinstance(e[6], (int, float)) and e[6] > 0:
            self.derniere_recharge = e[6]
        super()._noter_entree(e)

    async def _lire_tour(self):
        if not await self.chef.lire_etat():
            return False
        e = self.chef.chateaux.get(self.grade)
        return None if e is None else [ZONE_CHATEAU, self.x, self.y, -1, -1, e["recharge"], self.derniere_recharge, 0, e["palier"]]

    def _combat(self, d):
        n = len(self.combats)
        super()._combat(d)
        if len(self.combats) > n:
            gains = (d.get("A") or {}).get("G")
            for cle, nom in (("SP", "points"), ("SM", "medailles")):
                self.combats[-1][nom] = sum(g[1] for g in gains if isinstance(g, list) and len(g) == 2 and g[0] == cle
                                            and isinstance(g[1], (int, float))) if isinstance(gains, list) else 0
            sa = d["A"]["M"]["SA"]
            if len(sa) > 6 and isinstance(sa[6], (int, float)) and 0 < sa[5] <= sa[6]:
                self.reduction = max(0.1, sa[5] / sa[6])

    def _traiter_combats(self):
        while self.combats:
            c = self.combats.pop(0)
            self.nb_combats += 1
            qui = "commandant %d" % c["pos"] if c["pos"] is not None else "armee"
            self.dernier_signe = self.horloge()
            if c["points"]:
                self.defaites.pop(c["pos"], None)
                self.victoires_gagnees += 1
                self.points += int(c["points"])
                self.medailles += int(c.get("medailles") or 0)
                self.sans_hausse = 0
                self._noter("COMBAT (%s) : chateau %d, victoire : +%d medailles, +%d points shogun ; recharge %s. %s." % (
                    qui, self.grade, c.get("medailles") or 0, c["points"], duree(max(0, c["T"])), self.chef.texte_compte("attaque")))
            elif c["T"] > 2 and not c.get("nouveau_blocage"):
                self.sans_hausse += 1
                if c.get("tt_connu", True):
                    self.espacement = min(montee.ESPACEMENT_MAX, self.espacement + 2)
                self._noter("COMBAT (%s) : chateau %d, arrivee pendant la recharge (encore %s) : pas de combat. Arrivees espacees de %.1f s."
                            % (qui, self.grade, duree(c["T"]), self.espacement))
                if self.sans_hausse >= montee.SANS_HAUSSE_MAX:
                    self.sans_hausse = 0
                    self._pause(montee.PAUSE_PROBLEME, "%d attaques de suite arrivees pendant la recharge." % montee.SANS_HAUSSE_MAX)
            else:
                self._sauver_etat()
                self._noter("COMBAT (%s) : chateau %d, DEFAITE." % (qui, self.grade))
                self._arreter("combat perdu : ton attaque est trop faible pour ce chateau (%s)" % self.texte_niveau(None))
        self._sauver_etat()

    def _arreter(self, raison):
        self.fini, self.raison = True, raison
        raise ArretModule("chateau %d : %s" % (self.grade, raison))

    def _terminer(self, raison):
        self._arreter(raison)

    # ---- limites communes aux quatre chateaux
    def _attaques_utiles(self):
        return self.chef.attaques_restantes(self.palier().get("points") or 0)

    def _raison_fin(self, utiles):
        return "limite choisie atteinte"

    def _blocages_prevus(self, n):
        p = self.palier()
        if not p:
            return montee.ModuleMontee._blocages_prevus(self, n)
        return [b * self.reduction for b in prochaines_recharges(p, self.derniere_recharge, n)]

    # ---- plus de passe-temps choisis : le bot attend la recharge
    def _reste_passes(self):
        tours.stock_passes(self.jeu, self.stock, montee.PASSES)
        return any(self.stock.get(c, 1) > 0 for c in self.cfg["passes"])

    def _dire_attente(self):
        b = self._blocage() or 0
        self.attend_quoi = "attend la recharge"
        if not self.passes_dits:
            self.passes_dits = True
            self._noter("   chateau %d : %s ; le bot attend la fin de la recharge (encore %s)." % (self.grade,
                        "ATTENTION : plus aucun des passe-temps choisis (%s) en stock" % montee.texte_passes(self.cfg["passes"])
                        if self.cfg["passes"] else "aucun passe-temps choisi", duree(max(0, b))))

    def _sauter_utile(self, t):
        return super()._sauter_utile(t) and self._reste_passes()

    async def _sauter(self):
        await super()._sauter()
        self.dernier_signe = self.horloge()
        if (self._blocage() or 0) <= 0:
            self.passes_dits = False

    def _pause(self, secondes, raison):
        if raison.startswith("plus aucun des passe-temps"):
            return                                # dit une fois (_dire_attente), et on attend la fin de la recharge
        super()._pause(secondes, raison)

    # ---- 01/01 : aucun survivant : le jeu n'envoie pas de message de combat (avant : le commandant repartait perdre sans fin)
    def _sans_nouvelles(self):
        avant = list(self.vol)
        super()._sans_nouvelles()
        self.sans_message += [(a["pos"], a["arrivee"]) for a in avant if a not in self.vol]

    async def _verifier_defaites(self):
        """Chateau relu sans recharge, et ni combat ni saut depuis l'arrivee : l'attaque a ete perdue (gagnee, il serait en recharge)."""
        attente, self.sans_message = self.sans_message, []
        entree = await self._lire_tour()
        if not entree or entree[5] > 0:
            return                                # pas de reponse, ou une victoire dont le message s'est perdu
        for pos, arrivee in attente:
            if self.dernier_signe >= arrivee - 1 or pos in self.ecartes:
                continue                          # un autre combat ou un saut depuis : on ne peut pas savoir
            n = self.defaites[pos] = self.defaites.get(pos, 0) + 1
            self._noter("COMBAT (commandant %d) : chateau %d, DEFAITE, aucun survivant (%d de suite)." % (pos, self.grade, n))
            if n >= DEFAITES_MAX:
                self._ecarter(pos)
        if all(p in self.absents for p in self.cfg["commandants"]):
            self._arreter("combat perdu : tes commandants sont trop faibles pour ce chateau (%s)" % self.texte_niveau(None))

    def _ecarter(self, pos):
        self.ecartes.add(pos)
        self.absents.add(pos)
        self._noter("   ATTENTION : commandant %d mis de cote : il perd contre le chateau %d. Les autres continuent. Renforce-le, puis relance le bot."
                    % (pos, self.grade))

    async def _lancer(self):
        if self.sans_message:
            await self._verifier_defaites()
        t = self.horloge()
        utiles = self._attaques_utiles()
        if utiles <= 0:
            if not self.vol and not self.combats and self.chef.en_vol_ailleurs(self):
                return 5                          # une attaque encore en route peut etre perdue : ce chateau repartirait
        else:
            b = self._blocage()
            if b is not None and b > self._tolerance(t) and not self._reste_passes():
                self._dire_attente()
                return min(b + 0.3, 30)
        return await super()._lancer()

    def _depart_prevu(self, t):
        quand = super()._depart_prevu(t)
        b = self._blocage() or 0
        return max(quand, t + b) if quand is not None and b > 0 and not self._reste_passes() else quand

    # ---- l'armee
    def _construire(self, adi, pos, tour, kid, chateau):
        plus = (0, 0) if pos in self.sans_gemmes else _bonus_du_jeu(adi, pos, self.tables, self.effets, self.types_effets)
        cfg = dict(self.cfg, remplir_cour=False) if pos in self.sans_cour_ev else self.cfg
        cra, info = evenements.construire_attaque(cfg, adi, pos, tour, chateau, self.effets, self._chevaux(kid), self.camps, self.types_effets,
                                                  cheval_inconnu_ok=self.simulation, niveau_joueur=self.niveau_joueur, zone=ZONE_CHATEAU,
                                                  genre=self.GENRE, sans_bonus=pos in self.cases_sans_bonus, en_plus=plus)
        self._noter_besoin(pos, info)
        return cra, info

    def _refus_du_bonus(self, pos, info):
        """Trop de soldats pour le jeu : sans les gemmes, puis sans la cour (une fois chacun par commandant)."""
        if super()._refus_du_bonus(pos, info):
            return True
        for deja, texte in ((self.sans_gemmes, "sans compter ses gemmes"), (self.sans_cour_ev, "sans cour")):
            if pos not in deja:
                deja.add(pos)
                self._noter("   commandant %d : trop de soldats pour le jeu ; ses attaques suivantes partent %s." % (pos, texte))
                return True
        return False

    def progres(self):
        b = self._blocage()
        return {"niveau": self.niveau_camp(), "recharge": round(self.horloge() + b) if b is not None and b > 0 else None,
                "en_route": len(self.vol), "attaques": self.nb_attaques, "gagnees": self.victoires_gagnees, "points": self.points, "medailles": self.medailles,
                "arrete": self.raison, "ecartes": sorted(self.ecartes), "pause": "pas dans le jeu pour l'instant" if self.absent else
                self.raison_pause if self.horloge() < self.pause_jusqua else ""}


# ============================================================================== defense d'un canton
def repartir(voulus, place, dedans, stock):
    """Soldats a mettre dans un canton. voulus : [[type, nombre ou 0 (au maximum)]] ; place : soldats au plus pour ces types ; dedans et
    stock : {type: nombre} deja dans le canton / au chateau principal. Les nombres ecrits d'abord ; les types « au maximum » se partagent le
    reste. -> ({type: a ajouter}, soldats qui manquent)"""
    cible, manque, reste = {}, 0, place
    for w, n in voulus:
        if n:
            veut = min(n, reste)
            cible[w] = min(veut, dedans.get(w, 0) + stock.get(w, 0))
            manque += veut - cible[w]
            reste -= veut
    maxis = [w for w, n in voulus if not n]
    if maxis and reste > 0:
        # ceux qui sont deja dans le canton y restent : on ne peut pas les remplacer
        parts = [min(dedans.get(w, 0), reste) for w in maxis]
        libre = max(0, reste - sum(parts))
        while libre > 0:
            ouverts = [i for i, w in enumerate(maxis) if parts[i] < dedans.get(w, 0) + stock.get(w, 0)]
            if not ouverts:
                break
            bas = min(ouverts, key=lambda i: parts[i])
            suivant = min([parts[i] for i in ouverts if parts[i] > parts[bas]], default=None)
            egaux = [i for i in ouverts if parts[i] == parts[bas]]
            pas = max(1, libre // len(egaux))
            if suivant is not None:
                pas = min(pas, suivant - parts[bas])
            for i in egaux:
                n = min(pas, libre, dedans.get(maxis[i], 0) + stock.get(maxis[i], 0) - parts[i])
                parts[i] += n
                libre -= n
        cible.update(zip(maxis, parts))
        manque += libre
    return {w: n - dedans.get(w, 0) for w, n in cible.items() if n > dedans.get(w, 0)}, manque


class Canton:
    """Un canton (camp 1 a 4) : soldats et engins mis en place, Daimyo provoque, resultat lu, recharge sautee, et ainsi de suite."""

    def __init__(self, chef, grade, cfg):
        self.chef, self.grade, self.cfg = chef, grade, cfg
        self.x = self.y = self.palier_id = None
        self.niveau = self.points_camp = self.combats = 0
        self.recharge = (0, 0.0)            # (secondes, heure de lecture)
        self.absent = True
        self.arrivee = None                 # heure d'arrivee du Daimyo provoque
        self.avant = None                   # etat du canton avant le combat : (palier, niveau, points, combats)
        self.essais = 0
        self.pause = float("-inf")
        self.texte = ""                     # ce que le canton attend (interface)
        self.dits = set()
        self.refus = 0
        self.place = None                   # soldats dans le canton a la derniere lecture
        self.declenches = self.gagnees = self.points = self.medailles = 0
        self.fini, self.raison = False, None

    # ---- etat
    def palier(self):
        return self.chef.paliers.get(self.palier_id) or {}

    def noter_gda(self, e):
        self.absent = e is None
        if e is None:
            return
        self.x, self.y, self.palier_id = e["x"], e["y"], e["palier"]
        self.niveau, self.points_camp, self.combats = e["niveau"], e["points"], e["combats"]
        self.recharge = (e["recharge"], self.chef.horloge())

    def noter_carte(self, e):
        """Entree de carte [38, x, y, ...]."""
        if isinstance(e[5], (int, float)) and not isinstance(e[5], bool):
            self.recharge = (e[5], self.chef.horloge())

    def reste(self):
        return max(0.0, self.recharge[0] - (self.chef.horloge() - self.recharge[1]))

    def _dire(self, cle, texte):
        """Un message par raison, jusqu'a la prochaine provocation."""
        if cle not in self.dits:
            self.dits.add(cle)
            self.chef._noter("   canton %d : %s" % (self.grade, tours.sans_accents(texte)))

    def _attendre(self, secondes, texte):
        self.pause, self.texte = self.chef.horloge() + secondes, texte
        return secondes

    def arreter(self, raison):
        self.fini, self.raison, self.texte = True, raison, ""
        self.chef._noter("CANTON %d ARRETE : %s." % (self.grade, raison))

    # ---- un passage : une etape -> secondes avant la suivante (None : plus rien a faire)
    async def passage(self):
        ch, t = self.chef, self.chef.horloge()
        if self.fini:
            return None
        if self.arrivee is not None:
            if t < self.arrivee + APRES_ARRIVEE:
                self.texte = "le Daimyo arrive"
                return self.arrivee + APRES_ARRIVEE - t
            return await self._resultat()
        if self.absent:
            self.texte = "pas dans le jeu pour l'instant"
            return 60
        if t < self.pause:
            return self.pause - t
        if KID in (getattr(ch.partage, "royaumes_bloques", None) or ()):
            return self._attendre(5, "château attaqué : attend")
        if ch.defenses_restantes(self.palier().get("points") or 0) <= 0:
            if not ch.cantons_en_route():
                self.fini, self.raison = True, "limite choisie atteinte"
            self.texte = "assez de défenses pour la limite"
            return 5
        b = self.reste()
        if b > TOLERANCE and not ch.reste_passes_defense():
            self._dire("passes", "%s ; le bot attend la fin de la recharge (encore %s)." % (
                "ATTENTION : plus aucun des passe-temps choisis (%s) en stock" % montee.texte_passes(ch.cfg["defense"]["passes"])
                if ch.cfg["defense"]["passes"] else "aucun passe-temps choisi", duree(b)))
            self.texte = "attend la recharge"
            return min(b + 0.3, 60)
        attente = await self._preparer()                # d'abord la defense : pas de passe-temps gache s'il manque des soldats
        if attente is not None:
            return attente
        if self.reste() > TOLERANCE:
            return await self._sauter()
        if self.reste() > 0:
            self.texte = "attend la recharge"
            return self.reste() + 1                     # (le jeu arrondit la recharge a la seconde)
        return await self._provoquer()

    async def _resultat(self):
        ch = self.chef
        if not await ch.lire_etat() or self.absent:
            return 5
        p0, niveau, points, combats = self.avant
        gagne = self.niveau > niveau or self.points_camp > points
        if not gagne and self.combats <= combats and self.reste() <= 0 and self.essais < RESULTAT_ESSAIS:
            self.essais += 1                            # le combat n'est pas encore compte par le jeu
            return 3
        self.arrivee, self.avant, self.essais, self.texte = None, None, 0, ""
        self.dits.clear()
        gain, medailles = ((ch.paliers.get(p0) or {}).get(k) or 0 for k in ("points", "medailles"))
        if gagne:
            self.gagnees += 1
            self.points += gain
            self.medailles += medailles
            ch._noter("DEFENSE GAGNEE : canton %d (niveau %d), +%d medailles, +%d points shogun ; recharge %s. %s." % (
                self.grade, niveau, medailles, gain, duree(self.reste()), ch.texte_compte("defense")))
        else:
            ch._noter("DEFENSE PERDUE : canton %d (niveau %d)." % (self.grade, niveau))
            self.arreter("combat perdu : ta defense est trop faible pour ce canton")
        return 0.1

    # ---- la defense
    async def _preparer(self):
        """Soldats et engins du canton -> None (tout est en place), ou secondes d'attente."""
        ch, c = self.chef, self.cfg
        cap = self.palier().get("capacite")
        if not cap:
            self._dire("palier", "ce canton est inconnu des donnees du jeu (palier %s) : mets a jour les donnees du jeu." % self.palier_id)
            return self._attendre(600, "données du jeu à mettre à jour")
        d = await self._lire_defense()
        if d is None:
            return self._refuse("le jeu ne donne pas la defense du canton")
        dedans, total = ch.soldats_du_canton(d)
        listes = {p[0]: sum(dedans.get(w, 0) for w in SOLDATS_DEF[p[0]][2]) for p in c["soldats"]}
        place = max(0, cap - (total - sum(listes.values())))
        incomplet = ch.cfg["defense"]["incomplet"]
        libre = {w: LIMITE_MAX for w in listes}
        if repartir(c["soldats"], place, listes, libre)[0] and total < cap:
            stock = await ch.stock_principal(self)
            if stock is None:
                return self._refuse("le jeu ne donne pas les soldats du chateau principal")
            dispo = {w: sum(stock.get(i, 0) for i in SOLDATS_DEF[w][2]) for w in listes}
            ajouts, manque = repartir(c["soldats"], place, listes, dispo)
            if manque and not incomplet:
                self._dire("soldats", "ATTENTION : il manque %d soldats au chateau principal pour remplir ce canton ; le Daimyo n'est pas "
                                      "provoque, le bot regarde de nouveau toutes les %s." % (manque, duree(MANQUE_RELIRE)))
                return self._attendre(MANQUE_RELIRE, "il manque %d soldats" % manque)
            envoi, reste = [], cap - total              # jamais plus que la place du canton
            for w, n in ajouts.items():
                n = min(n, reste)
                reste -= n
                for i in SOLDATS_DEF[w][2]:
                    q = min(n, stock.get(i, 0))
                    if q > 0:
                        envoi.append([i, q])
                        n -= q
            if envoi:
                if ch.simulation:
                    self._dire("simulation", "[SIMULATION] %d soldats seraient mis dans ce canton." % sum(q for _, q in envoi))
                else:
                    for i in range(0, len(envoi), LOT_SOLDATS):
                        rep = await ch.demander("cdd", {"SID": ch.chateau["id"], "TX": self.x, "TY": self.y, "A": envoi[i:i + LOT_SOLDATS]})
                        if not rep or rep[1] != 0:
                            return self._refuse("le jeu refuse les soldats (%s)" % ("code %s" % rep[1] if rep else "pas de reponse"))
                    ch._noter("CANTON %d : %d soldats ajoutes (%d / %d)." % (self.grade, sum(q for _, q in envoi),
                                                                              total + sum(q for _, q in envoi), cap))
                    total += sum(q for _, q in envoi)
                    d = await self._lire_defense() or d
        self.place = [total, cap]
        if total <= 0 and not ch.simulation:
            self._dire("vide", "ATTENTION : aucun des soldats choisis au chateau principal : le Daimyo n'est pas provoque.")
            return self._attendre(MANQUE_RELIRE, "aucun soldat choisi en stock")
        dfw, manques = self._engins(d)
        if manques:
            self._dire("engins", "ATTENTION : il manque des engins : %s%s." % (" ; ".join(manques[:3]),
                       "" if incomplet else " ; le Daimyo n'est pas provoque, le bot regarde de nouveau toutes les %s" % duree(MANQUE_RELIRE)))
            if not incomplet:
                return self._attendre(MANQUE_RELIRE, "il manque des engins")
        return await self._poser(d, dfw)

    def _base(self):
        return {"CX": self.x, "CY": self.y, "AID": AID_CANTON}

    async def _lire_defense(self):
        rep = await self.chef.demander("dfc", dict(self._base(), KID=-1), 20)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        return d if isinstance(d, dict) and all(isinstance(d.get(k), dict) for k in ("dfw", "dfk", "dfm")) else None

    def _engins(self, d):
        """Mur et porte voulus -> (dfw, manques). Le plus haut niveau assez nombreux ; sinon l'engin de secours ; sinon ce qu'il reste."""
        stock, manques, sec = khan_defense.DefenseKhan._dispo(d), [], self.cfg.get("secours") or {}

        def prendre(w, q):
            niveaux = ENGINS_DEF[w][3]
            i = next((i for i in niveaux if stock.get(i, 0) >= q), None)
            if i is None:
                return None
            stock[i] -= q
            return [i, q]

        def poser(case, genre):
            if not case:
                return [-1, 0]
            w, q = case
            pris = prendre(w, q) or (prendre(sec[genre], q) if sec.get(genre) else None)
            if pris:
                return pris
            i = max([x for v in (w, sec.get(genre)) if v for x in ENGINS_DEF[v][3]], key=lambda x: stock.get(x, 0))
            n = stock.get(i, 0)
            stock[i] = 0
            manques.append("%s %d sur %d" % (ENGINS_DEF[w][0], n, q))
            return [i, n] if n > 0 else [-1, 0]
        dfw = self._base()
        for cote, m in self.cfg["mur"].items():
            s = [poser(x, khan_defense.genre_case(cote, i)) for i, x in enumerate(m["cases"])]
            dfw[cote] = {"S": s + [[-1, 0]] * (khan_defense.CASES[cote] - len(s)), "UP": m["soldats"], "UC": m["melee"]}
        return dfw, manques

    async def _poser(self, d, dfw):
        ch = self.chef
        if ch.simulation:
            return None
        pareil = all(not khan_defense.DefenseKhan._a_remettre(khan_defense._slots((d["dfw"].get(c) or {}).get("S"), khan_defense.CASES[c]), dfw[c]["S"])
                     and (d["dfw"].get(c) or {}).get("UP") == dfw[c]["UP"] and (d["dfw"].get(c) or {}).get("UC") == dfw[c]["UC"] for c in "LMR")
        envois = [] if pareil else [("dfw", dfw)]
        k = d["dfk"]
        if k.get("UC") != self.cfg["cour"]:
            n = khan_defense.CASES_COUR
            envois.append(("dfk", dict(self._base(), MAUCT=k.get("MAUCT") or 0, UC=self.cfg["cour"], S=khan_defense._slots(k.get("S"), n),
                                       STS=khan_defense._slots(k.get("STS"), n))))
        for cmd, donnees in envois:
            rep = await ch.demander(cmd, donnees)
            if not rep or rep[1] != 0:
                return self._refuse("le jeu refuse la defense (%s, %s)" % (cmd, "code %s" % rep[1] if rep else "pas de reponse"))
        if envois:
            ch._noter("CANTON %d : defense en place." % self.grade)
        return None

    def _refuse(self, texte):
        self.refus += 1
        if self.refus >= REFUS_MAX:
            self.arreter("%s, %d fois de suite" % (texte, self.refus))
            return 0.1
        self._dire(texte, "%s : nouvel essai dans %s." % (texte, duree(REFUS_PAUSE)))
        return self._attendre(REFUS_PAUSE, "refus du jeu : nouvel essai bientôt")

    # ---- recharge et provocation
    async def _sauter(self):
        ch, utilises, b0 = self.chef, {}, self.reste()
        c = ch.cfg["defense"]
        for _ in range(montee.SAUTS_MAX):
            b = self.reste()
            dispo = ch.passes_dispo(c["passes"])
            if b <= TOLERANCE or not dispo or ch.attaque_bientot():
                break
            if b > montee.BLOCAGE_MAX:
                self._dire("anormal", "recharge anormale (%s) : pas de passe-temps." % duree(b))
                return self._attendre(300, "recharge anormale")
            plan = montee.plan_passes(b - TOLERANCE, dispo, c["ordre_passes"], ch.stock, montee.PASSES_PAR_BLOCAGE)
            if not plan:
                break
            if ch.simulation:
                self._dire("simulation-passes", "[SIMULATION] recharge de %s : les passe-temps seraient utilises." % duree(b))
                self.recharge = (0, ch.horloge())
                return 0.1
            code = plan[0]
            if not await ch.passe_temps(self, code):
                continue
            utilises[code] = utilises.get(code, 0) + 1
        if utilises:
            ch._noter("   canton %d : recharge de %s sautee (%s) -> %s." % (self.grade, duree(b0), montee.texte_utilises(utilises),
                      "pret" if self.reste() <= TOLERANCE else "encore %s" % duree(self.reste())))
        return 0.1 if utilises else 2

    async def _provoquer(self):
        ch = self.chef
        if ch.simulation:
            ch._noter("[SIMULATION] canton %d : le Daimyo serait provoque." % self.grade)
            self.declenches += 1
            return self._attendre(600, "simulation")
        avant = (self.palier_id, self.niveau, self.points_camp, self.combats)
        rep = await ch.demander("ldt", {"TX": self.x, "TY": self.y, "SMK": 0, "SPK": 0})
        m = (T.json_ou_none(rep[2]) or {}).get("M") if rep and rep[1] == 0 else None
        if not isinstance(m, dict) or not isinstance(m.get("TT"), (int, float)):
            if not await ch.lire_provocations() or self.arrivee is None:      # reponse perdue : il est peut-etre parti
                return self._refuse("le jeu refuse de provoquer le Daimyo (%s)" % ("code %s" % rep[1] if rep else "pas de reponse"))
        else:
            self.arrivee = ch.horloge() + m["TT"] - (m.get("PT") or 0)
        self.avant = avant
        self.declenches += 1
        self.refus = 0
        self.dits.clear()
        ch._noter("CANTON %d (niveau %d) : Daimyo provoque, il arrive dans %s. %s." % (self.grade, self.niveau, duree(self.arrivee - ch.horloge()),
                                                                                       ch.texte_compte("defense")))
        return 0.1

    def progres(self):
        t, b = self.chef.horloge(), self.reste()
        return {"niveau": self.niveau or None, "recharge": round(t + b) if b > 0 else None, "arrivee": round(self.arrivee) if self.arrivee else None,
                "declenches": self.declenches, "gagnees": self.gagnees, "points": self.points, "medailles": self.medailles, "arrete": self.raison, "pause": self.texte,
                "soldats": self.place}


# ============================================================================== le module
AID_CANTON = -1.7976931348623157e+308       # ce que le jeu envoie a la place du numero de chateau pour un canton


class ModuleDaimyo(tours.ModuleTours):
    """Les chateaux attaques (CampDaimyo) et les cantons defendus (Canton), chacun son tour ; une attaque a faire passe d'abord."""
    NOM_MODULE = "DAIMYO"
    TYPES_CIBLES = ()

    def __init__(self, jeu, cfg, sources, effets=None, tables=None, paliers=None, types_effets=None, chateau=None, **kw):
        kw.setdefault("journal", os.path.join(tours.DOSSIER_CAPTURES, "journal_daimyo.txt"))
        kw.setdefault("fichier_etat", None)
        super().__init__(jeu, cfg, sources, effets, **kw)
        self.paliers, self.chateau = paliers or {}, chateau
        self.chateaux, self.lus = {}, float("-inf")      # dernier gda : chateaux, heure
        self.absences = 0
        self.fini = False
        self.stock, self.ecartes = {}, {}
        self.utilises = {c: 0 for c in montee.PASSES}    # passe-temps des cantons
        self.avant = {"attaque": [0, 0], "defense": [0, 0]}       # [combats, points] d'avant une coupure
        self.medailles_avant = {"attaque": 0, "defense": 0}
        a, d = cfg["attaque"], cfg["defense"]
        communs = {k: v for k, v in kw.items() if k != "fichier_etat"}
        communs["partage"] = self.partage
        self.camps = [CampDaimyo(self, g, jeu, c, sources, effets, tables=tables, camps=self.paliers, types_effets=types_effets, **communs)
                      for g, c in (a["camps"] if a else {}).items()]
        self.cantons = [Canton(self, g, c) for g, c in (d["camps"] if d else {}).items()]
        self._ordre = {s.grade: float("-inf") for s in self.camps}
        self.prochain_canton = float("-inf")
        self._ecouteur = isinstance(getattr(jeu, "ecouteurs", None), list)
        if self._ecouteur:
            jeu.ecouteurs.append(self._ecouter)

    # ---- demandes au jeu
    async def demander(self, cmd, donnees, delai=15):
        await self._vider()
        await self.jeu.envoyer(cmd, donnees)
        rep = await self.jeu.attendre(cmd, delai)
        if rep and not self._ecouteur:
            self._ecouter(rep)
        return rep

    def _ecouter(self, msg):
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
        except (TypeError, IndexError):
            return
        if code != 0 or not isinstance(payload, str) or not self.cantons:
            return
        if cmd == "sce":
            for e in T.json_ou_none(payload) or []:
                if isinstance(e, list) and len(e) == 2 and e[0] in montee.PASSES and entier(e[1]) is not None:
                    self.stock[e[0]] = e[1]
        elif cmd in ("gaa", "msd") and "[38," in payload.replace(" ", ""):
            d = T.json_ou_none(payload)
            ai = d.get("AI") if isinstance(d, dict) and d.get("KID", KID) == KID else None
            for e in (ai if isinstance(ai, list) and ai and isinstance(ai[0], list) else [ai]):
                if isinstance(e, list) and len(e) > 5 and e[0] == ZONE_CANTON:
                    for c in self.cantons:
                        if (c.x, c.y) == (e[1], e[2]):
                            c.noter_carte(e)

    def _retour(self, payload):
        for s in self.camps:
            s._retour(payload)

    async def lire_etat(self):
        """gda : place, niveau, points et recharge des camps -> False si le jeu ne repond pas."""
        rep = await self.demander("gda", {}, 10)
        if not rep:
            return False
        lu = lire_gda(rep[2]) if rep[1] == 0 else ({}, {})
        if lu is None:
            return False
        self.lus = self.horloge()
        self.chateaux, cantons = lu
        self.absences = 0 if self.chateaux or cantons else self.absences + 1
        for s in self.camps:
            s.noter_gda(self.chateaux.get(s.grade))
        for c in self.cantons:
            c.noter_gda(cantons.get(c.grade))
        if self.chateaux or cantons:
            self._sauver_vu(cantons)
        return True

    def _sauver_vu(self, cantons):
        """Pour la page Daimyo : difficulte, niveaux et places (captures/daimyo.json)."""
        if not self.journal:
            return
        t = time.time()

        def texte(e):
            p = self.paliers.get(e["palier"]) or {}
            return {"niveau": e["niveau"], "points": e["points"], "besoin": p.get("besoin"), "gain": p.get("points"), "capacite": p.get("capacite"),
                    "recharge": round(t + e["recharge"]) if e["recharge"] > 0 else None}
        diff = next((self.paliers[e["palier"]].get("difficulte") for d in (self.chateaux, cantons) for e in d.values() if e["palier"] in self.paliers), None)
        try:
            tmp = FICHIER_VU + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"t": t, "compte": self.partage.compte, "difficulte": DIFFICULTES.get(diff),
                           "chateaux": {str(g): texte(e) for g, e in self.chateaux.items()},
                           "cantons": {str(g): texte(e) for g, e in cantons.items()}}, f, ensure_ascii=False)
            os.replace(tmp, FICHIER_VU)
        except OSError:
            pass

    async def lire_provocations(self):
        """Armees des Daimyos deja en route vers les cantons -> False si la liste n'a pas ete lue."""
        lus = await self._lire_gam()
        if lus is None:
            return False
        for e in lus:
            m = e.get("M") if isinstance(e, dict) else None
            ta = m.get("TA") if isinstance(m, dict) else None
            if not isinstance(ta, list) or len(ta) < 3 or ta[0] != ZONE_CANTON or m.get("T") != MOUVEMENT_DAIMYO or m.get("D") == 1:
                continue
            for c in self.cantons:
                if (c.x, c.y) == (ta[1], ta[2]) and c.arrivee is None:
                    c.arrivee = self.horloge() + max(0, (m.get("TT") or 0) - (m.get("PT") or 0))
                    c.avant = (c.palier_id, c.niveau, c.points_camp, c.combats)
        return True

    # ---- soldats du canton, stock du chateau principal
    def soldats_du_canton(self, d):
        """Reponse dfc -> ({soldat: nombre}, total dans le canton)."""
        inv = combat.inventaire_depuis_adi((d.get("gui") or {}).get("I") or [])
        ids = {i for v in SOLDATS_DEF.values() for i in v[2]}
        dedans = {w: n for w, n in inv.items() if w in ids}
        u = entier(d["dfw"].get("U"))
        return dedans, max(sum(dedans.values()), u or 0)

    async def stock_principal(self, canton):
        await self._vider()
        await self.jeu.envoyer("jca", {"CID": self.chateau["id"], "KID": KID})       # sdi se lit dans le monde du dernier chateau ouvert
        await self.jeu.attendre("jaa", 5)
        rep = await self.demander("sdi", {"TX": canton.x, "TY": canton.y, "SX": self.chateau["x"], "SY": self.chateau["y"]}, 20)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        i = (d.get("gui") or {}).get("I") if isinstance(d, dict) else None
        return combat.inventaire_depuis_adi(i) if isinstance(i, (list, dict)) else None

    # ---- passe-temps des cantons
    def passes_dispo(self, choisis):
        tours.stock_passes(self.jeu, self.stock, montee.PASSES)
        t = self.horloge()
        return {c: montee.PASSES[c] for c in choisis if self.stock.get(c, 1) > 0 and self.ecartes.get(c, 0) <= t}

    def reste_passes_defense(self):
        return bool(self.passes_dispo(self.cfg["defense"]["passes"]))

    async def passe_temps(self, canton, code):
        avant = self.stock.get(code)
        rep = await self.demander("msd", {"X": canton.x, "Y": canton.y, "MID": -1, "NID": -1, "MST": code, "KID": str(KID)}, 5)
        if rep and rep[1] == 0:
            self.utilises[code] += 1
            if avant is not None and self.stock.get(code) == avant:
                self.stock[code] = avant - 1
                if isinstance(getattr(self.jeu, "monnaies", None), dict) and self.jeu.monnaies.get(code) == avant:
                    self.jeu.monnaies[code] = avant - 1
            return True
        if rep and rep[1] == tours.CODE_PLUS_DE_PASSE:
            tours.noter_passe_vide(self.jeu, self.stock, code)
        else:
            self.ecartes[code] = self.horloge() + montee.PAUSE_PASSES
        self._noter("   passe-temps %s refuse par le jeu (%s)." % (montee.NOMS_PASSES[code], "code %s" % rep[1] if rep else "pas de reponse"))
        return False

    # ---- limites : une pour l'attaque, une pour la defense
    def compte(self, quoi):
        """[combats lances, points gagnes] depuis le lancement (coupures comprises)."""
        n, p = self.avant[quoi]
        if quoi == "attaque":
            return [n + sum(s.nb_attaques for s in self.camps), p + sum(s.points for s in self.camps)]
        return [n + sum(c.declenches for c in self.cantons), p + sum(c.points for c in self.cantons)]

    def medailles(self, quoi):
        """Medailles de samourais gagnees depuis le lancement (la monnaie du joueur ; les points de shogun montent le niveau des camps)."""
        return self.medailles_avant[quoi] + sum(x.medailles for x in (self.camps if quoi == "attaque" else self.cantons))

    def _restants(self, quoi, prevus, gain):
        c, (n, p) = self.cfg[quoi], self.compte(quoi)
        reste = LIMITE_MAX
        if c["max_combats"]:
            reste = c["max_combats"] - n
        if c["max_points"]:
            manque = c["max_points"] - p - prevus
            reste = min(reste, 0 if manque <= 0 else -(-manque // gain) if gain else 1)
        return reste

    def attaques_restantes(self, gain):
        return self._restants("attaque", sum((len(s.vol) + len(s.combats)) * (s.palier().get("points") or 0) for s in self.camps), gain)

    def defenses_restantes(self, gain):
        return self._restants("defense", sum(c.palier().get("points") or 0 for c in self.cantons if c.arrivee is not None), gain)

    def texte_compte(self, quoi):
        n, p = self.compte(quoi)
        c = self.cfg[quoi]
        return "%d %s%s, %d medailles, %d points shogun%s depuis le lancement" % (n, "attaque(s)" if quoi == "attaque" else "defense(s)",
                                                                    " sur %d" % c["max_combats"] if c["max_combats"] else "",
                                                                    self.medailles(quoi), p, " sur %d" % c["max_points"] if c["max_points"] else "")

    def en_vol_ailleurs(self, camp):
        return any(s is not camp and (s.vol or s.combats) for s in self.camps)

    def cantons_en_route(self):
        return any(c.arrivee is not None for c in self.cantons)

    def reprendre(self, m0):
        """Apres une coupure : compteurs et camps arretes (combat perdu) comme avant."""
        self.avant = {q: m0.compte(q) if m0.cfg[q] else [0, 0] for q in ("attaque", "defense")}
        self.medailles_avant = {q: m0.medailles(q) for q in ("attaque", "defense")}
        for vieux, neufs in ((m0.camps, self.camps), (m0.cantons, self.cantons)):
            for v in vieux:
                n = next((n for n in neufs if n.grade == v.grade), None)
                if n is not None and v.raison:
                    n.fini, n.raison = True, v.raison
                elif n is not None and getattr(v, "ecartes", None):
                    n.ecartes |= v.ecartes
                    n.absents |= v.ecartes

    # ---- ce que le lanceur demande
    def _actifs(self):
        return [s for s in self.camps if not s.fini]

    def urgence(self):
        return not self.fini and not self.a_preparer and any(s.urgence() for s in self._actifs() if not s.absent)

    def prochain_depart_salve(self):
        """Secondes avant le prochain depart d'un des chateaux (Partage.salves), ou None."""
        if self.fini or self.a_preparer:
            return None
        return min((r for r in (s.prochain_depart_salve() for s in self._actifs() if not s.absent) if r is not None), default=None)

    def commandants_gardes(self):
        return set() if self.fini or self.a_preparer else {p for s in self._actifs() for p in s.cfg["commandants"]}

    def soldats_a_garder(self):
        if self.fini or self.a_preparer:
            return None
        l = [x for x in (s.soldats_a_garder() for s in self._actifs() if not s.absent) if x]
        return dict(l[0], listes=[y for x in l for y in x["listes"]]) if l else None

    def verifier_en_route(self, armees, complete=False):
        return sum(s.verifier_en_route(armees, complete) or 0 for s in self.camps)

    def en_vol(self):
        return set().union(*(s.en_vol() for s in self.camps))

    def a_verifier(self):
        return bool(self.camps)

    def _sauver_etat(self):
        for s in self.camps:
            s._sauver_etat()

    def attaque_bientot(self):
        """Une attaque a traiter tout de suite, ou qui arrive dans quelques secondes : pas d'etape de canton maintenant."""
        t = self.horloge()
        return any(s.urgence() or any(a["arrivee"] - CALME < t for a in s.vol) for s in self._actifs())

    def activite(self):
        a = super().activite()
        if not a["texte"]:
            l = ["canton %d : %s" % (c.grade, c.texte) for c in self.cantons if c.texte and not c.fini]
            l += ["château %d : %s" % (s.grade, s.attend_quoi) for s in self._actifs() if s.attend_quoi and not s.vol]
            a["texte"] = " ; ".join(l[:2])
        return a

    def progres(self):
        res = {"pause": self.texte_preparation(), "fini": self.fini}
        for quoi, l in (("attaque", self.camps), ("defense", self.cantons)):
            c = self.cfg[quoi]
            if c:
                n, p = self.compte(quoi)
                res[quoi] = {"combats": n, "points": p, "medailles": self.medailles(quoi), "max_combats": c["max_combats"], "max_points": c["max_points"],
                             "camps": {str(x.grade): x.progres() for x in l}}
        passes = dict(self.utilises)
        for s in self.camps:
            for k, n in s.utilises.items():
                passes[k] = passes.get(k, 0) + n
        res["passes"] = {k: n for k, n in passes.items() if n}
        return res

    # ---- demarrage et passages
    async def preparer(self):
        await difficulte.assurer(self, difficulte.SAMOURAIS)
        if not await self.lire_etat():
            raise tours.PasDeReponse("le jeu ne donne pas les camps des Daimyos")
        if self.absences:
            self.absences = 0
            raise tours.EvenementAbsent("DAIMYO : pas de camp de Daimyo dans le jeu. L'evenement des samourais est-il en cours ?")
        if self.cantons and not await self.lire_provocations():
            raise tours.PasDeReponse("le jeu ne donne pas les mouvements (Daimyos deja provoques)")
        for s in self.camps:
            s._combats_deja_lus()
            self._noter("CHATEAU %d : %s" % (s.grade, "pas dans le jeu pour l'instant." if s.absent else "%s, %s." % (
                s.texte_niveau(None), "attaquable" if (s._blocage() or 0) <= 0 else "recharge encore %s" % duree(s._blocage()))))
        for c in self.cantons:
            self._noter("CANTON %d : %s" % (c.grade, "pas dans le jeu pour l'instant." if c.absent else "niveau %d, %s soldats au plus, %s." % (
                c.niveau, c.palier().get("capacite") or "?", "le Daimyo arrive dans %s" % duree(max(0, c.arrivee - self.horloge())) if c.arrivee
                else "pret" if c.reste() <= 0 else "recharge encore %s" % duree(c.reste()))))

    async def cycle(self):
        if self.a_preparer:
            await self._absorber()
            attente = self.preparer_a - self.horloge()
            if attente <= 0:
                attente = await tours.preparer_ou_attendre(self)
            if attente is not None:
                return attente
        await self._absorber()
        t = self.horloge()
        if t - self.lus >= RELIRE and not self.attaque_bientot():
            self.lus = t - RELIRE + 60                   # pas de reponse : nouvel essai dans 1 min
            await self.lire_etat()
            if self.absences >= ABSENCES_MAX:
                self._terminer("l'evenement est termine")
            if self.absences:
                self.lus = self.horloge() - RELIRE + 60
        attentes = [30.0]
        for s in sorted(self._actifs(), key=lambda s: (not s.urgence(), self._ordre[s.grade])):
            if s.absent:
                continue
            if any(x is not s and x.urgence() for x in self._actifs()) and not s.urgence():
                continue
            avant = s.nb_attaques
            try:
                attentes.append(await s._passage())
            except ArretModule as ex:
                if not s.fini or str(ex).startswith("SESSION COUPEE"):
                    if str(ex).startswith("SESSION COUPEE"):
                        raise
                    s.fini, s.raison = True, str(ex)
                self._noter("CHATEAU %d ARRETE : %s. Les autres camps continuent." % (s.grade, s.raison))
                attentes.append(0.1)
            if s.nb_attaques != avant:
                self.nb_attaques += s.nb_attaques - avant
                self._ordre[s.grade] = self.horloge()
        attentes.append(await self._passage_cantons())
        if all(s.fini for s in self.camps) and all(c.fini for c in self.cantons):
            self._terminer("plus aucun camp a faire")
        return max(0.1, min(attentes))

    async def _passage_cantons(self):
        """Une etape d'un canton, seulement si aucune attaque n'arrive bientot."""
        actifs = [c for c in self.cantons if not c.fini]
        if not actifs:
            return 30.0
        if self.attaque_bientot():
            return 1.0
        if self.partage.en_pause(self.NOM_MODULE):
            return 1.0
        attentes = []
        for c in sorted(actifs, key=lambda c: c.arrivee if c.arrivee is not None else float("inf")):
            a = await c.passage()
            attentes.append(0.1 if a is None else a)
            if self.attaque_bientot() or self.partage.urgence_prioritaire(self.NOM_MODULE):
                break
        return min(attentes)

    def _terminer(self, raison):
        self.fini = True
        arrets = ["%s %d (%s)" % (nom, x.grade, x.raison) for nom, l in (("chateau", self.camps), ("canton", self.cantons)) for x in l if x.raison]
        bilan = " ; ".join(self.texte_compte(q) for q in ("attaque", "defense") if self.cfg[q])
        self._noter("DAIMYO TERMINE : %s. %s. %s" % (raison, bilan, " ; ".join(arrets)))
        raise ArretModule("DAIMYO : %s%s : le module s'arrete (les autres modules continuent)." % (raison, " : " + " ; ".join(arrets) if arrets else ""))


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "daimyo"
LANCEUR_ETIQUETTE = "DAIMYO"
LANCEUR_CLE = ModuleDaimyo.NOM_MODULE
LANCEUR_PRIORITE = -5


def lanceur_config(args, lire=None, sortie=print):
    cfg = config_module(tours.lire_config())
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume_config(cfg):
        sortie("  - " + ligne)
    return cfg


def lanceur_ressources(cfg, sortie=print):
    paliers = charger_paliers()
    if not paliers:
        raise ArretModule("Module Daimyo : donnees du jeu illisibles (captures/items.json).")
    res = {"paliers": paliers, "effets": None, "tables": None, "types_effets": None}
    if cfg["attaque"]:
        res["effets"] = tours.charger_effets(sortie)
        res["types_effets"] = evenements.charger_types_effets()
        try:
            res["tables"] = auto.charger(tours.FICHIER_ITEMS)
        except (OSError, ValueError, KeyError, TypeError) as ex:
            sortie("ATTENTION : bonus des gemmes pas lus (%s) : attaques un peu moins remplies." % ex)
    return res


async def chateau_principal(jeu):
    """Chateau principal du vert : {"id","x","y",...} ; les soldats et les engins des cantons en viennent."""
    chateaux, _ = await defense.lire_compte(jeu)
    for c in chateaux or []:
        if c.get("kid") == KID and c.get("type") == 1:
            return c
    raise ArretModule("Module Daimyo : chateau principal du royaume vert introuvable (liste de tes chateaux illisible).")


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    sources = {}
    if cfg["attaque"]:
        sources = await tours.determiner_sources(jeu, cfg, sortie, lire, memoriser=False, page="Daimyo")
        sortie("")
        sortie("CHATEAU DE DEPART DES ATTAQUES : %s" % tours.lignes_sources(sources)[0])
        camps = {}
        for g, c in cfg["attaque"]["camps"].items():
            gardes = [p for p in c["commandants"] if p in cfg["commandants"]]       # (pas debloques : enleves par le lanceur)
            if gardes:
                camps[g] = dict(c, commandants=gardes)
                await tours.assurer_chevaux(jeu, camps[g], sortie, lire, args.simulation, sources)
            else:
                sortie("ATTENTION : chateau %d : aucun de ses commandants n'est debloque, il n'est pas attaque." % g)
        cfg = dict(cfg, attaque=dict(cfg["attaque"], camps=camps))
    chateau = await chateau_principal(jeu) if cfg["defense"] else None
    module = ModuleDaimyo(jeu, cfg, sources, ressources["effets"], tables=ressources["tables"], paliers=ressources["paliers"],
                          types_effets=ressources["types_effets"], chateau=chateau, sortie=sortie, lire=lire, simulation=args.simulation,
                          confirmer=False, partage=partage)
    partage.reservations[LANCEUR_CLE] = module.commandants_gardes
    await tours.preparer_ou_attendre(module)
    return module
