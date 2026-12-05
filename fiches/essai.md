# L'écran Essai · P1, fabriquer un objet pour son jeu (étape 5 sur 6)

Avant de récupérer ses objets pour son jeu, Nohé les voit ensemble dans une scène, à côté d'un personnage de 1,75 m,
de jour, le soir ou à l'intérieur, et l'app lui dit si l'ensemble tient la route.

## La route

1. Tous les objets fabriqués du projet sont gardés ou jetés : le projet passe à l'Essai (V-01). Depuis la Validation,
   « Essayer les objets ensemble → » ouvre l'écran ; l'étape « Essai » de la barre des étapes aussi.
2. L'écran montre la scène : les objets gardés, un exemplaire de chacun, posés en rang sur un sol dallé, et le
   personnage de 1,75 m. Vue d'ensemble et lumière de jour au départ. Rien à payer, rien à attendre au-delà du
   chargement des fichiers 3D.
3. Il change de vue (« Vue d'ensemble », « Vue du joueur ») et de lumière (« Jour », « Soir », « Intérieur ») ; il
   tourne autour de la scène. Toucher un objet l'encadre et affiche son nom avec « Revoir cet objet », qui mène à la
   Validation.
4. À côté, le verdict de l'app sur l'ensemble, tiré des mesures des fichiers : « Ça tient bien ensemble » ou « À
   regarder avant de récupérer », avec ses raisons, celles de la maquette que l'app sait mesurer : « Proportions
   réalistes » (la hauteur de chaque objet face au personnage), « Rien ne flotte et rien ne se chevauche », « Assez
   léger » (les triangles). Puis deux questions, Oui ou Non : « Les tailles se tiennent bien entre elles ? » et « L'ambiance te
   plaît ? ». Un « Non » montre une suggestion et le chemin vers la Validation, où se décident les objets.
5. « Récupérer pour mon jeu → » accepte l'essai : le projet passe à l'étape Jeu, et l'écran Jeu s'ouvre. Il peut le
   faire même quand le verdict invite à regarder : la décision est la sienne.
- S'il revient sur une décision à la Validation après avoir accepté, le projet repasse par l'Essai avant le Jeu.
- Si la 3D ne s'affiche pas (pas de WebGL) : « La 3D ne peut pas s'afficher sur cet appareil. » Le verdict, les
  questions et « Récupérer pour mon jeu » restent là.
- Si le fichier d'un objet gardé ne se lit pas : les autres objets s'affichent, l'écran dit « Absent de la scène :
  Caisse (fichier 3D illisible) » et le verdict le nomme (« Fichier 3D illisible : Caisse »).
- Si aucun objet n'est gardé (tous jetés) : pas de scène, « Aucun objet gardé : rien à essayer ni à récupérer »,
  « Garde au moins un objet à la validation pour l'essayer ici. » et le chemin vers la Validation.

## Règles

| ID | Ce qui doit rester vrai | Prouvée par | Décidée par |
|---|---|---|---|
| R1 | La scène montre les objets gardés du projet, un exemplaire de chacun, et un personnage de 1,75 m ; jamais un objet jeté, retiré, réutilisé ou hors périmètre | E-01 | Claude : la maquette, réduite à ce que la Validation a gardé ; la disposition décorative de la maquette (4 amphores) est un exemple |
| R2 | Chaque objet est montré à son niveau de détail le plus fin, jamais sa collision, et posé là où son fichier le met : un objet qui flotte flotte aussi dans la scène | `web/src/components/afficheur3d/sceneEssai.test.ts` | Claude : la scène montre ce que le jeu recevra |
| R3 | Deux vues (ensemble ; joueur, les yeux à 1,65 m) et trois lumières (jour, soir, intérieur) ; changer de vue ou de lumière ne change rien au projet | `web/src/pages/Lots/Essai.test.tsx`, `web/e2e/essai.spec.ts` | 28 oct. 2026 · Nohé (maquette v4) |
| R4 | Le verdict ne dit que ce que l'app mesure : la hauteur de chaque objet et le contrôle « Dimensions », la pose au sol à 3 mm près, les triangles du niveau le plus fin et le contrôle « Polycount » (budgets du style). Un objet hors de ces mesures fait passer le verdict à « À regarder avant de récupérer », en le nommant. Un contrôle absent du rapport d'un objet n'est pas une mesure : sa raison ne s'affiche pas | E-02, E-03, `tests/api/test_essai.py` | Claude : jamais de fausses données à l'écran (CLAUDE.md) |
| R5 | Le verdict est calculé par le serveur, avec les mêmes mesures que celui de la Validation (`mesurer`, `verdict`) | E-02, E-03 | Claude : une seule façon de juger un fichier, prouvable par les scénarios |
| R6 | « Récupérer pour mon jeu » fait passer le projet de l'Essai au Jeu, quel que soit le verdict ; refusé, avec sa raison, tant qu'un objet fabriqué n'est pas décidé ou quand aucun n'est gardé | E-04, E-06, E-07 | Claude : la maquette (« récupère-les quand même si ça te va ») |
| R7 | L'essai accepté vaut pour les objets gardés à ce moment : revenir sur une décision ramène le projet à la Validation, puis à l'Essai, jamais directement au Jeu ; de même quand un objet est ajouté ou recoché à l'écran Objets | E-05, `tests/api/test_essai.py` | Claude : sinon le pack contiendrait des objets jamais vus ensemble |
| R8 | Les réponses aux deux questions guident (une suggestion, un lien) ; elles ne bloquent rien et ne sont pas enregistrées | `web/src/pages/Lots/Essai.test.tsx` | Claude : la maquette ; l'acceptation est le seul geste qui compte |
| R9 | Un mot, un sens : « Essai » ne désigne que l'étape. Un passage d'un objet par la fabrication se compte « fabrication n° 2 » (« Refaire (fabrication n° 2) », « 30 crédits · 2 fabrications ») ; une tâche relancée après une erreur fait une « nouvelle tentative » | F-04, `web/src/pages/Lots/Generation.test.tsx`, `web/src/pages/Lots/Validation.test.tsx`, `tests/api/test_file_couts.py` | Claude : « Fabrication » est déjà le mot du passage par Meshy ou le générateur puis Blender ; « tentative » est déjà le mot d'une tâche relancée. Dans le code, la table `essais` garde son nom |
| R10 | L'écran Essai ne coûte rien : aucun crédit, aucun appel à un service extérieur | `tests/api/test_essai.py` | Claude : il ne lit que des fichiers déjà fabriqués |
| R11 | La raison « Même palette » : l'app mesure les couleurs de la surface de chaque objet gardé (son niveau le plus fin, pondérées par la surface) et les compare à la palette du style. Un objet dont trop de surface est loin de toute couleur de la palette fait passer le verdict à « À regarder avant de récupérer », en le nommant avec sa couleur. L'écart toléré et la part tolérée viennent du style ; un style qui ne les a pas ne fait pas vérifier les couleurs, et rien ne s'affiche à leur sujet | E-08, E-09, E-10, `tests/api/test_palette.py`, `tests/api/test_essai.py` | 5 déc. 2026 · Nohé : maintenant, avant le pack. Les seuils : Claude |
| R12 | « Assez léger » dit que chaque objet est dans son propre budget de triangles ; il n'y a pas de budget pour toute la scène | E-02 | 5 déc. 2026 · Nohé |

## États

Le projet, du point de vue de l'Essai (`etape_du_lot`, colonne `essai_fait`) :

- **À l'Essai** (étape 5) : tous ses objets fabriqués sont décidés, l'essai n'est pas accepté. Sorties : « Récupérer
  pour mon jeu » (vers Jeu, s'il y a au moins un objet gardé) ; revenir sur une décision (vers Validation).
- **Au Jeu** (étape 6) : l'essai est accepté. Sortie vers Terminé avec le pack (pièce suivante) ; revenir sur une
  décision efface l'acceptation (vers Validation, puis de nouveau l'Essai).
- Un projet dont tous les objets sont jetés reste à l'Essai, sans scène : sa sortie est la Validation.

## Cas

- Normal : projet « Camp romain », un objet gardé, « Caisse » (0,60 × 0,40 × 0,40 m, posée au sol, dans son budget).
  La scène montre la caisse et le personnage ; verdict « Ça tient bien ensemble », raisons « Proportions réalistes :
  caisse 0,40 m, personnage 1,75 m », « Rien ne flotte et rien ne se chevauche », « Assez léger : 1 820 triangles pour
  1 objet, chacun dans son budget ». « Récupérer pour mon jeu » : le projet passe à l'étape Jeu. (E-01, E-02)
- Variante : deux objets gardés et un jeté : la scène en montre deux, le jeté n'y est pas. (E-01)
- Variante : la caisse est couleur pierre, une couleur du style : le verdict ajoute « Même palette : pierre, tirée du
  style Rome antique stylisée ». (E-08)
- Variante : la caisse est peinte en bleu : verdict « À regarder avant de récupérer », raison « Caisse sort de la
  palette du style : 100 % de sa surface en bleu » ; avec un écart toléré de 50 dans le style, elle compte pour le
  fer. (E-09, E-10)
- Variante : un objet gardé flotte à 3 cm : verdict « À regarder avant de récupérer », raison « Caisse flotte à 3,0
  cm au-dessus du sol » ; « Récupérer pour mon jeu » marche quand même. (E-03, E-04)
- Variante : essai accepté, puis « Revenir dessus » sur un objet à la Validation, puis le garder de nouveau : le
  projet est à l'Essai, pas au Jeu. (E-05)
- Erreur : tous les objets jetés : aucune scène, « Récupérer pour mon jeu » refusé, « Aucun objet gardé : rien à
  essayer ni à récupérer ». (E-06)
- Erreur : un objet encore à valider : accepter l'essai est refusé, « Décide d'abord chaque objet à la Validation ».
  (E-07)
- Erreur : le fichier 3D d'un objet gardé a disparu : il manque à la scène (« Absent de la scène : Amphore (fichier
  3D illisible). »), le verdict le nomme (« Fichier 3D illisible : Amphore ») ; « Récupérer pour mon jeu » marche
  quand même. (`tests/api/test_essai.py`, `web/src/pages/Lots/Essai.test.tsx`)

