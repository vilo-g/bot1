#!/usr/bin/env python3
"""
test_envoi.py : TEST D'ENVOI sur un compte de test, depuis le Chrome deja connecte.

Ce que fait ce script, dans l'ordre (chaque etape s'affiche) :
  1. se branche sur le Chrome lance avec lancer_chrome.bat et retrouve le WebSocket du jeu ;
  2. demande la carte autour de ton chateau (gaa, lecture seule) ;
  3. choisit la tour attaquable la plus proche et demande les infos d'attaque (adi) :
     troupes disponibles et commandants (lecture seule) ;
  4. te laisse choisir commandant, unite et quantite ;
  5. AFFICHE le paquet d'attaque (cra), puis ne l'envoie que si tu tapes OUI ;
  6. lit la reponse du serveur (duree du trajet, erreurs) et attend le rapport de combat.

Le script n'ouvre AUCUNE connexion au jeu et ne touche pas a ton mot de passe : il utilise
la connexion deja ouverte par la page. A utiliser UNIQUEMENT sur un compte de test.

Exemples :
  py test_envoi.py --chateau X Y --royaume 0 --lecture-seule
  py test_envoi.py --chateau X Y --royaume 0

Installation : py -m pip install websockets
"""
import argparse
import asyncio
import base64
import collections
import json
import math
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import combat  # noqa: E402  (calcul du remplissage automatique)
from vente import lire_places  # noqa: E402

# ----------------------------------------------------------------------------- reglages
CDP_HTTP = "http://127.0.0.1:9222"
MOTIF_SOCKET = "-game.goodgamestudios.com"   # le WebSocket principal du jeu (tous serveurs)
ZONE_PAR_DEFAUT = "EmpireEx_3"             # utilisee seulement si la zone ne peut pas etre detectee
PAUSE_ENTRE_GAA = 0.4                  # secondes entre deux demandes de carte
# 23/12 : messages gardes des la connexion (Jeu.noter_compte) : gbd = tout le compte (stock complet, niveaux debloques), puis
# sce (monnaies, composants, passe-temps), gcu (pieces, rubis), gpc (unites debloquees par chateau), sie (abonnement)
# gls (02/01 : boites mysterieuses du compte, envoye par le jeu a chaque changement)
# esl (24/12 : places libres pour l'equipement et les gemmes, envoye par le jeu a chaque butin)
MESSAGES_COMPTE = ("gbd", "gdr", "sce", "gcu", "gpc", "sie", "esl", "gls")
RE_MSG = re.compile(r"^%xt%([^%]+)%(-?\d+)%(-?\d+)(?:%(.*))?%$", re.S)   # sans donnees : "%xt%kgt%1%114%" (refus)
RE_ENVOI = re.compile(r"^%xt%([^%]{1,40})%([a-z_]{2,12})%")               # debut d'un message envoye par le jeu : zone, commande


class ErreurCDP(Exception):
    pass


DELAI_ONGLET = 8              # 10/12 : un onglet qui ne repond pas en 8 s est laisse de cote (sessions)


class ConnexionChromePerdue(ErreurCDP):
    """04/12 : la connexion du bot a Chrome (protocole de debogage) est fermee d'un coup : PC en veille, Chrome ferme ou
    plante, changement de reseau... Ce n'est pas un bug d'un module : tout le bot se reconnecte (relance apres coupure)."""
    pass


def connexion_fermee(ex):
    """True pour une erreur de connexion fermee (websockets.ConnectionClosed..., ConnectionResetError, BrokenPipe...)."""
    if isinstance(ex, ConnexionChromePerdue) or isinstance(ex, ConnectionError):
        return True
    return any(c.__name__.startswith("ConnectionClosed") and c.__module__.startswith("websockets") for c in type(ex).__mro__)


class SuiviConnexion:
    """23/12 : ce que le jeu et le serveur se disent pendant la connexion, lu dans les messages des qu'ils passent. Avant, le bot
    cherchait le socket dans toute la memoire de la page (environ 4 s a chaque fois, jeu fige) puis regardait toutes les 2 s.
    De la demande de connexion du jeu (lli : elle contient le pseudo et le mot de passe) seule l'HEURE est gardee, rien d'autre."""

    def __init__(self):
        self.sockets = {}        # requestId -> adresse : sockets du jeu OUVERTS PENDANT l'ecoute (pas ceux d'une ancienne page)
        self.adresse = None      # adresse du dernier socket du jeu (donne le monde)
        self.zone = None         # ex. EmpireEx_3
        self.demande = None      # heure de la demande de connexion (lli) du jeu
        self.code = None         # reponse du serveur a cette demande : "0" = connecte, autre = refus
        self.attente = None      # secondes a attendre donnees avec un refus (compte bloque, trop d'essais)
        self.signal = asyncio.Event()

    @property
    def connecte(self):
        return self.code == "0"

    def oublier_essai(self):
        """Avant un nouvel essai : la demande et la reponse precedentes ne comptent plus."""
        self.demande = self.code = self.attente = None
        self.signal.clear()

    def nouvelle_page(self):
        """La page du jeu est rechargee : les sockets de l'ancienne ne comptent plus."""
        self.sockets.clear()
        self.adresse = None
        self.oublier_essai()

    async def attendre(self, delai):
        """Attend du nouveau, au plus `delai` secondes."""
        try:
            await asyncio.wait_for(self.signal.wait(), max(0.01, delai))
        except asyncio.TimeoutError:
            pass
        self.signal.clear()

    def ouvert(self, p):
        adr = str(p.get("url") or "").split("?")[0]
        if MOTIF_SOCKET in adr:
            self.oublier_essai()
            self.sockets[p.get("requestId")] = self.adresse = adr
            self.signal.set()

    def ferme(self, p):
        if self.sockets.pop(p.get("requestId"), None) is not None:
            self.signal.set()

    def envoi(self, p):
        if p.get("requestId") not in self.sockets:
            return
        m = RE_ENVOI.match(str((p.get("response") or {}).get("payloadData") or "")[:60])      # 60 caracteres : jamais le contenu
        if not m:
            return
        if m.group(2) == "lli":
            self.demande, self.code, self.attente = time.time(), None, None
        if m.group(2) == "lli" or m.group(2) != "vck" and not m.group(2).startswith("core_"):
            self.zone = m.group(1)
        self.signal.set()

    def recu(self, rid, texte):
        if rid not in self.sockets:
            return
        if texte.startswith("%xt%lli%"):
            m = RE_MSG.match(texte)
            if m:
                self.code = m.group(3)
                d = json_ou_none(m.group(4) or "") if self.code != "0" else None
                v = (d.get("CD") or d.get("RS")) if isinstance(d, dict) else None
                self.attente = v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None
                self.signal.set()
        elif texte.startswith("%xt%gbd%1%0%"):      # tout le compte : n'arrive qu'une fois connecte
            self.code = "0"
            self.signal.set()


