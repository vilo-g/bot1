#!/usr/bin/env python3
"""
bilan.py : ce que le bot a fait chaque jour sur un compte (attaques, butin, soldats perdus, pieces et rubis gagnes ou depenses).

Rien n'est demande au jeu : le compteur lit les messages qui passent deja (Jeu.ecouteurs).
  cra (code 0) : attaque partie. AAM.FA (L, M, R : soldats et engins de toutes les vagues) + FA.RW (cour) = ce qui part ; AAM.M.TA = la cible ;
                 AAM.UM.L = le commandant (ID, W victoires, D defaites avant le combat).
  cat, M.D = 1 : l'armee a combattu et rentre. A = soldats restants, G = butin, M.SA = la cible, UM.L = le commandant apres le combat.
  gcu          : pieces (C1) et rubis (C2) du compte. Hausse = gagne, baisse = depense (comme sessions.py).
Soldats perdus = partis - rentres : ceux du joueur seulement. Le rapport du jeu compte aussi les renforts gratuits du commandant (verifie le
30/12/2026 sur 7 rapports : 29 / 35, 96 / 113, 81 / 85, 95 / 97, 6 / 7...).
Un combat fini pendant que le bot est arrete n'est pas vu : son butin et ses pertes manquent, l'attaque reste comptee.

captures/bilan.json : {compte: {"jours": {"2026-12-30": {...}}, "en_route": {...}}}, JOURS_GARDES jours au plus.
Ce fichier n'importe rien du bot : le site s'en sert aussi pour lire le bilan de chaque compte.
"""
import datetime
import json
import os
import time

NOM = "bilan.json"
JOURS_GARDES = 31
SAUVER_TOUS_LES = 15                    # secondes entre deux ecritures du fichier
TROU_MAX = 120                          # secondes : au-dela (PC en veille), le temps passe ne compte pas comme du travail
EN_ROUTE_MAX = 2 * 86400                # une armee partie depuis plus longtemps est oubliee
NOMBRES = ("attaques", "perdues", "partis", "soldats", "pieces", "pieces_depensees", "rubis", "rubis_depenses", "secondes")
# type de la cible sur la carte -> nom du module
CIBLES = {2: "tours", 11: "forteresses", 27: "nomades", 29: "samourais", 21: "corbeaux", 34: "corbeaux", 35: "khan", 25: "iles", 37: "daimyo", 15: "berimond", 17: "berimond"}


