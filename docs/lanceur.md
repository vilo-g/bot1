# Lanceur commun (`src/bot.py`)

Une seule connexion au compte, et les modules choisis tournent **en même temps**.

Lancement : `outils\lancer_bot.bat`

| Commande | Effet |
|----------|-------|
| `outils\lancer_bot.bat` | demande les modules à lancer (Entrée = le dernier choix) |
| `outils\lancer_bot.bat --modules "1"` | seulement les tours |
| `outils\lancer_bot.bat --modules "2"` | seulement les forteresses |
| `outils\lancer_bot.bat --modules "1;2"` | les deux (on peut aussi écrire `"tours;forteresses"`) |

Mets les guillemets autour de la liste dans la fenêtre de commande. Autres options : `--duree 3h`, `--simulation`,
`--max-attaques N` (au total, tous modules confondus), `--reconfigurer` (refait la configuration des modules choisis),
`--oui`, `--avec-bonus`, `--pseudo`, `--pause-joueur 60` (secondes après ton dernier clic avant la reprise, 10 à 3600),
`--limite-jour 3500` (plus d'attaque après ce nombre dans la journée, voir plus bas), `--sans-pause-joueur` (pas de pause quand tu joues dans la fenêtre du jeu, voir
plus bas). Arrêt : **Ctrl+C** (déconnexion propre). Sans `--duree`, le bot tourne jusqu'à Ctrl+C.

Les lanceurs d'un seul module (`lancer_bot_tours.bat`, `lancer_bot_forteresses.bat`) marchent toujours. Ne jamais lancer
deux `.bat` en même temps : le deuxième couperait la session du premier.

## Plusieurs comptes en même temps (02/01/2027, `src/comptes.py`)

