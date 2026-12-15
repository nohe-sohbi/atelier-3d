import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link, useSearchParams } from "react-router-dom";
import { adresseProjet } from "../../adresses";
import {
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import type {
  AvisObjet,
  DecisionObjet,
  MotifJet,
  ObjetValidation,
  ValidationVue,
} from "../../api/types";
import { ZoneDeTexte } from "../../components/Champ";
import { allerAuPremierChampEnErreur } from "../../components/champs";
import { Chargement, Erreur, EtatVide } from "../../components/Etats";
import { Fenetre } from "../../components/Fenetre";
import { BoutonAction } from "./BoutonAction";
import type { OutilsScene } from "./Scene3D";
import { pluriel } from "./commun";
import "./Validation.css";

/** Tes remarques pour « Corriger » : 600 caractères au plus (la règle de l'API). */
const REMARQUES_MAX = 600;
/** Aucun champ refusé, le même d'un rendu à l'autre : la fiche ne descend jusqu'à un champ que quand son refus change. */
const SANS_REFUS: ChampsRefuses = {};

interface Props {
  lotId: number;
  /** Une décision change le projet (étape, compteurs) : l'en-tête se relit. */
  onChangement: () => void;
}

// La 3D (three.js) est lourde : elle ne se charge qu'à l'ouverture de la Validation, pas avec le reste de l'app.
const Scene3D = lazy(() =>
  import("./Scene3D").then((m) => ({ default: m.Scene3D })),
);

const MOTIFS: Array<{ cle: MotifJet; nom: string }> = [
  { cle: "proportions", nom: "Proportions" },
  { cle: "details_flous", nom: "Détails flous" },
  { cle: "ne_ressemble_pas", nom: "Ne ressemble pas au look" },
  { cle: "hors_style", nom: "Hors du style" },
  { cle: "inutile", nom: "Inutile" },
];

const NOMS_VUES: Record<string, string> = {
  trois_quarts: "3/4",
  face: "Face",
  profil: "Profil",
  dos: "Dos",
  dessus: "Dessus",
};
const BADGES: Record<string, string> = {
  garde: "✓",
  jete: "✕",
  look: "↻",
  en_echec: "!",
};
const DEJA_FAIT: Record<string, string> = {
  garde: "Gardé",
  jete: "Jeté",
  look: "Retourné au Look",
  en_echec: "En échec",
};
/** Rien à valider pour eux : l'app y travaille encore, ou l'objet en échec attend un geste à la Fabrication. */
const PAS_PRETS = new Set(["en_fabrication", "en_echec"]);

type Reponse = "oui" | "non";
type Question = "look" | "tour" | "taille";
type Panneau = "corriger" | "refaire" | "jeter" | null;
type Onglet = "vues" | "comparer" | "verifs" | "avis";
type CorpsDecision = {
  motif?: MotifJet;
  notes?: string[];
  texte?: string;
  /** « Revenir dessus » confirmé, quand l'essai accepté sera à refaire. */
  confirme?: boolean;
};

/** Pendant que l'IA regarde les vues, l'écran se relit à ce rythme. */
const AVIS_RAPIDE_MS = 2000;

interface Notification {
  texte: string;
  annuler?: () => void;
  lien?: { vers: string; nom: string };
}

const formatNombre = new Intl.NumberFormat("fr-FR");
const decimales = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** Étape 4 · Validation : pour chaque objet fabriqué, un verdict en mots simples, trois questions, et quatre décisions. */
export function Validation({ lotId, onChangement }: Props) {
  // « Revoir cet objet » (Essai, Jeu) ouvre la Validation sur l'objet donné par ?objet=, même déjà décidé.
  const [params, setParams] = useSearchParams();
  const objetDemande = Number(params.get("objet")) || null;
  // « Changer les looks » (Essai) l'ouvre sur les objets gardés seulement (?gardes=1), chacun avec « Revenir dessus ».
  const gardesDemandes = params.get("gardes") === "1";
  const [donnees, setDonnees] = useState<ValidationVue | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [courantId, setCourantId] = useState<number | null>(null);
  const [notification, setNotification] = useState<Notification | null>(null);
  const [occupe, setOccupe] = useState(false);
  const [alerte, setAlerte] = useState<string | null>(null);
  // Ce que le refus d'une décision dit sous ses champs (« texte » : tes remarques, « notes » : les défauts pointés).
  const [champsDecision, setChampsDecision] = useState<ChampsRefuses>({});
  // L'objet dont la décision a été refusée : seule sa fiche dit le refus, jamais celle d'un objet choisi pendant que la
  // décision partait.
  const [refusPour, setRefusPour] = useState<number | null>(null);
  // Les objets choisis dans la file (un clic, « Précédent », « Suivant ») : une décision qui finit après ne reprend
  // pas l'écran à l'utilisateur. Un autre objet choisi, le refus d'une décision s'efface : une fiche rouverte repart de
  // zéro.
  const choix = useRef(0);
  const choisir = (id: number) => {
    choix.current += 1;
    if (id !== courantId) {
      setAlerte(null);
      setChampsDecision({});
    }
    setCourantId(id);
  };
  // « Revenir dessus » sur un projet dont l'essai est accepté : l'objet attend la confirmation.
  const [retour, setRetour] = useState<ObjetValidation | null>(null);
  const fermerRetour = useCallback(() => setRetour(null), []);
  const minuteur = useRef<ReturnType<typeof setTimeout> | null>(null);

  const charger = useCallback(async () => {
    try {
      const v = await api<ValidationVue>(`/lots/${lotId}/validation`);
      setDonnees(v);
      setCourantId((id) =>
        objetDemande !== null && v.objets.some((o) => o.id === objetDemande)
          ? objetDemande
          : id !== null && v.objets.some((o) => o.id === id)
            ? id
            : ((
                (gardesDemandes
                  ? v.objets.find((o) => o.etat === "garde")
                  : undefined) ??
                v.objets.find((o) => o.etat === "a_valider") ??
                v.objets[0]
              )?.id ?? null),
      );
      setErreur(null);
    } catch (e) {
      setErreur(messageErreur(e));
    }
  }, [lotId, objetDemande, gardesDemandes]);

  useEffect(() => {
    charger();
  }, [charger]);

  // Un avis de l'IA est demandé : l'écran suit jusqu'à ce qu'il arrive (ou échoue).
  const avisEnCours = Boolean(
    donnees?.objets.some((o) => o.avis?.etat === "en_cours"),
  );
  useEffect(() => {
    if (!avisEnCours) return;
    const t = window.setTimeout(charger, AVIS_RAPIDE_MS);
    return () => window.clearTimeout(t);
  }, [donnees, avisEnCours, charger]);

  useEffect(
    () => () => {
      if (minuteur.current) clearTimeout(minuteur.current);
    },
    [],
  );

  const annoncer = (n: Notification) => {
    setNotification(n);
    if (minuteur.current) clearTimeout(minuteur.current);
    minuteur.current = setTimeout(() => setNotification(null), 8000);
  };

  const decider = async (
    objet: ObjetValidation,
    decision: DecisionObjet,
    corps: CorpsDecision = {},
  ) => {
    // L'essai accepté sera à refaire : rien ne part avant la confirmation.
    if (
      decision === "annuler" &&
      donnees?.confirmation_retour &&
      !corps.confirme
    ) {
      setRetour(objet);
      return;
    }
    setOccupe(true);
    setAlerte(null);
    setChampsDecision({});
    const choixAuDepart = choix.current;
    try {
      const decide = await api<ObjetValidation>(
        `/lots/${lotId}/objets/${objet.id}/decision`,
        {
          method: "POST",
          body: JSON.stringify({ decision, ...corps }),
        },
      );
      signalerChangement();
      onChangement();
      const v = await api<ValidationVue>(`/lots/${lotId}/validation`);
      setDonnees(v);
      // Une décision prise, l'écran reprend son cours : tous les objets, et la fin de la Validation quand tout est décidé.
      if (objetDemande !== null || gardesDemandes)
        setParams({}, { replace: true });
      const prochain =
        v.objets.find((o) => o.etat === "a_valider" && o.id !== objet.id) ??
        v.objets.find((o) => o.etat === "a_valider");
      // Un objet choisi dans la file pendant que la décision partait reste à l'écran.
      const libre = choix.current === choixAuDepart;
      if (decide.deja) {
        // Déjà décidé ainsi dans un autre onglet : l'écran relu le montre, et l'annonce dit quand (« Déjà gardé à
        // 10 h 12 ») ; rien n'a changé, il n'y a rien à annuler.
        if (libre) setCourantId(prochain?.id ?? objet.id);
        annoncer({ texte: decide.annonce ?? "" });
      } else if (decision === "annuler") {
        if (libre) setCourantId(objet.id);
        setNotification(null);
      } else {
        if (libre) setCourantId(prochain?.id ?? objet.id);
        // Le message vient du serveur, accordé avec l'objet (« Amphore gardée dans « Port de pêche » ») ; sans lui,
        // une tournure sans accord. Le nom du projet se cite entre guillemets.
        if (decision === "garder")
          annoncer({
            texte:
              decide.annonce ??
              `« ${objet.nom} » : objet gardé dans « ${v.collection} »`,
            annuler: () => void decider(objet, "annuler"),
          });
        else if (decision === "jeter")
          annoncer({
            texte: decide.annonce ?? `« ${objet.nom} » : objet jeté`,
            annuler: () => void decider(objet, "annuler"),
          });
        else
          annoncer({
            texte:
              decision === "corriger"
                ? `${objet.nom} : 4 nouveaux looks arrivent, avec tes remarques`
                : `${objet.nom} retourne au Look`,
            lien: {
              vers: adresseProjet(lotId, "references"),
              nom: "Ouvrir le Look",
            },
          });
      }
    } catch (e) {
      // Une remarque refusée se dit sous son champ ; un autre refus, sous les décisions : sur la fiche de cet objet.
      const sousLesChamps = champsRefuses(e);
      setRefusPour(objet.id);
      setChampsDecision(sousLesChamps);
      setAlerte(
        Object.keys(sousLesChamps).length > 0 ? null : messageErreur(e),
      );
      // Décidé ailleurs entre-temps (« Déjà gardé à 10 h 12 : reviens dessus pour le jeter ») : l'écran se relit.
      if (Object.keys(sousLesChamps).length === 0) {
        try {
          setDonnees(await api<ValidationVue>(`/lots/${lotId}/validation`));
          onChangement();
        } catch {
          // l'écran reste tel qu'il était ; le refus est dit
        }
      }
    } finally {
      setOccupe(false);
    }
  };

  if (erreur) return <Erreur message={erreur} onReessayer={charger} />;
  if (!donnees) return <Chargement />;
  const confirmation = (
    <Fenetre
      ouverte={retour !== null}
      titre={`Revenir sur « ${retour?.nom ?? ""} »`}
      onFermer={fermerRetour}
    >
      <div className="fenetre-lot__corps">
        <p>{donnees.confirmation_retour}</p>
      </div>
      <div className="fenetre-lot__pied">
        <span className="fenetre-lot__espace" />
        <button type="button" className="bouton" onClick={fermerRetour}>
          Annuler
        </button>
        <button
          type="button"
          className="bouton bouton--primaire"
          disabled={occupe}
          onClick={() => {
            const o = retour;
            setRetour(null);
            if (o) void decider(o, "annuler", { confirme: true });
          }}
        >
          Revenir dessus
        </button>
      </div>
    </Fenetre>
  );
  if (donnees.objets.length === 0) {
    return (
      <EtatVide
        titre="Rien à valider pour l'instant"
        texte="Les objets arrivent ici dès qu'ils sont fabriqués."
        enfants={
          <Link to={adresseProjet(lotId, "generation")} className="bouton">
            ← Voir la fabrication
          </Link>
        }
      />
    );
  }

  const gardes = donnees.objets.filter((o) => o.etat === "garde");
  // « Changer les looks » : les objets gardés seulement (s'il en reste), sans la fin de la Validation.
  const gardesSeuls = gardesDemandes && gardes.length > 0;
  const montres = gardesSeuls ? gardes : donnees.objets;
  const courant = montres.find((o) => o.id === courantId) ?? montres[0]!;
  const dansLaFile = montres.filter((o) => !PAS_PRETS.has(o.etat));
  // Le refus d'une décision ne se dit que sur la fiche de l'objet décidé.
  const refusIci = refusPour === courant.id;

  if (donnees.fin && objetDemande === null && !gardesSeuls) {
    return (
      <div className="validation">
        <FinValidation
          donnees={donnees}
          fin={donnees.fin}
          onAnnuler={(o) => decider(o, "annuler")}
          onFait={() => {
            setAlerte(null);
            onChangement();
            charger();
          }}
          onErreur={setAlerte}
          occupe={occupe}
        />
        {alerte ? (
          <p role="alert" className="entete-lot__message">
            {alerte}
          </p>
        ) : null}
        {notification ? (
          <Toast n={notification} onFermer={() => setNotification(null)} />
        ) : null}
        {confirmation}
      </div>
    );
  }

  const aller = (sens: 1 | -1) => {
    const i = dansLaFile.findIndex((o) => o.id === courant.id);
    choisir(dansLaFile[(i + sens + dansLaFile.length) % dansLaFile.length]!.id);
  };

  return (
    <div className="validation">
      <div className="validation__file">
        <ul
          role="list"
          aria-label={gardesSeuls ? "Objets gardés" : "Objets à valider"}
          className="validation__vignettes"
        >
          {montres.map((o) => (
            <li key={o.id}>
              <button
                type="button"
                className={`validation__vignette${o.id === courant.id ? " est-courante" : ""}${o.etat !== "a_valider" ? " est-decidee" : ""}`}
                aria-label={`${o.nom}${o.etat === "a_valider" ? "" : ` : ${etatTexte(o)}`}`}
                aria-current={o.id === courant.id ? "true" : undefined}
                onClick={() => choisir(o.id)}
                disabled={PAS_PRETS.has(o.etat)}
              >
                {vignette(o) ? (
                  <img src={vignette(o)!} alt="" />
                ) : (
                  <span aria-hidden="true">
                    {o.etat === "en_fabrication" ? "…" : "?"}
                  </span>
                )}
                {BADGES[o.etat] ? (
                  <i
                    className={`validation__badge validation__badge--${o.etat}`}
                  >
                    {BADGES[o.etat]}
                  </i>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
        <p className="validation__restant" aria-live="polite">
          {gardesSeuls
            ? "Tes objets gardés : reviens sur l'un d'eux pour changer son look."
            : (donnees.resume.texte ?? "Rien d'autre à valider")}
        </p>
        {dansLaFile.length > 1 ? (
          <div className="validation__navigation">
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => aller(-1)}
            >
              Précédent
            </button>
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => aller(1)}
            >
              Suivant
            </button>
          </div>
        ) : null}
      </div>

      <FicheObjet
        key={courant.id}
        lotId={lotId}
        objet={courant}
        occupe={occupe}
        alerte={refusIci ? alerte : null}
        champs={refusIci ? champsDecision : SANS_REFUS}
        onDecider={(d, c) => decider(courant, d, c)}
        onRelire={charger}
      />
      {notification ? (
        <Toast n={notification} onFermer={() => setNotification(null)} />
      ) : null}
      {confirmation}
    </div>
  );
}

function vignette(o: ObjetValidation): string | null {
  return (
    o.vues.find((v) => v.nom === "trois_quarts")?.url ??
    o.vues[0]?.url ??
    o.reference
  );
}

/** « Gardé », « Jeté · Proportions », « Retourné au Look »… : la décision prise, motif compris. */
function decisionTexte(o: ObjetValidation): string | undefined {
  return o.decision_texte ?? DEJA_FAIT[o.etat];
}

function etatTexte(o: ObjetValidation): string {
  return (
    decisionTexte(o) ??
    (o.etat === "en_fabrication" ? "en fabrication" : "à valider")
  );
}

function Toast({ n, onFermer }: { n: Notification; onFermer: () => void }) {
  return (
    <div className="validation__toast" role="status">
      <span>{n.texte}</span>
      {n.annuler ? (
        <button
          type="button"
          className="validation__toast-action"
          onClick={() => {
            onFermer();
            n.annuler!();
          }}
        >
          Annuler
        </button>
      ) : null}
      {n.lien ? (
        <Link to={n.lien.vers} className="validation__toast-action">
          {n.lien.nom}
        </Link>
      ) : null}
    </div>
  );
}

/** Tout est décidé : le résumé, et la suite que donne l'API (essayer les objets gardés, ou archiver un projet qui
 *  n'en garde aucun). */
function FinValidation({
  donnees,
  fin,
  onAnnuler,
  onFait,
  onErreur,
  occupe,
}: {
  donnees: ValidationVue;
  fin: NonNullable<ValidationVue["fin"]>;
  onAnnuler: (o: ObjetValidation) => void;
  onFait: () => void;
  onErreur: (message: string) => void;
  occupe: boolean;
}) {
  const { gardes, jetes, total } = donnees.resume;
  return (
    <section aria-labelledby="fin-valid" className="validation__fin">
      <h2 id="fin-valid" className="brief__titre">
        {fin.titre}
      </h2>
      <p className="secondaire">
        {gardes === 0
          ? `${pluriel(jetes, "objet jeté", "objets jetés")} : reviens sur l'un d'eux pour le garder.`
          : gardes === total
            ? `Les ${pluriel(total, "objet", "objets")} sont dans ta collection « ${donnees.collection} ».`
            : `${pluriel(gardes, "objet gardé", "objets gardés")}, ${pluriel(jetes, "jeté", "jetés")}.`}
      </p>
      <ul role="list" className="validation__bilan">
        {donnees.objets.map((o) => (
          <li key={o.id}>
            <div className="validation__bilan-objet">
              {vignette(o) ? <img src={vignette(o)!} alt="" /> : null}
              <span>
                {o.nom}
                <b>{decisionTexte(o)}</b>
              </span>
            </div>
            <div className="validation__bilan-actions">
              <button
                type="button"
                className="bouton bouton--petit"
                disabled={occupe}
                onClick={() => onAnnuler(o)}
                aria-label={`Revenir sur la décision : ${o.nom}`}
              >
                Revenir dessus
              </button>
              {/* Jeté : il peut repartir par l'autre façon, comme depuis sa fiche, au prix que dit le bouton ; sa
                  question le redit avant que rien ne parte. */}
              {o.actions.map((a) => (
                <BoutonAction
                  key={a.texte}
                  action={a}
                  className="bouton bouton--petit"
                  ariaLabel={`${a.texte} : ${o.nom}`}
                  onFait={onFait}
                  onErreur={onErreur}
                />
              ))}
            </div>
          </li>
        ))}
      </ul>
      <div className="validation__fin-actions">
        {fin.actions.map((a) => (
          <BoutonAction
            key={a.texte}
            action={a}
            className="bouton bouton--primaire"
            onFait={onFait}
            onErreur={onErreur}
          />
        ))}
      </div>
    </section>
  );
}

interface FicheProps {
  lotId: number;
  objet: ObjetValidation;
  occupe: boolean;
  alerte: string | null;
  /** Ce que le refus d'une décision dit sous ses champs. */
  champs: ChampsRefuses;
  onDecider: (d: DecisionObjet, corps?: CorpsDecision) => void;
  /** L'écran se relit (un avis de l'IA demandé). */
  onRelire: () => void;
}

/** Un objet : la 3D à gauche, le verdict et les décisions à droite. */
function FicheObjet({
  lotId,
  objet,
  occupe,
  alerte,
  champs,
  onDecider,
  onRelire,
}: FicheProps) {
  const [outils, setOutils] = useState<OutilsScene>({
    reperes: false,
    personnage: false,
    tourner: false,
  });
  const [pointage, setPointage] = useState(false);
  const [onglet, setOnglet] = useState<Onglet>("vues");
  const [panneau, setPanneau] = useState<Panneau>(null);
  const [reponses, setReponses] = useState<Partial<Record<Question, Reponse>>>(
    {},
  );
  const [notes, setNotes] = useState<string[]>([]);
  const [texte, setTexte] = useState("");
  const [motif, setMotif] = useState<MotifJet | null>(null);
  /** Le refus d'un changement de façon (« Refaire par IA »), dit là où le bouton a été cliqué. */
  const [refus, setRefus] = useState<string | null>(null);
  const panneauRef = useRef<HTMLDivElement>(null);
  /** Le panneau de décision ouvert (« Corriger », « Refaire » ou « Jeter ») : un seul à la fois. */
  const sousRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<HTMLDivElement>(null);
  const remarquesRef = useRef<HTMLTextAreaElement>(null);

  // Une remarque refusée : la page descend jusqu'à son champ, qui reçoit le focus.
  useEffect(() => {
    if ((champs.texte || champs.notes) && panneauRef.current)
      allerAuPremierChampEnErreur(panneauRef.current);
  }, [champs]);

  const decide = objet.etat !== "a_valider";
  const verdict = objet.verdict;
  const verifs = objet.verifications;
  const tousOui = (["look", "tour", "taille"] as Question[]).every(
    (q) => reponses[q] === "oui",
  );
  const repondu = Object.keys(reponses).length === 3;

  const versScene = () =>
    sceneRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  // Un panneau s'ouvre en bas de la fiche, souvent depuis la barre « Décider » du téléphone : la page amène le panneau
  // lui-même à l'écran, par son bas, où est ce qui confirme (sa marge de défilement le garde au-dessus de la barre et
  // des onglets, Validation.css), et le focus y entre.
  const montrerLePanneau = () => {
    const sous = sousRef.current;
    if (!sous) return;
    sous.scrollIntoView?.({ behavior: "smooth", block: "end" });
    sous.focus({ preventScroll: true });
  };
  const ouvrir = (p: Panneau) => {
    setPanneau(p);
    if (p) setTimeout(montrerLePanneau, 0);
  };
  const repondre = (q: Question, r: Reponse) =>
    setReponses((x) => ({ ...x, [q]: r }));
  const dimensions = objet.faits?.dimensions_m;

  const aide: Record<Question, () => void> = {
    look: () => {
      setOnglet("comparer");
      setTimeout(
        () =>
          document
            .getElementById("valid-onglets")
            ?.scrollIntoView({ behavior: "smooth", block: "center" }),
        0,
      );
    },
    tour: () => {
      setOutils((o) => ({ ...o, tourner: true }));
      versScene();
    },
    taille: () => {
      setOutils((o) => ({ ...o, personnage: true }));
      versScene();
    },
  };
  const suite: Record<Question, () => void> = {
    look: () => ouvrir("refaire"),
    tour: () => {
      versScene();
      setPointage(true);
    },
    taille: () => ouvrir("corriger"),
  };

  return (
    <div className="validation__fiche">
      <section
        aria-label={`${objet.nom} en 3D`}
        className="validation__visionneuse"
      >
        <div ref={sceneRef}>
          {objet.modele ? (
            <Suspense
              fallback={
                <div className="scene3d scene3d--vide">
                  <p className="scene3d__etat">Chargement de la 3D…</p>
                </div>
              }
            >
              <Scene3D
                modele={objet.modele}
                nom={objet.nom}
                triangles={[
                  objet.faits?.tris.lod0 ?? null,
                  objet.faits?.tris.lod1 ?? null,
                  objet.faits?.tris.lod2 ?? null,
                ]}
                dimensions={dimensions ?? null}
                outils={outils}
                onOutils={setOutils}
                pointage={pointage}
                onPointage={setPointage}
                onPastilleAjoutee={() => {
                  setNotes((n) => [...n, ""]);
                  ouvrir("corriger");
                }}
                onPastilleTouchee={() => ouvrir("corriger")}
                onSansPointer={() => {
                  setPointage(false);
                  ouvrir("corriger");
                  // Le panneau est déjà amené à l'écran : le focus passe à tes remarques, sans autre défilement.
                  setTimeout(
                    () => remarquesRef.current?.focus({ preventScroll: true }),
                    0,
                  );
                }}
              />
            </Suspense>
          ) : (
            <div className="scene3d scene3d--vide">
              <p className="scene3d__etat">
                Le fichier 3D de cet objet n'est pas disponible.
              </p>
            </div>
          )}
        </div>

        <div className="validation__onglets" id="valid-onglets">
          <div
            role="tablist"
            aria-label="Voir l'objet autrement"
            className="validation__tablist"
          >
            {(
              [
                ["vues", `${pluriel(objet.vues.length, "vue", "vues")}`],
                ["comparer", "Comparer à ton look"],
                [
                  "verifs",
                  verifs
                    ? `Vérifications ${verifs.reussies}/${verifs.total}`
                    : "Vérifications",
                ],
                ["avis", "Avis de l'IA"],
              ] as Array<[Onglet, string]>
            ).map(([cle, nom]) => (
              <button
                key={cle}
                type="button"
                role="tab"
                aria-selected={onglet === cle}
                className={onglet === cle ? "est-actif" : ""}
                onClick={() => setOnglet(cle)}
              >
                {nom}
              </button>
            ))}
          </div>
          <div role="tabpanel" className="validation__onglet">
            {onglet === "vues" ? (
              objet.vues.length ? (
                <ul role="list" className="validation__vues">
                  {objet.vues.map((v) => (
                    <li key={v.nom}>
                      <img src={v.url} alt={NOMS_VUES[v.nom] ?? v.nom} />
                      <small>{NOMS_VUES[v.nom] ?? v.nom}</small>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="secondaire">
                  Aucune vue n'a été rendue pour cet objet.
                </p>
              )
            ) : null}
            {onglet === "comparer" ? (
              <div className="validation__comparer">
                <figure>
                  <figcaption>Ton look</figcaption>
                  {objet.reference ? (
                    <img src={objet.reference} alt="Le look que tu as choisi" />
                  ) : (
                    <p className="secondaire">
                      Pas d'image de look pour cet objet.
                    </p>
                  )}
                </figure>
                <figure>
                  <figcaption>Objet 3D</figcaption>
                  {vignette(objet) ? (
                    <img
                      src={
                        objet.vues[0]
                          ? (
                              objet.vues.find(
                                (v) => v.nom === "trois_quarts",
                              ) ?? objet.vues[0]
                            ).url
                          : vignette(objet)!
                      }
                      alt="L'objet fabriqué"
                    />
                  ) : (
                    <p className="secondaire">Pas de vue.</p>
                  )}
                </figure>
              </div>
            ) : null}
            {onglet === "verifs" ? (
              verifs ? (
                <>
                  <p className="validation__compte">{verifs.compte}</p>
                  <ul role="list" className="validation__verifs">
                    {verifs.lignes.map((l) => (
                      <li key={l.texte} className={l.ok ? "est-ok" : "est-ko"}>
                        <i aria-hidden="true">{l.ok ? "✓" : "!"}</i>
                        <span>
                          {l.texte}
                          {l.detail ? <small> · {l.detail}</small> : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p className="secondaire">
                  Aucune vérification : cet objet n'a pas de fabrication prête.
                </p>
              )
            ) : null}
            {onglet === "avis" ? (
              <OngletAvis
                lotId={lotId}
                objetId={objet.id}
                avis={objet.avis}
                onRelire={onRelire}
              />
            ) : null}
          </div>
        </div>
      </section>

      <section
        aria-labelledby={`objet-${objet.id}`}
        className="validation__decision"
        ref={panneauRef}
      >
        <div>
          <h2 id={`objet-${objet.id}`} className="brief__titre">
            {objet.nom}
          </h2>
          {objet.source ? <p className="secondaire">{objet.source}</p> : null}
        </div>

        {objet.histoire?.length > 1 ? (
          <div className="validation__histoire">
            <p className="validation__histoire-titre">Son histoire</p>
            <ol role="list" aria-label={`Fabrications de ${objet.nom}`}>
              {objet.histoire.map((h) => (
                <li key={h.numero}>
                  Fabrication n° {h.numero} {h.facon} : {h.devenue}
                </li>
              ))}
            </ol>
          </div>
        ) : null}

        {verdict ? (
          <div className={`verdict verdict--${verdict.etat}`}>
            <p className="verdict__titre">
              <i aria-hidden="true">{verdict.etat === "ok" ? "✓" : "!"}</i>
              {verdict.etat === "ok"
                ? "Prêt à garder"
                : "À regarder avant de garder"}
            </p>
            {verdict.raisons.length > 0 ? (
              <ul role="list" className="verdict__raisons">
                {verdict.raisons.map((r) => (
                  <li key={r.texte} className={r.ok ? "" : "est-ko"}>
                    {r.texte}
                  </li>
                ))}
              </ul>
            ) : null}
            {/* Le même compte que l'onglet « Vérifications », où chaque ligne a son détail. */}
            <p className="verdict__autres">{verdict.compte}</p>
          </div>
        ) : null}

        {decide ? (
          <div className="validation__deja">
            <p>
              <b>{decisionTexte(objet)}</b>
            </p>
            {objet.peut_annuler ? (
              <>
                <p className="secondaire">Tu peux revenir sur ta décision.</p>
                <button
                  type="button"
                  className="bouton"
                  disabled={occupe}
                  onClick={() => onDecider("annuler")}
                >
                  Revenir dessus
                </button>
              </>
            ) : null}
            {objet.actions?.length ? (
              /* Jeté : il peut repartir par l'autre façon, au prix que dit le bouton ; sa question le redit. */
              <div className="validation__facons">
                {objet.actions.map((a) => (
                  <BoutonAction
                    key={a.texte}
                    action={a}
                    className="bouton"
                    onFait={() => {
                      setRefus(null);
                      onRelire();
                    }}
                    onErreur={(message) => {
                      // Un geste refusé (le prix du bouton a changé) : le refus se dit, et la fiche se relit.
                      setRefus(message);
                      onRelire();
                    }}
                  />
                ))}
              </div>
            ) : null}
            {refus ? (
              <p role="alert" className="entete-lot__message">
                {refus}
              </p>
            ) : null}
          </div>
        ) : (
          <>
            <div
              className="guide"
              role="group"
              aria-label="Regarde l'objet en 3 questions"
            >
              <p className="guide__titre">Regarde-le en 3 questions</p>
              {(
                [
                  [
                    "look",
                    "Ressemble-t-il à ton image ?",
                    "Voir côte à côte avec ton image",
                    "Un autre look de la série collera peut-être mieux.",
                    "Refaire avec un autre look",
                  ],
                  [
                    "tour",
                    "Tourne-le : tout est bien de chaque côté ?",
                    "Le faire tourner tout seul",
                    "Montre l'endroit : pointe le défaut sur l'objet, puis lance la correction.",
                    "＋ Pointer un défaut",
                  ],
                  [
                    "taille",
                    "La taille te paraît juste ?",
                    "Le voir à côté d'un personnage",
                    "Dis-le dans tes remarques : l'app en tient compte pour redessiner l'objet.",
                    "Écrire une remarque",
                  ],
                ] as Array<[Question, string, string, string, string]>
              ).map(([q, intitule, lienAide, texteSuite, boutonSuite]) => (
                <div key={q} className="guide__question">
                  <div className="guide__ligne">
                    <span id={`q-${q}`}>{intitule}</span>
                    <div
                      role="group"
                      aria-labelledby={`q-${q}`}
                      className="guide__reponses"
                    >
                      <button
                        type="button"
                        aria-pressed={reponses[q] === "oui"}
                        className={reponses[q] === "oui" ? "est-oui" : ""}
                        onClick={() => repondre(q, "oui")}
                      >
                        Oui
                      </button>
                      <button
                        type="button"
                        aria-pressed={reponses[q] === "non"}
                        className={reponses[q] === "non" ? "est-non" : ""}
                        onClick={() => repondre(q, "non")}
                      >
                        Non
                      </button>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="lien-bouton"
                    onClick={aide[q]}
                  >
                    {lienAide}
                  </button>
                  {reponses[q] === "non" ? (
                    <div className="guide__suite">
                      <p>{texteSuite}</p>
                      <button
                        type="button"
                        className="bouton bouton--petit"
                        onClick={suite[q]}
                      >
                        {boutonSuite}
                      </button>
                    </div>
                  ) : null}
                </div>
              ))}
              {repondu ? (
                <p
                  className={`guide__bilan ${tousOui ? "est-bon" : "est-doute"}`}
                >
                  {tousOui
                    ? "✓ Tout te paraît bon : tu peux le garder."
                    : "Suis la suggestion en orange, ou garde-le quand même si ça te va."}
                </p>
              ) : null}
            </div>

            <details className="validation__details">
              <summary>Détails techniques</summary>
              <dl>
                <div>
                  <dt>Taille</dt>
                  <dd>
                    {dimensions
                      ? `${decimales.format(dimensions[0])} × ${decimales.format(dimensions[1])} × ${decimales.format(dimensions[2])} m`
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>Finesse</dt>
                  <dd>
                    {objet.faits?.tris.lod0
                      ? `${formatNombre.format(objet.faits.tris.lod0)} triangles · 3 détails`
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt>Coût</dt>
                  <dd>
                    {objet.faits
                      ? `${pluriel(objet.faits.credits, "crédit", "crédits")}${objet.faits.credits_simules ? " (simulé)" : ""} · ${pluriel(objet.faits.nombre_essais, "fabrication", "fabrications")}`
                      : "—"}
                  </dd>
                </div>
              </dl>
            </details>

            {/* Les décisions : sur téléphone et tablette, la barre « Décider » les porte, et la fiche ne les répète pas
                (validation__declencheur) ; leurs panneaux s'ouvrent ici, depuis l'une ou l'autre. */}
            <div className="validation__boutons">
              <button
                type="button"
                className={`bouton bouton--primaire validation__garder validation__declencheur${tousOui ? " est-conseille" : ""}`}
                disabled={occupe}
                onClick={() => onDecider("garder")}
              >
                ✓ Garder
              </button>
              <div className="validation__deux validation__declencheur">
                <button
                  type="button"
                  className="bouton"
                  aria-expanded={panneau === "corriger"}
                  onClick={() =>
                    ouvrir(panneau === "corriger" ? null : "corriger")
                  }
                >
                  Corriger
                </button>
                <button
                  type="button"
                  className="bouton"
                  aria-expanded={panneau === "refaire"}
                  onClick={() =>
                    ouvrir(panneau === "refaire" ? null : "refaire")
                  }
                >
                  Refaire
                </button>
              </div>

              {panneau === "corriger" ? (
                <div
                  ref={sousRef}
                  tabIndex={-1}
                  className="validation__sous"
                  role="group"
                  aria-label="Corriger"
                >
                  {objet.peut_corriger ? (
                    <>
                      <p className="secondaire">
                        L'app redessine 4 nouveaux looks en tenant compte de tes
                        remarques, puis tu choisis celui qui te plaît.{" "}
                        {pluriel(objet.credits_correction, "crédit", "crédits")}
                        .
                      </p>
                      {notes.length > 0 ? (
                        <ul role="list" className="validation__notes">
                          {notes.map((n, i) => (
                            <li key={i}>
                              <b aria-hidden="true">{i + 1}</b>
                              <input
                                className="champ"
                                aria-label={`Défaut ${i + 1}`}
                                placeholder="Ce qui ne va pas ici…"
                                value={n}
                                onChange={(e) =>
                                  setNotes((x) =>
                                    x.map((v, k) =>
                                      k === i ? e.target.value : v,
                                    ),
                                  )
                                }
                              />
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="secondaire">
                          Astuce : « ＋ Pointer un défaut » sur la vue 3D pour
                          montrer où ça ne va pas.
                        </p>
                      )}
                      <div className="validation__champ">
                        <label htmlFor={`remarques-${objet.id}`}>
                          Tes remarques
                        </label>
                        <ZoneDeTexte
                          ref={remarquesRef}
                          id={`remarques-${objet.id}`}
                          className="champ"
                          rows={3}
                          large
                          max={REMARQUES_MAX}
                          compteur
                          valeur={texte}
                          erreur={champs.texte ?? champs.notes}
                          placeholder="Ex. terre cuite plus claire, anses plus épaisses"
                          onChange={setTexte}
                        />
                      </div>
                      <button
                        type="button"
                        className="bouton bouton--primaire"
                        disabled={
                          occupe ||
                          (!texte.trim() && !notes.some((n) => n.trim())) ||
                          Boolean(objet.correction_depasse)
                        }
                        onClick={() =>
                          onDecider("corriger", {
                            notes: notes.filter((n) => n.trim()),
                            texte,
                          })
                        }
                      >
                        Redessiner les looks ·{" "}
                        {objet.credits_correction
                          ? pluriel(
                              objet.credits_correction,
                              "crédit",
                              "crédits",
                            )
                          : "gratuit"}
                        {objet.correction_depasse
                          ? ` · ${objet.correction_depasse}`
                          : ""}
                      </button>
                    </>
                  ) : (
                    <p className="secondaire">
                      Un objet fait par script se règle par ses versions :
                      utilise « Refaire » pour en choisir une autre.
                    </p>
                  )}
                </div>
              ) : null}

              {panneau === "refaire" ? (
                <div
                  ref={sousRef}
                  tabIndex={-1}
                  className="validation__sous"
                  role="group"
                  aria-label="Refaire"
                >
                  <p className="secondaire">
                    Tu reviens au Look de cet objet pour choisir une autre image
                    ou une autre version. Gratuit : rien n'est refait tant que
                    tu n'as pas relancé la fabrication.
                  </p>
                  <button
                    type="button"
                    className="bouton bouton--primaire"
                    disabled={occupe}
                    onClick={() => onDecider("refaire")}
                  >
                    Revenir au Look
                  </button>
                </div>
              ) : null}

              <button
                type="button"
                className="bouton validation__jeter validation__declencheur"
                aria-expanded={panneau === "jeter"}
                onClick={() => ouvrir(panneau === "jeter" ? null : "jeter")}
              >
                Jeter cet objet
              </button>
              {panneau === "jeter" ? (
                <div
                  ref={sousRef}
                  tabIndex={-1}
                  className="validation__sous"
                  role="group"
                  aria-label="Jeter"
                >
                  <p className="secondaire">
                    Pourquoi ? (ça améliore les prochaines propositions)
                  </p>
                  <div className="validation__motifs">
                    {MOTIFS.map((m) => (
                      <button
                        key={m.cle}
                        type="button"
                        aria-pressed={motif === m.cle}
                        className={motif === m.cle ? "est-actif" : ""}
                        onClick={() => setMotif(motif === m.cle ? null : m.cle)}
                      >
                        {m.nom}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    className="bouton validation__jeter"
                    disabled={occupe}
                    onClick={() => onDecider("jeter", motif ? { motif } : {})}
                  >
                    Jeter l'objet
                  </button>
                </div>
              ) : null}
            </div>
          </>
        )}
        {alerte ? (
          <p role="alert" className="entete-lot__message">
            {alerte}
          </p>
        ) : null}
      </section>

      {!decide ? (
        <div className="validation__barre" role="group" aria-label="Décider">
          <button
            type="button"
            className="bouton validation__jeter"
            onClick={() => ouvrir("jeter")}
          >
            Jeter
          </button>
          <button
            type="button"
            className="bouton"
            onClick={() => ouvrir("refaire")}
          >
            Refaire
          </button>
          <button
            type="button"
            className="bouton"
            onClick={() => ouvrir("corriger")}
          >
            Corriger
          </button>
          <button
            type="button"
            className="bouton bouton--primaire"
            disabled={occupe}
            onClick={() => onDecider("garder")}
          >
            ✓ Garder
          </button>
        </div>
      ) : null}
    </div>
  );
}

function majuscule(texte: string): string {
  return texte.charAt(0).toUpperCase() + texte.slice(1);
}

/** L'onglet « Avis de l'IA » : le bouton avec son prix, l'attente, l'avis (ce qui va, ce qui cloche, le conseil),
 *  ou la raison d'un échec avec « Réessayer ». */
function OngletAvis({
  lotId,
  objetId,
  avis,
  onRelire,
}: {
  lotId: number;
  objetId: number;
  avis: AvisObjet | null;
  onRelire: () => void;
}) {
  const [envoi, setEnvoi] = useState(false);
  const [refus, setRefus] = useState<string | null>(null);

  if (!avis)
    return (
      <p className="validation__avis secondaire">
        L'avis de l'IA se demande sur un objet fabriqué.
      </p>
    );

  const demander = async () => {
    setEnvoi(true);
    setRefus(null);
    try {
      await api<{ tache_id: number }>(`/lots/${lotId}/objets/${objetId}/avis`, {
        method: "POST",
      });
      onRelire();
    } catch (e) {
      setRefus(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  };

  if (avis.etat === "en_cours")
    return (
      <p className="validation__avis" role="status">
        L'IA regarde les 5 vues de l'objet…
      </p>
    );

  if (avis.etat === "pret")
    return (
      <div className="validation__avis avis">
        <p className="avis__conseil">
          {avis.conseil}
          {avis.simule ? (
            <span className="pastille pastille--neutre">simulé</span>
          ) : null}
        </p>
        {avis.phrase ? <p>{avis.phrase}</p> : null}
        {avis.va.length > 0 ? (
          <>
            <p className="avis__titre">Ce qui va</p>
            <ul role="list" aria-label="Ce qui va" className="avis__liste">
              {avis.va.map((t) => (
                <li key={t} className="est-ok">
                  {t}
                </li>
              ))}
            </ul>
          </>
        ) : null}
        {avis.cloche.length > 0 ? (
          <>
            <p className="avis__titre">Ce qui cloche</p>
            <ul role="list" aria-label="Ce qui cloche" className="avis__liste">
              {avis.cloche.map((t) => (
                <li key={t} className="est-ko">
                  {t}
                </li>
              ))}
            </ul>
          </>
        ) : null}
        <p className="secondaire avis__prix">
          Avis indicatif, c'est toi qui décides · {avis.prix}
        </p>
      </div>
    );

  return (
    <div className="validation__avis avis">
      <p className="secondaire">
        L'IA regarde les 5 vues de l'objet et dit ce qui va, ce qui cloche, et
        s'il vaut mieux le garder. C'est toi qui décides.
      </p>
      {/* Un échec, ou ce qui empêche de demander (des vues manquent, pas de tarif pour le modèle réglé). */}
      {avis.erreur ? (
        <p role="alert" className="avis__erreur">
          {majuscule(avis.erreur)}
        </p>
      ) : null}
      {avis.bouton ? (
        <button
          type="button"
          className="bouton"
          disabled={envoi}
          onClick={demander}
        >
          {avis.bouton}
        </button>
      ) : null}
      {refus ? (
        <p role="alert" className="avis__erreur">
          {refus}
        </p>
      ) : null}
    </div>
  );
}
