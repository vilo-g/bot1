# Module Bérimond (`src/berimond.py`)

La Bataille de Bérimond (événement 3, royaume 10), pas l'Invasion. Trois parties indépendantes, réglées dans la page
**Bérimond** de l'interface ; il faut en cocher au moins une. Le module tourne seul ou avec les autres, sauf avec le Khan,
et s'arrête tout seul à la fin de l'événement. Un changement de réglage compte au prochain lancement du bot.

## Entrer dans l'événement

- Lancé avant l'événement, le module **attend** : il regarde toutes les 2 min (`sei`) et ne garde aucun commandant. Lancé pendant, il
  continue tout de suite.
- Pas encore de camp : il entre avec le **camp de départ** choisi (`entree.depart` : 2 = 9 000 bois et pierre, 1 = 900, 0 = « je rejoins
  moi-même », le bot attend alors ton camp). Payé par le château principal. Le jeu refuse celui à 9 000 : il essaie celui à 900. Trois
  refus à 10 min d'écart : le module s'arrête et le dit. Le camp à 49 000 rubis n'existe pas dans le bot.
- Ancien `config.json` sans `entree` : l'ancien choix 900 est gardé, sinon 9 000.
- **Rubis** : le total accepté dans la page (`rubis_max`) compte aussi pour l'événement suivant. S'il est déjà dépensé, il faut enregistrer de
  nouveau la page pour en permettre d'autres.

## Le début

`attaque.debut` (`actif`, `soldats` : 700 au départ) et `attaque.auxiliaires`.

- Moins de 700 soldats au camp (auxiliaires et armées dehors compris) : le bot attaque la tour **du haut ou du bas** la plus faible, avec
  **tous les soldats présents** en une seule armée, sans attendre des vagues complètes (centre d'abord, puis les flancs, vague après vague).
  Mêmes côtés et engins que l'armée réglée. Jamais avec moins de 100 soldats ; après une défaite, il en attend 1,5 fois plus.
- À 700 : tours du milieu. Tant que le camp n'a pas la place pour l'armée complète, le bot y attaque aussi avec tous les soldats présents.
  Dès qu'une armée complète est partie au milieu, le début est fini pour cet événement. Avant ça, sous 490 soldats (70 %), il retourne
  en haut ou en bas.
- Avec la partie camp : la caserne et le camp des auxiliaires passent d'abord au niveau 2 (bois et pierre), même s'ils ne sont pas choisis.
- **Auxiliaires** : ils ne viennent pas tout seuls, la caserne du camp les recrute en pièces (85 chacun, 30 s chacun au niveau 1). Le bot
  remplit la file toutes les 10 min, sans dépasser la place du camp des auxiliaires ; ensuite, seulement si une armée s'en sert.
- Un camp qui n'a jamais la place pour 700 soldats reste en haut ou en bas : baisser le nombre.

## Camp

Deux façons de dire au bot quoi construire (`camp.mode` dans `config.json`) : **par nombre et niveau** (« nombre », comme avant) ou
**avec ton dessin** (« dessin »). L'autre réglage reste gardé quand on change.

### Par nombre et niveau

- **Tentes normales** et **tentes premium** : un nombre et un niveau. Le nombre est le total voulu au camp, tentes déjà posées
  comprises. Le bot améliore d'abord les plus avancées et laisse les autres comme elles sont.
- **Autres bâtiments** (caserne, camp des auxiliaires, hôpital, écurie, tour de guet, tente de chasse) : un niveau, ou « ne pas
  y toucher ».
- Ordre : tentes normales, tentes premium, puis le reste. Le bot pose ce qui manque sur une place libre, puis améliore.
- **Agrandir le camp** : seulement avec du bois et de la pierre, et seulement quand il n'y a plus de place.
- **Décorations** (23/12, `decorations`, décoché au départ) : quand tout ce qui est demandé est construit et monté, le bot remplit la place
  libre avec des terrains d'entraînement (4 × 5, 6 de moral, 1 566 bois et 1 605 pierre) et des drapeaux (3 × 3, 3 de moral, 788 bois et
  875 pierre), rangés pour donner le plus de moral possible.
  - Jamais l'armurerie ni la cuisine (payées en rubis), jamais de passe-temps, jamais d'agrandissement pour une décoration.
  - Une tente ou un bâtiment qui attend du bois ou de la pierre passe toujours avant. S'il n'y a plus la place pour une tente demandée et
    que le camp ne peut pas s'agrandir, les petits trous sont quand même décorés.
  - Le bot n'enlève pas une décoration ensuite : si tu demandes plus de tentes après, il lui faudra agrandir le camp.

