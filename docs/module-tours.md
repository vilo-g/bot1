# Module tours (`src/tours.py`)

Lancement : `outils\lancer_bot_tours.bat` (options : `--simulation`, `--max-attaques N`, `--duree 3h`, `--reconfigurer`,
`--apprendre-cheval C|F`, `--avec-bonus`, `--oui`).

## Configuration (assistant du premier lancement)

Enregistrée dans `config.json`, rubrique `"tours"` (jamais de mot de passe). Au lancement suivant : Entrée = on reprend,
`N` = on refait.

L'assistant demande d'abord les réglages **communs**, puis les réglages **de chaque royaume choisi** (un bloc de questions
par royaume, dans l'ordre des royaumes) :

| # | Question | Réponse | Stockage |
|---|----------|---------|----------|
| A | Commandants (communs à tous les royaumes) | `1;3;4;6` (position dans la liste du jeu, le 1er = 1 ; de 1 à 50, voir « Commandants pas débloqués » dans `docs/lanceur.md`) | `commandants` |
| B | Royaumes | `3` ou `1;3` ou `0;2;3` (0 vert, 1 sables, 2 glacier, 3 feu) | `royaumes` |

Puis, **pour chaque royaume** (stockés dans `reglages["<royaume>"]`) :

| # | Question | Réponse | Clé du royaume |
|---|----------|---------|----------------|
| 1 | Mode | `P` présélections / `R` remplissage automatique | `mode` = `presets` / `auto` |
| 2a | (P) présélection des vagues 1 à 4 | numéros du jeu (1 = la première) ; la 4e sert pour les vagues 5, 6… | `presets` |
| 2b | (P) nombre de vagues à envoyer (31/12) | `1`, `2`, `3` ou toutes (`4` ou absent) ; jamais plus que le niveau du joueur n'en permet | `vagues_remplies` |
| 2b | (R) côtés | trois cases, un ou plusieurs côtés : flanc gauche `L`, centre `M`, flanc droit `R` (ex. `R`, `LR`, `LMR` ; à la console : `G`, `C`, `D`). Les anciens codes `F`, `FF`, `A`, `AF`, `AFF` restent lus | `cotes` |
| 3 | Échelles en bois | O/N : 10 sur la vague 1 de chaque côté rempli automatiquement (mode P : seulement pour les vagues de secours) | `echelles` |
| 4 | Soldats | 1 à 4 unités dans l'ordre (`216;215`, Entrée = 216) parmi : 216 Valkyrie pisteuse, 215 Vierge à bouclier, 545 Gardien écaille-lige, 556 Tireur de la dure écaille, 534 Berserker souffle-flammes, 523 Archer ailé de verre, 483 Damoiselle perdue, 484 Pisteuse esseulée, 2069 Guerrier à arc court relique, 2029 Guerrier à hache relique, 6 Frondeur vétéran, 35 Lanceur de kunai renégat, 10 Horreur mortelle vétéran, 9 Horreur démoniaque vétéran, et depuis le 31/12 18 autres (`UNITES_TOURS` dans `tours.py` ; la page a un champ de recherche). Les numéros 216, 215, 545, 556, 534, 523, 2069 et 2029 sont des soldats à niveaux : tous leurs niveaux partent, le plus haut en stock d'abord, complété par le niveau en dessous, etc. (le numéro est celui du niveau 10) | `soldats` (et `soldat` = la 1re) |
| 5 | Cheval | `C` pièces, `F` plumes, `CF` pièces puis plumes à partir d'une distance (en cases, château → tour) | `cheval`, `distance_plumes` |
| 6 | Rayon de recherche | nombre de cases autour du château de CE royaume (Entrée = valeur enregistrée pour ce royaume) | `rayon` |

À partir du 2e royaume, une question O/N (stricte) propose de **reprendre les mêmes réglages que le premier royaume** :
`O` copie le bloc (copie indépendante, modifiable ensuite à la main dans `config.json`), `N` pose toutes les questions du bloc.
Exemple : vert en remplissage automatique avec plumes seulement, feu en présélections avec pièces.

Forme dans `config.json` :

```json
"tours": {
  "commandants": [1, 3], "royaumes": [0, 3],
  "reglages": {
    "0": {"mode": "auto", "cotes": "F", "echelles": false, "soldat": 216, "cheval": "F", "rayon": 13},
    "3": {"mode": "presets", "presets": [4, 5, 1, 2], "echelles": true, "soldat": 216, "cheval": "C", "rayon": 20}
  },
  "chateaux": {}, "niveau_min": 0, "vagues_base": 4, "avec_bonus": false
}
```

Ce qui reste commun à tous les royaumes : les commandants (une seule liste, le premier commandant libre part sur la tour
libre la plus proche de n'importe quel royaume), `niveau_min`, `vagues_base`, `avec_bonus`, les choix de château. Ce qui est
propre à chaque royaume : mode, présélections ou côtés, échelles, soldat, cheval, rayon. Les présélections du compte (`gas`)
ne sont lues que si au moins un royaume est en mode P ; les réglages du cheval (pièces C : `HBW 1007, PTT 0` ; plumes F : `HBW -1, PTT 1`) sont les mêmes pour tous les joueurs et sont
connus d'avance : plus besoin de lancer une attaque à la main la première fois (`--apprendre-cheval C|F` les réapprend si le jeu
les changeait un jour ; ils sont alors gardés dans `captures/chevaux.json`, qui passe avant).

Plus aucune coordonnée à saisir : voir « Châteaux de départ » ci-dessous. Une ancienne configuration à plat (réglages au
niveau de `tours`, sans `reglages`) est jugée incomplète : l'assistant se relance et reprend ses royaumes et son rayon comme
valeurs par défaut.

Réglages non demandés (à modifier à la main dans `config.json`) : `niveau_min` (0), `vagues_base` (4), `avec_bonus` (false).

## Châteaux de départ (lus sur le compte)

À chaque lancement, après la connexion, le bot envoie `jca {"CID":-1,"KID":0}` (la requête que le jeu envoie lui-même à la
connexion : « château courant ») et lit la réponse `jaa` : `gca.O.AP` = `[[royaume, id, x, y, type], ...]`, tous les
châteaux et avant-postes du compte (vérifié sur le journal : 7 entrées sur le compte de l'ancien test, dont 2 au royaume 0 et
2 à Berimond, royaume 4, écarté). La réponse n'est acceptée que si elle contient `gui` (les données du compte) : la même
commande pour le château d'un autre joueur renvoie la liste de CE joueur.
- sables, glacier, feu : le château du royaume ;
- vert : le château choisi dans l'interface (20/12, page Tours, carte « Royaume vert », bouton « Château de départ ») : le
  château principal ou l'avant-poste 1, 2 ou 3 (type 4, numérotés du plus ancien au plus récent, comme pour le recrutement et le
  canto). Enregistré dans `config.json` : `"chateaux": {"0": "principal" | "ap1" | "ap2" | "ap3"}` (rubrique `tours`). La fenêtre
  s'ouvre toute seule la première fois que le vert est coché ;
