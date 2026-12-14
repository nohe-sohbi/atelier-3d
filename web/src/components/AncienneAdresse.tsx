import { Navigate, useLocation } from "react-router-dom";
import { nouvelleAdresse } from "../adresses";
import { PageInconnue } from "./PagesInconnues";

/** Une ancienne adresse (/lots/…, d'un favori ou d'une notification déjà reçue) : la même page à son adresse
 *  d'aujourd'hui, paramètres compris ; une ancienne adresse qui ne menait à rien le dit. */
export function AncienneAdresse() {
  const { pathname, search, hash } = useLocation();
  const cible = nouvelleAdresse(pathname, search, hash);
  return cible ? <Navigate to={cible} replace /> : <PageInconnue />;
}
