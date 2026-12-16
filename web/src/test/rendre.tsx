import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { App } from "../App";

/** Un routeur comme celui de l'app (main.tsx), en mémoire, sur un chemin donné : il sait retenir un changement de
 *  page pour demander « Enregistrer, abandonner ou rester ? ». */
export function routeurDeTest(chemin: string, element: ReactNode = <App />) {
  return createMemoryRouter([{ path: "*", element }], {
    initialEntries: [chemin],
  });
}

/** Rend l'application complète sur un chemin donné. */
export function rendreApp(chemin = "/") {
  return render(<RouterProvider router={routeurDeTest(chemin)} />);
}
