"""
cases.py : attaque reglee CASE PAR CASE (26/12), partagee par tous les modules d'attaque.

Reglage "grille" (mode "cases" ; mode "vagues" pour Berimond) :
  {"vagues": [{"L" | "M" | "R": {"U": [[soldat, nombre]...], "T": [[engin, nombre]...]}}...],   # nombre 0 = au maximum
   "suite": true,            # la derniere vague reglee sert aussi pour toutes les suivantes
   "secours": [soldat]}      # il complete quand il manque des soldats (vide : pas d'attaque, le bot attend)

Regles choisies par le joueur :
  - les nombres ecrits d'abord (dans l'ordre des cases), puis les cases « au maximum » se partagent a parts egales la place qui reste ;
    si l'une manque de soldats, l'autre complete ;
  - un nombre plus grand que la place : le maximum possible ;
  - il manque des soldats (et pas de secours) ou des engins, a n'importe quelle vague : pas d'attaque ;
  - JAMAIS plus que la place : controler() recompte chaque cote juste avant l'envoi, quel que soit le mode d'attaque.
"""
import combat

MODE = "cases"
VAGUES = 4                      # vagues reglables (la 4e sert pour toutes les suivantes)
VAGUES_MAX = 20                 # au plus dans un reglage (anciennes grilles de Berimond)
NOMBRE_MAX = 100000
# Engins permis contre une tour ou une forteresse, dans tous les royaumes (items.json : canBeUsedToAttackNPC, allowedToAttack)
ENGINS_TOURS = (614, 649, 611, 648, 620, 635, 651, 650, 256)
# beliers : la porte est au centre (items.json, slotTypes sans la case des flancs)
BELIERS = frozenset((611, 648, 154, 155, 770, 738, 141, 167, 25, 170))
# tour de gloire : un seul choix (256), 11 niveaux (256 a 266) ; le jeu en limite le nombre par vague, tous cotes confondus
NIVEAUX_ENGIN = {256: tuple(range(266, 255, -1))}
LIMITE_VAGUE = {255 + n: 19 + n for n in range(1, 12)}


def entier(x):
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def valide(g, soldats, engins):
    """Grille utilisable : identifiants permis, nombre de cases du jeu, pas d'engins sans soldat, au moins un soldat en vague 1."""
    if not isinstance(g, dict) or not isinstance(g.get("vagues"), list) or not 1 <= len(g["vagues"]) <= VAGUES_MAX:
        return False
    s = g.get("secours", [])
    if not isinstance(s, list) or len(s) > 1 or any(w not in soldats for w in s) or not isinstance(g.get("suite", True), bool):
        return False
    for v in g["vagues"]:
        for c in "LMR":
            x = v.get(c) if isinstance(v, dict) else None
            if not isinstance(x, dict):
                return False
            for genre, permis in (("U", soldats), ("T", engins)):
                l = x.get(genre)
                if not isinstance(l, list) or len(l) > combat.NB_CASES[(c, genre)] or not all(
                        isinstance(p, list) and len(p) == 2 and p[0] in permis and entier(p[1]) is not None and 0 <= p[1] <= NOMBRE_MAX for p in l):
                    return False
                if genre == "T" and l and (not x["U"] or c != "M" and any(p[0] in BELIERS for p in l)):
                    return False
    return any(g["vagues"][0][c]["U"] for c in "LMR")


def soldats_ecrits(g):
    """Soldats ecrits dans les vagues, toutes ensemble ; None s'il y a une case « au maximum »."""
    q = [n for v in g["vagues"] for c in "LMR" for _, n in v[c]["U"]]
    return None if 0 in q else sum(q)


def manque_minimum(vagues, niveau):
    """Texte si ces vagues ont moins de soldats que le minimum du jeu contre une cible de ce niveau, sinon None."""
    n, mini = sum(q for v in vagues for c in "LMR" for _, q in v[c]["U"]), combat.min_attaquants(niveau)
    return "le jeu demande au moins %d soldats dans les vagues, il y en a %d" % (mini, n) if n < mini else None


def vagues_de(g, nb):
    """Les `nb` premieres vagues de la grille ; "suite" : la derniere reglee est repetee."""
    v = g["vagues"][:nb]
    return v + [g["vagues"][-1]] * (nb - len(v)) if g.get("suite") and len(v) < nb else v


def soldats_de(g):
    """Soldats choisis dans la grille, dans l'ordre des vagues, sans doublon (le secours a la fin)."""
    return list(dict.fromkeys([w for v in g["vagues"] for c in "MLR" for w, _ in v[c]["U"]] + list(g.get("secours") or [])))


def fusionner(piles):
    """Le meme soldat (ou engin) dans deux cases : une seule pile ; « au maximum » l'emporte."""
    res = {}
    for w, q in piles:
        res[w] = 0 if q == 0 or res.get(w) == 0 else res.get(w, 0) + q
    return list(res.items())


