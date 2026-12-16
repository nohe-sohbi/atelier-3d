import { useEffect, useRef, useState } from "react";
import {
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import type { ObjetLot, ObjetsLot } from "../../api/types";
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
 *  la taille · 12 crédits » : ses 4 images se redessinent), et le clic porte ce prix. */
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

  // Ouverte : la taille d'aujourd'hui.
  useEffect(() => {
    if (!objet) return;
    const d = objet.dimensions;
    setTaille({
      largeur: d?.largeur ?? null,
      profondeur: d?.profondeur ?? null,
      hauteur: d?.hauteur ?? null,
    });
    setChamps({});
    setRefus(null);
  }, [objet]);

  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refCorps.current ?? document))
      allerA(refRefus.current);
  }, [refusVu]);

  const bouton = objet?.changer_taille ?? null;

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
      onChangee(
        await api<ObjetsLot>(`/lots/${lotId}/objets/${objet.id}`, {
          method: "PATCH",
          body: JSON.stringify({ dimensions: taille, ...bouton.corps }),
        }),
      );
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
                  setTaille((t) => ({ ...t, [cote]: v }));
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
