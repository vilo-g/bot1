#!/usr/bin/env python3
"""
montee.py : module "Tours lev max" : MONTER UNE TOUR au niveau voulu (au plus : vert 81, feu 71, sables 61, glacier 51).

Reglages (interface, page Tours lev max) : rubrique "montee" de config.json
  {"kid": 3, "x": 500, "y": 500, "commandants": [20, 21, 22], "passes": ["MS5", "MS4", "MS3"], "niveau_vise": 71,
   "ordre_passes": "forts"}
Module a part (case "Tours lev max" du tableau de bord) : seul, ou avec le module tours et les autres. L'armee de chaque attaque
est celle reglee dans le module tours pour ce royaume (remplissage automatique ou preselections, cheval, echelles), calculee sur
le VRAI niveau de la tour a chaque attaque ; le module tours n'a pas besoin de tourner.

Fonctionnement (demande du joueur, 14/11) :
  - SALVES : quand la tour est libre et qu'aucune attaque n'est en route, tous les commandants dedies revenus partent l'un apres
    l'autre (4,2 s d'ecart : le jeu ignore une attaque partie moins de 4 s apres la precedente). Les arrivees sont aussi espacees
    d'au moins 4,2 s (le bot connait le trajet de chaque commandant), pour laisser le temps de sauter le blocage entre deux combats.
  - A CHAQUE COMBAT (message cat de l'armee : la tour avec ses victoires et son blocage), le bot saute aussitot le blocage
    (~3 h, moins avec un commandant qui le reduit : 9180 s avec -15 %) avec les passe-temps choisis (24 h, 5 h, 1 h, 30 min,
    10 min, 5 min, 1 min). Ordre (17/11, "ordre_passes") : "forts" = le plus long qui tient dans le blocage d'abord, puis le
    suivant... ; "faibles" = le plus petit en stock d'abord (1 min tant qu'il y en a, puis 5 min...). Le dernier bout est couvert
    par le plus petit passe-temps qui suffit. Il lit le blocage exact, jamais de rubis.
  - Quand la derniere attaque de la salve est arrivee, nouvelle salve avec les commandants revenus, jusqu'au niveau vise.
  - Le niveau : la carte donne le NOMBRE DE VICTOIRES de la tour, converti en niveau selon le royaume (combat.niveau_reel) :
    vert 845 victoires = niveau 81, feu 112 = 71, sables 112 = 61, glacier 154 = 51 (fin des donnees du jeu, items.json
    "dungeons") : niveau maximum de chaque monde (NIVEAUX_MAX).
  - Commandants : le module tours ne les prend jamais ; le module forteresses peut en garder (reservation, comme avec ceux du
    module tours) quand une forteresse devient attaquable bientot ; ils reviennent a la montee ensuite. Le module tours ne
    touche pas non plus a la tour en montee.
  - Arrets : niveau vise atteint (le module s'arrete, ses commandants sont rendus aux autres modules ; ensuite, au demarrage,
    il dit que la tour est deja au niveau vise et ne demarre pas) ;
    plus de passe-temps choisis en stock, armee qui perd, plus de soldats : pause avec un message.
Messages du jeu (capture du 14/11) :
  msd {"X","Y","MID":-1,"NID":-1,"MST":"MS5","KID":"0"} -> msd {"AI":[2,x,y,-1,victoires,blocage restant,royaume]}
  + sce [["MS5", stock restant]] + push gaa {"AI":[[...la tour...]]} ; cat (combat) : A.M.SA = la tour apres le combat.
"""
import json
from collections import Counter
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import combat           # noqa: E402
import tours            # noqa: E402
import transferts       # noqa: E402
from tours import ArretModule, PlusDeSoldats, ROYAUMES, T, duree   # noqa: E402

RUBRIQUE = "montee"
# 24 h, 5 h (16/11 : gros delais du Khan), 1 h, 30 min, 10 min, 5 min et 1 min (17/11 ; codes vus pour les transferts)
PASSES = {"MS7": 86400, "MS6": 18000, "MS5": 3600, "MS4": 1800, "MS3": 600, "MS2": 300, "MS1": 60}
NOMS_PASSES = {"MS7": "24 h", "MS6": "5 h", "MS5": "1 h", "MS4": "30 min", "MS3": "10 min", "MS2": "5 min", "MS1": "1 min"}
PASSES_DEFAUT = ["MS5", "MS4", "MS3"]
ORDRES_PASSES = ("forts", "faibles")     # les plus longs d'abord / les plus petits d'abord (17/11)
PASSES_PAR_BLOCAGE = 30    # au plus 30 passe-temps pour un blocage (~8 s a 0,27 s chacun, entre deux arrivees) : sinon les plus petits attendent
NIVEAU_VISE = 71
# niveau maximum d'une tour dans chaque monde (17/11 ; = dernier niveau des donnees du jeu) : vert, sables, glacier, feu
NIVEAUX_MAX = {0: 81, 1: 61, 2: 51, 3: 71}
NIVEAU_MAX_SAISIE = max(NIVEAUX_MAX.values())
ESPACEMENT = 4.2           # s minimum entre deux arrivees (= entre deux departs)
ESPACEMENT_MAX = 10        # attaque arrivee pendant le blocage : l'ecart grandit de 2 s, jusqu'a 10 s
TOLERANCE = 30             # blocage restant accepte sans passe-temps (attendre 30 s plutot que gacher 10 min)
MARGE_ARRIVEE = 1.5        # le blocage doit etre fini 1,5 s avant l'arrivee de la prochaine attaque
ATTENTE_COMBAT = 15        # s apres l'arrivee prevue : sans nouvelles du combat, la tour est relue
SAUTS_MAX = 40             # passe-temps au plus d'un coup (le reste au passage suivant)
BLOCAGE_MAX = 30 * 3600    # blocage plus long : temps anormal, pas de passe-temps (le Khan monte jusqu'a 24 h, 16/11)
PERTES_MAX = 3             # defaites de suite -> pause (armee trop faible ?)
SANS_HAUSSE_MAX = 5        # combats de suite sans victoire comptee alors que la tour s'est bloquee -> arret (niveau max ?)
REFUS_MAX = 5              # attaques refusees de suite -> pause
PAUSE_PASSES = 60          # s : passe-temps refuses alors qu'il en reste : nouvel essai (PAUSE_PROBLEME au 3e de suite)
PAUSE_PROBLEME = 600       # pause apres un probleme (plus de passe-temps, defaites, refus)
DEPART_BLOQUE = 20         # un depart de salve du, mais pas parti depuis 20 s (refus, reponse perdue) : ne retient plus les autres modules
FENETRE_RETOUR = 30        # salve en cours : un commandant qui revient dans les 30 s la rejoint (sinon la salve est close)
COMMANDANT_REFUSE = tours.COMMANDANT_REFUSE
CODE_PAS_PRETE = tours.CODE_PAS_PRETE


DU_MONDE = {0: "du vert", 1: "des sables", 2: "du glacier", 3: "du feu"}


def entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def config_valide(cfg):
    try:
        return (isinstance(cfg, dict) and entier(cfg.get("kid")) in ROYAUMES
                and entier(cfg.get("x")) is not None and 0 <= cfg["x"] <= 2000 and entier(cfg.get("y")) is not None and 0 <= cfg["y"] <= 2000
                and tours.commandants_valides(cfg.get("commandants"))
                and isinstance(cfg.get("passes"), list) and cfg["passes"] and all(p in PASSES for p in cfg["passes"])
                and len(set(cfg["passes"])) == len(cfg["passes"])
                and entier(cfg.get("niveau_vise", NIVEAU_VISE)) is not None
                and 1 <= cfg.get("niveau_vise", NIVEAU_VISE) <= NIVEAU_MAX_SAISIE   # au-dessus du max du monde : ramene a ce max (objectif)
                and cfg.get("ordre_passes", "forts") in ORDRES_PASSES)
    except (AttributeError, TypeError):
        return False