- **aucune question dans la console** (avant le 20/12, le bot attendait une réponse au premier lancement) : sans choix, le bot
  part du château principal et le dit si le compte a des avant-postes ; avant-poste choisi mais absent du compte :
  `ERREUR DE REGLAGE : avant-poste 3 choisi au vert mais le compte n'en a que 2. Ce module utilise le chateau principal...`
  (la page à corriger est nommée) ;
- ancien choix fait dans la console (identifiant du château) : toujours valable, jusqu'à un nouveau choix dans l'interface ;
- **un choix par module** (21/12) : Tours lev max, Nomades, Samouraïs, Corbeaux de sang, Khan et Achats ont chacun leur bouton dans
  leur page (`"depart": "principal" | "ap1" | "ap2" | "ap3"` dans leurs réglages). Un module réglé avant le 21/12, sans `depart`,
  garde le château des tours (`tours.chateaux_module`) ; quand celui des tours change, l'interface note d'abord l'ancien dans ces
  modules (`figer_departs`). Khan : seulement les attaques du camp, la défense reste au château principal. Corbeaux : les camps
  sont toujours cherchés autour du château principal. Achats : le château où arrivent les engins ;
- royaume choisi sans château : arrêt avec un message clair ;
- liste illisible (le serveur ne répond pas) : secours = coordonnées demandées une fois par royaume (`chateaux_manuels`).
Le château principal et les avant-postes du vert sont notés à chaque lancement dans `captures/chateaux.json` (tous les modules
qui lisent cette liste) : l'interface affiche leurs coordonnées et grise les avant-postes absents.
Le bot affiche `CHATEAUX DE DEPART` avec ce qu'il a retenu avant de commencer.

## Plusieurs royaumes

Le bot lit les tours autour du château de chaque royaume choisi (dans le rayon de CE royaume, par couronnes, voir plus bas), fusionne toutes les tours
libres et attaque TOUJOURS la plus proche de son château, tous royaumes confondus (exemple : feu 14 m, vert 15 m, feu 28 m → feu 14, vert 15, feu 28).
Les commandants sont partagés : le premier libre part sur la tour la plus proche, où qu'elle soit. Chaque attaque utilise le
château, le royaume (`KID`), le stock d'armée et les **réglages du royaume de la tour** (mode, soldat, côtés ou présélections,
échelles, cheval ; `adi` et `cra` avec `SX, SY, KID` de ce royaume).
Une tour est repérée par `(royaume, x, y)` (deux royaumes peuvent avoir les mêmes x, y) ; le retour d'un commandant (`cat`)
est rattaché par `M.KID`. Un royaume dont le château n'a plus de soldat utilisable (selon SES réglages) est mis de côté 5 min (plus lu) ; le module
s'arrête quand plus aucun royaume n'en a.

Un commandant aussi présent dans la liste du module forteresses peut être **gardé** par la réservation de ce module
(voir docs/module-forteresses.md) : le module tours ne le prend pas tant qu'il est gardé. Ne joue que lorsque les
deux modules tournent dans la même session (lanceur commun `outils\lancer_bot.bat`, voir docs/lanceur.md).