# ----------------------------------------------------------------------------- transport CDP
class Navigateur:
    """Parle au Chrome par le protocole de debogage (meme principe qu'observer.py)."""

    def __init__(self, ws):
        self.ws = ws
        self.n = 0
        self.attente = {}
        self.attaches = {}
        self.infos = {}          # session -> (type, adresse sans parametres)
        self.auto = set()
        self.runtime_actif = set()
        self.contextes = {}      # session -> {id du contexte: (origine, nom, par_defaut)}
        self.tache = None
        self.fermee = None       # raison si la connexion a Chrome s'est fermee (plus aucune demande possible)
        self.pubs_bloquees = 0   # 18/12 : requetes de pub refusees (bloqueur de pub de l'onglet du jeu, Fetch.enable)
        self._refus = set()
        self.trames = []         # 23/12 : messages du compte (MESSAGES_COMPTE) recus pendant la connexion au jeu
        self.ecoute = False
        self.suivi = SuiviConnexion()
        self.a_fermer = set()    # onglets bloques que le bot vient de fermer (cible Chrome)
        self._reseau = set()     # sessions ou l'ecoute est active (Network.enable)
        self._ecoutes = set()

    async def ecouter_connexion(self):
        """23/12 : lit les messages que le jeu recoit pendant la connexion, des le chargement de la page (comme outils/capture.py).
        Le stock complet n'est donne qu'a ce moment-la, parfois avant que le bot ait trouve le socket. Jamais bloquant."""
        self.ecoute = True
        for sid in list(self.attaches.values()):
            await self._ecouter_session(sid)

    async def _ecouter_session(self, sid):
        if not self.ecoute or sid in self._reseau:
            return
        self._reseau.add(sid)
        try:
            await self.call("Network.enable", {}, sid, timeout=DELAI_ONGLET)
        except (ErreurCDP, asyncio.TimeoutError):
            self._reseau.discard(sid)

    async def finir_ecoute(self):
        """Fin de l'ecoute de la connexion : Chrome n'envoie plus une copie de chaque message (inutile une fois connecte)."""
        self.ecoute = False
        for sid in list(self._reseau):
            try:
                await self.call("Network.disable", {}, sid, timeout=DELAI_ONGLET)
            except (ErreurCDP, asyncio.TimeoutError):
                pass
        self._reseau.clear()
        self.trames = []

    def _garder_trame(self, p):
        r = p.get("response") if isinstance(p, dict) else None
        if not self.ecoute or not isinstance(r, dict):
            return
        try:
            brut = r.get("payloadData") or ""
            texte = brut if r.get("opcode") == 1 else base64.b64decode(brut).decode("utf-8", "replace")
        except (ValueError, TypeError):
            return
        self.suivi.recu(p.get("requestId"), texte)
        if texte.startswith("%xt%") and texte[4:7] in MESSAGES_COMPTE:
            self.trames.append(texte)

    async def demarrer(self):
        self.tache = asyncio.create_task(self._lire())

    async def _lire(self):
        try:
            async for brut in self.ws:
                m = json.loads(brut)
                if m.get("method") == "Target.attachedToTarget":
                    p = m["params"]
                    ti = p.get("targetInfo", {})
                    self.attaches.setdefault(ti.get("targetId", p["sessionId"]), p["sessionId"])
                    self.infos[p["sessionId"]] = (ti.get("type"), str(ti.get("url", "")).split("?")[0][:90])
                    if self.ecoute:                  # jamais attendu ici : le lecteur ne doit pas se bloquer
                        t = asyncio.get_running_loop().create_task(self._ecouter_session(p["sessionId"]))
                        self._ecoutes.add(t)
                        t.add_done_callback(self._ecoutes.discard)
                meth = m.get("method")
                if meth == "Runtime.executionContextCreated":
                    c = m["params"]["context"]
                    aux = c.get("auxData") or {}
                    self.contextes.setdefault(m.get("sessionId", ""), {})[c["id"]] = (
                        str(c.get("origin", ""))[:80], str(c.get("name", ""))[:40], aux.get("isDefault", True))
                elif meth == "Runtime.executionContextDestroyed":
                    self.contextes.get(m.get("sessionId", ""), {}).pop(m["params"].get("executionContextId"), None)
                elif meth == "Runtime.executionContextsCleared":
                    self.contextes[m.get("sessionId", "")] = {}
                elif meth == "Fetch.requestPaused":
                    self._refuser_pub(m)
                elif meth == "Network.webSocketFrameReceived":
                    self._garder_trame(m.get("params"))
                elif self.ecoute and meth in ("Network.webSocketCreated", "Network.webSocketFrameSent", "Network.webSocketClosed"):
                    {"Network.webSocketCreated": self.suivi.ouvert, "Network.webSocketFrameSent": self.suivi.envoi,
                     "Network.webSocketClosed": self.suivi.ferme}[meth](m.get("params") or {})
                if "id" in m:
                    f = self.attente.pop(m["id"], None)
                    if f and not f.done():
                        f.set_result(m)
        except Exception as ex:
            self.fermee = "%s: %s" % (type(ex).__name__, ex)
        finally:
            # connexion fermee : les demandes en cours echouent tout de suite (au lieu d'attendre 20 s chacune)
            self.fermee = self.fermee or "connexion fermee par Chrome"
            self.suivi.signal.set()              # une attente en cours voit tout de suite que Chrome est parti
            for f in list(self.attente.values()):
                if not f.done():
                    f.set_exception(ConnexionChromePerdue("connexion a Chrome fermee (%s)" % self.fermee))
            self.attente.clear()

    def _refuser_pub(self, m):
        """18/12 : bloqueur de pub. Seules les adresses de pub sont interceptees (Fetch.enable, connexion_auto.bloquer_pubs) :
        Chrome les met en attente et le bot les refuse, comme une extension de blocage. Jamais attendu ici (le lecteur ne doit
        pas se bloquer) : la reponse part dans une tache a part."""
        rid = (m.get("params") or {}).get("requestId")
        if not rid:
            return
        self.pubs_bloquees += 1
        t = asyncio.get_running_loop().create_task(self._refuser(rid, m.get("sessionId")))
        self._refus.add(t)
        t.add_done_callback(self._refus.discard)

    async def _refuser(self, rid, session):
        try:
            await self.call("Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"}, session, timeout=10)
        except Exception:
            pass                                 # onglet ferme ou recharge entre-temps : rien a refuser

    async def call(self, methode, params=None, session=None, timeout=20):
        self.n += 1
        i = self.n
        msg = {"id": i, "method": methode, "params": params or {}}
        if session:
            msg["sessionId"] = session
        if self.fermee:
            raise ConnexionChromePerdue("connexion a Chrome fermee (%s)" % self.fermee)
        f = asyncio.get_running_loop().create_future()
        self.attente[i] = f
        try:
            await self.ws.send(json.dumps(msg))
        except Exception as ex:
            self.attente.pop(i, None)
            if connexion_fermee(ex):
                self.fermee = self.fermee or "%s: %s" % (type(ex).__name__, ex)
                raise ConnexionChromePerdue("connexion a Chrome fermee (%s)" % self.fermee) from ex
            raise
        try:
            m = await asyncio.wait_for(f, timeout)
        except asyncio.TimeoutError:
            self.attente.pop(i, None)            # Chrome n'a pas repondu a temps (page du jeu occupee) : pas de reste en attente
            raise
        if "error" in m:
            raise ErreurCDP(m["error"].get("message", str(m["error"])))
        return m.get("result", {})

    async def rattacher(self, t):
        """Se rattache a une cible de Chrome (Target.getTargets). -> sa session, ou None si elle ne repond pas."""
        try:
            a = await self.call("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True}, timeout=DELAI_ONGLET)
        except ConnexionChromePerdue:
            raise
        except (ErreurCDP, asyncio.TimeoutError):
            return None
        self.attaches[t["targetId"]] = a["sessionId"]
        self.infos[a["sessionId"]] = (t.get("type"), str(t.get("url", "")).split("?")[0][:90])
        return a["sessionId"]

    async def fermer_onglet(self, cible):
        """23/12 : ferme un onglet bloque et l'oublie tout de suite (il ne doit plus ralentir les autres appels)."""
        self.a_fermer.add(cible)
        sid = self.attaches.pop(cible, None)
        for d in (self.contextes, self.infos):
            d.pop(sid, None)
        try:
            await self.call("Target.closeTarget", {"targetId": cible}, timeout=5)
        except ConnexionChromePerdue:
            raise
        except (ErreurCDP, asyncio.TimeoutError):
            pass

    async def sessions(self):
        """Se rattache aux pages, iframes ET workers (le jeu peut vivre dans un worker).
        10/12 : un onglet qui ne repond pas (onglet en arriere-plan mis en veille par Chrome, page qui charge) est laisse de
        cote cette fois-ci (essaye de nouveau au prochain appel) au lieu d'arreter le bot."""
        r = await self.call("Target.getTargets")
        nouveau = False                              # 23/12 : la pause de 0,6 s plus bas ne sert qu'aux nouveaux onglets
        for t in r.get("targetInfos", []):
            if (t.get("type") in ("page", "iframe", "worker", "shared_worker") and t["targetId"] not in self.attaches
                    and t["targetId"] not in self.a_fermer):
                nouveau = True
                await self.rattacher(t)
        # workers lances par une page : on demande a chaque page/iframe de nous les rattacher
        for sid in list(self.attaches.values()):
            if sid in self.auto or self.infos.get(sid, ("",))[0] not in ("page", "iframe"):
                continue
            self.auto.add(sid)
            nouveau = True
            try:
                await self.call("Target.setAutoAttach",
                                {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True}, sid, timeout=DELAI_ONGLET)
            except asyncio.TimeoutError:
                self.auto.discard(sid)
            except ErreurCDP as ex:
                if isinstance(ex, ConnexionChromePerdue):
                    raise
        if nouveau:
            await asyncio.sleep(0.6)
        # Runtime.enable : le navigateur nous liste alors tous les contextes (iframes du meme site comprises)
        for sid in list(self.attaches.values()):
            if sid not in self.runtime_actif:
                self.runtime_actif.add(sid)
                try:
                    await self.call("Runtime.enable", {}, sid, timeout=DELAI_ONGLET)
                except asyncio.TimeoutError:
                    self.runtime_actif.discard(sid)
                except ErreurCDP as ex:
                    if isinstance(ex, ConnexionChromePerdue):
                        raise
        return list(dict.fromkeys(self.attaches.values()))


# ----------------------------------------------------------------------------- acces au WebSocket du jeu
JS_TROUVER = """
function(motif) {
  const tous = this.map(s => [String(s.url).split('?')[0], s.readyState]);
  const ok = this.filter(s => s.readyState === 1 && String(s.url).includes(motif));
  ok.sort((a, b) => (String(a.url).includes('world2') ? 1 : 0) - (String(b.url).includes('world2') ? 1 : 0));
  if (!ok.length) return {choisi: null, tous: tous};
  const s = ok[0];
  globalThis.__ggeSock = s;
  if (!globalThis.__ggeInbox) globalThis.__ggeInbox = [];
  if (!globalThis.__ggeReseauHook) {          // 30/11 : heure ou Chrome perd le reseau (relance apres une coupure)
    globalThis.__ggeReseauHook = true;
    try { globalThis.addEventListener('offline', () => { globalThis.__ggeHorsLigne = Date.now(); }); } catch (e) {}
  }
  if (!globalThis.__ggeGestesHook) {          // 04/12 : le joueur clique ou tape dans la page du jeu -> pause des modules
    globalThis.__ggeGestesHook = true;        // (heure seulement ; isTrusted : jamais les evenements crees par le jeu lui-meme)
    // (F15 : la touche que le bot envoie a Windows toutes les 4 min sans clavier ni souris, pour eviter le verrouillage)
    const noter = ev => { try { if (ev.isTrusted && !(ev.type === 'keydown' && ev.key === 'F15')) globalThis.__ggeGeste = Date.now(); } catch (e) {} };
    for (const n of ['pointerdown', 'mousedown', 'touchstart', 'keydown', 'wheel']) {
      try { globalThis.addEventListener(n, noter, {capture: true, passive: true}); } catch (e) {}
    }
  }
  if (!globalThis.__ggeFiles) {               // 04/12 : reponses attendues, dans l'ordre des demandes ; qui = 'bot' ou 'client'
    globalThis.__ggeFiles = {adi: [], abi: [], aci: [], jaa: []};
    globalThis.__ggeAttendre = function(rep, qui) {
      const f = globalThis.__ggeFiles[rep];
      if (!f) return;
      const t = Date.now();
      while (f.length && t - f[0].t > 20000) f.shift();
      f.push({qui: qui, t: t});
      if (f.length > 50) f.splice(0, f.length - 50);
    };
  }
  if (!s.__ggeHooked) {
    s.__ggeHooked = true;
    const orig = s.send.bind(s);
    globalThis.__ggeSendOrig = orig;
    // 26/12 : pour le serveur, lire la carte (gaa) fait sortir le compte de son chateau. La page affiche toujours ce chateau : les
    // listes qu'elle demandait ensuite (spl : caserne, atelier, hopital ; gui : soldats) etaient refusees (53). Le chateau affiche
    // est maintenant rouvert juste avant la demande. Sa reponse n'est donnee ni au jeu (il l'affiche deja) ni au bot (un module
    // attend peut-etre celle d'un autre chateau). __ggeOu = ou est le compte pour le serveur : 'page' (chateau affiche), 'bot'
    // (chateau ouvert par le bot : un module y travaille peut-etre, on n'y touche JAMAIS ici), 'carte' (lue par le bot),
    // 'cartePage' (lue par la page).
    const listes = {};                        // listes demandees par la page, pas encore recues : {demande: {t: heure, non: refusee}}
    const bilan = globalThis.__ggeListes = {remis: 0, refus: 0};       // (pour verifier : rien ne s'en sert)
    let tri = false, faits = [];              // tri : le filtre des reponses ci-dessous est en place
    const redemander = () => {
      for (const m of Object.keys(listes)) {
        if (!listes[m].non || Date.now() - listes[m].t > 60000) continue;
        listes[m] = {t: Date.now(), non: false};
        orig(m);
      }
    };
    const remettre = () => {
      const t = Date.now();
      faits = faits.filter(x => t - x < 10000);              // 5 fois en 10 s au plus
      if (!tri || !globalThis.__ggeJcaClient || faits.length >= 5) return false;            // (chateau affiche inconnu : rien)
      faits.push(t);
      globalThis.__ggeAttendre('jaa', 'page');
      globalThis.__ggeJcaBot = 0;
      globalThis.__ggeOu = 'page';
      bilan.remis++;
      orig(globalThis.__ggeJcaClient);
      return true;
    };
    // pour le bot, entre deux passages (Jeu.remettre_chateau) : une liste a quand meme ete refusee, elle est redemandee
    globalThis.__ggeRemettre = () => {
      if (!Object.keys(listes).some(m => listes[m].non) || !remettre()) return false;
      redemander();
      return true;
    };
    // 04/12 : le jeu ne voit pas les reponses aux demandes du BOT (infos d'attaque adi/abi : une fenetre d'attaque s'ouvrait
    // a chaque attaque du bot ; chateau ouvert jaa : la vue sautait au chateau du bot). Le bot les lit quand meme (ecouteur
    // ci-dessous). Les reponses aux demandes du joueur passent normalement.
    // Le jeu recoit des messages binaires (Blob, lus par FileReader) : le socket les donne maintenant en ArrayBuffer, lisibles
    // tout de suite (le tri garde l'ordre des messages) ; le jeu recoit le meme contenu en Blob, comme avant.
    try {
      const desc = Object.getOwnPropertyDescriptor(WebSocket.prototype, 'onmessage');
      let client = s.onmessage;
      const filtre = function(ev) {
        let pourJeu = ev;
        try {
          let d = ev.data;
          if (d instanceof ArrayBuffer) {
            pourJeu = new MessageEvent('message', {data: new Blob([d])});
            d = new TextDecoder().decode(d);
          } else if (typeof d !== 'string') {
            try { s.binaryType = 'arraybuffer'; } catch (e) {}
            d = null;                          // (Blob arrive avant le changement : donne au jeu tel quel)
          }
          const m = typeof d === 'string' ? d.match(/^%xt%([a-z]{3})%1%/) : null;
          const f = m ? globalThis.__ggeFiles[m[1]] : null;
          if (f) {
            const t = Date.now();
            while (f.length && t - f[0].t > 20000) f.shift();
            const e = f.shift();
            if (e && e.qui === 'page') { ev.__ggePage = true; redemander(); return; }      // chateau rouvert par remettre()
            if (e && e.qui === 'bot') { globalThis.__ggeCachees = (globalThis.__ggeCachees || 0) + 1; return; }
            if (e && m[1] === 'jaa') ev.__ggeJoueur = true;
          }
          // 22/12 (Berimond) : constructions faites par le bot dans SON chateau ouvert : le jeu, qui en affiche un autre, les
          // dessinerait au mauvais endroit. Des que le chateau du joueur est rouvert (JS_ROUVRIR), tout passe normalement.
          if (m && /^(ego|ebe|ebu|eup|eud|emo|edo|sob|fco|msb|etc|fbe|scl)$/.test(m[1])
              && (globalThis.__ggeJcaBot || 0) > (globalThis.__ggeJcaClientT || 0)) {
            globalThis.__ggeCachees = (globalThis.__ggeCachees || 0) + 1; return;
          }
        } catch (e) {}
        return client ? client.call(this, pourJeu) : undefined;
      };
      if (desc && desc.set) {
        s.binaryType = 'arraybuffer';
        desc.set.call(s, filtre);
        Object.defineProperty(s, 'onmessage', {configurable: true, get() { return client; }, set(f) { client = f; }});
        tri = true;
      }
    } catch (e) {}
    s.addEventListener('close', ev => {        // 30/11 : comment le socket du jeu s'est ferme (coupure ou fermeture par le jeu)
      try { globalThis.__ggeFerme = {t: Date.now(), code: ev.code, raison: String(ev.reason || '').slice(0, 80), propre: !!ev.wasClean, enLigne: navigator.onLine}; } catch (e) {}
    });
    s.addEventListener('message', async ev => {
      if (ev.__ggePage) return;
      let d = ev.data;
      try {
        if (typeof d !== 'string') {
          d = (d instanceof Blob) ? await d.text() : new TextDecoder().decode(d);
        }
      } catch (e) { d = ''; }
      // 26/12 : chateau ouvert par le joueur dans la page : un module qui ouvre le sien au meme moment le prenait pour sa reponse
      if (ev.__ggeJoueur) d = d.replace('%xt%jaa%', '%xt%jaj%');
      const ml = d.match(/^%xt%lli%1%(-?\\d+)%/);
      if (ml) { globalThis.__ggeLli = ml[1]; if (ml[1] === '0') globalThis.__ggeLogin = true; }
      try {                                   // 04/12 : demande faite dans la page du jeu refusee par le serveur (journal)
        const me = d.match(/^%xt%([a-z]{3})%1%(-?\\d+)%/);
        if (me && (me[1] === 'spl' || me[1] === 'gui')) {
          if (me[2] === '53') bilan.refus++;
          for (const m of Object.keys(listes)) {
            if (!m.includes('%' + me[1] + '%1%')) continue;
            if (me[2] === '0') delete listes[m];
            else if (me[2] === '53') listes[m].non = true;
          }
        }
        const dj = me && me[2] !== '0' && globalThis.__ggeDemJeu ? globalThis.__ggeDemJeu[me[1]] : null;
        if (dj && Date.now() - dj.t < 30000) {
          delete globalThis.__ggeDemJeu[me[1]];
          const r = (globalThis.__ggeRefus = globalThis.__ggeRefus || []);
          r.push({c: me[1], code: +me[2], d: dj.d});
          if (r.length > 20) r.splice(0, r.length - 20);
        }
      } catch (e) {}
      globalThis.__ggeInbox.push(d);
      if (globalThis.__ggeInbox.length > 2000) globalThis.__ggeInbox.splice(0, 1000);
    });
    s.send = function(d) {
      try {
        if (typeof d === 'string') {
          const m = d.match(/^%xt%([^%]+)%/);
          if (m && !/^%xt%[^%]+%(lli|vck|core_)/.test(d)) globalThis.__ggeZone = m[1];
          if (/^%xt%[^%]+%(nch|gdi|gbl|gaa|adi|gbd)%/.test(d)) globalThis.__ggeLogin = true;
          // jaa : chateau ouvert par ses coordonnees (avant-poste...) ; jea (26/12) : camp d'un evenement ; reponse jaa pour les trois
          const mr = d.match(/^%xt%[^%]+%(adi|abi|aci|jca|jaa|jea)%1%/);
          const ouvre = mr && mr[1][0] === 'j';
          if (mr && globalThis.__ggeAttendre) globalThis.__ggeAttendre(ouvre ? 'jaa' : mr[1], 'client');
          if (ouvre) { globalThis.__ggeJcaClient = d; globalThis.__ggeJcaClientT = Date.now(); globalThis.__ggeOu = 'page'; }   // chateau affiche
          if (/^%xt%[^%]+%(gaa|laa)%1%/.test(d) && globalThis.__ggeOu !== 'bot') globalThis.__ggeOu = 'cartePage';
          if (/^%xt%[^%]+%(spl|gui)%1%/.test(d)) {
            listes[d] = {t: Date.now(), non: false};
            if (globalThis.__ggeOu === 'carte' || globalThis.__ggeOu === 'cartePage') remettre();
          }
          try {                                 // 04/12 : derniere demande de chaque sorte faite par la page (refus -> journal)
            const mc = d.match(/^%xt%[^%]+%([a-z]{3})%1%(.*)%$/s);
            if (mc && mc[1] !== 'pin') (globalThis.__ggeDemJeu = globalThis.__ggeDemJeu || {})[mc[1]] = {t: Date.now(), d: mc[2].slice(0, 160)};
          } catch (e) {}
          if (/^%xt%[^%]+%cra%1%/.test(d)) {
            const a = (globalThis.__ggeCra = globalThis.__ggeCra || []);
            a.push(d);
            if (a.length > 20) a.splice(0, a.length - 20);
            try {                               // 04/12 : attaque lancee a la main (commandant et cible seulement)
              const j = JSON.parse(d.slice(d.indexOf('%cra%1%') + 7, d.lastIndexOf('%')));
              const b = (globalThis.__ggeCraJ = globalThis.__ggeCraJ || []);
              b.push({c: 'cra', lid: j.LID, kid: j.KID, tx: j.TX, ty: j.TY});
              if (b.length > 50) b.splice(0, b.length - 50);
            } catch (e) {}
          }
          const ms = d.match(/^%xt%[^%]+%(cds|cat|mcm)%1%(.*)%$/s);
          if (ms) {
            try {                               // 04/12 : soutien envoye / rappele a la main (commandant, cible, mouvement)
              const j = JSON.parse(ms[2]);      // 05/12 : cat = soldats envoyes dans un de ses propres chateaux
              const b = (globalThis.__ggeCraJ = globalThis.__ggeCraJ || []);
              b.push(ms[1] === 'mcm' ? {c: 'mcm', mid: j.MID} : {c: ms[1], lid: j.LID, kid: ms[1] === 'cat' ? j.KID : null,
                                                                 tx: j.TX, ty: j.TY});
              if (b.length > 50) b.splice(0, b.length - 50);
            } catch (e) {}
          }
          if (/^%xt%[^%]+%lli%/.test(d)) globalThis.__ggeLliEnvoye = Date.now();   // seulement l'heure : jamais le contenu
        }
      } catch (e) {}
      return orig(d);
    };
  }
  return {choisi: String(s.url).split('?')[0], tous: tous};
}
"""


# 04/12 : demandes du BOT dont la reponse est cachee au jeu (le bot la lit quand meme) : sinon le jeu ouvre une fenetre
# d'attaque a chaque attaque du bot (adi tours, abi forteresses, aci Berimond) et sa vue saute au chateau ouvert par le bot
# (jca : par son numero ; jaa : par ses coordonnees, camp de Berimond ; reponse jaa dans les deux cas)
REPONSE_CACHEE = {"adi": "adi", "abi": "abi", "aci": "aci", "jca": "jaa", "jaa": "jaa",
                  "ole": "ole"}                            # 02/01 : boites ouvertes par le bot : le jeu montrerait sa fenetre des lots
# Demandes du bot qui changent la place du compte pour le serveur -> ce que la page en retient (__ggeOu : voir JS_TROUVER). 26/12 : lire la
# carte aussi : le compte n'est plus dans aucun chateau.
CHANGE_DE_PLACE = {"jca": "globalThis.__ggeJcaBot=Date.now();globalThis.__ggeOu='bot';",
                   "jaa": "globalThis.__ggeJcaBot=Date.now();globalThis.__ggeOu='bot';",
                   "gaa": "if(globalThis.__ggeOu!=='cartePage')globalThis.__ggeOu='carte';"}
# Travaux dans le chateau ouvert, dont le message ne dit pas lequel (le bot : camp de Berimond, chateau des iles). 26/12 : si le joueur vient d'en ouvrir un
# autre dans la page, ils iraient dans le sien : pas envoyes, et le module recoit le refus que le serveur donnerait (53).
DANS_LE_CHATEAU = ("ebe", "ebu", "eup", "eud", "emo", "edo", "sob", "fco", "msb", "etc", "hru", "hdu")      # 30/12 : hopital (soigner, supprimer)
GARDES_MAX = 500           # messages gardes au plus par Jeu.vider() (aucun module d'attaque ne les lit : ils ne s'entassent pas)
DUREE_CRA_JOUEUR = 60      # s : une reponse cra est rapprochee d'une attaque lancee a la main dans le jeu pendant ce delai

JS_RELEVER = ("(()=>{const a=globalThis.__ggeInbox||[];globalThis.__ggeInbox=[];const c=globalThis.__ggeCraJ||[];"
              "globalThis.__ggeCraJ=[];const r=globalThis.__ggeRefus||[];globalThis.__ggeRefus=[];const g=globalThis.__ggeGeste;"
              "return {m:a,c:c,r:r,g:g?Date.now()-g:null};})()")

# Rouvre le chateau affiche dans la page du jeu si le bot en a ouvert un autre depuis (reponse cachee au jeu, qui l'affiche
# deja). Aucun chateau choisi dans la page depuis que le bot l'ecoute : chateau principal (celui de la connexion).
# 26/12 : aussi si le bot a seulement lu la carte (compte dans aucun chateau : ce que le joueur ferait dans le sien serait refuse).
JS_ROUVRIR = """(()=>{
  const autre = (globalThis.__ggeJcaBot||0) > (globalThis.__ggeJcaClientT||0);
  if (!autre && !(globalThis.__ggeOu === 'carte' && globalThis.__ggeJcaClient)) return null;
  let m = globalThis.__ggeJcaClient, defaut = false;
  if (!m) { m = '%xt%' + (globalThis.__ggeZone||'') + '%jca%1%{"CID":-1,"KID":0}%'; defaut = true; }
  if (globalThis.__ggeAttendre) globalThis.__ggeAttendre('jaa', 'bot');
  globalThis.__ggeJcaBot = 0;
  globalThis.__ggeOu = 'page';
  (globalThis.__ggeSendOrig||globalThis.__ggeSock.send.bind(globalThis.__ggeSock))(m);
  return {m: m, defaut: defaut, carte: !autre};
})()"""


class Jeu:
    """Envoie et recoit des paquets par le WebSocket deja ouvert dans la page."""

    def __init__(self, nav, zone=None):
        self.nav = nav
        self.zone = zone
        self.zone_defaut = ZONE_PAR_DEFAUT       # 28/12 : celle du serveur du compte (session.py)
        self.session = None
        self.contexte = None     # id du contexte JavaScript qui contient le socket
        self.recus = []          # [(commande, code, payload_texte)]
        self.a_garder = ()       # 27/12 : commandes que vider() ne jette jamais (cat = armee arrivee, voir tours.ModuleTours)
        self.ecouteurs = []      # fonctions(message) appelees pour chaque message recu (ex. module defense : attaques annoncees)
        self.effets_boostes = None   # (heure, [effets]) : dernier message bie du jeu = effets globaux deja boostes (achetes)
        self.cacher_reponses = True  # 04/12 : le jeu ne voit pas les reponses aux demandes adi / abi / jca du bot
        self.geste = None            # 04/12 : heure du dernier clic / touche du joueur dans la page du jeu (pause des modules)
        self.suivre_joueur = False   # lanceur : reconnaitre les attaques lancees a la main (envois_joueur)
        self.envois_joueur = []      # attaques lancees a la main : {"t","lid","kid","x","y","type","tt"} (lues par le lanceur) ;
                                     # soutiens : idem + "genre": "soutien", "mid", "twd" ; rappels : {"genre": "rappel", "mid", "lid", "tt"}
        self._cra_client = []        # (heure, lid, kid, x, y, commande, mid) : demandes cra / cds / mcm du jeu pas encore rapprochees d'une reponse
        self.refus_jeu = []          # 04/12 : demandes faites dans la page du jeu refusees par le serveur {"c","code","d"} (journal)
        # 23/12 : ce que le jeu dit du compte, garde ici pour tous les modules (meme si un module vide les messages recus)
        self.monnaies = {}           # {"C1": pieces, "C2": rubis, "CO1": composant 1, "MS3": passe-temps...} : dernier stock
        self.compte_lu = False       # stock COMPLET recu a la connexion (gbd) : une monnaie absente vaut alors 0
        self.debloques = {}          # {chateau: set(unites debloquees)}
        self.abonnements = None      # {type d'abonnement: heure de fin} ; None = pas donne par le jeu
        self.avance_cle = None       # 02/01 : boites ouvertes depuis la derniere cle (une cle toutes les 10)
        self.boites = None           # 02/01 : {numero de boite mysterieuse: nombre} ; None = pas donne par le jeu
        self.places = None           # {"equipement": (libres, total), "gemmes": (libres, total)} ; None = pas donne par le jeu
        self.dernier_message = time.time()   # 26/12 : heure du dernier message du jeu (connexion ouverte mais jeu muet : voir src/bot.py)
        self._trames_lues = 0
        self.liste_chateaux = None   # 30/12 : gcl de la connexion : nom et place des chateaux du compte (chateaux_direct.py)
        self.nb_jca = 0              # change a chaque chateau ouvert par le bot ou rouvert pour le joueur, et a chaque carte lue
                                     # (26/12) : un module qui croit "son" chateau encore ouvert (achats) le rouvre s'il a change

    def monnaie(self, cle):
        """Stock d'une monnaie du compte ; None = le jeu ne l'a pas encore donne."""
        v = self.monnaies.get(cle)
        return (0 if self.compte_lu else None) if v is None else v

    def noter_compte(self, msg):
        """23/12 : stock, unites debloquees et abonnement, tenus a jour a chaque message du jeu."""
        cmd, code, payload = msg
        if code != 0 or (cmd not in MESSAGES_COMPTE and '"gcu"' not in payload and '"esl"' not in payload):
            return
        d = json_ou_none(payload)
        nombre = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)      # noqa: E731
        stock = d if cmd == "sce" else d.get("sce") if isinstance(d, dict) and cmd in ("gbd", "gdr") else None
        if cmd == "gbd" and isinstance(stock, list):
            self.monnaies, self.compte_lu = {}, True
        if cmd == "gbd" and isinstance(d, dict) and isinstance(d.get("gcl"), dict):
            self.liste_chateaux = d["gcl"]
        for e in stock if isinstance(stock, list) else []:
            if isinstance(e, list) and len(e) == 2 and isinstance(e[0], str) and nombre(e[1]):
                self.monnaies[e[0]] = int(e[1])
        if not isinstance(d, dict):
            return
        g = d if cmd == "gcu" else d.get("gcu")
        for cle in ("C1", "C2"):
            if isinstance(g, dict) and nombre(g.get(cle)):
                self.monnaies[cle] = int(g[cle])
        g = d if cmd == "gls" else d.get("gls") if cmd == "gbd" else None
        if isinstance(g, dict) and isinstance(g.get("ALL"), list):
            self.boites = {b["ID"]: b["AMT"] for b in g["ALL"] if isinstance(b, dict) and isinstance(b.get("ID"), int) and isinstance(b.get("AMT"), int)}
            self.avance_cle = next((k["AMT"] for k in g.get("KEY") or [] if isinstance(k, dict) and k.get("ID") == 1 and isinstance(k.get("AMT"), int)), self.avance_cle)
        self.places = lire_places(d if cmd == "esl" else d.get("esl")) or self.places
        g = d if cmd == "gpc" else d.get("gpc") if cmd == "gbd" else None
        for a in (g.get("A") if isinstance(g, dict) else None) or []:
            if isinstance(a, dict) and isinstance(a.get("AID"), int) and isinstance(a.get("U"), dict):
                self.debloques[a["AID"]] = {w for w in a["U"].get("U") or [] if isinstance(w, int)}
        if cmd == "sie":
            self.abonnements = {p["STID"]: time.time() + p["RSGP"] for p in d.get("SP") or []
                                if isinstance(p, dict) and isinstance(p.get("STID"), int) and nombre(p.get("RSGP"))}

    async def _eval(self, expression):
        p = {"expression": expression, "returnByValue": True}
        if self.contexte is not None:
            p["contextId"] = self.contexte
        return await self.nav.call("Runtime.evaluate", p, self.session)

    async def connecter_vite(self, motif=MOTIF_SOCKET):
        """23/12 : le socket note par la page a sa creation (connexion_auto.js_depart, mis en place avant le chargement du jeu) :
        immediat, sans fouiller la memoire de la page. -> son adresse, ou None (page pas chargee par le bot, pas encore ouvert)."""
        expr = "(()=>{const l=globalThis.__ggeSocks;return l&&l.length?(%s).call(l,%s):null})()" % (JS_TROUVER.strip(), json.dumps(motif))
        for s, ctx in list(getattr(self.nav, "contextes", {}).items()):
            for cid in [c for c, (o, n, d) in list(ctx.items()) if d]:
                try:
                    r = await self.nav.call("Runtime.evaluate", {"expression": expr, "contextId": cid, "returnByValue": True},
                                            s or None, timeout=5)
                except ConnexionChromePerdue:
                    raise
                except (ErreurCDP, asyncio.TimeoutError):
                    continue
                v = r.get("result", {}).get("value")
                if isinstance(v, dict) and v.get("choisi"):
                    self.session, self.contexte = s or None, cid
                    return v["choisi"]
        return None

    async def connecter(self, motif=MOTIF_SOCKET):
        adr = await self.connecter_vite(motif)
        if adr:
            return adr
        vus = []
        for s in await self.nav.sessions():
            infos = getattr(self.nav, "infos", {}).get(s, ("?", "?"))
            ctx = getattr(self.nav, "contextes", {}).get(s) or {}
            ids = [cid for cid, (o, n, d) in ctx.items() if d] or [None]
            for cid in ids:
                try:
                    pe = {"expression": "WebSocket.prototype"}
                    if cid is not None:
                        pe["contextId"] = cid
                    proto = await self.nav.call("Runtime.evaluate", pe, s)
                    oid = proto["result"].get("objectId")
                    if not oid:
                        continue
                    inst = await self.nav.call("Runtime.queryObjects", {"prototypeObjectId": oid}, s)
                    rep = await self.nav.call("Runtime.callFunctionOn", {
                        "objectId": inst["objects"]["objectId"],
                        "functionDeclaration": JS_TROUVER,
                        "arguments": [{"value": motif}],
                        "returnByValue": True}, s)
                    valeur = rep.get("result", {}).get("value") or {}
                    origine = ctx.get(cid, ("",))[0] if cid is not None else ""
                    vus.append((infos, origine, valeur.get("tous", [])))
                    if valeur.get("choisi"):
                        self.session, self.contexte = s, cid
                        return valeur["choisi"]
                except ConnexionChromePerdue:
                    raise
                except (ErreurCDP, asyncio.TimeoutError, KeyError):
                    continue
        raise ErreurCDP("WebSocket du jeu introuvable. Contextes lus (type+adresse de l'onglet, origine du contexte, WebSockets) :\n  "
                        + "\n  ".join(str(v) for v in vus) if vus else "WebSocket du jeu introuvable : aucun contexte lisible")

    async def est_connecte(self):
        """Vrai seulement si le LOGIN est fait (reponse lli code 0, ou le jeu envoie pin/nch)."""
        r = await self._eval("globalThis.__ggeLogin===true")
        return bool(r.get("result", {}).get("value"))

    async def lli_envoye(self):
        """Vrai si le jeu a envoye sa demande de connexion (lli) depuis que le socket est surveille (heure seulement)."""
        r = await self._eval("!!globalThis.__ggeLliEnvoye")
        return bool(r.get("result", {}).get("value"))

    async def nb_champs_saisie(self):
        """Nombre de champs de saisie du jeu (txt_input_N) dans la page du socket : >= 4 quand l'ecran d'accueil est charge."""
        r = await self._eval("document.querySelectorAll('input[id^=txt_input_]').length")
        v = r.get("result", {}).get("value")
        return v if isinstance(v, int) else 0

    async def code_login(self):
        """Code de reponse du serveur a la connexion (lli) : '0' = accepte, autre = refuse ; None = pas encore de reponse."""
        r = await self._eval("globalThis.__ggeLli||null")
        return r.get("result", {}).get("value")

    async def detecter_zone(self, attente=45):
        """La zone (ex. EmpireEx_3) se lit dans les messages que le jeu envoie lui-meme (pin toutes les 60 s)."""
        if self.zone:
            return self.zone
        suivi = getattr(self.nav, "suivi", None)         # 23/12 : lue dans la demande de connexion acceptee (avant : jusqu'a 45 s)
        if suivi is not None and suivi.connecte and suivi.zone:
            self.zone = suivi.zone
            return self.zone
        fin = time.time() + attente
        while time.time() < fin:
            r = await self._eval("globalThis.__ggeZone||null")
            z = r.get("result", {}).get("value")
            if z:
                self.zone = z
                return z
            await asyncio.sleep(1)
        self.zone = self.zone_defaut
        return None

    def _noter_geste(self, age_ms):
        """age_ms : millisecondes depuis le dernier clic / touche du joueur dans la page (None : aucun)."""
        if isinstance(age_ms, (int, float)) and not isinstance(age_ms, bool) and age_ms >= 0:
            self.geste = time.time() - age_ms / 1000.0
        else:
            self.geste = None

    async def relever(self):
        r = await self._eval(JS_RELEVER)
        v = r.get("result", {}).get("value")
        if isinstance(v, dict):
            textes = v.get("m") or []
            self._noter_geste(v.get("g"))
            for x in v.get("r") or []:
                if isinstance(x, dict) and len(self.refus_jeu) < 50:
                    self.refus_jeu.append(x)
            if self.suivre_joueur:
                t = time.time()
                for c in v.get("c") or []:
                    if isinstance(c, dict):
                        self._cra_client.append((t, c.get("lid"), c.get("kid"), c.get("tx"), c.get("ty"), c.get("c") or "cra",
                                                 c.get("mid")))
        else:
            textes = v or []                          # (ancien format : liste des messages seulement)
        trames = getattr(self.nav, "trames", None) or []
        for texte in trames[self._trames_lues:]:      # 23/12 : messages de la connexion, recus avant que le bot trouve le socket
            m = RE_MSG.match(texte)
            if m:
                self.noter_compte((m.group(1), int(m.group(3)), m.group(4) or ""))
        self._trames_lues = len(trames)
        for texte in textes:
            m = RE_MSG.match(texte)
            if m:
                self.dernier_message = time.time()
                msg = (m.group(1), int(m.group(3)), m.group(4) or "")
                self.noter_compte(msg)
                if msg[0] == "bie" and msg[1] == 0:    # 03/12 : garde meme si un module vide les messages (connexion, achat a la main...)
                    d = json_ou_none(msg[2])
                    if isinstance(d, dict) and isinstance(d.get("GE"), list):
                        self.effets_boostes = (time.time(), d["GE"])
                joueur = msg[0] in ("cra", "cds", "cat", "mcm") and self._envoi_du_joueur(msg)
                for f in self.ecouteurs:
                    try:
                        f(msg)
                    except Exception:
                        pass
                if not joueur:                         # la reponse a une attaque du joueur n'est pas pour les modules
                    self.recus.append(msg)

    def _envoi_du_joueur(self, msg):
        """04/12 : reponse acceptee (code 0) a une demande faite A LA MAIN dans la page du jeu, pas par le bot ? Rapprochee de la
        demande du jeu : cra (attaque), cds (soutien) et cat (soldats envoyes dans un de ses chateaux, 05/12) par le meme
        commandant et la meme cible, mcm (rappel) par le meme
        mouvement. Si oui, elle est notee dans envois_joueur -> True (elle n'est pas donnee aux modules : la defense attend ses
        propres reponses cds / mcm et ne doit jamais prendre celles du joueur)."""
        if not self._cra_client:
            return False
        t = time.time()
        self._cra_client = [c for c in self._cra_client if t - c[0] < DUREE_CRA_JOUEUR]
        if msg[1] != 0:
            return False
        d = json_ou_none(msg[2])
        a = d.get("AAM" if msg[0] == "cra" else "A") if isinstance(d, dict) else None
        m = a.get("M") if isinstance(a, dict) else None
        um = a.get("UM") if isinstance(a, dict) else None
        lord = um.get("L") if isinstance(um, dict) else None
        if not isinstance(m, dict):
            return False
        lid = lord.get("ID") if isinstance(lord, dict) else None
        nombre = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0      # noqa: E731
        if msg[0] == "mcm":                                 # rappel : le mouvement de retour (meme MID que le soutien)
            mid = m.get("MID")
            for c in self._cra_client:
                if c[5] == "mcm" and c[6] == mid and mid is not None:
                    self._cra_client.remove(c)
                    self.envois_joueur.append({"t": t, "genre": "rappel", "mid": mid, "lid": lid,
                                               "tt": max(0, nombre(m.get("TT")) - nombre(m.get("PT")))})
                    return True
            return False
        ta = m.get("TA") if isinstance(m.get("TA"), list) else []
        if not isinstance(lord, dict) or len(ta) < 3:
            return False
        kid, x, y = m.get("KID"), ta[1], ta[2]
        for c in self._cra_client:
            if c[5] == msg[0] and c[1] == lid and c[3] == x and c[4] == y and c[2] in (None, kid):
                self._cra_client.remove(c)
                env = {"t": t, "lid": lid, "kid": kid, "x": x, "y": y, "type": ta[0], "tt": nombre(m.get("TT"))}
                if msg[0] == "cds":
                    env.update(genre="soutien", mid=m.get("MID"), twd=nombre(um.get("TWD")))
                elif msg[0] == "cat":
                    env.update(genre="deplacement", mid=m.get("MID"), twd=nombre(um.get("TWD")))
                self.envois_joueur.append(env)
                return True
        return False

    async def lire_geste(self):
        """Heure du dernier clic / touche du joueur dans la page du jeu (04/12), ou None."""
        r = await self._eval("(()=>{const g=globalThis.__ggeGeste;return g?Date.now()-g:null;})()")
        self._noter_geste(r.get("result", {}).get("value"))
        return self.geste

    async def oublier_gestes(self):
        """Les clics faits par le bot pour la connexion ne comptent pas comme le joueur qui joue."""
        await self._eval("globalThis.__ggeGeste=0")
        self.geste = None

    async def rouvrir_chateau_du_joueur(self, attente=5):
        """04/12 : le serveur garde UN chateau ouvert pour le compte, le dernier demande (jca), par le bot ou par le jeu. Si le
        bot en a ouvert un autre depuis le dernier choix fait dans la page, on rouvre celui que la page affiche : ce que le
        joueur y fait (decorations, recrutement...) va bien dans ce chateau. 26/12 : aussi si le bot a lu la carte depuis.
        -> None (rien a faire) ou {"kid", "cid", "defaut" (chateau principal : aucun choix vu dans la page), "ok" (le serveur a
        repondu), "carte" (le bot avait seulement lu la carte)}."""
        await self.relever()
        self.recus[:] = [m for m in self.recus if m[0] != "jaa"]       # une ancienne reponse ne compte pas
        r = await self._eval(JS_ROUVRIR)
        v = r.get("result", {}).get("value")
        if not isinstance(v, dict) or not isinstance(v.get("m"), str):
            return None
        self.nb_jca += 1
        m = re.match(r"^%xt%[^%]*%(?:jca|jaa|jea)%1%(.*)%$", v["m"], re.S)
        d = json_ou_none(m.group(1)) if m else None
        rep = await self.attendre("jaa", attente)
        return {"kid": d.get("KID") if isinstance(d, dict) else None, "cid": d.get("CID") if isinstance(d, dict) else None,
                "defaut": bool(v.get("defaut")), "ok": bool(rep and rep[1] == 0), "carte": bool(v.get("carte"))}

    async def remettre_chateau(self):
        """26/12 : une liste demandee par la page a quand meme ete refusee (53) : le chateau affiche est rouvert et la liste
        redemandee juste derriere, sans attendre. A appeler seulement entre deux passages (aucun module dans un chateau).
        -> True si c'est parti (False : liste recue entre-temps, ou chateau affiche inconnu)."""
        r = await self._eval("!!(globalThis.__ggeRemettre&&globalThis.__ggeRemettre())")
        if r.get("result", {}).get("value") is not True:
            return False
        self.nb_jca += 1
        return True

    async def cra_sortants(self):
        r = await self._eval("(()=>{const a=globalThis.__ggeCra||[];globalThis.__ggeCra=[];return a;})()")
        return r.get("result", {}).get("value") or []

    async def attendre_cra_joueur(self, timeout=600):
        """Attend que LE JOUEUR lance une attaque dans le jeu, et renvoie le message envoye par le jeu."""
        fin = time.time() + timeout
        while time.time() < fin:
            await self.relever()          # garde les reponses du serveur (adi/abi...) pendant l'attente
            msgs = await self.cra_sortants()
            if msgs:
                return msgs[-1]
            await asyncio.sleep(0.5)
        return None

    async def vider(self):
        """Jette les messages recus, sauf a_garder. 27/12 : apres une pause (le joueur joue), la defense passe la premiere : elle jetait
        les arrivees recues pendant la pause, et leurs commandants restaient "partis" plusieurs minutes de trop."""
        await self.relever()
        self.recus[:] = [m for m in self.recus if m[0] in self.a_garder][-GARDES_MAX:]

    async def envoyer(self, commande, donnees):
        corps = json.dumps(donnees, separators=(",", ":")) if donnees is not None else ""
        msg = "%%xt%%%s%%%s%%1%%%s%%" % (self.zone, commande, corps)
        envoi = "(globalThis.__ggeSendOrig||globalThis.__ggeSock.send.bind(globalThis.__ggeSock))(%s)" % json.dumps(msg)
        place = CHANGE_DE_PLACE.get(commande, "")
        if place:
            self.nb_jca += 1
        cachee = REPONSE_CACHEE.get(commande) if self.cacher_reponses else None
        if cachee or place:
            # 04/12 : la reponse sera cachee au jeu ; la page sait aussi ou est maintenant le compte
            envoi = "(()=>{%s%sreturn %s;})()" % (
                "if(globalThis.__ggeAttendre)globalThis.__ggeAttendre(%s,'bot');" % json.dumps(cachee) if cachee else "", place, envoi)
        if commande in DANS_LE_CHATEAU:
            envoi = "(()=>{if((globalThis.__ggeOu||'bot')!=='bot')return 'ailleurs';%s;return null;})()" % envoi
        r = await self._eval(envoi)
        if r.get("exceptionDetails"):
            raise ErreurCDP("envoi refuse : %s" % r["exceptionDetails"].get("text"))
        if commande in DANS_LE_CHATEAU and r.get("result", {}).get("value") == "ailleurs":
            self.recus.append((commande, 53, ""))
        return msg

    async def attendre(self, commandes, timeout=15):
        """Attend le premier message d'une des commandes. Renvoie (commande, code, payload) ou None."""
        if isinstance(commandes, str):
            commandes = {commandes}
        fin = time.time() + timeout
        while time.time() < fin:
            await self.relever()
            for i, (c, code, p) in enumerate(self.recus):
                if c in commandes:
                    return self.recus.pop(i)
            await asyncio.sleep(0.25)
        return None