### Avec ton dessin : le camp fictif

- La fenêtre s'ouvre depuis la page Bérimond, avec le camp vu par le bot (sinon un terrain vide). On choisit un bâtiment à gauche, on
  clique sur le camp pour le poser : cases vertes, il y a la place ; rouges, non. On le glisse pour le déplacer, `R` le tourne, `Suppr`
  le retire, `Ctrl + Z` annule, `Échap` lâche. La molette zoome, glisser le fond déplace la vue.
- On pose à la case près, à cheval sur les grands carrés si on veut. « Coller aux voisins » (coché au départ) colle le bâtiment au
  voisin ou au bord quand il en est tout près ; décoché, il va exactement sous la souris.
- **« Ranger au mieux »** : emboîte tous les bâtiments du dessin, décorations comprises (6 s au plus), pour que la place libre forme un
  seul bloc qui sert à n'importe quel bâtiment. Le message dit combien de tentes (5 × 5), ou de cuisines (4 × 5), ou de drapeaux (3 × 3)
  tiennent encore. Rien n'est ajouté ni retiré, l'ordre et les niveaux restent. Ce qui est en premier dans le dessin va d'abord sur les
  terrains déjà achetés. « Annuler le dernier geste » remet le dessin d'avant.
- Chaque bâtiment a son niveau. « Ce niveau pour les N » le donne à tous ceux du même genre.
- « Agrandir le terrain » montre les mêmes emplacements que le jeu. Les terrains déjà achetés ne s'enlèvent pas.
- On peut aussi poser la grande tente, les réserves, le marché, les postes de garde et les 4 décorations payées en bois, pierre ou rubis.
- En bas : rubis, bois et pierre encore à payer à partir du camp actuel, et places de soldats du dessin.
- **Ce que fait le bot**, dans cet ordre (choix du joueur, 22/12 ; `objectifs_depart`, puis `objectifs_dessin`) :
  1. **monter** : les bâtiments déjà posés, là où ils sont, au niveau qu'ils auront dans le dessin. Tentes d'abord, la plus avancée en premier
     (une tente de niveau 5 donne 99 places, 12 au niveau 4). La caserne et le camp des auxiliaires sont posés en premier s'il n'y en a pas et,
     au début de l'événement, leur niveau 2 passe avant les tentes ;
  2. **agrandir** : tous les agrandissements du dessin ;
  3. **finir** : chaque bâtiment va à sa place (gratuit et immédiat dans le jeu), puis le bot pose et améliore le reste dans l'ordre du dessin.
     S'il manque du bois ou de la pierre pour un bâtiment, il passe au suivant.
- Aux étapes 1 et 2, le bois et la pierre sont gardés pour la construction suivante : rien d'autre ne les prend. Ce qui coûte des rubis au-delà du
  total permis est laissé de côté, sans bloquer la suite. Un agrandissement impossible, ou trop cher pour les entrepôts : passage direct à l'étape 3.
- **Quelle tente devient laquelle** : les tentes déjà posées prennent les plus hauts niveaux du dessin. Ce lien (tente, place et niveau) est gardé
  dans `captures/etat_berimond.json` (`paires`), même après une relance. Il est refait si le dessin change.
- Il prépare toute la suite de déplacements avant de commencer (`plan_deplacements`) : quand des bâtiments se gênent, il en met un ou
  plusieurs de côté le temps de l'échange. 15 déplacements au plus d'affilée, puis les autres modules passent. Si le camp a changé, la
  suite est recalculée. Un bâtiment refusé par le jeu reste où il est pendant 10 min. Il libère la place des 5 prochains bâtiments à
  construire (`PLACES_VIDEES`), pas de tous d'un coup.
- Dans les essais, il réorganise tout dès que 8 % du terrain construit est libre. En dessous, il peut manquer de place pour les
  échanges : la fenêtre prévient, le bot fait ce qu'il peut et le dit.
