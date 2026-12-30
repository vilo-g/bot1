#!/usr/bin/env python3
"""
chateaux_direct.py : page « Mes chateaux » (30/12) : soldats, ressources, production, cantos et armees en route, en direct.

Le bot garde ce qu'il recoit deja (Jeu.ecouteurs) :
  dcl {"CD":1}          : tous les chateaux du compte en un message (demande toutes les 5 min par Transferts et Materiaux). Par chateau : stocks,
                          gpa (production et consommation x 10, places MR..), AC = soldats et engins au chateau, TU = soldats dehors, HI = blesses.
                          Verifie le 30/12/2026 sur 6 chateaux : nourriture et hydromel manges par AC + TU = la consommation du jeu, exactement.
  gam, cra, cat, cds, mcm, mrm : armees en route ; gcl, jaa : nom et place des chateaux.
Une seule demande en plus est possible : dcl, si la page est ouverte (FICHIER_PAGE, touche par l'interface) et que rien n'est arrive depuis
FRAIS secondes. Page fermee : jamais.
Ecrit captures/chateaux_direct.json, lu par l'interface.
"""
import json
import os
import time

import tours

T = tours.T
FICHIER = os.path.join(tours.DOSSIER_CAPTURES, "chateaux_direct.json")
FICHIER_PAGE = os.path.join(tours.DOSSIER_CAPTURES, "page_chateaux.txt")
FICHIER_UNITES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unites.json")   # numero -> [nom, vignette, genre, niveau]
FRAIS = 300                 # s : releve plus vieux que ca et page ouverte -> une demande
PAGE_OUVERTE = 20           # s : la page se signale toutes les 5 s environ
CALME = 2.0                 # s sans rien a faire devant soi avant de demander
ECRIRE_TOUS_LES = 3
TRAJETS_MAX = 600
OUBLI = 15                  # s apres l'arrivee : le trajet n'est plus montre
# ressource -> (production, consommation, % de cette consommation) dans gpa, x 10
RESSOURCES = {"F": ("DF", "DFC", "FCR"), "MEAD": ("DMEAD", "DMEADC", "MEADCR"), "HONEY": ("DHONEY",), "BEEF": ("DBEEF", "DBEEFC", "BEEFCR"),
              "W": ("DW",), "S": ("DS",), "I": ("DI",), "C": ("DC",), "O": ("DO",), "G": ("DG",), "A": ("DA",)}
ATTAQUES = (0, 5, 11, 17, 18, 19, 20, 21, 30, 31, 32, 33, 34)      # champ T d'un mouvement : attaques (defense.py) ; 20 = attaque du Khan (pas une menace)
SOUTIEN = 1
JOUEURS = (1, 3, 4, 12, 22, 23)       # types de lieux qui appartiennent a un joueur
ECOUTES = ("dcl", "gam", "cra", "cat", "cds", "mcm", "mrm", "gcl", "jaa")


def _nombre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _paires(l):
    """[[numero, quantite], ...] sans les lignes illisibles ou vides."""
    return [[e[0], int(e[1])] for e in l if isinstance(e, list) and len(e) >= 2 and isinstance(e[0], int) and _nombre(e[1]) and e[1] > 0] \
        if isinstance(l, list) else []


def net(g, r):
    """Gain (ou perte) par heure d'une ressource, consommation des soldats retiree ; None : le jeu ne le donne pas."""
    v = [g.get(k) for k in RESSOURCES[r]]
    if not all(_nombre(x) for x in v):
        return None
    return round(v[0] / 10 - (v[1] / 10 * v[2] / 100 if len(v) > 1 else 0))


def lire_chateaux(payload, t):
    """Message dcl -> [{"id", "kid", "res": {ressource: [stock, place, gain par heure]}, "ici", "dehors", "blesses", "porte"}] ou None."""
    d = T.json_ou_none(payload)
    if not isinstance(d, dict) or not isinstance(d.get("C"), list):
        return None
    out = []
    for k in d["C"]:
        if not isinstance(k, dict) or not isinstance(k.get("KID"), int):
            continue
        for a in k.get("AI") or []:
            if not isinstance(a, dict) or not isinstance(a.get("AID"), int) or "AC" not in a:
                continue
            g = a.get("gpa") if isinstance(a.get("gpa"), dict) else {}
            res = {r: [int(a[r]), int(g["MR" + r]) if _nombre(g.get("MR" + r)) else 0, net(g, r)] for r in RESSOURCES if _nombre(a.get(r))}
            out.append({"id": a["AID"], "kid": k["KID"], "res": res, "ici": _paires(a["AC"]), "dehors": _paires(a.get("TU")),
                        "blesses": _paires(a.get("HI")), "porte": t + a["OGT"] if _nombre(a.get("OGT")) and a["OGT"] > 0 else None})
    return out


