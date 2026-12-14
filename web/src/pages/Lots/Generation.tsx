import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { adresseProjet } from "../../adresses";
import { api, messageErreur } from "../../api/client";
import type { ActionApi, Generation as GenerationApi } from "../../api/types";
import { Aide } from "../../components/Aide";
import { allerA } from "../../components/champs";
import { Chargement, Erreur } from "../../components/Etats";
import { EtatDuWorker, ListeTaches } from "../../components/Taches";
import { BoutonAction } from "./BoutonAction";
import { depuisQuand, formatNombre, pluriel } from "./commun";

/** Relecture toutes les 2 s quand quelque chose tourne, toutes les 15 s sinon. */
const RAPIDE_MS = 2000;
const LENT_MS = 15000;

interface Props {
  lotId: number;
  /** Le lot a changé (une tâche relancée, annulée) : l'en-tête se relit. */
  onChangement: () => void;
}

/** Où un geste a été refusé : le refus se dit là où le bouton a été cliqué. */
/** Où le refus d'un geste se dit : sous l'annonce des échecs, ou sur la carte de l'objet (son identifiant). */
type Endroit = "annonce" | number;

/** Projet · 3 Fabrication : ce qui se fabrique, ce qui tourne, ce que ça coûte ; et, d'abord, les objets en échec,
 *  avec ce qui ne va pas, quoi faire, et le prix de chaque reprise. */
