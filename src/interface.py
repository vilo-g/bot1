#!/usr/bin/env python3
"""
interface.py : INTERFACE GRAPHIQUE locale du bot (page web sur TON PC seulement).

Lancement : outils\\lancer_interface.bat   (ou : py src\\interface.py)
La page s'ouvre dans le navigateur : http://127.0.0.1:8770

- Reglages des modules (tours, forteresses) : les memes que l'assistant de la console, enregistres dans config.json.
- Tableau de bord : choisir les modules, demarrer / arreter le bot, voir les attaques.
- Journal en direct : tout ce que le bot affiche (captures/journal_bot.txt) + les journaux des modules.

Securite : le serveur n'ecoute que sur 127.0.0.1 (ton PC), refuse les autres noms d'hote et les envois venant d'autres sites.
Aucun mot de passe n'est jamais demande ni enregistre ici : au demarrage, une fenetre de console s'ouvre pour le bot
(mot de passe a chaque lancement, sauf apres une coupure ; ensuite les modules attaquent sans rien demander).
Bibliotheque standard seulement (rien a installer).
"""
import argparse
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tours        # noqa: E402
import forteresses  # noqa: E402
import cases            # noqa: E402
import combat       # noqa: E402
import bot          # noqa: E402
import coffre       # noqa: E402
import comptes      # noqa: E402
import copie_reglages  # noqa: E402
import serveurs     # noqa: E402
import maj          # noqa: E402
import achats       # noqa: E402
import sessions     # noqa: E402
import bilan        # noqa: E402
import recrutement  # noqa: E402
import materiaux    # noqa: E402
import defense      # noqa: E402
import difficulte   # noqa: E402
import transferts   # noqa: E402
import montee       # noqa: E402
import evenements   # noqa: E402
import khan         # noqa: E402,F401
import khan_defense  # noqa: E402
import berimond     # noqa: E402
import iles         # noqa: E402
import daimyo  # noqa: E402
import chateaux_direct  # noqa: E402
import roue  # noqa: E402
import limite_attaques  # noqa: E402

ICI = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(ICI, "interface.html")
PORT = 8770
DOSSIER_IMAGES = os.path.join(ICI, "images")
NOMS_UNITES = {215: "Vierge à bouclier", 2069: "Guerrier à arc court relique", 2029: "Guerrier à hache relique",
               6: "Frondeur vétéran", 35: "Lanceur de kunai renégat",
               10: "Horreur mortelle vétéran", 9: "Horreur démoniaque vétéran", 545: "Gardien écaille-lige",
               556: "Tireur de la dure écaille", 523: "Archer ailé de verre", 484: "Pisteuse esseulée", 277: "Loup féroce"}     # noms avec accents pour la page
# 31/12 : les autres soldats, nom du jeu (src/unites.json)
NOMS_UNITES = {**{w: u[0] for w, u in chateaux_direct.lire_unites().items() if w in tours.IDS_UNITES_TOURS}, 299: "Valkyrie pisteuse de Pâques", **NOMS_UNITES}
VERSION = "2027-01-02-comptes"   # doit etre egale a VERSION dans interface.html (la page previent si l'interface n'a pas ete relancee)
ETAT_PERIME = 30            # secondes : sans nouvelle du bot depuis plus longtemps, on le considere arrete
JOURNAUX = {"bot": lambda: bot.FICHIER_CONSOLE, "tours": lambda: tours.FICHIER_JOURNAL,
            "forteresses": lambda: forteresses.FICHIER_JOURNAL}
_verrou = threading.Lock()
_processus = {"p": None}
_maj_cache = {"t": 0, "res": None}
MAJ_CACHE = 600              # secondes entre deux verifications automatiques sur GitHub


def etat_maj(forcer=False):
    """Version installee / disponible sur GitHub (verification gardee 10 min, sauf si on la demande)."""
    t = time.time()
    if forcer or _maj_cache["res"] is None or t - _maj_cache["t"] > MAJ_CACHE:
        _maj_cache["res"], _maj_cache["t"] = maj.verifier(comptes.PROGRAMME), t
    return dict(_maj_cache["res"], verifie_a=time.strftime("%H:%M", time.localtime(_maj_cache["t"])))


def installer_maj():
    e = etat_bot()
    autres = comptes.autres_en_marche()
    if autres:                                       # 02/01 : le programme est le meme pour tous les comptes
        raise ErreurSaisie(["Arrête d'abord le bot de tes autres comptes (%s), puis relance la mise à jour." % ", ".join(autres)])
    try:
        res = maj.installer(comptes.PROGRAMME, bot_en_marche=e.get("etat") not in ("arrete", None))
    except maj.ErreurMaj as ex:
        raise ErreurSaisie([str(ex)])
    _maj_cache["res"] = None
    return res


class ErreurSaisie(ValueError):
    """Liste d'erreurs lisibles (une par champ)."""
    def __init__(self, erreurs):
        super().__init__("; ".join(erreurs))
        self.erreurs = erreurs