def niveau(kid, victoires):
    return combat.niveau_reel(kid, 2, max(0, int(victoires or 0)))


def victoires_pour(kid, niv, plafond=5000):
    """Moins de victoires qu'il faut a une tour du royaume pour etre au niveau `niv` (None si jamais)."""
    for v in range(plafond + 1):
        if niveau(kid, v) >= niv:
            return v
    return None


def max_victoires_par_royaume(chemin=None):
    """Victoires de la derniere tour connue de chaque royaume (items.json, rubrique dungeons) : {royaume: victoires}."""
    try:
        with open(chemin or tours.FICHIER_ITEMS, encoding="utf-8") as f:
            d = json.load(f)
        res = {}
        for e in d.get("dungeons") or []:
            k, v = int(e.get("kID")), int(e.get("countVictories"))
            if k in ROYAUMES and v >= 0:
                res[k] = max(res.get(k, 0), v)
        return res
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def objectif(kid, niveau_vise, max_v=None):
    """-> (niveau vise effectif, victoires a atteindre) : le niveau demande, sans depasser le dernier niveau du royaume."""
    niveau_vise = min(niveau_vise, NIVEAUX_MAX.get(kid, NIVEAU_MAX_SAISIE))
    if max_v is not None:
        niveau_vise = min(niveau_vise, niveau(kid, max_v))
    v = victoires_pour(kid, niveau_vise)
    if max_v is not None and (v is None or v > max_v):
        v = max_v
    return niveau_vise, v


def plan_passes(restant, durees, ordre="forts", stock=None, max_n=None):
    """Passe-temps pour couvrir `restant` secondes de blocage, dans l'ordre d'utilisation (17/11).
    durees : {code: secondes} (ceux choisis et pas vides) ; stock : {code: nombre vu dans le jeu} (absent = inconnu, pas limite).
    "forts" : le plus long d'abord, autant de fois qu'il tient dans le blocage, puis le suivant (3 h -> 3 x 1 h ; 23 h -> 4 x 5 h
    + 3 x 1 h) ; "faibles" : le plus petit d'abord, tant qu'il y en a en stock (1 min, puis 5 min...). Le dernier bout (plus court
    que les passe-temps restants) : le plus petit passe-temps qui le couvre, sinon le plus long qui reste.
    max_n : au plus tant de passe-temps pour ce blocage (le temps de les envoyer entre deux arrivees, ~0,27 s chacun) : sinon les
    plus petits sont laisses de cote pour cette fois (ex. 3 h en "faibles" : 36 x 5 min plutot que 180 x 1 min)."""
    if restant <= 0 or not durees:
        return []
    if max_n:
        essais = []
        for i in range(len(durees)):
            garde = dict(sorted(durees.items(), key=lambda x: x[1])[i:])
            essai = plan_passes(restant, garde, ordre, stock)
            if essai and len(essai) <= max_n:
                return essai
            if essai:
                essais.append(essai)
        return min(essais, key=len) if essais else []
    stock = stock or {}
    reste = {c: stock.get(c) for c in durees}            # None = stock inconnu
    plan, r = [], int(restant)
    dispo = [durees[c] for c in durees if reste[c] is None or reste[c] > 0]
    petit = min(dispo) if dispo else 0
    for c in sorted(durees, key=durees.get, reverse=ordre != "faibles"):
        n = r // durees[c]
        if reste[c] is not None:
            n = min(n, max(reste[c], 0))
        # un de plus s'il finit le blocage en gachant moins que le plus petit passe-temps (3 h - 25 s -> 3 x 1 h, pas
        # 2 x 1 h + 30 min + 3 x 10 min)
        if r - n * durees[c] > 0 and (n + 1) * durees[c] - r < petit and (reste[c] is None or reste[c] > n):
            n += 1
        if reste[c] is not None:
            reste[c] -= n
        plan += [c] * n
        r -= n * durees[c]
    while r > 0:
        ok = [c for c in durees if reste[c] is None or reste[c] > 0]
        if not ok:
            break
        assez = [c for c in ok if durees[c] >= r]
        c = min(assez, key=durees.get) if assez else max(ok, key=durees.get)
        plan.append(c)
        r -= durees[c]
        if reste[c] is not None:
            reste[c] -= 1
    return plan


def texte_passes(liste):
    return ", ".join(NOMS_PASSES[c] for c in sorted(liste, key=PASSES.get, reverse=True))


def texte_utilises(compte):
    return ", ".join("%d x %s" % (n, NOMS_PASSES[c]) for c, n in sorted(compte.items(), key=lambda x: -PASSES[x[0]]) if n) or "aucun"


def resume_config(cfg, max_v=None):
    kid = cfg["kid"]
    niv, v = objectif(kid, cfg.get("niveau_vise", NIVEAU_VISE), max_v)
    return ["tour %s (%d,%d), montee jusqu'au niveau %d (%s victoires)" % (ROYAUMES[kid], cfg["x"], cfg["y"], niv, v if v is not None else "?"),
            "commandants dedies : %s (ils ne servent qu'ici)"
            % ";".join(str(p) for p in cfg["commandants"]),
            "salves : tous les commandants revenus partent a 4,2 s d'ecart ; blocage saute a chaque combat avec %s, %s (jamais de rubis)"
            % (texte_passes(cfg["passes"]), "les plus petits d'abord" if cfg.get("ordre_passes") == "faibles" else "les plus longs d'abord"),
            "armee : reglages du module tours pour ce royaume, calculee sur le vrai niveau de la tour"]


