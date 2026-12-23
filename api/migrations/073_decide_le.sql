-- 073 · Validation : l'heure de la décision prise sur un objet (gardé ou jeté), pour qu'un second onglet entende
-- « Déjà gardé à 10 h 12 » ; « Revenir dessus » l'efface. Les objets déjà décidés la prennent du dernier « gardé » ou
-- « jeté » de leur journal, à défaut de la date de leur jet.
ALTER TABLE objets ADD COLUMN decide_le TEXT;
UPDATE objets SET decide_le = COALESCE(
  (SELECT MAX(e.date) FROM evenements e
    WHERE e.objet_id = objets.id
      AND e.type = CASE objets.etape WHEN 'garde' THEN 'objet_garde' ELSE 'objet_jete' END),
  jete_le
)
WHERE etape IN ('garde', 'rejete');