def lire_noms(d):
    """gcl (liste des chateaux d'un joueur) -> {id: {"nom", "type", "x", "y"}}."""
    res = {}
    for k in (d or {}).get("C") or [] if isinstance(d, dict) else []:
        for e in (k.get("AI") or []) if isinstance(k, dict) else []:
            res.update(lire_lieu(e.get("AI") if isinstance(e, dict) else None))
    return res


def lire_lieu(l):
    """Lieu d'un joueur : [type, x, y, id, joueur, 5 niveaux, nom, ...] -> {id: {"nom", "type", "x", "y"}} ou {}."""
    if isinstance(l, list) and len(l) > 10 and all(isinstance(v, int) for v in l[:4]) and l[3] > 0 and isinstance(l[10], str):
        return {l[3]: {"nom": l[10], "type": l[0], "x": l[1], "y": l[2]}}
    return {}


def _soldats_armee(e, soldats):
    """Soldats d'une armee : A (qui rentre, soutien) ou FA (attaque : L, M, R de chaque vague et cour RW) ; None : inconnu."""
    if isinstance(e.get("A"), list):
        return sum(n for w, n in _paires(e["A"]) if w in soldats)
    a = e.get("FA")
    if not isinstance(a, dict):
        return None
    total = 0
    pile = [a]
    while pile:
        x = pile.pop()
        for v in x.values() if isinstance(x, dict) else x:
            if isinstance(v, list) and len(v) == 2 and all(isinstance(i, int) for i in v):
                total += v[1] if v[0] in soldats else 0
            elif isinstance(v, (dict, list)):
                pile.append(v)
    return total


def lire_unites(fichier=FICHIER_UNITES):
    try:
        with open(fichier, encoding="utf-8") as f:
            return {int(k): v for k, v in json.load(f).items()}
    except (OSError, ValueError, AttributeError):
        return {}


def lire(fichier=None):
    try:
        with open(fichier or FICHIER, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("chateaux"), list) else None
    except (OSError, ValueError):
        return None


def signaler_page(fichier=None):
    """Interface : la page est affichee en ce moment."""
    try:
        with open(fichier or FICHIER_PAGE, "w", encoding="ascii") as f:
            f.write("ouverte\n")
    except OSError:
        pass


