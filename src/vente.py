#!/usr/bin/env python3
"""
vente.py : ce que la vente automatique garde (24/12), pour l'equipement et les gemmes du module tours.

1. Les bonus a garder : dans une rarete a vendre, un objet qui a AU MOINS UN des bonus coches n'est jamais vendu (peu importe sa
   valeur et sa cible : joueurs ou jeu). Un bonus que ce fichier ne connait pas (nouveaute du jeu) garde l'objet aussi.
2. Le moment : quand l'inventaire est presque plein. Le jeu l'annonce tout seul (message esl), rien a lui demander.

Ou sont les bonus (Game.bundle.js et items.json ; verifie sur 459 objets et 333 gemmes, tous reconnus) :
  equipement      objet[5] = [[id, [valeur]], ...]              id = equipment_effects -> effects
  relique         objet[5] = [[id, puissance, [valeurs]], ...]  id = relicEffects -> effects
  gemme           items.json, gems, "effects" = "id&valeur,..." id = effects DIRECTEMENT (pas equipment_effects : autre numerotation)
  gemme relique   gemme[4] = [[id, puissance, [valeurs]], ...]  id = relicEffects -> effects
La gemme d'une relique est dans objet[12][3], pas dans objet[10] comme sur les autres objets.
"""
import json
import os
import re
import unicodedata

SEUIL_PLACES = 10               # % : en dessous de cette place libre, la vente commence

GROUPES = (("attaque", "Commandants : combat"), ("butin", "Commandants : butin et voyage"),
           ("defense", "Baillis : combat"), ("chateau", "Baillis : château"))
