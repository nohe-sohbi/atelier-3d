import { useCallback, useEffect, useState, type ReactNode } from "react";
import { EVENEMENT_ACCES, api } from "../api/client";
import type { AccesAppareil } from "../api/types";
import "./Acces.css";

/** Tant qu'un appareil attend l'accord de l'ordinateur, sa page d'attente le relit à cet intervalle. */
export const RELECTURE_ACCES_MS = 3000;

/** L'app ; ou, sur un appareil du réseau que l'ordinateur n'a pas accepté, la page d'attente, en grand : « En
 *  attente de ton accord sur l'ordinateur », relue jusqu'à l'accord, après quoi l'app s'ouvre. Un refus de l'API
 *  venu en route (l'appareil retiré dans Réglages) y ramène. L'app attend la première réponse pour s'ouvrir ; une API
 *  qui ne répond pas ne bloque rien : l'app dit elle-même qu'elle ne répond pas. */
export function Acces({ children }: { children: ReactNode }) {
  const [acces, setAcces] = useState<AccesAppareil | null>(null);
  const [lu, setLu] = useState(false);

  const lire = useCallback(() => {
    api<AccesAppareil>("/appareils/moi")
      .then((a) => setAcces(a))
      .catch(() => undefined)
      .finally(() => setLu(true));
  }, []);

  useEffect(() => {
    lire();
    window.addEventListener(EVENEMENT_ACCES, lire);
    return () => window.removeEventListener(EVENEMENT_ACCES, lire);
  }, [lire]);

  const attend = acces?.acces === "en_attente";
  useEffect(() => {
    if (!attend) return;
    const minuteur = window.setInterval(lire, RELECTURE_ACCES_MS);
    return () => window.clearInterval(minuteur);
  }, [attend, lire]);

  if (!lu) return null;
  if (acces && (acces.acces === "en_attente" || acces.acces === "refuse"))
    return <PageDAttente acces={acces} />;
  return <>{children}</>;
}

function PageDAttente({ acces }: { acces: AccesAppareil }) {
  return (
    <main className="acces">
      <div className="acces__carte" role="status" aria-live="polite">
        <h1 className="acces__titre">{acces.texte}</h1>
        {acces.aide ? <p className="acces__aide">{acces.aide}</p> : null}
        {acces.adresse ? (
          <p className="acces__adresse">
            Cet appareil : <span className="mono">{acces.adresse}</span>
          </p>
        ) : null}
      </div>
    </main>
  );
}