# ----------------------------------------------------------------------------- logique du jeu
def json_ou_none(texte):
    try:
        return json.loads(texte)
    except Exception:
        return None


def carres(x, y, rayon):
    """Carres de 13x13 (bornes incluses) couvrant [x-rayon, x+rayon] x [y-rayon, y+rayon]."""
    x0, y0 = max(0, x - rayon), max(0, y - rayon)
    x1, y1 = x + rayon, y + rayon
    out = []
    ax = x0
    while ax <= x1:
        ay = y0
        while ay <= y1:
            out.append((ax, ay, ax + 12, ay + 12))
            ay += 13
        ax += 13
    return out


def tours_attaquables(entrees, x, y, rayon, niveau_min=0, ignorer_minuteur=False):
    """Tours (type 2) de niveau >= niveau_min, sans proprietaire (-1), avec un minuteur <= 0
    (sauf si ignorer_minuteur), triees par distance au chateau."""
    res = []
    for e in entrees.values():
        if e[0] == 2 and len(e) >= 7 and e[3] == -1 and e[4] >= niveau_min and (ignorer_minuteur or e[5] <= 0):
            d = math.hypot(e[1] - x, e[2] - y)
            if d <= rayon * 1.5:
                res.append((d, e))
    res.sort(key=lambda t: t[0])
    return res