class ModuleMontee(tours.ModuleTours):
    NOM_MODULE = "MONTEE"
    NOM_CIBLE = "tour"
    TYPE_CIBLE = 2               # type d'objet de la carte de la cible ([2,x,y,...] = tour) ; le module nomades le change (15/11)
    TYPES_CIBLES = ()            # 04/12 : une seule cible, choisie par le joueur : une attaque a la main ne la retire pas
    LA_CIBLE = "la tour"
    NOM_PAUSE = "la montee"
    COUR_DU_MODULE_TOURS = True  # cour remplie selon la case de la page Tours (30/11) ; les evenements ont leur propre reglage

    def __init__(self, jeu, cfg, sources, effets=None, max_v=None, **kw):
        kw.setdefault("journal", os.path.join(tours.DOSSIER_CAPTURES, "journal_montee.txt"))
        super().__init__(jeu, cfg, sources, effets, **kw)
        self.kid, self.x, self.y = cfg["kid"], cfg["x"], cfg["y"]
        self.cle = (self.kid, self.x, self.y)
        self.max_v = max_v
        self.niveau_vise, self.cible_v = objectif(self.kid, cfg.get("niveau_vise", NIVEAU_VISE), max_v)
        self.etat_tour = None        # (victoires, blocage, instant de lecture) : dernier etat connu de la tour
        self.v_combat = None         # victoires apres le dernier combat traite
        self.vol = []                # attaques en route : {"pos", "lid", "arrivee", "tt"}
        self.combats = []            # combats de nos armees pas encore traites : {"lid", "pos", "v", "T", "t"}
        self.salve = None            # None, ou {"lances": n, "debut": t, "fermee": bool}
        self.derniere_arrivee = float("-inf")
        self.espacement = ESPACEMENT
        self.tt = {}                 # commandant -> trajet aller observe (s)
        self.stock = {}              # passe-temps -> stock (message sce du jeu)
        self.passes_ecartes = {}     # 26/12 : passe-temps refuse -> pas reessaye avant cet instant (le stock, lui, vient du jeu)
        self.sauts_rates = 0         # sauts de suite arretes par des refus
        self.sauts_prevus = 0        # 31/12 : passe-temps qu'il faudra pour le plus long blocage prevu (voir _ecart)
        self.blocage_vu = 0          # 31/12 : plus long blocage vu apres un combat (s) : ce que coutera l'attaque suivante
        self.utilises = {c: 0 for c in PASSES}
        self.victoires_gagnees = 0
        self.pertes = self.sans_hausse = self.refus_de_suite = 0
        self.pause_jusqua = float("-inf")
        self.raison_pause = ""
        self.fini = False
        self.cats_vus = set()
        self.nb_combats = 0
        self._reprendre_vol()
        self._ecouteur = isinstance(getattr(jeu, "ecouteurs", None), list)
        if self._ecouteur:
            jeu.ecouteurs.append(self._ecouter)

    # ------------------------------------------------------------------ attaques en route : gardees apres une relance (29/12)
    def _etat_en_plus(self):
        """Avant : oubliees apres une coupure, le bot renvoyait autant d'attaques et depassait le niveau (ou la rage) voulu."""
        return {"cible": list(self._cle_vol()), "vol": [dict(a) for a in getattr(self, "vol", [])]}

    def _cle_vol(self):
        return self.cle

    def _reprendre_vol(self):
        """Celles deja arrivees sont dans l'etat de la cible, relu au demarrage."""
        d, t = self._etat_lu or {}, self.horloge()
        if d.get("cible") != list(self._cle_vol()):
            return
        for a in d.get("vol") or []:
            try:
                a = dict(a, pos=int(a["pos"]), lid=int(a["lid"]), arrivee=float(a["arrivee"]), tt=float(a["tt"]))
            except (TypeError, ValueError, KeyError):
                continue
            if a["arrivee"] > t:
                self.vol.append(a)
                self.derniere_arrivee = max(self.derniere_arrivee, a["arrivee"])

    def _combats_deja_lus(self):
        """L'etat de la cible vient d'etre lu : les combats annonces avant y sont deja comptes."""
        self.combats.clear()

    def en_vol(self):
        t = self.horloge()
        return super().en_vol() | {a["pos"] for a in self.vol if a["arrivee"] > t + 5}

    def verifier_en_route(self, armees, complete=False):
        """Au lancement : les attaques en route vers la cible, d'apres le jeu (annulees, ou jamais notees par le bot)."""
        t = self.horloge()
        for p in sorted(set(self.cfg.get("commandants", []))):
            ms = armees.get(p, [])
            ici = next((m for m in ms if m["d"] != 1 and m["reste"] > 0 and m["ta"][1:3] == [self.x, self.y]
                        and m["kid"] in (None, self.kid)), None)
            a = next((a for a in self.vol if a["pos"] == p), None)
            if ici is None:
                if a is not None and (ms or complete):
                    self.vol.remove(a)
                continue
            if a is None:
                a = {"pos": p, "lid": ici.get("lid"), "tt": ici["reste"], "tt_connu": False}
                self.vol.append(a)
            a["arrivee"] = t + ici["reste"]
        self.derniere_arrivee = max([a["arrivee"] for a in self.vol], default=float("-inf"))
        if self.vol:
            self._noter("   %d attaque(s) deja en route vers %s : comptees." % (len(self.vol), self.LA_CIBLE))
        return super().verifier_en_route(armees, complete)

    # ------------------------------------------------------------------ etat de la tour (messages du jeu)
    def _ecouter(self, msg):
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
        except (TypeError, IndexError):
            return
        if code != 0 or not isinstance(payload, str):
            return
        if cmd == "sce":
            d = T.json_ou_none(payload)
            for e in d if isinstance(d, list) else []:
                if isinstance(e, list) and len(e) == 2 and e[0] in PASSES and entier(e[1]) is not None:
                    self.stock[e[0]] = e[1]
                    if e[1] > 0:
                        self.passes_ecartes.pop(e[0], None)
            return
        marque = "[%d,%d,%d," % (self.TYPE_CIBLE, self.x, self.y)
        if marque not in payload.replace(" ", ""):
            return
        d = T.json_ou_none(payload)
        if not isinstance(d, dict):
            return
        if cmd == "cat":
            self._combat(d)
        elif cmd in ("gaa", "msd", "adi"):
            if "KID" in d and d["KID"] != self.kid:
                return
            ai = d.get("AI") if cmd != "adi" else (d.get("gaa") or {}).get("AI")
            entrees = [ai] if isinstance(ai, list) and ai and not isinstance(ai[0], list) else ai if isinstance(ai, list) else []
            for e in entrees:
                if self._est_la_tour(e):
                    self._noter_entree(e)

    def _noter_entree(self, e):
        """Entree de carte de la cible ([type,x,y,-1,victoires,blocage,...]) -> son etat."""
        self._noter_etat(e[4], e[5])

    def _est_la_tour(self, e):
        return (isinstance(e, list) and len(e) >= 6 and e[0] == 2 and e[1] == self.x and e[2] == self.y
                and (len(e) < 7 or e[6] == self.kid) and entier(e[4]) is not None and isinstance(e[5], (int, float)))

    def _noter_etat(self, v, blocage):
        self.etat_tour = (v, blocage, self.horloge())

    def _combat(self, d):
        """Message cat : une de nos armees est arrivee sur la tour ; SA = la tour apres le combat, M.TT = duree du retour."""
        m = (d.get("A") or {}).get("M") or {}
        sa = m.get("SA") or []
        if not self._est_la_tour(sa) or m.get("D") != 1 or m.get("KID", self.kid) != self.kid:
            return
        mid = m.get("MID")
        if mid in self.cats_vus:
            return
        self.cats_vus.add(mid)
        t = self.horloge()
        self._noter_entree(sa)
        lid = ((((d.get("A") or {}).get("UM") or {}).get("L")) or {}).get("ID")
        if lid is not None:
            a = next((a for a in self.vol if a["lid"] == lid), None)   # None : armee envoyee a la main (pas par la montee)
        else:
            a = min(self.vol, key=lambda x: x["arrivee"]) if self.vol else None   # commandant inconnu : l'attaque la plus tot
        pos, connu = None, True
        if a is not None:
            self.vol.remove(a)
            pos, connu = a["pos"], a.get("tt_connu", True)
            tt = m.get("TT")
            if isinstance(tt, (int, float)):
                self.libre_a[pos] = t + tt + 1
        if sa[5] > 0:
            self.blocage_vu = max(self.blocage_vu, sa[5])
        self.combats.append({"lid": lid, "pos": pos, "v": sa[4], "T": sa[5], "t": t, "tt_connu": connu})

    def _retour(self, payload):
        """Routeur des messages cat (lanceur commun) : deja vus par l'ecouteur du jeu ; sans ecouteur (tests), lus ici."""
        if not self._ecouteur:
            self._ecouter(("cat", 0, payload))

    def _blocage(self):
        """Secondes de blocage restantes de la tour (<= 0 : attaquable), ou None si son etat n'est pas connu."""
        if self.etat_tour is None:
            return None
        v, b, lu = self.etat_tour
        return b - (self.horloge() - lu)

    def _victoires(self):
        return self.etat_tour[0] if self.etat_tour is not None else None

    def _attaques_utiles(self):
        """Departs encore utiles : victoires qui manquent pour le niveau vise, moins les attaques deja en route ou dont le combat
        n'est pas encore traite (chacune donne au plus 1 victoire). None si l'etat de la tour n'est pas connu. Jamais d'attaque
        en trop : sinon une salve de 17 lancee a 3 victoires du but faisait depasser le niveau vise (14/11)."""
        vs = [v for v in (self.v_combat, self._victoires()) if isinstance(v, int)]
        if not vs:
            return None
        return self.cible_v - max(vs) - len(self.vol) - len(self.combats)

    def texte_niveau(self, v):
        n = niveau(self.kid, v)
        k = 1
        while niveau(self.kid, v + k) == n and k < 5000:
            k += 1
        return "niveau %d (%d victoires, encore %d pour le niveau %d)" % (n, v, k, n + 1)

    def progres(self):
        """Pour l'interface (bot_etat.json)."""
        v = self._victoires()
        return {"royaume": self.kid, "x": self.x, "y": self.y, "niveau": niveau(self.kid, v) if v is not None else None,
                "victoires": v, "niveau_vise": self.niveau_vise, "victoires_visees": self.cible_v, "en_route": len(self.vol),
                "attaques": self.nb_attaques, "passes": {c: n for c, n in self.utilises.items() if n}, "fini": self.fini,
                "pause": self.texte_preparation() or (self.raison_pause if self.horloge() < self.pause_jusqua else "")}

    def _texte_pause(self):
        return self.raison_pause if self.horloge() < self.pause_jusqua else super()._texte_pause()

    # ------------------------------------------------------------------ reservations
    def commandants_gardes(self):
        """Commandants que les AUTRES modules ne prennent pas : tous ceux de la montee, forteresses comprises (31/12)."""
        if self.fini or self.a_preparer:
            return set()
        return set(self.cfg["commandants"])

    # ---- 01/01 : les modules moins prioritaires laissent passer les departs (avant : une serie de 31 tours passait entre deux)
    EN_CONTINU = False                    # Daimyo : pas de salves, chaque commandant rentre repart tout de suite
    _du = None                            # (attaques envoyees, instant) du depart du, pas encore parti

    def _retour_suivant(self, t):
        """Secondes avant le retour du prochain commandant, ou None."""
        interdits = self._reserves()
        retours = [self.libre_a.get(p, 0) for p in self.cfg["commandants"] if p not in self.absents and p not in interdits]
        return max(0.1, min(retours) - t + 0.1) if retours else None

    def _trajet_prevu(self, pos):
        # trajet d'un commandant pas encore parti : estimation prudente (le plus court deja vu - 10 %) ; avec le plus long, un
        # commandant plus rapide arrivait 1 s apres le precedent, pendant le saut du blocage (14/11, commandants 19 et 27)
        return self.tt.get(pos) or (min(self.tt.values()) * 0.9 if self.tt else None)

    def _prochain_pos(self, cands, t, ecart):
        # d'abord un commandant jamais parti (creneau prudent, une seule fois par lancement du bot) : sinon les commandants deja
        # connus, toujours revenus a temps, lui prenaient chaque creneau et il ne partait jamais
        pos = min(cands, key=lambda p: (p in self.tt, cands.index(p)))
        if self.EN_CONTINU and self._decalage(t, pos, ecart) > 0:
            # il attend son creneau : un commandant connu qui arrive avant la derniere attaque en route part d'ici la, sans le retarder
            pos = next((p for p in cands if p in self.tt and t + self.tt[p] < self.derniere_arrivee and self._decalage(t, p, ecart) <= 0), pos)
        return pos

    def _decalage(self, t, pos, ecart):
        """Secondes a attendre pour ne pas arriver trop pres d'une autre attaque. En continu, un trajet connu peut arriver entre deux autres."""
        tt = self._trajet_prevu(pos)
        if tt is None:
            return 0
        if not (self.EN_CONTINU and pos in self.tt):
            return max(0, self.derniere_arrivee + ecart - (t + tt))
        arrivee = t + tt
        for a in sorted([x["arrivee"] for x in self.vol] + [self.derniere_arrivee]):
            if abs(arrivee - a) < ecart:
                arrivee = a + ecart
        return arrivee - (t + tt)

    def prochain_depart_salve(self):
        """Secondes avant le prochain depart (Partage.salves), ou None. En salves, un module moins prioritaire garde un envoi sur deux."""
        t = self.horloge()
        reste = None
        if not (self.fini or self.a_preparer or self.simulation or t < self.pause_jusqua or self._envoi_en_pause() or self.partage.limite_atteinte()
                or self.partage.en_pause(self.NOM_MODULE) or self.kid in (getattr(self.partage, "royaumes_bloques", None) or ())):
            reste = self._reste_avant_depart(t)
        if reste is None or any(self.partage.urgent(nom) for nom in list(self.partage.urgences) if nom != self.NOM_MODULE):
            self._du = None
            return None
        if reste > 0.5:
            self._du = None
        elif self._du is None or self._du[0] != self.nb_attaques:
            self._du = (self.nb_attaques, t)
        elif t - self._du[1] > DEPART_BLOQUE:
            return None
        return reste

    def _reste_avant_depart(self, t):
        utiles = self._attaques_utiles()
        if utiles is not None and utiles <= 0:
            return None
        en_route = self.vol or self.combats
        if en_route and not self.EN_CONTINU and (self.salve is None or self.salve.get("fermee")):
            return None                           # salve partie : on attend les arrivees
        if not self.EN_CONTINU and self.partage.dernier_envoi == self._mon_envoi:
            return None                           # la derniere attaque etait la sienne : un autre module peut en envoyer une
        b = self._blocage() or 0
        if b > self._tolerance(t) and not self._sauter_utile(t):
            return None                           # camp bloque et pas de passe-temps pour l'ouvrir
        libres = self._libres()
        if not libres:
            return self._retour_suivant(t)
        if not self._passes_suffisent():
            return None
        return max(0.0, self.dernier_envoi + tours.DELAI_MIN_ATTAQUES - t, self._decalage(t, self._prochain_pos(libres, t, self._ecart()), self._ecart()))

    _mon_envoi = None                     # instant de sa derniere attaque

    def _autre_urgent(self):
        return (any(self.partage.urgent(nom) for nom in list(self.partage.urgences) if nom != self.NOM_MODULE)
                or self.partage.place_a_laisser(self.NOM_MODULE, self.horloge(), tous=True))      # 27/12 : forteresse qui s'ouvre

    def _prochaine_arrivee(self, t):
        a = [x["arrivee"] for x in self.vol if x["arrivee"] > t]
        return min(a) if a else None

    def _tolerance(self, t):
        p = self._prochaine_arrivee(t)
        return TOLERANCE if p is None else max(0.0, min(TOLERANCE, p - t - MARGE_ARRIVEE))

    def _candidats(self):
        """Salve ouverte : commandants de la montee libres et pas gardes par un autre module (ceux qui reviennent pendant la
        salve la rejoignent)."""
        if self.salve is None or self.salve.get("fermee"):
            return []
        return self._libres()

    # ---- 31/12 : une attaque qui en suit une autre arrive sur une cible bloquee : sans assez de passe-temps, elle serait perdue
    def _blocages_prevus(self, n):
        """Blocages (s) laisses par les `n` attaques deja en route ; longueur pas encore connue : 1 s (il faut au moins un passe-temps)."""
        return [self.blocage_vu or 1] * n

    def _passes_suffisent(self):
        """Le stock du jeu couvre-t-il les blocages de toutes les attaques deja en route ? Stock pas donne par le jeu : oui."""
        self.sauts_prevus = 0
        blocages = self._blocages_prevus(len(self.vol) + len(self.combats))
        if not any(b > 0 for b in blocages):
            return True
        tours.stock_passes(self.jeu, self.stock, PASSES)
        t = self.horloge()
        durees = {c: PASSES[c] for c in self.cfg["passes"] if c in PASSES and self.passes_ecartes.get(c, 0) <= t}
        reste = {c: self.stock[c] for c in durees if c in self.stock}
        for b in blocages:
            if b <= 0:
                continue
            plan = plan_passes(b, durees, self.cfg.get("ordre_passes", "forts"), reste, PASSES_PAR_BLOCAGE)
            if sum(PASSES[c] for c in plan) < b:
                return False
            self.sauts_prevus = max(self.sauts_prevus, len(plan))
            for c in plan:
                if c in reste:
                    reste[c] -= 1
        return True

    def _ecart(self):
        """Secondes entre deux arrivees : assez pour envoyer tous les passe-temps du blocage (~0,27 s chacun ; ex. 90 x 1 min)."""
        return max(self.espacement, 0.3 * self.sauts_prevus + 2.4)

    sauts_pause = float("-inf")          # pause due aux passe-temps eux-memes (plus en stock, refuses)

    def _sauter_utile(self, t):
        b = self._blocage()
        return (b is not None and b > self._tolerance(t) and t >= self.sauts_pause
                and (t >= self.pause_jusqua or bool(self.vol))         # 01/01 : en pause, les attaques deja en route ne sont pas perdues
                and (bool(self.vol) or bool(self._candidats()) or (self.salve is None and bool(self._libres()))))

    def urgence(self):
        """Combat imminent ou a traiter, blocage a sauter avant la prochaine arrivee : les autres modules (sauf la defense) laissent
        la place quelques secondes. Les DEPARTS de la salve ne sont pas une urgence (14/11) : sinon, salve continue avec beaucoup de
        commandants, le module tours ne repartait jamais avec ses propres commandants ; il passe entre deux departs."""
        if self.fini or self.a_preparer:
            return False
        t = self.horloge()
        if self.combats or any(a["arrivee"] - 1.0 <= t <= a["arrivee"] + ATTENTE_COMBAT for a in self.vol):
            return True
        return bool(self.vol) and self._sauter_utile(t)

    # ------------------------------------------------------------------ demarrage
    async def _lire_tour(self):
        """Relit la tour sur la carte (zone de 13 x 13 qui commence a la tour) -> entree de la tour ou None."""
        for essai in range(2):
            await self._vider()
            await self.jeu.envoyer("gaa", {"KID": self.kid, "AX1": self.x, "AY1": self.y, "AX2": self.x + 12, "AY2": self.y + 12})
            rep = await self.jeu.attendre("gaa", 10 if essai == 0 else 6)
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            if isinstance(d, dict) and d.get("KID", self.kid) == self.kid and isinstance(d.get("AI"), list):
                for e in d["AI"]:
                    if isinstance(e, list) and len(e) >= 3 and e[1] == self.x and e[2] == self.y:
                        if self._est_la_tour(e):
                            self._noter_entree(e)
                        return e
                return None
        return False

    async def preparer(self):
        """Verifie la tour (c'est bien une tour, sur ce royaume) et affiche ou elle en est."""
        e = await self._lire_tour()
        nom = "%s (%d,%d)" % (ROYAUMES[self.kid], self.x, self.y)
        if e is False:
            raise tours.PasDeReponse("le jeu ne donne pas la carte autour de la tour %s" % nom)
        if e is None or not self._est_la_tour(e):
            raise ArretModule("ERREUR DE REGLAGE : il n'y a pas de tour en %s (%s). Corrige les coordonnees dans l'interface "
                              "(page Tours lev max)." % (nom, "rien a cet endroit" if e is None else "autre chose : type %s" % e[0]))
        if e[3] != -1:
            raise ArretModule("ERREUR DE REGLAGE : la tour %s appartient a un joueur." % nom)
        v = e[4]
        self.v_combat = v
        self._combats_deja_lus()
        self.partage.cibles_gardees = set(getattr(self.partage, "cibles_gardees", set())) | {self.cle}
        self._noter("TOUR %s : %s ; objectif niveau %d (%d victoires, encore %d)." % (
            nom, self.texte_niveau(v), self.niveau_vise, self.cible_v, max(0, self.cible_v - v)))
        if self.max_v is not None and self.niveau_vise < self.cfg.get("niveau_vise", NIVEAU_VISE):
            self._noter("   (niveau %d demande : le dernier niveau d'une tour %s est %d dans les donnees du jeu)"
                        % (self.cfg.get("niveau_vise", NIVEAU_VISE), DU_MONDE[self.kid], self.niveau_vise))
        if v >= self.cible_v:
            self._terminer("la tour est deja au niveau %d" % niveau(self.kid, v))

    def _terminer(self, raison):
        self.fini = True
        getattr(self.partage, "cibles_gardees", set()).discard(self.cle)
        self._noter("TOUR AU NIVEAU VISE : %s. Montee terminee (%d victoire(s) gagnee(s), passe-temps utilises : %s) ; les "
                    "commandants %s sont rendus aux autres modules." % (raison, self.victoires_gagnees, texte_utilises(self.utilises),
                                                                       ";".join(str(p) for p in self.cfg["commandants"])))
        raise ArretModule("TOUR AU NIVEAU VISE (%s) : le module Tours lev max s'arrete (les autres modules continuent). Pour une "
                          "autre tour, change ses coordonnees dans la page Tours lev max." % raison)

    def _pause(self, secondes, raison):
        self.pause_jusqua = self.horloge() + secondes
        self.raison_pause = raison
        self._noter("   PAUSE de %s pendant %s : %s" % (self.NOM_PAUSE, duree(secondes), raison))

    # ------------------------------------------------------------------ un passage
    async def cycle(self):
        try:
            if self.a_preparer:                   # 26/12 : le jeu n'avait pas repondu au demarrage
                await self._absorber()
                attente = self.preparer_a - self.horloge()
                if attente <= 0:
                    attente = await tours.preparer_ou_attendre(self)
                if attente is not None:
                    return attente
            return await self._passage()
        except ArretModule:                       # 26/12 : seulement un vrai arret ; un passage interrompu (Chrome lent, defense qui
            self.fini = True                      # passe d'abord, erreur) garde ses commandants et reprend au passage suivant
            getattr(self.partage, "cibles_gardees", set()).discard(self.cle)
            raise

    async def _passage(self):
        await self._absorber()
        self._traiter_combats()
        t = self.horloge()
        if self._sauter_utile(t):
            await self._sauter()
        self._sans_nouvelles()
        attente = await self._lancer()
        return self._reveil(attente)

    def _traiter_combats(self):
        while self.combats:
            c = self.combats.pop(0)
            self.nb_combats += 1
            avant = self.v_combat if self.v_combat is not None else c["v"]
            gagne = c["v"] - avant
            self.v_combat = max(avant, c["v"])
            qui = "commandant %d" % c["pos"] if c["pos"] is not None else "armee"
            if gagne > 0:
                self.victoires_gagnees += gagne
                self.pertes = self.sans_hausse = 0
                self._noter("COMBAT (%s) : victoire -> tour %s ; blocage %s." % (qui, self.texte_niveau(c["v"]), duree(max(0, c["T"]))))
            elif c["T"] <= 0:
                self.pertes += 1
                self._noter("COMBAT (%s) : DEFAITE, la tour n'a pas ete prise (%d de suite)." % (qui, self.pertes))
                if self.pertes >= PERTES_MAX:
                    self.pertes = 0
                    self._pause(PAUSE_PROBLEME, "%d defaites de suite : l'armee est trop faible pour cette tour ? Regarde les "
                                                "reglages de l'armee %s dans le module tours." % (PERTES_MAX, DU_MONDE[self.kid]))
            else:
                self.sans_hausse += 1
                if c.get("tt_connu", True):
                    avant_e = self.espacement
                    self.espacement = min(ESPACEMENT_MAX, self.espacement + 2)
                    suite = "Les arrivees seront espacees de %.1f s%s." % (self.espacement, "" if self.espacement > avant_e else " (deja au maximum)")
                else:
                    suite = "C'etait le 1er depart de ce commandant (trajet pas encore connu) : son vrai trajet est retenu."
                self._noter("COMBAT (%s) : aucune victoire comptee alors que la tour est bloquee (%s) : attaque arrivee pendant le "
                            "blocage. %s" % (qui, duree(c["T"]), suite))
                if self.sans_hausse >= SANS_HAUSSE_MAX:
                    self._terminer("%d combats de suite sans victoire comptee : la tour ne monte plus (niveau maximum ?)" % SANS_HAUSSE_MAX)
            if self.v_combat >= self.cible_v:
                self._terminer("la tour est au %s" % self.texte_niveau(self.v_combat).split(" (")[0])
        self._sauver_etat()

    def _sans_nouvelles(self):
        """Attaque arrivee depuis plus de 15 s sans message de combat : on ne l'attend plus (son commandant revient selon
        l'estimation) ; la tour sera relue au prochain depart."""
        t = self.horloge()
        for a in [a for a in self.vol if a["arrivee"] + ATTENTE_COMBAT < t]:
            self.vol.remove(a)
            self.etat_tour = None
            self._noter("   commandant %d : pas de nouvelles du combat %s apres son arrivee prevue ; %s sera relu%s."
                        % (a["pos"], duree(ATTENTE_COMBAT), self.LA_CIBLE, "e" if self.LA_CIBLE.startswith("la ") else ""))

    # ------------------------------------------------------------------ sauter le blocage
    async def _demander_msd(self, code):
        await self._vider()
        await self.jeu.envoyer("msd", {"X": self.x, "Y": self.y, "MID": -1, "NID": -1, "MST": code, "KID": str(self.kid)})
        return await self.jeu.attendre("msd", 5)

    async def _sauter(self):
        """Passe-temps sur le blocage de la tour (les plus longs ou les plus petits d'abord, reglage ordre_passes), jusqu'a ce
        qu'elle soit attaquable a temps pour la prochaine arrivee."""
        ordre = self.cfg.get("ordre_passes", "forts")
        tours.stock_passes(self.jeu, self.stock, PASSES)
        utilises, debut = [], self.horloge()
        self.passes_ecartes = {c: fin for c, fin in self.passes_ecartes.items() if fin > debut}
        dispo = {c: PASSES[c] for c in self.cfg["passes"] if c in PASSES and c not in self.passes_ecartes and self.stock.get(c, 1) > 0}
        b0 = self._blocage()
        for _ in range(SAUTS_MAX):
            t = self.horloge()
            b, tol = self._blocage(), self._tolerance(t)
            if b is None or b <= tol:
                break
            if b > BLOCAGE_MAX:
                self._pause(300, "blocage anormal de %s (%s) : pas de passe-temps." % (self.LA_CIBLE, duree(b)))
                self.sauts_pause = self.pause_jusqua
                break
            if self.simulation:
                self._noter("[SIMULATION] blocage de %s : les passe-temps %s seraient utilises."
                            % (duree(b), texte_utilises({c: n for c, n in Counter(plan_passes(b - tol, dispo, ordre, self.stock, PASSES_PAR_BLOCAGE)).items()})))
                self._noter_etat(self._victoires(), 0)
                return
            dispo = {c: v for c, v in dispo.items() if self.stock.get(c, 1) > 0}     # stock vu a 0 (message sce) : pas d'essai
            plan = plan_passes(b - tol, dispo, ordre, self.stock, PASSES_PAR_BLOCAGE)
            if not plan and any(self.stock.get(c, 1) > 0 for c in self.passes_ecartes):
                # 26/12 : il en reste, mais le jeu vient de les refuser (ou n'a pas repondu) : cible relue, nouvel essai bientot
                self.passes_ecartes.clear()
                self.sauts_rates += 1
                pause = PAUSE_PASSES if self.sauts_rates < 3 else PAUSE_PROBLEME
                await self._lire_tour()
                if (self._blocage() or 0) <= self._tolerance(self.horloge()):
                    break                         # plus bloquee : c'est pour ca que le jeu refusait
                self._pause(pause, "passe-temps refuses par le jeu alors qu'il t'en reste ; nouvel essai ensuite.")
                self.sauts_pause = self.pause_jusqua
                break
            if not plan:
                self._pause(PAUSE_PROBLEME, "plus aucun des passe-temps choisis (%s) en stock : encore %s de blocage sur %s."
                            % (texte_passes(self.cfg["passes"]), duree(b), self.LA_CIBLE))
                self.sauts_pause = self.pause_jusqua
                break
            code = plan[0]
            avant = self.stock.get(code)
            rep = await self._demander_msd(code)
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            ai = d.get("AI") if isinstance(d, dict) else None
            if not self._est_la_tour(ai):
                vide = bool(rep) and rep[1] == tours.CODE_PLUS_DE_PASSE
                if vide:
                    tours.noter_passe_vide(self.jeu, self.stock, code)
                else:
                    self.passes_ecartes[code] = self.horloge() + PAUSE_PROBLEME
                dispo.pop(code, None)
                self._noter("   passe-temps %s refuse par le jeu (%s)%s%s."
                            % (NOMS_PASSES[code], "code %s" % rep[1] if rep else "pas de reponse", " : plus en stock" if vide else
                               "", ", on complete avec les autres" if dispo else ""))
                continue
            self._noter_entree(ai)
            if avant is not None and self.stock.get(code) == avant:      # 31/12 : le jeu n'a pas encore redonne le stock : un de moins
                self.stock[code] = avant - 1
                if isinstance(getattr(self.jeu, "monnaies", None), dict) and self.jeu.monnaies.get(code) == avant:
                    self.jeu.monnaies[code] = avant - 1
            utilises.append(code)
            self.sauts_rates = 0
            self.utilises[code] += 1
        if utilises:
            b = self._blocage()
            stock = ", ".join("%s : %d" % (NOMS_PASSES[c], self.stock[c]) for c in sorted(set(utilises), key=lambda c: -PASSES[c]) if c in self.stock)
            self._noter("   blocage de %s saute : %s en %.1f s -> %s%s." % (
                duree(b0 or 0), texte_utilises({c: utilises.count(c) for c in set(utilises)}), self.horloge() - debut,
                "%s attaquable" % self.NOM_CIBLE if b is not None and b <= 0 else "encore %s (avant la prochaine arrivee)" % duree(b),
                " (stock : %s)" % stock if stock else ""))

    # ------------------------------------------------------------------ salves
    async def _lancer(self):
        """Une attaque de la salve en cours (ou le debut d'une salve) -> secondes avant de reessayer, ou None."""
        t = self.horloge()
        if t < self.pause_jusqua:
            return min(self.pause_jusqua - t, 30)
        if self._envoi_en_pause():                   # 26/12 : pas de quoi payer, ou refus passager du jeu
            return max(0.5, min(5, self.pause_envoi - t))
        if self.kid in (getattr(self.partage, "royaumes_bloques", None) or ()):
            self._attente_msg("defense", "En attente : chateau %s attaque (module defense), pas de nouvelle attaque." % DU_MONDE[self.kid])
            return 5
        utiles = self._attaques_utiles()
        if utiles is not None and utiles <= 0:
            if not self.vol and not self.combats:   # rien en route et plus rien a gagner : la tour est au niveau vise
                self._terminer(self._raison_fin(utiles))
            if self.salve is not None and not self.salve.get("fermee"):
                self.salve["fermee"] = True       # assez d'attaques en route pour le niveau vise : plus aucun depart
                self._noter("   salve envoyee (%d attaque(s)) : %s, plus aucun depart." % (self.salve["lances"], self._texte_assez()))
            return None
        if self.partage.limite_atteinte():           # 23/12 : limite d'attaques du jour ; les combats deja partis sont traites
            if self.salve is not None:
                self.salve["fermee"] = True
            if self.vol or self.combats:
                return None
            self.salve = None
            return tours.ATTENTE_LIMITE
        if self.EN_CONTINU and self.salve is not None and not self.salve.get("fermee") and not self._candidats():
            if self.vol or self.combats:
                return self._retour_suivant(t)    # le prochain rentre repart tout de suite
            self.salve = None
        if self.salve is not None and not self.salve.get("fermee") and not self._candidats():
            interdits = self._reserves()
            retours = [self.libre_a.get(p, 0) for p in self.cfg["commandants"]
                       if p not in self.absents and p not in interdits and self.libre_a.get(p, 0) > t]
            if retours and min(retours) - t <= FENETRE_RETOUR:
                return min(retours) - t + 0.1     # un commandant revient tout de suite : il rejoint la salve
            self.salve["fermee"] = True
            if self.salve["lances"]:
                self._noter("   salve envoyee (%d attaque(s)) : la suivante partira quand la derniere sera arrivee." % self.salve["lances"])
        if self.salve is not None and self.salve.get("fermee"):
            if not self.vol and not self.combats:
                self.salve = None                 # derniere attaque arrivee : la salve est finie
            else:
                return None                       # on attend les arrivees (les commandants revenus attendent la salve suivante)
        if self.salve is None:
            if (self.vol or self.combats) and not self.EN_CONTINU:
                return None
            libres = self._libres()
            if not libres:
                gardes = sorted(p for p in self._reserves() if p in self.cfg["commandants"] and p not in self.absents and self.libre_a.get(p, 0) <= t)
                if gardes:
                    self._attente_msg("gardes", "En attente : commandant(s) %s gardes par un autre module (reservation)." % ";".join(map(str, gardes)))
                    return 5
                retours = [self.libre_a.get(p, 0) for p in self.cfg["commandants"] if p not in self.absents]
                if not retours:
                    raise ArretModule("aucun des commandants de la montee n'existe dans ta liste.")
                return max(1.0, min(min(retours) - t, 30))
            if (self.echelles.get(self.kid) or tours.ECHELLES_SEUIL) < tours.ECHELLES_SEUIL:
                await self._acheter_echelles([self.kid])   # entre deux salves seulement (jamais pendant les combats)
                t = self.horloge()
            self.salve = {"lances": 0, "debut": t, "fermee": False}
            utiles = self._attaques_utiles()
            if self.EN_CONTINU:
                self._attente_msg("continu", "DEPARTS : commandants %s vers %s, a la suite, puis chacun des son retour."
                                  % (";".join(map(str, self.cfg["commandants"])), self._nom_cible(article=True)), redire=10 ** 9)
            else:
                self._noter("SALVE : %d commandant(s) pret(s) (%s) vers %s%s." % (
                len(libres), ";".join(map(str, libres)), self._nom_cible(article=True),
                self._texte_reste(utiles) if utiles is not None and utiles < len(libres) else
                ", les autres la rejoignent a leur retour" if len(libres) < len(self.cfg["commandants"]) else ""))
        cands = self._candidats()
        if not cands:
            return None
        if self._autre_urgent():
            return 1                              # forteresse ou defense : elles passent d'abord
        reste = self.dernier_envoi + tours.DELAI_MIN_ATTAQUES - t
        if reste > 0:
            return reste
        assez, ecart = self._passes_suffisent(), self._ecart()
        pos = self._prochain_pos(cands, t, ecart)
        decale = self._decalage(t, pos, ecart)
        if decale > 0:
            return decale                         # arrivee trop proche d'une autre : on decale
        b = self._blocage()
        if b is not None and b > 0:
            if b > self._tolerance(t):
                return 0.1                        # blocage a sauter d'abord (fait au passage suivant)
            return b + 0.3                        # presque fini : on attend plutot que gacher un passe-temps
        if not assez:
            self._attente_msg("passes-courts", "En attente : pas assez de passe-temps choisis (%s) pour une attaque de plus vers %s ; elle partira "
                              "apres le prochain combat." % (texte_passes(self.cfg["passes"]), self.LA_CIBLE), redire=3600)
            return None
        return await self._attaquer(pos)

    # ---- textes et regles propres a la cible (le module nomades les remplace)
    def _nom_cible(self, article=False):
        return "%stour %s (%d,%d)" % ("la " if article else "", ROYAUMES[self.kid], self.x, self.y)

    def _raison_fin(self, utiles):
        return "la tour est au %s" % self.texte_niveau(self.cible_v - utiles).split(" (")[0]

    def _texte_assez(self):
        return "assez d'attaques en route pour atteindre le niveau %d" % self.niveau_vise

    def _texte_reste(self, utiles):
        return " ; plus que %d victoire(s) pour le niveau %d : %d depart(s) seulement" % (utiles, self.niveau_vise, utiles)

    def _verifier_objectif(self, ai):
        """Juste avant un depart, avec l'etat relu de la cible : None = on peut partir, sinon secondes d'attente (ou arret)."""
        if isinstance(ai[4], int) and ai[4] >= self.cible_v and not self.vol:
            self._terminer("la tour est au %s" % self.texte_niveau(ai[4]).split(" (")[0])
        if isinstance(ai[4], int) and ai[4] + len(self.vol) >= self.cible_v:
            return 0.1                            # assez d'attaques en route pour le niveau vise : pas de depart en trop
        return None

    def _entree_cible(self, ai):
        return [2, self.x, self.y, -1, ai[4], ai[5], self.kid]

    async def _attaquer(self, pos):
        if self.partage.en_pause(self.NOM_MODULE):
            return 1                              # 04/12 : le joueur joue dans la fenetre du jeu (Khan : continue)
        kid, cx, cy = self.kid, self.sources[self.kid]["x"], self.sources[self.kid]["y"]
        nom = self._nom_cible()
        rep = await self._demander_infos(cx, cy, self.x, self.y, kid, set())
        if rep and rep[1] == CODE_PAS_PRETE:
            return 1                              # pas encore liberee par le jeu (juste apres un saut) : nouvel essai dans 1 s
        if not rep or rep[1] != 0:
            self.refus_de_suite += 1
            self._noter("   %s : le jeu ne donne pas ses infos d'attaque (%s)." % (nom, "code %s" % rep[1] if rep else "pas de reponse"))
            if self.refus_de_suite >= REFUS_MAX:
                self.refus_de_suite = 0
                self._pause(PAUSE_PROBLEME, "le jeu refuse les attaques sur %s %d fois de suite." % (self.LA_CIBLE, REFUS_MAX))
            return 5
        adi = T.json_ou_none(rep[2]) or {}
        ai = (adi.get("gaa") or {}).get("AI")
        if not self._est_la_tour(ai):
            raise ArretModule("ERREUR DE REGLAGE : %s n'est plus attaquable (%s)." % (nom, str(ai)[:60]))
        if not self._ecouteur:
            self._noter_entree(ai)
        # l'etat de la tour vu par l'ecouteur est le plus recent : un combat peut avoir eu lieu juste apres la reponse adi (14/11)
        if self.combats or (self._blocage() or 0) > 0 or ai[5] > 0:
            return 0.1                            # combat juste arrive / tour bloquee : le saut passe d'abord, le depart ensuite
        attente = self._verifier_objectif(ai)
        if attente is not None:
            return attente
        if isinstance((adi.get("gui") or {}).get("I"), list):
            self.echelles[kid] = combat.inventaire_depuis_adi(adi["gui"]["I"]).get(tours.ID_ECHELLE, 0)
        tour = self._entree_cible(ai)
        await self._assurer_niveau()                 # vagues permises et cour remplie : niveau du joueur (31/12 : evenements aussi)
        try:
            cra, info = self._construire(adi, pos, tour, kid, (cx, cy))
        except PlusDeSoldats as e:
            self._pause(tours.PAUSE_SANS_STOCK, "%s" % e)
            return 5
        except ValueError as e:
            self.absents.add(pos)
            self._noter("   %s : ce numero est ignore." % e)
            return 0.5
        for m in self._manques_a_dire(info, 2):
            self._noter("   ATTENTION : " + m)
        if self.simulation:
            self._noter("[SIMULATION] commandant %d (%s) -> %s niv %s : paquet NON envoye" % (pos, info["nom"], nom, info["niveau"]))
            self.libre_a[pos] = self.horloge() + 120
            self.nb_attaques += 1
            return 1
        reste = self.dernier_envoi + tours.DELAI_MIN_ATTAQUES - self.horloge()
        if reste > 0:
            await self.dormir(reste)
        await self._vider()
        if self.combats or (self._blocage() or 0) > 0:
            return 0.1                            # un combat a eu lieu pendant la preparation : saut d'abord (sinon refus du jeu)
        if self.partage.en_pause(self.NOM_MODULE) or self.partage.limite_atteinte():
            return 1                              # 04/12 : le joueur vient de se mettre a jouer : rien n'est envoye
        if self._pas_payable(cra, info):
            return 1
        await self.jeu.envoyer("cra", cra)
        self.dernier_envoi = self._mon_envoi = t = self.horloge()
        rep = await self.jeu.attendre("cra", 15)
        d = T.json_ou_none(rep[2]) if rep else None
        if rep and rep[1] == 0 and isinstance(d, dict) and "AAM" in d:
            m = d["AAM"].get("M") or {}
            tt = m.get("TT") if isinstance(m.get("TT"), (int, float)) else 60
            arrivee = t + tt - (m.get("PT") or 0)
            self.vol.append({"pos": pos, "lid": info["lid"], "arrivee": arrivee, "tt": tt, "tt_connu": pos in self.tt})
            self.tt[pos] = tt
            self.derniere_arrivee = max(self.derniere_arrivee, arrivee)
            self.libre_a[pos] = t + 2 * tt + 15          # borne de securite, remplacee par le vrai retour (message cat)
            self.royaume_du_commandant[pos] = kid
            self.partage.module_du_commandant[pos] = self.NOM_MODULE
            self.nb_attaques += 1
            self._attaque_partie()
            self.refus_de_suite = 0
            self.salve["lances"] += 1
            self._noter("ATTAQUE %d : commandant %d (%s) -> %s niv %s%s, %s%s, arrivee dans %s."
                        % (self.nb_attaques, pos, info["nom"], nom, info["niveau"], " (%d victoires)" % ai[4] if ai[4] >= 0 else "", tours.texte_vagues(info),
                           ", " + tours.texte_cour(info) if info.get("cour") else "", duree(tt)))
            self._sauver_etat()
            return 0
        if self.combats or (self._blocage() or 0) > 0:
            self._noter("   commandant %d : depart refuse, %s venait d'etre bloque%s par un combat ; il repart apres le saut."
                        % (pos, self.LA_CIBLE, "e" if self.LA_CIBLE.startswith("la ") else ""))
            return 0.1
        if rep and rep[1] == tours.CODE_TROP_DE_SOLDATS and self._refus_du_bonus(pos, info):
            return 0.1
        if rep and rep[1] == tours.CODE_TROP_DE_SOLDATS and self.COUR_DU_MODULE_TOURS and self._cour_refusee_par(pos, info):
            return 0.1                                    # cour refusee par le jeu : ce commandant repart tout de suite sans cour
        if rep and rep[1] == tours.CODE_COMMANDANT_PRIS:     # commandant deja utilise (parti en dehors du bot) : pas une erreur
            self.libre_a[pos] = self.horloge() + tours.COMMANDANT_PRIS
            self._noter("   commandant %d : le jeu dit qu'il est deja utilise (parti en dehors du bot ?) ; mis de cote %s."
                        % (pos, duree(tours.COMMANDANT_PRIS)))
            self._sauver_etat()
            return 1
        if self._refus_passager(rep, info, (kid, self.x, self.y)):
            return 1
        self.refus_de_suite += 1
        self.libre_a[pos] = self.horloge() + COMMANDANT_REFUSE
        self._noter("   REFUS : commandant %d -> %s : %s ; commandant mis de cote %s." % (
            pos, nom, "code %s, reponse %s" % (rep[1], rep[2][:120]) if rep else "attaque ignoree par le serveur (pas de reponse)",
            duree(COMMANDANT_REFUSE)))
        if self.refus_de_suite >= REFUS_MAX:
            self.refus_de_suite = 0
            self._pause(PAUSE_PROBLEME, "%d attaques refusees de suite par le jeu." % REFUS_MAX)
        self._sauver_etat()
        return 1

    def _reveil(self, attente):
        """Secondes avant le prochain passage : pret pile a chaque arrivee, attente courte pendant un combat attendu."""
        t = self.horloge()
        choix = [attente] if attente is not None else []
        for a in self.vol:
            if a["arrivee"] > t:
                choix.append(a["arrivee"] - t - 0.2)
            else:
                choix.append(0.3)                 # arrivee passee, combat pas encore vu : on relit vite
        if self.EN_CONTINU or self.salve is None and not self.vol:
            retours = [v for p, v in self.libre_a.items() if p in self.cfg["commandants"] and v > t]
            if retours:
                choix.append(min(retours) - t + 0.5)
        if not choix:
            choix.append(5)
        return max(0.1, min(min(choix), 30))


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "montee"          # "Tours lev max" dans l'interface
LANCEUR_ETIQUETTE = "LEVMAX"
LANCEUR_CLE = ModuleMontee.NOM_MODULE
LANCEUR_PRIORITE = -5          # apres la defense ; avant les forteresses seulement pour sauter le blocage au bon moment


