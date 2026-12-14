import {
  forwardRef,
  useEffect,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
} from "react";
import { formatNombre } from "../pages/Styles/commun";
import { ecrireNombre, lireNombre, nombreDeCaracteres } from "./champs";
import "./Champ.css";

/* Un champ de formulaire commun (texte, nombre) : la phrase de sa règle se dit dessous quand la valeur est refusée
   (par l'écran avant l'envoi, ou par l'API dans « champs »), le champ est marqué (aria-invalid, aria-describedby), et
   la page y descend. L'étiquette reste à l'écran qui l'appelle (<label htmlFor={id}>), là où il la pose. */

type AttributsSaisie = Omit<
  InputHTMLAttributes<HTMLInputElement>,
  "id" | "value" | "onChange" | "maxLength" | "type"
>;

type AttributsZone = Omit<
  TextareaHTMLAttributes<HTMLTextAreaElement>,
  "id" | "value" | "onChange" | "maxLength"
>;

interface Commun {
  id: string;
  /** La phrase de la règle à dire sous le champ ; rien quand la valeur passe. */
  erreur?: string | null;
  /** Une aide sous le champ, lue avec lui. */
  aide?: ReactNode;
  /** Le champ prend toute la largeur de sa colonne. */
  large?: boolean;
}

function bloc(large?: boolean): string {
  return large ? "champ-bloc champ-bloc--large" : "champ-bloc";
}

/** « 37/120 » : le compte des caractères, quand la limite compte. */
function compteDe(valeur: string, max?: number, compteur?: boolean) {
  return compteur && max !== undefined
    ? `${nombreDeCaracteres(valeur)}/${formatNombre.format(max)}`
    : undefined;
}

/** Les identifiants des textes sous le champ, que son aria-describedby nomme. */
function decrit(
  id: string,
  ...presents: Array<[string, unknown]>
): string | undefined {
  const ids = presents.filter(([, v]) => Boolean(v)).map(([s]) => `${id}-${s}`);
  return ids.length ? ids.join(" ") : undefined;
}

function Dessous({ id, erreur, aide, compte }: Commun & { compte?: string }) {
  if (!erreur && !aide && !compte) return null;
  return (
    <span className="champ-bloc__dessous">
      {erreur ? (
        <span id={`${id}-erreur`} className="champ-bloc__erreur">
          {erreur}
        </span>
      ) : null}
      {aide ? (
        <span id={`${id}-aide`} className="champ-bloc__aide">
          {aide}
        </span>
      ) : null}
      {compte ? (
        <span id={`${id}-compte`} className="champ-bloc__compte">
          {compte}
        </span>
      ) : null}
    </span>
  );
}

/** Un champ de texte : une limite de saisie quand sa règle en a une (`max`), et le compte des caractères quand la
 *  limite compte (`compteur` : « 37/120 »). */
export function ChampTexte({
  id,
  valeur,
  onChange,
  erreur,
  aide,
  large,
  max,
  compteur = false,
  className = "champ",
  ...autres
}: Commun &
  AttributsSaisie & {
    valeur: string;
    onChange: (valeur: string) => void;
    max?: number;
    compteur?: boolean;
  }) {
  const compte = compteDe(valeur, max, compteur);
  return (
    <span className={bloc(large)}>
      <input
        {...autres}
        id={id}
        type="text"
        className={className}
        value={valeur}
        maxLength={max}
        aria-invalid={erreur ? true : undefined}
        aria-describedby={decrit(
          id,
          ["erreur", erreur],
          ["aide", aide],
          ["compte", compte],
        )}
        onChange={(e) => onChange(e.target.value)}
      />
      <Dessous id={id} erreur={erreur} aide={aide} compte={compte} />
    </span>
  );
}

/** Une zone de texte sur plusieurs lignes, avec les mêmes règles qu'un champ de texte. Elle donne sa zone de texte à
 *  qui la demande (`ref`) : un geste peut y mettre le focus (« Décrire le défaut sans pointer »). */
export const ZoneDeTexte = forwardRef<
  HTMLTextAreaElement,
  Commun &
    AttributsZone & {
      valeur: string;
      onChange: (valeur: string) => void;
      max?: number;
      compteur?: boolean;
    }
>(function ZoneDeTexte(
  {
    id,
    valeur,
    onChange,
    erreur,
    aide,
    large,
    max,
    compteur = false,
    ...autres
  },
  ref,
) {
  const compte = compteDe(valeur, max, compteur);
  return (
    <span className={bloc(large)}>
      <textarea
        {...autres}
        ref={ref}
        id={id}
        value={valeur}
        maxLength={max}
        aria-invalid={erreur ? true : undefined}
        aria-describedby={decrit(
          id,
          ["erreur", erreur],
          ["aide", aide],
          ["compte", compte],
        )}
        onChange={(e) => onChange(e.target.value)}
      />
      <Dessous id={id} erreur={erreur} aide={aide} compte={compte} />
    </span>
  );
});

/** Un champ de nombre : ce qui est tapé reste tel quel (vidé, il reste vide ; « 500 », jamais « 0500 ») ; la valeur
 *  donnée à l'écran est null tant que le champ est vide ou mal tapé, et l'écran refuse alors d'enregistrer
 *  (`INDIQUE_UN_NOMBRE`). */
export function ChampNombre({
  id,
  valeur,
  onChange,
  erreur,
  aide,
  large,
  entier = true,
  className = "champ champ--nombre",
  ...autres
}: Commun &
  AttributsSaisie & {
    valeur: number | null;
    onChange: (valeur: number | null) => void;
    entier?: boolean;
  }) {
  const [texte, setTexte] = useState(() => ecrireNombre(valeur));
  // La valeur change d'ailleurs (relue de l'API, « Annuler ») : le champ la montre ; pas pendant qu'on la tape.
  useEffect(() => {
    setTexte((tape) =>
      lireNombre(tape, entier) === valeur ? tape : ecrireNombre(valeur),
    );
  }, [valeur, entier]);
  return (
    <span className={bloc(large)}>
      <input
        {...autres}
        id={id}
        type="text"
        inputMode={entier ? "numeric" : "decimal"}
        className={className}
        value={texte}
        aria-invalid={erreur ? true : undefined}
        aria-describedby={decrit(id, ["erreur", erreur], ["aide", aide])}
        onChange={(e) => {
          setTexte(e.target.value);
          onChange(lireNombre(e.target.value, entier));
        }}
        onBlur={(e) => {
          // « 0500 » se relit « 500 » ; un champ vide ou mal tapé reste tel quel, pour être corrigé.
          const lu = lireNombre(texte, entier);
          if (lu !== null) setTexte(ecrireNombre(lu));
          autres.onBlur?.(e);
        }}
      />
      <Dessous id={id} erreur={erreur} aide={aide} />
    </span>
  );
}
