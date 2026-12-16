# Architecture et conventions de code

Comment l'app est construite. Ce que l'app fait et pourquoi est dans PRODUIT.md ; le cahier des charges (docs/) reste
la référence fonctionnelle et ne se modifie pas ici. `make memoire` vérifie que cette page dit vrai.

## Les services

| Service | Ce qu'il fait | Où il tourne |
|---|---|---|
| L'API | FastAPI, point d'entrée `api/main.py` (`create_app`) ; sert aussi l'interface construite (web/dist). Elle range chaque appel, l'ordinateur ou un appareil du réseau, et ne sert un appareil qu'une fois accepté sur l'ordinateur (`api/acces.py`) | uvicorn, lancé par `dev.py`, port 8000, sur 127.0.0.1 seulement |
| Le worker | Boucle sur la table `taches` (files gpu, meshy, blender, api) ; un gestionnaire par type dans `worker/handlers` ; teste Blender et le vérificateur de fichiers à son démarrage | `worker/main.py`, lancé par `dev.py`, qui le relance quand il s'arrête : 3 fois au plus en 5 minutes, puis sur demande de l'app (« Relancer ») ; l'API lancée seule (`python -m api`) le lance elle-même |
| La base | SQLite (`atelier.db`, WAL), migrations versionnées dans `api/migrations` | fichier local, chemin dans `api/chemins.py` |
| L'interface | Vite + React + TypeScript (`web/src`), ne lit que l'API | Vite en développement (port 5173), sinon web/dist servi par l'API ; ouverte au réseau (`python dev.py --reseau`), Vite écoute sur toutes les adresses et son mandataire passe chaque appel à l'API en ajoutant l'adresse de l'appareil à X-Forwarded-For (`xfwd`, `web/vite.config.ts`) |
| Blender 5.2 LTS | Génère, finit, rend et dessine les versions, et exporte les .fbx du pack pour Unity et Unreal, sans fenêtre (`pipeline/blender.py`, `pipeline/bpy_principal.py`) | lancé par le worker, un à la fois |
| glTF-Validator | Contrôle le .glb fini (`pipeline/validate.py`) | lancé par le worker |

## Les modules et leurs frontières

| Module | Rôle | Ne doit jamais importer |
|---|---|---|
| `api/routes` | Une route par écran ou domaine ; traduit HTTP en appels de service | `worker`, `pipeline` (passe par `api/services`) |
| `api/services` | La logique métier, partagée par les routes et le worker | `api/routes`, `worker`, `fastapi` |
| `api/adapters` | Les services extérieurs (Meshy, Claude, ComfyUI, itch.io), réel et simulé derrière une même interface | `api/routes`, `worker`, `pipeline` |
| `worker` | Exécute les tâches de la file ; les relance ou les échoue | `api/routes`, `fastapi` |
| `pipeline` | La fabrication hors de l'app, souvent dans Blender : finition, contrôles, rendus, planches | `api/routes`, `api/adapters`, `worker` |
| `generators` | Un générateur code par type d'objet (MANIFESTE + `build`) | `api/routes`, `api/adapters`, `worker` |
| `web` | L'interface ; un dossier par écran dans `web/src/pages` | rien du serveur : il ne lit que l'API (`web/src/api`) |

`pipeline` et `generators` lisent le style par `api/services/style_yaml.py` ; `api/services` appelle `pipeline` par
des imports locaux, au moment de fabriquer.

## Les contrats avec l'extérieur

Chaque service a un dossier dans `api/adapters` : `base.py` (l'interface), `simule.py` (le défaut : il répond comme le
vrai sans rien dépenser, et ce qu'il produit est marqué « simulé » à l'écran), `reel.py`, et `get_<service>(config)`
qui choisit selon config.local.yaml (modèle : `config.local.example.yaml`).

