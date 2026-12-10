-- 090 · Le pack d'un projet (écran Jeu) : le logiciel choisi pour le projet, et un pack par projet et par logiciel.
-- empreinte : le logiciel et les fichiers des objets au moment de la préparation ; un pack dont l'empreinte n'est plus
-- celle du projet n'est ni montré prêt ni servi. telecharge_le : le dernier téléchargement du .zip (« Terminé »).
ALTER TABLE lots ADD COLUMN logiciel TEXT NOT NULL DEFAULT 'aucun'
  CHECK (logiciel IN ('aucun','godot','unity','unreal'));

CREATE TABLE IF NOT EXISTS packs (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  lot_id            INTEGER NOT NULL REFERENCES lots(id) ON DELETE CASCADE,
  logiciel          TEXT NOT NULL CHECK (logiciel IN ('aucun','godot','unity','unreal')),
  empreinte         TEXT NOT NULL DEFAULT '',
  etat              TEXT NOT NULL DEFAULT 'preparation' CHECK (etat IN ('preparation','pret','echec')),
  tache_id          INTEGER REFERENCES taches(id) ON DELETE SET NULL,
  objets_faits      INTEGER NOT NULL DEFAULT 0,
  objets_total      INTEGER NOT NULL DEFAULT 0,
  contenu_json      TEXT,
  verification_json TEXT,
  zip               TEXT,
  nom_zip           TEXT,
  nb_fichiers       INTEGER NOT NULL DEFAULT 0,
  poids_octets      INTEGER NOT NULL DEFAULT 0,
  erreur_json       TEXT,
  cree_le           TEXT NOT NULL,
  maj_le            TEXT NOT NULL,
  pret_le           TEXT,
  telecharge_le     TEXT,
  UNIQUE (lot_id, logiciel)
);
CREATE INDEX IF NOT EXISTS idx_packs_lot ON packs(lot_id);