def _nombre(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _lire(fichier):
    try:
        with open(fichier, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _jours(compte):
    j = compte.get("jours") if isinstance(compte, dict) else None
    return {k: v for k, v in j.items() if isinstance(v, dict)} if isinstance(j, dict) else {}


def _date(t):
    return datetime.date.fromtimestamp(t)


def _somme(jours):
    """Plusieurs jours en un seul ; un fichier abime ne donne jamais d'erreur."""
    res = {k: 0 for k in NOMBRES}
    res.update(cibles={}, butin={})
    for j in jours:
        for k in NOMBRES:
            res[k] += int(_nombre(j.get(k)) or 0)
        for k in ("cibles", "butin"):
            for nom, n in (j.get(k) if isinstance(j.get(k), dict) else {}).items():
                res[k][nom] = res[k].get(nom, 0) + int(_nombre(n) or 0)
    return res


def resume(fichier, compte, maintenant=None):
    """Pour les pages : {"jour": aujourd'hui, "hier", "semaine": les 7 derniers jours, aujourd'hui compris}."""
    jours, auj = _jours(_lire(fichier).get(compte or "compte")), _date(time.time() if maintenant is None else maintenant)
    il_y_a = [jours.get((auj - datetime.timedelta(days=k)).isoformat()) or {} for k in range(7)]
    return {"jour": _somme(il_y_a[:1]), "hier": _somme(il_y_a[1:2]), "semaine": _somme(il_y_a)}


def lire_soldats(chemin_items):
    """Numeros des soldats (items.json) ; les engins partent avec l'armee mais ne sont pas des pertes."""
    try:
        with open(chemin_items, encoding="utf-8") as f:
            unites = json.load(f)["units"]
        return {int(u["wodID"]) for u in unites if u.get("group") == "Unit" and u.get("role")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


class Compteur:
    def __init__(self, compte, fichier, soldats, horloge=time.time):
        """soldats : fonction -> numeros des soldats, appelee a la premiere attaque."""
        self.compte, self.fichier, self.horloge = compte or "compte", fichier, horloge
        self._soldats, self.soldats = soldats, None
        garde = _lire(fichier).get(self.compte)
        self.jours = _jours(garde)
        r = garde.get("en_route") if isinstance(garde, dict) else None
        self.en_route = {k: v for k, v in r.items() if isinstance(v, dict)} if isinstance(r, dict) else {}
        self.argent = {"C1": None, "C2": None}
        self.vu, self.sauve, self.change = None, float("-inf"), False

    # ---- le jour en cours
    def _aujourdhui(self):
        cle = _date(self.horloge()).isoformat()
        j = self.jours.get(cle)
        if j is None:
            j = self.jours[cle] = {}
            for vieux in sorted(self.jours)[:-JOURS_GARDES]:
                del self.jours[vieux]
        self.change = True
        return j

    def _plus(self, nom, n):
        j = self._aujourdhui()
        j[nom] = int(_nombre(j.get(nom)) or 0) + int(n)

    def _plus_dans(self, nom, cle, n):
        j = self._aujourdhui()
        if not isinstance(j.get(nom), dict):
            j[nom] = {}
        j[nom][cle] = int(_nombre(j[nom].get(cle)) or 0) + int(n)

    # ---- messages du jeu
    def ecouter(self, msg):
        """Ecouteur du jeu : ne doit jamais arreter le bot."""
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
            if code != 0 or not isinstance(payload, str) or (cmd not in ("cra", "cat", "gcu") and '"gcu"' not in payload):
                return
            d = json.loads(payload)
            if not isinstance(d, dict):
                return
            if cmd == "cra":
                self._depart(d)
            elif cmd == "cat":
                self._retour(d)
            self._argent(d if cmd == "gcu" else d.get("gcu"))
        except (TypeError, IndexError, KeyError, ValueError, AttributeError):
            return

    def _compter(self, listes):
        if self.soldats is None:
            self.soldats = set(self._soldats() or ())
        return sum(int(p[1]) for l in listes for p in l or [] if isinstance(p, list) and len(p) >= 2 and p[0] in self.soldats and _nombre(p[1]))

    def _depart(self, d):
        a = d.get("AAM")
        if not isinstance(a, dict):
            return
        ta = (a.get("M") or {}).get("TA") or []
        self._plus("attaques", 1)
        self._plus_dans("cibles", CIBLES.get(ta[0] if ta else None, "autres"), 1)
        chef, fa = (a.get("UM") or {}).get("L") or {}, a.get("FA") or {}
        if chef.get("ID") is None or len(ta) < 3:
            return
        t = self.horloge()
        self.en_route = {k: v for k, v in self.en_route.items() if t - (_nombre(v.get("t")) or 0) < EN_ROUTE_MAX}
        self.en_route[str(chef["ID"])] = {"xy": [ta[1], ta[2]], "partis": self._compter([fa.get(c) for c in ("L", "M", "R", "RW")]), "D": _nombre(chef.get("D")), "t": t}

    def _retour(self, d):
        a = d.get("A") or {}
        m, chef = a.get("M") or {}, (a.get("UM") or {}).get("L") or {}
        e = self.en_route.get(str(chef.get("ID")))
        if m.get("D") != 1 or e is None or list((m.get("SA") or [])[1:3]) != list(e.get("xy") or []):
            return                                           # une autre armee : soutien, attaque d'un autre joueur...
        del self.en_route[str(chef["ID"])]
        partis, rentres = int(_nombre(e.get("partis")) or 0), self._compter([a.get("A")])
        self._plus("partis", partis)
        self._plus("soldats", max(0, partis - rentres))
        if partis and not rentres or _nombre(chef.get("D")) is not None and _nombre(e.get("D")) is not None and chef["D"] > e["D"]:
            self._plus("perdues", 1)
        for g in a.get("G") or []:
            if isinstance(g, list) and len(g) == 2 and isinstance(g[0], str) and _nombre(g[1]) and g[1] > 0:
                self._plus_dans("butin", g[0], g[1])

    def _argent(self, d):
        if not isinstance(d, dict):
            return
        for k, gagne, depense in (("C1", "pieces", "pieces_depensees"), ("C2", "rubis", "rubis_depenses")):
            v, avant = _nombre(d.get(k)), self.argent[k]
            if v is None:
                continue
            if avant is not None and v != avant:
                self._plus(gagne if v > avant else depense, abs(v - avant))
            self.argent[k] = v

    # ---- fichier
    def sauver(self, fin=False):
        """Appele a chaque tour du bot : compte le temps de travail, et ecrit de temps en temps."""
        t = self.horloge()
        if self.vu is not None and 0 < t - self.vu <= TROU_MAX:
            j = self._aujourdhui()
            j["secondes"] = round((_nombre(j.get("secondes")) or 0) + t - self.vu, 1)
        self.vu = t
        if not self.change or not fin and t - self.sauve < SAUVER_TOUS_LES:
            return
        self.sauve = t
        tout = _lire(self.fichier)
        tout[self.compte] = {"jours": self.jours, "en_route": self.en_route}
        try:
            os.makedirs(os.path.dirname(self.fichier), exist_ok=True)
            with open(self.fichier + ".tmp", "w", encoding="utf-8") as f:
                json.dump(tout, f, ensure_ascii=False)
            os.replace(self.fichier + ".tmp", self.fichier)
            self.change = False
        except OSError:
            pass                                             # fichier lu au meme moment : au prochain tour
