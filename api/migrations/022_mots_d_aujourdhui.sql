-- 022 · Les données d'avant parlent avec les mots d'aujourd'hui (jalon 3, « Les mêmes mots partout »).
--
-- Ne change que des données (UPDATE seulement) : chaque instruction ne vise que les textes que l'app d'avant écrivait,
-- et se rejoue sans rien changer à un texte d'aujourd'hui. La base est copiée avant toute migration (api/db.py).
-- Le texte brut d'une erreur d'avant (« MeshyEnRetard: … ») reste tel quel : ce n'est pas un texte de l'app.

-- 1. Les projets que Claude simulé avait nommés d'office (« Lot simulé 9cb4 ») -------------------------------------
-- Leur nom d'aujourd'hui : le début de leur demande (`lots.nom_provisoire`, ici en SQL), suivi de ce que le nom
-- ajoutait au nom proposé (« (copie) ») ; le nom choisi au crayon reste. Leurs notifications et leur journal le disent.
WITH a AS (
  SELECT id, nom, nom_propose, trim(besoin, ' ' || char(9) || char(10) || char(13)) AS d
  FROM lots WHERE nom_propose LIKE 'Lot simulé %'
), b AS (
  SELECT id, nom, nom_propose, d,
         rtrim(CASE WHEN instr(d, char(10)) > 0 THEN substr(d, 1, instr(d, char(10)) - 1) ELSE d END,
               ' ' || char(9) || char(13)) AS x
  FROM a
), c AS (
  SELECT id, nom, nom_propose, d,
         rtrim(CASE WHEN length(x) > 40 THEN
                 CASE WHEN instr(substr(x, 1, 41), ' ') > 0
                      THEN substr(x, 1, length(rtrim(substr(x, 1, 41), replace(substr(x, 1, 41), ' ', ''))) - 1)
                      ELSE substr(x, 1, 40) END
               ELSE x END, ' ,;:.!?-') AS debut
  FROM b
), p AS (
  SELECT id, nom, nom_propose,
         CASE WHEN debut <> '' AND length(debut) < length(rtrim(d, ' .!?')) THEN debut || '…'
              WHEN debut <> '' THEN debut
              ELSE 'Projet n° ' || id END AS provisoire
  FROM c
), noms AS (
  SELECT id, nom_propose AS ancien,
         CASE WHEN substr(nom, 1, length(nom_propose)) = nom_propose OR trim(nom) = '' THEN provisoire
              ELSE nom END AS nouveau
  FROM p
)
UPDATE evenements
SET titre = replace(titre, (SELECT ancien FROM noms WHERE noms.id = evenements.lot_id),
                    (SELECT nouveau FROM noms WHERE noms.id = evenements.lot_id)),
    texte = replace(texte, (SELECT ancien FROM noms WHERE noms.id = evenements.lot_id),
                    (SELECT nouveau FROM noms WHERE noms.id = evenements.lot_id))
WHERE lot_id IN (SELECT id FROM noms);

-- Le nom proposé d'office s'en va : le projet s'affiche par le début de sa demande, partout (en-tête, Projets,
-- recherche, liste des tâches) ; un nom qui le prolongeait (« … (copie) ») prend le début de la demande à sa place.
UPDATE lots SET nom = '' WHERE nom_propose LIKE 'Lot simulé %' AND nom = nom_propose;
WITH a AS (
  SELECT id, nom, nom_propose, trim(besoin, ' ' || char(9) || char(10) || char(13)) AS d
  FROM lots WHERE nom_propose LIKE 'Lot simulé %' AND nom <> '' AND substr(nom, 1, length(nom_propose)) = nom_propose
), b AS (
  SELECT id, nom, nom_propose, d,
         rtrim(CASE WHEN instr(d, char(10)) > 0 THEN substr(d, 1, instr(d, char(10)) - 1) ELSE d END,
               ' ' || char(9) || char(13)) AS x
  FROM a
), c AS (
  SELECT id, nom, nom_propose, d,
         rtrim(CASE WHEN length(x) > 40 THEN
                 CASE WHEN instr(substr(x, 1, 41), ' ') > 0
                      THEN substr(x, 1, length(rtrim(substr(x, 1, 41), replace(substr(x, 1, 41), ' ', ''))) - 1)
                      ELSE substr(x, 1, 40) END
               ELSE x END, ' ,;:.!?-') AS debut
  FROM b
), p AS (
  SELECT id, nom, nom_propose,
         CASE WHEN debut <> '' AND length(debut) < length(rtrim(d, ' .!?')) THEN debut || '…'
              WHEN debut <> '' THEN debut
              ELSE 'Projet n° ' || id END AS provisoire
  FROM c
)
UPDATE lots SET nom = (SELECT provisoire || substr(p.nom, length(p.nom_propose) + 1) FROM p WHERE p.id = lots.id)
WHERE id IN (SELECT id FROM p);
UPDATE lots SET nom_propose = '' WHERE nom_propose LIKE 'Lot simulé %';

