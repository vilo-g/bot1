"""Difficulte des evenements (01/01/2027) : samourais + Daimyo, nomades + Khan, Corbeaux de sang.

Le jeu la demande une fois par evenement, et elle ne change plus ensuite. Le bot la choisit au demarrage du module, seulement si :
  - le joueur l'a demande (rubrique "difficultes" de config.json : {"80": 7} = Expert pour les samourais) ;
  - elle n'est pas deja choisie dans le jeu ;
  - elle est debloquee. Sinon : la plus haute debloquee en dessous. Jamais de rubis (C2U toujours a 0).
Deja choisie et differente de celle voulue (01/01) : plus facile, le module continue ; plus dure, il continue mais s'arrete a la 1re defaite
(module.plus_dure) ; mode classique d'un seul cote : samourais et Daimyo ne demarrent pas
(l'armee n'est pas la bonne), les autres continuent et le disent.

Messages : sei -> E[] : {"EID": evenement, "EASE": 1 si le choix existe, "EDID": difficulte choisie, 0 = mode classique, -1 ou absent si pas encore} ;
           vli -> {"FA": [succes termines]} ; un succes "unlocksDifficulty" (items.json) debloque une difficulte ;
           sede {"EID","EDID","C2U"} -> 0 choisie, 438 deja choisie, 439 verrouillee, 440 rubis demandes.
"""
import json
import os
import time

import tours
from tours import T

RUBRIQUE = "difficultes"
NOMS = {1: "Facile", 2: "Facile+", 3: "Intermédiaire", 4: "Intermédiaire+", 5: "Difficile", 6: "Difficile+", 7: "Expert", 8: "Expert+",
        9: "Maître", 10: "Maître+", 11: "Grand maître"}
CLASSIQUE = -1                       # mode classique : EDID 0, toujours permis
NOMS[CLASSIQUE] = "Mode classique"
NOMADES, SAMOURAIS, CORBEAUX = 72, 80, 103
BLOQUES = (SAMOURAIS,)                # mode classique d'un seul cote : pas lances (demande du joueur, 01/01)
EVENEMENTS = {SAMOURAIS: "samourais", NOMADES: "nomades", CORBEAUX: "Corbeaux de sang"}
FICHIER_VU = os.path.join(tours.DOSSIER_CAPTURES, "difficultes.json")
DEJA, VERROUILLEE, RUBIS = 438, 439, 440


def nom(rang):
    return tours.sans_accents(NOMS.get(rang, "difficulte %s" % rang))


def reglages(tout):
    """Rubrique de config.json -> {evenement: rang voulu} (rien de regle : vide)."""
    c = tout.get(RUBRIQUE) if isinstance(tout, dict) else None
    c = c if isinstance(c, dict) else {}
    return {e: c[str(e)] for e in EVENEMENTS if type(c.get(str(e))) is int and c[str(e)] in NOMS}


def charger(chemin=None):
    """items.json -> {evenement: {rang: {"id", "verrou", "succes"}}}."""
    with open(chemin or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        d = json.load(f)
    succes = {int(a["unlocksDifficulty"]): int(a["achievementID"]) for a in d.get("achievements") or [] if a.get("unlocksDifficulty")}
    res = {}
    for x in d.get("eventAutoScalingDifficulties") or []:
        i = int(x["difficultyID"])
        res.setdefault(int(x["eventID"]), {})[int(x["difficultyTypeID"])] = {"id": i, "verrou": str(x.get("isLocked") or "0") == "1", "succes": succes.get(i)}
    return res


def debloquees(table, termines):
    """Rangs utilisables sans rubis. Verrouillee sans succes pour l'ouvrir (Grand maitre) : rubis seulement, donc non."""
    return sorted(r for r, x in table.items() if not x["verrou"] or (x["succes"] is not None and x["succes"] in termines))


def a_essayer(voulu, libres):
    """La difficulte voulue puis celles en dessous, de la plus haute a la plus basse."""
    return sorted((r for r in libres if r <= voulu), reverse=True)


def lire_vu(compte):
    """captures/difficultes.json de ce compte -> {evenement: {"t", "rang", "debloquees"}}."""
    try:
        with open(FICHIER_VU, encoding="utf-8") as f:
            d = json.load(f)
        return d["evenements"] if str(d.get("compte") or "").lower() == str(compte or "").lower() and isinstance(d.get("evenements"), dict) else {}
    except (OSError, ValueError, AttributeError, KeyError):
        return {}


def _sauver_vu(compte, evenement, **quoi):
    d = lire_vu(compte)
    d[str(evenement)] = dict(d.get(str(evenement)) or {}, t=time.time(), **quoi)
    try:
        with open(FICHIER_VU + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"compte": compte, "evenements": d}, f, ensure_ascii=False)
        os.replace(FICHIER_VU + ".tmp", FICHIER_VU)
    except OSError:
        pass