def sauver_carte(entrees, cx, cy, kid):
    """Ecrit les tours et forteresses recues dans captures/carte_tours.json (pas de noms de joueurs)."""
    dossier = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "captures")
    try:
        os.makedirs(dossier, exist_ok=True)
        chemin = os.path.join(dossier, "carte_tours.json")
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({"chateau": [cx, cy], "kid": kid,
                       "types": dict(collections.Counter(e[0] for e in entrees.values())),
                       "tours": [e for e in entrees.values() if e[0] == 2],
                       "forteresses": [e for e in entrees.values() if e[0] == 11]}, f)
        return os.path.normpath(chemin)
    except OSError:
        return None


def vague(i, unite, quantite, outil, outil_q):
    """Une vague : tout sur le flanc gauche (comme dans les captures). Outil dans la 1re vague seulement."""
    outil_l = [outil, outil_q] if (outil is not None and i == 0) else [-1, 0]
    return {
        "L": {"T": [outil_l, [-1, 0]], "U": [[unite, quantite], [-1, 0]]},
        "R": {"T": [[-1, 0], [-1, 0]], "U": [[-1, 0], [-1, 0]]},
        "M": {"T": [[-1, 0]] * 3, "U": [[-1, 0]] * 6},
    }


def construire_cra(sx, sy, tx, ty, kid, lid, nb_vagues, unite, quantite, outil=None, outil_q=0):
    return {
        "SX": sx, "SY": sy, "TX": tx, "TY": ty, "KID": kid, "LID": lid,
        "WT": 0, "HBW": -1, "BPC": 0, "ATT": 0, "AV": 0, "LP": 0, "FC": 0,
        "PTT": 1, "SD": 0, "ICA": 0, "CD": 99,
        "A": [vague(i, unite, quantite, outil, outil_q) for i in range(nb_vagues)],
        "BKS": [], "AST": [-1, -1, -1], "RW": [[-1, 0]] * 8, "ASCT": 0,
    }


