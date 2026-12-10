import { useState } from "react";
import { Link } from "react-router-dom";
import { api, messageErreur } from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import type { ActionApi } from "../../api/types";
import { estUnFichier } from "./commun";

interface Props {
  action: ActionApi;
  className: string;
  /** Le nom accessible, quand le texte seul ne dit pas sur quoi porte l'action (une ligne parmi d'autres). */
  ariaLabel?: string;
  /** Après une requête acceptée : l'écran se relit. */
  onFait: () => void;
  onErreur: (message: string) => void;
}

/** Une action proposée par l'API : un lien vers un écran, un fichier à télécharger, ou une requête à envoyer
 *  (« Archiver ce projet », « Désarchiver »), après quoi l'écran se relit. */
export function BoutonAction({
  action,
  className,
  ariaLabel,
  onFait,
  onErreur,
}: Props) {
  const [occupe, setOccupe] = useState(false);
  const post = action.post;
  if (post) {
    const envoyer = async () => {
      setOccupe(true);
      try {
        await api(post.replace(/^\/api/, ""), { method: "POST" });
        signalerChangement();
        onFait();
      } catch (e) {
        onErreur(messageErreur(e));
      } finally {
        setOccupe(false);
      }
    };
    return (
      <button
        type="button"
        className={className}
        aria-label={ariaLabel}
        disabled={occupe}
        onClick={envoyer}
      >
        {action.texte}
      </button>
    );
  }
  const vers = action.vers ?? "";
  if (estUnFichier(vers))
    return (
      <a href={vers} download className={className} aria-label={ariaLabel}>
        {action.texte}
      </a>
    );
  return (
    <Link to={vers} className={className} aria-label={ariaLabel}>
      {action.texte}
    </Link>
  );
}
