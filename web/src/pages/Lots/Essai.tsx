import { lazy, Suspense, useCallback, useEffect, useId, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { adresseProjet } from "../../adresses";
import { api, messageErreur } from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import type { EssaiVue } from "../../api/types";
import type {
  LumiereEssai,
  VueEssai,
} from "../../components/afficheur3d/sceneEssai";
import { Chargement, Erreur, EtatVide } from "../../components/Etats";
import "./Validation.css";
import "./Essai.css";

// three.js ne se charge qu'à l'ouverture de la scène.
const ScenesEssai3D = lazy(() =>
  import("./ScenesEssai3D").then((m) => ({ default: m.ScenesEssai3D })),
);

interface Props {
  lotId: number;
  onChangement: () => void;
}

type Question = "tailles" | "ambiance";
type Reponse = "oui" | "non";

const metres = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** La scène pour qui ne la voit pas : les objets gardés dans l'ordre de la scène, chacun avec sa hauteur et ce que le
 *  verdict dit de lui, puis le personnage qui sert d'échelle. Repliée sous la scène ; la vue 3D la donne pour
 *  description à un lecteur d'écran. */
function SceneEnTexte({
  id,
  donnees,
  absents,
}: {
  id: string;
  donnees: EssaiVue;
  /** Les objets qui manquent à la scène (fichier 3D absent ou illisible). */
  absents: number[];
}) {
  return (
    <details className="scene-texte">
      <summary>La scène en texte</summary>
      <div id={id}>
        <p className="scene-texte__intro">De gauche à droite, vus de face :</p>
        <ul role="list" className="scene-texte__liste">
          {donnees.objets.map((o) => {
            const dit = donnees.verdict.raisons
              .filter((r) => !r.ok && r.objets.includes(o.id))
              .map((r) => r.texte);
            return (
              <li key={o.id}>
                <b>{o.nom}</b>
                {" · "}
                {o.hauteur_m === null
                  ? "hauteur inconnue"
                  : `${metres.format(o.hauteur_m)} m de haut`}
                {o.marque ? ` · ${o.marque}` : ""}
                {absents.includes(o.id) ? " · absent de la scène" : ""}
                {" · "}
                {dit.length ? dit.join(" ; ") : "rien à signaler"}
              </li>
            );
          })}
          <li>
            <b>Personnage</b> · {metres.format(donnees.personnage_m)} m de haut,
            pour l'échelle
          </li>
        </ul>
      </div>
    </details>
  );
}

/** Un lien qui ramène à une étape d'avant porte la flèche de son rôle, « ← », une seule fois. */
function retour(texte: string): string {
  return texte.startsWith("←") ? texte : `← ${texte}`;
}

/** Essai : les objets gardés ensemble dans une scène, le verdict de l'app, deux questions, puis « Récupérer pour mon jeu ». */
export function Essai({ lotId, onChangement }: Props) {
  const naviguer = useNavigate();
  const [donnees, setDonnees] = useState<EssaiVue | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [vue, setVue] = useState<VueEssai>("ensemble");
  const [lumiere, setLumiere] = useState<LumiereEssai>("jour");
  const [selection, setSelection] = useState<{
    id: number;
    nom: string;
  } | null>(null);
  const [manquants, setManquants] = useState<number[]>([]);
  const [reponses, setReponses] = useState<Partial<Record<Question, Reponse>>>(
    {},
  );
  const [occupe, setOccupe] = useState(false);
  const [refus, setRefus] = useState<string | null>(null);
  const idTexte = useId();

  const charger = useCallback(async () => {
    try {
      setDonnees(await api<EssaiVue>(`/lots/${lotId}/essai`));
      setErreur(null);
    } catch (e) {
      setErreur(messageErreur(e));
    }
  }, [lotId]);

  useEffect(() => {
    charger();
  }, [charger]);

  const recuperer = async () => {
    setOccupe(true);
    setRefus(null);
    try {
      await api<EssaiVue>(`/lots/${lotId}/essai/accepter`, { method: "POST" });
      signalerChangement();
      onChangement();
      naviguer(adresseProjet(lotId, "jeu"));
    } catch (e) {
      setRefus(messageErreur(e));
      setOccupe(false);
    }
  };

  if (erreur) return <Erreur message={erreur} onReessayer={charger} />;
  if (!donnees) return <Chargement texte="Chargement de l'essai…" />;

  const versValidation = adresseProjet(lotId, "revue");
  // Un objet fabriqué n'est pas décidé : le compte de la Validation, en un seul message, avec son lien.
  const pasPret = donnees.pas_pret;
  if (donnees.objets.length === 0) {
    return (
      <EtatVide
        titre={
          pasPret?.texte ??
          donnees.refus ??
          "Aucun objet gardé : rien à essayer"
        }
        texte={
          pasPret
            ? "Décide chaque objet à la Validation : les objets gardés s'essaient ici."
            : "Garde au moins un objet à la validation pour l'essayer ici."
        }
        enfants={
          <Link to={pasPret?.lien.vers ?? versValidation} className="bouton">
            {pasPret ? retour(pasPret.lien.texte) : "← Revenir à la validation"}
          </Link>
        }
      />
    );
  }

  const verdict = donnees.verdict;
  // L'objet touché dans la scène, et la Validation ouverte sur lui (le lien vient de l'API).
  const revoir = selection
    ? donnees.objets.find((o) => o.id === selection.id)?.revoir
    : null;
  const repondu = Object.keys(reponses).length === 2;
  const tousOui = repondu && Object.values(reponses).every((r) => r === "oui");
  // Sans fichier sur le disque, ou un fichier que le navigateur n'a pas su lire.
  const absents = donnees.objets.filter(
    (o) => !o.modele || manquants.includes(o.id),
  );
  const nomsManquants = absents.map((o) => o.nom);
  // Les objets repris d'un autre projet : déjà dans la bibliothèque, ils entrent quand même dans la scène et le pack.
  const repris = donnees.objets.filter((o) => o.marque);
  const repondre = (q: Question, r: Reponse) =>
    setReponses((avant) => ({ ...avant, [q]: r }));
  // Après un « Non » : la Validation, et pour « Changer les looks » sur les objets gardés seulement, chacun avec
  // « Revenir dessus ».
  const suites: Record<Question, string> = {
    tailles: versValidation,
    ambiance: adresseProjet(lotId, "revue", { gardes: 1 }),
  };

  return (
    <div className="essai">
      <div className="validation__fiche">
        <div className="validation__visionneuse">
          <div className="essai__scene">
            <Suspense
              fallback={
                <p className="scene3d__etat">Chargement de la scène…</p>
              }
            >
              <ScenesEssai3D
                objets={donnees.objets
                  .filter((o) => o.modele)
                  .map((o) => ({
                    id: o.id,
                    nom: o.nom,
                    url: o.modele!,
                    position: o.position,
                  }))}
                vue={vue}
                onVue={setVue}
                lumiere={lumiere}
                onLumiere={setLumiere}
                onSelection={setSelection}
                onManquants={setManquants}
                description={idTexte}
              />
            </Suspense>
            {selection ? (
              <div className="essai__selection" role="status">
                <b>Sélection : {selection.nom}</b>
                {revoir ? (
                  <Link to={revoir} className="bouton bouton--petit">
                    Revoir cet objet
                  </Link>
                ) : null}
              </div>
            ) : null}
          </div>
          {nomsManquants.length ? (
            <p className="essai__manquants" role="status">
              Absent de la scène : {nomsManquants.join(", ")} (fichier 3D
              illisible).
            </p>
          ) : null}
          {repris.length ? (
            <ul
              role="list"
              className="essai__repris"
              aria-label="Objets repris"
            >
              {repris.map((o) => (
                <li key={o.id}>
                  {o.nom} <span className="essai__marque">{o.marque}</span>
                </li>
              ))}
            </ul>
          ) : null}
          <SceneEnTexte
            id={idTexte}
            donnees={donnees}
            absents={absents.map((o) => o.id)}
          />
        </div>

        <section aria-labelledby="essai-titre" className="validation__decision">
          <div>
            <h2 id="essai-titre" className="brief__titre">
              Tes objets ensemble
            </h2>
            <p className="secondaire">
              Une disposition d'essai, avec un personnage de 1,75 m pour
              l'échelle.
            </p>
          </div>

          <div className={`verdict verdict--${verdict.etat}`}>
            <p className="verdict__titre">
              <i aria-hidden="true">{verdict.etat === "ok" ? "✓" : "!"}</i>
              {verdict.titre}
            </p>
            <ul role="list" className="verdict__raisons">
              {verdict.raisons.map((r) => (
                <li key={r.texte} className={r.ok ? "" : "est-ko"}>
                  {r.texte}
                </li>
              ))}
            </ul>
          </div>

          <div
            className="guide"
            role="group"
            aria-label="Regarde-les en 2 questions"
          >
            <p className="guide__titre">Regarde-les en 2 questions</p>
            {(
              [
                [
                  "tailles",
                  "Les tailles se tiennent bien entre elles ?",
                  "Passer en vue du joueur",
                  () => setVue("joueur"),
                  "Corrige la taille de l'objet concerné depuis la validation.",
                  "Revoir un objet",
                ],
                [
                  "ambiance",
                  "L'ambiance te plaît ?",
                  "Voir la scène le soir",
                  () => setLumiere("soir"),
                  "Essaie un autre éclairage, ou change le look des objets : reviens sur l'objet à la validation, puis refais-le.",
                  "Changer les looks",
                ],
              ] as Array<[Question, string, string, () => void, string, string]>
            ).map(([q, intitule, lienAide, aide, texteSuite, boutonSuite]) => (
              <div key={q} className="guide__question">
                <div className="guide__ligne">
                  <span id={`q-${q}`}>{intitule}</span>
                  <div
                    role="group"
                    aria-labelledby={`q-${q}`}
                    className="guide__reponses"
                  >
                    <button
                      type="button"
                      aria-pressed={reponses[q] === "oui"}
                      className={reponses[q] === "oui" ? "est-oui" : ""}
                      onClick={() => repondre(q, "oui")}
                    >
                      Oui
                    </button>
                    <button
                      type="button"
                      aria-pressed={reponses[q] === "non"}
                      className={reponses[q] === "non" ? "est-non" : ""}
                      onClick={() => repondre(q, "non")}
                    >
                      Non
                    </button>
                  </div>
                </div>
                <button type="button" className="lien-bouton" onClick={aide}>
                  {lienAide}
                </button>
                {reponses[q] === "non" ? (
                  <div className="guide__suite">
                    <p>{texteSuite}</p>
                    <Link to={suites[q]} className="bouton bouton--petit">
                      {boutonSuite}
                    </Link>
                  </div>
                ) : null}
              </div>
            ))}
            {repondu ? (
              <p
                className={`guide__bilan ${tousOui ? "est-bon" : "est-doute"}`}
              >
                {tousOui
                  ? "✓ Tout te plaît : tu peux récupérer les objets pour ton jeu."
                  : "Suis la suggestion en orange, ou récupère-les quand même si ça te va."}
              </p>
            ) : null}
          </div>

          {pasPret && !refus ? (
            <p className="essai__pas-pret" role="status">
              {pasPret.texte}
              {" · "}
              <Link to={pasPret.lien.vers}>{pasPret.lien.texte}</Link>
            </p>
          ) : refus || (!donnees.peut_accepter && donnees.refus) ? (
            <p className="essai__refus" role="alert">
              {refus ?? donnees.refus}
            </p>
          ) : null}
          {donnees.acceptation ? (
            <p className="essai__accepte" role="status">
              <i aria-hidden="true">✓</i> {donnees.acceptation.texte}
            </p>
          ) : null}
          <div className="essai__actions barre-etape">
            {donnees.acceptation ? (
              <Link
                to={donnees.acceptation.bouton.vers}
                className="bouton bouton--primaire essai__recuperer"
              >
                {donnees.acceptation.bouton.texte}
              </Link>
            ) : (
              <button
                type="button"
                className={`bouton bouton--primaire essai__recuperer${tousOui ? " est-conseille" : ""}`}
                disabled={occupe || !donnees.peut_accepter}
                onClick={recuperer}
              >
                Récupérer pour mon jeu →
              </button>
            )}
          </div>
          {/* Revenir : un bouton simple, hors de la barre de l'étape qui reste sous le pouce. */}
          <Link to={versValidation} className="bouton essai__retour">
            ← Revenir à la validation
          </Link>
        </section>
      </div>
    </div>
  );
}
