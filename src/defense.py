#!/usr/bin/env python3
"""
defense.py : module DEFENSE - quand un de tes chateaux est attaque, ses soldats partent se mettre a l'abri en soutien chez le
membre de l'alliance EN PROTECTION le plus proche (sur le meme monde), puis reviennent une fois l'attaque passee.

Reglages (interface, page Defense ; config.json rubrique "defense") :
  - seuil : a partir de combien de soldats dans l'attaque (estimation du jeu quand l'attaque apparait) le bot reagit ;
  - engins / seuil_engins / condition_engins (06/12) : tenir compte aussi des engins de l'attaque : le bot reagit a partir de
    `seuil` soldats OU de `seuil_engins` engins ("ou"), ou seulement s'il y a les deux a la fois ("et"). Le jeu ne donne le
    nombre d'engins que quand il connait le detail de l'attaque (FA / GA dans gam, sinon seulement une estimation GS de sa
    taille) : tant qu'il ne le donne pas, le bot decide sur les soldats seulement (comme sans l'option) ; des que le detail
    arrive, il applique la condition. Une attaque deja defendue le reste (les soldats sont peut-etre deja partis) ;
  - porte : option de secours payee en rubis - ouvrir la porte du chateau (les soldats ne sont pas tues) si l'attaque arrive
    dans moins de `secondes_porte` secondes (defaut 30) et que les soldats n'ont pas pu partir ;
  - commandants_royaumes (20/12 : un ou plusieurs) : pour chaque royaume ("0" a "3") et chaque avant-poste du vert ("ap1" a
    "ap3", sinon ceux du vert), les commandants qui emmenent les soldats en cas d'attaque, dans l'ordre. Voir "commandants" ;
  - reprise / reprise_secondes (04/12) : quand le joueur joue dans la fenetre du jeu (pause du lanceur), le module attend
    comme les autres (le joueur defend lui-meme, ou envoie ses soldats) ; mais une attaque qui APPARAIT pendant ce temps et
    arrive dans moins de `reprise_secondes` (defaut 60) est defendue par le bot : il reprend la main pour ce chateau
    (soldats a l'abri, porte si l'option est cochee et que l'envoi n'a pas pu se faire), le reste attend la fin de la pause.
Fonctionnement :
  - le jeu annonce chaque attaque qui part vers un de tes chateaux (message gam : chateau vise, attaquant, duree du trajet,
    nombre de soldats estime, ou le detail soldats / engins quand le jeu le connait). Le bot decide a l'apparition de
    l'attaque, et revoit sa decision quand le jeu precise l'attaque en approchant (06/12 : une attaque pas defendue qui devient
    assez grosse l'est alors ; jamais l'inverse) ;
  - seuls les soldats du chateau attaque partent (pas les engins/outils) ; plusieurs mondes attaques = chacun envoie les siens ;
  - pendant l'attaque, les autres modules (tours, forteresses, achats) sont en pause sur ce monde seulement ; ils reprennent
    quand l'attaque est passee et les soldats rentres ;
  - les soldats sont rappeles des que la derniere attaque sur le chateau est arrivee. Securite : la duree de stationnement
    demandee au jeu ne depasse pas l'heure d'arrivee de l'attaque + 10 min (arrondi a l'heure), ils rentrent seuls sinon.
  - armees du bot (tours, forteresses) qui rentrent dans le chateau attaque avant l'attaque (14/11) :
      * envoi principal : le bot attend le retour de la derniere armee qui rentre au moins 2 min avant l'attaque, puis
        envoie tous les soldats d'un coup (au plus tard 2 min avant l'attaque) ;
      * rattrapage : les armees qui rentrent ensuite, jusqu'a 30 s avant l'attaque, repartent ensemble apres le retour de
        la derniere d'entre elles ;
      * dans les 30 dernieres secondes : chaque armee qui rentre repart aussitot, une par une, avec son commandant.
    Porte (option) : seulement si un envoi echoue (commandant, refus du jeu), jamais pendant l'attente d'un retour.
  - commandants (20/12, les memes regles pour une attaque et pour le canto programme) : ceux choisis pour le chateau d'abord,
    avec les soldats les plus nombreux (10 types chacun) ; s'il reste des soldats, ceux qu'aucun module n'utilise, puis ceux du
    module tours, puis ceux des autres modules. Aucun des commandants choisis n'est la : attendu s'il rentre au moins 2 min
    avant l'attaque (canto : attendu aussi longtemps qu'il faut), sinon les soldats partent tout de suite avec un autre.
  - contre les joueurs qui cherchent a contourner la defense (21/12) :
      * soldats rappeles qui rentrent juste avant une nouvelle attaque : renvoyes s'il y a le temps, sinon porte ;
      * attaque vue a moins de 15 s (ou de `secondes_porte` si c'est moins) : porte tout de suite, sans essayer d'envoyer ;
      * plusieurs chateaux attaques : le plus presse d'abord, et les portes urgentes entre deux envois ;
      * abri : un membre dont la protection dure assez longtemps, meme un peu plus loin ;
      * soldats rentres seuls (fin du stationnement) pendant de nouvelles attaques : renvoyes, sinon porte ;
      * attente_rappel : secondes d'attente apres l'attaque avant le rappel, monde par monde ({"0": 180}, 20 par defaut) ;
      * porte_max_jour : nombre de portes ouvertes par jour et par chateau, a ne pas depasser (choisi par le joueur). Absent
        (reglages d'avant le 21/12) : une porte a plus de PRIX_PORTE_MAX rubis est refusee, comme avant ;
      * porte_max_semaine (27/12) : le bot n'ouvre plus la porte d'un chateau apres ce nombre d'ouvertures dans la semaine (celles
        faites a la main comptent : compteur OGC du jeu, remis a zero le lundi, comme le prix). Prix et rubis verifies avant de payer.
Messages du jeu (capture du 08/11) : gam (attaque annoncee), gdi/ain (joueurs, alliance, temps de protection RPT),
sdi (infos de soutien : soldats du chateau, commandants ; apres jca du chateau attaque, car sdi se lit dans le monde du
dernier chateau ouvert), cds (envoi du soutien), mcm (rappel), mos (porte, 2 temps : prix
annonce puis confirmation). Armees du bot : cra (armee partie : AAM.M, SA = chateau de depart, TT = trajet aller,
AAM.UM.L.ID = commandant), cat (armee sur la cible, retour : A.M avec D = 1, TA = chateau ou elle rentre, TT = duree du
retour), mrm (mouvement termine : l'armee est rentree).
"""
import asyncio
import datetime
import json
import math
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import combat  # noqa: E402
import tours   # noqa: E402
from tours import ArretModule, ROYAUMES, duree  # noqa: E402

T = tours.T
RUBRIQUE = "defense"
SEUIL_MAX = 10000000
SECONDES_PORTE = 30
PRIX_PORTE_MAX = 2000               # rubis : sans porte_max_jour (reglages d'avant le 21/12), porte refusee au-dela
PORTES_JOUR_MAX = 50                # porte_max_jour : au plus
PORTE_DIRECTE = 15                  # attaque a moins de 15 s et soldats encore la : porte sans essayer de les envoyer (avant :
                                    # un envoi rapide est essaye, il prend 1 a 2 s quand le jeu repond bien, et il est gratuit)
PORTES_PRIX_CAP = 9                 # a partir de la 9e ouverture de la semaine, le prix n'augmente plus (OPEN_GATE_COUNT_CAP du jeu)


def prix_porte(n):
    """Rubis de la n-ieme porte de la semaine (6 h) d'un chateau, sans remise (code du jeu : PlayerConst.getOpenGateCosts)."""
    n = max(1, min(PORTES_PRIX_CAP, n))
    return 10 * int(450 * n ** (1.1 + n / 10) / 10 + 0.5)


PRIX_PORTES = tuple(prix_porte(n) for n in range(1, PORTES_PRIX_CAP + 1))   # 450, 1110, 2090, 3600, 5910...
MARGE_RAPPEL = 20                   # secondes apres l'arrivee de la derniere attaque avant de rappeler les soldats (au moins)
RAPPEL_MAX = 3600                   # attente_rappel : au plus
PORTE_PLUSIEURS = 5                 # 5 s de plus par autre chateau presse (le jeu ne traite qu'une demande a la fois)
MARGE_RETOUR = 5                    # soldats rappeles qui rentrent jusqu'a 5 s apres l'attaque : comptes comme rentres avant
MARGE_PROTECTION = 3600             # l'abri doit rester protege encore 1 h apres le rappel prevu
ALLIANCE_FRAICHE = 60               # attaque a plus d'1 min : liste de l'alliance relue si elle a plus d'1 min
VERIF_SOLDATS = 20                  # pendant une attaque : soldats du chateau reverifies (retours, nouvelles recrues)
ALLIANCE_VALIDE = 600               # liste de l'alliance relue toutes les 10 min au plus
PAUSE_CALME = 3                     # secondes entre deux passages sans attaque
PAUSE_ATTAQUE = 1
TYPE_SOUTIEN = 1                    # ... 1 = soldats en soutien (aller, puis sur place)
TYPE_ATTAQUE = 0                    # champ T d'un mouvement : 0 = attaque (une attaque du Khan a le type 20 : jamais traitee ici)
ATTAQUANT_KHAN = -801               # attaquant d'une attaque du Khan (camp du Khan, zone 35) : ignoree aussi par securite
ZONE_KHAN = 35
KHAN_AVANT = 3                      # module Khan : on attend l'arrivee d'une attaque du Khan qui precede l'attaque du joueur
TYPES_PAR_COMMANDANT = 10           # un envoi de soutien prend au plus 10 types de soldats (pas de limite de nombre)
MIN_PAR_TYPE = 100                  # defaut : un type de soldat a moins de 100 n'est pas envoye
ATTENTE_RETOURS = 120               # envoi principal : on attend les armees qui rentrent au moins 2 min avant l'attaque
FENETRE_FINALE = 30                 # ensuite : retours groupes jusqu'a 30 s avant l'attaque, puis une armee a la fois
DELAI_ARRIVEE = 2                   # secondes apres le retour d'une armee avant de relire le chateau (soldats bien rentres)
RETOUR_ESTIME = 0.5                 # armee partie (cra) : retour estime = arrivee sur la cible + 50 % du trajet aller
                                    # (le retour reel, souvent 3 fois plus court, est donne par le message cat)
REESSAI_PROCHE = 3                  # a moins d'1 min de l'attaque : envoi rate reessaye toutes les 3 s (20 s sinon)
REPRISE_SECONDES = 60               # 04/12 : le joueur joue ; une attaque qui apparait a moins de 60 s est defendue par le bot
REPRISE_MIN, REPRISE_MAX = 10, 600
SEUIL_ENGINS = 50                   # 06/12 : defaut du nombre d'engins de l'attaque (option engins)
CONDITIONS_ENGINS = ("ou", "et")
# 26/12 : revue complete de la mise a l'abri
MOUVEMENTS_TOUS_LES = 120           # liste de tous les mouvements redemandee au jeu (gam) : une attaque jamais ratee longtemps
MOUVEMENTS_VITE = 10                # ... quand il manque quelque chose (lancement, envoi reste sans reponse)
MOUVEMENTS_ATTENTE = 60             # relance : rappel des soldats d'avant seulement quand la liste est lue (1 min au plus)
CDS_MUET = 600                      # envoi sans reponse du jeu : reconnu s'il est confirme dans les 10 min
RAPPEL_ESSAIS = 6                   # rappel refuse ou sans reponse : nouveaux essais avant d'abandonner
RAPPEL_PAUSE = 10                   # secondes entre deux essais de rappel
CODE_MOUVEMENT_INCONNU = 108        # UNKNOWN_MOVEMENT : ces soldats sont deja rentres
CIBLE_REFUSEE = 600                 # membre protege refuse par le jeu : un autre pendant 10 min
CIBLES_ESSAIS = 3                   # membres proteges essayes a la suite
DERNIER_RECOURS = 5                 # aucun commandant libre d'apres le bot : ceux que le jeu accepterait peut-etre (retours estimes)
# secours (26/12) : pas de membre protege -> allie le plus proche pas attaque ; pas de commandant libre -> commandant VIP gratuit
MENACE_MARGE = 20                   # allie attaque : soldats rappeles au plus tard 20 s avant l'arrivee de l'attaque chez lui
MENACE_SOUVENIR = 600               # un allie attaque il y a moins de 10 min n'est pas choisi
MOUVEMENTS_FRAIS = 20               # liste des mouvements relue si elle a plus de 20 s avant de choisir un allie pas protege
LID_VIP = -14                       # commandant VIP (code du jeu : COMMANDER_PREMIUM) ; numero 0 pour le bot
COUPER_PROCHE, COUPER_SECONDES, COUPER_LOIN = 120, 10, 60     # voir ModuleDefense.a_couper
# attaques d'armees d'autres types (code du jeu) : pas des attaques normales de joueur, seulement ecrites dans le journal
AUTRES_ATTAQUES = (5, 11, 17, 18, 19, 21, 30, 31, 32, 33, 34)


# ---------------------------------------------------------------------- canto programme (10/12, option "canto")
# Tous les jours a une heure choisie, pendant 1 a 12 h : les soldats des chateaux choisis (chateau principal de chaque
# royaume coche, avant-postes coches) partent a l'abri comme pour une attaque (chez le membre de l'alliance en protection le
# plus proche), apres le retour des armees en route ; rappeles a la fin. Pendant ce temps, les modules qui envoient des
# soldats dans ces mondes (tours, forteresses, evenements, Tours lev max, Khan) sont en pause ; recrutement, achats,
# materiaux et transferts continuent (les soldats recrutes pendant le canto restent au chateau).
# 20/12 : chaque chateau a ses propres horaires, un ou deux par jour, chacun avec sa duree (8 h et 20 h pendant 12 h = 24 h
# sur 24) : "canto": {"actif", "en_retard", "chateaux": {"0": [{"heure": "08:00", "duree": 12}, ...], "3": [...], "ap1": [...]}}
# ("0" a "3" : chateau principal du royaume ; "ap1" a "ap3" : avant-postes du vert). "commandants": {"0": 2, ...} : celui qui
# emmene les soldats les plus nombreux de ce chateau pour le canto (facultatif ; un ou plusieurs, [2, 3], jamais le meme pour
# deux chateaux).
CANTO_DUREE_MAX = 12
RELAIS_MARGE = ATTENTE_RETOURS + 180   # relais entre deux horaires : temps garde avant une vraie attaque, retour compris
COMMANDANT_ABSENT = 120              # commandant du canto deja parti d'apres le jeu (code 218) : redemande toutes les 2 min
CANTO_GRACE = 120                   # bot lance jusqu'a 2 min apres l'heure : pas "en retard"
FICHIER_CANTO = os.path.join(tours.DOSSIER_CAPTURES, "etat_canto.json")   # canto en cours (reprise apres une relance)
FICHIER_PORTES = os.path.join(tours.DOSSIER_CAPTURES, "etat_portes.json")   # portes ouvertes par le bot (limite par jour)
RELANCE = "GGE_RELANCE"             # 31/12 : variable posee par le serveur quand il relance lui-meme un bot (mise a jour) : pas un lancement
LANCE_A = None                      # premier demarrage du module dans ce programme : une relance apres une coupure (meme
                                    # programme) n'est pas un "bot lance apres l'heure"
TYPES_PRINCIPAUX = (1, 12)
TYPE_AVANT_POSTE = 4
AVANT_POSTES = (1, 2, 3)


def canto_cfg(cfg):
    c = cfg.get("canto")
    return c if isinstance(c, dict) and c.get("actif") is True else None


def heure_canto(c):
    """"08:00" -> (8, 0), ou None."""
    h = c.get("heure") if isinstance(c, dict) else None
    try:
        hh, mm = str(h).split(":")
        hh, mm = int(hh), int(mm)
        return (hh, mm) if 0 <= hh <= 23 and 0 <= mm <= 59 and len(str(h)) == 5 else None
    except (ValueError, TypeError):
        return None


def cles_canto():
    return [str(k) for k in sorted(ROYAUMES)] + ["ap%d" % n for n in AVANT_POSTES]


def liste_commandants(v):
    """Commandants choisis pour un chateau : [2, 3], ou un seul numero (reglages d'avant le 20/12)."""
    return list(v) if isinstance(v, list) else [v] if isinstance(v, int) and not isinstance(v, bool) else []


def commandants_valides(d, maxi):
    """{chateau: numero ou [numeros]} : chateaux connus, numeros de 1 a maxi, jamais deux fois le meme pour un chateau."""
    if not isinstance(d, dict):
        return False
    for cle, v in d.items():
        l = liste_commandants(v)
        if (cle not in cles_canto() or not isinstance(v, (int, list)) or isinstance(v, bool)
                or not all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= maxi for n in l) or len(set(l)) < len(l)):
            return False
    return True


def commandants_attaque(cfg, cle):
    """Commandants choisis pour ce chateau en cas d'attaque, dans l'ordre. Avant-poste sans choix : ceux du vert."""
    cr = cfg.get("commandants_royaumes") or {}
    return liste_commandants(cr.get(cle)) or (liste_commandants(cr.get("0")) if cle.startswith("ap") else [])


def texte_commandants(d):
    """{"0": [2, 3], "ap1": 7} -> "vert 2;3, avant-poste 1 7"."""
    return ", ".join("%s %s" % (nom_cle(x), ";".join(map(str, liste_commandants(d[x])))) for x in cles_canto() if liste_commandants(d.get(x)))


def horaires_canto(c):
    """{chateau: [{"heure", "duree"}, ...]}. Lit aussi les reglages d'avant le 20/12 : un ou deux horaires ("second"), chacun avec
    ses royaumes et ses avant-postes."""
    if isinstance(c.get("chateaux"), dict):
        return c["chateaux"]
    res = {}
    for k in (c, c.get("second")):
        if isinstance(k, dict) and heure_canto(k) is not None:
            for cle in [str(x) for x in k.get("royaumes") or []] + ["ap%s" % n for n in k.get("avant_postes") or []]:
                l = res.setdefault(cle, [])
                if all(x["heure"] != k["heure"] for x in l):
                    l.append({"heure": k["heure"], "duree": k.get("duree", CANTO_DUREE_MAX)})
    return res


