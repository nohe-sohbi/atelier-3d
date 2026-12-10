-- 071 · Validation : l'avis de l'IA, une fois par fabrication. essais.avis_ia (000) garde l'avis prêt, en JSON ;
-- avis_tache_id est la tâche qui le demande (en attente, en cours ou en échec).
ALTER TABLE essais ADD COLUMN avis_tache_id INTEGER;
