import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider, createBrowserRouter } from "react-router-dom";
import { App } from "./App";
import { Acces } from "./components/Acces";
// Police Inter servie en local (licence OFL, paquet @fontsource) : aucun appel vers Google Fonts.
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "./styles/base.css";
import { appliquerTheme, themeEnregistre } from "./components/theme";

// Le thème est posé avant le premier affichage : pas de flash clair quand on a choisi le sombre.
appliquerTheme(themeEnregistre());

// Un routeur « de données » autour de l'app et de ses routes : il sait retenir un changement de page, le temps de
// demander « Enregistrer, abandonner ou rester ? » (components/QuitterSansPerdre.tsx).
const routeur = createBrowserRouter([{ path: "*", element: <App /> }]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Sur un appareil du réseau que l'ordinateur n'a pas accepté : la page d'attente, à la place de l'app. */}
    <Acces>
      <RouterProvider router={routeur} />
    </Acces>
  </StrictMode>,
);
