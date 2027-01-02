#!/usr/bin/env python3
"""
comptes.py (02/01/2027) : PLUSIEURS COMPTES du jeu avec un seul dossier du bot.

- Compte 1 : le dossier du bot, comme avant (config.json, captures/, profil-chrome/). Comptes suivants : comptes/2/, comptes/3/...,
  avec les memes fichiers. Le programme et les donnees du jeu (captures/items.json) sont communs : une seule mise a jour.
- Un programme d'interface par compte (les modules du bot ne connaissent qu'un dossier a la fois), chacun sur sa page : 8770, 8771...
  et son Chrome : 9222, 9223... Celui du compte 1 est ouvert par lancer_interface.bat, les autres par la page (carte « Tes comptes »).
  Fermer la fenetre noire de l'interface les ferme tous ; les bots, eux, continuent.
- Variables donnees au programme d'un compte : GGE_DOSSIER (son dossier), GGE_ITEMS, GGE_PORT_CHROME, GGE_COMPTE (son numero),
  GGE_PAGE_BASE et GGE_CHROME_BASE (numeros du compte 1), GGE_PARENT (programme a suivre quand il se ferme).
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
PROGRAMME = os.path.normpath(os.path.join(ICI, ".."))
DOSSIER = os.path.join(PROGRAMME, "comptes")
MAX = 8
NUMERO = int(os.environ.get("GGE_COMPTE") or 1)
# dossier choisi par un autre programme (pas par ce fichier) : c'est lui qui s'occupe des comptes
ACTIF = "GGE_DOSSIER" not in os.environ or "GGE_COMPTE" in os.environ
PAGE_BASE = int(os.environ.get("GGE_PAGE_BASE") or 8770)
CHROME_BASE = int(os.environ.get("GGE_CHROME_BASE") or os.environ.get("GGE_PORT_CHROME") or 9222)
OUVERTURE_MAX = 30          # secondes pour que la page d'un compte reponde
EN_MARCHE = ("en_marche", "connexion", "coupure")
PERIME = 30                 # secondes sans nouvelles : bot arrete (comme interface.ETAT_PERIME)
_verrou = threading.Lock()


class ErreurCompte(Exception):
    """Message clair pour le joueur."""


def dossier(n):
    return PROGRAMME if n == 1 else os.path.join(DOSSIER, str(n))


def numeros():
    return [1] + [n for n in range(2, MAX + 1) if os.path.isdir(dossier(n))]


def _lire(*chemin):
    try:
        with open(os.path.join(*chemin), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def reglages(n):
    return _lire(dossier(n), "config.json")


def identite(n):
    """(pseudo, numero du serveur ou None)."""
    c = _lire(dossier(n), "captures", "identifiants.json")
    p = c.get("pseudo") or reglages(n).get("pseudo")
    return (p.strip() if isinstance(p, str) else ""), c.get("serveur")


def nom(n):
    return identite(n)[0] or "Compte %d" % n


def en_marche(n, maintenant=None):
    e = _lire(dossier(n), "captures", "bot_etat.json")
    try:
        return e.get("etat") in EN_MARCHE and (maintenant or time.time()) - float(e.get("maj", 0)) <= PERIME
    except (TypeError, ValueError):
        return False


def autres_en_marche():
    """Noms des autres comptes dont le bot tourne."""
    return [nom(n) for n in numeros() if n != NUMERO and en_marche(n)] if ACTIF else []


def deja_lance(serveur_defaut):
    """Nom d'un autre compte ou le bot tourne deja avec le MEME pseudo sur le meme serveur (l'un couperait l'autre), ou None."""
    if not ACTIF:
        return None
    p, s = identite(NUMERO)
    for n in numeros():
        q, r = identite(n)
        if n != NUMERO and p and q.casefold() == p.casefold() and (r or serveur_defaut) == (s or serveur_defaut) and en_marche(n):
            return "Compte %d" % n
    return None


def pour_interface():
    """Liste des comptes pour la page ; None : pas geree ici."""
    if not ACTIF:
        return None
    return {"actuel": NUMERO, "max": MAX,
            "liste": [{"numero": n, "pseudo": identite(n)[0], "en_marche": en_marche(n), "regles": n == NUMERO or bool(reglages(n))} for n in numeros()]}


# ============================================================================== pages des comptes
def page(n):
    return PAGE_BASE + n - 1


def qui(port):
    """Qui repond sur cette page ? None : personne ; {} : un autre programme (ou une ancienne version) ; sinon {"programme", "compte", "version"}."""
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
    except OSError:
        return None
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        c.request("GET", "/api/qui")
        d = json.loads(c.getresponse().read(10000))
        return d if isinstance(d, dict) and d.get("programme") else {}
    except (OSError, ValueError, http.client.HTTPException):
        return {}
    finally:
        c.close()


def moi(version):
    return {"programme": PROGRAMME, "compte": NUMERO, "version": version}


def est_la(q, n):
    return bool(q) and os.path.normcase(q["programme"]) == os.path.normcase(PROGRAMME) and q.get("compte") == n


