import { useState } from "react";
import { Link } from "react-router-dom";
import { api, messageErreur } from "../api/client";
import { signalerChangement } from "../api/rafraichissement";
import type {
  EtatTache,
  EtatWorker,
  JournalTache,
  TacheVue,
} from "../api/types";
import { NeFabriquePlus } from "./Bandeau";
import "./Taches.css";

const ETATS: Record<EtatTache, { libelle: string; ton: string }> = {
  en_attente: { libelle: "En attente", ton: "idle" },
  en_cours: { libelle: "En cours", ton: "accent" },
  terminee: { libelle: "Terminé", ton: "good" },
  echouee: { libelle: "Échoué", ton: "warn" },
  annulee: { libelle: "Annulé", ton: "idle" },
};

function heure(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleTimeString("fr-FR", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
}

/** L'app fabrique-t-elle ? Quand des travaux attendent, ou étaient en cours, et que rien ne les prend, l'API le
 *  dit (« L'app ne fabrique plus ») avec « Relancer » : aucune commande à taper. Arrêtée sans aucun travail, elle
 *  n'a rien à dire ; prête, sans rien en cours ni en attente, elle dit « Rien ne se fabrique en ce moment ». */
export function EtatDuWorker({
  worker,
  onChangement,
}: {
  worker: EtatWorker;
  /** Après « Relancer » : l'écran se relit, le message disparaît quand l'app refabrique. */
  onChangement: () => void;
}) {
  if (worker.texte) {
    return (
      <NeFabriquePlus
        texte={worker.texte}
        actions={worker.actions}
        onFait={onChangement}
      />
    );
  }
  if (!worker.actif) return null;
  if (worker.en_cours + worker.en_attente === 0)
    return (
      <p role="status" className="worker">
        Rien ne se fabrique en ce moment
      </p>
    );
  return (
    <p role="status" className="worker worker--actif">
      <span aria-hidden="true" className="worker__point" />
      L'app fabrique · {worker.en_cours} en cours · {worker.en_attente} en
      attente
    </p>
  );
}

/** Une liste de tâches de la file : état, tentatives, avancement, erreur, journal ; Relancer et Annuler. */
export function ListeTaches({
  taches,
  onChangement,
  vide,
}: {
  taches: TacheVue[];
  onChangement: () => void;
  vide: string;
}) {
  if (taches.length === 0)
    return <p className="secondaire taches__vide">{vide}</p>;
  return (
    <ul role="list" className="taches">
      {taches.map((t) => (
        <LigneTache key={t.id} tache={t} onChangement={onChangement} />
      ))}
    </ul>
  );
}

function LigneTache({
  tache: t,
  onChangement,
}: {
  tache: TacheVue;
  onChangement: () => void;
}) {
  const [journal, setJournal] = useState<JournalTache | null>(null);
  const [ouvert, setOuvert] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [occupe, setOccupe] = useState(false);
  const etat = ETATS[t.etat];

  const agir = async (action: "relancer" | "annuler") => {
    setOccupe(true);
    setErreur(null);
    try {
      // « Relancer » porte le prix qu'il affiche : l'app le refuse s'il a changé (« Le prix a changé »).
      const corps = action === "relancer" ? t.relancer?.corps : undefined;
      await api(`/taches/${t.id}/${action}`, {
        method: "POST",
        ...(corps ? { body: JSON.stringify(corps) } : {}),
      });
      signalerChangement();
      onChangement();
    } catch (e) {
      setErreur(messageErreur(e));
      // Refusée (un prix qui a changé, un travail déjà relancé ailleurs) : la liste se relit.
      onChangement();
    } finally {
      setOccupe(false);
    }
  };

  const basculerJournal = async () => {
    if (ouvert) {
      setOuvert(false);
      return;
    }
    setOuvert(true);
    try {
      setJournal(await api<JournalTache>(`/taches/${t.id}/journal`));
    } catch (e) {
      setErreur(messageErreur(e));
    }
  };

  return (
    <li className="tache">
      <div className="tache__ligne">
        <div className="tache__texte">
          <span className="tache__nom">{t.libelle}</span>
          <span className="tache__meta">
            {t.contexte ? (
              <>
                <Link to={t.contexte.lien}>{t.contexte.libelle}</Link> ·{" "}
              </>
            ) : null}
            tentative {t.tentatives} sur {t.max_tentatives}
            {t.reprise_le && t.etat === "en_attente"
              ? ` · nouvelle tentative à ${heure(t.reprise_le)}`
              : ""}
          </span>
        </div>
        <span className={`ton ton--${etat.ton}`}>{etat.libelle}</span>
        <div className="tache__actions">
          <button
            type="button"
            className="tache__icone"
            aria-expanded={ouvert}
            aria-label={`Journal : ${t.libelle}`}
            title="Journal"
            onClick={basculerJournal}
          >
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <path
                d="M3 3.5 H13 M3 8 H13 M3 12.5 H9"
                style={{
                  fill: "none",
                  stroke: "currentColor",
                  strokeWidth: 1.6,
                  strokeLinecap: "round",
                }}
              />
            </svg>
          </button>
          {t.peut_relancer ? (
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => agir("relancer")}
              disabled={occupe || Boolean(t.relancer?.desactive)}
            >
              {t.relancer?.texte ?? "Relancer"}
            </button>
          ) : null}
          {t.peut_annuler ? (
            <button
              type="button"
              className="bouton bouton--petit"
              aria-label={`Annuler : ${t.libelle}`}
              onClick={() => agir("annuler")}
              disabled={occupe}
            >
              Annuler
            </button>
          ) : null}
        </div>
      </div>
      {t.progression && t.etat === "en_cours" ? (
        <div className="tache__progression">
          <div className="tache__barre" aria-hidden="true">
            <div style={{ width: `${t.progression.pct}%` }} />
          </div>
          <span>{t.progression.texte}</span>
        </div>
      ) : null}
      {t.attend_plafond ? (
        <p className="tache__erreur">{t.attend_plafond}</p>
      ) : null}
      {t.erreur && t.etat !== "terminee" ? (
        <p className="tache__erreur">{t.erreur}</p>
      ) : null}
      {erreur ? (
        <p role="alert" className="tache__erreur">
          {erreur}
        </p>
      ) : null}
      {ouvert ? (
        <ol
          role="list"
          aria-label={`Journal du travail ${t.id}`}
          className="tache__journal"
        >
          {!journal ? <li className="secondaire">Chargement…</li> : null}
          {journal?.evenements.map((e) => (
            <li
              key={e.id}
              className={`tache__evenement tache__evenement--${e.niveau}`}
            >
              <time dateTime={e.date}>{heure(e.date)}</time>
              <span>
                {e.titre}
                {e.texte ? ` · ${e.texte}` : ""}
              </span>
            </li>
          ))}
        </ol>
      ) : null}
    </li>
  );
}
