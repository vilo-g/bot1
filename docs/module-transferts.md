# Module transferts (`src/transferts.py`)

Répartit les ressources entre les royaumes, remplit ceux qui vont manquer de nourriture, de miel ou d'hydromel et garde le module
Matériaux en marche, avec le moins de passe-temps possible (23/12). Lancé par le lanceur commun ; un passage toutes les 5 min, tout de
suite après chaque arrivée et au moment où une réserve arrive au seuil choisi.

## Ce que le jeu impose

| Règle | Vérifié |
|-------|---------|
| **Un seul envoi à la fois vers un même royaume.** Tant qu'il roule, le bouton d'envoi disparaît. Vers d'autres royaumes : possible en même temps | code du jeu |
| **Trois familles** : bois, pierre et nourriture ; charbon, huile, verre et fer ; miel et hydromel. Un envoi ne contient qu'une famille | code du jeu, refus (code 2) le 11/11 |
| **Toutes les ressources d'une famille partent ensemble**, chacune limitée par la place à l'arrivée et le stock au départ | bois + pierre et charbon + huile acceptés en vrai |
| **L'envoi arrive dans le château principal** du royaume, jamais dans un avant-poste (qui peut envoyer, pas recevoir) | code du jeu |
| Taxe au départ : 25 % vers le vert, 20 % ailleurs, moins avec les recherches | captures |
| Trajet : 2 h, ou 1 h 36 avec le bonus | captures |

Donc : bois et pierre partent en même temps ; l'huile suit dans l'envoi d'après. Bœuf : pas géré.

## Pénuries de nourriture, de miel et d'hydromel (23/12)

Un royaume en perd quand ses soldats en consomment plus qu'il n'en produit. Le jeu donne les deux (`dcl`, rubrique `gpa`) ; le calcul de
`production_nette` a été vérifié sur 73 min : −15 496 par heure calculé, −15 495 vu.

**Quand.** Sa réserve tombe au % choisi sur la page Transferts (`penurie` : 30 au départ, 0 = jamais), compté sur la place de stockage.
L'envoi part à ce moment-là, pas avant. Il passe avant tous les autres envois, même si une attaque attend ; mais pas pendant que tu
joues, ni de ou vers un royaume attaqué. Plusieurs royaumes en pénurie : celui qui sera vide le premier passe d'abord.

**Qui envoie**, dans l'ordre (`secours`) :

1. un château qui n'en perd pas et qui peut tout remplir d'un coup ; s'il y en a plusieurs, celui qui en produit le plus. Il garde 10 %
   de sa place (`GARDE`), ou moins si le seuil est plus bas ;
2. un château qui en perd aussi mais tient au moins 1,5 fois plus longtemps (`PLUS_LONGTEMPS`) : il partage pour que les deux tiennent
   ensuite aussi longtemps ;
3. sinon, le plus gros envoi possible. Personne n'en a assez : le journal le dit une fois par jour.

**Passe-temps** (si « Accélérer » est coché) : juste assez pour arriver 5 min avant que la réserve soit vide (`MARGE_PENURIE`), sans limite
par jour. Si un autre envoi occupe la voie, c'est lui qui est raccourci. Aucun pour un petit envoi que le royaume finirait en moins de
10 min.

**Moins de voyages** : un envoi de bois et pierre emporte aussi la nourriture qui se perd là-bas (le miel voyage avec l'hydromel). Et le
bot ne lance pas d'envoi ordinaire vers un royaume qu'il faudra secourir pendant le trajet : la voie reste libre, sauf si Matériaux
allait s'arrêter.

**Limites** : quand tous les royaumes perdent la même ressource, les envois font durer les réserves, rien de plus. Sans passe-temps,
l'envoi met 1 h 36 à 2 h : mieux vaut un seuil de 50 %.

## Ce qui part ensuite

1. **La ressource spéciale** de chaque royaume (vert fer, glacier charbon, sables huile, feu verre) vers les royaumes qui en manquent.
2. **Bois et pierre** des royaumes du module Tours, quand l'un des deux est plein (98 %), vers les royaumes sans Tours.
3. **Ce que Matériaux consomme** : s'il en reste pour moins de 6 h (`AVANCE`), tout royaume qui en a peut l'envoyer, et elle n'est plus
   envoyée ailleurs.
4. **L'autre de la paire** : quand un envoi de bois part, la pierre voyage avec si elle manque plus là-bas qu'ici (et l'inverse),
   jusqu'à ce que les deux châteaux soient remplis pareil. Elle ne coûte ni trajet ni passe-temps.

La **quantité minimum** vaut pour l'envoi entier (sans la ressource qui ne fait qu'en profiter). Ce qu'il faut à Matériaux au vert
(2 fois ses 6 emplacements par bâtiment) n'en sort jamais.

**Qui part en premier vers le château de Matériaux** : la ressource qui manquera le plus tôt, si un royaume en a assez pour que l'envoi
en vaille la peine ; puis l'envoi le plus rempli. Une ressource qui sert à une case ou deux seulement passe après les autres.

## Passe-temps

Réglage de la page Transferts, quand « Accélérer avec des passe-temps » est coché :

- **Seulement si besoin** (choix de départ, aussi pour les réglages déjà enregistrés) : pour une réserve bientôt vide (voir Pénuries) ou
  un bâtiment de Matériaux. Le bot calcule quand chaque bâtiment allait s'arrêter et raccourcit l'envoi **juste assez** pour arriver
  10 min avant (`MARGE`). Si la voie est prise par un autre envoi, c'est lui qui est raccourci. Rien si les autres royaumes n'ont pas
  de quoi tenir ensuite (1,5 trajet de consommation, `TENIR`) : le bâtiment s'arrêterait quand même. Les autres envois ne sont jamais
  accélérés.
- **À chaque envoi** : chaque envoi arrive tout de suite, comme avant le 23/12.

Un passe-temps à 0 n'est pas essayé. Tous refusés : plus d'essai avant l'arrivée de cet envoi. Envoi refusé par le jeu : à
plusieurs ressources, la plus pressée est essayée seule ; sinon la moitié ; sinon nouvel essai entre ces deux royaumes après 1 h, puis
2 h, 4 h et 6 h s'il refuse encore.

**Pas d'attente sur place** (27/12) : un envoi qui arrive dans quelques secondes ne bloque plus les autres modules (avant, jusqu'à 18 s
sans aucune attaque) ; Transferts rend la main et repasse juste après l'arrivée.