def creneaux(c):
    """Horaires regroupes : [{"heure", "duree", "chateaux": [...]}], les chateaux qui partent ensemble pour la meme duree."""
    res = {}
    h = horaires_canto(c)
    for cle in cles_canto():
        for k in h.get(cle, []):
            res.setdefault((k["heure"], k["duree"]), []).append(cle)
    return [{"heure": x[0], "duree": x[1], "chateaux": l} for x, l in sorted(res.items())]


def canto_valide(c):
    if c is None:
        return True
    if not isinstance(c, dict) or not isinstance(c.get("actif", False), bool) or not isinstance(c.get("en_retard", False), bool):
        return False
    try:
        h = horaires_canto(c)
    except TypeError:
        return False
    for cle, l in h.items():
        if cle not in cles_canto() or not isinstance(l, list) or not 1 <= len(l) <= 2:
            return False
        for k in l:
            d = k.get("duree") if isinstance(k, dict) else None
            if not (isinstance(d, int) and not isinstance(d, bool) and 1 <= d <= CANTO_DUREE_MAX) or heure_canto(k) is None:
                return False
        if len({k["heure"] for k in l}) < len(l):
            return False
    co = c.get("commandants", {})
    if not commandants_valides(co, tours.NB_COMMANDANTS_MAX):
        return False
    tous = [p for v in co.values() for p in liste_commandants(v)]
    if len(set(tous)) < len(tous):                      # canto : chaque chateau a ses commandants a lui
        return False
    return not c.get("actif") or bool(h)


def debut_jour(t, h, m, jours=0):
    j = datetime.datetime.fromtimestamp(t).date() + datetime.timedelta(days=jours)
    return datetime.datetime(j.year, j.month, j.day, h, m).timestamp()


def fenetre_canto(c, t):
    """(debut, fin) du canto en cours a l'instant t (heure locale du PC), ou None."""
    hm = heure_canto(c)
    if hm is None:
        return None
    for jours in (0, -1):                               # celui d'aujourd'hui, ou celui d'hier qui passe minuit
        debut = debut_jour(t, hm[0], hm[1], jours)
        fin = debut + c.get("duree", CANTO_DUREE_MAX) * 3600
        if debut <= t < fin:
            return debut, fin
    return None


def prochain_canto(liste, t):
    """Debut du prochain canto parmi ces horaires."""
    res = []
    for k in liste:
        h, m = heure_canto(k)
        d = debut_jour(t, h, m)
        res.append(d if d > t else debut_jour(t, h, m, 1))
    return min(res)


def nom_cle(cle):
    return "avant-poste %s" % cle[2:] if cle.startswith("ap") else nom_monde(int(cle))


def texte_creneau(k, lieux=None):
    return "%s pendant %d h (%s)" % (k["heure"], k["duree"], lieux or ", ".join(nom_cle(x) for x in k["chateaux"]))


def id_canto(cle, chateaux):
    """Chateau du compte pour "0" a "3" (chateau principal du royaume) ou "ap1" a "ap3" (avant-postes du vert, numerotes comme
    dans la page Recrutement : par ordre de creation), ou None."""
    liste = list(chateaux)
    if cle.startswith("ap"):
        aps = sorted((x for x in liste if x["kid"] == 0 and x.get("type") == TYPE_AVANT_POSTE), key=lambda x: x["id"])
        p = aps[int(cle[2:]) - 1:int(cle[2:])]
    else:
        du = [x for x in liste if x["kid"] == int(cle)]
        p = [x for x in du if x.get("type") in TYPES_PRINCIPAUX] or du
    return p[0]["id"] if p else None


def chateaux_canto(k, chateaux):
    """Chateaux d'un horaire presents sur le compte."""
    res = []
    for cle in k["chateaux"]:
        cid = id_canto(cle, chateaux)
        if cid is not None and cid not in res:
            res.append(cid)
    return res


def hm(t):
    return time.strftime("%H:%M", time.localtime(t))


def engins_actifs(cfg):
    """06/12 : la condition sur les engins de l'attaque est-elle cochee ?"""
    return cfg.get("engins") is True


def seuil_engins(cfg):
    v = cfg.get("seuil_engins", SEUIL_ENGINS)
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= SEUIL_MAX else SEUIL_ENGINS


def condition_engins(cfg):
    return "et" if cfg.get("condition_engins") == "et" else "ou"


def composition(armee, soldats):
    """06/12 : detail d'une attaque donne par le jeu (FA ou GA d'un mouvement gam : {"L", "M", "R" : [[objet, nombre], ...],
    "RW" : vague de la cour}) -> (soldats, engins), ou None si le jeu ne l'a pas donne. Engin = tout ce qui n'est pas un soldat
    (unite de corps a corps ou a distance de items.json)."""
    if not isinstance(armee, dict) or not any(k in armee for k in ("L", "M", "R")):
        return None
    nb_s = nb_e = 0
    for cle in ("L", "M", "R", "RW"):
        for x in armee.get(cle) or []:
            if (isinstance(x, list) and len(x) >= 2 and isinstance(x[0], int) and isinstance(x[1], int)
                    and not isinstance(x[1], bool) and x[1] > 0):
                if x[0] in soldats:
                    nb_s += x[1]
                else:
                    nb_e += x[1]
    return nb_s, nb_e


def decision(cfg, gs, compo):
    """06/12 : l'attaque doit-elle etre defendue ? gs = estimation du jeu (ou None), compo = (soldats, engins) ou None.
    Rien de connu : oui (par securite, comme avant). Engins pas connus (ou option pas cochee) : sur les soldats seulement."""
    nb_s, nb_e = compo if compo is not None else (gs, None)
    if nb_s is None:
        return True
    ok_s = nb_s >= cfg["seuil"]
    if not engins_actifs(cfg) or nb_e is None:
        return ok_s
    ok_e = nb_e >= seuil_engins(cfg)
    return (ok_s or ok_e) if condition_engins(cfg) == "ou" else (ok_s and ok_e)


def texte_taille(cfg, gs, compo):
    """Taille de l'attaque pour la console."""
    if compo is not None:
        return "%d soldat(s) et %d engin(s)" % compo
    return "%s soldat(s) estime(s)%s" % (gs if gs is not None else "?",
                                         " (engins pas encore connus)" if engins_actifs(cfg) else "")


def texte_pas_defendue(cfg, compo):
    if engins_actifs(cfg) and compo is not None:
        if condition_engins(cfg) == "et":
            return "Pas %d soldats et %d engins a la fois : rien a faire." % (cfg["seuil"], seuil_engins(cfg))
        return "Moins de %d soldats et moins de %d engins : rien a faire." % (cfg["seuil"], seuil_engins(cfg))
    return "Moins de %d soldats : rien a faire." % cfg["seuil"]


def reprise_active(cfg):
    """Reprendre la main pendant que le joueur joue, pour une attaque qui apparait au dernier moment (oui par defaut)."""
    return cfg.get("reprise", True) is not False


def reprise_secondes(cfg):
    v = cfg.get("reprise_secondes", REPRISE_SECONDES)
    return v if isinstance(v, int) and not isinstance(v, bool) and REPRISE_MIN <= v <= REPRISE_MAX else REPRISE_SECONDES


def attente_rappel(cfg, kid):
    """21/12 : secondes d'attente apres l'attaque avant de rappeler les soldats de ce monde."""
    v = (cfg.get("attente_rappel") or {}).get(str(kid), MARGE_RAPPEL)
    return v if isinstance(v, int) and not isinstance(v, bool) and MARGE_RAPPEL <= v <= RAPPEL_MAX else MARGE_RAPPEL


def attentes_valides(d):
    return isinstance(d, dict) and all(k in ("0", "1", "2", "3") and isinstance(v, int) and not isinstance(v, bool)
                                       and MARGE_RAPPEL <= v <= RAPPEL_MAX for k, v in d.items())


def porte_max_jour_valide(v):
    return v is None or isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= PORTES_JOUR_MAX


def limites_portes(cfg):
    """Texte des limites de portes choisies ("" : aucune)."""
    return " et ".join("%d par %s" % (cfg[k], nom) for k, nom in (("porte_max_semaine", "semaine"), ("porte_max_jour", "jour"))
                       if cfg.get(k))


def semaine(t):
    """Semaine de l'instant t : elle commence le lundi (le jeu remet ce jour-la le compteur et le prix des portes a zero)."""
    return tuple(datetime.datetime.fromtimestamp(t).isocalendar()[:2])


def retour_rappel(d):
    """Reponse a mcm (rappel) -> (secondes avant le retour au chateau, MID, commandant (ID)) d'apres le mouvement de retour
    du jeu (A.M : TT, PT ; A.UM.L.ID), ou None si la reponse ne les donne pas."""
    a = d.get("A") if isinstance(d, dict) else None
    m = a.get("M") if isinstance(a, dict) else None
    if not isinstance(m, dict):
        return None
    tt, pt = m.get("TT"), m.get("PT")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (tt, pt)):
        return None
    um = a.get("UM")
    lord = um.get("L") if isinstance(um, dict) else None
    lid = lord.get("ID") if isinstance(lord, dict) and isinstance(lord.get("ID"), int) else None
    return max(0, tt - pt), m.get("MID"), lid


def nom_monde(kid):
    return ROYAUMES.get(kid, "royaume %s" % kid)


# ============================================================================== configuration
def config_valide(cfg):
    try:
        s, p, sp = cfg["seuil"], cfg["porte"], cfg.get("secondes_porte", SECONDES_PORTE)
        cr = cfg.get("commandants_royaumes") or {}
        mp = cfg.get("min_par_type", MIN_PAR_TYPE)
        if not (isinstance(mp, int) and not isinstance(mp, bool) and 1 <= mp <= SEUIL_MAX):
            return False
        se = cfg.get("seuil_engins", SEUIL_ENGINS)
        if (not isinstance(cfg.get("engins", False), bool) or cfg.get("condition_engins", "ou") not in CONDITIONS_ENGINS
                or not (isinstance(se, int) and not isinstance(se, bool) and 1 <= se <= SEUIL_MAX)):
            return False
        rs = cfg.get("reprise_secondes", REPRISE_SECONDES)
        if not isinstance(cfg.get("reprise", True), bool) or not (isinstance(rs, int) and not isinstance(rs, bool)
                                                                  and REPRISE_MIN <= rs <= REPRISE_MAX):
            return False
        if not canto_valide(cfg.get("canto")) or not isinstance(cfg.get("rappel_lancement", False), bool):
            return False
        if (not attentes_valides(cfg.get("attente_rappel") or {}) or not porte_max_jour_valide(cfg.get("porte_max_jour"))
                or not porte_max_jour_valide(cfg.get("porte_max_semaine"))):
            return False
        return (isinstance(s, int) and not isinstance(s, bool) and 1 <= s <= SEUIL_MAX and isinstance(p, bool)
                and isinstance(sp, int) and not isinstance(sp, bool) and 5 <= sp <= 600 and isinstance(cr, dict)
                and commandants_valides(cr, 99))
    except (KeyError, TypeError, AttributeError):
        return False


def resume_config(cfg):
    lignes = ["reaction a partir de %d soldat(s) dans l'attaque (estimation du jeu a son apparition) : tous les soldats du "
              "chateau attaque partent en soutien chez le membre de l'alliance en protection le plus proche" % cfg["seuil"],
              "les modules du monde attaque sont en pause jusqu'au retour des soldats",
              ("engins de l'attaque : reaction a partir de %d soldat(s) %s %d engin(s) quand le jeu donne le detail de l'attaque "
               "(sinon sur les soldats seulement)" % (cfg["seuil"], "OU" if condition_engins(cfg) == "ou" else "ET",
                                                      seuil_engins(cfg))) if engins_actifs(cfg)
              else "engins de l'attaque : pas pris en compte (soldats seulement)",
              "armees du bot qui rentrent avant l'attaque : envoi apres le retour de la derniere (au plus tard 2 min avant), "
              "puis celles qui rentrent ensuite repartent ensemble (jusqu'a 30 s avant), puis une par une avec leur commandant"]
    lignes.append("types de soldats a moins de %d : laisses au chateau ; 10 types au plus par commandant, les plus nombreux "
                  "d'abord" % cfg.get("min_par_type", MIN_PAR_TYPE))
    cr = texte_commandants(cfg.get("commandants_royaumes") or {})
    if cr:
        lignes.append("commandants en cas d'attaque (dans cet ordre, les soldats les plus nombreux d'abord ; attendus s'ils rentrent "
                      "au moins 2 min avant l'attaque) : " + cr)
    lignes.append("%s : commandants qu'aucun module n'utilise, puis ceux des tours, puis ceux des autres modules"
                  % ("reste des soldats" if cr else "commandants"))
    if cfg["porte"]:
        lignes.append("porte ouverte (payee en rubis, %s) si l'attaque arrive dans moins de %d s et que les soldats n'ont pas pu "
                      "partir, ou s'ils rentrent juste avant elle"
                      % ("au plus %s sur chaque chateau" % limites_portes(cfg) if limites_portes(cfg)
                         else "%d au plus" % PRIX_PORTE_MAX, cfg.get("secondes_porte", SECONDES_PORTE)))
    else:
        lignes.append("ouverture de la porte : non")
    ar = cfg.get("attente_rappel") or {}
    lignes.append("rappel des soldats apres l'attaque : %s" % ", ".join("%s %s" % (nom_monde(k), duree(attente_rappel(cfg, k)))
                                                                       for k in sorted(ROYAUMES)) if ar
                  else "rappel des soldats %d s apres l'attaque" % MARGE_RAPPEL)
    if reprise_active(cfg):
        lignes.append("quand tu joues dans la fenetre du jeu : la defense attend, sauf une attaque qui apparait a moins de %s "
                      "(le bot la defend)" % duree(reprise_secondes(cfg)))
    else:
        lignes.append("quand tu joues dans la fenetre du jeu : la defense attend (aucune reprise de la main)")
    c = canto_cfg(cfg)
    if c:
        lignes.append("canto programme : tous les jours a %s ; modules qui envoient des soldats en pause dans ces mondes, armees en "
                      "route attendues ; bot lance apres l'heure : %s"
                      % (" ; a ".join(texte_creneau(k) for k in creneaux(c)),
                         "canto tout de suite pour le temps qui reste" if c.get("en_retard") else "pas de canto a cet horaire"))
        if c.get("commandants"):
            lignes.append("commandants du canto (attendus s'ils sont partis ailleurs) : " + texte_commandants(c["commandants"]))
    else:
        lignes.append("canto programme : non")
    if cfg.get("rappel_lancement"):
        lignes.append("au lancement du bot : soldats partis en canto (par le bot ou a la main) rappeles")
    return lignes


