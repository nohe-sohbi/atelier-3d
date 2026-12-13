import { Link } from "react-router-dom";
import "./Etapes.css";

export interface EtapeAffichee {
  cle: string;
  libelle: string;
  /** Petit texte à droite du libellé (« 2 à valider »). */
  detail?: string;
  /** Un lien vers l'écran de l'étape. */
  lien?: string;
  /** Faite, quand l'avancement du projet le dit ; sinon : toute étape avant la courante. */
  faite?: boolean;
  /** L'étape peut être ouverte, même si elle est à venir (le projet y est déjà arrivé). */
  atteinte?: boolean;
}

interface Props {
  etapes: EtapeAffichee[];
  /** Position de l'étape affichée, de 0 à n−1. Sans autre indication, avant elle : faites ; après : à venir. */
  courante: number;
  /** Position de l'étape où en est le projet, quand elle se sait (un projet terminé n'en a plus). Quand ce n'est
   *  pas l'étape affichée, la frise la met en avant, dit « en cours » en toutes lettres, et propose d'y aller. */
  enCours?: number;
}

/**
 * Frise des étapes. L'étape affichée porte `aria-current`. Quand on regarde une autre étape que celle où en est le
 * projet (une étape passée, rouverte), celle du projet est mise en avant avec « en cours », et « Aller à l'étape en
 * cours » y mène. Sur téléphone, seules ces deux étapes gardent leur libellé à l'écran ; les autres le gardent pour
 * les lecteurs d'écran.
 */
export function Etapes({ etapes, courante, enCours }: Props) {
  const ailleurs =
    enCours !== undefined && enCours !== courante ? etapes[enCours] : undefined;
  return (
    <>
      <ol className="etapes" aria-label="Étapes du projet">
        {etapes.map((e, i) => {
          const duProjet = ailleurs !== undefined && i === enCours;
          const etat =
            i === courante
              ? "courante"
              : duProjet
                ? "en-cours"
                : (e.faite ?? i < courante)
                  ? "faite"
                  : "a-venir";
          const contenu = (
            <>
              <span className="etapes__rond" aria-hidden="true">
                {etat === "faite" ? "✓" : i + 1}
              </span>
              <span className="etapes__libelle">{e.libelle}</span>
              {e.detail ? (
                <small className="etapes__detail">{e.detail}</small>
              ) : null}
              {duProjet ? (
                <small className="etapes__detail etapes__ou">en cours</small>
              ) : null}
              {etat === "faite" ? (
                <span className="visuellement-cache"> (terminée)</span>
              ) : null}
              {i === courante && i === enCours ? (
                <span className="visuellement-cache"> (en cours)</span>
              ) : null}
            </>
          );
          return (
            <li
              key={e.cle}
              className={`etapes__etape etapes__etape--${etat}`}
              aria-current={etat === "courante" ? "step" : undefined}
            >
              {e.lien && (etat !== "a-venir" || e.atteinte) ? (
                <Link to={e.lien} className="etapes__contenu">
                  {contenu}
                </Link>
              ) : e.lien ? (
                <span
                  role="link"
                  aria-disabled="true"
                  className="etapes__contenu"
                  title="Étape pas encore atteinte"
                >
                  {contenu}
                </span>
              ) : (
                <span className="etapes__contenu">{contenu}</span>
              )}
            </li>
          );
        })}
      </ol>
      {ailleurs?.lien ? (
        <p className="etapes__aller">
          <span>
            Le projet en est à l'étape {(enCours ?? 0) + 1}, {ailleurs.libelle}.
          </span>
          <Link to={ailleurs.lien} className="bouton bouton--petit">
            Aller à l'étape en cours
          </Link>
        </p>
      ) : null}
    </>
  );
}