## Dehors

| Appel | Ce qu'il reçoit et lit vraiment | Coût | Durée | Quand ça échoue |
|---|---|---|---|---|
| Le navigateur (WebGL, three.js 0.186, déjà utilisé par la Validation) | Le .glb de chaque objet gardé, servi par l'app, comme à la Validation | Rien | Le chargement des fichiers, une seconde ou deux par objet en local | Pas de WebGL : la 3D est remplacée par une phrase, le reste de l'écran marche |

## Pièges

- Le .glb de l'app contient les trois niveaux de détail et la collision (`_LOD0`, `_LOD1`, `_LOD2`, `_COL`) ; la
  maquette charge un fichier qui n'a que le niveau le plus fin. Montrer tout le fichier superpose quatre maillages.
  L'afficheur de la Validation (`web/src/components/afficheur3d/afficheur.ts`) sait déjà n'en montrer qu'un : réutiliser
  son chargement et son personnage, ne pas recopier ceux de la maquette.
- Deux repères : le serveur mesure dans celui de Blender (Z en haut, face avant vers -Y, `mesurer`), le navigateur
  dans celui du glTF (Y en haut). La hauteur est Z d'un côté, Y de l'autre.
- Les objets dont le point d'ancrage est la poignée (armes, outils) ne sont pas centrés sur leur pied : ranger les
  objets d'après leur boîte réelle dans la scène, pas d'après leurs dimensions prévues.
