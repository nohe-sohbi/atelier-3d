/** Au clavier, une vue 3D (l'objet de la Validation, la scène de l'Essai) se tourne avec les flèches gauche et droite
 *  quand elle a le focus : de tant de degrés par appui. */
export const PAS_CLAVIER_DEGRES = 15;

/** De combien une touche tourne la vue, en degrés (positif : vers la gauche, comme un glissé vers la droite) ; 0 pour
 *  une autre touche, qui garde son rôle. */
export function rotationDeLaTouche(touche: string): number {
  if (touche === "ArrowLeft") return PAS_CLAVIER_DEGRES;
  if (touche === "ArrowRight") return -PAS_CLAVIER_DEGRES;
  return 0;
}