def dossier_captures():
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "captures"))


def fichier_modele(args):
    return args.modele_fichier or os.path.join(dossier_captures(), "modele_cra.json")


def resume_armee(cra):
    """Texte court : pour chaque vague, unites et outils de chaque flanc."""
    out = []
    for i, w in enumerate(cra.get("A", [])):
        parts = []
        for f, nom in (("L", "gauche"), ("M", "milieu"), ("R", "droit")):
            u = [x for x in w.get(f, {}).get("U", []) if x[0] != -1]
            t = [x for x in w.get(f, {}).get("T", []) if x[0] != -1]
            if u or t:
                parts.append("%s: unites %s outils %s" % (nom, u or "-", t or "-"))
        out.append("vague %d : %s" % (i + 1, " | ".join(parts) or "vide"))
    return out


def resume_bls(payload):
    """Resume du rapport de combat (bls) : troupes, pertes, butin de l'attaquant."""
    d = json_ou_none(payload) or {}
    for p in d.get("PBI", []):
        if isinstance(p, list) and len(p) >= 5 and p[0] != -222:
            butin = ", ".join("%s %s" % (r[0], r[1]) for r in p[4] if isinstance(r, list))
            return "troupes %s, pertes %s, butin : %s" % (p[2], p[3], butin or "aucun")
    return "rapport recu (format inattendu)"


