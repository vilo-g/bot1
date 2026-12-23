#!/usr/bin/env python3
"""
transferts.py : module TRANSFERTS - repartit les ressources entre les royaumes, avec le moins de passe-temps possible.
Regles completes et mesures : docs/module-transferts.md.

Ce que le jeu impose (verifie dans son code, 23/12) :
  - un seul envoi a la fois vers un meme royaume : tant qu'il roule, le jeu n'en accepte pas d'autre ;
  - deux familles : bois et pierre d'un cote ; charbon, huile, verre et fer de l'autre (miel et hydromel : pas geres). Un envoi ne
    contient qu'une famille (code 2 sinon), mais toutes ses ressources partent ensemble, limitees par la place a l'arrivee ;
  - une taxe au depart (25 % vers le vert, moins avec les recherches), lue sur le premier envoi vers chaque royaume ;
  - 1 h 36 a 2 h de trajet ; un passe-temps le raccourcit.
Ce qui part (demandes du 08/11 et du 23/12) :
  - chaque royaume a sa ressource speciale : vert = fer, glacier = charbon, sables = huile, pics de feu = verre. Elle arrive
    dans son royaume (tours, fiefs) ; le bot l'envoie dans les autres royaumes qui en manquent ;
  - bois et pierre : depuis les royaumes ou le module tours tourne (il les remplit), des que l'un des deux y est plein, vers les
    royaumes ou le module tours ne tourne pas ;
  - ce que le module materiaux consomme : s'il en reste pour moins de 6 h dans son chateau, tout royaume qui en a peut l'envoyer,
    et elle n'est plus envoyee ailleurs. La plus pressee part d'abord ; bois et pierre voyagent ensemble ;
  - ce qu'il faut au module materiaux au vert (de quoi remplir 2 fois ses 6 emplacements par batiment) n'en sort jamais (13/11).
Passe-temps (23/12) : seulement si un batiment du module materiaux allait s'arreter avant l'arrivee, juste assez pour qu'il
continue, et si les autres royaumes ont de quoi tenir ensuite (sinon il s'arreterait quand meme). Option "toujours" : chaque envoi
est accelere jusqu'au bout, comme avant. Ils sont combines pour en gacher le moins possible.
Messages du jeu (capture du 08/11) : dcl (ressources et capacites de tous les chateaux, tous royaumes), kpi (royaumes
debloques, envois en cours RT), kgt (envoi : chateau source, royaume source, royaume cible, liste [ressource, quantite]),
msk (passe-temps MS5 = 1 h sur l'envoi en cours vers un royaume).
"""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tours   # noqa: E402
from tours import ArretModule, ROYAUMES, duree  # noqa: E402

T = tours.T
RUBRIQUE = "transferts"
SPECIALE = {0: "I", 2: "C", 1: "O", 3: "G"}         # vert fer, glacier charbon, sables huile, feu verre
ORDRE = (0, 2, 1, 3)                               # vert, glacier, sables, pics de feu
BASE = ("W", "S")
FAMILLES = (BASE, ("C", "O", "G", "I"))            # ce que le jeu accepte dans un meme envoi
NOMS_RES = {"W": "bois", "S": "pierre", "I": "fer", "C": "charbon", "O": "huile", "G": "verre"}
PLEIN = 0.98                                       # bois/pierre "pleins" a partir de 98 % de la capacite
MIN_ENVOI = 10000
PAUSE = 300                                        # verification toutes les 5 min
PAUSE_REFUS = 3600                                 # envoi refuse par le jeu : pas de nouvel essai entre ces deux royaumes avant 1 h
PASSES = {"MS1": 60, "MS2": 300, "MS3": 600, "MS4": 1800, "MS5": 3600}   # capture du 12/11 (msk MST)
NOMS_PASSES = {"MS1": "1 min", "MS2": "5 min", "MS3": "10 min", "MS4": "30 min", "MS5": "1 h"}
PASSES_DEFAUT = ["MS5"]
MAX_PASSES_PAR_ENVOI = 20
TRAJET = 5760                   # duree d'un envoi tant qu'on n'en a pas vu partir un
MARGE = 600                     # ce qui manque au module materiaux arrive au moins 10 min avant
AVANCE = 6 * 3600               # moins de 6 h d'avance : tout royaume qui a la ressource peut en envoyer, et elle n'en part plus
TENIR = 1.5                     # passe-temps seulement si cet envoi et les autres royaumes couvrent 1,5 trajet de consommation
HORIZON = 48 * 3600             # previsions du module materiaux
ENVOIS_PAR_PASSAGE = 12
REMPLISSAGES_GARDES = 2         # module materiaux : de quoi remplir 2 fois les 6 emplacements de chaque batiment, garde au vert


