#!/usr/bin/env python3
"""
roue.py : roue des richesses inimaginables (31/12, evenement 89), lancee a la main depuis la page « Roue » de l'interface.

Messages du jeu (capture du 31/12/2026) :
  sei {} -> E : [{"EID": 89, "RS": secondes restantes, "CWC": niveau 1 a 9, "WCP": tours faits a ce niveau, "JSID": les 3 gros lots en jeu}]
  lws {"LWET": 1} : un tour (1 ticket) -> sce [["SLWT", tickets]], puis lws {"R": [lot], "WC": case (0 = gros lot, 1 engins, 2 ticket, 3 objet,
      4 soldats), "CWC", "WCP", "JSID"}. Le choix entre 3 cartes montre par le jeu ne change rien : le lot est deja dans R.
      Tickets gagnes : un 2e sce, avant la reponse.
Jamais de rubis : ni lwj (gros lot garanti) ni lwc (niveau suivant), qui en coutent.

L'interface ecrit la demande (FICHIER_DEMANDE) ; les modules finissent leur action et laissent la place (partage.urgences), seuls la defense et le
Khan passent encore ; le bot fait exactement le nombre de tours demande : les tickets gagnes sont gardes. Pas de reponse, connexion coupee : la
serie s'arrete et n'est jamais reprise toute seule (un tour de trop ne se rattrape pas).
Ecrit captures/roue.json, lu par l'interface.
"""
import asyncio
import json
import os
import time
import unicodedata

import tours

T = tours.T
FICHIER = os.path.join(tours.DOSSIER_CAPTURES, "roue.json")
FICHIER_DEMANDE = os.path.join(tours.DOSSIER_CAPTURES, "roue_demande.json")
FICHIER_STOP = os.path.join(tours.DOSSIER_CAPTURES, "roue_stop")
FICHIER_PAGE = os.path.join(tours.DOSSIER_CAPTURES, "page_roue.txt")
FICHIER_LOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "roue.json")
FICHIER_UNITES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unites.json")
EVENEMENT, TICKET, CLE = 89, "SLWT", "ROUE"
PRIORITE = -6               # apres la defense (-10), avant tous les autres : ils finissent leur action et laissent la place
PASSENT = ("defense", "khan")
TOURS_MAX = 10000           # par demande
PAUSE = 2.0                 # s entre deux tours
DELAI = 10                  # s : reponse du jeu
REFUS_MAX = 3               # refus de suite avant l'arret de la serie
FRAIS = 300                 # s : page ouverte et evenement lu il y a plus longtemps -> une demande (sei)
PAGE_OUVERTE = 20
CALME = 2.0
DERNIERS = 12               # derniers lots gardes pour la page
SANS_REPONSE = "Le jeu n'a pas répondu au dernier tour. Il a peut-être compté quand même."
RELIQUES = {1: "armure", 2: "arme", 3: "casque", 4: "artefact", 6: "hero"}      # case de l'equipement (equipment_slots)


def entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _lire_json(fichier):
    try:
        with open(fichier, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _ecrire(fichier, texte):
    with open(fichier + ".tmp", "w", encoding="utf-8") as f:
        f.write(texte)
    os.replace(fichier + ".tmp", fichier)


def sans_accents(texte):
    """Console en ASCII."""
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()


def _effacer(fichier):
    try:
        os.remove(fichier)
    except OSError:
        pass


_tables = {}


def tables():
    if not _tables:
        _tables.update(lots=_lire_json(FICHIER_LOTS), unites=_lire_json(FICHIER_UNITES))
    return _tables


def nommer(cle, objet, n):
    """Lot -> {"cle", "nom", "n", "genre" (dessin de la page), "image" (vignette) ou None}."""
    t = tables()
    lots = t["lots"]
    noms = (lots.get("noms") or {}).get(cle) or {}
    image, genre = None, {"CI": "chantier", "D": "deco", "UE": "equipement", "LB": "boite", "C2": "rubis", TICKET: "ticket"}.get(cle, "jeton")
    if cle == "U":
        u = t["unites"].get(str(objet)) or ["Unité %s" % objet, 0, "sa", 0]
        nom, image, genre = u[0] + (" (niveau %d)" % u[3] if u[3] else ""), u[1] or None, "unite"
    elif cle == "RELIQUE":
        nom, genre = noms.get(objet, "Équipement relique"), {"gemme": "gemme", "hero": "hero"}.get(objet, "equipement")
    elif cle in ("CI", "UE", "LB", "D"):
        nom = noms.get(str(objet)) or {"CI": "Objet de construction", "UE": "Équipement", "LB": "Boîte mystérieuse", "D": "Décoration"}[cle]
    else:
        nom = (lots.get("monnaies") or {}).get(cle) or "Lot du jeu (%s)" % cle
    return {"cle": "%s-%s" % (cle, objet) if objet is not None else cle, "nom": nom, "n": n, "genre": genre, "image": image}


def lire_lot(r):
    """Un element de R -> comme nommer, ou None. ["U", [216, 1500]], ["STP", 50], ["CI", 758, 1], ["RI", {"EQ": [...]}]..."""
    if not isinstance(r, list) or len(r) < 2 or not isinstance(r[0], str):
        return None
    cle, v = r[0], r[1]
    if cle == "RI" and isinstance(v, dict):
        eq = v.get("EQ")
        return nommer("RELIQUE", "gemme" if "GEM" in v else RELIQUES.get(eq[1]) if isinstance(eq, list) and len(eq) > 1 else None, 1)
    if cle in ("U", "CI", "UE", "LB", "D"):
        objet, n = (v[0], v[1] if len(v) > 1 else 1) if isinstance(v, list) and v else (v, r[2] if len(r) > 2 else 1)
        return nommer(cle, objet, entier(n) or 1)
    return nommer(cle, None, entier(v) or 1)


def gros_lots(jeu_de_lots):
    """Les 3 gros lots en jeu (JSID)."""
    return [nommer(*x) for x in ((tables()["lots"].get("gros") or {}).get(str(jeu_de_lots)) or [])]


def tours_du_niveau(niveau):
    """Tours a faire a ce niveau pour passer au suivant ; 0 : dernier niveau ou inconnu."""
    l = tables()["lots"].get("tours") or []
    return l[niveau - 1] if isinstance(niveau, int) and 1 <= niveau <= len(l) else 0


# ---- pour l'interface
def lire(fichier=None):
    return _lire_json(fichier or FICHIER)


def signaler_page(fichier=None):
    try:
        with open(fichier or FICHIER_PAGE, "w", encoding="ascii") as f:
            f.write("ouverte\n")
    except OSError:
        pass


def demander(n, stop_gros):
    _effacer(FICHIER_STOP)
    _ecrire(FICHIER_DEMANDE, json.dumps({"tours": n, "stop_gros": stop_gros, "t": time.time()}))


def demander_arret():
    with open(FICHIER_STOP, "w", encoding="ascii") as f:
        f.write("stop\n")


def en_attente():
    return os.path.exists(FICHIER_DEMANDE)


class Roue:
    """Garde d'une connexion a l'autre (bot.principal) ; brancher(jeu) a chaque connexion."""

    def __init__(self, compte, sortie=print, horloge=time.time):
        self.compte, self.sortie, self.horloge = compte or "", sortie, horloge
        self.jeu, self.serie, self.passe = None, None, None      # passe : module qui travaille en ce moment (bot.ordonnancer)
        self.evenement = self.fin = self.niveau = self.faits = self.jeu_de_lots = None
        self.lu = self.demande = float("-inf")
        self.refus, self.dernier = 0, None
        for f in (FICHIER_DEMANDE, FICHIER_STOP):                # une demande d'avant le lancement ne part jamais toute seule
            _effacer(f)
        d = lire()
        if d.get("compte") == self.compte and isinstance(d.get("serie"), dict):
            self.serie = d["serie"]
            if self.serie.get("etat") == "en_cours":
                self._finir("arrete", "Le bot s'est arrêté.")

    def brancher(self, jeu):
        self.jeu, self.passe = jeu, None
        if self._en_cours():
            self._finir("arrete", "La connexion au jeu a été coupée.")
        if isinstance(getattr(jeu, "ecouteurs", None), list):
            jeu.ecouteurs.append(self.ecouter)
        self.sauver()

    def ecouter(self, msg):
        if msg[0] != "sei" or msg[1] != 0:
            return
        d = T.json_ou_none(msg[2])
        if not isinstance(d, dict) or not isinstance(d.get("E"), list):
            return
        self.lu = self.horloge()
        e = next((x for x in d["E"] if isinstance(x, dict) and x.get("EID") == EVENEMENT), None)
        self.evenement = e is not None
        if e is not None:
            self.fin = round(self.lu + e["RS"]) if isinstance(e.get("RS"), (int, float)) else None
            self._noter_niveau(e)

    def _noter_niveau(self, d):
        self.niveau, self.faits, self.jeu_de_lots = (entier(d.get(k)) for k in ("CWC", "WCP", "JSID"))

    # ---- la serie
    def _en_cours(self):
        return bool(self.serie) and self.serie.get("etat") == "en_cours"

    def active(self):
        """Une serie est demandee ou en cours : les autres modules laissent la place."""
        return self._en_cours() or en_attente()

    def urgence(self):
        """Pour partage.urgences : jamais pendant un passage de la defense ou du Khan."""
        return self.passe not in PASSENT and self.active()

    def tickets(self):
        f = getattr(self.jeu, "monnaie", None)
        return f(TICKET) if f else None

    def _finir(self, etat, raison):
        s = self.serie
        s.update(etat=etat, raison=raison, fin=round(self.horloge()))
        if s["faits"] or etat != "arrete":
            self.sortie("[ROUE] fin : %d tour(s) sur %d, %d gros lot(s)." % (s["faits"], s["demandes"], sum(x["fois"] for x in s["gagnes"] if x["gros"])))

    def _commencer(self):
        d = _lire_json(FICHIER_DEMANDE)
        n = entier(d.get("tours"))
        if n is None or not 1 <= n <= TOURS_MAX:
            return _effacer(FICHIER_DEMANDE)
        self.refus = 0
        self.serie = {"etat": "en_cours", "raison": None, "demandes": n, "faits": 0, "stop_gros": d.get("stop_gros") is True, "debut": round(self.horloge()),
                      "fin": None, "gagnes": [], "derniers": []}
        self.sauver()                                            # avant d'effacer la demande : la page ne peut pas en ecrire une 2e
        _effacer(FICHIER_DEMANDE)
        self.sortie("[ROUE] %d tour(s) demande(s) : les modules attendent (sauf defense et Khan)." % n)

    async def _lire_evenement(self):
        self.demande = self.horloge()
        await self.jeu.vider()
        await self.jeu.envoyer("sei", {})
        rep = await self.jeu.attendre("sei", DELAI)
        if rep and self.lu < self.demande:                       # jeu sans ecouteurs (tests)
            self.ecouter(rep)

    async def passer(self):
        """Un pas de la serie : la demande, puis un tour par appel."""
        try:
            await self._pas()
        except T.ConnexionChromePerdue:
            raise
        except (asyncio.TimeoutError, T.ErreurCDP):
            if self._en_cours():
                self._finir("erreur", SANS_REPONSE)
        self.sauver()

    async def _pas(self):
        if en_attente() and not self._en_cours():
            self._commencer()
            if self._en_cours():
                await self._lire_evenement()
                if self.evenement is False:
                    self._finir("erreur", "La roue des richesses n'est pas là en ce moment.")
        if not self._en_cours():
            return
        s = self.serie
        if os.path.exists(FICHIER_STOP):
            _effacer(FICHIER_STOP)
            return self._finir("arrete", "Arrêtée à ta demande.")
        if s["faits"] >= s["demandes"]:
            return self._finir("fini", None)
        if self.tickets() is None:
            return self._finir("erreur", "Le jeu n'a pas encore donné ton nombre de tickets. Réessaie dans un instant.")
        if not self.tickets():
            return self._finir("fini" if s["faits"] else "erreur", "Tu n'as plus de ticket.")
        await self.jeu.vider()
        await self.jeu.envoyer("lws", {"LWET": 1})
        rep = await self.jeu.attendre("lws", DELAI)
        if rep is None:
            return self._finir("erreur", SANS_REPONSE)
        d = T.json_ou_none(rep[2]) if rep[1] == 0 else None
        if not isinstance(d, dict) or d.get("LWET") != 1:
            self.refus += 1
            self.sortie("[ROUE] tour refuse par le jeu (code %s)." % rep[1])
            if self.refus >= REFUS_MAX:
                self._finir("erreur", "Le jeu refuse de tourner la roue (code %s)." % rep[1])
            return
        self.refus = 0
        gros = self._noter_tour(d)
        if s["faits"] >= s["demandes"]:
            self._finir("fini", None)
        elif gros and s["stop_gros"]:
            self._finir("fini", "Arrêtée après un gros lot, comme demandé.")

    def _noter_tour(self, d):
        """Ajoute les lots de ce tour -> True si c'est un gros lot."""
        s, gros = self.serie, d.get("WC") == 0
        s["faits"] += 1
        self._noter_niveau(d)
        for x in filter(None, map(lire_lot, d.get("R") or [])):
            deja = next((g for g in s["gagnes"] if g["cle"] == x["cle"] and g["gros"] == gros), None)
            if deja:
                deja["n"] += x["n"]
                deja["fois"] += 1
            else:
                s["gagnes"].append(dict(x, gros=gros, fois=1))
            s["derniers"] = ([dict(x, gros=gros, tour=s["faits"])] + s["derniers"])[:DERNIERS]
            if gros:
                self.sortie("[ROUE] GROS LOT au tour %d : %d x %s." % (s["faits"], x["n"], sans_accents(x["nom"])))
        return gros

    def fermer(self):
        """Le bot s'arrete."""
        if self._en_cours():
            self._finir("arrete", "Le bot s'est arrêté.")
        _effacer(FICHIER_DEMANDE)
        self.sauver()

    # ---- pour la page
    async def calme(self, calme):
        """Aucun module n'a rien a faire : la roue est-elle la ? Seulement si sa page est ouverte."""
        t = self.horloge()
        if calme < CALME or self.jeu is None or t - max(self.demande, self.lu) < FRAIS:
            return
        try:
            if abs(t - os.path.getmtime(FICHIER_PAGE)) > PAGE_OUVERTE:
                return
        except OSError:
            return
        try:
            await self._lire_evenement()
        except T.ConnexionChromePerdue:
            raise
        except (T.ErreurCDP, asyncio.TimeoutError):
            pass
        self.sauver()

    def sauver(self):
        """A chaque tour de roue et a chaque battement du lanceur : le fichier est ecrit s'il a change."""
        if self.evenement and self.fin and self.fin < self.horloge():
            self.evenement = False
        texte = json.dumps({"compte": self.compte, "evenement": self.evenement, "fin": self.fin, "tickets": self.tickets(), "niveau": self.niveau, "tours": self.faits,
                            "tours_niveau": tours_du_niveau(self.niveau), "gros": gros_lots(self.jeu_de_lots), "serie": self.serie}, ensure_ascii=False)
        if texte == self.dernier:
            return
        try:
            _ecrire(FICHIER, texte)
            self.dernier = texte
        except OSError:
            pass