| Service | Ce que l'app lui demande | Ce qu'on en sait |
|---|---|---|
| Meshy | Des images de référence (texte ou images vers image) et un objet 3D texturé depuis une image | 3 crédits l'image, 30 l'objet 3D (`CREDITS_IMAGE`, `CREDITS_3D`, tarif du cahier des charges), lus par l'app sur l'adaptateur seulement (`credits_image`, `credits_3d`), jamais ailleurs ; refus définitif sur crédits insuffisants ou clé refusée (`RefusMeshy`) ; l'identifiant d'une commande est gardé avec la fabrication dès qu'elle est passée, et la commande est reprise tant qu'elle peut livrer ; une commande que Meshy ne connaît plus (`CommandeInconnue`, un 404 supposé pour le réel, jamais essayé) est perdue ; une commande que Meshy dit ratée ou annulée n'est jamais repassée par l'app d'elle-même (son remboursement par Meshy n'a jamais été vérifié). Aucune commande ne passe le plafond Meshy de la période (`plafond.engage`). Sa documentation, lue le 14 déc. 2026 : « API v1 stops working on March 15, 2027 » (https://docs.meshy.ai/en/api/migrate-to-v2 : « March 15, 2027: every v1 endpoint that has a v2 version stops working »), alors que l'adaptateur réel n'appelle que la v1 ; aucune clé d'idempotence, ni en v1 ni en v2 ; sa page des erreurs conseille « Don't create a new task when your own request times out. The first task might still be running, so check whether it exists before you create another. » |
| API Claude | La liste d'objets d'un besoin, en JSON (`proposer_liste`, par `completer_json`) ; l'avis sur un objet d'après ses 5 vues (`avis_rendus`) | Plafond mensuel : atteint, l'action est refusée avec sa raison, jamais de bascule en simulé. L'avis répond en JSON contraint par un schéma (`SCHEMA_AVIS`), effort bas, 4 000 jetons au plus (`AVIS_MAX_TOKENS`) : son prix au plus (une vue de 512 px compte 361 jetons) s'affiche avant la demande, et le plafond le réserve tant que la demande attend ou tourne, vérifié avant la file puis juste avant l'appel. Une réponse illisible, refusée ou coupée est payée et notée quand même (`ReponseIllisible`). Un appel parti sans réponse (worker arrêté en plein appel, délai dépassé, connexion perdue après l'envoi) ne repart pas seul : son prix au plus est noté comme une estimation ; une connexion refusée avant l'envoi ne note rien. Une réponse qui nomme un modèle sans tarif se chiffre au tarif du modèle demandé |
| ComfyUI | La voie locale sur carte graphique | Simulé seulement dans ce parcours |
| itch.io | La publication, par `butler` | Simulé ; la publication n'est pas dans l'objectif en cours |
| Blender, glTF-Validator | Des outils locaux, pas des adaptateurs : un chemin de fichier ou un nom de commande dans Réglages | Les scénarios les remplacent par des doublures (`tests/acceptance/acceptance_doublures.py`) |

## Les données

La base se décrit par ses migrations (`api/migrations`) ; ce qui y sert aux règles d'argent et de décision :

- `objets.decide_le` (073) : l'heure de la décision prise sur un objet, gardé ou jeté (« Déjà gardé à 10 h 12 » pour un
  second onglet) ; « Revenir dessus » l'efface.
- `evenements.detail` (033) : ce qu'un contrôle relit d'un événement, en JSON, sans jamais lire son texte ; l'alerte
  « Crédits Meshy à 80 % » y garde son mode et sa période : elle vient une fois par période et par mode. Chaque
  « Enregistrer » de Réglages y note les réglages qu'il a changés, par leur chemin, jamais une clé, et l'appareil qui
  l'a fait (`reglages.noter`) : un conflit dit l'heure de l'autre changement (`reglages.change_le`).
- `taches.attend_plafond` (034) : un travail dont la commande à Meshy passerait le plafond attend en file, sans
  tentative ni échec comptés ; la file ne le prend pas (`taches.attendre_le_plafond`), et la colonne garde le plafond
  qu'il attend de voir relevé. À chaque tour, le travail de fond relit ceux qui attendent (`plafond.liberer`) : il
  repart seul quand le plafond monte ou que la période change. Il ne réserve rien, et ne fait pas dire « L'app ne
  fabrique plus ».
- `objets.ajoute_a_la_main` (026) : un objet décrit par l'utilisateur (« + Ajouter un objet », `objets.ajouter`), pas
  proposé par Claude : sa ligne dit « Ajouté à la main », et « Reproposer la liste » ne l'efface jamais. Sa taille est
  « à la main » (`dimensions_json.source`, `lots.TAILLE_A_LA_MAIN`).
- `lots.liste_en_attente_json` (027) : la liste que Claude vient de reproposer, quand elle ferait perdre un choix fait
  sur la ligne d'un objet qu'elle ne repropose pas (`brief.choix_perdus`) ; elle attend « Reproposer »
  (`brief.appliquer_en_attente`) ou « Annuler » (`brief.oublier_en_attente`), et rien ne change avant. Valider la liste
  l'efface.
- `appareils` (035) : les appareils du réseau, un téléphone ou un autre ordinateur, chacun reconnu à son jeton (un cookie
  `HttpOnly`, `SameSite=Strict`, remis à sa première requête) que la table ne garde que haché (`appareils.hacher`) ; son
  état (en attente de l'ordinateur, accepté, refusé), son adresse et son navigateur, qui le font reconnaître. Retiré, il
  n'est plus là, et redemande l'accès s'il revient. Une demande en attente par adresse, `appareils.ATTENTES_MAX` au plus.
- `gestes` (025) : la clé tirée au clic par l'écran pour un geste qui ne laisse pas d'état à relire (« Dupliquer le
  projet », « + Ajouter un objet », en-tête Idempotency-Key) et ce qu'il a rendu, gardés 10 minutes
  (`gestes.GARDEE_MIN`) : le même clic envoyé deux fois rend la même chose. Une clé de plus de 200 caractères
  (`gestes.CLE_MAX`) est refusée sous son en-tête, jamais coupée.

## Les contournements

Un palliatif posé dans le code parce qu'il manque quelque chose en amont. Chacun a un marqueur
« Contournement C-nn » à chaque endroit du code où il agit.

| ID | Ce qui manque en amont | Le palliatif | On le retire quand | Version notée |
|---|---|---|---|---|
| C-01 | FastAPI 0.165.1 appelle get_logger d'opentelemetry-api avec ses arguments par position ; opentelemetry-api 1.46.0 (sorti le 4 déc. 2026) ne les accepte plus : chaque requête à l'API plante | opentelemetry-api fixé à la version d'avant dans `pyproject.toml` | une version de FastAPI ou d'opentelemetry-api qui s'accordent à nouveau (retirer la ligne, réinstaller, `make test` vert) | `opentelemetry-api==1.45.3` |

## Arborescence

```
api/            API FastAPI. Point d'entrée : api/main.py (app = create_app()).
  acces.py      L'intergiciel « d'où vient l'appel » (`AccesDesAppareils`) : chaque appel est l'ordinateur où tourne
                l'app, ou un appareil du réseau (`appareils.origine`). L'API ne croit X-Forwarded-For que d'un client
                direct en boucle locale (le mandataire de l'interface) et n'en lit que la dernière adresse ; sans elle,
                ou avec une dernière adresse en boucle locale, c'est l'ordinateur ; un client direct dont l'adresse est
                une IP hors de la boucle locale est toujours un appareil. L'ordinateur passe sans lecture de la base ;
                un appareil est reconnu à son jeton (`appareils.reconnaitre`), et tant que l'ordinateur ne l'a pas
                accepté, toute route sous /api lui répond 403 (« En attente de ton accord sur l'ordinateur »), sauf
                la santé et `/api/appareils/moi`, que lit sa page d'attente (`web/src/components/Acces.tsx`). Une
                route lit d'où vient son appel par la dépendance `Appareil` (`api/dependances.py`) : None pour
                l'ordinateur. uvicorn ne remplace pas l'adresse du client direct par celle de X-Forwarded-For
                (`proxy_headers=False`, `api/__main__.py`) : seul cet intergiciel la lit.
  config.py     Lecture/écriture de config.local.yaml (jamais de secret renvoyé en clair). `config.lu` : chaque réglage
                de la page par son chemin pointé, une clé par son empreinte, ce que la page de Réglages dit avoir lu.
                La lecture reste sûre (pyyaml, `yaml.safe_load`) ; l'écriture (`config.enregistrer`) relit le fichier
                « aller-retour » (ruamel.yaml, une dépendance de `pyproject.toml`) et n'y change que les valeurs
                touchées : les explications écrites à la main, leur place, les guillemets et la mise en forme
                restent ; une valeur nouvelle se range au bout de sa section ; sans fichier, l'écriture part de
                l'exemple et de ses explications. Le fichier garde les clés : sous Linux et macOS, il ne se lit que
                par le compte de l'utilisateur (`config.DROITS`, 600), écrit par un fichier temporaire créé
                directement avec ces droits puis renommé, et un fichier plus ouvert se resserre au démarrage de l'API
                et de `dev.py` (`config.resserrer`) ; sous Windows, rien n'est fait.
  periode.py    La période de Meshy : du jour de renouvellement réglé (du 1er au 28) au suivant, à l'heure de la
                machine, jamais en UTC. Une seule règle, `periode.debut` (le début de la période) et `periode.prochain`
                (le prochain renouvellement, le jour même compris), pour le menu, l'alerte des crédits, le compteur simulé
                et le plafond Meshy ; sans dépendance, l'adaptateur simulé de Meshy s'en sert aussi.
  chemins.py    Chemins de la base, de la config, des lots, des styles et de web/dist ; surchargeables par
                ATELIER_DB, ATELIER_CONFIG, ATELIER_LOTS, ATELIER_STYLES, ATELIER_WEB_DIST (tests, scripts).
  db.py         Connexion SQLite (atelier.db, WAL), migrations versionnées, découpage des scripts.
  migrations/   NNN_nom.sql, appliquées dans l'ordre, enregistrées dans la table `migrations`. Une migration qui a
                besoin du code de l'app (le début d'une demande, `taches.en_clair`, le nom du .zip d'un pack) a
                aussi son NNN_nom.py : sa fonction `migrer` passe juste après le .sql, dans la même transaction
                et le même flux (copie de la base avant, verrou, table `migrations`) ; un .py sans son .sql est
                refusé au démarrage. Le plus simple et le plus sûr : le code de l'app sert tel qu'il est, sans
                être redit en SQL, et le .sql reste lisible seul. La 024 défait ce que le .sql d'une 22 d'essai
                écrivait et que la 022 ne reconnaît pas (le titre du journal d'un travail, sa création, sa
                reprise), puis rejoue la part en Python de la 022 telle quelle (`db.executer_suite_en_python` ; son
                .sql ne fait rien) : une base qui a reçu une 22 d'essai, consignée, prend la règle d'aujourd'hui ;
                ailleurs, elle ne change rien.
  routes/       Un module par écran ou domaine ; chaque module expose `router = APIRouter(...)`.
                api/main.py découvre et monte automatiquement tous les modules de api/routes/ sous /api.
  services/     Logique métier réutilisée par les routes et le worker : taches.py (file ; 4 tentatives par travail,
                `taches.TENTATIVES`, sans lien avec les relances automatiques ; une fabrication
                ne se relance pas depuis sa tâche : elle repart depuis la carte de son objet ; une série du Look ne se
                relance plus une fois son objet parti du Look), evenements.py
                (journal et notifications), credits.py (solde Meshy, une seule source), outils.py (Blender,
                glTF-Validator, butler, Git LFS), style_yaml.py (chargeur de style.yaml), styles.py (écran Styles ; la
                planche en cours, `styles.planche_en_cours`, payée une fois ; la planche arrêtée sur une image ratée et son
                « Réessayer », `styles.planche_en_echec` ; les images d'inspiration ouvertes et
                vérifiées au dépôt),
                couts.py (coûts Meshy et Claude, dépense du mois, plafond), plafond.py (le plafond Meshy : le
                réglage, de 0 aux crédits mensuels, qui les suit tant qu'il n'est pas réglé, `plafond.regler` ; la dépense
                qui compte, `plafond.engage` : ce que l'app a payé à Meshy depuis le début de la période dans le mode en
                cours, plus ce que les travaux en file paieront ; un bouton qui le dépasserait le dit et ne se clique pas,
                et le clic est refusé dans la transaction du geste, `plafond.verifier` ; chaque commande le vérifie
                juste avant de partir, `plafond.attendre_si_depasse`, et au-delà son travail attend), workers.py (battement du worker,
                « L'app ne fabrique plus », la demande de relance que le lanceur lit), derniers_tests.py (le
                dernier test de chaque outil et service, gardé et daté ; « Tester » ce qui est tapé sans
                l'enregistrer ; passer Meshy ou Claude en réel demande un test réussi de cette clé en réel, gardé en
                empreinte sous `<service>.reel`, `derniers_tests.verifier_passage_en_reel`, et Réglages dit d'abord
                ce que coûte le service, d'après les tarifs de son adaptateur réel, `derniers_tests.questions_du_reel`), reprises.py (« Relancer les N travaux en échec » d'un outil réparé : refait
                chaque objet comme « Refaire », jamais en commandant), bandeaux.py (les bandeaux de l'accueil), a_valider.py (la notification d'un projet dont des objets
                attendent à la Validation : une par projet, qui suit chaque objet prêt et chaque décision),
                reglages.py (« Enregistrer » n'écrit que les réglages changés sur la page, d'après ce qu'elle dit avoir
                lu, `reglages.a_ecrire` ; un réglage changé des deux côtés est refusé (409) sous son champ, « Changé sur
                un autre appareil à 10 h 12 : 90 % », et rien n'est écrit ; une page envoyée entière, sans ce qu'elle
                a lu, s'écrit comme avant ; vérifier et écrire se font sous un même verrou, `reglages.VERROU`),
                generation.py (écran Fabrication d'un projet, travaux récents de Réglages, le prix de
                « Relancer » un travail qui commande à Meshy ou à Claude), references.py (écran
                Look : propositions, consigne, image donnée, lancement avec son prix et, dessous, ce que l'app peut commander
                seule ensuite, « Déjà lancé » ; le bouton
                « Choisir les looks » de l'étape Objets, avec son prix, qui valide la liste et demande ses séries ; la
                taille de chaque série notée à sa demande ; une seule règle, `serie_a_sa_taille`, pour ce que le Look
                montre et ce qui revient sans rien payer : une série se lit par son travail, reçue en entier ou
                arrêtée avec ce qu'elle a reçu, jamais en vol ; deux travaux ne partagent jamais un numéro de série), images_meshy.py (demander des
                images à Meshy sans jamais payer deux fois, ni recommander sans clic une image ratée ; chaque image
                compte dans les coûts dès sa commande, et en sort quand Meshy la rate ; une série commandée par une
                version d'avant compte les siennes à sa reprise), fabrication.py (voie code ; arrêter une fabrication en cours pour de bon ; aucun travail ne part
                pour un objet retiré), facons.py (la façon de fabriquer un objet et son prix, changer de façon
                après un échec ou un jet, l'histoire des fabrications d'un
                objet, le prix qu'un bouton affiche et que le clic vérifie, ce que l'app peut commander
                ensuite, ce que coûte une relance automatique, `facons.note_des_relances`), echecs.py (la cause
                d'un échec de fabrication, gardée avec elle, son motif en une phrase et sa notification, lue
                quand l'objet repart), lots.py
                (écran Projets : étape de chaque projet, ce qui l'attend, « À toi de jouer », filtres, archivage,
                retirer ou remettre un objet lancé, `est_lance`, la question de sa case disant ce qui est perdu,
                `ce_qui_est_perdu` ; la liste validée, `liste_validee`, d'après les objets et jamais d'après l'étape,
                qui fige la demande, le style et la liste), validation.py (écran Validation : vérifications,
                garder ou jeter avec son motif, revenir dessus ; une décision déjà prise ailleurs se dit avec son
                heure), avis.py (l'avis de l'IA, une fois par
                fabrication, son prix au plus et le plafond), essai.py (écran Essai : la scène, ses
                chevauchements, l'essai accepté), pack.py (écran Jeu : le
                pack selon le logiciel, sa vérification finale, son .zip, et « Terminé » à son téléchargement),
                gestes.py (la clé d'un clic : un geste sans état à relire, envoyé deux fois, ne se fait qu'une
                fois), objets.py (« + Ajouter un objet », `POST /lots/{id}/objets` : un nom et une taille, la façon de
                son type, la marque « ajouté à la main » ; avant la validation de la liste il la rejoint, ensuite il
                entre au Look avec sa première série, au prix du bouton, `objets.bouton` ; la façon dite avant le
                clic, `POST /lots/{id}/estimation-ajout` ; la ligne d'un objet pas encore parti à la Fabrication, sa
                façon et sa taille, `objets.ligne` et `objets.changer` : au Look, le même clic commande la série
                nouvelle de ses looks, au prix dit, ou retrouve sans rien payer celle qui l'attend à cette façon et à
                cette taille ; la taille donnée à la main, `lots.taille_a_la_main`, passe avant
                celle du style pour la consigne de ses images, les réglages de son script,
                `fabrication.params_de_taille`, sa finition et ses contrôles ; fait par script, une taille que son
                script ne sait pas faire est refusée avant de rien dépenser, `fabrication.taille_hors_script`),
                noms_de_fichiers.py (le nom de dossier et de .zip qu'un nom de projet donne, `nom_de_dossier`,
                sans dépendance : la migration 22 s'en sert, et une base s'ouvre sans `pipeline`),
                appareils.py (les appareils du réseau : d'où vient un appel, leur jeton haché, la demande d'accès que
                l'accueil de l'ordinateur montre, `appareils.bandeaux`, et la carte de Réglages, `appareils.carte` ;
                seul l'ordinateur accepte, refuse ou retire ; le chemin d'un outil ne se change ni ne se teste depuis
                un appareil, `appareils.CHEMIN_SUR_L_ORDINATEUR` : Réglages refuse « Tester » et « Utiliser », garde
                les chemins qu'il enverrait, et sa carte le dit, `verrou`), adresses.py (les adresses des pages que le serveur écrit, /projets/{id}/{mot de l'étape} : une
                seule table des mots des étapes), refus.py (le format des refus et la traduction des règles des
                modèles en phrases), accords.py (accorder un message avec le genre du nom d'un objet, que Claude
                donne avec la liste ; sans genre connu, une tournure sans accord). Les travaux ont un nom d'écran
                (`taches.LIBELLES`) et leurs erreurs se disent en français (`taches.en_clair`). L'empreinte d'un
                pack compte le logiciel, le nom du projet et les fichiers des objets.
  adapters/     Services externes : meshy/, claude/, comfyui/, itchio/. Chaque dossier a
                base.py (interface), simule.py, reel.py et __init__.py avec `get_<service>(config)`.
                Le simulé est le défaut ; il répond comme le vrai sans dépenser de crédits.
worker/         Worker : worker/main.py boucle sur la table `taches` (files gpu, meshy, blender, api ; limites
                relues dans la config) ; worker/handlers/<type>.py expose TYPE et run(tache, ctx). Une
                TacheDefinitive (outil absent, crédits insuffisants, étape non construite) échoue sans relance ; une
                commande qui passerait le plafond Meshy (`taches.AttendLePlafond`) remet son travail en file, sans
                tentative comptée, jusqu'à ce que `plafond.liberer` le laisse repartir.
pipeline/       Fabrication hors de l'app : blender.py lance Blender sans fenêtre (bpy_principal.py : generer,
                finir, rendre, apercus, exporter) ; finition.py (LOD, collision, exports), validate.py (12 contrôles, hors Blender),
                meta.py, rendu.py (5 vues), planche.py (planche de contact et vignette), pack_glb.py (fichier
                maître et .glb pour Godot, en Python pur ; dit aussi si un .glb reçu est entier), export_moteur.py (.fbx pour Unity et Unreal, puis
                leur mesure), modeles/ (AtelierCollisions.cs, le script d'import Unity mis dans le pack).
generators/     Générateurs code : un fichier par type (MANIFESTE + build), _base.py leur cadre commun,
                CONTRAT.md leur contrat. Livrés : scutum, gladius, pilum, amphore, colonne, caisse.
style/          Un dossier par style et par version : style/<code>/style.yaml (seule source des couleurs,
                matériaux, budgets, tolérances), board/ (planche de référence), inspiration/. Le style du
                thème pilote est livré (rome-stylise-v0) ; les autres sont créés par l'écran Styles.
assets/         Livrables gardés, un dossier par asset (Git LFS pour .blend, .glb, .fbx, .png).
reports/        Rapports de tests et planches par lot.
lots/           Travail des lots (ignoré par Git) ; lots/<id>/pack/<logiciel>/ prépare le pack de ce logiciel.
web/            Vite + React + TypeScript. web/src/adresses.ts (la même table des adresses /projets/…, et
                les renvois des anciennes adresses /lots/…). web/src/pages/<Ecran>/ par écran, web/src/components/
                (dont Champ.tsx, le champ commun : limite de saisie, compte des caractères, nombre vidé qui reste
                vide, refus sous le champ ; brouillon.ts, le brouillon gardé dans le navigateur (localStorage), un
                par écran et par projet (par objet pour sa taille), à chaque frappe, effacé quand il a servi : Créer,
                l'étape Objets, « Nouveau style » ; PagesInconnues.tsx ; titreOnglet.ts)
                pour le menu, la barre du haut, les fenêtres et les états ; web/src/api/ client typé ;
                main.tsx monte l'app sous un routeur « de données » (`createBrowserRouter`, une seule route qui porte
                les routes de `App`) : il sait retenir un changement de page. Quitter une page ou fermer une fenêtre
                dont des changements ne sont pas enregistrés (Réglages, « Modifier » et « Nouveau style » d'un style)
                demande « Enregistrer, abandonner ou rester ? » (`useQuitterSansPerdre` dans
                web/src/components/gardeDeSortie.ts, la question dans web/src/components/QuitterSansPerdre.tsx, posée
                à la place du contenu d'une fenêtre par `question` de `Fenetre`), et fermer l'onglet ou recharger,
                l'avertissement du navigateur ; les tests de l'interface montent l'app de même (`routeurDeTest`).
                web/e2e/ tests Playwright contre l'application réelle (cibles.spec.ts mesure, à 390 px, chaque cible
                de chaque écran : 44 × 44 px au moins, et une fenêtre posée au-dessus des barres du bas, ses
                boutons touchables ; brouillons.spec.ts tape, recharge et retrouve). Le jeton CSS --cible-doigt (0 sur ordinateur, 44 px jusqu'à
                1 000 px de large) porte la taille des cibles ; web/src/components/afficheur3d/clavier.ts tourne
                les vues 3D au clavier.
tests/          pytest : tests/api, tests/pipeline. Les tests qui exigent Blender sont marqués `@pytest.mark.blender`
                et sautés quand aucun Blender n'est configuré.
```

## Conventions

- Langue : identifiants et textes d'interface en français (comme la maquette et le cahier des charges) ;
  noms de tables et colonnes en français, snake_case.
- Dates en ISO 8601 UTC dans la base. Identifiants : entiers autoincrément, sauf les assets qui ont
  un `id` textuel `<THEME>_<CATEGORIE>_<Nom>_<Variante>`.
- L'API répond en JSON ; toute erreur, y compris une route inconnue, répond
  `{"erreur": "...", "detail": ...}` avec le bon code HTTP. Un refus qui vient d'un ou plusieurs champs porte
  aussi `champs` : chaque clé est le chemin pointé du champ dans la requête (`nom`, `palette`,
  `services.meshy.credits_mensuels`), chaque valeur la phrase à afficher sous ce champ, avec la règle et sa valeur
  (« 120 caractères au plus ») ; `erreur` est la phrase du champ, ou le compte des champs refusés. 422 pour une
  valeur hors règle, 409 quand elle se heurte à l'existant (un nom pris). Les 422 de validation passent par
  `refus.corps_du_refus` (`api/main.py`), un service refuse avec `refus.Refus` ; rien de ce qui a été envoyé ne
  ressort, et jamais « Valeurs invalides ».
- Tout ce qui dure plus d'une seconde devient une tâche (`taches.creer_tache`) ; la route répond 202 avec
  l'id de la tâche, l'interface interroge /api/taches/{id}, et le worker signale la fin par un événement.
- Un geste qui dépense ou qui change l'étape d'un objet vérifie et crée dans une seule transaction (`db.transaction`,
  un BEGIN IMMEDIATE) : relire l'état (« déjà demandé ? », « encore à valider ? »), puis créer la tâche
  (`taches.inserer_tache`), la fabrication ou la décision, ensemble ; le second envoi du même geste (double clic,
  deux onglets) rend ce qui est déjà demandé, ou le dit en clair, jamais une erreur 500 ni un second paiement. Les
  lectures de fichiers (le style, les scripts) se font avant la transaction, pour ne pas faire attendre le worker.
  Une fonction qui sert dans la transaction d'un autre geste a sa variante « dans » (`references.preparer_dans`).
- Un geste qui commande à Meshy vérifie le plafond Meshy dans la transaction où il se décide (`plafond.verifier`),
  avec ce qu'il coûte ; son bouton dit le dépassement et se grise (`desactive`). Une commande revérifie juste avant de
  partir (`plafond.attendre_si_depasse`) : au-delà, son travail attend, ce n'est pas un échec.
- Le texte d'un prix en crédits (« 24 crédits », « 1 crédit », « gratuit ») ne s'écrit qu'à un endroit,
  `lots.prix_texte`, pour chaque bouton, question, refus « Le prix a changé » et avertissement qui en dit un.
- Les seuils (budgets, tolérances) viennent du style du lot, jamais du code.
- Un écran ne lit que l'API ; pas de données inventées ; état vide ou erreur claire. Tout ce qui vient
  d'un adaptateur simulé est marqué « simulé » à l'écran.
- Contrat interface/API : `web/src/test/contrat.json` est généré depuis la vraie API par
  `python -m tests.api.contrat_web --ecrire` ; les tests de l'interface ne simulent l'API qu'avec ce
  fichier, et un test Python vérifie qu'il est à jour.
- Chemins de réglage (Blender, glTF-Validator, butler) : soit un chemin de fichier qui doit exister,
  soit un nom de commande résolu dans le PATH. Une seule règle pour tous les outils.
- Fichiers servis à l'interface (rendus, GLB, planches, archives) : uniquement sous `/api/fichiers/`.
- Plages de numéros de migrations réservées par chantier :
  000-009 socle (modèle de données A1) · 010-019 styles · 020-029 lots/brief ·
  030-039 file de tâches/coûts · 040-049 fabrication code · 050-059 références · 060-069 fabrication IA ·
  070-079 revue · 080-089 bibliothèque · 090-099 publication · 100-109 générateurs/accueil.
  Chaque migration est indépendante des suivantes (CREATE TABLE IF NOT EXISTS, une colonne par
  ALTER TABLE, jamais la même colonne dans deux migrations).
- Chemins de fichiers : lots/<lot_id>/ pour le travail d'un projet, assets/<THEME>/<id>/ pour les
  livrables gardés, reports/<lot_id>/ pour rapports et planches.

## Lancer et tester

Voir README.md : `python dev.py`, `pytest`, `npm --prefix web test`, `npm --prefix web run test:e2e`.
La suite complète : `make test` ; les scénarios : `make scenarios` ; la mémoire : `make memoire` (voir CLAUDE.md).

## Travailler à plusieurs sessions en parallèle

Deux sessions de travail (ou deux personnes) sur le dépôt se gênent à quatre endroits. Règles :

- **Un `git worktree` et une base par session** : `git worktree add ../atelier-3d-<jalon> -b <jalon>`, puis `ATELIER_DB`,
  `ATELIER_LOTS` et un port web (`--port-web`) propres à la session. Jamais deux serveurs de développement sur la même base.
- **Numéros de migration attribués par jalon** avant de commencer (plage dans ce fichier) ; jamais deux migrations du même numéro.
- **Fichiers générés** (`web/src/test/contrat.json`, `AUDIT-MAQUETTE.md`) : ne les régénérer qu'au moment de fusionner, en
  une fois, après avoir intégré l'autre branche.
- **Fichiers uniques** (`A-TRANCHER.md`, `routes.tsx`, `navigation.ts`) : modifier le moins possible, en petites touches, et fusionner
  souvent.
- Blender ne tourne qu'une fois à la fois sur la machine : on annonce avant de lancer les tests `blender`.
- Sauvegardes : `sauvegardes/` à côté de la base (copie avant chaque migration, copie quotidienne) ; ne pas l'envoyer sur git.
