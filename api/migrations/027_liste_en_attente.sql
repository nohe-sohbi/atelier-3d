-- 027 · La liste reproposée qui attend une réponse : quand la liste que Claude vient de proposer ferait perdre un choix
-- fait sur la ligne d'un objet qu'elle ne repropose pas (un objet décoché, passé d'une autre façon ou redimensionné),
-- elle attend ici « Reproposer » ou « Annuler » (sa liste, et la demande qui l'a donnée), et rien ne change avant.
-- Vide sinon : les projets déjà là n'attendent rien.
ALTER TABLE lots ADD COLUMN liste_en_attente_json TEXT;
