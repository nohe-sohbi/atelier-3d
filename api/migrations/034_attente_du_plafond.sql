-- 034 · Un travail qui attend le plafond Meshy (`taches.attend_plafond`) : sa commande ferait passer la période
-- au-dessus du plafond. Il reste en file, sans tentative ni échec comptés, et la file ne le prend pas ; la colonne
-- garde le plafond, en crédits, qu'il attend de voir relevé (la carte de son objet le dit : « Plafond Meshy atteint :
-- 50 crédits ce mois · Réglages »). Il repart seul quand le plafond monte ou que la période change. NULL : il n'attend
-- pas le plafond.
ALTER TABLE taches ADD COLUMN attend_plafond INTEGER;
