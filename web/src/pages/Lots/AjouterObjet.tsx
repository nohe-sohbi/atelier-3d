import { useEffect, useRef, useState } from "react";
import {
  api,
  champsRefuses,
  cleDuClic,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import type { AjoutObjet, EstimationAjout, ObjetAjoute } from "../../api/types";
import {
  BROUILLONS,
  ecrireBrouillon,
  effacerBrouillon,
  lireBrouillon,
} from "../../components/brouillon";
import { ChampNombre, ChampTexte } from "../../components/Champ";
import {
  INDIQUE_UN_NOMBRE,
  allerA,
  allerAuPremierChampEnErreur,
} from "../../components/champs";
import { Fenetre } from "../../components/Fenetre";

/** Le nom d'un objet : 120 caractères au plus, jamais vide (la règle de l'API). */
export const NOM_OBJET_MAX = 120;
export const NOM_OBJET_VIDE = "Donne un nom à l'objet";
/** Les trois côtés d'une taille, en mètres, tels que l'API les nomme. */
export const COTES = [
  ["largeur", "Largeur"],
  ["profondeur", "Profondeur"],
  ["hauteur", "Hauteur"],
] as const;
export type Cote = (typeof COTES)[number][0];

/** Ce que la fenêtre garde en brouillon : le nom et la taille tapés. */
interface Saisie {
  nom: string;
  largeur: number | null;
  profondeur: number | null;
  hauteur: number | null;
}

const VIDE: Saisie = {
  nom: "",
  largeur: null,
  profondeur: null,
  hauteur: null,
};

interface Props {
  lotId: number;
  ouverte: boolean;
  /** « + Ajouter un objet », tel que l'API le donne : le bouton de chaque façon, la question, l'aide. */
  ajout: AjoutObjet;
  onFermer: () => void;
  /** L'objet est ajouté : l'étape Objets relue, et l'objet. */
  onAjoute: (vue: ObjetAjoute, nom: string) => void;
}

/** La fenêtre « + Ajouter un objet » : un nom et une taille en mètres. Le nom tapé, l'API dit la façon qu'il prendra
 *  (« Par IA · 42 crédits ») et la fenêtre prend le bouton de cette façon, avec le prix de son clic (« Ajouter · 12
 *  crédits » une fois la liste validée). Ce qui est tapé se garde en brouillon, fenêtre fermée comme page rechargée ;
 *  il s'efface une fois l'objet ajouté. */
export function AjouterObjet({
  lotId,
  ouverte,
  ajout,
  onFermer,
  onAjoute,
}: Props) {
  const cle = BROUILLONS.ajout(lotId);
  const [saisie, setSaisie] = useState<Saisie>(
    () => lireBrouillon<Saisie>(cle) ?? VIDE,
  );
  const [estimation, setEstimation] = useState<EstimationAjout | null>(null);
  const [champs, setChamps] = useState<ChampsRefuses>({});
  const [refus, setRefus] = useState<string | null>(null);
  const [refusVu, setRefusVu] = useState(0);
  // Dans un projet dont l'essai est accepté, sa question se pose d'abord.
  const [question, setQuestion] = useState(false);
  const [occupe, setOccupe] = useState(false);
  const refCorps = useRef<HTMLDivElement>(null);
  const refRefus = useRef<HTMLParagraphElement>(null);

  // Ouverte : ce qui était tapé revient tel quel.
  useEffect(() => {
    if (!ouverte) return;
    setSaisie(lireBrouillon<Saisie>(cle) ?? VIDE);
    setChamps({});
    setRefus(null);
    setQuestion(false);
  }, [ouverte, cle]);

  // Le nom tapé : la façon qu'il prendra, et donc le bouton et son prix.
  useEffect(() => {
    if (!ouverte) return;
    const nom = saisie.nom.trim();
    if (!nom) {
      setEstimation(null);
      return;
    }
    const controle = new AbortController();
    const minuteur = window.setTimeout(() => {
      api<EstimationAjout>(`/lots/${lotId}/estimation-ajout`, {
        method: "POST",
        body: JSON.stringify({ nom }),
        signal: controle.signal,
      })
        .then(setEstimation)
        .catch(() => {
          if (!controle.signal.aborted) setEstimation(null);
        });
    }, 250);
    return () => {
      window.clearTimeout(minuteur);
      controle.abort();
    };
  }, [ouverte, saisie.nom, lotId]);

  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refCorps.current ?? document))
      allerA(refRefus.current);
  }, [refusVu]);

  const changer = (partiel: Partial<Saisie>, ...retapes: string[]) => {
    const suivante = { ...saisie, ...partiel };
    setSaisie(suivante);
    ecrireBrouillon(cle, suivante);
    setChamps((c) => {
      const reste = { ...c };
      for (const k of retapes) delete reste[k];
      return reste;
    });
    setQuestion(false);
  };

  const voie = estimation?.voie ?? null;
  const bouton = voie ? ajout.boutons[voie] : null;
  // Le nom tapé, la façon qu'il prendra arrive : le bouton attend de savoir son prix.
  const attend = saisie.nom.trim() !== "" && bouton === null;

  const envoyer = async (confirme = false) => {
    setRefus(null);
    // Les règles que l'écran connaît, dites avant l'envoi : rien ne part.
    const locaux: ChampsRefuses = {};
    if (!saisie.nom.trim()) locaux.nom = NOM_OBJET_VIDE;
    for (const [cote] of COTES)
      if (saisie[cote] === null)
        locaux[`dimensions.${cote}`] = INDIQUE_UN_NOMBRE;
    if (Object.keys(locaux).length > 0) {
      setChamps(locaux);
      setRefusVu((n) => n + 1);
      return;
    }
    if (!bouton) return; // la façon du nom tapé n'est pas encore là : le bouton attend
    if (ajout.confirmation && !confirme) {
      setQuestion(true);
      return;
    }
    setOccupe(true);
    try {
      const vue = await api<ObjetAjoute>(`/lots/${lotId}/objets`, {
        method: "POST",
        // La clé du clic : le même clic envoyé deux fois n'ajoute qu'un objet.
        headers: { "Idempotency-Key": cleDuClic() },
        body: JSON.stringify({
          nom: saisie.nom.trim(),
          dimensions: {
            largeur: saisie.largeur,
            profondeur: saisie.profondeur,
            hauteur: saisie.hauteur,
          },
          // Le prix que dit le bouton part avec le clic : l'app refuse le geste s'il a changé.
          ...bouton.corps,
          ...(confirme ? { confirme: true } : {}),
        }),
      });
      effacerBrouillon(cle);
      setSaisie(VIDE);
      onAjoute(vue, saisie.nom.trim());
    } catch (e) {
      const sousLesChamps = champsRefuses(e);
      setChamps(sousLesChamps);
      setRefus(Object.keys(sousLesChamps).length > 0 ? null : messageErreur(e));
      setQuestion(false);
      setRefusVu((n) => n + 1);
    } finally {
      setOccupe(false);
    }
  };

  return (
    <Fenetre ouverte={ouverte} titre="Ajouter un objet" onFermer={onFermer}>
      <p className="fenetre-lot__sous-titre">
        Décris-le : son nom et sa taille. L'app choisit comment le fabriquer,
        comme pour les objets de la liste ; tu peux le changer ensuite sur sa
        ligne.
      </p>
      <div className="fenetre-lot__corps" ref={refCorps}>
        <div className="ajout__champ">
          <label htmlFor="ajout-nom">Nom</label>
          <ChampTexte
            id="ajout-nom"
            large
            max={NOM_OBJET_MAX}
            compteur
            placeholder="Ex. : Lanterne"
            valeur={saisie.nom}
            erreur={champs.nom}
            aide={
              estimation?.voie_texte ? (
                <span role="status">{estimation.voie_texte}</span>
              ) : undefined
            }
            onChange={(v) => changer({ nom: v }, "nom")}
          />
        </div>
        <fieldset className="ajout__taille">
          <legend>Taille, en mètres</legend>
          <div className="ajout__cotes">
            {COTES.map(([cote, libelle]) => (
              <div key={cote} className="ajout__champ">
                <label htmlFor={`ajout-${cote}`}>{libelle}</label>
                <ChampNombre
                  id={`ajout-${cote}`}
                  entier={false}
                  large
                  valeur={saisie[cote]}
                  erreur={champs[`dimensions.${cote}`]}
                  onChange={(v) =>
                    changer(
                      { [cote]: v } as Partial<Saisie>,
                      `dimensions.${cote}`,
                    )
                  }
                />
              </div>
            ))}
          </div>
        </fieldset>
        {ajout.aide ? <p className="secondaire">{ajout.aide}</p> : null}
        {question && ajout.confirmation ? (
          <p role="alert" className="fenetre-lot__note">
            {ajout.confirmation}
          </p>
        ) : null}
      </div>
      <div className="fenetre-lot__pied">
        {refus ? (
          <p ref={refRefus} role="alert" className="refus-du-geste">
            {refus}
          </p>
        ) : null}
        <span className="fenetre-lot__espace" />
        <button type="button" className="bouton" onClick={onFermer}>
          Annuler
        </button>
        <button
          type="button"
          className="bouton bouton--primaire"
          disabled={occupe || attend || Boolean(bouton?.desactive)}
          onClick={() => void envoyer(question)}
        >
          {bouton?.texte ?? "Ajouter"}
        </button>
      </div>
    </Fenetre>
  );
}
