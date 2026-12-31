# Module Îles (`src/iles.py`, `src/attaque_auto.py`)

Les îles orageuses (royaume 4), 29/12. Réglé dans la page **Îles** de l'interface. Il tourne seul ou avec les autres, sauf avec le Khan.
Jamais de rubis. Le château des îles doit déjà être posé par le joueur : sinon le module attend et regarde toutes les 15 min.

## Attaques

- **Quels forts** : seulement les types cochés, jusqu'à la distance choisie. Les faibles d'abord (80, 70, 60), puis les plus proches. La carte
  est relue toutes les 20 min ; un fort battu est gardé de côté jusqu'à son retour (4 h, donné par le jeu).
- **Clic sur un fort** (dans la page) : le bot choisit l'attaque, le joueur la règle case par case (vagues, cour, engins, soldat de secours), ou pas d'attaque.
  Une attaque réglée part telle quelle, sans estimation. S'il manque des soldats ou des engins, dans l'ordre : la même attaque avec d'autres soldats
  choisis du même genre (mêlée ou distance), si elle gagne ; sinon celle que le bot choisit ; sinon il attend et dit pourquoi, une ligne par sorte de fort.
- **Garnison** : le jeu ne la donne (`adi`, champ `S`) que pour un fort espionné. Le bot la lit dans les données du jeu (`items.json`, `dungeons` du royaume 4),
  selon le type du fort et ses victoires : identique, au soldat près, au fort espionné de la capture.
