import { Link } from "react-router-dom";
import { PROJETS } from "../adresses";
import { useTitreOnglet } from "./titreOnglet";
import "./Etats.css";

/** Une adresse qui ne mène à aucune page (mal tapée, ou d'une page qui n'existe plus) : on le dit, avec les deux
 *  pages d'où tout part, au lieu d'ouvrir Créer sans rien dire. */
export function PageInconnue() {
  useTitreOnglet("Cette page n'existe pas");
  return (
    <div className="page-inconnue">
      <h1 className="page-titre">Cette page n'existe pas</h1>
      <p className="page-sous-titre">
        L'adresse est peut-être mal tapée, ou la page a changé de place.
      </p>
      <div className="etat__actions">
        <Link to="/" className="bouton bouton--primaire">
          Créer un projet
        </Link>
        <Link to={PROJETS} className="bouton">
          Voir mes projets
        </Link>
      </div>
    </div>
  );
}

/** L'adresse d'un projet qui n'existe pas, plus, ou d'un projet mal tapé : dit une fois, avec le chemin vers
 *  Projets ; ni « Réessayer », ni aide d'étape. */
export function ProjetIntrouvable() {
  useTitreOnglet("Ce projet n'existe pas");
  return (
    <div className="page-inconnue">
      <h1 className="page-titre">Ce projet n'existe pas (ou a été supprimé)</h1>
      <p className="page-sous-titre">
        Tes projets sont tous dans Projets, avec l'étape où chacun en est.
      </p>
      <div className="etat__actions">
        <Link to={PROJETS} className="bouton bouton--primaire">
          Voir mes projets
        </Link>
      </div>
    </div>
  );
}
