-- 033 · Le détail d'un événement, en JSON (`evenements.detail`) : ce qu'un contrôle relit d'un événement, sans jamais
-- lire son texte. L'alerte « Crédits Meshy à 80 % » y garde le mode de Meshy (« simule » ou « reel ») et la période
-- où elle est venue : elle se compte par période de renouvellement et par mode. Les événements d'avant n'en ont pas.
ALTER TABLE evenements ADD COLUMN detail TEXT;