def partager(place, plafonds):
    """Partage `place` a parts egales entre des cases qui ont chacune un plafond ; ce qu'une case ne peut pas prendre va aux autres.
    63 places pour deux cases : 32 + 31. -> liste de nombres (leur somme <= place)."""
    parts = [0] * len(plafonds)
    while place > 0:
        ouvertes = [i for i, p in enumerate(plafonds) if parts[i] < p]
        if not ouvertes:
            break
        base, plus = divmod(place, len(ouvertes))
        for rang, i in enumerate(ouvertes):
            n = min(base + (rang < plus), plafonds[i] - parts[i])
            parts[i] += n
            place -= n
    return parts


def _voulus(piles, place, plafond):
    """Nombre de chaque pile : les nombres ecrits d'abord (limites a la place), puis le partage des « au maximum »."""
    res, reste = {}, max(0, place)
    for w, q in piles:
        if q:
            res[w] = min(q, reste)
            reste -= res[w]
    maxi = [w for w, q in piles if not q]
    res.update(zip(maxi, partager(reste, [plafond(w) for w in maxi])))
    return res, reste - sum(res[w] for w in maxi) if maxi else 0


def remplir_soldats(piles, reste, nb_cases, place, niveaux, secours=()):
    """Soldats d'un cote. `reste` (stock) est diminue. niveaux : soldat choisi -> ses numeros, du plus haut niveau au plus bas (chaque niveau
    prend une case). Plus de choix que de cases ouvertes (cible de petit niveau) : les premiers. -> (piles posees, nombre de soldats qui
    manquent)"""
    piles = fusionner(piles)[:nb_cases]
    voulus, manque = _voulus(piles, place, lambda w: sum(reste.get(x, 0) for x in niveaux(w)))
    pose, en_defaut = [], []

    def prendre(unites, nombre, libres):
        total = 0
        for w, q in combat.repartir(reste, unites, nombre, max(0, libres), deja=[x for x, _ in pose]) if nombre > 0 else ():
            reste[w] -= q
            total += q
            pile = next((p for p in pose if p[0] == w), None)
            if pile is None:
                pose.append([w, q])
            else:
                pile[1] += q
        return total

    a_poser = [(w, voulus[w]) for w, _ in piles if voulus[w] > 0]
    for i, (w, n) in enumerate(a_poser):                  # une case au moins gardee pour chaque choix suivant
        eu = prendre(niveaux(w), n, nb_cases - len(pose) - (len(a_poser) - i - 1))
        if eu < n:
            en_defaut.append([w, n - eu])
    for d in en_defaut:                                   # cases encore libres : les autres niveaux du meme soldat
        d[1] -= prendre(niveaux(d[0]), d[1], nb_cases - len(pose))
    manque += sum(d[1] for d in en_defaut)
    maxi = [x for w, q in piles if not q for x in niveaux(w)]
    if maxi:
        manque -= prendre(maxi, manque, nb_cases - len(pose))
    aide = [x for w in secours for x in niveaux(w)]
    if aide and manque > 0:
        manque -= prendre(aide, manque, nb_cases - len(pose))
        # plus de case libre : la plus petite pile incomplete laisse sa place au soldat de secours
        courts = {x for w, _ in piles for x in niveaux(w)} - set(aide)
        for pile in sorted((p for p in pose if p[0] in courts), key=lambda p: p[1]):
            if manque <= 0:
                break
            if sum(reste.get(x, 0) for x in dict.fromkeys(aide)) < manque + pile[1]:
                continue                                  # pas assez de soldats de secours pour la remplacer
            pose.remove(pile)
            reste[pile[0]] += pile[1]
            manque += pile[1]
            manque -= prendre(aide, manque, nb_cases - len(pose))
    return pose, max(0, manque)


def _niveau_engin(w, reste, pris, voulu):
    """Engin a niveaux : le plus haut niveau qui suffit (dans sa limite par vague), sinon celui qui en donne le plus."""
    limite = lambda x: max(0, LIMITE_VAGUE.get(x, NOMBRE_MAX) - pris.get(x, 0))         # noqa: E731
    ids = NIVEAUX_ENGIN.get(w, (w,))
    for x in ids:
        if reste.get(x, 0) >= min(voulu, limite(x)) > 0:
            return x, limite(x)
    x = max(ids, key=lambda i: (min(reste.get(i, 0), limite(i)), i))
    return x, limite(x)


