import { useEffect, useRef, useState } from "react";
import { rotationDeLaTouche } from "../../components/afficheur3d/clavier";
import {
  creerSceneEssai,
  type LumiereEssai,
  type ObjetScene,
  type SceneEssai,
  type VueEssai,
} from "../../components/afficheur3d/sceneEssai";

interface Props {
  objets: ObjetScene[];
  vue: VueEssai;
  onVue: (v: VueEssai) => void;
  lumiere: LumiereEssai;
  onLumiere: (l: LumiereEssai) => void;
  /** L'objet touché dans la scène (null : aucun). */
  onSelection: (o: { id: number; nom: string } | null) => void;
  /** Les objets dont le fichier 3D n'a pas pu être lu. */
  onManquants: (ids: number[]) => void;
  /** L'id de la scène en texte : un lecteur d'écran la lit comme description de la vue. */
  description?: string;
}

const VUES: Array<[VueEssai, string]> = [
  ["ensemble", "Vue d'ensemble"],
  ["joueur", "Vue du joueur"],
];
const LUMIERES: Array<[LumiereEssai, string]> = [
  ["jour", "Jour"],
  ["soir", "Soir"],
  ["interieur", "Intérieur"],
];

/** La scène d'essai : les objets gardés ensemble, deux vues, trois lumières ; toucher un objet le désigne. */
export function ScenesEssai3D({
  objets,
  vue,
  onVue,
  lumiere,
  onLumiere,
  onSelection,
  onManquants,
  description,
}: Props) {
  const racine = useRef<HTMLDivElement>(null);
  const scene = useRef<SceneEssai | null>(null);
  const [etat, setEtat] = useState<"chargement" | "pret" | "erreur">(
    "chargement",
  );
  const rappels = useRef({ onSelection, onManquants });
  rappels.current = { onSelection, onManquants };
  const cle = objets
    .map(
      (o) => `${o.id}:${o.url}:${o.position.x},${o.position.y},${o.position.z}`,
    )
    .join("|");

  useEffect(() => {
    if (!racine.current) return;
    let s: SceneEssai;
    try {
      s = creerSceneEssai(racine.current);
    } catch {
      setEtat("erreur");
      return;
    }
    scene.current = s;
    s.surSelection = (o) => rappels.current.onSelection(o);
    let actif = true;
    setEtat("chargement");
    s.charger(objets)
      .then((manquants) => {
        if (!actif) return;
        rappels.current.onManquants(manquants);
        setEtat("pret");
      })
      .catch(() => {
        if (actif) setEtat("erreur");
      });
    return () => {
      actif = false;
      s.detruire();
      scene.current = null;
    };
    // `cle` résume la liste : la scène ne se recharge que si les objets ou leurs places changent.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cle]);
  useEffect(() => {
    if (etat === "pret") scene.current?.vue(vue);
  }, [vue, etat]);
  useEffect(() => scene.current?.lumiere(lumiere), [lumiere, etat]);

  return (
    <div className="essai3d" data-lumiere={lumiere}>
      {etat !== "erreur" ? (
        <div className="essai3d__barre">
          <div
            className="scene3d__segment"
            role="group"
            aria-label="Point de vue"
          >
            {VUES.map(([v, nom]) => (
              <button
                key={v}
                type="button"
                aria-pressed={vue === v}
                className={vue === v ? "est-actif" : ""}
                onClick={() => onVue(v)}
              >
                {nom}
              </button>
            ))}
          </div>
          <div className="scene3d__segment" role="group" aria-label="Lumière">
            {LUMIERES.map(([l, nom]) => (
              <button
                key={l}
                type="button"
                aria-pressed={lumiere === l}
                className={lumiere === l ? "est-actif" : ""}
                onClick={() => onLumiere(l)}
              >
                {nom}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      {/* La scène vient après ses boutons du haut, comme on les lit ; prête, elle prend le focus : les flèches gauche
          et droite la tournent, avec un contour visible. */}
      <div
        ref={racine}
        className="essai3d__vue"
        role="img"
        tabIndex={etat === "pret" ? 0 : undefined}
        aria-label="Tes objets ensemble dans une scène : glisse pour tourner ; flèches gauche et droite pour tourner au clavier"
        aria-describedby={description}
        onKeyDown={(e) => {
          const degres = rotationDeLaTouche(e.key);
          if (!degres) return;
          e.preventDefault();
          scene.current?.tournerDe(degres);
        }}
      />
      {etat === "chargement" ? (
        <p className="scene3d__etat">Chargement de la scène…</p>
      ) : null}
      {etat === "erreur" ? (
        <p className="scene3d__etat">
          La 3D ne peut pas s'afficher sur cet appareil.
        </p>
      ) : null}
    </div>
  );
}