def environnement(n):
    """Variables du programme d'un compte. Le pseudo et le mot de passe donnes par variables ne valent que pour le compte 1."""
    env = {k: v for k, v in os.environ.items() if k not in ("GGE_PSEUDO", "GGE_MDP", "GGE_DOSSIER", "GGE_COMPTE")}
    env.update(GGE_PAGE_BASE=str(PAGE_BASE), GGE_CHROME_BASE=str(CHROME_BASE), GGE_PORT_CHROME=str(CHROME_BASE + n - 1),
               GGE_PARENT=os.environ.get("GGE_PARENT") or str(os.getpid()),
               GGE_ITEMS=os.environ.get("GGE_ITEMS") or os.path.join(PROGRAMME, "captures", "items.json"))
    if n != 1:
        env.update(GGE_DOSSIER=dossier(n), GGE_COMPTE=str(n))
    return env


def ouvrir(n, version, popen=subprocess.Popen):
    """Ouvre la page du compte si elle ne l'est pas -> son numero de port."""
    if n not in numeros():
        raise ErreurCompte("Ce compte n'existe plus.")
    with _verrou:
        q = qui(page(n))
        if est_la(q, n):
            if q.get("version") != version:
                raise ErreurCompte("Le bot a été mis à jour : ferme la fenêtre noire de l'interface, puis relance-la.")
            return page(n)
        if q is not None:
            raise ErreurCompte("Un autre programme utilise déjà la page de ce compte (port %d). Ferme-le, puis réessaie." % page(n))
        if n == 1:
            raise ErreurCompte("La page du compte 1 est fermée : relance outils\\lancer_interface.bat.")
        # meme fenetre noire que l'interface : la fermer ferme aussi cette page
        p = popen([sys.executable, os.path.join(ICI, "interface.py"), "--port", str(page(n)), "--sans-navigateur"],
                  cwd=PROGRAMME, env=environnement(n))
        fin = time.time() + OUVERTURE_MAX
        while time.time() < fin:
            if est_la(qui(page(n)), n):
                return page(n)
            if p.poll() is not None:
                break
            time.sleep(0.2)
        raise ErreurCompte("La page de ce compte ne s'ouvre pas : regarde la fenêtre noire de l'interface.")


def suivre_parent():
    """Programme d'un compte ouvert par la page : se ferme avec l'interface qui l'a ouvert."""
    pid = os.environ.get("GGE_PARENT")
    if os.name != "nt" or NUMERO == 1 or not pid:
        return
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype, k.OpenProcess.argtypes = wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    h = k.OpenProcess(0x00100000, False, int(pid))         # SYNCHRONIZE

    def attendre():
        if h:
            k.WaitForSingleObject(h, 0xFFFFFFFF)
        os._exit(0)
    threading.Thread(target=attendre, daemon=True).start()


def nommer_fenetre():
    """Titre de la fenetre noire du bot : on sait de quel compte c'est."""
    if os.name == "nt" and ACTIF and len(numeros()) > 1:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("Bot - compte %d" % NUMERO)


# ============================================================================== ajouter, retirer
def ajouter(config=None):
    """Nouveau compte -> son numero. config : reglages copies (sans pseudo), ou None."""
    with _verrou:
        libres = [n for n in range(2, MAX + 1) if not os.path.exists(dossier(n))]
        if not libres:
            raise ErreurCompte("Tu as déjà %d comptes, c'est le maximum." % MAX)
        n = libres[0]
        os.makedirs(os.path.join(dossier(n), "captures"))
        if config:
            with open(os.path.join(dossier(n), "config.json"), "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
        return n


def _fermer_page(n):
    if not est_la(qui(page(n)), n):
        return
    c = http.client.HTTPConnection("127.0.0.1", page(n), timeout=5)
    try:
        c.request("POST", "/api/comptes/quitter", "{}", {"X-GGE-Bot": "1", "Content-Type": "application/json"})
        c.getresponse().read()
    except (OSError, http.client.HTTPException):
        pass
    finally:
        c.close()
    fin = time.time() + 5
    while time.time() < fin and qui(page(n)) is not None:
        time.sleep(0.1)


def retirer(n):
    """Efface les reglages, le mot de passe et la session d'un compte ajoute. Jamais le compte 1, ni celui de cette page."""
    if n == 1 or n == NUMERO or n not in numeros():
        raise ErreurCompte("Ce compte ne peut pas être retiré d'ici.")
    with _verrou:
        if en_marche(n):
            raise ErreurCompte("Le bot de ce compte tourne : arrête-le d'abord.")
        _fermer_page(n)
        poubelle = os.path.join(DOSSIER, "retire-%d-%d" % (n, time.time()))
        try:
            os.rename(dossier(n), poubelle)                # refuse par Windows si son Chrome ou son bot est encore ouvert : rien n'est efface
        except OSError:
            raise ErreurCompte("Ferme d'abord la fenêtre Chrome et la fenêtre noire de ce compte, puis réessaie.")
        shutil.rmtree(poubelle, ignore_errors=True)