-- Un titre qui nommait le projet par son numéro : « … · lot 3 » devient « … · Projet n° 3 ».
UPDATE evenements
SET titre = substr(titre, 1, length(titre) - length(' · lot ' || lot_id)) || ' · Projet n° ' || lot_id
WHERE lot_id IS NOT NULL AND substr(titre, -length(' · lot ' || lot_id)) = (' · lot ' || lot_id);

-- 2. Les notifications d'avant ---------------------------------------------------------------------------------
UPDATE evenements SET titre = 'Looks prêts' || substr(titre, length('Références prêtes') + 1)
WHERE substr(titre, 1, length('Références prêtes')) = 'Références prêtes';
UPDATE evenements SET texte = '1 objet : choisis son look'
WHERE texte = '1 objet : choisis une référence pour chacun';
UPDATE evenements SET texte = replace(texte, ' : choisis une référence pour chacun', ' : choisis un look pour chacun')
WHERE texte LIKE '% : choisis une référence pour chacun';
UPDATE evenements SET titre = 'À valider' || substr(titre, length('Revue prête') + 1)
WHERE substr(titre, 1, length('Revue prête')) = 'Revue prête';
UPDATE evenements SET titre = 'Prêt à valider' || substr(titre, length('Prêt pour la revue') + 1)
WHERE substr(titre, 1, length('Prêt pour la revue')) = 'Prêt pour la revue';

-- 3. Le journal des tâches : le nom de chaque travail en mots de l'écran (`taches.LIBELLES`) -----------------------
UPDATE evenements SET titre = 'Tâche « Proposition de la liste par Claude » ' || substr(titre, length('Tâche proposer_liste ') + 1)
WHERE substr(titre, 1, length('Tâche proposer_liste ')) = 'Tâche proposer_liste ';
UPDATE evenements SET titre = 'Tâche « Planche de style (images Meshy) » ' || substr(titre, length('Tâche planche_style ') + 1)
WHERE substr(titre, 1, length('Tâche planche_style ')) = 'Tâche planche_style ';
UPDATE evenements SET titre = 'Tâche « Fabrication par script (Blender) » ' || substr(titre, length('Tâche fabriquer_code ') + 1)
WHERE substr(titre, 1, length('Tâche fabriquer_code ')) = 'Tâche fabriquer_code ';
UPDATE evenements SET titre = 'Tâche « Images du look (Meshy) » ' || substr(titre, length('Tâche references_images ') + 1)
WHERE substr(titre, 1, length('Tâche references_images ')) = 'Tâche references_images ';
UPDATE evenements SET titre = 'Tâche « Versions du look (Blender) » ' || substr(titre, length('Tâche references_variantes ') + 1)
WHERE substr(titre, 1, length('Tâche references_variantes ')) = 'Tâche references_variantes ';
UPDATE evenements SET titre = 'Tâche « Objet 3D par IA (Meshy) » ' || substr(titre, length('Tâche generer_ia ') + 1)
WHERE substr(titre, 1, length('Tâche generer_ia ')) = 'Tâche generer_ia ';
UPDATE evenements SET titre = 'Tâche « Finition d''un objet fait par IA (Blender) » ' || substr(titre, length('Tâche finir_ia ') + 1)
WHERE substr(titre, 1, length('Tâche finir_ia ')) = 'Tâche finir_ia ';
UPDATE evenements SET titre = 'Tâche « Avis de l''IA (Claude) » ' || substr(titre, length('Tâche avis_ia ') + 1)
WHERE substr(titre, 1, length('Tâche avis_ia ')) = 'Tâche avis_ia ';
UPDATE evenements SET titre = 'Tâche « Préparation du pack » ' || substr(titre, length('Tâche preparer_pack ') + 1)
WHERE substr(titre, 1, length('Tâche preparer_pack ')) = 'Tâche preparer_pack ';
UPDATE evenements SET titre = 'Tâche « Tâche de test (échoue exprès) » ' || substr(titre, length('Tâche echec ') + 1)
WHERE substr(titre, 1, length('Tâche echec ')) = 'Tâche echec ';
UPDATE evenements SET titre = 'Tâche « Tâche de test (attend) » ' || substr(titre, length('Tâche attendre ') + 1)
WHERE substr(titre, 1, length('Tâche attendre ')) = 'Tâche attendre ';

