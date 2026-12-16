import { useEffect } from "react";
import { useBlocker, type Blocker } from "react-router-dom";

/** La question posée avant de quitter une page ou de fermer une fenêtre dont des changements ne sont pas enregistrés. */
export const QUESTION_DE_SORTIE = "Enregistrer, abandonner ou rester ?";

/** Des changements ne sont pas enregistrés (`aDesChangements`) : fermer l'onglet ou recharger la page déclenche
 *  l'avertissement du navigateur (son texte n'est pas libre), et un changement de page dans l'app est retenu
 *  (`bloqueur.state === "blocked"`) le temps de poser la question : `bloqueur.proceed()` quitte, `bloqueur.reset()`
 *  reste. */
export function useQuitterSansPerdre(aDesChangements: boolean): Blocker {
  useEffect(() => {
    if (!aDesChangements) return;
    const avertir = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      // Chrome et Edge demandent encore cette valeur pour avertir.
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", avertir);
    return () => window.removeEventListener("beforeunload", avertir);
  }, [aDesChangements]);
  return useBlocker(
    ({ currentLocation, nextLocation }) =>
      aDesChangements && currentLocation.pathname !== nextLocation.pathname,
  );
}
