#!/usr/bin/env python3
"""
recrutement.py : module RECRUTEMENT - remplit les files de la caserne (soldats) et des ateliers de siege et de defense (engins).

Regles (demande du 13/11) :
  - dans le chateau principal de chaque royaume choisi, le bot remplit tous les emplacements libres de la caserne avec les
    types de soldats choisis (a tour de role) et ceux de l'atelier de siege avec les engins choisis ;
  - le NIVEAU n'est pas demande : le bot prend le plus haut niveau debloque dans ce chateau (liste gpc du jeu ; sinon il essaie
    du plus haut au plus bas) ; un niveau maximum peut etre fixe par type (ex. rester au niveau 10) ;
  - les types sont choisis ROYAUME PAR ROYAUME (ex. seulement des melees aux pics de feu) ; si un type choisi n'est pas
    debloque dans le chateau d'un royaume, c'est une erreur de reglage : RIEN n'est recrute dans ce royaume (message clair) ;
  - la quantite n'est pas demandee : c'est toujours le maximum d'un emplacement, calcule comme le jeu (23/12) :
      caserne : stackSize du batiment + objets du chantier poses dans le chateau (stackSize) + abonnement (effet 189) ;
      atelier : 80, nombre fixe du jeu (UnitProductionConst.TOOLS_LIMIT) ;
  - 23/12 : RIEN n'est lance sans avoir verifie avant (emplacement libre, niveau debloque, batiment, stock pour un emplacement
    COMPLET) : aucune demande refusee par le jeu. Un engin sans assez de composants attend, les autres engins choisis continuent
    a tour de role ; un seul engin choisi : le bot attend le stock ;
  - 30/12 : le type qui attend depuis le plus longtemps passe le premier, et cet ordre est garde apres un arret (ordre.py) ;
  - les composants sont communs a tout le compte : un emplacement par chateau, dans l'ordre vert, glacier, sables, feu (puis les
    avant-postes), et on recommence au vert tant qu'il y a du stock et de la place ;
  - 31/12 : l'atelier de defense et les engins en bois et en pierre. Le jeu n'a qu'UNE file d'engins par chateau, commune aux deux ateliers
    (UnitProductionConst.TOOLS_LIST, LID 1 dans les deux cas) : les engins choisis des deux ateliers y passent a tour de role. Bois et
    pierre : ceux du chateau (grc), verifies pour 80 engins comme les composants ; reduction de cout propre a chaque atelier .
    Un engin impossible dans un chateau (pas d'atelier, niveau trop bas, pas debloque) est laisse de cote ; soldats et autres engins continuent ;
  - 30/12 : a chaque passage il soigne aussi les blesses (voir "Hopital" plus bas) ;
  - une fois la caserne remplie, il demande toujours l'aide de l'alliance (pas pour l'atelier : l'aide n'existe que pour les
    soldats).
Messages du jeu (capture du 13/11) :
  jca {"CID","KID"} -> jaa : contient spl0 (caserne) et spl1 (atelier de siege) du chateau selectionne
  spl : {"PS": production en cours ({} = rien), "QS": [emplacements ; "P" present = occupe], "LID": 0 caserne / 1 atelier}
  bup {"LID","WID","AMT","PO":-1,"PWR":0,"SK":73,"SID": royaume,"AID": chateau} -> {"spl": ..., "grc": ..., "gcu": ...}
  ahr {"ID": LID, "T": 6} : demande d'aide a l'alliance pour le recrutement du chateau selectionne
  sce -> [["CO8", 3319], ["CO3", 6155]] : stock de composants (pousse apres chaque fabrication) ; stock complet dans gbd, a la
         connexion (outils/test_envoi.py, Jeu.monnaie)
  jaa -> gca.CI [{"OID": batiment, "CIL": [{"CID": objet du chantier, "RS": secondes restantes (objets temporaires)}]}]
  cout d'un engin (ToolUnitVO.getCost) : pour chaque composant, arrondi(cout de base x (1 - reduction)) ; reduction = somme des
         offensiveToolsCostsReduction des objets du chantier poses dans CE chateau. Verifie sur une capture : 80 engins, 80 composants
  gpc -> {"A": [{"AID", "KID", "U": {"U": [unites debloquees], "L": [verrouillees]}}]}
Hopital (30/12, option "hopital", capture du 30/12) : dans tous les chateaux principaux et avant-postes qui ont un hopital, meme ceux
  ou rien n'est recrute, toutes les places libres sont remplies avec la PREMIERE unite de la liste du jeu (sortOrder decroissant), la
  quantite maximale a chaque fois, puis l'aide de l'alliance est demandee UNE fois pour le chateau (31/12).
  jaa -> gui.HI [[wodID, blesses]] (0 possible) et spl2.PIDL [[wodID ou -1 libre / -2 verrouillee, quantite, secondes restantes, vitesse,
         aide recue, numero du soin, ...]]
  hru {"U": wodID, "A": quantite} -> {"gui", "spl": {"LID": 2, "PIDL"}, "gcu"} (chateau OUVERT : le message ne dit pas lequel)
  ahr {"ID": numero du soin, "T": 2} -> ahh {"OP": {"RID": numero du soin}, "P": aides recues} (pas de reponse ahr si accepte)
         a la 5e aide, TOUTES les places du chateau gagnent 20 % (capture), pas seulement celle demandee ; une seule demande ouverte par
         chateau : code 273 (NO_MULTIPLE_ALLIANCEHELP) = il y en a deja une, ce n'est pas une panne
  hdu {"UT": [{"U", "A"}]} -> {"gui"} : supprime des blesses (bouton du jeu ; lu dans son code, pas encore vu en vrai)
  rei {} -> {"BR": [recherches faites]} ; quantite par place = 5 + recherches (effet 106) + abonnement (effet 106)
  Une unite se soigne en pieces (healingCostC1) ou en rubis (healingCostC2) : JAMAIS en rubis. Option "supprimer_rubis" : ces blesses
  sont supprimes pour faire de la place (definitif ; decochee par defaut).
Fete (09/12, option "fete") : la fete accelere le recrutement de TOUT le compte (une seule fete en cours, que l'on prolonge :
  les achats s'empilent, le bot en garde jusqu'a 30 jours d'avance, puis n'achete plus
  rien jusqu'a moins de 3 jours (24/12) ; le jeu peut limiter le temps cumule et refuser l'achat) ;
  le chateau choisi ne sert qu'a payer la nourriture. Code du jeu (Game.bundle.js) :
  boi {} -> {..., "bfs": {"T": type de fete, "RT": secondes restantes}} (pas de "bfs" : pas de fete en cours)
  bfs {"T": type, "CID": chateau qui paie, "KID": son royaume, "PO": -1, "PWR": 0} -> {"T", "RT"} (prolonge la fete en cours)
  types : items.json "feasts" (ex. 8 = +800 %, 6 h, 150 000 nourriture, niveau 70 et plus)
  dcl {"CD": 1} -> par chateau : "F" nourriture en stock, "gpa" : DF production x10, DFC consommation des troupes x10, FCR %
         de cette consommation (reductions) -> production nette par heure = DF/10 - DFC/10 x FCR/100 (chiffre rouge du jeu
         quand il est negatif). Le bot n'achete que si la production nette du chateau qui paie est POSITIVE (sinon penurie) et
         s'il a la nourriture ; seulement dans les royaumes du module Tours.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import materiaux   # noqa: E402
import tours   # noqa: E402
from ordre import Ordre  # noqa: E402
from tours import ArretModule, AVANT_POSTES, ROYAUMES, avant_postes, duree, noter_chateaux  # noqa: E402

T = tours.T
RUBRIQUE = "recrutement"
CASERNE, ATELIER = 0, 1                    # numeros des files (LID) ; ATELIER : celle des engins, commune aux deux ateliers
DEFENSE = "defense"                        # 31/12 : le batiment « atelier de defense » (pas une file a lui)
NOMS_LIEUX = {CASERNE: "caserne", ATELIER: "ateliers"}
NOMS_BATIMENTS = {CASERNE: "caserne", ATELIER: "atelier de siege", DEFENSE: "atelier de defense"}
BATIMENT_ITEMS = {CASERNE: "Barracks", ATELIER: "Workshop", DEFENSE: "Dworkshop"}
CLES = {CASERNE: "soldats", ATELIER: "engins"}
PLACES_ATELIER = 80                        # engins par emplacement (UnitProductionConst.TOOLS_LIMIT du jeu)
EFFET_PLACES = 127                         # type d'effet "soldats en plus par emplacement" (abonnement)
CHATEAU = ("W", "S")                       # payes par le chateau (grc) ; le reste est commun au compte
ORDRE_ENGINS = (0, 2, 1, 3)                # 23/12 : partage des composants : vert, glacier, sables, feu, puis les avant-postes
PAS_FONCTIONNEL = (0, 1, 2, 5, 6)          # etats d'un batiment en construction ou en demolition (IsoBuildingStateEnum)
BONUS_AIDE = 1.2                           # l'aide de l'alliance ajoute 20 % aux soldats d'un emplacement
CODE_SANS_BATIMENT = 87                    # "Le batiment requis pour ceci n'existe pas" (13/11) : vaut pour CE niveau
CODE_COMPOSANTS = 327                      # NOT_ENOUGH_SPECIAL_CURRENCY
CODES = {CODE_SANS_BATIMENT: "batiment ou niveau requis absent", 88: "trop d'unites pour un emplacement",
         CODE_COMPOSANTS: "pas assez de composants"}
NOMS_MONNAIES = {**{cle: nom for _, cle, nom in materiaux.MATERIAUX.values()}, "C1": "pieces", "C2": "rubis", "W": "bois", "S": "pierre",
                 "?": "cout inconnu"}
FETE_DEFAUT = 8                            # 09/12 : fete achetee par defaut (+800 %, 6 h, 150 000 nourriture, niveau 70 et plus)
FETE_PLEINE = 30 * 86400                   # 24/12 : reserve de fete ; une fois atteinte, plus aucun achat...
FETE_BASSE = 3 * 86400                     # ... jusqu'a ce qu'il reste moins de 3 jours : la reserve est alors refaite
FETE_ATTENTE = 900                         # pas achetee (nourriture, production negative) : nouvel essai 15 min apres
FETE_REFUS = 3600                          # achat refuse par le jeu (limite de temps cumule atteinte ?) : nouvel essai 1 h apres
MEMOIRE_NIVEAU = 7 * 86400                 # un niveau appris est reessaye plus haut au bout de 7 jours
FICHIER_MEMOIRE = os.path.join(tours.DOSSIER_CAPTURES, "recrutement.json")
PAUSE = 3600                    # verification de chaque chateau au lancement puis toutes les heures (19/11 : toutes les 5 min,
                                # c'etait inutile, aucune place ne se libere en 5 min)
PAUSE_REFUS = 3600              # refus du jeu malgre les verifications : file laissee de cote 1 h
VEILLE = 60                     # un engin attend des composants : stock regarde toutes les minutes (rien n'est demande au jeu)
PASSE_MAX = 300                 # passage interrompu (attaque urgente) : au-dela de 5 min, les chateaux sont relus
HOPITAL = 2                        # 30/12 : numero de la liste de soins (spl LID 2)
NOMS_HOPITAL = "Hospital"          # batiment dans items.json
EFFET_SOINS = 106                  # type d'effet "blesses en plus par place" (recherches et abonnement)
SOINS_BASE = 5                     # blesses par place sans bonus (BASIC_HEALINGLIMIT du jeu)
PLACE_LIBRE = -1                   # premier nombre d'une place de soin libre (-2 : verrouillee)
TYPE_AIDE_SOINS = 2                # ahr T=2 : aide pour les soins d'un chateau (une seule demande ouverte par chateau)
AIDE_DEJA_OUVERTE = 273
PAUSE_HOPITAL = 600                # chateau ouvert seulement pour son hopital : pas plus souvent que toutes les 10 min
RELIRE_RECHERCHES = 86400          # recherches relues une fois par jour
TYPE_AIDE = 6                   # ahr T=6 : aide au recrutement
# noms affiches (interface, journal) ; un type absent garde son nom du jeu
NOMS = {"MeadRanger": "Valkyrie pisteuse", "MeadShieldMaiden": "Vierge au bouclier", "MeadBow": "Valkyrie franc-tireuse",
        "MeadMace": "Protecteur du nord", "RelicShortBow": "Guerrier a arc court relique", "RelicAxe": "Guerrier a hache relique",
        "SceatFameShield": "Tour de gloire", "SceatAttWallMelee": "Canon lance-grappin", "SceatAttMoatAttRange": "Hwacha",
        "SceatAttWallAttRange": "Mortier de siege", "SceatSuppAttWaves": "Chariot de guerre",
        "SceatSuppAttPowerYard": "Lance-flammes d'assaut", "SceatAttGateDefRange": "Belier fortifie", "SceatSuppKillMeleeDef": "Bombe a fragmentation",
        "SceatSuppKillRangedDef": "Ribaudequin", "SceatSuppAttAttackPower": "Canon a main",
        "Ram": "Belier", "Ladder": "Echelle de siege", "Shields": "Mantelet", "Bundles": "Fagot de bois",
        "SceatDefGateRange": "Bombe foudroyante", "SceatDefWallMoat": "Trebuchet", "SceatDefWallRange": "Canon de campagne",
        "SceatDefMeleeMoat": "Mine marine", "SceatDefWallMelee": "Planche a pointes", "SceatSuppDefKillAttackers": "Piege de lances",
        "SceatSuppDefDefensePowerYard": "Piege de feu", "SceatSuppDefWallAmount": "Palissade en bois",
        "SceatSuppDefKillMeleeAttackers": "Chaudron mobile", "SceatSuppDefKillRangedAttackers": "Fleches explosives",
        "Oilsmelter": "Rochers", "Gatehardening": "Porte du chateau renforcee", "Brazier": "Fleches enflammees", "Stakes": "Pieux affutes",
        "Dollmelee": "Soldats de melee factices", "Dollrange": "Soldats a distance factices"}


def nom_type(t):
    return NOMS.get(t, t)


def nom_monde(kid):
    return ROYAUMES.get(kid, "royaume %s" % kid)


def cle_ap(n):
    return "ap%d" % n


def nom_lieu(cle, c=None):
    """Royaume (0..3) ou avant-poste ("ap1".."ap3") -> nom pour le journal."""
    if isinstance(cle, str) and cle.startswith("ap"):
        return "avant-poste %s%s" % (cle[2:], " (%d,%d)" % (c["x"], c["y"]) if c else "")
    return nom_monde(cle)


def cles_config(cfg):
    return list(cfg.get("royaumes") or []) + [cle_ap(n) for n in cfg.get("avant_postes") or []]


def charger_catalogue(fichier=None):
    """items.json -> {lieu: {type: [(niveau, wodID), ...] du plus haut au plus bas niveau}}."""
    with open(fichier or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        unites = json.load(f)["units"]
    cat = {CASERNE: {}, ATELIER: {}}
    for u in unites:
        try:
            wid = int(u["wodID"])
        except (KeyError, TypeError, ValueError):
            continue
        if not u.get("type"):
            continue
        if u.get("name") == BATIMENT_ITEMS[CASERNE] and u.get("role") in ("melee", "ranged"):
            lieu = CASERNE
        elif u.get("name") in (BATIMENT_ITEMS[ATELIER], BATIMENT_ITEMS[DEFENSE]):
            lieu = ATELIER
        else:
            continue
        try:
            niveau = int(u.get("level") or 0)
        except (TypeError, ValueError):
            niveau = 0
        cat[lieu].setdefault(u["type"], []).append((niveau, wid))
    for lieu in cat:
        for t in cat[lieu]:
            cat[lieu][t].sort(reverse=True)
    return cat


def charger_regles(fichier=None):
    """23/12 : items.json -> de quoi tout verifier avant de lancer : "couts" {wodID: {monnaie: quantite}}, "piles" {caserne: soldats
    par emplacement}, "objets" {objet du chantier: (places en plus, % de reduction sur les engins d'attaque, de defense)}, "abonnement"
    {type: places}, "defense" {wodID des engins de l'atelier de defense}."""
    with open(fichier or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        d = json.load(f)

    def entier(v):
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0
    cles = {str(c.get("Name")).lower(): c["JSONKey"] for c in d.get("currencies") or [] if c.get("JSONKey")}
    cles.update({"c1": "C1", "c2": "C2", "wood": "W", "stone": "S"})
    couts = {}
    for u in d["units"]:
        if u.get("name") in BATIMENT_ITEMS.values() and entier(u.get("wodID")):
            # monnaie inconnue : gardee sous son nom, son stock n'est jamais connu -> jamais lance
            couts[int(u["wodID"])] = {cles.get(k[4:].lower(), k): entier(v) for k, v in u.items()
                                      if k.startswith("cost") and entier(v) > 0}
    piles = {int(b["wodID"]): entier(b["stackSize"]) for b in d["buildings"]
             if b.get("name") == BATIMENT_ITEMS[CASERNE] and entier(b.get("stackSize"))}
    objets = {}
    for o in d.get("constructionItems") or []:
        bonus = entier(o.get("stackSize")), entier(o.get("offensiveToolsCostsReduction")), entier(o.get("defensiveToolsCostsReduction"))
        if any(bonus):
            objets[entier(o.get("constructionItemID"))] = bonus
    effets = {str(e.get("effectID")) for e in d.get("effects") or [] if entier(e.get("effectTypeID")) == EFFET_PLACES}
    abonnement = {}
    for b in d.get("subscriptionsBuffs") or []:
        for e in str(b.get("effects") or "").split(","):
            num, _, val = e.partition("&")
            if num.strip() in effets and not b.get("requiredSubscribers"):
                typ = entier(b.get("subscriptionTypeID"))
                abonnement[typ] = abonnement.get(typ, 0) + entier(val)
    return {"couts": couts, "piles": piles, "objets": objets, "abonnement": abonnement,
            "defense": {int(u["wodID"]) for u in d["units"] if u.get("name") == BATIMENT_ITEMS[DEFENSE] and entier(u.get("wodID"))}}


def charger_soins(fichier=None):
    """30/12 : items.json -> {"unites": {wodID: (rang dans la liste du jeu, pieces, rubis, type)}, "batiments": {wodID d'un hopital},
    "recherches": {recherche: blesses en plus par place}, "abonnement": {type: blesses en plus par place}}."""
    with open(fichier or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        d = json.load(f)

    def nombre(v):
        try:
            return float(v or 0)
        except (TypeError, ValueError):
            return 0.0
    effets = {str(e.get("effectID")) for e in d.get("effects") or [] if nombre(e.get("effectTypeID")) == EFFET_SOINS}

    def plus(texte):
        return sum(int(nombre(v)) for n, _, v in (e.partition("&") for e in str(texte or "").split(",")) if n.strip() in effets)
    unites = {int(nombre(u.get("wodID"))): (nombre(u.get("sortOrder")), int(nombre(u.get("healingCostC1"))), int(nombre(u.get("healingCostC2"))),
                                            str(u.get("type") or "unite %s" % u.get("wodID")))
              for u in d["units"] if nombre(u.get("healingCostC1")) > 0 or nombre(u.get("healingCostC2")) > 0}
    abonnement = {}
    for b in d.get("subscriptionsBuffs") or []:
        if not b.get("requiredSubscribers") and plus(b.get("effects")):
            typ = int(nombre(b.get("subscriptionTypeID")))
            abonnement[typ] = abonnement.get(typ, 0) + plus(b.get("effects"))
    return {"unites": unites, "abonnement": abonnement,
            "batiments": {int(nombre(b.get("wodID"))) for b in d["buildings"] if b.get("name") == NOMS_HOPITAL},
            "recherches": {int(nombre(r.get("researchID"))): plus(r.get("effects")) for r in d.get("researches") or [] if plus(r.get("effects"))}}


def lire_blesses(gui):
    """Bloc gui -> [[wodID, blesses]] (sans les zeros), dans l'ordre du message ; None = pas donne."""
    if not isinstance(gui, dict) or not isinstance(gui.get("HI"), list):
        return None
    return [[e[0], e[1]] for e in gui["HI"] if isinstance(e, list) and len(e) >= 2 and isinstance(e[0], int) and isinstance(e[1], int) and e[1] > 0]


def lire_soins(spl):
    """Bloc spl de l'hopital -> [[wodID ou -1 / -2, quantite, ..., numero du soin (rang 5), ...]] ; None = pas d'hopital."""
    p = spl.get("PIDL") if isinstance(spl, dict) else None
    p = [e for e in p if isinstance(e, list) and len(e) > 5 and isinstance(e[0], int)] if isinstance(p, list) else []
    return p or None


def hopital_cfg(cfg):
    """-> (soigner, supprimer les blesses a rubis). Pas regle : soigner, sans rien supprimer."""
    h = cfg.get("hopital") if isinstance(cfg.get("hopital"), dict) else {}
    actif = h.get("actif") is not False
    return actif, actif and h.get("supprimer_rubis") is True


def bonus_objets(chateau, objets):
    """Reponse jaa -> (soldats en plus par emplacement, % de reduction sur les engins d'attaque, de defense) des objets du chantier poses."""
    places = reduction = defense = 0
    for b in (chateau.get("gca") or {}).get("CI") or []:
        for o in (b.get("CIL") if isinstance(b, dict) else None) or []:
            if isinstance(o, dict) and (not isinstance(o.get("RS"), (int, float)) or o["RS"] > PASSE_MAX):   # pas sur le point d'expirer
                p, r, d = objets.get(o.get("CID"), (0, 0, 0))
                places, reduction, defense = places + p, reduction + r, defense + d
    return places, reduction, defense


def prix_engin(base, reduction):
    """Cout d'UN engin comme le jeu l'arrondit (Math.round) ; les rubis ne sont jamais reduits."""
    r = min(100, max(0, reduction))
    return {k: q if k == "C2" else (2 * q * (100 - r) + 100) // 200 for k, q in base.items()}


def charger_batiments(fichier=None):
    """items.json -> ({wodID du batiment: (lieu, niveau)}, {wodID de l'unite: niveau de batiment demande})."""
    with open(fichier or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        d = json.load(f)
    lieux = {v: k for k, v in BATIMENT_ITEMS.items()}
    bat, requis = {}, {}
    for b in d["buildings"]:
        try:
            if b.get("name") in lieux:
                bat[int(b["wodID"])] = (lieux[b["name"]], int(b.get("level") or 0))
        except (KeyError, TypeError, ValueError):
            continue
    for u in d["units"]:
        try:
            if u.get("name") in lieux and u.get("buildingLevel"):
                requis[int(u["wodID"])] = int(u["buildingLevel"])
        except (KeyError, TypeError, ValueError):
            continue
    return bat, requis


def charger_fetes(fichier=None):
    """09/12 : fetes du jeu (items.json "feasts") -> {type: {"bonus", "duree", "nourriture" (None = rubis), "min", "max"}}."""
    with open(fichier or os.path.join(tours.DOSSIER_CAPTURES, "items.json"), encoding="utf-8") as f:
        d = json.load(f)
    res = {}
    for e in d.get("feasts") or []:
        try:
            res[int(e["feastID"])] = {"bonus": int(e["productionBoost"]), "duree": int(e["duration"]),
                                      "nourriture": int(e["costFood"]) if e.get("costFood") else None,
                                      "min": int(e.get("minLevel") or 0), "max": int(e.get("maxLevel") or 0)}
        except (KeyError, TypeError, ValueError):
            continue
    return res


def fmt_n(v):
    """12345.6 -> '12 345'."""
    return format(int(round(v)), ",").replace(",", " ")


def texte_fete(f):
    return "+%d %% recrutement, %s, %s" % (f["bonus"], duree(f["duree"]), "%s nourriture" % fmt_n(f["nourriture"])
                                            if f.get("nourriture") else "rubis")


def fete_cfg(cfg):
    """Reglage de la fete s'il est coche, sinon None."""
    f = cfg.get("fete")
    return f if isinstance(f, dict) and f.get("actif") is True else None


def fete_valide(f):
    if f is None:
        return True
    if not isinstance(f, dict) or not isinstance(f.get("actif", False), bool):
        return False
    t = f.get("type", FETE_DEFAUT)
    return isinstance(t, int) and not isinstance(t, bool) and t >= 0


def texte_reste(s):
    """Temps restant de la fete (les fetes s'empilent : peut faire des mois)."""
    s = int(max(0, s))
    return "%d j %02d h" % (s // 86400, s % 86400 // 3600) if s >= 86400 else duree(s)


def lire_fete(payload):
    """Reponse boi ou bfs -> (type, secondes restantes), (None, 0) si pas de fete ; None si illisible."""
    d = T.json_ou_none(payload)
    if not isinstance(d, dict):
        return None
    b = d.get("bfs") if "bfs" in d else d if "RT" in d else None
    if not isinstance(b, dict):
        return (None, 0)
    rt, t = b.get("RT"), b.get("T")
    if not isinstance(rt, (int, float)) or isinstance(rt, bool):
        return (None, 0)
    return (t if isinstance(t, int) and not isinstance(t, bool) else None, max(0, rt))


def nourriture_chateaux(payload):
    """Reponse dcl -> {chateau: {"stock", "net"}} ; net = production nette par heure (None si le jeu ne la donne pas)."""
    d = T.json_ou_none(payload)
    out = {}
    for k in (d or {}).get("C") or [] if isinstance(d, dict) else []:
        for a in (k.get("AI") or []) if isinstance(k, dict) else []:
            if not isinstance(a, dict) or not isinstance(a.get("AID"), int):
                continue
            g = a.get("gpa") if isinstance(a.get("gpa"), dict) else {}
            df, dfc, fcr = g.get("DF"), g.get("DFC"), g.get("FCR", 100)
            nombre = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)      # noqa: E731
            net = df / 10 - dfc / 10 * (fcr if nombre(fcr) else 100) / 100 if nombre(df) and nombre(dfc) else None
            out[a["AID"]] = {"stock": int(a.get("F") or 0), "net": net}
    return out


def royaumes_tours(chemin=None):
    """Royaumes choisis dans le module tours (la fete n'est payee que par leurs chateaux)."""
    tout = tours.lire_config(chemin)
    r = (tout.get("tours") or {}).get("royaumes") if isinstance(tout, dict) and isinstance(tout.get("tours"), dict) else None
    return [k for k in r if k in ROYAUMES] if isinstance(r, list) else []


def lire_memoire(fichier):
    try:
        with open(fichier, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def cle_ordre(cid, lieu):
    return "%s:%d" % (cid, lieu)


def reglage(cfg, kid):
    r = (cfg.get("reglages") or {}).get(str(kid))
    return r if isinstance(r, dict) else {}


def _liste_valide(v):
    if not isinstance(v, list):
        return False
    for e in v:
        if not isinstance(e, dict) or not isinstance(e.get("type"), str) or not e["type"]:
            return False
        n = e.get("niveau_max")
        if n is not None and (not isinstance(n, int) or isinstance(n, bool) or n < 0):
            return False
    return True


def sans_recrutement(cfg):
    """31/12 : aucun chateau coche, mais l'hopital (ou la fete) est regle : le module tourne quand meme, sans rien recruter."""
    h = cfg.get("hopital")
    return not cles_config(cfg) and (isinstance(h, dict) and h.get("actif") is True or fete_cfg(cfg) is not None)


def config_valide(cfg):
    try:
        roy, ap = cfg.get("royaumes", []), cfg.get("avant_postes", [])
        if not (isinstance(roy, list) and all(k in ROYAUMES for k in roy) and isinstance(ap, list)
                and all(n in AVANT_POSTES for n in ap) and (roy or ap or sans_recrutement(cfg))):
            return False
        for k in cles_config(cfg):
            r = reglage(cfg, k)
            if not (_liste_valide(r.get("soldats", [])) and _liste_valide(r.get("engins", []))):
                return False
            if not (r.get("soldats") or r.get("engins")):
                return False
        h = cfg.get("hopital")
        if h is not None and not (isinstance(h, dict) and all(isinstance(h.get(k, False), bool) for k in ("actif", "supprimer_rubis"))):
            return False
        return fete_valide(cfg.get("fete"))
    except AttributeError:
        return False


def _texte_liste(liste):
    return ", ".join(nom_type(e["type"]) + (" (niveau %d au plus)" % e["niveau_max"] if e.get("niveau_max") is not None else "")
                     for e in liste)


def resume_config(cfg):
    lignes = []
    for k in cles_config(cfg):
        r = reglage(cfg, k)
        morceaux = []
        if r.get("soldats"):
            morceaux.append("caserne : " + _texte_liste(r["soldats"]))
        if r.get("engins"):
            morceaux.append("ateliers : " + _texte_liste(r["engins"]))
        lignes.append("%s - %s" % (nom_monde(k) + " (chateau principal)" if isinstance(k, int) else nom_lieu(k), " ; ".join(morceaux)))
    lignes.append("plus haut niveau debloque, emplacements remplis au maximum, aide de l'alliance demandee a chaque fois" if lignes
                  else "aucun recrutement (aucun chateau coche)")
    f = fete_cfg(cfg)
    lignes.append(("fete : type %d achetee jusqu'a 30 jours d'avance, puis plus rien jusqu'a moins de 3 jours, payee par le chateau d'un royaume du module "
                   "Tours dont la production de nourriture est positive et qui a la nourriture (sinon pas d'achat)" % f.get("type", FETE_DEFAUT))
                  if f else "fete : pas achetee par le bot")
    soigner, supprimer = hopital_cfg(cfg)
    lignes.append("hopital : " + ("blesses soignes dans tous tes chateaux et avant-postes qui en ont un (en pieces, jamais en rubis), aide de "
                                  "l'alliance demandee ; ceux a rubis sont %s" % ("SUPPRIMES" if supprimer else "laisses") if soigner else "pas touche"))
    return lignes


def lire_file(spl):
    """Bloc spl -> (emplacements libres, occupes, quelque chose sans aide demandee). Rien en cours = 1 place de plus.
    23/12 : un emplacement vide avec SI.RUT = 0 est verrouille (location finie) : pas compte comme libre."""
    if not isinstance(spl, dict) or not isinstance(spl.get("QS"), list):
        return None
    qs = [s for s in spl["QS"] if isinstance(s, dict)]
    occupes = [s["P"] for s in qs if isinstance(s.get("P"), dict) and s["P"]]
    en_cours = spl.get("PS") if isinstance(spl.get("PS"), dict) and spl.get("PS") else None
    verrouilles = sum(1 for s in qs if not s.get("P") and isinstance(s.get("SI"), dict) and s["SI"].get("RUT") == 0)
    libres = len(qs) - len(occupes) - verrouilles + (0 if en_cours else 1)
    sans_aide = any(not p.get("RAH") for p in occupes + ([en_cours] if en_cours else []))
    return libres, len(occupes) + (1 if en_cours else 0), sans_aide


def lire_contenu(spl):
    """Bloc spl -> [(wodID, quantite lancee)] de ce qui est deja dans la file (en cours + en attente). L'aide de l'alliance (RAH)
    ajoute 20 % apres coup (190 -> 228, 80 -> 96 ; captures du 13/11) : on retrouve la quantite lancee en divisant par 1,2."""
    if not isinstance(spl, dict):
        return []
    res = []
    for e in [spl.get("PS")] + [s.get("P") for s in spl.get("QS") or [] if isinstance(s, dict)]:
        if isinstance(e, dict) and isinstance(e.get("WID"), int) and isinstance(e.get("TUA"), int):
            res.append((e["WID"], int(round(e["TUA"] / BONUS_AIDE)) if e.get("RAH") else e["TUA"]))
    return res


class ModuleRecrutement:
    DUREE_ETAPE = 10             # 27/12 : s (un chateau) ; pas commence si une forteresse s'ouvre avant (Partage.depart_bientot)
    NOM_MODULE = "RECRUTEMENT"

    def __init__(self, jeu, cfg, chateaux, catalogue, partage=None, sortie=print, horloge=time.time, simulation=False,
                 regles=None, batiments=None, memoire=None, fetes=None, payeurs=None, soins=None, hopitaux=None):
        self.batiments, self.requis = batiments or ({}, {})   # {wodID batiment: (lieu, niveau)}, {wodID unite: niveau demande}
        self.regles = regles or {"couts": {}, "piles": {}, "objets": {}, "abonnement": {}}    # charger_regles
        self.fichier_memoire = memoire
        self.niveau_bat = {}                    # (chateau, lieu) -> niveau du batiment (None = absent)
        self.connu = {}                         # (chateau, type) -> wodID deja accepte par le jeu (si la liste n'est pas donnee)
        self.dates_niveau = {}
        self.jeu, self.cfg, self.catalogue = jeu, cfg, catalogue
        if isinstance(getattr(jeu, "ecouteurs", None), list):
            jeu.ecouteurs.append(self._ecouter)
        self.sortie, self.horloge, self.simulation = sortie, horloge, simulation
        self.partage = partage or tours.Partage()
        self.chateaux = chateaux                # {royaume ou "apN": {"id","x","y","kid"}}
        self.ordre = Ordre(lire_memoire(memoire).get("ordre") if memoire else None)      # cle_ordre -> ordre d'attente des types
        self.refus = {}                         # (chateau, lieu) -> pas de nouvel essai avant
        self.mauvais = set()                    # (chateau, wodID) refuses par le jeu (batiment ou niveau absent)
        self.bloques = {}                       # wodID -> stock au refus "pas assez de composants" : attend que ce stock monte
        self.ecartes = set()                    # 31/12 : (chateau, atelier ou type d'engin) impossible ici pour l'instant : saute, le reste continue
        self.exclus = {}                        # royaume -> raison (erreur de reglage : rien n'y est recrute)
        self.verifie = False
        self.passe = None                       # passage en cours : {"debut", "lus", "ateliers", "plan"}
        self.prochain = 0                       # heure du prochain passage dans les chateaux
        self.attendus = []                      # [(prix d'un engin, wodID)] qui attendent du stock (atelier avec de la place)
        self.ouvert = None                      # (royaume, numero du dernier jca) : chateau ouvert par ce module
        self._charger_memoire()
        self.dits = {}
        self.nb_attaques = 0
        self.nb_recrutements = 0
        self.fetes = fetes or {}                # 09/12 : types de fete du jeu
        self.payeurs = payeurs or {}            # royaume du module Tours -> son chateau principal (paie la fete)
        self.fete_fin = 0                       # fin de la fete en cours (heure), d'apres le jeu
        self.fete_type = None
        self.fete_prochaine = 0                 # prochain passage de la fete
        self.fete_pleine = lire_memoire(memoire).get("fete_pleine") is True if memoire else False   # reserve atteinte : on attend FETE_BASSE
        self.nb_fetes = 0
        self.soigner, self.supprimer = hopital_cfg(cfg) if soins else (False, False)
        self.soins = soins or {}                # charger_soins
        self.hopitaux = hopitaux or {}          # 30/12 : {royaume ou "apN": chateau} : tous les principaux et les avant-postes
        self.vus_hopital = {}                   # chateau -> heure du dernier passage a l'hopital
        self.sans_hopital = {}                  # chateau -> pas d'hopital : pas rouvert pour ca avant cette heure
        self.recherches = (0, 0)                # (blesses en plus par place grace aux recherches, relire apres)
        self.aide_soins = 0                     # aide refusee par le jeu : pas de nouvelle demande avant
        self.nb_soignes = 0

    # ------------------------------------------------------------------ memoire (niveaux deja acceptes dans chaque chateau)
    def _charger_memoire(self):
        """23/12 : les quantites par emplacement ne sont plus retenues (calculees) : les anciennes sont oubliees."""
        if not self.fichier_memoire:
            return
        t = self.horloge()
        try:
            for cle, (wid, quand) in (lire_memoire(self.fichier_memoire).get("niveaux") or {}).items():
                cid, typ = cle.split(":", 1)
                if t - float(quand) < MEMOIRE_NIVEAU:
                    self.connu[(int(cid), typ)] = int(wid)
                    self.dates_niveau[(int(cid), typ)] = float(quand)
        except (ValueError, TypeError, AttributeError):
            pass

    def _sauver_memoire(self):
        if not self.fichier_memoire:
            return
        d = {"niveaux": {"%d:%s" % k: [w, self.dates_niveau.get(k, self.horloge())] for k, w in self.connu.items()},
             "fete_pleine": self.fete_pleine, "ordre": self.ordre.files}
        try:
            os.makedirs(os.path.dirname(self.fichier_memoire), exist_ok=True)
            with open(self.fichier_memoire + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(self.fichier_memoire + ".tmp", self.fichier_memoire)
        except OSError:
            pass

    # ------------------------------------------------------------------ outils
    def _ecouter(self, msg):
        """09/12 : fete achetee / prolongee (par le bot ou a la main)."""
        try:
            if msg[0] not in ("bfs", "boi") or msg[1] != 0:
                return
        except (TypeError, IndexError):
            return
        f = lire_fete(msg[2])
        if f is not None and (msg[0] == "bfs" or "bfs" in (T.json_ou_none(msg[2]) or {})):
            self.fete_type, self.fete_fin = f[0], self.horloge() + f[1]

    def _dire_une_fois(self, cle, texte, sujet=None):
        """sujet : ce qui doit changer pour que la ligne soit reecrite (defaut : le texte lui-meme)."""
        if self.dits.get(cle) != (sujet or texte):
            self.dits[cle] = sujet or texte
            self.sortie(texte)

    async def _demander(self, cmd, donnees, attendu=None, delai=10):
        await self.jeu.vider()
        await self.jeu.envoyer(cmd, donnees)
        return await self.jeu.attendre(attendu or cmd, delai)

    # ------------------------------------------------------------------ verifications (23/12 : tout est verifie AVANT de lancer)
    def _stock(self, cle, etat):
        """Stock d'une monnaie : ressources du chateau (W, S), sinon monnaies du compte. None = pas donne par le jeu."""
        if cle in CHATEAU:
            return etat["ressources"].get(cle)
        v = self.jeu.monnaie(cle)
        return self.partage.pieces if v is None and cle == "C1" else v

    def _prix(self, lieu, wid, etat):
        """Cout d'une unite dans ce chateau. Soldats : cout de base (les reductions du joueur ne peuvent que le baisser)."""
        base = self.regles["couts"].get(wid)
        if not base or lieu == CASERNE:
            return base
        return prix_engin(base, etat.get("reduction_defense", 0) if wid in self.regles.get("defense", ()) else etat["reduction"])

    def _batiment(self, lieu, typ):
        """Batiment qui fabrique ce type : la caserne, l'atelier de siege ou celui de defense."""
        defense = self.regles.get("defense", ())
        return DEFENSE if lieu == ATELIER and any(w in defense for _, w in self.catalogue[lieu].get(typ) or []) else lieu

    def _manque(self, wid, prix, n, stock):
        """{monnaie: (stock ou None, il en faut)} : ce qui manque pour lancer n unites ; vide = tout y est."""
        if not prix:
            return {"?": (None, n)}                         # cout inconnu : jamais lance
        manque = {k: (stock(k), q * n) for k, q in prix.items() if stock(k) is None or stock(k) < q * n}
        vu = self.bloques.get(wid)
        if not manque and vu is not None and all((stock(k) or 0) <= vu.get(k, 0) for k in prix):
            return {k: (stock(k), vu.get(k, 0) + 1) for k in prix}      # refuse avec ce stock : on attend qu'il monte
        return manque

    def candidats(self, cid, lieu, entree):
        """[(niveau, wodID)] lancables pour ce type dans ce chateau, du plus haut au plus bas ; None = pas donne par le jeu."""
        niveaux = self.catalogue[lieu].get(entree["type"]) or []
        connus = self.jeu.debloques.get(cid)
        if connus is None:                                  # seulement un niveau que le jeu a deja accepte ici
            connus = {self.connu[(cid, entree["type"])]} if (cid, entree["type"]) in self.connu else None
        if connus is None:
            return None
        bat = self.niveau_bat.get((cid, self._batiment(lieu, entree["type"])))
        return [(n, w) for n, w in niveaux if w in connus and (cid, w) not in self.mauvais and self.regles["couts"].get(w)
                and not (lieu == ATELIER and self.regles["couts"][w].get("C2"))              # jamais d'engin paye en rubis
                and (bat is None or self.requis.get(w, 0) <= bat)]

    def _noms(self, kid, lieu):
        return [str(e["type"]) for e in reglage(self.cfg, kid).get(CLES[lieu]) or []]

    def _choisir(self, kid, lieu, etat, ordre, stock):
        """Prochain type lancable tout de suite : celui qui attend depuis le plus longtemps (`ordre`).
        -> ((rang, niveau, wodID, prix) ou None, [(type, wodID, prix, manque)] de ceux qui attendent)."""
        cid, liste, attend = self.chateaux[kid]["id"], reglage(self.cfg, kid).get(CLES[lieu]) or [], []
        for rang in ordre.rangs(cle_ordre(cid, lieu), self._noms(kid, lieu)):
            if (cid, self._batiment(lieu, liste[rang]["type"])) in self.ecartes or (cid, liste[rang]["type"]) in self.ecartes:
                continue                                    # deja dit dans le journal (_batiments_ok)
            cands = self.candidats(cid, lieu, liste[rang])
            if not cands:
                attend.append((liste[rang]["type"], None, None, None))
                continue
            niveau, wid = cands[0]
            prix = self._prix(lieu, wid, etat)
            manque = self._manque(wid, prix, etat["places"][lieu], stock)
            if not manque:
                return (rang, niveau, wid, prix), attend
            attend.append((liste[rang]["type"], wid, prix, manque))
        return None, attend

    def _dire_attente(self, kid, lieu, attend):
        """Une ligne quand la liste de ce qui attend change (pas a chaque passage parce que les stocks bougent)."""
        def detail(manque):
            if manque is None:
                return "niveau debloque pas donne par le jeu"
            if any(v is None for v, _ in manque.values()):
                return "stock pas encore donne par le jeu"
            return ", ".join("%s %s/%s" % (NOMS_MONNAIES.get(k, k), fmt_n(v), fmt_n(q))
                             for k, (v, q) in sorted(manque.items()))
        cle = (kid, lieu, "attente")
        if not attend:
            self.dits.pop(cle, None)
            return
        self._dire_une_fois(cle, "   %s, %s : en attente, rien n'est demande au jeu : %s." % (
            nom_lieu(kid, self.chateaux.get(kid)), NOMS_LIEUX[lieu],
            " ; ".join("%s (%s)" % (nom_type(t), detail(m)) for t, _, _, m in attend)),
            sujet=sorted((t, m is None, any(v is None for v, _ in (m or {}).values())) for t, _, _, m in attend))

    # ------------------------------------------------------------------ cycle
    def _exclure(self, kid, raison):
        if kid not in self.exclus:
            self.exclus[kid] = raison
            self.sortie("ERREUR DE REGLAGE au %s : %s. RIEN n'est recrute dans ce royaume ; corrige la page Recrutement puis "
                        "relance." % (nom_lieu(kid, self.chateaux.get(kid)), raison))

    def verifier(self):
        """Au lancement : un type choisi pas debloque dans le chateau d'un royaume -> ce royaume est laisse de cote."""
        self.verifie = True
        for kid in cles_config(self.cfg):
            c = self.chateaux.get(kid)
            if c is None or c["id"] not in self.jeu.debloques:
                continue
            manquants = [nom_type(e["type"]) for e in reglage(self.cfg, kid).get(CLES[CASERNE]) or [] if not self.candidats(c["id"], CASERNE, e)]
            if manquants:
                self._exclure(kid, "%s pas debloque%s dans ce chateau (%s)" % (", ".join(manquants), "s" if len(manquants) > 1 else "",
                                                                         NOMS_LIEUX[CASERNE]))

    def _reprise_possible(self):
        """Un engin qui attendait des composants peut-il partir ? (stock suivi au fil des messages, rien n'est demande)"""
        return any(not self._manque(wid, prix, PLACES_ATELIER, lambda k: self._stock(k, {"ressources": {}})) for prix, wid in self.attendus)

    async def cycle(self):
        apres_fete = await self._fete()
        if self.passe is not None and self.horloge() - self.passe["debut"] > PASSE_MAX:
            self.passe = None                               # interrompu trop longtemps : on relit tout
        if self.attendus and hasattr(self.jeu, "relever"):
            await self.jeu.relever()                        # derniers stocks annonces par le jeu (rien n'est demande)
        if self.passe is None and (self.horloge() >= self.prochain or self._reprise_possible()):
            if not self.verifie:
                await self.jeu.vider()                      # derniers messages (liste des unites debloquees)
                self.verifier()
            self.passe, self.attendus = {"debut": self.horloge(), "lus": set(), "ateliers": {}, "plan": None}, []
        if self.passe is not None:
            if not await self._passer():
                return 5                                    # attaque ou forteresse d'abord : la suite juste apres
            self.passe = None
            self.prochain = self.horloge() + (PAUSE if apres_fete is None else FETE_ATTENTE)
        attentes = [self.prochain - self.horloge()] + [VEILLE] * bool(self.attendus)
        return max(1, min(attentes + ([] if apres_fete is None else [apres_fete])))

    async def _passer(self):
        """Un passage dans tous les chateaux. -> False s'il est interrompu par un module prioritaire."""
        # 10/12 : seulement les royaumes attaques (pendant un canto programme, le recrutement continue)
        attaques = tours.royaumes_attaques(self.partage)
        for kid in cles_config(self.cfg):
            c = self.chateaux.get(kid)
            if c is None or c["kid"] in attaques or kid in self.exclus or kid in self.passe["lus"]:
                continue
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                return False
            await self._chateau(kid, c)
            self.passe["lus"].add(kid)
        if not await self._ateliers(attaques):
            return False
        for kid, c in self.hopitaux.items() if self.soigner else ():     # 30/12 : hopitaux des chateaux pas ouverts pendant ce passage
            t = self.horloge()
            if (c["kid"] in attaques or t - self.vus_hopital.get(c["id"], 0) < PAUSE_HOPITAL or t < self.sans_hopital.get(c["id"], 0)
                    or t < self.refus.get((c["id"], HOPITAL), 0)):
                continue
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                return False
            self.vus_hopital[c["id"]] = t                   # pas lu : au passage suivant
            etat = await self._ouvrir(kid, c)
            if etat is not None:
                await self._hopital(kid, c, etat)
        return True

    async def _fete(self):
        """Achete / prolonge la fete jusqu'a FETE_PLEINE, puis plus rien avant FETE_BASSE (24/12 ; les fetes s'empilent ; le jeu peut refuser
        l'achat). Payee par le chateau principal d'un royaume du module Tours dont la production de nourriture est positive et
        qui a la nourriture. -> secondes avant le prochain passage de la fete, ou None si l'option n'est pas cochee."""
        f = fete_cfg(self.cfg)
        if f is None:
            return None
        t = self.horloge()
        if t < self.fete_prochaine:
            return self.fete_prochaine - t
        rep = await self._demander("boi", {}, delai=10)
        lu = lire_fete(rep[2]) if rep and rep[1] == 0 else None
        if lu is None and self.fete_fin <= t:
            return self._fete_attendre(t, "FETE : etat de la fete pas lu (pas de reponse du jeu), nouvel essai dans 10 min.", 600)
        typ, reste = lu or (None, 0)
        if self.fete_fin - t > reste:                      # deja connue (achat du bot, ou message du jeu)
            typ, reste = self.fete_type if typ is None else typ, self.fete_fin - t
        pleine = reste >= FETE_PLEINE or (self.fete_pleine and reste >= FETE_BASSE)
        if pleine != self.fete_pleine:
            self.fete_pleine = pleine
            self._sauver_memoire()                         # garde apres un arret du bot
        if pleine:
            attente = min(3600, reste - FETE_BASSE + 1)
            self._dire_une_fois("fete", "FETE : encore %s, rien a acheter (rachat a moins de %s)."
                                % (texte_reste(reste), texte_reste(FETE_BASSE)), "avance")
            self.fete_prochaine = t + attente
            return attente
        typ = typ if reste > 0 and typ in self.fetes else f.get("type", FETE_DEFAUT)    # en cours : on la prolonge
        fete = self.fetes.get(typ)
        if fete is None:
            return self._fete_attendre(t, "FETE : type %s inconnu (captures/items.json) : pas d'achat." % typ, 3600)
        if not fete["nourriture"]:
            return self._fete_attendre(t, "FETE : la fete en cours se paie en rubis : le bot ne la prolonge pas (il achetera la "
                                          "sienne quand elle sera finie).", reste + 60)
        if not self.payeurs:
            return self._fete_attendre(t, "FETE : aucun chateau dans les royaumes du module Tours : pas d'achat (regle les "
                                          "royaumes dans la page Tours).", 3600)
        rep = await self._demander("dcl", {"CD": 1}, delai=15)
        vivres = nourriture_chateaux(rep[2]) if rep and rep[1] == 0 else {}
        if not vivres:
            return self._fete_attendre(t, "FETE : nourriture des chateaux pas lue (pas de reponse du jeu), nouvel essai dans 15 min.")
        bons, raisons, sig = [], [], []
        for kid, c in sorted(self.payeurs.items()):
            v = vivres.get(c["id"])
            nom = "chateau %s" % ROYAUMES.get(kid, kid)
            if v is None or v["net"] is None:
                raisons.append("%s : production de nourriture pas donnee par le jeu" % nom)
                sig.append((kid, "?"))
            elif v["net"] <= 0:
                raisons.append("%s : production de nourriture %s/h (negative : penurie)" % (nom, fmt_n(v["net"])))
                sig.append((kid, "-"))
            elif v["stock"] < fete["nourriture"]:
                raisons.append("%s : %s nourriture, il en faut %s" % (nom, fmt_n(v["stock"]), fmt_n(fete["nourriture"])))
                sig.append((kid, "stock"))
            else:
                bons.append((v["stock"], v["net"], kid, c))
        if not bons:
            # message seulement quand la situation change (pas a chaque passage parce que les stocks bougent)
            if self.dits.get("fete_sig") != sig:
                self.dits["fete_sig"] = sig
                self.dits.pop("fete", None)
                self.sortie("FETE : pas achetee pour l'instant (%s) ; le bot reessaie toutes les 15 min%s." % (
                    " ; ".join(raisons), ", fete en cours encore %s" % texte_reste(reste) if reste > 0 else ""))
            self.fete_prochaine = t + FETE_ATTENTE
            return FETE_ATTENTE
        stock, net, kid, c = max(bons, key=lambda b: (b[0], b[1]))
        action = "prolongee" if reste > 0 else "achetee"
        if self.simulation:
            self.sortie("FETE (simulation) : serait %s (%s), payee par le chateau %s." % (action, texte_fete(fete), ROYAUMES.get(kid, kid)))
            self.fete_fin = t + reste + fete["duree"]
            self.fete_prochaine = t + FETE_ATTENTE
            return FETE_ATTENTE
        rep = await self._demander("bfs", {"T": typ, "CID": c["id"], "KID": c["kid"], "PO": -1, "PWR": 0}, delai=10)
        if not rep or rep[1] != 0:
            code = rep[1] if rep else None
            if self.dits.get("fete_refus", "") != code:       # une seule fois tant que le jeu refuse de la meme facon
                self.dits["fete_refus"] = code
                self.sortie("FETE : achat refuse par le jeu (%s)%s. Le bot reessaie toutes les heures ; si c'est la limite, tu "
                            "peux decocher l'option." % ("code %s" % code if rep else "pas de reponse",
                                                         " : la limite de temps de la fete est peut-etre atteinte "
                                                         "(fete en cours encore %s)" % texte_reste(reste) if reste > 0 else ""))
            self.fete_prochaine = t + FETE_REFUS
            return FETE_REFUS
        self.dits.pop("fete_refus", None)
        apres = lire_fete(rep[2])
        self.fete_type = typ
        self.fete_fin = t + (apres[1] if apres and apres[1] > 0 else reste + fete["duree"])
        self.nb_fetes += 1
        self.dits.pop("fete", None)
        self.sortie("FETE %s : %s, payee par le chateau %s (production de nourriture +%s/h, %s -> %s en stock) ; fin dans %s."
                    % (action.upper(), texte_fete(fete), ROYAUMES.get(kid, kid), fmt_n(net), fmt_n(stock),
                       fmt_n(stock - fete["nourriture"]), texte_reste(self.fete_fin - t)))
        self.fete_prochaine = t + 5                        # reserve pas atteinte et assez de nourriture ? une autre
        return 5

    def _fete_attendre(self, t, texte, attente=FETE_ATTENTE):
        self._dire_une_fois("fete", texte)
        self.fete_prochaine = t + attente
        return attente

    async def _ouvrir(self, kid, c):
        """Ouvre le chateau et lit tout ce qu'il faut pour verifier. -> etat, ou None (pas lu, ou batiment en travaux)."""
        rep = await self._demander("jca", {"CID": c["id"], "KID": c["kid"]}, attendu="jaa", delai=15)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        if not isinstance(d, dict) or "gui" not in d or not isinstance(d.get("gca"), dict):
            self._dire_une_fois(("jaa", kid), "   %s : chateau pas lu (pas de reponse du jeu), nouvel essai au passage suivant."
                                % nom_lieu(kid, c))
            return None
        self.dits.pop(("jaa", kid), None)
        self.ouvert = (kid, getattr(self.jeu, "nb_jca", None))
        presents = [b for b in d["gca"].get("BD") or [] if isinstance(b, list) and len(b) > 6]
        actifs = [b[0] for b in presents if b[6] not in PAS_FONCTIONNEL]
        plus, reduction, reduction_defense = bonus_objets(d, self.regles["objets"])
        t = self.horloge()
        abonnement = sum(self.regles["abonnement"].get(typ, 0) for typ, fin in (self.jeu.abonnements or {}).items() if fin > t + PASSE_MAX)
        base = max((self.regles["piles"].get(w, 0) for w in actifs), default=0)
        grc = d.get("grc") if isinstance(d.get("grc"), dict) else {}
        return {"presents": {b[0] for b in presents}, "actifs": actifs, "reduction": reduction, "reduction_defense": reduction_defense, "ressources": grc,
                "places": {CASERNE: base + plus + abonnement if base else 0, ATELIER: PLACES_ATELIER},
                "file": {lieu: lire_file(d.get("spl%d" % lieu)) for lieu in (CASERNE, ATELIER)},
                "blesses": lire_blesses(d.get("gui")), "soins": lire_soins(d.get("spl%d" % HOPITAL))}

    async def _chateau(self, kid, c):
        """Lit le chateau, remplit sa caserne ; l'atelier est rempli ensuite (_ateliers), quand tous les chateaux sont lus."""
        t = self.horloge()
        lieux = [l for l in (CASERNE, ATELIER) if reglage(self.cfg, kid).get(CLES[l]) and self.refus.get((c["id"], l), 0) <= t]
        if not lieux:
            return
        etat = await self._ouvrir(kid, c)
        if etat is None:
            return
        prets = self._batiments_ok(kid, c, etat, lieux)
        if CASERNE in prets:
            await self._caserne(kid, c, etat)
        if ATELIER in prets:
            self.passe["ateliers"][kid] = etat
        if self.soigner and self.refus.get((c["id"], HOPITAL), 0) <= t:
            await self._hopital(kid, c, etat)

    def _batiments_ok(self, kid, c, etat, lieux):
        """Lieux utilisables maintenant. Caserne absente ou de niveau trop bas pour les types choisis : erreur de reglage. Ateliers
        (31/12) : seuls les engins impossibles dans ce chateau sont laisses de cote, les autres et les soldats continuent."""
        prets = []
        for lieu in lieux:
            if lieu == ATELIER:
                if self._ateliers_ok(kid, c, etat):
                    prets.append(lieu)
                continue
            siens = {w: n for w, (l, n) in self.batiments.items() if l == lieu}
            if siens and not any(w in siens for w in etat["presents"]) or etat["file"][lieu] is None:
                self._exclure(kid, "pas de %s dans ce chateau" % NOMS_LIEUX[lieu])
                return []
            niveau = max((siens[w] for w in etat["actifs"] if w in siens), default=None)
            self.niveau_bat[(c["id"], lieu)] = niveau
            if siens and niveau is None or not etat["places"][lieu]:
                self._dire_une_fois((kid, lieu, "travaux"), "   %s, %s : batiment en travaux ou pas lu : rien n'est lance pour l'instant."
                                    % (nom_lieu(kid, c), NOMS_LIEUX[lieu]))
                continue
            self.dits.pop((kid, lieu, "travaux"), None)
            for e in reglage(self.cfg, kid)[CLES[lieu]]:
                demandes = [self.requis[w] for _, w in self.catalogue[lieu].get(e["type"]) or [] if w in self.requis]
                if niveau is not None and demandes and min(demandes) > niveau:
                    self._exclure(kid, "%s demande un(e) %s niveau %d (niveau %d dans ce chateau)"
                                  % (nom_type(e["type"]), NOMS_LIEUX[lieu], min(demandes), niveau))
                    return []
            prets.append(lieu)
        return prets

    def _ateliers_ok(self, kid, c, etat):
        """31/12 : verifie a chaque passage les deux ateliers et chaque engin choisi. -> True si au moins un engin est possible ici."""
        cid, choisis, raisons = c["id"], {}, []
        for e in reglage(self.cfg, kid)[CLES[ATELIER]]:
            choisis.setdefault(self._batiment(ATELIER, e["type"]), []).append(e["type"])
        self.ecartes = {x for x in self.ecartes if x[0] != cid}
        possible = False
        for bat, types in choisis.items():
            siens = {w: n for w, (l, n) in self.batiments.items() if l == bat}
            niveau = max((siens[w] for w in etat["actifs"] if w in siens), default=None)
            self.niveau_bat[(cid, bat)] = niveau
            raison = None
            if siens and not any(w in siens for w in etat["presents"]):
                raison = "pas d'%s dans ce chateau" % NOMS_BATIMENTS[bat]
            elif siens and niveau is None or etat["file"][ATELIER] is None or not etat["places"][ATELIER]:
                raison = "%s en travaux ou pas lu" % NOMS_BATIMENTS[bat]
            if raison:
                self.ecartes.add((cid, bat))
                raisons.append("%s (%s)" % (", ".join(nom_type(t) for t in types), raison))
                continue
            for typ in types:
                demandes = [self.requis[w] for _, w in self.catalogue[ATELIER].get(typ) or [] if w in self.requis]
                if niveau is not None and demandes and min(demandes) > niveau:
                    raison = "%s niveau %d demande, niveau %d ici" % (NOMS_BATIMENTS[bat], min(demandes), niveau)
                elif self.candidats(cid, ATELIER, {"type": typ}) == []:
                    raison = "pas debloque ici"
                else:
                    possible = True
                    continue
                self.ecartes.add((cid, typ))
                raisons.append("%s (%s)" % (nom_type(typ), raison))
        if raisons:
            self._dire_une_fois((kid, ATELIER, "ecartes"), "   %s, engins laisses de cote : %s. Le reste continue." % (nom_lieu(kid, c), " ; ".join(raisons)))
        else:
            self.dits.pop((kid, ATELIER, "ecartes"), None)
        return possible

    async def _caserne(self, kid, c, etat):
        """Tous les emplacements libres de la caserne, a tour de role entre les types choisis, puis l'aide de l'alliance."""
        cle, ajoutes, attend = (c["id"], CASERNE), [], []
        while etat["file"][CASERNE][0] > 0 and cle not in self.refus_actifs():
            choix, attend = self._choisir(kid, CASERNE, etat, self.ordre, lambda k: self._stock(k, etat))
            if choix is None:
                break
            if await self._lancer(kid, c, CASERNE, etat, choix):
                ajoutes.append(self._nom_lance(kid, CASERNE, etat, choix))
        self._dire_attente(kid, CASERNE, attend if etat["file"][CASERNE][0] > 0 else [])
        self._dire_recrutement(kid, CASERNE, etat, ajoutes)
        if ajoutes and etat["file"][CASERNE][2] and not self.simulation:
            await self._aide(kid, CASERNE)                  # l'aide de l'alliance n'existe que pour les soldats

    def refus_actifs(self):
        t = self.horloge()
        return {k for k, fin in self.refus.items() if fin > t}

    def _repartir(self, ordre):
        """23/12 : les composants sont communs a tous les chateaux. Un emplacement par chateau dans l'ordre (vert, glacier, sables,
        feu), puis on recommence tant qu'il reste du stock et de la place. -> {royaume: [choix]} ; note ce qui attend."""
        pris, plan, attendus = {}, {kid: [] for kid in ordre}, []
        etats = self.passe["ateliers"]
        libres = {kid: etats[kid]["file"][ATELIER][0] for kid in ordre}
        prevu = self.ordre.copie()                          # l'ordre une fois ce plan lance
        encore = list(ordre)
        while encore:
            for kid in list(encore):
                a_qui = lambda k: (kid if k in CHATEAU else None, k)      # noqa: E731

                def stock(k):
                    v = self._stock(k, etats[kid])
                    return None if v is None else v - pris.get(a_qui(k), 0)
                choix, attend = self._choisir(kid, ATELIER, etats[kid], prevu, stock) if libres[kid] > 0 else (None, [])
                if choix is None:
                    encore.remove(kid)
                    self._dire_attente(kid, ATELIER, attend)
                    attendus += [(prix, wid) for _, wid, prix, manque in attend if manque]
                    continue
                for k, q in choix[3].items():
                    pris[a_qui(k)] = pris.get(a_qui(k), 0) + q * etats[kid]["places"][ATELIER]
                plan[kid].append(choix)
                libres[kid] -= 1
                prevu.lancee(cle_ordre(self.chateaux[kid]["id"], ATELIER), self._noms(kid, ATELIER), choix[0])
        self.attendus = attendus
        return plan

    async def _ateliers(self, attaques):
        """Remplit les ateliers, tous les chateaux ayant ete lus. -> False si interrompu par un module prioritaire."""
        etats = self.passe["ateliers"]
        if self.passe["plan"] is None:
            rang = lambda kid: ORDRE_ENGINS.index(kid) if kid in ORDRE_ENGINS else len(ORDRE_ENGINS)      # noqa: E731
            self.passe["plan"] = self._repartir(sorted(etats, key=lambda kid: (rang(kid), str(kid))))
        plan = self.passe["plan"]
        for kid in list(plan):
            c, choisis = self.chateaux[kid], plan[kid]
            if choisis and self.partage.urgence_prioritaire(self.NOM_MODULE):
                return False
            del plan[kid]
            if not choisis or c["kid"] in attaques:
                continue
            etat, ajoutes = etats[kid], []
            if self.ouvert != (kid, getattr(self.jeu, "nb_jca", None)):   # un autre chateau est ouvert : on y retourne et on relit
                etat = await self._ouvrir(kid, c)
                if etat is None or ATELIER not in self._batiments_ok(kid, c, etat, [ATELIER]):
                    continue
            for choix in choisis:
                if etat["file"][ATELIER][0] <= 0 or (c["id"], ATELIER) in self.refus_actifs():
                    break
                if await self._lancer(kid, c, ATELIER, etat, choix):
                    ajoutes.append(self._nom_lance(kid, ATELIER, etat, choix))
                elif self._manque(choix[2], choix[3], PLACES_ATELIER, lambda k: self._stock(k, etat)):
                    self.attendus.append((choix[3], choix[2]))   # stock depense entre-temps : repris quand il remonte
            self._dire_recrutement(kid, ATELIER, etat, ajoutes)
        if self.simulation:
            self.attendus = []                              # le stock ne bouge pas : pas de nouveau passage a cause de lui
        return True

    def _nom_lance(self, kid, lieu, etat, choix):
        return "%d x %s%s" % (etat["places"][lieu], nom_type(reglage(self.cfg, kid)[CLES[lieu]][choix[0]]["type"]),
                              " niv %d" % choix[1] if choix[1] else "")

    def _dire_recrutement(self, kid, lieu, etat, ajoutes):
        if ajoutes:
            self.sortie("%sRECRUTEMENT %s, %s : %s%s." % ("[SIMULATION] " if self.simulation else "", nom_lieu(kid, self.chateaux.get(kid)),
                                                          NOMS_LIEUX[lieu], ", ".join(ajoutes),
                                                          " (file pleine)" if etat["file"][lieu][0] <= 0 else ""))

    async def _lancer(self, kid, c, lieu, etat, choix):
        """Lance UN emplacement complet, apres une derniere verification avec le stock du moment. -> True si c'est parti."""
        rang, niveau, wid, _ = choix
        cid, n, prix, stock = c["id"], etat["places"][lieu], self._prix(lieu, wid, etat), lambda k: self._stock(k, etat)
        if self._manque(wid, prix, n, stock):
            return False                                    # le stock a baisse depuis (toi, un autre module) : on ne demande rien
        typ = reglage(self.cfg, kid)[CLES[lieu]][rang]["type"]
        if self.simulation:
            etat["file"][lieu] = (etat["file"][lieu][0] - 1, etat["file"][lieu][1] + 1, etat["file"][lieu][2])
            self.ordre.lancee(cle_ordre(cid, lieu), self._noms(kid, lieu), rang)
            return True
        avant = {k: stock(k) for k in prix}
        rep = await self._demander("bup", {"LID": lieu, "WID": wid, "AMT": n, "PO": -1, "PWR": 0, "SK": 73, "SID": c["kid"], "AID": cid})
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        file = lire_file(d.get("spl")) if isinstance(d, dict) else None
        if file is None:
            return self._refuse(kid, cid, lieu, wid, typ, rep, avant)
        etat["file"][lieu] = file
        if isinstance(d.get("grc"), dict):
            etat["ressources"] = d["grc"]
        else:                                               # pas donne : calcule, jamais de stock trop haut
            etat["ressources"] = {k: v - prix.get(k, 0) * n if isinstance(v, (int, float)) else v for k, v in etat["ressources"].items()}
        suivis = [k for k in prix if k not in CHATEAU + ("C1", "C2") and prix[k] > 0]
        if any(stock(k) == avant[k] for k in suivis):
            await self.jeu.attendre("sce", 3)               # le jeu envoie le nouveau stock juste apres
        for k in suivis:
            if stock(k) == avant[k]:                        # pas recu : on le calcule, jamais de stock trop haut
                self.jeu.monnaies[k] = max(0, avant[k] - prix[k] * n)
        if isinstance(self.jeu.monnaies.get("C1"), int):
            self.partage.pieces = self.jeu.monnaies["C1"]
        self.nb_recrutements += 1
        self.bloques.pop(wid, None)
        self.ordre.lancee(cle_ordre(cid, lieu), self._noms(kid, lieu), rang)
        if self.connu.get((cid, typ)) != wid or self.horloge() - self.dates_niveau.get((cid, typ), 0) > 86400:
            self.connu[(cid, typ)], self.dates_niveau[(cid, typ)] = wid, self.horloge()
        self._sauver_memoire()
        return True

    def _refuse(self, kid, cid, lieu, wid, typ, rep, avant):
        """Refus malgre les verifications (ne devrait pas arriver) : rien n'est reessaye en boucle."""
        code = rep[1] if rep else None
        if code == CODE_COMPOSANTS and lieu == ATELIER:
            self.bloques[wid] = {k: v or 0 for k, v in avant.items()}      # les autres engins continuent
            suite = "cet engin attend que le stock monte, les autres continuent"
        else:
            if code == CODE_SANS_BATIMENT:
                self.mauvais.add((cid, wid))
            self.refus[(cid, lieu)] = self.horloge() + PAUSE_REFUS
            suite = "nouvel essai dans %s" % duree(PAUSE_REFUS)
        self.sortie("   %s, %s : %s refuse par le jeu (%s) alors que tout etait verifie ; %s." % (
            nom_lieu(kid, self.chateaux.get(kid)), NOMS_LIEUX[lieu], nom_type(typ),
            "pas de reponse" if not rep else "code %s%s" % (code, " : %s" % CODES[code] if code in CODES else ""), suite))
        return False

    async def _aide(self, kid, lieu):
        """Aide de l'alliance pour la file du chateau selectionne (celui qu'on vient de remplir)."""
        rep = await self._demander("ahr", {"ID": lieu, "T": TYPE_AIDE}, attendu="spl", delai=6)
        etat = lire_file(T.json_ou_none(rep[2])) if rep and rep[1] == 0 else None
        if etat is not None:
            self.sortie("   aide de l'alliance demandee (%s, %s)." % (nom_lieu(kid, self.chateaux.get(kid)), NOMS_LIEUX[lieu]))

    # ------------------------------------------------------------------ hopital (30/12)
    async def _par_place(self, etat):
        """Blesses par place : 5 + recherches + abonnement ; au moins ce que le jeu a deja accepte dans une place de ce chateau."""
        t = self.horloge()
        if t >= self.recherches[1]:
            rep = await self._demander("rei", {}, delai=8)
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            faites = d.get("BR") if isinstance(d, dict) else None
            if isinstance(faites, list):
                self.recherches = (sum(self.soins["recherches"].get(r, 0) for r in {x for x in faites if isinstance(x, int)}), t + RELIRE_RECHERCHES)
            else:
                self.recherches = (self.recherches[0], t + PAUSE)       # pas lu : sans ce bonus, nouvel essai dans 1 h
        abonnement = sum(self.soins["abonnement"].get(typ, 0) for typ, fin in (self.jeu.abonnements or {}).items() if fin > t + PASSE_MAX)
        return max([SOINS_BASE + self.recherches[0] + abonnement] + [e[1] for e in etat["soins"] if e[0] > 0 and isinstance(e[1], int)])

    def _ouvert_ici(self, kid):
        return self.ouvert == (kid, getattr(self.jeu, "nb_jca", None))

    async def _hopital(self, kid, c, etat):
        """Chateau ouvert : remplit les places de soin libres, puis demande l'aide de l'alliance. Rien n'est demande sans blesse a soigner."""
        cid = c["id"]
        self.vus_hopital[cid] = self.horloge()
        if etat["soins"] is None or not etat["presents"] & self.soins["batiments"]:
            self.sans_hopital[cid] = self.horloge() + RELIRE_RECHERCHES
            return
        if not self.soins["batiments"] & set(etat["actifs"]) or etat["blesses"] is None:
            return                                          # en travaux, ou pas lu : au passage suivant
        if self.supprimer:
            await self._supprimer_rubis(kid, c, etat)
        unites, lances, manque = self.soins["unites"], [], False
        while self._ouvert_ici(kid) and (cid, HOPITAL) not in self.refus_actifs():
            liste = sorted((e for e in etat["blesses"] if e[1] > 0 and unites.get(e[0], (0, 0, 0))[1] > 0 and not unites[e[0]][2]),
                           key=lambda e: -unites[e[0]][0])  # l'ordre du jeu : plus grand sortOrder d'abord, puis l'ordre du message
            if not liste or not any(e[0] == PLACE_LIBRE for e in etat["soins"]):
                break
            wid, blesses = liste[0]
            _, prix, _, typ = unites[wid]
            n, pieces = min(blesses, await self._par_place(etat)), self._stock("C1", etat)
            if pieces is None or pieces < prix * n:
                manque = True
                break
            if self.simulation:
                libre = next(e for e in etat["soins"] if e[0] == PLACE_LIBRE)
                libre[0], libre[1] = wid, n
                liste[0][1] -= n
            else:
                rep = await self._demander("hru", {"U": wid, "A": n})
                d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
                soins, reste = (lire_soins(d.get("spl")), lire_blesses(d.get("gui"))) if isinstance(d, dict) else (None, None)
                if soins is None or reste is None:
                    self._refus_hopital(kid, c, "soin de %d x %s" % (n, nom_type(typ)), rep)
                    break
                etat["soins"], etat["blesses"] = soins, reste
                if isinstance(self.jeu.monnaies.get("C1"), int):
                    self.partage.pieces = self.jeu.monnaies["C1"]
                self.nb_soignes += n
            lances.append("%d x %s" % (n, nom_type(typ)))
        cle = (kid, HOPITAL, "pieces")
        if manque:
            self._dire_une_fois(cle, "   %s, hopital : pas assez de pieces (ou stock pas donne par le jeu) : rien n'est demande." % nom_lieu(kid, c))
        else:
            self.dits.pop(cle, None)
        aide = await self._aide_soins(kid, etat["soins"])
        if lances:
            reste = sum(e[1] for e in etat["blesses"])
            self.sortie("%sHOPITAL %s : %s en soin%s ; %s." % (
                "[SIMULATION] " if self.simulation else "", nom_lieu(kid, c), ", ".join(lances),
                aide, "%s blesse(s) encore a l'hopital" % fmt_n(reste) if reste else "plus aucun blesse en attente"))

    def _refus_hopital(self, kid, c, quoi, rep):
        self.refus[(c["id"], HOPITAL)] = self.horloge() + PAUSE_REFUS
        self.sortie("   %s, hopital : %s refuse par le jeu (%s) ; nouvel essai dans %s." % (
            nom_lieu(kid, c), quoi, "pas de reponse" if not rep else "code %s" % rep[1] if rep[1] else "reponse illisible", duree(PAUSE_REFUS)))

    async def _supprimer_rubis(self, kid, c, etat):
        """Option : supprime les blesses qui ne se soignent qu'avec des rubis. Une unite inconnue n'est jamais supprimee."""
        unites = self.soins["unites"]
        vises = [e for e in etat["blesses"] if unites.get(e[0], (0, 0, 0))[2] > 0 and not unites[e[0]][1]]
        if not vises or not self._ouvert_ici(kid):
            return
        if not self.simulation:
            rep = await self._demander("hdu", {"UT": [{"U": w, "A": n} for w, n in vises]})
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            reste = lire_blesses(d.get("gui")) if isinstance(d, dict) else None
            if reste is None:
                return self._refus_hopital(kid, c, "suppression des blesses a rubis", rep)
            etat["blesses"] = reste
        self.sortie("%sHOPITAL %s : %s supprime(s) (soin payable seulement en rubis)." % (
            "[SIMULATION] " if self.simulation else "", nom_lieu(kid, c), ", ".join("%d x %s" % (n, nom_type(unites[w][3])) for w, n in vises)))

    async def _aide_soins(self, kid, soins):
        """Aide de l'alliance : UNE demande par chateau, elle vaut pour toutes ses places. Demandee tant qu'une place n'a pas eu d'aide, meme si
        rien de nouveau n'est lance. -> suite de la phrase du journal ("" = rien demande)."""
        sans = [e[5] for e in soins if e[0] > 0 and not e[4]]
        if self.simulation or not sans or self.horloge() < self.aide_soins or not self._ouvert_ici(kid):
            return ""
        numero = sans[-1]                                   # la derniere place, comme dans la capture
        await self.jeu.vider()
        await self.jeu.envoyer("ahr", {"ID": numero, "T": TYPE_AIDE_SOINS})
        for _ in range(20):                                 # ahh arrive aussi pour les demandes des autres membres
            rep = await self.jeu.attendre({"ahr", "ahh"}, 5)
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 and rep[0] == "ahh" else None
            if rep is None or rep[1] != 0 or isinstance(d, dict) and isinstance(d.get("OP"), dict) and d["OP"].get("RID") == numero:
                break
        if rep is not None and rep[1] == AIDE_DEJA_OUVERTE:
            self.dits.pop("aide soins", None)
            return ", aide de l'alliance deja demandee"
        if rep is None or rep[1] != 0:
            self.aide_soins = self.horloge() + PAUSE_REFUS
            self._dire_une_fois("aide soins", "   hopital : aide de l'alliance refusee par le jeu (%s), nouvel essai dans %s."
                                % ("pas de reponse" if rep is None else "code %s" % rep[1], duree(PAUSE_REFUS)))
            return ""
        self.dits.pop("aide soins", None)
        return ", aide de l'alliance demandee"


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "recrutement"
LANCEUR_ETIQUETTE = "RECRUT"
LANCEUR_CLE = ModuleRecrutement.NOM_MODULE
LANCEUR_PRIORITE = 40


def lanceur_config(args, lire=None, sortie=print):
    cfg = tours.lire_config().get(RUBRIQUE)
    if not cfg or not config_valide(cfg):
        raise ArretModule("Module recrutement : reglages absents ou incomplets. Regle-le dans l'interface (page Recrutement), "
                          "puis relance.")
    cfg = dict(cfg)
    cfg["commandants"] = []
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume_config(cfg):
        sortie("  - " + ligne)
    return cfg


def lanceur_ressources(cfg, sortie=print):
    try:
        return {"catalogue": charger_catalogue(), "regles": charger_regles(), "batiments": charger_batiments(), "fetes": charger_fetes() if fete_cfg(cfg) else {},
                "soins": charger_soins() if hopital_cfg(cfg)[0] else None}
    except (OSError, ValueError, KeyError) as e:
        raise ArretModule("Module recrutement : liste des unites illisible (captures/items.json) : %s" % e)


def chateaux_principaux(chateaux, royaumes):
    """Chateau principal de chaque royaume choisi (a defaut : le premier chateau du royaume)."""
    res = {kid: tours.chateau_principal(chateaux, kid) for kid in royaumes}
    return {kid: c for kid, c in res.items() if c is not None}


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    import defense
    chateaux, _ = await defense.lire_compte(jeu)
    if not chateaux:
        raise ArretModule("Module recrutement : liste de tes chateaux illisible.")
    noter_chateaux(chateaux)
    choisis = chateaux_principaux(chateaux, cfg.get("royaumes") or [])
    aps = avant_postes(chateaux)
    for n in cfg.get("avant_postes") or []:
        if n <= len(aps):
            choisis[cle_ap(n)] = aps[n - 1]
        else:
            sortie("ERREUR DE REGLAGE : avant-poste %d coche mais le compte n'en a que %d. Rien n'y est recrute ; corrige la page "
                   "Recrutement." % (n, len(aps)))
    if not choisis and not sans_recrutement(dict(cfg, royaumes=[], avant_postes=[])):
        raise ArretModule("Module recrutement : aucun chateau parmi ceux choisis.")
    sortie("")
    sortie("CHATEAUX OU LE BOT RECRUTE :" if choisis else "AUCUN RECRUTEMENT : le module fait seulement %s, toutes les heures." % (
        " et ".join(["les soins de l'hopital"] * hopital_cfg(cfg)[0] + ["la fete"] * (fete_cfg(cfg) is not None))))
    for kid, c in choisis.items():
        sortie("  - %s" % (ROYAUMES.get(kid, kid) + " : chateau (%d,%d)" % (c["x"], c["y"]) if isinstance(kid, int) else nom_lieu(kid, c)))
    payeurs = {}
    if fete_cfg(cfg):                                   # 09/12 : la fete est payee par un chateau des royaumes du module Tours
        payeurs = chateaux_principaux(chateaux, royaumes_tours())
        sortie("FETE : achetee jusqu'a 30 jours d'avance, puis plus rien jusqu'a moins de 3 jours (%s), payee par %s s'il produit plus de nourriture qu'il n'en "
               "consomme et en a assez." % (texte_fete(ressources["fetes"][cfg["fete"].get("type", FETE_DEFAUT)])
                                            if cfg["fete"].get("type", FETE_DEFAUT) in ressources.get("fetes", {}) else "type inconnu",
                                            " ou ".join("le chateau %s" % ROYAUMES[k] for k in sorted(payeurs)) or "AUCUN chateau "
                                            "(pas de royaume dans le module Tours : pas d'achat)"))
    hopitaux = dict(chateaux_principaux(chateaux, sorted(ROYAUMES)), **{cle_ap(n): c for n, c in enumerate(aps, 1)})
    return ModuleRecrutement(jeu, cfg, choisis, ressources["catalogue"], partage=partage, sortie=sortie,
                             simulation=args.simulation, regles=ressources.get("regles"),
                             batiments=ressources.get("batiments"), memoire=None if args.simulation else FICHIER_MEMOIRE,
                             fetes=ressources.get("fetes"), payeurs=payeurs, soins=ressources.get("soins"), hopitaux=hopitaux)