def reserve_materiaux(cfg_mat, recettes):
    """Ressources du chateau (bois, pierre, charbon, huile, verre, fer) que le module materiaux consomme au vert :
    {ressource: quantite} = pour chaque batiment, le plus gros cout des cases choisies x 6 emplacements x 2."""
    import materiaux
    total = {}
    for partie in materiaux.PARTIES:
        cases = [c for c in (cfg_mat.get(partie) or {}).get("cases") or [] if c]
        pire = {}
        for c in cases:
            typ = materiaux.MANUELS.get(c.get("manuel"))
            for r in recettes.values():
                if r["groupe"] == c.get("groupe") and r["type"] == typ:
                    for k, q in r["couts"].items():
                        if k in materiaux.RESSOURCES_CHATEAU:
                            pire[k] = max(pire.get(k, 0), q)
        for k, q in pire.items():
            total[k] = total.get(k, 0) + q * materiaux.CASES * REMPLISSAGES_GARDES
    return total


def nom_monde(kid):
    return ROYAUMES.get(kid, "royaume %s" % kid)


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def config_valide(cfg):
    try:
        m = cfg.get("min_envoi", MIN_ENVOI)
        p = cfg.get("passes", PASSES_DEFAUT)
        return (isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 100000000 and isinstance(cfg.get("accelerer", False), bool)
                and isinstance(cfg.get("toujours", False), bool)
                and isinstance(p, list) and all(x in PASSES for x in p) and (p or not cfg.get("accelerer")))
    except AttributeError:
        return False


def resume_config(cfg):
    passes = ", ".join(NOMS_PASSES[x] for x in sorted(cfg.get("passes", PASSES_DEFAUT), key=PASSES.get, reverse=True))
    return ["ressource speciale de chaque royaume (vert fer, glacier charbon, sables huile, feu verre) envoyee dans les royaumes "
            "qui en manquent",
            "bois et pierre : depuis les royaumes des tours quand ils y sont pleins, vers les royaumes sans tours",
            "d'abord ce que le module materiaux consomme, depuis tout royaume qui en a assez",
            "envois de %s au moins, toutes les ressources possibles ensemble ; %s" % (fmt(cfg.get("min_envoi", MIN_ENVOI)),
            "jamais acceleres (1 h 36 a 2 h de trajet)" if not cfg.get("accelerer")
            else "chaque envoi accelere avec les passe-temps %s" % passes if cfg.get("toujours")
            else "passe-temps (%s) seulement si le module materiaux allait s'arreter" % passes)]


def lire_stocks(payload):
    """Reponse dcl -> {royaume: [{"id", "res": {W,S,F,C,O,G,I}, "max": {...}}]}."""
    d = T.json_ou_none(payload)
    out = {}
    for k in (d or {}).get("C") or [] if isinstance(d, dict) else []:
        if not isinstance(k, dict) or not isinstance(k.get("KID"), int):
            continue
        for a in k.get("AI") or []:
            if not isinstance(a, dict) or not isinstance(a.get("AID"), int):
                continue
            g = a.get("gpa") or {}
            res = {r: int(a.get(r) or 0) for r in NOMS_RES}
            mx = {r: int(g.get("MR" + r) or 0) for r in NOMS_RES}
            out.setdefault(k["KID"], []).append({"id": a["AID"], "res": res, "max": mx})
    return out


def lire_kpi(d):
    """Infos des transferts -> (royaumes debloques, {royaume cible: {ressource: quantite en route}}, {royaume: secondes restantes})."""
    d = d if isinstance(d, dict) else {}
    if isinstance(d.get("kpi"), dict):
        d = d["kpi"]
    ouverts = {e["KID"] for e in d.get("UL") or [] if isinstance(e, dict) and e.get("U") == 1 and isinstance(e.get("KID"), int)}
    en_route, restant = {}, {}
    for e in d.get("RT") or []:
        if isinstance(e, dict) and isinstance(e.get("KID"), int):
            for r, q in e.get("G") or []:
                en_route.setdefault(e["KID"], {}).setdefault(r, 0)
                en_route[e["KID"]][r] += int(q)
            restant[e["KID"]] = e.get("RS") or 0
    return ouverts, en_route, restant


