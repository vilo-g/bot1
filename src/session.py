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
import tempfile
import threading
import time
import urllib.request

RACINE = os.environ.get("GGE_DOSSIER") or os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")), "outils"))
import test_envoi as T          # noqa: E402
import connexion_auto as C      # noqa: E402
import coffre                   # noqa: E402
import serveurs                 # noqa: E402

CDP_HTTP = C.CDP_HTTP


def fermer_onglet_sync(id_onglet):
    """Ferme l'onglet par l'interface HTTP de Chrome (synchrone : utilisable dans atexit / fermeture de console)."""
    try:
        urllib.request.urlopen("%s/json/close/%s" % (CDP_HTTP, id_onglet), timeout=3).read()
        return True
    except Exception:
        return False


REPRISE_SANS_LLI = 10      # secondes : ecran du jeu charge, session enregistree, mais pas de demande de connexion -> mot de passe
REPRISE_CHARGEMENT_MAX = 240   # 04/12 : page du jeu encore en chargement a la fin du delai de reprise : on attend jusque-la
                               # (la session peut reprendre toute seule une fois la page chargee) avant le mot de passe
RECHARGER_APRES = (60, 150)    # 23/12 : page toujours pas chargee apres ce nombre de secondes : on la recharge
REGARD_PAGE = 0.25             # secondes entre deux regards sur la page (les messages du serveur, eux, sont vus tout de suite)
GUET_PAUSE, GUET_SONDE = 3, 10  # pendant la connexion avec le mot de passe : regard toutes les 3 s, petite sonde toutes les 10 s
REGARD_ARRET = 0.5             # secondes : arret demande (interface) vu pendant la connexion
ONGLET_MUET = 6                # secondes : l'onglet du jeu ne repond pas du tout -> on en ouvre un neuf

# etat d'une page (ou d'un de ses cadres) : champs de saisie du jeu, session enregistree par le jeu (oui / non seulement)
JS_ETAT = ("(()=>{let n=0;try{n=document.querySelectorAll('input[id^=txt_input_]').length}catch(e){}"
           "return {n:n,s:globalThis.__ggeSession===undefined?null:!!globalThis.__ggeSession}})()")


class TourConnexion:
    """29/12 : un seul bot de ce PC se connecte a la fois (il met la fenetre du jeu devant) ; les autres attendent leur tour.
    Verrou sur un fichier : Windows le rend tout seul si le bot est tue. Fichier impossible a ouvrir : pas de tour, comme avant."""
    REGARD = 1.0

    def __init__(self, sortie=print, chemin=None):
        self.sortie, self.f = sortie, None
        self.chemin = chemin or os.path.join(tempfile.gettempdir(), "gge-bot-connexion.verrou")

    @staticmethod
    def _verrouiller(f):
        """False : tenu par un autre bot."""
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    async def prendre(self):
        if self.f is not None:
            return
        try:
            f = open(self.chemin, "a+b")
        except OSError:
            return
        dit = False
        try:
            while not self._verrouiller(f):
                if not dit:
                    self.sortie("Un autre bot de ce PC se connecte : j'attends mon tour...")
                    dit = True
                await asyncio.sleep(self.REGARD)
        except BaseException:                         # arret demande pendant l'attente
            f.close()
            raise
        self.f = f

    def rendre(self):
        if self.f is not None:
            self.f.close()                            # (fermer le fichier rend le verrou)
            self.f = None


ATTENTES_MAX = 3            # 29/12 : « connexions trop rapprochees » (453) : attentes de suite au plus
ATTENTE_MAX = 900           # s : au-dela, le bot s'arrete et dit pourquoi
ATTENTE_INCONNUE = 60       # s : le serveur n'a pas donne de delai lisible
ATTENTE_MARGE = 3           # s de plus que le delai du serveur


class ArretDemande(T.ErreurCDP):
    """23/12 : arret demande depuis l'interface pendant la connexion."""


