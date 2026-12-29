# Module Îles (`src/iles.py`, `src/attaque_auto.py`)

Les îles orageuses (royaume 4), 29/12. Réglé dans la page **Îles** de l'interface. Il tourne seul ou avec les autres, sauf avec le Khan.
Jamais de rubis. Le château des îles doit déjà être posé par le joueur : sinon le module attend et regarde toutes les 15 min.

## Attaques

- **Quels forts** : seulement les types cochés, jusqu'à la distance choisie. Les faibles d'abord (80, 70, 60), puis les plus proches. La carte
  est relue toutes les 20 min ; un fort battu est gardé de côté jusqu'à son retour (4 h, donné par le jeu).
- **Clic sur un fort** (dans la page) : le bot choisit l'attaque, le joueur la règle case par case (vagues, cour, engins, soldat de secours), ou pas d'attaque.
  Une attaque réglée part telle quelle, sans estimation ; il manque des soldats ou des engins : le bot attend et le dit.
- **Choix de l'attaque par le bot** : le jeu donne la garnison avant l'attaque (`adi`, champ `S`), sans espionner. Pour chaque côté, le bot estime l'attaque et
  la défense (soldats, bonus du commandant et de ses gemmes et ensembles, mur, porte, fossé, engins présents sur l'île) :
  - fort faible : tous les côtés s'il y a assez de soldats ;
  - fort normal et commandant qui amène des renforts gratuits dans la cour (bonus d'ensemble) : seulement le côté le plus facile ;
  - sinon tous les côtés, puis deux, puis un seul s'il n'y a pas assez de soldats, avec des soldats dans la cour si besoin ;
  - l'attaque ne part que si elle vaut au moins 1,5 fois la défense estimée, et si les pertes prévues restent sous la limite ;
  - des vagues en plus portent le butin (le bot apprend le butin réel de chaque commandant).
- **Défaite** : d'un seul côté, ce commandant n'attaque plus ainsi ; sinon le bot attaque ce type de fort plus fort. 3 défaites de suite : attaques arrêtées.
- **Commandant** : au château, pas gardé pour un autre module, et revérifié juste avant l'envoi (parti à la main, ou pris par un autre module). Le jeu ne
  répond pas, ou 2 refus de suite : mis de côté 3 min, les autres continuent.
- Toujours en plumes. Regardé avant chaque attaque : s'il n'y en a plus, cheval en pièces de l'écurie des îles (sans écurie : à pied), jusqu'à ce qu'il y
  ait de nouveau des plumes. Codes 313, 256, 95, 90, 10 et 327 : comme les autres modules.

## Renforts et nourriture

- Sous 80 % des soldats à garder : envoi depuis le château de départ (`kut`, 1 h 36). Les engins suivent tout seuls : de quoi faire 4 attaques par commandant
  contre les forts cochés (ou ceux des attaques réglées), renvoyés sous la moitié. Jamais achetés.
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

## Château et cargos

- **Préparer** (case à cocher, une démolition ne s'annule pas) : démolit bûcherons, carrières, fermes, moulin et ateliers, range les décorations,
  monte le grenier, achète les agrandissements, range le donjon, le grenier et la caserne dans un coin. Rien d'autre n'est démoli.
- Le grenier ne dépasse le niveau 3 que si les passe-temps **en stock** couvrent la durée des travaux (à moins de 5 h près). Sinon il s'arrête au niveau 3 (12 agrandissements sur 16) : les niveaux suivants bloqueraient la seule file de
  construction plus d'une semaine.
- **Cargos** : posés partout où il y a la place, puis améliorés. Assez de temps : le moins d'aigue-marine par point d'abord. Sinon : le plus de points pour
  le temps et l'aigue-marine qui restent. Un cargo qui finirait après la saison n'est pas commencé.
- **Passe-temps** : 24 h et 5 h pour les travaux seulement, quand il reste au moins ce temps ; le jeu ne les propose pas pour un envoi (1 h 36).
- Fin gratuite et coffres des nouveaux terrains utilisés. Si la fin gratuite coûtait un jour des rubis, le bot ne s'en sert plus.
- Le joueur ouvre un autre château pendant les travaux : rien ne part, reprise 1 min après.

## Objectif

Points atteints : plus d'attaque ni de construction. Les armées rentrent, puis les soldats sont renvoyés au vert si la nourriture ne suffit pas jusqu'à
la fin de la saison, et le module s'arrête. Sans objectif : cargos au maximum, puis seulement les forts.

État gardé dans `captures/etat_iles.json` (armées en route, commandants, marges apprises), remis à zéro à la saison suivante.

## Pas encore vu sur le vrai jeu

- Tout le module n'a tourné que sur un faux jeu fait d'après une capture. À surveiller au premier lancement.
- Le **retour des soldats** vers le vert (`kut` avec `SKID` 4) : lu dans le code du jeu, jamais capturé. Refusé : le bot le dit et te laisse les ramener.
- Un fort coulé (10 victoires) puis revenu avec un autre niveau ; le changement de saison.
- Une attaque d'un seul côté avec des renforts gratuits, une attaque payée en pièces, un passe-temps de 5 h ou 24 h sur un cargo.
