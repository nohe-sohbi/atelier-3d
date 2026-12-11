-- 040 · Fabrication : pourquoi une fabrication a échoué. La cause se décide là où l'erreur est connue (Blender
-- introuvable, délai dépassé à chaque tentative, fichier reçu abîmé, contrôles ratés…) et se garde ici, en JSON :
-- {"cause": "blender_arrete", "etape": "finition"}. L'écran et la notification en tirent la même phrase ; le texte
-- brut de l'outil reste dans essais.erreur. NULL : une fabrication échouée avant cette migration, sans cause.
ALTER TABLE essais ADD COLUMN echec_json TEXT;
