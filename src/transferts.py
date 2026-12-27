#!/usr/bin/env python3
"""
transferts.py : module TRANSFERTS - repartit les ressources entre les royaumes, avec le moins de passe-temps possible.
Regles completes et mesures : docs/module-transferts.md.

Ce que le jeu impose (verifie dans son code, 23/12) :
  - un seul envoi a la fois vers un meme royaume : tant qu'il roule, le jeu n'en accepte pas d'autre ;
  - trois familles : bois, pierre et nourriture ; charbon, huile, verre et fer ; miel et hydromel (boeuf : pas gere). Un envoi ne
    contient qu'une famille (code 2 sinon), mais toutes ses ressources partent ensemble, limitees par la place a l'arrivee ;
  - il arrive toujours dans le chateau principal du royaume, jamais dans un avant-poste ;
  - une taxe au depart (25 % vers le vert, moins avec les recherches), lue sur le premier envoi vers chaque royaume ;
  - 1 h 36 a 2 h de trajet ; un passe-temps le raccourcit.
Ce qui part (demandes du 08/11 et du 23/12) :
  - d'abord les penuries de nourriture, de miel et d'hydromel : un royaume qui en perd et tombe a `penurie` % de sa place (0 =
    jamais) est rempli par le chateau qui peut tout envoyer d'un coup et qui en produit le plus. Si tous en perdent, celui qui
    peut tenir le plus longtemps partage, pour que tous les royaumes tiennent le plus longtemps possible ;
  - chaque royaume a sa ressource speciale : vert = fer, glacier = charbon, sables = huile, pics de feu = verre. Elle arrive
    dans son royaume (tours, fiefs) ; le bot l'envoie dans les autres royaumes qui en manquent ;
  - bois et pierre : depuis les royaumes ou le module tours tourne (il les remplit), des que l'un des deux y est plein, vers les
    royaumes ou le module tours ne tourne pas ;
  - ce que le module materiaux consomme : s'il en reste pour moins de 6 h dans son chateau, tout royaume qui en a peut l'envoyer,
    et elle n'est plus envoyee ailleurs. La plus pressee part d'abord ; bois et pierre voyagent ensemble ;
  - ce qu'il faut au module materiaux au vert (de quoi remplir 2 fois ses 6 emplacements par batiment) n'en sort jamais (13/11).
Passe-temps (23/12) : seulement si une reserve de vivres allait etre vide avant l'arrivee, ou si un batiment du module materiaux
allait s'arreter alors que les autres royaumes ont de quoi tenir ensuite. Juste assez pour l'eviter, combines pour en gacher le
moins possible. Option "toujours" : chaque envoi est accelere jusqu'au bout, comme avant.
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
FAMILLES = (("W", "S", "F"), ("C", "O", "G", "I"), ("HONEY", "MEAD"))      # ce que le jeu accepte dans un meme envoi
FAMILLE = {r: f for f in FAMILLES for r in f}
NOMS_RES = {"W": "bois", "S": "pierre", "I": "fer", "C": "charbon", "O": "huile", "G": "verre", "F": "nourriture", "HONEY": "miel",
            "MEAD": "hydromel"}
# ce qui se perd a chaque heure : champs du jeu (dcl, gpa) production, consommation des troupes et % de cette consommation, x 10
VIVRES = {"F": ("DF", "DFC", "FCR"), "HONEY": ("DHONEY",), "MEAD": ("DMEAD", "DMEADC", "MEADCR")}
PLEIN = 0.98                                       # bois/pierre "pleins" a partir de 98 % de la capacite
MIN_ENVOI = 10000
PAUSE = 300                                        # verification toutes les 5 min
PAUSE_REFUS = 3600                                 # envoi refuse par le jeu : nouvel essai entre ces deux royaumes apres 1 h,
PAUSE_REFUS_MAX = 6 * 3600                         # puis 2 h, 4 h, 6 h s'il refuse encore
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
PENURIE = 30                    # % de la place : un royaume qui perd des vivres et tombe la est rempli par un autre (0 = jamais)
MARGE_PENURIE = 300             # l'envoi d'urgence arrive au moins 5 min avant que la reserve soit vide
PLUS_LONGTEMPS = 1.5            # un chateau qui en perd aussi ne donne que s'il tient 1,5 fois plus longtemps (pas d'allers-retours)
GARDE = 10                      # % de sa place que garde le chateau qui envoie (moins si le seuil est plus bas)
ANTICIPER = 60                  # reserve au seuil dans moins de 1 min : l'envoi part maintenant
REDIRE = 24 * 3600              # une penurie est annoncee une fois par jour, a moins de 24 h de l'envoi d'urgence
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


def de(r):
    return ("d'" if NOMS_RES[r][0] in "aeiouh" else "de ") + NOMS_RES[r]


def nom_monde(kid):
    return ROYAUMES.get(kid, "royaume %s" % kid)


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def config_valide(cfg):
    try:
        m = cfg.get("min_envoi", MIN_ENVOI)
        p = cfg.get("passes", PASSES_DEFAUT)
        s = cfg.get("penurie", PENURIE)
        return (isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 100000000 and isinstance(cfg.get("accelerer", False), bool)
                and isinstance(cfg.get("toujours", False), bool)
                and isinstance(s, int) and not isinstance(s, bool) and 0 <= s <= 90
                and isinstance(p, list) and all(x in PASSES for x in p) and (p or not cfg.get("accelerer")))
    except AttributeError:
        return False


def resume_config(cfg):
    passes = ", ".join(NOMS_PASSES[x] for x in sorted(cfg.get("passes", PASSES_DEFAUT), key=PASSES.get, reverse=True))
    return ["penurie de nourriture, miel ou hydromel : " + ("envoi d'urgence quand il en reste %d %%, avant tous les autres"
                                                            % cfg.get("penurie", PENURIE) if cfg.get("penurie", PENURIE)
                                                            else "pas d'envoi d'urgence"),
            "ce que le module materiaux consomme, depuis tout royaume qui en a assez",
            "ressource speciale de chaque royaume (vert fer, glacier charbon, sables huile, feu verre) envoyee dans les royaumes "
            "qui en manquent",
            "bois et pierre : depuis les royaumes des tours quand ils y sont pleins, vers les royaumes sans tours",
            "envois de %s au moins, toutes les ressources possibles ensemble ; %s" % (fmt(cfg.get("min_envoi", MIN_ENVOI)),
            "jamais acceleres (1 h 36 a 2 h de trajet)" if not cfg.get("accelerer")
            else "chaque envoi accelere avec les passe-temps %s" % passes if cfg.get("toujours")
            else "passe-temps (%s) seulement si le module materiaux allait s'arreter ou une reserve etre vide" % passes)]


def production_nette(g, r):
    """Nourriture, miel ou hydromel gagne (ou perdu) par heure, comme le jeu l'affiche ; ce que prend l'hydromellerie est deja
    retire. Verifie le 23/12 sur 73 min : -15 496/h calcule, -15 495/h vu. None si le jeu ne le donne pas."""
    v = [g.get(k) for k in VIVRES[r]]
    if not all(isinstance(x, (int, float)) for x in v):
        return None
    return v[0] / 10 - (v[1] / 10 * v[2] / 100 if len(v) > 1 else 0)


def lire_stocks(payload):
    """Reponse dcl -> {royaume: [{"id", "res": {ressource: stock}, "max": {ressource: place}, "net": {vivres: gain par heure}}]}."""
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
            net = {r: production_nette(g, r) for r in VIVRES}
            out.setdefault(k["KID"], []).append({"id": a["AID"], "res": res, "max": mx, "net": net})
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


# ------------------------------------------------------------------ penuries de nourriture, miel et hydromel (demande du 23/12)
def vide_dans(c, r):
    """Secondes avant que le chateau n'ait plus de cette ressource ; None s'il n'en perd pas."""
    n = c["net"].get(r)
    return c["res"][r] * 3600 / -n if n is not None and n < 0 else None


