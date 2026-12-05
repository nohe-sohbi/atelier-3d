# Atelier 3D : le produit

Ce que l'app est, où elle va, et ce que l'utilisateur y fait. Comment elle est construite : ARCHITECTURE.md. Le cahier
des charges (docs/cahier-des-charges/) garde l'historique et le détail des règles d'asset ; cette page dit ce qui est
vrai aujourd'hui, et `make memoire` la vérifie contre le code.

## La vision

- Pour qui : Nohé, qui fabrique seul une bibliothèque personnelle d'assets 3D de jeu, d'une qualité proche du fait
  main, réutilisable dans ses projets et partagée publiquement. Pas d'objectif commercial : la qualité prime sur le
  volume.
- Le principe : l'IA sculpte, le code finit, l'humain tranche.
- Le chemin : Créer (un besoin) → Objets → Look → Fabrication → Validation → Essai → Jeu, puis la bibliothèque et la
  publication.
- Ce qu'elle ne fait pas en v1 : personnages et créatures, animation, organique réaliste vu de près, vente.
- Le produit fini (cahier des charges du 9 oct. 2026) : 20 assets romains publiés, tous conformes aux règles d'asset,
  15 minutes de temps humain au plus par asset validé, une bibliothèque homogène vérifiée sur une planche d'ensemble.

Validée par Nohé le 4 déc. 2026.

## L'objectif

- But : un objet de bout en bout. Je décris un projet, je garde un objet, je l'essaie dans la scène (Essai), puis je
  télécharge le pack .zip pour mon jeu (Jeu). Services simulés, sans dépenser ; le lien de partage attend la connexion.
- Pour le : pas de date donnée.
- Fini quand : depuis un besoin, je garde un objet en Validation, je le vois dans la scène d'essai (vue d'ensemble,
  vue du joueur, jour, soir, intérieur), je l'accepte, puis je télécharge un .zip qui contient son fichier maître (3
  niveaux de détail et la collision).
- Rythme : je regarde une fois par jour.

## Les mots

