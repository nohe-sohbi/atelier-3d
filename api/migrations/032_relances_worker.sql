-- 032 · « L'app ne fabrique plus » : « Relancer » enregistre ici une demande. Le lanceur (dev.py) la lit dans la
-- boucle où il surveille ses processus, relance le worker et remet son compteur de relances à zéro ; `lue_le` dit
-- qu'elle a été prise. Lancée sans le lanceur, l'API relance le worker elle-même et marque la demande lue.
CREATE TABLE IF NOT EXISTS relances_worker (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  demandee_le TEXT NOT NULL,
  lue_le      TEXT
);
