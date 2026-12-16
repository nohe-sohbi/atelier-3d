import type { ReactNode } from "react";
import "./Etats.css";

export function EtatVide({
  titre,
  texte,
  enfants,
}: {
  titre: string;
  texte?: string;
  enfants?: ReactNode;
}) {
  return (
    <div className="etat etat--vide">
      <p className="etat__titre">{titre}</p>
      {texte ? <p className="etat__texte">{texte}</p> : null}
      {enfants ? <div className="etat__actions">{enfants}</div> : null}
    </div>
  );
}

export function Erreur({
  message,
  onReessayer,
  reessayer = "Réessayer",
}: {
  message: string;
  onReessayer?: () => void;
  /** Le bouton, quand réessayer dépense : avec son prix, donné par l'API (« Réessayer · simulé, gratuit »). */
  reessayer?: string;
}) {
  return (
    <div className="etat etat--erreur" role="alert">
      <div className="etat__corps">
        <p className="etat__titre">Une erreur est survenue</p>
        <p className="etat__texte">{message}</p>
      </div>
      {onReessayer ? (
        <button
          type="button"
          className="bouton bouton--petit"
          onClick={onReessayer}
        >
          {reessayer}
        </button>
      ) : null}
    </div>
  );
}

export function Chargement({ texte = "Chargement…" }: { texte?: string }) {
  return (
    <p className="etat etat--chargement" role="status" aria-live="polite">
      {texte}
    </p>
  );
}