def config_module(tout):
    """Reglages de la montee + armee du module tours pour ce royaume -> configuration du sous-module (ArretModule sinon)."""
    c = tout.get(RUBRIQUE) if isinstance(tout, dict) else None
    if not config_valide(c):
        raise ArretModule("Tours lev max : reglages invalides. Regle-les dans l'interface (page Tours lev max).")
    ct = tout.get("tours") if isinstance(tout.get("tours"), dict) else {}
    kid = c["kid"]
    regl = (ct.get("reglages") or {}).get(str(kid))
    if not tours.reglages_valides(regl):
        raise ArretModule("Tours lev max : l'armee %s n'est pas reglee dans le module tours (page Tours, royaume %s). "
                          "Regle-la (au besoin coche ce royaume, enregistre, puis decoche-le)." % (DU_MONDE[kid], ROYAUMES[kid]))
    cfg = {"commandants": list(c["commandants"]), "royaumes": [kid], "reglages": {str(kid): dict(regl)},
           "chateaux": tours.chateaux_module(ct, c), "vagues_base": ct.get("vagues_base", tours.NB_VAGUES_BASE),
           "avec_bonus": bool(ct.get("avec_bonus", False)), "niveau_min": 0, "achat_echelles": bool(ct.get("achat_echelles", False)),
           "remplir_cour": bool(ct.get("remplir_cour", False)),          # 30/11 : cour remplie (case de la page Tours)
           "kid": kid, "x": c["x"], "y": c["y"], "passes": list(c["passes"]), "niveau_vise": c.get("niveau_vise", NIVEAU_VISE),
           "ordre_passes": c.get("ordre_passes", "forts")}
    if "chateaux_manuels" in ct:
        cfg["chateaux_manuels"] = ct["chateaux_manuels"]
    return cfg