async def demander(args_val, invite, sortie, lire):
    if args_val is not None:
        return args_val
    return (await lire(invite)).strip()


async def scenario(jeu, args, sortie=print, lire=None):
    """Deroule le test. Renvoie un petit dict de resultats (utile pour les tests automatiques)."""
    if lire is None:
        async def lire(invite):
            return await asyncio.to_thread(input, invite)
    res = {}
    cx, cy = args.chateau
    kid = args.royaume

    sortie("1/6  Connexion au WebSocket du jeu dans le Chrome...")
    url = await jeu.connecter(args.socket)
    sortie("     OK : %s" % url)
    sortie("     Detection de la zone (jusqu'a 45 s, le jeu l'envoie tout seul)...")
    z = await jeu.detecter_zone()
    sortie("     Zone : %s%s" % (jeu.zone, "" if z else "  (NON detectee : valeur par defaut, utilise --zone si ca echoue)"))

    # ---- mode apprentissage : on n'envoie rien, on enregistre l'attaque du joueur
    if args.apprendre:
        sortie("MODE APPRENTISSAGE : fais maintenant UNE attaque normale dans le jeu sur une tour,")
        sortie("avec le bouton « Remplir les vagues » (comme d'habitude). J'attends jusqu'a 10 minutes...")
        await jeu.vider()
        msg = await jeu.attendre_cra_joueur(600)
        if not msg:
            sortie("Aucune attaque detectee : arret.")
            return res
        m = re.match(r"^%xt%([^%]+)%cra%1%(.*)%$", msg, re.S)
        cra = json_ou_none(m.group(2)) if m else None
        if not cra:
            sortie("Attaque detectee mais illisible : %s" % msg[:200])
            return res
        chemin = fichier_modele(args)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({"zone": jeu.zone, "cra": cra}, f)
        sortie("ATTAQUE ENREGISTREE (modele) : %s" % chemin)
        sortie("  depart (%s, %s) -> cible (%s, %s), royaume %s, commandant (identifiant) %s"
               % (cra["SX"], cra["SY"], cra["TX"], cra["TY"], cra["KID"], cra["LID"]))
        for ligne in resume_armee(cra):
            sortie("  " + ligne)
        autres = {k: v for k, v in cra.items() if k not in ("A", "SX", "SY", "TX", "TY", "KID", "LID")}
        sortie("  autres champs : %s" % json.dumps(autres, separators=(",", ":")))
        rep = await jeu.attendre("cra", 15)
        if rep:
            d = json_ou_none(rep[2]) or {}
            sortie("  reponse du serveur : code %s, trajet %s s" % (rep[1], (d.get("AAM", {}).get("M", {}) or {}).get("TT")))
        # reponse du jeu a l'ouverture de l'ecran d'attaque (adi pour une tour, abi pour une forteresse) :
        # elle contient peut-etre ce qui fixe le nombre maximal de soldats par flanc
        await jeu.relever()
        info = next(((c, p) for (c, code, p) in reversed(jeu.recus) if c in ("adi", "abi") and code == 0), None)
        if info:
            nom = os.path.join(dossier_captures(), "apprentissage_cmd%s_%s.json" % (cra["LID"], int(time.time())))
            with open(nom, "w", encoding="utf-8") as f:
                json.dump({"cra": cra, "type": info[0], "info": json_ou_none(info[1])}, f)
            sortie("  Donnees de l'ecran d'attaque enregistrees : %s" % nom)
        else:
            sortie("  (pas d'ecran d'attaque vu avant l'envoi : ouvre l'attaque APRES avoir lance ce script)")
        res["modele"] = chemin
        return res

    modele = None
    if args.modele:
        chemin = fichier_modele(args)
        try:
            with open(chemin, encoding="utf-8") as f:
                modele = json.load(f)["cra"]
        except (OSError, KeyError, ValueError):
            sortie("Aucun modele lisible (%s). Lance d'abord --apprendre." % chemin)
            return res
        if modele.get("KID") != kid:
            sortie("Le modele est pour le royaume %s, pas %s : arret." % (modele.get("KID"), kid))
            return res
        sortie("Modele charge : %d vague(s), commandant (identifiant) %s." % (len(modele.get("A", [])), modele.get("LID")))

    # ---- 2. carte
    sortie("2/6  Carte autour du chateau (%d, %d), rayon %d (lecture seule)..." % (cx, cy, args.rayon))
    entrees = {}
    for (ax1, ay1, ax2, ay2) in carres(cx, cy, args.rayon):
        await jeu.vider()
        await jeu.envoyer("gaa", {"KID": kid, "AX1": ax1, "AY1": ay1, "AX2": ax2, "AY2": ay2})
        rep = await jeu.attendre("gaa", 10)
        if not rep:
            sortie("     (pas de reponse pour le carre %d,%d)" % (ax1, ay1))
            continue
        d = json_ou_none(rep[2]) or {}
        for e in d.get("AI", []):
            if isinstance(e, list) and len(e) >= 3 and d.get("KID", kid) == kid:
                entrees[(e[1], e[2])] = e
        await asyncio.sleep(PAUSE_ENTRE_GAA)
    sortie("     %d objets recus" % len(entrees))
    res["objets"] = len(entrees)

    census = collections.Counter(e[0] for e in entrees.values())
    sortie("     Types d'objets recus : " + ", ".join("type %s : %d" % kv for kv in sorted(census.items())))
    toutes = sorted(((math.hypot(e[1] - cx, e[2] - cy), e) for e in entrees.values() if e[0] == 2), key=lambda t: t[0])
    sortie("     %d tours (type 2) au total. Les plus proches, donnees brutes [type, x, y, proprio, niveau, minuteur, royaume] :" % len(toutes))
    for d, e in toutes[:8]:
        sortie("       distance %5.1f : %s" % (d, e))
    f = sauver_carte(entrees, cx, cy, kid)
    if f:
        sortie("     Tours et forteresses enregistrees dans : %s" % f)
    cands = tours_attaquables(entrees, cx, cy, args.rayon, args.niveau_min, args.ignorer_minuteur)
    res["tours_total"] = len(toutes)
    sortie("     %d tours retenues (niveau >= %d%s)" % (len(cands), args.niveau_min,
                                                     ", minuteur ignore" if args.ignorer_minuteur else ", minuteur <= 0"))
    for d, e in cands[:5]:
        sortie("       tour (%d, %d)  niveau %s  minuteur %s  distance %.1f" % (e[1], e[2], e[4], e[5], d))
    if args.cible:
        tx, ty = args.cible
    elif cands:
        tx, ty = cands[0][1][1], cands[0][1][2]
    else:
        sortie("     Aucune tour retenue : arret. (essaie --ignorer-minuteur ou --niveau-min 0, ou --cible X Y)")
        return res
    res["cible"] = (tx, ty)
    sortie("     Cible retenue : (%d, %d)" % (tx, ty))

    # ---- 3. infos d'attaque
    sortie("3/6  Infos d'attaque (adi, lecture seule)...")
    await jeu.vider()
    await jeu.envoyer("adi", {"SX": cx, "SY": cy, "TX": tx, "TY": ty, "KID": kid})
    rep = await jeu.attendre("adi", 15)
    if not rep or rep[1] != 0:
        sortie("     Reponse inattendue : %s" % (str(rep)[:300] if rep else "aucune"))
        return res
    d = json_ou_none(rep[2]) or {}
    try:
        nom_adi = os.path.join(dossier_captures(), "adi_%s.json" % int(time.time()))
        with open(nom_adi, "w", encoding="utf-8") as f:
            f.write(rep[2])
        sortie("     Reponse adi enregistree (commandants, equipements, troupes) : %s" % nom_adi)
    except Exception as e:
        sortie("     (adi non enregistree : %s)" % e)
    inventaire = sorted(((u[0], u[1]) for u in d.get("gui", {}).get("I", [])), key=lambda t: -t[1])
    commandants = sorted(d.get("gli", {}).get("C", []), key=lambda c: c.get("ID", 0))
    res["inventaire"] = inventaire
    res["commandants"] = [(c.get("ID"), c.get("N")) for c in commandants]
    sortie("     Troupes disponibles (id : quantite), les plus nombreuses d'abord :")
    sortie("       " + "  ".join("%s:%s" % t for t in inventaire[:15]))
    sortie("     Commandants (numero du jeu -> identifiant, nom) :")
    for pos, c in enumerate(commandants, 1):
        sortie("       %2d -> %s  %s" % (pos, c.get("ID"), c.get("N")))
    if args.lecture_seule:
        sortie("Mode lecture seule : arret avant toute attaque.")
        return res

    # ---- 4. choix
    sortie("4/6  Choix de l'attaque")
    if args.auto:
        pos = int(await demander(args.commandant, "     Numero du commandant (colonne de gauche) : ", sortie, lire))
        if not 1 <= pos <= len(commandants):
            sortie("     Numero hors liste : arret.")
            return res
        cmd = commandants[pos - 1]
        lid = cmd["ID"]
        chemin_items = os.path.join(dossier_captures(), "items.json")
        unites = combat.charger_unites(chemin_items)
        effets = combat.effets_par_type(chemin_items)
        bonus_lu = combat.bonus_commandant(cmd, effets, combat.ZONE_TOUR)
        bonus = bonus_lu if args.avec_bonus else 0     # par defaut : plafond SANS bonus (jamais de depassement)
        niv_brut = combat.niveau_cible(d)
        niv = combat.niveau_effectif(niv_brut)
        nb = int(args.vagues) if args.vagues else 4
        stock = combat.inventaire_depuis_adi(d.get("gui", {}).get("I", []))
        vagues_calc, _ = combat.remplir_flanc_gauche(stock, unites, niv, bonus, nb, args.outil_quantite or 10,
                                                      args.outil if args.outil is not None else 614)
        sortie("     Remplissage auto : niveau cible %s (retenu %s), plafond %d par flanc "
               "(bonus du commandant lu : %d %%, %s)"
               % (niv_brut, niv, combat.soldats_flanc(niv, bonus), bonus_lu,
                  "APPLIQUE" if args.avec_bonus else "ignore par prudence, option --avec-bonus pour l'appliquer"))
        cra = construire_cra(cx, cy, tx, ty, kid, lid, 0, 0, 0)
        cra["A"] = [combat.vers_paquet(v) for v in vagues_calc]
        unite = quantite = "auto"
    elif modele is not None:
        if args.commandant is not None:
            pos = int(args.commandant)
            if not 1 <= pos <= len(commandants):
                sortie("     Numero hors liste : arret.")
                return res
            lid = commandants[pos - 1]["ID"]
        else:
            lid = modele["LID"]
            pos = next((i for i, c in enumerate(commandants, 1) if c.get("ID") == lid), None)
            if pos is None:
                sortie("     Le commandant du modele (id %s) n'est pas dans ta liste : arret." % lid)
                return res
        cra = json.loads(json.dumps(modele))
        cra.update({"SX": cx, "SY": cy, "TX": tx, "TY": ty, "KID": kid, "LID": lid})
        nb = len(cra.get("A", []))
        unite = quantite = "du modele"
    else:
        pos = int(await demander(args.commandant, "     Numero du commandant (colonne de gauche) : ", sortie, lire))
        if not 1 <= pos <= len(commandants):
            sortie("     Numero hors liste : arret.")
            return res
        lid = commandants[pos - 1]["ID"]
        unite = int(await demander(args.unite, "     Identifiant de l'unite a envoyer (flanc gauche) : ", sortie, lire))
        quantite = int(await demander(args.quantite, "     Quantite par vague : ", sortie, lire))
        nb = int(await demander(args.vagues, "     Nombre de vagues : ", sortie, lire))
        cra = construire_cra(cx, cy, tx, ty, kid, lid, nb, unite, quantite, args.outil, args.outil_quantite)
    texte = "%%xt%%%s%%cra%%1%%%s%%" % (jeu.zone, json.dumps(cra, separators=(",", ":")))
    res["cra"] = texte

    # ---- 5. confirmation
    sortie("5/6  Paquet d'attaque pret : tour (%d, %d), commandant n.%d (id %s), %d vague(s)" % (tx, ty, pos, lid, nb))
    for ligne in resume_armee(cra):
        sortie("     " + ligne)
    if not args.oui:
        rep_ok = (await lire("     Taper OUI pour envoyer l'attaque (autre chose = annuler) : ")).strip()
        if rep_ok != "OUI":
            sortie("     Annule. Rien n'a ete envoye.")
            return res
    await jeu.vider()
    await jeu.envoyer("cra", cra)
    rep = await jeu.attendre("cra", 15)

    # ---- 6. resultat
    sortie("6/6  Reponse du serveur")
    if not rep:
        sortie("     Aucune reponse au cra.")
        return res
    res["code"] = rep[1]
    d = json_ou_none(rep[2]) or {}
    if rep[1] == 0 and "AAM" in d:
        tt = d["AAM"]["M"].get("TT")
        res["tt"] = tt
        sortie("     ATTAQUE PARTIE : trajet %s s (mouvement %s)" % (tt, d["AAM"]["M"].get("MID")))
        sortie("     Contenu de la reponse (armee enregistree par le serveur, a me transmettre) :")
        sortie("     " + json.dumps(d["AAM"], separators=(",", ":"))[:1500])
        if args.sans_attendre:
            return res
        sortie("     J'attends l'arrivee et le rapport de combat (Ctrl+C pour arreter)...")
        fin = time.time() + (tt or 60) + 180
        vus = set()
        while time.time() < fin and vus != {"cat", "bls"}:
            m = await jeu.attendre({"cat", "bls"}, 5)
            if not m or m[0] in vus:
                continue
            vus.add(m[0])
            if m[0] == "cat":
                sortie("     Arrivee detectee (cat) : l'armee repart.")
            else:
                res["bls"] = resume_bls(m[2])
                sortie("     Rapport de combat (bls) : %s" % res["bls"])
    else:
        sortie("     Code %s : attaque REFUSEE ou reponse inattendue. Contenu brut (a me transmettre) :" % rep[1])
        sortie("     " + rep[2][:600])
    return res


