import { useEffect } from "react";

export const NOM_APP = "Atelier 3D";

/** Le titre de l'onglet du navigateur : la page, puis le projet quand il y en a un, puis l'app :
 *  « Validation · Port de pêche — Atelier 3D », « Projets — Atelier 3D ». */
export function titreOnglet(
  ...morceaux: Array<string | null | undefined>
): string {
  const page = morceaux
    .filter((m): m is string => Boolean(m?.trim()))
    .join(" · ");
  return page ? `${page} — ${NOM_APP}` : NOM_APP;
}

/** Donne son titre à l'onglet tant que la page est ouverte. */
export function useTitreOnglet(...morceaux: Array<string | null | undefined>) {
  const titre = titreOnglet(...morceaux);
  useEffect(() => {
    document.title = titre;
  }, [titre]);
}
