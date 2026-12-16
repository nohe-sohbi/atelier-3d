import { useEffect, useRef, useState } from "react";
import type { ActionApi } from "../api/types";
import { BoutonAction } from "../pages/Lots/BoutonAction";
import { estDemandeDAcces } from "./demandesDAcces";
import "./Bandeau.css";

/** Après un geste accepté, l'écran se relit tout de suite, puis encore à ces délais : ce que le geste a demandé
 *  (le travail de fond qui repart) arrive un instant après. */
const RELECTURES_MS = [2000, 5000, 10000];

interface Props {
  /** Ce que l'app dit d'elle-même, et les boutons que l'API propose avec. */
  texte: string;
  actions: ActionApi[];
  /** « erreur » : rien ne peut se faire tant que ce n'est pas réglé ; « alerte » : l'app attend un geste. */
  ton: "erreur" | "alerte";
  /** « alert » : annoncé tout de suite (un incident en cours) ; « status » : annoncé sans interrompre. */
  role: "alert" | "status";
  /** Ce que le bandeau dit une fois le geste accepté, le temps que l'app suive. */
  apres?: string;
  /** Ce sur quoi porte le geste, pour son nom accessible (« Relancer la fabrication ») : sur un écran qui a
   *  d'autres boutons du même texte, le lecteur d'écran les distingue. */
  precision?: string;
  /** L'écran se relit : le bandeau disparaît quand l'API ne le donne plus. */
  onFait: () => void;
}

/** Un bandeau de l'app (« Blender est introuvable : rien ne peut être fabriqué », « L'app ne fabrique plus ») avec
 *  ses boutons. Un geste refusé se dit dans le bandeau même. */
export function Bandeau({
  texte,
  actions,
  ton,
  role,
  apres,
  precision,
  onFait,
}: Props) {
  const [erreur, setErreur] = useState<string | null>(null);
  const [demande, setDemande] = useState(false);
  const minuteurs = useRef<number[]>([]);

  useEffect(
    () => () => minuteurs.current.forEach((m) => window.clearTimeout(m)),
    [],
  );

  const fait = () => {
    setErreur(null);
    setDemande(true);
    onFait();
    minuteurs.current.forEach((m) => window.clearTimeout(m));
    minuteurs.current = RELECTURES_MS.map((delai, i) =>
      window.setTimeout(() => {
        onFait();
        if (i === RELECTURES_MS.length - 1) setDemande(false);
      }, delai),
    );
  };

  return (
    <div className={`bandeau bandeau--${ton}`}>
      <p role={role} className="bandeau__texte">
        {texte}
      </p>
      <div className="bandeau__actions">
        {actions.map((a) => (
          <BoutonAction
            key={a.texte}
            action={a}
            className="bouton bouton--primaire"
            ariaLabel={precision ? `${a.texte} ${precision}` : undefined}
            onFait={fait}
            onErreur={(message) => {
              setDemande(false);
              setErreur(message);
            }}
          />
        ))}
      </div>
      {demande && apres ? (
        <p role="status" className="bandeau__suite">
          {apres}
        </p>
      ) : null}
      {erreur ? (
        <p role="alert" className="bandeau__suite">
          {erreur}
        </p>
      ) : null}
    </div>
  );
}

/** « L'app ne fabrique plus » et son bouton « Relancer », tels que l'API les donne : sur l'accueil, à la
 *  Fabrication et dans Réglages. Le bandeau disparaît dès que l'app refabrique. */
export function NeFabriquePlus({
  texte,
  actions,
  onFait,
}: Pick<Props, "texte" | "actions" | "onFait">) {
  return (
    <Bandeau
      texte={texte}
      actions={actions}
      ton="alerte"
      role="alert"
      apres="C'est demandé : l'app repart dans un instant."
      precision="la fabrication"
      onFait={onFait}
    />
  );
}

/** Les demandes d'accès des appareils du réseau, avec « Accepter » et « Refuser », tels que l'API les donne à
 *  l'ordinateur ; chaque bouton dit l'appareil qu'il vise, pour le lecteur d'écran. */
export function DemandesDAcces({
  bandeaux,
  onFait,
}: {
  bandeaux: Array<{ id: string; texte: string; actions: ActionApi[] }>;
  onFait: () => void;
}) {
  const demandes = bandeaux.filter(estDemandeDAcces);
  if (demandes.length === 0) return null;
  return (
    <div className="demandes-d-acces">
      {demandes.map((b) => (
        <Bandeau
          key={b.id}
          texte={b.texte}
          actions={b.actions}
          ton="alerte"
          role="status"
          precision={`: ${b.texte.split(" : ").slice(1).join(" : ") || b.texte}`}
          onFait={onFait}
        />
      ))}
    </div>
  );
}
