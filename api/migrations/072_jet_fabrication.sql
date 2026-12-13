-- 072 · Validation : le jet d'une fabrication, gardé avec elle ({"le": date, "motif": code ou null}). L'histoire d'un
-- objet le relit quand l'objet a été refait depuis (une autre façon, une autre image) ; « Revenir dessus » l'efface.
ALTER TABLE essais ADD COLUMN jet_json TEXT;
