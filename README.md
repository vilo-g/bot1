# Bot Goodgame Empire — attaques de forteresses et de tours

Ce dossier contient TOUT le projet. Tout ce qu'on apprend est noté dans `docs/`,
tout le code du bot ira dans `src/`.

## Principe retenu

Le message de connexion (`lli`) contient un jeton reCAPTCHA (`RCT`) fabriqué par la page, qu'un programme
ne peut pas produire. Le bot pilote donc un vrai Chrome (profil dédié `profil-chrome/`) :
1. `src/session.py` ouvre ce Chrome, reprend la session déjà enregistrée ou se connecte avec le mot de passe
   (enregistré dans l'interface, chiffré par Windows, ou demandé à l'écran), et se déconnecte proprement à l'arrêt ;
2. les modules (`src/tours.py`...) utilisent la connexion WebSocket de la page : ils lisent ce que le serveur
   envoie et envoient les ordres (`cra`, `gaa`, `adi`, `pin`...).

Tourne en local sur le PC de chaque joueur. Les identifiants ne quittent jamais la machine.

## Dossiers

| Dossier     | Contenu |
|-------------|---------|
| `docs/`     | Le protocole (`protocole.md`), les questions ouvertes (`a-decouvrir.md`), la conception (`conception.md`) et les captures du bot d'exemple (`exemple-bot/`) |
| `outils/`   | `observer.py` (observe), `test_envoi.py` (fonctions de base du jeu, utilisées par le bot), `connexion_auto.py` (connexion), `telecharger_items.py` (données du jeu), et les lanceurs `.bat` |
| `captures/` | Journaux enregistrés par `observer.py` (PRIVÉ, voir plus bas) |
| `comptes/`  | Les comptes ajoutés dans l'interface (PRIVÉ) : réglages, captures et Chrome de chacun |
| `src/`      | Le code du bot : `comptes.py` (plusieurs comptes en même temps, voir `docs/lanceur.md`), `session.py` (connexion/déconnexion), `serveurs.py` (serveurs du jeu, choix dans la page Compte), `combat.py` (formules du jeu), `cases.py` (attaque réglée case par case, commune à tous les modules), `tours.py` (module tours), `forteresses.py` (module forteresses), `achats.py` (module achats : surplus de pièces dépensé en engins), `defense.py` (module défense : soldats à l'abri quand un château est attaqué), `transferts.py` (module transferts : ressources réparties entre les royaumes, voir `docs/module-transferts.md`), `montee.py` (module Tours lev max : monter une tour au niveau max), `evenements.py` (module Événements : nomades, Corbeaux de sang ou samouraïs, voir `docs/module-evenements.md`), `berimond.py` (module Bérimond : camp, recharge en soldats et attaques des tours pendant la Bataille, voir `docs/module-berimond.md`), `difficulte.py` (difficulté des événements), `daimyo.py` (module Daimyo : châteaux attaqués et cantons défendus pendant les samouraïs), `iles.py` et `attaque_auto.py` (module Îles, attaque choisie par le bot), `khan.py` + `khan_defense.py` (module Khan : attaque du camp du Khan de l'alliance et défense contre ses attaques), `bot.py` (lanceur commun), `interface.py` + `interface.html` (interface graphique) |

## Lancer le bot

- `outils\lancer_bot_connexion.bat` : connexion seule (test de la session, Ctrl+C = déconnexion).
- **`outils\lancer_interface.bat` : interface graphique** (page dans le navigateur, sur ce PC : réglages des modules,
  démarrer / arrêter, journal en direct ; voir `docs/interface.md`).
- **`outils\lancer_bot.bat` : lanceur commun** (une seule connexion ; tu choisis les modules à faire tourner : tours,
  forteresses, ou les deux en même temps ; voir `docs/lanceur.md`). Exemple : `outils\lancer_bot.bat --modules 1;2`.
- `outils\lancer_bot_tours.bat` : module tours (questions de configuration au premier lancement, voir
  `docs/module-tours.md`). Option `--simulation` pour tout faire sans envoyer d'attaque.
- `outils\lancer_bot_forteresses.bat` : module forteresses (forteresses lues sur la carte du jeu, voir
  `docs/module-forteresses.md`). Mêmes options.

Pubs : tant que le bot tourne, il bloque les pubs dans l'onglet du jeu (le jeu charge plus vite) ; case « Bloquer les pubs du jeu »
dans le tableau de bord de l'interface pour les laisser (argument `--sans-bloqueur-pub`).

Où mettre le dossier du bot : de préférence **hors de Documents et de OneDrive** (par exemple `C:\bot`). Si la protection
« Dossiers contrôlés » de Sécurité Windows est active, Windows empêche Python de créer des fichiers dans Documents et
OneDrive (Python l'affiche « No such file or directory ») ; le bot le détecte au démarrage et explique quoi faire (déplacer
le dossier, ou autoriser python.exe dans la protection contre les ransomwares).

## Lancer une capture

1. Double-clic sur `outils/lancer_chrome.bat` : ouvre le Chrome réservé au bot.
2. Double-clic sur `outils/lancer_observer.bat` : branche l'observateur (laisse la fenêtre ouverte).
3. Connecte-toi au jeu dans ce Chrome, puis joue normalement (voir `docs/a-decouvrir.md`).
4. `Ctrl+C` dans la fenêtre de l'observateur. Les fichiers sont dans `captures/`.

## Règles de confidentialité