- Il ne démolit rien : un bâtiment qui n'est pas dans le dessin reste où il est, ou est mis de côté s'il gêne. Un niveau ne baisse jamais.
- Tant que le module tourne avec un dessin, il remet à sa place un bâtiment déplacé à la main : c'est le dessin qu'il faut changer.
- Le dessin est rangé dans `config.json` : `terrains` [x, y, couché], `batiments` [nom, niveau, x, y, sens], cases comptées depuis le
  terrain de départ. Mêmes calculs dans la page et dans `berimond.py` (`erreur_dessin`, `cout_dessin`, `extensions_possibles`).

### Pour les deux

- **Passe-temps** : ceux qui sont cochés, en gâchant le moins de temps possible. La fin est gratuite quand le jeu le permet.
- **Rubis** : la page affiche le total avant d'enregistrer. Il devient un plafond (`rubis_max`) que le bot ne dépasse jamais,
  même après une relance. Si le camp n'a pas encore été lu, le total est calculé pour un camp vide. Les ressources manquantes
  ne sont jamais payées en rubis (`PWR` toujours à 0) : le bot attend.
- **Confirmation du prix** : pour un achat en rubis, le jeu répond d'abord par le code 440 et le prix. Le bot confirme seulement
  si ce prix est au plus celui prévu et s'il reste sous le total permis ; sinon rien n'est payé et il le dit.

## Recharge

- **Soldats pain du départ** (`recharge.pain`) : le camp n'a ni hydromel ni bœuf au début, les tours du milieu en donnent (15 801 de chaque pour une
  tour de niveau 82 dans la capture). Avant chaque envoi, le bot calcule combien de soldats à l'hydromel la réserve peut nourrir 6 h, ceux déjà là
  compris (`_nourris`). S'il n'y en a pas assez, il complète avec les soldats pain choisis. À réserve vide, aucun soldat à l'hydromel ne part.
