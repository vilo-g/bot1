"""
serveurs.py : serveurs (mondes) du jeu et celui du compte (28/12).

Choix : page Compte de l'interface, garde dans captures/identifiants.json ("serveur" = numero). Rien de choisi : FR1, et la session
enregistree dans Chrome est reprise telle quelle, comme avant.

Liste : config/network/1.xml du jeu, lue le 28/12 ("instance value" = numero, "server", "zone"). Plusieurs serveurs ont la meme
adresse (ex. INT1, SK1 et GB1) : l'adresse seule ne prouve rien, il faut aussi le numero ou la zone.

Cartes, tours libres, portes ouvertes, compte des attaques... : une position n'a de sens que sur un serveur. Quand le serveur change,
ranger() met ces fichiers de cote dans captures/serveurs/<numero>/ et reprend ceux du nouveau serveur, s'il y en a.
"""
import glob
import json
import os
from collections import namedtuple

RACINE = os.environ.get("GGE_DOSSIER") or os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CAPTURES = os.path.join(RACINE, "captures")
FIN_ADRESSE = "-game.goodgamestudios.com"

Serveur = namedtuple("Serveur", "id code nom hote")      # numero, code court (console), nom affiche, debut de l'adresse

LISTE = tuple(Serveur(*x) for x in (
    (1, "INT1", "International 1", "ep-live-mz-int1-sk1-gb1"),
    (2, "DE1", "Allemagne", "ep-live-de1"),
    (3, "FR1", "France", "ep-live-fr1"),
    (4, "CZ1", "République tchèque", "ep-live-mz-cz1-es2"),
    (5, "PL1", "Pologne", "ep-live-pl1"),
    (6, "PT1", "Portugais", "ep-live-pt1"),
    (7, "INT2", "International 2", "ep-live-mz-int2-es1-it1"),
    (8, "ES1", "Espagne 1", "ep-live-mz-int2-es1-it1"),
    (9, "IT1", "Italie", "ep-live-mz-int2-es1-it1"),
    (10, "TR1", "Turquie", "ep-live-mz-tr1-nl1-bg1"),
    (11, "NL1", "Pays-Bas", "ep-live-mz-tr1-nl1-bg1"),
    (12, "HU1", "Hongrie 1", "ep-live-mz-hu1-skn1-gr1-lt1"),
    (13, "SKN1", "Nordique", "ep-live-mz-hu1-skn1-gr1-lt1"),
    (14, "RU1", "Russie", "ep-live-ru1"),
    (15, "RO1", "Roumanie", "ep-live-ro1"),
    (16, "BG1", "Bulgarie", "ep-live-mz-tr1-nl1-bg1"),
    (17, "HU2", "Hongrie 2", "ep-live-hu2"),
    (18, "SK1", "Slovaquie", "ep-live-mz-int1-sk1-gb1"),
    (19, "GB1", "Royaume-Uni", "ep-live-mz-int1-sk1-gb1"),
    (20, "BR1", "Brésil", "ep-live-br1"),
    (21, "US1", "États-Unis", "ep-live-us1"),
    (22, "AU1", "Australie", "ep-live-au1"),
    (23, "KR1", "Corée du Sud", "ep-live-mz-kr1-jp1-in1-cn1"),
    (24, "JP1", "Japon", "ep-live-mz-kr1-jp1-in1-cn1"),
    (25, "HIS1", "Amérique hispanique", "ep-live-his1"),
    (26, "IN1", "Inde", "ep-live-mz-kr1-jp1-in1-cn1"),
    (27, "CN1", "Chine", "ep-live-mz-kr1-jp1-in1-cn1"),
    (28, "GR1", "Grèce", "ep-live-mz-hu1-skn1-gr1-lt1"),
    (29, "LT1", "Lituanie", "ep-live-mz-hu1-skn1-gr1-lt1"),
    (32, "SA1", "Arabie saoudite", "ep-live-mz-sa1-ae1-eg1-arab1"),
    (33, "AE1", "Émirats arabes unis", "ep-live-mz-sa1-ae1-eg1-arab1"),
    (34, "EG1", "Égypte", "ep-live-mz-sa1-ae1-eg1-arab1"),
    (35, "ARAB1", "Ligue arabe", "ep-live-mz-sa1-ae1-eg1-arab1"),
    (36, "ASIA1", "Asie", "ep-live-mz-asia1-hant1"),
    (37, "HANT1", "Chinois traditionnel", "ep-live-mz-asia1-hant1"),
    (38, "ES2", "Espagne 2", "ep-live-mz-cz1-es2"),
    (43, "INT3", "International 3", "ep-live-int3"),
    (46, "WORLD1", "Monde 1", "ep-live-world1"),
    (49, "WORLD2", "Monde 2", "ep-live-world2"),
))
PAR_ID = {s.id: s for s in LISTE}
DEFAUT = PAR_ID[3]                    # France