async def _demander(module, cmd, donnees):
    await module._vider()
    await module.jeu.envoyer(cmd, donnees)
    return await module.jeu.attendre(cmd, 10)


async def _lire_choix(module, evenement):
    """-> (None (evenement absent, ou sans difficulte) ou l'identifiant choisi (-1 : pas encore), instant de la fin de l'evenement ou None)."""
    rep = await _demander(module, "sei", {})
    d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
    if not isinstance(d, dict) or not isinstance(d.get("E"), list):
        raise tours.PasDeReponse("DIFFICULTE : le jeu ne donne pas les evenements en cours")
    e = next((x for x in d["E"] if isinstance(x, dict) and x.get("EID") == evenement), None)
    if e is None or e.get("EASE") != 1:
        return None, None
    fin = time.time() + e["RS"] if type(e.get("RS")) is int and e["RS"] > 0 else None
    return e["EDID"] if type(e.get("EDID")) is int else -1, fin


def _comparer(module, evenement, voulu, rang, autre):
    """Difficulte du jeu (rang) contre celle voulue (None : rien de choisi sur la page). Mode classique d'un seul cote : ArretModule (BLOQUES)."""
    if rang == voulu:
        return
    if CLASSIQUE in (rang, voulu) and evenement in BLOQUES:
        raise tours.ArretModule("DIFFICULTE des %s : ton jeu est en %s, mais %s. Ton armee ne serait pas la bonne : le module n'est pas lance. "
                                "Change la difficulte dans sa page et verifie ton armee."
                                % (EVENEMENTS[evenement], nom(rang) if rang else autre,
                                   "ton reglage est %s" % nom(voulu) if voulu is not None else "tu ne l'as pas choisi dans la page"))
    module._noter("DIFFICULTE des %s : deja choisie dans le jeu (%s), elle ne peut plus changer pour cet evenement."
                  % (EVENEMENTS[evenement], nom(rang) if rang else autre))
    if CLASSIQUE in (rang, voulu):
        module._noter("   ATTENTION : ce n'est pas ton reglage (%s). Verifie ton armee." % nom(voulu))
    elif rang and rang > voulu:
        module.plus_dure = "%s au lieu de %s" % (nom(rang), nom(voulu))
        module._noter("   ATTENTION : c'est plus dur que ton reglage (%s). Verifie ton armee : a la 1re defaite, le bot arrete." % nom(voulu))


def raison_defaite(module):
    """Une defaite vient d'arriver : pourquoi le module s'arrete (difficulte plus dure que voulu), ou None (regle habituelle)."""
    plus = getattr(module, "plus_dure", None)
    return "combat perdu, et le jeu est plus dur que ton reglage (%s) : renforce ton armee, puis relance" % plus if plus else None


async def ligue(module, evenement):
    """Ligue du joueur dans l'evenement (sei, SP.LID), pour le niveau des camps en mode classique. None : pas donnee."""
    rep = await _demander(module, "sei", {})
    d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
    for e in d.get("E") or [] if isinstance(d, dict) else []:
        if isinstance(e, dict) and e.get("EID") == evenement:
            n = (e.get("SP") or {}).get("LID", e.get("LID"))
            return n if type(n) is int and n > 0 else None
    return None


