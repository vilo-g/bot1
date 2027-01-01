# Interface graphique (`src/interface.py` + `src/interface.html`)

Lancement : `outils\lancer_interface.bat` → la page s'ouvre dans le navigateur : <http://127.0.0.1:8770>.
Elle tourne **sur ton PC seulement** (rien sur Internet, rien à installer). Fermer la fenêtre noire de l'interface ne
coupe pas le bot.

## Pages

| Page | Contenu |
|------|---------|
| Tableau de bord | bouton **Style** (fenêtre du choix du style, voir plus bas) ; état du bot (arrêté / connexion / en marche / **en pause : tu joues**, depuis quand, attaques par module), choix des modules (cases compactes : nom, « prioritaire », « prêt », « à régler », « pas avec … » quand un module coché l'empêche, comme le Khan avec Tours ; ce que fait le module s'affiche au survol), **durée**, **attaques par jour, au plus**, quatre interrupteurs (garder l'écran allumé, relancer après une coupure internet, bloquer les pubs du jeu, **pause quand je joue** avec « reprise après … s », 10 au moins ; l'explication de chacun s'affiche au survol, voir `docs/lanceur.md`), **Démarrer** / **Arrêter**, toujours visibles en bas de l'écran (23/12). Le nombre d'attaques maximum et la simulation ne sont plus dans l'interface (04/12 ; toujours possibles en console : `--max-attaques`, `--simulation`) |
| Compte | nom du compte et mot de passe (enregistrés sur ce PC, mot de passe chiffré par Windows), bouton pour effacer le mot de passe |
| Tours | commandants, royaumes (vert, sables, glacier, feu) et pour chacun : mode, côtés, présélections ou **case par case** (26/12, bouton « Régler l'attaque »), échelles, cheval, **soldats** (images, fenêtre de choix, ordre modifiable), distance maximale (multiples de 10) ; au vert, **château de départ** (20/12) : un bouton ouvre une fenêtre (château principal ou avant-poste 1 à 3), ouverte toute seule la première fois que le vert est coché ; depuis le 21/12 chaque module a le sien (Tours lev max, Nomades, Samouraïs, Corbeaux de sang, Khan, Achats), dans sa page ; **vente automatique** de l'équipement (raretés) et des gemmes (relique, unique, niveaux 1 à 13, 20/12) ; cliquer sur une rareté ouvre la fenêtre des **bonus à garder** (24/12), liste donnée par `src/vente.py`, avec un gros bandeau rouge qui rappelle la règle (27/12, couleurs `--alerte` et `--suralerte`) |
| Forteresses | commandants, réservation des commandants communs (secondes, maximum), royaumes (sables, glacier, feu) et pour chacun : mode, côtés, présélections ou case par case, cheval, vagues à remplir, distance maximale, ou **distance par direction** (02/12 : 4 quarts autour du château, arcs à faire glisser sur un dessin avec les forteresses déjà lues, taux de réussite par quart) |
| Daimyo | (01/01) **attaque** des châteaux et **défense** des cantons, chacune avec ses camps 1 à 4, ses passe-temps et son arrêt ; un réglage par camp |
| Îles | (29/12) objectif de points, puis **attaques** (clic sur un fort : le bot choisit, attaque réglée case par case, ou pas d'attaque ; commandants, distance, pertes au plus), **soldats et renforts** (château de départ, soldats à garder), **château et cargos** (préparer ou non, niveau) et **passe-temps** ; voir `docs/module-iles.md` |
| Bérimond | (22/12) **entrer dans l'événement** (camp de départ), puis trois parties avec un interrupteur chacune : **camp** (au choix, **par nombre et niveau** : tentes normales et premium, autres bâtiments, agrandir ; ou **avec mon dessin** : fenêtre « Camp fictif » où l'on pose les bâtiments comme dans le jeu, à la case près, avec « Ranger au mieux » qui emboîte tout pour regrouper la place libre ; passe-temps, **total de rubis** calculé pendant la saisie), **recharge** (château de départ, soldats, soldats pain du départ choisis dans une fenêtre, seuil, passe-temps, rachat des engins en pièces), **attaques** (début de l'événement en haut ou en bas jusqu'à 700 soldats, auxiliaires ; objectif : toujours les mêmes tours, ou « Rubis, puis un nombre de points » avec deux armées ; commandants ; par armée : remplissage automatique, **case par case** (grille comme dans le jeu : clic sur une case pour choisir l'engin ou le soldat et sa quantité, copier une vague, ajouter, retirer, cour) ou présélections du jeu, vagues, soldats, engins, cheval). En haut : le camp vu par le bot et ce qu'il fait en ce moment. Le total de rubis affiché est envoyé avec les réglages : si le camp a changé entre-temps et que le vrai prix est plus haut, rien n'est enregistré et le nouveau total s'affiche. Voir `docs/module-berimond.md` |
| Bilan | (30/12) ce que le bot a fait **aujourd'hui, hier ou en 7 jours** : attaques (dont perdues), pièces et rubis gagnés et dépensés, soldats perdus, temps de travail, butin des attaques, attaques par cible (voir plus bas) |
| Journal | (26/12) un bouton par module, **Tout** et **Problèmes** (erreurs, refus, coupures, modules arrêtés) ; filtre par mot, suivi automatique. Les pauses « tu joues » sont montrées dans chaque module (27/12). Toutes les lignes `[DEFENSE]` sont en bleu clair (04/12) |

Le journal (attaques en or, erreurs en rouge, réservation / priorité en bleu ; étiquettes `TOURS` / `FORT`) est dans la
page **Journal**. En haut à droite : l'état du bot (**Arrêté**, **Connexion**, **Travaille**, **Pause** quand tu joues dans
la fenêtre du jeu : heure de reprise prévue, le délai choisi après ton dernier clic).

## Bilan (30/12)

Le programme `src/bilan.py` écoute les messages du jeu pendant que le bot tourne et garde 31 jours dans `captures/bilan.json`, un par pseudo.

- **Attaques et cibles** : chaque départ (`cra` accepté), rangé selon le type de la cible.
- **Soldats perdus** : soldats partis (vagues et cour) moins ceux qui reviennent (`cat`, trajet du retour, même commandant, même cible). Les
  engins ne comptent pas. Les renforts gratuits du commandant ne sont pas vus : le rapport du jeu peut compter quelques soldats de plus.
- **Butin** : ce que l'armée rapporte (`cat.A.G`). **Perdue** : le commandant a une défaite de plus au retour.
- **Pièces et rubis** : hausses et baisses du compte (`gcu`), butin compris ; ce que tu fais toi-même dans le jeu pendant ce temps compte aussi.
- Une armée partie avant une relance du bot est retrouvée à son retour. Changer de serveur du jeu met le fichier de côté, comme les autres.

Le tableau de bord montre la journée en une ligne sous l'état du bot.

## Des textes courts (23/12)

Les pages se lisent sans effort : environ trois fois moins de texte d'aide qu'avant. À garder pour toute nouvelle option :

- **une phrase courte par carte**, qui dit ce que fait le bot ; rien sur ce qui se voit déjà à l'écran, rien de répété d'une carte à
  l'autre. Une précision utile une fois va dans l'info-bulle (`title`), une règle de jeu dans la fenêtre « Bon à savoir » ;
- un réglage qui manque s'écrit en orange sous sa case (« Choisis après combien de PO le bot s'arrête. ») ;
- les nombres passent par `pl(n, "attaque envoyée")` : « 1 attaque envoyée », « 12 attaques envoyées », jamais « attaque(s) ».

**« Lancer ce module »**, à côté du titre de chaque page de module : c'est la même case que dans le tableau de bord. « Pas avec
Tours » (grisé) quand un module coché l'empêche ; « Au prochain démarrage » quand le bot tourne déjà. Le choix est gardé dans le
navigateur (`localStorage`, clé `gge-modules`) jusqu'au démarrage réussi, qui l'écrit dans `config.json`.

**Petite fenêtre** (moins de 820 pixels de large, par exemple la moitié de l'écran d'un portable) : le menu passe en haut de la
page, avec un point de couleur par module (vert : coché ou actif, gris : prêt, orange : à régler ou modifié ; le mot s'affiche au
survol). Avant, le menu disparaissait et on ne pouvait plus changer de page.

**Sur le téléphone ou en petite fenêtre** (26/12), le menu tient sur une seule ligne qui défile ; la page ouverte y reste visible.

**Une ligne par module** (26/12), en haut du tableau de bord quand le bot tourne : « Tours : 3 commandants en route, retour dans
4 min », « Événements : l'événement n'a pas commencé »… Elle vient de `activites` dans `captures/bot_etat.json` : chaque module peut
donner `activite()` (`dehors`, `retour`, `texte`), le lanceur ajoute son prochain passage. Un module arrêté ou pas démarré est en rouge
ici et dans le menu (**arrêté**, **pas démarré**), avec la raison au-dessus ; un module qui a fini son travail est **terminé**.

**Royaumes repliés** (26/12) dans Tours, Forteresses et Recrutement : seul le résumé se voit à l'ouverture de la page ; un royaume
qu'on vient de cocher s'ouvre.

Le menu dit où en est chaque module : **coché**, **prêt** (réglé, pas coché), **à régler**, **modifié** (pas enregistré), **actif** (le bot
s'en occupe en ce moment). Page Événements : l'événement choisi affiche tout de suite ses réglages, sans volet à ouvrir.

## Styles de l'interface (22/12)

Bouton **Style** du tableau de bord : une fenêtre avec cinq styles (**Style de base**, **Clair et net**, **Bois et or**,
**Glacier**, **Braise**) et, sauf pour le style de base, trois couleurs. Le choix s'applique tout de suite et reste dans le
navigateur (`localStorage`, clé `gge-style`) : rien dans `config.json`, un autre navigateur garde le style de base.

Dans tous les styles (27/12), le menu montre l'icône **et** le nom de chaque page ; sur téléphone, le nom seul. Le titre reste en haut et
les cartes commencent juste dessous : la page ne défile que si tout ne tient pas à l'écran. En bas, il reste 24 px : ce nombre est dans
`.contenu`, `.barre` et `.barre-lancer`, **à changer dans les trois ensemble**, sinon la barre « Enregistrer » se décale.

Dans `src/interface.html` : la liste est dans `STYLES`, les couleurs et les formes à la fin de la partie `<style>`. Le style
est posé sur `<html>` (`data-style`, `data-couleur`) avant l'affichage. Un style change surtout les variables de `:root`
(couleurs, `--rk` = arrondis, `--rond`) : **une nouvelle couleur de la page doit passer par une variable**, sinon elle sera
illisible dans un des styles clairs.

**Image de fond** (23/12), dans la même fenêtre : **Paysages du bot** (choix de départ), **Sans image** (la page unie d'avant) ou
**Mon image** (JPG ou PNG du PC). Ton image est réduite à 1920 pixels et reste dans le navigateur (`localStorage`, clé `gge-fond`) :
jamais dans `config.json`, jamais publiée. Avec une image, les cartes sont un peu transparentes ; un texte posé **hors d'une carte**
doit avoir son propre fond, sinon il serait illisible sur le paysage.

**Paysages animés** : une scène par module (14 en tout), dans les couleurs du style choisi. Elle change avec la page ; pour Événements,
elle suit l'événement choisi ; tableau de bord, compte et journal montrent le château, « Khan en direct » montre le Khan. La case
**Animer le paysage** arrête tout mouvement. Les animations s'arrêtent aussi quand une fenêtre est ouverte par-dessus (sauf celle des
styles) et si Windows demande moins d'animations. Mesuré le 23/12 : environ 3 % du processeur (16 cœurs), 0 % sans animation.

Dans `src/interface.html`, tout est dans `PAYSAGES` (aucun fichier image) : `PAL` = les couleurs de chaque style, `SCENES` = les scènes,
`CSS` = les mouvements. `F(...)` dessine une couche fixe, `Z(...)` un petit morceau qui bouge : **ne faire bouger que des `Z`** (position,
rotation, transparence), jamais une couche entière redessinée, sinon le PC rame. Le sujet se met à droite (x de 1100 à 1600 sur 1600) :
le reste est caché par les cartes. `sceneDe(page)` choisit la scène, `majFond()` l'affiche.

Mêmes dessins partout (30/12) : `drap` = un drapeau d'une seule pièce (un seul mouvement ; avant, 24 par drapeau, c'était la moitié du
travail du processeur), `riviere` et `pont` = l'eau et le pont de pierre (Transferts, et l'accueil du site). L'eau d'un style vient
toujours de `eau` dans `PAL`, jamais d'une couleur écrite dans une scène ; seule la mer des Îles a la sienne, plus profonde.

## Fenêtre « Bon à savoir » (18/12)

Bouton **Bon à savoir** en haut à droite, sur toutes les pages : une fenêtre de sept rubriques repliables (jouer pendant que
le bot tourne, ce que tu envoies à la main, défense et canto, transferts, Bérimond, vente d'équipement et de gemmes, problèmes). « Ce que tu envoies à la
main » est ouverte au départ. Fermer : ×, Échap ou clic à côté. Le texte est dans `BON_A_SAVOIR` (`src/interface.html`) : à mettre à
jour quand une de ces règles change.

## Enregistrer

Les réglages sont les mêmes que ceux de l'assistant de la console et vont dans `config.json` (rubriques `tours`,
`forteresses`, `lanceur`). Chaque champ est vérifié par l'interface (mêmes règles que la console) : un champ faux est refusé
avec une explication, rien n'est enregistré. Les autres réglages (châteaux choisis, pseudo...) ne sont pas touchés.

## Démarrer / arrêter

- **Ce qui bloque le lancement** (21/12) : seulement un module **coché** dont la page a des changements pas enregistrés, ou des
  réglages incomplets ou faux. Le message nomme le module et donne un lien vers sa page. Une page modifiée dont le module n'est pas
  coché ne bloque plus rien ; le bot utilise toujours les derniers réglages enregistrés.
- **Démarrer** : vérifie que les modules choisis sont réglés, puis ouvre une fenêtre noire pour le bot (même programme que
  `lancer_bot.bat`, avec `--config-ok` : la configuration n'est pas redemandée). Dans cette fenêtre : mot de passe
  seulement si la session a expiré ; ensuite les modules attaquent tout seuls, sans confirmation.
- **Arrêter** : crée `captures/arret_demande` ; le bot le voit en 2 s au plus, s'arrête et déconnecte le compte.
  Ctrl+C dans la fenêtre du bot marche toujours.
- Le bot lancé par `lancer_bot.bat` apparaît aussi dans l'interface (fichier `captures/bot_etat.json`, mis à jour toutes
  les 3 s ; sans nouvelle depuis 30 s, il est considéré arrêté).

## Compte et mot de passe

- Page **Compte** : nom du compte et mot de passe. Le bot reprend d'abord la session enregistrée dans son Chrome ; le mot de
  passe ne sert que si elle a expiré. Enregistré, il n'est plus demandé dans la fenêtre du bot (toutes les façons de lancer :
  interface, `lancer_bot.bat`, modules seuls).
