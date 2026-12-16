-- 025 · Les gestes qui ne laissent pas d'état à relire (« Dupliquer le projet ») : la clé que l'écran tire au clic
-- (en-tête Idempotency-Key) et ce que le geste a rendu, gardés quelques minutes ; un second envoi du même clic (un
-- double clic, un envoi répété) rend la même chose au lieu de refaire le geste.
CREATE TABLE IF NOT EXISTS gestes (
  cle     TEXT NOT NULL,
  geste   TEXT NOT NULL,
  reponse TEXT NOT NULL,
  cree_le TEXT NOT NULL,
  PRIMARY KEY (cle, geste)
);
CREATE INDEX IF NOT EXISTS idx_gestes_cree_le ON gestes(cree_le);
