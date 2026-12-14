import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { Link, useNavigate } from "react-router-dom";
import { PROJETS, adresseProjet } from "../../adresses";
import {
  api,
  champsRefuses,
  cleDuClic,
  estIntrouvable,
  messageErreur,
} from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import type {
  CleEtapeLot,
  EnTeteLot as EnTeteApi,
  EstimationAppliquerStyle,
} from "../../api/types";
import { ChampTexte } from "../../components/Champ";
import { allerAuPremierChampEnErreur } from "../../components/champs";
import { Erreur } from "../../components/Etats";
import { Etapes } from "../../components/Etapes";
import { Fenetre } from "../../components/Fenetre";
import { LIBELLES_ETAPES } from "../../components/libellesEtapes";
import { useTitreOnglet } from "../../components/titreOnglet";
import { versionAffichee } from "../Styles/commun";
import { CLES_ETAPES, nomDuLot, pluriel } from "./commun";

/** Le nom d'un projet : 120 caractères au plus, jamais vide (la même règle que l'API). */
export const NOM_MAX = 120;
export const NOM_VIDE = "Donne un nom au projet";

interface Props {
  lotId: number;
  etape: CleEtapeLot;
  /** Change quand l'écran du dessous a modifié le lot : l'en-tête se relit. */
  version: number;
  /** Le projet est lu : l'écran de l'étape peut s'ouvrir. */
  onTrouve?: () => void;
  /** Le projet n'existe pas (ou plus) : la page le dit, une fois. */
  onIntrouvable?: () => void;
}

/** En-tête des écrans d'un projet : fil d'Ariane, nom, thème, style, ligne d'état, les six étapes. Il donne son titre
 *  à l'onglet : « Validation · Port de pêche — Atelier 3D ». */
export function EnTeteLot({
  lotId,
  etape,
  version,
  onTrouve,
  onIntrouvable,
}: Props) {
  const naviguer = useNavigate();
  const [lot, setLot] = useState<EnTeteApi | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [renommer, setRenommer] = useState(false);
  const [nom, setNom] = useState("");
  // Ce qui est refusé sous le champ du nom : par l'écran avant l'envoi, ou par l'API (« champs.nom »).
  const [nomRefuse, setNomRefuse] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [appliquer, setAppliquer] = useState(false);
  /** « Dupliquer le projet » est parti : le bouton attend sa réponse. */
  const [duplication, setDuplication] = useState(false);
  const fermerAppliquer = useCallback(() => setAppliquer(false), []);
  const formulaireNom = useRef<HTMLFormElement>(null);
  useTitreOnglet(
    LIBELLES_ETAPES[CLES_ETAPES.indexOf(etape)],
    lot ? nomDuLot(lot.nom) : null,
  );

  const charger = useCallback(async () => {
    try {
      setLot(await api<EnTeteApi>(`/lots/${lotId}?etape=${etape}`));
      setErreur(null);
      onTrouve?.();
    } catch (e) {
      if (estIntrouvable(e)) onIntrouvable?.();
      else setErreur(messageErreur(e));
    }
  }, [lotId, etape, onTrouve, onIntrouvable]);

  useEffect(() => {
    charger();
  }, [charger, version]);

  // Un nom refusé : la page descend jusqu'au champ, qui reçoit le focus.
  useEffect(() => {
    if (nomRefuse && formulaireNom.current)
      allerAuPremierChampEnErreur(formulaireNom.current);
  }, [nomRefuse]);

  const enregistrerNom = async (e: FormEvent) => {
    e.preventDefault();
    const voulu = nom.trim();
    // La règle de l'API, dite avant l'envoi : rien ne part.
    if (!voulu) {
      setNomRefuse(NOM_VIDE);
      return;
    }
    try {
      setLot(
        await api<EnTeteApi>(`/lots/${lotId}`, {
          method: "PATCH",
          body: JSON.stringify({ nom: voulu }),
        }),
      );
      setRenommer(false);
      setNomRefuse(null);
      setMessage(null);
      signalerChangement();
    } catch (err) {
      const sousLeNom = champsRefuses(err).nom;
      if (sousLeNom) setNomRefuse(sousLeNom);
      else setMessage(messageErreur(err));
    }
  };

  const fermerRenommer = () => {
    setRenommer(false);
    setNomRefuse(null);
  };

  const dupliquer = async () => {
    // Une clé par clic : le même clic envoyé deux fois ne fait qu'une copie. Le bouton attend la réponse.
    setDuplication(true);
    try {
      const copie = await api<EnTeteApi>(`/lots/${lotId}/dupliquer`, {
        method: "POST",
        headers: { "Idempotency-Key": cleDuClic() },
      });
      signalerChangement();
      naviguer(adresseProjet(copie.id, "brief"));
    } catch (e) {
      setMessage(messageErreur(e));
    } finally {
      setDuplication(false);
    }
  };

  if (erreur) return <Erreur message={erreur} onReessayer={charger} />;
  if (!lot)
    return (
      <div className="entete-lot entete-lot--chargement" aria-busy="true" />
    );

  return (
    <div className="entete-lot">
      <nav aria-label="Fil d'Ariane" className="entete-lot__ariane">
        <Link to={PROJETS}>
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
            <path
              d="M9 3 L5 7 L9 11"
              style={{
                fill: "none",
                stroke: "currentColor",
                strokeWidth: 1.8,
                strokeLinecap: "round",
                strokeLinejoin: "round",
              }}
            />
          </svg>
          Projets
        </Link>
        <span aria-hidden="true">/</span>
        <span aria-current="page">{nomDuLot(lot.nom)}</span>
      </nav>

      <div className="entete-lot__ligne">
        {renommer ? (
          <form
            ref={formulaireNom}
            className="entete-lot__renommer"
            onSubmit={enregistrerNom}
            noValidate
          >
            <label htmlFor="entete-lot-nom" className="visuellement-cache">
              Nom du projet
            </label>
            <ChampTexte
              id="entete-lot-nom"
              valeur={nom}
              max={NOM_MAX}
              compteur
              erreur={nomRefuse}
              autoFocus
              onChange={(v) => {
                setNom(v);
                setNomRefuse(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape") fermerRenommer();
              }}
            />
            <button
              type="submit"
              className="bouton bouton--petit bouton--primaire"
            >
              Enregistrer
            </button>
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={fermerRenommer}
            >
              Annuler
            </button>
          </form>
        ) : (
          <>
            <h1 className="entete-lot__titre">{nomDuLot(lot.nom)}</h1>
            <button
              type="button"
              className="entete-lot__icone"
              aria-label="Renommer le projet"
              title="Renommer le projet"
              onClick={() => {
                setNom(lot.nom);
                setNomRefuse(null);
                setRenommer(true);
              }}
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 16 16"
                aria-hidden="true"
              >
                <path
                  d="M3 13 L3.6 10.4 L10.8 3.2 L12.8 5.2 L5.6 12.4 Z M9.6 4.4 L11.6 6.4"
                  style={{
                    fill: "none",
                    stroke: "currentColor",
                    strokeWidth: 1.5,
                    strokeLinejoin: "round",
                  }}
                />
              </svg>
            </button>
          </>
        )}
        {lot.style ? (
          <Link
            to={`/styles?style=${encodeURIComponent(lot.style.code)}`}
            className="entete-lot__puce"
          >
            {lot.style.libelle}
          </Link>
        ) : (
          <span className="entete-lot__puce">sans style</span>
        )}
        <span className="entete-lot__etat">{lot.ligne_etat}</span>
        <div className="entete-lot__actions">
          {lot.style_plus_recent ? (
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => setAppliquer(true)}
            >
              Appliquer la {versionAffichee(lot.style_plus_recent.version)}
            </button>
          ) : null}
          <button
            type="button"
            className="bouton bouton--petit"
            onClick={dupliquer}
            disabled={duplication}
          >
            Dupliquer le projet
          </button>
        </div>
      </div>
      {message ? (
        <p role="alert" className="entete-lot__message">
          {message}
        </p>
      ) : null}

      <Etapes
        etapes={lot.etapes.map((e) => ({
          cle: e.cle,
          libelle: e.libelle,
          lien: e.lien,
          faite: e.faite,
          atteinte: e.atteinte,
        }))}
        courante={Math.max(
          0,
          lot.etapes.findIndex((e) => e.cle === etape),
        )}
        // L'étape où en est le projet (1 à 6 ; terminé, il n'en a plus) : la frise la montre quand on en regarde
        // une autre.
        enCours={
          lot.etape_courante >= 1 && lot.etape_courante <= lot.etapes.length
            ? lot.etape_courante - 1
            : undefined
        }
      />

      {lot.style_plus_recent ? (
        <AppliquerStyle
          ouverte={appliquer}
          lotId={lotId}
          cible={lot.style_plus_recent}
          onFermer={fermerAppliquer}
        />
      ) : null}
    </div>
  );
}