- Régimes : `REGIMES` (soldats à l'hydromel et au bœuf : 2 par heure) ; les autres soldats du bot mangent du pain. La Vierge à bouclier niveau 11
  n'est jamais envoyée au camp, le jeu ne le permet pas (`PAS_AU_CAMP`). Le choix est demandé
  dans une fenêtre à l'enregistrement, seulement si la recharge utilise un soldat à l'hydromel. Sans ce choix, le module ne se lance pas.
- Les soldats pain encore au camp ensuite prennent, dans tous les modes d'attaque, la place des soldats qui manquent.
- Quand un envoi arrive, le bot relit le camp toutes les 10 s pendant 1 min. Moins de la moitié des soldats attendus : il prévient dans le journal.
- Quand les soldats choisis (au camp et dehors) passent sous le nombre donné, le bot demande la place libre (`fuc`) et envoie au
  plus cette quantité depuis le château choisi (`kut`), puis utilise les passe-temps cochés sur le trajet (1 h 36 environ).
- Un seul envoi à la fois. Camp trop petit pour le nombre voulu : un envoi part quand il y a de la place pour 20 % du camp, pas pour 10 soldats
  à chaque fois (chaque trajet use des passe-temps). Exception : l'attaque suivante attend justement ces soldats.
- **Engins de Bérimond** : tous ceux du château qui envoie partent avec chaque envoi, donc dès le premier (échelles, béliers, fagots, boucliers,
  bonus de points). Ils ne comptent pas dans la place du camp et reviennent au vert à la fin. S'il en manque au camp alors qu'il ne faut pas
  de soldats, un petit envoi part avec 10 soldats (le jeu refuse un envoi sans soldat).
- **Engins ordinaires** (échelle 614, bélier 611, mantelet 5 % 620, mantelet 15 % 651) : seulement ceux que les armées utilisent, 3 000 à 10 000
  de chaque au camp. Le château n'en a plus : rachetés en pièces par 1 000 (`recharge.rachat`), en gardant 5 millions de pièces.
- Le jeu refuse l'envoi avec les engins : les soldats partent sans, et les engins sont réessayés 30 min plus tard.
- Des engins de Bérimond dans un autre château que celui qui envoie : le bot le dit, il ne peut pas les prendre.
- L'engin 779 (gloire +4 %) reste au château : il ne sert que contre les camps de joueurs et ne pourrait pas revenir.
- Rien ne part du vert pendant une attaque ou un canto programmé (module défense).

## Attaques

- **Voie** : milieu (rubis et points, tours plus fortes), haut ou bas (points). Une seule tour est attaquable par voie ; le bot
  passe à la suivante quand elle tombe.
- **Mode d'attaque** : remplissage automatique, case par case, ou présélections du jeu (plus bas). Chaque mode garde ses réglages.
- **Côtés à remplir** (automatique) : flanc gauche, centre, flanc droit, un ou plusieurs (les 3 au départ). Soldats et engins ne vont que sur les
  côtés choisis.
- **Vagues par attaque** : après le début, une attaque part seulement si toutes les vagues demandées sont complètes. **Vagues avec engins** : les
  premières vagues qui reçoivent les engins choisis.
- Le nombre de soldats accepté par flanc et au centre dépend du commandant : le bot part prudent, augmente, et garde ce qu'il a
  appris (`captures/etat_berimond.json`).
- Engins : le pourcentage de points est celui du jeu (`pointBonus` : 3 = 3 % de points en plus). Images dans `src/images/engins/`.
- Plus assez d'engins pour la première vague : le bot attend et le dit.
- **Mantelets 15 %** : pris dans ton stock ; chez l'armurier ils coûtent des rubis, le bot ne les achète jamais. Quand il n'y en a plus, il met des
  mantelets 5 % à la place.
- **Bonus de points +25 %** (780) : un seul par vague, tous côtés confondus (règle du jeu). Plus en stock : l'attaque part sans.
- **Cheval** : pièces ou plumes, jamais sans cheval (un ancien réglage « sans cheval » devient « pièces »). En plumes, le jeu prend
  lui-même le meilleur cheval (`HBW -1, PTT 1`). En pièces, il faut le cheval de l'écurie du camp : niveau 1 à 5 → 1021, 1039, 1024,
  1042, 1027 (`PTT 0`). Les autres chevaux de l'écurie se paient en rubis : le bot ne les prend jamais. Le niveau de l'écurie est relu
  toutes les 30 min et après un refus. Camp sans écurie : les armées partent à pied, et le bot le dit.
- Deux attaques perdues de suite : il arrête d'attaquer, le camp et la recharge continuent.

### Case par case

L'attaque se règle case par case, comme dans l'écran d'attaque du jeu : par vague, flanc gauche, centre et flanc droit séparés.
`grille` dans `config.json` : `vagues` (une par ligne : `L`, `M`, `R`, avec `T` les engins et `U` les soldats, `[numéro, quantité]`),
`cour` et `secours`.

- Cases : 2 engins et 2 soldats par flanc, 3 engins et 6 soldats au centre, 8 soldats dans la cour (ligne ★). Vagues 1, 2, 3, puis
  « 4 et suivantes » (`suite`). `soutien` : le soldat de secours (`secours` reste celui des engins à points).
- Quantité vide dans la page (0 dans `config.json`) : au maximum. Les nombres écrits passent d'abord, puis les cases « max » se
  partagent la place qui reste, en parts égales. Soldat à niveaux : le plus haut d'abord, dans les cases encore libres.
- Il faut au moins 1 soldat sur un côté qui a des engins, et au moins 1 soldat dans la vague 1.
- Engins : 30 par flanc et 40 au centre sur les premières tours, 40 et 50 à partir du niveau 70. Au-delà, le bot limite.
- Les nombres trop grands sont baissés à la place sûre avant l'envoi. Si le jeu refuse quand même (code 313), le bot reprend une fois
  sans le bonus. Une attaque refusée n'est jamais renvoyée identique.
- Il manque des soldats, ou des échelles, béliers, fagots ou boucliers pour la vague 1 : l'attaque attend. Dans les vagues
  suivantes, elle part avec les engins qu'il reste.
- **Si un bonus de points manque** : le plus fort des bonus cochés le remplace. Rien de coché ou plus rien en stock : l'attaque part
  quand même.
- Il manque des soldats : le soldat de secours les remplace s'il est choisi, sinon l'attaque attend.
- Un commandant qui a moins de vagues que la grille fait seulement les premières, et le bot le dit.
- Cour : remplie après les vagues, avec les soldats qui restent. La place vient de la formule du jeu (niveau du joueur, niveau de la
  tour, bonus du commandant). Si le jeu refuse, le bot essaie la même attaque sans la cour et retient la réponse pour ce commandant.

### Présélections du jeu

- Une présélection (1 à 30) pour les vagues 1, 2 et 3 ; celle de « Vague 4 et + » sert pour toutes les suivantes. **Vagues par
  attaque** vide : toutes les vagues du commandant.
- Soldats manquants : l'unité de remplacement, puis les plus forts à distance du camp, puis au corps à corps. S'il en manque encore,
  l'attaque attend. Engins manquants : l'attaque attend si c'est pour la 1re vague, sinon elle part et le bot le dit.
- La place par flanc et au centre est celle connue (bonus du commandant compris) ; si le jeu refuse, le bot reprend sans le bonus.
- Au lancement, le bot lit les présélections (`gas`) et s'arrête avec un message clair si un numéro n'existe pas ou n'a aucun soldat.

### Objectif : rubis, puis un nombre de points

`attaque.objectif` dans `config.json` (`points`, `voie`, `continuer`, `armee`). Les réglages d'armée de `attaque` sont ceux de l'armée
des rubis ; `objectif.armee` est celle des points. Le bot suit cinq temps (`ModuleBerimond._plan`) :

| Temps | Quand | Ce qu'il attaque |
|-------|-------|------------------|
| rubis | la dernière tour du milieu (16e, niveau 120) n'est pas encore attaquable | milieu, armée des rubis |
| points | elle est attaquable et le total n'est pas atteint | la voie choisie pour les points, armée des points |
| apres | total atteint | milieu, armée des rubis |
| suite | la dernière tour du milieu est tombée avant le total, « continuer » coché | haut ou bas, la tour du plus haut niveau, armée des points |
| fini | la dernière tour du milieu est tombée | rien ; les commandants sont rendus aux autres modules |

- Points : le total du jeu pour l'événement (`sei`, relu toutes les 2 min, et `pep` quand le jeu l'envoie). Les armées déjà parties
  peuvent faire dépasser un peu le total.
