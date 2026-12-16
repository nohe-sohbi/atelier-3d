import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import "./Fenetre.css";

export interface FenetreProps {
  ouverte: boolean;
  titre: string;
  /** Appelé quand la fenêtre demande à se fermer (Échap, bouton Fermer, clic sur le voile). */
  onFermer: () => void;
  children: ReactNode;
  /** Une question posée à la place du contenu, le temps d'y répondre (« Enregistrer, abandonner ou rester ? ») : le
   *  contenu revient ensuite, ce qui y est tapé étant gardé par son écran. */
  question?: ReactNode;
}

/**
 * Fenêtre modale accessible : role="dialog", Échap la ferme, le focus est piégé à l'intérieur
 * et rendu à l'élément qui l'a ouverte quand elle se ferme. Elle se pose au bout de la page (document.body), au-dessus
 * de tout ce qui est fixé à l'écran : au téléphone, jamais sous la barre de l'étape ni sous les onglets, où qu'elle soit
 * déclarée.
 */
export function Fenetre({
  ouverte,
  titre,
  onFermer,
  children,
  question,
}: FenetreProps) {
  const idTitre = useId();
  const refFenetre = useRef<HTMLDivElement>(null);
  const refOuvreur = useRef<HTMLElement | null>(null);
  // Le dernier `onFermer` reçu : la fenêtre ouverte ne repose pas le focus à chaque rendu de son contenu (une frappe
  // dans un champ), même quand ce qui la ferme change (une question à poser d'abord).
  const refFermer = useRef(onFermer);
  refFermer.current = onFermer;

  useEffect(() => {
    if (!ouverte) return;
    refOuvreur.current = document.activeElement as HTMLElement | null;

    const fenetre = refFenetre.current;
    const premier = fenetre?.querySelector<HTMLElement>(FOCUSABLES);
    (premier ?? fenetre)?.focus();

    const surTouche = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        refFermer.current();
        return;
      }
      if (e.key === "Tab" && fenetre) {
        const elements = Array.from(
          fenetre.querySelectorAll<HTMLElement>(FOCUSABLES),
        );
        if (elements.length === 0) {
          e.preventDefault();
          return;
        }
        const premierEl = elements[0]!;
        const dernierEl = elements[elements.length - 1]!;
        if (e.shiftKey && document.activeElement === premierEl) {
          e.preventDefault();
          dernierEl.focus();
        } else if (!e.shiftKey && document.activeElement === dernierEl) {
          e.preventDefault();
          premierEl.focus();
        }
      }
    };
    document.addEventListener("keydown", surTouche);
    return () => {
      document.removeEventListener("keydown", surTouche);
      const ouvreur = refOuvreur.current;
      if (ouvreur && typeof ouvreur.focus === "function") ouvreur.focus();
    };
  }, [ouverte]);

  if (!ouverte) return null;

  return createPortal(
    <div
      className="fenetre__voile"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) refFermer.current();
      }}
    >
      <div
        ref={refFenetre}
        className="fenetre"
        role="dialog"
        aria-modal="true"
        aria-labelledby={idTitre}
        tabIndex={-1}
      >
        <div className="fenetre__entete">
          <h2 id={idTitre} className="fenetre__titre">
            {titre}
          </h2>
          <button
            type="button"
            className="fenetre__fermer"
            aria-label="Fermer"
            onClick={() => refFermer.current()}
          >
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <path
                d="M3 3 L13 13 M13 3 L3 13"
                style={{
                  fill: "none",
                  stroke: "currentColor",
                  strokeWidth: 1.6,
                  strokeLinecap: "round",
                }}
              />
            </svg>
          </button>
        </div>
        {question ?? children}
      </div>
    </div>,
    document.body,
  );
}

const FOCUSABLES =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
