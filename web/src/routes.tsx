import type { ReactElement } from "react";
import { MOTS_DES_ETAPES, PROJETS } from "./adresses";
import type { CleEtapeLot } from "./api/types";
import { AncienneAdresse } from "./components/AncienneAdresse";
import { Creer } from "./pages/Creer/Creer";
import { Lots } from "./pages/Lots/Lots";
import { OuvrirLot } from "./pages/Lots/OuvrirLot";
import { PageLot } from "./pages/Lots/PageLot";
import { Reglages } from "./pages/Reglages/Reglages";
import { Styles } from "./pages/Styles/Styles";

export interface Route {
  chemin: string;
  /** Le titre de l'onglet ; une page de projet donne le sien (l'étape et le nom du projet). */
  titre?: string;
  element: ReactElement;
}

/* Table des routes (docs/maquette/README.md). */
export const ROUTES: Route[] = [
  { chemin: "/", titre: "Créer", element: <Creer /> },
  { chemin: PROJETS, titre: "Projets", element: <Lots /> },
  { chemin: `${PROJETS}/:id`, element: <OuvrirLot /> },
  // La Bibliothèque, la fiche d'un objet et les Générateurs n'existent pas encore : leurs adresses (/bibliotheque,
  // /assets/…, /generateurs) n'ont pas de route, et mènent à « Cette page n'existe pas ».
  { chemin: "/styles", titre: "Styles", element: <Styles /> },
  { chemin: "/reglages", titre: "Réglages", element: <Reglages /> },
  // Les six écrans d'un projet : l'en-tête commun, puis l'écran de l'étape, à l'adresse dite avec son mot.
  ...(Object.entries(MOTS_DES_ETAPES) as Array<[CleEtapeLot, string]>).map(
    ([etape, mot]) => ({
      chemin: `${PROJETS}/:id/${mot}`,
      element: <PageLot etape={etape} />,
    }),
  ),
  // Les anciennes adresses (favoris, liens des notifications déjà reçues) mènent à la même page.
  { chemin: "/lots", element: <AncienneAdresse /> },
  { chemin: "/lots/*", element: <AncienneAdresse /> },
];