- `etape_du_lot` compte un objet jeté comme décidé : un projet dont tout est jeté arrive à l'Essai sans rien à montrer.
- `essai_fait` n'était jamais remis à zéro : « Revenir dessus » après l'acceptation faisait sauter le projet au Jeu.
  `lots.synchroniser_etat` le remet à zéro (avec `jeu_fait`) dès qu'un objet fabriqué n'est plus décidé, et
  `lots.retenir_objet` quand un objet est recoché ou retiré (R7, E-05).
- La maquette propose « Changer les looks » (vers le Look) quand l'ambiance déplaît ; un objet gardé ne change de look
  qu'après « Revenir dessus » à la Validation. Le bouton garde son texte et mène à la Validation.
- Nohé a dit le 28 oct. 2026 « zéro compromis » : rien n'est retiré de la maquette sans son accord (`A-TRANCHER.md`).
  Une raison du verdict que l'app ne sait pas mesurer ne s'affiche pas (pas de fausses données). Le « budget de la
  scène : 50 000 » de la maquette est retiré avec son accord du 5 déc. 2026 (R12).
- Dans un .glb, le facteur de couleur de base d'un matériau est en valeurs linéaires, une texture de couleur en sRGB :
  comparer le facteur tel quel à la palette (sRGB) fausse tout. Passé en sRGB, celui des modèles de la maquette donne
  exactement « terre cuite » (amphore) et « bois » (caisse), les couleurs que la maquette annonce
  (`api/services/palette.py`).
- Un style écrit avant les tolérances de couleur (`palette_delta_e`, `palette_hors_pct`) ne fait pas vérifier les
  couleurs ; un style créé d'après lui les reçoit (`TOLERANCES_PAR_DEFAUT`, `api/services/styles.py`).
- Le mot « essai » au sens d'une fabrication était à l'écran Fabrication, à la Validation, dans la source d'un objet
  (`api/services/validation.py`) et dans le message d'une tâche relancée (`api/services/taches.py`). Un nouveau texte
  qui compte les passages d'un objet dit « fabrication n° », jamais « essai » (R9).
- Les tests de l'interface n'ont pas de WebGL : la scène se double comme `creerAfficheur` dans
  `web/src/pages/Lots/Validation.test.tsx`. Le bout en bout tourne avec la 3D logicielle de Chromium, lente : un
  objet suffit.

## Par où commencer

- Toute la route pour un projet d'un objet gardé : le verdict d'ensemble servi par l'API, l'écran avec la scène (deux
  vues, trois lumières, le personnage, la sélection), les deux questions, « Récupérer pour mon jeu » qui fait passer le
  projet au Jeu, et le retour à l'Essai après « Revenir dessus ». Avec le changement de mot (R9). Cas couverts : tous
  ceux ci-dessus. Puis la raison « Même palette » (R11), demandée par Nohé avant le pack.

## Pas vérifié

- Le rendu de la scène avec de vrais objets sortis de Blender (ici, les doublures du banc fabriquent des boîtes).
- Des objets très différents de taille dans la même scène (une arche de 4 m et une lampe de 6 cm) : les deux vues
  doivent cadrer l'ensemble, à regarder en vrai.
- Le confort sur téléphone (390 px) d'une scène de 3D avec ses deux rangées de boutons.
- Les seuils de couleur (écart 25, part hors palette 25 %) sur de vrais objets texturés par Meshy : l'ombre et l'usure
  peintes dans la texture éloignent des couleurs de la palette. À régler dans le style si le verdict se trompe.
