-- 023 · Objets : le genre de leur nom (« f » : une amphore, « m » : un tonneau), que Claude donne avec chaque objet de
-- la liste. Les messages qui nomment un objet s'accordent avec lui (« Amphore gardée dans Port de pêche ») ; inconnu
-- (objets d'avant, objets ajoutés à la main), ils se disent sans accord (« « Amphore » : objet gardé »).
ALTER TABLE objets ADD COLUMN genre_nom TEXT CHECK (genre_nom IN ('f', 'm'));