def charger_soldats(chemin_items=None):
    """{objet: royaumes autorises (liste) ou None} pour les SOLDATS (unites de corps a corps ou a distance), pas les engins."""
    with open(chemin_items or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        items = json.load(f)
    res = {}
    for u in items.get("units", []):
        try:
            if u.get("group") == "Unit" and u.get("role") in ("melee", "ranged"):
                res[int(u["wodID"])] = combat._cibles_voyage(u.get("allowedToTravel"))
        except (KeyError, TypeError, ValueError):
            continue
    return res


def _commandant(um):
    """Bloc UM d'un mouvement -> ID du commandant (UM.L.ID) ou None."""
    l = um.get("L") if isinstance(um, dict) else None
    return l.get("ID") if isinstance(l, dict) and isinstance(l.get("ID"), int) and not isinstance(l.get("ID"), bool) else None


def lire_mouvements(payload):
    """Message gam -> (mouvements [{mid, t, d, ta, sa, pt, tt, gs, armee, kid, oid, lid}], noms {joueur: nom}).
    armee (06/12) : detail de l'attaque quand le jeu le donne (FA, sinon GA), ou None."""
    d = T.json_ou_none(payload)
    if not isinstance(d, dict):
        return [], {}
    noms = {o.get("OID"): o.get("N") for o in d.get("O") or [] if isinstance(o, dict)}
    res = []
    for e in d.get("M") or []:
        m = (e or {}).get("M") if isinstance(e, dict) else None
        if not isinstance(m, dict) or not isinstance(m.get("MID"), int):
            continue
        ta, sa = m.get("TA"), m.get("SA")
        if not (isinstance(ta, list) and len(ta) >= 5):
            continue
        res.append({"mid": m["MID"], "t": m.get("T"), "d": m.get("D"), "ta": ta, "sa": sa if isinstance(sa, list) else [],
                    "pt": m.get("PT") or 0, "tt": m.get("TT") or 0, "gs": e.get("GS"), "kid": m.get("KID"),
                    "armee": next((e.get(k) for k in ("FA", "GA") if isinstance(e.get(k), dict)), None),
                    "oid": m.get("OID"), "lid": _commandant(e.get("UM")), "reste_la": _stationnement(e.get("UM"))})
    return res, noms


def _stationnement(um):
    """31/12 : (secondes deja passees sur place, secondes prevues) d'un soutien (code du jeu : PWD, TWD)."""
    return tuple(v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else 0
                 for v in ((um or {}).get("PWD"), (um or {}).get("TWD"))) if isinstance(um, dict) else (0, 0)


def lire_armee(cmd, payload):
    """cra (armee qui part) / cat (armee qui rentre) -> {mid, lid, sa, ta, d, tt, pt} ou None."""
    d = T.json_ou_none(payload)
    bloc = (d.get("AAM") if cmd == "cra" else d.get("A")) if isinstance(d, dict) else None
    m = bloc.get("M") if isinstance(bloc, dict) else None
    if not isinstance(m, dict) or not isinstance(m.get("MID"), int):
        return None
    tt, pt = m.get("TT"), m.get("PT") or 0
    if not isinstance(tt, (int, float)) or not isinstance(pt, (int, float)):
        return None
    ta, sa = m.get("TA"), m.get("SA")
    return {"mid": m["MID"], "lid": _commandant(bloc.get("UM")), "d": m.get("D"), "tt": tt, "pt": pt, "kid": m.get("KID"),
            "ta": ta if isinstance(ta, list) else [], "sa": sa if isinstance(sa, list) else []}


def nom_cmd(pos):
    return "le commandant VIP" if pos == 0 else "le commandant %d" % pos


def vip_restants(payload, niveaux):
    """Reponse vip -> commandants VIP encore GRATUITS aujourd'hui (code du jeu : remainingPremiumCommanders), ou None : illisible.
    VP : points, VRS : secondes de VIP restantes, UPG : deja utilises aujourd'hui."""
    d = T.json_ou_none(payload)
    if not isinstance(d, dict) or not all(isinstance(d.get(k, 0), (int, float)) for k in ("VP", "VRS", "UPG")) or "VP" not in d:
        return None
    if d.get("VRS", 0) <= 0:
        return 0                                             # VIP pas actif : il couterait des rubis
    par_jour = 0
    for mini, nb in sorted(niveaux):
        if d["VP"] >= mini:
            par_jour = nb
    return max(0, int(par_jour - d.get("UPG", 0)))


def fin_stationnement(e):
    """Instant ou des soldats a l'abri jamais rappeles sont rentres : aller + stationnement (12 h si inconnu) + retour."""
    return e["depart"] + 2 * e["tt"] + e.get("wt", 12) * 3600


class ModuleDefense:
    NOM_MODULE = "DEFENSE"
    JAMAIS_ARRETE = True       # lanceur (26/12) : une erreur ou Chrome muet n'arrete jamais ce module, il reprend tout de suite

    def __init__(self, jeu, cfg, chateaux, moi, soldats, partage=None, sortie=print, horloge=time.time, dormir=None,
                 simulation=False):
        self.jeu, self.cfg, self.sortie, self.horloge, self.simulation = jeu, cfg, sortie, horloge, simulation
        self.chateaux = {c["id"]: c for c in chateaux}         # nos chateaux : id -> {kid, id, x, y, type}
        self.moi = moi                                         # {"OID", "AID"}
        self.soldats = soldats
        self.partage = partage or tours.Partage()
        if not hasattr(self.partage, "royaumes_bloques"):
            self.partage.royaumes_bloques = set()
        self.nb_attaques = 0       # attaques LANCEES par ce module (aucune) : compte pour la limite du lanceur
        self.nb_detectees = 0
        self.nb_abris = 0
        self.attaques = {}         # mid -> {cid, kid, arrivee, gs, defendue, vue, nom}
        self.envois = {}           # cid -> [{mid, depart, tt, pos}] soutiens partis, pas encore rappeles
        self.retours = {}          # cid -> instant ou les soldats rappeles sont rentres
        self.echecs = {}           # cid -> raison du dernier envoi rate (pendant l'attaque en cours)
        self.verif = {}            # cid -> instant de la derniere verification des soldats
        self.abri_ok = set()       # chateaux vides avec succes pendant l'attaque en cours (et pas d'echec depuis) : pas de porte
        self.vide_a = {}           # cid -> instant de la derniere lecture du chateau suivie d'un envoi reussi (soldats partis)
        self.rentrees = {}         # cle -> {cid, arrivee, lid, sure, mid} : armees du bot qui rentrent dans un de nos chateaux
        self.attente_note = {}     # cid -> (texte deja affiche) : message d'attente des retours
        self.porte = {}            # cid -> pas de nouvel essai d'ouverture de la porte avant
        self.porte_fin = {}        # cid -> porte ouverte (protection) jusqu'a : lu dans dcl (OGT) ou apres notre ouverture
        self.porte_lue = {}        # cid -> instant de la derniere lecture de la porte
        self.porte_note = set()
        self.limite_note = set()   # chateaux dont la limite de portes du jour a deja ete annoncee pendant cette attaque
        self.mids_abri = set()     # mouvements des soldats envoyes a l'abri (reconnus a leur retour)
        self.fichier_portes = None if simulation else FICHIER_PORTES
        self.portes_ouvertes = self._portes_relire()     # cid -> [instants] des portes ouvertes par le bot
        self.portes_semaine = {}   # cid -> (portes ouvertes cette semaine d'apres le jeu (OGC), instant de la lecture)
        self.couverts = set()      # chateaux attaques proteges par une porte deja ouverte
        self.alliance, self.alliance_lue = None, float("-inf")
        self.recus = []            # messages gam, mrm, cra, cat, cds, mcm pas encore lus, avec leur heure
        # 26/12
        self.mouvements_lus = float("-inf")     # derniere liste complete des mouvements recue (gam demande par ce module)
        self.mouvements_demandes = float("-inf")
        self.mouvements_rates = 0
        self.demarre_a = horloge()
        self.reprise_abris = False              # soldats a l'abri d'avant une relance : liste des mouvements lue d'abord
        self.muets = []                         # envois (cds) restes sans reponse : {"cid","lid","pos","x","y","t","wt"}
        self.mcm_en_cours = None                # rappel demande en ce moment par _rappeler
        self.cibles_refusees = {}               # (monde, x, y) -> pas avant : membre protege refuse par le jeu
        self.sdi_muets = {}                     # (monde, x, y) -> infos de soutien restees sans reponse, de suite
        self.types_vus = set()
        self.inconnus_notes = set()
        self.connus = None                      # tous les objets de items.json (soldats et engins)
        self.erreurs_notees = set()
        self.autres_attaques = {}               # mid -> {kid, x, y, oid, arrivee} : attaques sur d'autres joueurs (allies)
        self.niveaux_vip = []                   # [(points, commandants gratuits par jour)] (items.json)
        self.presse_depuis = None
        self._copies = set()       # sans ecouteur (tests) : cra/cat deja lus dans la boite du jeu (laisses aux autres modules)
        self.bloques_avant = set()
        self.bloques_canto_avant = set()
        self.reprises = set()      # 04/12 : chateaux repris en main pendant que le joueur jouait (attaque apparue au dernier moment)
        # 10/12 : canto programme
        global LANCE_A
        lancement = (LANCE_A is None or simulation) and not os.environ.get(RELANCE)    # ni une reprise apres une coupure, ni le serveur
        if LANCE_A is None and not simulation:
            LANCE_A = horloge()
        self.canto_lance_a = horloge() if simulation else LANCE_A   # demarrage du bot : "lance apres l'heure" ?
        self.cantos = {}                        # chateau -> canto en cours : {"debut", "fin", "rappel" (a rappeler puis renvoyer)}
        self.canto_fait = set()                 # (debut, chateau) deja traites (fait ou saute)
        self.canto_ecrit = None
        self.attente_cmd = {}                   # chateau -> retour annonce dans le message d'attente d'un commandant choisi
        self.retour_inconnu = {}                # commandant -> libre_a mis au hasard (code 218 : parti, retour pas connu)
        self.partage.reservations[self.NOM_MODULE] = self.commandants_gardes
        self.fichier_canto = None if simulation else FICHIER_CANTO
        if not hasattr(self.partage, "royaumes_attaques"):
            self.partage.royaumes_attaques = set()   # royaumes attaques seulement (sans les cantos) : modules sans soldats
        self._canto_relire()
        # 31/12 : option "au lancement, rappeler les soldats partis en canto"
        self.a_la_main = {} if lancement and cfg.get("rappel_lancement") else None    # soutiens envoyes a la main : mid -> mouvement
        self.gli_rates = 0
        if self.a_la_main is not None:
            self._cantos_finis_au_lancement()
        if isinstance(getattr(jeu, "ecouteurs", None), list):
            jeu.ecouteurs.append(self._ecouter)   # voit les attaques meme pendant le passage d'un autre module

    # ------------------------------------------------------------------ outils
    def _noter(self, texte):
        self.sortie(texte)

    def _ecouter(self, msg):
        if msg[0] in ("gam", "mrm", "cra", "cat", "cds", "mcm") and msg[1] == 0:
            # 26/12 : l'heure de reception : lue plus tard (long passage d'un autre module), l'attaque paraissait arriver plus tard
            self.recus.append((msg[0], msg[2], self.horloge()))

    def _erreur(self, ou, ex):
        """26/12 : erreur imprevue : ecrite en entier une fois, et la defense continue."""
        cle = (ou, type(ex).__name__, str(ex))
        if cle in self.erreurs_notees:
            return
        self.erreurs_notees.add(cle)
        self._noter("   ERREUR INATTENDUE (%s, %s: %s), la defense continue - envoie ces lignes pour correction :"
                    % (ou, type(ex).__name__, ex))
        for ligne in traceback.format_exc().splitlines()[-6:]:
            self._noter("     " + ligne)

    def _nom_chateau(self, cid):
        c = self.chateaux[cid]
        nom = "avant-poste" if c["type"] == TYPE_AVANT_POSTE else tours.TYPES_CHATEAU.get(c["type"], "chateau")
        return "%s (%d,%d) au %s" % (nom, c["x"], c["y"], nom_monde(c["kid"]))

    async def _demander(self, cmd, donnees, attendu=None, delai=10):
        await self.jeu.vider()
        await self.jeu.envoyer(cmd, donnees)
        rep = await self.jeu.attendre(attendu or cmd, delai)
        self._absorber()
        return rep

    def _absorber(self):
        if not isinstance(getattr(self.jeu, "ecouteurs", None), list):     # pas d'ecouteur (tests) : on lit la boite
            reste = []
            for m in self.jeu.recus:
                if m[0] in ("cra", "cat") and m[1] == 0:
                    if (m[0], m[2]) not in self._copies:         # copie (une fois) : les modules d'attaque les lisent aussi
                        self._copies.add((m[0], m[2]))
                        self.recus.append((m[0], m[2]))
                    reste.append(m)
                else:
                    (self.recus.append((m[0], m[2])) if m[0] in ("gam", "mrm") and m[1] == 0 else reste.append(m))
            self.jeu.recus[:] = reste
            if len(self._copies) > 500:
                self._copies = {(m[0], m[2]) for m in reste if m[0] in ("cra", "cat")}
        t = self.horloge()
        while self.recus:
            m = self.recus.pop(0)
            try:
                self._message(m[0], m[1], m[2] if len(m) > 2 else t)
            except Exception as ex:                          # un message mal forme ne bloque pas les suivants
                self._erreur("message %s" % m[0], ex)
        for mid in [k for k, x in self.autres_attaques.items() if x["arrivee"] < t - MENACE_SOUVENIR]:
            del self.autres_attaques[mid]
        for cle in [k for k, r in self.rentrees.items() if r["arrivee"] < t - 600]:
            del self.rentrees[cle]

    def _message(self, cmd, payload, t):
        if cmd == "mrm":
            self._retiree(T.json_ou_none(payload), t)
        elif cmd in ("cra", "cat"):
            self._armee(cmd, lire_armee(cmd, payload), t)
        elif cmd == "cds":
            a = lire_armee(cmd, payload)
            if a is not None and self.muets:
                self._confirme(a["mid"], a["lid"], a["sa"], a["ta"], a["tt"], t)
        elif cmd == "mcm":
            a = lire_armee(cmd, payload)                     # reponse en retard, ou rappel fait a la main par le joueur
            if a is not None and a["mid"] != self.mcm_en_cours and any(e["mid"] == a["mid"] for l in self.envois.values() for e in l):
                cid = next(c for c, l in self.envois.items() if any(e["mid"] == a["mid"] for e in l))
                self._noter_retour(cid, t + max(0, a["tt"] - a["pt"]), a["lid"], a["mid"], True)
        else:
            mouvements, noms = lire_mouvements(payload)
            for mv in mouvements:
                try:
                    self._mouvement(mv, noms, t)
                except Exception as ex:
                    self._erreur("mouvement", ex)

    # ------------------------------------------------------------------ envois sans reponse, liste des mouvements (26/12)
    def _confirme(self, mid, lid, sa, ta, tt, t):
        """Un envoi reste sans reponse est en fait bien parti (reponse en retard, ou vu dans la liste des mouvements) : ses
        soldats sont a l'abri, ils seront rappeles comme les autres. Avant : oublies chez l'allie jusqu'a 12 h."""
        e = next((x for x in self.muets if (x["lid"] == lid or x["lid"] == LID_VIP and lid is None) and list(ta[1:3]) == [x["x"], x["y"]]
                  and (len(sa) < 4 or sa[3] == x["cid"])), None)
        if e is None or any(x["mid"] == mid for l in self.envois.values() for x in l):
            return
        self.muets.remove(e)
        self._parti(e["cid"], e["pos"], mid, tt, e["wt"], e["t"], e["x"], e["y"])
        self._noter("   %s : l'envoi reste sans reponse est bien parti avec %s : ces soldats sont a l'abri."
                    % (self._nom_chateau(e["cid"]), nom_cmd(e["pos"])))
        self._canto_sauver()

    @staticmethod
    def _ma_reponse(payload, cid, lid):
        """Cette reponse cds est-elle celle de l'envoi demande (meme chateau, meme commandant) ?"""
        a = lire_armee("cds", payload)
        return a is None or ((lid == LID_VIP or a["lid"] in (None, lid)) and (len(a["sa"]) < 4 or a["sa"][3] == cid))

    def _parti(self, cid, pos, mid, tt, wt, t, x, y):
        self.mids_abri.add(mid)
        e = {"mid": mid, "depart": t, "tt": tt, "pos": pos, "wt": wt, "x": x, "y": y}
        self.envois.setdefault(cid, []).append(e)
        self.partage.libre_a[pos] = max(self.partage.libre_a.get(pos, 0), t + 12 * 3600)   # absent pour les autres modules

    async def _lire_mouvements(self):
        """Liste de tous les mouvements (gam), comme le jeu a la connexion : au lancement (une attaque deja en route n'est plus
        annoncee : avant, elle pouvait ne jamais etre vue), puis toutes les 2 min, et vite apres un envoi sans reponse."""
        t = self.horloge()
        self.muets = [e for e in self.muets if e["t"] + CDS_MUET > t]
        vite = self.mouvements_lus == float("-inf") or any(e["t"] > self.mouvements_lus for e in self.muets)
        if t - self.mouvements_demandes < (MOUVEMENTS_TOUS_LES if not vite else MOUVEMENTS_VITE if self.mouvements_rates < 3 else 60):
            return
        proche = min((a["arrivee"] - t for a in self._actives(t) if a["arrivee"] > t and a["cid"] not in self.envois), default=None)
        if not vite and proche is not None and proche < 60:
            return                                           # une attaque est a traiter : la liste attendra
        await self._demander_mouvements(8 if proche is None or proche > 60 else 2)

    async def _demander_mouvements(self, delai):
        self.mouvements_demandes = self.horloge()
        self.mouvements_rates += 1
        rep = await self._demander("gam", {}, delai=delai)
        if rep and rep[1] == 0:
            if not isinstance(getattr(self.jeu, "ecouteurs", None), list):
                self.recus.append((rep[0], rep[2], self.horloge()))
                self._absorber()
            self.mouvements_lus, self.mouvements_rates = self.horloge(), 0

    # ------------------------------------------------------------------ armees du bot qui rentrent dans nos chateaux
    def _noter_retour(self, cid, arrivee, lid, mid, sure):
        abri = mid is not None and mid in self.mids_abri and (self.rentrees.get(("mid", mid)) or {}).get("abri", True)
        if abri:
            self._rentres_seuls(cid, arrivee, mid)
        if sure and lid is not None:
            self.rentrees.pop(("lid", lid), None)           # le retour reel remplace l'estimation faite au depart
        cle = ("mid", mid) if sure or lid is None else ("lid", lid)
        self.rentrees[cle] = {"cid": cid, "arrivee": arrivee, "lid": lid, "sure": sure, "mid": mid, "abri": abri}

    def _rentres_seuls(self, cid, arrivee, mid):
        """21/12 : soldats a l'abri qui rentrent sans rappel du bot (fin du stationnement, rappel a la main) : ils ne sont plus a
        l'abri. Suivis comme une armee qui rentre : renvoyes si une attaque arrive encore, sinon porte."""
        e = next((x for x in self.envois.get(cid, []) if x["mid"] == mid), None)
        if e is None:
            return
        self.envois[cid].remove(e)
        self.partage.libre_a[e["pos"]] = arrivee + 2
        self.retours[cid] = max(self.retours.get(cid, 0), arrivee + 2)
        if not self.envois[cid]:
            del self.envois[cid]
            k = self.cantos.get(cid)
            if k and k["rappel"]:                           # nouvel horaire du canto : plus rien a rappeler, renvoi au retour
                k["rappel"] = False
                self._a_renvoyer(cid)
        self._noter("   %s : des soldats a l'abri rentrent sans rappel du bot (dans %s)."
                    % (self._nom_chateau(cid), duree(max(0, arrivee - self.horloge()))))

    def _armee(self, cmd, a, t):
        """cra : armee qui part d'un de nos chateaux (retour estime) ; cat : armee qui rentre (retour exact)."""
        if a is None:
            return
        if cmd == "cra":
            sa = a["sa"]
            if len(sa) > 3 and sa[3] in self.chateaux:
                aller = max(0, a["tt"] - a["pt"])
                self._noter_retour(sa[3], t + aller * (1 + RETOUR_ESTIME), a["lid"], a["mid"], False)
        else:
            ta = a["ta"]
            if a["d"] == 1 and len(ta) > 3 and ta[3] in self.chateaux:
                self._noter_retour(ta[3], t + max(0, a["tt"] - a["pt"]), a["lid"], a["mid"], True)

    def _retiree(self, d, t):
        """mrm {"MID"} : le jeu retire un mouvement. Avant son arrivee = l'attaquant a rappele son attaque -> attaque finie
        (rappel des soldats, reprise des modules) : quelques soldats envoyes puis retires ne bloquent pas le bot.
        Retour d'une de nos armees retire = elle est rentree au chateau."""
        mid = d.get("MID") if isinstance(d, dict) else None
        x = self.autres_attaques.get(mid)
        if x is not None and x["arrivee"] - t > 5:
            del self.autres_attaques[mid]                    # attaque sur un allie annulee
        r = self.rentrees.get(("mid", mid))
        if r is not None and r["sure"] and r["arrivee"] > t:
            r["arrivee"] = t
        a = self.attaques.get(mid)
        if a is None or a["arrivee"] - t <= 5:
            return                                          # mouvement inconnu, ou attaque arrivee (retiree normalement)
        if a["defendue"] and a["cid"] in self.envois and attente_rappel(self.cfg, a["kid"]) > MARGE_RAPPEL:
            a["arrivee"] = t                                # 21/12 : fausse attaque rappelee : meme attente avant le rappel
            a["annulee"] = True
            self._noter("ATTAQUE ANNULEE par l'attaquant sur %s : rappel des soldats dans %s si rien d'autre n'arrive."
                        % (self._nom_chateau(a["cid"]), duree(attente_rappel(self.cfg, a["kid"]))))
            return
        del self.attaques[mid]
        if a["defendue"]:
            self._noter("ATTAQUE ANNULEE par l'attaquant sur %s (elle arrivait dans %s)." % (self._nom_chateau(a["cid"]),
                                                                                         duree(a["arrivee"] - t)))

    def _nouveau_chateau(self, mv):
        """26/12 : avant-poste pris ou chateau deplace depuis le lancement : une attaque dessus etait ignoree. Zone de la cible :
        [type, x, y, identifiant, joueur, ...]."""
        ta = mv["ta"]
        c = self.chateaux.get(ta[3])
        if (len(ta) < 5 or ta[4] != self.moi.get("OID") or ta[0] not in tours.TYPES_CHATEAU
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in ta[:4]) or ta[3] < 0):
            return
        if c is not None:
            if (c["x"], c["y"]) != (ta[1], ta[2]):
                c["x"], c["y"] = ta[1], ta[2]
        elif mv["kid"] in ROYAUMES:
            self.chateaux[ta[3]] = {"kid": mv["kid"], "id": ta[3], "x": ta[1], "y": ta[2], "type": ta[0]}
            self._noter("NOUVEAU CHATEAU surveille : %s." % self._nom_chateau(ta[3]))

    def _mouvement(self, mv, noms, t):
        self._nouveau_chateau(mv)
        cid = mv["ta"][3]
        if self.muets and mv["d"] != 1 and mv["oid"] == self.moi.get("OID") and mv["t"] != TYPE_ATTAQUE:
            self._confirme(mv["mid"], mv["lid"], mv["sa"], mv["ta"], mv["tt"], t)
        if mv["d"] == 1 and cid in self.chateaux and (mv["oid"] is None or mv["oid"] == self.moi.get("OID")):
            self._noter_retour(cid, t + max(0, mv["tt"] - mv["pt"]), mv["lid"], mv["mid"], True)    # une de nos armees rentre
            return
        sa = mv["sa"]
        if self.a_la_main is not None and self._soutien_a_la_main(mv):
            self.a_la_main[mv["mid"]] = (mv, t)
            return
        if (mv["t"] == TYPE_ATTAQUE and mv["d"] != 1 and len(sa) > 3 and sa[3] in self.chateaux and cid not in self.chateaux
                and mv["oid"] == self.moi.get("OID") and mv["lid"] is not None):
            if ("lid", mv["lid"]) not in self.rentrees:                     # une de nos armees partie (vue au demarrage)
                self._noter_retour(sa[3], t + max(0, mv["tt"] - mv["pt"]) * (1 + RETOUR_ESTIME), mv["lid"], mv["mid"], False)
            return
        if (mv["d"] != 1 and cid not in self.chateaux and mv["oid"] != self.moi.get("OID")
                and (mv["t"] == TYPE_ATTAQUE or mv["t"] in AUTRES_ATTAQUES)):
            self.autres_attaques[mv["mid"]] = {"kid": mv["kid"], "x": mv["ta"][1], "y": mv["ta"][2], "oid": mv["ta"][4],
                                               "arrivee": t + max(0, mv["tt"] - mv["pt"])}
        if mv["t"] != TYPE_ATTAQUE or cid not in self.chateaux:
            if (mv["t"] in AUTRES_ATTAQUES and mv["d"] != 1 and cid in self.chateaux and mv["oid"] != self.moi.get("OID")
                    and mv["oid"] != ATTAQUANT_KHAN and sa[:1] != [ZONE_KHAN] and mv["t"] not in self.types_vus):
                self.types_vus.add(mv["t"])
                self._noter("   mouvement de type %s vers %s, pas une attaque normale de joueur : le bot n'y touche pas (dis-le si "
                            "c'etait une vraie attaque)." % (mv["t"], self._nom_chateau(cid)))
            return
        if mv["oid"] == ATTAQUANT_KHAN or sa[:1] == [ZONE_KHAN]:
            return                                       # attaque du Khan : defendue par le module Khan, pas une attaque de joueur
        arrivee = t + max(0, mv["tt"] - mv["pt"])
        compo = composition(mv.get("armee"), self.soldats)
        a = self.attaques.get(mv["mid"])
        if a is not None:                      # mise a jour (le bailli precise l'attaque en approchant)
            a["arrivee"] = arrivee
            if isinstance(mv["gs"], int):
                a["gs"] = mv["gs"]
            if compo is not None:
                a["compo"] = compo
            if not a["defendue"] and a["arrivee"] > t and decision(self.cfg, a["gs"], a.get("compo")):
                # 06/12 : l'attaque precisee devient assez grosse -> defendue (jamais l'inverse : soldats peut-etre partis)
                a["defendue"] = True
                a["joueur"] = self._a_la_main()
                a["reprise"] = a["joueur"] and reprise_active(self.cfg) and arrivee - t <= reprise_secondes(self.cfg)
                if a["reprise"]:
                    self.reprises.add(a["cid"])
                self._noter("ATTAQUE PRECISEE sur %s : %s, arrivee dans %s. %s" % (
                    self._nom_chateau(a["cid"]), texte_taille(self.cfg, a["gs"], a.get("compo")), duree(arrivee - t),
                    self._suite(a)))
            return
        gs = mv["gs"] if isinstance(mv["gs"], int) else None
        defendue = decision(self.cfg, gs, compo)
        sa = mv["sa"]
        attaquant = noms.get(sa[4]) if len(sa) > 4 else None
        joueur = self._a_la_main()                       # 04/12 : le joueur joue dans la fenetre du jeu
        reprise = joueur and defendue and reprise_active(self.cfg) and arrivee - t <= reprise_secondes(self.cfg)
        a = self.attaques[mv["mid"]] = {"cid": cid, "kid": self.chateaux[cid]["kid"], "arrivee": arrivee, "gs": gs, "compo": compo,
                                        "defendue": defendue, "vue": t, "tardive": arrivee - t <= self.cfg.get("secondes_porte", SECONDES_PORTE),
                                        "joueur": joueur, "reprise": reprise}
        if reprise:
            self.reprises.add(cid)
        if defendue and self._en_canto(cid):
            # 10/12 : chateau en canto (soldats deja partis) : les soldats restes (recrutes depuis) partent aussi, comme pour
            # une attaque normale ; tous sont rappeles a la fin du canto
            self.vide_a.pop(cid, None)
            self.abri_ok.discard(cid)
        self.nb_detectees += 1
        qui = "%s%s" % (attaquant or "un joueur", " (%s %d,%d)" % (sa[10], sa[1], sa[2]) if len(sa) > 10 else "")
        self._noter("ATTAQUE DETECTEE sur %s par %s : %s, arrivee dans %s. %s"
                    % (self._nom_chateau(cid), qui, texte_taille(self.cfg, gs, compo), duree(arrivee - t), self._suite(a)))

    def _suite(self, a):
        """Fin du message d'une attaque detectee / precisee : ce que le bot va faire."""
        if not a["defendue"]:
            return texte_pas_defendue(self.cfg, a.get("compo"))
        if a["reprise"]:
            return ("Tu joues, mais elle arrive dans moins de %s : le bot REPREND LA MAIN pour ce chateau et met les soldats "
                    "a l'abri." % duree(reprise_secondes(self.cfg)))
        if a["joueur"]:
            return ("Tu joues dans la fenetre du jeu : le bot n'y touche pas tant que tu as la main (il la defendra a la "
                    "reprise des modules si elle n'est pas encore arrivee).")
        return "Mise a l'abri des soldats."

    # ------------------------------------------------------------------ priorite sur les autres modules
    def _marge(self, a):
        """Secondes apres l'arrivee de l'attaque pendant lesquelles elle compte encore. Soldats a l'abri : l'attente choisie pour ce
        monde (21/12 : une 2e attaque lancee juste derriere est vue avant le rappel)."""
        return MARGE_RAPPEL if a.get("canto") or a["cid"] not in self.envois else attente_rappel(self.cfg, a["kid"])

    def _actives(self, t):
        return [a for a in self.attaques.values() if a["defendue"] and a["arrivee"] + self._marge(a) > t]

    def _par_chateau(self, t):
        res = {}
        for a in self._actives(t):
            if a["arrivee"] > t:
                res.setdefault(a["cid"], []).append(a)
        return res

    def urgence(self):
        try:
            return self._urgence()
        except Exception as ex:                              # 26/12 : appele par le lanceur et les autres modules
            self._erreur("urgence", ex)
            return False

    def a_couper(self):
        """26/12, lanceur, pendant le passage d'un AUTRE module : True s'il faut le couper, une attaque attend la defense. Les
        modules lui laissent la place d'eux-memes entre deux actions ; ceci sert seulement si l'un d'eux tarde : 10 s quand
        l'attaque arrive dans moins de 2 min, 1 min sinon."""
        try:
            self._absorber()
            t, geres = self.horloge(), self._geres()
            presses = [min(a["arrivee"] for a in l) - t for cid, l in self._par_chateau(t).items()
                       if geres(cid) and cid not in self.couverts and self._decision(cid, l, t)[0]]
        except Exception as ex:
            self._erreur("a_couper", ex)
            return False
        if not presses:
            self.presse_depuis = None
            return False
        self.presse_depuis = self.presse_depuis or t
        if t - self.presse_depuis < (COUPER_SECONDES if min(presses) <= COUPER_PROCHE else COUPER_LOIN):
            return False
        self.presse_depuis = None
        return True

    def _urgence(self):
        """Une attaque a traiter tout de suite (envoi, porte ou rappel) : les autres modules s'interrompent.
        Pendant l'attente du retour d'une armee : pas d'urgence (les autres royaumes continuent) jusqu'a 2 s de l'envoi."""
        self._absorber()
        t = self.horloge()
        geres = self._geres()
        for cid, liste in self._par_chateau(t).items():
            if geres(cid) and cid not in self.couverts and (self._decision(cid, liste, t + 2)[0]
                                                            or self._porte_due(cid, liste, t) and self._porte_permise(cid, t)):
                return True
        return any(geres(cid) and self._rappel_du(cid, t) for cid in self.envois)

    # ------------------------------------------------------------------ le joueur joue dans la fenetre du jeu (04/12)
    def _a_la_main(self):
        """Le joueur joue dans la fenetre du jeu (pause du lanceur) : la defense attend, comme les autres modules."""
        f = getattr(self.partage, "en_pause", None)
        return bool(f(self.NOM_MODULE)) if f is not None else False

    def _geres(self):
        """-> fonction cid -> le bot peut-il agir sur ce chateau maintenant ? Le joueur a la main : seulement les chateaux
        repris en main (attaque apparue a moins de reprise_secondes)."""
        if not self._a_la_main():
            return lambda cid: True
        reprises = set(self.reprises)
        return lambda cid: cid in reprises

    def activite(self):
        """Pour l'interface : attaques en route vers les chateaux du joueur."""
        t = self.horloge()
        n = sum(1 for a in list(self.attaques.values()) if a["arrivee"] > t)
        return {"texte": "%d attaque%s vers toi" % (n, "s" if n > 1 else "") if n else "surveille : rien en vue"}

    def cantos_vus(self):
        """Page « Mes chateaux » (30/12) : {chateau: {"etat", "canto", "a", "prochain"}}. etat : "abri" (soldats partis), "retour" (rappeles,
        rentres a l'heure "a"), "attente" (canto commence, soldats pas encore partis) ou None ; canto : fin du canto en cours."""
        t, res = self.horloge(), {}
        c = canto_cfg(self.cfg)
        for k in creneaux(c) if c is not None else []:
            debut = prochain_canto([k], t)
            for cid in chateaux_canto(k, self.chateaux.values()):
                res.setdefault(cid, {})["prochain"] = min(debut, res.get(cid, {}).get("prochain", debut))
        for cid in self.chateaux:
            fin, retour = (self.cantos.get(cid) or {}).get("fin"), self.retours.get(cid, 0)
            etat = "abri" if self.envois.get(cid) else "retour" if retour > t else "attente" if fin and fin > t else None
            if etat:
                res.setdefault(cid, {}).update(etat=etat, canto=fin if etat != "retour" else None, a=round(retour) if etat == "retour" else None)
        return res

    def reprend_la_main(self):
        """Lanceur, pendant que le joueur joue : True si le bot doit quand meme passer (attaque apparue au dernier moment :
        envoi, porte ou rappel des soldats sur ce chateau)."""
        self._absorber()
        return bool(self.reprises)

    def texte_pause(self):
        """Ce que fait la defense pendant que le joueur joue (ligne PAUSE du lanceur)."""
        if reprise_active(self.cfg):
            return ("la defense attend aussi, sauf une attaque qui apparait a moins de %s : le bot la defend"
                    % duree(reprise_secondes(self.cfg)))
        return "la defense attend aussi"

    def _decision(self, cid, liste, t):
        """Envoyer les soldats de ce chateau maintenant ? -> (oui/non, commandant a prendre d'abord, attente) ;
        attente = (nombre d'armees attendues, arrivee de la derniere, envoi principal ?) quand le bot attend un retour.
          - envoi principal (chateau pas encore vide) : apres le retour de la derniere armee qui rentre au moins 2 min avant
            l'attaque (au plus tard 2 min avant) ;
          - ensuite, seulement si des armees sont rentrees depuis : retours groupes jusqu'a 30 s avant l'attaque, puis
            chaque armee aussitot rentree, avec son commandant ;
          - commandants choisis pour le chateau tous partis : le premier qui revient est attendu (_attend_commandant) ;
          - envoi rate : nouvel essai 20 s plus tard (3 s a moins d'1 min de l'attaque)."""
        arrivees = sorted(a["arrivee"] for a in liste)
        prochaine = next((x for x in arrivees if x > t), None)
        if prochaine is None:
            return False, None, None
        if cid in self.echecs and cid in self.verif:
            if self.verif[cid] + (REESSAI_PROCHE if prochaine - t <= 60 else VERIF_SOLDATS) > t:
                return False, None, None
            return self._attend_commandant(cid, t, self._au_plus_tard(prochaine)) is None, None, None
        principal = cid not in self.vide_a
        if principal and self.retours.get(cid, 0) > t and self._canto_seul(cid, t):
            return False, None, None                     # 19/12 : soldats rappeles pour le nouvel horaire, pas encore rentres
        if principal:
            # module Khan (16/11) : les attaques du Khan qui arrivent AVANT l'attaque du joueur sont defendues d'abord ; les
            # soldats partent juste apres la derniere d'entre elles, s'il reste le temps de les envoyer avant le joueur.
            sp = self.cfg.get("secondes_porte", SECONDES_PORTE)
            khan = [k for k in (getattr(self.partage, "khan_arrivees", None) or {}).get(cid, [])
                    if t < k + KHAN_AVANT and k + KHAN_AVANT <= prochaine - (sp + 15)]
            if khan:
                return False, None, None
        retours = [r for r in self.rentrees.values() if r["cid"] == cid and r["arrivee"] < arrivees[-1]]
        limite = self._au_plus_tard(prochaine) if principal else prochaine - FENETRE_FINALE
        en_route = [r for r in retours if r["arrivee"] + DELAI_ARRIVEE > t and r["arrivee"] <= limite]
        attente = (len(en_route), max(r["arrivee"] for r in en_route), principal) if en_route and t < limite else None
        if principal:
            return attente is None and self._attend_commandant(cid, t, limite) is None, None, attente
        rentres = [r for r in retours if self.vide_a[cid] < r["arrivee"] + DELAI_ARRIVEE <= t]
        if not rentres:
            return False, None, None
        if attente is not None:
            return False, None, attente
        return True, max(rentres, key=lambda r: r["arrivee"])["lid"], None

    def _au_plus_tard(self, prochaine):
        """Envoi principal : on n'attend plus rien (armees, commandant) a partir de 2 min avant l'attaque."""
        return prochaine - max(ATTENTE_RETOURS, self.cfg.get("secondes_porte", SECONDES_PORTE) + 10)

    def _menaces(self, cid, t):
        """26/12 : soldats a l'abri chez un allie qui va etre attaque -> envois a rappeler maintenant. Tout de suite s'ils ont le
        temps de rentrer et de repartir avant la prochaine attaque sur ce chateau, ou si elle passe pendant leur retour ; sinon au
        plus tard MENACE_MARGE secondes avant l'attaque chez l'allie."""
        res = []
        for e in self.envois.get(cid, []):
            if "x" not in e:
                continue
            la_bas = [x["arrivee"] for x in self.autres_attaques.values() if x["arrivee"] > t
                      and (x["kid"], x["x"], x["y"]) == (self.chateaux[cid]["kid"], e["x"], e["y"])]
            if not la_bas:
                continue
            rentres = t + min(t - e["depart"], e["tt"])
            ici = [a["arrivee"] for a in self._actives(t) if a["cid"] == cid and not a.get("canto") and a["arrivee"] > t]
            if all(x > rentres + ATTENTE_RETOURS for x in ici) or all(x < rentres - MARGE_RETOUR for x in ici) or min(la_bas) - t <= MENACE_MARGE:
                res.append(e)
        return res

    def _rappel_du(self, cid, t):
        if cid not in self.envois:
            return False
        if self.envois[cid] and all(e.get("rappel_a", 0) > t for e in self.envois[cid]):
            return False                                     # 26/12 : rappel rate : nouvel essai un peu plus tard
        if self.reprise_abris and self.mouvements_lus == float("-inf") and t - self.demarre_a < MOUVEMENTS_ATTENTE:
            return False                                     # 26/12 : relance : une attaque est peut-etre encore en route
        if any(e.get("rappel_a", 0) <= t for e in self._menaces(cid, t)):
            return True
        k = self.cantos.get(cid)
        if k and k["rappel"] and t < k["fin"]:
            return self._relais_possible(cid, t)         # 19/12 : nouvel horaire : rappel, puis nouvel envoi
        return not any(a["cid"] == cid for a in self._actives(t))

    def _maj_pauses(self, t):
        cantos = set(self.cantos)
        fins = {}                                        # monde -> fin du dernier canto en cours
        for c, k in self.cantos.items():
            kid = self.chateaux[c]["kid"]
            fins[kid] = max(fins.get(kid, 0), k["fin"])
        attaques = {a["kid"] for a in self._actives(t) if a["cid"] not in self.couverts and not a.get("canto")}
        attaques |= {self.chateaux[c]["kid"] for c in self.envois if c not in cantos}
        attaques |= {self.chateaux[c]["kid"] for c, fin in self.retours.items() if fin > t and c not in cantos}
        canto = set(fins)
        bloques = attaques | canto
        avant_att = self.bloques_avant - self.bloques_canto_avant
        for kid in sorted(attaques - avant_att):
            self._noter("PAUSE des autres modules au %s (attaque en cours)." % nom_monde(kid))
        for kid in sorted((canto - attaques) - self.bloques_avant):
            if fins[kid] <= t:                           # 31/12 : canto deja fini (rappel au lancement) : on attend les soldats
                self._noter("PAUSE des modules qui envoient des soldats au %s jusqu'au retour des soldats." % nom_monde(kid))
                continue
            self._noter("PAUSE des modules qui envoient des soldats au %s (canto programme jusqu'a %s ; recrutement, achats, "
                        "materiaux et transferts continuent)." % (nom_monde(kid), hm(fins[kid])))
        for kid in sorted(avant_att - attaques):
            if kid in canto:
                self._noter("REPRISE du recrutement, des achats, materiaux et transferts au %s : attaque passee (canto toujours "
                            "en cours jusqu'a %s)." % (nom_monde(kid), hm(fins[kid])))
            else:
                self._noter("REPRISE des autres modules au %s : attaque passee, soldats rentres." % nom_monde(kid))
        for kid in sorted(self.bloques_canto_avant - bloques):
            self._noter("REPRISE des modules au %s : canto fini, soldats rentres." % nom_monde(kid))
        self.bloques_avant = bloques
        self.bloques_canto_avant = canto - attaques
        self.partage.royaumes_bloques.clear()
        self.partage.royaumes_bloques.update(bloques)
        self.partage.royaumes_attaques.clear()
        self.partage.royaumes_attaques.update(attaques)
        self.partage.chateaux_vides = set(self.envois)       # soldats partis a l'abri (module Khan : attaque du Khan perdue)

    # ------------------------------------------------------------------ canto programme (10/12)
    def _en_canto(self, cid):
        return cid in self.cantos

    def _fin_canto(self, cid):
        return self.cantos[cid]["fin"]

    def _canto_seul(self, cid, t):
        """Le chateau n'a que le canto (pas de vraie attaque en cours) : messages du canto."""
        return self._en_canto(cid) and not any(a["cid"] == cid and not a.get("canto") for a in self._actives(t))

    def _canto_attaque(self, cid, fin, t):
        self.attaques["canto-%d" % cid] = {"cid": cid, "kid": self.chateaux[cid]["kid"], "arrivee": fin, "gs": None, "compo": None,
                                           "defendue": True, "vue": t, "tardive": False, "joueur": False, "reprise": False,
                                           "canto": True}

    def _canto(self, t):
        """Demarre les cantos a leur heure, les termine quand les soldats sont rentres (rappel : comme apres une attaque).
        Chaque chateau a ses horaires (un ou deux) et son canto (debut, fin). A l'heure d'un horaire, un chateau dont les
        soldats sont encore a l'abri (horaire precedent, qu'il soit fini ou non) est RELAYE : rappel, puis nouvel envoi des leur
        retour, jusqu'a la fin du nouvel horaire ; les modules a soldats restent en pause entre les deux."""
        c = canto_cfg(self.cfg)
        if c is not None:
            nouveaux = []
            for k in creneaux(c):
                w = fenetre_canto(k, t)
                cids = [x for x in chateaux_canto(k, self.chateaux.values()) if (w[0], x) not in self.canto_fait] if w else []
                if cids:
                    nouveaux.append((w[0], w[1], cids))
            # dans l'ordre des heures : si les deux horaires d'un chateau sont en cours, le plus recent l'emporte
            for debut, fin, cids in sorted(nouveaux):
                self.canto_fait.update((debut, x) for x in cids)
                self._canto_demarrer(c, cids, debut, fin, t)
            if nouveaux:
                self._canto_sauver()
        finis = [cid for cid, k in self.cantos.items()
                 if t >= k["fin"] + MARGE_RAPPEL and cid not in self.envois and self.retours.get(cid, 0) <= t]
        for cid in finis:
            del self.cantos[cid]
        if finis:
            self._canto_sauver()

    def _canto_demarrer(self, c, cids, debut, fin, t):
        if self.canto_lance_a > debut + CANTO_GRACE and not c.get("en_retard"):
            suite = [k for k in creneaux(c) if set(cids) & set(chateaux_canto(k, self.chateaux.values()))]
            self._noter("CANTO PROGRAMME de %s pas fait pour %s : le bot a ete lance apres l'heure (case 'bot lance apres "
                        "l'heure' pas cochee). Prochain : %s." % (hm(debut), ", ".join(self._nom_chateau(x) for x in cids),
                                                                  time.strftime("%d/%m %H:%M", time.localtime(prochain_canto(suite, t)))))
            return
        cids = [x for x in cids if x not in self.cantos or self.cantos[x]["debut"] < debut]    # (relance : deja plus recent)
        if not cids:
            return
        relais = []
        for cid in cids:
            self.cantos[cid] = {"debut": debut, "fin": fin, "rappel": cid in self.envois}
            self._canto_attaque(cid, fin, t)
            if cid in self.envois:
                relais.append(cid)
            else:
                self._a_renvoyer(cid)
        retard = (" (bot lance apres l'heure : pour le temps qui reste)" if self.canto_lance_a > debut + CANTO_GRACE else
                  " (commence en retard : pour le temps qui reste)" if t - debut > CANTO_GRACE else "")
        self._noter("CANTO PROGRAMME%s : %s -> soldats a l'abri jusqu'a %s (%s), apres le retour des armees en route."
                    % (retard, ", ".join(self._nom_chateau(x) for x in cids),
                       hm(fin), duree(fin - t)))
        if relais:
            self._noter("   soldats deja a l'abri (%s) : rappel, puis nouvel envoi des leur retour."
                        % ", ".join(self._nom_chateau(x) for x in relais))

    # ------------------------------------------------------------------ rappel au lancement (31/12, option)
    def _finir_canto(self, cid, t):
        """Canto de ce chateau fini maintenant : ses soldats sont rappeles (jamais avant la fin d'une vraie attaque)."""
        k = self.cantos.get(cid) or {"debut": t, "fin": t}
        self.cantos[cid] = dict(k, fin=min(k["fin"], t), rappel=False)
        self.attaques.pop("canto-%d" % cid, None)

    def _cantos_finis_au_lancement(self):
        t = self.horloge()
        for cid in list(self.cantos):
            self._finir_canto(cid, t)
        partis = [cid for cid in self.cantos if self.envois.get(cid)]
        if partis:
            self.reprise_abris = True                    # une vraie attaque est peut-etre en route : mouvements lus d'abord
            self._noter("LANCEMENT : les soldats du canto sont rappeles : %s." % ", ".join(self._nom_chateau(c) for c in partis))

    def _soutien_a_la_main(self, mv):
        """Nos soldats en soutien (en route ou sur place) dans le chateau d'un autre joueur."""
        sa, ta = mv["sa"], mv["ta"]
        return (mv["t"] == TYPE_SOUTIEN and mv["d"] != 1 and mv["oid"] == self.moi.get("OID") and mv["kid"] in ROYAUMES
                and len(sa) > 3 and sa[3] in self.chateaux and ta[3] not in self.chateaux
                and isinstance(ta[4], int) and ta[4] > 0 and ta[4] != self.moi.get("OID"))

    def _mids_khan(self):
        """Soldats que le module Khan a mis chez le joueur protege : il les rappelle lui-meme."""
        try:
            with open(os.path.join(tours.DOSSIER_CAPTURES, "khan_envois.json"), encoding="utf-8") as f:
                return {e["mid"] for e in json.load(f)["envois"]}
        except (OSError, ValueError, TypeError, KeyError):
            return set()

    async def _reprendre_a_la_main(self):
        """Une fois la 1re liste des mouvements lue : les soutiens envoyes a la main sont suivis comme un canto fini, donc rappeles."""
        if self.a_la_main is None or self.mouvements_lus == float("-inf"):
            return
        connus = {e["mid"] for l in self.envois.values() for e in l} | self._mids_khan()
        vus = {mid: x for mid, x in self.a_la_main.items() if mid not in connus and x[0]["sa"][3] in self.chateaux}
        numeros = {}
        if vus:
            rep = await self._demander("gli", {})
            d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            if isinstance(d, dict) and isinstance(d.get("C"), list):
                numeros = {c.get("ID"): pos for pos, c in enumerate(tours.positions_commandants({"gli": d}), 1)}
            elif self.gli_rates < 2:
                self.gli_rates += 1
                return                                       # nouvel essai au prochain tour
        self.a_la_main = None
        t, chateaux = self.horloge(), set()
        for mid, (mv, vu) in vus.items():
            cid, (passe, prevu) = mv["sa"][3], mv["reste_la"]
            self._parti(cid, numeros.get(mv["lid"], 0), mid, mv["tt"], prevu / 3600 or 12, vu - mv["pt"] - passe, mv["ta"][1], mv["ta"][2])
            self._finir_canto(cid, t)
            chateaux.add(cid)
        if chateaux:
            self._noter("LANCEMENT : soldats envoyes a la main chez un allie rappeles : %s."
                        % ", ".join(self._nom_chateau(c) for c in sorted(chateaux)))
            self._canto_sauver()

    # ------------------------------------------------------------------ commandants choisis (20/12)
    def _debloques(self, liste):
        nb = getattr(self.partage, "nb_commandants", None)
        return [p for p in liste if nb is None or p <= nb]

    def _commandants_attaque(self, cid):
        """Commandants choisis pour ce chateau en cas d'attaque, dans l'ordre (pas debloques : ignores)."""
        cle = next((x for x in cles_canto() if x.startswith("ap") and id_canto(x, self.chateaux.values()) == cid),
                   str(self.chateaux[cid]["kid"]))
        return self._debloques(commandants_attaque(self.cfg, cle))

    def _commandants_canto(self):
        """({chateau: ses commandants}, {chateau: ceux choisis dans la fenetre du canto}) pour les chateaux du canto. Pas de choix
        dans la fenetre : ceux d'une attaque, sauf ceux choisis pour le canto d'un autre chateau."""
        c = canto_cfg(self.cfg)
        if c is None:
            return {}, {}
        choisis, res = {}, {}
        cids = {cle: id_canto(cle, self.chateaux.values()) for cle in horaires_canto(c)}
        for cle, v in (c.get("commandants") or {}).items():
            l = self._debloques(liste_commandants(v))
            if cids.get(cle) is not None and l:
                choisis[cids[cle]] = l
        pris = {p for l in choisis.values() for p in l}
        for cid in cids.values():
            if cid is not None:
                l = choisis.get(cid) or [p for p in self._commandants_attaque(cid) if p not in pris]
                if l:
                    res[cid] = l
        return res, choisis

    def _commandants_attendus(self, cid, t):
        """Commandants choisis pour ce chateau tant qu'aucun soldat n'est parti : canto commence (choix de la fenetre du canto) ou
        vraie attaque. Sinon []."""
        if self._canto_seul(cid, t):
            k = self.cantos[cid]
            if t >= k["fin"] or not k["rappel"] and (self.envois.get(cid) or cid in self.vide_a):
                return []
            return self._commandants_canto()[1].get(cid, [])
        if (self.envois.get(cid) or cid in self.vide_a or cid in self.couverts
                or not any(a["cid"] == cid and not a.get("canto") and a["arrivee"] > t for a in self._actives(t))):
            return []
        return self._commandants_attaque(cid)

    def _attend_commandant(self, cid, t, limite):
        """Instant du retour a attendre avant d'envoyer les soldats de ce chateau, ou None. Si un seul des commandants choisis est
        la, rien a attendre : il part tout de suite, le reste des soldats avec d'autres. Si aucun n'est la :
          - canto : les soldats attendent le premier qui revient, aussi longtemps qu'il faut ;
          - vraie attaque : seulement si son retour est connu et avant `limite` (2 min avant l'attaque)."""
        canto = self._canto_seul(cid, t)
        libre_a = self.partage.libre_a
        retours = [libre_a.get(p, 0) for p in self._commandants_attendus(cid, t)
                   if canto or self.retour_inconnu.get(p) != libre_a.get(p, 0)]
        if not retours or min(retours) <= t or not canto and min(retours) > limite:
            return None
        return min(retours)

    def commandants_gardes(self):
        """Partage : les autres modules ne prennent pas les commandants choisis pour un chateau attaque, ou dont le canto a
        commence, tant que ses soldats ne sont pas partis (sinon ils repartiraient en attaque avant chaque envoi)."""
        t = self.horloge()
        cids = set(self.cantos) | {a["cid"] for a in self._actives(t)}
        return {p for cid in cids for p in self._commandants_attendus(cid, t)}

    def _noter_attente_commandant(self, cid, liste):
        t = self.horloge()
        siens = self._commandants_attendus(cid, t)
        if not siens:                                      # partis, ou canto fini
            self.attente_cmd.pop(cid, None)
            return
        prochaine = min((a["arrivee"] for a in liste if a["arrivee"] > t), default=t)
        retour = self._attend_commandant(cid, t, self._au_plus_tard(prochaine))
        if retour is None or retour - t < 5:
            return                                         # entre deux essais : message garde ; quelques secondes : pas de message
        canto = self._canto_seul(cid, t)
        if self.attente_cmd.get(cid) is None or abs(self.attente_cmd[cid] - retour) > (600 if canto else 60):
            un = len(siens) == 1
            qui = "le commandant %d choisi est parti ailleurs" % siens[0] if un else (
                "les commandants %s choisis sont partis ailleurs" % ";".join(map(str, siens)))
            if canto:
                self._noter("   %s : canto : %s : les soldats attendent %s (dans %s au plus tard)."
                            % (self._nom_chateau(cid), qui, "son retour" if un else "le premier qui revient", duree(retour - t)))
            else:
                self._noter("   %s : %s, %s dans %s, a temps avant l'attaque : les soldats l'attendent (en cas de retard, ils "
                            "partent avec un autre)." % (self._nom_chateau(cid), qui, "retour" if un else "le premier revient",
                                                         duree(retour - t)))
        self.attente_cmd[cid] = retour

    def _a_renvoyer(self, cid):
        """Le chateau est a vider de nouveau (nouvel horaire du canto) : oublie l'envoi precedent."""
        for d in (self.vide_a, self.echecs, self.verif):
            d.pop(cid, None)
        self.abri_ok.discard(cid)

    def _relais_possible(self, cid, t):
        """Rappel avant le nouvel envoi : pas pendant que le joueur a la main, et jamais si une vraie attaque arrive avant que les
        soldats aient le temps de rentrer et de repartir (ils restent a l'abri ; rappel apres elle)."""
        if self._a_la_main():
            return False
        retour = max([min(t - e["depart"], e["tt"]) for e in self.envois.get(cid, [])] or [0])
        return all(a["arrivee"] - t > retour + RELAIS_MARGE for a in self._actives(t) if a["cid"] == cid and not a.get("canto"))

    def _canto_sauver(self):
        """Cantos en cours dans un fichier : apres une relance (coupure, plantage), le bot les reprend (rappel a la fin compris)."""
        if not self.fichier_canto:
            return
        d = {"fait": [list(x) for x in sorted(self.canto_fait)[-60:]]}        # 14 horaires par jour au plus
        if self.cantos:
            d["cantos"] = {str(c): dict(k, envois=self.envois.get(c, []), retour=self.retours.get(c, 0)) for c, k in self.cantos.items()}
        # 26/12 : soldats a l'abri d'une vraie attaque et attaques en cours (avant : oublies apres une relance)
        abris = {str(c): l for c, l in self.envois.items() if l and c not in self.cantos}
        if abris:
            d["abris"] = abris
        attaques = {str(m): dict(a, arrivee=round(a["arrivee"]), vue=round(a["vue"])) for m, a in self.attaques.items()
                    if not a.get("canto") and a["defendue"]}
        if attaques:
            d["attaques"] = attaques
        if self.muets:
            d["muets"] = self.muets
        texte = json.dumps(d, sort_keys=True)
        if texte == self.canto_ecrit:
            return
        try:
            tmp = self.fichier_canto + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(texte)
            os.replace(tmp, self.fichier_canto)
            self.canto_ecrit = texte
            self.partage.sauver_etats()                  # 29/12 : heure de retour changee : aussi dans les fichiers des autres modules
        except OSError:
            pass

    def _canto_relire(self):
        if not self.fichier_canto:
            return
        try:
            with open(self.fichier_canto, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict):
            return
        t = self.horloge()
        for x in d.get("fait") or []:
            if isinstance(x, (int, float)):              # fichier d'avant le 20/12 : l'horaire valait pour tous ses chateaux
                self.canto_fait.update((x, cid) for cid in self.chateaux)
            elif isinstance(x, list) and len(x) == 2 and all(isinstance(v, (int, float)) for v in x):
                self.canto_fait.add(tuple(x))
        cantos, ancien = d.get("cantos"), d.get("canto")
        if not isinstance(cantos, dict):
            cantos = {}
            if isinstance(ancien, dict):                # fichier d'avant le 19/12 : un seul canto pour tous ses chateaux
                for x in ancien.get("cids") or []:
                    cantos[str(x)] = {"debut": ancien.get("debut", t), "fin": ancien.get("fin"),
                                      "envois": (ancien.get("envois") or {}).get(str(x))}
        for cle, c in cantos.items():
            cid = int(cle) if str(cle).lstrip("-").isdigit() else None
            if (cid not in self.chateaux or not isinstance(c, dict) or not isinstance(c.get("fin"), (int, float))
                    or c["fin"] + MARGE_RAPPEL + 3600 < t):
                continue
            env = [e for e in c.get("envois") or [] if isinstance(e, dict) and isinstance(e.get("mid"), int)]
            debut = c.get("debut") if isinstance(c.get("debut"), (int, float)) else t
            self.cantos[cid] = {"debut": debut, "fin": c["fin"], "rappel": c.get("rappel") is True and bool(env)}
            if c["fin"] + MARGE_RAPPEL > t:
                self._canto_attaque(cid, c["fin"], t)
            if isinstance(c.get("retour"), (int, float)) and c["retour"] > t:
                self.retours[cid] = c["retour"]         # soldats rappeles, pas encore rentres : l'envoi attend leur retour
            if env:
                self.envois[cid] = env
                self.mids_abri.update(e["mid"] for e in env)
                self.vide_a[cid] = t                    # deja vide : les soldats recrutes depuis restent au chateau
                self.abri_ok.add(cid)
                for e in env:
                    self.partage.libre_a[e["pos"]] = max(self.partage.libre_a.get(e["pos"], 0), e["depart"] + 12 * 3600)
        self._abris_relire(d, t)
        if self.cantos:
            self._noter("CANTO PROGRAMME en cours repris (%s)." % ", ".join(
                "%s jusqu'a %s" % (self._nom_chateau(x), hm(k["fin"])) for x, k in self.cantos.items()))

    def _abris_relire(self, d, t):
        """26/12 : apres une relance : soldats a l'abri d'une vraie attaque (rappeles quand elle est passee) et attaques."""
        for m, a in (d.get("attaques") if isinstance(d.get("attaques"), dict) else {}).items():
            try:
                if a["cid"] in self.chateaux and a["arrivee"] > t - RAPPEL_MAX:
                    compo = tuple(a["compo"]) if a.get("compo") else None
                    self.attaques[int(m)] = {"cid": a["cid"], "kid": a["kid"], "arrivee": a["arrivee"], "gs": a.get("gs"),
                                             "compo": compo, "defendue": True, "vue": a["vue"], "tardive": bool(a.get("tardive")),
                                             "joueur": False, "reprise": False}
            except (KeyError, TypeError, ValueError):
                continue
        for cle, l in (d.get("abris") if isinstance(d.get("abris"), dict) else {}).items():
            try:
                cid = int(cle)
                env = [e for e in l if isinstance(e["mid"], int) and fin_stationnement(e) > t and isinstance(e["pos"], int)]
            except (KeyError, TypeError, ValueError):
                continue
            if cid not in self.chateaux or not env or cid in self.envois:
                continue
            for e in env:
                e.pop("rappel_a", None)
                e.pop("essais", None)
                self.partage.libre_a[e["pos"]] = max(self.partage.libre_a.get(e["pos"], 0), e["depart"] + 12 * 3600)
            self.envois[cid] = env
            self.mids_abri.update(e["mid"] for e in env)
            self.reprise_abris = True
            self._noter("SOLDATS DEJA A L'ABRI avant la relance (%s) : ils seront rappeles quand plus aucune attaque n'arrive."
                        % self._nom_chateau(cid))
        self.muets = [e for e in d.get("muets") or [] if isinstance(e, dict) and e.get("cid") in self.chateaux
                      and all(k in e for k in ("lid", "pos", "x", "y", "t", "wt")) and e["t"] + CDS_MUET > t]

    # ------------------------------------------------------------------ porte : quand, et combien par jour (21/12)
    def _portes_relire(self):
        if not self.fichier_portes:
            return {}
        try:
            with open(self.fichier_portes, encoding="utf-8") as f:
                d = json.load(f)
            return {int(c): [x for x in l if isinstance(x, (int, float))] for c, l in d.items() if isinstance(l, list)}
        except (OSError, ValueError, AttributeError):
            return {}

    def _portes_du_jour(self, cid, t):
        jour = time.localtime(t)[:3]
        return sum(1 for x in self.portes_ouvertes.get(cid, []) if time.localtime(x)[:3] == jour)

    def _compter_porte(self, cid):
        t = self.horloge()
        self.portes_ouvertes.setdefault(cid, []).append(t)
        if cid in self.portes_semaine:
            self.portes_semaine[cid] = (self._portes_de_la_semaine(cid, t) + 1, t)
        self.portes_ouvertes = {c: [x for x in l if x > t - 8 * 86400] for c, l in self.portes_ouvertes.items()}
        if not self.fichier_portes:
            return
        try:
            with open(self.fichier_portes + ".tmp", "w", encoding="utf-8") as f:
                json.dump({str(c): l for c, l in self.portes_ouvertes.items() if l}, f)
            os.replace(self.fichier_portes + ".tmp", self.fichier_portes)
        except OSError:
            pass

    def _portes_de_la_semaine(self, cid, t):
        """Portes deja ouvertes cette semaine (depuis lundi) sur ce chateau : le compteur du jeu (portes ouvertes a la main comprises),
        sinon celles ouvertes par le bot."""
        n, lu = self.portes_semaine.get(cid, (None, 0))
        if n is not None:
            return n if semaine(lu) == semaine(t) else 0
        return sum(1 for x in self.portes_ouvertes.get(cid, []) if semaine(x) == semaine(t))

    def _limite_atteinte(self, cid, t):
        """Limite du joueur atteinte sur ce chateau -> "2 porte(s) par semaine" (texte), sinon ""."""
        s, j = self.cfg.get("porte_max_semaine"), self.cfg.get("porte_max_jour")
        if s and self._portes_de_la_semaine(cid, t) >= s:
            return "%d porte(s) par semaine" % s
        return "%d porte(s) par jour" % j if j and self._portes_du_jour(cid, t) >= j else ""

    def _rubis(self):
        """Rubis du compte (dernier stock annonce par le jeu), ou None s'il n'est pas connu."""
        n = (getattr(self.jeu, "monnaies", None) or {}).get("C2", getattr(self.partage, "rubis", None))
        return n if isinstance(n, (int, float)) and not isinstance(n, bool) else None

    def _prix_refuse(self, prix):
        """Raison de ne pas payer ce prix (texte), ou "" : rien n'est encore paye, le jeu vient seulement d'annoncer le prix."""
        s = self.cfg.get("porte_max_semaine")
        if s and prix > prix_porte(s):
            return "le jeu demande %d rubis, plus que la porte numero %d de la semaine (%d rubis), ta limite" % (prix, s, prix_porte(s))
        if not limites_portes(self.cfg) and prix > PRIX_PORTE_MAX:   # reglages d'avant le 21/12
            return "le jeu demande %d rubis (plus de %d)" % (prix, PRIX_PORTE_MAX)
        rubis = self._rubis()
        if rubis is not None and rubis < prix:
            return "pas assez de rubis (elle coute %d, il t'en reste %d)" % (prix, rubis)
        return ""

    def _porte_permise(self, cid, t):
        return self.cfg["porte"] and self.porte.get(cid, 0) <= t and not self._limite_atteinte(cid, t)

    def _rentrent_trop_juste(self, cid, prochaine):
        """Soldats sortis de l'abri, rentres (ou qui rentrent) au chateau avant l'attaque et pas encore repartis."""
        return [r for r in self.rentrees.values() if r["cid"] == cid and r.get("abri") and r["arrivee"] <= prochaine + MARGE_RETOUR]

    def _porte_directe(self, cid, t):
        """Secondes avant l'attaque a partir desquelles la porte est ouverte sans essayer d'envoyer les soldats."""
        presses = {a["cid"] for a in self._actives(t) if t < a["arrivee"] <= t + 45 and not a.get("canto") and a["cid"] != cid
                   and a["cid"] not in self.couverts and a["cid"] not in self.abri_ok and a["cid"] not in self.envois}
        return min(self.cfg.get("secondes_porte", SECONDES_PORTE), PORTE_DIRECTE + PORTE_PLUSIEURS * len(presses))

    def _porte_due(self, cid, liste, t):
        """Faut-il ouvrir la porte maintenant ? -> raison (texte) ou None. Jamais quand tous les soldats sont partis."""
        reelles = [a["arrivee"] for a in liste if not a.get("canto") and a["arrivee"] > t]
        if not reelles or self.porte_fin.get(cid, 0) > min(reelles):
            return None                                     # canto seul : jamais de porte ; ou deja ouverte a ce moment-la
        reste, sp = min(reelles) - t, self.cfg.get("secondes_porte", SECONDES_PORTE)
        directe = self._porte_directe(cid, t)
        if reste <= directe:
            rentrent = self._rentrent_trop_juste(cid, min(reelles))
            if rentrent:
                return ("les soldats rentrent de l'abri juste avant l'attaque (elle arrive dans %d s) : pas le temps de les renvoyer"
                        % reste)
        if reste > sp or cid in self.abri_ok:
            return None
        raison = self.echecs.get(cid)
        if cid in self.envois and raison in (None, "infos"):
            return None                                     # soldats deja a l'abri
        if raison is not None:
            return "les soldats n'ont pas pu partir, attaque dans %d s" % reste
        return "attaque dans %d s : pas le temps d'envoyer les soldats" % reste if reste <= directe else None

    async def _porte_si_besoin(self, cid, liste):
        """Ouvre la porte si c'est necessaire et permis. -> vrai si elle vient d'etre ouverte."""
        t = self.horloge()
        raison = None if cid in self.couverts else self._porte_due(cid, liste, t)
        if raison is None or not self.cfg["porte"]:
            return False
        limite = self._limite_atteinte(cid, t)
        if limite:
            if cid not in self.limite_note:
                self.limite_note.add(cid)
                self._noter("   %s : %s, mais la limite de %s est atteinte : porte NON ouverte, le bot essaie "
                            "seulement d'envoyer les soldats." % (self._nom_chateau(cid), raison, limite))
            return False
        if not self._porte_permise(cid, t):
            return False
        self._noter("   %s : %s." % (self._nom_chateau(cid), raison))
        await self._ouvrir_porte(cid)
        ouverte = self.porte_fin.get(cid, 0) > self.horloge()
        if ouverte and self.porte_fin[cid] >= max(a["arrivee"] for a in liste) + 10:
            self.couverts.add(cid)
            self.porte_note.add(cid)
        return ouverte

    # ------------------------------------------------------------------ passage
    async def cycle(self):
        self.presse_depuis = None
        rel = getattr(self.jeu, "relever", None)
        if rel is not None:
            # 26/12 : TOUJOURS. Avant : seulement avec une attaque deja connue ; quand les autres modules attendaient, une nouvelle
            # attaque n'etait vue qu'a leur prochaine demande au jeu (jamais avec la defense toute seule)
            await rel()
        self._absorber()
        await self._lire_mouvements()
        await self._reprendre_a_la_main()                # 31/12 : option : soldats envoyes a la main rappeles au lancement
        t = self.horloge()
        self._canto(t)                                   # 10/12 : canto programme (demarrage a l'heure, fin)
        par_chateau = self._par_chateau(t)
        geres = self._geres()                            # 04/12 : le joueur joue -> seulement les chateaux repris en main
        # le chateau dont l'attaque arrive en premier d'abord (21/12)
        agir = {cid: liste for cid, liste in sorted(par_chateau.items(), key=lambda x: min(a["arrivee"] for a in x[1])) if geres(cid)}
        for cid, liste in agir.items():                  # 21/12 : portes urgentes avant toute autre demande au jeu
            if self.porte_lue.get(cid, float("-inf")) + 70 > t:      # (sinon : deja ouverte a la main ? lu juste apres)
                await self._protege(cid, self._porte_si_besoin(cid, liste))
        for cid, liste in agir.items():                  # porte deja ouverte jusqu'apres l'attaque : rien a faire, pas de pause
            (self.couverts.add if await self._protege(cid, self._porte_couvre(cid, liste)) else self.couverts.discard)(cid)
        self._maj_pauses(t)
        for cid, liste in agir.items():
            await self._protege(cid, self._defendre(cid, liste), envoi=True)
            for autre, siennes in agir.items():          # ce chateau, et les autres dont l'attaque s'est rapprochee entre-temps
                await self._protege(autre, self._porte_si_besoin(autre, siennes))
        for cid in list(self.envois):
            if geres(cid) and self._rappel_du(cid, self.horloge()):
                await self._protege(cid, self._rappeler(cid))
        t = self.horloge()
        self.reprises = {c for c in self.reprises if c in self.envois or any(a["cid"] == c for a in self._actives(t))}
        for mid in [m for m, a in self.attaques.items() if a["arrivee"] + self._marge(a) + 60 < t]:
            del self.attaques[mid]
        for cid in [c for c in self.echecs if c not in par_chateau]:
            del self.echecs[cid]
        for cid in [c for c in self.abri_ok if c not in par_chateau]:
            self.abri_ok.discard(cid)
        for cid in [c for c in self.verif if c not in par_chateau]:
            del self.verif[cid]
        for cid in [c for c in self.vide_a if c not in par_chateau]:
            del self.vide_a[cid]
        for cid in [c for c in self.attente_note if c not in par_chateau]:
            del self.attente_note[cid]
        for cid in [c for c in self.attente_cmd if c not in par_chateau]:
            del self.attente_cmd[cid]
        self.porte_note &= set(par_chateau)
        self.limite_note &= set(par_chateau)
        self.couverts &= {a["cid"] for a in self._actives(t)}
        self._canto(t)
        self._maj_pauses(t)
        self._canto_sauver()
        return PAUSE_ATTAQUE if (par_chateau or self.envois) else PAUSE_CALME

    async def _defendre(self, cid, liste):
        if cid in self.couverts or await self._protege(cid, self._porte_si_besoin(cid, liste)) and cid in self.couverts:
            return
        premiere = min(a["arrivee"] for a in liste)
        envoyer, prefere, attente = self._decision(cid, liste, self.horloge())
        self._noter_attente(cid, attente)
        if attente is None:
            self._noter_attente_commandant(cid, liste)
        if envoyer:
            await self._mettre_a_l_abri(cid, max(a["arrivee"] for a in liste), premiere, prefere=prefere)

    async def _protege(self, cid, action, envoi=False):
        """26/12 : une erreur imprevue sur un chateau n'empeche pas de defendre les autres ; ce chateau : nouvel essai (et la porte,
        si elle est permise). Chrome muet ou perdu : le lanceur s'en occupe."""
        try:
            return await action
        except (asyncio.TimeoutError, T.ErreurCDP, ArretModule):
            raise
        except Exception as ex:
            if T.connexion_fermee(ex):
                raise
            self._erreur("chateau", ex)
            if envoi and cid not in self.vide_a:
                self._echec(cid, "erreur")
                self.verif[cid] = self.horloge()
            return False

    def _noter_attente(self, cid, attente):
        """Message (une fois, et quand l'heure prevue change) : le bot attend le retour d'armees avant d'envoyer."""
        if attente is None:
            if self.attente_note.get(cid) is not None:
                self.attente_note[cid] = None
            return
        nb, derniere, principal = attente
        cle = (nb, int(derniere) // 5, principal)
        if self.attente_note.get(cid) == cle:
            return
        self.attente_note[cid] = cle
        dans = duree(max(0, derniere - self.horloge()))
        if principal and self._canto_seul(cid, self.horloge()):
            self._noter("   %s : canto : %d armee(s) en route (la derniere rentre dans %s) : tous les soldats partiront ensemble "
                        "a son retour." % (self._nom_chateau(cid), nb, dans))
        elif principal:
            self._noter("   %s : %d armee(s) du bot rentrent avant l'attaque (la derniere dans %s) : tous les soldats partiront "
                        "ensemble a son retour." % (self._nom_chateau(cid), nb, dans))
        else:
            self._noter("   %s : armee(s) rentree(s) depuis l'envoi ; %d encore en route (la derniere dans %s) : leurs soldats "
                        "partiront ensemble a son retour." % (self._nom_chateau(cid), nb, dans))

    async def _lire_portes(self, delai=15):
        """dcl : OGT = secondes de porte ouverte restantes de chaque chateau (capture du 08/11 : OGT = fin de l'ouverture) ;
        OGC = portes ouvertes depuis lundi, elles font monter le prix (code du jeu, 27/12)."""
        rep = await self._demander("dcl", {"CD": 1}, delai=delai)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        if not isinstance(d, dict):
            return False
        t = self.horloge()
        for k in d.get("C") or []:
            for a in (k.get("AI") or []) if isinstance(k, dict) else []:
                if isinstance(a, dict) and a.get("AID") in self.chateaux:
                    ogt = a.get("OGT")
                    self.porte_lue[a["AID"]] = t
                    ogc = a.get("OGC")
                    if isinstance(ogc, (int, float)) and not isinstance(ogc, bool) and ogc >= 0:
                        self.portes_semaine[a["AID"]] = (int(ogc), t)
                    if isinstance(ogt, (int, float)) and ogt > 0:
                        self.porte_fin[a["AID"]] = max(self.porte_fin.get(a["AID"], 0), t + ogt)
        return True

    async def _porte_couvre(self, cid, liste):
        """Vrai si la porte du chateau est deja ouverte jusqu'apres l'arrivee de TOUTES les attaques (marge 10 s) : inutile
        d'envoyer les soldats. Une attaque qui arrive apres la fin de la porte -> faux (les soldats partent)."""
        if self.porte_lue.get(cid, float("-inf")) + 60 <= self.horloge() and cid not in self.envois:
            # attaque proche (21/12) : 3 s au plus (1,5 s a la fin), chaque seconde compte ; pas de reponse : nouvel essai dans 10 s
            reste = min(a["arrivee"] for a in liste) - self.horloge()
            if not await self._lire_portes(1.5 if reste <= 10 else 3 if reste <= 60 else 15):
                self.porte_lue[cid] = self.horloge() - 50
        fin = self.porte_fin.get(cid, 0)
        derniere = max(a["arrivee"] for a in liste)
        if fin >= derniere + 10:
            if cid not in self.porte_note:
                self.porte_note.add(cid)
                self._noter("   porte deja ouverte sur %s encore %s (l'attaque arrive avant la fin) : soldats gardes au chateau."
                            % (self._nom_chateau(cid), duree(fin - self.horloge())))
            self.abri_ok.add(cid)
            return True
        if fin > self.horloge() and cid not in self.porte_note:
            self.porte_note.add(cid)
            self._noter("   porte ouverte sur %s mais elle se ferme %s avant l'attaque : les soldats partent quand meme."
                        % (self._nom_chateau(cid), duree(derniere - fin)))
        return False

    # ------------------------------------------------------------------ alliance : membre en protection le plus proche
    async def _lire_alliance(self, valide=ALLIANCE_VALIDE, delai=10):
        if self.alliance is not None and self.horloge() - self.alliance_lue < valide:
            return self.alliance
        rep = await self._demander("ain", {"AID": self.moi["AID"]}, delai=delai)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        membres = ((d or {}).get("A") or {}).get("M") if isinstance(d, dict) else None
        if isinstance(membres, list):
            self.alliance, self.alliance_lue = membres, self.horloge()
        return self.alliance or []

    async def protege_le_plus_proche(self, kid, x, y, jusqua=None, valide=ALLIANCE_VALIDE, delai=10, sauf=()):
        """(distance, {"nom", "x", "y", "oid", "fin"}) du chateau le plus proche d'un membre en protection sur ce monde, ou None.
        jusqua (21/12) : la protection doit durer jusque-la ; aucun membre protege assez longtemps : celui dont elle dure le plus.
        sauf (26/12) : {(monde, x, y)} refuses par le jeu il y a peu."""
        assez, autres = [], []
        membres, t = await self._lire_alliance(valide, delai), self.horloge()
        for m in membres:
            if not isinstance(m, dict) or m.get("OID") == self.moi["OID"] or not (isinstance(m.get("RPT"), (int, float)) and m["RPT"] > 0):
                continue
            fin = self.alliance_lue + m["RPT"]              # RPT : secondes de protection restantes au moment de la lecture
            if fin <= t:
                continue
            for e in m.get("AP") or []:
                if (isinstance(e, list) and len(e) >= 4 and e[0] == kid and isinstance(e[2], int) and isinstance(e[3], int)
                        and (kid, e[2], e[3]) not in sauf):
                    c = (math.hypot(e[2] - x, e[3] - y), {"nom": m.get("N") or "?", "x": e[2], "y": e[3], "oid": m.get("OID"), "fin": fin})
                    (assez if jusqua is None or fin >= jusqua else autres).append(c)
        if assez:
            return min(assez, key=lambda c: c[0])
        return min(autres, key=lambda c: (-c[1]["fin"], c[0])) if autres else None

    async def _abri(self, kid, x, y, jusqua=None, valide=ALLIANCE_VALIDE, delai=10, sauf=()):
        """Membre protege (voir protege_le_plus_proche) ; 26/12 : aucun -> chateau du membre le plus proche qui ne se fait pas
        attaquer ("fin" : None), ou None. Un membre attaque ailleurs seulement s'il n'y a que ca."""
        t = self.horloge()                                   # (un allie sur qui une attaque arrive : jamais, meme en protection)
        vises = {(a["kid"], a["x"], a["y"]) for a in self.autres_attaques.values() if a["arrivee"] > t}
        cible = await self.protege_le_plus_proche(kid, x, y, jusqua, valide, delai, set(sauf) | vises)
        if cible is not None:
            return cible
        if self.horloge() - self.mouvements_lus > MOUVEMENTS_FRAIS:
            await self._demander_mouvements(min(delai, 6))
        attaques = list(self.autres_attaques.values())
        joueurs = {a["oid"] for a in attaques}
        cases = {(a["kid"], a["x"], a["y"]) for a in attaques}
        choix = []
        for m in self.alliance or []:
            if not isinstance(m, dict) or m.get("OID") == self.moi["OID"]:
                continue
            for e in m.get("AP") or []:
                if (isinstance(e, list) and len(e) >= 4 and e[0] == kid and isinstance(e[2], int) and isinstance(e[3], int)
                        and (kid, e[2], e[3]) not in sauf and (kid, e[2], e[3]) not in cases):
                    choix.append((m.get("OID") in joueurs, math.hypot(e[2] - x, e[3] - y),
                                  {"nom": m.get("N") or "?", "x": e[2], "y": e[3], "oid": m.get("OID"), "fin": None}))
        return min(choix, key=lambda c: c[:2])[1:] if choix else None

    # ------------------------------------------------------------------ commandant VIP (26/12)
    async def _vip_gratuits(self, delai=4):
        """Commandants VIP encore gratuits aujourd'hui. Pas de reponse claire du jeu : 0 (jamais de rubis depenses)."""
        if not self.niveaux_vip:
            return 0
        rep = await self._demander("vip", {}, delai=delai)
        return (vip_restants(rep[2], self.niveaux_vip) or 0) if rep and rep[1] == 0 else 0

    async def _a_essayer(self, d, cid, libres, delai):
        """Commandants a essayer dans l'ordre, demandes un par un tant qu'il reste des soldats : ceux qui sont libres, puis le
        commandant VIP gratuit, puis (attaque) ceux dont le retour est estime : le jeu dit s'ils sont deja la."""
        for x in libres:
            yield x
        gratuits = await self._vip_gratuits(delai)
        for _ in range(min(gratuits, DERNIER_RECOURS)):
            avant = self.nb_abris
            yield 0, {"ID": LID_VIP}
            if self.nb_abris == avant:
                break                                        # refuse : pas la peine d'insister
        if not self._canto_seul(cid, self.horloge()):
            deja = {pos for pos, _ in libres} | {e["pos"] for l in self.envois.values() for e in l}
            reste = [(pos, c) for pos, c in enumerate(tours.positions_commandants(d), 1) if isinstance(c.get("ID"), int) and pos not in deja]
            for x in sorted(reste, key=lambda pc: (self.partage.libre_a.get(pc[0], 0), pc[0]))[:DERNIER_RECOURS]:
                yield x

    # ------------------------------------------------------------------ envoi des soldats
    def _commandants_libres(self, rep_sdi, cid, prefere=None, presse=False):
        """Commandants libres, dans l'ordre d'utilisation (numeros = ordre d'affichage du jeu). 20/12 : memes regles pour une
        attaque et pour le canto :
          1. ceux choisis pour ce chateau, dans l'ordre ecrit ;
          2. ceux qu'aucun module n'utilise ; 3. ceux du seul module tours ; 4. ceux des autres modules.
        Ceux choisis pour un autre chateau passent apres les autres : a egalite pour une attaque (un commandant peut servir a
        plusieurs mondes), en dernier pour le canto (ils partiraient pour des heures). Ceux choisis pour le CANTO d'un autre
        chateau (ses soldats les attendraient) : en dernier pour une attaque, jamais pour un canto.
        prefere : commandant de l'armee qui vient de rentrer (la, meme si son retour n'est pas encore note) ; a egalite il passe
        devant, et dans les 30 dernieres secondes (presse) devant tous les autres."""
        t = self.horloge()
        cmds = tours.positions_commandants(rep_sdi)
        pris = {e["pos"] for liste in self.envois.values() for e in liste}
        modules = {p for liste in self.partage.commandants.values() for p in liste}
        autres = {p for nom, liste in self.partage.commandants.items() if nom != tours.ModuleTours.NOM_MODULE for p in liste}
        canto = self._canto_seul(cid, t)
        effectifs, choisis = self._commandants_canto()
        siens = effectifs.get(cid, []) if canto else self._commandants_attaque(cid)
        reserves = {p for x, l in (effectifs if canto else choisis).items() if x != cid for p in l} - set(siens)
        ailleurs = {p for x in self.chateaux if x != cid for p in self._commandants_attaque(x)} - set(siens)
        libres = [(pos, c) for pos, c in enumerate(cmds, 1)
                  if isinstance(c.get("ID"), int) and pos not in pris and not (canto and pos in reserves)
                  and (self.partage.libre_a.get(pos, 0) <= t or (prefere is not None and c["ID"] == prefere))]

        def ordre(pc):
            pos, revenu = pc[0], prefere is not None and pc[1]["ID"] == prefere
            return (presse and not revenu, siens.index(pos) if pos in siens else len(siens), pos in reserves,
                    canto and pos in ailleurs, (pos in modules) + (pos in autres), pos in ailleurs, not revenu, pos)
        return sorted(libres, key=ordre)

    async def _ouvrir_chateau(self, cid, kid, delai=5):
        """Ouvre le chateau attaque (jca), comme le jeu quand on le choisit, avant de demander les infos de soutien (sdi). sdi ne
        donne pas le monde : le jeu lit ses coordonnees dans le monde du dernier chateau ouvert, et les autres modules (tours,
        recrutement, achats) en ouvrent dans tous les mondes. Le 20/11 : avant-postes du feu, du glacier et des sables refuses
        en boucle (codes 203 INVALID_AREA et 6 INVALID_POSITION, une fenetre d'erreur du jeu a chaque essai)."""
        await self._demander("jca", {"CID": cid, "KID": kid}, attendu="jaa", delai=delai)

    def _echec(self, cid, raison):
        """Envoi rate. Apres un envoi reussi, un nouvel envoi rate (commandant, refus du jeu) autorise la porte ; le jeu muet sur
        les infos de soutien, non (cas du 11/11 : envoi reussi puis infos refusees -> pas de porte pour rien)."""
        self.echecs[cid] = raison
        if raison != "infos":
            self.abri_ok.discard(cid)

    def _refusees(self):
        t = self.horloge()
        self.cibles_refusees = {k: v for k, v in self.cibles_refusees.items() if v > t}
        return self.cibles_refusees

    async def _autre_cible(self, cid, p):
        """26/12 : le jeu refuse ce membre protege : mis de cote 10 min s'il y en a un autre. -> vrai s'il y en a un."""
        c = self.chateaux[cid]
        cle = (c["kid"], p["x"], p["y"])
        if await self._abri(c["kid"], c["x"], c["y"], sauf=set(self._refusees()) | {cle}) is None:
            return False
        self.cibles_refusees[cle] = self.horloge() + CIBLE_REFUSEE
        self._noter("   %s (%d,%d) refuse les soldats d'apres le jeu : essai chez un autre membre protege." % (p["nom"], p["x"], p["y"]))
        return True

    async def _mettre_a_l_abri(self, cid, fin_attaque, premiere=None, prefere=None):
        for _ in range(CIBLES_ESSAIS):
            res = await self._essayer_l_abri(cid, fin_attaque, premiere, prefere)
            if res is not None:
                break
            if (premiere if premiere is not None else fin_attaque) - self.horloge() <= PORTE_DIRECTE:
                break
        self._canto_sauver()                                 # tout de suite : un arret du bot ne doit pas faire oublier ces soldats
        return bool(res)

    async def _essayer_l_abri(self, cid, fin_attaque, premiere=None, prefere=None):
        """-> vrai / faux, ou None : membre protege refuse par le jeu, un autre est a essayer tout de suite."""
        c = self.chateaux[cid]
        debut = self.verif[cid] = self.horloge()
        rattrapage = cid in self.vide_a                 # le chateau avait deja ete vide : soldats d'armees rentrees depuis
        attente = attente_rappel(self.cfg, c["kid"])
        proche = (premiere if premiere is not None else fin_attaque) - debut
        rappel = fin_attaque + attente
        cible = await self._abri(c["kid"], c["x"], c["y"], rappel + MARGE_PROTECTION,
                                 ALLIANCE_FRAICHE if proche > 60 else ALLIANCE_VALIDE, 10 if proche > 60 else 4, sauf=set(self._refusees()))
        if cible is None and self.cibles_refusees:           # tous refuses : on recommence avec tous
            self.cibles_refusees.clear()
            cible = await self._abri(c["kid"], c["x"], c["y"], rappel + MARGE_PROTECTION, delai=4)
        if cible is None:
            if self.echecs.get(cid) != "aucun protege":
                self._noter("   IMPOSSIBLE : aucun membre de l'alliance en protection au %s, et aucun autre qui ne soit pas attaque." % nom_monde(c["kid"]))
            self._echec(cid, "aucun protege")
            return False
        dist, p = cible
        if p["fin"] is None:
            if not rattrapage:
                self._noter("   aucun membre en protection au %s : SECOURS chez l'allie le plus proche pas attaque : %s (%d,%d), a %.1f "
                            "cases. S'il se fait attaquer, les soldats sont rappeles." % (nom_monde(c["kid"]), p["nom"], p["x"], p["y"], dist))
        elif p["fin"] < rappel and not rattrapage:
            self._noter("   ATTENTION : aucun membre protege assez longtemps au %s : %s, le plus long, ne l'est plus que %s."
                        % (nom_monde(c["kid"]), p["nom"], duree(p["fin"] - self.horloge())))
        await self._ouvrir_chateau(cid, c["kid"], max(1, min(5, proche - PORTE_DIRECTE)))
        # la reponse sdi est grosse (~86 Ko) et lente quand le jeu est charge : 20 s d'attente, moins si l'attaque est proche
        sp = self.cfg.get("secondes_porte", SECONDES_PORTE)
        reste = (premiere if premiere is not None else fin_attaque) - self.horloge()
        delai = max(6, min(20, reste - sp)) if reste - sp > 6 else max(2, min(6, reste - 12))
        rep = await self._demander("sdi", {"TX": p["x"], "TY": p["y"], "SX": c["x"], "SY": c["y"]}, delai=delai)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        if not isinstance(d, dict):
            self._echec(cid, "infos")
            self._noter("   le jeu n'a pas donne les infos de soutien (%s) : nouvel essai dans quelques secondes."
                        % ("code %s" % rep[1] if rep else "pas de reponse"))
            self.verif[cid] = self.horloge() - VERIF_SOLDATS + 3
            cle = (c["kid"], p["x"], p["y"])
            self.sdi_muets[cle] = self.sdi_muets.get(cle, 0) + 1
            if self.sdi_muets[cle] >= 2:                     # deux fois de suite : peut-etre ce membre-la
                self.sdi_muets.pop(cle)
                if await self._autre_cible(cid, p):
                    return None
            return False
        self.sdi_muets.pop((c["kid"], p["x"], p["y"]), None)
        stock = combat.inventaire_depuis_adi((d.get("gui") or {}).get("I") or [])
        tous = [[w, n] for w, n in stock.items() if w in self.soldats and n > 0]
        nouveaux = {w for w in stock if self.connus and w not in self.connus} - self.inconnus_notes
        if nouveaux:                                         # 26/12 : unite plus recente que les donnees du jeu : jamais envoyee
            self.inconnus_notes |= nouveaux
            self._noter("   ATTENTION : objet(s) inconnu(s) dans %s (%s) : si ce sont des soldats, ils restent au chateau. Donnees du "
                        "jeu trop anciennes : mets le bot a jour." % (self._nom_chateau(cid), ", ".join(map(str, sorted(nouveaux)))))
        mini = self.cfg.get("min_par_type", MIN_PAR_TYPE)
        miettes = sum(n for _, n in tous if n < mini)
        tous = [[w, n] for w, n in tous if n >= mini]            # les types trop peu nombreux restent (pas de commandant gache)
        if miettes and cid not in self.envois:
            self._noter("   %d soldat(s) de types a moins de %d restent au chateau (reglage)." % (miettes, mini))
        if not tous:
            if cid not in self.envois:
                self._noter("   aucun soldat dans %s : rien a envoyer." % self._nom_chateau(cid))
            self._reussi(cid, debut)
            return True
        tous.sort(key=lambda wn: (-wn[1], wn[0]))                 # les soldats les plus nombreux d'abord
        interdits = [w for w, _ in tous if self.soldats[w] is not None and c["kid"] not in self.soldats[w]]
        n_total = sum(n for _, n in tous)
        heures = max(1, min(12, math.ceil((rappel - self.horloge() + 600) / 3600)))
        presse = premiere is not None and premiere - self.horloge() <= FENETRE_FINALE
        libres = self._commandants_libres(d, cid, prefere, presse)
        if self.simulation:
            self._noter("[SIMULATION] %d soldat(s) de %s partiraient chez %s (%d,%d), a %.1f cases, %s d'abord."
                        % (n_total, self._nom_chateau(cid), p["nom"], p["x"], p["y"], dist,
                           nom_cmd(libres[0][0]) if libres else "aucun commandant libre, commandant VIP"))
            self.envois.setdefault(cid, [])
            self._reussi(cid, debut)
            return True
        # chaque commandant emmene les 10 types de soldats les plus nombreux (pas de limite de nombre) ; s'il reste des types,
        # le commandant suivant complete.
        reste = [list(wn) for wn in tous]
        plumes = lambda: 0 if tours.sans_plumes(self.jeu) else 1      # noqa: E731  (30/12 : plus de plumes : pas de refus pour rien)
        envoyes, raison, ptt = 0, "", plumes()                   # toujours avec plumes (trajet et retour bien plus courts)
        def temps():                                             # secondes avant l'attaque, si la porte peut encore servir
            t = self.horloge()
            return (premiere if premiere is not None else fin_attaque) - t if self._porte_permise(cid, t) else 3600
        refuses = 0                                              # commandants refuses de suite, avec et sans plumes
        async for pos, cmd in self._a_essayer(d, cid, libres, 4 if proche > 60 else 2):
            essais = 0
            while reste and essais < 4 and temps() > 10:         # 21/12 : a 10 s de l'attaque, place a la porte
                armee = [list(wn) for wn in reste[:TYPES_PAR_COMMANDANT]]   # pas de limite de nombre : 10 types au plus
                rep = await self._demander("cds", {"SID": cid, "TX": p["x"], "TY": p["y"], "LID": cmd["ID"], "WT": heures, "HBW": -1,
                                                   "BPC": 0, "PTT": ptt, "SD": 0, "A": armee}, delai=max(3, min(10, temps() - 10)))
                while rep and rep[1] == 0 and not self._ma_reponse(rep[2], cid, cmd["ID"]):
                    rep = await self.jeu.attendre("cds", max(2, min(8, temps() - 10)))      # 26/12 : reponse en retard d'un envoi d'avant
                    self._absorber()
                r = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
                m = ((r or {}).get("A") or {}).get("M") if isinstance(r, dict) else None
                if not rep or rep[1] == 0 and not (isinstance(m, dict) and isinstance(m.get("MID"), int)):
                    # 26/12 : pas de reponse : les soldats sont PEUT-ETRE partis (reponse en retard ou perdue). Avant : pris pour un
                    # refus des plumes, 2e envoi, et le 1er n'etait jamais rappele. Maintenant : chateau relu dans quelques secondes,
                    # et l'envoi est reconnu a sa reponse en retard ou dans la liste des mouvements.
                    t = self.horloge()
                    self.muets.append({"cid": cid, "lid": cmd["ID"], "pos": pos, "x": p["x"], "y": p["y"], "t": t, "wt": heures})
                    self._echec(cid, "pas de reponse")
                    self.verif[cid] = t if temps() <= 60 or fin_attaque - t <= 60 else t - VERIF_SOLDATS + REESSAI_PROCHE
                    self._noter("   envoi des soldats de %s : pas de reponse du jeu : je verifie dans %d s s'ils sont partis."
                                % (self._nom_chateau(cid), REESSAI_PROCHE))
                    return bool(envoyes)
                if m is not None:
                    t = self.horloge()
                    refuses = 0
                    tt = m.get("TT") if isinstance(m.get("TT"), (int, float)) else 600
                    if not any(e["mid"] == m["MID"] for e in self.envois.get(cid, [])):     # (deja note : reponse en retard)
                        self._parti(cid, pos, m["MID"], tt, heures, t, p["x"], p["y"])
                    n = sum(q for _, q in armee)
                    envoyes += n
                    for w, q in armee:
                        for wn in reste:
                            if wn[0] == w:
                                wn[1] -= q
                    reste = [wn for wn in reste if wn[1] > 0]
                    self.nb_abris += 1
                    canto = self._canto_seul(cid, t)
                    self._noter("SOLDATS A L'ABRI%s : %d soldat(s) de %s partis avec %s chez %s (%d,%d), a %.1f "
                                "cases (trajet %s, %s)." % (" (armee rentree)" if rattrapage else "", n,
                                self._nom_chateau(cid), nom_cmd(pos), p["nom"], p["x"], p["y"], dist, duree(tt),
                                "canto jusqu'a %s" % hm(self._fin_canto(cid)) if canto else
                                "attaque dans %s" % duree(max(0, (premiere if premiere is not None else fin_attaque) - t))))
                    break                                          # ce commandant est parti : le suivant complete
                raison = "code %s" % rep[1] if rep else "pas de reponse"
                essais += 1
                if rep and rep[1] in tours.CODES_COMMANDANT_PRIS:
                    # deja parti (a la main, autre appareil...). 23/12 : le code 218 etait pris pour « plumes refusees », et les
                    # soldats partaient avec un autre commandant SANS plumes (1 h de trajet au lieu de quelques minutes) : c'est
                    # le commandant qui est refuse, le suivant part avec plumes.
                    t = self.horloge()
                    attendus = self._commandants_attendus(cid, t)
                    canto = self._canto_seul(cid, t) and pos in attendus
                    if self.partage.libre_a.get(pos, 0) <= t:            # (dernier recours : son retour estime est garde)
                        self.partage.libre_a[pos] = self.retour_inconnu[pos] = t + (COMMANDANT_ABSENT if canto else tours.COMMANDANT_PRIS)
                    if canto and all(self.partage.libre_a.get(x, 0) > t for x in attendus):     # canto : aucun des siens n'est la
                        self._echec(cid, "commandant")
                        if cid not in self.attente_cmd:
                            self._noter("   %s : canto : le jeu dit que le commandant %d choisi est deja parti : les soldats "
                                        "attendent son retour (nouvel essai toutes les %s)."
                                        % (self._nom_chateau(cid), pos, duree(COMMANDANT_ABSENT)))
                        self.attente_cmd[cid] = t + COMMANDANT_ABSENT
                        return False
                    self._noter("   commandant %d : le jeu dit qu'il est deja utilise (%s) : j'en prends un autre, toujours avec plumes."
                                % (pos, raison))
                    break                                          # attaque : le suivant, tout de suite
                if interdits and any(w in interdits for w, _ in armee):          # unite qui ne voyage pas sur ce monde
                    n_int = sum(n for w, n in reste if w in interdits)
                    reste = [wn for wn in reste if wn[0] not in interdits]
                    self._noter("   %d soldat(s) ne peuvent pas voyager sur ce monde : ils restent au chateau." % n_int)
                    interdits = []
                elif ptt == 1:
                    if rep and rep[1] == tours.CODE_SANS_MONNAIE:
                        tours.noter_sans_plumes(self.jeu)
                    ptt = 0                                        # refuse avec plumes (plus de plumes ?) : sans, plutot que rien
                    self._noter("   envoi avec plumes refuse (%s) : essai sans plumes." % raison)
                elif pos == 0:
                    ptt = plumes()                                 # commandant VIP refuse : les suivants repartent avec plumes
                    break
                else:
                    refuses += 1
                    break                                          # ce commandant ne peut pas partir : le suivant
            if not reste:
                break
            if refuses >= 2:                                       # 26/12 : deux commandants refuses : c'est peut-etre l'allie
                if await self._autre_cible(cid, p):
                    self._echec(cid, raison)
                    return None
                if refuses >= 4:
                    break                                          # inutile d'essayer les 50 : nouvel essai dans quelques secondes
        if envoyes:
            if reste:
                self._echec(cid, "incomplet")
                self._noter("   %d soldat(s) restent dans %s (plus de commandant libre ou envoi refuse) : nouvel essai dans %d s."
                            % (sum(n for _, n in reste), self._nom_chateau(cid), self._reessai(premiere, fin_attaque)))
            else:
                self._reussi(cid, debut)
                if not rattrapage:
                    self._noter("   %s est vide : plus rien a envoyer, rappel %s." % (
                        self._nom_chateau(cid), "a la fin du canto (%s)" % hm(self._fin_canto(cid)) if self._en_canto(cid)
                        else "apres l'attaque"))
            return True
        if not raison and temps() > 10:
            self._echec(cid, "commandant")
            self._noter("   IMPOSSIBLE : aucun commandant libre pour emmener les soldats de %s, et pas de commandant VIP gratuit."
                        % self._nom_chateau(cid))
            return False
        self._echec(cid, raison or "refuse")
        self._noter("   ECHEC de l'envoi des soldats de %s (%s) : nouvel essai dans %d s." % (self._nom_chateau(cid), raison,
                                                                                       self._reessai(premiere, fin_attaque)))
        return False

    def _reussi(self, cid, debut):
        """Chateau vide (soldats partis ou rien a envoyer) : les armees rentrees apres `debut` seront renvoyees."""
        self.echecs.pop(cid, None)
        self.abri_ok.add(cid)
        self.vide_a[cid] = debut
        for x in self.rentrees.values():                    # soldats rappeles deja rentres : repartis
            if x["cid"] == cid and x["arrivee"] + DELAI_ARRIVEE <= debut:
                x["abri"] = False

    def _reessai(self, premiere, fin_attaque):
        reste = (premiere if premiere is not None else fin_attaque) - self.horloge()
        return REESSAI_PROCHE if reste <= 60 else VERIF_SOLDATS

    async def _rappeler(self, cid):
        """Rappel des soldats (mcm). Le jeu repond avec le mouvement de retour : sa duree reelle (TT - PT, bonus de vitesse
        compris) est gardee ; 20/11 : l'estimation (temps deja parcouru + 30 s) donnait 4 min pour un retour de 50 s. Le retour
        est suivi comme celui d'une armee du bot : une nouvelle attaque sur ce chateau pendant le retour attend les soldats
        (ils repartent ensemble a leur arrivee) au lieu de trouver le chateau vide."""
        t = self.horloge()
        fin, exact = max(t, self.retours.get(cid, 0)), True
        menaces = self._menaces(cid, t)                      # 26/12 : allie attaque : seulement les soldats qui sont chez lui
        for e in menaces or list(self.envois.get(cid, [])):
            if e.get("rappel_a", 0) > t:
                continue
            if not menaces and not self._rappel_du(cid, self.horloge()):
                break                                        # 26/12 : nouvelle attaque vue entre deux rappels : les autres y restent
            reel = rep = None
            if not self.simulation:
                self.mcm_en_cours = e["mid"]
                try:
                    rep = await self._demander("mcm", {"MID": e["mid"]})
                finally:
                    self.mcm_en_cours = None
                if e not in self.envois.get(cid, []):        # rentre entre-temps (vu dans les mouvements)
                    fin = max(fin, self.retours.get(cid, 0))
                    continue
                if not rep or rep[1] != 0:
                    # 26/12 : nouveaux essais (avant : un seul, et les soldats restaient chez l'allie jusqu'a 12 h)
                    self._rappel_rate(cid, e, rep)
                    continue
                reel = retour_rappel(T.json_ou_none(rep[2]))
            self.envois[cid].remove(e)
            t = self.horloge()
            if reel is not None:
                reste, mid, lid = reel
                retour = reste + 2
                if mid is not None:
                    self.mids_abri.add(mid)
                self._noter_retour(cid, t + reste, lid, mid, True)
            else:
                retour, exact = min(t - e["depart"], e["tt"]) + 30, False
                if not self.simulation:
                    self._noter_retour(cid, t + retour - 30, None, e["mid"], True)
            fin = max(fin, t + retour)
            self.partage.libre_a[e["pos"]] = t + retour
        fin = self.retours[cid] = max(fin, self.retours.get(cid, 0))
        if menaces and not any(e in self.envois.get(cid, []) for e in menaces):
            if not self.envois.get(cid):
                self.envois.pop(cid, None)
            self._a_renvoyer(cid)
            self._noter("ALLIE ATTAQUE : les soldats de %s abrites chez lui sont rappeles (retour dans %s) ; si une attaque arrive "
                        "encore ici, ils repartent chez un autre." % (self._nom_chateau(cid), duree(max(0, fin - t))))
            self._canto_sauver()
            return
        if self.envois.get(cid):
            self._canto_sauver()
            return                                           # il en reste a rappeler : nouvel essai dans quelques secondes
        self.envois.pop(cid, None)
        k = self.cantos.get(cid)
        if fin <= t and not (k and k["rappel"]):
            return                                           # plus rien dehors (deja rentres, ou rappel abandonne)
        if k and k["rappel"]:
            k["rappel"] = False
            if t < k["fin"]:
                self._a_renvoyer(cid)
                self._noter("RELAIS DU CANTO sur %s : soldats rappeles (retour dans %s%s), puis renvoyes a l'abri jusqu'a %s."
                            % (self._nom_chateau(cid), duree(fin - t), "" if exact else " environ", hm(k["fin"])))
                return
        if k and t >= k["fin"]:
            self._noter("FIN DU CANTO sur %s : soldats rappeles (retour dans %s%s)."
                        % (self._nom_chateau(cid), duree(fin - t), "" if exact else " environ"))
        else:
            self._noter("RAPPEL : attaque passee sur %s, soldats rappeles (retour dans %s%s)."
                        % (self._nom_chateau(cid), duree(fin - t), "" if exact else " environ"))

    def _rappel_rate(self, cid, e, rep):
        """26/12 : rappel refuse ou sans reponse : essaye RAPPEL_ESSAIS fois, puis les soldats rentrent seuls."""
        t = self.horloge()
        raison = "code %s" % rep[1] if rep else "pas de reponse"
        if rep and rep[1] == CODE_MOUVEMENT_INCONNU:
            self.envois[cid].remove(e)
            reste = 0
            if e.get("essais"):                              # un essai d'avant est bien passe, sans reponse : ils sont sur le retour
                reste = max(0, min(e["demande"] - e["depart"], e["tt"]) - (t - e["demande"]))
                self._noter_retour(cid, t + reste, None, e["mid"], True)
                self.retours[cid] = max(self.retours.get(cid, 0), t + reste + 2)
            self.partage.libre_a[e["pos"]] = t + reste + 2
            if reste:
                self._noter("   %s : le rappel etait bien passe : soldats rentres dans %s." % (self._nom_chateau(cid), duree(reste)))
                return
            self._noter("   %s : soldats partis avec %s deja rentres d'apres le jeu." % (self._nom_chateau(cid), nom_cmd(e["pos"])))
            return
        e["essais"] = e.get("essais", 0) + 1
        e.setdefault("demande", t)
        if e["essais"] < RAPPEL_ESSAIS:
            e["rappel_a"] = t + RAPPEL_PAUSE
            if e["essais"] == 1:
                self._noter("   rappel des soldats de %s pas passe (%s) : nouvel essai toutes les %d s."
                            % (self._nom_chateau(cid), raison, RAPPEL_PAUSE))
            return
        self.envois[cid].remove(e)
        self.partage.libre_a[e["pos"]] = max(t, fin_stationnement(e))
        self._noter("   RAPPEL IMPOSSIBLE (%s, %d essais) : les soldats de %s partis avec %s rentreront seuls dans %s au "
                    "plus. Tu peux les rappeler a la main." % (raison, RAPPEL_ESSAIS, self._nom_chateau(cid), nom_cmd(e["pos"]),
                                                              duree(max(0, fin_stationnement(e) - t))))

    async def _ouvrir_porte(self, cid):
        c = self.chateaux[cid]
        if self.simulation:
            self._noter("[SIMULATION] la porte de %s serait ouverte (rubis)." % self._nom_chateau(cid))
            self.porte[cid] = self.porte_fin[cid] = self.horloge() + 6 * 3600
            return
        rep = await self._demander("mos", {"CID": cid, "KID": c["kid"], "CD": 0})
        d = T.json_ou_none(rep[2]) if rep else None
        if rep and rep[1] != 0 and isinstance(d, dict) and isinstance(d.get("CC2T"), int):
            prix = d["CC2T"]
            refus = self._prix_refuse(prix)
            if refus:
                self._noter("   porte NON ouverte sur %s : %s. Le bot essaie seulement d'envoyer les soldats."
                            % (self._nom_chateau(cid), refus))
                self.porte[cid] = self.horloge() + 600
                return
            rep = await self._demander("mos", {"cmdID": "mos", "CID": cid, "KID": c["kid"], "CD": 0, "CC2T": prix})
            d = T.json_ou_none(rep[2]) if rep else None
        else:
            prix = 0
        if rep and rep[1] == 0 and isinstance(d, dict):
            rpt = d.get("RPT") if isinstance(d.get("RPT"), (int, float)) else 6 * 3600
            self.porte[cid] = self.horloge() + rpt
            self.porte_fin[cid] = self.horloge() + rpt
            self._compter_porte(cid)
            t = self.horloge()
            suivi = ["%d%s %s" % (n, " sur %d" % self.cfg[k] if self.cfg.get(k) else "", nom) for k, n, nom in
                     (("porte_max_semaine", self._portes_de_la_semaine(cid, t), "cette semaine"),
                      ("porte_max_jour", self._portes_du_jour(cid, t), "aujourd'hui")) if self.cfg.get(k)]
            self._noter("PORTE OUVERTE sur %s (%s rubis) pendant %s : les soldats restes au chateau ne seront pas tues%s."
                        % (self._nom_chateau(cid), prix or "?", duree(rpt),
                           " (porte %s)" % ", ".join(suivi) if suivi else ""))
        else:
            self.porte[cid] = self.horloge() + 60
            self._noter("   ouverture de la porte refusee par le jeu (%s)." % ("code %s" % rep[1] if rep else "pas de reponse"))


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "defense"
LANCEUR_ETIQUETTE = "DEFENSE"
LANCEUR_CLE = ModuleDefense.NOM_MODULE
LANCEUR_PRIORITE = -10            # avant tout le reste (forteresses 0, tours 10, achats 20)


def lanceur_config(args, lire=None, sortie=print):
    cfg = tours.lire_config().get(RUBRIQUE)
    if not cfg or not config_valide(cfg):
        raise ArretModule("Module defense : reglages absents ou incomplets. Regle-le dans l'interface (page Defense), puis relance.")
    cfg = dict(cfg)
    cfg.setdefault("secondes_porte", SECONDES_PORTE)
    cfg["commandants"] = []
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume_config(cfg):
        sortie("  - " + ligne)
    return cfg


def lanceur_ressources(cfg, sortie=print):
    try:
        with open(tours.FICHIER_ITEMS, encoding="utf-8") as f:
            items = json.load(f)
        connus = {int(u["wodID"]) for u in items.get("units", []) if str(u.get("wodID", "")).isdigit()}
        vip = [(int(x["thresholdMin"]), int(x.get("freePremiumGeneralsPerDay") or 0)) for x in items.get("viplevels") or []]
        return {"soldats": charger_soldats(), "connus": connus, "vip": vip}
    except (OSError, ValueError, KeyError) as e:
        raise ArretModule("Module defense : liste des unites illisible (captures/items.json) : %s" % e)


async def lire_compte(jeu, essais=2):
    """(chateaux, {"OID", "AID"}) lus dans la reponse jaa (meme requete que le jeu a la connexion)."""
    for _ in range(essais):
        await jeu.vider()
        await jeu.envoyer("jca", {"CID": -1, "KID": 0})
        rep = await jeu.attendre("jaa", 15)
        if rep and rep[1] == 0:
            chateaux = tours.chateaux_depuis_jaa(rep[2])
            d = T.json_ou_none(rep[2]) or {}
            o = (d.get("gca") or {}).get("O") or {}
            if chateaux and isinstance(o.get("OID"), int):
                return chateaux, {"OID": o["OID"], "AID": o.get("AID"), "N": o.get("N")}
    return None, None


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    chateaux, moi = await lire_compte(jeu, essais=5)         # 26/12 : 5 essais (2 avant) : sans cette liste, pas de defense
    if not chateaux:
        raise ArretModule("Module defense : liste de tes chateaux illisible.")
    tours.noter_chateaux(chateaux)                          # coordonnees affichees dans l'interface
    if not isinstance(moi.get("AID"), int) or moi["AID"] < 0:
        raise ArretModule("Module defense : tu n'es dans aucune alliance (il faut un membre en protection pour abriter les soldats).")
    module = ModuleDefense(jeu, cfg, chateaux, moi, ressources["soldats"], partage=partage, sortie=sortie, simulation=args.simulation)
    module.connus, module.niveaux_vip = ressources.get("connus"), ressources.get("vip") or []
    sortie("")
    sortie("CHATEAUX SURVEILLES ET ABRI LE PLUS PROCHE (membre de l'alliance en protection) :")
    for c in chateaux:
        cible = await module.protege_le_plus_proche(c["kid"], c["x"], c["y"])
        sortie("  - %s : %s" % (module._nom_chateau(c["id"]), "%s (%d,%d), a %.1f cases" % (cible[1]["nom"], cible[1]["x"], cible[1]["y"], cible[0])
                                if cible else "AUCUN membre en protection sur ce monde (secours : l'allie le plus proche pas attaque)"))
    c = canto_cfg(cfg)
    choisis = sorted({p for d in (cfg.get("commandants_royaumes") or {}, (c or {}).get("commandants") or {})
                      for v in d.values() for p in liste_commandants(v)})
    if choisis:                                             # 20/12 : commandants choisis (attaque, canto) pas debloques
        if partage.nb_commandants is None:
            partage.nb_commandants = await tours.lire_nb_commandants(jeu)
        absents = tours.commandants_verrouilles(choisis, partage.nb_commandants)
        if absents:
            partage.verrouilles[LANCEUR_NOM] = absents
            sortie("ERREUR : commandant(s) %s pas debloque(s) : ton compte a %d commandants. Les soldats partiront avec d'autres "
                   "commandants." % (";".join(map(str, absents)), partage.nb_commandants))
    if c:                                                   # 10/12 : canto programme
        t = time.time()
        for k in creneaux(c):
            sortie("CANTO PROGRAMME : tous les jours a %s." % texte_creneau(k, ", ".join(
                module._nom_chateau(x) for x in chateaux_canto(k, chateaux)) or "AUCUN chateau trouve"))
        sortie("  %sprochain : %s." % ("en cours ; " if module.cantos else "", time.strftime("%d/%m %H:%M", time.localtime(prochain_canto(creneaux(c), t)))))
    return module