- Fichier `captures/identifiants.json` : le mot de passe y est **chiffré par Windows** (DPAPI, comme Chrome) pour ton compte
  Windows sur ce PC ; ailleurs il est illisible (le bot le redemande alors). Jamais renvoyé à la page ni écrit dans un journal.
- **Effacer le mot de passe** le retire du fichier. Mot de passe laissé vide à l'enregistrement = on garde celui enregistré.
- S'il est refusé par le jeu, le bot s'arrête sans réessayer (pour ne pas bloquer le compte) : corrige-le dans la page Compte.

### Serveur du compte (28/12)

- Liste **Serveur** de la page Compte : les 39 serveurs du jeu (`src/serveurs.py`, repris de `config/network/1.xml` du jeu le 28/12).
  Gardé dans `captures/identifiants.json` (`"serveur"` = numéro). Rien d'enregistré : France (FR1), comme avant.
- **Avant de taper le mot de passe** : la page du jeu doit être sur le bon serveur. Sinon le bot le règle et recharge la page une fois.
  Plusieurs serveurs ont la même adresse (INT1, SK1 et GB1...) : le bot regarde alors aussi le numéro retenu par la page.
- **Une fois connecté** : la zone des messages du jeu (`EmpireEx_3` = FR1) doit être celle du serveur choisi, sinon le bot s'arrête
  avant de lancer un module.
