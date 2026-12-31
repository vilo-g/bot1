# Module forteresses (`src/forteresses.py`)

Lancement : `outils\lancer_bot_forteresses.bat` (options : `--simulation`, `--max-attaques N`, `--duree 3h`, `--reconfigurer`,
`--apprendre-cheval C|F`, `--avec-bonus`, `--oui`). Même boucle que le module tours (même fichier `tours.py` pour les
commandants, le cheval, les présélections, les retours `cat`), avec d'autres cibles, d'autres commandants et d'autres réglages.
**Aucune API externe** : les forteresses sont lues directement sur la carte du jeu, avec ton compte.

## Configuration (assistant du premier lancement)

Enregistrée dans `config.json`, rubrique `"forteresses"` (la rubrique `"tours"` n'est jamais touchée ; pas de mot de passe).
Au lancement suivant : Entrée = on reprend, `N` = on refait. Ordre des questions :

| # | Question | Réponse | Stockage |
|---|----------|---------|----------|
| A | Commandants, **propres à ce module** | `1;3;4;6` (position dans la liste du jeu) | `commandants` |
| A2 | (seulement si un commandant est aussi dans la liste du module tours) réservation : O/N, secondes (1 à 3600), maximum (1 à nombre de communs ; pas demandé s'il n'y a qu'un commun) | `O`, `900`, `1` | `reserve` = `{"secondes": 900, "max": 1}` (`secondes` = 0 : désactivée) |
| B | Royaumes | `1` sables, `2` glacier, `3` feu (le vert n'a pas de forteresse) : `3` ou `1;3` ou `1;2;3` | `royaumes` |

Puis, **pour chaque royaume** (`reglages["<royaume>"]`), avec le raccourci O/N « mêmes réglages que le premier royaume » à
partir du 2e :

| # | Question | Réponse | Clé |
|---|----------|---------|-----|
| 1 | Mode | `P` présélections / `R` remplissage automatique | `mode` = `presets` / `auto` |
| 2a | (P) présélection des vagues 1 à 4 | numéros du jeu ; la 4e sert pour les vagues suivantes | `presets` |
| 2b | (R) côtés | un ou plusieurs parmi flanc gauche `L`, centre `M`, flanc droit `R` (comme les tours) | `cotes` |
| 3 | Cheval | `C` pièces, `F` plumes, `CF` pièces puis plumes à partir d'une distance | `cheval`, `distance_plumes` |
| 4 | Distance maximale | cases, du château de départ à la forteresse (les plus éloignées sont ignorées) | `distance_max` |
| — | Distance par direction (interface seulement, 02/12) | une distance pour chacun des 4 quarts autour du château ; voir plus bas | `par_direction`, `distances` |
| 5 | Nombre de vagues à remplir | `1`, `2`, `3` (les suivantes partent vides) ou `4` (toutes, avec les vagues en plus du commandant) ; absent = toutes | `vagues_remplies` |
| — | (R) Vagues pète-engin (interface seulement, 07/12) | bouton « Pète-engin » sur une vague remplie : elle part avec **1 seul soldat** sur chaque côté choisi ; voir plus bas | `petes` (numéros 1 à 4, 4 = vagues 4 et suivantes) |

Pas de question sur les échelles (jamais utilisées : `echelles` = `false`), ni sur le soldat (`soldat` = `"rapide"`), ni sur une API.

**Vagues pète-engin** (07/12, remplissage automatique) : dans « Vagues à remplir », chaque vague remplie a un bouton
« Pète-engin ». Une vague pète-engin part avec **1 seul soldat** sur chaque côté choisi (flanc gauche, centre, flanc droit),
du même type que les vagues pleines (le plus rapide en stock, sinon le suivant), sans engin ni échelle : elle fait partir
les engins de défense de la forteresse, et les vagues pleines qui suivent perdent moins de soldats. Exemple : toutes les
vagues (4 et +), vagues 1 et 2 en pète-engin -> vagues 1 et 2 avec 1 soldat, vagues 3, 4 et suivantes pleines.
- il reste toujours **au moins une vague pleine** (le bouton de la dernière vague pleine est grisé) ; si un commandant a
  moins de vagues que prévu et qu'elles seraient toutes en pète-engin, la dernière part pleine ;
- les soldats des vagues pète-engin sont pris d'abord ; s'il n'en reste plus assez pour une vague pleine, pas d'attaque
  (comme quand le stock est vide) ;
- « Vague 4 et + » en pète-engin = toutes les vagues à partir de la 4e ;
- seulement en remplissage automatique (avec les présélections du jeu, fais une présélection avec 1 soldat) ;
- console : `... 5 vague(s) dont pete-engin : 1,2`.

```json
"forteresses": {
  "commandants": [5, 6], "royaumes": [1, 3],
  "reglages": {
    "1": {"mode": "auto", "cotes": "F", "echelles": false, "soldat": "rapide", "cheval": "F", "distance_max": 150},
    "3": {"mode": "presets", "presets": [2, 2, 2, 2], "echelles": false, "soldat": "rapide", "cheval": "CF", "distance_plumes": 100, "distance_max": 200}
  },
  "chateaux": {}, "vagues_base": 4, "avec_bonus": false,
  "reserve": {"secondes": 900, "max": 1}
}
```
(Une rubrique sans `"reserve"` reste valable : pas de réservation.)
(Une ancienne rubrique qui contiendrait encore une clé `"api"` reste valable : la clé est ignorée.)

## Où viennent les forteresses : la carte du jeu (`gaa`)

La demande `gaa {"KID","AX1","AY1","AX2","AY2"}` (zone de 13 x 13 cases, celle que le jeu et le module tours utilisent déjà)
renvoie les objets de la zone. Une forteresse y est `[11, x, y, -1, niveau, minuteur, PID, royaume]` (vérifié dans le journal du
jeu : 19 forteresses vues, minuteurs qui diminuent d'une lecture à l'autre).
**Le minuteur est le nombre de secondes avant que la forteresse soit attaquable pour ton compte : 0 = attaquable maintenant**
(exemples du journal : 0, 7 052, 11 678, 86 017, 331 122 s).

- **Première lecture** : seulement les zones qui touchent le **cercle** de rayon = distance maximale (les coins du carré
  ne peuvent contenir aucune forteresse à portée : environ 20 % de zones en moins, ex. 459 au lieu de 576 pour 150 cases),
  **la plus proche du château d'abord**. Elle se fait **par petits morceaux de 16 zones** (environ 1 s) entre deux attaques :
  le démarrage ne l'attend plus, une forteresse trouvée est attaquée tout de suite, la lecture continue même quand tous les
  commandants sont partis, et les tours partent entre deux morceaux. Plusieurs royaumes avancent ensemble (zone la plus
  proche de son château d'abord). Durée totale : environ 0,75 s par zone (≈ 6 min pour 150 cases), mais sans attente au
  départ ; le bot affiche l'estimation, la progression (25 %, 50 %, 75 %) et « lecture de la carte terminee ». Les
  **positions** des forteresses ne changent jamais : elles sont mémorisées dans `captures/carte_forteresses.json`
  (positions, niveau et fin des délais ; pas de noms de joueurs), avec le château de départ et la distance lue.
- **Bilan du rayon** (02/12) : à la fin d'une lecture complète (et de la première relecture des minuteurs quand la carte
  est reprise du fichier), une ligne dans la console et le journal, par royaume :
  `royaume 3 (feu) : 300 forteresse(s) dans la distance maximale (350 cases) : 3 deja battue(s) par toi ces derniers jours
  (delai de plus de 24 h), 285 attaquable(s) maintenant`. Plus de 24 h de délai sur la carte = ton délai personnel après
  ta victoire (le délai laissé par la victoire d'un autre joueur ne dépasse pas 1 jour). Une forteresse battue par toi dont
  il reste moins de 24 h n'est pas comptée : rien de plus n'est gardé en mémoire.
- **Ensuite** : seules les zones qui contiennent une forteresse connue sont relues, **par petits morceaux de 16 zones**
  (environ 1 s, pour ne jamais bloquer les tours : un commandant qui revient repart tout de suite), au plus toutes les 5 minutes et seulement
  quand un commandant est libre (de l'ordre de 1 à 20 demandes au lieu de plusieurs centaines).
- Au lancement suivant, le fichier est repris tel quel. Il est relu en entier si : le château de départ
  a changé, le fichier est abîmé, ou plus rien n'est trouvé aux positions mémorisées. Une distance plus petite réutilise le
  fichier.
- **Relecture du démarrage** (23/12) : les minuteurs des forteresses du fichier sont relus une fois (2 à 3 min pour 840
  forteresses), pendant que les tours attaquent (voir `docs/lanceur.md`). Le fichier garde la fin du délai de chaque
  forteresse (`fins`, écrite à la fin de chaque relecture). Le bot relit donc d'abord les zones où une forteresse est
  **peut-être libre** : délai fini, ou fini dans moins de 10 min, en commençant par ceux qui finissent le plus près de
  maintenant (les autres joueurs ont eu moins de temps pour la prendre). Puis celles dont la fin n'est pas connue, puis
  toutes les autres. Avec un fichier d'avant, sans `fins`, la première relecture garde l'ordre d'avant.
- **Distance maximale agrandie** (30/11, ex. de 250 à 350 cases) : la carte déjà lue est gardée. Les minuteurs des
  forteresses déjà connues sont relus d'abord : elles restent attaquables tout de suite. Ensuite seule la
  **bande nouvelle** est lue (les zones qui dépassent l'ancien cercle, plus celles qui recouvrent une zone sans réponse de
  l'ancienne lecture) : environ la moitié des zones de 250 à 350 cases. Console : `Distance agrandie dans le royaume ... :
  lecture de la bande de 250 a 350 cases seulement : N zones au lieu de M`, puis `lecture de la bande ... terminee`.
- **Zone sans réponse du jeu** (délai dépassé ou code d'erreur) : retentée 2 fois (à la fin de la première lecture) ; si elle échoue encore, le bot
  affiche la raison (délai, ou code d'erreur du jeu), mémorise quand même la carte et ne retente que cette zone aux
  3 relectures suivantes (toutes les 5 min), puis l'ignore ("ne repond jamais"). Une forteresse située dans une zone qui ne
  répond plus garde sa dernière valeur connue. Seul cas où toute la carte est relue : plus de 5 % des zones sans réponse
  (connexion en difficulté) ; le message le dit.
- Seules les forteresses sans propriétaire (`-1`) et dont la distance au château (en ligne droite) est au plus la distance
  maximale **du royaume** sont retenues. La plus proche d'abord, tous royaumes confondus.

## Distance par direction (02/12)

Option de l'interface, **royaume par royaume** (par exemple cochée au feu, décochée aux sables). La carte est coupée en
4 quarts par une ligne verticale et une ligne horizontale qui passent par le château de départ : haut gauche, haut droite,
bas gauche, bas droite. Haut = nord de la carte du jeu (y plus petit que celui du château ; une forteresse exactement sur une
ligne compte dans le quart de droite ou du bas). Chaque quart a sa distance maximale : par exemple 300 cases en haut à
gauche, où tu arrives souvent le premier, mais 200 en bas où d'autres joueurs passent avant toi.

```json
"3": { "...": "...", "distance_max": 350, "par_direction": true,
       "distances": { "hg": 400, "hd": 300, "bg": 250, "bd": 200 } }
```

- **Décochée** (ou absente) : les 4 distances valent `distance_max`, c'est le cercle habituel, exactement comme avant. Les
  4 distances restent enregistrées et reviennent quand on recoche.
- **Réglage** : dans le bloc du royaume, un dessin avec le château au centre, les 2 lignes, un arc par quart et les
  forteresses déjà lues (points en couleur = dans la distance choisie). On **appuie dans un quart et on fait glisser** :
  l'arc suit (de 10 à 500 cases, par pas de 5). On peut aussi écrire les 4 distances. Chaque quart affiche le nombre de
  forteresses connues dedans, un avertissement si la carte n'a pas encore été lue aussi loin (« le reste sera lu au
  lancement ») et son taux de réussite de la session en cours.
- **Forteresses battues par toi** (04/12) : d'une autre couleur (point un peu plus gros) celles dont le délai lu sur la
  carte dépasse 24 h, c'est-à-dire battues par toi ces derniers jours (le délai laissé par la victoire d'un autre joueur ne
  dépasse pas 1 jour) : **rose** au feu, **orange vif** aux sables, **vert** aux glaces ; plus pâle hors de la distance. Chaque quart affiche « N forteresses connues dans ce quart, dont X battues
  par toi (plus de 24 h) ». Le bot écrit ces délais dans `carte_forteresses.json` (`longues` : position et heure de fin) à
  chaque relecture des zones (toutes les 5 min), seulement quand la liste change ; l'interface relit le fichier toutes les
  minutes sans recharger la page, et une forteresse repasse à sa couleur normale dès qu'il lui reste moins de 24 h.
- **Zoom** (04/12) : molette sur le dessin, ou boutons **+** / **−** en haut à droite (de 80 à 600 cases du château au
  bord ; 520 au départ), **↺** pour revenir à la vue de départ. Le château reste au centre ; le zoom de chaque royaume est
  gardé tant que la page est ouverte.
- **Lecture de la carte** : seulement les zones qui touchent la forme (un quart de cercle par quart), la plus proche du
  château d'abord. Moins de zones que le cercle de la plus grande distance (ex. 860 au lieu de 1 760 pour 300 / 150 / 80 /
  220 cases). Le fichier `carte_forteresses.json` retient les 4 distances lues (`portee`). Si **un seul quart** est
  agrandi, seule la nouvelle bande de ce quart est lue (les zones qui contiennent des cases nouvellement à portée) ; un
  quart réduit garde ce qui était déjà lu plus loin. Console : `Lecture de la carte du royaume 3 (feu) jusqu'a (haut gauche
  300, haut droite 250, bas gauche 200, bas droite 200) cases : N zones (4 directions)`.
- **Cibles** : une forteresse est attaquable si elle est à moins de la distance de **son** quart. Le reste ne change pas
  (la plus proche d'abord, tous royaumes confondus).
- **Taux de réussite par quart** (tableau de bord, toutes les forteresses, option cochée ou non) : sous chaque royaume,
  `avec rubis par quart : ↖ 14/30 (47 %) ↗ 6/25 (24 %) ↙ 12/28 (43 %) ↘ 4/20 (20 %)` = combats gagnés (rubis) sur
  attaques envoyées dans ce quart. Il aide à choisir les distances : là où le taux est bas, d'autres joueurs arrivent avant
  toi. Les chiffres sont ceux de la session (repris après une relance pour coupure de connexion).
- Le dessin lit les positions dans `captures/carte_forteresses.json` sur ce PC (château, distances lues, positions et
  niveaux ; rien d'autre).

## Avant l'envoi : `abi`

Pour chaque candidate, le bot envoie `abi {"SX","SY","TX","TY","KID"}` (la demande du jeu pour une forteresse) : la réponse
donne le stock du château, les commandants, et l'entrée de la cible `gaa.AI = [11, x, y, -1, niveau, T, PID, KID]`.
- `T > 0` : le jeu dit qu'elle n'est pas encore attaquable (carte en retard) → laissée de côté `T + 30 s`, on passe à la
  suivante (jusqu'à 8 essais par commandant et par passage) ;
- type différent de 11 : laissée de côté 30 min ;
- le niveau (`niveau`, 55 dans l'exemple du journal) sert aux plafonds de soldats, comme pour les tours.
Le paquet `cra` est le même que pour une tour. Comparé au vrai paquet du journal (forteresse (x,y), commandant 12) :
tous les champs sont identiques, seule la quantité diffère (52 par flanc au niveau 55 sans bonus, 80 envoyés par le jeu avec le
bonus du commandant).

## Soldats

- **Remplissage automatique (R)** : chaque côté choisi reçoit le **maximum** permis par la forteresse (plafond sans bonus :
  47 par flanc au niveau 45, 52 au niveau 55). D'abord l'unité offensive la plus RAPIDE du château (champ `speed` de
  `items.json`, unités autorisées dans le royaume), puis, s'il n'y en a pas assez, la suivante la plus rapide, etc. (au plus
  2 unités différentes par flanc, 6 au front : cases du jeu). L'armée va alors à la vitesse de l'unité la plus lente.
  Sur le compte de test : 277 (vitesse 100), puis 34/35 (50), puis 216/215 (34). Seulement le nombre de vagues choisi
  (question 5), les autres partent vides. Jamais d'échelles. Console : `soldat 277+216`, `2 vague(s) remplie(s) sur 4`.
- **Case par case** (26/12, interface seulement) : comme pour les tours, voir `docs/module-tours.md`. Soldats en plus (27/12) : Loup
  féroce (277, vitesse 100). Tueur de démons (753) et Assassin (754) : enlevés de la liste le 31/12, demande du joueur.
- **Présélections (P)** : comme pour les tours. Une vague dont la présélection n'a aucun soldat disponible est remplacée par le
  soldat le plus rapide sur les mêmes côtés que la présélection (sans échelles ni outils).
- Plus aucun soldat offensif dans un château : le royaume est mis de côté 5 min ; arrêt si c'est le cas de tous.

## Infos d'attaque (`abi`) sans réponse

Le bot redemande une 2e fois (10 s). Sans réponse aux deux essais, la forteresse est sautée 1 min et le journal note les
messages reçus pendant l'attente (pour comprendre pourquoi le jeu n'a pas répondu).

**Code 95 : pas attaquable alors que la carte la disait libre** (27/12). La carte n'est relue que toutes les 5 minutes. Sur 50 refus
des journaux, 42 fois un autre joueur venait de battre la forteresse (1 à 5 min avant), 8 fois elle s'est ouverte en 8 s au plus.
- **Ouverte depuis plus de 20 s** d'après la carte : sa zone est relue au premier refus, le bot passe à la suivante. Console :
  `forteresse feu (x,y) : deja battue par un autre joueur, de nouveau attaquable dans 23 h 55 min.` (avant : 15 s d'essais pour rien) ;
- **ouverte à l'instant** : nouvel essai toutes les secondes, carte relue après 15 s. Son commandant reste gardé pour elle. Console
  (après 2 s de refus) : `... : pas encore ouverte dans le jeu (code 95), nouvel essai toutes les secondes.`

**Départ à l'ouverture** (27/12) : une forteresse s'ouvre, un commandant gardé est au château : il part tout de suite. L'attaque est
demandée 0,5 s après la fin du minuteur de la carte (donné en secondes entières), puis toutes les secondes si le jeu refuse.
- **Heure exacte** : le minuteur compte depuis la réponse de **sa** zone (`_heure_lecture`), plus depuis la fin du lot de 8 zones. Avant,
  une seule réponse lente ou perdue (jusqu'à 6 s) retardait toutes les forteresses du lot. Quand plusieurs lectures vont ensemble, la
  plus tôt compte (`_heure_ouverture`).
- **Jeu en retard** : le bot n'attend plus longtemps que si 8 des 9 dernières se sont ouvertes en retard (`retard_jeu`). Avant, une seule
  suffisait. Dans les 8 lancements du journal, une des premières s'ouvrait 2 à 7 s en retard (cause inconnue), et le bot attendait
  ensuite autant sur **toutes** les autres ; pourtant les 17 attaques parties à l'heure avant ce premier retard avaient été acceptées.
- **Rien juste avant** : ni lecture de la carte par ce module dans les 4 s d'avant (`_attaque_proche`), ni attaque ou travail long d'un
  autre module (voir « Place laissée » dans `docs/lanceur.md`). Une autre forteresse ouverte pendant le passage part juste après.

Partie simulée (réponses lentes comprises), commandant déjà au château, version 1.6 puis maintenant : départ 3 s puis 1,5 s après
l'ouverture (médiane), 18 s puis 5 s au pire. Reste : 4,2 s quand deux forteresses s'ouvrent ensemble. À observer sur le vrai jeu : peu
de lignes « pas encore ouverte ».

## Réattaque

Après un envoi, la forteresse est laissée de côté jusqu'à `envoi + trajet aller + 3 h + 30 s` (règle de l'ancien bot du joueur),
puis reprise si la carte lui donne un minuteur à 0 et si `abi` dit `T <= 0`. Le retour des commandants est suivi comme pour
les tours (message `cat` : libre à `arrivée + retour réel`).
Quand rien n'est attaquable, le message donne le temps avant la prochaine forteresse (le plus petit minuteur lu) et le module
se réveille à la seconde où la prochaine forteresse devient attaquable (au plus 60 s d'attente d'un coup), et relit les
minuteurs toutes les 5 minutes, par morceaux de 16 zones.

## Combats gagnés (rubis), perdus, sans combat (tableau de bord, 01/12)

Quand une armée arrive sur une forteresse, le jeu envoie le message `cat` avec la forteresse **après** l'arrivée (`SA`) et le
commandant (`UM.L`, avec ses victoires `W` et ses défaites `D`). Le jeu ajoute 1 victoire ou 1 défaite au commandant à
chaque **vrai** combat. Le bot note ces deux nombres au départ (réponse `adi`) et les compare à l'arrivée :

- **combat gagné** (+1 victoire) : c'est l'attaque qui rapporte des rubis. La forteresse reçoit ton délai personnel (le
  minuteur lu dans le message est alors de 120 h) ;
- **combat perdu** (+1 défaite) : la forteresse reste attaquable ;
- **sans combat** (rien ne change) : un autre joueur l'a battue juste avant ton arrivée. Aucun combat, aucun rubis ; le
  minuteur lu est le délai laissé par sa victoire (un peu moins de 24 h, par exemple 23 h 52).

Si les victoires du commandant ne sont pas connues (armée partie avant une relance du bot), le minuteur tranche : plus d'un
jour = combat gagné par toi, moins d'un jour = sans combat, 0 = combat perdu. Prise par un joueur entre-temps
(propriétaire) : pas comptée.

Console : `forteresse feu (x,y) : COMBAT GAGNE, rubis gagnes (de nouveau attaquable pour toi dans 120 h 00 min).`,
`... : COMBAT PERDU (toujours attaquable).` ou `... : PAS DE COMBAT, deja battue par un autre joueur juste avant ton arrivee
(pas de rubis ; de nouveau attaquable dans 23 h 52 min).`

Le tableau de bord affiche par royaume : `Feu : 3 avec rubis sur 14 attaques (9 sans combat, 2 en route) · 13 forteresses`.
Les compteurs continuent après une relance automatique (coupure de connexion).

## Commandants, un seul compte

Les commandants des forteresses sont une liste à part de celle des tours. Un même commandant peut être dans les deux listes
(« commandant commun ») : l'assistant propose alors la **réservation** (question A2).

**Un seul compte, une seule connexion** : pour faire tourner tours et forteresses ensemble, utiliser le lanceur commun
`outils\lancer_bot.bat` (voir `docs/lanceur.md`). Lancer deux `.bat` de modules en même temps couperait la session du premier.

### Réservation des commandants communs

But : que le module tours n'envoie pas un commandant commun juste avant qu'une forteresse devienne attaquable.

- Une forteresse est « bientôt attaquable » si son minuteur est à moins de `secondes` (limite incluse), ou déjà à 0, et
  qu'elle n'est pas déjà attaquée (royaumes sans soldat ignorés). Celle que le jeu refuse encore quelques secondes (code 95) compte
  aussi (27/12) : avant, son commandant pouvait partir sur une tour entre deux essais.
- Le module forteresses garde **un commandant commun par forteresse bientôt attaquable, au plus `max`**, parmi les communs
  qui sont au château. Un commun en déplacement est gardé **dès son retour** s'il y a encore une forteresse proche.
- Le module tours ne prend pas les commandants gardés (vérifié au début de son passage, puis juste avant chaque envoi, la
  lecture de la carte pouvant prendre du temps). Ses autres commandants ne sont pas touchés.
- **Pendant une lecture complète de la carte** (première lecture, distance agrandie, lecture ratée ; 30/11) : les
  forteresses des zones pas encore lues sont inconnues, donc **tous les communs au château sont gardés** (au plus `max`),
  et ceux qui rentrent dès leur retour : une forteresse trouvée pendant la lecture est attaquée tout de suite. Les tours et
  les autres modules continuent avec leurs autres commandants. Pas pendant la relecture des minuteurs toutes les 5 minutes
  (quelques secondes, minuteurs connus : la réservation normale suffit). Console : `reservation : commandant(s) ... gardes
  pour les forteresses pendant la lecture de la carte`, puis `reservation levee (lecture de la carte terminee)`.
- **Pendant la relecture du démarrage** (23/12) : les tours ne prennent aucun commandant de la liste des forteresses, même
  sans réservation.
- Le module forteresses part d'abord avec ses commandants **propres**, puis avec les communs s'il le faut.
- Dès que la forteresse est attaquée (ou n'est plus proche), la réserve est levée. La console affiche
  `reservation : commandant(s) 5 gardes ...` et `reservation levee ...`, seulement quand ça change.
- **Attaque lancée à la main** (04/12, voir `docs/lanceur.md`) : si tu envoies toi-même un commandant gardé, il est pris
  jusqu'à son retour et un autre commun libre est gardé à sa place (ou le premier qui revient). Si tu attaques toi-même une
  forteresse que le bot allait attaquer, il ne l'attaque plus (3 h de délai personnel après l'arrivée de ton armée) et le
  commandant gardé pour elle est rendu s'il n'est plus utile. Console : `forteresse sables (x,y) : attaque lancee a la
  main, le bot ne l'attaque pas ...`.

La réservation ne sert que si les modules tournent dans la **même session** : lanceur commun (`outils\lancer_bot.bat`).
Lancé seul (`lancer_bot_forteresses.bat`), le module affiche `RESERVATION DES COMMANDANTS : ... INACTIVE dans ce lancement`.
Dans le lanceur commun, le module forteresses est **prioritaire** (voir `docs/lanceur.md`) : dès qu'une forteresse est
attaquable et qu'un de ses commandants (gardé ou non) est au château, il passe avant les tours. Il publie aussi ses commandants gardés dans l'objet commun (`Partage.reservations`) ;
les autres modules les évitent sans connaître le module forteresses.

## À valider sur le vrai jeu

- Réservation des commandants communs et lanceur commun : testés seulement sur un faux jeu.
- Lecture de la carte pour les forteresses : le format `[11, x, y, -1, niveau, minuteur, PID, royaume]` et la diminution du
  minuteur sont vus dans le journal ; reste à vérifier que ce minuteur est bien celui **de ton compte** (délai de 3 h après
  ton attaque) : `abi` le recontrôle avant chaque envoi.
- Durée réelle de la première lecture de la carte (estimation : environ 0,65 s par zone).
- Première attaque de forteresse par le bot (même format que les tours ; test sur la vraie `abi` du journal seulement).
- Soldat le plus rapide (277) seul sur le flanc gauche : suffisant pour gagner ? (le jeu en a envoyé 80 par flanc avec le bonus).
- Vagues supplémentaires des commandants sur une forteresse (zone 11, mêmes effets que pour les tours sur ce compte).
- Outils d'une présélection sur une forteresse : zone 11 supposée (aucun outil dans le seul exemple vu).
- Délai de 3 h : compté depuis l'arrivée, comme l'ancien bot ; le minuteur de la carte / `abi.T` le confirmera.
