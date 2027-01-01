"""Limite d'attaques par jour (23/12), commune a tous les modules.

Le jeu compte les attaques du compte dans la journee (celles faites a la main aussi) et l'envoie apres chacune : message
gai {"AC": attaques du jour, "ACTH": seuil, "ACGR": hausse}. Au-dela du seuil (3500 vu le 22/12), les pieces d'une attaque
sont multipliees par exp(ACGR x attaques en trop) : x 2 tous les 100, x 33 a 4000, x 1100 a 4500 (TravelConst.getAttackTravelCostC1).

A la limite choisie par le joueur, plus aucun module n'attaque jusqu'au lendemain ; la defense, le recrutement, les achats...
continuent. Le dernier chiffre est garde par compte dans captures/attaques_jour.json (relance du bot, interface)."""
import json
import math
import os
import time

import tours

FICHIER = os.path.join(tours.DOSSIER_CAPTURES, "attaques_jour.json")
LIMITE_MAX = 100000
LIMITE_DEFAUT = 3800                    # 01/01 : sans choix du joueur (au-dela de 3500, chaque attaque coute de plus en plus cher)
SEUIL, HAUSSE = 3500, 0.007             # valeurs vues le 22/12, tant que le jeu n'a pas donne celles du compte
NOUVEL_ESSAI = 3600                     # s : apres minuit, compteur du jeu pas encore remis a zero : une attaque par heure pour voir
ECART = 20                              # attaques de plus que la veille au plus pour dire "pas remis a zero"


def _entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def prix_multiplie(nb, seuil=SEUIL, hausse=HAUSSE):
    """Par combien le jeu multiplie les pieces d'une attaque quand `nb` attaques sont deja parties dans la journee."""
    return math.exp(min(700.0, hausse * (nb - seuil))) if nb > seuil else 1.0


def _lire_fichier(fichier):
    try:
        with open(fichier, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _jour(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def lire(compte, fichier=None, maintenant=None):
    """{"nb", "seuil", "hausse"} du compte pour aujourd'hui (interface) ; nb None : pas encore d'attaque vue aujourd'hui."""
    d = _lire_fichier(fichier or FICHIER).get(compte or "compte")
    d = d if isinstance(d, dict) else {}
    memes = d.get("jour") == _jour(time.time() if maintenant is None else maintenant)
    return {"nb": _entier(d.get("nb")) if memes else None, "seuil": _entier(d.get("seuil")) or SEUIL,
            "hausse": d["hausse"] if isinstance(d.get("hausse"), float) and 0 < d["hausse"] < 1 else HAUSSE}


class CompteurJour:
    def __init__(self, limite=None, compte="", fichier=None, horloge=time.time, sortie=print):
        self.limite, self.compte, self.fichier = limite or None, compte or "compte", fichier or FICHIER
        self.horloge, self.sortie = horloge, sortie
        self.jour, self.nb, self.veille, self.vu = _jour(horloge()), 0, 0, float("-inf")
        self.pas_remis = False                 # minuit est passe mais le jeu continue le compte de la veille
        self.annonce = self.annonce_prix = None      # jour ou la limite / la hausse du prix a ete dite
        self.seuil, self.hausse = SEUIL, HAUSSE
        d = _lire_fichier(self.fichier).get(self.compte)
        if isinstance(d, dict):
            v = lire(self.compte, self.fichier, horloge())
            self.seuil, self.hausse = v["seuil"], v["hausse"]
            if v["nb"] is not None:
                self.nb, self.pas_remis = v["nb"], d.get("pas_remis") is True
                self.vu = d["vu"] if isinstance(d.get("vu"), (int, float)) else self.vu
            else:
                self.veille = _entier(d.get("nb")) or 0

    def _nouveau_jour(self):
        jour = _jour(self.horloge())
        if jour != self.jour:
            self.jour, self.veille, self.nb, self.pas_remis = jour, self.nb, 0, False

    def ecouter(self, msg):
        """Ecouteur du jeu (Jeu.ecouteurs) : gai, ou bloc "gai" dans une autre reponse ; cra (attaque acceptee) si gai manque."""
        try:
            cmd, code, payload = msg[0], msg[1], msg[2]
        except (TypeError, IndexError):
            return
        if code != 0 or not isinstance(payload, str) or not (cmd in ("gai", "cra") or '"gai"' in payload):
            return
        d = tours.T.json_ou_none(payload)
        if not isinstance(d, dict):
            return
        gai = d if cmd == "gai" else d.get("gai")
        if isinstance(gai, dict) and _entier(gai.get("AC")) is not None:
            self.noter(gai["AC"], gai.get("ACTH"), gai.get("ACGR"))
        elif cmd == "cra" and "AAM" in d and self.horloge() - self.vu > 3:      # (gai arrive juste avant cra)
            self._nouveau_jour()
            self.noter(self.nb + 1)

    def noter(self, nb, seuil=None, hausse=None):
        self._nouveau_jour()
        if nb < self.nb:
            self.pas_remis = False             # le jeu a remis son compteur a zero
        elif self.nb == 0 and self.veille >= ECART and 0 < nb - self.veille <= ECART:
            self.pas_remis = True
        self.nb, self.vu = nb, self.horloge()
        if _entier(seuil):
            self.seuil = seuil
        if isinstance(hausse, float) and 0 < hausse < 1:
            self.hausse = hausse
        self._sauver()

    def _sauver(self):
        tout = _lire_fichier(self.fichier)
        tout[self.compte] = {"jour": self.jour, "nb": self.nb, "seuil": self.seuil, "hausse": self.hausse, "vu": self.vu, "pas_remis": self.pas_remis}
        try:
            os.makedirs(os.path.dirname(self.fichier), exist_ok=True)
            with open(self.fichier + ".tmp", "w", encoding="utf-8") as f:
                json.dump(tout, f, ensure_ascii=False)
            os.replace(self.fichier + ".tmp", self.fichier)
        except OSError:
            pass

    def atteinte(self):
        """True : plus aucune attaque pour aujourd'hui."""
        self._nouveau_jour()
        if self.limite is None or self.nb < self.limite:
            return False
        return not (self.pas_remis and self.horloge() - self.vu >= NOUVEL_ESSAI)

    def annoncer(self):
        """Une ligne par jour : limite atteinte, ou prix qui commence a monter."""
        if self.atteinte():
            if self.annonce != self.jour:
                self.annonce = self.jour
                self.sortie("LIMITE DU JOUR ATTEINTE : %d attaque(s) sur ce compte (limite choisie : %d). Plus aucune attaque %s ; la defense, le "
                            "recrutement, les achats... continuent."
                            % (self.nb, self.limite, "tant que le jeu n'a pas remis son compteur a zero (un essai par heure)" if self.pas_remis
                               else "jusqu'a minuit"))
        elif self.nb >= self.seuil and self.annonce_prix != self.jour:
            self.annonce_prix = self.jour
            self.sortie("ATTENTION : %d attaque(s) aujourd'hui : a partir de maintenant le jeu augmente le prix en pieces de chaque attaque "
                        "(x 2 toutes les %d attaques environ)." % (self.nb, round(math.log(2) / self.hausse)))