export function Generation({ lotId, onChangement }: Props) {
  const [g, setG] = useState<GenerationApi | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [alerte, setAlerte] = useState<{ ou: Endroit; texte: string } | null>(
    null,
  );
  const minuteur = useRef<number | null>(null);
  // La notification d'un échec ouvre l'écran sur son objet (?objet=12).
  const [params] = useSearchParams();
  const objetDemande = Number(params.get("objet")) || null;
  const montre = useRef<number | null>(null);

  const avancement = useRef<string | null>(null);

  // Un geste refusé : la page descend jusqu'au refus, dit là où le bouton a été cliqué.
  useEffect(() => {
    if (alerte)
      allerA(
        document.getElementById(
          alerte.ou === "annonce"
            ? "refus-annonce"
            : `refus-objet-${alerte.ou}`,
        ),
      );
  }, [alerte]);

  const charger = useCallback(async () => {
    try {
      const lu = await api<GenerationApi>(`/lots/${lotId}/generation`);
      setG(lu);
      setErreur(null);
      // Le worker fait avancer le lot sans l'écran : l'en-tête (étapes, ligne d'état) se relit quand l'avancement change.
      const signature = lu.objets.map((o) => `${o.id}:${o.statut}`).join("|");
      if (avancement.current !== null && avancement.current !== signature)
        onChangement();
      avancement.current = signature;
    } catch (e) {
      setErreur(messageErreur(e));
    }
  }, [lotId, onChangement]);

  useEffect(() => {
    charger();
  }, [charger]);

  // Tant que des tâches tournent ou attendent, l'écran suit ; sinon il se relit lentement.
  useEffect(() => {
    if (!g) return;
    const actif =
      g.taches.some((t) => t.etat === "en_cours" || t.etat === "en_attente") ||
      g.tuiles.en_cours > 0;
    minuteur.current = window.setTimeout(charger, actif ? RAPIDE_MS : LENT_MS);
    return () => {
      if (minuteur.current !== null) window.clearTimeout(minuteur.current);
    };
  }, [g, charger]);

  const changement = useCallback(() => {
    charger();
    onChangement();
  }, [charger, onChangement]);

  const charge = g !== null;
  useEffect(() => {
    if (!charge || objetDemande === null || montre.current === objetDemande)
      return;
    const carte = document.getElementById(`objet-${objetDemande}`);
    if (!carte) return;
    montre.current = objetDemande;
    carte.scrollIntoView?.({ block: "center" });
    carte.focus({ preventScroll: true });
  }, [charge, objetDemande]);

  if (erreur && !g) return <Erreur message={erreur} onReessayer={charger} />;
  if (!g) return <Chargement />;

  /** Les boutons que l'API propose (« Refaire · gratuit », « Choisir une autre image · 30 crédits », « Retirer du
   *  projet »…) : le prix est dans leur texte, et le nom de l'objet dans leur nom accessible. */
  const boutons = (
    actions: ActionApi[],
    ou: Endroit,
    classe: string,
    nom?: string,
  ) =>
    actions.map((a) => (
      <BoutonAction
        key={a.texte}
        action={a}
        className={classe}
        ariaLabel={nom ? `${a.texte} : ${nom}` : undefined}
        onFait={() => {
          setAlerte(null);
          changement();
        }}
        onErreur={(texte) => {
          // Un geste refusé (le prix du bouton a changé, l'objet se fabrique déjà) : le refus se dit là où le
          // bouton a été cliqué, et la carte se relit pour dire le prix d'aujourd'hui.
          setAlerte({ ou, texte });
          charger();
        }}
      />
    ));

  const t = g.tuiles;
  return (
    <>
      {g.annonce ? (
        <div className="generation__annonce">
          <p role="status" className="generation__annonce-texte">
            {g.annonce.texte}
          </p>
          {boutons(g.annonce.actions, "annonce", "bouton bouton--primaire")}
        </div>
      ) : null}
      {alerte?.ou === "annonce" ? (
        <div id="refus-annonce" role="alert" className="brief__alerte">
          {alerte.texte}
        </div>
      ) : null}
      {/* Clé changée avec le texte : qui avait fermé l'ancienne aide (« rien à faire ici ») voit une fois la nouvelle. */}
      <Aide cle="fabrication" titre="Ici, l'app fabrique tes objets.">
        Tu es prévenu quand c'est prêt. {g.aide}
      </Aide>
      <div className="generation">
        <div className="generation__principal">
          <div>
            <h2 className="brief__titre">Fabrication</h2>
            {g.annonce ? null : (
              <p className="brief__texte">
                Rien à faire ici : finition, contrôles et relances sont
                automatiques. Une notification arrive dès qu'un objet est prêt.
              </p>
            )}
          </div>

          <ul
            role="list"
            aria-label="Où en est la fabrication"
            className="generation__tuiles"
          >
            <li className="generation__tuile">
              <span className="generation__tuile-titre">Prêts à valider</span>
              <span className="generation__chiffre generation__chiffre--succes">
                {t.prets_revue}
                <span className="generation__sur"> / {t.fabriques}</span>
              </span>
            </li>
            <li className="generation__tuile">
              <span className="generation__tuile-titre">En cours</span>
              <span className="generation__chiffre">{t.en_cours}</span>
            </li>
            <li className="generation__tuile">
              <span className="generation__tuile-titre">En échec</span>
              <span
                className={`generation__chiffre${t.en_echec > 0 ? " generation__chiffre--erreur" : ""}`}
              >
                {t.en_echec}
              </span>
            </li>
            <li className="generation__tuile">
              <span className="generation__tuile-titre">Relances auto</span>
              <span
                className={`generation__chiffre${t.relances > 0 ? " generation__chiffre--alerte" : ""}`}
              >
                {t.relances}
              </span>
            </li>
            <li className="generation__tuile generation__tuile--large">
              <span className="generation__tuile-titre">
                Crédits Meshy du projet
              </span>
              <span className="generation__chiffre">
                {formatNombre.format(t.credits_utilises)}
                <span className="generation__sur">
                  {" "}
                  utilisés sur {formatNombre.format(t.credits_prevus)}{" "}
                  {t.credits_prevus > 1 ? "prévus" : "prévu"}
                </span>
              </span>
              <span className="generation__tuile-note">
                {t.credits_simules ? "Simulé : rien n'est payé. " : ""}
                Prévus : la dépense, plus ce qui est lancé ou choisi.
              </span>
            </li>
          </ul>

          <EtatDuWorker worker={g.worker} onChangement={changement} />

          <section aria-labelledby="file-lot-h" className="generation__carte">
            <h2 id="file-lot-h" className="generation__h">
              File du projet
            </h2>
            <p className="generation__texte">
              Trois files tournent en parallèle : Blender (
              {g.limites_files.blender ?? "?"} à la fois), Meshy (
              {g.limites_files.meshy ?? "?"}) et ta carte graphique (
              {g.limites_files.gpu ?? "?"}). Les tâches sont enregistrées : si
              l'ordinateur s'éteint, elles reprennent au redémarrage.
              {g.reutilises.length > 0
                ? ` Réutilisés depuis ta bibliothèque, rien à fabriquer : ${g.reutilises.join(", ")}.`
                : ""}
            </p>
            {g.objets.length === 0 ? (
              <p className="secondaire">
                Aucun objet à fabriquer dans ce projet : valide la liste
                d'objets, puis choisis les looks.
              </p>
            ) : (
              <ul
                role="list"
                aria-label="Objets du projet"
                className="generation__objets"
              >
                {g.objets.map((o) => (
                  <li
                    key={o.id}
                    id={`objet-${o.id}`}
                    tabIndex={-1}
                    className="generation__objet"
                  >
                    <div className="generation__vignette">
                      {o.vignette ? (
                        <img
                          src={o.vignette}
                          alt={`Vignette de ${o.nom}`}
                          width={56}
                          height={56}
                        />
                      ) : null}
                    </div>
                    <div className="generation__objet-texte">
                      <span className="generation__objet-nom">{o.nom}</span>
                      <span className="generation__fournisseur mono">
                        {o.fournisseur}
                      </span>
                    </div>
                    <ol
                      role="list"
                      aria-label={`Étapes de ${o.nom}`}
                      className="generation__puces"
                    >
                      {o.etapes.map((p) => (
                        <li
                          key={p.cle}
                          className={`generation__puce generation__puce--${p.etat}`}
                        >
                          {p.libelle}
                          <span className="visuellement-cache">
                            {" "}
                            :{" "}
                            {p.etat === "fait"
                              ? "fait"
                              : p.etat === "en_cours"
                                ? "en cours"
                                : p.etat === "echec"
                                  ? "en échec"
                                  : "à faire"}
                          </span>
                        </li>
                      ))}
                    </ol>
                    {o.en_echec ? (
                      /* En échec ou retiré : l'état en toutes lettres, ce qui ne va pas · quoi faire, puis les gestes. */
                      <div className="generation__echec">
                        <p className="generation__motif">
                          <span className={`ton ton--${o.ton}`}>
                            {o.statut}
                          </span>
                          <span>{o.detail}</span>
                        </p>
                        {!o.retire && o.essai?.erreur ? (
                          <details className="generation__details">
                            <summary>Détails</summary>
                            <p className="mono">{o.essai.erreur}</p>
                          </details>
                        ) : null}
                        <div className="generation__actions">
                          {boutons(
                            o.actions,
                            o.id,
                            "bouton bouton--petit",
                            o.nom,
                          )}
                        </div>
                        {alerte?.ou === o.id ? (
                          <p
                            id={`refus-objet-${o.id}`}
                            role="alert"
                            className="refus-du-geste"
                          >
                            {alerte.texte}
                          </p>
                        ) : null}
                        {o.ensuite ? (
                          <p className="generation__ensuite">{o.ensuite}</p>
                        ) : null}
                      </div>
                    ) : (
                      <div className="generation__statut">
                        <span
                          className={`generation__statut-texte generation__statut-texte--${o.ton}`}
                        >
                          {o.statut}
                          {/* L'étape où il en est, et depuis quand : en toutes lettres, relu à chaque lecture. */}
                          {o.depuis ? ` · ${depuisQuand(o.depuis)}` : ""}
                        </span>
                        <div className="generation__barre" aria-hidden="true">
                          <div
                            className={`generation__barre-plein generation__barre-plein--${o.ton}`}
                            style={{ width: `${o.pct}%` }}
                          />
                        </div>
                        <div className="generation__liens">
                          {o.planche ? (
                            <a
                              href={o.planche}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Voir la planche
                            </a>
                          ) : null}
                          {o.asset_id ? (
                            <span className="mono secondaire">
                              {o.asset_id}
                            </span>
                          ) : null}
                          {boutons(
                            o.actions,
                            o.id,
                            "bouton bouton--petit",
                            o.nom,
                          )}
                        </div>
                        {alerte?.ou === o.id ? (
                          <p
                            id={`refus-objet-${o.id}`}
                            role="alert"
                            className="refus-du-geste"
                          >
                            {alerte.texte}
                          </p>
                        ) : null}
                        {/* L'avertissement suit le bouton : un objet revenu au Look garde « Refaire » sur sa carte. */}
                        {o.ensuite ? (
                          <p className="generation__ensuite">{o.ensuite}</p>
                        ) : null}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-labelledby="taches-lot-h" className="generation__carte">
            <h2 id="taches-lot-h" className="generation__h">
              Tâches du projet
            </h2>
            <ListeTaches
              taches={g.taches}
              onChangement={changement}
              vide="Aucune tâche pour ce projet pour l'instant."
            />
          </section>
        </div>

        <aside
          aria-labelledby="generateurs-h"
          className="generation__carte generation__cote"
        >
          <div>
            <h2 id="generateurs-h" className="generation__h">
              Générateurs branchés
            </h2>
            <p className="generation__texte">
              Chacun est un adaptateur interchangeable. Tu en changes sans
              toucher au style, aux tests ni à la bibliothèque.
            </p>
          </div>
          <ul role="list" className="generation__generateurs">
            {g.generateurs.map((x) => (
              <li key={x.nom} className="generation__generateur">
                <div>
                  <span className="generation__objet-nom">{x.nom}</span>
                  <span className="generation__fournisseur">{x.detail}</span>
                </div>
                <span className={`ton ton--${x.ton}`}>{x.etat}</span>
              </li>
            ))}
          </ul>
          <Link to="/generateurs" className="bouton">
            Gérer les générateurs
          </Link>
        </aside>

        {/* Les gestes de l'étape viennent en dernier, après l'encart : l'ordre du clavier suit la lecture. */}
        <div className="generation__pied">
          <Link to={adresseProjet(lotId, "references")} className="bouton">
            ← Retour aux références
          </Link>
          {t.prets_revue > 0 ? (
            <Link
              to={adresseProjet(lotId, "revue")}
              className="bouton bouton--primaire"
            >
              {`Valider les objets · ${pluriel(t.prets_revue, "prêt", "prêts")} →`}
            </Link>
          ) : (
            <button
              type="button"
              className="bouton bouton--primaire"
              disabled
              title="Aucun objet prêt à valider"
            >
              Valider les objets · 0 prêt →
            </button>
          )}
        </div>
      </div>
    </>
  );
}
