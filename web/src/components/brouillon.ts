import { useCallback, useState } from "react";

/* Rien de tapé ne se perd : un brouillon par écran, et par projet pour l'étape Objets (par objet pour sa taille), gardé
   dans le navigateur (localStorage) à chaque frappe, rendu tel quel au retour (une page rechargée, un retour en arrière,
   une autre page puis celle-ci), et effacé quand il a servi (le projet créé, la demande enregistrée, l'objet ajouté,
   la taille enregistrée, le style créé).
   Il reste sur cet appareil : tapé sur le téléphone, il ne se retrouve pas sur l'ordinateur. Un fichier choisi (une
   image d'inspiration) ne se garde pas : seul son nom, pour que l'écran redemande de le choisir. */

const PREFIXE = "atelier.brouillon.";

/** Les brouillons de l'app, un par écran. */
export const BROUILLONS = {
  /** Créer : la demande. */
  creer: "creer",
  /** L'étape Objets d'un projet : sa demande, pas encore enregistrée. */
  demande: (lotId: number) => `objets.${lotId}.demande`,
  /** L'étape Objets d'un projet : la fenêtre « + Ajouter un objet ». */
  ajout: (lotId: number) => `objets.${lotId}.ajout`,
  /** L'étape Objets d'un projet : la fenêtre de la taille d'un objet, une par objet. */
  taille: (lotId: number, objetId: number) =>
    `objets.${lotId}.taille.${objetId}`,
  /** « Nouveau style ». */
  nouveauStyle: "nouveau-style",
} as const;

/** Le brouillon gardé sous cette clé, ou null (rien de gardé, ou le navigateur ne garde rien). */
export function lireBrouillon<T>(cle: string): T | null {
  try {
    const brut = window.localStorage.getItem(PREFIXE + cle);
    return brut === null ? null : (JSON.parse(brut) as T);
  } catch {
    return null;
  }
}

/** Garde le brouillon (null l'efface). Un navigateur qui ne garde rien (navigation privée, place pleine) : rien
 *  n'est gardé, et l'écran marche quand même. */
export function ecrireBrouillon<T>(cle: string, valeur: T | null): void {
  try {
    if (valeur === null) window.localStorage.removeItem(PREFIXE + cle);
    else window.localStorage.setItem(PREFIXE + cle, JSON.stringify(valeur));
  } catch {
    // rien de gardé : l'écran continue sans brouillon
  }
}

export function effacerBrouillon(cle: string): void {
  ecrireBrouillon(cle, null);
}

/** Un état gardé en brouillon à chaque changement : sa valeur (celle du brouillon, sinon `initiale`), de quoi la
 *  changer, et de quoi effacer le brouillon quand il a servi (la valeur revient à `initiale`). */
export function useBrouillon<T>(
  cle: string,
  initiale: T,
): [T, (valeur: T) => void, () => void] {
  const [valeur, setValeur] = useState<T>(
    () => lireBrouillon<T>(cle) ?? initiale,
  );
  const changer = useCallback(
    (v: T) => {
      setValeur(v);
      ecrireBrouillon(cle, v);
    },
    [cle],
  );
  const effacer = useCallback(() => {
    effacerBrouillon(cle);
    setValeur(initiale);
    // `initiale` est une valeur simple (un texte vide) : la relire à chaque rendu ne change rien.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cle]);
  return [valeur, changer, effacer];
}