## Lien avec Matériaux

Les deux modules se parlent par `Partage` (`src/tours.py`) :

- `besoins["MATERIAUX"]` : ce que les prochaines fabrications choisies vont dépenser, et quand chaque ligne de production sera vide ;
- `arrivages` : quand arrive ce qui manque. Si la ressource d'une case arrive avant que le bâtiment soit vide, Matériaux **garde la place**
  au lieu de fabriquer un autre matériau. Sinon il fabrique ce qu'il peut, comme avant.

## Réglages (`config.json`, rubrique `transferts`)

| Clé | Sens |
|-----|------|
| `min_envoi` | quantité minimum par envoi |
| `penurie` | % de la place de stockage qui déclenche l'envoi d'urgence, de 0 (jamais) à 90 ; absent = 30 |
| `accelerer` | passe-temps permis |
| `toujours` | `true` = à chaque envoi ; `false` ou absent = seulement si besoin |
| `passes` | passe-temps permis : `MS5` 1 h, `MS4` 30 min, `MS3` 10 min, `MS2` 5 min, `MS1` 1 min |

## Dans le journal

```
TRANSFERT sables -> vert : 252 000 bois, 62 656 pierre (arrivee dans 1 h 36 min).
   envoi accelere (1 x 30 min) : encore 1 h 06 min de trajet ; raffinerie bientot a court de bois.
   pas de passe-temps : rien ne presse (le bot en utilise si le module materiaux allait s'arreter ou une reserve etre vide).
   raffinerie : 2 emplacement(s) libre(s), gardes pour tes cases : un envoi apporte bientot : bois.
PENURIE feu : -100 000 nourriture par heure, encore 746 861 (82 %), vide dans 7 h 28 min ; envoi d'urgence a 30 %, dans 4 h 44 min.
TRANSFERT vert -> feu : 634 066 nourriture (arrivee dans 1 h 36 min) ; urgence : il en reste 272 934 la-bas, vide dans 2 h 43 min.
PENURIE vert : -5 000 nourriture par heure, encore 204 093 (20 %), vide dans 40 h 49 min ; aucun autre royaume n'en a assez.
```

## Mesures (faux jeu, 5 jours sans arrêt, passe-temps de 30 et 10 min)

| Situation | Passe-temps avant | après | Arrêt raffinerie avant / après | Arrêt outilleur avant / après |
|-----------|------------------:|------:|:------------------------------:|:-----------------------------:|
| Stocks ordinaires | 888 | 28 | 0 % / 0 % | 0 % / 0 % |
| Tout est plein ailleurs | 844 | 14 | 0 % / 0 % | 0 % / 0 % |
| Vert vide, autres royaumes pleins | 920 | 62 | 0 % / 0 % | 7 % / 0 % |
| Peu de ressources partout | 460 | 17 | 4 % / 2 % | 38 % / 29 % |
| Passe-temps interdits | 0 | 0 | 77 % / 0 % | 0 % / 0 % |

Pénuries (5 jours, soit 120 h ; seuil 30 %, passe-temps de 1 h, 30 et 10 min ; les autres royaumes en produisent assez, sauf la dernière
ligne) :

| Situation | Réserve vide avant | après | Passe-temps |
|-----------|--------------------|-------|------------:|
| Chiffres réels du 22/12 : sables −15 496 et glacier −3 635 nourriture par heure | sables 105 h, glacier 99 h | jamais | 0 |
| Pics : −100 000 nourriture par heure | 118 h | jamais | 0 |
| Pics : −50 000 hydromel par heure | 115 h | jamais | 33 |
| Pics : −100 000 hydromel par heure | 117 h | jamais | 67 |
| Pics : −300 000 hydromel par heure | 119 h | jamais | 412 |
| Pics : nourriture, miel et hydromel à la fois | 107 à 116 h | jamais | 62 |
| Tous les royaumes perdent de la nourriture | le premier après 15 h | le premier après 38 h | 0 |

Pourquoi 30 % au départ : sur huit situations essayées de 10 à 50 %, c'est le seuil qui dépense le moins de passe-temps. Sans passe-temps,
une perte de 50 000 hydromel par heure vide la réserve 23 h sur 120 avec un seuil de 10 %, 2 h avec 30 % et jamais avec 50 %.

Le faux jeu suit les règles ci-dessus (une voie par royaume, familles, taxe, places, stocks qui arrivent régulièrement). **À observer sur
le vrai jeu** : un premier envoi de nourriture, de miel et d'hydromel (permis par la fenêtre d'envoi, jamais essayé par le bot), le nombre
de passe-temps par jour, et qu'un bâtiment ne s'arrête pas quand les autres royaumes ont de quoi l'alimenter.