MARQUE = "serveur_donnees.json"       # serveur auquel appartiennent les fichiers ci-dessous
FICHIERS = ("attaques_jour.json", "bilan.json", "carte_*.json", "chateaux.json", "corbeaux_bonus.json", "daimyo.json", "difficultes.json", "effets.json", "etat_*.json",
            "khan_*.json", "recrutement.json")


class ErreurServeur(Exception):
    pass


def valide(numero):
    return isinstance(numero, int) and not isinstance(numero, bool) and numero in PAR_ID


def zone(s):
    """Zone du jeu, ex. EmpireEx_3 (le tout premier serveur n'a pas de numero)."""
    return "EmpireEx" if s.id == 1 else "EmpireEx_%d" % s.id


def partage(s):
    """True si un autre serveur a la meme adresse."""
    return sum(x.hote == s.hote for x in LISTE) > 1


def adresse_ok(s, adr):
    return ("//" + s.hote + FIN_ADRESSE) in str(adr or "")


def de_zone(z):
    return next((s for s in LISTE if zone(s) == z), None)


def choisi():
    """-> (serveur du compte, True si le joueur l'a choisi dans la page Compte)."""
    import coffre
    n = coffre.serveur()
    return (PAR_ID[n], True) if n is not None else (DEFAUT, False)


def pour_interface():
    """[[numero, "France (FR1)"], ...] dans l'ordre alphabetique, sans tenir compte des accents."""
    import unicodedata

    def cle(s):
        return unicodedata.normalize("NFD", s.nom).encode("ascii", "ignore").decode().lower()
    return [[s.id, "%s (%s)" % (s.nom, s.code)] for s in sorted(LISTE, key=cle)]


# ============================================================================== donnees d'un serveur
def _fichiers(dossier):
    return sorted({f for m in FICHIERS for f in glob.glob(os.path.join(glob.escape(dossier), m)) if os.path.isfile(f)})


def ranger(serveur=None, captures=None):
    """Bot arrete ou pas encore connecte : met de cote les fichiers de l'ancien serveur, reprend ceux du nouveau. -> True si le
    serveur a change. Coupure au milieu : la fois suivante finit le travail (la marque est ecrite entre les deux etapes)."""
    serveur, captures = serveur or choisi()[0], captures or CAPTURES
    marque = os.path.join(captures, MARQUE)
    try:
        with open(marque, encoding="utf-8") as f:
            avant = json.load(f).get("serveur")
    except (OSError, ValueError, AttributeError):
        avant = None
    avant = avant if valide(avant) else DEFAUT.id           # avant le 28/12 : seul FR1 etait prevu
    try:
        if avant != serveur.id:
            cote = os.path.join(captures, "serveurs", str(avant))
            os.makedirs(cote, exist_ok=True)
            for f in _fichiers(captures):
                os.replace(f, os.path.join(cote, os.path.basename(f)))
            with open(marque + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"serveur": serveur.id}, f)
            os.replace(marque + ".tmp", marque)
        for f in _fichiers(os.path.join(captures, "serveurs", str(serveur.id))):
            ici = os.path.join(captures, os.path.basename(f))
            if not os.path.exists(ici):
                os.replace(f, ici)
    except OSError as e:
        raise ErreurServeur("Changement de serveur impossible : Windows garde un fichier du dossier captures (%s). Ferme ce qui "
                            "l'utilise, puis relance." % type(e).__name__)
    return avant != serveur.id