- **Session enregistrée sur un autre serveur** que celui choisi : oubliée, le bot se connecte avec le mot de passe.
- **Changement de serveur** : cartes, tours libres, portes ouvertes, attaques du jour... sont mis de côté dans
  `captures/serveurs/<numéro>/` et reviennent si on revient sur ce serveur. Les réglages des modules restent : châteaux à vérifier.
- Pas encore vu sur le vrai jeu avec un autre serveur que FR1.

## Copie pour un ami (retirée le 20/12)

Le bouton « Créer la copie pour un ami » de la page Compte a été retiré : le bot ne se partage plus depuis l'interface.
N'envoie jamais ton dossier `bot` : il contient ta session de jeu, ton mot de passe chiffré et tes réglages.

## Écran toujours allumé

Pendant que le bot travaille (tous les lanceurs), `src/eveil.py` garde le PC **et l'écran** allumés, comme si quelqu'un
l'utilisait : pas de mise en veille, pas d'écran éteint, pas d'économiseur (fonction Windows `SetThreadExecutionState`, celle
des lecteurs vidéo), et, si personne n'a touché au clavier ni à la souris depuis 4 minutes, une pression sur la touche F15
(qui ne fait rien dans les programmes) pour que Windows ne verrouille pas la session — un verrouillage déconnecte le jeu.
Quand tu utilises le PC, rien n'est envoyé. À l'arrêt du bot, Windows reprend ses réglages normaux. Limite : sur un portable,
fermer le couvercle peut quand même mettre le PC en veille (réglage d'alimentation de Windows).

## Sécurité

Le serveur n'écoute que sur 127.0.0.1, refuse les autres noms d'hôte, et refuse les envois qui ne viennent pas de la
page elle-même. Le mot de passe n'est jamais renvoyé à la page (elle sait seulement s'il y en a un).