def avant_urgence(c, r, seuil):
    """Secondes avant que la reserve tombe a `seuil` % de la place ; None si le chateau n'en perd pas ou si l'option est coupee."""
    n = c["net"].get(r)
    return (c["res"][r] - c["max"][r] * seuil / 100) * 3600 / -n if seuil and n is not None and n < 0 else None


def en_urgence(c, r, seuil):
    avant = avant_urgence(c, r, seuil)
    return avant is not None and avant <= ANTICIPER


def peut_donner(c, p, r, seuil, taux):
    """Ce que le chateau c peut envoyer au chateau p qui en perd. S'il n'en perd pas lui-meme : tout, sauf GARDE % de sa place. S'il
    en perd aussi : de quoi tenir ensuite tous les deux aussi longtemps (rien s'il ne tient pas deja bien plus longtemps que p)."""
    n = c["net"].get(r)
    if n is None:
        return 0
    if n >= 0:
        return max(0, int(c["res"][r] - c["max"][r] * min(seuil, GARDE) / 100))
    ici, la_bas = vide_dans(c, r), vide_dans(p, r)
    return int((ici - la_bas) / 3600 / (1 / -n + taux / -p["net"][r])) if ici >= PLUS_LONGTEMPS * la_bas and ici else 0


def vaut_un_passe(p, r, q):
    """Un passe-temps pour cet envoi sert-il a quelque chose ? Pas si le royaume vide en moins de 10 min un envoi a moitie rempli."""
    return q >= p["max"][r] / 2 or q * 3600 >= -p["net"][r] * 600


