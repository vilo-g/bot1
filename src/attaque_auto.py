"""
attaque_auto.py : attaque choisie par le bot (29/12, module Iles) : cotes attaques, engins, nombre de vagues, soldats de la cour.

La garnison d'un fort : le jeu ne la donne avant l'attaque (reponse adi, champ S : cote gauche, centre, cote droit, cour) que s'il a ete
espionne. Sinon elle est lue dans items.json (dungeons, royaume 4), selon le type du fort et ses victoires : la meme, au soldat pres, sur le
fort espionne de la capture du 29/12. Pas besoin d'espionner.
Demande du joueur :
  - fort faible : des soldats sur tous les cotes, si le chateau en a assez ;
  - fort bien defendu : si le commandant amene des renforts gratuits dans la cour, seulement le cote le plus facile (il suffit de percer un
    cote, les renforts battent la cour) ; sinon tous les cotes, comme les autres modules ;
  - les engins presents au chateau, juste ce qu'il faut pour annuler le mur, la porte, le fosse et les defenses a distance.

Estimation d'un combat (verifiee sur le rapport du 29/12 : 14 pertes estimees, 6 reelles, donc prudente) :
  attaque = soldats x attaque x (1 + bonus du commandant) ; defense = soldats x defense x (1 + mur + porte + fosse, moins les engins) ;
  part perdue par le gagnant = (defense / attaque) puissance 1,5 ; le perdant perd tout.
Renforts gratuits : bonus « capacite des troupes pour l'assaut final » des ENSEMBLES d'equipement (rapport du 29/12 : 1 500 + 1 250 = les
2 750 soldats arrives en plus), et « soutien de n soldats dans la cour ».
"""
import collections
import json
import math

import combat

ZONE_FORT = 25                 # type d'objet de la carte et type de zone d'un fort des iles
COTES = ("L", "M", "R")        # ordre du champ S ; la 4e liste est la cour
CASES_ENGINS = {"L": 4, "M": 6, "R": 4}        # engins de defense comptes par cote (garnison espionnee du 29/12 : un par case)
NOMS = {"L": "gauche", "M": "centre", "R": "droite"}
MARGE = 1.5                    # attaque au moins 1,5 fois la defense estimee
MARGE_MAX = 4.0
SANS_COTE = 1.3                # un seul cote perce : la cour se defend mieux
PUISSANCE_RENFORT = 200        # attaque comptee pour un renfort gratuit (310 pour ceux du 29/12) : prudent
PORTE_RENFORT = 50             # butin porte par un renfort gratuit
# types d'effets du jeu (items.json, effecttypes)
MUR, PORTE, FOSSE = 19, 20, 21
MELEE, DISTANCE, TOUT, CENTRE, FLANCS, COUR = 23, 24, 36, 53, 54, 33
PLACES_FLANC, PLACES_CENTRE, RENFORTS, SOUTIEN, VAGUES, BUTIN = 28, 34, 179, 51, 156, 114
UTILES = {MUR, PORTE, FOSSE, MELEE, DISTANCE, TOUT, CENTRE, FLANCS, COUR, PLACES_FLANC, PLACES_CENTRE, RENFORTS, SOUTIEN, VAGUES, BUTIN}


