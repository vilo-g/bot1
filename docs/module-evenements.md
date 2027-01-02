# Module Événements

Les événements qui s'enchaînent : **les nomades**, **les Corbeaux de sang** et **les samouraïs**. Fichier `src/evenements.py`, réglages dans la page
Événements de l'interface (rubrique `evenements` de `config.json`), case « Événements » du tableau de bord.

**Un seul sous-module à la fois** : en haut de la page Événements, on active Nomades, Corbeaux de sang ou Samouraïs (`"actif"` dans
la rubrique) ; la page montre les réglages de celui qui est activé. Si l'événement activé n'est pas en cours (pas de camp nomade ou
samouraï aux coordonnées, aucun camp des Corbeaux de sang autour du château), le bot le voit au lancement et arrête le module Événements.

## Case par case (26/12)

Nomades, Samouraïs, Khan et Corbeaux : une attaque réglée case par case par événement (voir `docs/module-tours.md`), avec les engins de
l'événement (coffres et bannières compris). Corbeaux : dans ce mode, le bot n'essaie pas plus de soldats que ce qui est sûr.

## Nomades

- Un camp nomade donné par ses coordonnées (royaume vert), attaqué en boucle par les commandants choisis, par salves comme
  le module Tours lev max (départs à 4,2 s d'écart, arrivées espacées).
- Tant que le camp n'a pas de délai (en Maître+ : niveaux 101 à 109), les salves s'enchaînent. À son dernier niveau (110), le
  jeu bloque le camp après chaque victoire (1 h 30, moins avec le bonus d'alliance) : le bot lit le délai exact et le saute
  avec les passe-temps cochés (24 h, 5 h, 1 h, 30 min, 10 min, 5 min, 1 min), les plus longs d'abord. Jamais de rubis.
  Avant chaque départ, le bot regarde aussi si le stock suffit pour sauter le délai de toutes les attaques déjà en route : sinon
  l'attaque suivante attend le prochain combat (elle arriverait sur un camp bloqué et serait perdue). Pareil pour les samouraïs et
  « Tours lev max ». Le niveau du joueur est demandé avant la première attaque (nombre de vagues permis).
- Armée : remplissage automatique (soldats choisis sur les côtés choisis à toutes les vagues, engins nomades choisis à la
  vague 1, coffres de tablettes aux vagues suivantes, option : soldats dans la cour) ou présélections du jeu. Soldats à niveaux
  (Valkyrie pisteuse, Vierge à bouclier, Guerriers à arc court et à hache reliques) : le plus haut niveau en stock d'abord,
  complété par le niveau en dessous, etc.
- Vagues d'engins 0 / 1 (31/12, aussi pour le Khan ; `"vagues_engins"`, 1 si absent) : à 0, toutes les vagues, dès la première,
  partent avec les coffres cochés (Khan : les outils de rage) et les soldats de `soldats_suite`. Plus aucun outil coché en stock
  pour un côté de la vague 1 : le bot attend.
- Places d'une vague : plafond du niveau × (1 + bonus du commandant + bonus du château lus dans le jeu). Vérifié sur la
  capture du 15/11 : 186 / 429 soldats, 212 / 505 avec un commandant à +40 %.
- S'il manque des soldats ou un engin pour la vague 1 : pas d'attaque, pause et message. Sans coffre : l'attaque part.
- Commandants : le module tours ne les prend jamais tant que ce module tourne ; le module forteresses peut en garder avant
  une forteresse, ils reviennent ensuite dans la boucle.
- Arrêt : après N attaques et / ou N tablettes gagnées (0 = pas de limite). Les tablettes sont comptées avec le stock que le
  jeu envoie quelques secondes après chaque combat.

## Château de départ (21/12)

Nomades, Samouraïs, Corbeaux de sang et Khan ont chacun leur château de départ (principal ou avant-poste 1 à 3), choisi dans leur
page : voir « Châteaux de départ » dans `docs/module-tours.md`. Les soldats et les engins doivent être dans ce château.

## Samouraïs (20/11)

- Même fonctionnement et mêmes réglages que les nomades (rubrique `samourais` de `evenements`) : un camp samouraï donné par ses
  coordonnées (royaume vert, objet de type 29 sur la carte), attaqué en boucle par salves. Niveaux 101 à 109 sans délai ; au niveau
  110, délai de 1 h 30 après chaque victoire, sauté avec les passe-temps cochés (même message `msd` que les nomades, vérifié sur la
  capture du 20/11 avec chaque passe-temps). Jamais de rubis.
- Engins de la vague 1 (seulement ceux dont le joueur a envoyé l'image ; noms du fichier de langue français) : Échelle pliante (26,
  jetons +3 %), Échelle du shogun (171, +5 %), Briseur de portes (25, +3 %), Bélier du shogun (170, +5 %), Bouclier orientable (27,
  +3 %), Bouclier du shogun (172, +5 %), Mur de boucliers (651, sans bonus). Pas de bélier sur un flanc.
- Coffres de jetons (vagues suivantes, `samuraiTokenBooster` d'items.json) : Boîte de jetons de samouraïs (30, +3 %), Coffre de jetons de
  samouraïs (31, +4 %), Coffret du shogun (165, +5 %), Coffre du shogun (166, +6 %), Grand coffre (406, +7 %), Énorme coffre (407,
  +8 %), Coffre à médaillons de samouraïs géants (510, +9 %), Énorme coffre à jetons du samouraï (511, +10 %), Coffre de samouraïs
  colossaux (512, +11 %).
- Places et cour : même calcul que les nomades. Vérifié sur la capture du 20/11 (camp niveau 108) : 216 / 659 soldats et 9 vagues
  pour le commandant 1, 191 / 582 et 10 vagues pour le commandant 2, cour 2849.
- Arrêt : après N attaques et / ou N jetons gagnés (message `sce` `ST` ; `STO` n'est pas compté). Journal :
  `captures/journal_samourais.txt`, état : `captures/etat_samourais.json`.
- Les camps à médailles de l'alliance (samouraïs) seront un module à part, plus tard.

## Corbeaux de sang (18/11)

- Les camps des Corbeaux de sang (objets de type 21 ou 34 sur la carte du royaume vert) autour du château principal, attaqués avec les commandants choisis : le plus proche libre d'abord, un seul commandant par camp. Un
  camp vaincu disparaît de la carte et revient quelques minutes plus tard ; la carte est relue avant chaque départ. Pas de délai,
  pas de passe-temps.
- Recherche des camps (18/12, plus de réglage) : il y a toujours 10 camps près du château principal (de 4 à 12 cases sur la capture du
  18/11). Le bot lit la carte, zone la plus proche d'abord, jusqu'à connaître les 10, jamais à plus de 20 cases ; les 10 connus,
  il ne la lit plus. Un camp vaincu n'est plus compté : dès qu'un commandant est prêt, le bot cherche de nouveau jusqu'à 10 (une
  même zone relue au plus une fois par minute ; 3 zones par passage s'il y a déjà un camp libre à attaquer). Un ancien réglage
  `rayon` de `config.json` est ignoré.
- Armée : 0 à 3 premières vagues « d'engins » (boutons 0 / 1 / 2 / 3 ; 0 = que des bannières dès la vague 1, 31/12), chacune avec ses propres engins choisis case par case (2
  par flanc, 3 au centre, 50 par côté au plus, pas de bélier sur un flanc) ; une vague ouverte pour la première fois reprend les
  engins de la vague 1. Les vagues suivantes sont remplies des bannières de gloire cochées (les plus fortes ou les plus faibles
  d'abord), 50 par côté. Soldats des vagues d'engins et des vagues de bannières au choix. Dans `config.json`, `"engins"` est la
  liste des grilles, une par vague d'engins (l'ancien format, une seule grille, vaut pour toutes les vagues d'engins).
- Engins proposés (noms du fichier de langue français du jeu, effets d'items.json, lus le 18/11 et le 27/12) — du roi (gloire
  +8 %, même force que les royaux) : Bélier 155, Échelle 157, Pont 159, Bouclier 161 ; des envahisseurs (sans gloire, seulement
  contre les camps de cet événement) : Bélier 770 (porte -25 %), Échelle 771 (mur -25 %), Pont 772 (douves -20 %), Masque 773
  (tirs -20 %) ; porte : Bélier royal (154, gloire +6 %), Bélier lourd (648), Bélier (611) ; mur : Échelle royale (156, +6 %),
  Beffroi (649), Échelle de siège (614) ; douves : Pont royal (158, +6 %), Pierres (650) ; tirs : Bouclier royal (160, +6 %),
  Mur de boucliers (651), Mantelet (620) ; Tour de gloire (256) : un seul choix, le bot prend le niveau le plus haut qui a assez
  de stock (niveaux 1 à 11 = 256 à 266 : tirs -20 à -30 %, gloire +1 à +3 %), une case comme les autres engins, 30 au plus par
  vague tous côtés confondus (le jeu limite chaque niveau à 20 à 30 par vague). Un ancien réglage avec un engin retiré est
  repris avec celui de sa famille (premium → Bélier lourd, Beffroi, Pierres ; Mantelet en fonte → Mur de
  boucliers). Bannières : Bannière (+1 %) … Étendard du roi suprême (+13 %).
- Cour (ligne ★, 19/11) : remplie au maximum à chaque attaque (interrupteur, coché par défaut), avec les soldats qui restent
  après les vagues (ceux des vagues d'engins d'abord, plusieurs types si besoin, 8 cases). Places : formule du jeu
  (`places_cour` : 20 × √(niveau + niveau légendaire) + 50 + 20 × niveau du camp + bonus d'équipement), le niveau du joueur lu au
  lancement (réponse `jaa` : gca.O.L + LL), puis suivi par les messages `gxp`. Si le jeu refuse la cour alors que les vagues sont
  déjà acceptées telles quelles (code 313), ce commandant part sans cour pour le reste du lancement.
- **Soldats gardés** (31/12, nomades, samouraïs, corbeaux, Khan) : 8 min avant le retour d'un commandant de l'événement, les tours
  laissent au château de départ les soldats de sa prochaine attaque, vagues et cour comprises (une attaque par commandant déjà rentré,
  3 au plus). Elles continuent avec les soldats en trop ; leur cour peut être plus petite, jamais leurs vagues. Le besoin est celui de
  la dernière attaque (+10 % tant que le maximum du commandant est cherché), gardé dans le fichier d'état ; avant la toute première
  attaque, rien n'est gardé. Rien non plus si l'événement est fini, ou si l'attaque ne part pas 2 min après l'heure prévue.
- Le journal dit pourquoi la cour n'est pas pleine : « 996 soldat(s) dans la cour (sur 2064 places : plus assez de soldats au chateau) ».
- Soldats par vague : le maximum du jeu. Un camp de niveau 70 est un « combat légendaire » : les compétences de légende comptent
  (soldats en plus sur les flancs et au centre, outils en plus sur les flancs, vagues en plus), lues au lancement (demande `skl`).
  Le reste du bonus de chaque commandant (général, équipement d'événement…) n'est pas calculé : le bot l'apprend du jeu, qui
  refuse une armée trop grande (code 313) sans rien envoyer ; il réessaie aussitôt avec moins, et garde le maximum trouvé pour
  chaque commandant dans `captures/corbeaux_bonus.json`. Capture du 18/11 : 299 / 926 et 329 / 1041 soldats par flanc / au centre.
- S'il manque des soldats ou un engin pour la vague 1 : pas d'attaque, nouvel essai au retour d'un commandant ou 5 min plus tard.
- Forteresse ouverte, ou qui s'ouvre dans moins de 4 s, avec un commandant pour elle (27/12) : elle passe d'abord, comme pour les autres
  événements. Avant, elle attendait la fin du passage (4 s par commandant des Corbeaux).
- Arrêt : après N attaques (0 = pas de limite), une fois les dernières arrivées.
- Journal : `captures/journal_corbeaux.txt`.

Soldats au moins (01/01) : 10 % des places d'une vague contre le niveau de la cible (`getMinSoldiers`), donc 32 dès le niveau 70, toutes vagues
comprises, sans la cour. Sinon le jeu refuse (code 100). Case par case, pour tous les modules : la page bloque l'enregistrement, et le bot
n'envoie pas l'attaque.

## Difficulté de l'événement (01/01)

`src/difficulte.py`, rubrique `difficultes` de `config.json` (`{"80": 7}` : samouraïs en Expert), choisie en haut des pages Événements, Khan et
Daimyo. Une seule pour samouraïs + Daimyo (80), une pour nomades + Khan (72), une pour les Corbeaux de sang (103). Rien de choisi : le bot n'y touche pas.

Au démarrage du module, si elle n'est pas encore choisie dans le jeu (`sei`, champ `EDID`) :

- le bot demande les succès terminés (`vli`) : ils débloquent les difficultés 5 à 10 (`unlocksDifficulty` dans `items.json`) ;
- il choisit celle voulue (`sede`), ou la plus haute débloquée en dessous ;
- succès pas lus : rien n'est choisi, nouvel essai plus tard, car le choix est définitif pour l'événement ;
- jamais de rubis (`C2U` toujours à 0). Grand maître demande des rubis : pas proposé ;
- **mode classique** (`-1`, `EDID` 0) : toujours permis, pris seulement s'il est demandé, jamais à la place d'une difficulté verrouillée.

Déjà choisie dans le jeu et différente de celle de la page :

| Dans le jeu | Le bot |
|---|---|
| plus facile | continue, et le dit |
| plus dure | continue, prévient, et arrête le module à la première défaite (Daimyo : ce camp, comme toujours ; Khan : il finit ses défenses et les remet) |
| mode classique d'un seul côté, samouraïs et Daimyo | ne lance pas ce module : l'armée ne serait pas la bonne |
| mode classique d'un seul côté, les autres | continue, et prévient |

Jeu en mode classique et « Je la choisis dans le jeu » sur la page : bloqué aussi (samouraïs et Daimyo). `captures/difficultes.json` garde la difficulté vue et la fin de
l'événement (`sei`, `RS`) : la page prévient et bloque le lancement avant même de démarrer. Les Corbeaux comptent une défaite quand celles du
commandant (`D`) augmentent entre le départ et l'arrivée.

En mode classique la carte ne donne pas d'identifiant de palier (0 ou -1). Le bot retrouve le camp dans `items.json` : nomades et samouraïs par leur
niveau (départ de la ligue du joueur, `sei` `SP.LID`, + victoires : `LIGUES_CLASSIQUE`), Khan et Daimyo par leur numéro ou leur niveau
(`allianceInvasionCamps`, `daimyoCastles`, `daimyoTownships`). Vaut aussi quand le joueur a pris ce mode lui-même. Pas encore vu dans une capture.

Commandes lues dans le code du jeu, testées sur un faux jeu : `vli` et `sede` ne sont dans aucune capture.

## Daimyo (01/01)

Module à part (`src/daimyo.py`, page Daimyo, rubrique `daimyo` de `config.json`), pendant l'événement des samouraïs. Deux parties, seules ou ensemble :

- **Attaque** des châteaux 1 à 4 : chacun a son réglage (commandants, soldats, engins, cour, cheval). Après une victoire, la recharge est sautée avec les passe-temps cochés.
- Départs (01/01) : pas de salves (`EN_CONTINU`). Les commandants partent à la suite, puis chacun repart dès son retour, même si d'autres sont en route ;
  la recharge est sautée à chaque arrivée. Au premier tour, un commandant dont le trajet n'est pas connu part un peu plus tard (arrivées espacées).
- **Défense** des cantons 1 à 4 : soldats et engins pris au château principal du vert. Le bot remplit le canton, pose la défense, provoque le Daimyo, attend son attaque, saute la recharge, recommence.

Règles :

- Jamais plus de soldats que la place du canton (`unitCapacity` du palier lu dans `items.json` : 1500, 2500, 4000, 5000).
- Il manque des soldats ou des engins : pas de provocation, nouvel essai toutes les 5 min (sauf « Défendre quand même »).
- Combat perdu : ce camp s'arrête, les autres continuent.
- Aucun survivant (01/01) : le jeu n'envoie pas de message de combat. Château relu sans recharge et rien d'autre depuis l'arrivée : défaite. Après 2 de
  suite (`DEFAITES_MAX`), ce commandant est mis de côté (dit sur la page) ; plus aucun commandant : le camp s'arrête. Relancer le bot les remet.
- Plus de passe-temps : le bot prévient et attend la recharge. Jamais de rubis.
- Une limite pour l'attaque et une pour la défense (combats ou points shogun), combats en route compris.
- Deux compteurs affichés : les médailles de samouraïs (`SM`, la monnaie de la boutique) et les points shogun (`SP`, ils montent seulement le niveau du camp).
- Une attaque à faire passe avant une étape de canton.
- Les douves et les outils de la cour ne sont pas changés.
- Pas en même temps que le Khan.

Messages : `gda` (état des 8 camps), `dfc` / `sdi` (canton, stock), `cdd` (soldats), `dfw` / `dfk` (défense), `ldt` (provoquer), `msd` (passe-temps). Lu dans le jeu : `captures/daimyo.json`.

Testé sur un faux jeu seulement, construit d'après une capture : deux attaques du château 1, une du château 2, une défense du canton 4.

## Pas encore vérifié en jeu

- Le saut du délai d'un camp nomade : même message que pour un camp samouraï (vérifié sur la capture du 20/11). Si le jeu le
  refuse, le module se met en pause et le dit dans le journal.
- Corbeaux de sang : le message de retour d'une armée (`cat`) sur un camp, et la réponse `skl` (compétences de légende) ne sont pas
  encore dans une capture ; sans réponse `skl`, le bonus de légende est appris du jeu comme le reste.

## Khan (attaque du camp et défense)

Module à part (case **Khan** du tableau de bord), réglé dans sa page **Khan** (sous Événements). Il ne tourne pas avec tours, forteresses, tours lev max ni nomades ; défense, recrutement, matériaux, achats et transferts peuvent tourner avec lui, seulement quand il n'a rien à faire dans les 30 s.

- **Attaque** : le bot trouve le camp du Khan de l'alliance, l'attaque avec les commandants choisis (engins nomades en vague 1,
  bannières de rage aux vagues suivantes, juste ce qu'il faut pour remplir la barre). Le délai du camp est sauté avec les passe-temps.
- **Château de départ** (21/12) : au choix, seulement pour les attaques du camp ; la défense se fait toujours au château principal.
- **Déclencher le Khan** (option) : le bot garde N attaques du Khan en route vers le château principal du royaume vert. Il déclenche
  dès que la barre est pleine et qu'il en manque une ; chaque défense rend de la rage, le reste est complété par des attaques du camp.
  Avec un bailli qui donne assez de rage en défense, une seule défense remplit la barre : le Khan repart aussitôt, sans attaque du
  camp. Si le jeu refuse parce que le camp est monté de niveau (barre plus grande), le bot relit le camp et complète.
- **Défense** (comme l'écran de défense du jeu) : par côté (flanc gauche, centre, flanc droit) un engin et une quantité par case
  (les portes seulement dans les 2 cases « Porte » du centre), la part des soldats (total 100 %), la part distance / mêlée ;
  les douves ; la cour (malles de pilleur, part distance / mêlée). Pas assez d'un engin : il est partagé à égalité entre ses cases ; quand il n'y en a plus, l'engin de secours prend sa place, partagé aussi. 999 engins au plus par
  case ; dès qu'une case passe sous 100, toute la défense est remise au plein (un seul message par partie : mur, cour, douves).
- **5e case des flancs** : jamais utilisée (elle ne sert que contre les seigneurs, le Khan n'en est pas un).
- **Page « Khan en direct »** (sous Journal) : rage, déclenchements, défenses, points, attaques du Khan en route avec compte à
  rebours, défense en place (engins par case, % de soldats et distance / mêlée), soldats choisis au château, engins en stock.
  La défense est relue chaque minute.
- **Recharge en pièces** (option) : rochers et porte en bois (seuls engins de la défense payés en pièces) rachetés par 3000 quand
  il en reste moins de 3000 en stock, jamais sous 5 millions de pièces. Les engins en rubis ne sont jamais achetés.
- **Achat de soldats pain** (option, 29/12) : Lanciers renégats (mêlée) et Lanceurs de javelots renégats (distance), au marchand des
  nomades, avec les médailles du Khan : 95, 475 ou 1 425 les 10 (20 000 lots au plus par prix). Pour chaque type : nombre à garder au
  château et prix acceptés. Dès qu'il en manque 5 %, le bot complète, le moins cher d'abord, sans descendre sous les médailles à
  garder. Ces soldats restent au château. Messages : `gbc` (lots déjà achetés), `sbp` avec `TID` 94.
- **Soldats** : les types cochés défendent (Valkyrie franc-tireuse et Protecteur du nord : tous niveaux ensemble). Tous les autres
  soldats défensifs partent en soutien 12 h chez le joueur protégé choisi (commandants qu'aucun module n'utilise), et repartent
  s'ils reviennent.
- **Malles de pilleur** : achat en RUBIS (42 la malle, le coût est affiché) du nombre choisi, une seule fois au démarrage.
- **Attaque d'un joueur pendant la défense Khan** : le module Défense ignore les attaques du Khan ; les attaques du Khan qui arrivent
  avant celle du joueur sont défendues d'abord, puis il met tous les soldats à l'abri et ne rappelle que ceux qu'il a envoyés.
  Les attaques du Khan perdues pendant ce temps sont relancées.
- **Objectif** : nombre de déclenchements du Khan (faits par le bot ; les attaques déjà en route sont défendues ensuite) et / ou points nomades (1 tablette = 1 point, 1 médaille du Khan = 7 points). À l'objectif : plus
  de déclenchement, les attaques encore en route sont défendues, la défense du début est remise
  (gardée dans `captures/khan_defense_initiale.json`) et les soldats du joueur protégé sont rappelés.
- Les médailles et tablettes ne sont comptées qu'à partir du 2e message du jeu après le lancement (le jeu ne donne pas le stock avant).

Messages du jeu (captures du 16/11) : `dfc` (lecture de la défense), `dfw` (mur : `UP` = % des soldats, `UC` = % de mêlée),
`dfk` (cour), `dfm` (douves), `ibt` (achat de malles), `sdi` / `cds` / `mcm` (soutien), `gam` (attaque du Khan : type 20, attaquant -801),
`lta` (déclenchement), `rpr` (rage), `sce` `KM` / `KT` (médailles / tablettes).

Engins (noms de l'armurier dans les données du jeu) : Meurtrière 110 (icône vue dans l'écran de défense), Archère cruciforme 624
(Arrow slit), Mâchicoulis 627 (Machicolation), Mâchicoulis de nomades 109 (mur +50 %, médailles ×3), Rochers 637 (Defense rocks), Herse renforcée 622 (Portcullis), Porte nomade
renforcée 111, Porte du château renforcée 626 (Castle gate reinforcement), Douves enflammées 625 (Fire moat), Douves infernales 112.
