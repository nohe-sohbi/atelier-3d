-- 070 · Validation : le motif d'un objet jeté (« Jeté · Proportions ») et le moment du jet, effacés par « Revenir
-- dessus ». Les demandes de liste à Claude citent les objets jetés avec un motif dans le même style, les plus récents.
ALTER TABLE objets ADD COLUMN motif_jet TEXT;
ALTER TABLE objets ADD COLUMN jete_le TEXT;
