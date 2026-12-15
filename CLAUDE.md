# Atelier 3D

Application locale pour fabriquer une bibliothèque d'assets 3D de jeu : un brief devient
une liste d'objets ; chaque objet est fabriqué (script Blender, Meshy, ComfyUI ou import CC0),
fini, testé, rendu, jugé en revue, puis rangé en bibliothèque et publié.

## Avant de toucher à l'app

1. Lis PRODUIT.md (ce que l'app est, l'objectif en cours, le parcours et ses règles, les chantiers), et la fiche de
   l'idée que tu construis quand il y en a une (dossier fiches/).
2. Lis ARCHITECTURE.md (les services, les modules et leurs frontières, les contrats avec l'extérieur, les conventions).
3. Si ton changement contredit cette mémoire, mets-la à jour dans le même changement.
4. `make memoire` doit finir sur « La mémoire dit vrai. ».

## Pile

- API : Python 3.12, FastAPI, SQLite (atelier.db) avec migrations versionnées.
- Interface : React + TypeScript (Vite), servie en local.
- Travaux longs : file de tâches en base, exécutée par un worker Python.
- Blender 5.2 LTS sans fenêtre : blender -b --factory-startup -P <script> -- <arguments>.
- Modèle des écrans : la maquette dans docs/maquette/ ; lire d'abord son README.md.
- Cahier des charges : docs/cahier-des-charges/ ; son README.md dit quel fichier fait foi.

## Règles

- Un écran est branché sur de vraies données dès qu'il est construit ; jamais de
  fausses données dans l'interface.
- Meshy, API Claude, ComfyUI, itch.io : un adaptateur réel et un adaptateur simulé
  avec la même interface ; le simulé est le défaut (config.local.yaml).
- 1 unité Blender = 1 mètre. Haut = +Z, face avant = -Y.
- Nommage des assets : <THEME>_<CATEGORIE>_<Nom>\_<Variante>, ex. ROM_PROP_Scutum_A.
- Couleurs, matériaux, budgets et tolérances viennent du fichier de style, jamais en dur.
- Un générateur code = un fichier dans generators/ avec un MANIFESTE et build(params).
- Rejouable : mêmes paramètres = même résultat.
- Quand un test échoue, on corrige le code, jamais le seuil.
- Secrets et chemins dans config.local.yaml, non versionné.
- Chaque changement : commit sur une branche `claude/*`, push, PR vers main. Nohé l'essaie et la fusionne :
  sa fusion valide le changement. Jamais de commit direct sur main.
- docs/ est en lecture seule : une décision se change avec Nohé, jamais dans le code. La mémoire du projet vit donc
  à la racine (PRODUIT.md, ARCHITECTURE.md), vérifiée par `make memoire` (`scripts/memoire.py`, une copie à
  l'identique du contrôle de la méthode : seul son bloc « Réglages » est propre au projet).

## Fini veut dire

Les tests automatiques passent, les scénarios aussi, et la fonctionnalité s'utilise depuis son écran.

## Les scénarios (tests/acceptance/)

Chaque scénario prouve une phrase sur ce que fait l'app (`@phrase("C-01", "…", statut=…)`), en jouant la vraie app
comme l'interface : l'API FastAPI réelle par son client de test, le worker réel poussé tour par tour, une base et
des dossiers neufs par scénario. Ils sont la définition de « fini ».

- Tout jouer (la preuve) : `make scenarios`. Quelques phrases, par identifiant exact (rapport « Partiel ») :
  `make scenarios PHRASES="C-01 V-02"`. Sans make : `.venv/bin/python -m tests.acceptance.acceptance_lanceur C-01`.
- Le rapport en français s'affiche et s'écrit dans `reports/scenarios.md`.
- La suite complète : `make test` (ruff, pytest, vitest, scénarios, mémoire). Le bout en bout dans un navigateur :
  `make e2e`.
- Statuts : `observed` (ce que l'app faisait quand on l'a décrit), `validated` (une PR fusionnée l'a voulu),
  `rejected` (Nohé a dit non : sa note est dans le scénario, le test garde le défaut jusqu'à sa correction).
- Verrou : on ne modifie jamais un `scenarios_*` ni un `acceptance_*` pour faire passer un changement : on corrige
  le code. Un commit qui les change, ou qui change une ligne du Makefile, d'un package.json ou d'un workflow qui parle
  des scénarios, porte la ligne `Acceptance-Lock: <quoi>` dans son dernier bloc. La garde le vérifie :
  `tests/acceptance/acceptance_guard.sh origin/main` (en CI sur chaque PR, job « Garde des scénarios »). Ce qu'elle
  ne couvre pas : une PR peut réécrire son propre workflow et sauter la garde, et un job sauté compte comme réussi ;
  seule une garde définie hors de la PR (`pull_request_target`) fermerait ce trou.
- Isolation : le lanceur joue pytest dans un processus à part, avec `tests/acceptance/acceptance_pytest.ini`, sans le
  conftest du projet, sans greffon chargé d'office ni variable `PYTEST_*`, et le banc pour seul greffon.
- Réglages de l'app changés par le banc : les chemins (`ATELIER_DB`, `ATELIER_CONFIG`, `ATELIER_LOTS`,
  `ATELIER_STYLES`, `ATELIER_GENERATEURS`, copies de `style/` et `generators/`), le chemin de Blender (« blender »),
  l'attente avant une relance du worker (0 s au lieu de 5 s ; le nombre de tentatives est gardé) et, pour un scénario
  qui la dit (`atelier.nous_sommes_le("2026-12-14 10:00")`, à l'heure de la machine), la date et l'heure de l'app
  entière, API et travail de fond, par time-machine (dépendance de développement) : l'heure part de là puis avance
  d'elle-même ; les autres scénarios gardent l'heure réelle.
- Services extérieurs : Meshy, l'API Claude, ComfyUI et itch.io restent en mode simulé, le défaut de l'app
  (`config.local.yaml`) ; leurs adaptateurs réels ne sont pas joués. Blender et glTF-Validator sont doublés en tête du
  PATH (`tests/acceptance/acceptance_doublures.py`) : l'objet fini est une boîte à la taille visée (une boîte par
  pièce déclarée pour un objet fait par script), et l'export pour Unity ou Unreal (« exporter ») écrit un faux .fbx qui porte
  les noms demandés. Aucun réseau pendant un scénario. Chez Nohé, l'app lance le vrai
  Blender 5.2 indiqué dans Réglages.
- Le banc tourne sous Linux et macOS (doublures en scripts shell) ; pas sous Windows.