-- L'avancement d'une tâche ne commence plus par le nom de son travail : son journal dit déjà lequel.
UPDATE evenements SET titre = substr(titre, length('proposer_liste : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('proposer_liste : ')) = 'proposer_liste : ';
UPDATE evenements SET titre = substr(titre, length('planche_style : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('planche_style : ')) = 'planche_style : ';
UPDATE evenements SET titre = substr(titre, length('fabriquer_code : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('fabriquer_code : ')) = 'fabriquer_code : ';
UPDATE evenements SET titre = substr(titre, length('references_images : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('references_images : ')) = 'references_images : ';
UPDATE evenements SET titre = substr(titre, length('references_variantes : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('references_variantes : ')) = 'references_variantes : ';
UPDATE evenements SET titre = substr(titre, length('generer_ia : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('generer_ia : ')) = 'generer_ia : ';
UPDATE evenements SET titre = substr(titre, length('finir_ia : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('finir_ia : ')) = 'finir_ia : ';
UPDATE evenements SET titre = substr(titre, length('avis_ia : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('avis_ia : ')) = 'avis_ia : ';
UPDATE evenements SET titre = substr(titre, length('preparer_pack : ') + 1)
WHERE type = 'tache_progression' AND substr(titre, 1, length('preparer_pack : ')) = 'preparer_pack : ';
UPDATE evenements SET titre = CASE titre
    WHEN 'proposer_liste' THEN 'Proposition de la liste par Claude'
    WHEN 'planche_style' THEN 'Planche de style (images Meshy)'
    WHEN 'fabriquer_code' THEN 'Fabrication par script (Blender)'
    WHEN 'references_images' THEN 'Images du look (Meshy)'
    WHEN 'references_variantes' THEN 'Versions du look (Blender)'
    WHEN 'generer_ia' THEN 'Objet 3D par IA (Meshy)'
    WHEN 'finir_ia' THEN 'Finition d''un objet fait par IA (Blender)'
    WHEN 'avis_ia' THEN 'Avis de l''IA (Claude)'
    WHEN 'preparer_pack' THEN 'Préparation du pack' END
WHERE type = 'tache_progression' AND titre IN ('proposer_liste', 'planche_style', 'fabriquer_code', 'references_images',
                                              'references_variantes', 'generer_ia', 'finir_ia', 'avis_ia', 'preparer_pack');

-- Ce que l'avancement disait avec des mots d'avant.
UPDATE evenements SET titre = 'Construction par son script'
WHERE type = 'tache_progression' AND titre LIKE 'génération : generators/%';
UPDATE evenements SET titre = 'Import de l''objet 3D reçu de Meshy'
WHERE type = 'tache_progression' AND titre = 'import : l''objet 3D reçu de Meshy';
UPDATE evenements SET titre = 'Finition : échelle, nettoyage, textures, niveaux de détail, collision, fichiers'
WHERE type = 'tache_progression' AND titre = 'finition : échelle, débris, textures, LOD, collision, export';
UPDATE evenements SET titre = 'Finition : échelle, matériaux du style, niveaux de détail, collision, fichiers'
WHERE type = 'tache_progression' AND titre = 'finition : échelle, matériaux du style, LOD, collision, export';
UPDATE evenements SET titre = 'Contrôles : les vérifications du cahier des charges'
WHERE type = 'tache_progression' AND titre = 'tests : les contrôles du cahier des charges';
UPDATE evenements SET titre = 'Rendus : 5 vues et planche de contact'
WHERE type = 'tache_progression' AND titre = 'rendus : 5 vues et planche de contact';
UPDATE evenements SET titre = 'Prêt à valider'
WHERE type = 'tache_progression' AND titre = 'prêt pour la revue';
UPDATE evenements SET titre = replace(replace(titre, ' variantes à rendre', ' versions à dessiner'),
                                      ' variante à rendre', ' version à dessiner')
WHERE type = 'tache_progression' AND (titre LIKE 'Blender : % variantes à rendre' OR titre LIKE 'Blender : % variante à rendre');
UPDATE evenements SET titre = 'versions dessinées'
WHERE type = 'tache_progression' AND titre = 'variantes rendues';
UPDATE evenements SET titre = replace(titre, ', finition en file', ', la finition suit')
WHERE type = 'tache_progression' AND titre LIKE '%, finition en file';

-- Ce que disaient la création, la reprise et l'arrêt d'une tâche.
UPDATE evenements SET texte = 'Elle attend son tour.'
WHERE type = 'tache_creee' AND texte LIKE 'File %.';
UPDATE evenements SET texte = 'Elle était en cours quand l''app s''est arrêtée ; elle repart du début.'
WHERE type = 'tache_reprise' AND texte LIKE 'Elle était en cours (verrou %) ; elle repart du début.';
UPDATE evenements SET texte = replace(texte, 'arrêt du worker', 'arrêt du travail de fond')
WHERE type = 'tache_remise_en_attente' AND texte LIKE '%arrêt du worker%';

-- 4. Le journal d'un projet ------------------------------------------------------------------------------------
UPDATE evenements SET texte = substr(texte, 1, length(texte) - length(' objets classés et routés.')) || ' objets proposés.'
WHERE type = 'liste_proposee' AND texte LIKE '% objets classés et routés.';
UPDATE evenements SET titre = 'Projet créé : ' || substr(titre, 5, length(titre) - 9)
WHERE type = 'lot_cree' AND titre LIKE 'Lot % créé';
UPDATE evenements SET titre = 'Projet dupliqué : ' || substr(titre, 5, length(titre) - 13)
WHERE type = 'lot_duplique' AND titre LIKE 'Lot % dupliqué';
UPDATE evenements SET titre = 'Liste validée : ' || substr(titre, length('Brief validé : ') + 1)
WHERE type = 'brief_valide' AND substr(titre, 1, length('Brief validé : ')) = 'Brief validé : ';
UPDATE evenements SET texte = replace(texte, ' passent en voie code.', ' se font maintenant par script.')
WHERE type = 'script_detecte' AND texte LIKE '% passent en voie code.';
-- Un objet d'avant n'a pas de genre connu : ses messages se disent sans accord (« « Amphore » : objet gardé »).
UPDATE evenements SET titre = '« ' || substr(titre, 1, length(titre) - length(' gardé')) || ' » : objet gardé'
WHERE type = 'objet_garde' AND titre LIKE '% gardé' AND titre NOT LIKE '« %';
UPDATE evenements SET titre = '« ' || substr(titre, 1, length(titre) - length(' jeté')) || ' » : objet jeté'
WHERE type = 'objet_jete' AND titre LIKE '% jeté' AND titre NOT LIKE '« %';
UPDATE evenements SET titre = '« ' || substr(titre, 1, length(titre) - length(' retiré du projet')) || ' » : objet retiré du projet'
WHERE type = 'objet_retire' AND titre LIKE '% retiré du projet' AND titre NOT LIKE '« %';
UPDATE evenements SET titre = '« ' || substr(titre, 1, length(titre) - length(' remis dans le projet')) || ' » : objet remis dans le projet'
WHERE type = 'objet_remis' AND titre LIKE '% remis dans le projet' AND titre NOT LIKE '« %';

-- 5. Les liens : les adresses /lots/… deviennent /projets/…, avec le mot de chaque étape ; les paramètres restent ---
UPDATE evenements
SET lien = replace(replace(replace(replace('/projets/' || substr(lien, length('/lots/') + 1),
             '/brief', '/objets'), '/references', '/look'), '/generation', '/fabrication'), '/revue', '/validation')
WHERE substr(lien, 1, length('/lots/')) = '/lots/';
UPDATE evenements SET lien = '/projets' || substr(lien, length('/lots') + 1)
WHERE lien = '/lots' OR substr(lien, 1, length('/lots?')) = '/lots?';
-- La page des scripts n'existe pas encore : une notification ne mène pas à une page vide.
UPDATE evenements SET lien = NULL WHERE lien = '/generateurs';

-- 6. Pourquoi un objet se fabrique ainsi, en mots simples (`routage`) --------------------------------------------
UPDATE objets SET raison_voie = CASE voie
    WHEN 'ia' THEN 'Fait par IA, à ta demande'
    WHEN 'code' THEN 'Fait par script, à ta demande'
    WHEN 'a_creer' THEN 'À créer, à ta demande'
    ELSE raison_voie END
WHERE raison_voie = 'Voie choisie à la main';
UPDATE objets SET raison_voie = 'Un script sait le construire'
WHERE raison_voie = 'Un script sait le construire d''un seul tenant';
UPDATE objets SET raison_voie = 'Fait par IA' WHERE raison_voie = 'Fait par IA, d''un seul tenant';
UPDATE objets SET raison_voie = 'Aucun script ne sait le construire : fais-le écrire par Claude Code, ou passe-le par IA'
WHERE raison_voie IN ('Aucun générateur pour ce type : à écrire avec Claude Code, ou passer en voie IA',
                      'Aucune règle de routage ne s''applique : à écrire avec Claude Code, ou passer en voie IA');
UPDATE objets SET raison_voie = 'Aucun script ne sait construire « '
       || substr(raison_voie, instr(raison_voie, '« ') + 2, instr(raison_voie, ' »') - instr(raison_voie, '« ') - 2)
       || ' » : fais-le écrire par Claude Code, ou passe l''objet par IA'
WHERE raison_voie LIKE '% pièces, dont « % » sans générateur : à écrire avec Claude Code, ou passer en voie IA';
UPDATE objets SET raison_voie = 'Déjà dans ta bibliothèque : rien à fabriquer'
WHERE raison_voie LIKE 'Déjà dans ta bibliothèque (lot %) : réutilisée telle quelle';
UPDATE objets SET raison_voie = replace(replace(raison_voie, ' en code', ' par script'), ' en IA', ' par IA')
WHERE raison_voie LIKE '% pièces : % en code, % en IA';

-- 7. Les messages de l'app gardés avec une tâche ou un rapport ----------------------------------------------------
UPDATE taches SET erreur = replace(erreur, 'le lot n''a pas de style : choisis-en un dans le Brief',
                                   'le projet n''a pas de style : choisis-en un à l''étape Objets')
WHERE erreur LIKE '%le lot n''a pas de style : choisis-en un dans le Brief%';
UPDATE taches SET erreur = replace(erreur, 'objet 3D de Meshy introuvable : relance sa génération',
                                   'l''objet 3D reçu de Meshy est introuvable : refais l''objet')
WHERE erreur LIKE '%objet 3D de Meshy introuvable : relance sa génération%';
UPDATE taches SET erreur = replace(erreur, 'image de référence introuvable : choisis-en une autre aux Références',
                                   'l''image du look est introuvable : choisis-en une autre au Look')
WHERE erreur LIKE '%image de référence introuvable : choisis-en une autre aux Références%';
UPDATE taches SET erreur = replace(erreur, 'images de référence impossibles', 'images du look impossibles')
WHERE erreur LIKE '%images de référence impossibles%';
UPDATE taches SET erreur = replace(replace(erreur, 'aucune variante ne se construit', 'aucune version ne se construit'),
                                   'variantes impossibles :', 'versions impossibles à dessiner :')
WHERE erreur LIKE '%aucune variante ne se construit%' OR erreur LIKE '%variantes impossibles :%';
UPDATE essais SET rapport_tests_json = replace(rapport_tests_json, 'à juger en revue', 'à juger à l''œil')
WHERE rapport_tests_json LIKE '%à juger en revue%';