## Numéro de commandant

Ordre d'affichage du jeu = champ `VIS` de `gli.C` de la réponse `adi` (puis `ID`). Pour ce compte `VIS` suit l'ordre des
`ID`. Le paquet `cra` utilise `LID` = `ID` du commandant.

## Vagues (remplissage automatique)

- Nombre de vagues = `vagues_base` (4) + vagues supplémentaires du commandant (effet type 156 : équipement 29, relique 22013 ;
  observé : commandant n°18 = +1 vague, `[20018, 100, [1.0]]` dans une pièce).
- Effets réservés aux combats entre joueurs (`isPvPFight`) ignorés.
- **Royaume vert : niveau d'une tour.** La carte donne le **nombre de victoires** de la tour, pas son niveau. Niveau =
  `floor(1,9 x victoires^0,555) + 1` (conforme aux tranches du jeu, `items.json` : dungeons + lords ; ex. 11 victoires = niveau 8,
  encore 3 pour le 9). Console : `niv 8 (11 victoire(s), encore 3 pour le niveau 9)`. Avant, le bot prenait 11 pour le
  niveau et mettait 13 soldats par flanc au lieu de 10 : attaque ignorée par le serveur.
- Soldats par côté = plafond de la tour **sans bonus** (voir `combat.py`) : flanc `ceil(0.2*M)`, front `M - 2*ceil(0.2*M)`,
  `M = 320 si niveau > 69 sinon min(260, 5*niveau + 8)`. Niveau 0 traité comme 1. Le serveur ne plafonne pas : le calcul est côté bot.
- Échelles (id 614) : 10 sur la vague 1 de chaque côté choisi, limitées par le stock.
- Unités choisies dans l'ordre : chaque côté reçoit le plafond de la tour avec la 1re unité, complétée par la suivante s'il
  en manque (au plus 2 unités différentes par flanc, 6 au front). Une seule unité : comme avant. Stock insuffisant : on envoie
  ce qui reste et on le signale ; plus aucune des unités choisies : le royaume est mis de côté. Numéros des unités : trouvés
  dans `items.json` et dans le stock du château (`adi`, `gui.I`) ; images dans `src/images/unites/<numéro>.png` (interface).
  Correspondances nom du jeu → numéro à confirmer en vrai pour 35 (kunai), 10 et 9 (horreurs : unités « EliteDemons »).

### Cases ouvertes selon le niveau de la cible (31/12)

Le jeu limite le nombre de sortes de soldats et d'engins par côté selon le niveau de la **cible** (`combat.cases_permises`, relu dans
`ggs.dll` : `CombatConst.LEVELS_*WALL_*`). Tous les modules d'attaque l'appliquent ; avant, le jeu refusait (code 313).

| | flanc | centre |
|---|---|---|
| soldats | 1, puis 2 dès le niveau 13 | 2, puis 4 au niveau 13, 6 au niveau 26 |
| engins | 1, puis 2 dès le niveau 37 | 1, puis 2 au niveau 11, 3 au niveau 37 |

Trop de choix dans un réglage : les premiers sont gardés. Pas d'échelles ni d'engins sur un côté sans soldat. Un refus écrit dans le
journal le code du jeu et les soldats de chaque vague.

## Soldats dans la cour (30/11)

Case « Remplir la cour à chaque attaque » (page Tours, réglage `"remplir_cour"` de la rubrique `"tours"`,
désactivée par défaut). Comme pour les événements :

- Places de la cour = formule du jeu (`combat.places_cour`, CombatConst.getMaxUnitsInReinforcementWave) :
  `arrondi((20 x racine(niveau du joueur) + 50 + 20 x niveau de la tour + bonus 179) x (1 + bonus 180 %))`, niveau du joueur =
  niveau + niveau légendaire (demandé au jeu une fois, `jca` → `jaa` : `gca.O.L` et `LL`, puis suivi par les messages `gxp`),
  niveau de la tour = le vrai niveau (celui des vagues), bonus 179 / 180 = équipement du commandant.
