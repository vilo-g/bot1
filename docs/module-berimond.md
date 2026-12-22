# Module Bérimond (`src/berimond.py`)

La Bataille de Bérimond (événement 3, royaume 10), pas l'Invasion. Trois parties indépendantes, réglées dans la page
**Bérimond** de l'interface ; il faut en cocher au moins une. Le module tourne seul ou avec les autres, sauf avec le Khan,
et s'arrête tout seul à la fin de l'événement. Un changement de réglage compte au prochain lancement du bot.

## Camp

- **Tentes normales** et **tentes premium** : un nombre et un niveau. Le nombre est le total voulu au camp, tentes déjà posées
  comprises. Le bot améliore d'abord les plus avancées et laisse les autres comme elles sont.
- **Autres bâtiments** (caserne, camp des auxiliaires, hôpital, écurie, tour de guet, tente de chasse) : un niveau, ou « ne pas
  y toucher ».
- Ordre : tentes normales, tentes premium, puis le reste. Le bot pose ce qui manque sur une place libre, puis améliore.
- **Agrandir le camp** : seulement avec du bois et de la pierre, et seulement quand il n'y a plus de place.
- **Passe-temps** : ceux qui sont cochés, en gâchant le moins de temps possible. La fin est gratuite quand le jeu le permet.
- **Camp de départ** : sert seulement si tu n'as pas encore rejoint l'événement (« je le choisis moi-même », 900 ou 9 000 bois
  et pierre).
- **Rubis** : la page affiche le total avant d'enregistrer. Il devient un plafond (`rubis_max`) que le bot ne dépasse jamais,
  même après une relance. Si le camp n'a pas encore été lu, le total est calculé pour un camp vide. Les ressources manquantes
  ne sont jamais payées en rubis (`PWR` toujours à 0) : le bot attend.
- **Confirmation du prix** : pour un achat en rubis, le jeu répond d'abord par le code 440 et le prix. Le bot confirme seulement
  si ce prix est au plus celui prévu et s'il reste sous le total permis ; sinon rien n'est payé et il le dit.

## Recharge

- Quand les soldats choisis (au camp et dehors) passent sous le nombre donné, le bot demande la place libre (`fuc`) et envoie au
  plus cette quantité depuis le château choisi (`kut`), puis utilise les passe-temps cochés sur le trajet (1 h 36 environ).
- Un seul envoi à la fois.
- Rien ne part du vert pendant une attaque ou un canto programmé (module défense).

## Attaques

- **Voie** : milieu (rubis et points, tours plus fortes), haut ou bas (points). Une seule tour est attaquable par voie ; le bot
  passe à la suivante quand elle tombe.
- **Côtés à remplir** : flanc gauche, centre, flanc droit, un ou plusieurs (les 3 au départ). Soldats et engins ne vont que sur les
  côtés choisis.
- **Vagues par attaque** : une attaque part seulement si toutes les vagues demandées sont complètes. **Vagues avec engins** : les
  premières vagues qui reçoivent les engins choisis.
- Le nombre de soldats accepté par flanc et au centre dépend du commandant : le bot part prudent, augmente, et garde ce qu'il a
  appris (`captures/etat_berimond.json`).
- Plus assez d'engins pour la première vague : le bot attend et le dit. Il n'achète pas d'engins.
- Deux attaques perdues de suite : il arrête d'attaquer, le camp et la recharge continuent.

## Ce que le bot ne fait pas

- Il n'envoie ni nourriture ni hydromel au camp ; il prévient dans le journal quand il en reste moins de 2 h.
- Il n'achète ni soldats ni engins.

## Vu dans une vraie capture (22/12)

Pose et amélioration d'une tente, achat d'une tente premium (avec confirmation du prix), déplacement et rotation des bâtiments, décorations, deux agrandissements, passe-temps, envoi de soldats, attaque d'une tour du
milieu, liste des tours attaquables des trois voies.

## À valider sur le vrai jeu

Écrit d'après le code du jeu et testé sur un faux jeu, jamais vu en vrai :

- une amélioration payée en rubis (tente normale à partir du niveau 7...) : le bot s'attend à la même confirmation que pour une pose ;
- le choix du camp de départ (`fsc`) ;
- le passage à la tour suivante quand une tour tombe ;
- et tout le module lancé par le bot, de bout en bout.