def combinaison(restant, durees, gagner=None):
    """Passe-temps qui raccourcissent de `gagner` secondes au moins (defaut : tout) un trajet de `restant` secondes : d'abord le
    moins de temps gache apres l'arrivee, puis le moins de passe-temps, puis les plus courts.
    durees : {code: secondes}. -> liste de codes, du plus long au plus court ([] si rien a couvrir ou aucun passe-temps)."""
    if restant <= 0 or not durees or (gagner is not None and gagner <= 0):
        return []
    m = {c: v // 60 for c, v in durees.items()}
    fin = -(-int(restant) // 60)
    cible = fin if gagner is None else min(fin, -(-int(gagner) // 60))
    haut = fin + max(m.values())
    meilleur = [None] * (haut + 1)                     # meilleur[s] = liste la plus courte qui fait exactement s minutes
    meilleur[0] = []
    for total in range(1, haut + 1):
        for c, v in m.items():
            if v <= total and meilleur[total - v] is not None:
                essai = meilleur[total - v] + [c]
                if meilleur[total] is None or len(essai) < len(meilleur[total]):
                    meilleur[total] = essai
    bons = [(max(0, total - fin), len(meilleur[total]), total) for total in range(cible, haut + 1) if meilleur[total] is not None]
    return sorted(meilleur[min(bons)[2]], key=lambda c: -durees[c]) if bons else []


def principal(chateaux):
    """Chateau d'un royaume qui recoit les envois et dont on compare le remplissage : celui qui a la plus grande capacite."""
    return max(chateaux, key=lambda c: (sum(c["max"].values()), c["id"]))


# ------------------------------------------------------------------ ce que le module materiaux va consommer (23/12)
def manques_a_venir(chantiers, stock, horizon=HORIZON):
    """Si rien n'arrive, quand un batiment voudra-t-il lancer une fabrication choisie sans avoir de quoi ? -> {ressource: secondes}.
    Les cases passent a tour de role ; chacune doit commencer quand une ligne de production n'a plus rien a faire. Chaque ressource
    est comptee comme si les autres ne manquaient pas : un envoi pour l'huile emporte ainsi le charbon qui manquera juste apres."""
    dates = {}
    for ch in chantiers:
        fins, reste, i = sorted(ch["fins"]), dict(stock), 0
        while fins[0] <= horizon:
            couts, temps = ch["suite"][i % len(ch["suite"])]
            for r, q in couts.items():
                if reste.get(r, 0) >= q:
                    reste[r] -= q
                else:
                    dates[r] = min(dates.get(r, fins[0]), fins[0])
            fins[0] += temps
            fins.sort()
            i += 1
    return dates


def analyser(chantiers, stock, en_route=None):
    """-> {"dates": manques si rien n'arrive, "apres": manques une fois l'envoi en route arrive, "conso": {ressource: quantite par
    seconde}, "vitales": {ressource: nom du batiment} dont la moitie des cases au moins a besoin}."""
    conso, vitales = {}, {}
    for ch in chantiers:
        temps = sum(d for _, d in ch["suite"])
        besoin = [r for couts, _ in ch["suite"] for r in couts]
        for couts, _ in ch["suite"]:
            for r, q in couts.items():
                conso[r] = conso.get(r, 0) + q * len(ch["fins"]) / temps
        vitales.update({r: ch["nom"] for r in besoin if 2 * besoin.count(r) >= len(ch["suite"])})
    return {"dates": manques_a_venir(chantiers, stock), "conso": conso, "vitales": vitales,
            "apres": manques_a_venir(chantiers, {r: q + (en_route or {}).get(r, 0) for r, q in stock.items()})}


AUCUN = {"dates": {}, "apres": {}, "conso": {}, "vitales": {}}


def plan_transferts(stocks, ouverts, en_route, royaumes_tours, bloques=(), min_envoi=MIN_ENVOI, reserves=None, besoins=None,
                    arrive=None, occupes=(), trajet=TRAJET, refuses=()):
    """Prochain envoi vers chaque royaume libre -> [(chateau source, royaume source, royaume cible, [[ressource, quantite], ...])],
    la ressource la plus pressee en tete de liste.
    reserves : {royaume: {ressource: quantite}} gardee dans le chateau principal du royaume (jamais envoyee).
    besoins : {royaume: analyser(...)} du module materiaux ; arrive : {royaume: part qui arrive, taxe deduite} ;
    occupes : royaumes vers lesquels un envoi roule deja ; trajet : secondes ; refuses : (source, cible) refuses par le jeu."""
    besoins, arrive = besoins or {}, arrive or {}
    dispo = {k: {c["id"]: dict(c["res"]) for c in cs} for k, cs in stocks.items()}
    for k, res in (reserves or {}).items():
        if k in stocks:
            p = principal(stocks[k])
            for r, q in res.items():
                if r in dispo[k][p["id"]]:
                    dispo[k][p["id"]][r] = max(0, dispo[k][p["id"]][r] - q)
    actifs = [k for k in ORDRE if k in stocks and k in ouverts and k not in bloques]
    pleins = {k for k in actifs if k in royaumes_tours
              and any(p["max"][r] and p["res"][r] >= PLEIN * p["max"][r] for p in [principal(stocks[k])] for r in BASE)}
    petit = max(1, min_envoi // 20)                     # moins que ca ne vaut pas une ligne dans l'envoi

    def manque_bientot(r, k):
        return besoins.get(k, AUCUN)["apres"].get(r, HORIZON) < AVANCE

    def peut_partir(r, src, dst):
        if any(manque_bientot(r, k) for k in besoins if k != dst):
            return False                                # le module materiaux l'attend ailleurs
        return r == SPECIALE[src] or manque_bientot(r, dst) or (r in BASE and src in pleins and dst not in royaumes_tours)

    def equilibre(r, c, p, taux):
        """Quantite qui remplit autant (en %) le chateau p que le chateau c, d'ou elle part."""
        if not c["max"][r] or not p["max"][r]:
            return 0
        ecart = c["res"][r] / c["max"][r] - p["res"][r] / p["max"][r]
        return max(0, int(ecart / (1 / c["max"][r] + taux / p["max"][r])))

    plan = []
    for dst in sorted(actifs, key=lambda k: k not in besoins):          # le chateau du module materiaux d'abord
        if dst in occupes:
            continue
        p, b, taux = principal(stocks[dst]), besoins.get(dst, AUCUN), arrive.get(dst, 1)
        manque = {r: max(0, p["max"][r] - p["res"][r] - (en_route.get(dst) or {}).get(r, 0)) for r in NOMS_RES}
        choix = []
        for src in actifs:
            for famille in FAMILLES if src != dst and (src, dst) not in refuses else ():
                sortes = [r for r in famille if peut_partir(r, src, dst)]
                for c in stocks[src]:
                    res = dispo[src][c["id"]]
                    g = {r: min(res[r], int(manque[r] / taux)) for r in sortes}
                    if sum(q for q in g.values() if q >= petit) < min_envoi:
                        continue
                    if famille == BASE:                 # le voyage a lieu : l'autre en profite si elle manque plus la-bas qu'ici
                        g.update({r: min(res[r], int(manque[r] / taux), equilibre(r, c, p, taux)) for r in BASE if r not in g})
                    choix.append((c["id"], src, {r: q for r, q in g.items() if q >= petit}))
        if not choix:
            continue
        # ce qui manquera le premier au module materiaux, si un royaume en a assez pour que l'envoi en vaille la peine (la moitie de
        # ce qui sera consomme pendant le trajet) ; une ressource qui ne sert qu'a une ou deux cases peut attendre plus longtemps
        presse, dates = None, b["apres"]
        pressees = [(dates[r] + (0 if r in b["vitales"] else 2 * trajet), r) for _, _, g in choix for r, q in g.items()
                    if r in dates and q >= max(min_envoi, b["conso"][r] * trajet / 2 / taux)]
        if pressees:
            presse = min(pressees)[1]
            mieux = max(g.get(presse, 0) for _, _, g in choix)
            choix = [c for c in choix if 2 * c[2].get(presse, 0) >= mieux]
        cid, src, g = max(choix, key=lambda c: sum(q if r in dates or not dates else q / 4 for r, q in c[2].items()))
        for r, q in g.items():
            dispo[src][cid][r] -= q
        plan.append((cid, src, dst, [[r, q] for r, q in sorted(g.items(), key=lambda x: (x[0] != presse, -x[1]))]))
    return plan


class ModuleTransferts:
    NOM_MODULE = "TRANSFERTS"

    def __init__(self, jeu, cfg, partage=None, sortie=print, horloge=time.time, simulation=False, royaumes_tours=None):
        self.jeu, self.cfg, self.sortie, self.horloge, self.simulation = jeu, cfg, sortie, horloge, simulation
        self.partage = partage or tours.Partage()
        self.royaumes_tours = royaumes_tours          # None = lu dans la config des tours si le module tours est lance
        self.nb_attaques = 0
        self.nb_transferts = 0
        self.plus_de_passes = False
        self.stock = {}             # passe-temps -> stock vu dans le jeu (message sce apres chaque utilisation, 14/11)
        self.refuses = set()        # passe-temps refuses au dernier essai (pour ne pas repeter le message) ; reessayes a l'envoi suivant
        self._ecouteur = isinstance(getattr(jeu, "ecouteurs", None), list)
        if self._ecouteur:
            jeu.ecouteurs.append(self._lire_sce)
        self.reserve_vert = None    # module materiaux : ressources gardees au vert (calcule au premier passage)
        # ce que le bot sait a ce passage, tenu a jour apres chaque envoi et chaque passe-temps
        self.stocks, self.ouverts, self.en_route, self.restant = {}, set(), {}, {}
        self.envois_refuses = {}    # (source, cible) -> pas de nouvel essai avant
        self.une_seule = set()      # familles que le jeu n'accepte qu'une ressource a la fois (refusee a plusieurs, acceptee seule)
        self.passes_refuses = {}    # royaume -> le jeu refuse les passe-temps sur l'envoi en route : plus rien avant son arrivee
        self.chantiers = []         # ce que le module materiaux va consommer (voir materiaux.besoins)
        self.arrive = {}            # royaume -> part des ressources qui arrive (taxe du jeu, lue sur le premier envoi)
        self.trajet = TRAJET        # duree d'un envoi, lue au dernier depart
        self.dits = set()

    def _tours(self):
        if self.royaumes_tours is not None:
            return set(self.royaumes_tours)
        if tours.ModuleTours.NOM_MODULE not in self.partage.commandants:
            return set()
        return set((tours.lire_config().get("tours") or {}).get("royaumes") or [])

    def _reserve_vert(self):
        if self.reserve_vert is None:
            self.reserve_vert = {}
            if "MATERIAUX" in self.partage.commandants:
                try:
                    import materiaux
                    recettes, _ = materiaux.charger_recettes()
                    self.reserve_vert = reserve_materiaux(tours.lire_config().get("materiaux") or {}, recettes)
                except (OSError, ValueError, KeyError, ImportError):
                    self.reserve_vert = {}
                if self.reserve_vert:
                    self.sortie("   module materiaux actif : gardes au vert (jamais envoyes) : %s."
                                % ", ".join("%s %s" % (fmt(q), NOMS_RES.get(r, r)) for r, q in sorted(self.reserve_vert.items())))
        return self.reserve_vert

    def _lire_sce(self, msg):
        """Message sce du jeu : stock d'un passe-temps apres utilisation (par ce module ou un autre), ex. [["MS4",984]]."""
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
        except (TypeError, IndexError):
            return
        if cmd != "sce" or code != 0 or not isinstance(payload, str):
            return
        d = T.json_ou_none(payload)
        for e in d if isinstance(d, list) else []:
            if isinstance(e, list) and len(e) == 2 and e[0] in PASSES and isinstance(e[1], int) and not isinstance(e[1], bool):
                self.stock[e[0]] = e[1]

    async def _demander(self, cmd, donnees, delai=10):
        await self.jeu.vider()
        await self.jeu.envoyer(cmd, donnees)
        return await self.jeu.attendre(cmd, delai)

    # ------------------------------------------------------------------ passage
    async def cycle(self):
        rep = await self._demander("dcl", {"CD": 1}, 15)
        self.stocks = lire_stocks(rep[2]) if rep and rep[1] == 0 else {}
        if not self.stocks:
            self.sortie("ressources des chateaux pas recues : nouvel essai dans 1 min.")
            return 60
        rep = await self._demander("kpi", {})
        if not rep or rep[1] != 0:
            self.sortie("envois en cours pas recus : nouvel essai dans 1 min.")
            return 60
        ouverts, self.en_route, restant = lire_kpi(T.json_ou_none(rep[2]))
        self.restant = {k: rs for k, rs in restant.items() if rs > 0}
        self.ouverts = ouverts or set(self.stocks)
        await self._lire_chantiers()
        if not self.cfg.get("toujours") and not self.partage.urgence_prioritaire(self.NOM_MODULE):
            for dst in list(self.restant):
                await self._presser(dst)                   # deja en route : le module materiaux peut-il l'attendre ?
        for _ in range(ENVOIS_PAR_PASSAGE):
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                self._annoncer()
                return 5                                   # attaque ou forteresse d'abord : la suite au passage suivant
            plan = plan_transferts(self.stocks, self.ouverts, self.en_route, self._tours(), tours.royaumes_attaques(self.partage),
                                   self.cfg.get("min_envoi", MIN_ENVOI), reserves={0: self._reserve_vert()},
                                   besoins=self._besoins(), arrive=self.arrive, occupes=set(self.restant), trajet=self.trajet,
                                   refuses={x for x, fin in self.envois_refuses.items() if fin > self.horloge()})
            if not plan:
                break
            await self._envoyer(*plan[0])
        self._annoncer()
        return max(30, min([PAUSE] + [rs + 5 for rs in self.restant.values()]))   # la voie libre sert tout de suite

    async def _lire_chantiers(self):
        lire = self.partage.besoins.get("MATERIAUX")
        lus = await lire() if lire else []
        if lus is not None:                                # None : pas de reponse du jeu, on garde les derniers connus
            self.chantiers = [ch for ch in lus if ch["royaume"] in self.stocks
                              and principal(self.stocks[ch["royaume"]])["id"] == ch["chateau"]]     # la ou les envois arrivent

    def _besoins(self):
        """{royaume: analyser(...)} pour les chateaux du module materiaux."""
        return {k: analyser([ch for ch in self.chantiers if ch["royaume"] == k], principal(self.stocks[k])["res"],
                            self.en_route.get(k))
                for k in {ch["royaume"] for ch in self.chantiers} if k in self.stocks}

    def _ailleurs(self, r, dst):
        """Ce que les autres royaumes peuvent faire arriver de cette ressource (seulement ceux qui en ont assez pour un envoi)."""
        mini, bloques = self.cfg.get("min_envoi", MIN_ENVOI), tours.royaumes_attaques(self.partage)
        return self.arrive.get(dst, 1) * sum(c["res"][r] for k in self.ouverts if k in ORDRE and k != dst and k not in bloques
                                             for c in self.stocks.get(k, []) if c["res"][r] >= mini)

    def _suffit(self, b, r, quantite):
        """Assez pour tenir pendant les envois suivants ? Sinon un passe-temps ne ferait que repousser l'arret du batiment."""
        return quantite >= b["conso"][r] * self.trajet * TENIR

    def _a_gagner(self, dst):
        """Secondes a gagner sur l'envoi en route vers dst pour qu'aucun batiment ne s'arrete -> (secondes, raison) ; 0 = aucun
        passe-temps (raison : ce qui manque partout, "" s'il arrive a temps). Ce qu'il n'apporte pas compte aussi : l'envoi suivant
        ne peut partir qu'apres lui."""
        restant, pire = self.restant.get(dst, 0), (0, "")
        b = self._besoins().get(dst, AUCUN)
        for r, nom in b["vitales"].items():
            quand = b["dates"].get(r)
            if quand is None or restant <= quand - MARGE:
                continue
            if self._suffit(b, r, (self.en_route.get(dst) or {}).get(r, 0) + self._ailleurs(r, dst)):
                pire = max(pire, (restant - max(0, quand - MARGE), "%s bientot a court de %s" % (nom, NOMS_RES[r])))
            elif not pire[0]:
                pire = (0, NOMS_RES[r])
        return pire

    def _annoncer(self):
        """Pour le module materiaux : quand arrive ce qui lui manque, en route ou au prochain envoi."""
        maintenant, annonces = self.horloge(), {}
        passes = self.cfg.get("accelerer") and self._passes_en_stock()
        for dst, b in self._besoins().items():
            reste = self.restant.get(dst, 0)
            res = {r: (maintenant + reste, q) for r, q in (self.en_route.get(dst) or {}).items()} if reste else {}
            for r, quand in b["apres"].items():
                q = self._ailleurs(r, dst)
                if q and r not in res:
                    suivant = reste + self.trajet
                    if passes and r in b["vitales"] and self._suffit(b, r, q):
                        suivant = min(suivant, max(0, quand - MARGE))
                    res[r] = (maintenant + suivant, q)
            annonces[dst] = res
        self.partage.arrivages = annonces

    # ------------------------------------------------------------------ envoi
    async def _envoyer(self, cid, src, dst, g):
        def texte():
            return ", ".join("%s %s" % (fmt(q), NOMS_RES[r]) for r, q in g)
        if self.simulation:
            self.sortie("[SIMULATION] envoi %s -> %s : %s." % (nom_monde(src), nom_monde(dst), texte()))
            self.restant[dst] = self.trajet
            return
        famille = next(f for f in FAMILLES if g[0][0] in f)
        if famille in self.une_seule:
            g = g[:1]
        ensemble = g
        for essai in range(3):
            rep = await self._demander("kgt", {"SCID": cid, "SKID": src, "TKID": dst,
                                               "G": sorted(g, key=lambda x: famille.index(x[0]))})     # l'ordre du jeu
            if rep and rep[1] == 0:
                if g != ensemble and g == ensemble[:1] and famille != BASE:      # bois et pierre partent bien ensemble (vu en jeu)
                    self.une_seule.add(famille)
                await self._parti(cid, src, dst, g, rep, texte())
                return
            # refus : un envoi vers ce royaume encore en route (le jeu n'en accepte qu'un a la fois par royaume) -> on attend
            rep_kpi = await self._demander("kpi", {})
            _, en_route, restant = lire_kpi(T.json_ou_none(rep_kpi[2]) if rep_kpi and rep_kpi[1] == 0 else None)
            if dst in restant:
                if essai == 0 and restant[dst] <= 15:            # envoi accelere en train d'arriver : quelques secondes
                    await asyncio.sleep(restant[dst] + 3)
                    continue
                self.restant[dst], self.en_route[dst] = max(1, restant[dst]), en_route.get(dst) or {}
                self.sortie("   transfert %s -> %s en attente : un envoi vers le %s est deja en route (%s) ; au passage suivant."
                            % (nom_monde(src), nom_monde(dst), nom_monde(dst), duree(restant[dst])))
                return
            if essai < 2 and len(g) > 1:
                g = g[:1]                                  # refuse a plusieurs : la plus pressee toute seule
            elif essai < 2 and g[0][1] >= 2 * MIN_ENVOI:
                g = [[r, q // 2] for r, q in g]            # refuse : peut-etre trop d'un coup -> moitie
            else:
                break
        pause = PAUSE_REFUS if rep else PAUSE
        self.envois_refuses[(src, dst)] = self.horloge() + pause
        self.sortie("   transfert %s -> %s refuse par le jeu (%s : %s) ; nouvel essai dans %s." % (
            nom_monde(src), nom_monde(dst), "code %s" % rep[1] if rep else "pas de reponse", texte(), duree(pause)))

    async def _parti(self, cid, src, dst, g, rep, texte):
        """Envoi accepte : ce que le bot sait des stocks et des trajets est tenu a jour, puis passe-temps si besoin."""
        self.nb_transferts += 1
        _, en_route, restant = lire_kpi(T.json_ou_none(rep[2]))
        self.restant[dst] = self.trajet = restant.get(dst) or self.trajet
        self.en_route[dst] = en_route.get(dst) or {r: int(q * self.arrive.get(dst, 1)) for r, q in g}
        part = sum(self.en_route[dst].values()) / sum(q for _, q in g)
        if 0 < part <= 1:                                  # arrondi au-dessus : ne jamais depasser la place qui reste la-bas
            self.arrive[dst] = min(1, int(part * 1000 + 0.999) / 1000)
        for c in self.stocks.get(src, []):
            if c["id"] == cid:
                for r, q in g:
                    c["res"][r] = max(0, c["res"][r] - q)
        self.sortie("TRANSFERT %s -> %s : %s (arrivee dans %s)." % (nom_monde(src), nom_monde(dst), texte, duree(self.trajet)))
        await self._presser(dst)

    # ------------------------------------------------------------------ passe-temps
    def _passes_en_stock(self):
        choisis = [c for c in self.cfg.get("passes", PASSES_DEFAUT) if c in PASSES]
        tours.stock_passes(self.jeu, self.stock, choisis)
        return {c: PASSES[c] for c in choisis if self.stock.get(c, 1) > 0}

    async def _presser(self, dst):
        """Passe-temps sur l'envoi en route vers dst : jusqu'au bout avec l'option "toujours", sinon juste ce qu'il faut pour que le
        module materiaux ne s'arrete pas."""
        if (not self.cfg.get("accelerer") or dst in tours.royaumes_attaques(self.partage)
                or self.passes_refuses.get(dst, 0) > self.horloge()):
            return
        gagner, raison = (None, "") if self.cfg.get("toujours") else self._a_gagner(dst)
        if gagner == 0:
            if raison not in self.dits:
                self.dits.add(raison)
                self.sortie("   pas de passe-temps : %s." % (
                    "pas assez de %s dans les autres royaumes pour continuer ensuite" % raison if raison
                    else "rien ne presse (le bot en utilise si le module materiaux allait s'arreter)"))
            return
        if await self._accelerer(dst, self.restant.get(dst), gagner, raison):
            for r, q in (self.en_route.pop(dst, None) or {}).items():      # arrive tout de suite : le royaume peut en recevoir un autre
                p = principal(self.stocks[dst]) if self.stocks.get(dst) else None
                if p and r in p["res"]:
                    p["res"][r] = max(p["res"][r], min(p["max"][r], p["res"][r] + q))
            self.restant.pop(dst, None)
            await asyncio.sleep(2)

    async def _accelerer(self, dst, restant=None, gagner=None, raison=""):
        """Passe-temps sur l'envoi en cours vers dst, combines pour gacher le moins de temps ; gagner : secondes a gagner (None =
        jusqu'a l'arrivee). -> True si l'envoi est arrive.
        Un passe-temps refuse est mis de cote pour CET envoi seulement (on complete avec les autres) et reessaye a l'envoi
        suivant : un refus passager ne le fait pas abandonner. Seul un stock a 0 vu dans le jeu (a la connexion, message sce ou
        code 335) le fait sauter sans essai, jusqu'a ce que le jeu en annonce de nouveau (14/11, 23/12)."""
        choisis = [c for c in self.cfg.get("passes", PASSES_DEFAUT) if c in PASSES]
        dispo = self._passes_en_stock()
        utilises = []
        if restant is None:
            rep = await self._demander("kpi", {})
            _, _, rs = lire_kpi(T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None)
            restant = rs.get(dst, 0)
        but = 0 if gagner is None else max(0, restant - gagner)        # trajet qu'il peut rester
        for _ in range(MAX_PASSES_PAR_ENVOI):
            plan = combinaison(restant, dispo, restant - but)
            if not plan:
                break
            code = plan[0]
            rep = await self._demander("msk", {"MST": code, "KID": str(dst), "TT": "2"})
            if not self._ecouteur:
                for m in list(getattr(self.jeu, "recus", None) or []):
                    self._lire_sce(m)                      # sans ecouteur (tests) : le stock est lu ici
            if rep and rep[1] == tours.CODE_PLUS_DE_PASSE:
                tours.noter_passe_vide(self.jeu, self.stock, code)
            dispo = {c: v for c, v in dispo.items() if self.stock.get(c, 1) > 0}   # dernier utilise (stock 0) : on passe aux autres
            if not rep or rep[1] != 0:
                dispo.pop(code, None)                      # pour cet envoi : on complete avec les autres
                if code not in self.refuses:
                    self.refuses.add(code)
                    vide = self.stock.get(code, 1) <= 0
                    self.sortie("   passe-temps %s refuse (%s)%s%s." % (
                        NOMS_PASSES[code], "code %s" % rep[1] if rep else "pas de reponse",
                        " : plus en stock" if vide else " : on reessaiera a l'envoi suivant",
                        ", on complete avec les autres" if dispo else ""))
                continue
            if code in self.refuses:
                self.refuses.discard(code)
                self.sortie("   passe-temps %s de nouveau accepte." % NOMS_PASSES[code])
            utilises.append(code)
            _, _, rs = lire_kpi(T.json_ou_none(rep[2]))
            restant = self.restant[dst] = rs.get(dst, 0)
            if restant <= but:
                break
        if utilises:
            self.plus_de_passes = False
            detail = ", ".join("%d x %s" % (utilises.count(c), NOMS_PASSES[c]) for c in sorted(set(utilises), key=lambda c: -PASSES[c]))
            if restant <= 0:
                self.sortie("   envoi accelere : arrive (%s)%s." % (detail, " ; " + raison if raison else ""))
            else:
                self.sortie("   envoi accelere (%s) : encore %s de trajet%s." % (detail, duree(restant), " ; " + raison if raison else ""))
        if restant > but and not dispo:
            self.passes_refuses[dst] = self.horloge() + restant
        if not utilises and restant > 0 and not dispo and not self.plus_de_passes:
            self.plus_de_passes = True
            if choisis and all(self.stock.get(c, 1) <= 0 for c in choisis):
                self.sortie("   plus aucun des passe-temps choisis en stock : envois pas acceleres (repris si le jeu en annonce de nouveaux).")
            else:
                self.sortie("   aucun passe-temps accepte pour cet envoi : pas accelere, nouvel essai au prochain envoi.")
        return restant <= 0


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "transferts"
LANCEUR_ETIQUETTE = "TRANSF"
LANCEUR_CLE = ModuleTransferts.NOM_MODULE
LANCEUR_PRIORITE = 30


def lanceur_config(args, lire=None, sortie=print):
    cfg = dict(tours.lire_config().get(RUBRIQUE) or {})
    cfg.setdefault("min_envoi", MIN_ENVOI)
    cfg.setdefault("accelerer", False)
    cfg.setdefault("toujours", False)
    cfg.setdefault("passes", list(PASSES_DEFAUT))
    if not config_valide(cfg):
        raise ArretModule("Module transferts : reglages invalides. Regle-le dans l'interface (page Transferts), puis relance.")
    cfg["commandants"] = []
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume_config(cfg):
        sortie("  - " + ligne)
    return cfg


def lanceur_ressources(cfg, sortie=print):
    return {}


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    return ModuleTransferts(jeu, cfg, partage=partage, sortie=sortie, simulation=args.simulation)