Un seul dossier du bot suffit : tableau de bord, carte « Tes comptes », bouton « Ajouter un compte » (8 comptes au plus, réglages
vides ou copiés d'un autre compte par `src/copie_reglages.py`). Chaque compte a sa page (8770, 8771...), son Chrome (9222, 9223...)
et son dossier : le compte 1 est le dossier du bot, les suivants sont dans `comptes/2/`, `comptes/3/`... (privés, jamais publiés).
Le programme et `captures/items.json` sont communs : une mise à jour vaut pour tous, et demande que tous les bots soient arrêtés.
Fermer la fenêtre noire de l'interface ferme toutes les pages ; les bots continuent. Ouvrir `lancer_interface.bat` une deuxième fois
remontre la page (avant, Windows laissait deux interfaces sur la même page). Le même pseudo sur le même serveur est refusé si son bot
tourne déjà dans un autre compte. Les autres `.bat` de `outils` ne servent que le compte 1.

## Déroulement

1. **Avant la connexion** : choix des modules (gardé dans `config.json`, rubrique `"lanceur"`), puis, pour chaque module
   choisi, sa configuration habituelle (rubrique `"tours"`, `"forteresses"` : Entrée = on reprend) et ses fichiers.
2. **Connexion** au compte (une seule fois). Le bot ouvre Chrome sur une page vide, se met à l'écoute, puis charge le jeu.
   23/12 : il lit la réponse du serveur dès qu'elle arrive. Avant, il cherchait la connexion du jeu dans toute la mémoire de la
   page (4 s à chaque fois) et ne regardait que toutes les 2 s. Mesuré sur un faux jeu : 26 s → 7 s avec le mot de passe.
   - **Session enregistrée ou mot de passe ?** La page dit si le jeu a gardé une session (oui / non, jamais son contenu).
     Oui : le jeu se connecte tout seul. Non, ou session refusée : le mot de passe est tapé dès que l'écran de connexion est
     prêt. Pendant ce temps, si le jeu se connecte tout seul (page lente), le bot continue tout de suite.
   - **Toujours le bon compte** (29/12) : à l'arrêt (bouton, durée finie, erreur), Chrome oublie le compte, comme avec le bouton
     de déconnexion du jeu. Au lancement suivant, le bot tape le pseudo et le mot de passe de la page Compte. Au lancement, une
     connexion gardée pour un autre pseudo (bot fermé d'un coup, connexion à la main) est oubliée avant que le jeu s'en serve.
     Après une coupure d'internet, la connexion est gardée : même compte, sans retaper le mot de passe.
   - **Clic pas pris** : juste après le chargement, le jeu rate parfois le clic sur « Connexion ! ». Le bot reclique (20 s au
     plus) avant de lancer le calibrage complet (avant : calibrage au premier clic raté, jusqu'à 6 min).
   - **Fenêtre des cookies** (Chrome neuf) : elle cache le jeu. Le bot clique sur « Refuser », jamais sur « Accepter ». Sans
     bouton « Refuser », il ne clique nulle part et attend ta réponse (2 min 30).
   - **Page lente** : attente jusqu'à 4 min, page rechargée au bout de 60 s puis de 150 s.
   - **Refus du serveur** (mot de passe, pseudo inconnu, compte banni, trop d'essais) : dit en clair, avec le temps qui reste si
     le jeu le donne. Jamais retenté tout seul.
   - **Arrêter** marche aussi pendant la connexion. Chrome fermé pendant la connexion : vu tout de suite (avant : 4 min).
3. **Démarrage de chaque module** : châteaux, présélections, cheval ; pour les forteresses, lecture de la carte.
   Les lignes de chaque module sont précédées de son nom : `[TOURS] ...`, `[FORT] ...`.
   **Commandants pas débloqués** (18/12) : on peut choisir les numéros 1 à 50 (35 au départ, jusqu'à 50 avec une recherche du
   jeu). Avant de démarrer les modules, le bot lit la liste des commandants du joueur (`gli`) : un numéro plus grand que leur
   nombre n'est pas débloqué. Il est retiré pour ce lancement (`config.json` garde le choix) et le module tourne avec les
   autres ; un module qui n'en a plus aucun ne démarre pas. Console : `[TOURS] ERREUR : commandant(s) 49 pas debloque(s) : ton
   compte a 35 commandants. Le bot n'attaque pas avec ; il continue avec 1;2;3.`, et une ligne rouge dans le tableau de bord.
   **Commandants réservés** (31/12) : ceux des Îles, de Bérimond, du Khan, d'un événement et des Tours lev max ne servent qu'à leur
   module tant qu'il attaque ; les forteresses n'en prennent plus. Seule la Défense peut en prendre un, en urgence. Le même numéro dans
   deux modules cochés : message rouge sous le champ, et le lancement est refusé (interface et site). Tours et Forteresses peuvent
   toujours partager. Un redémarrage tout seul (coupure, mise à jour) n'est pas refusé : le premier module de `Partage.EXCLUSIFS` garde
   le commandant, et la console le dit.
   Débloqués pendant que le bot tourne : pris en compte au prochain lancement. Liste pas lue : le module le voit à sa première
   attaque avec ce numéro et l'ignore.
4. **En marche** : le lanceur fait passer le module dont l'heure est venue (chaque module dit dans combien de secondes il
   veut repasser), puis le suivant. Deux modules ne parlent jamais au jeu en même temps.
5. **Arrêt d'un module** (plus de soldat, 3 refus du serveur, commandants absents...) : les autres continuent.
   Si la connexion est coupée (le joueur s'est connecté ailleurs), tout s'arrête.
6. **Coupure de la connexion internet** (wifi, box) : avec la case « Relancer après une coupure
   internet » (tableau de bord de l'interface, cochée par défaut), le bot voit la coupure, attend que la connexion revienne
   et tienne 20 s, puis se reconnecte et relance les mêmes modules. C'est la même session : durée, pièces et rubis comptés
   ensemble, compteurs d'attaques et limites qui continuent. Un module arrêté bien avant la coupure (niveau visé, plus de
   soldats...) n'est pas relancé. Jamais de relance après un arrêt demandé (bouton, Ctrl+C), ni quand le jeu ferme la
   connexion alors qu'internet marche (joueur qui se connecte, maintenance) ; au plus 6 relances par heure.
   Gardés après la relance (29/12) : attaques en route de Tours lev max, des événements et de Berimond, soutiens et attaques
   envoyés à la main, attaques de Berimond arrêtées après trop de défaites, vraies heures de retour des commandants.
   Comment le bot reconnaît une coupure : Chrome hors ligne, ou internet testé toutes les 5 s (simple connexion à
   1.1.1.1, 8.8.8.8 ou 9.9.9.9) coupé dans les 2 min avant la fermeture du jeu, ou pas d'internet au moment où il la voit.
7. **Connexion du bot à Chrome perdue** (04/12 : PC mis en veille, changement de wifi, Chrome fermé ou planté) : la
   liaison entre le bot et Chrome se ferme d'un coup. Ce n'est plus compté comme une « erreur inattendue » du module qui
   parlait à Chrome à ce moment-là : tout le bot se reconnecte comme pour une coupure (attente d'internet si besoin, Chrome
   rouvert) et **tous** les modules sont relancés. Console : `CONNEXION A CHROME PERDUE a ...` quand internet marche, sinon
   `COUPURE DE LA CONNEXION INTERNET`. Avant, le 04/12 : tours, forteresses et matériaux s'étaient arrêtés sur
   `ConnectionClosedError` à 06:53, le PC est resté muet 9 minutes (veille ?), la coupure n'a été vue qu'à 07:02, et
   ces trois modules, arrêtés « bien avant la coupure », n'ont pas été relancés.
   23/12, **page du jeu bloquée** : Chrome marche mais la page ne répond plus du tout (3 essais de suite). Le bot la ferme, en ouvre
   une neuve et relance les modules (`PAGE DU JEU BLOQUEE a ...`), au lieu de s'arrêter. Pendant un long passage d'un module, la
   connexion est vérifiée toutes les 10 s (avant : 2 min), et un arrêt demandé laisse 15 s au passage pour finir. Quand le jeu
   ferme la connexion alors qu'internet marche, l'heure et le code donné par le serveur sont dans le journal.
   **Plusieurs bots sur un PC** (29/12). Un dossier par bot (réglages, `captures`, `profil-chrome`) et un numéro de port de Chrome par
   bot : variable `GGE_PORT_CHROME` (9222 sans elle), plus `--port` pour sa page. Avant de toucher à un onglet, le bot vérifie que le
   Chrome trouvé sur ce port utilise bien SON profil (`connexion_auto.verifier_chrome`) ; sinon il s'arrête et dit pourquoi. Un seul
   bot se connecte à la fois (`session.TourConnexion`, verrou dans le dossier temporaire de Windows, rendu tout seul si le bot est
   tué) ; les autres écrivent `j'attends mon tour`. Le tour est laissé aux autres pendant que le joueur tape son mot de passe.
   Testé avec de vrais Chrome et une fausse page du jeu ; pas encore avec deux comptes.
   **Mode économe** (29/12, éteint par défaut) : case du tableau de bord ou `--econome`. Chrome est ouvert sans carte graphique
   (`--disable-gpu`) ; la connexion se fait en taille normale, puis la page passe en 320 × 150 et 5 images par seconde
   (`connexion_auto.alleger`). Seul l'affichage change. Mesuré sur l'écran de connexion : environ 30 % de mémoire en moins, processeur
   presque à zéro ; pas encore mesuré avec un compte connecté. Un Chrome déjà ouvert garde son ancien réglage : le bot le dit.
   **Ménage de la mémoire** (30/12, `bot.MenagePage`) : toutes les 20 min, quand aucun module n'a rien à faire pendant 2 s, le bot
   demande à Chrome de rendre la mémoire que la page du jeu n'utilise plus (`HeapProfiler.collectGarbage`). Rien n'est envoyé au
   jeu, la page n'est pas rechargée. Mesuré sur le serveur, en 8 h : 1,3 → 2,1 Go par compte, dont 0,7 Go réservés par Chrome pour
   ses objets et moins de 0,1 Go utilisés. Un ménage après 9 h, compte connecté : 500 Mo rendus en 0,6 s.
8. **Onglet du jeu au premier plan** (10/12) : au lancement et à chaque relance, le bot prend l'onglet du jeu (celui de
   goodgamestudios, pas le premier onglet venu) et le met au premier plan comme un clic dessus, **avant** de le
   recharger : fenêtre de Chrome ressortie si elle était réduite, onglet réveillé s'il était en veille. En arrière-plan,
   Chrome ralentit l'onglet et le jeu chargeait mal (relance du 10/12 à 03:32 ratée). Tu peux changer d'onglet une fois le bot
   prêt. Un onglet que tu as ouvert sur un autre site n'est jamais remplacé. Quand le bot (ou
   `lancer_chrome.bat`) ouvre Chrome lui-même, il ajoute `--disable-background-timer-throttling
   --disable-backgrounding-occluded-windows --disable-renderer-backgrounding` : le jeu tourne normalement même caché
   (seulement si Chrome n'était pas déjà ouvert).
   - un onglet qui ne répond pas en 8 s (onglet en veille) est laissé de côté au lieu d'arrêter le bot (avant :
     `ERREUR INATTENDUE (TimeoutError)` dans `sessions` / `Runtime.enable`) ;
   - 23/12 : l'onglet du jeu lui-même ne répond pas en 6 s (page figée) : il est fermé et un onglet neuf le remplace ;
   - une relance qui échoue alors qu'internet marche (Chrome lent, onglet qui ne répond pas) est réessayée 30 s après,
     3 fois de suite au plus (`La reconnexion n'a pas abouti (...) : nouvel essai dans 30 s (1/3).`) ; jamais pour un mot
     de passe refusé ou un mauvais monde.

## Jouer dans la fenêtre du jeu pendant que le bot tourne (04/12)

**Pause.** Dès ton premier clic (ou toucher, touche du clavier, molette) dans la page du jeu de la fenêtre Chrome du bot,
les modules s'arrêtent **entre deux actions** : le module en cours finit l'action commencée (jamais une attaque à moitié
préparée : si tu cliques pendant sa préparation, elle n'est pas envoyée) et plus rien ne part. Le **Khan** continue
(à l'heure). Les modules reprennent **après le délai choisi depuis ton dernier clic** : champ « reprise après … s »
du tableau de bord, 60 s par défaut, **10 s au moins** (pour que ton action soit bien finie), 1 h au
plus.

**Défense : soldats et engins de l'attaque** (06/12, page Défense, « Quand réagir ») : en plus du nombre de soldats, option
« Compter aussi les engins » avec un nombre d'engins et une condition :
- **soldats OU engins** : le bot met les soldats à l'abri dès que l'attaque a au moins X soldats, ou au moins Y engins ;
- **soldats ET engins** : seulement si elle a les deux à la fois.

Le jeu n'annonce souvent qu'une estimation de la taille de l'attaque ; le nombre d'engins n'est connu que quand il donne le
détail (soldats et engins séparés), parfois dès l'apparition, parfois en approchant. Tant qu'il ne l'a pas donné, le bot
décide sur les soldats seulement (comme sans l'option) ; dès que le détail arrive, il applique la condition. Une attaque
pas défendue qui devient assez grosse en approchant est défendue (`ATTAQUE PRECISEE sur ... : 20 soldat(s) et 120 engin(s)
... Mise a l'abri des soldats.`) ; une attaque déjà défendue le reste (ses soldats sont peut-être déjà partis). Console à
l'apparition : `... : 29 soldat(s) estime(s) (engins pas encore connus)` ou `... : 120 soldat(s) et 45 engin(s)`.

**La défense attend aussi** : c'est toi qui décides (te défendre avec tes soldats, les envoyer ailleurs...). Option de la
page Défense « Reprendre la main au dernier moment » (cochée par défaut, 60 s, réglable de 10 à 600 s) : une attaque qui
**apparaît** pendant que tu joues et qui arrive dans moins de ce délai est défendue par le bot, pour ce château seulement :
tous ses soldats partent à l'abri chez le membre en protection le plus proche, et la porte est ouverte si l'envoi n'a pas
pu se faire dans les dernières secondes (option « Porte de secours », comme d'habitude) ; les soldats sont rappelés après
l'attaque, même si tu joues encore. Console : `ATTAQUE DETECTEE ... le bot REPREND LA MAIN pour ce chateau`. Une attaque
apparue plus tôt reste à toi tant que tu joues (`le bot n'y touche pas tant que tu as la main`) ; à la reprise des
modules, la défense reprend son travail normal sur toutes les attaques encore en route.
Console : `PAUSE : tu joues dans la fenetre du jeu...` puis `REPRISE : ...` ; l'interface affiche « En pause : tu joues »
avec l'heure de reprise prévue. Seuls les vrais clics comptent (ceux de la connexion faits par le bot sont oubliés au
démarrage des modules). Case « Pause quand je joue » sur la page d'accueil de l'interface (cochée
par défaut) ; décochée = `--sans-pause-joueur` : pas de pause, mais tes attaques à la main sont quand même reconnues.

**Armées arrivées pendant la pause** (27/12). Le jeu dit l'arrivée d'une armée une seule fois (message `cat`, avec la vraie durée du
retour). À la reprise, la défense passe la première et vidait la boîte des messages : ces arrivées étaient perdues, et leurs
commandants restaient « partis » jusqu'à l'heure de secours (aller + retour aussi long + 15 s), 4 à 6 minutes de trop. Depuis la version
1.5 (liste des mouvements relue toutes les 2 min), c'était presque à chaque pause. `Jeu.vider()` garde maintenant ces messages (`Jeu.a_garder`,
demandé par les modules d'attaque) jusqu'à ce qu'ils soient lus, quel que soit le module qui vide la boîte.

**Plus de fenêtres d'attaque.** Avant chaque attaque, le bot demande les infos de la cible (`adi` tours, `abi`
forteresses) ; le jeu, qui voyait la réponse passer, ouvrait une fenêtre d'attaque à chaque fois (des centaines à fermer).
Les réponses aux demandes **du bot** sont maintenant cachées au jeu (le bot les lit quand même) ; celles de **tes**
demandes passent normalement. Même chose pour les châteaux ouverts par le bot (`jca` → réponse `jaa`) : la vue du jeu ne
saute plus au château du bot (recrutement, achats, défense...).

**Le bon château.** Le serveur ne garde qu'**un** château ouvert pour le compte : le dernier demandé, par le bot ou par
toi. Avant, après un recrutement du bot dans ton avant-poste, ce que tu faisais dans ton château des sables (décorations...)
partait dans l'avant-poste. Au début de la pause, si le bot a ouvert un autre château depuis ton dernier choix, le bot
rouvre **celui que la page du jeu affiche** (ton dernier choix de château, ou le château principal si tu n'en as pas
choisi depuis le lancement), sans que la vue bouge ; console : `le serveur est remis sur le chateau affiche dans le jeu`.
Pendant la pause, les autres modules n'ouvrent plus de château ; si la défense ou le Khan en ouvrent un, ton château est
rouvert juste après. À la reprise, les modules rouvrent leurs châteaux eux-mêmes (le module achats aussi, avant d'acheter).
Un château ouvert dans le jeu par ses coordonnées (avant-poste…) compte aussi comme ton choix, un camp d'événement aussi.
Depuis le 26/12, ton château est aussi remis quand le bot a seulement **lu la carte** : d'après le code du jeu, lire la carte fait sortir
le compte de son château, et ce que tu faisais dans le tien juste après pouvait être refusé. Rien ne s'affiche dans ce cas.
Si tu ouvres un château pendant que le bot travaille dans le camp de Bérimond, ses travaux ne partent plus (ils iraient dans ton
château) : il reprend après la pause.

**Refus du serveur.** Quand le serveur refuse une demande faite dans la page du jeu (message d'erreur du jeu), une ligne
s'ajoute au journal : `JEU : le serveur a refuse une demande faite dans la page du jeu : ssi (code 192) {...}` (la sorte
de demande, le code d'erreur, le début de la demande). Elle sert à trouver d'où vient une erreur du jeu.
Depuis le 26/12, pas de ligne pour `spl` et `gui` refusés avec le code 53 (`NOT_IN_OWNED_CASTLE` : la page demande une liste, caserne,
atelier, hôpital ou soldats, alors que le compte n'est pas dans un de ses châteaux) : le jeu ignore lui-même ce refus, rien n'est perdu.
Il est aussi évité : si la page demande une de ces listes juste après une lecture de la carte, son château est rouvert juste avant, sans
que la vue bouge (5 fois en 10 s au plus), jamais pendant qu'un module travaille dans un château. S'il arrive quand même, le château est
remis entre deux passages et la liste redemandée (une fois par minute au plus). Le jeu seul, sans le bot, le produit aussi parfois.

**Attaques lancées à la main** (pendant la pause ou non) : le bot reconnaît ton attaque (même commandant et même cible
qu'une attaque envoyée par la page du jeu, réponse acceptée par le serveur). Console :
`ATTAQUE LANCEE A LA MAIN : commandant 5 -> tour feu (x,y), trajet 4 min 07 s...`
- le **commandant** est pris jusqu'à son retour (aller + retour, puis le vrai retour lu à l'arrivée) : aucun module ne
  l'envoie entre-temps ; ensuite il est de nouveau utilisable ;
- s'il était **gardé pour les forteresses** (réservation), un autre commandant commun libre est gardé à sa place, ou le
  premier qui revient (`il etait garde pour les forteresses : commandant(s) 4 garde(s) a sa place`) ;
- s'il était **gardé par la défense** (soldats à mettre à l'abri), les soldats attendent son retour pour un canto, et partent
  avec un autre pour une attaque s'il ne rentre pas à temps (`il etait garde par la defense ...`) ;
- la **cible** est laissée au joueur : une tour ou un camp (Corbeaux) jusqu'à l'arrivée de ton armée, plus le délai
  habituel ; une **forteresse** n'est plus attaquée par le bot (3 h de délai personnel après l'arrivée, comme ses propres
  attaques) et le commandant qui était gardé pour elle est rendu aux autres modules s'il n'est plus utile. Tours lev max
  et nomades/samouraïs gardent leur cible (choisie par toi).

**Soldats envoyés à la main dans un de tes châteaux ou avant-postes** (05/12) : pour le jeu ce n'est ni une attaque ni
un soutien, c'est un déplacement (`cat`). Reconnu de la même façon. Console :
`SOLDATS ENVOYES A LA MAIN : commandant 2 -> avant-poste sables (x,y), trajet 1 min 35 s. Le bot ne le prend plus jusqu'a son retour...`
- le commandant est pris jusqu'à son retour (aller + retour, puis le vrai retour lu à l'arrivée), et un autre est gardé
  pour les forteresses à sa place s'il le fallait ;
- ton château n'est pas une cible : rien n'est laissé de côté pour les modules.

**Soutiens envoyés à la main** (pendant la pause ou non, 04/12) : reconnus de la même façon (même commandant et même
château qu'un soutien envoyé par la page du jeu). Console :
`SOUTIEN ENVOYE A LA MAIN : commandant 5 -> chateau vert (x,y), trajet 2 min 16 s, stationnement 12 h 00 min. Le bot ne le rappelle jamais...`
- **le bot ne rappelle jamais un soutien que tu as envoyé** : c'est toi qui le rappelles (ou il rentre seul à la fin du
  stationnement choisi dans le jeu). La défense et le Khan ne rappellent que les soutiens qu'ils ont envoyés eux-mêmes
  (ils ne connaissent que les mouvements de leurs propres envois), et la réponse du jeu à ton soutien n'est plus donnée
  aux modules (la défense ne peut pas la prendre pour la sienne) ;
- le **commandant** est pris jusqu'à son retour : aller + stationnement + retour (12 h si le jeu ne donne pas la durée).
  Si tu le **rappelles dans le jeu**, le bot le voit et il est de nouveau utilisable à son vrai retour
  (`commandant 5 (soutien envoye a la main) : rappele, de nouveau libre dans 1 min 12 s`) ;
- s'il était gardé pour les forteresses, un autre commandant est gardé à sa place, comme pour une attaque.
- Limite : un soutien envoyé quand le bot ne tournait pas n'est pas connu ; si le bot essaie ce commandant, le jeu répond
  « déjà utilisé » et il est mis de côté 10 min avant un nouvel essai (rien n'est perdu, la cible passe à un autre).

Plus aucune confirmation : dès que le bot est lancé, les modules attaquent tout seuls (`--confirmer` pour redemander **OUI** avant la première attaque de chaque module, pour une vérification).

## Limite d'attaques par jour (23/12)

Tableau de bord, case « Attaques par jour, au plus » (`"limite_attaques"` dans la rubrique `lanceur`, `--limite-jour`) ; **3 800 par défaut** (01/01), aussi quand la case est vide ou jamais réglée ; avant : pas de
limite. Elle compte au prochain lancement du bot. Code : `src/limite_attaques.py`.

- **Pourquoi** : au-delà d'un seuil, le jeu multiplie les pièces d'une attaque par `exp(ACGR × attaques en trop)` (code du jeu,
  `TravelConst.getAttackTravelCostC1`). Avec les valeurs vues le 22/12 (seuil 3 500, hausse 0,007), le prix double toutes les
  100 attaques environ : × 2 à 3 600, × 33 à 4 000, × 1 100 à 4 500, × 36 000 à 5 000.
- **Compte du jour** : celui du jeu, reçu après chaque attaque (message `gai` : `AC` attaques du jour, `ACTH` seuil, `ACGR` hausse). Il
  comprend tous les modules (Bérimond aussi) et les attaques à la main. Gardé par compte dans `captures/attaques_jour.json`.
- **Limite atteinte** : une ligne dans le journal, et plus aucun module n'attaque. Les combats en route, la défense, le recrutement, les
  achats, le camp de Bérimond... continuent. Les tours n'achètent plus ni échelles ni déplacement accéléré.
- **Reprise** : après minuit (heure du PC). Si le jeu n'a pas encore remis son compteur à zéro, le bot essaie une attaque par heure.
- **Bot relancé dans la journée** : il se souvient du dernier compte. Si d'autres attaques sont parties entre-temps, il l'apprend à la
  première : une attaque de trop au plus.
- Sans limite, le bot écrit seulement une ligne quand le prix commence à monter.

## Bloqueur de pub (18/12)

À l'ouverture de l'onglet du jeu (avant de le recharger), le bot y bloque les pubs, tant qu'il tourne : Google (gpt.js,
AdSense, vidéos IMA), Taboola, l'enchère « prebid » (hb.adpone.com) et ses régies (Criteo, PubMatic, Rubicon, Amazon...).
Sur une capture réelle de la page du jeu, environ 1 requête sur 3 était de la pub. Méthode : `Fetch.enable` sur ces
adresses seulement (`connexion_auto.DOMAINES_PUB`) ; Chrome les met en attente et le bot les refuse
(`Fetch.failRequest`, comme une extension de blocage). Le bot ne reçoit rien d'autre.
- Jamais bloqués : goodgamestudios.com (le jeu), ggs-ep.com (le compte), www.google.com et gstatic.com (captcha),
  helpshift.com (support), facebook.com (connexion avec Facebook), les statistiques de Goodgame.
- Seulement l'onglet du jeu, et seulement quand le bot y est attaché : bot arrêté = pubs de retour.
- Case « Bloquer les pubs du jeu » (tableau de bord, cochée par défaut) ; décochée : `--sans-bloqueur-pub`.
  À décocher si une page du jeu ne s'affiche plus.
- Console, seulement si Chrome refuse : `bloqueur de pub pas active (Chrome a refuse) : le jeu
  marche quand meme, avec les pubs.`
- Si une régie change d'adresse, l'ajouter à `DOMAINES_PUB`.

## Défense : joueurs qui cherchent à contourner le bot (21/12)

| Ce que fait l'attaquant | Ce que fait le bot |
|---|---|
| Petite attaque, puis une grosse calée sur le retour des soldats | Soldats rentrés à temps : renvoyés aussitôt. Encore là, ou pas encore rentrés, à moins de 15 s de l'attaque : porte |
| Attaque de quelques cases, vue au dernier moment | Moins de 15 s : porte tout de suite. Entre 15 et 30 s : un envoi rapide, puis la porte s'il rate |
| Plusieurs châteaux attaqués ensemble | Le plus pressé d'abord ; portes urgentes entre deux envois (5 s d'avance de plus par autre château pressé) |
| Attaque lancée puis annulée pour faire rentrer les soldats | Même attente avant le rappel que pour une vraie attaque (si elle est réglée) |
| Petites attaques sans arrêt, jusqu'à la fin du stationnement | Soldats rentrés seuls : suivis, renvoyés, sinon porte |
| Allié dont la protection finit pendant que les soldats sont chez lui | Le plus proche protégé jusqu'à 1 h après le rappel prévu ; sinon celui dont la protection dure le plus (`ATTENTION : aucun membre protege assez longtemps`) |

- **Retour des soldats** (page Défense) : secondes d'attente après l'attaque, une case par monde (`"attente_rappel": {"0": 180}`, 20 à
  3600, 20 par défaut ; les avant-postes suivent le vert). Une 2e attaque qui part pendant l'attente : les soldats restent à l'abri.
- **Limite de portes (PO)**, par château ; au moins une des deux est demandée à l'enregistrement quand la porte est cochée. Limite atteinte :
  le bot essaie seulement d'envoyer les soldats. Réglages d'avant, sans limite : porte refusée au-delà de 2000 rubis.
  - `"porte_max_semaine"` (27/12) : depuis lundi, d'après le compteur du jeu (`dcl`, champ `OGC` : portes ouvertes à la main comprises),
    relu avec l'attaque ; s'il manque, les portes ouvertes par le bot ;
  - `"porte_max_jour"` : minuit à minuit, heure du PC, seulement celles ouvertes par le bot (`captures/etat_portes.json`).
- **Avant de payer** (27/12) : le jeu annonce le prix (`CC2T`), rien n'est encore payé. Le bot refuse si le prix dépasse celui de la
  dernière porte permise dans la semaine, ou s'il n'y a pas assez de rubis (stock pas connu : il essaie, le jeu tranche).
- **Prix** (code du jeu, `getOpenGateCosts`) : `450 × n^(1,1 + n/10)` rubis à la n-ième ouverture du même château : 450, 1 110, 2 090,
  3 600, 5 910... Le prix n'augmente plus après la 9e. Le compteur repart à zéro le lundi (code du jeu : `kik` avec `DOW` = lundi).
- **Pas changé** : chaque attaque est comparée seule aux seuils (plusieurs petites attaques sous le seuil ne sont pas additionnées).
- **Limite connue** : porte pas cochée, refusée ou limite atteinte, et soldats qui rentrent moins de 3 à 4 s avant l'attaque : pas le
  temps de les renvoyer.
- Essayé avec un faux jeu (440 parties au hasard, attaques calées sur les retours), pas encore sur le vrai jeu.

## Défense : revue de la mise à l'abri (26/12)

| Problème trouvé | Maintenant |
|---|---|
| Aucune attaque connue : la défense ne lisait pas elle-même les messages du jeu. Vue seulement quand un autre module parlait au jeu, jamais avec la défense seule | Lus à chaque passage (3 s) |
| Attaque déjà en route au lancement : pas forcément vue | Liste des mouvements (`gam`) demandée au lancement, puis toutes les 2 min |
| Message lu en retard : arrivée de l'attaque calculée trop tard | Heure de réception gardée |
| Relance du bot : soldats à l'abri oubliés | Gardés dans `captures/etat_canto.json` (`abris`, `attaques`, `muets`), rappelés quand plus rien n'arrive |
| Rappel (`mcm`) refusé ou sans réponse : abandonné | 6 essais, un toutes les 10 s ; code 108 : déjà rentrés |
| Envoi (`cds`) sans réponse : pris pour un refus des plumes, soldats jamais rappelés | Reconnu à sa réponse en retard ou dans la liste des mouvements |
| Allié refusé par le jeu : réessayé sans fin | Un autre membre protégé, 10 min |
| Avant-poste pris ou déplacé pendant que le bot tourne : ignoré | Ajouté dès qu'une attaque le vise |
| Aucun commandant libre d'après le bot (retours estimés) : rien n'était envoyé | Commandant VIP gratuit, puis les 5 premiers à rentrer sont proposés au jeu |
| Une erreur imprévue, ou Chrome muet 5 fois, arrêtait la défense | Elle ne s'arrête jamais (`JAMAIS_ARRETE`), nouveau passage 2 s après ; une erreur sur un château ne bloque pas les autres |
| Long passage d'un autre module | Coupé (`a_couper`) après 10 s d'attente si l'attaque arrive dans moins de 2 min, 1 min sinon |

- **Aucun membre en protection sur ce monde** : les soldats partent chez le membre **le plus proche qui ne se fait pas attaquer**
  (attaques sur les alliés données par `gam`, relu juste avant). Pendant qu'ils y sont, s'il se fait attaquer : rappel (`ALLIE
  ATTAQUE`), puis renvoi chez un autre si une attaque arrive encore ici. Rappel tout de suite s'ils ont le temps de repartir ou si
  l'attaque passe pendant leur retour, sinon 20 s avant l'attaque chez l'allié. Vaut aussi pour le canto programmé.
- **Aucun commandant libre** (ou pas assez) : commandant VIP (`LID` -14, `BPC` 0), 10 types de soldats chacun, seulement tant qu'il en
  reste de **gratuits** (demande `vip` : points `VP`, temps `VRS`, déjà utilisés `UPG` ; 25 par jour au niveau 5, VIP actif). Jamais
  acheté avec des rubis (125 dans le code du jeu). Pas de réponse claire du jeu : pas utilisé.
- **Pas défendu** : les mouvements d'un autre type que l'attaque normale (extraterrestres, siège...) ; écrits une fois dans le journal.
- Essayé avec un faux jeu (48 cas et 1 800 parties au hasard avec pannes), pas encore sur le vrai jeu.

## Défense : commandants en cas d'attaque (20/12)

Page Défense, carte « Commandants en cas d'attaque » : une case par monde (vert, sables, glacier, feu) et par avant-poste du
vert, avec **un ou plusieurs commandants** (`2;3`). Dans `config.json` : `"commandants_royaumes": {"0": [2, 3], "ap1": [7]}`
(un seul numéro, comme avant, marche toujours). Case vide : au choix du bot ; avant-poste vide : ceux du vert.

- **Ordre**, le même pour une attaque et pour le canto programmé :
  1. les commandants choisis, dans l'ordre écrit, avec les soldats les plus nombreux (10 types chacun) ;
  2. s'il reste des soldats, ceux qu'aucun module n'utilise ;
  3. ceux du seul module Tours ;
  4. ceux des autres modules.

  À égalité, ceux choisis pour un autre monde passent en dernier. Ceux choisis pour le canto d'un autre château ne servent
  qu'en dernier recours pour une attaque, et jamais pour un autre canto.
- **Tous partis ailleurs** : les soldats attendent le premier qui revient s'il rentre **au moins 2 min avant l'attaque** ; sinon,
  ou s'il est en retard, ils partent tout de suite avec un autre. Un seul des commandants choisis est là : départ tout de
  suite, le reste des soldats avec d'autres. Retour inconnu (parti à la main sans que le bot le sache, code 218) : pas d'attente.
- **Commandant refusé par le jeu** (23/12) : pour un envoi de soldats, le jeu répond 218 (`COMMANDER_IS_USED`), et non 256 comme
  pour une attaque. Le bot le met de côté 10 min et prend le suivant, **toujours avec plumes**. Avant, il croyait que les plumes
  étaient refusées et envoyait le commandant suivant sans plumes (1 h de trajet au lieu de quelques minutes). Sans plumes
  seulement si le jeu refuse pour une autre raison. Même règle dans la défense du Khan.
- **Gardés** : de la détection de l'attaque au départ des soldats, les autres modules ne prennent pas les commandants choisis
  pour ce château (`reservations["DEFENSE"]`).
- **Le même pour plusieurs mondes** : permis ; le premier monde attaqué le prend, les autres utilisent ceux qui restent.
- **Armées qui rentrent après l'envoi** : même ordre ; dans les 30 dernières secondes, chaque armée repart aussitôt avec son
  propre commandant.
- **Pas débloqué** : message d'erreur au lancement et dans le tableau de bord, les soldats partent avec d'autres commandants.

## Défense : canto programmé (10/12)

Page Défense, carte « Canto programmé » : **tous les jours aux heures choisies** (heure du PC), le bot met à l'abri **tous les
soldats** des châteaux choisis, pendant la durée choisie (**1 à 12 h**), puis les rappelle. Le module Défense doit être coché.

- **Horaires par château** (20/12) : un clic sur un royaume ou un avant-poste ouvre une fenêtre avec ses horaires, un ou deux
  par jour, chacun avec sa durée (heure vide = pas d'envoi) ; « Désactiver » le retire du canto. Exemple : vert à 08:00 et
  20:00 pendant 12 h (à l'abri jour et nuit), feu à 10:00 seulement. Dans `config.json` : `"canto": {"actif", "en_retard",
  "chateaux": {"0": [{"heure": "08:00", "duree": 12}, ...], "3": [...], "ap1": [...]}}`. Les réglages d'avant (un ou deux
  envois communs) sont repris tout seuls.
- **Commandants du canto** (20/12) : facultatif, un ou plusieurs par château (`"commandants": {"0": [2, 3], ...}`), jamais le
  même pour deux châteaux. Ordre : voir « Commandants en cas d'attaque ». Vide : ceux choisis en cas d'attaque, sans les
  attendre.
  - **Tous partis ailleurs à l'heure** : les soldats attendent au château le premier qui revient, aussi longtemps qu'il faut, et
    les autres modules ne le reprennent pas entre-temps. Parti à la main sans que le bot le sache (code 218) : nouvel essai
    toutes les 2 min. Une vraie attaque pendant cette attente : les soldats partent avec les commandants choisis en cas
    d'attaque.
- **Pause monde par monde** : les modules à soldats ne sont en pause que dans les mondes où un château est en canto. Le château
  du vert et ses avant-postes partagent le même monde.
- **Relais** : à l'heure d'un horaire, si les soldats d'un château sont encore à l'abri (horaire précédent fini ou non), le bot
  les rappelle puis les renvoie dès leur retour, jusqu'à la fin du nouvel horaire. Console : `RELAIS DU CANTO sur ...`. Si une
  vraie attaque arrive avant que les soldats aient le temps de rentrer et de repartir, ils restent à l'abri : relais après elle.
- **Tu joues à l'heure prévue** : l'envoi (ou le relais) part quand tu rends la main ; l'heure de fin ne change pas.
- **Châteaux** : le château principal de chaque monde coché (vert, sables, glacier, feu) et les avant-postes du vert cochés
  (avant-poste 1, 2, 3 : du plus ancien au plus récent).
- **Où vont les soldats** : comme pour une attaque, chez le membre de l'alliance en protection le plus proche, avec un
  commandant libre, en soutien pour toute la durée du canto (jamais de porte de secours pour un canto).
- **Armées en route** : à l'heure, les modules qui envoient des soldats dans ces mondes (Tours, Forteresses, Événements,
  Tours lev max, Khan, recharge de Bérimond) se mettent **en pause** ; le bot attend le retour des attaques déjà parties, puis envoie tous les
  soldats ensemble (un avant-poste sans armée en route part tout de suite).
- **Pendant le canto** : Recrutement, Achats, Matériaux et Transferts **continuent** ; les soldats recrutés pendant le canto
  restent au château (pas de nouvel envoi). Une vraie attaque sur un de ces châteaux pendant le canto : les soldats restés
  au château partent à l'abri comme d'habitude, et tout le monde est rappelé à la fin du canto.
- **Fin** : rappel de tous les soldats à l'heure de fin ; les modules repartent quand ils sont rentrés.
- **Au lancement : rappeler les soldats partis en canto** (31/12, `"rappel_lancement"`, décoché au départ) : les cantos en cours finissent
  tout de suite, les modules reprennent au retour des soldats, et l'horaire en cours n'est pas refait. Les soldats envoyés **à la main** en
  soutien chez un autre joueur (`gam` : type 1, à nous, monde 0 à 3) sont rappelés aussi. Jamais avant la fin d'une vraie attaque ; jamais
  ceux du module Khan. Ne compte pas comme un lancement : une reprise après une coupure, ou le serveur qui relance le bot (`GGE_RELANCE`).
- **Bot lancé après l'heure** (2 min de tolérance) : sans la case « Bot lancé en retard », pas de canto ce
  jour-là (le prochain est le lendemain) ; avec la case, canto tout de suite jusqu'à l'heure de fin prévue. Une relance
  toute seule après une coupure internet, ou tes clics dans la fenêtre du jeu à l'heure du canto (la défense attend que tu
  aies fini), ne comptent pas comme un lancement après l'heure : le canto part dès que possible.
- **Relance pendant un canto** : le canto en cours est noté dans `captures/etat_canto.json` ; après une relance (coupure,
  plantage, bot relancé à la main), le bot le reprend sans renvoyer les soldats et les rappelle à l'heure de fin.

Console : `CANTO PROGRAMME : chateau (x,y) au vert, avant-poste (x,y) au vert -> soldats a l'abri jusqu'a 20:00 (12 h 00 min)
...`, `PAUSE des modules qui envoient des soldats au vert (canto programme jusqu'a 20:00 ; recrutement, achats, materiaux et
transferts continuent).`, `SOLDATS A L'ABRI : ... (trajet ..., canto jusqu'a 20:00)`, puis `FIN DU CANTO sur ... : soldats
rappeles (retour dans ...)` et `REPRISE des modules au vert : canto fini, soldats rentres.`

## Recrutement : tout est vérifié avant de lancer (23/12)

Avant, le bot essayait puis regardait la réponse du jeu : un engin sans assez de composants était redemandé toutes les
15 min, refusé, et il bloquait les autres engins de la liste. Maintenant, **rien n'est demandé au jeu sans avoir vérifié** :
- **Stock** : le jeu donne tout le stock du compte à la connexion, puis chaque changement. Le bot l'écoute dès l'ouverture de
  la page et ne lance que s'il y a de quoi remplir l'emplacement **en entier**. Stock pas connu : il attend et le dit.
- **Nombre par emplacement** : caserne = capacité du bâtiment + objets du chantier posés dans le château + abonnement ;
  atelier de siège = 80 (nombre fixe du jeu). Relu à chaque passage : un objet posé, retiré ou expiré est pris en compte.
- **Coût** : prix de base moins la réduction des objets du chantier posés dans ce château, arrondi comme le jeu.
- **Niveau** : le plus haut débloqué, si le bâtiment du château le permet ; un bâtiment en construction ne reçoit rien.
- **Pas assez pour un engin** : il attend, les autres engins choisis continuent. Quand son stock revient, il reprend son tour.
  Un seul engin choisi : le bot attend. Pendant l'attente il ne demande rien au jeu (stock suivi avec les messages reçus, regardé
  chaque minute) et repart dès qu'il y a assez.
- **Partage** : les composants sont communs à tous les châteaux. Un emplacement chacun, dans l'ordre **vert, glacier, sables,
  feu**, puis les avant-postes, et on recommence au vert tant qu'il y a du stock et de la place.
- **Refus quand même** (ne devrait pas arriver) : la console donne le code et sa raison, sans essai en boucle.

Console : `feu, atelier de siege : en attente, rien n'est demande au jeu : Mortier de siege (Perceuse 12/80, Vis 40/160).`

### Matériaux : même règle

- **Avant chaque fabrication**, le bot compare le coût de la recette avec les ressources du château et le stock du compte, que le jeu
  renvoie après chaque dépense. Il manque quelque chose, ou un stock n'est pas connu : la fabrication n'est pas lancée.
- Une case sans assez de ressources est sautée, **les autres cases continuent** à tour de rôle.
- (30/12) La case qui **attend depuis le plus longtemps** passe la première : une case sautée ne perd pas son tour. Cet ordre est
  gardé (`captures/etat_materiaux.json`) : après un arrêt ou une coupure, le bot continue la liste au lieu de repartir de la
  1re case. Même règle pour les types du module recrutement (`captures/recrutement.json`). Code : `src/ordre.py`.
- **Aucune case possible** : dans la raffinerie et l'outilleur, le bot choisit un autre matériau du même bâtiment dont toutes les
  ressources sont là : celui que le compte a le moins (fabrications en cours comptées), avec le manuel (court ou long) des cases.
  Tes cases repassent en premier dès qu'elles sont possibles. Un bâtiment sans aucune case remplie n'est jamais utilisé.
- **La ressource est en chemin** (module Transferts) et arrive avant que le bâtiment soit vide : la place est gardée pour ta case, aucun
  autre matériau n'est lancé (voir `docs/module-transferts.md`).
- **Butin du dragon** : pas de choix automatique, car il se paie en jetons et matériaux légendaires.
- Emplacements payants : achetés seulement si le nombre de pièces est connu et suffisant. Bâtiment en construction : rien.

Console : `MATERIAUX outilleur : 3 x Perceuse (court) niv 11 [choix du bot].` et `outilleur : pas assez pour tes cases (Chaines
(court) : charbon 12 000/19 800) ; en attendant, le bot fabrique ce qu'il peut.`

**Passe-temps** (Transferts, Tours lev max, Événements, Bérimond) : un passe-temps à 0 n'est plus essayé, dès la connexion ; il est
repris quand le jeu en annonce de nouveaux.

## Recrutement : la fête (09/12)

Page Recrutement, carte « Fête » : interrupteur « Acheter la fête (30 jours d'avance) » et fête
achetée (seulement celles payées en nourriture ; par défaut +800 %, 6 h, 150 000 nourriture, niveau 70 et plus).
- Il n'y a **qu'une fête pour tout le compte** (code du jeu : une seule fête, son type et son temps restant) : elle accélère
  le recrutement dans tous tes châteaux. Le château choisi dans la fenêtre du jeu ne sert qu'à payer la nourriture.
- Chaque achat **s'ajoute** au temps restant. **Réserve de 30 jours** (24/12 ; avant, le bot
  achetait sans fin : 301 jours d'avance). Le bot achète jusqu'à 30 jours d'avance, puis plus rien jusqu'à
  ce qu'il reste moins de 3 jours (`fete_pleine` dans `captures/recrutement.json`, gardé après un arrêt), tant qu'il y a
  la nourriture. Il prolonge la fête en cours avec **son** type (comme le bouton « Prolonger » du jeu), ou achète la fête
  choisie s'il n'y en a pas (`boi` pour lire la fête, `bfs` pour l'acheter). Une fête en rubis en cours n'est jamais prolongée.
- **Qui paie** : le château principal d'un royaume choisi dans le module **Tours**, seulement si sa **production nette de
  nourriture est positive** (production moins ce que mangent ses troupes : le chiffre que le jeu affiche en rouge quand il
  est négatif) **et** s'il a la nourriture. Plusieurs possibles : celui qui en a le plus. Aucun : pas d'achat, nouvel essai
  toutes les 15 min ; la console dit pourquoi château par château, seulement quand la situation change
  (`chateau feu : production de nourriture -200/h (negative : penurie)`).
- **Limite** : le jeu limite le temps de fête cumulé (rien dans le code de la page : c'est le serveur). Quand il refuse
  l'achat, le bot le dit une fois (`FETE : achat refuse par le jeu (code ...) : la limite de temps de la fete est peut-etre
  atteinte ...`) et réessaie toutes les heures ; décoche alors l'option.
- Console : `FETE PROLONGEE : +800 % recrutement, 6 h 00 min, 150 000 nourriture, payee par le chateau vert (production de
  nourriture +5 000/h, 500 000 -> 350 000 en stock) ; fin dans 11 h 00 min.` (au-delà d'un jour : `fin dans 3 j 05 h`).
- La fête passe dans le module Recrutement (il faut le cocher), à son heure, même si le recrutement des châteaux n'a lieu
  que toutes les heures.

## Ateliers de siège et de défense (31/12)

Page Recrutement, dans chaque château : « Atelier de siège » et « Atelier de défense », chacun avec ses engins en matériaux spéciaux et
ses engins en bois et pierre. Ceux payés en rubis ne sont pas proposés, et le bot les refuse même écrits à la main dans le réglage.
- Le jeu n'a **qu'une file d'engins par château**, commune aux deux ateliers (`LID` 1) : les engins cochés y passent chacun leur tour.
- Avant chaque lancement (80 engins) : atelier présent, pas en travaux, assez haut, engin débloqué, place libre, et assez de bois et de
  pierre **dans ce château**, ou assez de matériaux spéciaux. Sinon rien n'est demandé au jeu, et l'engin coché suivant est essayé.
- Les réductions de coût des objets de chantier sont propres à chaque atelier (attaque ou défense).
- Un engin impossible dans un château est laissé de côté, les soldats et les autres engins continuent. Console :
  `vert, engins laisses de cote : Trebuchet (pas d'atelier de defense dans ce chateau). Le reste continue.`
- File commune et prix lus dans le code du jeu, engins de siège vus sur une capture ; défense et bois/pierre **à observer sur le vrai jeu**.

## Hôpital (30/12)

Page Recrutement, carte « Hôpital ». « Soigner les blessés » est coché par défaut, « Supprimer les blessés à rubis » ne l'est pas.
- Sans aucun château coché (31/12), le module tourne quand même pour l'hôpital seul (ou la fête seule) : passage toutes les heures, rien
  n'est recruté.
- À chaque passage du recrutement, le bot regarde l'hôpital de **tous** tes châteaux principaux et avant-postes qui en ont un, même là
  où rien n'est recruté (un château ouvert seulement pour ça : pas plus d'une fois toutes les 10 min).
- Il remplit toutes les places libres avec la **première unité de la liste du jeu**, la quantité maximale à chaque fois :
  5 + recherches + abonnement (10 par place sur la capture du 30/12), puis demande l'aide de l'alliance, une seule
  fois par château : elle vaut pour toutes ses places (code 273 = une demande est déjà ouverte, ce n'est pas une panne).
- **Jamais de rubis** : seules les unités soignées en pièces le sont. Avec l'option, celles à rubis sont supprimées (définitif) ;
  une unité inconnue n'est ni soignée ni supprimée.
- Avant chaque demande : château toujours ouvert, hôpital pas en travaux, place libre, blessés, pièces. Un refus : hôpital laissé 1 h.
- Console : `HOPITAL glacier : 10 x Valkyrie franc-tireuse, 10 x Vierge au bouclier en soin, aide de l'alliance demandee ; 128 blesse(s)
  encore a l'hopital.`
- Soin et aide : vus sur une capture. Suppression : lue dans le code du jeu, **à observer sur le vrai jeu**.

## Priorité : les forteresses d'abord

Chaque module a une priorité (`LANCEUR_PRIORITE`, plus petit = plus prioritaire) : **forteresses 0**, tours 10. Les futurs
modules en auront une aussi. L'ordre tapé (`1;2` ou `2;1`) ne change pas la priorité.

1. **Plusieurs modules prêts en même temps** : le plus prioritaire passe d'abord.
2. **Urgence** : dès qu'une forteresse est attaquable **et** qu'un commandant du module forteresses est au château
   (y compris un commandant gardé par la réservation), le module forteresses est appelé tout de suite. Le module tours
   s'interrompt **entre deux attaques** (et n'élargit pas la carte), sans rien envoyer de plus ; s'il attendait les 4 s
   obligatoires avant une attaque de tour, il l'annule. Console : `[TOURS] pause : un module prioritaire ...`.
   Il reprend 1 s après le passage des forteresses.
3. **Réveil à la seconde** : quand aucune forteresse n'est attaquable, le module forteresses se réveille à l'heure exacte
   où la prochaine le devient (au plus 60 s d'attente d'un coup), au lieu d'au moins 15 s.
   **Place laissée** (27/12) : une forteresse s'ouvre bientôt et un commandant est là pour elle (ou rentre avant) :
   - **aucune attaque dans les 4 s d'avant** (`Partage.place_a_laisser`) : tours, Berimond, Tours lev max et événements. La forteresse part
     à l'heure, l'autre attaque 4,2 s après ;
   - **départs des événements, des Daimyo et de Tours lev max** (01/01, `Partage.salves`) : les modules moins prioritaires leur laissent la
     place entre deux attaques (avant : 31 tours passaient d'abord). Daimyo : tous ses départs ; les autres, en salves : un envoi sur deux. Un
     départ dû mais pas parti depuis 20 s (`DEPART_BLOQUE`) ne retient plus personne.
   - **aucun travail long commencé trop tard** (`Partage.depart_bientot`) : un module ne commence pas une étape qu'il n'aurait pas finie à
     temps, il passe juste après. Durée d'une étape (`DUREE_ETAPE`) : Recrutement 10 s (un château), Transferts 8 s, Matériaux 6 s, Achats
     et Berimond 4 s, tours 2 s. Avant, un château commencé 1 s trop tôt retardait la forteresse de 3 à 10 s ;
   - la défense et le Khan ne sont jamais retenus par le lanceur (plus prioritaires) ; le Khan laisse seulement passer la forteresse avant
     d'attaquer un camp ;
   - sécurités : une forteresse que le jeu refuse depuis plus de 10 s ne fait plus attendre personne ; un module retenu 2 min sans arrêt
     passe quand même. Avec 30 commandants aux forteresses et une attaque toutes les 12 s, les autres modules font 5 à 7 % de travail en moins.
4. **Au démarrage** (23/12) : le module forteresses relit les minuteurs de toutes les forteresses connues (2 à 3 min pour
   840 forteresses). Avant, les tours attendaient la fin de cette relecture. Maintenant :
   - d'abord les zones où une forteresse est peut-être libre (voir `docs/module-forteresses.md`) : elles restent prioritaires ;
   - ensuite les tours attaquent et laissent la place **après chaque attaque** (`Partage.a_laisser_passer`) : un morceau de
     la relecture tient dans les 4 s obligatoires entre deux attaques ;
   - pendant toute cette relecture, les tours ne prennent aucun commandant du module forteresses, même sans réservation :
     une forteresse trouvée libre part tout de suite.
5. **Module arrêté** (23/12) : un module qui s'arrête tout seul (plus de soldats...) rend ses commandants et ne fait plus
   attendre les autres (`liberer` dans `src/bot.py`). Avant, une forteresse libre pouvait faire attendre les tours sans fin.

Partie simulée du démarrage (840 forteresses, 14 commandants propres aux tours), avant puis après : première forteresse à
12 s puis 2 s, première tour à 171 s puis 44 s, 11 puis 22 attaques en 3 min.

Retard restant : les 4 s obligatoires quand deux forteresses s'ouvrent en même temps. Sécurité : si le module
forteresses est appelé en urgence mais n'attaque rien, l'urgence est ignorée 1 s, puis 3, 10 et 30 s (pas de boucle sans fin ; avant le
27/12, 30 s dès la première fois : une forteresse refusée en faisait attendre une autre, déjà ouverte).

Avec la **réservation** (module forteresses) : le commandant commun gardé reste au château ; quand la forteresse devient
attaquable, l'urgence le fait partir tout de suite. Sans réservation, la priorité marche aussi, mais seulement si un
commandant du module forteresses est au château à ce moment-là.

## Les modules ne sont pas reliés entre eux

Chaque module ne connaît que l'objet commun `Partage` (`src/tours.py`) :

| Dans `Partage` | Rôle |
|----------------|------|
| `libre_a` | quand chaque commandant revient : un commandant parti avec un module est absent pour les autres |
| `dernier_envoi` | 4 s au moins entre deux attaques, tous modules confondus (sinon le serveur ignore l'attaque) |
| `reservations` | commandants gardés par un module (ex. forteresses avant qu'une forteresse soit attaquable) : les autres ne les prennent pas |
| `soldats` | soldats de la prochaine attaque d'un événement : le module tours les laisse dans ce château (`soldats_a_garder`) |
| `commandants` | liste des commandants de chaque module lancé (pour trouver les commandants communs) |
| `routeur` | chaque message de retour d'armée (`cat`) est donné à tous les modules ; seul celui qui a envoyé l'armée le reconnaît |
| `priorites`, `urgences` | priorité de chaque module ; « j'ai une attaque à faire tout de suite » (les moins prioritaires s'interrompent) |
| `relectures` | « je relis mes cibles au démarrage » (forteresses) : les tours attaquent entre deux morceaux au lieu d'attendre la fin |
| `departs` | « ma prochaine attaque part dans N secondes » (forteresse qui s'ouvre) : les moins prioritaires n'envoient rien juste avant |
| `etapes` | durée d'une étape de chaque module (s) : pas commencée si une attaque de `departs` tombe pendant |
| `pause_joueur`, `permis_en_pause` | le joueur joue dans la fenêtre du jeu : `urgence_prioritaire()` répond oui à tous les modules sauf défense et Khan, qui s'arrêtent entre deux actions |

Un commandant peut être dans la liste de plusieurs modules : il ne part qu'avec un seul à la fois. Le lanceur affiche
les commandants communs au démarrage. Pour que le module forteresses les garde avant ses forteresses, voir la
réservation dans `docs/module-forteresses.md`.

## Erreur imprévue dans un module (26/12)

- **Question posée à un module** (`urgence()`, `occupe_bientot()`, `a_couper()`, réservations, `progres()`, retour `cat`) : l'erreur est
  écrite (la même une fois par heure au plus) et le bot continue. Avant, elle arrêtait tout le bot, défense comprise. Les autres
  modules passent par `partage.urgent(nom)` et `partage.gardes_de(nom)` (après une erreur : les derniers commandants connus).
- **Erreur dans un passage** : le module reprend après 10 s, 30 s, 1 min puis 5 min ; il ne s'arrête qu'à la 5e erreur en une heure.
  Pendant l'attente (`Entree.reposer`, `partage.au_repos`), ses urgences ne font pas attendre les autres. La défense reprend
  toujours après 2 s. Un arrêt voulu (`ArretModule`) reste définitif.
- **Passage interrompu** (Chrome lent, défense qui passe d'abord) : Tours lev max, événements et Khan gardent leurs commandants et
  leur priorité ; `fini` n'est mis que par un vrai arrêt.
- **Erreur au démarrage d'un module** : les autres démarrent (sauf si c'est la défense : le bot s'arrête et le dit).

Testé sur un faux jeu seulement.

## Le jeu ne donne plus la carte (26/12)

Commun à tous les modules (`EtatCarte`, dans `src/tours.py`) :

- 3 zones différentes sans réponse, et une zone témoin (déjà lue) muette aussi : plus aucune demande de carte pendant 30 s, puis
  1, 2 et 5 min. Une ligne au début, une au retour. Les autres actions continuent.
- Rien n'est perdu : les zones pas lues (ou un passage interrompu) sont relues ensuite. Une zone muette seule est redemandée
  (tours : après 10 min ; forteresses : une fois par heure).
- Forteresses : pendant ce temps, ni urgence ni commandants gardés pour la lecture. Première lecture incomplète : seules les zones
  manquantes sont redemandées, 3 fois au plus.
- Tours lev max, Nomades, Samouraïs, Khan, Corbeaux : pas de réponse au démarrage = nouvel essai après 1, 2 puis 5 min. Un réglage
  faux arrête toujours le module.
- Bérimond : recherche de la tour après 5 s, 30 s, 1, 2 puis 5 min.

Testé sur un faux jeu seulement.

## Attendre au lieu de s'arrêter (26/12)

- **Jeu muet** (`connexion_bot.jeu_muet`) : connexion ouverte mais aucun message depuis 2 min ; le bot pose deux questions au jeu
  (20 s chacune). Aucune réponse : le jeu est rechargé et les modules relancés. Seulement si la relance automatique est cochée.
- **Plus de soldats** (tours, forteresses) : le module attend et regarde de nouveau après 5 min, puis toutes les 10 min. Dit une
  fois par heure au plus.
- **Événement pas commencé** (nomades, samouraïs, corbeaux, Khan) : nouveau regard toutes les 10 min, commandants laissés aux
  autres modules. Des coordonnées fausses donnent le même message.
- **Rappel du Khan** : 6 essais à 10 s d'écart ; soldats envoyés gardés dans `captures/khan_envois.json`, donc rappelés même après
  une relance du bot.

Testé sur un faux jeu seulement.

## Ajouter un module

Un fichier `src/<nom>.py` qui fournit :

- `LANCEUR_NOM` (ex. `"tours"`), `LANCEUR_ETIQUETTE` (préfixe de la console, ex. `"TOURS"`), `LANCEUR_CLE` (= `NOM_MODULE` de
  sa classe : sa clé dans `Partage`), `LANCEUR_PRIORITE` (facultatif, 50 par défaut) ; des méthodes facultatives `urgence()`, `relecture_demarrage()` et
  `prochain_envoi()` (secondes avant la prochaine attaque prévue, ou `None`), et `DUREE_ETAPE` dans la classe (secondes entre deux
  regards à `partage.urgence_prioritaire()`, 5 par défaut) ;
- `lanceur_config(args, lire, sortie)` → configuration (avant la connexion) ;
- `lanceur_ressources(cfg, sortie)` → fichiers nécessaires (avant la connexion) ;
- `async lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie, lire)` → objet avec `cycle()` (renvoie les secondes
  à attendre), `nb_attaques`, `max_attaques`, `cfg["commandants"]`, `_retour(payload)` (le plus simple : une classe dérivée de
  `ModuleTours`, qui reçoit `partage=partage`).
- un module qui attaque regarde `partage.limite_atteinte()` avant chaque envoi (`cra`), et son `urgence()` répond non à la limite ;

Puis l'ajouter à la liste `MODULES` en haut de `src/bot.py` : il apparaît dans la question « modules à lancer ».

## À valider sur le vrai jeu

- **Défense, commandant refusé (23/12)** : le journal doit dire « j'en prends un autre, toujours avec plumes », puis un trajet de
  quelques minutes (pas 1 h).
- Recrutement vérifié avant de lancer (23/12) : calculs contrôlés sur de vraies captures (190 soldats, 80 engins, réductions) et
  sur un faux jeu. Le contenu du message de connexion (`gbd` : `sce`, `gpc`) est lu dans le code du jeu, jamais vu dans une capture :
  si le stock n'arrive pas, la console le dit au démarrage (`stock du compte pas recu a la connexion`).

- Limite d'attaques par jour : l'arrêt à la limite, et l'heure où le jeu remet son compteur à zéro (minuit supposé).

- Module Bérimond (22/12) : testé sur un faux jeu seulement, voir la fin de `docs/module-berimond.md`. Avec lui, le bot cache
  aussi au jeu les réponses `aci` (infos d'attaque), l'ouverture du camp par `jaa` et les constructions faites par le bot
  (`ebu`, `eup`, `ebe`, `edo`, `sob`, `fco`, `msb`, `etc`...) tant que son château ouvert n'est pas celui que tu regardes.

- Module Daimyo (01/01) : testé sur un faux jeu seulement, voir `docs/module-evenements.md`.
- Module Îles (29/12) : testé sur un faux jeu seulement, voir la fin de `docs/module-iles.md`.

- Fête du recrutement (09/12) : commandes `boi` / `bfs` et champs de nourriture de `dcl` lus dans le code du jeu, testées sur un faux jeu.
- Pause, réponses cachées, château rouvert, attaques, soutiens et déplacements à la main (04-05/12) : testés dans un vrai Chrome avec un faux socket
  (messages binaires lus par FileReader comme le jeu) et sur un faux jeu ; à vérifier sur le vrai jeu : plus aucune fenêtre
  d'attaque ouverte par le bot, vue qui ne saute plus de château, décorations posées dans le château affiché.

- Les deux modules ensemble sur une vraie session (testé seulement sur un faux jeu : commandant commun gardé puis utilisé,
  4 s entre attaques de deux modules, retour `cat` donné au bon module, arrêt d'un module sans arrêter l'autre).
- Première lecture de la carte des forteresses : faite par petits morceaux entre deux attaques ; les tours
  partent entre deux morceaux (testé sur un faux jeu : 7 tours en 27 s pendant la lecture).
- Priorité des forteresses (interruption des tours, réveil à la seconde) : testée sur un faux jeu (forteresse partie 4,2 s
  après être devenue attaquable au milieu d'une série de tours ; la 2e partie 0,4 s après, avec le commandant gardé).
- Démarrage plus rapide (23/12) : testé en partie simulée seulement (avec aussi la limite du jour, la pause du joueur, des
  réponses perdues et le module forteresses qui s'arrête).

## Un journal qui ne grossit plus (26/12)

- `captures/journal_*.txt` gardent les **7 derniers jours où le bot a tourné** (`JOURS_JOURNAL`). Le ménage se fait au lancement du bot,
  puis une fois par jour ; si Windows refuse (fichier occupé), il est refait au lancement ou au jour suivant.
- Les lignes d'attente (tours libres, commandants gardés, prochaine forteresse, réservations…) sont écrites **une fois par quart
  d'heure au plus** pour chaque raison (`REDIRE_ROUTINE`, `ATTENTES` dans `tours.py`). L'état en direct se lit dans le tableau de bord.
- Les attaques, les arrivées et les erreurs sont toujours toutes écrites.

## Vérifié avant d'agir (26/12)

- **Plumes** : stock du compte (`PTT`, message `sce`), une par attaque. À 0 : cheval en pièces à la place, et de nouveau les plumes dès
  qu'il y en a. Stock pas encore donné par le jeu : un refus (code 327) suffit. Cheval en pièces refusé : à pied.
- **Pièces** : prix du voyage calculé comme le jeu (`TravelConst.getAttackTravelCostC1`, sans les réductions du commandant : c'est un
  maximum) plus le cheval. Pas assez : rien n'est envoyé, nouveau regard toutes les minutes. Code 10 : pareil.
- **Code 90** (`CANT_START_NEW_ARMIES`) : passager. Même cible après 5, 15, 30 puis 60 s ; au 4e refus de la même cible, elle attend
  5 min. Ne compte plus dans les refus qui arrêtent le module.
- **Passe-temps de Tours lev max et des camps** : seul le stock du jeu (ou le code 335) dit qu'il n'y en a plus. Autre refus : la cible
  est relue, puis nouvel essai dans 1 min (10 min au 3e de suite).
- **Achats** (Achats, échelles, Khan) : seulement si la réponse `jaa` est bien celle du château choisi (`gca.A[3]`).
- Testé sur un faux jeu, pas encore vu sur le vrai.

## Page « Roue » (31/12)

Roue des richesses inimaginables (événement 89). Ce n'est pas un module à cocher : le joueur choisit un nombre de tours dans la page « Roue » et clique, bot en marche.

- Les modules finissent leur action et attendent ; la défense et le Khan passent encore. Ils reprennent après la série.
- Le bot fait exactement le nombre de tours demandé, une demi-seconde après la réponse du jeu au tour précédent (2 s après un refus). Les tickets gagnés sont gardés.
- Option « S'arrêter après un gros lot », et bouton « Arrêter la roue ».
- La page montre les tickets, le niveau, les 3 gros lots en jeu, la roue du jeu et les gains en images.
- Clic sur une case de la roue : ses lots et leurs chances. Le jeu (`items.json`) donne la chance des 5 cases, la même à tous les niveaux ; celle
  de chaque lot est estimée d'après une capture de 167 tours (gros lots en jeu : 15, 8 et 2 fois sur 25, donc 60, 30 et 10 % ; engins : relevé dans
  `src/roue.json` ; soldats et reliques : parts égales).
- « Toute la session », « Dernière série », « Tour par tour » : `captures/roue_historique.jsonl` garde chaque tour depuis l'arrivée de la roue, y compris
  ceux faits à la main dans le Chrome du bot. Il repart de zéro quand la roue revient.
- Boîtes de granit (02/01) : le joueur choisit combien en ouvrir de chaque rareté et clique. Toutes celles d'un type : un seul message (`ALL`) ; sinon une
  par une. Toujours la clé commune, gratuite ; les autres clés sont gardées. Les tickets gagnés vont dans le stock. La page montre
  aussi l'avancement vers la prochaine clé (une toutes les 10 boîtes), les clés en stock et celles obtenues. `captures/roue_boites.json` : la demande.
  Marche aussi quand la roue n'est pas là. La fenêtre des lots du jeu ne s'ouvre pas dans le Chrome du bot (`REPONSE_CACHEE`).
- Jamais de rubis. Pas de réponse du jeu ou connexion coupée : la série s'arrête et n'est jamais reprise toute seule.
- Pluie de rubis (01/01) : quand la roue donne des rubis, la page Roue joue une animation 3D avec le total gagné (`pluieRubis` dans
  `interface.html`, WebGL, rien à installer). Une fois par gain et par navigateur (`gge-rubis`) ; page fermée au moment du gain : elle joue à
  l'ouverture. Un clic ou Échap la ferme, et « Revoir la pluie de rubis » la rejoue. Sans 3D ou avec « moins d'animations » : le nombre seul.
- `src/roue.py` (messages du jeu en tête du fichier), `src/roue.json` : lots, chances et noms ; `src/images/roue/` : images du jeu ; `captures/roue.json` : état (privé).

## Page « Mes châteaux » (30/12)

Sous Journal : pour chaque château, soldats présents / dehors / blessés (détail avec images au clic), nourriture, hydromel, miel et bœuf avec
le gain par heure et le temps avant pénurie, autres ressources, porte ouverte, canto, armées en route et attaques qui arrivent.
31/12 : total du compte en haut (soldats attaque / défense, hydromel par heure, commandants libres), butin des armées qui rentrent (`A.G`) ;
ligne fermée : canto, bois ou pierre plein. Pleine largeur (1, 2 ou 3 colonnes selon la place) ; engins en lignes courtes, 12 par genre puis « Voir les autres ».

- **Aucune demande en plus** tant que la page est fermée : le bot garde ce qu'il reçoit (`src/chateaux_direct.py`). `dcl {"CD":1}` donne tous les
  châteaux en un message ; Transferts et Matériaux le demandent déjà toutes les 5 min. Page ouverte et relevé de plus de 5 min : une seule
  demande `dcl`, dans un moment calme, jamais pendant que le joueur joue.
- `AC` = au château, `TU` = dehors, `HI` = blessés. Vérifié sur 6 châteaux : ce que mangent `AC` + `TU` = la consommation du jeu, exactement.
- Trajets : `gam`, `cra`, `cat`, `cds`, `mcm`, `mrm`. Sans le module Défense, une armée partie avant le lancement du bot peut manquer.
- `captures/chateaux_direct.json` : dernier relevé (privé) ; `src/unites.json` : nom, vignette et genre des unités ; `src/images/vignettes/`.