class SessionBot:
    def __init__(self, pseudo=None, mdp=None, sortie=print, url=None, delai_total=420, demander_identifiants=None,
                 delai_reprise=60, bloquer_pubs=True, arret=None, serveur=None, econome=False,
                 compte=None, garder=False, prevenir=None):
        """pseudo/mdp : fournis d'avance, ou demandes SEULEMENT si la session enregistree dans Chrome a expire,
        via demander_identifiants() -> (pseudo, mdp). arret() -> True : arret demande, vu aussi pendant la connexion.
        29/12 : compte = pseudo voulu (sinon celui de la page Compte) : la connexion gardee par Chrome pour un autre compte est
        oubliee. A la fin, Chrome oublie le compte, sauf si garder est vrai (coupure : le bot revient sur le meme compte)."""
        self.pseudo, self._mdp = pseudo, mdp
        self.demander_identifiants = demander_identifiants
        self.delai_reprise = delai_reprise
        self.sortie = sortie
        self.url = url or C.URL_JEU
        self.delai_total = delai_total
        self.bloquer_pubs = bloquer_pubs          # 18/12 : bloqueur de pub dans l'onglet du jeu
        self.econome = econome                    # 29/12 : jeu affiche en petit et au ralenti une fois connecte
        self.arret = arret
        self.prevenir = prevenir                  # prevenir(heure) : le serveur fait attendre, nouvel essai a cette heure
        self.garder = garder
        self.compte = None if garder else coffre.compte_voulu(compte)      # (relance : meme compte, rien a verifier)
        self.serveur, self.impose = serveur or serveurs.choisi()      # 28/12 ; impose : choisi par le joueur dans la page Compte
        self.ws = None
        self.nav = None
        self.jeu = None
        self.page = None
        self.id_onglet = None
        self.fermee = False
        self._handler_console = None
        self._filet = None
        self._valide = False
        self.tour = TourConnexion(sortie)
        self._script = None                       # script de depart de la page (C.js_depart), retire une fois connecte

    # ------------------------------------------------------------------ ouverture
    async def __aenter__(self):
        """23/12 : la connexion se fait a part, pour voir l'arret demande (interface) a tout moment ; avant, il n'etait vu qu'une
        fois connecte (jusqu'a plusieurs minutes si la page chargeait mal)."""
        tache = asyncio.ensure_future(self._ouvrir())
        try:
            while True:
                fait, _ = await asyncio.wait({tache}, timeout=REGARD_ARRET if self.arret else None)
                if fait:
                    return tache.result()
                if self.arret():
                    self.sortie("Arret demande : la connexion est abandonnee.")
                    raise ArretDemande("arret demande pendant la connexion")
        finally:
            if not tache.done():
                tache.cancel()
                await asyncio.wait({tache})       # (_ouvrir deconnecte et ferme proprement)

    async def _ouvrir(self):
        try:
            await self.tour.prendre()
            return await self._ouvrir_seul()
        finally:
            self.tour.rendre()

    async def _ouvrir_seul(self):
        import websockets
        t0 = time.time()
        self.sortie("[1/4] Ouverture de Chrome...")
        profil = os.path.join(RACINE, "profil-chrome")
        try:
            self._ranger_donnees()
            # 23/12 : Chrome s'ouvre sur une page vide ; le jeu n'est charge qu'une fois, quand le bot est pret a l'ecouter (avant : deux)
            info = await asyncio.to_thread(C.lancer_chrome, "about:blank", profil, lambda *_: None,
                                           [C.SANS_CARTE] if self.econome else [])
            self.ws = await websockets.connect(info["webSocketDebuggerUrl"], max_size=None)
            self.nav = T.Navigateur(self.ws)
            await self.nav.demarrer()
            ligne = await C.verifier_chrome(self.nav, profil) or ""
            if ligne and (C.SANS_CARTE in ligne) != self.econome:       # Chrome deja ouvert avec l'autre reglage
                self.sortie("   Chrome etait deja ouvert : ferme-le puis relance le bot pour que le mode econome soit bien %s."
                            % ("mis" if self.econome else "enleve"))
            await self._choisir_onglet()
            await self.nav.call("Page.enable", {}, self.page)
            # 18/12 : pubs bloquees AVANT de charger : le jeu charge sans elles (plus leger)
            if self.bloquer_pubs and not await C.bloquer_pubs(self.nav, self.page):
                self.sortie("   bloqueur de pub pas active (Chrome a refuse) : le jeu marche quand meme, avec les pubs.")
            # 10/12 : onglet du jeu au premier plan (comme un clic dessus) AVANT de le charger : en arriere-plan, Chrome le
            # ralentit et le jeu charge mal. Tu peux changer d'onglet une fois le bot pret.
            await C.premier_plan(self.nav, self.page, self.id_onglet)
            await self.nav.ecouter_connexion()          # 23/12 : messages de la connexion, dont le stock complet du compte
            await self._charger()
            self._armer_filet()
            self.jeu = self._nouveau_jeu()
            self.sortie("[2/4] Chargement du jeu...")
            attentes = 0
            while True:
                try:
                    await self._entrer()
                    break
                except C.ErreurRefus as e:
                    attentes += 1
                    if e.code != C.TROP_TOT or attentes > ATTENTES_MAX or (e.attente or 0) > ATTENTE_MAX:
                        raise
                    await self._patienter((e.attente or ATTENTE_INCONNUE) + ATTENTE_MARGE)
                    await self._charger()
            self.sortie("[3/4] Connecte.")
            await self._taille_normale()
            z = await self.jeu.detecter_zone()
            if self.impose:
                C.verifier_zone(self.serveur, z)            # session reprise comprise : jamais un module sur un autre serveur
            await self._fin_ecoute()
            petit = self.econome and await self._alleger()
            self.sortie("[4/4] PRET en %d s (serveur %s). %s"
                        % (round(time.time() - t0), z or "%s par defaut" % self.jeu.zone_defaut,
                           "Mode econome : le jeu est affiche en tout petit, c'est normal." if petit else
                           "Tu peux changer d'onglet et regarder le compte dans Chrome."))
        except asyncio.TimeoutError:
            # 10/12 : Chrome ne repond pas (onglet occupe, PC qui sort de veille) : erreur connue, la relance automatique reessaie
            pret = self.jeu is not None
            await self.deconnecter()
            raise T.ErreurCDP("La connexion prend trop de temps. Relance, et regarde la fenetre Chrome." if pret else
                              "Chrome ne repond pas a l'ouverture de l'onglet du jeu (pas de reponse a temps).")
        except BaseException:
            await self.deconnecter()
            raise
        finally:
            self._mdp = None            # le mot de passe ne reste pas en memoire une fois connecte
        return self.jeu

    async def _entrer(self):
        """Entre dans le compte : session gardee par Chrome, sinon mot de passe."""
        if await self._reprise_session():
            self.sortie("   session reprise, pas de mot de passe necessaire.")
            return
        self.sortie("[2/4] Connexion avec le mot de passe (ne touche pas a Chrome)...")
        if self.demander_identifiants and not (self.pseudo and self._mdp):
            self.tour.rendre()                         # le joueur tape son mot de passe : les autres bots n'attendent pas
            self.pseudo, self._mdp = await self._demander()
            await self.tour.prendre()
        if not (self.pseudo and self._mdp):
            raise T.ErreurCDP("Session expiree et aucun identifiant fourni.")
        await asyncio.wait_for(self._connexion(), self.delai_total * 3)

    async def _patienter(self, secondes):
        """29/12 : connexions trop rapprochees : le serveur dit combien de secondes attendre. Les autres bots passent pendant ce temps."""
        fin = time.time() + secondes
        self.sortie("   Connexions trop rapprochees : le jeu demande d'attendre. Nouvel essai tout seul dans %d s." % secondes)
        self.tour.rendre()
        while time.time() < fin:
            if self.nav.fermee:
                raise T.ConnexionChromePerdue("connexion a Chrome fermee (%s)" % self.nav.fermee)
            if self.prevenir is not None:
                self.prevenir(fin)
            await asyncio.sleep(min(5, max(0.05, fin - time.time())))
        await self.tour.prendre()

    def _nouveau_jeu(self):
        jeu = T.Jeu(self.nav)
        jeu.zone_defaut = serveurs.zone(self.serveur)
        return jeu

    def _ranger_donnees(self):
        """28/12 : serveur change dans la page Compte : les cartes et l'etat des modules de l'ancien sont mis de cote."""
        try:
            if serveurs.ranger(self.serveur):
                self.sortie("   serveur change : cartes et etats de l'ancien serveur mis de cote, le bot repart avec ceux de %s."
                            % self.serveur.code)
        except serveurs.ErreurServeur as e:
            raise T.ErreurCDP(str(e))

    async def _demander(self):
        """23/12 : pseudo et mot de passe demandes dans un fil a part : si le joueur doit les taper dans la fenetre noire, le bouton
        Arreter marche quand meme (avant, tout attendait la saisie)."""
        boucle = asyncio.get_running_loop()
        attente = boucle.create_future()

        def rendre(r, erreur):
            if not attente.done():
                attente.set_result((r, erreur))

        def lire():
            try:
                r, erreur = self.demander_identifiants(), None
            except BaseException as e:
                r, erreur = None, e
            try:
                boucle.call_soon_threadsafe(rendre, r, erreur)
            except RuntimeError:
                pass                                       # le bot s'est arrete entre-temps
        threading.Thread(target=lire, daemon=True).start()
        r, erreur = await attente
        if erreur is not None:
            raise erreur
        return r

    async def _choisir_onglet(self):
        """Onglet du jeu s'il est deja ouvert, sinon un onglet vide, sinon un neuf (une autre page ouverte par le joueur n'est jamais
        remplacee). 23/12 : un onglet du jeu qui ne repond plus du tout (page bloquee) est ferme et remplace."""
        cibles = [t for t in (await self.nav.call("Target.getTargets")).get("targetInfos", []) if t.get("type") == "page"]
        jeu = [t for t in cibles if "goodgamestudios" in str(t.get("url", "")).split("?")[0]]
        choix = (jeu or [t for t in cibles if C.adresse_vide(t.get("url"))] or [None])[0]
        bloque = None
        if choix is not None:
            page = await self.nav.rattacher(choix)
            try:
                if page is not None:
                    await self.nav.call("Runtime.evaluate", {"expression": "1"}, page, timeout=ONGLET_MUET)
                    self._noter_onglet(page)
            except asyncio.TimeoutError:
                self.sortie("   l'onglet du jeu ne repond plus : j'en ouvre un neuf.")
                bloque = choix["targetId"]
        if self.page is None:                              # (l'onglet neuf d'abord : fermer le dernier fermerait Chrome)
            r = await self.nav.call("Target.createTarget", {"url": "about:blank"})
            if bloque:
                await self.nav.fermer_onglet(bloque)
            self._noter_onglet(await self.nav.rattacher({"targetId": r["targetId"], "type": "page", "url": "about:blank"}))
        if self.page is None:
            raise T.ErreurCDP("Chrome n'a pas pu ouvrir l'onglet du jeu.")
        await self.nav.sessions()

    def _noter_onglet(self, page):
        self.page = page
        self.id_onglet = next((tid for tid, sid in self.nav.attaches.items() if page is not None and sid == page), None)

    async def _charger(self):
        """Charge la page du jeu, avec le script de depart (C.js_depart)."""
        if self._script is None:
            r = await self.nav.call("Page.addScriptToEvaluateOnNewDocument", {"source": C.js_depart(self.serveur.id, self.impose, self.compte)},
                                    self.page)
            self._script = r.get("identifier")
        self.nav.contextes[self.page] = {}                 # l'ancienne page de l'onglet ne compte plus
        self.nav.suivi.nouvelle_page()
        if self.jeu is not None:
            self.jeu.session = None
        r = await self.nav.call("Page.navigate", {"url": self.url}, self.page, timeout=30)
        self.nav.infos[self.page] = ("page", self.url)
        if r.get("errorText") and "ERR_ABORTED" not in r["errorText"]:
            raise T.ErreurCDP("la page du jeu ne s'ouvre pas (%s) : internet coupe ?" % r["errorText"])

    async def _fin_ecoute(self, attente=8):
        """23/12 : le stock complet du compte est arrive (il suit la connexion) ? Quelques secondes au plus, jamais bloquant."""
        try:
            fin = time.time() + attente
            await self.jeu.relever()
            while not self.jeu.compte_lu and time.time() < fin:
                await asyncio.sleep(0.25)
                await self.jeu.relever()
            await self.nav.finir_ecoute()
            if self._script is not None:                   # (une page rechargee par le joueur est la sienne)
                await self.nav.call("Page.removeScriptToEvaluateOnNewDocument", {"identifier": self._script}, self.page)
                self._script = None
                await self.nav.call("Page.disable", {}, self.page)
        except T.ConnexionChromePerdue:
            raise
        except (asyncio.TimeoutError, T.ErreurCDP):
            pass
        if not self.jeu.compte_lu:
            self.sortie("   stock du compte pas recu a la connexion : le bot ne lance que ce dont il connait le stock.")

    async def _taille_normale(self):
        """Une fois connecte : la page reprend la taille de la fenetre Chrome (la taille imposee 1920x880 ne sert qu'a la
        connexion, pour cliquer au bon endroit). Le jeu redevient visible normalement ; le bot, lui, ne clique plus."""
        try:
            await self.nav.call("Emulation.clearDeviceMetricsOverride", {}, self.page)
        except T.ConnexionChromePerdue:
            raise
        except Exception:
            pass                                      # jamais bloquant

    async def _alleger(self):
        """Mode econome. Jamais bloquant : sans lui, le bot marche comme d'habitude."""
        try:
            if await C.alleger(self.nav, self.page):
                return True
        except T.ConnexionChromePerdue:
            raise
        except (asyncio.TimeoutError, T.ErreurCDP):
            pass
        self.sortie("   mode econome pas active (Chrome a refuse) : le bot marche quand meme.")
        await self._taille_normale()
        return False

    async def _etat_page(self):
        """-> (champs de saisie du jeu affiches, session enregistree par le jeu : True / False / None = pas encore lu)."""
        n, session = 0, None
        for s, ctx in list(self.nav.contextes.items()):
            for cid in [c for c, (o, nom, d) in list(ctx.items()) if d]:
                try:
                    r = await self.nav.call("Runtime.evaluate", {"expression": JS_ETAT, "contextId": cid, "returnByValue": True},
                                            s or None, timeout=5)
                except T.ConnexionChromePerdue:
                    raise
                except (T.ErreurCDP, asyncio.TimeoutError):
                    continue
                v = r.get("result", {}).get("value")
                if isinstance(v, dict):
                    n = max(n, v.get("n") or 0)
                    session = v["s"] if v.get("s") is not None else session
        return n, session

    async def _reprise_session(self):
        """Le jeu se reconnecte tout seul avec la session qu'il garde dans Chrome (jeton du jeu, « Retenir le mot de passe »).
        -> True : connecte ; False : il faut le mot de passe.
        23/12 : la reponse du serveur est lue dans les messages des qu'elle arrive (nav.suivi), et la page dit si le jeu a une session
        enregistree : sans elle, le mot de passe est tape des que l'ecran de connexion est charge (avant : environ 15 s de plus)."""
        suivi = self.nav.suivi
        debut = time.time()
        fin = debut + self.delai_reprise
        fin_chargement = debut + max(self.delai_reprise, REPRISE_CHARGEMENT_MAX)
        charge = None                                 # ecran d'accueil du jeu charge depuis... (champs de saisie presents)
        session = None                                # session enregistree dans la page (None : pas encore lu)
        rechargements = list(RECHARGER_APRES)
        sonde = 0
        while True:
            if self.nav.fermee:                       # Chrome ferme : inutile d'attendre (vu le 21/12 : 4 min pour rien)
                raise T.ConnexionChromePerdue("connexion a Chrome fermee (%s)" % self.nav.fermee)
            if suivi.connecte:
                await self._accrocher()
                return True
            if suivi.code is not None:                # le serveur refuse cette session
                if suivi.code in C.REFUS_SANS_MOT_DE_PASSE:
                    raise C.ErreurRefus(suivi.code, suivi.attente)
                return False
            t = time.time()
            try:
                if self.jeu.session is None:
                    await self.jeu.connecter_vite()
                n, vue = await self._etat_page()
                session = vue if vue is not None else session
                if n >= 4 and charge is None:
                    charge = time.time()
                if self.jeu.session is not None and not suivi.sockets and charge is not None:
                    # Chrome ne montre pas les messages : traces laissees dans la page et petite sonde, comme avant
                    if await self.jeu.est_connecte():
                        return True
                    code = await self.jeu.code_login()
                    if code not in (None, "0"):
                        return False
                    if t - sonde >= 3:
                        sonde = t
                        if await self._sonde_connecte(3):
                            return True
            except T.ConnexionChromePerdue:
                raise
            except (asyncio.TimeoutError, T.ErreurCDP):
                self.jeu.session = None
            t = time.time()
            if charge is not None and suivi.demande is None:
                if session is False:
                    return False                      # le jeu n'a pas de session : ecran de connexion
                if t - charge >= REPRISE_SANS_LLI:    # il en a une mais ne s'en sert pas
                    return self.jeu.session is not None and await self._sonde_connecte(3)
            elif charge is None and rechargements and t - debut >= rechargements[0]:
                rechargements.pop(0)
                self.sortie("   la page du jeu ne finit pas de charger : je la recharge...")
                await self._charger()
            if t >= fin_chargement or t >= fin and charge is not None and suivi.demande is None:
                return False
            await suivi.attendre(REGARD_PAGE)

    async def _accrocher(self, delai=20):
        """Le compte est connecte : accroche le socket du jeu pour la suite."""
        fin = time.time() + delai
        while self.jeu.session is None:
            if time.time() > fin:
                await asyncio.wait_for(self.jeu.connecter(), 30)
            elif not await self.jeu.connecter_vite():
                await asyncio.sleep(0.2)
        await self.jeu._eval("globalThis.__ggeLogin=true")

    async def _sonde_connecte(self, delai=6, jeu=None):
        """Demande au jeu une toute petite zone de carte (13x13 cases en 0,0, royaume vert) : il ne repond correctement
        (code 0) que si le compte est connecte. Rien n'est modifie dans le jeu."""
        jeu = jeu or self.jeu
        ancienne = jeu.zone
        try:
            r = await jeu._eval("globalThis.__ggeZone||null")
            jeu.zone = ancienne or r.get("result", {}).get("value") or jeu.zone_defaut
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
        """Connexion avec protection : si le jeu ne reagit pas (bug du jeu, page lente), on actualise la page et on recommence
        (jusqu'a `essais` fois). Un refus du serveur (mauvais mot de passe, compte banni...) n'est JAMAIS retente : on s'arrete
        pour ne pas verrouiller le compte. Chrome ferme : on s'arrete tout de suite, tout le bot se reconnecte.
        04/12 : pendant chaque essai, on regarde aussi si le jeu s'est connecte tout seul (page lente qui finit de charger
        avec une session encore valide) : dans ce cas on arrete l'essai et on continue tout de suite."""
        dossier = os.path.join(RACINE, "captures")
        derniere = None
        for n in range(1, essais + 1):
            if n > 1:
                self.sortie("   Le jeu n'a pas reagi (%s) : j'actualise la page et je recommence (essai %d/%d)..."
                            % (derniere or "pas de reponse", n, essais))
                self.jeu.session = None
            self._valide = False                        # (l'essai a-t-il deja valide le mot de passe ? voir _msg_connexion)
            essai = asyncio.ensure_future(asyncio.wait_for(
                C.connexion(self.nav, self.jeu, self.pseudo, self._mdp, sortie=self._msg_connexion,
                            delai_jeu=delai_reponse, dossier_diag=dossier, calibrage=C.lire_calibrage(dossier),
                            canevas=True, dossier_calib=dossier, recharger=n > 1, page=self.page, serveur=self.serveur,
                            deja_verifie=True), delai_essai))         # la reprise de session vient de verifier : pas connecte
            guet = asyncio.ensure_future(self._guetter_connexion())
            try:
                await asyncio.wait({essai, guet}, return_when=asyncio.FIRST_COMPLETED)
                if not essai.done() and guet.exception() is None and guet.result():
                    self.sortie("   le jeu s'est connecte tout seul pendant ce temps (la session etait encore valide) : je continue.")
                    return await self._accrocher()
                await essai
                return await self._accrocher()
            except asyncio.TimeoutError as e:
                derniere = e
            except (C.ErreurMonde, C.ErreurRefus, C.ErreurCookies, T.ConnexionChromePerdue):
                raise                                   # reessayer ne changerait rien : le message dit quoi faire
            except T.ErreurCDP as e:
                derniere = e
            finally:
                for t in (essai, guet):
                    t.cancel()
                await asyncio.wait({essai, guet})
                for t in (essai, guet):
                    if not t.cancelled():
                        t.exception()                   # (deja traitee : pas d'avertissement de Python)
        raise T.ErreurCDP("La connexion a echoue apres %d essais (%s). Regarde la fenetre Chrome et relance."
                          % (essais, derniere or "pas de reponse"))

    async def _guetter_connexion(self):
        """Pendant un essai avec le mot de passe, AVANT que le bot l'ait valide : -> True des que le jeu s'est connecte tout seul
        (il a fini de charger et repris la session). Ne fait que regarder (et, si Chrome ne montre pas les messages, une toute
        petite demande de carte toutes les GUET_SONDE s, qui ne marche que connecte)."""
        suivi, guet = self.nav.suivi, self._nouveau_jeu()   # son propre acces au socket : rien n'est change pour l'essai en cours
        derniere_sonde = time.time()
        while True:
            if not self._valide:
                if suivi.connecte:
                    return True
                if not suivi.sockets and time.time() - derniere_sonde >= GUET_SONDE:
                    derniere_sonde = time.time()
                    try:
                        if guet.session is None:
                            await guet.connecter_vite()
                        if guet.session is not None and (await guet.est_connecte() or await self._sonde_connecte(3, jeu=guet)):
                            return True
                    except T.ConnexionChromePerdue:
                        raise
                    except (asyncio.TimeoutError, T.ErreurCDP):
                        guet.session = None             # page rechargee entre-temps : socket recherche au tour suivant
            await asyncio.sleep(0.5 if suivi.sockets else GUET_PAUSE)

    def _msg_connexion(self, texte):
        """Garde seulement les messages utiles pour l'utilisateur."""
        t = texte.strip()
        if t.startswith("Validation envoyee"):
            self._valide = True
        if t.startswith("CONNECTE") or t.startswith("Deja connecte"):
            return
        if ("ATTENTION" in t or "Calibrage" in t or "refuse" in t.lower() or "serveur" in t.lower() or "prise en compte" in t
                or "cookies" in t.lower()):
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
        dire = self.sortie if self.page is not None else (lambda *_: None)      # Chrome jamais ouvert : rien a deconnecter
        dire("Deconnexion du compte...")
        garder, oublie = self.garder and not (self.arret and self.arret()), True
        try:
            if not garder and self.nav is not None and self.page is not None:
                oublie = await self._oublier()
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
        if not oublie:
            dire("   Chrome n'a pas repondu : le compte n'a pas pu y etre oublie. Si tu changes de compte, le bot le verra au lancement.")
        dire("Compte deconnecte : tu peux te connecter normalement.")

    async def _oublier(self):
        """29/12 : avant, Chrome gardait la connexion apres l'arret et le bot revenait sur l'ancien compte. -> False : pas pu."""
        try:
            r = await self.nav.call("Runtime.evaluate", {"expression": C.js_oublier(), "returnByValue": True}, self.page, timeout=4)
            return r.get("result", {}).get("value") is not None      # (false : la page du jeu n'est pas ouverte, rien a oublier)
        except Exception:
            return False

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
            if self._filet is not None:
                atexit.unregister(self._filet)
        except Exception:
            pass
