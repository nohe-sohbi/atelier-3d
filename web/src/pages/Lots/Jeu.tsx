import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { adresseProjet } from "../../adresses";
import { api, messageErreur } from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import type { FichierPack, JeuVue, Logiciel, Pack } from "../../api/types";
import { Chargement, Erreur, EtatVide } from "../../components/Etats";
import { pluriel } from "./commun";
import "./Validation.css";
import "./Jeu.css";

/** Pendant la préparation, l'écran se relit toutes les 2 s. Après un clic sur « Télécharger », il se relit encore
 *  quelques fois : le serveur rend le projet « Terminé » en servant le .zip. */
const RAPIDE_MS = 2000;
const RELECTURES_APRES_TELECHARGEMENT = 5;

/** Ce que fait chaque fichier commun du pack, sous son nom. */
const ROLES: Record<FichierPack["role"], string> = {
  objet: "",
  script: "Pose la collision de chaque objet à l'import",
  lisez_moi: "Le mode d'emploi, pour ton logiciel",
};

interface Props {
  lotId: number;
  /** Le projet a changé (pack prêt, projet terminé) : l'en-tête se relit. */
  onChangement: () => void;
}

/** Projet · 6 Jeu : le pack des objets gardés, préparé pour le logiciel choisi, vérifié, à télécharger. */
export function Jeu({ lotId, onChangement }: Props) {
  const [donnees, setDonnees] = useState<JeuVue | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [alerte, setAlerte] = useState<string | null>(null);
  const [occupe, setOccupe] = useState(false);
  const [relectures, setRelectures] = useState(0);
  const signature = useRef<string | null>(null);

  const charger = useCallback(async () => {
    try {
      const v = await api<JeuVue>(`/lots/${lotId}/jeu`);
      setDonnees(v);
      setErreur(null);
      // Le worker finit le pack sans l'écran, et le téléchargement termine le projet : l'en-tête et le menu se relisent.
      const s = `${v.logiciel}|${v.pack.etat}|${v.termine?.date ?? ""}`;
      if (signature.current !== null && signature.current !== s) {
        onChangement();
        signalerChangement();
      }
      signature.current = s;
    } catch (e) {
      setErreur(messageErreur(e));
    }
  }, [lotId, onChangement]);

  useEffect(() => {
    charger();
  }, [charger]);

  useEffect(() => {
    if (!donnees) return;
    const suivre =
      donnees.pack.etat === "preparation" ||
      (relectures > 0 && !donnees.termine);
    if (!suivre) return;
    const minuteur = window.setTimeout(() => {
      setRelectures((n) => Math.max(0, n - 1));
      charger();
    }, RAPIDE_MS);
    return () => window.clearTimeout(minuteur);
  }, [donnees, relectures, charger]);

  const agir = async (action: () => Promise<unknown>) => {
    setOccupe(true);
    setAlerte(null);
    try {
      await action();
      await charger();
    } catch (e) {
      setAlerte(messageErreur(e));
    } finally {
      setOccupe(false);
    }
  };

  const choisir = (code: Logiciel) => {
    if (!donnees || code === donnees.logiciel) return;
    void agir(() =>
      api(`/lots/${lotId}/jeu/logiciel`, {
        method: "POST",
        body: JSON.stringify({ logiciel: code }),
      }),
    );
  };
  const preparer = () =>
    void agir(() => api(`/lots/${lotId}/jeu/preparer`, { method: "POST" }));
  const telecharge = () => setRelectures(RELECTURES_APRES_TELECHARGEMENT);

  if (erreur) return <Erreur message={erreur} onReessayer={charger} />;
  if (!donnees) return <Chargement texte="Chargement du pack…" />;
  if (donnees.objets === 0) {
    return (
      <EtatVide
        titre="Aucun objet gardé : pas de pack à récupérer"
        texte="Garde au moins un objet à la validation : il entrera dans le pack."
        enfants={
          <Link to={adresseProjet(lotId, "revue")} className="bouton">
            ← Revenir à la validation
          </Link>
        }
      />
    );
  }

  const { pack, emploi, termine } = donnees;
  const urlPack = pack.etat === "pret" ? pack.telecharger?.url : undefined;
  const dejaTelecharge = termine?.url != null && termine.url === urlPack;

  return (
    <div className="jeu">
      {termine ? (
        <div className="jeu__termine" role="status">
          <p className="jeu__termine-texte">
            <i aria-hidden="true">✓</i>
            {termine.texte}
          </p>
          {termine.url && !dejaTelecharge ? (
            <a
              href={termine.url}
              download
              className="bouton bouton--petit"
              onClick={telecharge}
            >
              Télécharger à nouveau
            </a>
          ) : null}
          <Link to="/" className="bouton bouton--petit">
            Créer autre chose
          </Link>
        </div>
      ) : null}

      <div className="validation__fiche">
        <div className="jeu__colonne">
          <section aria-labelledby="jeu-contenu" className="jeu__carte">
            <h2 id="jeu-contenu" className="jeu__titre">
              Ce que contient le pack
            </h2>
            <Contenu pack={pack} objets={donnees.objets} />
          </section>

          <section aria-labelledby="jeu-logiciel" className="jeu__carte">
            <h2 id="jeu-logiciel" className="jeu__titre">
              Pour quel logiciel ?
            </h2>
            <p className="jeu__aide">
              Le pack se prépare pour lui : les bons fichiers, et leur mode
              d'emploi.
            </p>
            <div
              role="group"
              aria-labelledby="jeu-logiciel"
              className="jeu__logiciels"
            >
              {donnees.logiciels.map((l) => (
                <button
                  key={l.code}
                  type="button"
                  className={`jeu__logiciel${l.choisi ? " est-choisi" : ""}`}
                  aria-pressed={l.choisi}
                  disabled={occupe}
                  onClick={() => choisir(l.code)}
                >
                  <b>{l.libelle}</b>
                  <small>{l.detail}</small>
                </button>
              ))}
            </div>
          </section>

          <section aria-labelledby="jeu-verif" className="jeu__carte">
            <h2 id="jeu-verif" className="jeu__titre">
              Vérification finale
            </h2>
            {pack.etat === "pret" && pack.verification.length ? (
              <ul role="list" className="jeu__verifs">
                {pack.verification.map((v) => (
                  <li key={v.code} className={v.ok ? "est-ok" : "est-ko"}>
                    <i aria-hidden="true">{v.ok ? "✓" : "!"}</i>
                    <div>
                      <span>{v.libelle}</span>
                      {v.detail ? <small>{v.detail}</small> : null}
                      {v.action ? (
                        <Link to={v.action.lien} className="jeu__revoir">
                          {v.action.libelle}
                        </Link>
                      ) : null}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="jeu__aide">
                Elle se fait sur les fichiers du pack, dès qu'il est prêt.
              </p>
            )}
          </section>
        </div>

        <section
          aria-labelledby="jeu-pack"
          className="validation__decision jeu__panneau"
        >
          <Panneau
            pack={pack}
            logiciel={emploi.logiciel}
            dejaTelecharge={dejaTelecharge}
            occupe={occupe}
            onPreparer={preparer}
            onTelecharge={telecharge}
          />
          {pack.etat !== "pret" && donnees.autres_packs.length ? (
            <div className="jeu__autres">
              <p>Déjà prêt pour un autre logiciel :</p>
              <ul role="list">
                {donnees.autres_packs.map((a) => (
                  <li key={a.logiciel}>
                    <a href={a.url} download onClick={telecharge}>
                      {a.libelle} · {a.nom_zip}
                    </a>{" "}
                    <small>{a.poids}</small>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {alerte ? (
            <p role="alert" className="entete-lot__message">
              {alerte}
            </p>
          ) : null}
          <details className="jeu__emploi">
            <summary>Comment les utiliser dans {emploi.logiciel}</summary>
            <ol>
              {emploi.etapes.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ol>
          </details>
        </section>
      </div>
    </div>
  );
}

/** « Ce que contient le pack » : un fichier par objet (son image, son nom, son poids), puis les fichiers communs. */
function Contenu({ pack, objets }: { pack: Pack; objets: number }) {
  if (pack.etat !== "pret") {
    return (
      <p className="jeu__aide">
        {pack.etat === "preparation"
          ? `${pluriel(objets, "objet", "objets")} en préparation : la liste des fichiers arrive quand le pack est prêt.`
          : `${pluriel(objets, "objet", "objets")} à mettre dans le pack.`}
      </p>
    );
  }
  return (
    <ul role="list" className="jeu__contenu">
      {pack.contenu.map((f) => (
        <li key={f.fichier} className="jeu__fichier">
          {f.image ? (
            <img src={f.image} alt="" />
          ) : (
            <span aria-hidden="true" className="jeu__icone">
              {f.fichier.split(".").pop()?.toUpperCase()}
            </span>
          )}
          <div>
            <b>{f.objet ?? f.fichier}</b>
            <small>
              {f.objet ? <code>{f.fichier}</code> : ROLES[f.role]}
              {f.marque ? (
                <span className="jeu__marque">{f.marque}</span>
              ) : null}
            </small>
          </div>
          <small className="jeu__poids">{f.poids}</small>
        </li>
      ))}
    </ul>
  );
}

interface PanneauProps {
  pack: Pack;
  logiciel: string;
  dejaTelecharge: boolean;
  occupe: boolean;
  onPreparer: () => void;
  onTelecharge: () => void;
}

/** La colonne d'action : préparer, suivre la préparation, réessayer, ou télécharger le pack prêt. */
function Panneau({
  pack,
  logiciel,
  dejaTelecharge,
  occupe,
  onPreparer,
  onTelecharge,
}: PanneauProps) {
  if (pack.etat === "pret" && pack.telecharger) {
    const aRegarder = pack.verification.filter((v) => !v.ok).length;
    const resume = `${pluriel(pack.nb_fichiers, "fichier", "fichiers")} · ${pack.poids}`;
    return (
      <>
        <div>
          <h2 id="jeu-pack" className="brief__titre">
            Prêt à récupérer
          </h2>
          <p className="secondaire">
            {pluriel(pack.nb_objets, "objet", "objets")} · {resume}
          </p>
        </div>
        <div className={`verdict verdict--${aRegarder ? "attention" : "ok"}`}>
          <p className="verdict__titre">
            <i aria-hidden="true">{aRegarder ? "!" : "✓"}</i>
            {aRegarder
              ? `${pluriel(aRegarder, "point", "points")} à regarder`
              : "Tout est vérifié"}
          </p>
          {aRegarder ? (
            <p className="jeu__verdict">
              Le pack se télécharge quand même : la « Vérification finale » dit
              quoi revoir.
            </p>
          ) : null}
        </div>
        <div className="jeu__actions barre-etape">
          <a
            href={pack.telecharger.url}
            download
            className="bouton bouton--primaire jeu__telecharger"
            onClick={onTelecharge}
          >
            {dejaTelecharge
              ? "Télécharger à nouveau"
              : pack.telecharger.libelle}
          </a>
          <small className="jeu__zip">
            {pack.nom_zip} · {resume}
          </small>
        </div>
      </>
    );
  }
  if (pack.etat === "preparation") {
    return (
      <div>
        <h2 id="jeu-pack" className="brief__titre">
          Préparation du pack
        </h2>
        <p role="status" className="jeu__progression">
          {pack.progression}
        </p>
        <p className="secondaire">
          Tu peux quitter l'écran : une notification te préviendra quand le pack
          sera prêt.
        </p>
      </div>
    );
  }
  if (pack.etat === "echec" && pack.erreur) {
    const e = pack.erreur;
    return (
      <>
        <h2 id="jeu-pack" className="brief__titre">
          Le pack n'a pas pu être préparé
        </h2>
        <div className="jeu__echec" role="alert">
          {e.objet ? (
            <b>
              {e.objet}
              {e.fichier ? ` · ${e.fichier}` : ""}
            </b>
          ) : null}
          <p>{e.message}</p>
        </div>
        <div className="jeu__actions barre-etape">
          <button
            type="button"
            className="bouton bouton--primaire jeu__telecharger"
            disabled={occupe}
            onClick={onPreparer}
          >
            {e.action.libelle}
          </button>
        </div>
      </>
    );
  }
  return (
    <>
      <div>
        <h2 id="jeu-pack" className="brief__titre">
          Pack à préparer
        </h2>
        <p className="secondaire">
          L'app écrit les fichiers pour {logiciel}, puis les vérifie. Tu peux
          quitter l'écran pendant ce temps.
        </p>
      </div>
      <div className="jeu__actions barre-etape">
        <button
          type="button"
          className="bouton bouton--primaire jeu__telecharger"
          disabled={occupe}
          onClick={onPreparer}
        >
          Préparer le pack
        </button>
      </div>
    </>
  );
}