- **Choix de l'attaque par le bot** : pour chaque côté, le bot estime l'attaque et
  la défense (soldats, bonus du commandant et de ses gemmes et ensembles, mur, porte, fossé, engins présents sur l'île) :
  - fort faible : tous les côtés s'il y a assez de soldats ;
  - fort normal et commandant qui amène des renforts gratuits dans la cour (bonus d'ensemble) : seulement le côté le plus facile ;
  - sinon tous les côtés, puis deux, puis un seul s'il n'y a pas assez de soldats, avec des soldats dans la cour si besoin ;
  - l'attaque ne part que si elle vaut au moins 1,5 fois la défense estimée, et si les pertes prévues restent sous la limite ;
  - des vagues en plus portent le butin (le bot apprend le butin réel de chaque commandant).
- **Défaite** : d'un seul côté, ce commandant n'attaque plus ainsi ; sinon le bot attaque ce type de fort plus fort. 3 défaites de suite : attaques arrêtées.
- **Commandants réservés** (31/12, voir `lanceur.md`) : ceux choisis ici ne servent qu'aux îles tant que le module attaque, même sans fort attaquable et même pour une
  forteresse. Rendus aux autres modules quand il n'attaque plus (objectif atteint, 3 défaites, module arrêté, pas de château sur les îles).
- **Commandant** : au château, pas pris par la défense, et revérifié juste avant l'envoi (parti à la main, ou pris par un autre module). Le jeu ne
  répond pas, ou 2 refus de suite : mis de côté 3 min, les autres continuent.
- Toujours en plumes. Regardé avant chaque attaque : s'il n'y en a plus, cheval en pièces de l'écurie des îles (sans écurie : à pied), jusqu'à ce qu'il y
  ait de nouveau des plumes. Codes 313, 256, 95, 90, 10 et 327 : comme les autres modules.

## Renforts et nourriture

- Sous 80 % des soldats à garder : envoi depuis le château de départ (`kut`, 1 h 36). Les engins suivent tout seuls : de quoi faire 4 attaques par commandant
  contre les forts cochés (ou ceux des attaques réglées), renvoyés sous la moitié. Jamais achetés.
- **Le grenier d'abord** : s'il peut être assez grand dans l'heure (passe-temps en stock compris), les soldats attendent et partent en un seul envoi. Sinon,
  ou au bout d'une heure, le bot envoie ce que le grenier peut nourrir.
- Le nombre envoyé pour les attaques réglées compte les places et les vagues en plus de chaque commandant.
- Au lancement, le bot dit quels soldats choisis n'existent ni au château de départ ni sur l'île ; la page Îles le rappelle.
- Les soldats mangent 4 ou 5 par heure chacun. Le bot n'en envoie pas plus que le grenier des îles ne peut en nourrir avec un envoi de nourriture à la
  fois, et le dit. Il envoie la nourriture (`kgt`) sous 20 % du
  grenier des îles, ou plus tôt si le reste ne tient pas le trajet (plus 20 %), assez pour remplir le grenier ; jamais de petit envoi (moins de 20 % du
  grenier). Passe-temps pour la nourriture : seulement si elle manquerait avant l'arrivée. Trop de soldats pour le grenier, même plein : le bot le dit, et
  s'il a les passe-temps d'un trajet entier il attend les 20 %. 10 % se perdent en route.
- **Qui envoie les ressources** : le château de départ, tant qu'il n'est pas en pénurie (il garde 24 h de sa propre nourriture, et 10 % de son grenier) ;
  sinon un autre château du vert qui en a assez.
- Un envoi qui arriverait après la fin de la saison ne part pas ; les passe-temps comptent seulement s'ils sont en stock. Un envoi déjà en route est
  raccourci si des passe-temps arrivent entre-temps.
- Pas d'envoi pendant que la défense protège les châteaux du vert.

## Soldats à l'hydromel (30/12)

Case « Attaquer avec eux d'abord », dans Soldats et renforts. Il faut les attaques et les renforts.

- **Le bailli** : la place pour l'hydromel aux îles (`gpa.MRMEAD`) est à 0 sans un héros de bailli qui en stocke (effet « capacité d'hydromel », 50 000 à
  200 000 sur un héros relique). Le bot lit cette place, pas le nom du héros. À 0 : il le dit et continue avec les soldats pain.
- **L'hydromel d'abord** : le bot remplit la réserve (`kgt`, `MEAD` seul dans l'envoi), puis envoie les soldats quand elle est arrivée. Les passe-temps
  cochés pour les envois servent à chaque fois.
- **Combien de soldats** : pas plus que la réserve ne peut en nourrir entre deux envois (2 d'hydromel par heure et par soldat). Les soldats pain complètent.
- **Réserve renvoyée** sous le pourcentage choisi (20 % au départ), ou plus tôt si elle ne tient pas le trajet. Nourriture et hydromel partent l'un après
  l'autre (un seul envoi à la fois) : quand il y a les deux sortes de soldats, le bot s'y prend deux trajets à l'avance.
- **Qui l'envoie** : le château de départ, un autre château du vert, puis un autre monde. Chacun garde 10 % de sa place et 24 h de sa propre consommation.
- **Plus personne pour en envoyer**, ou héros retiré : les soldats restent tant qu'il y a de l'hydromel, et rentrent au château de départ quand il en reste
  moins de 3 h. Ils repartent quand un château peut les nourrir une journée.
- **Attaques** : ces soldats remplissent les cases en premier. Un fort réglé case par case garde les soldats choisis par le joueur.

## Château et cargos

- **Préparer** (case à cocher, une démolition ne s'annule pas) : démolit bûcherons, scierie, carrières, tailleur de pierre, fermes, moulin, ateliers,
  marché, habitations et demeures, range les décorations, monte le grenier, achète les agrandissements. Rien d'autre n'est démoli.
- **Place** : le rangement est fait pour le terrain du jour, rotations comprises. Le donjon, la caserne et 2 cargos tiennent dans un carré de
  20 x 20 (`_carre`), le reste est rempli sans perte par carrés de 10 x 10. Il y a donc `4 x agrandissements + 1` cargos : 41 avec 10, 65 avec 16, le
  maximum. Un agrandissement ajoute 4 cargos sans rien déplacer.
  Rien ne bouge si le rangement en place, même fait à la main, permet autant de cargos. Sinon la suite complète des déplacements (gratuits) est
  trouvée avant de commencer (`rangement`, `_suite`).
- Le grenier ne dépasse le niveau 3 que si les passe-temps **en stock** couvrent la durée des travaux (à moins de 5 h près). Sinon il s'arrête au niveau 3 (12 agrandissements sur 16) : les niveaux suivants bloqueraient la seule file de
  construction plus d'une semaine.
- **Cargos**, au choix : tous au niveau 1, puis tous au niveau 2, etc. ; ou un seul jusqu'au niveau maximum, puis le suivant. Un cargo qui finirait après la saison n'est pas commencé.
- **Passe-temps** : 24 h et 5 h pour les travaux seulement, quand il reste au moins ce temps ; le jeu ne les propose pas pour un envoi (1 h 36).
- Fin gratuite et coffres des nouveaux terrains utilisés. Si la fin gratuite coûtait un jour des rubis, le bot ne s'en sert plus.
- Le joueur ouvre un autre château pendant les travaux : rien ne part, reprise 1 min après.

## Objectif

Points atteints : plus d'attaque ni de construction. Les armées rentrent, puis les soldats sont renvoyés au vert si la nourriture ne suffit pas jusqu'à
la fin de la saison, et le module s'arrête. Sans objectif : cargos au maximum, puis seulement les forts.

État gardé dans `captures/etat_iles.json` (armées en route, commandants, marges apprises), remis à zéro à la saison suivante.

## Pas encore vu sur le vrai jeu

- Vu le 29/12 au soir : démolitions, décorations, grenier, agrandissements, cargos, renforts et ressources. Pas encore : une attaque, un déplacement.
- Le **retour des soldats** vers le vert (`kut` avec `SKID` 4) : lu dans le code du jeu, jamais capturé. Refusé : le bot le dit et te laisse les ramener.
- **L'hydromel aux îles** : l'envoi (`MEAD` vers le royaume 4, permis d'après le code du jeu), la place avec le héros, les soldats. Refusé : le bot le dit et
  continue au pain.
- Un fort coulé (10 victoires) puis revenu avec un autre niveau ; le changement de saison.
- Une attaque d'un seul côté avec des renforts gratuits, une attaque payée en pièces, un passe-temps de 5 h ou 24 h sur un cargo.