/** « Appliquer la vN » (correction 11, dessiné nulle part) : l'estimation seulement ; le lancement attend la fabrication. */
function AppliquerStyle({
  ouverte,
  lotId,
  cible,
  onFermer,
}: {
  ouverte: boolean;
  lotId: number;
  cible: { id: number; libelle: string };
  onFermer: () => void;
}) {
  const [estimation, setEstimation] = useState<EstimationAppliquerStyle | null>(
    null,
  );
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    if (!ouverte) return;
    setEstimation(null);
    api<EstimationAppliquerStyle>(
      `/lots/${lotId}/appliquer-style?style_id=${cible.id}`,
    )
      .then(setEstimation)
      .catch((e) => setErreur(messageErreur(e)));
  }, [ouverte, lotId, cible.id]);

  return (
    <Fenetre
      ouverte={ouverte}
      titre={`Appliquer « ${cible.libelle} »`}
      onFermer={onFermer}
    >
      <div className="fenetre-lot__corps">
        {erreur ? <Erreur message={erreur} /> : null}
        {estimation ? (
          <>
            <p>
              Une nouvelle version du style ne touche aucun projet. Voici ce
              qu'il faudrait refaire pour que ce projet la reprenne.
            </p>
            {estimation.objets_code.length + estimation.objets_ia.length ===
            0 ? (
              <p className="secondaire">
                Aucun objet fabriqué dans ce projet pour l'instant : rien à
                refaire.
              </p>
            ) : (
              <ul role="list" className="fenetre-lot__liste">
                <li>
                  {pluriel(
                    estimation.objets_code.length,
                    "objet fait par script",
                    "objets faits par script",
                  )}{" "}
                  à refaire, sans crédit
                  {estimation.objets_code.length
                    ? ` : ${estimation.objets_code.join(", ")}`
                    : ""}
                </li>
                <li>
                  {pluriel(
                    estimation.objets_ia.length,
                    "objet fait par IA",
                    "objets faits par IA",
                  )}{" "}
                  à refaire · ≈{" "}
                  {pluriel(estimation.credits, "crédit", "crédits")} Meshy
                  {estimation.objets_ia.length
                    ? ` : ${estimation.objets_ia.join(", ")}`
                    : ""}
                </li>
              </ul>
            )}
            {!estimation.lancement_possible ? (
              <p role="status" className="fenetre-lot__note">
                {estimation.raison}.
              </p>
            ) : null}
          </>
        ) : null}
      </div>
    </Fenetre>
  );
}
