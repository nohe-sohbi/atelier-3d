-- 041 · Fabrication : depuis quand une fabrication en est à son étape (finition, contrôles, rendus). La carte de
-- l'objet dit où il en est et depuis quand. NULL : avant la finition, l'étape se date par le travail mis en file
-- (le lancement pour « Script » et « Meshy », la livraison de Meshy pour « Import »).
ALTER TABLE essais ADD COLUMN etape_le TEXT;