- `captures/`, `profil-chrome/` et `comptes/` sont privés : ne jamais les envoyer ni les partager (`captures/identifiants.json` contient
  ton mot de passe chiffré). `profil-chrome/` garde ta session de jeu : n'envoie jamais ton dossier `bot`.
- `observer.py` masque l'identifiant, le mot de passe et les jetons avant d'écrire.
  Avant d'envoyer un extrait quelque part, ouvre-le dans le Bloc-notes et cherche `"PW"` :
  tu dois lire `XXXX(longueur ...)`.

## Avancement

- [x] Format des messages, séquence de connexion, paquet d'attaque `cra` (voir `docs/protocole.md`)
- [x] Liste des commandants et châteaux : fournis par le serveur à la connexion
- [x] Carte : réponses à `gaa` (tours = type 2, forteresses = type 11, avec leur minuteur)
- [x] Troupes disponibles (`adi` / `abi`), durée du trajet et rapport de combat
- [x] Rythme du `pin` (60 s)
- [x] `test_envoi.py` écrit : vérifié sur un faux serveur dans un vrai Chromium, et son `cra` est identique octet pour octet
      à ceux du jeu
- [ ] Test d'envoi sur le VRAI jeu, compte de test (fait)
- [ ] Minuteurs des tours et forteresses, plafond de troupes par flanc, erreurs du serveur
- [x] Connexion automatique robuste + déconnexion propre (`src/session.py`)
- [x] Module tours : assistant de configuration, remplissage automatique, boucle d'attaque (`src/tours.py`)
- [x] Module tours validé sur le vrai jeu : cheval pièces/plumes, échelles, plusieurs commandants, retour réel, 4 s entre attaques
- [x] Module tours : plusieurs royaumes à la fois, tour la plus proche d'abord, châteaux lus sur le compte (à valider sur le vrai jeu)
- [x] Module tours : présélections (mode P, lues avec `gas`) codées, à valider sur le vrai jeu
- [x] Module tours : réglages séparés par royaume (mode, soldat, côtés/présélections, échelles, cheval, rayon), commandants communs
- [x] Module forteresses : assistant (commandants propres, royaumes 1/2/3, réglages par royaume, distance max), forteresses lues sur la carte du jeu avec leur minuteur, soldat le plus rapide, présélections (`src/forteresses.py`), à valider sur le vrai jeu
- [x] Module achats : à partir d'un seuil de pièces, 10 % du seuil dépensés en engins, répartis par royaume puis par engin (page Achats de l'interface)
- [x] Module défense : château attaqué -> ses soldats partent en soutien chez le membre de l'alliance en protection le plus proche, puis sont rappelés ; pause des autres modules sur ce monde ; porte de secours (rubis) en option ; réaction à partir de X soldats, ou (option, 06/12) X soldats OU / ET Y engins quand le jeu donne le détail de l'attaque ; canto programmé tous les jours à une heure choisie, de 1 à 12 h, pour les châteaux principaux et avant-postes choisis (10/12)
- [x] Module transferts : ressource spéciale de chaque royaume et bois/pierre en trop envoyés vers les royaumes qui en manquent
- [x] Module transferts (23/12) : envois groupés, ce que Matériaux consomme d'abord, passe-temps seulement quand un bâtiment allait s'arrêter (à observer sur le vrai jeu)
- [x] Module transferts (23/12) : royaume qui perd de la nourriture, du miel ou de l'hydromel rempli par un autre quand sa réserve tombe au % choisi (à observer sur le vrai jeu)
- [x] Module recrutement : stock, coût réel, nombre par emplacement et niveau vérifiés avant chaque lancement, composants partagés entre les châteaux (23/12)
- [x] Module recrutement, ateliers de siège et de défense (31/12) : engins en matériaux spéciaux, en bois et en pierre ; stock vérifié avant chaque lancement, jamais de rubis (à observer sur le vrai jeu)
- [x] Module recrutement, hôpital (30/12) : blessés soignés dans tous les châteaux qui ont un hôpital (en pièces, jamais en rubis), aide de l'alliance demandée ; suppression des blessés à rubis en option (à observer sur le vrai jeu)
- [x] Module matériaux : ressources vérifiées avant chaque fabrication, autre matériau choisi tout seul si aucune case n'est possible (23/12)
- [x] Module recrutement, option fête (09/12) : achète la fête jusqu'à 30 jours d'avance, puis plus rien jusqu'à moins de 3 jours (24/12 ; accélération du recrutement de tout le compte, les achats s'empilent), payée en nourriture par le château principal d'un royaume du module Tours seulement si sa production de nourriture est positive et qu'il en a assez (à valider sur le vrai jeu)
- [x] Module tours : option d'achat automatique d'échelles en bois (moins de 3000 -> 10 000 achetées si plus de 5 M de pièces)
- [x] Module tours : option de vente automatique de l'équipement par rareté (09/12 ; héros de commandant et de bailli compris en option, 11/12 ; jamais les objets avec gemme ou améliorés, ni ceux portés)
- [x] Module tours : option de vente automatique des gemmes (20/12) : reliques, uniques, et normales par niveau (1 à 13) ; jamais les reliques améliorées ni les gemmes posées sur un objet (à valider sur le vrai jeu)
- [x] Module tours, vente (24/12) : bonus à garder, choisis par rareté dans une fenêtre ; vendu seulement quand il reste moins de 10 % de place (à valider sur le vrai jeu)

## Attention

Ce genre d'automatisation est contraire aux conditions d'utilisation de Goodgame ;
un compte peut être suspendu. Tester d'abord sur un compte secondaire.
