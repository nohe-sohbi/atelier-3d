import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import {
  ATTENTE_WORKER_MS,
  AttenteAbandonnee,
  attendreTache,
} from "../../api/taches";
import type {
  Couleur,
  EstimationPlanche,
  ImagePlanche,
  PlancheEnEchec,
  StyleDetail,
  StyleEnvoye,
  StyleResume,
  Tache,
  TacheLancee,
} from "../../api/types";
import {
  BROUILLONS,
  ecrireBrouillon,
  effacerBrouillon,
  lireBrouillon,
} from "../../components/brouillon";
import { ChampNombre, ChampTexte, ZoneDeTexte } from "../../components/Champ";
import {
  INDIQUE_UN_NOMBRE,
  allerA,
  allerAuPremierChampEnErreur,
} from "../../components/champs";
import { Fenetre } from "../../components/Fenetre";
import { ContenuQuestionDeSortie } from "../../components/QuitterSansPerdre";
import {
  DESCRIPTION_MAX,
  NOM_STYLE_MAX,
  NOM_STYLE_VIDE,
  coutPlanche,
  depassePlanche,
  lireDimensions,
  lisible,
  pluriel,
  slug,
} from "./commun";

const CATEGORIES: Array<[string, string]> = [
  ["petit_prop", "Petit objet"],
  ["prop_moyen", "Objet moyen"],
  ["grand_prop", "Grand objet"],
  ["module_archi", "Module d'architecture"],
];

interface Props {
  ouverte: boolean;
  onFermer: () => void;
  /** Styles existants : palette et budgets « à reprendre ». */
  styles: StyleResume[];
  /** Un style déjà créé dont on complète la planche : la fenêtre s'ouvre à l'étape 2. */
  styleExistant: StyleDetail | null;
  /** Tarif de l'adaptateur Meshy (GET /api/styles/estimation-planche) ; null s'il n'a pas pu être lu. */
  estimation: EstimationPlanche | null;
  onTermine: (styleId: number) => void;
}

interface Ligne {
  nom: string;
  hex: string;
}

/** Ce que « Nouveau style » garde en brouillon, à chaque changement de l'étape 1, jusqu'à ce que le style soit créé :
 *  ce qui est tapé et choisi ; des images d'inspiration choisies, leurs noms seulement (le navigateur ne garde pas les
 *  fichiers : l'écran redemande de les choisir). */
interface BrouillonStyle {
  nom: string;
  code: string;
  codeModifie: boolean;
  description: string;
  refId: number | null;
  palette: Ligne[];
  paletteTouchee: boolean;
  budgets: Record<string, number | null>;
  texel: number | null;
  dimensions: string;
  images: string[];
}