def lanceur_config(args, lire=None, sortie=print):
    cfg = config_module(tours.lire_config())
    if getattr(args, "avec_bonus", False):
        cfg["avec_bonus"] = True
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume_config(cfg):
        sortie("  - " + ligne)
    return cfg


def lanceur_ressources(cfg, sortie=print):
    return {"effets": tours.charger_effets(sortie),
            "fiches_outils": tours.charger_fiches_outils(sortie) if tours.royaumes_en_presets(cfg) else None,
            "unites": tours.charger_unites_presets(cfg, sortie),
            "max_victoires": max_victoires_par_royaume()}


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    sources = await tours.determiner_sources(jeu, cfg, sortie, lire, memoriser=False, page="Tours lev max")
    sortie("")
    sortie("CHATEAU DE DEPART : %s" % tours.lignes_sources(sources)[0])
    presets = None
    if tours.royaumes_en_presets(cfg):
        presets = await tours.lire_presets(jeu, sortie)
        tours.verifier_presets(cfg, presets)
        if not presets:
            raise ArretModule("Mode preselections : les preselections du compte ne sont pas chargees.")
    await tours.assurer_chevaux(jeu, cfg, sortie, lire, args.simulation, sources)
    module = ModuleMontee(jeu, cfg, sources, ressources["effets"], max_v=(ressources.get("max_victoires") or {}).get(cfg["kid"]),
                          sortie=sortie, lire=lire, simulation=args.simulation, confirmer=False, presets=presets,
                          fiches_outils=ressources["fiches_outils"], partage=partage)
    module.unites = ressources.get("unites")
    partage.reservations[ModuleMontee.NOM_MODULE] = module.commandants_gardes
    await tours.preparer_ou_attendre(module)
    return module
