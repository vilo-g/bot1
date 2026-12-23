# Module transferts (`src/transferts.py`)

Répartit les ressources entre les royaumes et garde le module Matériaux en marche, avec le moins de passe-temps possible (23/12).
Lancé par le lanceur commun ; un passage toutes les 5 min, et tout de suite après chaque arrivée.

## Ce que le jeu impose

| Règle | Vérifié |
|-------|---------|
| **Un seul envoi à la fois vers un même royaume.** Tant qu'il roule, le bouton d'envoi disparaît. Vers d'autres royaumes : possible en même temps | code du jeu |
| **Deux familles** : bois et pierre ; charbon, huile, verre et fer. Un envoi ne contient qu'une famille | code du jeu, refus (code 2) le 11/11 |
| **Toutes les ressources d'une famille partent ensemble**, chacune limitée par la place à l'arrivée et le stock au départ | bois + pierre et charbon + huile acceptés en vrai |
| Taxe au départ : 25 % vers le vert, 20 % ailleurs, moins avec les recherches | captures |
| Trajet : 2 h, ou 1 h 36 avec le bonus | captures |

Donc : bois et pierre partent en même temps ; l'huile suit dans l'envoi d'après. Miel et hydromel : pas gérés.

## Ce qui part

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

- **Seulement si besoin** (choix de départ, aussi pour les réglages déjà enregistrés) : le bot calcule quand chaque bâtiment allait
  s'arrêter et raccourcit l'envoi **juste assez** pour arriver 10 min avant (`MARGE`). Si la voie est prise par un autre envoi, c'est
  lui qui est raccourci. Rien si les autres royaumes n'ont pas de quoi tenir ensuite (1,5 trajet de consommation, `TENIR`) : le
  bâtiment s'arrêterait quand même. Les envois entre les autres royaumes ne sont jamais accélérés.
- **À chaque envoi** : chaque envoi arrive tout de suite, comme avant le 23/12.

Un passe-temps à 0 n'est pas essayé. Refusés tous les deux : plus d'essai avant l'arrivée de cet envoi. Envoi refusé par le jeu : à
plusieurs ressources, la plus pressée est essayée seule ; sinon la moitié ; sinon pas de nouvel essai avant 1 h entre ces deux royaumes.

## Lien avec Matériaux

Les deux modules se parlent par `Partage` (`src/tours.py`) :

- `besoins["MATERIAUX"]` : ce que les prochaines fabrications choisies vont dépenser, et quand chaque ligne de production sera vide ;
- `arrivages` : quand arrive ce qui manque. Si la ressource d'une case arrive avant que le bâtiment soit vide, Matériaux **garde la place**
  au lieu de fabriquer un autre matériau. Sinon il fabrique ce qu'il peut, comme avant.

## Réglages (`config.json`, rubrique `transferts`)

| Clé | Sens |
|-----|------|
| `min_envoi` | quantité minimum par envoi |
| `accelerer` | passe-temps permis |
| `toujours` | `true` = à chaque envoi ; `false` ou absent = seulement si besoin |
| `passes` | passe-temps permis : `MS5` 1 h, `MS4` 30 min, `MS3` 10 min, `MS2` 5 min, `MS1` 1 min |

## Dans le journal

```
TRANSFERT sables -> vert : 252 000 bois, 62 656 pierre (arrivee dans 1 h 36 min).
   envoi accelere (1 x 30 min) : encore 1 h 06 min de trajet ; raffinerie bientot a court de bois.
   pas de passe-temps : rien ne presse (le bot en utilise si le module materiaux allait s'arreter).
   raffinerie : 2 emplacement(s) libre(s), gardes pour tes cases : un envoi apporte bientot : bois.
```

## Mesures (faux jeu, 5 jours sans arrêt, passe-temps de 30 et 10 min)

| Situation | Passe-temps avant | après | Arrêt raffinerie avant / après | Arrêt outilleur avant / après |
|-----------|------------------:|------:|:------------------------------:|:-----------------------------:|
| Stocks ordinaires | 888 | 28 | 0 % / 0 % | 0 % / 0 % |
| Tout est plein ailleurs | 844 | 14 | 0 % / 0 % | 0 % / 0 % |
| Vert vide, autres royaumes pleins | 920 | 62 | 0 % / 0 % | 7 % / 0 % |
| Peu de ressources partout | 460 | 17 | 4 % / 2 % | 38 % / 29 % |
| Passe-temps interdits | 0 | 0 | 77 % / 0 % | 0 % / 0 % |

Le faux jeu suit les règles ci-dessus (une voie par royaume, familles, taxe, places, stocks qui arrivent régulièrement). **À observer sur
le vrai jeu** : le nombre de passe-temps par jour, et qu'un bâtiment ne s'arrête pas quand les autres royaumes ont de quoi l'alimenter.
