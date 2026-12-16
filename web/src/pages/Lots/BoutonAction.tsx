import { useCallback, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, messageErreur } from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import type { ActionApi } from "../../api/types";
import { Fenetre } from "../../components/Fenetre";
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
 *  (« Archiver ce projet », « Refaire · gratuit »), après quoi l'écran se relit, ou s'ouvre sur l'écran que l'action
 *  nomme (`puis`). Une action à confirmer (« Retirer du projet ») pose d'abord sa question dans une fenêtre : rien
 *  ne part avant le oui. */
export function BoutonAction({
  action,
  className,
  ariaLabel,
  onFait,
  onErreur,
}: Props) {
  const [occupe, setOccupe] = useState(false);
  const [question, setQuestion] = useState(false);
  const fermer = useCallback(() => setQuestion(false), []);
  const naviguer = useNavigate();
  const post = action.post;
  if (post) {
    const envoyer = async () => {
      setOccupe(true);
      try {
        const corps = action.confirmation
          ? { ...action.corps, confirme: true }
          : action.corps;
        await api(post.replace(/^\/api/, ""), {
          method: "POST",
          ...(corps ? { body: JSON.stringify(corps) } : {}),
        });
        signalerChangement();
        onFait();
        if (action.puis) naviguer(action.puis);
      } catch (e) {
        onErreur(messageErreur(e));
      } finally {
        setOccupe(false);
      }
    };
    return (
      <>
        <button
          type="button"
          className={className}
          aria-label={ariaLabel}
          disabled={occupe || Boolean(action.desactive)}
          onClick={action.confirmation ? () => setQuestion(true) : envoyer}
        >
          {action.texte}
        </button>
        {action.confirmation ? (
          <Fenetre ouverte={question} titre={action.texte} onFermer={fermer}>
            <div className="fenetre-lot__corps">
              <p>{action.confirmation}</p>
            </div>
            <div className="fenetre-lot__pied">
              <span className="fenetre-lot__espace" />
              <button type="button" className="bouton" onClick={fermer}>
                Annuler
              </button>
              <button
                type="button"
                className="bouton bouton--primaire"
                onClick={() => {
                  setQuestion(false);
                  void envoyer();
                }}
              >
                {action.texte}
              </button>
            </div>
          </Fenetre>
        ) : null}
      </>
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
