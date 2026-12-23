"""
session.py : session du bot dans le jeu = connexion automatique + DECONNEXION PROPRE a l'arret.

Utilisation (dans un module du bot) :
    async with SessionBot(pseudo, mdp, sortie=print) as jeu:
        ... jeu.envoyer(...), jeu.attendre(...) ...
        if not await jeu.session_vivante(): ...   # a tester de temps en temps
A la sortie du bloc (fin normale, erreur, Ctrl+C) la session est fermee : le socket du jeu est coupe puis l'onglet
est vide (about:blank). Un joueur qui se reconnecte ensuite ne trouve donc pas le bot encore en ligne.
Filet de securite : si Python est tue (fermeture de la fenetre noire, arret brutal), l'onglet du jeu est ferme par
une requete synchrone vers Chrome.
"""
import asyncio
import atexit
import json
import os
import sys
import time
import urllib.request

RACINE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(RACINE, "outils"))
import test_envoi as T          # noqa: E402
import connexion_auto as C      # noqa: E402

CDP_HTTP = C.CDP_HTTP


def fermer_onglet_sync(id_onglet):
    """Ferme l'onglet par l'interface HTTP de Chrome (synchrone : utilisable dans atexit / fermeture de console)."""
    try:
        urllib.request.urlopen("%s/json/close/%s" % (CDP_HTTP, id_onglet), timeout=3).read()
        return True
    except Exception:
        return False


REPRISE_SANS_LLI = 10      # secondes : ecran du jeu charge sans demande de connexion -> session expiree
REPRISE_CHARGEMENT_MAX = 240   # 04/12 : page du jeu encore en chargement a la fin du delai de reprise : on attend jusque-la
                               # (la session peut reprendre toute seule une fois la page chargee) avant le mot de passe
GUET_PAUSE, GUET_SONDE = 3, 10  # pendant la connexion avec le mot de passe : regard toutes les 3 s, petite sonde toutes les 10 s