class Vue:
    def __init__(self, compte, fichier=None, page=None, horloge=time.time):
        self.compte, self.horloge = compte or "", horloge
        self.fichier, self.page = fichier or FICHIER, page or FICHIER_PAGE
        self.chateaux, self.vu, self.noms, self.trajets = [], None, {}, {}
        self.cantos, self.commandants = {}, None
        self.demande, self.ecrit, self.dernier = float("-inf"), float("-inf"), None
        self.soldats = {w for w, u in lire_unites().items() if u[2].startswith("s")}
        d = lire(self.fichier)
        if d and d.get("compte") == self.compte:             # dernier releve : montre avec son heure en attendant le premier
            self.chateaux, self.vu = d["chateaux"], d.get("vu")
            self.noms = {c["id"]: {k: c[k] for k in ("nom", "type", "x", "y")} for c in self.chateaux if isinstance(c, dict) and c.get("type") is not None}

    # ---- messages du jeu
    def ecouter(self, msg):
        cmd, code, payload = msg[0], msg[1], msg[2]
        if cmd not in ECOUTES or code != 0 or not payload:
            return
        t = self.horloge()
        if cmd == "dcl":
            l = lire_chateaux(payload, t)
            if l:
                self.chateaux, self.vu = l, t
            return
        d = T.json_ou_none(payload)
        if not isinstance(d, dict):
            return
        if cmd == "gcl":
            self.apprendre(lire_noms(d))
        elif cmd == "jaa":
            g = d.get("gca")
            if "gui" in d and isinstance(g, dict):            # un de nos chateaux
                self.apprendre(lire_lieu(g.get("A")))
        elif cmd == "mrm":
            self.trajets.pop(d.get("MID"), None)
        elif cmd == "gam":
            noms = {o.get("OID"): o.get("N") for o in d.get("O") or [] if isinstance(o, dict)}
            for e in d.get("M") or []:
                self._trajet(e, t, noms)
        else:
            self._trajet(d.get("AAM") if cmd == "cra" else d.get("A"), t, {})

    def apprendre(self, noms):
        """Seulement nos chateaux : le jeu envoie aussi la liste de ceux d'autres joueurs."""
        ids = {c["id"] for c in self.chateaux}
        for i, v in noms.items():
            if i in ids or not ids:
                self.noms[i] = v

    def _trajet(self, e, t, noms):
        m = e.get("M") if isinstance(e, dict) else None
        if not isinstance(m, dict) or not isinstance(m.get("MID"), int):
            return
        sa, ta, tt, pt = m.get("SA"), m.get("TA"), m.get("TT"), m.get("PT") or 0
        if not (isinstance(sa, list) and isinstance(ta, list) and len(sa) > 3 and len(ta) > 3 and _nombre(tt) and _nombre(pt)):
            return
        for l in (sa, ta):
            self.apprendre({i: v for i, v in lire_lieu(l).items() if i in {c["id"] for c in self.chateaux}})
        avant = self.trajets.get(m["MID"]) or {}
        n = _soldats_armee(e, self.soldats)
        gs = e.get("GS") if isinstance(e.get("GS"), int) else None
        qui = next((noms[o] for o in (sa[4] if len(sa) > 4 else None, m.get("OID")) if isinstance(noms.get(o), str)), None)
        self.trajets[m["MID"]] = {"t": m.get("T"), "retour": m.get("D") == 1, "de": sa[:4], "vers": ta[:4], "arrivee": round(t + max(0, tt - pt)),
                                  "soldats": n if n is not None else gs if gs is not None else avant.get("soldats"), "qui": qui or avant.get("qui"),
                                  "butin": [[g[0], int(g[1])] for g in e.get("G") or [] if isinstance(g, list) and len(g) == 2
                                            and isinstance(g[0], str) and _nombre(g[1]) and g[1] > 0] if m.get("D") == 1 else []}
        if len(self.trajets) > TRAJETS_MAX:
            for k in sorted(self.trajets, key=lambda k: self.trajets[k]["arrivee"])[:len(self.trajets) - TRAJETS_MAX]:
                del self.trajets[k]

    # ---- pour la page
    def _montrer(self, x, ids):
        """Trajet utile a la page -> (id de notre chateau, ligne) ou None (allies, espions, marches...)."""
        de, vers = x["de"], x["vers"]
        a_nous, part = vers[3] in ids, de[3] in ids
        lieu = de if x["retour"] or a_nous and not part else vers
        if x["retour"]:
            quoi, cid = ("retour", vers[3]) if a_nous else (None, None)
        elif a_nous and not part:
            quoi, cid = "khan" if x["t"] == 20 or de[0] == 35 else "menace" if x["t"] in ATTAQUES else "renfort" if x["t"] == SOUTIEN else None, vers[3]
        elif part:
            quoi, cid = "attaque" if x["t"] in ATTAQUES else "envoi" if x["t"] == SOUTIEN else None, de[3]
        else:
            return None
        if quoi is None:
            return None
        return cid, {"quoi": quoi, "lieu": lieu[0], "x": lieu[1], "y": lieu[2], "arrivee": x["arrivee"], "soldats": x["soldats"], "butin": x["butin"],
                     "qui": x["qui"] if quoi in ("menace", "renfort") else None}

    def etat(self):
        t = self.horloge()
        for k in [k for k, x in self.trajets.items() if x["arrivee"] + OUBLI < t]:
            del self.trajets[k]
        ids = {c["id"] for c in self.chateaux}
        lignes = {}
        for x in self.trajets.values():
            r = self._montrer(x, ids)
            if r:
                lignes.setdefault(r[0], []).append(r[1])
        vide = {"nom": None, "type": None, "x": None, "y": None}
        return {"compte": self.compte, "vu": self.vu, "commandants": self.commandants,
                "chateaux": [dict(c, **dict(vide, **self.noms.get(c["id"], {})), trajets=sorted(lignes.get(c["id"], []), key=lambda x: x["arrivee"]),
                                  canto=self.cantos.get(c["id"])) for c in self.chateaux]}

    def sauver(self, cantos=None, commandants=None):
        """A chaque tour du lanceur : ecrit le fichier s'il a change, au plus toutes les ECRIRE_TOUS_LES s."""
        t = self.horloge()
        if t - self.ecrit < ECRIRE_TOUS_LES:
            return
        self.ecrit = t
        self.cantos, self.commandants = cantos or {}, commandants
        texte = json.dumps(self.etat(), ensure_ascii=False)
        if texte == self.dernier or self.vu is None:
            return
        try:
            with open(self.fichier + ".tmp", "w", encoding="utf-8") as f:
                f.write(texte)
            os.replace(self.fichier + ".tmp", self.fichier)
            self.dernier = texte
        except OSError:
            pass

    def page_ouverte(self):
        try:
            return abs(self.horloge() - os.path.getmtime(self.page)) < PAGE_OUVERTE
        except OSError:
            return False

    async def passer(self, jeu, calme):
        """Aucun module n'a rien a faire : une demande si la page est ouverte et le releve trop vieux."""
        t = self.horloge()
        if calme < CALME or t - max(self.demande, self.vu or 0) < FRAIS or not self.page_ouverte():
            return
        self.demande = t
        try:
            await jeu.envoyer("dcl", {"CD": 1})
            await jeu.attendre("dcl", 5)                     # lu par ecouter, comme tous les messages
        except T.ConnexionChromePerdue:
            raise
        except (T.ErreurCDP, TimeoutError):
            pass