# ============================================================================== verification des reglages envoyes par la page
def _entier(v, nom, mini=None, maxi=None, erreurs=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (isinstance(v, float) and v != int(v)):
        if isinstance(v, str) and v.strip().isascii() and v.strip().isdigit():
            v = int(v.strip())
        else:
            erreurs.append("%s : nombre entier attendu." % nom)
            return None
    v = int(v)
    if (mini is not None and v < mini) or (maxi is not None and v > maxi):
        erreurs.append("%s : entre %s et %s." % (nom, mini, maxi))
        return None
    return v


def _commandants(v, erreurs):
    try:
        return tours.analyser_commandants(v if isinstance(v, str) else ";".join(str(x) for x in v))
    except (ValueError, TypeError) as e:
        erreurs.append("Commandants : %s" % e)
        return None


def _commandants_chateau(v, nom, erreurs):
    """Module defense : un ou plusieurs commandants pour un chateau (2, "2;3" ou [2, 3]) -> liste ; vide ou faux -> None."""
    if v in (None, "", []):
        return None
    try:
        return tours.analyser_commandants(";".join(str(x) for x in v) if isinstance(v, list) else str(v))
    except ValueError as e:
        erreurs.append("%s : %s" % (nom, e))
        return None


def _nom_chateau(cle):
    return "avant-poste " + cle[2:] if cle.startswith("ap") else tours.ROYAUMES[int(cle)]


def _grille_cases(g, nom, erreurs, engins, soldats=tours.IDS_UNITES_TOURS):
    """Attaque case par case de la page (26/12) -> grille valide (cases.valide) : cases vides ignorées, quantité vide ou 0 = au maximum."""
    g = g if isinstance(g, dict) else {}
    noms = {"L": "flanc gauche", "M": "centre", "R": "flanc droit"}
    vagues = (list(g["vagues"]) if isinstance(g.get("vagues"), list) else [])[:cases.VAGUES]
    res = {"vagues": [], "suite": True, "secours": [w for w in (g.get("secours") if isinstance(g.get("secours"), list) else []) if w][:1]}
    if any(w not in soldats for w in res["secours"]):
        erreurs.append("%s : soldat de secours inconnu." % nom)
    for i in range(cases.VAGUES):
        v = vagues[i] if i < len(vagues) and isinstance(vagues[i], dict) else {}
        w = {}
        for c in "LMR":
            s, ou = v.get(c) if isinstance(v.get(c), dict) else {}, "%s, vague %d, %s" % (nom, i + 1, noms[c])
            w[c] = {}
            for genre, permis in (("U", soldats), ("T", engins)):
                l = [p for p in (s.get(genre) if isinstance(s.get(genre), list) else []) if isinstance(p, list) and len(p) == 2 and p[0]]
                if len(l) > combat.NB_CASES[(c, genre)] or any(p[0] not in permis or genre == "T" and c != "M" and p[0] in cases.BELIERS for p in l):
                    erreurs.append("%s : ce choix ne va pas ici." % ou)
                w[c][genre] = [[p[0], 0 if p[1] in (None, "", 0, "0") else _entier(p[1], "%s : nombre (vide = max)" % ou, 1, cases.NOMBRE_MAX, erreurs)]
                               for p in l]
            if w[c]["T"] and not w[c]["U"]:
                erreurs.append("%s : mets au moins 1 soldat avec les engins." % ou)
        res["vagues"].append(w)
    if not any(res["vagues"][0][c]["U"] for c in "LMR"):
        erreurs.append("%s : la vague 1 est vide, mets au moins 1 soldat (bouton « Régler l'attaque »)." % nom)
    return res


def _minimum_soldats(g, nom, erreurs, mini=combat.min_attaquants(70)):
    """01/01 : moins de soldats que le minimum du jeu (32 contre une cible de niveau 70 et plus) : l'attaque serait refusee. La vague 1 vide
    et les nombres faux sont deja signales."""
    try:
        n = cases.soldats_ecrits(g)
    except TypeError:
        return
    if n is not None and 0 < n < mini and any(g["vagues"][0][c]["U"] for c in "LMR"):
        erreurs.append("%s : %d soldat%s seulement dans les vagues. Le jeu en demande au moins %d pour attaquer (la cour ne compte pas)."
                       % (nom, n, "s" if n > 1 else "", mini))


def _reglages_communs(src, nom, erreurs, b, engins=cases.ENGINS_TOURS, soldats=tours.IDS_UNITES_TOURS):
    """mode, presets, cotes ou grille case par case, cheval (+ distance des plumes) : communs aux modules. Les réglages valides de l'autre
    mode restent gardés (rien n'est perdu quand on change de mode)."""
    mode = src.get("mode")
    if mode not in ("auto", "presets", cases.MODE):
        erreurs.append("%s : choisis le remplissage automatique, case par case ou les présélections." % nom)
        return
    b["mode"] = mode
    if mode != cases.MODE and src.get("grille"):
        perdu = []
        g = _grille_cases(src["grille"], nom, perdu, engins, soldats)
        if not perdu:
            b["grille"] = g
    if mode == cases.MODE:
        b["grille"] = _grille_cases(src.get("grille"), nom, erreurs, engins, soldats)
        _minimum_soldats(b["grille"], nom, erreurs)
        if combat.normaliser_cotes(src.get("cotes")):
            b["cotes"] = combat.normaliser_cotes(src["cotes"])
    elif mode == "auto":
        cotes = combat.normaliser_cotes(src.get("cotes"))
        if cotes is None:
            erreurs.append("%s : choisis au moins un côté (flanc gauche, centre, flanc droit)." % nom)
        else:
            b["cotes"] = cotes
    else:
        p = src.get("presets")
        if not isinstance(p, list) or len(p) != tours.NB_PRESELECTIONS_DEMANDEES:
            erreurs.append("%s : %d numéros de présélection." % (nom, tours.NB_PRESELECTIONS_DEMANDEES))
        else:
            nums = [_entier(x, "%s, présélection vague %d" % (nom, i + 1), 1, tours.NB_PRESELECTIONS_MAX, erreurs) for i, x in enumerate(p)]
            if None not in nums:
                b["presets"] = nums
    if src.get("cheval") not in ("C", "F", "CF"):
        erreurs.append("%s : cheval C (pièces), F (plumes) ou CF." % nom)
    else:
        b["cheval"] = src["cheval"]
        if src["cheval"] == "CF":
            d = _entier(src.get("distance_plumes"), "%s, distance des plumes" % nom, 1, 1000, erreurs)
            if d is not None:
                b["distance_plumes"] = d


def _depart(data, ancienne, nom, erreurs):
    """21/12 : chateau de depart du vert propre au module : {"depart": "principal" | "ap1" a "ap3"} (ou l'identifiant choisi dans
    la console avant le 20/12). Absent de la demande : l'ancien est garde ; {} : aucun choix (celui des tours, comme avant)."""
    v = data.get("depart") or (ancienne.get("depart") if isinstance(ancienne, dict) else None)
    if not v:
        return {}
    if v in tours.DEPARTS_VERT or isinstance(v, int) and not isinstance(v, bool) and v > 0:
        return {"depart": v}
    erreurs.append("%s, château de départ au vert : le château principal ou un avant-poste (1 à 3)." % nom)
    return {}


def figer_departs(tout):
    """21/12 : un module regle avant ce jour n'a pas encore son chateau de depart : il utilise celui des tours. Quand le joueur
    change celui des tours, on note l'ancien dans ces modules : le changement ne concerne que les tours. -> {rubrique: reglages}."""
    ct = tout.get("tours") if isinstance(tout.get("tours"), dict) else {}
    sans = lambda c: isinstance(c, dict) and not c.get("depart")
    fige = lambda c: dict(c, depart=tours.chateaux_module(ct, c).get("0") or "principal")
    res = {r: fige(tout[r]) for r in (montee.RUBRIQUE, achats.RUBRIQUE) if sans(tout.get(r))}
    ev = tout.get(evenements.RUBRIQUE)
    parties = {g: fige(ev[g]) for g in ("nomades", "samourais", "corbeaux", "khan") if sans(ev.get(g))} if isinstance(ev, dict) else {}
    if parties:
        res[evenements.RUBRIQUE] = dict(ev, **parties)
    return res


def _royaumes(v, permis, erreurs):
    if not isinstance(v, list) or not v or not all(isinstance(k, int) and not isinstance(k, bool) and k in permis for k in v):
        erreurs.append("Royaumes : coche au moins un royaume (%s)." % ", ".join(tours.ROYAUMES[k] for k in permis))
        return None
    return list(dict.fromkeys(v))


def normaliser_tours(data, ancienne=None):
    """Reglages du module tours envoyes par la page -> configuration complete (rubrique "tours"), ou ErreurSaisie."""
    ancienne = ancienne if isinstance(ancienne, dict) else {}
    erreurs = []
    cfg = {k: v for k, v in ancienne.items() if k not in ("commandants", "royaumes", "reglages")}
    cfg["commandants"] = _commandants(data.get("commandants", ""), erreurs)
    cfg["royaumes"] = _royaumes(data.get("royaumes"), (0, 1, 2, 3), erreurs)
    regl = dict(ancienne.get("reglages") or {}) if isinstance(ancienne.get("reglages"), dict) else {}
    for k in cfg["royaumes"] or []:
        src = (data.get("reglages") or {}).get(str(k)) or {}
        nom = "Royaume %s" % tours.ROYAUMES[k]
        b = {}
        _reglages_communs(src, nom, erreurs, b)
        if b.get("mode") == "presets" and src.get("vagues_remplies") is not None:      # 31/12 : 1 a 3 vagues seulement ; 4 = toutes
            v = _entier(src["vagues_remplies"], "%s, vagues à envoyer" % nom, 1, 4, erreurs)
            if v is not None:
                b["vagues_remplies"] = v
        sol = src.get("soldats")
        if (not isinstance(sol, list) or not 1 <= len(sol) <= tours.NB_SOLDATS_MAX or len(set(map(str, sol))) != len(sol)
                or not all(isinstance(x, int) and not isinstance(x, bool) and x in tours.IDS_UNITES_TOURS for x in sol)):
            erreurs.append("%s : choisis de 1 à %d unités différentes." % (nom, tours.NB_SOLDATS_MAX))
        elif b.get("mode") == "presets" and len(sol) != 1:
            erreurs.append("%s : une seule unité de remplacement en mode présélections." % nom)
        else:
            b["soldats"], b["soldat"] = list(sol), sol[0]
        if not isinstance(src.get("echelles"), bool):
            erreurs.append("%s : échelles oui ou non." % nom)
        else:
            b["echelles"] = src["echelles"]
        r = _entier(src.get("rayon"), "%s, distance maximale" % nom, 10, 500, erreurs)
        if r is not None and r % 10:
            erreurs.append("%s, distance maximale : un multiple de 10." % nom)
        elif r is not None:
            b["rayon"] = r
        regl[str(k)] = b
    cfg["reglages"] = regl
    dep = data.get("deplacement_accelere", ancienne.get("deplacement_accelere", False))
    if not isinstance(dep, bool):
        erreurs.append("Déplacement accéléré : oui ou non.")
    else:
        cfg["deplacement_accelere"] = dep
    achat = data.get("achat_echelles", ancienne.get("achat_echelles", False))
    if not isinstance(achat, bool):
        erreurs.append("Achat automatique d'échelles : oui ou non.")
    else:
        cfg["achat_echelles"] = achat
    cour = data.get("remplir_cour", ancienne.get("remplir_cour", False))
    if not isinstance(cour, bool):
        erreurs.append("Soldats dans la cour : oui ou non.")
    else:
        cfg["remplir_cour"] = cour                    # 30/11 : cour remplie au maximum (tours et Tours lev max)
    vente = data.get("vente_equipement", ancienne.get("vente_equipement", []))      # 09/12 : vente auto de l'equipement
    if not tours.vente_valide(vente):
        erreurs.append("Vente de l'équipement : raretés inconnues.")
    else:
        cfg["vente_equipement"] = [r for r in tours.RARETES_EQUIPEMENT if r in vente]
    heros = data.get("vente_heros", ancienne.get("vente_heros", True))         # 11/12 : heros (commandants, baillis) aussi
    if not isinstance(heros, bool):
        erreurs.append("Vente des héros : oui ou non.")
    else:
        cfg["vente_heros"] = heros
    gemmes = data.get("vente_gemmes", ancienne.get("vente_gemmes"))                     # 20/12 : vente auto des gemmes
    niveaux = data.get("vente_gemmes_niveaux", ancienne.get("vente_gemmes_niveaux"))
    if not tours.vente_gemmes_valide(gemmes, niveaux):
        erreurs.append("Vente des gemmes : relique, unique, ou un niveau de 1 à 13.")
    else:
        cfg["vente_gemmes"] = [r for r in tours.RARETES_GEMMES if r in (gemmes or [])]
        cfg["vente_gemmes_niveaux"] = sorted(niveaux or [])
    # 24/12 : bonus a garder, par rarete ; une rarete sans bonus coche n'est pas ecrite
    for cle, permises, quoi in (("vente_garder", tours.RARETES_EQUIPEMENT, "l'équipement"), ("vente_gemmes_garder", tours.RARETES_GEMMES, "les gemmes")):
        garder = data.get(cle, ancienne.get(cle))
        if not tours.vente.garder_valide(garder, permises):
            erreurs.append("Vente, bonus à garder pour %s : choix inconnu." % quoi)
        else:
            cfg[cle] = {r: [c for c in tours.vente.CLES if c in garder[r]] for r in permises if (garder or {}).get(r)}
    # 20/12 : chateau de depart du vert (avant : demande dans la console au premier lancement) ; rien = chateau principal.
    # 21/12 : celui des tours seulement, les autres modules ont le leur (voir _depart)
    ch = dict(ancienne["chateaux"]) if isinstance(ancienne.get("chateaux"), dict) else {}
    if isinstance(data.get("chateaux"), dict):
        depart = data["chateaux"].get("0")
        if depart in (None, ""):
            ch.pop("0", None)
        elif depart in tours.DEPARTS_VERT or depart == ch.get("0"):      # identifiant : choisi dans la console avant, garde
            ch["0"] = depart
        else:
            erreurs.append("Royaume vert, château de départ : le château principal ou un avant-poste (1 à 3).")
    cfg["chateaux"] = ch
    cfg.setdefault("niveau_min", 0)
    cfg.setdefault("vagues_base", tours.NB_VAGUES_BASE)
    cfg.setdefault("avec_bonus", False)
    if not erreurs and not tours.config_valide(cfg):
        erreurs.append("Configuration incomplète.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


NOMS_QUARTS = {"hg": "haut gauche", "hd": "haut droite", "bg": "bas gauche", "bd": "bas droite"}


def _distances_par_direction(src, nom, erreurs, b):
    """02/12 : "par_direction" (oui/non) et "distances" {"hg","hd","bg","bd"} (1 a 500 cases). Les distances sont gardees
    meme option decochee (on les retrouve en la recochant) ; obligatoires seulement si l'option est cochee."""
    pd = src.get("par_direction", False)
    if not isinstance(pd, bool):
        erreurs.append("%s, distance par direction : oui ou non." % nom)
        return
    qs = src.get("distances")
    if pd:
        q = {}
        for k in forteresses.QUARTS:
            v = _entier(qs.get(k) if isinstance(qs, dict) else None, "%s, distance %s" % (nom, NOMS_QUARTS[k]), 1,
                        forteresses.DISTANCE_MAX_REGLAGE, erreurs)
            if v is not None:
                q[k] = v
        b["par_direction"] = True
        if len(q) == 4:
            b["distances"] = q
    elif forteresses.distances_valides(qs):
        b["distances"] = {k: qs[k] for k in forteresses.QUARTS}


def cartes_forteresses(fichier=None):
    """02/12, pour le reglage « distance par direction » : par royaume, la carte memorisee la plus recente (chateau de depart,
    portee lue, positions et niveaux des forteresses ; 04/12 : "longues" = [x, y, heure de fin] des forteresses dont le delai
    lu depassait 24 h a la derniere relecture des zones). Lue sur ce PC seulement."""
    try:
        with open(fichier or forteresses.FICHIER_CARTE, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    res = {}
    if not isinstance(d, dict):
        return res
    for cle, b in d.items():
        try:
            kid = int(str(cle).split(":")[0])
            ch = [int(b["chateau"][0]), int(b["chateau"][1])]
            fs = [[int(x), int(y), int(n)] for x, y, n in b["forteresses"]]
            lue = forteresses.en_portee(b.get("portee")) or forteresses.en_portee(b.get("rayon")) or (0, 0, 0, 0)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        maj = b.get("maj") if isinstance(b.get("maj"), (int, float)) else 0
        longues = []
        for v in b.get("longues") or []:
            try:
                longues.append([int(v[0]), int(v[1]), int(v[2])])
            except (TypeError, ValueError, IndexError):
                continue
        if kid in forteresses.ROYAUMES_FORTERESSES and (str(kid) not in res or maj > res[str(kid)]["maj"]):
            res[str(kid)] = {"chateau": ch, "portee": list(lue), "forteresses": fs, "maj": maj, "longues": longues}
    return res


def normaliser_forteresses(data, ancienne=None, autres=None):
    """Reglages du module forteresses -> rubrique "forteresses", ou ErreurSaisie. `autres` : commandants du module tours."""
    ancienne = ancienne if isinstance(ancienne, dict) else {}
    erreurs = []
    cfg = {k: v for k, v in ancienne.items() if k not in ("commandants", "royaumes", "reglages", "reserve")}
    cfg["commandants"] = _commandants(data.get("commandants", ""), erreurs)
    cfg["royaumes"] = _royaumes(data.get("royaumes"), forteresses.ROYAUMES_FORTERESSES, erreurs)
    regl = dict(ancienne.get("reglages") or {}) if isinstance(ancienne.get("reglages"), dict) else {}
    for k in cfg["royaumes"] or []:
        src = (data.get("reglages") or {}).get(str(k)) or {}
        nom = "Royaume %s" % tours.ROYAUMES[k]
        b = {"echelles": False, "soldat": "rapide"}
        _reglages_communs(src, nom, erreurs, b, soldats=tours.IDS_UNITES_FORTERESSES)
        d = _entier(src.get("distance_max"), "%s, distance maximale" % nom, 1, 500, erreurs)
        if d is not None:
            b["distance_max"] = d
        _distances_par_direction(src, nom, erreurs, b)
        v = _entier(src.get("vagues_remplies"), "%s, vagues à remplir" % nom, 1, 4, erreurs)
        if v is not None:
            b["vagues_remplies"] = v
        # 07/12 : vagues pète-engin (1 seul soldat par côté choisi), parmi les vagues remplies
        p = src.get("petes", [])
        if not isinstance(p, list) or not all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 4 for n in p):
            erreurs.append("%s, vagues pète-engin : numéros de vague 1 à 4." % nom)
        else:
            b["petes"] = sorted(set(p))
            if v is not None and b.get("mode") == "auto" and not forteresses.petes_valides(b):
                erreurs.append("%s : garde au moins une vague pleine (toutes les vagues remplies sont en pète-engin)." % nom)
        regl[str(k)] = b
    cfg["reglages"] = regl
    r = data.get("reserve") or {}
    sec = _entier(r.get("secondes", 0), "Réservation, secondes", 0, forteresses.RESERVE_MAX_SECONDES, erreurs)
    communs = forteresses.commandants_communs(cfg["commandants"] or [], autres if autres is not None else forteresses.autres_commandants())
    if sec:
        mx = _entier(r.get("max"), "Réservation, maximum", 1, max(1, len(cfg["commandants"] or []), len(communs)), erreurs)
        cfg["reserve"] = {"secondes": sec, "max": mx or 1}
    else:
        cfg["reserve"] = {"secondes": 0, "max": 1}
    cfg.setdefault("chateaux", {})
    cfg.setdefault("niveau_min", 0)
    cfg.setdefault("vagues_base", tours.NB_VAGUES_BASE)
    cfg.setdefault("avec_bonus", False)
    if not erreurs and not forteresses.config_valide(cfg):
        erreurs.append("Configuration incomplète.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


def normaliser_achats(data, ancienne=None):
    """Reglages du module achats -> rubrique "achats", ou ErreurSaisie."""
    ancienne = ancienne if isinstance(ancienne, dict) else {}
    erreurs = []
    cfg = {k: v for k, v in ancienne.items() if k not in ("seuil", "royaumes", "parts", "engins")}
    seuil = _entier(data.get("seuil"), "Seuil de pièces", achats.SEUIL_MIN, achats.PIECES_MAX, erreurs)
    if seuil is not None:
        cfg["seuil"] = seuil
    cfg["royaumes"] = _royaumes(data.get("royaumes"), (0, 1, 2, 3), erreurs)
    parts, engins = {}, {}
    total = 0
    for k in cfg["royaumes"] or []:
        nom = "Royaume %s" % tours.ROYAUMES[k]
        p = _entier((data.get("parts") or {}).get(str(k)), "%s, part des pièces" % nom, 1, 100, erreurs)
        if p is not None:
            parts[str(k)] = p
            total += p
        src = (data.get("engins") or {}).get(str(k))
        if not isinstance(src, dict) or not src:
            erreurs.append("%s : choisis au moins un engin." % nom)
            continue
        e, t = {}, 0
        for w, v in src.items():
            if not str(w).isdigit() or int(w) not in achats.ENGINS:
                erreurs.append("%s : engin inconnu (%s)." % (nom, w))
                continue
            v = _entier(v, "%s, %s" % (nom, achats.NOMS_ENGINS[int(w)]), 1, 100, erreurs)
            if v is not None:
                e[str(int(w))] = v
                t += v
        if e and t != 100:
            erreurs.append("%s : la répartition des engins doit faire 100 %% (actuellement %d %%)." % (nom, t))
        engins[str(k)] = e
    if cfg["royaumes"] and len(parts) == len(cfg["royaumes"]) and total != 100:
        erreurs.append("La répartition entre royaumes doit faire 100 %% (actuellement %d %%)." % total)
    cfg["parts"], cfg["engins"] = parts, engins
    cfg.update(_depart(data, ancienne, "Achats", erreurs))
    cfg.setdefault("commandants", [])
    if not erreurs and not achats.config_valide(cfg):
        erreurs.append("Configuration incomplète.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


_MAX_MONTEE = {}


def niveaux_max_montee():
    """Dernier niveau d'une tour de chaque royaume (donnees du jeu, lues une seule fois) : {"3": 71, ...}."""
    if not _MAX_MONTEE:
        mv = montee.max_victoires_par_royaume()
        _MAX_MONTEE.update({str(k): montee.niveau(k, v) for k, v in mv.items()} or {"vide": None})
    return {k: v for k, v in _MAX_MONTEE.items() if k != "vide"}


def normaliser_montee(data, ancienne=None):
    """Page Tours lev max -> rubrique "montee", ou ErreurSaisie."""
    erreurs = []
    cfg = {k: v for k, v in ancienne.items() if k != "active"} if isinstance(ancienne, dict) else {}
    kid = data.get("kid")
    if not (isinstance(kid, int) and not isinstance(kid, bool) and kid in tours.ROYAUMES):
        erreurs.append("Monde : choisis le monde de la tour.")
    x = _entier(data.get("x"), "Coordonnée X de la tour", 0, 2000, erreurs)
    y = _entier(data.get("y"), "Coordonnée Y de la tour", 0, 2000, erreurs)
    cmds = _commandants(data.get("commandants", ""), erreurs)
    p = data.get("passes")
    if not isinstance(p, list) or not p or not all(c in montee.PASSES for c in p):
        erreurs.append("Passe-temps : coche au moins un passe-temps (24 h, 5 h, 1 h, 30 min, 10 min, 5 min ou 1 min).")
    ordre = data.get("ordre_passes", "forts")
    if ordre not in montee.ORDRES_PASSES:
        erreurs.append("Passe-temps : choisis « les plus forts d'abord » ou « les plus faibles d'abord ».")
    mx = montee.NIVEAUX_MAX.get(kid, montee.NIVEAU_MAX_SAISIE) if isinstance(kid, int) else montee.NIVEAU_MAX_SAISIE
    nv = _entier(data.get("niveau_vise", montee.NIVEAU_VISE), "Niveau visé (%d au plus pour une tour %s)"
                 % (mx, montee.DU_MONDE.get(kid, "de ce monde")), 1, mx, erreurs)
    cfg.update(_depart(data, ancienne, "Tours lev max", erreurs))
    if erreurs:
        raise ErreurSaisie(erreurs)
    cfg.update({"kid": kid, "x": x, "y": y, "commandants": cmds,
                "passes": [c for c in montee.PASSES if c in p], "niveau_vise": nv, "ordre_passes": ordre})
    if not montee.config_valide(cfg):
        raise ErreurSaisie(["Réglages incomplets."])
    return cfg


# ------------------------------------------------------------------------------ Berimond (22/12)
NOMS_BATIMENTS_BERIMOND = {"FactionBarracks": "Caserne", "FactionUnitCamp": "Camp des auxiliaires", "FactionHospital": "Hôpital",
                           "FactionStable": "Écurie", "FactionWatchtower": "Tour de guet", "FactionHuntertent": "Tente de chasse"}
NOMS_ENGINS_BERIMOND = {776: "Échelle de Bérimond", 582: "Échelle de Bérimond 2", 681: "Échelle de Bérimond 3", 775: "Bélier de Bérimond",
                        509: "Bélier de Bérimond 2", 621: "Bélier de Bérimond 3", 777: "Fagots de Bérimond", 599: "Fagots de Bérimond 2",
                        682: "Fagots de Bérimond 3", 778: "Boucliers de Bérimond", 600: "Boucliers de Bérimond 2",
                        683: "Boucliers de Bérimond 3", 178: "Bonus de points", 16: "Bonus de points", 17: "Bonus de points",
                        241: "Bonus de points", 242: "Bonus de points", 780: "Bonus de points (1 par vague)", 614: "Échelle", 611: "Bélier",
                        620: "Mantelet 5 %", 651: "Mantelet 15 % (mur de boucliers)"}
EFFETS_ENGINS = {"wall": "mur", "gate": "porte", "moat": "douves", "shield": "tireurs"}
# camp fictif : nom et onglet de chaque bâtiment, dans l'ordre de la palette
FAMILLES_BERIMOND = (
    ("FactionUnittent", "Tente normale", "Soldats"), ("FactionPUnittent", "Tente premium", "Soldats"),
    ("FactionBarracks", "Caserne", "Bâtiments"), ("FactionUnitCamp", "Camp des auxiliaires", "Bâtiments"),
    ("FactionHospital", "Hôpital", "Bâtiments"), ("FactionStable", "Écurie", "Bâtiments"), ("FactionWatchtower", "Tour de guet", "Bâtiments"),
    ("FactionHuntertent", "Tente de chasse", "Bâtiments"), ("FactionMaintent", "Grande tente", "Bâtiments"),
    ("FactionStorage", "Réserve", "Bâtiments"), ("FactionMarket", "Marché", "Bâtiments"), ("FactionGuardpost", "Poste de garde", "Bâtiments"),
    ("FactionFlag", "Drapeau", "Décorations"), ("FactionTrainingground", "Terrain d'entraînement", "Décorations"),
    ("FactionArmory", "Armurerie", "Décorations"), ("FactionFieldkitchen", "Cuisine", "Décorations"))
ERREURS_DESSIN = {
    "format": "le dessin est illisible, recommence-le.", "vide": "pose au moins un bâtiment.",
    "terrain": "un agrandissement ne touche pas le camp.", "niveau": "un bâtiment a un niveau qui n'existe pas.",
    "nombre": "il y a trop de fois le même bâtiment.", "dehors": "un bâtiment dépasse du terrain.", "chevauche": "deux bâtiments se chevauchent."}
_CATALOGUE_BERIMOND = {}


def catalogue_berimond():
    """Prix, tailles et engins de Berimond (donnees du jeu, lues une seule fois)."""
    if not _CATALOGUE_BERIMOND:
        _CATALOGUE_BERIMOND.update(berimond.catalogue())
    return _CATALOGUE_BERIMOND


def page_berimond(cfg):
    """Ce qu'il faut a la page Berimond : catalogue, camp vu par le bot, rubis deja depenses pour les objectifs enregistres."""
    cat, vu = catalogue_berimond(), berimond.lire_etat()

    def effet(e):
        t = "points\u00a0+%d\u00a0%%" % e[2] if e[2] else ""         # espaces insecables : jamais coupe au milieu
        return t if e[0] == "points" else "%s\u00a0−%d\u00a0%%%s" % (EFFETS_ENGINS[e[0]], e[1], ", " + t if t else "")
    camp = cfg.get("camp") if isinstance(cfg, dict) and isinstance(cfg.get("camp"), dict) else {}
    familles = [{"nom": n, "titre": t, "groupe": g, "taille": berimond.TAILLES[n], "max": berimond.NOMBRE_MAX.get(n),
                 # une image pour plusieurs niveaux : [[à partir du niveau, image]]
                 "images": [[k, "images/berimond/%s_%d.png" % (n, k)] for k in range(1, len(cat["batiments"][n]) + 1)
                            if os.path.exists(os.path.join(DOSSIER_IMAGES, "berimond", "%s_%d.png" % (n, k)))]} for n, t, g in FAMILLES_BERIMOND]
    return {"ok": berimond.config_valide(cfg), "familles": familles, "extensions": cat["extensions"], "batiments": cat["batiments"], "noms": NOMS_BATIMENTS_BERIMOND, "places": berimond.PLACES,
            "pain": list(berimond.SOLDATS_PAIN), "heures_reserve": berimond.HEURES_RESERVE, "debut": berimond.DEBUT_SOLDATS, "reserve_pieces": tours.PIECES_RESERVE,
            "engins": [[w, NOMS_ENGINS_BERIMOND[w], effet(cat["engins"][w]), _image("engins", w), w in berimond.ENGINS_CENTRE, berimond.MAX_PAR_VAGUE.get(w)]
                       for w in berimond.ENGINS],
            "engins_points": list(berimond.ENGINS_POINTS), "cases_cour": combat.CASES_COUR,
            "cases_vague": {c: {g: combat.NB_CASES[(c, g)] for g in "TU"} for c in "LMR"},
            "cases": berimond.CASES_ENGINS, "place_engins": {"flanc": combat.outils_flanc(82), "centre": combat.outils_front(82)},
            "soldats_camp": [{"id": 13, "nom": "Auxiliaire de mêlée", "type": "corps à corps", "vitesse": 30, "attaque": 116, "niveaux": None,
                              "image": None},
                             {"id": 14, "nom": "Auxiliaire à distance", "type": "distance", "vitesse": 30, "attaque": 97, "niveaux": None,
                              "image": None}],
            "passes": [[c, montee.NOMS_PASSES[c]] for c in berimond.PASSES],
            "passes_envoi": [[c, transferts.NOMS_PASSES[c]] for c in berimond.PASSES if c in transferts.PASSES],
            "soldats_max": berimond.NB_SOLDATS_MAX, "tentes_max": berimond.NB_TENTES_MAX, "vagues_max": berimond.VAGUES_MAX,
            "camp": vu.get("camp") if isinstance(vu.get("camp"), dict) else None, "fin": vu.get("fin"),
            "depense": vu.get("depense") if camp.get("id") is not None and vu.get("id") == camp.get("id") else 0}


def _soldats_berimond(v, nom, permis, erreurs):
    if not berimond._soldats_valides(v, permis):
        erreurs.append("%s : choisis entre 1 et %d soldats différents." % (nom, berimond.NB_SOLDATS_MAX))
        return []
    return list(v)


def _engins_berimond(liste, nom, genre, erreurs):
    res = []
    for p in liste if isinstance(liste, list) else []:
        if not isinstance(p, list) or len(p) != 2 or not p[0]:
            continue                                   # case vide
        if p[0] not in berimond.ENGINS or genre == "flanc" and p[0] in berimond.ENGINS_CENTRE:
            erreurs.append("%s : cet engin ne va pas ici." % nom)
            continue
        q = _entier(p[1], "%s : quantité de « %s »" % (nom, NOMS_ENGINS_BERIMOND[p[0]]), 1, berimond.MAX_PAR_VAGUE.get(p[0], berimond.QUANTITE_MAX), erreurs)
        res.append([p[0], q])
    return res[:berimond.CASES_ENGINS[genre]]


def _grille_berimond(g, nom, erreurs):
    """Attaque vague par vague de la page : cases vides ignorées, quantité vide = au maximum (0)."""
    permis = tours.IDS_UNITES_TOURS + berimond.SOLDATS_CAMP
    g = g if isinstance(g, dict) else {}
    noms = {"L": "flanc gauche", "M": "centre", "R": "flanc droit"}

    def cases(liste, ou, nb, ids, maxi):
        res = []
        for p in liste if isinstance(liste, list) else []:
            if not isinstance(p, list) or len(p) != 2 or not p[0]:
                continue
            if p[0] not in ids:
                erreurs.append("%s, %s : ce choix ne va pas ici." % (nom, ou))
                continue
            res.append([p[0], 0 if p[1] in (None, "", 0, "0") else _entier(p[1], "%s, %s : quantité (vide = au maximum)" % (nom, ou), 1, maxi, erreurs)])
        if len(res) > nb:
            erreurs.append("%s, %s : %d cases au plus." % (nom, ou, nb))
        return res
    vagues = g.get("vagues") if isinstance(g.get("vagues"), list) else []
    soutien = [w for w in (g.get("soutien") if isinstance(g.get("soutien"), list) else []) if w][:1]
    if any(w not in permis for w in soutien):
        erreurs.append("%s : soldat de secours inconnu." % nom)
    res = {"vagues": [], "suite": g.get("suite") is True, "soutien": soutien, "secours": [w for w in berimond.ENGINS_POINTS if w in (g.get("secours") if isinstance(g.get("secours"), list) else [])]}
    if not 1 <= len(vagues) <= berimond.VAGUES_MAX:
        erreurs.append("%s : entre 1 et %d vagues." % (nom, berimond.VAGUES_MAX))
    for i, v in enumerate(vagues[:berimond.VAGUES_MAX]):
        w = {}
        for c in "LMR":
            s, ou = v.get(c) if isinstance(v, dict) and isinstance(v.get(c), dict) else {}, "vague %d, %s" % (i + 1, noms[c])
            w[c] = {"T": cases(s.get("T"), ou, combat.NB_CASES[(c, "T")], [e for e in berimond.ENGINS if c == "M" or e not in berimond.ENGINS_CENTRE],
                               berimond.QUANTITE_MAX),
                    "U": cases(s.get("U"), ou, combat.NB_CASES[(c, "U")], permis, berimond.SOLDATS_CASE_MAX)}
            if w[c]["T"] and not w[c]["U"]:
                erreurs.append("%s, %s : mets au moins 1 soldat avec les engins." % (nom, ou))
        for e, maxi in berimond.MAX_PAR_VAGUE.items():
            if sum(q or maxi for c in "LMR" for x, q in w[c]["T"] if x == e) > maxi:
                erreurs.append("%s, vague %d : le bonus de points +25 %% ne se met qu'une fois par vague." % (nom, i + 1))
        res["vagues"].append(w)
    if res["vagues"] and not any(res["vagues"][0][c][g2] for c in "LMR" for g2 in "TU"):
        erreurs.append("%s : la vague 1 est vide, mets au moins 1 soldat." % nom)
    res["cour"] = cases(g.get("cour"), "cour", combat.CASES_COUR, permis, berimond.SOLDATS_CASE_MAX)
    return res


def _armee_berimond(s, nom, erreurs):
    """Une armée de la page Bérimond : présélections, vague par vague ou remplissage automatique (seulement les réglages du mode choisi), et le cheval."""
    permis = tours.IDS_UNITES_TOURS + berimond.SOLDATS_CAMP
    a = {"mode": s.get("mode", "auto"), "cheval": s.get("cheval")}
    if a["cheval"] not in berimond.CHEVAUX:
        erreurs.append("%s : choisis le cheval, pièces ou plumes." % nom)
    if a["mode"] == "presets":
        p = s.get("presets")
        n = tours.NB_PRESELECTIONS_DEMANDEES
        if not isinstance(p, list) or len(p) < n:
            erreurs.append("%s : %d numéros de présélection." % (nom, n))
        else:
            a["presets"] = [_entier(x, "%s, présélection vague %s" % (nom, i + 1 if i < n - 1 else "%d et +" % n), 1, tours.NB_PRESELECTIONS_MAX, erreurs)
                            for i, x in enumerate(p[:n])]
        a["remplacement"] = s.get("remplacement")
        if not berimond._soldats_valides(a["remplacement"], permis) or len(a["remplacement"]) != 1:
            erreurs.append("%s : choisis l'unité de remplacement." % nom)
        v = s.get("vagues_presets")
        a["vagues_presets"] = 0 if v in (None, "", 0) else _entier(v, "%s : nombre de vagues (vide = toutes)" % nom, 1, berimond.VAGUES_MAX, erreurs)
        return a
    if a["mode"] == "vagues":
        a["grille"] = _grille_berimond(s.get("grille"), nom, erreurs)
        if a["grille"]["vagues"]:
            _minimum_soldats(a["grille"], nom, erreurs)
        return a
    if a["mode"] != "auto":
        erreurs.append("%s : choisis le remplissage automatique, case par case ou les présélections." % nom)
    g = s.get("engins") if isinstance(s.get("engins"), dict) else {}
    cotes = combat.normaliser_cotes(s.get("cotes", "LMR"))
    if cotes is None:
        erreurs.append("%s : choisis au moins un côté (flanc gauche, centre, flanc droit)." % nom)

    def engins(genre, titre, choisi):                    # un côté pas choisi ne bloque pas l'enregistrement
        e = []
        liste = _engins_berimond(g.get(genre), "%s, engins, %s" % (nom, titre), genre, e)
        if choisi:
            erreurs.extend(e)
        return liste if choisi or not e else []

    a.update(cotes=cotes, soldats=_soldats_berimond(s.get("soldats"), nom, permis, erreurs),
             vagues=_entier(s.get("vagues"), "%s : nombre de vagues" % nom, 1, berimond.VAGUES_MAX, erreurs),
             vagues_engins=_entier(s.get("vagues_engins"), "%s : vagues avec engins" % nom, 0, berimond.VAGUES_MAX, erreurs),
             engins={"flanc": engins("flanc", "chaque flanc" if set("LR") <= set(cotes or "LR") else "flanc", set(cotes or "LMR") & set("LR")),
                     "centre": engins("centre", "centre", "M" in (cotes or "LMR"))})
    return a


def normaliser_berimond(data, ancienne=None):
    """Page Berimond -> rubrique "berimond" (camp, recharge, attaques), ou ErreurSaisie. Une partie decochee garde ses derniers
    reglages. Le total de rubis est calcule ici et ne peut pas depasser celui que la page a affiche."""
    erreurs, cat = [], catalogue_berimond()
    ancienne = ancienne if isinstance(ancienne, dict) else {}
    src = {k: data.get(k) if isinstance(data.get(k), dict) else {} for k in ("camp", "recharge", "attaque")}
    cfg = {k: dict(ancienne.get(k) if isinstance(ancienne.get(k), dict) else {}, actif=bool(src[k].get("actif"))) for k in src}
    if not any(c["actif"] for c in cfg.values()):
        raise ErreurSaisie(["Coche au moins une partie : le camp, la recharge ou les attaques."])
    e = data.get("entree") if isinstance(data.get("entree"), dict) else {"depart": berimond.camp_depart(ancienne)}
    if type(e.get("depart")) is not int or e["depart"] not in berimond.CAMPS_DEPART:
        erreurs.append("Entrer dans l'événement : choisis le camp de départ.")
    cfg["entree"] = {"depart": e.get("depart")}
    cfg["camp"].pop("depart", None)                       # ancienne place de ce réglage
    d = src["camp"].get("dessin")
    if src["camp"].get("mode") != "dessin" and berimond.erreur_dessin(d) is None:       # dessin gardé même s'il ne sert pas maintenant
        cfg["camp"]["dessin"] = d
    passes = lambda v, permis: [c for c in permis if c in v] if isinstance(v, list) else []            # noqa: E731
    if cfg["camp"]["actif"] and src["camp"].get("mode") == "dessin":        # les réglages « par nombre » restent gardés
        c, s = cfg["camp"], src["camp"]
        d = s.get("dessin") if isinstance(s.get("dessin"), dict) else {"terrains": [], "batiments": []}
        d = {"terrains": d.get("terrains"), "batiments": d.get("batiments"), "tailles": d.get("tailles") or {}}
        e = berimond.erreur_dessin(d)
        if e is not None:
            erreurs.append("Camp fictif : " + ERREURS_DESSIN[e])
        else:
            d["terrains"] = berimond.terrains_ordonnes(d["terrains"])
        c.update(mode="dessin", dessin=d)
    elif cfg["camp"]["actif"]:
        c, s = cfg["camp"], src["camp"]
        c["mode"] = "nombre"
        for cle, nom, bat in (("tentes", "Tentes normales", berimond.TENTE), ("premium", "Tentes premium", berimond.PREMIUM)):
            o = s.get(cle) if isinstance(s.get(cle), dict) else {}
            nb = _entier(o.get("nb") or 0, "%s : nombre" % nom, 0, berimond.NB_TENTES_MAX, erreurs)
            niv = _entier(o.get("niveau") or 0, "%s : niveau" % nom, 0, len(cat["batiments"][bat]), erreurs) if nb else 0
            if nb and niv == 0:
                erreurs.append("%s : choisis le niveau à atteindre." % nom)
            c[cle] = {"nb": nb, "niveau": niv}
        b = s.get("batiments") if isinstance(s.get("batiments"), dict) else {}
        c["batiments"] = {}
        for nom in berimond.AUTRES:
            if b.get(nom):
                c["batiments"][nom] = _entier(b[nom], NOMS_BATIMENTS_BERIMOND[nom] + " : niveau", 1, len(cat["batiments"][nom]), erreurs)
        if not erreurs and not c["tentes"]["nb"] and not c["premium"]["nb"] and not c["batiments"]:
            erreurs.append("Camp : choisis au moins des tentes ou un bâtiment (ou décoche le camp).")
        c["agrandir"], c["decorations"] = bool(s.get("agrandir")), bool(s.get("decorations"))
    if cfg["camp"]["actif"]:
        c.update(passes=passes(s.get("passes"), berimond.PASSES))
        if not erreurs:
            c["rubis_max"], c["id"] = berimond.cout_rubis(c, berimond.lire_etat().get("camp"), cat), round(time.time(), 1)
            if c["rubis_max"] > (_entier(s.get("rubis_affiches"), "Total de rubis", 0, None, []) or 0):
                erreurs.append("Le total de rubis a changé : %s maintenant (le camp vu par le bot n'est plus le même). Vérifie, puis "
                               "enregistre de nouveau." % f"{c['rubis_max']:,}".replace(",", " "))
    if cfg["recharge"]["actif"]:
        r, s = cfg["recharge"], src["recharge"]
        r.update(depart="principal")
        r.update(_depart(s, None, "Recharge", erreurs))
        if r["depart"] not in tours.DEPARTS_VERT:
            erreurs.append("Recharge : choisis le château qui envoie les soldats.")
        r.update(soldats=_soldats_berimond(s.get("soldats"), "Recharge", tours.IDS_UNITES_TOURS, erreurs),
                 seuil=_entier(s.get("seuil"), "Recharge : nombre de soldats restants", 1, berimond.SEUIL_MAX, erreurs),
                 passes=passes(s.get("passes"), [c for c in berimond.PASSES if c in transferts.PASSES]), rachat=s.get("rachat", True) is not False)
        pain = s.get("pain") if isinstance(s.get("pain"), list) else []
        if pain and not berimond._soldats_valides(pain, berimond.SOLDATS_PAIN):
            erreurs.append("Recharge : soldats pain du départ, entre 1 et %d soldats différents qui mangent du pain." % len(berimond.SOLDATS_PAIN))
        r["pain"] = pain
        if berimond.pain_a_choisir(cfg):
            erreurs.append("Recharge : choisis les soldats pain du départ. Le camp n'a pas d'hydromel avant la première tour du milieu.")
    if cfg["attaque"]["actif"]:
        a, s = cfg["attaque"], src["attaque"]
        ancien = a.get("objectif") if isinstance(a.get("objectif"), dict) else {}
        so = s.get("objectif") if isinstance(s.get("objectif"), dict) else {}
        o = a["objectif"] = dict(ancien, actif=so.get("actif") is True)          # décoché : garde ses derniers réglages
        a.update(commandants=_commandants(s.get("commandants", ""), erreurs), voie=s.get("voie"))
        d = s.get("debut") if isinstance(s.get("debut"), dict) else {}
        n = _entier(d.get("soldats", berimond.DEBUT_SOLDATS), "Début de l'événement : nombre de soldats", berimond.DEBUT_MINI, berimond.SEUIL_MAX,
                    erreurs if d.get("actif", True) is not False else [])
        a.update(debut={"actif": d.get("actif", True) is not False, "soldats": n or berimond.DEBUT_SOLDATS}, auxiliaires=s.get("auxiliaires", True) is not False)
        a.update(_armee_berimond(s, "Armée des rubis" if o["actif"] else "Attaques", erreurs))
        if a["voie"] not in berimond.VOIES:
            erreurs.append("Attaques : choisis les tours du milieu, du haut ou du bas.")
        if o["actif"]:
            o.update(points=_entier(so.get("points"), "Objectif : nombre de points", 1, berimond.POINTS_MAX, erreurs), voie=so.get("voie"),
                     continuer=so.get("continuer") is True)
            if o["voie"] not in berimond.VOIES:
                erreurs.append("Objectif : choisis les tours pour les points (milieu, haut ou bas).")
            sa = so.get("armee") if isinstance(so.get("armee"), dict) else {}
            o["armee"] = dict(ancien.get("armee") if isinstance(ancien.get("armee"), dict) else {}, **_armee_berimond(sa, "Armée des points", erreurs))
    if erreurs:
        raise ErreurSaisie(erreurs)
    if not berimond.config_valide(cfg):
        raise ErreurSaisie(["Réglages incomplets."])
    return cfg


def page_iles(cfg):
    """Ce qu'il faut a la page Iles : forts, engins, soldats permis, limites."""
    return {"ok": iles.config_valide(cfg),
            "forts": [[t, f["niveau"], f["faible"], f["aqua"], f["points"]] for t, f in iles.FORTS.items()],
            "engins": [e for e in _engins_cases("tours") if e[0] in iles.ENGINS], "soldats": list(iles.SOLDATS),
            "places": {t: {"U": {c: combat.plafond_cote(c, f["niveau"]) for c in "LMR"},
                           "T": {c: combat.outils_front(f["niveau"]) if c == "M" else combat.outils_flanc(f["niveau"]) for c in "LMR"}}
                       for t, f in iles.FORTS.items()},
            "hydromel": list(iles.HYDROMEL), "seuil_max": iles.SEUIL_HYDROMEL_MAX,
            "passes": [[c, iles.NOMS_PASSES[c]] for c in iles.PASSES_PERMIS], "soldats_max": iles.NB_SOLDATS_MAX,
            "distance_max": iles.DISTANCE_MAX, "points_cargo": list(iles.POINTS_CARGO), "defaites": iles.DEFAITES_MAX,
            "absents": iles.soldats_absents(cfg)}


def _grille_iles(g, nom, erreurs, permis=iles.SOLDATS):
    """Attaque d'un fort des iles : la grille commune, et la cour."""
    g = g if isinstance(g, dict) else {}
    res, cour = _grille_cases(g, nom, erreurs, iles.ENGINS, permis), []
    for p in g.get("cour") if isinstance(g.get("cour"), list) else []:
        if isinstance(p, list) and len(p) == 2 and p[0]:
            if p[0] not in permis:
                erreurs.append("%s, cour : ce choix ne va pas ici." % nom)
            cour.append([p[0], 0 if p[1] in (None, "", 0, "0") else _entier(p[1], "%s, cour : nombre (vide = max)" % nom, 1, cases.NOMBRE_MAX, erreurs)])
    if len(cour) > combat.CASES_COUR:
        erreurs.append("%s, cour : %d cases au plus." % (nom, combat.CASES_COUR))
    return dict(res, cour=cour)


def normaliser_iles(data, ancienne=None):
    """Page Iles -> rubrique "iles", ou ErreurSaisie. Une partie decochee garde ses derniers reglages."""
    erreurs = []
    src = {k: data.get(k) if isinstance(data.get(k), dict) else {} for k in ("attaque", "recharge", "hydromel", "chateau", "passes")}
    vieux = ancienne if isinstance(ancienne, dict) else {}
    cfg = {k: dict(d, **(vieux.get(k) if isinstance(vieux.get(k), dict) else {})) for k, d in (
        ("attaque", {"commandants": [], "forts": [], "manuel": [], "grilles": {}, "distance": 40, "pertes_max": 40}),
        ("recharge", {"soldats": [], "garder": 1500}), ("hydromel", {"soldats": [], "seuil": 20}), ("chateau", {"preparer": False, "niveau_max": 10, "par_niveau": True}),
        ("passes", {"codes": [], "envois": False, "preparation": False, "cargos": False, "cargos_niveau": 3}))}
    for k in ("attaque", "recharge", "hydromel", "chateau"):
        cfg[k]["actif"] = src[k].get("actif") is True
    a, r, h, p = (cfg[k] for k in ("attaque", "recharge", "chateau", "passes"))
    for d, k in ((a, "cheval"), (r, "engins"), (h, "reserve")):      # reglages retires le 29/12
        d.pop(k, None)
    if not (a["actif"] or h["actif"]):
        erreurs.append("Active au moins les attaques ou le château.")
    if a["actif"]:
        s = src["attaque"]
        forts = s.get("forts") if isinstance(s.get("forts"), list) else []
        a.update(commandants=_commandants(s.get("commandants", ""), erreurs), forts=[t for t in iles.ORDRE_FORTS if t in forts],
                 distance=_entier(s.get("distance"), "Attaques : distance maximale", 1, iles.DISTANCE_MAX, erreurs),
                 pertes_max=_entier(s.get("pertes_max"), "Attaques : pertes prévues au plus", 1, 100, erreurs))
        permis = iles.soldats_permis(cfg)
        if not a["forts"]:
            erreurs.append("Attaques : coche au moins un fort.")
        manuel, recues = s.get("manuel") if isinstance(s.get("manuel"), list) else [], s.get("grilles") if isinstance(s.get("grilles"), dict) else {}
        a["manuel"], a["grilles"] = [t for t in iles.ORDRE_FORTS if t in manuel], {}
        for t in iles.ORDRE_FORTS:
            utile, avis = t in a["forts"] and t in a["manuel"], []
            if utile or str(t) in recues:                # une attaque pas utilisee est gardee si elle est complete, sinon oubliee sans rien dire
                g = _grille_iles(recues.get(str(t)), "Fort %d %s" % (iles.FORTS[t]["niveau"], "faible" if iles.FORTS[t]["faible"] else "normal"), avis, permis)
                if utile:
                    _minimum_soldats(g, "Fort %d %s" % (iles.FORTS[t]["niveau"], "faible" if iles.FORTS[t]["faible"] else "normal"), avis,
                                     combat.min_attaquants(iles.FORTS[t]["niveau"]))
                    erreurs += avis
                if not avis:
                    a["grilles"][str(t)] = g
    s = src["recharge"]
    if a["actif"] or r["actif"]:
        r["soldats"] = s.get("soldats")
        if r["soldats"] in (None, []) and a["actif"] and a["forts"] and not iles.automatiques(a):
            r["soldats"] = []                            # tout est regle case par case : les soldats sont ceux des attaques
        elif not iles._liste(r["soldats"], iles.SOLDATS, iles.NB_SOLDATS_MAX):
            erreurs.append("Soldats : choisis entre 1 et %d soldats différents, qui mangent de la nourriture normale." % iles.NB_SOLDATS_MAX)
    if iles.hydromel_actif(cfg):
        s, y = src["hydromel"], cfg["hydromel"]
        y.update(soldats=s.get("soldats"), seuil=_entier(s.get("seuil"), "Hydromel : réserve", 1, iles.SEUIL_HYDROMEL_MAX, erreurs))
        if not iles._liste(y["soldats"], iles.HYDROMEL, iles.NB_SOLDATS_MAX):
            erreurs.append("Hydromel : choisis au moins un soldat à l'hydromel.")
        s = src["recharge"]
    if r["actif"] or h["actif"]:                         # le chateau de depart paie aussi la preparation
        r["depart"] = "principal"
        r.update(_depart(s, None, "Renforts", erreurs))
        if r["depart"] not in tours.DEPARTS_VERT:
            erreurs.append("Choisis le château de départ.")
    if r["actif"]:
        r["garder"] = _entier(s.get("garder"), "Renforts : soldats à garder sur l'île", 1, iles.GARDER_MAX, erreurs)
    if h["actif"]:
        s = src["chateau"]
        h.update(preparer=s.get("preparer") is True, par_niveau=s.get("par_niveau") is not False,
                 niveau_max=_entier(s.get("niveau_max"), "Cargos : niveau", 1, len(iles.CARGO), erreurs))
    s = src["passes"]
    p.update(codes=[c for c in iles.PASSES_PERMIS if c in (s.get("codes") if isinstance(s.get("codes"), list) else [])],
             cargos_niveau=_entier(s.get("cargos_niveau"), "Passe-temps : niveau des cargos", 1, len(iles.CARGO), erreurs),
             **{k: s.get(k) is True for k in ("envois", "preparation", "cargos")})
    cfg["objectif"] = 0 if data.get("objectif") in (None, "", 0, "0") else _entier(data["objectif"], "Objectif : points", 1, iles.POINTS_MAX, erreurs)
    if erreurs:
        raise ErreurSaisie(erreurs)
    if not iles.config_valide(cfg):
        raise ErreurSaisie(["Réglages incomplets."])
    return cfg


def page_difficultes(tout):
    """Difficulte voulue pour chaque evenement, et ce que le bot a vu dans le jeu (captures/difficultes.json)."""
    voulu = difficulte.reglages(tout)
    return {"noms": {str(r): n for r, n in difficulte.NOMS.items()}, "voulu": {str(e): voulu.get(e, 0) for e in difficulte.EVENEMENTS},
            "vu": difficulte.lire_vu(tout.get("pseudo"))}


def normaliser_difficultes(d, avant):
    """Un evenement a la fois : {"evenement": 80, "rang": 7}, 0 = le joueur choisit lui-meme. Le rang 11 demande des rubis : refuse."""
    e, r = d.get("evenement"), d.get("rang")
    if type(e) is not int or type(r) is not int or e not in difficulte.EVENEMENTS or not (0 <= r <= 10 or r == difficulte.CLASSIQUE):
        raise ErreurSaisie(["Difficulté inconnue."])
    return dict({str(k): v for k, v in difficulte.reglages({difficulte.RUBRIQUE: avant}).items()}, **{str(e): r})


def page_daimyo(cfg, compte=""):
    """Ce qu'il faut a la page Daimyo : engins, soldats, places, et ce que le bot a lu dans le jeu (captures/daimyo.json)."""
    try:
        with open(daimyo.FICHIER_VU, encoding="utf-8") as f:
            vu = json.load(f)
        vu = vu if str(vu.get("compte") or "").lower() == str(compte or "").lower() else None
    except (OSError, ValueError, AttributeError):
        vu = None
    familles = {w: f for f, ids in evenements.FAMILLES_DAIMYO.items() for w in ids}
    unites = chateaux_direct.lire_unites()
    return {"ok": daimyo.daimyo_valide(cfg), "vu": vu, "capacites": {str(g): n for g, n in daimyo.CAPACITES.items()},
            "engins": [[w, nom, effet, image, familles[w]] for w, nom, effet, image, _ in _engins_cases("daimyo")],
            "engins_defaut": evenements.CAMPS["daimyo"]["defaut"], "place_engins": evenements.PLACE_ENGINS, "quantite_max": evenements.QUANTITE_MAX,
            "defense_engins": [[w, nom, genre, effet, _image("engins", w) or _image("vignettes", w)] for w, (nom, genre, effet, _) in daimyo.ENGINS_DEF.items()],
            "soldats": [{"id": w, "nom": (unites.get(w) or [nom])[0], "type": "mêlée" if genre == "melee" else "distance", "niveaux": len(ids) - 1 or None,
                         "image": next((i for i in (_image(d, x) for d in ("unites", "vignettes") for x in ids) if i), None)}
                        for w, (nom, genre, ids) in daimyo.SOLDATS_DEF.items()],
            "types_max": daimyo.TYPES_MAX, "nombre_max": daimyo.NOMBRE_MAX}


def _camp_daimyo(d, nom, erreurs):
    """Attaque d'un chateau de Daimyo -> reglages (evenements.nomades_valides les reverifie)."""
    avis = []
    n = {"actif": d.get("actif") is True, "commandants": _commandants(d.get("commandants", ""), avis)}
    erreurs += ["%s, %s" % (nom, x[0].lower() + x[1:]) for x in avis]
    par_cases, auto = d.get("mode") == cases.MODE, []
    _reglages_communs(dict(d, mode=cases.MODE if par_cases else "auto"), nom, erreurs, n, evenements.engins_grille("daimyo"))
    for cle, mini, quoi in (("soldats", 1, "choisis de 1 à %d soldats." % tours.NB_SOLDATS_MAX), ("soldats_suite", 0, "soldats des vagues suivantes invalides.")):
        s = d.get(cle, [])
        if isinstance(s, list) and mini <= len(s) <= tours.NB_SOLDATS_MAX and len(set(map(str, s))) == len(s) and all(u in tours.IDS_UNITES_TOURS for u in s):
            n[cle] = list(s)
        else:
            auto.append("%s : %s" % (nom, quoi))
    e = d.get("engins") if isinstance(d.get("engins"), dict) else {}
    n["engins"] = {g: _engins_nomades(e.get(g), "%s, engins (%s)" % (nom, titre), k, auto, "daimyo") or []
                   for g, titre, k in (("flanc", "chaque flanc", 2), ("centre", "centre", 3))}
    n["engins_partout"] = d.get("engins_partout") is True
    n["vagues_engins"] = 1
    n["remplir_cour"] = d.get("remplir_cour") is True
    if not par_cases:
        erreurs += auto
    elif auto:                                           # case par case : l'ancien remplissage automatique incomplet est oublie
        for cle in ("soldats", "soldats_suite", "engins"):
            n.pop(cle, None)
    return n


def _canton_daimyo(d, nom, erreurs):
    """Defense d'un canton -> reglages (daimyo.canton_valide les reverifie)."""
    n, vus = {"actif": d.get("actif") is True, "soldats": [], "mur": {}, "secours": {}}, set()
    for p in d.get("soldats") if isinstance(d.get("soldats"), list) else []:
        if not (isinstance(p, list) and len(p) == 2 and p[0] in daimyo.SOLDATS_DEF) or p[0] in vus:
            erreurs.append("%s : soldat inconnu ou choisi deux fois." % nom)
            continue
        vus.add(p[0])
        n["soldats"].append([p[0], 0 if p[1] in (None, "", 0, "0") else
                             _entier(p[1], "%s, %s : nombre (vide = au maximum)" % (nom, daimyo.SOLDATS_DEF[p[0]][0]), 1, daimyo.NOMBRE_MAX, erreurs)])
    if not 1 <= len(n["soldats"]) <= daimyo.TYPES_MAX:
        erreurs.append("%s : choisis de 1 à %d soldats différents." % (nom, daimyo.TYPES_MAX))
    mur = d.get("mur") if isinstance(d.get("mur"), dict) else {}
    for c, nb in daimyo.CASES.items():
        s = mur.get(c) if isinstance(mur.get(c), dict) else {}
        l, res = (list(s["cases"]) if isinstance(s.get("cases"), list) else [])[:nb], []
        for i, x in enumerate(l + [None] * (nb - len(l))):
            ou = "%s, %s, case %d" % (nom, NOMS_COTES_DEF[c], i + 1)
            if not (isinstance(x, list) and len(x) == 2 and x[0] not in (None, "", 0, -1)):
                res.append(None)
            elif x[0] not in daimyo.ENGINS_DEF or daimyo.ENGINS_DEF[x[0]][1] != khan_defense.genre_case(c, i):
                erreurs.append("%s : cet engin ne va pas ici." % ou)
            else:
                res.append([x[0], _entier(x[1], "%s (%s)" % (ou, daimyo.ENGINS_DEF[x[0]][0]), 1, khan_defense.QUANTITE_CASE_MAX, erreurs)])
        n["mur"][c] = {"cases": res, "soldats": _entier(s.get("soldats", 0), "%s, %s : %% des soldats" % (nom, NOMS_COTES_DEF[c]), 0, 100, erreurs),
                       "melee": _entier(s.get("melee", 50), "%s, %s : %% de mêlée" % (nom, NOMS_COTES_DEF[c]), 0, 100, erreurs)}
    total = sum(n["mur"][c]["soldats"] or 0 for c in daimyo.CASES)
    if total != 100:
        erreurs.append("%s : gauche + centre + droit doivent faire 100 %% des soldats, pas %d %%." % (nom, total))
    sec = d.get("secours") if isinstance(d.get("secours"), dict) else {}
    for g in ("mur", "porte"):
        w = sec.get(g) or None
        if w is not None and (w not in daimyo.ENGINS_DEF or daimyo.ENGINS_DEF[w][1] != g):
            erreurs.append("%s : engin de secours invalide." % nom)
        n["secours"][g] = w
    n["cour"] = _entier(d.get("cour", 50), "%s, cour : %% de mêlée" % nom, 0, 100, erreurs)
    return n


def normaliser_daimyo(data, ancienne=None):
    """Page Daimyo -> rubrique "daimyo", ou ErreurSaisie. Un camp ou une partie decoches restent notes s'ils sont complets."""
    erreurs, cfg = [], {}
    for quoi, nom, camp, faire, bon in (
            ("attaque", "Attaque", "Attaque, château %d", _camp_daimyo, lambda k: evenements.nomades_valides(daimyo.camp_complet(k), "daimyo")),
            ("defense", "Défense", "Défense, canton %d", _canton_daimyo, daimyo.canton_valide)):
        s = data.get(quoi) if isinstance(data.get(quoi), dict) else {}
        actif = s.get("actif") is True
        avis = erreurs if actif else []
        p = s.get("passes") if isinstance(s.get("passes"), list) else []
        c = cfg[quoi] = {"actif": actif, "passes": [x for x in montee.PASSES if x in p], "ordre_passes": "faibles" if s.get("ordre_passes") == "faibles" else "forts",
                         "max_combats": _entier(s.get("max_combats") or 0, "%s, arrêt : nombre de combats" % nom, 0, daimyo.LIMITE_MAX, avis) or 0,
                         "max_points": _entier(s.get("max_points") or 0, "%s, arrêt : points shogun" % nom, 0, daimyo.LIMITE_MAX, avis) or 0, "camps": {}}
        recus = s.get("camps") if isinstance(s.get("camps"), dict) else {}
        for g in daimyo.GRADES:
            d = recus.get(str(g))
            if not isinstance(d, dict):
                continue
            utile, faux = actif and d.get("actif") is True, []
            n = faire(d, camp % g, faux)
            if utile:
                erreurs += faux
                if not faux and not bon(n):
                    erreurs.append("%s : réglages incomplets." % (camp % g))
            if not faux and bon(n):
                c["camps"][str(g)] = n
        if actif and not any((recus.get(str(g)) or {}).get("actif") is True for g in daimyo.GRADES if isinstance(recus.get(str(g)), dict)):
            erreurs.append("%s : coche au moins un %s." % (nom, "château" if quoi == "attaque" else "canton"))
        if quoi == "attaque":
            vieux = (ancienne or {}).get("attaque") if isinstance(ancienne, dict) else None
            c.update(_depart(s, vieux, nom, erreurs))
        else:
            c["incomplet"] = s.get("incomplet") is True
    if not (cfg["attaque"]["actif"] or cfg["defense"]["actif"]):
        erreurs.append("Active au moins l'attaque ou la défense.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    if not daimyo.daimyo_valide(cfg):
        raise ErreurSaisie(["Réglages incomplets."])
    return cfg


def normaliser_lanceur(data, ancienne=None):
    erreurs = []
    noms = [m.LANCEUR_NOM for m in bot.a_choisir()]
    mods = data.get("modules")
    if not isinstance(mods, list) or not mods or not all(m in noms for m in mods):
        erreurs.append("Modules : coche au moins un module.")
    else:
        erreurs.extend("Modules : " + x for x in bot.incompatibilites(mods))
    duree = (data.get("duree") or "").strip() if isinstance(data.get("duree", ""), str) else None
    if duree is None:
        erreurs.append("Durée : texte attendu (ex. 3h, 90m, 2h30) ou vide.")
    elif duree:
        try:
            tours.analyser_duree(duree)
        except ValueError as e:
            erreurs.append("Durée : %s" % e)
    if not isinstance(data.get("ecran_allume", True), bool):
        erreurs.append("Écran allumé : oui ou non.")
    if not isinstance(data.get("relancer_coupure", True), bool):
        erreurs.append("Relance après une coupure de connexion : oui ou non.")
    if not isinstance(data.get("pause_joueur", True), bool):
        erreurs.append("Pause quand tu joues dans la fenêtre du jeu : oui ou non.")
    if not isinstance(data.get("bloqueur_pub", True), bool):
        erreurs.append("Bloqueur de pub : oui ou non.")
    if not isinstance(data.get("econome", False), bool):
        erreurs.append("Mode économe : oui ou non.")
    ps = _entier(data.get("pause_secondes", bot.PAUSE_JOUEUR), "Pause : reprise après ton dernier clic (secondes)",
                 bot.PAUSE_JOUEUR_MIN, bot.PAUSE_JOUEUR_MAX, erreurs)
    lim = data.get("limite_attaques", (ancienne or {}).get("limite_attaques") if isinstance(ancienne, dict) else None)
    lim = limite_attaques.LIMITE_DEFAUT if lim in (None, "") else _entier(lim, "Attaques par jour, au plus", 1, limite_attaques.LIMITE_MAX, erreurs)
    if erreurs:
        raise ErreurSaisie(erreurs)
    cfg = dict(ancienne) if isinstance(ancienne, dict) else {}
    # 04/12 : plus de nombre d'attaques maximum ni de simulation dans l'interface (une ancienne valeur ne compte plus)
    cfg.update({"modules": [n for n in noms if n in mods], "duree": duree, "max_attaques": None, "simulation": False,
                "ecran_allume": bool(data.get("ecran_allume", True)),
                "relancer_coupure": bool(data.get("relancer_coupure", True)),
                "pause_joueur": bool(data.get("pause_joueur", True)), "pause_secondes": ps, "limite_attaques": lim,
                "bloqueur_pub": bool(data.get("bloqueur_pub", True)), "econome": bool(data.get("econome", False))})
    return cfg


# ============================================================================== etat du bot, journaux, demarrage / arret
def etat_bot(maintenant=None):
    maintenant = maintenant or time.time()
    try:
        with open(bot.FICHIER_ETAT, encoding="utf-8") as f:
            e = json.load(f)
    except (OSError, ValueError):
        e = {"etat": "arrete"}
    p = _processus["p"]
    vivant_ici = p is not None and p.poll() is None
    if e.get("etat") in ("en_marche", "connexion", "coupure") and maintenant - float(e.get("maj", 0)) > ETAT_PERIME and not vivant_ici:
        e = {"etat": "arrete", "remarque": "plus de nouvelles du bot depuis %d s" % (maintenant - float(e.get("maj", 0)))}
    if vivant_ici and (e.get("etat") == "arrete" or float(e.get("maj", 0)) < _processus.get("t", 0)):
        e = {"etat": "demarrage"}                     # lance depuis l'interface, pas encore de nouvelles de ce lancement
    e["arret_demande"] = os.path.exists(bot.FICHIER_ARRET)
    e["attaques_jour"] = limite_attaques.lire(str((tours.lire_config() or {}).get("pseudo") or ""))
    return e


# 26/12 : bouton « Problemes » du journal : erreurs, refus, coupures, modules arretes (pas les refus d'une action faite a la main, ni les delais
# normaux des forteresses)
PROBLEME = re.compile(r"REFUS|ERREUR|ATTENTION|ARRET DE CE MODULE|SESSION COUPEE|NON DEMARRE|PERDUE?\b|COUPURE DE|BLOQUEE|refuse|"
                      r"introuvable|illisible|erreur dans ce passage|n'a pas repondu|a mis plus de|pas de reponse|n'a pas abouti", re.A)
PAS_UN_PROBLEME = re.compile(r"refuse une demande faite dans la page du jeu|relue lui donne un delai|deja actif aujourd'hui")
LIGNE_JOURNAL = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  (?:\[([A-Z]+)\] ?)?(.*)$")
POUR_TOUS = ("PAUSE : tu joues", "REPRISE : ")             # 27/12 : la pause arrete aussi ce module : dite dans son journal
LUS_FILTRES = 8000000                                      # octets relus au plus pour un bouton du journal


def filtrer_journal(lignes, filtre):
    """filtre : "problemes" ou l'etiquette d'un module (TOURS, FORT...) : ses lignes et les pauses (POUR_TOUS). Le detail d'une erreur
    imprevue suit sa 1re ligne."""
    if not filtre:
        return lignes
    res, suite = [], None
    for l in lignes:
        m = LIGNE_JOURNAL.match(l)
        etiquette, texte = (m.group(1), m.group(2)) if m else (None, l)
        if filtre != "problemes":
            if etiquette == filtre or etiquette is None and texte.startswith(POUR_TOUS):
                res.append(l)
            continue
        if suite is not None and etiquette == suite[0] and texte.startswith("  ") and suite[1] > 0:
            res.append(l)
            suite = (etiquette, suite[1] - 1)
            continue
        suite = None
        if PROBLEME.search(texte) and not PAS_UN_PROBLEME.search(texte):
            res.append(l)
            if "ERREUR INATTENDUE" in texte:
                suite = (etiquette, 12)
    return res


def lire_journal(source, pos=-1, max_lignes=400, filtre=""):
    """Lignes ajoutees au journal depuis l'octet `pos` (-1 = les dernieres lignes). Renvoie (nouvelle position, lignes)."""
    chemin = JOURNAUX[source]()
    try:
        taille = os.path.getsize(chemin)
    except OSError:
        return 0, []
    if pos < 0 or pos > taille:                       # debut, ou fichier recommence
        pos = max(0, taille - (LUS_FILTRES if filtre else 120000))
        debut = True
    else:
        debut = False
    with open(chemin, "rb") as f:
        f.seek(pos)
        brut = f.read(min(taille - pos, LUS_FILTRES))
    fin = brut.rfind(b"\n") + 1                        # seulement des lignes completes
    texte = brut[:fin].decode("utf-8", errors="replace")
    lignes = texte.splitlines()
    if debut and pos > 0 and lignes:
        lignes = lignes[1:]                            # premiere ligne coupee
    return pos + fin, filtrer_journal(lignes, filtre)[-max_lignes:]


def arguments_lancement(lanceur):
    args = [sys.executable, os.path.join(ICI, "bot.py"), "--modules", ";".join(lanceur["modules"]), "--config-ok"]
    if lanceur.get("duree"):
        args += ["--duree", lanceur["duree"]]
    if lanceur.get("ecran_allume") is False:
        args.append("--sans-ecran-allume")
    if lanceur.get("relancer_coupure", True):
        args.append("--relancer-apres-coupure")      # 30/11 : relance toute seule apres une coupure de la connexion internet
    if lanceur.get("bloqueur_pub", True) is False:
        args.append("--sans-bloqueur-pub")           # 18/12 : pubs laissees dans l'onglet du jeu
    if lanceur.get("econome") is True:
        args.append("--econome")                     # 29/12 : jeu en tout petit et au ralenti
    if lanceur.get("pause_joueur", True) is False:
        args.append("--sans-pause-joueur")           # 04/12 : pas de pause quand le joueur clique dans la fenetre du jeu
    else:
        ps = lanceur.get("pause_secondes", bot.PAUSE_JOUEUR)
        if isinstance(ps, int) and not isinstance(ps, bool) and bot.PAUSE_JOUEUR_MIN <= ps <= bot.PAUSE_JOUEUR_MAX:
            args += ["--pause-joueur", str(ps)]       # reprise des modules apres le dernier clic du joueur
    lim = lanceur.get("limite_attaques")
    if isinstance(lim, int) and not isinstance(lim, bool) and 1 <= lim <= limite_attaques.LIMITE_MAX:
        args += ["--limite-jour", str(lim)]           # 23/12 : plus d'attaque apres N dans la journee
    return args


def normaliser_defense(data, ancienne=None):
    """Reglages du module defense -> rubrique "defense", ou ErreurSaisie."""
    ancienne = ancienne if isinstance(ancienne, dict) else {}
    erreurs = []
    cfg = {k: v for k, v in ancienne.items() if k not in ("seuil", "porte", "secondes_porte", "commandants_royaumes", "min_par_type",
                                                          "reprise", "reprise_secondes", "engins", "seuil_engins",
                                                          "condition_engins", "canto", "attente_rappel", "porte_max_jour",
                                                          "porte_max_semaine", "rappel_lancement")}
    if data.get("rappel_lancement") is True:                 # 31/12 : au lancement, rappeler les soldats partis en canto
        cfg["rappel_lancement"] = True
    # 10/12 : canto programme (heure, duree, chateaux, bot lance apres l'heure)
    c = data.get("canto", ancienne.get("canto"))
    if c is not None:
        if not isinstance(c, dict):
            erreurs.append("Canto programmé : réglage invalide.")
        else:
            # 20/12 : chaque chateau a ses horaires (un ou deux), chacun avec sa duree ; reglages d'avant convertis
            avant = len(erreurs)
            try:
                recu = defense.horaires_canto(c)
            except TypeError:
                recu = {"?": None}
            cc = {"actif": c.get("actif") is True, "en_retard": c.get("en_retard") is True, "chateaux": {}}
            for cle in recu:
                if cle not in defense.cles_canto() or not isinstance(recu[cle], list):
                    erreurs.append("Canto programmé : château inconnu ou horaires illisibles.")
            for cle in defense.cles_canto():
                if not isinstance(recu.get(cle), list):
                    continue
                nom = "Canto programmé, " + _nom_chateau(cle)
                liste = []
                for k in recu[cle]:
                    if not isinstance(k, dict) or k.get("heure") in (None, ""):     # heure vide = pas d'envoi
                        continue
                    d = _entier(k.get("duree", defense.CANTO_DUREE_MAX), nom + ", durée (heures)", 1, defense.CANTO_DUREE_MAX, erreurs)
                    if defense.heure_canto(k) is None:
                        erreurs.append(nom + " : heure au format 08:00.")
                    liste.append({"heure": k["heure"], "duree": d})
                if not liste:
                    erreurs.append(nom + " : indique au moins une heure.")
                elif len(liste) > 2:
                    erreurs.append(nom + " : deux horaires au plus.")
                elif len({k["heure"] for k in liste if isinstance(k["heure"], str)}) < len(liste):
                    erreurs.append(nom + " : les deux horaires ont la même heure.")
                cc["chateaux"][cle] = liste
            # commandants du canto de chaque chateau (facultatif) : jamais le meme pour deux chateaux
            cc["commandants"], co = {}, c.get("commandants") if isinstance(c.get("commandants"), dict) else {}
            for cle in cc["chateaux"]:
                l = _commandants_chateau(co.get(cle), "Canto programmé, %s, commandants" % _nom_chateau(cle), erreurs)
                deja = sorted(set(l or []) & {p for x in cc["commandants"].values() for p in x})
                if deja:
                    erreurs.append("Canto programmé, %s : le commandant %s est déjà choisi pour un autre château."
                                   % (_nom_chateau(cle), ";".join(map(str, deja))))
                elif l:
                    cc["commandants"][cle] = l
            if len(erreurs) == avant:
                if cc["actif"] and not cc["chateaux"]:
                    erreurs.append("Canto programmé : choisis au moins un monde ou un avant-poste.")
                elif not defense.canto_valide(cc):
                    erreurs.append("Canto programmé : réglage invalide.")
                else:
                    cfg["canto"] = cc
    mp = _entier(data.get("min_par_type", defense.MIN_PAR_TYPE), "Soldats minimum par type", 1, defense.SEUIL_MAX, erreurs)
    if mp is not None:
        cfg["min_par_type"] = mp
    # 20/12 : en cas d'attaque, un ou plusieurs commandants par royaume et par avant-poste (le meme peut servir a plusieurs)
    cr, recu = {}, data.get("commandants_royaumes") if isinstance(data.get("commandants_royaumes"), dict) else {}
    for cle in defense.cles_canto():
        l = _commandants_chateau(recu.get(cle), "Commandants en cas d'attaque, " + _nom_chateau(cle), erreurs)
        if l:
            cr[cle] = l
    cfg["commandants_royaumes"] = cr
    seuil = _entier(data.get("seuil"), "Nombre de soldats de l'attaque", 1, defense.SEUIL_MAX, erreurs)
    sp = _entier(data.get("secondes_porte", defense.SECONDES_PORTE), "Secondes avant l'arrivée (porte)", 5, 600, erreurs)
    if seuil is not None:
        cfg["seuil"] = seuil
    if sp is not None:
        cfg["secondes_porte"] = sp
    cfg["porte"] = bool(data.get("porte"))
    # 21/12 et 27/12 : nombre de portes par semaine et par jour, par chateau (au moins une des deux limites quand la porte est activee)
    ps = data.get("porte_max_semaine")
    if ps not in (None, ""):
        cfg["porte_max_semaine"] = _entier(ps, "Portes ouvertes (PO) par semaine et par château, au plus", 1, defense.PORTES_JOUR_MAX, erreurs)
    pm = data.get("porte_max_jour")
    if pm not in (None, ""):
        cfg["porte_max_jour"] = _entier(pm, "Portes ouvertes par jour et par château, au plus", 1, defense.PORTES_JOUR_MAX, erreurs)
    elif cfg["porte"] and ps in (None, ""):
        erreurs.append("Porte de secours : indique après combien de portes par semaine (ou par jour) le bot s'arrête.")
    # 21/12 : attente apres l'attaque avant de rappeler les soldats, monde par monde
    ar = data.get("attente_rappel") or {}
    if not isinstance(ar, dict) or any(k not in ("0", "1", "2", "3") for k in ar):
        erreurs.append("Retour des soldats : monde inconnu.")
    else:
        cfg["attente_rappel"] = {}
        for k in sorted(ar):
            if ar[k] in (None, ""):
                continue
            v = _entier(ar[k], "Retour des soldats, %s (secondes)" % _nom_chateau(k), defense.MARGE_RAPPEL, defense.RAPPEL_MAX, erreurs)
            if v is not None:
                cfg["attente_rappel"][k] = v
    # 06/12 : tenir compte aussi des engins de l'attaque (soldats OU engins, ou soldats ET engins)
    if not isinstance(data.get("engins", False), bool):
        erreurs.append("Engins de l'attaque : oui ou non.")
    cfg["engins"] = data.get("engins") is True
    se = _entier(data.get("seuil_engins", defense.SEUIL_ENGINS), "Nombre d'engins de l'attaque", 1, defense.SEUIL_MAX, erreurs)
    if se is not None:
        cfg["seuil_engins"] = se
    if data.get("condition_engins", "ou") not in defense.CONDITIONS_ENGINS:
        erreurs.append("Condition : « soldats OU engins » ou « soldats ET engins ».")
    else:
        cfg["condition_engins"] = data.get("condition_engins", "ou")
    if not isinstance(data.get("reprise", True), bool):
        erreurs.append("Reprendre la main quand tu joues : oui ou non.")
    cfg["reprise"] = data.get("reprise", True) is not False          # 04/12 : attaque qui apparait pendant que le joueur joue
    rs = _entier(data.get("reprise_secondes", defense.REPRISE_SECONDES), "Reprise de la main (secondes)", defense.REPRISE_MIN,
                 defense.REPRISE_MAX, erreurs)
    if rs is not None:
        cfg["reprise_secondes"] = rs
    cfg["commandants"] = []
    if not erreurs and not defense.config_valide(cfg):
        erreurs.append("Configuration incomplète.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


def normaliser_transferts(data, ancienne=None):
    """Reglages du module transferts -> rubrique "transferts", ou ErreurSaisie."""
    erreurs = []
    cfg = {k: v for k, v in (ancienne if isinstance(ancienne, dict) else {}).items()
           if k not in ("min_envoi", "accelerer", "toujours", "passes", "penurie")}
    m = _entier(data.get("min_envoi", transferts.MIN_ENVOI), "Quantité minimum par envoi", 1, 100000000, erreurs)
    if m is not None:
        cfg["min_envoi"] = m
    cfg["accelerer"] = bool(data.get("accelerer"))
    cfg["toujours"] = data.get("toujours") is True      # a chaque envoi ; sinon seulement si besoin (23/12)
    s = _entier(data.get("penurie", transferts.PENURIE), "Pénurie (%)", 0, 90, erreurs)      # 0 = jamais d'envoi d'urgence
    if s is not None:
        cfg["penurie"] = s
    passes = data.get("passes", transferts.PASSES_DEFAUT)
    if not isinstance(passes, list) or not all(isinstance(x, str) and x in transferts.PASSES for x in passes):
        erreurs.append("Passe-temps inconnus.")
    else:
        cfg["passes"] = sorted(set(passes), key=transferts.PASSES.get, reverse=True)
        if cfg["accelerer"] and not cfg["passes"]:
            erreurs.append("Choisis au moins un passe-temps pour accélérer les envois.")
    cfg["commandants"] = []
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


NOMS_RECRUTEMENT = {"MeadRanger": "Valkyrie pisteuse", "MeadShieldMaiden": "Vierge au bouclier", "MeadBow": "Valkyrie franc-tireuse",
                    "MeadMace": "Protecteur du nord", "RelicShortBow": "Guerrier à arc court relique",
                    "RelicAxe": "Guerrier à hache relique", "SceatFameShield": "Tour de gloire", "SceatAttWallMelee": "Canon lance-grappin",
                    "SceatAttMoatAttRange": "Hwacha", "SceatAttWallAttRange": "Mortier de siège",
                    "SceatSuppAttWaves": "Chariot de guerre", "SceatSuppAttPowerYard": "Lance-flammes d'assaut",
                    # 31/12 : le reste de l'atelier de siège, puis l'atelier de défense (jamais ceux payés en rubis)
                    "SceatAttGateDefRange": "Bélier fortifié", "SceatSuppKillMeleeDef": "Bombe à fragmentation",
                    "SceatSuppKillRangedDef": "Ribaudequin", "SceatSuppAttAttackPower": "Canon à main",
                    "Ladder": "Échelle de siège", "Ram": "Bélier", "Shields": "Mantelet", "Bundles": "Fagot de bois",
                    "SceatDefWallMoat": "Trébuchet", "SceatDefWallRange": "Canon de campagne", "SceatDefWallMelee": "Planche à pointes",
                    "SceatDefGateRange": "Bombe foudroyante", "SceatDefMeleeMoat": "Mine marine", "SceatSuppDefWallAmount": "Palissade en bois",
                    "SceatSuppDefKillAttackers": "Piège de lances", "SceatSuppDefDefensePowerYard": "Piège de feu",
                    "SceatSuppDefKillMeleeAttackers": "Chaudron mobile", "SceatSuppDefKillRangedAttackers": "Flèches explosives",
                    "Oilsmelter": "Rochers", "Gatehardening": "Porte du château renforcée", "Brazier": "Flèches enflammées",
                    "Stakes": "Pieux affûtés", "Dollmelee": "Soldats de mêlée factices", "Dollrange": "Soldats à distance factices"}
_catalogue = []


def catalogue_recrutement():
    """Types proposes dans la page Recrutement : {"soldats": [{"type","nom","niveaux"}], "engins": [...]}."""
    if not _catalogue:
        try:
            _catalogue.append((recrutement.charger_catalogue(), recrutement.charger_regles()))
        except (OSError, ValueError, KeyError):
            return {"soldats": [], "engins": []}
    cat, regles = _catalogue[0]
    res = {}
    for cle, lieu in (("soldats", recrutement.CASERNE), ("engins", recrutement.ATELIER)):
        res[cle] = [{"type": t, "nom": NOMS_RECRUTEMENT[t], "niveaux": sorted({n for n, _ in cat[lieu][t]}),
                     "image": ("recrutement/%s.png" % t) if os.path.isfile(os.path.join(DOSSIER_IMAGES, "recrutement", t + ".png"))
                     else _image("vignettes", min(w for _, w in cat[lieu][t]))} for t in NOMS_RECRUTEMENT if t in cat[lieu]]
    for e in res["engins"]:                           # 31/12 : son atelier, et son prix en bois et en pierre (None : matériaux spéciaux)
        ids = [w for _, w in cat[recrutement.ATELIER][e["type"]]]
        cout = next((regles["couts"][w] for w in ids if regles["couts"].get(w)), {})      # un niveau pas encore vendu n'a pas de prix
        e["atelier"] = "defense" if ids[0] in regles["defense"] else "siege"
        e["bois"], e["pierre"] = (cout.get("W", 0), cout.get("S", 0)) if cout and set(cout) <= {"W", "S"} else (None, None)
        if e["image"] and e["image"].startswith("images/"):
            e["image"] = e["image"][len("images/"):]
    return res


_unites = {}


def chateaux_en_direct():
    """Page « Mes chateaux » (30/12) : dernier releve ecrit par le bot, avec le nom et la vignette des unites presentes. Demander cette page
    dit au bot qu'elle est ouverte (chateaux_direct.Vue.passer)."""
    chateaux_direct.signaler_page()
    if not _unites:
        _unites.update(chateaux_direct.lire_unites())
    d = chateaux_direct.lire()
    if d is None or d.get("compte") != str((tours.lire_config() or {}).get("pseudo") or ""):
        return {"maintenant": time.time(), "chateaux": None}              # rien de lu, ou releve d'un autre compte
    ids = {e[0] for c in d["chateaux"] for k in ("ici", "dehors", "blesses") for e in c.get(k) or []}
    return {"maintenant": time.time(), "vu": d.get("vu"), "commandants": d.get("commandants"), "chateaux": d["chateaux"], "unites": {str(w): _unites[w] for w in ids if w in _unites}}


_histo = {}


def roue_historique():
    """Tous les tours depuis l'arrivee de la roue (roue.historique), relu seulement si le fichier a change."""
    compte = str((tours.lire_config() or {}).get("pseudo") or "")
    try:
        s = os.stat(roue.FICHIER_HISTORIQUE)
        cle = (compte, s.st_mtime_ns, s.st_size)
    except OSError:
        return None
    if _histo.get("cle") != cle:
        _histo.update(cle=cle, d=roue.historique(compte))
    return _histo["d"]


def roue_en_direct():
    """Page « Roue » (31/12) : ce que le bot a ecrit (roue.py). Demander cette page dit au bot qu'elle est ouverte."""
    roue.signaler_page()
    d = roue.lire()
    if d.get("compte") != str((tours.lire_config() or {}).get("pseudo") or ""):
        d = {}
    e = etat_bot()
    marche = e.get("etat") == "en_marche" and not e.get("simulation")
    s = d.get("serie")
    if s and s.get("etat") == "en_cours" and not marche:                 # bot ferme d'un coup
        d["serie"] = dict(s, etat="arrete", raison="Le bot s'est arrêté.")
    o = d.get("ouverture")
    if o and o.get("etat") == "en_cours" and not marche:
        d["ouverture"] = dict(o, etat="arrete", raison="Le bot s'est arrêté.")
    h = roue_historique()
    return dict(d, session=h and {"tours": h["tours"], "gros": h["gros"]}, maintenant=time.time(), marche=marche, en_attente=marche and roue.en_attente(), boites_en_attente=marche and roue.boites_en_attente())


def _boites_voulues(voulu, stock):
    """{"21": "3", ...} -> {21: 3} : boites de granit a ouvrir, jamais plus que le stock."""
    if not isinstance(voulu, dict) or any(k not in {str(x) for x in roue.GRANIT} for k in voulu):
        raise ErreurSaisie(["Boîte inconnue."])
    if not isinstance(stock, dict):
        raise ErreurSaisie(["Le jeu n'a pas encore donné le nombre de tes boîtes. Réessaie dans un instant."])
    erreurs, l = [], {}
    for k, v in voulu.items():
        n = _entier(v, "Nombre de boîtes", 0, 100000, erreurs)
        if n and n > stock.get(k, 0):
            erreurs.append("Tu n'as que %d boîte%s de ce type." % (stock.get(k, 0), "s" if stock.get(k, 0) > 1 else ""))
        elif n:
            l[int(k)] = n
    if not erreurs and not l:
        erreurs.append("Choisis au moins une boîte à ouvrir.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    return l


def commander_roue(data):
    """{"action": "tourner", "tours": n, "stop_gros": bool}, {"action": "ouvrir", "boites": {"21": n, ...}} ou {"action": "arreter"}."""
    d = roue_en_direct()
    if data.get("action") == "arreter":
        roue.demander_arret()
        return dict(d, ok=True)
    if data.get("action") not in ("tourner", "ouvrir"):
        raise ErreurSaisie(["Action inconnue."])
    if not d["marche"]:
        raise ErreurSaisie(["Lance d'abord le bot : la roue et les boîtes ne marchent que quand il est lancé."])
    if d["en_attente"] or (d.get("serie") or {}).get("etat") == "en_cours":
        raise ErreurSaisie(["La roue tourne déjà."])
    if d["boites_en_attente"] or (d.get("ouverture") or {}).get("etat") == "en_cours":
        raise ErreurSaisie(["Le bot ouvre déjà des boîtes."])
    if data["action"] == "ouvrir":
        roue.demander_boites(_boites_voulues(data.get("boites"), d.get("boites")))
        return dict(roue_en_direct(), ok=True)
    if d.get("evenement") is False:
        raise ErreurSaisie(["La roue des richesses n'est pas là en ce moment."])
    erreurs = []
    n = _entier(data.get("tours"), "Nombre de tours", 1, roue.TOURS_MAX, erreurs)
    if n is not None and isinstance(d.get("tickets"), int) and n > d["tickets"]:
        erreurs.append("Tu as %d ticket%s : choisis %d tours au plus." % (d["tickets"], "s" if d["tickets"] > 1 else "", d["tickets"]) if d["tickets"] else "Tu n'as pas de ticket.")
    if not isinstance(data.get("stop_gros", False), bool):
        erreurs.append("Arrêt après un gros lot : oui ou non.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    roue.demander(n, data.get("stop_gros", False))
    return dict(roue_en_direct(), ok=True)


def chateaux_connus():
    """Chateaux du vert vus par le bot (captures/chateaux.json, ecrit au lancement des modules) : {"principal": {"x","y","id"}
    ou None, "avant_postes": [{"n","x","y","id"}]}, ou None avant le premier lancement."""
    try:
        with open(tours.FICHIER_CHATEAUX, encoding="utf-8") as f:
            d = json.load(f)
        return {"principal": d.get("principal") if isinstance(d.get("principal"), dict) else None,
                "avant_postes": [a for a in d.get("avant_postes") or [] if isinstance(a, dict) and a.get("n") in tours.AVANT_POSTES]}
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def normaliser_recrutement(data, ancienne=None):
    """Reglages du module recrutement -> rubrique "recrutement" (types choisis royaume par royaume), ou ErreurSaisie."""
    erreurs = []
    cat = catalogue_recrutement()
    cfg = {k: v for k, v in (ancienne if isinstance(ancienne, dict) else {}).items()
           if k not in ("royaumes", "avant_postes", "reglages", "soldats", "engins", "quantite_soldats", "quantite_engins", "aide",
                        "fete", "hopital")}
    roy = data.get("royaumes", [])
    aps = data.get("avant_postes", [])
    if (not isinstance(roy, list) or not all(isinstance(k, int) and k in tours.ROYAUMES for k in roy)
            or not isinstance(aps, list) or not all(isinstance(n, int) and n in tours.AVANT_POSTES for n in aps)):
        raise ErreurSaisie(["Royaumes ou avant-postes invalides."])
    cfg["royaumes"] = sorted(set(roy))
    cfg["avant_postes"] = sorted(set(aps))
    cfg["reglages"] = {}
    recus = data.get("reglages") if isinstance(data.get("reglages"), dict) else {}
    for k in recrutement.cles_config(cfg):
        nom_k = tours.ROYAUMES[k] if isinstance(k, int) else "avant-poste " + k[2:]
        r = recus.get(str(k)) if isinstance(recus.get(str(k)), dict) else {}
        bloc = {}
        for cle, quoi in (("soldats", "soldat"), ("engins", "engin")):
            connus = {e["type"]: e for e in cat[cle]}
            liste = []
            for e in r.get(cle) if isinstance(r.get(cle), list) else []:
                if not isinstance(e, dict) or e.get("type") not in connus:
                    erreurs.append("%s : type de %s inconnu." % (nom_k, quoi))
                    continue
                if e["type"] not in [x["type"] for x in liste]:
                    liste.append({"type": e["type"], "niveau_max": None})   # toujours le plus haut niveau debloque
            bloc[cle] = liste
        if not bloc["soldats"] and not bloc["engins"]:
            erreurs.append("%s : choisis au moins un type de soldat ou d'engin." % nom_k)
        cfg["reglages"][str(k)] = bloc
    # 09/12 : fete (acceleration du recrutement), payee par un chateau des royaumes du module Tours
    f = data.get("fete", (ancienne if isinstance(ancienne, dict) else {}).get("fete"))
    if f is not None:
        if not isinstance(f, dict) or not isinstance(f.get("actif", False), bool):
            erreurs.append("Fête : réglage invalide.")
        else:
            fetes = {e["type"]: e for e in liste_fetes()}
            t = f.get("type", recrutement.FETE_DEFAUT)
            if not isinstance(t, int) or isinstance(t, bool) or (fetes and t not in fetes):
                erreurs.append("Fête : choisis une fête payée en nourriture.")
            else:
                cfg["fete"] = {"actif": f.get("actif") is True, "type": t}
    # 30/12 : hopital (page pas a jour : le reglage enregistre est garde)
    h = data.get("hopital", (ancienne if isinstance(ancienne, dict) else {}).get("hopital"))
    if h is not None:
        if not isinstance(h, dict) or not all(isinstance(h.get(k, False), bool) for k in ("actif", "supprimer_rubis")):
            erreurs.append("Hôpital : réglage invalide.")
        else:
            cfg["hopital"] = {"actif": h.get("actif") is not False, "supprimer_rubis": h.get("supprimer_rubis") is True}
    cfg["commandants"] = []
    if not roy and not aps and not erreurs and not recrutement.sans_recrutement(cfg):      # 31/12 : l'hôpital ou la fête seuls suffisent
        erreurs.append("Choisis au moins un royaume ou un avant-poste, ou coche l'hôpital ou la fête.")
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


_fetes = []


def liste_fetes():
    """09/12 : fetes payees en nourriture (items.json), pour la page Recrutement."""
    if not _fetes:
        try:
            _fetes.append(recrutement.charger_fetes())
        except (OSError, ValueError, KeyError):
            return []
    return [{"type": k, "bonus": f["bonus"], "duree": f["duree"], "nourriture": f["nourriture"], "min": f["min"], "max": f["max"]}
            for k, f in sorted(_fetes[0].items(), key=lambda x: (x[1]["min"], x[1]["nourriture"] or 0)) if f["nourriture"]]


NOMS_MATERIAUX = {1: "Bois raffiné", 2: "Pierre raffinée", 3: "Vis", 4: "Poudre noire", 5: "Scie", 6: "Perceuse",
                  7: "Pied-de-biche", 8: "Lanières de cuir", 9: "Chaînes", 10: "Plaques de métal",
                  11: "Tuiles d'écailles de dragon", 12: "Amulettes métamorphes"}
_recettes = []


def catalogue_materiaux():
    """Materiaux proposes dans la page Materiaux : {partie: [{"groupe","nom","image","court","long"}]} + prix des emplacements."""
    if not _recettes:
        try:
            _recettes.append(materiaux.charger_recettes())
        except (OSError, ValueError, KeyError):
            return {"parties": {p: [] for p in materiaux.PARTIES}, "prix": {}}
    recettes, prix = _recettes[0]
    res = {p: [] for p in materiaux.PARTIES}
    for g, (p, cle, _) in sorted(materiaux.MATERIAUX.items()):
        types = {r["type"] for r in recettes.values() if r["groupe"] == g}
        res[p].append({"groupe": g, "nom": NOMS_MATERIAUX[g], "court": "Short" in types, "long": "Long" in types,
                       "image": ("materiaux/%s.png" % cle) if os.path.isfile(os.path.join(DOSSIER_IMAGES, "materiaux", cle + ".png"))
                       else None})
    return {"parties": res, "prix": {p: prix.get(q) for p, q in materiaux.PARTIES.items()}}


def normaliser_materiaux(data, ancienne=None):
    """Reglages du module materiaux -> rubrique "materiaux", ou ErreurSaisie."""
    erreurs = []
    cfg = {k: v for k, v in (ancienne if isinstance(ancienne, dict) else {}).items() if k not in materiaux.PARTIES}
    for p in materiaux.PARTIES:
        bloc = data.get(p) if isinstance(data.get(p), dict) else {}
        cases = bloc.get("cases") if isinstance(bloc.get("cases"), list) else []
        if len(cases) > materiaux.CASES:
            erreurs.append("Trop de cases (%s)." % materiaux.NOMS_PARTIES[p])
            cases = cases[:materiaux.CASES]
        propres = []
        for c in cases:
            if c is None:
                propres.append(None)
                continue
            if (not isinstance(c, dict) or c.get("manuel") not in materiaux.MANUELS
                    or materiaux.MATERIAUX.get(c.get("groupe"), (None,))[0] != p):
                erreurs.append("Case invalide (%s)." % materiaux.NOMS_PARTIES[p])
                propres.append(None)
                continue
            propres.append({"groupe": c["groupe"], "manuel": c["manuel"]})
        propres += [None] * (materiaux.CASES - len(propres))
        cfg[p] = {"cases": propres, "acheter": bool(bloc.get("acheter"))}
    if not any(c for p in materiaux.PARTIES for c in cfg[p]["cases"]):
        erreurs.append("Choisis au moins un matériau à fabriquer.")
    cfg["commandants"] = []
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


NOMS_ENGINS_NOMADES = {740: "Échelle en tronc", 168: "Échelle en tronc améliorée", 142: "Échelle combinée d'élite",
                       738: "Bélier de feu", 167: "Bélier de feu amélioré", 141: "Bélier combiné d'élite",
                       739: "Boucliers roulants", 169: "Boucliers roulants améliorés", 143: "Bouclier combiné d'élite", 635: "Mur de boucliers"}
# samouraïs (20/11) : noms du fichier de langue français du jeu
NOMS_ENGINS_SAMOURAIS = {26: "Échelle pliante", 171: "Échelle du shogun", 25: "Briseur de portes", 170: "Bélier du shogun",
                         27: "Bouclier orientable", 172: "Bouclier du shogun", 651: "Mur de boucliers"}
NOMS_COFFRES_SAMOURAIS = {30: "Boîte de jetons de samouraïs", 31: "Coffre de jetons de samouraïs", 165: "Coffret du shogun",
                          166: "Coffre du shogun", 406: "Grand coffre de jetons de samouraïs", 407: "Énorme coffre de jetons de samouraïs",
                          510: "Coffre à médaillons de samouraïs géants", 511: "Énorme coffre à jetons du samouraï",
                          512: "Coffre de samouraïs colossaux"}
NOMS_CAMPS = {"nomades": ("Nomades", NOMS_ENGINS_NOMADES, "tablettes"), "samourais": ("Samouraïs", NOMS_ENGINS_SAMOURAIS, "jetons"),
              "khan": ("Khan", NOMS_ENGINS_NOMADES, "tablettes")}


# noms du jeu (fichier de langue francais, lu le 18/11 et le 27/12)
NOMS_ENGINS_CORBEAUX = {154: "Bélier royal", 648: "Bélier lourd", 611: "Bélier", 156: "Échelle royale", 649: "Beffroi",
                        614: "Échelle de siège", 158: "Pont royal", 650: "Pierres", 160: "Bouclier royal", 651: "Mur de boucliers",
                        620: "Mantelet", 256: "Tour de gloire", 155: "Bélier du roi", 157: "Échelle du roi", 159: "Pont du roi",
                        161: "Bouclier du roi", 770: "Bélier des envahisseurs", 771: "Échelle des envahisseurs",
                        772: "Pont des envahisseurs", 773: "Masque des envahisseurs"}
NOMS_CAMPS["daimyo"] = ("Daimyo", {**NOMS_ENGINS_CORBEAUX, 635: "Mantelet en fonte"}, "points shogun")
NOMS_BANNIERES_CORBEAUX = {660: "Bannière", 661: "Oriflamme de guerre", 77: "Bannière du héros", 24: "Bannière du triomphe",
                           774: "Bannière des envahisseurs", 734: "Étendard à queue de cheval", 152: "Bannière royale",
                           153: "Bannière du roi", 239: "Bannière du baron", 240: "Bannière de l'empereur",
                           474: "Bannière de la grande reine", 475: "Bannière du Haut Roi", 476: "Étendard du roi suprême"}
def _texte_engin_corbeaux(w):
    """Effet de l'engin (et sa gloire) sous son image : 'tirs -15 %, gloire +6 %' (2 lignes dans la grille) ; la tour de gloire :
    son niveau le plus haut (celui que le bot prend s'il en a)."""
    _, _, effet, gloire = evenements.ENGINS_CORBEAUX[w]
    return effet.replace(" ", "\u00a0") + (", gloire\u00a0+%d\u00a0%%" % gloire if gloire else "")


def _engins_cases(genre):
    """Engins de la fenêtre « Régler l'attaque » (26/12) : [identifiant, nom, effet, image, limite par vague ou None]."""
    ev, res = evenements, []
    for w in cases.ENGINS_TOURS if genre == "tours" else ev.engins_grille(genre):
        if genre in ("nomades", "khan") and w in ev.ENGINS:
            nom, effet = NOMS_ENGINS_NOMADES[w], "+%d %% tablettes" % ev.ENGINS[w][1] if ev.ENGINS[w][1] else ""
        elif genre == "samourais" and w in ev.ENGINS_SAMOURAIS:
            nom, effet = NOMS_ENGINS_SAMOURAIS[w], "+%d %% jetons" % ev.ENGINS_SAMOURAIS[w][1] if ev.ENGINS_SAMOURAIS[w][1] else ""
        elif genre == "khan":
            nom, effet = {106: "Bannière de rage", 107: "Coffre du pilleur"}[w], "+%d %% rage" % ev.BANNIERES[w]
        elif genre == "nomades":
            nom, effet = "Coffre de tablettes", "+%d %%" % ev.COFFRES[w]
        elif genre == "samourais":
            nom, effet = NOMS_COFFRES_SAMOURAIS[w], "+%d %%" % ev.COFFRES_SAMOURAIS[w]
        elif w in ev.BANNIERES_CORBEAUX:
            nom, effet = NOMS_BANNIERES_CORBEAUX[w], "gloire +%d %%" % ev.BANNIERES_CORBEAUX[w]
        elif w in ev.ENGINS_CORBEAUX:
            nom, effet = NOMS_ENGINS_CORBEAUX[w], _texte_engin_corbeaux(w)
        elif genre == "daimyo":
            nom, effet = "Mantelet en fonte", "tirs -10\u00a0%"
        else:
            nom, effet = "Mur de boucliers", "tirs -10 %"
        res.append([w, nom, effet, _image("engins", w), max(cases.LIMITE_VAGUE.values()) if w in cases.NIVEAUX_ENGIN else None])
    return res


def _config_evenements_page(c):
    """Rubrique evenements de config.json pour la page : anciens engins des corbeaux remplaces (evenements.REMPLACES_CORBEAUX)."""
    if not isinstance(c, dict) or not isinstance(c.get("corbeaux"), dict):
        return c
    return dict(c, corbeaux=dict(c["corbeaux"], engins=evenements.migrer_engins_corbeaux(c["corbeaux"].get("engins"))))


def _image(dossier, nom):
    return next(("images/%s/%s.%s" % (dossier, nom, e) for e in ("png", "webp") if os.path.exists(os.path.join(DOSSIER_IMAGES, dossier, "%s.%s" % (nom, e)))), None)


def _engins_nomades(liste, nom, cases, erreurs, genre="nomades"):
    """[[id, quantite], ...] de la page -> liste validee (cases vides ignorees) ; genre : "nomades" ou "samourais"."""
    d = evenements.CAMPS[genre]
    res = []
    for p in liste if isinstance(liste, list) else []:
        if not isinstance(p, list) or len(p) != 2 or p[0] in (None, "", 0):
            continue
        if p[0] not in d["engins"]:
            erreurs.append("%s : engin inconnu." % nom)
            return None
        if cases == 2 and p[0] not in d["flanc"]:
            erreurs.append("%s : pas de bélier sur un flanc (les béliers vont au centre)." % nom)
            return None
        q = _entier(p[1], "%s, %s" % (nom, NOMS_CAMPS[genre][1][p[0]]), 1, evenements.QUANTITE_MAX, erreurs)
        if q is None:
            return None
        res.append([p[0], q])
    if len(res) > cases or len({p[0] for p in res}) != len(res):
        erreurs.append("%s : %d engins différents au plus." % (nom, cases))
        return None
    place = evenements.PLACE_ENGINS["flanc" if cases == 2 else "centre"]
    if sum(p[1] for p in res) > place:
        erreurs.append("%s : %d engins au plus en tout (%d choisis)." % (nom, place, sum(p[1] for p in res)))
        return None
    return res


def normaliser_evenements(data, ancienne=None):
    """Page Evenements -> rubrique "evenements" ({"nomades": {...}, "khan": {...}}), ou ErreurSaisie.
    Une partie absente de la page (pas remplie) est retiree des reglages."""
    erreurs = []
    cfg = dict(ancienne) if isinstance(ancienne, dict) else {}
    for genre in ("nomades", "khan", "samourais"):
        if isinstance(data.get(genre), dict):
            cfg[genre] = _normaliser_camp(data[genre], genre, erreurs, cfg.get(genre))
        else:
            cfg.pop(genre, None)
    if isinstance(data.get("corbeaux"), dict):
        cfg["corbeaux"] = _normaliser_corbeaux(data["corbeaux"], erreurs, cfg.get("corbeaux"))
    else:
        cfg.pop("corbeaux", None)
    if "actif" in data:                                  # 18/11 : un seul sous-module du module Evenements tourne
        if data["actif"] not in evenements.SOUS_MODULES:
            erreurs.append("Événements : choisis le sous-module à activer (Nomades, Corbeaux de sang ou Samouraïs).")
        else:
            cfg["actif"] = data["actif"]
    if erreurs:
        raise ErreurSaisie(erreurs)
    return cfg


def _engins_corbeaux(liste, nom, cases, erreurs):
    """[[id, quantite], ...] de la grille des vagues d'engins des corbeaux -> liste validee (cases vides ignorees)."""
    res = []
    for p in liste if isinstance(liste, list) else []:
        if not isinstance(p, list) or len(p) != 2 or p[0] in (None, "", 0):
            continue
        if p[0] not in evenements.ENGINS_CORBEAUX:
            erreurs.append("%s : engin inconnu." % nom)
            return None
        if cases == 2 and p[0] not in evenements.ENGINS_CORBEAUX_FLANC:
            erreurs.append("%s : pas de bélier sur un flanc (les béliers vont au centre)." % nom)
            return None
        q = _entier(p[1], "%s, %s" % (nom, NOMS_ENGINS_CORBEAUX[p[0]]), 1, evenements.PLACE_CORBEAUX, erreurs)
        if q is None:
            return None
        res.append([p[0], q])
    if len(res) > cases or len({p[0] for p in res}) != len(res):
        erreurs.append("%s : %d engins différents au plus." % (nom, cases))
        return None
    if sum(p[1] for p in res) > evenements.PLACE_CORBEAUX:
        erreurs.append("%s : %d engins au plus en tout (%d choisis)." % (nom, evenements.PLACE_CORBEAUX, sum(p[1] for p in res)))
        return None
    return res


def _normaliser_corbeaux(d, erreurs, ancienne=None):
    """Reglages des Corbeaux de sang de la page Evenements -> dict valide (evenements.corbeaux_valides), ou None (erreurs ajoutees)."""
    nb = len(erreurs)
    n = {"commandants": _commandants(d.get("commandants", ""), erreurs)}
    b, par_cases, bilan = {}, d.get("mode") == cases.MODE, erreurs
    _reglages_communs(dict(d, mode=cases.MODE if par_cases else "auto"), "Corbeaux de sang", erreurs, b, evenements.engins_grille("corbeaux"))
    n.update(b)
    if par_cases:                                     # les réglages du remplissage automatique : gardés s'ils sont bons, jamais bloquants
        n.setdefault("cotes", "LMR")
        erreurs = []
    for cle, mini, texte in (("soldats", 1, "des vagues d'engins"), ("soldats_suite", 0, "des vagues de bannières")):
        s = d.get(cle, [])
        if not (isinstance(s, list) and mini <= len(s) <= tours.NB_SOLDATS_MAX and len(set(s)) == len(s)
                and all(isinstance(u, int) and not isinstance(u, bool) and u > 0 for u in s)):
            erreurs.append("Corbeaux de sang : choisis de %d à %d unités de soldats %s." % (mini, tours.NB_SOLDATS_MAX, texte))
        else:
            n[cle] = list(s)
    ve = n["vagues_engins"] = _entier(d.get("vagues_engins", 1), "Corbeaux de sang, vagues d'engins", 0, evenements.VAGUES_ENGINS_MAX, erreurs)
    grilles = evenements.migrer_engins_corbeaux(d.get("engins"))
    grilles = [grilles] * (ve or 1) if isinstance(grilles, dict) else grilles if isinstance(grilles, list) else []
    n["engins"] = []
    for g in grilles[:evenements.VAGUES_ENGINS_MAX] if ve == 0 else []:      # 0 vague d'engins : ceux déjà choisis restent notés, jamais bloquants
        muet, g = [], g if isinstance(g, dict) else {}
        g = {"flanc": _engins_corbeaux(g.get("flanc"), "", 2, muet), "centre": _engins_corbeaux(g.get("centre"), "", 3, muet)}
        if not muet and (g["flanc"] or g["centre"]):
            n["engins"].append(g)
    for i in range(ve or 0):
        e = grilles[i] if i < len(grilles) and isinstance(grilles[i], dict) else {}
        g = {"flanc": _engins_corbeaux(e.get("flanc"), "Corbeaux de sang, vague d'engins %d, chaque flanc" % (i + 1), 2, erreurs),
             "centre": _engins_corbeaux(e.get("centre"), "Corbeaux de sang, vague d'engins %d, centre" % (i + 1), 3, erreurs)}
        if g["flanc"] == [] and g["centre"] == []:
            erreurs.append("Corbeaux de sang : choisis au moins un engin pour la vague d'engins %d." % (i + 1))
        if g["flanc"] is not None and g["centre"] is not None:
            for w, q, lim in evenements.depasse_limite(g, n.get("cotes")):
                erreurs.append("Corbeaux de sang, vague d'engins %d : %s, %d au plus par vague (chaque flanc + centre), %d choisis."
                               % (i + 1, NOMS_ENGINS_CORBEAUX[w], lim, q))
        n["engins"].append(g)
    k = d.get("bannieres") if isinstance(d.get("bannieres"), dict) else {}
    n["bannieres"] = {"types": [w for w in evenements.BANNIERES_CORBEAUX if w in (k.get("types") or [])],
                      "ordre": "faibles" if k.get("ordre") == "faibles" else "forts"}
    if ve == 0 and not n["bannieres"]["types"]:
        erreurs.append("Corbeaux de sang : sans vague d'engins, coche au moins une bannière.")
    if par_cases:
        if erreurs:
            for cle in ("soldats", "soldats_suite", "vagues_engins", "engins"):
                n.pop(cle, None)
        erreurs = bilan
    n["max_attaques"] = _entier(d.get("max_attaques", 0), "Corbeaux de sang, arrêt après un nombre d'attaques", 0, 10 ** 6, erreurs)
    n.update(_depart(d, ancienne, "Corbeaux de sang", erreurs))
    if len(erreurs) > nb:
        return None
    if not evenements.corbeaux_valides(n):
        erreurs.append("Corbeaux de sang : réglages incomplets.")
        return None
    n["remplir_cour"] = bool(d.get("remplir_cour", True))
    return n


def _normaliser_camp(d, genre, erreurs, ancienne=None):
    khan = genre == "khan"
    tables = evenements.CAMPS["samourais" if genre == "samourais" else "nomades"]
    nb_avant = len(erreurs)
    n = {}
    if not khan:
        n["x"] = _entier(d.get("x"), "Nomades, coordonnée X du camp", 0, 2000, erreurs)
        n["y"] = _entier(d.get("y"), "Nomades, coordonnée Y du camp", 0, 2000, erreurs)
    n["commandants"] = _commandants(d.get("commandants", ""), erreurs)
    par_cases, bilan = d.get("mode") == cases.MODE, erreurs     # événements : remplissage automatique ou case par case
    _reglages_communs(dict(d, mode=cases.MODE if par_cases else "auto"), "Nomades", erreurs, n, evenements.engins_grille(genre))
    if par_cases:                                     # les réglages du remplissage automatique : gardés s'ils sont bons, jamais bloquants
        erreurs = []
    if n.get("mode") in ("auto", cases.MODE):
        s = d.get("soldats")
        if not (isinstance(s, list) and 1 <= len(s) <= tours.NB_SOLDATS_MAX and len(set(s)) == len(s)
                and all(isinstance(u, int) and not isinstance(u, bool) and u > 0 for u in s)):
            erreurs.append("Nomades : choisis de 1 à %d unités de soldats." % tours.NB_SOLDATS_MAX)
        else:
            n["soldats"] = list(s)
        s2 = d.get("soldats_suite", [])
        if not (isinstance(s2, list) and len(s2) <= tours.NB_SOLDATS_MAX and len(set(s2)) == len(s2)
                and all(isinstance(u, int) and not isinstance(u, bool) and u > 0 for u in s2)):
            erreurs.append("Nomades : soldats des vagues suivantes invalides.")
        else:
            n["soldats_suite"] = list(s2)
        e = d.get("engins") if isinstance(d.get("engins"), dict) else {}
        g_eng = "samourais" if genre == "samourais" else "nomades"
        ve = n["vagues_engins"] = _entier(d.get("vagues_engins", 1), "Nomades, vagues d'engins", 0, 1, erreurs)
        bilan_eng = erreurs if ve else []                 # 0 vague d'engins : ceux déjà choisis restent notés, jamais bloquants
        n["engins"] = {"flanc": _engins_nomades(e.get("flanc"), "Engins de la vague 1, flanc", 2, bilan_eng, g_eng),
                       "centre": _engins_nomades(e.get("centre"), "Engins de la vague 1, centre", 3, bilan_eng, g_eng)}
        if ve == 0:
            n["engins"] = {g: l or [] for g, l in n["engins"].items()}
        k = d.get("coffres") if isinstance(d.get("coffres"), dict) and not khan else {}
        types = [w for w in tables["coffres"] if w in (k.get("types") or [])]
        if k.get("actif") and not types:
            erreurs.append("Nomades : coche au moins un coffre, ou désactive les coffres.")
        if ve == 0 and not khan and not (k.get("actif") and types):
            erreurs.append("Nomades : sans vague d'engins, coche au moins un coffre.")
        n["coffres"] = {"actif": bool(k.get("actif")), "types": types, "ordre": "faibles" if k.get("ordre") == "faibles" else "forts"}
    if par_cases:
        if erreurs:
            for cle in ("soldats", "soldats_suite", "vagues_engins", "engins", "coffres"):
                n.pop(cle, None)
        erreurs = bilan
    p = d.get("passes")
    if not isinstance(p, list) or not p or not all(c in montee.PASSES for c in p):
        erreurs.append("Nomades, passe-temps : coche au moins un passe-temps (24 h, 5 h, 1 h, 30 min ou 10 min).")
    n["remplir_cour"] = bool(d.get("remplir_cour"))
    n.update(_depart(d, ancienne, NOMS_CAMPS[genre][0], erreurs))
    if khan:
        n.pop("coffres", None)
        n["bannieres"] = [w for w in evenements.BANNIERES if w in (d.get("bannieres") or [])]
        if not n["bannieres"] and par_cases:          # case par case : les bannières sont dans la grille
            n["bannieres"] = list(evenements.BANNIERES)
        if not n["bannieres"]:
            erreurs.append("Khan : coche au moins un outil de rage.")
        n["declencher"] = bool(d.get("declencher"))
        if n["declencher"]:
            n["en_cours"] = _entier(d.get("en_cours", 3), "Khan, attaques du Khan gardées en route", 1, evenements.EN_COURS_MAX, erreurs)
            n["objectif_declenchements"] = _entier(d.get("objectif_declenchements", d.get("objectif_defenses", 0)), "Khan, objectif en déclenchements", 0, 10 ** 9, erreurs)
            n["objectif_points"] = _entier(d.get("objectif_points", 0), "Khan, objectif en points nomades", 0, 10 ** 12, erreurs)
            n["defense"] = _defense_khan(d.get("defense"), erreurs)
    else:
        n["max_attaques"] = _entier(d.get("max_attaques", 0), "Nomades, arrêt après un nombre d'attaques", 0, 10 ** 6, erreurs)
        cle = tables["cle_max"]
        n[cle] = _entier(d.get(cle, 0), "Nomades, arrêt après un nombre de %s" % NOMS_CAMPS[genre][2], 0, 10 ** 9, erreurs)
    if len(erreurs) > nb_avant:
        if genre != "nomades":
            erreurs[nb_avant:] = [e.replace("Nomades", NOMS_CAMPS[genre][0]) for e in erreurs[nb_avant:]]
        return None
    n["passes"] = [c for c in montee.PASSES if c in p]
    if not (evenements.khan_valides(n) if khan else evenements.nomades_valides(n, "samourais" if genre == "samourais" else "nomades")):
        erreurs.append("%s : réglages incomplets." % NOMS_CAMPS[genre][0])
        return None
    return n


NOMS_COTES_DEF = {"L": "flanc gauche", "M": "centre", "R": "flanc droit"}


def _case_def(c, genre, nom, erreurs):
    """[engin, quantite] (ou vide) d'une case de la defense Khan -> case validee, None (vide) ou False (erreur)."""
    if not isinstance(c, list) or len(c) != 2 or c[0] in (None, "", 0, -1):
        return None
    if c[0] not in khan_defense.ENGINS_DEFENSE or khan_defense.ENGINS_DEFENSE[c[0]][1] != genre:
        erreurs.append("Khan, défense, %s : cet engin ne va pas dans cette case." % nom)
        return False
    q = _entier(c[1], "Khan, défense, %s (%s)" % (nom, khan_defense.ENGINS_DEFENSE[c[0]][0]), 1, khan_defense.QUANTITE_CASE_MAX, erreurs)
    return False if q is None else [c[0], q]


def _defense_khan(d, erreurs):
    """Reglages de la defense Khan de la page -> dict valide (khan_defense.defense_valide), ou None (erreurs ajoutees)."""
    d = d if isinstance(d, dict) else {}
    nb = len(erreurs)
    res = {"mur": {}, "douves": {}, "secours": {}}
    mur = d.get("mur") if isinstance(d.get("mur"), dict) else {}
    for c in "LMR":
        s = mur.get(c) if isinstance(mur.get(c), dict) else {}
        cases = list(s.get("cases") or []) if isinstance(s.get("cases"), list) else []
        cases = (cases + [None] * khan_defense.CASES[c])[:khan_defense.CASES[c]]
        r = [None if c != "M" and i == 4 else _case_def(x, khan_defense.genre_case(c, i), "%s, case %d" % (NOMS_COTES_DEF[c], i + 1), erreurs)
             for i, x in enumerate(cases)]                    # 5e case des flancs : pas contre le Khan (seulement contre les seigneurs)
        res["mur"][c] = {"cases": r, "soldats": _entier(s.get("soldats", 0), "Khan, défense, %s : %% des soldats" % NOMS_COTES_DEF[c], 0, 100, erreurs),
                         "melee": _entier(s.get("melee", 50), "Khan, défense, %s : %% de mêlée" % NOMS_COTES_DEF[c], 0, 100, erreurs)}
    if len(erreurs) == nb and sum(res["mur"][c]["soldats"] for c in "LMR") != 100:
        erreurs.append("Khan, défense : la répartition des soldats (flanc gauche + centre + flanc droit) doit faire 100 %%, pas %d %%."
                       % sum(res["mur"][c]["soldats"] for c in "LMR"))
    dv = d.get("douves") if isinstance(d.get("douves"), dict) else {}
    for c in "LMR":
        res["douves"][c] = _case_def(dv.get(c), "douves", "douves (%s)" % NOMS_COTES_DEF[c], erreurs)
    cour = d.get("cour") if isinstance(d.get("cour"), dict) else {}
    malles = (list(cour.get("malles") or []) + [0, 0, 0])[:3] if isinstance(cour.get("malles"), list) else [0, 0, 0]
    res["cour"] = {"malles": [_entier(q if q not in (None, "") else 0, "Khan, défense, cour : malles de la case %d" % (i + 1), 0,
                                      khan_defense.QUANTITE_CASE_MAX, erreurs) for i, q in enumerate(malles)],
                   "melee": _entier(cour.get("melee", 50), "Khan, défense, cour : % de mêlée", 0, 100, erreurs)}
    sec = d.get("secours") if isinstance(d.get("secours"), dict) else {}
    for g in ("mur", "porte", "douves"):
        w = sec.get(g)
        if w in (None, "", 0, -1):
            res["secours"][g] = None
        elif w in khan_defense.ENGINS_DEFENSE and khan_defense.ENGINS_DEFENSE[w][1] == g:
            res["secours"][g] = w
        else:
            erreurs.append("Khan, défense : engin de secours invalide (%s)." % g)
    ds = [x for x in khan_defense.IDS_DEFENSEURS if x in (d.get("defenseurs") or [])]
    if not ds:
        erreurs.append("Khan, défense : choisis au moins un type de soldat qui défend.")
    res["defenseurs"] = ds
    a = d.get("abri") if isinstance(d.get("abri"), dict) else {}
    res["abri"] = {"x": _entier(a.get("x"), "Khan, défense : coordonnée X du joueur protégé", 0, 2000, erreurs),
                   "y": _entier(a.get("y"), "Khan, défense : coordonnée Y du joueur protégé", 0, 2000, erreurs)}
    res["achat_malles"] = _entier(d.get("achat_malles", 0), "Khan, défense : malles à acheter au démarrage", 0, khan_defense.ACHAT_MALLES_MAX, erreurs)
    res["achat_engins"] = bool(d.get("achat_engins", True))
    p = d.get("achat_pain") if isinstance(d.get("achat_pain"), dict) else {}
    actif, garder, prix = bool(p.get("actif")), {}, {}
    for x in khan_defense.PAINS:
        nom = khan_defense.NOMS_DEFENSEURS[x]
        garder[x] = _entier((p.get("garder") or {}).get(x, 0), "Khan, soldats pain : nombre de « %s » à garder" % nom, 0, khan_defense.GARDER_PAIN_MAX, erreurs)
        prix[x] = [q for q in khan_defense.PRIX_PAIN if q in ((p.get("prix") or {}).get(x) or [])]
        if actif and garder[x] and not prix[x]:
            erreurs.append("Khan, soldats pain : choisis au moins un prix pour « %s »." % nom)
    if actif and not any(garder.values()):
        erreurs.append("Khan, soldats pain : indique combien en garder, pour au moins un type.")
    res["achat_pain"] = {"actif": actif, "garder": garder, "prix": prix,
                         "reserve": _entier(p.get("reserve", 0), "Khan, soldats pain : médailles à garder", 0, khan_defense.RESERVE_MEDAILLES_MAX, erreurs)}
    if len(erreurs) > nb or any(x is False for c in "LMR" for x in res["mur"][c]["cases"]) or any(res["douves"][c] is False for c in "LMR"):
        return None
    return res


def evenements_valides(c):
    """Module Evenements : les reglages du sous-module ACTIF (18/11 : nomades ou corbeaux de sang)."""
    if not isinstance(c, dict):
        return False
    genre = evenements.sous_module(c)
    if genre == "corbeaux":
        return evenements.corbeaux_valides(c.get("corbeaux"))
    return evenements.nomades_valides(c.get(genre), genre)


def demarrer_bot(lanceur, popen=subprocess.Popen):
    with _verrou:
        if etat_bot()["etat"] != "arrete":
            raise ErreurSaisie(["Le bot tourne déjà : arrête-le d'abord."])
        tout = tours.lire_config()
        for nom in lanceur["modules"]:
            m = bot.par_nom()[nom]
            rub, valide = {"tours": ("tours", tours.config_valide),
                           "forteresses": (forteresses.RUBRIQUE, forteresses.config_valide),
                           "achats": (achats.RUBRIQUE, achats.config_valide),
                           "defense": (defense.RUBRIQUE, defense.config_valide),
                           "transferts": (transferts.RUBRIQUE, transferts.config_valide),
                           "recrutement": (recrutement.RUBRIQUE, recrutement.config_valide),
                           "materiaux": (materiaux.RUBRIQUE, materiaux.config_valide),
                           "montee": (montee.RUBRIQUE, montee.config_valide),
                           "evenements": (evenements.RUBRIQUE, evenements_valides),
                           "berimond": (berimond.RUBRIQUE, berimond.config_valide),
                           "iles": (iles.RUBRIQUE, iles.config_valide),
                           "daimyo": (daimyo.RUBRIQUE, daimyo.daimyo_valide),
                           "khan": (evenements.RUBRIQUE, lambda c: isinstance(c, dict) and evenements.khan_valides(c.get("khan")))}[nom]
            if nom == "berimond" and berimond.pain_a_choisir((tout or {}).get(rub)):
                raise ErreurSaisie(["Module Bérimond : choisis les soldats pain du départ (page Bérimond, partie Recharge), puis enregistre."])
            if not valide((tout or {}).get(rub)):
                raise ErreurSaisie(["Module %s : réglages incomplets, enregistre-les d'abord."
                                    % ({"montee": "Tours lev max", "evenements": "Événements", "khan": "Khan",
                                        "berimond": "Bérimond", "iles": "Îles", "daimyo": "Daimyo"}.get(nom, m.LANCEUR_NOM))])
            if nom == "montee":
                kid = tout[rub]["kid"]
                if not tours.reglages_valides(((tout.get("tours") or {}).get("reglages") or {}).get(str(kid))):
                    raise ErreurSaisie(["Module Tours lev max : l'armée %s n'est pas réglée dans la page Tours (coche ce royaume, "
                                        "règle-le, enregistre ; tu peux le décocher ensuite)." % montee.DU_MONDE[kid]])
        noms = {"montee": "Tours lev max", "evenements": "Événements", "berimond": "Bérimond", "iles": "Îles"}
        doubles = bot.commandants_en_double(tout, lanceur["modules"])
        if doubles:
            raise ErreurSaisie(["%s %s : dans %s et dans %s. Enlève-%s d'une des deux pages." % (
                "Commandants" if len(l) > 1 else "Commandant", ";".join(str(p) for p in l), noms.get(a, a.capitalize()), noms.get(b, b.capitalize()),
                "les" if len(l) > 1 else "le") for a, b, l in doubles])
        meme = comptes.deja_lance(serveurs.DEFAUT.id)
        if meme:
            raise ErreurSaisie(["Ce pseudo tourne déjà dans « %s » : l'un couperait l'autre. Mets un autre compte du jeu dans la page Compte." % meme])
        try:
            os.remove(bot.FICHIER_ARRET)
        except OSError:
            pass
        options = {"cwd": tours.RACINE}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NEW_CONSOLE      # fenetre du bot : mot de passe eventuel
        _processus["t"] = time.time()
        _processus["p"] = popen(arguments_lancement(lanceur), **options)
        return {"ok": True}


def arreter_bot():
    os.makedirs(os.path.dirname(bot.FICHIER_ARRET), exist_ok=True)
    with open(bot.FICHIER_ARRET, "w", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S"))
    return {"ok": True}


def commander_comptes(action, data):
    """02/01 : carte « Tes comptes » (comptes.py)."""
    if not comptes.ACTIF:
        raise ErreurSaisie(["Action inconnue."])
    n = data.get("numero")
    if action != "ajouter" and (isinstance(n, bool) or not isinstance(n, int)):
        raise ErreurSaisie(["Compte inconnu."])
    try:
        if action == "ouvrir":
            return {"ok": True, "port": comptes.ouvrir(n, VERSION)}
        if action == "retirer":
            comptes.retirer(n)
            return {"ok": True, "comptes": comptes.pour_interface()}
        if action == "ajouter":
            source, config, notes = data.get("copier"), None, []
            if source is not None:
                if isinstance(source, bool) or source not in comptes.numeros():
                    raise ErreurSaisie(["Compte à copier inconnu."])
                config, faits, _, notes = copie_reglages.copier(comptes.reglages(source), {}, copie_reglages.MODULES, sys.modules[__name__], compte_neuf=True)
                if not faits:
                    raise ErreurSaisie(["Rien à copier : « %s » n'a pas encore de réglages." % comptes.nom(source)])
            return {"ok": True, "numero": comptes.ajouter(config), "remarques": notes, "comptes": comptes.pour_interface()}
    except comptes.ErreurCompte as e:
        raise ErreurSaisie([str(e)])
    raise ErreurSaisie(["Action inconnue."])


def tout_etat():
    tout = tours.lire_config()
    tout = tout if isinstance(tout, dict) else {}
    prix = achats.prix_engins() if os.path.exists(tours.FICHIER_ITEMS) else {w: p for w, (_, _, p) in achats.ENGINS.items()}
    connus = chateaux_connus()
    return {"config": {"tours": tout.get("tours"), "forteresses": tout.get(forteresses.RUBRIQUE), "lanceur": tout.get(bot.RUBRIQUE),
                       "achats": tout.get(achats.RUBRIQUE), "defense": tout.get(defense.RUBRIQUE),
                       "transferts": tout.get(transferts.RUBRIQUE), "recrutement": tout.get(recrutement.RUBRIQUE),
                       "materiaux": tout.get(materiaux.RUBRIQUE), "montee": tout.get(montee.RUBRIQUE),
                       "evenements": _config_evenements_page(tout.get(evenements.RUBRIQUE)), "berimond": tout.get(berimond.RUBRIQUE),
                       "iles": tout.get(iles.RUBRIQUE), "daimyo": tout.get(daimyo.RUBRIQUE)},
            "daimyo": page_daimyo(tout.get(daimyo.RUBRIQUE), tout.get("pseudo")),
            "difficultes": page_difficultes(tout),
            "iles": page_iles(tout.get(iles.RUBRIQUE)),
            "berimond": page_berimond(tout.get(berimond.RUBRIQUE)),
            "vente": tours.vente.pour_la_page(tours.FICHIER_ITEMS),
            "cases": {"engins": {g: _engins_cases(g) for g in ("tours", "nomades", "samourais", "khan", "corbeaux", "daimyo")}, "beliers": sorted(cases.BELIERS)},
            "evenements": {"engins": [[w, NOMS_ENGINS_NOMADES[w], evenements.ENGINS[w][1], _image("engins", w), famille]
                                      for famille, ids in evenements.FAMILLES_ENGINS.items() for w in ids],
                           "logo_nomades": _image("evenements", "nomades"), "logo_khan": _image("evenements", "khan"),
                           "bannieres": [[w, {106: "Bannière de rage", 107: "Coffre du pilleur"}[w], b, _image("engins", w)]
                                         for w, b in evenements.BANNIERES.items()],
                           "coffres": [[w, b, "Coffre de tablettes", _image("engins", w)] for w, b in evenements.COFFRES.items()],
                           "defense_engins": [[w, nom, genre, bonus, _image("engins", w)] for w, (nom, genre, bonus) in khan_defense.ENGINS_DEFENSE.items()],
                           "defenseurs": [[c, nom, len(ids), _image("recrutement", t) or _image("unites", ids[-1])]
                                          for c, nom, t, ids in khan_defense.DEFENSEURS],
                           "pains": [[c, nom, {"lancier_renegat": "mêlée", "javelots_renegat": "distance"}[c], _image("recrutement", t) or _image("unites", ids[-1])]
                                     for c, nom, t, ids in khan_defense.DEFENSEURS if c in khan_defense.PAINS],
                           "prix_pain": khan_defense.PRIX_PAIN, "lot_pain": khan_defense.LOT_PAIN,
                           "en_cours_max": evenements.EN_COURS_MAX, "quantite_case_max": khan_defense.QUANTITE_CASE_MAX,
                           "achat_malles_max": khan_defense.ACHAT_MALLES_MAX, "prix_malle": khan_defense.PRIX_MALLE,
                           "seuil_case": khan_defense.SEUIL_CASE, "seuil_achat": khan_defense.SEUIL_ACHAT, "lot_achat": khan_defense.LOT_ACHAT,
                           "reserve_pieces": tours.PIECES_RESERVE, "engins_pieces": sorted(w for w in khan_defense.ENGINS_DEFENSE if w in achats.ENGINS),
                           "engins_defaut": evenements.ENGINS_DEFAUT, "quantite_max": evenements.QUANTITE_MAX,
                           "place_engins": evenements.PLACE_ENGINS,
                           "samourais": {"engins": [[w, NOMS_ENGINS_SAMOURAIS[w], evenements.ENGINS_SAMOURAIS[w][1], _image("engins", w), famille]
                                                    for famille, ids in evenements.FAMILLES_SAMOURAIS.items() for w in ids],
                                         "coffres": [[w, b, NOMS_COFFRES_SAMOURAIS[w], _image("engins", w)]
                                                     for w, b in evenements.COFFRES_SAMOURAIS.items()],
                                         "engins_defaut": evenements.ENGINS_SAMOURAIS_DEFAUT, "logo": _image("evenements", "samourais")},
                           "corbeaux": {"engins": [[w, NOMS_ENGINS_CORBEAUX[w], _texte_engin_corbeaux(w), _image("engins", w),
                                                    v[1], evenements.LIMITE_PAR_VAGUE.get(w)]
                                                   for w, v in evenements.ENGINS_CORBEAUX.items()],
                                        "bannieres": [[w, NOMS_BANNIERES_CORBEAUX[w], b, _image("engins", w)]
                                                      for w, b in sorted(evenements.BANNIERES_CORBEAUX.items(), key=lambda x: (x[1], x[0]))],
                                        "place": evenements.PLACE_CORBEAUX, "vagues_max": evenements.VAGUES_ENGINS_MAX,
                                        "engins_defaut": evenements.ENGINS_CORBEAUX_DEFAUT,
                                        "logo": _image("evenements", "corbeaux")}},
            "montee": {"niveaux_max": niveaux_max_montee(), "niveau_vise": montee.NIVEAU_VISE, "niveau_max": montee.NIVEAU_MAX_SAISIE,
                       "niveaux_max_mondes": {str(k): v for k, v in montee.NIVEAUX_MAX.items()},
                       "passes": [[c, montee.NOMS_PASSES[c]] for c in montee.PASSES]},
            "materiaux": catalogue_materiaux(),
            "recrutement": dict(catalogue_recrutement(), avant_postes=(connus or {}).get("avant_postes"), fetes=liste_fetes()),
            "chateaux": connus,
            "prix_porte_max": defense.PRIX_PORTE_MAX, "prix_portes": list(defense.PRIX_PORTES),
            "engins": [{"id": w, "nom": achats.NOMS_ENGINS[w], "prix": prix[w],
                        "image": "images/engins/%d.png" % w if os.path.exists(os.path.join(DOSSIER_IMAGES, "engins", "%d.png" % w)) else None}
                       for w in achats.ENGINS],
            "seuil_min": achats.SEUIL_MIN, "pieces_max": achats.PIECES_MAX, "part_budget": achats.PART_BUDGET,
            "pseudo": tout.get("pseudo"), "comptes": comptes.pour_interface(), "bot": etat_bot(), "sessions": sessions.pour_interface(etat_perime=ETAT_PERIME),
            "bilan": bilan.resume(os.path.join(tours.DOSSIER_CAPTURES, bilan.NOM), str(tout.get("pseudo") or "")),
            "modules": [{"nom": m.LANCEUR_NOM, "priorite": getattr(m, "LANCEUR_PRIORITE", bot.PRIORITE_DEFAUT),
                         "incompatibles": list(getattr(m, "LANCEUR_INCOMPATIBLES", ()))} for m in bot.a_choisir()],
            "royaumes": {str(k): v for k, v in tours.ROYAUMES.items()}, "soldat_tours": tours.ID_SOLDAT,
            "reserve_max_secondes": forteresses.RESERVE_MAX_SECONDES, "compte": coffre.etat(), "version": VERSION,
            "serveurs": serveurs.pour_interface(), "serveur_defaut": serveurs.DEFAUT.id,
            "unites_tours": [_unite(u) for u in tours.UNITES_TOURS], "unites_rapides": [_unite(u) for u in tours.UNITES_RAPIDES],
            "nb_soldats_max": tours.NB_SOLDATS_MAX}


def _unite(u):
    """Soldat de tours.UNITES_TOURS ou UNITES_RAPIDES pour la page."""
    return {"id": u[0], "nom": NOMS_UNITES.get(u[0], u[1]), "type": u[2].replace("corps a corps", "corps à corps"), "vitesse": u[3], "attaque": u[4],
            "niveaux": len(tours.niveaux_unite(u[0])) - 1 if u[0] in tours.NIVEAUX_UNITES else None, "image": _image("unites", u[0])}


# ============================================================================== enregistrement des reglages
def enregistrer(rubrique, data):
    with _verrou:
        tout = tours.lire_config()
        tout = tout if isinstance(tout, dict) else {}
        if rubrique == "tours":
            cfg = normaliser_tours(data, tout.get("tours"))
            avant = tours.chateaux_module(tout.get("tours"), {}).get("0")
            if (cfg["chateaux"].get("0") or "principal") != (avant or "principal"):
                for r, c in figer_departs(tout).items():
                    tours.memoriser_config(c, rubrique=r)
        elif rubrique == "forteresses":
            autres = (tout.get("tours") or {}).get("commandants") if isinstance(tout.get("tours"), dict) else []
            cfg = normaliser_forteresses(data, tout.get(forteresses.RUBRIQUE), autres if isinstance(autres, list) else [])
        elif rubrique == "lanceur":
            cfg = normaliser_lanceur(data, tout.get(bot.RUBRIQUE))
        elif rubrique == "achats":
            cfg = normaliser_achats(data, tout.get(achats.RUBRIQUE))
        elif rubrique == "defense":
            cfg = normaliser_defense(data, tout.get(defense.RUBRIQUE))
        elif rubrique == "transferts":
            cfg = normaliser_transferts(data, tout.get(transferts.RUBRIQUE))
        elif rubrique == "recrutement":
            cfg = normaliser_recrutement(data, tout.get(recrutement.RUBRIQUE))
        elif rubrique == "materiaux":
            cfg = normaliser_materiaux(data, tout.get(materiaux.RUBRIQUE))
        elif rubrique == "montee":
            cfg = normaliser_montee(data, tout.get(montee.RUBRIQUE))
        elif rubrique == "evenements":
            cfg = normaliser_evenements(data, tout.get(evenements.RUBRIQUE))
        elif rubrique == "berimond":
            cfg = normaliser_berimond(data, tout.get(berimond.RUBRIQUE))
        elif rubrique == "iles":
            cfg = normaliser_iles(data, tout.get(iles.RUBRIQUE))
        elif rubrique == "daimyo":
            cfg = normaliser_daimyo(data, tout.get(daimyo.RUBRIQUE))
        elif rubrique == "difficultes":
            cfg = normaliser_difficultes(data, tout.get(difficulte.RUBRIQUE))
        else:
            raise ErreurSaisie(["Rubrique inconnue."])
        tours.memoriser_config(cfg, rubrique={"forteresses": forteresses.RUBRIQUE, "lanceur": bot.RUBRIQUE}.get(rubrique, rubrique))
        return {"ok": True, "config": cfg, **({"page": page_berimond(cfg)} if rubrique == "berimond" else {"page": page_iles(cfg)} if rubrique == "iles"
                                                else {"page": page_daimyo(cfg, tout.get("pseudo"))} if rubrique == "daimyo" else {})}


# ============================================================================== serveur HTTP
class Gestionnaire(BaseHTTPRequestHandler):
    server_version = "GGEBot"

    def log_message(self, *a):
        pass

    def _hote_ok(self):
        hote = (self.headers.get("Host") or "").split(":")[0]
        return hote in ("127.0.0.1", "localhost")

    def _json(self, code, obj):
        corps = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        if not self._hote_ok():
            return self._json(403, {"erreurs": ["Accès refusé."]})
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(PAGE, "rb") as f:
                corps = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            return self.wfile.write(corps)
        if u.path.startswith("/images/"):
            nom = u.path[len("/images/"):]
            chemin = os.path.normpath(os.path.join(DOSSIER_IMAGES, nom))
            if not chemin.startswith(DOSSIER_IMAGES + os.sep) or not chemin.endswith((".png", ".webp")) or not os.path.isfile(chemin):
                return self._json(404, {"erreurs": ["Image inconnue."]})
            with open(chemin, "rb") as f:
                corps = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/webp" if chemin.endswith(".webp") else "image/png")
            self.send_header("Cache-Control", "max-age=3600")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            return self.wfile.write(corps)
        if u.path == "/api/qui":
            return self._json(200, comptes.moi(VERSION))
        if u.path == "/api/etat":
            return self._json(200, tout_etat())
        if u.path == "/api/chateaux":
            return self._json(200, chateaux_en_direct())
        if u.path == "/api/roue":
            q = parse_qs(u.query)                                 # ?lots=1 : cases et chances ; ?historique=1 : tous les tours
            return self._json(200, roue.tous_les_lots() if "lots" in q else (roue_historique() or {"tours": 0}) if "historique" in q else roue_en_direct())
        if u.path == "/api/maj":
            return self._json(200, etat_maj(forcer=parse_qs(u.query).get("forcer") == ["1"]))
        if u.path == "/api/carte-forteresses":
            return self._json(200, cartes_forteresses())
        if u.path == "/api/journal":
            q = parse_qs(u.query)
            source = (q.get("source") or ["bot"])[0]
            if source not in JOURNAUX:
                return self._json(400, {"erreurs": ["Journal inconnu."]})
            try:
                pos = int((q.get("pos") or ["-1"])[0])
            except ValueError:
                pos = -1
            filtre = (q.get("filtre") or [""])[0]
            if filtre and not re.fullmatch(r"problemes|[A-Z]{3,12}", filtre):
                return self._json(400, {"erreurs": ["Filtre inconnu."]})
            pos, lignes = lire_journal(source, pos, filtre=filtre)
            return self._json(200, {"pos": pos, "lignes": lignes, "bot": etat_bot()})
        self._json(404, {"erreurs": ["Page inconnue."]})

    def do_POST(self):
        if not self._hote_ok() or self.headers.get("X-GGE-Bot") != "1":
            return self._json(403, {"erreurs": ["Accès refusé."]})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(min(n, 1000000)) or b"{}") if n else {}
            if not isinstance(data, dict):
                raise ErreurSaisie(["Données invalides."])
            chemin = urlparse(self.path).path
            if chemin.startswith("/api/config/"):
                return self._json(200, enregistrer(chemin.rsplit("/", 1)[1], data))
            if chemin == "/api/demarrer":
                tout = tours.lire_config()
                lanceur = normaliser_lanceur(data, (tout or {}).get(bot.RUBRIQUE) if isinstance(tout, dict) else None)
                enregistrer("lanceur", data)
                return self._json(200, demarrer_bot(lanceur))
            if chemin == "/api/arreter":
                return self._json(200, arreter_bot())
            if chemin == "/api/compte":
                mdp = data.get("mdp")
                if mdp is not None and not isinstance(mdp, str):
                    raise ErreurSaisie(["Mot de passe invalide."])
                try:
                    e = coffre.enregistrer(data.get("pseudo"), mdp or None, serveur=data.get("serveur"))
                except coffre.ErreurCoffre as ex:
                    raise ErreurSaisie([str(ex)])
                import connexion_bot
                connexion_bot.memoriser_pseudo(e["pseudo"])
                if etat_bot().get("etat") == "arrete":         # sinon : au prochain lancement du bot (session.py)
                    try:
                        serveurs.ranger()
                    except serveurs.ErreurServeur:
                        pass                                   # refait, et dit, au lancement du bot
                return self._json(200, {"ok": True, "compte": e})
            if chemin == "/api/roue":
                return self._json(200, commander_roue(data))
            if chemin == "/api/compte/effacer":
                return self._json(200, {"ok": True, "compte": coffre.effacer_mdp()})
            if chemin == "/api/sessions/supprimer":
                if not isinstance(data.get("id"), str) or not sessions.supprimer(data["id"]):
                    raise ErreurSaisie(["Session introuvable."])
                return self._json(200, {"ok": True, "sessions": sessions.pour_interface(etat_perime=ETAT_PERIME)})
            if chemin == "/api/comptes/quitter" and comptes.ACTIF and comptes.NUMERO != 1:
                self._json(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return None
            if chemin.startswith("/api/comptes/"):
                return self._json(200, commander_comptes(chemin.rsplit("/", 1)[1], data))
            if chemin == "/api/maj/installer":
                return self._json(200, installer_maj())
            self._json(404, {"erreurs": ["Action inconnue."]})
        except ErreurSaisie as e:
            self._json(400, {"erreurs": e.erreurs})
        except (ValueError, OSError) as e:
            self._json(400, {"erreurs": [tours.texte_ecriture_refusee(e) or str(e)]})


class Serveur(ThreadingHTTPServer):
    """02/01 : sous Windows, deux programmes pouvaient ouvrir la meme page sans erreur : on tombait sur l'un ou sur l'autre."""
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def deja_ouverte(port):
    """Texte a afficher si la page est deja prise, sinon None."""
    q = comptes.qui(port)
    if q is None:
        return None
    if comptes.est_la(q, comptes.NUMERO) and q.get("version") == VERSION:
        return "L'interface est deja ouverte : je remontre sa page. Tu peux fermer cette fenetre."
    if comptes.est_la(q, comptes.NUMERO):
        return "L'interface est deja ouverte avec l'ancienne version : ferme l'autre fenetre noire, puis relance."
    return ("Le bot est deja ouvert depuis un autre dossier (ou un autre programme utilise le port %d).\nPour plusieurs comptes, un seul dossier "
            "suffit : bouton \"Ajouter un compte\" dans le tableau de bord. Sinon, ferme l'autre fenetre noire, puis relance." % port)


def lancer_serveur(port=PORT, ouvrir=True):
    url = "http://127.0.0.1:%d/" % port
    texte = deja_ouverte(port)
    if texte:
        print(texte)
        if ouvrir and "je remontre" in texte:
            webbrowser.open(url)
        return
    if comptes.NUMERO == 1:
        comptes.PAGE_BASE = port
    serveur = Serveur(("127.0.0.1", port), Gestionnaire)
    comptes.suivre_parent()
    print("PAGE DU COMPTE %d : %s" % (comptes.NUMERO, url) if comptes.NUMERO != 1 else "INTERFACE DU BOT : %s  (Ctrl+C dans cette fenetre = fermer l'interface ; le bot, lui, continue)" % url, flush=True)
    probleme = tours.test_ecriture()                 # 18/12 : Windows peut bloquer l'ecriture (Documents / OneDrive)
    if probleme:
        print(probleme)
    if ouvrir:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("Interface fermee.")
    finally:
        serveur.server_close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Interface graphique locale du bot.")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--sans-navigateur", action="store_true", help="ne pas ouvrir le navigateur")
    a = p.parse_args()
    lancer_serveur(a.port, not a.sans_navigateur)
