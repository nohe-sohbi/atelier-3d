import { useCallback, useState } from "react";
import { useParams } from "react-router-dom";
import { idDeProjet } from "../../adresses";
import type { CleEtapeLot } from "../../api/types";
import { Aide } from "../../components/Aide";
import { ProjetIntrouvable } from "../../components/PagesInconnues";
import { Brief } from "./Brief";
import { EnTeteLot } from "./EnTeteLot";
import { Essai } from "./Essai";
import { Generation } from "./Generation";
import { Jeu } from "./Jeu";
import { Validation } from "./Validation";
import { References } from "./References";
import "./Lots.css";

/** Ce que l'utilisateur fait à chaque étape, en une phrase : l'encadré d'aide en haut de l'écran. La Fabrication
 *  porte la sienne (Generation.tsx) : elle passe après l'annonce des objets en échec, et ses nombres viennent de
 *  l'API. */
const AIDES: Partial<Record<CleEtapeLot, { titre: string; texte: string }>> = {
  brief: {
    titre: "Ici, tu choisis ce qui sera fabriqué.",
    texte:
      "L'app propose une liste d'objets d'après ta demande. Décoche ce dont tu n'as pas besoin : tu pourras en ajouter plus tard.",
  },
  references: {
    titre: "Ici, tu choisis à quoi ressemble chaque objet.",
    texte:
      "Pour chacun, l'app a dessiné plusieurs images. Garde celle qui ressemble le plus à ce que tu imagines : la 3D sera fabriquée d'après elle.",
  },
  essai: {
    titre: "Ici, tu vois tous tes objets ensemble.",
    texte:
      "C'est le moment de vérifier que l'ensemble tient la route : les tailles entre elles, les couleurs, l'ambiance. Clique sur un objet pour le désigner.",
  },
  jeu: {
    titre: "Dernière étape : récupérer tes objets pour ton jeu.",
    texte:
      "Choisis ton logiciel : l'app prépare le pack pour lui et vérifie ses fichiers. Puis télécharge-le.",
  },
};

/** Un écran de projet : l'en-tête commun, l'aide de l'étape, puis l'écran (Objets, Look, Fabrication, Validation, Essai, Jeu).
 *  Une adresse mal tapée, ou un projet qui n'existe pas (ou plus), le dit une fois, sans aide ni écran d'étape. */
export function PageLot({ etape }: { etape: CleEtapeLot }) {
  const { id } = useParams();
  const lotId = idDeProjet(id);
  if (lotId === null) return <ProjetIntrouvable />;
  // Un autre projet, une autre page : rien de ce qui était su du précédent ne reste.
  return <PageDuProjet key={lotId} lotId={lotId} etape={etape} />;
}

function PageDuProjet({ lotId, etape }: { lotId: number; etape: CleEtapeLot }) {
  const [version, setVersion] = useState(0);
  // L'écran de l'étape s'ouvre quand l'en-tête a trouvé le projet : un projet introuvable ne se dit qu'une fois.
  const [trouve, setTrouve] = useState<boolean | null>(null);
  const changement = useCallback(() => setVersion((v) => v + 1), []);
  const surTrouve = useCallback(() => setTrouve(true), []);
  const surIntrouvable = useCallback(() => setTrouve(false), []);
  const aide = AIDES[etape];

  if (trouve === false) return <ProjetIntrouvable />;
  return (
    <div className="page-lot">
      <EnTeteLot
        lotId={lotId}
        etape={etape}
        version={version}
        onTrouve={surTrouve}
        onIntrouvable={surIntrouvable}
      />
      {trouve && aide ? (
        <Aide cle={etape} titre={aide.titre}>
          {aide.texte}
        </Aide>
      ) : null}
      {!trouve ? null : etape === "brief" ? (
        <Brief lotId={lotId} onChangement={changement} />
      ) : etape === "references" ? (
        <References lotId={lotId} onChangement={changement} />
      ) : etape === "generation" ? (
        <Generation lotId={lotId} onChangement={changement} />
      ) : etape === "revue" ? (
        <Validation lotId={lotId} onChangement={changement} />
      ) : etape === "essai" ? (
        <Essai lotId={lotId} onChangement={changement} />
      ) : (
        <Jeu lotId={lotId} onChangement={changement} />
      )}
    </div>
  );
}