- Les tours tombent avec les attaques de toute la faction. Une voie sans tour attaquable depuis 5 min, liste du jeu relue, compte
  comme finie ; si une tour réapparaît, le bot reprend.
- Les défaites sont comptées par armée : une défaite de l'armée des rubis n'arrête pas celle des points.

## Ce que le bot ne fait pas

- Il n'envoie ni nourriture ni hydromel au camp ; il prévient dans le journal quand il en reste moins de 2 h.
- Il n'achète rien en rubis à part les bâtiments du camp acceptés dans la page : ni soldats, ni engins.

## Vu dans une vraie capture (22/12)

Pose et amélioration d'une tente, achat d'une tente premium (avec confirmation du prix), déplacement et rotation des bâtiments, décorations, deux agrandissements, passe-temps, envoi de soldats, attaque d'une tour du
milieu, liste des tours attaquables des trois voies. Le camp de la capture a servi à vérifier la taille de chaque bâtiment.

Vu dans le journal du 22/12 au soir : l'entrée dans l'événement (camp à 9 000), un envoi de 302 soldats avec tous les engins, les déplacements de
bâtiments d'affilée, la caserne au niveau 2.

## À valider sur le vrai jeu

Écrit d'après le code du jeu et testé sur un faux jeu, jamais vu en vrai :

- une attaque avec le cheval en pièces du camp ;
- une amélioration payée en rubis (tente normale à partir du niveau 7...) : le bot s'attend à la même confirmation que pour une pose ;
- la pose par le bot des bâtiments du camp fictif (réserve, marché...) et des décorations dans la place libre ;
- l'attente de l'événement quand le bot est lancé avant ;
- le rachat d'engins pour Bérimond ;
- le passage des soldats pain aux soldats à l'hydromel, et les trois étapes du dessin jusqu'au rangement ;
- pourquoi le jeu a compté 0 soldat au camp 8 s après l'arrivée d'un envoi (22/12 au soir) ;
- le recrutement d'auxiliaires à la caserne du camp (`bup`, `LID` 3) ;
- la force réelle des premières tours du haut et du bas face à une petite armée ;
- le passage à la tour suivante quand une tour tombe ;
- une attaque avec les présélections du jeu à Bérimond ;
- une attaque « case par case », avec et sans la cour (acceptée ou non par le jeu sur une tour de Bérimond) ;
- l'objectif « rubis, puis points » : le total de points qui monte, et ce que le jeu annonce quand la dernière tour du milieu tombe ;
- et tout le module lancé par le bot, de bout en bout.