export function NouveauStyle({
  ouverte,
  onFermer,
  styles,
  styleExistant,
  estimation,
  onTermine,
}: Props) {
  const [etape, setEtape] = useState<1 | 2>(1);
  const [nom, setNom] = useState("");
  const [code, setCode] = useState("");
  const [codeModifie, setCodeModifie] = useState(false);
  const [description, setDescription] = useState("");
  const [refId, setRefId] = useState<number | null>(null);
  const [palette, setPalette] = useState<Ligne[]>([]);
  const [paletteTouchee, setPaletteTouchee] = useState(false);
  const [budgets, setBudgets] = useState<Record<string, number | null>>({});
  const [texel, setTexel] = useState<number | null>(null);
  const [dimensions, setDimensions] = useState("");
  const [fichiers, setFichiers] = useState<File[]>([]);
  /** La palette vient de tes images : combien, ou null (reprise d'un style). */
  const [paletteDesImages, setPaletteDesImages] = useState<number | null>(null);
  /** Un brouillon repris à l'ouverture : la fenêtre le dit, et ses images sont à choisir de nouveau (leurs noms). */
  const [repris, setRepris] = useState(false);
  const [imagesARechoisir, setImagesARechoisir] = useState<string[]>([]);
  const [lecture, setLecture] = useState(false);
  const [cree, setCree] = useState<StyleDetail | null>(null);
  /** Le style que cette fenêtre a créé, ses images refusées ensuite : il n'est pas recréé (jamais « Ce nom est déjà
   *  pris » pour lui), seules ses images repartent ; ce qui est enregistré avec lui ne se retouche plus ici. */
  const [creeSansImages, setCreeSansImages] = useState<StyleDetail | null>(
    null,
  );
  const [tache, setTache] = useState<Tache | null>(null);
  const [enAttenteMs, setEnAttenteMs] = useState(0);
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  // Ce que le refus de « Dessiner la première planche » dit sous chaque champ en cause (« palette », « nom »).
  const [champs, setChamps] = useState<ChampsRefuses>({});
  // Un refus de « Dessiner la première planche » qui ne vient pas d'un champ : dit près de ce bouton.
  const [refusEnvoi, setRefusEnvoi] = useState<string | null>(null);
  const [refusVu, setRefusVu] = useState(0);
  // « Enregistrer, abandonner ou rester ? » : la fenêtre se ferme avec quelque chose de tapé à l'étape 1.
  const [question, setQuestion] = useState(false);
  const refFichiers = useRef<HTMLInputElement>(null);
  const attente = useRef<AbortController | null>(null);
  const refCorps = useRef<HTMLDivElement>(null);
  const refPalette = useRef<HTMLParagraphElement>(null);
  const refRefus = useRef<HTMLParagraphElement>(null);
  /** Le passage où la fenêtre s'ouvre : l'étape 1 s'y remplit (brouillon repris, ou à neuf), mais l'état lu par les
   *  effets de ce passage est encore celui d'avant ; ni le brouillon ni la palette ne s'écrivent depuis lui. */
  const ouverture = useRef(false);

  // Un refus : la fenêtre descend jusqu'au premier champ en cause (le focus y va), sinon jusqu'à la palette refusée,
  // sinon jusqu'au refus, près du bouton.
  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refCorps.current ?? document))
      allerA(refPalette.current ?? refRefus.current);
  }, [refusVu]);

  /** Un champ retapé n'est plus refusé. */
  const retape = (...chemins: string[]) =>
    setChamps((c) => {
      if (!chemins.some((ch) => ch in c)) return c;
      const reste = { ...c };
      for (const ch of chemins) delete reste[ch];
      return reste;
    });

  // Fenêtre fermée ou écran quitté : on cesse d'interroger la tâche (elle continue dans le worker).
  useEffect(() => {
    if (ouverte) return;
    attente.current?.abort();
  }, [ouverte]);
  useEffect(() => () => attente.current?.abort(), []);

  // Ouverture : repart à zéro, ou à l'étape 2 pour un style existant.
  useEffect(() => {
    if (!ouverte) return;
    setQuestion(false);
    setErreur(null);
    setChamps({});
    setRefusEnvoi(null);
    setTache(null);
    setOccupe(false);
    setCreeSansImages(null);
    if (styleExistant) {
      setCree(styleExistant);
      setEtape(2);
      // Sa planche se dessine déjà (la fenêtre avait été fermée) : on la suit, rien ne se recommande.
      if (styleExistant.planche_en_cours)
        void suivre(styleExistant.id, styleExistant.planche_en_cours.tache_id);
      return;
    }
    // Ce qui était tapé revient tel quel (fenêtre fermée, page rechargée) ; sinon, une fenêtre neuve.
    ouverture.current = true;
    reprendre(lireBrouillon<BrouillonStyle>(BROUILLONS.nouveauStyle));
    // `reprendre` ne lit que `styles` : la relire à chaque rendu ne changerait rien.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ouverte, styleExistant, styles]);

  /** Remplit l'étape 1 depuis un brouillon, ou à neuf (le premier style pour budgets et palette). */
  const reprendre = (brouillon: BrouillonStyle | null) => {
    const premier = styles[0] ?? null;
    setCree(null);
    setEtape(1);
    setNom(brouillon?.nom ?? "");
    setCode(brouillon?.code ?? "");
    setCodeModifie(brouillon?.codeModifie ?? false);
    setDescription(brouillon?.description ?? "");
    setRefId(brouillon ? brouillon.refId : premier ? premier.id : null);
    setPalette(
      brouillon?.palette ?? (premier ? premier.palette.map(copie) : []),
    );
    setPaletteTouchee(brouillon?.paletteTouchee ?? false);
    setBudgets(brouillon?.budgets ?? {});
    setTexel(brouillon?.texel ?? null);
    setDimensions(brouillon?.dimensions ?? "");
    setFichiers([]);
    setPaletteDesImages(null);
    setImagesARechoisir(brouillon?.images ?? []);
    setRepris(brouillon !== null);
  };

  /** « Repartir de zéro » : le brouillon repris s'efface, la fenêtre redevient neuve. */
  const repartirDeZero = () => {
    effacerBrouillon(BROUILLONS.nouveauStyle);
    reprendre(null);
  };

  // Ce qui est tapé et choisi à l'étape 1 se garde à chaque changement, jusqu'à ce que le style soit créé.
  useEffect(() => {
    if (ouverture.current) return;
    if (!ouverte || styleExistant || etape !== 1 || creeSansImages) return;
    const images = fichiers.length
      ? fichiers.map((x) => x.name)
      : imagesARechoisir;
    // Une fenêtre neuve, où rien n'est tapé ni choisi, ne garde rien.
    const neuve =
      !nom.trim() &&
      !description.trim() &&
      !codeModifie &&
      !paletteTouchee &&
      Object.keys(budgets).length === 0 &&
      texel === null &&
      !dimensions.trim() &&
      images.length === 0 &&
      refId === (styles[0]?.id ?? null);
    const brouillon: BrouillonStyle = {
      nom,
      code,
      codeModifie,
      description,
      refId,
      palette,
      paletteTouchee,
      budgets,
      texel,
      dimensions,
      images,
    };
    ecrireBrouillon(BROUILLONS.nouveauStyle, neuve ? null : brouillon);
  }, [
    ouverte,
    styleExistant,
    etape,
    creeSansImages,
    nom,
    code,
    codeModifie,
    description,
    refId,
    palette,
    paletteTouchee,
    budgets,
    texel,
    dimensions,
    fichiers,
    imagesARechoisir,
    styles,
  ]);

  // Changer de style de référence recharge la palette tant qu'elle n'a pas été retouchée.
  useEffect(() => {
    if (ouverture.current || paletteTouchee || etape !== 1) return;
    const ref = styles.find((s) => s.id === refId);
    setPalette(ref ? ref.palette.map(copie) : []);
  }, [refId, styles, paletteTouchee, etape]);

  // Le passage d'ouverture est fini : l'étape 1 remplie, le brouillon et la palette suivent de nouveau.
  useEffect(() => {
    ouverture.current = false;
  });

  const codeAuto = useMemo(() => `${slug(nom)}-v0`, [nom]);
  // La palette refusée : son nombre de couleurs, ou une couleur mal écrite.
  const refusPalette =
    champs.palette ??
    Object.entries(champs).find(([k]) => k.startsWith("palette."))?.[1];
  const codeEffectif = codeModifie ? code : codeAuto;
  const manuel = refId === null;
  const credits = cree?.credits_planche ?? 0;
  const maxImages = estimation?.images_max ?? 6;
  const ref = styles.find((s) => s.id === refId);
  // Une image par objet à dessiner : les types saisis à la main, ou ceux du style de référence.
  const imagesAvant = manuel
    ? Math.min(maxImages, Object.keys(lireDimensions(dimensions)).length)
    : (ref?.images_planche ?? 0);
  const imagesPlanche = cree?.images_planche ?? imagesAvant;
  const gardees = cree?.planche.filter((i) => i.gardee).length ?? 0;
  // Le style est créé (ses images refusées ensuite) : ce qui est enregistré avec lui ne se retouche plus ici.
  const fige = creeSansImages !== null;
  const titre = styleExistant
    ? `Planche de style · ${styleExistant.nom}`
    : "Nouveau style";

  /** Tes images d'inspiration proposent la palette : leurs couleurs dominantes, nommées, à retoucher. */
  const choisirImages = async (choisies: File[]) => {
    setFichiers(choisies);
    setImagesARechoisir([]);
    retape("fichiers");
    // Le style est déjà créé : sa palette est gardée, et ces images sont vérifiées à leur dépôt.
    if (choisies.length === 0 || creeSansImages) return;
    setErreur(null);
    setLecture(true);
    try {
      const fd = new FormData();
      choisies.forEach((f) => fd.append("fichiers", f));
      const r = await api<{ palette: Ligne[]; images: number }>(
        "/styles/palette",
        { method: "POST", body: fd },
      );
      setPalette(r.palette);
      setPaletteTouchee(true); // changer de style de référence ne l'écrase plus
      setPaletteDesImages(r.images);
    } catch (e) {
      // Une image refusée ne sera pas déposée avec le style : le choix repart de zéro, et le refus se dit sous le champ.
      setFichiers([]);
      setChamps((c) => ({ ...c, fichiers: messageErreur(e) }));
    } finally {
      setLecture(false);
    }
  };

  const soumettre = async () => {
    setErreur(null);
    setRefusEnvoi(null);
    // Les règles que l'écran connaît, dites avant l'envoi : rien ne part.
    const locaux: ChampsRefuses = {};
    if (!nom.trim()) locaux.nom = NOM_STYLE_VIDE;
    if (manuel) {
      for (const [cle] of CATEGORIES)
        if ((budgets[cle] ?? null) === null)
          locaux[`budgets.${cle}`] = INDIQUE_UN_NOMBRE;
      if (texel === null) locaux.texel_density = INDIQUE_UN_NOMBRE;
    }
    if (Object.keys(locaux).length > 0) {
      setChamps(locaux);
      setRefusVu((n) => n + 1);
      return;
    }
    setChamps({});
    const corps: StyleEnvoye = {
      nom: nom.trim(),
      code: codeModifie ? code.trim() : undefined,
      description: description.trim(),
      palette: Object.fromEntries(
        palette.filter((c) => c.nom.trim()).map((c) => [c.nom.trim(), c.hex]),
      ),
      budgets_depuis: refId,
    };
    if (manuel) {
      corps.budgets = Object.fromEntries(
        CATEGORIES.map(([cle]) => [cle, budgets[cle] ?? 0]),
      );
      corps.texel_density = texel ?? 0;
      corps.dimensions_m = lireDimensions(dimensions);
    }
    setOccupe(true);
    try {
      // Créé par cette fenêtre, ses images refusées ensuite : le style n'est pas recréé, seules ses images repartent.
      const d =
        creeSansImages ??
        (await api<StyleDetail>("/styles", {
          method: "POST",
          body: JSON.stringify(corps),
        }));
      // Le style est créé : son brouillon a servi.
      effacerBrouillon(BROUILLONS.nouveauStyle);
      if (fichiers.length > 0) {
        const fd = new FormData();
        fichiers.forEach((f) => fd.append("fichiers", f));
        try {
          await api(`/styles/${d.id}/inspirations`, {
            method: "POST",
            body: fd,
          });
        } catch (e) {
          // Le style est créé : la fenêtre le garde. Des images refusées ne repartent pas : le choix repart de zéro.
          setCreeSansImages(d);
          if (champsRefuses(e).fichiers) setFichiers([]);
          throw e;
        }
      }
      setCreeSansImages(null);
      setCree(d);
      setEtape(2);
      await lancer(d.id, `/styles/${d.id}/planche`);
    } catch (e) {
      // Chaque valeur refusée se dit sous son champ ; un refus sans champ, près du bouton.
      const sousLesChamps = champsRefuses(e);
      setChamps(sousLesChamps);
      setRefusEnvoi(
        Object.keys(sousLesChamps).length > 0 ? null : messageErreur(e),
      );
      setRefusVu((n) => n + 1);
    } finally {
      setOccupe(false);
    }
  };

  const lancer = async (styleId: number, chemin: string) => {
    setErreur(null);
    setOccupe(true);
    try {
      // Redemandée pendant son dessin (un autre onglet), la planche en cours revient : rien de plus n'est commandé.
      const { tache_id } = await api<TacheLancee>(chemin, { method: "POST" });
      await suivre(styleId, tache_id);
    } catch (e) {
      setErreur(messageErreur(e));
      setOccupe(false);
    }
  };

  /** Suit la planche qui se dessine jusqu'au bout, puis relit le style. */
  const suivre = async (styleId: number, tache_id: number) => {
    setErreur(null);
    setOccupe(true);
    attente.current?.abort();
    const controle = new AbortController();
    attente.current = controle;
    try {
      const t = await attendreTache(
        tache_id,
        (lue, ms) => {
          setTache(lue);
          setEnAttenteMs(ms);
        },
        { signal: controle.signal },
      );
      const relu = await api<StyleDetail>(`/styles/${styleId}`, {
        signal: controle.signal,
      });
      // Arrêtée sur une image ratée : la fenêtre le dit avec « Réessayer », sans le redire en haut.
      if (t.etat !== "terminee" && !relu.planche_en_echec)
        setErreur(t.erreur ?? "La planche s'est arrêtée avant la fin");
      setCree(relu);
      signalerChangement();
    } catch (e) {
      if (e instanceof AttenteAbandonnee || controle.signal.aborted) return;
      setErreur(messageErreur(e));
    } finally {
      if (!controle.signal.aborted) {
        setTache(null);
        setEnAttenteMs(0);
        setOccupe(false);
      }
    }
  };

  /** « Réessayer · 3 crédits » : la planche arrêtée repart, ses images reçues reprises, seule la ratée recommandée ; le
   *  clic porte le prix affiché, et l'app le refuse s'il a changé. */
  const reessayer = async (styleId: number, echec: PlancheEnEchec) => {
    setErreur(null);
    setOccupe(true);
    try {
      await api(`/taches/${echec.tache_id}/relancer`, {
        method: "POST",
        body: JSON.stringify(echec.corps),
      });
      await suivre(styleId, echec.tache_id);
    } catch (e) {
      setErreur(messageErreur(e));
      try {
        setCree(await api<StyleDetail>(`/styles/${styleId}`));
      } catch {
        // la fenêtre garde ce qu'elle montrait ; le refus est dit
      }
      setOccupe(false);
    }
  };

  const garder = async (img: ImagePlanche) => {
    if (!cree) return;
    try {
      setCree(
        await api<StyleDetail>(`/styles/${cree.id}/planche/${img.id}`, {
          method: "PUT",
          body: JSON.stringify({ gardee: !img.gardee }),
        }),
      );
    } catch (e) {
      setErreur(messageErreur(e));
    }
  };

  const valider = async () => {
    if (!cree) return;
    setOccupe(true);
    try {
      await api<StyleDetail>(`/styles/${cree.id}/valider`, { method: "POST" });
      signalerChangement();
      onTermine(cree.id);
    } catch (e) {
      setErreur(messageErreur(e));
    } finally {
      setOccupe(false);
    }
  };

  /** Fermer la fenêtre : à l'étape 1, quelque chose de tapé (son brouillon est gardé), la question d'abord. */
  const fermer = () => {
    if (
      etape === 1 &&
      !styleExistant &&
      !creeSansImages &&
      lireBrouillon(BROUILLONS.nouveauStyle) !== null
    )
      setQuestion(true);
    else onFermer();
  };
  /** « Enregistrer » : ce qui est tapé reste en brouillon, rendu à la prochaine ouverture ; rien n'est créé. */
  const garderLeBrouillon = () => {
    setQuestion(false);
    onFermer();
  };
  /** « Abandonner » : le brouillon s'efface ; la prochaine fenêtre sera neuve. */
  const abandonner = () => {
    effacerBrouillon(BROUILLONS.nouveauStyle);
    setQuestion(false);
    onFermer();
  };

  return (
    <Fenetre
      ouverte={ouverte}
      titre={titre}
      onFermer={question ? () => setQuestion(false) : fermer}
      question={
        question ? (
          <div className="fenetre-style__corps">
            <ContenuQuestionDeSortie
              texte="Ce que tu as tapé n'est pas encore un style. Enregistré, il reste en brouillon et revient à la prochaine ouverture ; abandonné, il s'efface."
              onEnregistrer={garderLeBrouillon}
              onAbandonner={abandonner}
              onRester={() => setQuestion(false)}
            />
          </div>
        ) : null
      }
    >
      <p className="fenetre-style__sous-titre">
        {etape === 1
          ? "Un style fixe la palette, les matériaux et les budgets de tous les projets qui l'utilisent."
          : `${cree?.nom ?? nom} · ${pluriel(credits, "crédit dépensé", "crédits dépensés")} sur cette planche`}
      </p>
      <ol role="list" aria-label="Étapes" className="fenetre-style__etapes">
        {(["Définir", "Planche de style"] as const).map((libelle, i) => {
          const n = (i + 1) as 1 | 2;
          return (
            <li
              key={libelle}
              aria-current={n === etape ? "step" : undefined}
              className={`fenetre-style__etape${n < etape ? " fenetre-style__etape--faite" : ""}`}
            >
              <span className="fenetre-style__point">{n}</span>
              {libelle}
            </li>
          );
        })}
      </ol>

      {erreur ? (
        <div
          role="alert"
          className="fenetre-style__alerte"
          style={{ margin: "16px 24px 0" }}
        >
          {erreur}
        </div>
      ) : null}

      {etape === 1 ? (
        <>
          <div className="fenetre-style__corps" ref={refCorps}>
            {repris && !fige ? (
              <p role="status" className="fenetre-style__aide">
                Ton style en cours est repris tel que tu l'avais laissé.{" "}
                <button
                  type="button"
                  className="bouton bouton--petit"
                  onClick={repartirDeZero}
                >
                  Repartir de zéro
                </button>
              </p>
            ) : null}
            <div className="fenetre-style__grille2">
              <div className="fenetre-style__champ">
                <label htmlFor="ns-nom">Nom</label>
                <ChampTexte
                  id="ns-nom"
                  large
                  max={NOM_STYLE_MAX}
                  compteur
                  placeholder="Ex. : Science-fiction propre"
                  disabled={fige}
                  valeur={nom}
                  erreur={champs.nom}
                  onChange={(v) => {
                    setNom(v);
                    retape("nom", "code");
                  }}
                />
              </div>
              <div className="fenetre-style__champ">
                <label htmlFor="ns-code">Code</label>
                <ChampTexte
                  id="ns-code"
                  className="champ champ--mono"
                  large
                  max={80}
                  disabled={fige}
                  valeur={codeEffectif}
                  erreur={champs.code}
                  onChange={(v) => {
                    setCode(v);
                    setCodeModifie(true);
                    retape("code");
                  }}
                />
                <span className="fenetre-style__aide">
                  Rempli depuis le nom ; il nomme le dossier du style et suit
                  chaque objet fabriqué dans ce style.
                </span>
              </div>
            </div>
            <div className="fenetre-style__champ">
              <label htmlFor="ns-desc">Description</label>
              <ZoneDeTexte
                id="ns-desc"
                rows={3}
                large
                max={DESCRIPTION_MAX}
                disabled={fige}
                valeur={description}
                erreur={champs.description}
                onChange={(v) => {
                  setDescription(v);
                  retape("description");
                }}
              />
              <span className="fenetre-style__aide">
                Claude s'en sert pour écrire les consignes d'image de chaque
                objet.
              </span>
            </div>
            <div className="fenetre-style__champ">
              <span className="fenetre-style__legende-champ">
                Images d'inspiration{" "}
                <span className="secondaire">· facultatif</span>
              </span>
              <input
                ref={refFichiers}
                type="file"
                accept="image/png,image/jpeg,image/webp"
                multiple
                className="visuellement-cache"
                aria-label="Choisir des images d'inspiration"
                onChange={(e) =>
                  choisirImages(Array.from(e.target.files ?? []))
                }
              />
              <button
                type="button"
                className="fenetre-style__depot"
                onClick={() => refFichiers.current?.click()}
              >
                {fichiers.length === 0
                  ? "Choisis des images sur ta machine · elles donnent la palette et guident la planche, elles ne sont pas publiées"
                  : `${pluriel(fichiers.length, "image choisie", "images choisies")} : ${fichiers.map((f) => f.name).join(", ")}`}
              </button>
              {champs.fichiers ? (
                <p className="champ-bloc__erreur">{champs.fichiers}</p>
              ) : null}
              {imagesARechoisir.length > 0 && fichiers.length === 0 ? (
                <p role="status" className="fenetre-style__aide">
                  Tes images ({imagesARechoisir.join(", ")}) ne se gardent pas
                  d'une visite à l'autre : choisis-les de nouveau.
                </p>
              ) : null}
              {creeSansImages ? (
                <p role="status" className="fenetre-style__aide">
                  Le style « {creeSansImages.nom} » est créé : choisis d'autres
                  images, ou dessine sa planche sans elles.
                </p>
              ) : null}
            </div>
            <div className="fenetre-style__champ">
              <span className="fenetre-style__legende-champ" id="ns-palette">
                Palette{" "}
                <span className="secondaire">· 8 à 12 couleurs nommées</span>
              </span>
              {lecture ? (
                <span role="status" className="fenetre-style__aide">
                  Lecture des couleurs de tes images…
                </span>
              ) : paletteDesImages !== null && !fige ? (
                <span role="status" className="fenetre-style__aide">
                  Tirée de{" "}
                  {paletteDesImages === 1
                    ? "ton image"
                    : `tes ${paletteDesImages} images`}{" "}
                  : retouche une couleur, renomme-la, ajoute-en ou retire-en.
                </span>
              ) : null}
              <ul
                role="list"
                aria-labelledby="ns-palette"
                aria-describedby={
                  refusPalette ? "ns-palette-erreur" : undefined
                }
                className="fenetre-style__pastilles"
              >
                {palette.map((c, i) => (
                  <li key={i} className="fenetre-style__couleur">
                    <input
                      type="color"
                      disabled={fige}
                      aria-label={`Couleur ${lisible(c.nom) || i + 1}`}
                      value={c.hex}
                      onChange={(e) => {
                        setPaletteTouchee(true);
                        retape("palette");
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
                      disabled={fige}
                      aria-label={`Nom de la couleur ${i + 1}`}
                      value={c.nom}
                      onChange={(e) => {
                        setPaletteTouchee(true);
                        retape("palette");
                        setPalette(
                          palette.map((x, j) =>
                            j === i ? { ...x, nom: e.target.value } : x,
                          ),
                        );
                      }}
                    />
                    <button
                      type="button"
                      className="bouton bouton--petit"
                      disabled={fige}
                      aria-label={`Retirer ${lisible(c.nom) || `la couleur ${i + 1}`}`}
                      onClick={() => {
                        setPaletteTouchee(true);
                        retape("palette");
                        setPalette(palette.filter((_, j) => j !== i));
                      }}
                    >
                      ×
                    </button>
                  </li>
                ))}
                <li>
                  <button
                    type="button"
                    className="fenetre-style__ajout"
                    disabled={fige}
                    onClick={() => {
                      setPaletteTouchee(true);
                      retape("palette");
                      // Une palette vide : la valeur native d'un champ couleur (noir), à choisir ensuite.
                      setPalette([
                        ...palette,
                        {
                          nom: "",
                          hex: palette[palette.length - 1]?.hex ?? "#000000",
                        },
                      ]);
                    }}
                  >
                    Ajouter une couleur
                  </button>
                </li>
              </ul>
              {refusPalette ? (
                <p
                  id="ns-palette-erreur"
                  ref={refPalette}
                  className="champ-bloc__erreur"
                >
                  {refusPalette}
                </p>
              ) : null}
            </div>
            <div className="fenetre-style__champ">
              <label htmlFor="ns-budget">Budgets et échelle</label>
              <select
                id="ns-budget"
                className="champ"
                disabled={fige}
                value={refId === null ? "vide" : String(refId)}
                onChange={(e) =>
                  setRefId(
                    e.target.value === "vide" ? null : Number(e.target.value),
                  )
                }
              >
                {styles.map((s) => (
                  <option key={s.id} value={s.id}>
                    Reprendre ceux de {s.libelle}
                  </option>
                ))}
                <option value="vide">Les saisir à la main</option>
              </select>
              {!manuel ? (
                <span className="fenetre-style__aide">
                  Budgets, tolérances, dimensions par type et modèles de
                  consignes d'images du style choisi. Modifiables ensuite dans
                  Styles.
                </span>
              ) : null}
            </div>
            {manuel ? (
              <div className="fenetre-style__grille2">
                {CATEGORIES.map(([cle, libelle]) => (
                  <div key={cle} className="fenetre-style__champ">
                    <label htmlFor={`ns-budget-${cle}`}>
                      {libelle} (triangles)
                    </label>
                    <ChampNombre
                      id={`ns-budget-${cle}`}
                      className="champ"
                      large
                      disabled={fige}
                      valeur={budgets[cle] ?? null}
                      erreur={champs[`budgets.${cle}`]}
                      onChange={(v) => {
                        setBudgets((x) => ({ ...x, [cle]: v }));
                        retape(`budgets.${cle}`);
                      }}
                    />
                  </div>
                ))}
                <div className="fenetre-style__champ">
                  <label htmlFor="ns-texel">Finesse des textures (px/m)</label>
                  <ChampNombre
                    id="ns-texel"
                    className="champ"
                    entier={false}
                    large
                    disabled={fige}
                    valeur={texel}
                    erreur={champs.texel_density}
                    onChange={(v) => {
                      setTexel(v);
                      retape("texel_density");
                    }}
                  />
                </div>
                <div className="fenetre-style__champ">
                  <label htmlFor="ns-dimensions">
                    Dimensions réelles par type
                  </label>
                  <ZoneDeTexte
                    id="ns-dimensions"
                    rows={3}
                    large
                    placeholder={"caisse 0.6 0.4 0.4\nlampe 0.12 0.08 0.06"}
                    disabled={fige}
                    valeur={dimensions}
                    erreur={
                      champs.dimensions_m ??
                      Object.entries(champs).find(([k]) =>
                        k.startsWith("dimensions_m."),
                      )?.[1]
                    }
                    onChange={(v) => {
                      setDimensions(v);
                      setChamps((c) =>
                        Object.fromEntries(
                          Object.entries(c).filter(
                            ([k]) => !k.startsWith("dimensions_m"),
                          ),
                        ),
                      );
                    }}
                  />
                  <span className="fenetre-style__aide">
                    Une ligne par type : nom, largeur, profondeur, hauteur en
                    mètres. Les {maxImages} premiers servent à la planche, une
                    image chacun.
                  </span>
                </div>
              </div>
            ) : null}
          </div>
          <div className="fenetre-style__pied">
            <button type="button" className="bouton" onClick={fermer}>
              Annuler
            </button>
            <span className="fenetre-style__espace" />
            {refusEnvoi ? (
              <p ref={refRefus} role="alert" className="refus-du-geste">
                {refusEnvoi}
              </p>
            ) : null}
            <button
              type="button"
              className="bouton bouton--primaire"
              onClick={soumettre}
              disabled={
                occupe ||
                lecture ||
                !nom.trim() ||
                imagesAvant === 0 ||
                depassePlanche(imagesAvant, estimation) > 0
              }
            >
              Dessiner la première planche ·{" "}
              {coutPlanche(imagesAvant, estimation)}
            </button>
          </div>
        </>
      ) : (
        <>
          <div className="fenetre-style__corps">
            <p
              className="secondaire"
              style={{ fontSize: "13.5px", lineHeight: 1.5 }}
            >
              {pluriel(
                imagesPlanche,
                "objet générique dessiné",
                "objets génériques dessinés",
              )}{" "}
              dans ce style. Garde ceux qui te ressemblent ; « Refaire » relance
              {estimation
                ? ` une image à ${pluriel(estimation.credits_par_image, "crédit", "crédits")}`
                : " une image"}
              . Les images gardées guident le look des objets de chaque projet.
            </p>
            {tache ? (
              <p role="status" className="fenetre-style__progression">
                {tache.resultat?.progression?.texte || ETATS_TACHE[tache.etat]}
                {enAttenteMs >= ATTENTE_WORKER_MS
                  ? ` · en attente depuis ${Math.round(enAttenteMs / 1000)} s : l'app la prendra dès qu'elle fabrique de nouveau.`
                  : ""}
              </p>
            ) : null}
            {cree?.planche_en_cours && !tache ? (
              <p role="status" className="fenetre-style__progression">
                {cree.planche_en_cours.texte}
              </p>
            ) : null}
            {cree?.planche_en_echec && !tache && !cree.planche_en_cours ? (
              <div role="alert" className="fenetre-style__progression">
                La planche s'est arrêtée : {cree.planche_en_echec.message}{" "}
                <button
                  type="button"
                  className="bouton bouton--petit"
                  onClick={() => reessayer(cree.id, cree.planche_en_echec!)}
                  disabled={occupe}
                >
                  {cree.planche_en_echec.relancer}
                </button>
              </div>
            ) : null}
            {cree &&
            cree.planche.length === 0 &&
            !tache &&
            !cree.planche_en_cours ? (
              <div className="fenetre-style__progression">
                {cree.planche_en_echec
                  ? "Ou une planche neuve :"
                  : "Aucune image pour l'instant."}{" "}
                <button
                  type="button"
                  className="bouton bouton--petit"
                  onClick={() => lancer(cree.id, `/styles/${cree.id}/planche`)}
                  disabled={
                    occupe || depassePlanche(imagesPlanche, estimation) > 0
                  }
                >
                  Dessiner la planche · {coutPlanche(imagesPlanche, estimation)}
                </button>
              </div>
            ) : null}
            {cree && cree.planche.length > 0 ? (
              <ul
                role="list"
                aria-label="Images de la planche"
                className="fenetre-style__tuiles"
              >
                {cree.planche.map((img) => (
                  <li
                    key={img.id}
                    className={`fenetre-style__tuile${img.gardee ? " fenetre-style__tuile--gardee" : ""}`}
                  >
                    <div className="fenetre-style__tuile-image">
                      <img src={img.url} alt={lisible(img.objet)} />
                      {img.simule ? (
                        <span className="pastille pastille--neutre styles__simule">
                          simulé
                        </span>
                      ) : null}
                    </div>
                    <div className="fenetre-style__tuile-bas">
                      <span className="fenetre-style__tuile-nom">
                        {img.objet.replace(/_/g, " ")}
                      </span>
                      <button
                        type="button"
                        className={`bouton bouton--petit${img.gardee ? " bouton--garde" : ""}`}
                        aria-pressed={img.gardee}
                        onClick={() => garder(img)}
                        disabled={occupe}
                      >
                        {img.gardee ? "Gardée" : "Garder"}
                      </button>
                      <button
                        type="button"
                        className="bouton bouton--petit"
                        onClick={() =>
                          lancer(
                            cree.id,
                            `/styles/${cree.id}/planche/${img.id}/refaire`,
                          )
                        }
                        disabled={occupe || depassePlanche(1, estimation) > 0}
                      >
                        Refaire ·{" "}
                        {estimation
                          ? pluriel(
                              estimation.credits_par_image,
                              "crédit",
                              "crédits",
                            )
                          : "1 image"}
                        {depassePlanche(1, estimation)
                          ? ` · dépasse ton plafond Meshy de ${depassePlanche(1, estimation)}`
                          : ""}
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
          <div className="fenetre-style__pied">
            <span>
              {pluriel(gardees, "image gardée", "images gardées")} sur{" "}
              {cree?.planche.length ?? 0}
            </span>
            <span className="fenetre-style__espace" />
            <button type="button" className="bouton" onClick={onFermer}>
              Plus tard
            </button>
            <button
              type="button"
              className="bouton bouton--primaire"
              onClick={valider}
              disabled={occupe || gardees === 0}
            >
              Valider le style
            </button>
          </div>
        </>
      )}
    </Fenetre>
  );
}

const ETATS_TACHE: Record<Tache["etat"], string> = {
  en_attente: "En attente",
  en_cours: "En cours",
  terminee: "Terminé",
  echouee: "Échoué",
  annulee: "Annulé",
};

function copie(c: Couleur): Ligne {
  return { nom: c.nom, hex: c.hex };
}