# (cle, groupe, nom affiche, types d'effet du jeu) ; les noms suivent les textes francais du jeu, en plus court
BONUS = (
    ("force_cour", "attaque", "Force dans la cour", (33,)),
    ("soutien_cour", "attaque", "Soutien dans la cour (Vierges à bouclier, Valkyries)", (51,)),
    ("place_cour", "attaque", "Plus de soldats dans la cour (assaut final)", (179, 180)),
    ("force_melee", "attaque", "Force de mêlée", (23,)),
    ("force_distance", "attaque", "Force à distance", (24,)),
    ("force_attaque", "attaque", "Force de combat en attaque", (36,)),
    ("force_avant", "attaque", "Force à l'avant", (53,)),
    ("force_flancs", "attaque", "Force sur les flancs", (54,)),
    ("soldats_avant", "attaque", "Plus de soldats à l'avant", (34,)),
    ("soldats_flancs", "attaque", "Plus de soldats sur les flancs", (28,)),
    ("vagues", "attaque", "Vagues en plus", (156,)),
    ("mur", "attaque", "Mur ennemi affaibli", (19,)),
    ("porte", "attaque", "Porte ennemie affaiblie", (20,)),
    ("douves", "attaque", "Douves ennemies affaiblies", (21,)),
    ("unites_elite", "attaque", "Force des gardes royaux et d'élite", ()),
    ("unites_horreurs", "attaque", "Force des horreurs", ()),
    ("unites_imperiaux", "attaque", "Force des impériaux", ()),
    ("unites_berserkers", "attaque", "Force des berserkers et lancières", ()),
    ("unites_reliques", "attaque", "Force des unités reliques", ()),
    ("unites_hydromel", "attaque", "Force des unités d'hydromel", ()),
    ("unites_boeuf", "attaque", "Force des unités de bœuf", ()),
    ("raid", "attaque", "Raid de Faille (réserve ennemie, murs)", (208, 209, 210, 211, 212)),
    ("incendie", "attaque", "Dégâts des incendies", (18,)),
    ("destruction", "attaque", "Destruction de bâtiments", (25,)),
    ("zombies", "attaque", "Moins d'infection zombie", (203, 204, 205, 206)),
    ("pillage", "butin", "Pillage", (16,)),
    ("capacite", "butin", "Capacité de pillage", (37, 114, 150)),
    ("oasis", "butin", "Commerce d'oasis (Désert de Jade)", (219, 220)),
    ("pieces", "butin", "Pièces pillées", (75,)),
    ("gloire", "butin", "Gloire en attaque", (13, 105)),
    ("honneur", "butin", "Honneur", (14,)),
    ("evenement", "butin", "Butin d'événement (tablettes, jetons, médailles…)", (130, 131, 132, 133, 134, 135, 139, 168)),
    ("vaillance", "butin", "Vaillance (Bérimond)", (76,)),
    ("trouvaille", "butin", "Meilleur équipement trouvé", (22,)),
    ("vitesse", "butin", "Vitesse de déplacement", (1, 15, 39, 40, 44, 149)),
    ("retour", "butin", "Vitesse du retour", (38, 45)),
    ("cout", "butin", "Coût de déplacement réduit", (26, 41, 42, 43)),
    ("furtif", "butin", "Armée détectée plus tard", (17,)),
    ("delai", "butin", "Délai d'attaque réduit après une victoire", (27,)),
    ("def_cour", "defense", "Force dans la cour en défense", (32,)),
    ("def_soutien", "defense", "Soutien dans la cour en défense", (47,)),
    ("def_place_cour", "defense", "Plus de soldats dans la cour en défense", (181, 182)),
    ("def_melee", "defense", "Force de mêlée en défense", (9,)),
    ("def_distance", "defense", "Force à distance en défense", (10,)),
    ("def_force", "defense", "Force de combat en défense", (11, 31)),
    ("def_avant", "defense", "Force à l'avant en défense", (49,)),
    ("def_flancs", "defense", "Force sur les flancs en défense", (50,)),
    ("def_soldats", "defense", "Plus de soldats sur le mur", (12, 46)),
    ("def_mur", "defense", "Protection du mur", (6,)),
    ("def_porte", "defense", "Protection de la porte", (7,)),
    ("def_douves", "defense", "Protection des douves", (8,)),
    ("def_incendie", "defense", "Moins de dégâts des incendies", (4,)),
    ("def_alerte", "defense", "Attaques vues plus tôt", (3,)),
    ("def_pillage", "defense", "Moins de ressources pillées", (2, 35, 221)),
    ("survivants", "defense", "Défenseurs survivants", (58,)),
    ("def_gloire", "defense", "Gloire en défense", (0,)),
    ("occupation", "defense", "Occupation plus courte (conquêtes)", (5,)),
    ("nourriture", "chateau", "Production de nourriture", (69, 80)),
    ("hydromel", "chateau", "Production de miel et d'hydromel", (160, 164, 165)),
    ("boeuf", "chateau", "Production de bœuf", (189, 190, 191)),
    ("ressources", "chateau", "Production de ressources", (146, 147)),
    ("stockage", "chateau", "Stockage (nourriture, miel, hydromel, bœuf)", (138, 166, 167, 192)),
    ("ordre", "chateau", "Ordre public", (123,)),
    ("recrutement", "chateau", "Vitesse de recrutement", (86,)),
    ("outils", "chateau", "Vitesse de production d'outils", (117,)),
    ("raffinerie", "chateau", "Production de la raffinerie (Désert de Jade)", (188,)),
    ("recherche", "chateau", "Vitesse des recherches", (107,)),
    ("construction", "chateau", "Vitesse de construction", (145,)),
    ("hopital", "chateau", "Capacité de l'hôpital", (119,)),
    ("marche", "chateau", "Transport du marché", (151,)),
    ("apparence", "chateau", "Apparences (décor, sans bonus)", (29, 30)),
)
CLES = tuple(b[0] for b in BONUS)
_PAR_TYPE = {t: b[0] for b in BONUS for t in b[3]}
TYPE_UNITES = 148               # attackBonusUnit : force d'une sorte de soldats, reconnue au nom de l'effet
_UNITES = (("kingsguard", "unites_elite"), ("rankreward", "unites_horreurs"), ("berimondattacker", "unites_imperiaux"),
           ("valkyrie", "unites_berserkers"), ("relicbarracks", "unites_reliques"), ("mead", "unites_hydromel"), ("beef", "unites_boeuf"))
