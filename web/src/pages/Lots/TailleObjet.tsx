import { useEffect, useRef, useState } from "react";
import {
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import type { ObjetLot, ObjetsLot } from "../../api/types";
import {
  BROUILLONS,
  ecrireBrouillon,
  effacerBrouillon,
  lireBrouillon,
} from "../../components/brouillon";
import { ChampNombre } from "../../components/Champ";
import {
  INDIQUE_UN_NOMBRE,
  allerA,
  allerAuPremierChampEnErreur,
} from "../../components/champs";
import { Fenetre } from "../../components/Fenetre";
import { COTES, type Cote } from "./AjouterObjet";

type Taille = Record<Cote, number | null>;

interface Props {
  lotId: number;
  /** L'objet dont on change la taille ; null : fenêtre fermée. */
  objet: ObjetLot | null;
  onFermer: () => void;
  /** La taille est enregistrée : l'étape Objets relue. */
  onChangee: (vue: ObjetsLot) => void;
}

/** La taille d'un objet pas encore parti à la Fabrication, changée sur sa ligne : largeur, profondeur, hauteur, en
 *  mètres. Elle passe avant celle du style pour cet objet. Au Look, le bouton dit ce que son clic commande (« Changer
 *  la taille · 12 crédits » : ses 4 images se redessinent), et le clic porte ce prix. Ce qui est tapé se garde en
 *  brouillon, un par objet, fenêtre fermée comme page rechargée ; il s'efface une fois la taille enregistrée. */
export function TailleObjet({ lotId, objet, onFermer, onChangee }: Props) {
  const [taille, setTaille] = useState<Taille>({
    largeur: null,
    profondeur: null,
    hauteur: null,
  });
  const [champs, setChamps] = useState<ChampsRefuses>({});
  const [refus, setRefus] = useState<string | null>(null);
  const [refusVu, setRefusVu] = useState(0);
  const [occupe, setOccupe] = useState(false);
  const refCorps = useRef<HTMLDivElement>(null);
  const refRefus = useRef<HTMLParagraphElement>(null);

  // Ouverte : la taille tapée et pas encore enregistrée revient telle quelle ; sinon, celle d'aujourd'hui. Posée dans
  // le rendu même qui ouvre la fenêtre, pas après lui : aucune frappe ne part d'une taille vide.
  const [ouvertePour, setOuvertePour] = useState<ObjetLot | null>(null);
  if (objet !== ouvertePour) {
    setOuvertePour(objet);
    if (objet) {
      const d = objet.dimensions;
      setTaille(
        lireBrouillon<Taille>(BROUILLONS.taille(lotId, objet.id)) ?? {
          largeur: d?.largeur ?? null,
          profondeur: d?.profondeur ?? null,
          hauteur: d?.hauteur ?? null,
        },
      );
      setChamps({});
      setRefus(null);
    }
  }

  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refCorps.current ?? document))
      allerA(refRefus.current);
  }, [refusVu]);

  // Le bouton de la taille tapée : une taille où une série de sa façon l'attend déjà revient sans rien payer
  // (« Changer la taille · gratuit »), sinon celui de la ligne ; l'API donne l'un et l'autre, avec leur prix.
  const ligne = objet?.changer_taille ?? null;
  const bouton =
    ligne?.tailles_retrouvees?.find((r) =>
      COTES.every(
        ([cote]) =>
          taille[cote] !== null &&
          Math.abs((taille[cote] as number) - r.taille[cote]) < 1e-9,
      ),
    ) ?? ligne;

  const enregistrer = async () => {
    if (!objet || !bouton) return;
    setRefus(null);
    const locaux: ChampsRefuses = {};
    for (const [cote] of COTES)
      if (taille[cote] === null)
        locaux[`dimensions.${cote}`] = INDIQUE_UN_NOMBRE;
    if (Object.keys(locaux).length > 0) {
      setChamps(locaux);
      setRefusVu((n) => n + 1);
      return;
    }
    setOccupe(true);
    try {
      // Au Look, le prix que dit le bouton part avec le clic : l'app refuse le geste s'il a changé.
      const vue = await api<ObjetsLot>(`/lots/${lotId}/objets/${objet.id}`, {
        method: "PATCH",
        body: JSON.stringify({ dimensions: taille, ...bouton.corps }),
      });
      // Enregistrée : son brouillon a servi.
      effacerBrouillon(BROUILLONS.taille(lotId, objet.id));
      onChangee(vue);
    } catch (e) {
      const sousLesChamps = champsRefuses(e);
      setChamps(sousLesChamps);
      setRefus(Object.keys(sousLesChamps).length > 0 ? null : messageErreur(e));
      setRefusVu((n) => n + 1);
    } finally {
      setOccupe(false);
    }
  };

  return (
    <Fenetre
      ouverte={objet !== null}
      titre={objet ? `Taille de « ${objet.nom} »` : "Taille"}
      onFermer={onFermer}
    >
      <p className="fenetre-lot__sous-titre">
        En mètres. Elle passe avant celle du style pour cet objet : ses looks et
        sa fabrication la suivent.
      </p>
      <div className="fenetre-lot__corps" ref={refCorps}>
        <div className="ajout__cotes">
          {COTES.map(([cote, libelle]) => (
            <div key={cote} className="ajout__champ">
              <label htmlFor={`taille-${cote}`}>{libelle}</label>
              <ChampNombre
                id={`taille-${cote}`}
                entier={false}
                large
                valeur={taille[cote]}
                erreur={champs[`dimensions.${cote}`]}
                onChange={(v) => {
                  const suivante = { ...taille, [cote]: v };
                  setTaille(suivante);
                  if (objet)
                    ecrireBrouillon(
                      BROUILLONS.taille(lotId, objet.id),
                      suivante,
                    );
                  setChamps((c) => {
                    const reste = { ...c };
                    delete reste[`dimensions.${cote}`];
                    return reste;
                  });
                }}
              />
            </div>
          ))}
        </div>
        {bouton?.aide ? <p className="secondaire">{bouton.aide}</p> : null}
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
          disabled={occupe || !bouton || Boolean(bouton.desactive)}
          onClick={() => void enregistrer()}
        >
          {bouton?.texte ?? "Changer la taille"}
        </button>
      </div>
    </Fenetre>
  );
}
