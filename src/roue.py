#!/usr/bin/env python3
"""
roue.py : roue des richesses inimaginables (31/12, evenement 89), lancee a la main depuis la page « Roue » de l'interface.

Messages du jeu (capture du 31/12/2026) :
  sei {} -> E : [{"EID": 89, "RS": secondes restantes, "CWC": niveau 1 a 9, "WCP": tours faits a ce niveau, "JSID": les 3 gros lots en jeu}]
  lws {"LWET": 1} : un tour (1 ticket) -> sce [["SLWT", tickets]], puis lws {"R": [lot], "WC": case (0 = gros lot, 1 engins, 2 ticket, 3 objet,
      4 soldats), "CWC", "WCP", "JSID"}. Le choix entre 3 cartes montre par le jeu ne change rien : le lot est deja dans R.
      Tickets gagnes : un 2e sce, avant la reponse.
  gls {} -> {"ALL": [{"ID": boite, "AMT": nombre}], "KEY": [{"ID": 1, "AMT": boites ouvertes depuis la derniere cle}]} : les boites mysterieuses du compte (aussi dans gbd, et apres chaque changement).
  ole {"LID": boite, "CID": 5000 (cle commune : gratuite), "ALL": 1 = toutes celles de ce type, 0 = une seule} -> {"LTRR": [[lot], ...],
      "KTR": [{"ID": cle gagnee, "AMT": nombre}], "KBS": nouvel avancement}, puis gls. Une cle toutes les 10 boites. Les autres cles se depensent : le bot ne s'en sert jamais.
Jamais de rubis : ni lwj (gros lot garanti) ni lwc (niveau suivant), qui en coutent.

L'interface ecrit la demande (FICHIER_DEMANDE) ; les modules finissent leur action et laissent la place (partage.urgences), seuls la defense et le
Khan passent encore ; le bot fait exactement le nombre de tours demande : les tickets gagnes sont gardes. Pas de reponse, connexion coupee : la
serie s'arrete et n'est jamais reprise toute seule (un tour de trop ne se rattrape pas).
Ecrit captures/roue.json, lu par l'interface, et captures/roue_historique.jsonl : une ligne par tour depuis l'arrivee de la roue, y compris les tours
faits a la main dans le Chrome du bot.

Chances (items.json) : celles des 5 cases sont donnees par le jeu. Dans une case, il ne dit rien : estimations d'apres les 167 tours de la capture.
Gros lots en jeu : 15, 8 et 2 fois sur 25 -> 60, 30 et 10 %. Engins : pas a parts egales ("releve" : combien de fois chacun ; + 1 pour que ceux jamais
vus ne tombent pas a 0). Soldats et reliques : parts egales (le releve ne dit pas le contraire).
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
FICHIER_BOITES = os.path.join(tours.DOSSIER_CAPTURES, "roue_boites.json")      # 02/01 : boites de granit a ouvrir
FICHIER_PAGE = os.path.join(tours.DOSSIER_CAPTURES, "page_roue.txt")
FICHIER_HISTORIQUE = os.path.join(tours.DOSSIER_CAPTURES, "roue_historique.jsonl")
FICHIER_LOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "roue.json")
DOSSIER_IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images", "roue")
FICHIER_UNITES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unites.json")
EVENEMENT, TICKET, CLE = 89, "SLWT", "ROUE"
PRIORITE = -6               # apres la defense (-10), avant tous les autres : ils finissent leur action et laissent la place
PASSENT = ("defense", "khan")
GRANIT = (21, 22, 23, 24)   # boites de granit : commune, rare, epique, legendaire (1, 2, 3 et 4 lots par boite)
CLE_COMMUNE = 5000
CLES = {5000: "CMBK", 5001: "RMBK", 5002: "EMBK", 5003: "LMBK"}
BOITES_PAR_CLE = 10         # items.json, lootBoxTypes : lootBoxKeyPayoutThreshold
TOURS_MAX = 10000           # par demande
PAUSE = 0.5                 # s entre deux tours (02/01 : 2 s avant ; le jeu ne prend qu'un ticket par message)
PAUSE_REFUS = 2.0           # s apres un tour refuse
DELAI = 10                  # s : reponse du jeu
REFUS_MAX = 3               # refus de suite avant l'arret de la serie
FRAIS = 300                 # s : page ouverte et evenement lu il y a plus longtemps -> une demande (sei)
PAGE_OUVERTE = 20
CALME = 2.0
DERNIERS = 12               # derniers lots gardes pour la page
SANS_REPONSE = "Le jeu n'a pas répondu au dernier tour. Il a peut-être compté quand même."
SANS_REPONSE_BOITES = "Le jeu n'a pas répondu à la dernière ouverture. Elle a peut-être compté quand même."
MEME_ROUE = 6 * 3600        # s : deux fins aussi proches, c'est la meme venue de la roue
LIGNES_MAX = 1000           # tours montres un par un dans la page (les totaux comptent tout)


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


def nommer(cle, objet, n, image=None):
    """Lot -> {"cle", "nom", "n", "genre" (dessin de la page), "image" : numero d'une vignette, nom dans images/roue, ou None}."""
    t = tables()
    lots = t["lots"]
    noms = (lots.get("noms") or {}).get(cle) or {}
    genre = {"CI": "chantier", "D": "deco", "UE": "equipement", "LB": "boite", "C2": "rubis", TICKET: "ticket", **dict.fromkeys(CLES.values(), "cle")}.get(cle, "jeton")
    if cle == "U":
        u = t["unites"].get(str(objet)) or ["Unité %s" % objet, 0, "sa", 0]
        nom, image, genre = u[0] + (" (niveau %d)" % u[3] if u[3] else ""), u[1] or None, "unite"
    elif cle == "RELIQUE":
        nom, genre = noms.get(objet, "Équipement relique"), {"5": "gemme", "6": "hero"}.get(str(objet)[-1:], "equipement")
        porteur, case = (str(objet).split("-") + ["0"])[:2]
        image = image or "relique-%s-%s-7" % (porteur if porteur in "12" else "2", {"0": "1", "5": "9"}.get(case, case))
    elif cle in ("CI", "UE", "LB", "D"):
        nom = noms.get(str(objet)) or {"CI": "Objet de construction", "UE": "Équipement", "LB": "Boîte mystérieuse", "D": "Décoration"}[cle]
        image = {"CI": ((lots.get("images") or {}).get("CI") or {}).get(str(objet)), "UE": "idole" if str(objet) in noms else None, "LB": "boite" if str(objet) in noms else None,
                 "D": "deco" if str(objet) in noms else None}[cle]
    else:
        nom = (lots.get("monnaies") or {}).get(cle) or "Lot du jeu (%s)" % cle
        image = {TICKET: "ticket"}.get(cle) or (cle if cle in ("STP", "LM", "LT", "FKT", "PTK", "KTK", "C2") else None)
    return {"cle": "%s-%s" % (cle, objet) if objet is not None else cle, "nom": nom, "n": n, "genre": genre, "image": image}


def _relique(v):
    """{"EQ": [id, case, porteur, ..., [type, categorie, puissance, ...]]} ou {"GEM": [id, type, categorie, ...]} -> (objet, image). Images : comme le jeu."""
    eq, gem = v.get("EQ"), v.get("GEM")
    try:
        if gem is not None:
            porteur = 1 if gem[1] > 100 else 2               # types de relique : 1 a 65 commandant, 101 a 165 bailli
            objet, image = "%d-5" % porteur, "relique-%d-%d-%d" % (porteur, gem[0] % 4 + 7, gem[2])
        else:
            objet, image = "%d-%d" % (eq[2], eq[1]), "relique-%d-%d-%d" % (eq[2], eq[1], eq[12][1])
    except (TypeError, IndexError, ValueError):
        return ("2-5" if gem is not None else None), None
    return objet, image if os.path.exists(os.path.join(DOSSIER_IMAGES, image + ".webp")) else None


def decoder(r):
    """Un element de R -> (cle, objet, nombre, image), ou None. ["U", [216, 1500]], ["STP", 50], ["CI", 758, 1], ["RI", {"EQ": [...]}]..."""
    if not isinstance(r, list) or len(r) < 2 or not isinstance(r[0], str):
        return None
    cle, v = r[0], r[1]
    if cle == "RI" and isinstance(v, dict):
        objet, image = _relique(v)
        return "RELIQUE", objet, 1, image
    if cle in ("U", "CI", "UE", "LB", "D"):
        objet, n = (v[0], v[1] if len(v) > 1 else 1) if isinstance(v, list) and v else (v, r[2] if len(r) > 2 else 1)
        return cle, objet, entier(n) or 1, None
    return cle, None, entier(v) or 1, None


def lire_lot(r):
    """Un element de R -> comme nommer, ou None."""
    x = decoder(r)
    return nommer(*x) if x else None


def gros_lots(jeu_de_lots):
    """Les 3 gros lots en jeu (JSID)."""
    return [nommer(*x) for x in ((tables()["lots"].get("gros") or {}).get(str(jeu_de_lots)) or [])]


def tours_du_niveau(niveau):
    """Tours a faire a ce niveau pour passer au suivant ; 0 : dernier niveau ou inconnu."""
    l = tables()["lots"].get("tours") or []
    return l[niveau - 1] if isinstance(niveau, int) and 1 <= niveau <= len(l) else 0


def tous_les_lots():
    """Page « Roue » : les 5 cases (chance donnee par le jeu) et leurs lots, "pc" : chance estimee pour un tour ; "niveaux" : les gros lots de chaque niveau."""
    t = tables()["lots"]
    cases, jeux, poids = t.get("cases") or [], t.get("gros") or {}, t.get("poids") or [1 / 3] * 3
    if not cases:
        return {"cases": [], "niveaux": []}
    tri = lambda l: sorted(l, key=lambda x: (-x["pc"], x["nom"]))
    niveaux = []
    for niveau in range(1, 10):                              # 9 groupes de 3 par niveau ; tous les autres pour le dernier
        l, vus = [jeux[k] for k in jeux if min(9, (int(k) - 1) // 9 + 1) == niveau], {}
        for groupe in l:
            for p, x in zip(poids, groupe):
                x = nommer(*x)
                vus.setdefault((x["cle"], x["n"]), dict(x, pc=0))["pc"] += p * cases[0]["chance"] / len(l)
        niveaux.append(tri([dict(x, pc=round(x["pc"], 3)) for x in vus.values()]))
    def lots(c):
        vus = [n + 1 for n in c.get("releve") or [0] * len(c["lots"])]
        return tri([dict(nommer(*x), pc=round(c["chance"] * n / sum(vus), 3)) for x, n in zip(c["lots"], vus)])
    return {"cases": [{"nom": c["nom"], "chance": c["chance"], "lots": lots(c)} for c in cases],
            "niveaux": niveaux}


# ---- historique : 1re ligne {"compte", "fin" de la roue}, puis une ligne par tour {"t", "niv", "wc", "l": [[cle, objet, nombre, image]]}
def _lignes(fichier):
    try:
        with open(fichier, encoding="utf-8") as f:
            for ligne in f:
                try:
                    d = json.loads(ligne)
                except ValueError:                           # ligne coupee : PC eteint d'un coup
                    continue
                if isinstance(d, dict):
                    yield d
    except OSError:
        return


def cumuler(gagnes, x, gros):
    """Ajoute un lot (nommer) aux totaux."""
    deja = next((g for g in gagnes if g["cle"] == x["cle"] and g["gros"] == gros), None)
    if deja:
        deja["n"] += x["n"]
        deja["fois"] += 1
    else:
        gagnes.append(dict(x, gros=gros, fois=1))


def historique(compte, fichier=None):
    """{"tours", "fin", "debut", "gros", "gagnes" (totaux), "lignes" (dernier tour en premier)}, ou None : rien pour ce compte."""
    l = _lignes(fichier or FICHIER_HISTORIQUE)
    tete = next(l, None)
    if not tete or tete.get("compte") != compte:
        return None
    gagnes, lignes, n = [], [], 0
    for d in l:
        if not isinstance(d.get("l"), list):
            continue
        n += 1
        lots, gros = [nommer(*x) for x in d["l"]], d.get("wc") == 0
        for x in lots:
            cumuler(gagnes, x, gros)
        lignes.append({"no": n, "t": d.get("t"), "niveau": d.get("niv"), "case": d.get("wc"), "lots": lots})
    return {"tours": n, "fin": tete.get("fin"), "debut": lignes[0]["t"], "gros": sum(x["case"] == 0 for x in lignes), "gagnes": gagnes, "lignes": lignes[:-LIGNES_MAX - 1:-1]} if n else None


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


def demander_boites(boites):
    """{numero de boite: nombre}."""
    _effacer(FICHIER_STOP)
    _ecrire(FICHIER_BOITES, json.dumps({"boites": {str(k): n for k, n in boites.items()}, "t": time.time()}))


def boites_en_attente():
    return os.path.exists(FICHIER_BOITES)


def demander_arret():
    with open(FICHIER_STOP, "w", encoding="ascii") as f:
        f.write("stop\n")


def en_attente():
    return os.path.exists(FICHIER_DEMANDE)


class Roue:
    """Garde d'une connexion a l'autre (bot.principal) ; brancher(jeu) a chaque connexion."""

    def __init__(self, compte, sortie=print, horloge=time.time):
        self.compte, self.sortie, self.horloge = compte or "", sortie, horloge
        self.ouverture = None                                    # boites de granit : derniere demande
        self.jeu, self.serie, self.passe = None, None, None      # passe : module qui travaille en ce moment (bot.ordonnancer)
        self.evenement = self.fin = self.niveau = self.faits = self.jeu_de_lots = None
        self.lu = self.demande = self.demande_boites = float("-inf")
        self.refus, self.dernier = 0, None
        self.attendu = False                                     # tour envoye par le bot, reponse pas encore lue
        for f in (FICHIER_DEMANDE, FICHIER_BOITES, FICHIER_STOP):                # une demande d'avant le lancement ne part jamais toute seule
            _effacer(f)
        d = lire()
        if d.get("compte") == self.compte and isinstance(d.get("ouverture"), dict):
            self.ouverture = d["ouverture"]
            if self._ouvre():
                self._finir_boites("arrete", "Le bot s'est arrêté.")
        if d.get("compte") == self.compte and isinstance(d.get("serie"), dict):
            self.serie = d["serie"]
            if not os.path.exists(FICHIER_HISTORIQUE):
                self._reprendre_serie(d.get("fin"))
            if self.serie.get("etat") == "en_cours":
                self._finir("arrete", "Le bot s'est arrêté.")

    def brancher(self, jeu):
        self.jeu, self.passe = jeu, None
        if self._en_cours():
            self._finir("arrete", "La connexion au jeu a été coupée.")
        if self._ouvre():
            self._finir_boites("arrete", "La connexion au jeu a été coupée.")
        if isinstance(getattr(jeu, "ecouteurs", None), list):
            jeu.ecouteurs.append(self.ecouter)
        self.sauver()

    # ---- historique
    def _reprendre_serie(self, fin):
        """31/12 : serie faite avant que l'historique existe. Les 12 derniers lots seulement etaient gardes."""
        for x in reversed(self.serie.get("derniers") or []):
            cle, _, objet = str(x.get("cle")).partition("-")
            objet = {"hero": "2-6", "gemme": "2-5", "armure": "2-1", "arme": "2-2", "casque": "2-3", "artefact": "2-4"}.get(objet) if cle == "RELIQUE" else int(objet) if objet.isdigit() else None
            case = 0 if x.get("gros") else {"SLWT": 2, "RELIQUE": 3, "U": 4 if str(((tables()["unites"] or {}).get(str(objet)) or [0, 0, ""])[2]).startswith("s") else 1}.get(cle)
            self._retenir(case, [[cle, objet, x.get("n") or 1, None]], None, self.serie.get("fin") or self.serie.get("debut"), fin)

    def _retenir(self, case, lots, niveau, t=None, fin=None):
        fin = fin or self.fin
        tete = next(_lignes(FICHIER_HISTORIQUE), None)
        meme = tete and tete.get("compte") == self.compte and (not fin or not tete.get("fin") or abs(tete["fin"] - fin) < MEME_ROUE)
        ligne = json.dumps({"t": round(t or self.horloge()), "niv": niveau, "wc": case, "l": lots}, ensure_ascii=False) + "\n"
        try:
            if meme:
                with open(FICHIER_HISTORIQUE, "a", encoding="utf-8") as f:
                    f.write(ligne)
            else:                                                # la roue est revenue, ou autre compte : on repart de zero
                _ecrire(FICHIER_HISTORIQUE, json.dumps({"compte": self.compte, "fin": fin}, ensure_ascii=False) + "\n" + ligne)
        except OSError:
            pass

    def _noter_historique(self, d):
        """A appeler avant _noter_niveau : le niveau du tour est celui d'avant la reponse."""
        self._retenir(entier(d.get("WC")), [x for x in map(decoder, d.get("R") or []) if x], self.niveau or entier(d.get("CWC")))

    def ecouter(self, msg):
        if msg[0] == "lws" and msg[1] == 0 and not self.attendu:   # tour fait a la main dans le jeu, ou reponse arrivee trop tard
            d = T.json_ou_none(msg[2])
            if isinstance(d, dict) and d.get("LWET") == 1:
                self._noter_historique(d)
                self._noter_niveau(d)
            return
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
        """Une serie ou des boites, demandees ou en cours : les autres modules laissent la place."""
        return self._en_cours() or en_attente() or self._ouvre() or boites_en_attente()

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

    def pause(self):
        """Secondes a attendre avant le tour suivant."""
        return PAUSE_REFUS if self.refus else PAUSE

    async def passer(self):
        """Un pas de la serie : la demande, puis un tour par appel. Ensuite les boites, pareil."""
        try:
            if self._en_cours() or en_attente():
                await self._pas()
            else:
                await self._pas_boites()
        except T.ConnexionChromePerdue:
            raise
        except (asyncio.TimeoutError, T.ErreurCDP):
            if self._en_cours():
                self._finir("erreur", SANS_REPONSE)
            if self._ouvre():
                self._finir_boites("erreur", SANS_REPONSE_BOITES)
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
        self.attendu = True
        try:
            await self.jeu.envoyer("lws", {"LWET": 1})
            rep = await self.jeu.attendre("lws", DELAI)
        finally:
            self.attendu = False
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
        self._noter_historique(d)
        self._noter_niveau(d)
        for x in filter(None, map(lire_lot, d.get("R") or [])):
            cumuler(s["gagnes"], x, gros)
            s["derniers"] = ([dict(x, gros=gros, tour=s["faits"], case=entier(d.get("WC")))] + s["derniers"])[:DERNIERS]
            if gros:
                self.sortie("[ROUE] GROS LOT au tour %d : %d x %s." % (s["faits"], x["n"], sans_accents(x["nom"])))
        return gros

    # ---- boites de granit (02/01)
    def boites(self):
        """{numero: nombre} pour les 4 boites de granit, ou None : pas encore donne par le jeu."""
        b = getattr(self.jeu, "boites", None)
        return None if b is None else {k: b.get(k, 0) for k in GRANIT}

    def cles(self):
        """Avancement jusqu'a la prochaine cle et cles en stock (rare, epique, legendaire ; la commune est gratuite)."""
        f = getattr(self.jeu, "monnaie", None)
        return {"avance": getattr(self.jeu, "avance_cle", None), "sur": BOITES_PAR_CLE, "stock": {c: f(c) if f else None for c in list(CLES.values())[1:]}}

    def _ouvre(self):
        return bool(self.ouverture) and self.ouverture.get("etat") == "en_cours"

    async def _lire_boites(self):
        self.demande_boites = self.horloge()
        await self.jeu.vider()
        await self.jeu.envoyer("gls", {})
        return await self.jeu.attendre("gls", DELAI)

    def _finir_boites(self, etat, raison):
        o = self.ouverture
        o.update(etat=etat, raison=raison, fin=round(self.horloge()))
        self.sortie("[ROUE] boites de granit : %d ouverte(s) sur %d." % (sum(o["faites"].values()), sum(o["demandes"].values())))

    async def _commencer_boites(self):
        d = _lire_json(FICHIER_BOITES).get("boites")
        voulu = {str(k): d[str(k)] for k in GRANIT if (entier(d.get(str(k))) or 0) > 0} if isinstance(d, dict) else {}
        if not voulu:
            return _effacer(FICHIER_BOITES)
        self.refus = 0
        self.ouverture = {"etat": "en_cours", "raison": None, "demandes": voulu, "faites": {k: 0 for k in voulu}, "debut": round(self.horloge()), "fin": None, "gagnes": []}
        self.sauver()
        _effacer(FICHIER_BOITES)
        self.sortie("[ROUE] %d boite(s) de granit a ouvrir." % sum(voulu.values()))
        if await self._lire_boites() is None or self.boites() is None:
            self._finir_boites("erreur", "Le jeu n'a pas donné le nombre de tes boîtes. Réessaie dans un instant.")

    async def _pas_boites(self):
        """Un type de boites d'un coup si le joueur les veut toutes, sinon une boite par appel."""
        if boites_en_attente() and not self._ouvre():
            await self._commencer_boites()
        if not self._ouvre():
            return
        o = self.ouverture
        if os.path.exists(FICHIER_STOP):
            _effacer(FICHIER_STOP)
            return self._finir_boites("arrete", "Arrêtée à ta demande.")
        stock = self.boites()
        suite = next((k for k in GRANIT if o["faites"].get(str(k), 0) < o["demandes"].get(str(k), 0) and stock[k] > 0), None)
        if suite is None:
            manque = sum(o["faites"].values()) < sum(o["demandes"].values())
            return self._finir_boites("fini", "Tu n'as plus assez de boîtes pour ouvrir tout ce que tu avais demandé." if manque else None)
        reste = o["demandes"][str(suite)] - o["faites"][str(suite)]
        toutes = reste >= stock[suite]
        await self.jeu.vider()
        avant = self.jeu.boites
        await self.jeu.envoyer("ole", {"LID": suite, "CID": CLE_COMMUNE, "ALL": 1 if toutes else 0})
        rep = await self.jeu.attendre("ole", DELAI)
        if rep is None:
            return self._finir_boites("erreur", SANS_REPONSE_BOITES)
        d = T.json_ou_none(rep[2]) if rep[1] == 0 else None
        if not isinstance(d, dict) or d.get("LID") != suite:
            self.refus += 1
            self.sortie("[ROUE] ouverture refusee par le jeu (code %s)." % rep[1])
            if self.refus >= REFUS_MAX:
                self._finir_boites("erreur", "Le jeu refuse d'ouvrir cette boîte (code %s)." % rep[1])
            return
        self.refus = 0
        n = stock[suite] if toutes else 1
        o["faites"][str(suite)] += n
        if self.jeu.boites is avant:                             # le nouveau compte (gls) arrive juste apres la reponse
            self.jeu.boites = {**avant, suite: stock[suite] - n}
            self.jeu.avance_cle = entier(d.get("KBS"))
        for lot in d.get("LTRR") or []:
            for x in filter(None, map(lire_lot, lot if isinstance(lot, list) else [])):
                cumuler(o["gagnes"], x, False)
        for c in d.get("KTR") or []:
            if isinstance(c, dict) and c.get("ID") in CLES:
                cumuler(o["gagnes"], nommer(CLES[c["ID"]], None, entier(c.get("AMT")) or 1), False)
        if all(o["faites"][k] >= o["demandes"][k] for k in o["demandes"]):
            self._finir_boites("fini", None)

    def fermer(self):
        """Le bot s'arrete."""
        if self._ouvre():
            self._finir_boites("arrete", "Le bot s'est arrêté.")
        _effacer(FICHIER_BOITES)
        if self._en_cours():
            self._finir("arrete", "Le bot s'est arrêté.")
        _effacer(FICHIER_DEMANDE)
        self.sauver()

    # ---- pour la page
    async def calme(self, calme):
        """Aucun module n'a rien a faire : la roue est-elle la ? Seulement si sa page est ouverte."""
        t = self.horloge()
        roue_a_lire = t - max(self.demande, self.lu) >= FRAIS
        boites_a_lire = self.boites() is None and t - self.demande_boites >= FRAIS
        if calme < CALME or self.jeu is None or not (roue_a_lire or boites_a_lire):
            return
        try:
            if abs(t - os.path.getmtime(FICHIER_PAGE)) > PAGE_OUVERTE:
                return
        except OSError:
            return
        try:
            if boites_a_lire:
                await self._lire_boites()
            if roue_a_lire:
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
                            "tours_niveau": tours_du_niveau(self.niveau), "gros": gros_lots(self.jeu_de_lots), "serie": self.serie,
                            "boites": self.boites(), "cles": self.cles(), "ouverture": self.ouverture}, ensure_ascii=False)
        if texte == self.dernier:
            return
        try:
            _ecrire(FICHIER, texte)
            self.dernier = texte
        except OSError:
            pass
