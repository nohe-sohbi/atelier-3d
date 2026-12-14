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

- But : « un truc ultra mature », sans incohérence ni manque (Nohé, 7 déc. 2026) : la refonte « maturité »
  (`fiches/refonte-maturite.md`), en 7 jalons ; le pack .zip, l'objectif précédent, en est le premier.
  Services simulés, sans dépenser ; le lien de partage attend la connexion.
- Pour le : pas de date donnée.
- Fini quand : je fais un projet de bout en bout, sur ordinateur puis sur mon téléphone, sans un mot retiré ni une page
  « Arrive à l'étape N » ; je télécharge le pack pour Godot et le projet passe « Terminé » ; une panne me dit quoi
  faire et se répare d'un geste ; un objet gardé est dans la Bibliothèque et se reprend dans un autre projet.
- Rythme : je regarde une fois par jour.

## Les mots

| Mot | Ce que c'est | Règle | Dans le code |
|---|---|---|---|
| Projet | Un besoin, dans un style, et les objets à fabriquer pour lui | Son étape est celle de son objet le moins avancé (IN-01) | `lots`, `etape_du_lot` |
| Objet | Une chose à fabriquer pour le projet | Décoché, il est retiré du projet et n'est pas fabriqué | `objets`, `retire` |
| Voie | Comment un objet est fabriqué : par script, par IA, réutilisé, hors périmètre, ou « à créer » quand aucun script ne sait le faire ; « mixte » et « importé (CC0) » ne sont plus proposés tant que l'app ne sait pas les fabriquer | Un objet coché « à créer » bloque la liste (IN-02) ; un objet en échec ou jeté peut changer de voie, au prix affiché | `voie`, `VOIES_SANS_FABRICATION` |
| Look | Les images (IA) ou les versions (script) proposées pour un objet ; on en choisit une avant de fabriquer | Un objet sans look choisi n'est pas fabriqué (IN-03) | `references`, `reference_id` |
| Fabrication | Le passage d'un objet par Meshy (voie IA) ou par son générateur (voie script), puis par Blender : finition, contrôles, rendus | Un contrôle bloquant qui échoue arrête l'objet avant la Validation ; fait par IA, l'objet est recommandé à Meshy, 3 fois au plus | `fabrication`, `fabrication_ia` |
| Contrôles | Les 12 vérifications automatiques de l'objet fini : taille, budget, pièces, fichier glTF… | Les seuils viennent du style, jamais du code (IN-04) | `pipeline/validate.py` |
| Validation | La décision humaine sur chaque objet fabriqué : garder, jeter, refaire, corriger, ou annuler une décision | Corriger ne vaut que pour un objet fait par IA | `decider` |
| Essai | L'étape où l'on regarde ses objets gardés ensemble, dans une scène, avant de les accepter | Le mot ne désigne que l'étape : un passage d'un objet par la fabrication se compte « fabrication n° 2 » (table `essais` dans le code), un travail relancé fait une « nouvelle tentative » (F-04) | `essai_fait` |
| Jeu | L'étape où l'on récupère le pack pour son jeu | Un fichier maître par objet ; « Je ne sais pas encore » donne le fichier maître | `jeu_fait` |
| Style | La direction artistique d'un projet : palette, matériaux, budgets, tolérances | La seule source de ces valeurs (IN-04) | `style.yaml`, `style_yaml` |
| Crédits | La monnaie de Meshy | 3 par image, 30 par objet 3D ; rien pour un objet fait par script (IN-05) | `CREDITS_IMAGE`, `CREDITS_3D` |
| Travail | Un travail long (plus d'une seconde), exécuté par le worker ; l'écran dit « travail », « travaux », jamais « tâche », le mot du code | Relancé après un échec, sauf échec définitif (outil absent, crédits insuffisants) ; son journal dit le travail puis ce qui lui arrive (« Images du look (Meshy) : impossible ») | `taches`, `TacheDefinitive` |

### Mots retirés

- « Lot », remplacé par « Projet » (28 oct. 2026).
- « Brief », remplacé par « Objets » (28 oct. 2026).
- « Référence », remplacé par « Look » (28 oct. 2026).
- « Génération », remplacé par « Fabrication » (28 oct. 2026).
- « Revue », remplacé par « Validation » (28 oct. 2026).
- « Tâche », remplacé par « Travail » (14 déc. 2026).

## Les parcours

```mermaid
flowchart LR
  P1[Fabriquer un objet pour son jeu]
  P2[Régler l'app]
```

### P1 · Fabriquer un objet pour son jeu

- But : partir d'un besoin et finir avec un objet gardé, prêt à essayer puis à récupérer pour son jeu.
- Touche : `api/routes`, `api/services`, `api/adapters`, `api/migrations`, `api/db.py`, `worker`, `pipeline`, `generators`, `web`
- Dehors : Meshy, l'API Claude ; sur la machine, Blender et glTF-Validator

| Cas d'usage | Ce qui doit rester vrai | Phrases |
|---|---|---|
| Ouvrir l'app | Elle dit si sa base se lit et si Blender est trouvé | D-01 |
| Décrire un besoin | Claude propose la liste d'objets ; ce qui vient d'un service simulé est marqué « simulé » ; les objets jetés avec un motif dans ce style partent avec la demande ; tant que Claude n'a pas répondu, l'étape Objets dit « Claude écrit ta liste… » et le projet porte le début de la demande pour nom, puis le nom proposé ; aucun objet proposé n'est « Mixte » ni « CC0 » : chacun arrive avec sa façon et son prix, « Par script · gratuit » quand un script existe pour son type, sinon « Par IA · 42 crédits » | O-01, O-03, O-04, O-05 |
| Valider la liste d'objets | Refusée tant qu'un objet coché est « à créer », avec le nom de ces objets ; « Choisir les looks » dit son prix avant le clic, donné par l'API (« · 24 crédits » pour 2 objets faits par IA, 12 chacun, « · gratuit » pour un projet fait tout par script) ; une fois les looks demandés, l'étape Objets dit « Looks déjà demandés · Les voir », et « Choisir les looks » ne revient que pour ce qui reste à demander, avec son prix | O-02, O-08, O-09 |
| Choisir le look d'un objet fait par IA | 4 images par Meshy, 3 crédits l'image ; en simulé, le Look dit « Rien n'est payé : le compteur simulé baisse comme en réel » ; deux « 4 autres » envoyés ensemble (deux onglets) ne commandent qu'une série, et les deux répondent sans erreur ; une image que Meshy rate n'est jamais recommandée sans clic : la série attend « Réessayer », qui dit ce qu'il commande (« Réessayer · 3 crédits ») | L-01, L-05, L-07 ; la série ratée, `tests/api/test_references.py` |
| Choisir le look d'un objet fait par script | 4 versions dessinées par Blender, sans crédit | L-02 |
| Lancer la fabrication | Refusée sans aucune image choisie ; au lancement, les objets sans image sont retirés ; le bouton dit son prix (« Lancer la fabrication 3D · 60 crédits », 30 par objet dont le lancement commandera un objet à Meshy, « · gratuit » sinon), et le clic qui le porte est refusé s'il a changé (« Le prix a changé »), rien ne part ; envoyé deux fois en même temps, il fabrique chaque objet une fois, sans erreur ; une fois tout lancé, il répond « Déjà lancé » sans rien commander | L-03, L-04, L-08, L-09 |
| Fabriquer un objet par IA | Meshy (30 crédits) puis Blender : import, finition, contrôles, rendus | F-01 |
| Fabriquer un objet par script | Le générateur puis Blender, sans crédit | F-02 |
| Suivre la fabrication | La carte de chaque objet dit où il en est (« Meshy », « Script », « Import », « Finition », « Contrôles », « Rendus ») et depuis quand ; la tuile « Crédits » compare la dépense à une prévision qui suit chaque commande : jamais plus dépensé que prévu ; dès qu'un objet attend, une notification par projet (« 1 objet à valider · Port de pêche ») ouvre la Validation, mise à jour à chaque objet prêt de plus, et qui suit aussi un objet décidé, décoché ou retiré : on peut fermer l'app ; un travail qui reprend une commande déjà payée ne gonfle pas la prévision | F-16, F-17, F-18 ; l'étape « Contrôles », `tests/api/test_etapes_fabrication.py` |
| Voir ce qui a échoué | Un objet dont la dernière fabrication a échoué, sans travail en cours, est « En échec » partout (sa carte, la tuile « En échec », l'en-tête du projet, Projets), jamais « en cours » ; son motif dit en une phrase française ce qui ne va pas et quoi faire ; la Fabrication commence par « 1 objet a échoué : il t'attend » ; une notification « <objet> (<projet>) a échoué » mène où l'on répare ; un script qui échoue dit « Le script n'a pas pu construire l'objet · Choisir une autre version », une panne de Blender dit où elle est arrivée (« pendant l'import », « pendant la construction ») ; quand l'objet repart, ses notifications d'échec passent en lues | F-05, F-09, F-10, F-11, F-13, F-15, F-19, F-23 ; les notifications lues, `tests/api/test_echecs.py` |
| Reprendre après un échec | Contrôles ratés : un nouvel objet chez Meshy (30 crédits), 3 fois au plus, puis l'objet est « En échec » ; « Refaire » et « Choisir une autre image » disent leur prix ; « Refaire » après une panne de Blender reprend l'objet déjà reçu, gratuit, tant que l'image choisie n'a pas changé ; un fichier reçu abîmé ne se reprend jamais, et « abîmé » se décide sur le fichier lui-même, pas sur le message de Blender ; une commande passée à Meshy et pas encore livrée est reprise, jamais repayée ; une fabrication ne repart que depuis la carte de son objet, au prix affiché : son travail échoué n'a pas « Relancer », et une fabrication remplacée ne se relance plus ; sous ses boutons, la carte prévient de ce que l'app peut commander seule ensuite (« 30 crédits, 3 fois au plus ») ; un script qui échoue propose « Choisir une autre version · gratuit », pas « Refaire » ; le prix affiché engage le clic : un bouton resté à l'écran dont le prix a changé est refusé (« Le prix a changé »), rien ne part ; une commande que Meshy dit ratée n'est jamais repassée par l'app d'elle-même ; deux « Refaire · 30 crédits » envoyés en même temps ne commandent qu'un objet, et aucun ne tombe en erreur | F-03 à F-08, F-11, F-12, F-19, F-20, F-22, F-23, F-25, F-28 ; la commande reprise, la commande ratée et la fabrication arrêtée à la main, les tests de l'API |
| Garder ou jeter | Tous les objets décidés, le projet passe à l'Essai ; annuler une décision le ramène à la Validation ; un objet jeté montre son motif (« Jeté · Proportions ») ; sans aucun objet gardé, « Revenir dessus » ou « Archiver ce projet », et rien n'invite à essayer ; la Validation ne montre que les objets qui ont au moins une fabrication ; un objet dont la liste n'est pas validée compte « encore à l'étape Objets » ; un objet déjà décidé ailleurs (un autre onglet) : « Garder » répond « Déjà gardé à 10 h 12 » avec l'objet relu, « Jeter » est refusé avec la décision prise et son heure, et l'écran se relit | V-01, V-05, V-08, V-12 ; les objets montrés et ce qui reste, `tests/api/test_validation.py` |
| Lire le verdict d'un objet | Le verdict et l'onglet « Vérifications » disent le même compte ; la taille, la pose au sol et le centrage sont des lignes de l'onglet, comptées une fois ; en simulé, la source de l'objet le dit : « Fabrication n° 1 · par Meshy (simulé), d'après ton look » ; son coût est tout ce qu'il a coûté, images du Look et toutes ses fabrications | V-07, V-10 ; le coût, `tests/api/test_validation.py` |
| Corriger un objet fait par IA | Retour au Look avec 4 nouvelles images (12 crédits) dessinées d'après tes remarques ; le projet entier revient au Look | V-02, V-03 |
| Essayer ses objets ensemble | Les objets gardés dans une scène, avec un personnage de 1,75 m, deux vues et trois lumières ; chaque objet à sa taille prévue, 40 cm entre deux voisins ; un verdict tiré des mesures : taille, pose au sol, chevauchements, triangles, couleurs face à la palette du style (`fiches/essai.md`) | E-01, E-02, E-03, E-08, E-09, E-10, E-12 |
| Accepter l'essai | « Récupérer pour mon jeu » fait passer le projet au Jeu, quel que soit le verdict ; tant qu'un objet n'est pas décidé, l'Essai dit le compte de la Validation avec « Aller à la Validation », où un objet dont la liste n'est pas validée compte « encore à l'étape Objets » ; refusé quand aucun n'est gardé ; accepté, l'Essai dit « Essai accepté le 9 déc. » et mène au Jeu ; revenir ensuite sur une décision ramène le projet à l'Essai | E-04 à E-07, E-11 ; « encore à l'étape Objets », `tests/api/test_validation.py` |
| Récupérer son pack | « Pour quel logiciel ? » : « Je ne sais pas encore » donne le fichier maître (3 niveaux de détail et la collision), Godot, Unity et Unreal leurs fichiers ; la vérification finale ne coche que ce qu'elle a mesuré ; le .zip contient ce que l'écran annonce | J-01 à J-08, J-11, J-14, J-15 |
| Finir son projet | « Terminé » quand le pack est téléchargé ; revenir ensuite sur un objet se confirme et refait passer par l'Essai et le Jeu | J-09, J-10, V-04 |
| Lire l'avis de l'IA | D'après les 5 vues : ce qui va, ce qui cloche, s'il vaut mieux garder ; « simulé » et gratuit en simulé ; en réel, dans le plafond Claude, prix affiché avant | V-09 ; en réel, les tests de l'API |
| Retirer un objet en échec | « Retirer du projet », gratuit et confirmé : le projet avance sans lui ; l'objet reste visible « Retiré », avec « Remettre dans le projet » ; retiré, il ne bouge plus tant qu'il n'est pas remis (ni refait, ni renvoyé au Look, ni pris par « Lancer la fabrication »), et le remettre ne commande rien ; retirer le dernier objet se dit avant (« C'est le dernier objet du projet ») et laisse le projet à la Fabrication ; décocher un objet lancé à l'étape Objets, c'est le retirer : aucun travail ne part pour lui, son travail en attente est annulé, son travail en cours arrêté ; dans un projet dont l'essai est accepté, le retirer comme le remettre demande d'abord « L'essai accepté sera à refaire. » | F-14, F-21, F-26, F-27, P-04 ; l'objet qui attendait sans travail (lancé « mixte » ou « CC0 » avant le jalon 2), « En échec » lui aussi : les tests de l'API |
| Voir ce qui attend dans Projets | La ligne d'un projet dit ce qui l'attend, d'après ses objets, dans cet ordre : « 1 objet en échec » (« Réparer »), « 2 objets à valider » (« Valider »), « 1 look à choisir » (« Choisir »), « Pack à télécharger » (« Récupérer ») ; « En fabrication » (« Suivre ») seulement quand l'app travaille ; « À toi de jouer » montre tout projet qui attend un geste, et la pastille « Projets » du menu ne compte que ceux-là ; un projet dont tous les objets sont retirés dit « Tous ses objets sont retirés » (« Reprendre ») | P-01, P-02, P-03, P-04 |
| Changer de façon après un échec | Un objet en échec ou jeté repart par l'autre façon, au prix affiché et après confirmation : « Refaire par script · gratuit » quand un script existe pour lui, « Refaire par IA · 42 crédits » s'il était fait par script ; il repasse par le Look puis la Fabrication, le projet revient au Look avec lui, et son histoire garde ses fabrications précédentes ; refusé tant qu'un travail tourne pour lui ; le Look ne propose plus que les looks de sa nouvelle façon ; le bilan de la Validation propose l'autre façon sur la ligne d'un objet jeté | F-24, V-11 ; le refus pendant un travail, l'objet « mixte » ou « CC0 » déjà lancé et les looks de l'ancienne façon, `tests/api/test_facons.py` |
| Ajouter ou retirer un objet après le lancement | Un objet ajouté suit seul le Look et la Fabrication ; retirer un objet lancé dit d'abord ce qui est perdu ; rien n'est défait en silence | à prouver (`fiches/refonte-maturite.md`, jalon 4) |
| Changer un objet avant son lancement | Sa taille et sa façon d'être fabriqué se changent sur sa ligne, et son look suit | à prouver (`fiches/refonte-maturite.md`, jalon 4) |
| Archiver un projet sans objet gardé | « Archiver ce projet » le range sous « Archivés », hors de « À toi de jouer » et des autres filtres ; « Désarchiver » le remet à son étape ; refusé tant qu'un travail du projet tourne ou qu'il garde un objet | V-06 ; le refus quand un objet est gardé, les tests de l'API ; le reste de l'archivage à prouver (`fiches/refonte-maturite.md`, jalon 6) |
| Reprendre un objet de sa bibliothèque | Il n'est pas refabriqué ; il compte dans l'Essai, le pack et le « Terminé » du projet qui le reprend | J-12, J-13 ; le reste à prouver (`fiches/refonte-maturite.md`, jalon 5) |
| Nommer et retrouver un projet | Un projet créé depuis Créer porte le nom que Claude tire de sa demande (en simulé, ses premiers mots) ; un nom compte 120 caractères au plus et n'est jamais vide ; son style se lit « Rome antique stylisée · v1 », jamais par un code ; ses pages ont des adresses en /projets/… et les anciennes y mènent ; « Dupliquer le projet » fait une copie par clic, même quand le clic part deux fois, et la copie suivante se nomme « Taverne (copie 2) » | O-06, P-05, P-06, P-08 ; les adresses, F-13 et les phrases qui lisent un lien |
| Lire l'app dans ses mots | Rien de ce que l'app montre ou envoie ne dit un mot retiré ni un nom interne, hors du repli « Détails » d'un objet en échec ; un objet fait par IA ne parle pas de ses pièces ; les versions d'un objet fait par script se légendent en mots simples | M-01, O-07, L-06 |
| Reprendre un projet d'avant | Un projet commencé avant la refonte garde ses objets, ses décisions et ses crédits ; sa ligne dit ce qui l'attend ; un nom choisi au crayon reste tel quel, même s'il reprend le nom donné par le simulé ; un nom de la forme exacte du simulé (« Lot simulé 8ea4 », suivi ou non de « (copie) ») vient toujours de lui, même gardé après « Reproposer la liste », et laisse la place au début de la demande ; ses notifications et son journal se lisent avec les mots d'aujourd'hui, sans nom d'erreur, le nomment comme il se nomme aujourd'hui, une fois, quel que soit le nom du simulé qu'ils portaient (même d'avant un renommage au crayon), et mènent aux nouvelles adresses | P-07 ; chaque cas de la migration, `tests/api/test_migration_mots.py` |

### P2 · Régler l'app

- But : savoir d'un coup d'œil si les outils et les services marchent, et les remettre en route sans deviner.
- Touche : `api/routes/reglages.py`, `api/routes/worker.py`, `api/routes/menu.py`, `api/services/outils.py`, `api/services/derniers_tests.py`, `api/services/reprises.py`, `api/services/bandeaux.py`, `api/services/workers.py`, `api/adapters`, `worker`, `dev.py`, `web/src/pages/Reglages`, `api/routes/styles.py`, `api/services/styles.py`, `api/services/refus.py`, `api/main.py`, `web/src/pages/Styles`, `web/src/components/Champ.tsx`, `api/services/taches.py`, `web/src/components/Taches.tsx`
- Dehors : sur la machine, Blender et glTF-Validator ; Meshy, l'API Claude, ComfyUI et itch.io pour leur test de connexion

| Cas d'usage | Ce qui doit rester vrai | Phrases |
|---|---|---|
| Tester un outil | « Tester » essaie ce qui est tapé, même pas encore enregistré, sans l'enregistrer ; un chemin qui n'existe pas répond « Introuvable à cet endroit » | R-01 |
| Lire l'état d'un outil | La pastille dit l'état de la valeur enregistrée : jamais de vert sans un test réussi de cette valeur ; enregistrer un chemin le teste aussitôt ; changer le champ la remet à « Non testé » ; chaque outil montre son dernier test, daté (« Trouvé · testé à 9 h 12 ») ; Blender et le vérificateur de fichiers sont testés par l'app d'elle-même, un service seulement sur un clic | R-02, R-03 ; « Non testé » et le dernier test d'un service, les tests de l'interface et de l'API |
| Reprendre le chemin trouvé par l'app | Chemin de Blender faux ou vide : la carte propose « Utiliser » avec le chemin où l'app a trouvé Blender ; un clic l'enregistre et le teste | les tests de l'API et de l'interface |
| Relancer ce qui a échoué faute d'outil | L'outil réparé, sa carte propose « Relancer les 2 travaux en échec » : chaque objet repart comme par « Refaire », sans crédit au clic ; un objet retiré du projet, ou dont « Refaire » coûterait, n'est pas compté ; sous le bouton, la carte prévient de ce que l'app peut commander seule ensuite (« 30 crédits, 3 fois au plus par objet ») | R-04, R-10 ; les objets laissés de côté, les tests de l'API |
| Remettre l'app en route | Si l'app cesse de fabriquer, elle repart seule, 3 fois au plus en 5 minutes ; au-delà, l'accueil, la Fabrication et Réglages disent « L'app ne fabrique plus » avec « Relancer », tant que des travaux attendent | R-05 ; la relance seule, les tests du lanceur |
| Savoir dès l'accueil que Blender manque | Un bandeau dit « Blender est introuvable : rien ne peut être fabriqué » avec « Régler », qui ouvre Réglages ; il suit le dernier test gardé et part quand Blender est retrouvé | R-06 |
| Tester un service simulé | « Tester la connexion » d'un service simulé répond « Simulé · rien n'est relié », pastille neutre ; jamais « Connecté », jamais de vert | R-07 |
| Lire ses crédits | En simulé, le compteur de l'en-tête et le solde de Meshy dans Réglages le disent en toutes lettres : « 988 crédits (simulé) » ; le compteur suit chaque dépense sans recharger la page | R-08 ; le suivi sans recharger, les tests de l'interface |
| Retrouver le projet d'un travail | Dans la liste des travaux, le lien du projet ouvre l'étape où ce travail compte : la proposition de liste, les Objets ; les images, le Look ; une fabrication, la Fabrication | R-09 ; les autres travaux, les tests de l'API |
| Corriger une valeur refusée | Une valeur refusée se dit sous son champ, avec la règle, en mots de l'écran ; jamais « Valeurs invalides » | R-11 |
| Dessiner la planche d'un style | « Dessiner la planche » ne se paie qu'une fois : redemandée pendant le dessin, elle rend la planche en cours ; la fiche du style dit « Planche en cours · 3 images sur 6 », même rechargée, sans bouton qui repaie | R-12 |
| Donner les images d'inspiration d'un style | Une image d'inspiration est ouverte et vérifiée au dépôt : un fichier qui n'en est pas une est refusé (« Ce fichier n'est pas une image », sous le champ des images), et rien n'est gardé | R-13 |

## Les règles

| ID | Règle | Prouvée par | Décision |
|---|---|---|---|
| IN-01 | Un projet est à l'étape de son objet fabriqué le moins avancé ; les objets retirés, repris de la Bibliothèque ou hors périmètre ne comptent pas. Tous décidés : Essai, puis Jeu (essai accepté), puis « Terminé » (pack téléchargé). Un projet fait seulement d'objets repris est à l'Essai dès sa liste validée ; un projet dont tous les objets fabriqués sont retirés reste à la Fabrication | V-01, V-03, E-04, E-05, J-09, J-13, P-04 | Cahier des charges, correction 6 |
| IN-02 | Une liste d'objets ne se valide pas tant qu'un objet coché n'a aucun moyen d'être fabriqué | O-02 | |
| IN-03 | Rien n'est fabriqué sans look choisi | L-03, L-04 | |
| IN-04 | Couleurs, matériaux, budgets et tolérances viennent du style du projet, jamais du code | | CLAUDE.md |
| IN-05 | Meshy coûte 3 crédits l'image et 30 l'objet 3D ; un objet fait par script ne coûte rien ; un objet déjà reçu n'est jamais payé deux fois ; rien n'est commandé à Meshy sans un clic sur un bouton qui dit son prix, hors les relances automatiques annoncées | L-01, L-02, F-01, F-02, F-04, F-07, F-12, F-19, F-25, F-26 | Cahier des charges ; Nohé, 4 déc. 2026 |
| IN-06 | Meshy, l'API Claude, ComfyUI et itch.io sont simulés par défaut ; ce qui vient d'un simulé est marqué « simulé », en toutes lettres | O-01, L-05, V-10, R-07, R-08 | CLAUDE.md |
| IN-07 | Mêmes paramètres, même résultat : un objet fait par script se refait à l'identique | | Cahier des charges |

## Les décisions en vigueur

| Date | Décision | Garde-fou |
|---|---|---|
| 9 oct. 2026 | Relance automatique après des contrôles ratés sur un objet fait par IA : un nouvel objet chez Meshy, 3 au plus (cahier des charges) | F-03, F-05 |
| 28 oct. 2026 | Le parcours d'un projet a 6 étapes : Objets, Look, Fabrication, Validation, Essai, Jeu | O-01, V-01 |
| 28 oct. 2026 | Pack : un fichier maître par objet (3 niveaux de détail et la collision) ; exports dédiés par moteur ; « Je ne sais pas encore », le choix par défaut, donne le fichier maître | J-03 à J-06 |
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
| 7 déc. 2026 | Pack selon le logiciel : « Je ne sais pas encore » donne le fichier maître (.glb, 3 niveaux de détail et la collision) ; Godot, un .glb avec le niveau le plus fin et une collision « -colonly » ; Unity, un .fbx par objet avec ses 3 niveaux et un script d'import qui pose la collision ; Unreal, un .fbx avec un groupe de niveaux et une collision « UCX_ » (décidé pour Nohé, `fiches/refonte-maturite.md`) | J-03 à J-06 |
| 7 déc. 2026 | Un projet est « Terminé » quand son pack a été téléchargé ; revenir ensuite sur un objet le fait repasser par l'Essai et le Jeu (décidé pour Nohé) | J-09, J-10 |
| 7 déc. 2026 | Un objet repris de la Bibliothèque compte dans l'Essai, le pack et le « Terminé » du projet qui le reprend ; l'étape du projet ne l'attend pas (décidé pour Nohé) | J-12, J-13 ; vigilance humaine, jusqu'au jalon 5 |
| 7 déc. 2026 | L'écran Jeu ne montre ni le lien de partage ni « Publier sur itch.io » tant qu'ils ne marchent pas (décidé pour Nohé) | `web/src/pages/Lots/Jeu.test.tsx` |
| 7 déc. 2026 | Les adresses passent de /lots/… à /projets/… ; les anciennes mènent à la même page (décidé pour Nohé) | F-13, F-18, P-07 ; `web/src/Adresses.test.tsx` |
| 7 déc. 2026 | Après le lancement, on peut encore ajouter un objet, ou en retirer un en confirmant ce qui est perdu ; « Reproposer la liste » n'existe qu'avant (décidé pour Nohé) | vigilance humaine, jusqu'au jalon 4 |
| 7 déc. 2026 | Le plafond Meshy vaut d'office les crédits mensuels, et se baisse ; aucune dépense ne le franchit, relances comprises ; « Relances automatiques » ne dépasse pas 3 (décidé pour Nohé) | vigilance humaine, jusqu'au jalon 4 |
| 7 déc. 2026 | L'app garde une copie de ses données par jour sur 14 jours et une avant chaque mise à jour ; Réglages les montre et sait revenir à l'une d'elles, sans oublier l'argent dépensé ni effacer les fichiers reçus depuis (décidé pour Nohé) | vigilance humaine, jusqu'au jalon 4 |
| 7 déc. 2026 | Ouverte au réseau pour le téléphone, l'app ne sert que les appareils acceptés depuis l'ordinateur où elle tourne ; le chemin d'un outil ne se change que sur cet ordinateur (décidé pour Nohé) | vigilance humaine, jusqu'au jalon 4 |
| 7 déc. 2026 | Les fichiers des objets jetés s'effacent 30 jours après le jet ; pour ceux jetés avant la refonte, les 30 jours partent de son arrivée (décidé pour Nohé) | vigilance humaine, jusqu'au jalon 5 |
| 7 déc. 2026 | Supprimer un projet efface ses fichiers de fabrication, jamais ses objets gardés, qui restent dans la Bibliothèque (décidé pour Nohé) | vigilance humaine, jusqu'au jalon 6 |
| 9 déc. 2026 | Revenir sur un objet d'un projet dont l'essai est accepté (au Jeu ou « Terminé ») se confirme d'abord : « L'essai accepté sera à refaire. Revenir dessus ? » ; sans confirmation, rien ne change (décidé pour Nohé) | V-04 |
| 9 déc. 2026 | La scène de l'Essai place chaque objet gardé à sa taille prévue, 40 cm entre deux voisins ; le verdict y mesure ce qui flotte et ce qui se chevauche (décidé pour Nohé) | E-02, E-03, E-12 |
| 9 déc. 2026 | Le verdict de la Validation compte les mêmes lignes que l'onglet « Vérifications » ; l'avis de l'IA a son onglet et n'est pas une vérification (décidé pour Nohé) | V-07 |
| 9 déc. 2026 | Le motif d'un objet jeté part avec les demandes de liste à Claude des projets du même style, toutes versions, les 20 plus récents ; « Revenir dessus » l'efface (décidé pour Nohé) | V-08, O-03 |
| 9 déc. 2026 | L'avis de l'IA se demande objet par objet, une fois par fabrication, sans relance automatique ; en réel, le bouton annonce un prix au plus, et la demande est refusée avant tout appel si elle pouvait franchir le plafond ; ce prix est réservé tant que la demande attend, et un appel parti sans réponse le compte comme une estimation (décidé pour Nohé) | V-09 ; en réel, les tests de l'API |
| 9 déc. 2026 | « Archiver ce projet », proposé pour l'instant quand aucun objet n'est gardé, le range sous « Archivés » et hors de toute autre liste ; « Désarchiver » le remet ; refusé tant qu'un travail du projet tourne ou qu'il garde un objet (décidé pour Nohé) | V-06 et les tests de l'API ; vigilance humaine, jusqu'au jalon 6 |
| 9 déc. 2026 | Un objet est « En échec » quand sa dernière fabrication a échoué et qu'aucun travail ne tourne pour lui, y compris quand la file a épuisé ses tentatives ; son motif tient en une phrase française, ce qui ne va pas · quoi faire, le texte brut de l'outil replié sous « Détails » (décidé pour Nohé) | F-05, F-09, F-10, F-11 |
| 9 déc. 2026 | Un outil introuvable (Blender, le vérificateur de fichiers) n'est jamais compté comme un contrôle raté : l'objet est « En échec » avec son motif, et rien n'est recommandé à Meshy (décidé pour Nohé) | F-09, F-15 |
| 9 déc. 2026 | Les boutons de reprise disent leur prix : « Refaire · gratuit » quand l'objet reçu est repris ou fait par script, « Refaire · 30 crédits » quand il faut le recommander, « Choisir une autre image · 30 crédits » ; un fichier reçu abîmé ne se reprend jamais et ne se recommande pas tout seul ; une fabrication remplacée ne se relance plus (décidé pour Nohé) | F-11, F-12 |
| 9 déc. 2026 | La notification d'un échec nomme l'objet et le projet, son texte est le motif, son lien mène à Réglages pour un outil introuvable, sinon à la Fabrication sur l'objet (décidé pour Nohé) | F-13 |
| 9 déc. 2026 | La ligne d'un projet dans Projets dit ce qui l'attend, dans l'ordre : échec, objets à valider, looks à choisir, pack à télécharger ; « À toi de jouer » montre tout projet qui attend un geste (décidé pour Nohé) | P-01, P-02, P-03 |
| 9 déc. 2026 | « Retirer du projet » sur un objet en échec est gratuit et confirmé ; l'objet reste visible « Retiré » et se remet d'un clic (décidé pour Nohé) | F-14 |
| 10 déc. 2026 | « Abîmé » se décide sur le fichier reçu lui-même (un .glb coupé ou illisible), à sa réception et après une erreur à l'import ; une erreur de Blender à l'import d'un fichier intact est une panne de Blender : « Refaire · gratuit » reprend l'objet reçu (décidé pour Nohé) | F-11, F-19 |
| 10 déc. 2026 | « Refaire » ne commande jamais un nouvel objet tant que la commande déjà passée à Meshy peut encore livrer : elle est reprise, sans crédit ; si Meshy dit que sa fabrication a échoué, « Refaire · 30 crédits » (décidé pour Nohé) | `tests/api/test_echecs.py` |
| 10 déc. 2026 | Une fabrication ne repart que depuis la carte de son objet, au prix affiché : le travail échoué ou arrêté d'une fabrication n'a pas « Relancer », et l'app refuse de le relancer ; arrêtée à la main, la fabrication laisse l'objet « En échec » avec « Tu as arrêté cette fabrication · Refaire » (décidé pour Nohé) | F-20 et les tests de l'API |
| 10 déc. 2026 | Un objet « Retiré » ne bouge plus tant qu'il n'est pas remis : ni refait, ni renvoyé au Look, ni pris par « Lancer la fabrication » ; le remettre ne commande rien et ne coûte rien (décidé pour Nohé) | F-21 |
| 10 déc. 2026 | Le prix d'un bouton est celui du clic ; ce que l'app peut commander seule ensuite se dit sous les boutons : « Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus. » (décidé pour Nohé) | F-22 |
| 10 déc. 2026 | Retirer le dernier objet d'un projet le laisse à la Fabrication, et la question le dit avant ; Projets dit « Tous ses objets sont retirés » avec « Reprendre », dans « À toi de jouer » (décidé pour Nohé) | P-04 |
| 10 déc. 2026 | Un script qui échoue le dit et propose « Choisir une autre version · gratuit », pas « Refaire », qui redonnerait la même erreur ; un motif ne dit plus « la génération » mais « la construction » (décidé pour Nohé) | F-23 |
| 10 déc. 2026 | Le dernier test de chaque outil et de chaque service est gardé, daté ; Blender et le vérificateur de fichiers sont testés par l'app d'elle-même (au démarrage, à l'ouverture de Réglages quand le dernier test a plus de 10 minutes, à chaque enregistrement de leur chemin) ; un service n'est jamais testé sans un clic sur « Tester » (décidé pour Nohé) | R-03 ; `tests/api/test_derniers_tests.py` |
| 10 déc. 2026 | « Tester » essaie ce qui est tapé sans l'enregistrer ; la pastille dit l'état de la valeur enregistrée : « Non testé » dès que le champ change, « Trouvé » ou « Connecté » en vert seulement après un test réussi de cette valeur ; enregistrer un chemin d'outil le teste aussitôt (décidé pour Nohé) | R-01, R-02 |
| 10 déc. 2026 | « Relancer les N travaux en échec », sur la carte d'un outil réparé, ne coûte rien au clic : chaque objet repart comme par « Refaire · gratuit » ; un objet dont « Refaire » coûterait des crédits reste à sa carte, un objet retiré du projet n'est pas refait ; ce que l'app peut commander seule ensuite se dit sous le bouton, comme sur la carte d'un objet (décidé pour Nohé) | R-04, R-10 ; `tests/api/test_derniers_tests.py` |
| 10 déc. 2026 | Si l'app cesse de fabriquer, elle repart seule, 3 fois au plus en 5 minutes ; au-delà elle reste ouverte et dit « L'app ne fabrique plus » avec « Relancer », qui marche aussi depuis le téléphone, seulement tant que des travaux attendent ; aucune commande à taper (décidé pour Nohé) | R-05 ; `tests/test_dev.py`, `tests/api/test_relance_worker.py` |
| 10 déc. 2026 | Blender introuvable se dit dès l'accueil, dans un bandeau avec « Régler » ; le bandeau suit le dernier test gardé, il ne lance pas Blender à chaque lecture (décidé pour Nohé) | R-06 |
| 10 déc. 2026 | En simulé, tout ce qui vient d'un service simulé le dit en toutes lettres à l'écran, jamais seulement dans une infobulle : la Validation, le Look, le compteur de crédits, le solde de Réglages ; « Tester la connexion » y répond « Simulé · rien n'est relié », pastille neutre (décidé pour Nohé) | V-10, L-05, R-07, R-08 |
| 10 déc. 2026 | La prévision des crédits d'un projet suit ce qui se passe : ce qu'il a déjà dépensé, plus ce que coûtera ce qui est lancé ou choisi et pas encore payé ; un objet retiré ne compte plus ; la dépense ne dépasse jamais la prévision (décidé pour Nohé) | F-16 ; `tests/api/test_prevision_credits.py` |
| 10 déc. 2026 | Pendant la fabrication, la carte d'un objet dit son étape seule (« Meshy », « Script », « Import », « Finition », « Contrôles », « Rendus ») et depuis quand ; l'étape « Tests » s'appelle « Contrôles » (décidé pour Nohé) | F-17 ; `tests/api/test_etapes_fabrication.py` |
| 10 déc. 2026 | Une notification par projet dès qu'un objet attend, « 1 objet à valider · Port de pêche », mise à jour et de nouveau non lue à chaque objet prêt de plus ; elle remplace « À valider », qui n'arrivait qu'une fois tout fabriqué ; son compte suit les décisions, et elle part quand plus rien n'attend (décidé pour Nohé) | F-18 ; `tests/api/test_a_valider.py` |
| 10 déc. 2026 | Le lien d'un travail ouvre l'étape où il compte : la proposition de liste, les Objets ; les images, le Look ; une fabrication, la Fabrication ; l'avis de l'IA, la Validation ; le pack, le Jeu (décidé pour Nohé) | R-09 et les tests de l'API |
| 10 déc. 2026 | En attendant la liste de Claude, le projet porte le début de la demande pour nom ; il prend le nom proposé à la réponse (décidé pour Nohé) | O-04 |
| 10 déc. 2026 | L'app ne propose plus ce qu'elle ne sait pas fabriquer : aucun objet « Mixte » ni « CC0 » dans une liste ; il arrive « Par script · gratuit » quand un script existe pour son type, sinon « Par IA · 42 crédits » ; la fabrication réelle des objets mixtes ou importés attend la seconde refonte (décidé pour Nohé) | O-05 ; « CC0 », `tests/api/test_routage.py` |
| 10 déc. 2026 | Un objet lancé « mixte » ou « CC0 » avant ce changement est « En échec », avec « L'app ne sait pas fabriquer cet objet ainsi » et les boutons pour repartir par IA ou par script ; rien n'est converti en silence, car changer de façon change le prix (décidé pour Nohé) | `tests/api/test_facons.py` |
| 10 déc. 2026 | Un objet en échec ou jeté peut repartir par l'autre façon, au prix affiché : « Refaire par script · gratuit », « Refaire par IA · 42 crédits » ; le clic se confirme, et la question dit ce qui se paie et quand ; l'objet repasse par le Look et le projet y revient avec lui ; refusé tant qu'un travail tourne pour lui (décidé pour Nohé) | F-24, V-11 |
| 10 déc. 2026 | L'histoire d'un objet se voit à la Validation : ses fabrications, de la n° 1 à la dernière, chacune avec sa façon et ce qu'elle est devenue ; changer de façon n'efface rien (décidé pour Nohé) | F-24, V-11 |
| 11 déc. 2026 | Une commande à Meshy compte dans les crédits du projet dès qu'elle est passée ; à la réception elle vaut ce que Meshy a consommé, et elle est retirée quand Meshy rate : « Refaire · gratuit » ne fait jamais bouger la tuile ni le solde (décidé pour Nohé) | F-19 ; `tests/api/test_echecs.py` |
| 11 déc. 2026 | « Annuler » arrête pour de bon une fabrication en cours (Blender, l'attente de Meshy) : aucune étape ne commence ensuite, rien n'est commandé, et aucune notification ne part quand c'est l'utilisateur qui arrête (décidé pour Nohé) | `tests/api/test_echecs.py` |
| 11 déc. 2026 | Une commande que Meshy ne connaît plus est perdue : « Meshy n'a pas réussi à fabriquer l'objet · Refaire », et « Refaire · 30 crédits » ; elle n'est déclarée perdue qu'à la dernière tentative, pour qu'un refus passager ne fasse pas payer deux fois (décidé pour Nohé) | `tests/api/test_echecs.py` |
| 11 déc. 2026 | La façon d'un objet ne se change sur sa ligne que tant que la liste n'est pas validée ; ensuite, seulement depuis sa carte ou la Validation, au prix affiché et après confirmation ; dans un projet dont l'essai est accepté, la question dit « L'essai accepté sera à refaire. » (décidé pour Nohé) | `tests/api/test_facons.py` |
| 11 déc. 2026 | L'accueil dit aussi quand Blender est trouvé mais ne répond pas : « Blender ne répond pas : rien ne peut être fabriqué », avec « Régler » (décidé pour Nohé) | `tests/api/test_derniers_tests.py` |
| 12 déc. 2026 | Le prix affiché engage le clic : chaque bouton qui fait repartir une fabrication envoie le prix qu'il affiche, et l'app refuse le clic, sans rien lancer, quand il coûterait autre chose (« Le prix a changé ») : un écran pas relu ou un second onglet ne font jamais payer plus que le prix lu (décidé pour Nohé) | F-25 ; `tests/api/test_prix_du_clic.py` |
| 12 déc. 2026 | Une commande que Meshy dit ratée ou annulée n'est jamais repassée par l'app d'elle-même, dans aucune fabrication : l'objet est « En échec » avec « Refaire · 30 crédits » ; les nouvelles tentatives de la file ne servent qu'à ce qui est passager (le réseau, un téléchargement coupé, Meshy lent), et relisent la même commande (décidé pour Nohé) | `tests/api/test_echecs.py` |
| 12 déc. 2026 | Aucun travail ne part pour un objet retiré du projet : décocher un objet lancé à l'étape Objets, c'est le retirer ; son travail en attente est annulé, son travail en cours arrêté, et le remettre ne lance rien (décidé pour Nohé) | F-26 ; `tests/api/test_objet_retire.py` |
| 12 déc. 2026 | Dans un projet dont l'essai est accepté, retirer un objet (« Retirer du projet », ou le décocher à l'étape Objets) comme le remettre demande d'abord « L'essai accepté sera à refaire. » ; sans le oui, rien ne change (décidé pour Nohé) | F-27 ; `tests/api/test_essai.py`, `tests/api/test_objet_retire.py` |
| 12 déc. 2026 | L'avertissement « Ensuite, si les contrôles ratent… » accompagne tout bouton qui peut lancer la fabrication d'un objet fait par IA, quel que soit son état, et la question de « Refaire par IA » le dit aussi (décidé pour Nohé) | F-22, R-10 ; `tests/api/test_facons.py` |
| 12 déc. 2026 | « L'app ne fabrique plus » se dit dès que le travail de fond ne tourne pas et qu'un travail attend ou était en cours ; jamais pendant qu'il démarre ; « Relancer » fait aussi repartir un travail de fond en vie qui ne bat plus (décidé pour Nohé) | R-05 ; `tests/api/test_relance_worker.py`, `tests/test_dev.py` |
| 12 déc. 2026 | Le coût d'un objet à la Validation est tout ce qu'il a coûté (les images du Look et toutes ses fabrications), avec « (simulé) » dès qu'une part vient d'un service simulé : « Coût : 42 crédits (simulé) · 2 fabrications » ; les prix écrits sur les boutons restent sans « (simulé) » : le compteur et les dépenses le disent (décidé pour Nohé) | V-10 ; `tests/api/test_validation.py` |
| 12 déc. 2026 | « Choisir une autre image · 30 crédits » dit le prix de l'objet qui sera recommandé au lancement, pas celui du clic ; le bouton de lancement du Look recevra son prix au jalon 4 (décidé pour Nohé) | O-08, L-09 |
| 13 déc. 2026 | Après un changement de façon, le Look ne propose et ne laisse choisir que les looks de la nouvelle façon ; ceux de l'ancienne restent dans l'histoire de l'objet, rien n'est effacé (décidé pour Nohé) | `tests/api/test_facons.py` |
| 13 déc. 2026 | Quand un objet repart (« Refaire », la relance groupée, une autre image, l'autre façon), ses notifications d'échec passent en lues : la cloche ne dit plus « nouveau » d'une panne réparée (décidé pour Nohé) | `tests/api/test_echecs.py`, `tests/api/test_derniers_tests.py` |
| 13 déc. 2026 | Les adresses des pages disent les mots de l'app : /projets, /projets/{id}/objets, /look, /fabrication, /validation, /essai, /jeu ; tout lien que l'app écrit y mène ; les anciennes adresses /lots/… mènent à la même page, et une migration réécrit les liens des notifications gardées ; les routes de l'API ne changent pas, elles ne s'affichent nulle part (décidé pour Nohé) | F-13, F-18, J-05, P-07 ; `web/src/Adresses.test.tsx` |
| 13 déc. 2026 | Un style se nomme par son nom et sa version, comptée à partir de 1 : « Rome antique stylisée · v1 » ; aucun code de style ne s'affiche ; le champ « Code » de « Nouveau style » reste jusqu'au jalon 7 (point 131) (décidé pour Nohé) | P-05 |
| 13 déc. 2026 | Un projet créé depuis Créer porte le nom que Claude tire de sa demande ; en simulé, ses premiers mots ; 120 caractères au plus, jamais vide ; les projets d'avant nommés « Lot simulé … » s'affichent par le début de leur demande ; un nom choisi au crayon reste tel quel, même s'il reprend ce nom (décidé pour Nohé) | O-06, P-06, P-07 |
| 13 déc. 2026 | Aucun texte montré ou envoyé ne porte un mot retiré ni un nom interne (nom de travail, nom d'erreur) ; seul le repli « Détails » d'un objet en échec garde le texte brut de l'outil, pour qui le cherche (décidé pour Nohé) | M-01, O-07, L-06, P-07 |
| 13 déc. 2026 | Une valeur refusée se dit sous son champ, avec la règle, en mots de l'écran : la vraie, pour ce qui est dans ce champ ; un refus de l'API porte un message par champ ; jamais « Valeurs invalides » (décidé pour Nohé) | R-11, P-06 ; `tests/api/test_refus_regles.py` |
| 13 déc. 2026 | Jusqu'à 1 000 px de large (tablette et téléphone), chaque cible fait 44 × 44 px au moins ; « aller plus loin » est un bouton primaire avec « → », « revenir » un bouton simple avec « ← », les autres boutons n'ont pas de flèche ; les vues 3D se tournent au clavier et ont leur équivalent en texte (« La scène en texte », « L'objet en texte ») (décidé pour Nohé) | `web/e2e/cibles.spec.ts` |
| 13 déc. 2026 | Les réglages et les pages qui ne font encore rien ne s'affichent plus : cases de notification, effacement des fichiers jetés, dossier de la bibliothèque, publication itch.io, carte graphique ; la Bibliothèque et les Générateurs quittent le menu ; le jalon qui les fait marcher les ramène (décidé pour Nohé) | `web/src/pages/Reglages/Reglages.test.tsx` ; vigilance humaine, jusqu'au jalon 7 |
| 13 déc. 2026 | Les messages qui nomment un objet s'accordent avec lui quand l'app connaît le genre de son nom (Claude le donne avec la liste) ; sinon ils se tournent sans accord : « « Amphore » : objet gardé » (décidé pour Nohé) | `tests/api/test_accords.py` |
| 14 déc. 2026 | Une fois la liste validée (un objet a quitté l'étape Objets, même retiré ou repris depuis), la demande, le style et la liste proposée d'un projet ne changent plus, côté serveur comme à l'écran (« La liste est validée : la demande ne change plus ») : « Reproposer la liste » est refusé (« La liste est validée : elle ne se repropose plus ») et l'étape Objets ne le propose plus ; son nom, si (décidé pour Nohé) | `tests/api/test_lots.py`, `web/src/pages/Lots/Lots.test.tsx` |
| 14 déc. 2026 | Le nom d'un nouveau style se vérifie avant son code : pris, « Ce nom est déjà pris » sous le nom, sans répéter la valeur envoyée ; un code tiré du nom ne se voit pas et ne bloque jamais : déjà pris, l'app le rend libre avec un numéro ; un code tapé et pris reste refusé sous « Code » (décidé pour Nohé) | R-11 ; `tests/api/test_refus_regles.py` |
| 14 déc. 2026 | Deux noms de style qui ne diffèrent que par la casse, les accents, les espaces ou les traits d'union sont le même nom : « Cote bretonne », « côte  bretonne » ou « Côte-Bretonne » après « Côte bretonne » sont refusés (« Ce nom est déjà pris », sous le nom), à la création comme au renommage (décidé pour Nohé) | `tests/api/test_refus_regles.py` |
| 14 déc. 2026 | Un pack se refait quand le nom de son projet change : il porte toujours le nom d'aujourd'hui, et un pack d'avant se refait une fois au prochain téléchargement (décidé pour Nohé) | `tests/api/test_pack.py` |
| 14 déc. 2026 | Rien n'est payé deux fois : chaque geste qui dépense se décide d'un seul coup côté serveur, la vérification (« déjà demandé ? ») et la création dans la même transaction ; un second envoi (double clic, deux onglets, un écran pas relu) rend ce qui est déjà demandé, le même travail, ou le dit en clair (« Déjà lancé »), jamais une erreur ni un second paiement (décidé pour Nohé) | L-07, L-08, F-28, R-12, O-09 |
| 14 déc. 2026 | Un geste qui ne laisse pas d'état à relire, « Dupliquer le projet », se reconnaît à la clé tirée au clic par l'écran et envoyée avec lui ; l'app la garde quelques minutes avec sa réponse et rend la même à un second envoi ; sans clé, le geste reste accepté. Une copie de plus se nomme d'après les copies existantes : « Taverne (copie) », puis « Taverne (copie 2) », 120 caractères au plus (décidé pour Nohé) | P-08, P-06 |
| 14 déc. 2026 | Un objet déjà décidé ailleurs : la même décision répond sans erreur, « Déjà gardé à 10 h 12 », avec l'objet relu, et ne s'écrit pas deux fois ; une décision contraire est refusée avec la décision prise et son heure ; l'écran se relit dans les deux cas ; l'heure de chaque décision est gardée avec l'objet (décidé pour Nohé) | V-12 |
| 14 déc. 2026 | Chaque bouton qui dépense dit son prix avant le clic, donné par l'API : « Choisir les looks · 24 crédits » (12 par objet fait par IA qui n'a pas encore ses images), « Lancer la fabrication 3D · 60 crédits » (30 par objet dont le lancement commandera un objet à Meshy), « · gratuit » quand rien n'est payé ; le clic qui porte son prix est refusé s'il a changé (« Le prix a changé »), et sans prix il reste accepté (décidé pour Nohé) | O-08, L-09 |
| 14 déc. 2026 | Revenir en arrière ne repaie rien : les looks demandés, l'étape Objets dit « Looks déjà demandés · Les voir », et « Choisir les looks » ne revient que pour ce qui reste à demander, avec son prix ; tout lancé, « Lancer la fabrication 3D » d'un écran pas relu répond « Déjà lancé » sans rien commander, et « choisis d'abord un look » ne se dit plus que d'un projet où aucun look n'est choisi (décidé pour Nohé) | O-09, L-03 |
| 14 déc. 2026 | La planche d'un style ne se paie qu'une fois : redemandée pendant son dessin, elle rend la planche en cours ; la fiche du style, la page et « Nouveau style » disent « Planche en cours · 3 images sur 6 », même rechargées (décidé pour Nohé) | R-12 |
| 14 déc. 2026 | Une image d'inspiration est ouverte et vérifiée au dépôt, avant que rien ne s'écrive : « Ce fichier n'est pas une image », sous le champ des images ; « Nouveau style » ne dépose pas un fichier que la palette a refusé (décidé pour Nohé) | R-13 |
| 14 déc. 2026 | Une image que Meshy dit ratée n'est jamais recommandée sans clic, au Look comme pour la planche d'un style : son travail s'arrête, les images reçues sont gardées, et « Réessayer » dit ce qu'il commande (« Réessayer · 3 crédits » pour une image ratée) puis ne recommande qu'elle (décidé pour Nohé) | `tests/api/test_references.py`, `tests/api/test_styles_relecture.py` |
| 7 déc. 2026 | Le style livré « Rome antique stylisée » arrive avec sa planche validée, les 4 images Rome de la maquette (décidé pour Nohé) | vigilance humaine, jusqu'au jalon 7 |

## Les chantiers

**Suivant**, dans l'ordre : les jalons de la refonte « maturité » (`fiches/refonte-maturite.md`).

- Jalon 3, les mêmes mots partout : aucun mot retiré ni mot technique, une erreur dit quoi faire à côté du champ, et
  chaque écran marche au doigt sur un téléphone.
- Jalon 4, rien ne se paie deux fois, rien ne se perd : un double clic ou deux onglets ne dépensent qu'une fois, le
  passage en réel se confirme avec son prix, et l'app sait revenir à une copie de ses données.
- Jalon 5, ma bibliothèque : chaque objet gardé y est, se regarde en 3D, se télécharge seul et se reprend dans un
  autre projet.
- Jalon 6, mes projets d'un coup d'œil : ce qui attend en haut, archiver, supprimer, et l'histoire de chaque projet.
- Jalon 7, des styles et des réglages qu'on comprend : créer, voir et modifier un style, appliquer sa nouvelle
  version avec son prix, et l'état de chaque service dans Réglages.
- Seconde refonte « Fabriquer plus finement », à cadrer dès que la refonte « maturité » est fusionnée : ce que la
  maquette ajoute (Kit modulaire, Décor complet, images jointes, réglages par objet, séries et favoris, collections,
  versions comparées, Générateurs, fabrication en deux temps), la fabrication réelle des objets mixtes et importés
  (CC0) et la carte graphique du PC (`fiches/refonte-maturite.md`, « Hors de la refonte » et « Plus tard »).

**À décider** : rien pour l'instant.

**Proposé** :

- Lien de partage privé du pack, après la connexion et la mise en ligne.
- Publication sur itch.io.
- Les tolérances de la pose au sol (3 mm) et du point d'ancrage sont écrites dans le code de la Validation, que
  l'Essai et le pack reprennent ; la règle veut qu'elles viennent du style : à remanier.