def secours(stocks, royaumes, dst, r, seuil, taux=1, trajet=TRAJET, refuses=()):
    """Qui remplit le royaume dst, qui perd cette ressource ? -> (quantite, chateau, royaume) ou None. Dans l'ordre : un chateau qui
    n'en perd pas et peut tout remplir (celui qui en produit le plus) ; un chateau qui en perd mais peut tout remplir (celui qui
    tiendra le plus longtemps apres) ; sinon le plus gros envoi possible."""
    p = principal(stocks[dst])
    place = max(0, p["max"][r] - p["res"][r])
    besoin = int(place / taux)
    # moins que ce que dst perd pendant un trajet (ou qu'un dixieme de sa place) : l'envoi occuperait la voie pour rien
    utile = max(1000, min(place / 10, -p["net"][r] * trajet / 3600)) / taux
    choix = [(q, c, src) for src in royaumes if src != dst and (src, dst, FAMILLE[r]) not in refuses for c in stocks[src]
             for q in [min(besoin, peut_donner(c, p, r, seuil, taux))] if q >= utile]

    def rang(x):
        q, c, _ = x
        n = c["net"][r]
        if q < 0.9 * besoin:
            return 0, q, n
        return (2, n, q) if n >= 0 else (1, (c["res"][r] - q) / -n, q)
    return max(choix, key=rang) if choix else None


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
                    arrive=None, occupes=(), trajet=TRAJET, refuses=(), seuil=0, passes=True):
    """Prochain envoi vers chaque royaume libre -> [(chateau source, royaume source, royaume cible, [[ressource, quantite], ...])],
    les envois d'urgence (penurie) d'abord, la ressource la plus pressee en tete de liste.
    reserves : {royaume: {ressource: quantite}} gardee dans le chateau principal du royaume (jamais envoyee).
    besoins : {royaume: analyser(...)} du module materiaux ; arrive : {royaume: part qui arrive, taxe deduite} ;
    occupes : royaumes vers lesquels un envoi roule deja ; trajet : secondes ; refuses : (source, cible, famille) refuses par le
    jeu ; seuil : % de la place qui declenche l'envoi d'urgence (0 = jamais) ; passes : des passe-temps sont permis."""
    besoins, arrive = besoins or {}, arrive or {}
    stocks = {k: [dict(c, res=dict(c["res"])) for c in cs] for k, cs in stocks.items()}      # copie : tenue a jour dans le plan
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

    def en_plus(c, p, famille, manque, taux):
        """Vivres que l'envoi emporte en plus : le voyage a lieu, et ce royaume en perd."""
        g = {r: min(int(manque[r] / taux), peut_donner(c, p, r, seuil, taux)) for r in famille
             if seuil and r in VIVRES and vide_dans(p, r) is not None}
        return {r: q for r, q in g.items() if q >= petit}

    def place(dst, p):
        return {r: max(0, p["max"][r] - p["res"][r] - (en_route.get(dst) or {}).get(r, 0)) for r in NOMS_RES}

    plan, servis = [], set(occupes)
    # 1. les penuries : d'abord le royaume dont la reserve sera vide la premiere
    for _, dst, r in sorted((vide_dans(principal(stocks[k]), r), k, r) for k in actifs for r in VIVRES
                            if en_urgence(principal(stocks[k]), r, seuil)):
        taux = arrive.get(dst, 1)
        envoi = secours(stocks, actifs, dst, r, seuil, taux, trajet, refuses) if dst not in servis else None
        if not envoi:
            continue
        q, c, src = envoi
        p, res = principal(stocks[dst]), dispo[src][c["id"]]
        manque = place(dst, p)
        g = {x: min(res[x], int(manque[x] / taux)) for x in FAMILLE[r] if x not in VIVRES and peut_partir(x, src, dst)}
        g = dict({x: n for x, n in g.items() if n >= petit}, **en_plus(c, p, FAMILLE[r], manque, taux))
        g[r] = q
        for x, n in g.items():
            c["res"][x] -= n
            res[x] -= n
        plan.append((c["id"], src, dst, [[x, n] for x, n in sorted(g.items(), key=lambda x: (x[0] != r, -x[1]))]))
        servis.add(dst)

    # 2. les envois ordinaires
    for dst in sorted(actifs, key=lambda k: k not in besoins):          # le chateau du module materiaux d'abord
        if dst in servis:
            continue
        p, b, taux = principal(stocks[dst]), besoins.get(dst, AUCUN), arrive.get(dst, 1)
        manque = place(dst, p)
        # il faudra secourir ce royaume pendant le trajet : la voie reste libre, sinon il faudrait des passe-temps en plus (sauf si
        # le module materiaux allait s'arreter avant qu'un envoi parti juste apres ce secours n'arrive)
        gardes = {r for r in VIVRES if avant_urgence(p, r, seuil) is not None and avant_urgence(p, r, seuil) < trajet
                  and vide_dans(p, r) < 2 * trajet + MARGE_PENURIE and secours(stocks, actifs, dst, r, seuil, taux, trajet, refuses)}
        if gardes and passes and any(b["apres"].get(r, HORIZON) < max(vide_dans(p, x) for x in gardes) + trajet + MARGE
                                     for r in b["vitales"]):
            gardes = set()
        choix = []
        for src in actifs:
            for famille in FAMILLES if src != dst else ():
                sortes = [r for r in famille if peut_partir(r, src, dst)] if (src, dst, famille) not in refuses else []
                for c in stocks[src]:
                    res = dispo[src][c["id"]]
                    g = {r: min(res[r], int(manque[r] / taux)) for r in sortes}
                    if sum(q for q in g.values() if q >= petit) < min_envoi:
                        continue
                    if "W" in famille:                  # le voyage a lieu : l'autre en profite si elle manque plus la-bas qu'ici
                        g.update({r: min(res[r], int(manque[r] / taux), equilibre(r, c, p, taux)) for r in BASE if r not in g})
                    g = dict({r: q for r, q in g.items() if q >= petit}, **en_plus(c, p, famille, manque, taux))
                    if not gardes - set(g):
                        choix.append((c["id"], src, g))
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
        cid, src, g = max(choix, key=lambda c: sum(q if r in dates or not dates else q / 4 for r, q in c[2].items() if r not in VIVRES))
        for r, q in g.items():
            dispo[src][cid][r] -= q
        plan.append((cid, src, dst, [[r, q] for r, q in sorted(g.items(), key=lambda x: (x[0] != presse, x[0] in VIVRES, -x[1]))]))
    return plan


