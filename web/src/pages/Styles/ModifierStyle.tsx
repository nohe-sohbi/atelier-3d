import { useEffect, useRef, useState } from "react";
import {
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import type { StyleDetail, StyleModifie } from "../../api/types";
import { ChampNombre, ChampTexte, ZoneDeTexte } from "../../components/Champ";
import {
  INDIQUE_UN_NOMBRE,
  allerA,
  allerAuPremierChampEnErreur,
} from "../../components/champs";
import { Fenetre } from "../../components/Fenetre";
import { ContenuQuestionDeSortie } from "../../components/QuitterSansPerdre";
import { useQuitterSansPerdre } from "../../components/gardeDeSortie";
import {
  DESCRIPTION_MAX,
  NOM_STYLE_MAX,
  NOM_STYLE_VIDE,
  lisible,
} from "./commun";

interface Props {
  ouverte: boolean;
  style: StyleDetail;
  onFermer: () => void;
  onModifie: (d: StyleDetail) => void;
}

/** Fenêtre « Modifier » (non dessinée dans la maquette, voir A-TRANCHER.md) : nom, description, palette, budgets, texels.
 *  Une valeur refusée se dit sous son champ, avec sa règle ; un refus qui ne vient pas d'un champ, près
 *  d'« Enregistrer ». Avec des changements non enregistrés, la fermer (« Annuler », « Fermer », Échap, un clic à
 *  côté) ou quitter la page demande d'abord « Enregistrer, abandonner ou rester ? » ; fermer l'onglet ou recharger,
 *  l'avertissement du navigateur. */
export function ModifierStyle({ ouverte, style, onFermer, onModifie }: Props) {
  const [nom, setNom] = useState(style.nom);
  const [description, setDescription] = useState(style.description);
  const [palette, setPalette] = useState(style.palette);
  const [budgets, setBudgets] = useState<Record<string, number | null>>({});
  const [texel, setTexel] = useState<number | null>(style.texel_density);
  const [erreur, setErreur] = useState<string | null>(null);
  const [champs, setChamps] = useState<ChampsRefuses>({});
  const [refusVu, setRefusVu] = useState(0);
  const [occupe, setOccupe] = useState(false);
  // « Enregistrer, abandonner ou rester ? » : la fenêtre se ferme avec des changements non enregistrés.
  const [question, setQuestion] = useState(false);
  const refCorps = useRef<HTMLDivElement>(null);
  const refPalette = useRef<HTMLParagraphElement>(null);
  const refRefus = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    if (!ouverte) return;
    setNom(style.nom);
    setDescription(style.description);
    setPalette(style.palette);
    setBudgets(Object.fromEntries(style.budgets.map((b) => [b.cle, b.tris])));
    setTexel(style.texel_density);
    setErreur(null);
    setChamps({});
    setQuestion(false);
  }, [ouverte, style]);

  const aDesChangements =
    ouverte &&
    (nom !== style.nom ||
      description !== style.description ||
      texel !== style.texel_density ||
      JSON.stringify(palette) !== JSON.stringify(style.palette) ||
      style.budgets.some((b) => b.cle in budgets && budgets[b.cle] !== b.tris));
  const bloqueur = useQuitterSansPerdre(aDesChangements);
  const bloque = bloqueur.state === "blocked";

  /** Fermer la fenêtre : avec des changements non enregistrés, la question d'abord. */
  const fermer = () => (aDesChangements ? setQuestion(true) : onFermer());
  const rester = () => {
    setQuestion(false);
    bloqueur.reset?.();
  };
  const abandonner = () => {
    setQuestion(false);
    if (bloque) bloqueur.proceed?.();
    else onFermer();
  };

  // Un refus : la fenêtre descend jusqu'au premier champ en cause (le focus y va), sinon jusqu'à la palette refusée,
  // sinon jusqu'au refus, près d'« Enregistrer ».
  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refCorps.current ?? document))
      allerA(refPalette.current ?? refRefus.current);
  }, [refusVu]);

  const refusPalette =
    champs.palette ??
    Object.entries(champs).find(([k]) => k.startsWith("palette."))?.[1];

  /** Un champ retapé n'est plus refusé. */
  const retape = (...chemins: string[]) =>
    setChamps((c) => {
      const reste = { ...c };
      for (const ch of chemins) delete reste[ch];
      return reste;
    });

  /** « Enregistrer » : vrai quand le style est enregistré (la fenêtre se ferme) ; refusé, le refus se dit. */
  const enregistrer = async (): Promise<boolean> => {
    // Les règles que l'écran connaît, dites avant l'envoi : rien ne part.
    const locaux: ChampsRefuses = {};
    if (!nom.trim()) locaux.nom = NOM_STYLE_VIDE;
    if (texel === null) locaux.texel_density_px_per_m = INDIQUE_UN_NOMBRE;
    for (const [cle, v] of Object.entries(budgets))
      if (v === null) locaux[`budgets_tris.${cle}`] = INDIQUE_UN_NOMBRE;
    if (Object.keys(locaux).length > 0) {
      setChamps(locaux);
      setErreur(null);
      setRefusVu((n) => n + 1);
      return false;
    }
    const corps: StyleModifie = {
      nom: nom.trim(),
      description: description.trim(),
      palette: Object.fromEntries(
        palette.filter((c) => c.nom.trim()).map((c) => [c.nom.trim(), c.hex]),
      ),
      budgets_tris: Object.fromEntries(
        Object.entries(budgets).map(([k, v]) => [k, v ?? 0]),
      ),
      texel_density_px_per_m: texel ?? 0,
    };
    setOccupe(true);
    setErreur(null);
    setChamps({});
    try {
      onModifie(
        await api<StyleDetail>(`/styles/${style.id}`, {
          method: "PUT",
          body: JSON.stringify(corps),
        }),
      );
      return true;
    } catch (e) {
      const sousLesChamps = champsRefuses(e);
      setChamps(sousLesChamps);
      // Le refus se dit sous ses champs ; sans champ, près d'« Enregistrer ».
      setErreur(
        Object.keys(sousLesChamps).length > 0 ? null : messageErreur(e),
      );
      setRefusVu((n) => n + 1);
      return false;
    } finally {
      setOccupe(false);
    }
  };

  /** « Enregistrer » depuis la question : enregistré, la fenêtre se ferme (et la page change, si c'est ce qui était
   *  demandé) ; refusé, la fenêtre revient, le refus sous son champ. */
  const enregistrerPuisSortir = async () => {
    if (await enregistrer()) {
      setQuestion(false);
      if (bloque) bloqueur.proceed?.();
    } else rester();
  };

  return (
    <Fenetre
      ouverte={ouverte}
      titre={`Modifier · ${style.nom}`}
      onFermer={question || bloque ? rester : fermer}
      question={
        question || bloque ? (
          <div className="fenetre-style__corps">
            <ContenuQuestionDeSortie
              texte="Tes changements de ce style ne sont pas enregistrés : abandonnés, le style reste comme avant."
              occupe={occupe}
              onEnregistrer={enregistrerPuisSortir}
              onAbandonner={abandonner}
              onRester={rester}
            />
          </div>
        ) : null
      }
    >
      <div className="fenetre-style__corps" ref={refCorps}>
        <div className="fenetre-style__grille2">
          <div className="fenetre-style__champ">
            <label htmlFor="ms-nom">Nom</label>
            <ChampTexte
              id="ms-nom"
              large
              max={NOM_STYLE_MAX}
              compteur
              valeur={nom}
              erreur={champs.nom}
              onChange={(v) => {
                setNom(v);
                retape("nom");
              }}
            />
          </div>
          <div className="fenetre-style__champ">
            <label htmlFor="ms-texel">Finesse des textures (px/m)</label>
            <ChampNombre
              id="ms-texel"
              className="champ"
              entier={false}
              large
              valeur={texel}
              erreur={champs.texel_density_px_per_m}
              onChange={(v) => {
                setTexel(v);
                retape("texel_density_px_per_m");
              }}
            />
          </div>
        </div>
        <div className="fenetre-style__champ">
          <label htmlFor="ms-desc">Description</label>
          <ZoneDeTexte
            id="ms-desc"
            rows={2}
            large
            max={DESCRIPTION_MAX}
            valeur={description}
            erreur={champs.description}
            onChange={(v) => {
              setDescription(v);
              retape("description");
            }}
          />
        </div>
        <div className="fenetre-style__champ">
          <span className="fenetre-style__legende-champ" id="ms-palette">
            Palette{" "}
            <span className="secondaire">
              · 8 à 12 couleurs ; les matériaux suivent leur couleur de base
            </span>
          </span>
          <ul
            role="list"
            aria-labelledby="ms-palette"
            aria-describedby={refusPalette ? "ms-palette-erreur" : undefined}
            className="fenetre-style__pastilles"
          >
            {palette.map((c, i) => (
              <li key={i} className="fenetre-style__couleur">
                <input
                  type="color"
                  aria-label={`Couleur ${lisible(c.nom) || i + 1}`}
                  value={c.hex}
                  onChange={(e) => {
                    retape("palette", `palette.${c.nom}`);
                    setPalette(
                      palette.map((x, j) =>
                        j === i
                          ? { ...x, hex: e.target.value.toUpperCase() }
                          : x,
                      ),
                    );
                  }}
                />
                <input
                  type="text"
                  aria-label={`Nom de la couleur ${i + 1}`}
                  aria-invalid={
                    champs[`palette.${c.nom.trim()}`] ? true : undefined
                  }
                  value={c.nom}
                  onChange={(e) => {
                    retape("palette", `palette.${c.nom}`);
                    setPalette(
                      palette.map((x, j) =>
                        j === i ? { ...x, nom: e.target.value } : x,
                      ),
                    );
                  }}
                />
              </li>
            ))}
          </ul>
          {refusPalette ? (
            <p
              id="ms-palette-erreur"
              ref={refPalette}
              className="champ-bloc__erreur"
            >
              {refusPalette}
            </p>
          ) : null}
        </div>
        <div className="fenetre-style__grille2">
          {style.budgets.map((b) => (
            <div key={b.cle} className="fenetre-style__champ">
              <label htmlFor={`ms-budget-${b.cle}`}>
                {b.libelle} (triangles)
              </label>
              <ChampNombre
                id={`ms-budget-${b.cle}`}
                className="champ"
                large
                valeur={budgets[b.cle] ?? null}
                erreur={champs[`budgets_tris.${b.cle}`]}
                onChange={(v) => {
                  setBudgets((x) => ({ ...x, [b.cle]: v }));
                  retape(`budgets_tris.${b.cle}`);
                }}
              />
            </div>
          ))}
        </div>
      </div>
      <div className="fenetre-style__pied">
        <button type="button" className="bouton" onClick={fermer}>
          Annuler
        </button>
        <span className="fenetre-style__espace" />
        {erreur ? (
          <p ref={refRefus} role="alert" className="refus-du-geste">
            {erreur}
          </p>
        ) : null}
        <button
          type="button"
          className="bouton bouton--primaire"
          onClick={enregistrer}
          disabled={occupe}
        >
          Enregistrer
        </button>
      </div>
    </Fenetre>
  );
}