| Mot | Ce que c'est | Règle | Dans le code |
|---|---|---|---|
| Projet | Un besoin, dans un style, et les objets à fabriquer pour lui | Son étape est celle de son objet le moins avancé (IN-01) | `lots`, `etape_du_lot` |
| Objet | Une chose à fabriquer pour le projet | Décoché, il est retiré du projet et n'est pas fabriqué | `objets`, `retire` |
| Voie | Comment un objet est fabriqué : par script, par IA, mixte, importé (CC0), réutilisé, hors périmètre, ou « à créer » quand aucun script ne sait le faire | Un objet coché « à créer » bloque la liste (IN-02) | `voie`, `VOIES_SANS_FABRICATION` |
| Look | Les images (IA) ou les versions (script) proposées pour un objet ; on en choisit une avant de fabriquer | Un objet sans look choisi n'est pas fabriqué (IN-03) | `references`, `reference_id` |
| Fabrication | Le passage d'un objet par Meshy (voie IA) ou par son générateur (voie script), puis par Blender : finition, contrôles, rendus | Un contrôle bloquant qui échoue arrête l'objet avant la Validation ; fait par IA, l'objet est recommandé à Meshy, 3 fois au plus | `fabrication`, `fabrication_ia` |
| Contrôles | Les 12 vérifications automatiques de l'objet fini : taille, budget, pièces, fichier glTF… | Les seuils viennent du style, jamais du code (IN-04) | `pipeline/validate.py` |
| Validation | La décision humaine sur chaque objet fabriqué : garder, jeter, refaire, corriger, ou annuler une décision | Corriger ne vaut que pour un objet fait par IA | `decider` |
| Essai | L'étape où l'on regarde ses objets gardés ensemble, dans une scène, avant de les accepter | Le mot ne désigne que l'étape : un passage d'un objet par la fabrication se compte « fabrication n° 2 » (table `essais` dans le code), une tâche relancée fait une « nouvelle tentative » (F-04) | `essai_fait` |
| Jeu | L'étape où l'on récupère le pack pour son jeu | Un fichier maître par objet ; « Je ne sais pas encore » donne le fichier maître | `jeu_fait` |
| Style | La direction artistique d'un projet : palette, matériaux, budgets, tolérances | La seule source de ces valeurs (IN-04) | `style.yaml`, `style_yaml` |
| Crédits | La monnaie de Meshy | 3 par image, 30 par objet 3D ; rien pour un objet fait par script (IN-05) | `CREDITS_IMAGE`, `CREDITS_3D` |
| Tâche | Un travail long (plus d'une seconde), exécuté par le worker | Relancée après un échec, sauf échec définitif (outil absent, crédits insuffisants) | `taches`, `TacheDefinitive` |

### Mots retirés

- « Lot », remplacé par « Projet » (28 oct. 2026).
- « Brief », remplacé par « Objets » (28 oct. 2026).
- « Référence », remplacé par « Look » (28 oct. 2026).
- « Génération », remplacé par « Fabrication » (28 oct. 2026).
- « Revue », remplacé par « Validation » (28 oct. 2026).

## Les parcours

### P1 · Fabriquer un objet pour son jeu

- But : partir d'un besoin et finir avec un objet gardé, prêt à essayer puis à récupérer pour son jeu.

| Cas d'usage | Ce qui doit rester vrai | Phrases |
|---|---|---|
| Ouvrir l'app | Elle dit si sa base se lit et si Blender est trouvé | D-01 |
| Décrire un besoin | Claude propose la liste d'objets ; ce qui vient d'un service simulé est marqué « simulé » | O-01 |
| Valider la liste d'objets | Refusée tant qu'un objet coché est « à créer », avec le nom de ces objets | O-02 |
| Choisir le look d'un objet fait par IA | 4 images par Meshy, 3 crédits l'image | L-01 |
| Choisir le look d'un objet fait par script | 4 versions dessinées par Blender, sans crédit | L-02 |
| Lancer la fabrication | Refusée sans aucune image choisie ; au lancement, les objets sans image sont retirés | L-03, L-04 |
| Fabriquer un objet par IA | Meshy (30 crédits) puis Blender : import, finition, contrôles, rendus | F-01 |
| Fabriquer un objet par script | Le générateur puis Blender, sans crédit | F-02 |
| Reprendre après un échec | Contrôles ratés : un nouvel objet chez Meshy (30 crédits), 3 fois au plus, puis l'objet reste en échec ; « Refaire » après une panne de Blender reprend l'objet déjà reçu, sans crédit, tant que l'image choisie n'a pas changé | F-03 à F-08 |
| Garder ou jeter | Tous les objets décidés, le projet passe à l'Essai ; annuler une décision le ramène à la Validation | V-01 |
| Corriger un objet fait par IA | Retour au Look avec 4 nouvelles images (12 crédits) dessinées d'après tes remarques ; le projet entier revient au Look | V-02, V-03 |
| Essayer ses objets ensemble | Les objets gardés dans une scène, avec un personnage de 1,75 m, deux vues et trois lumières ; un verdict tiré des mesures : taille, pose au sol, triangles, couleurs face à la palette du style (`fiches/essai.md`) | E-01, E-02, E-03, E-08, E-09, E-10 |
| Accepter l'essai | « Récupérer pour mon jeu » fait passer le projet au Jeu, quel que soit le verdict ; refusé tant qu'un objet reste à valider ou quand aucun n'est gardé ; revenir ensuite sur une décision ramène le projet à l'Essai | E-04 à E-07 |

## Les règles

| ID | Règle | Prouvée par | Décision |
|---|---|---|---|
| IN-01 | Un projet est à l'étape de son objet fabriqué le moins avancé ; les objets retirés, réutilisés ou hors périmètre ne comptent pas. Tous décidés : Essai, puis Jeu, puis terminé | V-01, V-03, E-04, E-05 | Cahier des charges, correction 6 |
| IN-02 | Une liste d'objets ne se valide pas tant qu'un objet coché n'a aucun moyen d'être fabriqué | O-02 | |
| IN-03 | Rien n'est fabriqué sans look choisi | L-03, L-04 | |
| IN-04 | Couleurs, matériaux, budgets et tolérances viennent du style du projet, jamais du code | | CLAUDE.md |
| IN-05 | Meshy coûte 3 crédits l'image et 30 l'objet 3D ; un objet fait par script ne coûte rien ; un objet déjà reçu n'est jamais payé deux fois | L-01, L-02, F-01, F-02, F-04, F-07 | Cahier des charges ; Nohé, 4 déc. 2026 |
| IN-06 | Meshy, l'API Claude, ComfyUI et itch.io sont simulés par défaut ; ce qui vient d'un simulé est marqué « simulé » | O-01 | CLAUDE.md |
| IN-07 | Mêmes paramètres, même résultat : un objet fait par script se refait à l'identique | | Cahier des charges |

## Les décisions en vigueur

| Date | Décision | Garde-fou |
|---|---|---|
| 9 oct. 2026 | Relance automatique après des contrôles ratés sur un objet fait par IA : un nouvel objet chez Meshy, 3 au plus (cahier des charges) | F-03, F-05 |
| 28 oct. 2026 | Le parcours d'un projet a 6 étapes : Objets, Look, Fabrication, Validation, Essai, Jeu | O-01, V-01 |
| 28 oct. 2026 | Pack : un fichier maître par objet (3 niveaux de détail et la collision) ; exports dédiés par moteur ; « Je ne sais pas encore », le choix par défaut, donne le fichier maître | vigilance humaine, jusqu'à l'écran Jeu |
| 28 oct. 2026 | Plafond Claude atteint : l'action est refusée avec sa raison, jamais de bascule silencieuse en simulé | `tests/api/test_file_couts.py` |
| 28 oct. 2026 | L'app sera en ligne avec connexion ; les liens de partage sont publics, impossibles à deviner et expirants | vigilance humaine |
| 28 oct. 2026 | Licence de publication : CC0 par défaut | vigilance humaine |
| 3 déc. 2026 | L'objectif passe avant la connexion : le pack se télécharge depuis l'app ; seul le lien de partage attend la connexion et la mise en ligne | vigilance humaine |
| 3 déc. 2026 | La mémoire du projet vit à la racine (PRODUIT.md, ARCHITECTURE.md) ; docs/ reste en lecture seule | `scripts/memoire.py` |
| 4 déc. 2026 | « Refaire » après une panne de Blender réutilise l'objet déjà reçu de Meshy : aucun crédit dépensé (Nohé) | F-04, F-06, F-07 |
| 4 déc. 2026 | Les 3 relances automatiques se comptent depuis le dernier lancement à la main (« Lancer », « Refaire », une autre image) : décidé pour Nohé, confirmé par sa fusion | F-08 |
| 5 déc. 2026 | « Récupérer pour mon jeu » accepte l'essai même quand le verdict invite à regarder : la décision est à l'utilisateur (décidé pour Nohé, confirmé par sa fusion) | E-04 |
| 5 déc. 2026 | L'essai accepté vaut pour les objets gardés à ce moment : revenir sur une décision le fait refaire avant le Jeu (décidé pour Nohé, confirmé par sa fusion) | E-05 |
| 5 déc. 2026 | « Essai » ne désigne que l'étape ; une fabrication d'un objet se compte « fabrication n° 2 » (décidé pour Nohé, confirmé par sa fusion) | F-04 |
| 5 déc. 2026 | « Assez léger » vérifie chaque objet dans son propre budget de triangles ; pas de budget pour toute la scène d'essai (Nohé) | E-02 |
| 5 déc. 2026 | Le verdict de l'Essai vérifie les couleurs des objets gardés contre la palette du style, avant le pack (Nohé) ; l'écart et la part tolérés viennent du style (décidé pour Nohé, confirmé par sa fusion) | E-08, E-09, E-10 |

## Les chantiers

**Suivant**, dans l'ordre :

- Essai : l'objet gardé s'essaie dans la scène d'essai de la maquette (vue d'ensemble, vue du joueur, jour, soir,
  intérieur), avec un verdict, des questions et « Récupérer pour mon jeu ». Séparer d'abord les deux sens du mot
  « essai ».
- Jeu : le contenu du pack, le choix du logiciel (fichier maître par objet ; exports dédiés par moteur ; « Je ne sais
  pas encore » donne le fichier maître), une vérification finale, puis le .zip fabriqué par le serveur et téléchargé.
- Les messages de l'app disent encore « lot », « brief » et « revue » (par exemple « valide d'abord le brief ») : les
  dire avec les mots du jour.
- Après une panne de Blender par délai dépassé, abandonnée par la file, l'écran Fabrication affiche encore
  « Finition en cours » alors que la tâche a échoué : la fabrication doit passer en échec.

**À décider** : rien pour l'instant.

**Proposé** :

- Lien de partage privé du pack, après la connexion et la mise en ligne.
- Publication sur itch.io.
- Objets mixtes et importés (CC0) : lancés, ils restent à la Fabrication sans qu'aucun travail ne parte.