- Seulement avec les soldats qui **restent une fois les vagues pleines** (les vagues ne perdent jamais un soldat) : les unités
  choisies pour le royaume (mode P : l'unité de remplacement), puis celles des vagues ; jamais une autre unité. 8 cases au plus.
- Console : `ATTAQUE ... , 1689 soldat(s) dans la cour`. Plus de soldats choisis après les vagues : `cour vide ...` ; niveau du
  joueur pas encore connu : `cour pas remplie ...` (l'attaque part quand même).
- Si le jeu refuse l'attaque pour trop de soldats (code 313) alors que la cour est remplie, le commandant repart aussitôt
  **sans cour** (et sans compter un refus) ; refus pour 3 commandants différents : plus de cour pour tout le lancement.
- Vaut aussi pour **Tours lev max** (même armée que le module tours). Les événements (nomades, samouraïs, Khan, corbeaux)
  gardent leur propre réglage ; les forteresses n'ont pas de cour.

## Cheval

**Avant-poste** (21/12) : le jeu ne propose que les chevaux de l'écurie du château de départ. Au lancement, le bot ouvre
l'avant-poste choisi (`jca` → `jaa`, bâtiments `gca.BD`) et prend le cheval payé en pièces de son écurie : niveau 1 (bâtiment 214) →
`HBW 1001`, niveau 2 (215) → 1004, niveau 3 (226) → 1007 ; sans écurie, l'armée part à pied (`HBW -1, PTT 0`) ; pas lue : 1007.
En plumes, rien ne change. Pas encore vu sur le vrai jeu.

CONFIRME sur le vrai jeu (apprentissage + attaque du bot, 01/11) : **pieces = `HBW 1007, PTT 0`** (cheval « Horse » de l'ecurie 3,
paye en pieces) ; **plumes = `HBW -1, PTT 1`** (le serveur repond `HBW 1009`). Le module apprend ces deux champs a partir
d'une attaque lancee a la main avec l'option voulue (`captures/chevaux.json`) et n'envoie rien tant qu'ils sont inconnus.
Trajets observes pour des tours proches : 147 s en plumes, 212 s en pieces (cheval 1007).

## Déplacement accéléré (option)

Option `deplacement_accelere` (interface, module tours) : le bot achète le déplacement accéléré du jeu (+50 % de vitesse,
2 500 rubis) une fois par journée de jeu. La journée commence à 8 h 30 (heure du PC), quand l'effet se termine.

- **Au lancement, puis toutes les 5 minutes tant qu'il n'est pas acheté**, le bot vérifie d'abord s'il est **déjà
  actif** (03/12) :
  - acheté par le bot aujourd'hui (`captures/effets.json`) ;
  - ou le jeu l'a dit : message `bie {"GE": [2]}`, envoyé à la connexion, après un achat à la main ou par le bot (et vide
    à 8 h 29) ;
  - ou le jeu refuse de donner le prix (`agb` code 1), ce qui arrive quand il a déjà été acheté à la main.

  Dans ces trois cas, une seule ligne dans le journal (`deplacement accelere deja actif aujourd'hui (...) : je ne m'en
  occupe plus avant 8h30`), puis plus aucune demande avant 8 h 30.
- Sinon, dès qu'il est proposé (`usg`), il l'achète tout de suite : `agb {"GEID": 2}` pour le prix, puis la confirmation.
  Jamais au-dessus de 2 500 rubis, ni sans assez de rubis.
- Avant le 03/12, un achat fait à la main après le lancement faisait redemander le prix toutes les 5 minutes (`le jeu ne
  donne pas le prix (code 1)`).

## Vente automatique de l'équipement (09/12, option)

Page Tours, carte « Vendre l'équipement et les gemmes » : 6 cases, dans l'ordre et les couleurs du filtre du jeu
(relique bleu, unique rouge, légendaire orange, épique violet, rare vert, commun gris). Quand l'inventaire est presque plein (voir
« Quand le bot vend »), il le lit (`gei`) et vend un par un les objets des raretés cochées (`seq` avec `EID`, `LID: -1`,
`LFID: -1`, comme le bouton de vente du jeu), 0,5 s entre deux ventes.
- **Bonus à garder** (24/12) : cliquer sur une rareté ouvre une fenêtre avec les bonus qui existent dans cette rareté. Un objet qui a
  **au moins un** des bonus cochés n'est pas vendu, quelle que soit sa valeur et sa cible (joueurs ou jeu : une seule case). Rien de
  coché = toute la rareté est vendue. Table des bonus et règles : `src/vente.py`. Par prudence, un bonus inconnu (nouveauté du jeu)
  garde l'objet, et une rareté avec des bonus cochés n'est pas vendue si `items.json` est illisible. Un malus (ex. « mur ennemi
  renforcé ») ne compte pas comme un bonus. Les bonus de panoplie ne sont pas regardés ;
- **Bandeau rouge** (27/12) dans cette fenêtre, toujours visible (la liste défile dessous) : « ATTENTION. Ce que tu coches n'est PAS
  vendu. TOUT LE RESTE EST VENDU, pour toujours. ». Une case cochée est **verte** (gardé), et la phrase du bas dit ce que donne le
  choix en cours. Dans la page c'est l'inverse, comme avant : une rareté ou un niveau de gemme coché est **vendu** ;
- **Héros** (11/12) : case « Vendre aussi les héros de ces raretés » (commandants et baillis ; cochée par défaut) : les héros
  de commandant et de bailli des raretés cochées sont vendus aussi, comme les pièces (même commande `seq`). Décochée : seules
  les pièces (casque, armure, arme, artefact...) sont vendues ;
