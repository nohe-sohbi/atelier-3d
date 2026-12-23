import type { ReactNode } from "react";
import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { PageInconnue } from "./components/PagesInconnues";
import { useTitreOnglet } from "./components/titreOnglet";
import { ROUTES } from "./routes";

/** Une page hors projet donne son nom à l'onglet : « Projets — Atelier 3D ». */
function AvecTitre({
  titre,
  children,
}: {
  titre: string;
  children: ReactNode;
}) {
  useTitreOnglet(titre);
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        {ROUTES.map((r) => (
          <Route
            key={r.chemin}
            path={r.chemin}
            element={
              r.titre ? (
                <AvecTitre titre={r.titre}>{r.element}</AvecTitre>
              ) : (
                r.element
              )
            }
          />
        ))}
        <Route path="*" element={<PageInconnue />} />
      </Route>
    </Routes>
  );
}