async def assurer(module, evenement):
    """Au debut de la preparation d'un module d'evenement. Rien de demande par le joueur : rien n'est choisi,
    le bot regarde seulement si le jeu est en mode classique (samourais et Daimyo)."""
    module.plus_dure = None
    voulu = reglages(tours.lire_config()).get(evenement)
    if voulu is None and evenement not in BLOQUES:
        return
    compte = module.partage.compte
    try:
        choisi, fin = await _lire_choix(module, evenement)
    except tours.PasDeReponse:
        if voulu is None:
            return
        raise
    if voulu is None:
        if choisi == 0:
            _sauver_vu(compte, evenement, rang=CLASSIQUE, fin=fin)
            _comparer(module, evenement, None, CLASSIQUE, "")
        return
    if choisi is None:
        return
    try:
        table = charger().get(evenement) or {}
    except (OSError, ValueError, KeyError, TypeError) as ex:
        raise tours.ArretModule("DIFFICULTE : donnees du jeu illisibles (%s) : choisis-la toi-meme dans le jeu." % ex)
    rangs = {x["id"]: r for r, x in table.items()}
    rangs[0] = CLASSIQUE
    if choisi != -1:
        rang = rangs.get(choisi)
        _sauver_vu(compte, evenement, rang=rang, fin=fin)
        return _comparer(module, evenement, voulu, rang, "inconnue : %s" % choisi)
    if voulu == CLASSIQUE:
        return await _choisir(module, evenement, {CLASSIQUE: {"id": 0}}, [CLASSIQUE], rangs, voulu)
    rep = await _demander(module, "vli", {})
    d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
    if not isinstance(d, dict) or not isinstance(d.get("FA"), list):       # le choix est definitif : jamais au hasard
        raise tours.PasDeReponse("DIFFICULTE : le jeu ne dit pas lesquelles sont debloquees, rien n'est choisi")
    libres = debloquees(table, set(x for x in d["FA"] if type(x) is int))
    _sauver_vu(compte, evenement, rang=None, fin=fin, debloquees=libres)
    rangs_possibles = a_essayer(voulu, libres)
    if voulu not in libres and rangs_possibles:
        module._noter("DIFFICULTE des %s : %s n'est pas debloquee. Le bot prend la plus haute debloquee en dessous : %s."
                      % (EVENEMENTS[evenement], nom(voulu), nom(rangs_possibles[0])))
    await _choisir(module, evenement, table, rangs_possibles, rangs, voulu)


async def _choisir(module, evenement, table, a_faire, rangs, voulu):
    """Demande la 1re de `a_faire` que le jeu accepte. rangs : identifiant -> rang."""
    for rang in a_faire:
        if module.simulation:
            module._noter("[SIMULATION] DIFFICULTE des %s : %s serait choisie." % (EVENEMENTS[evenement], nom(rang)))
            return
        rep = await _demander(module, "sede", {"EID": evenement, "EDID": table[rang]["id"], "C2U": 0})
        code = rep[1] if rep else None
        if code in (VERROUILLEE, RUBIS):
            module._noter("DIFFICULTE des %s : le jeu dit que %s est verrouillee, essai de celle en dessous." % (EVENEMENTS[evenement], nom(rang)))
            continue
        vrai, fin = await _lire_choix(module, evenement) if code in (None, 0, DEJA) else (-1, None)       # ce que le jeu a retenu
        if vrai == -1 and code in (0, DEJA) and rang == CLASSIQUE:      # accepte, mais pas ecrit dans sei
            vrai = 0
        if vrai in (None, -1):
            raise tours.PasDeReponse("DIFFICULTE des %s : pas choisie (%s)" % (EVENEMENTS[evenement], "pas de reponse" if code is None else "code %s" % code))
        _sauver_vu(module.partage.compte, evenement, rang=rangs.get(vrai), fin=fin)
        if vrai != table[rang]["id"]:                                   # le joueur vient d'en prendre une autre dans le jeu
            return _comparer(module, evenement, voulu, rangs.get(vrai), "inconnue : %s" % vrai)
        module._noter("DIFFICULTE des %s : %s, choisi pour cet evenement." % (EVENEMENTS[evenement], nom(rangs.get(vrai))))
        return
    raise tours.PasDeReponse("DIFFICULTE des %s : aucune n'a pu etre choisie, choisis-la dans le jeu" % EVENEMENTS[evenement])