# ----------------------------------------------------------------------------- lancement
def lire_args(argv=None):
    p = argparse.ArgumentParser(description="Test d'envoi sur un compte de test (voir l'en-tete du fichier).")
    p.add_argument("--chateau", nargs=2, type=int, metavar=("X", "Y"), required=True,
                   help="coordonnees de ton chateau dans le royaume choisi")
    p.add_argument("--royaume", type=int, default=0, help="0 vert, 1 sables, 2 glacier, 3 feu (defaut 0)")
    p.add_argument("--rayon", type=int, default=13, help="rayon de recherche en cases (defaut 13)")
    p.add_argument("--cible", nargs=2, type=int, metavar=("X", "Y"), help="forcer la cible")
    p.add_argument("--lecture-seule", action="store_true", help="s'arreter avant d'attaquer")
    p.add_argument("--niveau-min", type=int, default=0, help="niveau minimal des tours (defaut 0 = toutes)")
    p.add_argument("--apprendre", action="store_true",
                   help="enregistre l'attaque que TU lances dans le jeu (avec Remplir les vagues) comme modele")
    p.add_argument("--auto", action="store_true",
                   help="remplit comme le jeu (meilleur soldat, plafond du flanc gauche) + echelles sur la vague 1")
    p.add_argument("--avec-bonus", action="store_true",
                   help="avec --auto : applique le bonus de flanc du commandant (non verifie sur tous les cas)")
    p.add_argument("--modele", action="store_true", help="rejoue le modele enregistre sur la tour la plus proche")
    p.add_argument("--modele-fichier", default=None, help="chemin du modele (defaut captures/modele_cra.json)")
    p.add_argument("--ignorer-minuteur", action="store_true",
                   help="ne pas filtrer sur le minuteur (le serveur refusera si la tour n'est pas attaquable)")
    p.add_argument("--commandant", help="numero du commandant dans la liste du jeu")
    p.add_argument("--unite", help="identifiant de l'unite (flanc gauche)")
    p.add_argument("--quantite", help="quantite par vague")
    p.add_argument("--vagues", help="nombre de vagues")
    p.add_argument("--outil", type=int, default=None, help="identifiant d'un outil (1re vague)")
    p.add_argument("--outil-quantite", type=int, default=0)
    p.add_argument("--oui", action="store_true", help="ne pas demander de confirmation (a eviter)")
    p.add_argument("--sans-attendre", action="store_true", help="ne pas attendre le rapport de combat")
    p.add_argument("--socket", default=MOTIF_SOCKET, help="motif de l'adresse du WebSocket du jeu")
    p.add_argument("--zone", default=None, help="zone du serveur (ex. EmpireEx_3), detectee automatiquement sinon")
    return p.parse_args(argv)


async def principal(args):
    import websockets
    try:
        info = json.load(urllib.request.urlopen("%s/json/version" % CDP_HTTP, timeout=5))
    except Exception as e:
        print("Impossible de joindre Chrome sur le port 9222.")
        print("Lance d'abord outils/lancer_chrome.bat, connecte-toi au jeu, puis relance ce script.")
        print("Detail :", e)
        return
    async with websockets.connect(info["webSocketDebuggerUrl"], max_size=None) as ws:
        nav = Navigateur(ws)
        await nav.demarrer()
        jeu = Jeu(nav, args.zone)
        try:
            await scenario(jeu, args)
        except ErreurCDP as e:
            print("Erreur :", e)
            print("Verifie que tu es bien connecte au jeu dans CE Chrome, puis recommence.")


if __name__ == "__main__":
    try:
        asyncio.run(principal(lire_args()))
    except KeyboardInterrupt:
        print("\nArret.")
