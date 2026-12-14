import { useEffect, useState } from "react";
import { Navigate, useParams } from "react-router-dom";
import { adresseProjet, idDeProjet } from "../../adresses";
import { api, estIntrouvable, messageErreur } from "../../api/client";
import type { EnTeteLot } from "../../api/types";
import { Chargement, Erreur } from "../../components/Etats";
import { ProjetIntrouvable } from "../../components/PagesInconnues";
import { useTitreOnglet } from "../../components/titreOnglet";
import { CLES_ETAPES } from "./commun";

/** /projets/:id : ouvre le projet sur l'étape où il en est (la recherche globale y mène). Un projet qui n'existe pas,
 *  plus, ou une adresse mal tapée le disent. */
export function OuvrirLot() {
  const { id } = useParams();
  const lotId = idDeProjet(id);
  const [cible, setCible] = useState<string | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [introuvable, setIntrouvable] = useState(false);
  useTitreOnglet("Projet");

  useEffect(() => {
    if (lotId === null) return;
    api<EnTeteLot>(`/lots/${lotId}`)
      .then((lot) =>
        setCible(
          adresseProjet(
            lot.id,
            CLES_ETAPES[
              Math.max(1, Math.min(lot.etape_courante, CLES_ETAPES.length)) - 1
            ],
          ),
        ),
      )
      .catch((e) =>
        estIntrouvable(e) ? setIntrouvable(true) : setErreur(messageErreur(e)),
      );
  }, [lotId]);

  if (lotId === null || introuvable) return <ProjetIntrouvable />;
  if (cible) return <Navigate to={cible} replace />;
  return (
    <>
      <h1 className="page-titre">Projet</h1>
      {erreur ? <Erreur message={erreur} /> : <Chargement />}
    </>
  );
}