class SessionBot:
    def __init__(self, pseudo=None, mdp=None, sortie=print, url=None, delai_total=420, demander_identifiants=None,
                 delai_reprise=60, bloquer_pubs=True):
        """pseudo/mdp : fournis d'avance, ou demandes SEULEMENT si la session enregistree dans Chrome a expire,
        via demander_identifiants() -> (pseudo, mdp)."""
        self.pseudo, self._mdp = pseudo, mdp
        self.demander_identifiants = demander_identifiants
        self.delai_reprise = delai_reprise
        self.sortie = sortie
        self.url = url or C.URL_JEU
        self.delai_total = delai_total
        self.bloquer_pubs = bloquer_pubs          # 18/12 : bloqueur de pub dans l'onglet du jeu
        self.ws = None
        self.nav = None
        self.jeu = None
        self.page = None
        self.id_onglet = None
        self.fermee = False
        self._handler_console = None
        self._valide = False

    # ------------------------------------------------------------------ ouverture
    async def __aenter__(self):
        import websockets
        t0 = time.time()
        self.sortie("[1/4] Ouverture de Chrome...")
        profil = os.path.join(RACINE, "profil-chrome")
        info = C.lancer_chrome(self.url, profil, lambda *_: None)
        try:
            self.ws = await websockets.connect(info["webSocketDebuggerUrl"], max_size=None)
            self.nav = T.Navigateur(self.ws)
            await self.nav.demarrer()
            self.page = await C.session_page(self.nav)
            if self.page is None:
                await self.nav.call("Target.createTarget", {"url": self.url})
                await asyncio.sleep(3)
                self.page = await C.session_page(self.nav)
            self.id_onglet = next((tid for tid, sid in self.nav.attaches.items() if sid == self.page), None)
            # 18/12 : pubs bloquees AVANT de recharger : le jeu charge sans elles (plus leger)
            if self.bloquer_pubs:
                if await C.bloquer_pubs(self.nav, self.page):
                    self.sortie("   bloqueur de pub actif dans l'onglet du jeu (tant que le bot tourne ; case dans le tableau de bord de l'interface).")
                else:
                    self.sortie("   bloqueur de pub pas active (Chrome a refuse) : le jeu marche quand meme, avec les pubs.")
            # 10/12 : onglet du jeu au premier plan (comme un clic dessus) AVANT de le recharger : en arriere-plan, Chrome le
            # ralentit et le jeu charge mal. Tu peux changer d'onglet une fois le bot pret.
            if await C.premier_plan(self.nav, self.page, self.id_onglet):
                self.sortie("   onglet du jeu mis au premier plan pour qu'il charge bien (tu pourras changer d'onglet une fois le bot pret).")
            await self.nav.ecouter_connexion()          # 23/12 : stock complet du compte, donne une seule fois, a la connexion
            if "goodgamestudios" not in self.nav.infos.get(self.page, ("", ""))[1] and self.url == C.URL_JEU:
                await self.nav.call("Page.navigate", {"url": self.url}, self.page)
                await asyncio.sleep(3)
            else:
                await self.nav.call("Page.reload", {"ignoreCache": False}, self.page)   # repart de zero : flags de connexion propres
                await asyncio.sleep(2)
        except asyncio.TimeoutError:
            # 10/12 : Chrome ne repond pas (onglet occupe, PC qui sort de veille) : erreur connue, la relance automatique reessaie
            await self.deconnecter()
            raise T.ErreurCDP("Chrome ne repond pas a l'ouverture de l'onglet du jeu (pas de reponse a temps).")
        self._armer_filet()
        self.jeu = T.Jeu(self.nav)
        try:
            self.sortie("[2/4] Reprise de la session deja enregistree dans Chrome (jusqu'a %d s)..." % self.delai_reprise)
            if await self._reprise_session():
                self.sortie("   session reprise, pas de mot de passe necessaire.")
            else:
                self.sortie("[2/4] Session expiree : connexion avec le mot de passe (NE TOUCHE PAS a Chrome, environ 30 s).")
                if self.demander_identifiants and not (self.pseudo and self._mdp):
                    self.pseudo, self._mdp = self.demander_identifiants()
                if not (self.pseudo and self._mdp):
                    raise T.ErreurCDP("Session expiree et aucun identifiant fourni.")
                await asyncio.wait_for(self._connexion(), self.delai_total * 3)
            self.sortie("[3/4] Connecte. Detection du serveur...")
            await self._taille_normale()
            z = await self.jeu.detecter_zone()
            await self._fin_ecoute()
            self.sortie("[4/4] PRET : serveur %s, pret en %d s. Ctrl+C = arret + deconnexion du compte."
                        % (z or "EmpireEx_3 (par defaut)", time.time() - t0))
        except asyncio.TimeoutError:
            await self.deconnecter()
            raise T.ErreurCDP("La connexion prend trop de temps (%d s). Relance, ou lance outils\\lancer_chrome.bat "
                              "et verifie la page." % self.delai_total)
        except BaseException:
            await self.deconnecter()
            raise
        finally:
            self._mdp = None            # le mot de passe ne reste pas en memoire une fois connecte
        return self.jeu

    async def _fin_ecoute(self, attente=8):
        """23/12 : le stock complet du compte est arrive (il suit la connexion) ? Quelques secondes au plus, jamais bloquant."""
        try:
            fin = time.time() + attente
            await self.jeu.relever()
            while not self.jeu.compte_lu and time.time() < fin:
                await asyncio.sleep(0.5)
                await self.jeu.relever()
            await self.nav.finir_ecoute()
        except (asyncio.TimeoutError, T.ErreurCDP):
            pass
        if not self.jeu.compte_lu:
            self.sortie("   stock du compte pas recu a la connexion : le bot ne lance que ce dont il connait le stock.")

    async def _taille_normale(self):
        """Une fois connecte : la page reprend la taille de la fenetre Chrome (la taille imposee 1920x880 ne sert qu'a la
        connexion, pour cliquer au bon endroit). Le jeu redevient visible normalement ; le bot, lui, ne clique plus."""
        try:
            await self.nav.call("Emulation.clearDeviceMetricsOverride", {}, self.page)
            self.sortie("   fenetre du jeu remise a sa taille normale : tu peux regarder le compte dans Chrome.")
        except Exception:
            pass                                      # jamais bloquant

    async def _reprise_session(self):
        """Le jeu se reconnecte tout seul avec la session du profil Chrome : on attend de le voir connecte.
        Si le jeu s'est connecte AVANT que le bot ecoute le socket, la reponse de connexion (lli) est deja passee : on pose
        alors directement la question au jeu (petite demande de carte) au lieu d'attendre un message qui ne viendra pas."""
        debut = time.time()
        fin = debut + self.delai_reprise
        fin_chargement = debut + max(self.delai_reprise, REPRISE_CHARGEMENT_MAX)
        prochaine_sonde = time.time() + 5
        charge_depuis = None                          # ecran d'accueil du jeu charge depuis... (champs de saisie presents)
        sondes_ratees = 0
        prolonge = False
        lli_en_cours = False                          # le jeu a demande la connexion, pas encore de reponse

        def encore():
            """04/12 : page encore en chargement a la fin du delai (connexion lente), ou tout juste chargee, ou demande de
            connexion en cours : on attend encore (la session peut reprendre toute seule), au plus REPRISE_CHARGEMENT_MAX."""
            t = time.time()
            if t < fin:
                return True
            return t < fin_chargement and (charge_depuis is None or t - charge_depuis < REPRISE_SANS_LLI + 15 or lli_en_cours)
        while encore():
            if time.time() >= fin and not prolonge:
                prolonge = True
                self.sortie("   la page du jeu %s : j'attends encore (jusqu'a %d s de plus), la session peut reprendre toute "
                            "seule..." % ("charge encore" if charge_depuis is None else "vient de charger",
                                         fin_chargement - time.time()))
            try:
                if self.jeu.session is None:
                    await asyncio.wait_for(self.jeu.connecter(), 15)
                    prochaine_sonde = time.time() + 5
                if await self.jeu.est_connecte():
                    return True
                code = await self.jeu.code_login()
                if code not in (None, "0"):
                    return False                      # le serveur a refuse la reprise : il faut le mot de passe
                lli_en_cours = code is None and await self.jeu.lli_envoye()
                if charge_depuis is None and await self.jeu.nb_champs_saisie() >= 4:
                    charge_depuis = time.time()
                    sondes_ratees = 0                 # seules comptent les sondes faites une fois l'ecran charge
                if time.time() >= prochaine_sonde:
                    if await self._sonde_connecte(3 if charge_depuis else 6):
                        return True
                    sondes_ratees += 1
                    prochaine_sonde = time.time() + (3 if charge_depuis else 8)
                # page chargee depuis REPRISE_SANS_LLI s, le jeu n'a pas demande de connexion et la sonde ne repond pas :
                # c'est l'ecran de connexion (session expiree) -> inutile d'attendre la fin du delai
                if (charge_depuis and time.time() - charge_depuis >= REPRISE_SANS_LLI and sondes_ratees >= 1
                        and not await self.jeu.lli_envoye()):
                    return False
            except (asyncio.TimeoutError, T.ErreurCDP):
                self.jeu.session = None
            await asyncio.sleep(1.5)
        try:                                          # derniere verification avant de demander le mot de passe
            if self.jeu.session is None:
                await asyncio.wait_for(self.jeu.connecter(), 15)
            return await self.jeu.est_connecte() or await self._sonde_connecte()
        except (asyncio.TimeoutError, T.ErreurCDP):
            return False

    async def _sonde_connecte(self, delai=6, jeu=None):
        """Demande au jeu une toute petite zone de carte (13x13 cases en 0,0, royaume vert) : il ne repond correctement
        (code 0) que si le compte est connecte. Rien n'est modifie dans le jeu."""
        jeu = jeu or self.jeu
        ancienne = jeu.zone
        try:
            r = await jeu._eval("globalThis.__ggeZone||null")
            jeu.zone = ancienne or r.get("result", {}).get("value") or T.ZONE_PAR_DEFAUT
            await jeu.vider()
            await jeu.envoyer("gaa", {"KID": 0, "AX1": 0, "AY1": 0, "AX2": 12, "AY2": 12})
            rep = await jeu.attendre("gaa", delai)
            ok = bool(rep) and rep[1] == 0
            if ok:
                await jeu._eval("globalThis.__ggeLogin=true")
            return ok
        except (asyncio.TimeoutError, T.ErreurCDP):
            return False
        finally:
            jeu.zone = ancienne                       # la vraie zone est detectee ensuite (etape 3/4)

    async def _connexion(self, essais=3, delai_reponse=35, delai_essai=200):
        """Connexion avec protection : si le jeu ne reagit pas au clic sur « Se connecter » (bug du jeu), on
        actualise la page et on recommence (jusqu'a `essais` fois). Un refus du serveur (mauvais mot de passe)
        n'est JAMAIS retente : on s'arrete pour ne pas verrouiller le compte.
        04/12 : pendant chaque essai, on regarde aussi si le jeu s'est connecte tout seul (page lente qui finit de charger
        avec une session encore valide) : dans ce cas on arrete l'essai et on continue tout de suite."""
        dossier = os.path.join(RACINE, "captures")
        derniere = None
        for n in range(1, essais + 1):
            if n > 1:
                self.sortie("   Le jeu n'a pas reagi : j'actualise la page et je recommence (essai %d/%d)..." % (n, essais))
                self.jeu.session = None
            self._valide = False                        # (l'essai a-t-il deja valide le mot de passe ? voir _msg_connexion)
            essai = asyncio.ensure_future(asyncio.wait_for(
                C.connexion(self.nav, self.jeu, self.pseudo, self._mdp, sortie=self._msg_connexion,
                            delai_jeu=delai_reponse, dossier_diag=dossier, calibrage=C.lire_calibrage(dossier),
                            canevas=True, dossier_calib=dossier, recharger=n > 1,
                            deja_verifie=True), delai_essai))         # la reprise de session vient de verifier : pas connecte
            guet = asyncio.ensure_future(self._guetter_connexion())
            try:
                fait, _ = await asyncio.wait({essai, guet}, return_when=asyncio.FIRST_COMPLETED)
            except BaseException:
                essai.cancel()
                guet.cancel()
                raise
            if guet in fait and not guet.cancelled() and guet.exception() is None and guet.result():
                essai.cancel()
                try:
                    await essai
                except BaseException:
                    pass
                self.sortie("   connecte (mot de passe accepte) : je continue." if self._valide else
                            "   le jeu s'est connecte tout seul pendant ce temps (la session etait encore valide) : je continue.")
                if self.jeu.session is None:
                    try:
                        await asyncio.wait_for(self.jeu.connecter(), 15)
                    except (asyncio.TimeoutError, T.ErreurCDP):
                        pass
                return
            guet.cancel()
            try:
                await guet
            except BaseException:
                pass
            try:
                await essai
                return
            except asyncio.TimeoutError as e:
                derniere = e
            except C.ErreurMonde:
                raise                                   # mauvais monde : reessayer ne changerait rien, le message dit quoi faire
            except T.ErreurCDP as e:
                if "refuse" in str(e).lower():          # mauvais identifiants : pas de nouvel essai
                    raise
                derniere = e
        raise T.ErreurCDP("La connexion a echoue apres %d essais (%s). Regarde la fenetre Chrome et relance."
                          % (essais, derniere or "pas de reponse"))

    async def _guetter_connexion(self):
        """Pendant un essai de connexion avec le mot de passe : -> True des que le compte est connecte (le jeu a fini de
        charger et repris la session tout seul, ou la connexion avec le mot de passe a reussi). Ne fait que regarder (et une
        toute petite demande de carte toutes les GUET_SONDE s, qui ne marche que connecte)."""
        guet = T.Jeu(self.nav)                        # son propre acces au socket : rien n'est change pour l'essai en cours
        derniere_sonde = time.time()
        while True:
            await asyncio.sleep(GUET_PAUSE)
            try:
                if guet.session is None:
                    await asyncio.wait_for(guet.connecter(), 8)
                if await guet.est_connecte():
                    return True
                if time.time() - derniere_sonde >= GUET_SONDE:
                    derniere_sonde = time.time()
                    if await self._sonde_connecte(3, jeu=guet):
                        return True
            except (asyncio.TimeoutError, T.ErreurCDP):
                guet.session = None                   # page rechargee entre-temps : socket recherche au tour suivant

    def _msg_connexion(self, texte):
        """Garde seulement les messages utiles pour l'utilisateur."""
        t = texte.strip()
        if t.startswith("Validation envoyee"):
            self._valide = True
        if t.startswith("CONNECTE") or t.startswith("Deja connecte"):
            return
        if "ATTENTION" in t or "Calibrage" in t or "refuse" in t.lower() or "monde" in t.lower() or "prise en compte" in t:
            self.sortie("   " + t)

    # ------------------------------------------------------------------ surveillance
    async def session_vivante(self):
        """Faux si le socket du jeu est ferme (deconnecte par le serveur, ex. le joueur s'est connecte ailleurs)."""
        try:
            r = await self.jeu._eval("(globalThis.__ggeSock && globalThis.__ggeSock.readyState)===1")
            return bool(r.get("result", {}).get("value"))
        except Exception:
            return False

    # ------------------------------------------------------------------ fermeture
    async def deconnecter(self):
        if self.fermee:
            return
        self.fermee = True
        self.sortie("Deconnexion du compte...")
        try:
            if self.jeu is not None and self.jeu.session is not None:
                try:
                    await asyncio.wait_for(self.jeu._eval(
                        "(()=>{try{globalThis.__ggeSock.close(1000,'bot stop')}catch(e){};return true})()"), 4)
                except Exception:
                    pass
            if self.nav is not None and self.page is not None:
                try:
                    await asyncio.wait_for(self.nav.call("Page.navigate", {"url": "about:blank"}, self.page), 5)
                except Exception:
                    if self.id_onglet:
                        fermer_onglet_sync(self.id_onglet)
        finally:
            try:
                if self.ws is not None:
                    await self.ws.close()
            except Exception:
                pass
            self._desarmer_filet()
        self.sortie("Compte deconnecte : tu peux te connecter normalement.")

    async def __aexit__(self, exc_type, exc, tb):
        await asyncio.shield(self.deconnecter())
        return False

    # ------------------------------------------------------------------ filet de securite (arret brutal)
    def _armer_filet(self):
        self._filet = lambda: (not self.fermee) and self.id_onglet and fermer_onglet_sync(self.id_onglet)
        atexit.register(self._filet)
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                HANDLER = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

                def gestionnaire(evt):
                    if evt in (2, 5, 6):             # fermeture de la console / deconnexion / arret Windows
                        self._filet()
                    return False
                self._handler_console = HANDLER(gestionnaire)       # garder une reference
                ctypes.windll.kernel32.SetConsoleCtrlHandler(self._handler_console, True)
            except Exception:
                pass

    def _desarmer_filet(self):
        try:
            atexit.unregister(self._filet)
        except Exception:
            pass