def remplir_engins(piles, reste, place, pris, nb_cases=None):
    """Engins d'un cote. pris : ceux deja poses dans cette vague (limite par vague) ; nb_cases : cases ouvertes (les premiers choix).
    -> (piles posees, nombre d'engins qui manquent)"""
    choix, limites = [], {}
    for w, q in fusionner(piles)[:nb_cases]:
        x, limites[x] = _niveau_engin(w, reste, pris, min(q or place, place))
        choix.append((x, min(q, limites[x]) if q else 0) if limites[x] else (x, -1))
    choix = [(x, q) for x, q in choix if q >= 0]          # limite de la vague deja atteinte par un autre cote
    ideal, _ = _voulus(choix, place, lambda x: limites[x])
    reel, _ = _voulus(choix, place, lambda x: min(limites[x], reste.get(x, 0)))
    pose = []
    for x, _ in choix:
        n = min(reel[x], reste.get(x, 0))
        if n > 0:
            reste[x] -= n
            pris[x] = pris.get(x, 0) + n
            pose.append([x, n])
    return pose, sum(ideal.values()) - sum(q for _, q in pose)


def remplir(g, stock, nb, places, places_outils, niveaux, erreur, nom, niveau):
    """Toutes les vagues. places / places_outils : {"L", "M", "R"} de la cible, niveau : le sien (cases ouvertes). erreur : exception levee s'il manque quelque chose
    (PlusDeSoldats : le module attend). -> (vagues, stock restant)"""
    reste, vagues, permises = dict(stock), [], combat.cases_permises(niveau)
    for i, v in enumerate(vagues_de(g, nb)):
        vague, pris = {c: {"T": [], "U": []} for c in ("L", "R", "M")}, {}
        for c in "LMR":
            ou = "vague %d, %s" % (i + 1, combat.NOMS_COTES[c])
            vague[c]["U"], manque = remplir_soldats(v[c]["U"], reste, permises[(c, "U")], places[c], niveaux, g.get("secours") or ())
            if manque:
                raise erreur("%s : il manque %d soldat(s) (%s)." % (nom, manque, ou))
            vague[c]["T"], manque = remplir_engins(v[c]["T"], reste, places_outils[c], pris, permises[(c, "T")])
            if manque:
                raise erreur("%s : il manque %d engin(s) (%s)." % (nom, manque, ou))
        vagues.append(vague)
    while len(vagues) > 1 and not any(vagues[-1][c]["U"] for c in "LRM"):
        vagues.pop()
    texte = manque_minimum(vagues, niveau)                # 01/01 : sinon le jeu refuse l'attaque (code 100)
    if texte:
        raise erreur("%s : %s." % (nom, texte))
    return vagues, reste


def controler(vagues, places, places_outils, niveau):
    """Dernier controle avant l'envoi : aucun cote n'a plus de soldats, d'engins ou de cases que permis ; ce qui depasse est retire (la derniere
    pile d'abord). -> textes de ce qui a ete retire ([] : tout etait bon)"""
    textes, permises = [], combat.cases_permises(niveau)
    for i, v in enumerate(vagues):
        pris = {}
        for c in "LMR":
            for genre, place in (("U", places[c]), ("T", places_outils[c])):
                avant, garde, libre = sum(q for _, q in v[c][genre]), [], place
                for w, q in v[c][genre][:permises[(c, genre)]]:
                    n = min(q, libre, LIMITE_VAGUE.get(w, NOMBRE_MAX) - pris.get(w, 0)) if genre == "T" else min(q, libre)
                    if n > 0:
                        garde.append([w, n])
                        libre -= n
                        if genre == "T":
                            pris[w] = pris.get(w, 0) + n
                if sum(q for _, q in garde) < avant:
                    v[c][genre] = garde
                    textes.append("vague %d, %s : %d %s ramenes a %d (place de la cible)" % (
                        i + 1, combat.NOMS_COTES[c], avant, "soldats" if genre == "U" else "engins", sum(q for _, q in garde)))
    return textes


def resume(g, nom_soldat, nom_engin=lambda w: "engin %d" % w):
    """Lignes pour la console."""
    pile = lambda p, nom: "%s %s" % (p[1] or "max", nom(p[0]))             # noqa: E731
    n = len(g["vagues"])
    lignes = ["%s : %s" % ("vagues %d et suivantes" % n if i == n - 1 and g.get("suite") else "vague %d" % (i + 1), " ; ".join(
        "%s %s" % (combat.NOMS_COTES[c], " + ".join([pile(p, nom_soldat) for p in v[c]["U"]] + [pile(p, nom_engin) for p in v[c]["T"]]))
        for c in "LMR" if v[c]["U"]) or "vide") for i, v in enumerate(g["vagues"])]
    s = g.get("secours")
    return lignes + ["soldat de secours : %s" % (nom_soldat(s[0]) if s else "aucun (s'il manque des soldats, le bot attend)")]


def au_dessus(vagues, niveau):
    """Un cote a-t-il plus de soldats que la place SANS bonus ? (alors seulement, un refus "trop de soldats" peut venir du bonus)"""
    return any(sum(q for _, q in v[c]["U"]) > combat.plafond_cote(c, niveau) for v in vagues for c in "LMR")