def _n(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _effets(texte):
    """"424&216+330,453&1500" -> [(424, [216.0, 330.0]), (453, [1500.0])] ; les listes par soldat (#) sont ignorees."""
    res = []
    for p in str(texte or "").split(","):
        i, _, v = p.partition("&")
        if i.strip().isdigit() and v and "#" not in v:
            try:
                res.append((int(i), [float(x) for x in v.split("+")]))
            except ValueError:
                pass
    return res


def charger(chemin_items):
    """Tables tirees de items.json : soldats, engins, effets de l'equipement, ensembles."""
    with open(chemin_items, encoding="utf-8") as f:
        d = json.load(f)
    unites, engins = {}, {}
    for u in d["units"]:
        w = int(u["wodID"])
        if u.get("typ"):
            engins[w] = {"mur": _n(u.get("wallBonus")), "porte": _n(u.get("gateBonus")), "fosse": _n(u.get("moatBonus")),
                         "distance": _n(u.get("defRangeBonus")), "melee": _n(u.get("defMeleeBonus")), "attaque": u.get("typ") == "Attack",
                         "maxi": int(_n(u.get("amountPerWave"))) or None, "flanc": "2" in str(u.get("slotTypes") or "1,2").split(",")}
        elif u.get("role") in ("melee", "ranged"):
            unites[w] = {"melee": u["role"] == "melee", "attaque": _n(u.get("meleeAttack")) or _n(u.get("rangeAttack")),
                         "def_melee": _n(u.get("meleeDefence")), "def_distance": _n(u.get("rangeDefence")), "porte": _n(u.get("lootValue")),
                         "mange": _n(u.get("foodSupply"))}
    effets = {}
    for e in d["effects"]:
        t = int(e["effectTypeID"])
        if t in UTILES and str(e.get("isPvPFight")) != "1":
            z = e.get("areaTypeID")
            effets[int(e["effectID"])] = (t, {int(x) for x in str(z).split(",")} if z else None, str(e.get("capID")))
    ensembles = collections.defaultdict(list)
    for e in d["equipment_sets"]:
        ensembles[int(e["setID"])].append((int(e["neededItems"]), _effets(e.get("effects"))))
    return {"unites": unites, "engins": engins, "effets": effets, "ensembles": dict(ensembles),
            "equipement": {int(e["equipmentEffectID"]): int(e["effectID"]) for e in d["equipment_effects"]},
            "reliques": {int(e["id"]): int(e["effectID"]) for e in d["relicEffects"]},
            "garnisons": {int(e["countVictories"]): e for e in d.get("dungeons") or [] if str(e.get("kID")) == "4"},
            "forts": {int(e["IsleID"]): [int(x) for x in str(e["countVictories"]).split("#")] for e in d.get("isles") or [] if e.get("type") == "DUNGEON"},
            "chefs": {int(e["lordID"]): _effets(e.get("effects")) for e in d.get("lords") or [] if e.get("lordID")},
            "gemmes": {int(e["gemID"]): (int(_n(e.get("setID"))), _effets(e.get("effects"))) for e in d["gems"]},
            "plafonds": {str(c["capID"]): _n(c["maxTotalBonus"]) for c in d["effectCaps"] if c.get("maxTotalBonus") not in (None, "")}}


def bonus(commandant, tables, en_plus=(), zone=ZONE_FORT):
    """Bonus du commandant contre cette cible : {type d'effet: total}, plafonds du jeu compris. En plus : "renforts", les soldats gratuits
    qui arrivent dans la cour. en_plus : effets du chateau, de l'alliance... (champ AE de la reponse adi)."""
    totaux, nb, renforts = collections.defaultdict(float), collections.Counter(), 0

    def noter(eid, valeurs, ensemble=False):
        nonlocal renforts
        e = tables["effets"].get(eid)
        if e is None or not valeurs or (e[1] is not None and zone not in e[1]):
            return
        if e[0] == SOUTIEN:
            renforts += int(valeurs[1]) if len(valeurs) == 2 else 0
        elif e[0] == RENFORTS and ensemble:
            renforts += int(valeurs[0])
        else:
            totaux[(e[0], e[2])] += valeurs[0]

    def relique(x):
        if combat._est_effet(x):
            noter(tables["reliques"].get(x[0], -1), x[-1])
        elif isinstance(x, list):
            for y in x:
                relique(y)

    for piece in commandant.get("EQ") or []:
        if not isinstance(piece, list) or len(piece) < 6:
            continue
        for x in piece[5] if isinstance(piece[5], list) else []:
            if combat._est_effet(x):
                if x[0] in tables["equipement"]:
                    noter(tables["equipement"][x[0]], x[-1])
                elif x[0] in tables["reliques"]:
                    noter(tables["reliques"][x[0]], x[-1])
        if len(piece) > 12 and isinstance(piece[12], list) and len(piece[12]) > 3:
            relique(piece[12][3])
        if len(piece) > 7 and isinstance(piece[7], int) and piece[7] > 0:
            nb[piece[7]] += 1
        # case 5 (apparence) : ce champ est une duree, pas une gemme
        if len(piece) > 10 and piece[1] != 5 and isinstance(piece[10], int) and piece[10] in tables["gemmes"]:
            ens, effs = tables["gemmes"][piece[10]]
            nb[ens] += 1
            for eid, v in effs:
                noter(eid, v)
    for ens, n in nb.items():
        for besoin, effs in tables["ensembles"].get(ens, ()):
            if n >= besoin:
                for eid, v in effs:
                    noter(tables["equipement"].get(eid, -1), v, True)
    for x in en_plus or ():
        if isinstance(x, list) and len(x) >= 2 and isinstance(x[1], list) and x[1] and all(isinstance(v, (int, float)) for v in x[1]):
            noter(x[0], x[1])
    res = collections.defaultdict(float)
    for (t, cap), v in totaux.items():
        res[t] += min(v, tables["plafonds"].get(cap, v))
    res["renforts"] = renforts
    return res


def garnison_connue(ai, tables):
    """Garnison d'un fort jamais espionne, d'apres les donnees du jeu. ai : [25, x, y, 4, espion, type, delai, victoires, ...]
    -> (champ S, effets du chef), ou None."""
    try:
        e = tables["garnisons"][tables["forts"][ai[5]][ai[7]]]
        pile = lambda cle: [[int(x) for x in p.split("+")] for p in str(e.get(cle) or "").split("#") if p]       # noqa: E731
        s = [pile("units" + c) + [[w, 1] for w, _ in pile("tool" + c)[:CASES_ENGINS[c]]] for c in COTES] + [pile("unitsK")]
        return (s, [[i, v] for i, v in tables["chefs"].get(int(e.get("lordID") or 0), [])]) if any(s) else None
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def garnison(adi, tables):
    """Champ S de la reponse adi (fort espionne), sinon les donnees du jeu
    -> {"L" / "M" / "R" / "cour": {"soldats": {id: n}, "melee": %, "distance": %}}, ou None."""
    s, chef = adi.get("S"), (adi.get("B") or {}).get("E") or []
    if not isinstance(s, list) or len(s) < 4 or not any(s[:4]):
        connue = garnison_connue((adi.get("gaa") or {}).get("AI"), tables)
        if connue is None:
            return None
        s, chef = connue
    res = {}
    for nom, l in zip(COTES + ("cour",), s):
        c = {"soldats": {}, "melee": 0.0, "distance": 0.0}
        for p in l if isinstance(l, list) else []:
            if not (isinstance(p, list) and len(p) == 2 and isinstance(p[0], int) and isinstance(p[1], (int, float))):
                return None
            if p[0] in tables["unites"]:
                c["soldats"][p[0]] = c["soldats"].get(p[0], 0) + int(p[1])
            elif p[0] in tables["engins"]:
                c["melee"] += tables["engins"][p[0]]["melee"] * p[1]
                c["distance"] += tables["engins"][p[0]]["distance"] * p[1]
            else:
                return None                               # defenseur inconnu : pas d'estimation possible
        res[nom] = c
    for eid, v, *_ in chef:                                   # commandant du fort : defense de melee (10) et a distance (11)
        cle = {10: "melee", 11: "distance"}.get(eid)
        if cle and isinstance(v, list) and v:
            for c in res.values():
                c[cle] += v[0]
    return res


def _attaque(soldats, tables, b, cote):
    """-> (attaque de melee, attaque a distance), bonus compris."""
    lieu = b[COUR] if cote == "cour" else b[CENTRE] if cote == "M" else b[FLANCS]
    m = d = 0.0
    for w, q in soldats:
        u = tables["unites"].get(w)
        if u is None:
            continue
        x = q * u["attaque"] * (1 + (b[TOUT] + lieu + b[MELEE if u["melee"] else DISTANCE]) / 100)
        m, d = (m + x, d) if u["melee"] else (m, d + x)
    return m, d


def _defense(soldats, tables, part_melee, melee, distance, protection):
    m = sum(q * tables["unites"][w]["def_melee"] for w, q in soldats.items()) * (1 + max(0, melee) / 100)
    d = sum(q * tables["unites"][w]["def_distance"] for w, q in soldats.items()) * (1 + max(0, distance) / 100)
    return (part_melee * m + (1 - part_melee) * d) * (1 + max(0, protection) / 100)


def choisir_engins(besoins, stock, tables, places, cases, permis, flanc):
    """Engins pour annuler `besoins` ([(nom, %)] dans l'ordre) : pour chacun, le plus petit engin qui suffit, sinon celui qui annule le plus.
    -> ([[engin, nombre]], {nom: % annule}). Diminue `stock`."""
    res, annule = [], collections.defaultdict(float)
    for nom, voulu in besoins:
        if voulu <= 0 or places <= 0 or len(res) >= cases:
            continue
        choix = []
        for w, n in stock.items():
            e = tables["engins"].get(w)
            if not e or not e["attaque"] or not e[nom] or n <= 0 or not permis(w) or flanc and not e["flanc"] or any(x[0] == w for x in res):
                continue
            q = min(math.ceil(voulu / e[nom]), places, n, e["maxi"] or n)
            choix.append((-min(voulu, q * e[nom]), e[nom], w, q))
        if choix:
            _, effet, w, q = min(choix)
            res.append([w, q])
            annule[nom] += q * effet
            places -= q
            stock[w] -= q
    return res, annule


def _soldats(ordre, stock, places, cases):
    res = [[w, q] for w, q in combat.repartir(stock, ordre, places, cases)]       # 31/12 : peu de cases : le soldat qui remplit le mieux
    for w, q in res:
        stock[w] -= q
    return res


def _essai(cotes, g, fort, b, tables, stock, ordre, vagues_max, permis, places_cour, marge, renforts, butin, sans_bonus):
    """Une attaque sur ces cotes -> {"vagues", "cour", "pertes", "envoyes"}, ou None si elle risque de perdre."""
    stock, niveau = dict(stock), fort["niveau"]
    permises = combat.cases_permises(niveau)
    place = {c: combat.soldats_centre(niveau, 0 if sans_bonus else int(b[PLACES_CENTRE])) if c == "M"
             else combat.soldats_flanc(niveau, 0 if sans_bonus else int(b[PLACES_FLANC])) for c in COTES}
    vagues, survivants, pertes, battus = [], collections.Counter(), 0.0, []
    vide = lambda: {c: {"T": [], "U": []} for c in COTES}                     # noqa: E731
    for c in cotes:
        reste, i, flanc = 1.0, 0, c != "M"
        while reste > 0.01 and sum(g[c]["soldats"].values()):
            if i >= vagues_max:
                return None
            if i == len(vagues):
                vagues.append(vide())
            u = _soldats(ordre, stock, place[c], permises[(c, "U")])
            if not u:
                return None
            m, d = _attaque(u, tables, b, c)
            if m + d <= 0:
                return None
            pm = m / (m + d)
            besoins = [("mur", fort["mur"] - b[MUR])] + ([] if flanc else [("porte", fort["porte"] - b[PORTE])]) + [("fosse", fort["fosse"] - b[FOSSE])]
            besoins += [("melee", g[c]["melee"])] if pm > 0.5 else [("distance", g[c]["distance"])]
            t, annule = choisir_engins(besoins, stock, tables, combat.outils_flanc(niveau) if flanc else combat.outils_front(niveau),
                                       permises[(c, "T")], permis, flanc)
            protection = sum(max(0, v - annule[nom]) for nom, v in besoins if nom in ("mur", "porte", "fosse"))
            defense = reste * _defense(g[c]["soldats"], tables, pm, g[c]["melee"] - annule["melee"], g[c]["distance"] - annule["distance"], protection)
            vagues[i][c] = {"T": t, "U": u}
            n = sum(q for _, q in u)
            if m + d >= marge * defense:
                part = (defense / (m + d)) ** 1.5
                pertes += n * part
                for w, q in u:
                    survivants[w] += q * (1 - part)
                reste = 0
            elif m + d >= defense:                        # sans doute gagnee, mais de peu : une vague de plus par securite
                pertes += n * (defense / (m + d)) ** 1.5
                reste = 0.3
            else:                                         # vague perdue : elle use la defense, la suivante finit (prudent : moitie de l'effet)
                pertes += n
                reste = max(0.05, reste - 0.5 * reste * ((m + d) / defense) ** 1.5)
            i += 1
        battus.append(c)
    # la cour : les vainqueurs des cotes, les renforts gratuits, puis nos soldats s'il en manque
    contre = collections.Counter(g["cour"]["soldats"])
    for c in COTES:
        if c not in battus:
            contre.update(g[c]["soldats"])
    cour, exige = [], 0.0
    if sum(contre.values()):
        gratuits = renforts * PUISSANCE_RENFORT * (1 + (b[TOUT] + b[COUR]) / 100)

        def rapport(plus):
            m, d = _attaque(list(survivants.items()) + plus, tables, b, "cour")
            d += gratuits
            if m + d <= 0:
                return 0.0
            f = _defense(contre, tables, m / (m + d), g["cour"]["melee"], g["cour"]["distance"], 0) * (SANS_COTE if len(battus) == 1 else 1)
            return (m + d) / f if f else 99.0
        if rapport([]) < marge and places_cour:
            voulu = _soldats(ordre, dict(stock), places_cour, combat.CASES_COUR)
            for w, q in voulu:
                stock[w] -= q
            cour = voulu
        exige = rapport(cour)
        if exige < marge:
            return None
        ici = sum(survivants.values()) + sum(q for _, q in cour)
        notre = ici / (ici + renforts) if ici + renforts else 0
        pertes += ici * notre * (1 / exige) ** 1.5
    # butin : des vagues en plus sur les memes cotes, tant qu'il en reste sur l'ile
    envoyes = lambda: [p for v in vagues for c in COTES for p in v[c]["U"]] + cour           # noqa: E731
    porte = lambda: (sum(q * tables["unites"][w]["porte"] for w, q in envoyes()) + renforts * PORTE_RENFORT) * (1 + b[BUTIN] / 100)    # noqa: E731
    i = 0
    while porte() < butin and i < vagues_max:
        if i == len(vagues):
            vagues.append(vide())
        for c in sorted(cotes, key=lambda c: c != "M"):
            if not vagues[i][c]["U"] and porte() < butin:
                vagues[i][c]["U"] = _soldats(ordre, stock, place[c], permises[(c, "U")])
        i += 1
    while vagues and not any(vagues[-1][c]["U"] for c in COTES):
        vagues.pop()
    return {"vagues": vagues, "cour": cour, "pertes": int(round(pertes)), "envoyes": sum(q for _, q in envoyes()), "cotes": battus,
            "au_dessus": any(sum(q for _, q in v[c]["U"]) > (combat.soldats_centre(niveau) if c == "M" else combat.soldats_flanc(niveau))
                             for v in vagues for c in COTES)}


def prevoir(adi, fort, b, tables, attaque, marge=MARGE, renforts=0):
    """Une attaque deja composee gagnerait-elle, avec la meme marge que celles du bot ? -> pertes estimees, ou None."""
    g = garnison(adi, tables)
    if g is None:
        return None
    survivants, contre, pertes, battus = collections.Counter(), collections.Counter(g["cour"]["soldats"]), 0.0, 0
    for c in COTES:
        reste = 1.0 if sum(g[c]["soldats"].values()) else 0
        for v in attaque["vagues"]:
            u, n = v[c]["U"], sum(q for _, q in v[c]["U"])
            m, d = _attaque(u, tables, b, c)
            if m + d <= 0:
                continue
            if reste <= 0.01:
                survivants.update({w: q for w, q in u})
                continue
            annule = lambda nom: sum(tables["engins"].get(w, {}).get(nom, 0) * q for w, q in v[c]["T"])         # noqa: B023,E731
            protection = sum(max(0, fort[nom] - b[t] - annule(nom)) for nom, t in (("mur", MUR), ("fosse", FOSSE)) + ((("porte", PORTE),) if c == "M" else ()))
            defense = reste * _defense(g[c]["soldats"], tables, m / (m + d), g[c]["melee"] - annule("melee"), g[c]["distance"] - annule("distance"), protection)
            part = min(1.0, (defense / (m + d)) ** 1.5)
            pertes += n * part
            survivants.update({w: q * (1 - part) for w, q in u})
            reste = 0 if m + d >= marge * defense else 0.3 if m + d >= defense else max(0.05, reste - 0.5 * reste * ((m + d) / defense) ** 1.5)
        if reste <= 0.01:
            battus += 1
        else:
            contre.update(g[c]["soldats"])
    if not battus:
        return None
    if sum(contre.values()):
        m, d = _attaque(list(survivants.items()) + attaque["cour"], tables, b, "cour")
        d += renforts * PUISSANCE_RENFORT * (1 + (b[TOUT] + b[COUR]) / 100)
        if m + d <= 0:
            return None
        f = _defense(contre, tables, m / (m + d), g["cour"]["melee"], g["cour"]["distance"], 0) * (SANS_COTE if battus == 1 else 1)
        if m + d < marge * f:
            return None
        ici = sum(survivants.values()) + sum(q for _, q in attaque["cour"])
        pertes += ici * (ici / (ici + renforts) if ici + renforts else 0) * (f / (m + d)) ** 1.5
    return int(round(pertes))


def choisir(adi, fort, b, tables, stock, ordre, vagues_max, permis, places_cour=0, marge=MARGE, croire_renforts=True, sans_bonus=False, butin=0,
            pertes_max=100):
    """La meilleure attaque contre ce fort -> (attaque, texte), ou (None, raison).
    fort : {"faible", "niveau", "mur", "porte", "fosse"} ; ordre : soldats, le meilleur d'abord ; croire_renforts False : une attaque d'un
    seul cote comptant sur les renforts de ce commandant a deja ete perdue ; pertes_max : % de soldats perdus accepte (estimation).
    "seul" dans l'attaque : elle compte sur les renforts gratuits."""
    g = garnison(adi, tables)
    if g is None:
        return None, "le jeu ne donne pas les soldats du fort"
    if not any(stock.get(w, 0) for w in ordre):
        return None, "plus de soldats choisis sur l'ile"
    renforts = b["renforts"] if croire_renforts else 0

    trop = []

    def essai(cotes, avec=renforts):
        e = _essai(cotes, g, fort, b, tables, stock, ordre, vagues_max, permis, places_cour, marge, avec, butin, sans_bonus)
        if e and e["pertes"] * 100 > e["envoyes"] * pertes_max:
            trop.append(e)
            return None
        return e
    seuls = [e for e in (essai((c,)) for c in COTES) if e]
    seul = min(seuls, key=lambda e: (e["pertes"], e["envoyes"]), default=None)
    if not fort["faible"] and renforts and seul:
        return dict(seul, seul=True), "cote %s seulement, %d renforts gratuits dans la cour" % (NOMS[seul["cotes"][0]], renforts)
    tous = essai(COTES)
    if tous:
        return tous, "tous les cotes"
    deux = [e for e in (essai(p) for p in (("L", "M"), ("M", "R"), ("L", "R"))) if e]
    if deux:
        e = min(deux, key=lambda e: (e["pertes"], e["envoyes"]))
        return e, "cotes %s et %s" % tuple(NOMS[c] for c in e["cotes"])
    if seul:
        return seul, "cote %s seulement, pas assez de soldats pour les autres" % NOMS[seul["cotes"][0]]
    if trop:
        return None, "trop de pertes prevues (limite %d %%)" % pertes_max
    return None, "pas assez de soldats ou d'engins pour gagner a coup sur"
