-- 031 · Réglages : le dernier test de chaque outil (Blender, vérificateur de fichiers, butler, Git LFS) et de chaque
-- service (Meshy, API Claude, ComfyUI, itch.io), daté. `valeur` dit ce que le test a éprouvé : le chemin enregistré
-- d'un outil ; pour un service, l'empreinte de ses réglages, jamais sa clé. Une pastille n'est verte que si le test
-- gardé a porté sur la valeur enregistrée. `ok` : 1 réussi, 0 raté, NULL quand rien n'a été éprouvé.
CREATE TABLE IF NOT EXISTS derniers_tests (
  nom      TEXT PRIMARY KEY,
  valeur   TEXT NOT NULL DEFAULT '',
  ok       INTEGER,
  etat     TEXT NOT NULL,
  message  TEXT NOT NULL DEFAULT '',
  details  TEXT,
  teste_le TEXT NOT NULL
);
