-- 026 · Objets ajoutés à la main : un objet décrit par l'utilisateur (« + Ajouter un objet » : un nom, une taille), pas
-- proposé par Claude. Sa ligne le dit (« Ajouté à la main »), et « Reproposer la liste » ne l'efface jamais. Les objets
-- déjà là viennent tous d'une liste de Claude : 0.
ALTER TABLE objets ADD COLUMN ajoute_a_la_main INTEGER NOT NULL DEFAULT 0;