- Jamais : les objets portés par les commandants et baillis (ils ne sont pas dans l'inventaire), les objets avec une
  **gemme** sertie, les objets **améliorés**. La gemme relique d'une relique est dans `objet[12][3]`, pas dans `objet[10]` : avant le
  24/12 le bot ne la voyait pas (56 reliques sur 269 dans la capture seraient parties avec leur gemme) ;
- rareté comme le jeu : 1 commun, 2 rare, 3 épique, 4 légendaire, 5 relique (aussi le type 3 = relique), le reste unique ;
  héros : 11 commun, 12 rare, 13 épique, 14 légendaire, 15 relique, 10 unique ;
- jamais avant une attaque de forteresse (elle passe d'abord) ; rien en simulation ; seulement le module tours ;
- console : `EQUIPEMENT VENDU : 7 objet(s) (epique 2, rare 2, commun 3 ; dont 2 heros) ; pieces : 1 010 500.` ; un refus du jeu arrête
  la vente jusqu'au passage suivant (`vente d'equipement refusee par le jeu (code ...)`).
- Réglage : `"vente_equipement": ["epique", "rare", "commun"]` (absent ou vide = rien n'est vendu) ; `"vente_heros": false`
  pour garder les héros (absent = vendus) ; `"vente_garder": {"relique": ["force_cour", "soutien_cour"]}` (bonus à garder).
- Le bot ne voit pas les favoris (étoile du jeu) : le jeu les garde sur un site à part, pas dans ses messages. Un favori d'une
  case cochée est vendu aussi (c'est écrit dans l'interface). Pareil pour les gemmes.

## Vente automatique des gemmes (20/12, option)

Même carte de la page Tours, sous l'équipement : cases **Relique** et **Unique**, puis une case par **niveau** (1 à 13) pour les
gemmes normales, qui n'ont pas de rareté. Quand la place des gemmes est presque pleine, le bot lit les gemmes de l'inventaire
(`ggm`) et vend une par une celles des cases cochées (`sge` avec `GID`, `RGEM` : 1 pour une relique, `LFID: -1`, comme le bouton
de vente du jeu).
- **Bonus à garder** (24/12) pour Relique et Unique : même fenêtre et mêmes règles que l'équipement. Attention, les bonus d'une gemme
  de `items.json` sont des `effectID` directs, pas des `equipmentEffectID`.
- Réponse `ggm` : `GEM` = `[[numéro, quantité], ...]` (uniques et normales), `RGEM` = `[[id, type, catégorie, puissance, bonus,
  amélioration], ...]` (reliques). Niveau d'une gemme `GEM` : `items.json`, rubrique `gems`, `gemLevelID` (0 = unique).
- Jamais : les gemmes posées sur un objet (elles ne sont pas dans l'inventaire), les reliques **améliorées**, une gemme trop
  récente pour `items.json` (niveau inconnu ; dit une fois dans la console).
- Ce que ça rapporte : des pièces (de 25 au niveau 1 à 11 000 au niveau 13) ; une relique, des fragments de relique.
- Un gros stock part par lots, les plus petits niveaux d'abord, quand personne ne repart bientôt (voir « Quand le bot vend »).
  Jamais avant une attaque de forteresse ; rien en simulation ; seulement le module tours.
- Les attaques ne donnent que des gemmes de niveau 1 à 5 ; les plus hautes viennent des fusions, des récompenses et des offres.
- Console : `GEMMES VENDUES : 15 (niveau 3 : 12, niveau 4 : 3) ; pieces : 1 010 500 ; encore 40 a vendre.` Si le jeu refuse une
  gemme, le bot attend 10 minutes puis passe aux autres (celle-là n'est plus essayée jusqu'au prochain lancement).
- Réglage : `"vente_gemmes": ["unique"]`, `"vente_gemmes_niveaux": [1, 2, 3]` (absents ou vides = rien n'est vendu),
  `"vente_gemmes_garder": {"unique": ["force_cour"]}`.

## Quand le bot vend (24/12)

Avant : inventaire lu et vidé toutes les 10 minutes. Maintenant : seulement quand il reste **moins de 10 % de place**, l'équipement et
les gemmes comptés à part.
- Le jeu annonce la place tout seul à chaque butin : `esl` = `{"E": places libres pour l'équipement, "G": pour les gemmes, "TE" et
  "TG": places en tout}`. Le bot ne la demande (`esl {}`) qu'au lancement et une fois par heure, au cas où une annonce se perd.
- La vente commencée va jusqu'au bout de ce qui est coché, par lots de 15 au plus, 30 s entre deux.
- **Jamais au prix d'une attaque** (27/12) : un lot prend 15 à 20 s pendant lesquelles rien ne part. Il commence quand aucun commandant
  ne repart dans les 5 s, et s'arrête dès qu'un doit repartir. Si ce moment ne vient pas en 2 min (file sans arrêt), 3 objets partent quand
  même, pour ne pas perdre le butin. Avant : un lot de 15 toutes les 30 s, même avec des commandants qui attendaient.
- Presque plein mais rien à vendre : dit une fois dans le journal (`INVENTAIRE PRESQUE PLEIN`), nouvel essai toutes les 10 min.
- Le jeu ne répond pas à `esl` : comme avant, un passage toutes les 10 min.
- Durée mesurée : environ 0,8 s par vente. Vendre plus tard ne fait pas gagner de temps, mais laisse le temps de trier ses favoris.

## Passages juste à temps (27/12)

Avant, un passage finissait par 5 s d'attente fixe, et la carte autour du château était relue avant chaque départ : un commandant rentré
repartait 5 à 7 s plus tard, et deux attaques de suite étaient espacées de 8 à 9 s au lieu de 4,2. Maintenant :
- le passage suivant commence quand le premier commandant rentre (l'heure est connue), ou 2 s avant la prochaine attaque permise ;
- s'il y a déjà une tour libre, l'attaque part d'abord ; les zones proches sont relues après, quand personne ne repart dans les 3 s
  (au plus une fois toutes les 8 s, au moins une fois par minute) : pas plus de demandes au jeu qu'avant ;
- une tour qui se libère dans quelques secondes est reprise à ce moment-là, et plus 2 min après ;
- entre deux passages, les autres modules ont toujours la place.

Les 4,2 s entre deux attaques ne changent pas. Partie simulée (29 commandants, 2 h) : un commandant repart 2,4 s après son retour au lieu
de 7,2 s.

## Boucle

Lecture de la carte par couronnes (`gaa`, voir plus bas) → tours libres (`type 2`, sans propriétaire, minuteur ≤ 0) triées par distance → un commandant libre
par tour (ordre de la config) → `adi` (niveau, stock, équipement) → paquet `cra` → réponse `AAM` (durée du trajet `TT`).
Retour du commandant : à l'arrivée sur la tour le serveur envoie `cat` (`D = 1`) avec la durée RÉELLE du retour `M.TT`
(souvent bien plus courte que l'aller : 63 s au retour pour 221 s à l'aller observé) ; le commandant est libre à
`arrivée prévue + TT du retour`. Avant ce message, borne haute de sécurité `2*TT + 15 s`. Tour laissée de côté `TT + 90 s`
puis relue sur la carte (relecture de sa zone juste avant l'envoi : si le jeu lui donne un minuteur, elle est ignorée).
Première attaque : plus de confirmation par défaut (`--confirmer` pour demander `OUI`), toutes partent seules. Le serveur ignore sans réponse
une attaque partie moins de 4 s après la précédente : le bot attend juste ce qu'il manque pour avoir 4,2 s entre deux envois
(aucune pause en plus si le script est déjà plus lent). Arrêt après 3 refus de suite du serveur, session coupée, ou stock
d'unités vide dans tous les royaumes choisis.
Journal : `captures/journal_tours.txt`.

Armées encore en route au lancement précédent (gardées dans `captures/etat_<module>.json`, pour tous les modules d'attaque) :
au lancement, le bot les vérifie dans la liste des mouvements du jeu (`jca` pour l'identifiant du joueur, `gli` pour les
commandants, `gam` pour les mouvements ; 18/11). Attaque annulée pendant que le bot était arrêté et armée qui rentre : la cible
redevient libre et le commandant est libre dès son retour. Commandant parti ailleurs à la main : sa
cible redevient libre, lui reste pris jusqu'à son retour. Sans réponse du jeu, les armées notées sont gardées telles quelles.
29/12 : tous les messages `gam` de la réponse sont lus (avant : le premier seulement) et la liste est redemandée une fois s'il y
manque une armée en vol. Un commandant absent de la liste n'est plus cru rentré : il garde l'heure prévue (aller + retour), sauf si
toutes les armées en vol (5 au moins) sont dans la liste et que la sienne était arrivée. Une armée en route que le bot n'avait pas
notée (réponse perdue dans la coupure, attaque à la main) est prise en compte, avec sa cible.

Pendant que le bot tourne (04/12, voir `docs/lanceur.md`) : quand tu joues dans la fenêtre du jeu, le module se met en pause
entre deux attaques (une attaque en préparation n'est pas envoyée) et reprend après le délai choisi (60 s par défaut). Les infos `adi`
demandées par le bot n'ouvrent plus de fenêtre d'attaque dans le jeu. Une attaque que tu lances à la main est reconnue : son
commandant n'est pas repris avant son retour, et la tour attaquée est laissée de côté jusqu'à l'arrivée de ton armée
(+ 90 s) ; console `tour feu (x,y) : attaque lancee a la main, le bot ne l'attaque pas ...`.

## Case par case (26/12)

Interface seulement (`mode` = `cases`, réglage `grille` du royaume). Le bouton « Régler l'attaque » ouvre une fenêtre : vagues 1, 2, 3,
puis « 4 et suivantes » (sert pour toutes les autres). Le même mode existe pour les Forteresses, les Nomades, les Samouraïs, le Khan,
les Corbeaux et Bérimond ; Tours lev max prend l'armée réglée ici. Code commun : `src/cases.py`.

- Cases : 2 soldats et 2 engins par flanc, 6 soldats et 3 engins au centre. Un nombre, ou « max » (0 dans `config.json`).
- **Partage** : les nombres d'abord, dans l'ordre des cases ; les « max » prennent le reste en parts égales. Pour 64 places :
  max + max = 32 + 32 ; 20 + max = 20 + 44 ; 50 + 40 = 50 + 14.
- **Soldats manquants** : le soldat de secours s'il est choisi ; sinon, ou s'il n'en reste pas assez, l'attaque attend et repart toute
  seule. Engins manquants : l'attaque attend, sans remplacement.
- **Jamais trop** : places calculées avec le niveau de la cible et le bonus de ce commandant, puis tout est recompté juste avant
  l'envoi (`cases.controler`, pour tous les modes) et baissé si besoin.
- Si le jeu refuse quand même (313) et que l'attaque comptait sur le bonus : un seul autre essai, sans bonus, et le bot garde cette
  limite pour ce commandant. La même attaque n'est jamais renvoyée.

## Présélections (mode P)

Les présélections sont enregistrées **côté serveur**. Le bot les lit au lancement avec `gas {}` (la requête du jeu à l'ouverture
de l'écran d'attaque) : réponse `{"S":[{"S":index,"A":"<json>","SN":"nom"},...]}`, seules les présélections débloquées sont
listées. Le numéro du joueur = `S + 1` (« présélection 4 » = `S` 3). Code lu dans le jeu (`FightPresetVO`, `FightPresetData`,
`AttackDialogPresets.applyPresetToWave`, `CastleAttackWaveVO`).

`A` = 6 groupes `[id, quantité, id, quantité, ...]`, dans l'ordre des « flanks » d'une vague du jeu :
`outils front, outils gauche, outils droite, soldats front, soldats gauche, soldats droite` (vérifié : `[216, 1060]` au front,
`[216, 361]` à chaque flanc, 3 / 2 / 2 outils ; 6 / 2 / 2 emplacements de soldats). Une 7e liste éventuelle = outils de soutien
(ignorée, `AST` reste `[-1,-1,-1]`).

Application à une tour (copie de `applyPresetToWave`), pour chaque vague avec sa présélection (vague 5 et suivantes = celle de
la vague 4) :
- chaque groupe est parcouru dans l'ordre ; chaque quantité est limitée par la **place restante du groupe** et par le **stock
  du château de départ** ; une entrée qui donne 0 est sautée sans prendre d'emplacement (le suivant prend sa place) ;
- places d'une vague (sans bonus de commandant, comme le jeu) : soldats front `M - 2*ceil(0.2*M)`, flanc `ceil(0.2*M)`
  (`M = 320 si niveau > 69 sinon min(260, 5*niveau + 8)`) ; outils flanc `niveau < 37 : 10, < 50 : 20, < 69 : 30, sinon 40` ;
  outils front `niveau < 11 : 10, < 37 : 20, < 50 : 30, < 69 : 40, sinon 50` (`CombatConst.getTotalAmountTools`) ;
- un outil n'est utilisé que s'il peut attaquer cette cible (`AttackHelper.canUseToolForAttackOnTarget`) : `canBeUsedToAttackNPC`
  différent de 0 et, si la fiche a un `allowedToAttack` (`royaume+zone#royaume+zone`), la paire (royaume, 2 = tour) y figure
  (ex. l'outil 25 `0+29` ou 241 sont refusés sur une tour). Fiches lues dans `captures/items.json` ;
- **soldats manquants (complément)** : sur chaque côté où la présélection met des soldats, ce qui manque (unité absente ou
  stock insuffisant, même en partie, dans la limite de ce que demande la présélection et du plafond de la tour) est complété :
  d'abord avec l'**unité de remplacement** choisie (une seule en mode P), puis avec les unités offensives **à distance** du
  château (la plus forte attaque d'abord), puis celles de **corps à corps** (la plus forte d'abord), seulement celles qui ont le
  droit d'aller dans ce royaume ; au plus 2 unités par flanc et 6 au front (une unité déjà présente est augmentée). Les outils
  de la présélection sont gardés. 10 échelles sur un côté qui n'avait plus aucun soldat, vague 1 seulement, si l'option
  échelles est à O et que ce côté n'a pas d'outil. Console : `vague 1 : preselection 2 completee avec 64 x 216 (flanc gauche)`.
  Une vague sans aucun soldat au final part vide (sans outils).
- le stock est consommé vague après vague ; les vagues finales sans aucun soldat (même en secours) sont retirées ; plus aucun
  soldat → royaume mis de côté (comme en mode R).
Les numéros choisis sont vérifiés avant le premier envoi (message avec la liste des présélections du compte). Le bot n'écrit
jamais de présélection (pas de `sas`).

## À valider sur le vrai jeu

- Réglages séparés par royaume (testés sur faux serveur : côtés, échelles, cheval, rayon, mode P / R différents dans le même
  module) : à confirmer sur deux royaumes réels.
- Mode P : vagues de secours (présélection sans soldat disponible → remplissage automatique, mêmes côtés) : testé sur faux
  serveur seulement.
- Mode P : paquet `cra` construit à partir d'une présélection (testé sur la vraie réponse `gas` du journal et un faux serveur,
  pas encore sur le vrai jeu) : outils multiples par groupe, place des outils / soldats par niveau de tour, vagues vides.
- Une pile de plusieurs dizaines de soldats dans un seul emplacement du front / d'un flanc (validé seulement avec de petits
  nombres : tour niveau 1, 3 soldats, flanc gauche, échelles, cheval pièces : OK le 01/11).
- Échelles sur le front (validées sur flanc gauche seulement).
- Nombre de vagues des commandants avec vagues supplémentaires.
- Lecture des châteaux par `jca`/`jaa` sur le compte de test (le format vient du journal de l'ancien compte). Si le serveur
  ne répond pas, le bot demande les coordonnées (secours) : envoie-moi alors la sortie.
- Commandants partagés entre royaumes : un commandant de la liste peut-il partir d'un avant-poste d'un autre royaume ? (le
  journal de l'ancien compte le suggère, pas encore vu avec le bot). Le stock de soldats est celui de chaque château.
- Réglages du cheval pièces/plumes dans les autres royaumes (observés identiques au feu : `HBW 1007` / `1009`).
- Détection des commandants occupés : suivi local + refus du serveur (pas de champ « occupé » trouvé dans `adi`).

## Faire tourner le module pendant un temps donne (`--duree`)

`outils\lancer_bot_tours.bat --duree 3h` : le module tourne 3 h, puis s'arrete et se deconnecte du compte tout seul (les
armees deja parties reviennent seules). Formats : `90m`, `45min`, `3h`, `2h30` (de 1 minute a 72 h). Sans `--duree` : jusqu'a Ctrl+C.
Le message de demarrage donne l'heure d'arret prevue. L'option existe aussi pour le module forteresses.
Pour un long fonctionnement : PC allume et non mis en veille (sinon le bot s'arrete en silence), ne pas se connecter au compte en meme temps
(la session du bot serait coupee, le bot s'arrete avec un message), suivre `captures\journal_tours.txt`.

## Lecture de la carte par couronnes (rapide)

Le bot ne lit plus toute la carte à chaque passage. Il lit d'abord les zones de 13 x 13 cases autour du château de chaque
royaume (couronne 0), attaque les tours libres trouvées, et n'**élargit d'une couronne de 13 cases** (13 à 26 cases, puis 26 à 39...)
que lorsqu'il y a **moins de tours libres que de commandants prêts**, jusqu'au rayon réglé (x 1,5 comme avant pour les coins).
- Une zone déjà lue est gardée en mémoire (les tours ne bougent pas) avec l'heure de lecture et le minuteur de chaque tour :
  une tour redevient candidate quand son minuteur est écoulé. Avant d'envoyer un commandant, la zone de la tour est relue
  (1 demande) : si le jeu lui donne maintenant un minuteur, le bot passe à la suivante.
- Un commandant qui revient part tout de suite sur la tour libre la plus proche ; si les tours proches sont en attente de 3 h,
  la carte est élargie couronne par couronne jusqu'à une tour libre (quelques secondes), sans relire les zones déjà connues.
- Avec plusieurs royaumes, la couronne la plus proche d'un château est lue en premier, quel que soit le royaume.
- Les zones d'une couronne sont demandées **par lots de 8**, sans attendre chaque réponse, comme le fait le jeu (23/12) : en
  partie simulée, une couronne de 12 zones est lue en 1 à 2 s au lieu de 8. Une zone sans réponse dans son lot est redemandée
  seule, deux fois au plus.

- **Carte sans réponse** : si le jeu ne répond pas (ou répond par une erreur) quand le bot relit la zone d'une tour juste
  avant l'attaque, la tour est sautée 1 min avec la raison dans le journal ; après 3 échecs de suite, message « le jeu ne
  répond plus aux demandes de carte » et pause de 30 s (avant : le bot pouvait tourner plusieurs minutes sans rien écrire).
  Une réponse d'erreur n'efface plus les tours connues de la zone.
- **Tour accélérée dans le jeu** (délai de récupération raccourci avec un objet) : quand un commandant attend, le bot relit
  les zones déjà lues dont la lecture date de plus d'1 minute, au plus 3 à la fois, les plus proches du château d'abord (après les
  attaques s'il y a déjà une tour libre) ; il attend au plus 60 s entre deux passages. Une tour proche accélérée est donc vue et attaquée en 1 à 2 minutes. Aucune
  relecture quand tous les commandants sont partis.

## Distance maximale (multiples de 10)

La question « DISTANCE MAXIMALE » de chaque royaume (clé `rayon` dans `config.json`) n'accepte qu'un **multiple de 10 entre 10 et 500**
(20, 50, 100...). C'est la distance en ligne droite entre le château de départ et la tour : une tour plus loin n'est **jamais**
attaquée (avant, le bot acceptait jusqu'à 1,5 fois le rayon, pour couvrir les coins du carré lu ; ce n'est plus le cas).
Le choix de la distance est indépendant de la taille des zones lues : le bot interroge toujours le jeu par zones de 13 x 13 cases
(la taille que le jeu utilise lui-même), les range par couronnes de 13 cases autour du château, ne lit que celles qui touchent
le cercle de la distance choisie, puis garde les tours par distance exacte. Exemple : distance 20 -> environ 16 zones au plus.
Une ancienne valeur qui n'est pas un multiple de 10 (ex. 13) n'est pas reprise par Entrée : l'assistant redemande la distance.
