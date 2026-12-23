/* Ce que les champs communs (Champ.tsx) partagent avec les écrans : la règle d'un nombre tapé, le compte des
   caractères, et la descente jusqu'au premier champ en erreur. */

/** Ce qu'un nombre vide ou mal tapé refuse. */
export const INDIQUE_UN_NOMBRE = "Indique un nombre";

/** Le nombre de caractères tel que l'API le compte : un caractère accentué en vaut un. */
export function nombreDeCaracteres(texte: string): number {
  return Array.from(texte).length;
}

/** Le nombre tapé, ou null quand le champ est vide ou mal tapé (« 1,5 » et « 1.5 » se valent). */
export function lireNombre(texte: string, entier = false): number | null {
  const net = texte.replace(/[\s\u00a0\u202f]/g, "").replace(",", ".");
  const motif = entier ? /^-?\d+$/ : /^-?\d+(\.\d+)?$/;
  return motif.test(net) ? Number(net) : null;
}

export function ecrireNombre(valeur: number | null): string {
  return valeur === null ? "" : String(valeur).replace(".", ",");
}

/** Descend jusqu'au premier champ en erreur d'un formulaire et lui donne le focus : appelé une fois le refus affiché. */
export function allerAuPremierChampEnErreur(
  dans: ParentNode = document,
): boolean {
  const champ = dans.querySelector<HTMLElement>('[aria-invalid="true"]');
  if (!champ) return false;
  champ.scrollIntoView?.({ block: "center", behavior: "smooth" });
  champ.focus({ preventScroll: true });
  return true;
}

/** Descend jusqu'à un message (un refus qui ne vient pas d'un champ, dit près du bouton qui l'a provoqué). */
export function allerA(element: HTMLElement | null) {
  element?.scrollIntoView?.({ block: "center", behavior: "smooth" });
}
