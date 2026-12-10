-- 061 · Essai : le jour où l'essai a été accepté (« Essai accepté le 9 déc. »), posé par « Récupérer pour mon jeu »,
-- effacé quand l'essai ne vaut plus (lots.oublier_essai).
ALTER TABLE lots ADD COLUMN essai_accepte_le TEXT;