class ModuleTransferts:
    DUREE_ETAPE = 8              # 27/12 : s (lecture des stocks) ; pas commence si une forteresse s'ouvre avant (Partage.depart_bientot)
    NOM_MODULE = "TRANSFERTS"

    def __init__(self, jeu, cfg, partage=None, sortie=print, horloge=time.time, simulation=False, royaumes_tours=None):
        self.jeu, self.cfg, self.sortie, self.horloge, self.simulation = jeu, cfg, sortie, horloge, simulation
        self.partage = partage or tours.Partage()
        self.royaumes_tours = royaumes_tours          # None = lu dans la config des tours si le module tours est lance
        self.nb_attaques = 0
        self.nb_transferts = 0
        self.plus_de_passes = False
        self.stock = {}             # passe-temps -> stock vu dans le jeu (message sce apres chaque utilisation, 14/11)
        self.refuses = set()        # passe-temps refuses au dernier essai (message pas repete) ; reessayes a l'envoi suivant
        self._ecouteur = isinstance(getattr(jeu, "ecouteurs", None), list)
        if self._ecouteur:
            jeu.ecouteurs.append(self._lire_sce)
        self.reserve_vert = None    # module materiaux : ressources gardees au vert (calcule au premier passage)
        # ce que le bot sait a ce passage, tenu a jour apres chaque envoi et chaque passe-temps
        self.stocks, self.ouverts, self.en_route, self.restant = {}, set(), {}, {}
        self.envois_refuses = {}    # (source, cible, famille) -> (pas de nouvel essai avant, pause)
        self.seules = set()         # ressources que le jeu n'accepte pas avec d'autres (refusees ensemble, acceptees seules)
        self.reprise, self.repris = None, False    # un envoi arrive : la suite dans quelques secondes, jamais deux fois de suite
        self.envoi_permis = float("-inf")          # apres un envoi accelere jusqu'au bout : 2 s avant le suivant
        self.passes_refuses = {}    # royaume -> le jeu refuse les passe-temps sur l'envoi en route : plus rien avant son arrivee
        self.chantiers = []         # ce que le module materiaux va consommer (voir materiaux.besoins)
        self.arrive = {}            # royaume -> part des ressources qui arrive (taxe du jeu, lue sur le premier envoi)
        self.trajet = TRAJET        # duree d'un envoi, lue au dernier depart
        self.dits = set()
        self.penuries_dites = {}    # (royaume, ressource, sans secours) -> pas redit avant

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
        self.repris, self.reprise = self.reprise is not None, None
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
        if not self.repris and any(rs < 3 for rs in restant.values()):      # un envoi arrive a cette seconde : stocks relus juste apres
            self.reprise = 4                               # (27/12 : les autres modules passent pendant ce temps)
            return self.reprise
        self.restant = {k: rs for k, rs in restant.items() if rs > 0}
        self.ouverts = ouverts or set(self.stocks)
        await self._lire_chantiers()
        self._dire_penuries()
        for dst in list(self.restant):
            if not self.partage.en_pause(self.NOM_MODULE):
                await self._presser(dst)                   # deja en route : peut-on l'attendre ?
        for _ in range(ENVOIS_PAR_PASSAGE):
            plan = plan_transferts(self.stocks, self.ouverts, self.en_route, self._tours(), tours.royaumes_attaques(self.partage),
                                   self.cfg.get("min_envoi", MIN_ENVOI), reserves={0: self._reserve_vert()},
                                   besoins=self._besoins(), arrive=self.arrive, occupes=set(self.restant), trajet=self.trajet,
                                   refuses=self._refuses(), seuil=self._seuil(), passes=self._passes_permis())
            if not plan:
                break
            urgent = plan[0][3][0][0] in VIVRES
            if self.partage.en_pause(self.NOM_MODULE) or (not urgent and self.partage.urgence_prioritaire(self.NOM_MODULE)):
                self._annoncer()
                return 5                                   # attaque ou forteresse d'abord (sauf penurie) : la suite au passage suivant
            await asyncio.sleep(max(0, min(2, self.envoi_permis - self.horloge())))       # 27/12 : seulement s'il y a un autre envoi
            await self._envoyer(*plan[0])
        self._annoncer()
        return self.reprise or self._prochain()

    def _prochain(self):
        """Secondes avant le prochain passage : des qu'une voie se libere ou qu'une reserve arrive au seuil."""
        delais = [PAUSE] + [rs + 5 for rs in self.restant.values()]
        for k in self._actifs():
            for r in VIVRES:
                avant = avant_urgence(principal(self.stocks[k]), r, self._seuil())
                if avant is not None and avant > ANTICIPER:
                    delais.append(avant - ANTICIPER / 2)
        return max(30, min(delais))

    # ------------------------------------------------------------------ penuries
    def _seuil(self):
        return self.cfg.get("penurie", PENURIE)

    def _actifs(self):
        bloques = tours.royaumes_attaques(self.partage)
        return [k for k in ORDRE if k in self.stocks and k in self.ouverts and k not in bloques]

    def _refuses(self):
        return {x for x, (fin, _) in self.envois_refuses.items() if fin > self.horloge()}

    def _passes_permis(self):
        return bool(self.cfg.get("accelerer") and self._passes_en_stock())

    def _secours(self, dst, r):
        return secours(self.stocks, self._actifs(), dst, r, self._seuil(), self.arrive.get(dst, 1), self.trajet, self._refuses())

    def _dire_penuries(self):
        """Dans le journal : les royaumes qui perdent des vivres, et ceux que personne ne peut remplir."""
        maintenant, seuil = self.horloge(), self._seuil()
        for k in self._actifs():
            p = principal(self.stocks[k])
            for r in VIVRES:
                avant = avant_urgence(p, r, seuil)
                if avant is None or avant > 24 * 3600 or not p["max"][r]:
                    continue
                seul = avant <= ANTICIPER and k not in self.restant and not self._secours(k, r)
                if (avant <= ANTICIPER and not seul) or self.penuries_dites.get((k, r, seul), 0) > maintenant:
                    continue
                self.penuries_dites[(k, r, seul)] = maintenant + REDIRE
                self.sortie("PENURIE %s : %s %s par heure, %s ; %s." % (
                    nom_monde(k), fmt(p["net"][r]), NOMS_RES[r],
                    "encore %s (%d %%), vide dans %s" % (fmt(p["res"][r]), 100 * p["res"][r] / p["max"][r], duree(vide_dans(p, r)))
                    if p["res"][r] else "reserve vide", "aucun autre royaume n'en a assez" if seul
                    else "envoi d'urgence a %d %%, dans %s" % (seuil, duree(avant))))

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
        """Secondes a gagner sur l'envoi en route vers dst pour qu'aucun batiment ne s'arrete et qu'aucune reserve ne soit vide ->
        (secondes, raison) ; 0 = aucun passe-temps (raison : ce qui manque partout, "" s'il arrive a temps). Ce qu'il n'apporte pas
        compte aussi : l'envoi suivant ne peut partir qu'apres lui."""
        restant, pire = self.restant.get(dst, 0), (0, "")
        p = principal(self.stocks[dst]) if dst in self._actifs() else None
        for r in VIVRES if p and self._seuil() else ():
            vide = vide_dans(p, r)
            if vide is None:
                continue
            tenir, q = max(0, vide - MARGE_PENURIE), (self.en_route.get(dst) or {}).get(r, 0)
            besoin = restant - tenir
            if not q and en_urgence(p, r, self._seuil()):                        # l'envoi d'urgence attend que celui-ci arrive
                envoi = self._secours(dst, r)
                q = envoi[0] * self.arrive.get(dst, 1) if envoi else 0
                besoin = min(restant, restant + self.trajet - tenir)
            if q and besoin > 0 and vaut_un_passe(p, r, q):
                pire = max(pire, (besoin, "%s bientot a court %s" % (nom_monde(dst), de(r))))
        b = self._besoins().get(dst, AUCUN)
        for r, nom in b["vitales"].items():
            quand = b["dates"].get(r)
            if quand is None or restant <= quand - MARGE:
                continue
            if self._suffit(b, r, (self.en_route.get(dst) or {}).get(r, 0) + self._ailleurs(r, dst)):
                pire = max(pire, (restant - max(0, quand - MARGE), "%s bientot a court %s" % (nom, de(r))))
            elif not pire[0]:
                pire = (0, de(r))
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
        famille, r0 = FAMILLE[g[0][0]], g[0][0]
        g = g[:1] if r0 in self.seules else [x for x in g if x[0] not in self.seules]
        p, ensemble, raison = principal(self.stocks[dst]), g, ""
        if r0 in VIVRES:
            raison = " ; urgence : il en reste %s la-bas, vide dans %s" % (fmt(p["res"][r0]), duree(vide_dans(p, r0) or 0))
        for essai in range(3):
            rep = await self._demander("kgt", {"SCID": cid, "SKID": src, "TKID": dst,
                                               "G": sorted(g, key=lambda x: famille.index(x[0]))})     # l'ordre du jeu
            if rep and rep[1] == 0:
                if g != ensemble and g == ensemble[:1] and any(r not in BASE for r, _ in ensemble):   # bois + pierre : vu en jeu
                    self.seules.update(r for r in famille if r not in BASE)
                self.envois_refuses.pop((src, dst, famille), None)
                await self._parti(cid, src, dst, g, rep, texte(), raison)
                return
            # refus : un envoi vers ce royaume encore en route (le jeu n'en accepte qu'un a la fois par royaume) -> on attend
            rep_kpi = await self._demander("kpi", {})
            _, en_route, restant = lire_kpi(T.json_ou_none(rep_kpi[2]) if rep_kpi and rep_kpi[1] == 0 else None)
            if dst in restant:
                self.restant[dst], self.en_route[dst] = max(1, restant[dst]), en_route.get(dst) or {}
                if restant[dst] <= 15 and not self.repris:       # envoi accelere en train d'arriver : la suite dans quelques secondes
                    self.reprise = restant[dst] + 3
                    return
                self.sortie("   transfert %s -> %s en attente : un envoi vers le %s est deja en route (%s) ; au passage suivant."
                            % (nom_monde(src), nom_monde(dst), nom_monde(dst), duree(restant[dst])))
                return
            if essai < 2 and len(g) > 1:
                g = g[:1]                                  # refuse a plusieurs : la plus pressee toute seule
            elif essai < 2 and g[0][1] >= 2 * MIN_ENVOI:
                g = [[r, q // 2] for r, q in g]            # refuse : peut-etre trop d'un coup -> moitie
            else:
                break
        _, derniere = self.envois_refuses.get((src, dst, famille), (0, 0))
        pause = min(PAUSE_REFUS_MAX, max(PAUSE_REFUS, 2 * derniere)) if rep else PAUSE
        self.envois_refuses[(src, dst, famille)] = (self.horloge() + pause, pause if rep else derniere)
        self.sortie("   transfert %s -> %s refuse par le jeu (%s : %s) ; nouvel essai dans %s." % (
            nom_monde(src), nom_monde(dst), "code %s" % rep[1] if rep else "pas de reponse", texte(), duree(pause)))

    async def _parti(self, cid, src, dst, g, rep, texte, raison=""):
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
        self.sortie("TRANSFERT %s -> %s : %s (arrivee dans %s)%s." % (
            nom_monde(src), nom_monde(dst), texte, duree(self.trajet), raison))
        await self._presser(dst, depart=True)

    # ------------------------------------------------------------------ passe-temps
    def _passes_en_stock(self):
        choisis = [c for c in self.cfg.get("passes", PASSES_DEFAUT) if c in PASSES]
        tours.stock_passes(self.jeu, self.stock, choisis)
        return {c: PASSES[c] for c in choisis if self.stock.get(c, 1) > 0}

    async def _presser(self, dst, depart=False):
        """Passe-temps sur l'envoi en route vers dst : au depart avec l'option "toujours", jusqu'au bout ; sinon juste ce qu'il faut
        pour que le module materiaux ne s'arrete pas et qu'aucune reserve de vivres ne soit vide."""
        if (not self.cfg.get("accelerer") or dst in tours.royaumes_attaques(self.partage)
                or self.passes_refuses.get(dst, 0) > self.horloge()):
            return
        toujours = self.cfg.get("toujours")
        gagner, raison = (None, "") if toujours and depart else self._a_gagner(dst)
        if gagner == 0:
            if raison not in self.dits and not toujours:
                self.dits.add(raison)
                self.sortie("   pas de passe-temps : %s." % (
                    "pas assez %s dans les autres royaumes pour continuer ensuite" % raison if raison
                    else "rien ne presse (le bot en utilise si le module materiaux allait s'arreter ou une reserve etre vide)"))
            return
        if await self._accelerer(dst, self.restant.get(dst), gagner, raison):
            for r, q in (self.en_route.pop(dst, None) or {}).items():      # arrive tout de suite : le royaume peut en recevoir un autre
                p = principal(self.stocks[dst]) if self.stocks.get(dst) else None
                if p and r in p["res"]:
                    p["res"][r] = max(p["res"][r], min(p["max"][r], p["res"][r] + q))
            self.restant.pop(dst, None)
            self.envoi_permis = self.horloge() + 2               # le temps que le jeu compte l'arrivee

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
                self.sortie("   envoi accelere (%s) : encore %s de trajet%s." % (
                    detail, duree(restant), " ; " + raison if raison else ""))
        if restant > but and not dispo:
            self.passes_refuses[dst] = self.horloge() + restant
        if not utilises and restant > 0 and not dispo and not self.plus_de_passes:
            self.plus_de_passes = True
            if choisis and all(self.stock.get(c, 1) <= 0 for c in choisis):
                self.sortie("   plus aucun des passe-temps choisis en stock : envois pas acceleres (repris si le jeu en annonce de "
                            "nouveaux).")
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
    cfg.setdefault("penurie", PENURIE)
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