# effets nuisibles (ex. offensiveMeleeMalusPVP, wallIncreasePVE = mur ennemi renforce) : pas des bonus. « infection...Malus » aide.
_NUISIBLE = re.compile(r"^(?!infection).*malus|(loot|occupationtime|wall|gate|moat|travelcost)increase|lootdecrease", re.I)
NUISIBLE = ""                   # cle d'un effet nuisible ; None = effet inconnu


def cle_effet(effet):
    """Effet de items.json -> cle de BONUS, NUISIBLE, ou None (inconnu)."""
    nom, t = str(effet.get("name") or ""), int(effet["effectTypeID"])
    if _NUISIBLE.search(nom):
        return NUISIBLE
    if t == TYPE_UNITES:
        return next((c for m, c in _UNITES if m in nom.lower()), None)
    return _PAR_TYPE.get(t)


def _ids(texte):
    """« 57&33,51&24 » -> [57, 51]"""
    return [int(x.split("&")[0]) for x in str(texte or "").split(",") if x.split("&")[0].strip().isdigit()]


def charger(fichier):
    """items.json -> {"equipement": {id: cle}, "relique": {id: cle}, "gemmes": {numero de gemme: [cles]}, "niveaux": {gemme: niveau},
    "possibles": {"normal" | "unique" | "relique" | "gemme_unique" | "gemme_relique": ensemble des cles qu'on peut y trouver}}
    ou None si le fichier est illisible : une rarete avec des bonus a garder n'est alors pas vendue."""
    try:
        with open(fichier, encoding="utf-8") as f:
            d = json.load(f)
        cle = {int(e["effectID"]): cle_effet(e) for e in d["effects"]}
        equipement = {int(e["equipmentEffectID"]): cle.get(int(e["effectID"])) for e in d["equipment_effects"]}
        relique = {int(e["id"]): cle.get(int(e["effectID"])) for e in d["relicEffects"]}
        gemmes = {int(g["gemID"]): [cle.get(i) for i in _ids(g.get("effects"))] for g in d["gems"]}
        niveaux = {int(g["gemID"]): int(g["gemLevelID"]) for g in d["gems"]}
        possibles = {"normal": {equipement[int(e["equipmentEffectID"])] for e in d["equipment_effects"] if e.get("dropRate")},
                     "unique": {equipement.get(i) for e in d["equipments"] for i in _ids(e.get("effects"))} | {"apparence"},
                     "gemme_unique": {c for g, l in gemmes.items() if niveaux[g] == 0 for c in l}, "relique": set(), "gemme_relique": set()}
        listes = {x["id"]: _ids(x["relicEffectIDs"]) for x in d["relicEffectLists"]}
        genre = {x["id"]: "gemme_relique" if x.get("isGem") == "1" else "relique" for x in d["relicTypes"]}
        for plan in d["relicBluePrints"]:
            ids = _ids(plan.get("baseRelicEffectIDs")) + [i for k, v in plan.items() if k.endswith("RelicEffectListID") for i in listes.get(v, [])]
            possibles[genre[plan["relicTypeID"]]] |= {relique.get(i) for i in ids}
        return {"equipement": equipement, "relique": relique, "gemmes": gemmes, "niveaux": niveaux,
                "possibles": {k: {c for c in v if c} for k, v in possibles.items()}}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


_page = {}                      # tables deja lues pour l'interface : {fichier: (date, tables)}


