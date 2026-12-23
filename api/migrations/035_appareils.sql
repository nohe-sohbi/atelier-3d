-- 035 · Les appareils du réseau : un téléphone ou un autre ordinateur qui ouvre l'app par l'interface ouverte au réseau
-- (`python dev.py --reseau`). L'app ne le sert qu'une fois accepté sur l'ordinateur où elle tourne. Chacun a un jeton,
-- remis dans un cookie à sa première requête et gardé ici haché (`jeton` : son empreinte SHA-256 ; le jeton lui-même
-- n'est écrit nulle part). `etat` : « en_attente » (sa demande d'accès attend l'ordinateur), « accepte » ou « refuse » ;
-- retiré, il n'est plus là, et redemande l'accès. `adresse` et `navigateur` le font reconnaître sur l'ordinateur ;
-- `vu_le` : sa dernière venue. Ajoute sans rien effacer.
CREATE TABLE IF NOT EXISTS appareils (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  jeton      TEXT NOT NULL UNIQUE,
  etat       TEXT NOT NULL DEFAULT 'en_attente' CHECK (etat IN ('en_attente', 'accepte', 'refuse')),
  adresse    TEXT NOT NULL DEFAULT '',
  navigateur TEXT NOT NULL DEFAULT '',
  demande_le TEXT NOT NULL,
  decide_le  TEXT,
  vu_le      TEXT
);
CREATE INDEX IF NOT EXISTS idx_appareils_etat ON appareils(etat, demande_le);