def pour_la_page(fichier):
    """Cases de la fenetre des bonus : {"groupes", "bonus": [[cle, groupe, nom], ...], "equipement": {rarete: [cles]}, "gemmes": {...}}.
    Seulement les bonus qui existent dans cette rarete (tous si items.json est illisible)."""
    try:
        date = os.path.getmtime(fichier)
    except OSError:
        date = None
    if _page.get(fichier, (None, None))[0] != date or fichier not in _page:
        _page[fichier] = (date, charger(fichier))
    tables = _page[fichier][1]

    def cles(genre):
        return [c for c in CLES if tables is None or c in tables["possibles"][genre]]
    normal = cles("normal")
    return {"seuil": SEUIL_PLACES, "groupes": [list(g) for g in GROUPES], "bonus": [list(b[:3]) for b in BONUS],
            "equipement": dict({r: normal for r in ("legendaire", "epique", "rare", "commun")}, relique=cles("relique"), unique=cles("unique")),
            "gemmes": {"relique": cles("gemme_relique"), "unique": cles("gemme_unique")}}


def garder_valide(v, raretes):
    """Reglage {rarete: [bonus a garder]} (None = jamais regle)."""
    return v is None or (isinstance(v, dict) and all(r in raretes and isinstance(l, list) and len(set(map(str, l))) == len(l)
                                                     and all(c in CLES for c in l) for r, l in v.items()))


def dire_garder(rarete, coches):
    """Pour la console (sans accents) : « relique (sauf : force dans la cour, pillage) »."""
    noms = [b[2].split(" (")[0].lower().replace("œ", "oe") for b in BONUS if b[0] in (coches or ())]
    return rarete + (" (sauf : %s)" % unicodedata.normalize("NFD", ", ".join(noms)).encode("ascii", "ignore").decode() if noms else "")


# ============================================================================== garder ou vendre
def gemme_posee(e):
    """Objet de l'inventaire avec une gemme : objet[10], ou objet[12][3] pour une gemme relique."""
    return (len(e) > 10 and isinstance(e[10], int) and e[10] != -1) or (len(e) > 12 and isinstance(e[12], list) and len(e[12]) > 3 and bool(e[12][3]))


def _a_garder(bonus, garder):
    """bonus = cles lues sur l'objet (None = inconnu) ; garder = bonus coches."""
    return any(b is None or b in garder for b in bonus)


def garder_objet(e, rarete, garder, tables):
    """Vrai si cet objet (rarete a vendre) a un des bonus coches pour sa rarete, ou un bonus qu'on ne sait pas lire."""
    coches = (garder or {}).get(rarete)
    if not coches:
        return False
    if tables is None or len(e) < 6 or not isinstance(e[5], list):
        return True
    table = tables["relique" if rarete == "relique" else "equipement"]
    bonus = [table.get(b[0]) if isinstance(b, list) and b else None for b in e[5]]
    return _a_garder(bonus or ["apparence"], coches)


def garder_gemme(numero, sorte, garder, tables, bonus=None):
    """Pareil pour une gemme : sorte "unique" (numero de items.json) ou "relique" (bonus = sa liste) ; les normales n'ont pas de choix."""
    coches = (garder or {}).get(sorte)
    if not coches:
        return False
    if tables is None:
        return True
    if sorte == "relique":
        lus = [tables["relique"].get(b[0]) if isinstance(b, list) and b else None for b in bonus] if isinstance(bonus, list) else [None]
    else:
        lus = tables["gemmes"].get(numero, [None])
    return _a_garder(lus, coches)


# ============================================================================== place libre
def lire_places(d):
    """Message esl (seul, ou dans la reponse d'une vente) -> {"equipement": (libres, total), "gemmes": (libres, total)} ou None."""
    if not isinstance(d, dict) or not all(type(d.get(k)) is int for k in ("E", "G", "TE", "TG")):
        return None
    return {"equipement": (d["E"], d["TE"]), "gemmes": (d["G"], d["TG"])}


def presque_plein(place):
    """(libres, total) -> vrai s'il reste moins de SEUIL_PLACES % de place."""
    return place[0] * 100 < place[1] * SEUIL_PLACES
