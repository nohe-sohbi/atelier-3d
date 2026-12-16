import { useCallback, useEffect, useRef, useState } from "react";
import {
  ErreurApi,
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import type {
  AlertePct,
  DepenseClaude,
  DernierTest,
  ModeleClaude,
  ModeService,
  Reglages as ReglagesApi,
  ReglagesEnvoyes,
  ResultatTest,
  ServiceEnLigne,
} from "../../api/types";
import { ChampNombre } from "../../components/Champ";
import {
  INDIQUE_UN_NOMBRE,
  allerA,
  allerAuPremierChampEnErreur,
} from "../../components/champs";
import { Chargement, Erreur } from "../../components/Etats";
import { Fenetre } from "../../components/Fenetre";
import { QuestionDeSortie } from "../../components/QuitterSansPerdre";
import { useQuitterSansPerdre } from "../../components/gardeDeSortie";
import { BoutonAction } from "../Lots/BoutonAction";
import {
  ChampCle,
  Interrupteur,
  Ligne,
  Pastille,
  type TonPastille,
} from "./Composants";
import { FileDeTaches } from "./FileDeTaches";
import "./Reglages.css";

type ServiceAvecCle = "meshy" | "claude" | "itchio";
/** Les services dont le réel se paie : passer en « Réel » se confirme, avec leur prix. */
type ServicePayant = "meshy" | "claude";
const NOMS_PAYANTS: Record<ServicePayant, string> = {
  meshy: "Meshy",
  claude: "l'API Claude",
};
type Brouillon = Omit<ReglagesApi, "etat" | "lu">;
const SERVICES_AVEC_CLE: ServiceAvecCle[] = ["meshy", "claude", "itchio"];
/** Les cartes qui ont une pastille et un bouton « Tester ». */
type Carte = ServiceEnLigne | "blender" | "gltf_validator" | "git_lfs";
/** Les outils dont la carte porte des boutons donnés par l'API (« Utiliser », « Relancer les N travaux en échec »). */
type OutilReparable = "blender" | "gltf_validator";

/** Le résultat d'un clic sur « Tester » pour ce qui était tapé à ce moment-là (`signature`) : il ne vaut que tant
 *  que la carte n'a pas changé, et n'est jamais vert, puisque rien n'est enregistré. */
interface Essai {
  signature: string;
  etat: string;
  message: string;
  ok: boolean | null;
}

const NON_TESTE = "Non testé";
const DUREE_CONFIRMATION_MS = 4000;

/** Ce que le test d'une carte éprouve, tel qu'il est tapé : son chemin, ou les réglages de son service (avec la clé
 *  tapée). Dès qu'il change, la pastille de la carte repasse à « Non testé ». */
function signature(
  carte: Carte,
  b: Brouillon,
  cle = "",
  effacee = false,
): string {
  const s = b.services;
  switch (carte) {
    case "blender":
      return b.outils.blender.chemin;
    case "gltf_validator":
      return b.outils.gltf_validator.chemin;
    case "git_lfs":
      return "";
    case "meshy":
      return JSON.stringify([s.meshy.mode, cle, effacee]);
    case "claude":
      return JSON.stringify([s.claude.mode, s.claude.modele, cle, effacee]);
    case "comfyui":
      return JSON.stringify([s.comfyui.mode, s.comfyui.url]);
    case "itchio":
      return JSON.stringify([
        s.itchio.mode,
        s.itchio.compte,
        b.outils.butler.chemin,
        cle,
        effacee,
      ]);
  }
}

function tonDuTest(ok: boolean | null): TonPastille {
  return ok === true ? "succes" : ok === false ? "erreur" : "neutre";
}

const formatNombre = new Intl.NumberFormat("fr-FR");

function sansEtat(r: ReglagesApi): Brouillon {
  // Copie profonde : le brouillon ne doit jamais modifier l'objet chargé.
  const copie = JSON.parse(JSON.stringify(r)) as Partial<ReglagesApi>;
  delete copie.etat;
  delete copie.lu;
  return copie as Brouillon;
}

/** Les réglages d'une page, par leur chemin pointé (« services.meshy.alerte_pct »), comme l'API dit ce que la page a
 *  lu (`lu`) ; l'aperçu d'une clé n'en est pas. */
function aplatir(page: object): Record<string, unknown> {
  const plat: Record<string, unknown> = {};
  const lire = (chemin: string, valeur: unknown) => {
    if (valeur && typeof valeur === "object" && !Array.isArray(valeur)) {
      for (const [cle, v] of Object.entries(valeur))
        lire(chemin ? `${chemin}.${cle}` : cle, v);
    } else if (!/\.cle_api_(definie|apercu)$/.test(chemin)) {
      plat[chemin] = valeur;
    }
  };
  lire("", page);
  return plat;
}

/** Pose une valeur à son chemin pointé, dans un objet de réglages. */
function poser(cible: object, chemin: string, valeur: unknown) {
  const cles = chemin.split(".");
  let objet = cible as Record<string, unknown>;
  for (const cle of cles.slice(0, -1)) {
    if (!objet[cle] || typeof objet[cle] !== "object") objet[cle] = {};
    objet = objet[cle] as Record<string, unknown>;
  }
  objet[cles[cles.length - 1]!] = valeur;
}

function pluriel(n: number, singulier: string, plurielMot: string): string {
  return `${formatNombre.format(n)} ${n > 1 ? plurielMot : singulier}`;
}

/** Options d'un select numérique ; la valeur courante est toujours proposée, même hors liste. */
const dollars = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

/** « 0,03 $ · 2 listes, 1 avis » ; les appels simulés sont gratuits et comptés à part. */
function texteDepense(d: DepenseClaude): string {
  const simules =
    d.appels_simules > 0
      ? `${pluriel(d.appels_simules, "appel simulé", "appels simulés")}, gratuits`
      : "";
  if (d.appels === 0)
    return ["Rien dépensé ce mois", simules].filter(Boolean).join(" · ");
  const detail = [
    pluriel(d.briefs, "liste", "listes"),
    pluriel(d.avis, "avis", "avis"),
  ].join(", ");
  const sansTarif =
    d.sans_tarif > 0
      ? `${pluriel(d.sans_tarif, "appel", "appels")} sans tarif connu, non chiffré${d.sans_tarif > 1 ? "s" : ""}`
      : "";
  return [`${dollars.format(d.usd)} $ · ${detail}`, sansTarif, simules]
    .filter(Boolean)
    .join(" · ");
}

/** Le nom de chaque réglage qu'« Enregistrer » peut refuser, tel que l'écran le montre : le refus dit lequel. */
const NOMS_DES_REGLAGES: Record<string, string> = {
  "services.meshy.credits_mensuels": "Crédits mensuels de Meshy",
  "services.meshy.renouvellement_jour": "Renouvellement de Meshy",
  "services.meshy.plafond_mensuel_credits": "Plafond Meshy",
  "services.meshy.alerte_pct": "Alerte de Meshy",
  "services.meshy.cle_api": "Clé de Meshy",
  "services.claude.plafond_mensuel_usd": "Plafond mensuel de l'API Claude",
  "services.claude.modele": "Modèle de l'API Claude",
  "services.claude.cle_api": "Clé de l'API Claude",
  "outils.blender.chemin": "Chemin de Blender",
  "outils.gltf_validator.chemin": "Chemin du vérificateur de fichiers",
  "files.meshy": "Objets chez Meshy en même temps",
  "files.blender": "Objets dans Blender en même temps",
  "files.relances_max": "Relances automatiques",
  "services.meshy.mode": "Mode Meshy",
  "services.claude.mode": "Mode de l'API Claude",
};

/** Le refus d'« Enregistrer », près du bouton : quel réglage, sa règle, et que rien n'est enregistré (« Crédits
 *  mensuels de Meshy : un nombre entre 0 et 1 000 000. Rien n'est enregistré. »). Plusieurs réglages : leurs noms,
 *  chacun dit sa règle sous son champ. `phrase` : ce que dit le refus quand un réglage n'a pas de nom connu. */
function refusDEnregistrement(champs: ChampsRefuses, phrase: string): string {
  const refuses = Object.entries(champs);
  const noms = refuses.map(([chemin]) => NOMS_DES_REGLAGES[chemin]);
  const debut =
    refuses.length === 1 && noms[0]
      ? `${noms[0]} : ${refuses[0]![1].charAt(0).toLowerCase()}${refuses[0]![1].slice(1)}`
      : refuses.length > 1 && noms.every(Boolean)
        ? `${refuses.length} réglages à revoir : ${noms.join(", ")}`
        : phrase;
  return `${debut.replace(/\.$/, "")}. Rien n'est enregistré.`;
}

function optionsTaches(valeurs: number[], courante: number) {
  const liste = valeurs.includes(courante) ? valeurs : [courante, ...valeurs];
  return liste.map((v) => (
    <option key={v} value={v}>
      {v > 1 ? `${v} à la fois` : "1 à la fois"}
    </option>
  ));
}

export function Reglages() {
  const [charge, setCharge] = useState<ReglagesApi | null>(null);
  const [brouillon, setBrouillon] = useState<Brouillon | null>(null);
  // Ce que la page a lu, chaque réglage par son chemin : « Enregistrer » l'envoie avec les réglages changés. Il ne
  // change qu'à la lecture de la page entière, à l'enregistrement, et quand un conflit est tranché.
  const [lu, setLu] = useState<Record<string, unknown>>({});
  // Les réglages qu'« Enregistrer » a trouvés changés sur un autre appareil depuis la lecture de la page : leur refus
  // se dit sous leur champ, avec le choix de garder l'une ou l'autre valeur.
  const [conflits, setConflits] = useState<string[]>([]);
  const [erreurChargement, setErreurChargement] = useState<string | null>(null);
  const [erreurEnregistrement, setErreurEnregistrement] = useState<
    string | null
  >(null);
  const [cles, setCles] = useState<Record<ServiceAvecCle, string>>({
    meshy: "",
    claude: "",
    itchio: "",
  });
  const [effacees, setEffacees] = useState<Record<ServiceAvecCle, boolean>>({
    meshy: false,
    claude: false,
    itchio: false,
  });
  const [essais, setEssais] = useState<Partial<Record<Carte, Essai>>>({});
  const [enTest, setEnTest] = useState<Partial<Record<Carte, boolean>>>({});
  const [refus, setRefus] = useState<Partial<Record<OutilReparable, string>>>(
    {},
  );
  // « Retirer » un appareil du réseau, refusé : dit dans sa carte.
  const [refusAppareils, setRefusAppareils] = useState<string | null>(null);
  const [enregistrement, setEnregistrement] = useState(false);
  const [confirmation, setConfirmation] = useState<string | null>(null);
  // L'interrupteur d'un service payant vient de passer à « Réel » : l'écran pose d'abord la question, avec son prix.
  const [question, setQuestion] = useState<ServicePayant | null>(null);
  const refMinuteur = useRef<number | undefined>(undefined);
  // Ce que dit le refus d'« Enregistrer » sous chaque champ en cause (chemin pointé : « files.relances_max »), et les
  // champs de nombre vidés ou mal tapés, qui ne s'enregistrent pas.
  const [champs, setChamps] = useState<ChampsRefuses>({});
  const [vides, setVides] = useState<Record<string, boolean>>({});
  const [refusVu, setRefusVu] = useState(0);
  const refFormulaire = useRef<HTMLFormElement>(null);
  const refRefus = useRef<HTMLSpanElement>(null);

  // Un refus : la page descend jusqu'au premier champ en cause, qui reçoit le focus ; sans champ affiché, jusqu'au
  // refus, près d'« Enregistrer ».
  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refFormulaire.current ?? document))
      allerA(refRefus.current);
  }, [refusVu]);

  const charger = useCallback(async () => {
    setErreurChargement(null);
    try {
      const r = await api<ReglagesApi>("/reglages");
      setCharge(r);
      setBrouillon(sansEtat(r));
      setLu(r.lu);
      setConflits([]);
      setCles({ meshy: "", claude: "", itchio: "" });
      setEffacees({ meshy: false, claude: false, itchio: false });
      setEssais({});
      setRefus({});
      setChamps({});
      setVides({});
      setErreurEnregistrement(null);
    } catch (e) {
      setErreurChargement(messageErreur(e));
    }
  }, []);

  useEffect(() => {
    charger();
    return () => window.clearTimeout(refMinuteur.current);
  }, [charger]);

  const modifier = (fn: (b: Brouillon) => void) => {
    setBrouillon((b) => {
      if (!b) return b;
      const copie = JSON.parse(JSON.stringify(b)) as Brouillon;
      fn(copie);
      return copie;
    });
  };

  const cleEnvoyee = (s: ServiceAvecCle): { cle_api?: string | null } => {
    if (effacees[s]) return { cle_api: null };
    const v = cles[s];
    return v ? { cle_api: v } : {};
  };

  /** Un conflit tranché : la page tient pour lu ce que l'autre appareil a enregistré, et le refus s'efface. */
  const trancher = (chemin: string) => {
    setConflits((c) => c.filter((x) => x !== chemin));
    if (charge && chemin in charge.lu)
      setLu((l) => ({ ...l, [chemin]: charge.lu[chemin] }));
  };

  /** Un champ retapé n'est plus refusé ; changé sur un autre appareil, c'est la valeur tapée ici qui compte. */
  const retape = (chemin: string) => {
    if (conflits.includes(chemin)) trancher(chemin);
    setChamps((c) => {
      if (!(chemin in c)) return c;
      const reste = { ...c };
      delete reste[chemin];
      return reste;
    });
  };

  /** Un choix de la page (une liste, un chemin) : changé, il n'est plus refusé. */
  const changer = (chemin: string, fn: (b: Brouillon) => void) => {
    retape(chemin);
    modifier(fn);
  };

  /** « Garder celle de l'autre appareil » : la page prend la valeur enregistrée ailleurs. */
  const garderLaSienne = (chemin: string) => {
    if (!charge) return;
    const service = chemin.match(/^services\.(\w+)\.cle_api$/)?.[1];
    if (service) {
      setCles((c) => ({ ...c, [service]: "" }));
      setEffacees((e) => ({ ...e, [service]: false }));
    } else {
      const valeur = aplatir(sansEtat(charge))[chemin];
      modifier((b) => poser(b, chemin, valeur));
      setVides((v) => ({ ...v, [chemin]: false }));
    }
    retape(chemin);
  };

  /** Ce qu'« Enregistrer » envoie : les seuls réglages changés sur la page, et ce qu'elle avait lu pour chacun. */
  const changements = (b: Brouillon): ReglagesEnvoyes => {
    const corps: ReglagesEnvoyes = {};
    const luEnvoye: Record<string, unknown> = {};
    for (const [chemin, valeur] of Object.entries(aplatir(b)))
      if (chemin in lu && valeur !== lu[chemin]) {
        poser(corps, chemin, valeur);
        luEnvoye[chemin] = lu[chemin];
      }
    for (const service of SERVICES_AVEC_CLE) {
      const cle = cleEnvoyee(service);
      if (!("cle_api" in cle)) continue;
      const chemin = `services.${service}.cle_api`;
      poser(corps, chemin, cle.cle_api);
      luEnvoye[chemin] = lu[chemin];
    }
    return { ...corps, lu: luEnvoye };
  };

  /** Un champ de nombre : vidé ou mal tapé, il le reste à l'écran et l'enregistrement le refuse. */
  const changerNombre = (
    chemin: string,
    valeur: number | null,
    ecrire: (b: Brouillon, n: number) => void,
  ) => {
    setVides((v) => ({ ...v, [chemin]: valeur === null }));
    retape(chemin);
    if (valeur !== null) modifier((b) => ecrire(b, valeur));
  };
  const nombre = (chemin: string, valeur: number) =>
    vides[chemin] ? null : valeur;

  /** « Enregistrer » : vrai quand tout est enregistré ; refusé, le refus se dit, sous les champs et près du bouton. */
  const enregistrer = async (): Promise<boolean> => {
    if (!brouillon) return false;
    // Un nombre vidé ou mal tapé : refusé sous son champ, rien ne part.
    const sansNombre = Object.keys(vides).filter((k) => vides[k]);
    if (sansNombre.length > 0) {
      const champsVides = Object.fromEntries(
        sansNombre.map((k) => [k, INDIQUE_UN_NOMBRE]),
      );
      setChamps(champsVides);
      setErreurEnregistrement(
        refusDEnregistrement(
          champsVides,
          sansNombre.length > 1
            ? `${sansNombre.length} réglages attendent un nombre`
            : "Un réglage attend un nombre",
        ),
      );
      setRefusVu((n) => n + 1);
      return false;
    }
    const corps = changements(brouillon);
    setEnregistrement(true);
    setErreurEnregistrement(null);
    try {
      const r = await api<ReglagesApi>("/reglages", {
        method: "PUT",
        body: JSON.stringify(corps),
      });
      setCharge(r);
      setBrouillon(sansEtat(r));
      setLu(r.lu);
      setConflits([]);
      setCles({ meshy: "", claude: "", itchio: "" });
      setEffacees({ meshy: false, claude: false, itchio: false });
      setEssais({});
      setChamps({});
      setConfirmation("Réglages enregistrés");
      window.clearTimeout(refMinuteur.current);
      refMinuteur.current = window.setTimeout(
        () => setConfirmation(null),
        DUREE_CONFIRMATION_MS,
      );
      return true;
    } catch (e) {
      // Chaque valeur refusée se dit sous son champ ; le refus, en une phrase, près d'« Enregistrer » : quel réglage,
      // et que rien n'est enregistré.
      const refuses = champsRefuses(e);
      if (e instanceof ErreurApi && e.statut === 409) {
        // Changés sur un autre appareil : la page relit ce qui est enregistré, pour proposer de garder l'une ou
        // l'autre valeur ; ce qui est tapé reste.
        try {
          setCharge(await api<ReglagesApi>("/reglages"));
          setConflits(Object.keys(refuses));
        } catch {
          setConflits([]);
        }
      }
      setChamps(refuses);
      setErreurEnregistrement(
        Object.keys(refuses).length > 0
          ? refusDEnregistrement(refuses, messageErreur(e))
          : messageErreur(e),
      );
      setRefusVu((n) => n + 1);
      return false;
    } finally {
      setEnregistrement(false);
    }
  };

  /** Ce qui est tapé dans la carte, envoyé à « Tester » : il l'essaie sans rien enregistrer. */
  const tape = (carte: Carte, b: Brouillon): object | undefined => {
    switch (carte) {
      case "blender":
      case "gltf_validator":
        return { chemin: b.outils[carte].chemin };
      case "git_lfs":
        return undefined;
      case "meshy":
      case "claude":
        return { ...b.services[carte], ...cleEnvoyee(carte) };
      case "comfyui":
        return { ...b.services.comfyui };
      case "itchio":
        return {
          ...b.services.itchio,
          ...cleEnvoyee("itchio"),
          butler: b.outils.butler.chemin,
        };
    }
  };

  const signatureTapee = (carte: Carte, b: Brouillon) =>
    carte === "meshy" || carte === "claude" || carte === "itchio"
      ? signature(carte, b, cles[carte], effacees[carte])
      : signature(carte, b);

  const tester = async (carte: Carte) => {
    if (!brouillon) return;
    const testee = signatureTapee(carte, brouillon);
    const corps = tape(carte, brouillon);
    setEnTest((t) => ({ ...t, [carte]: true }));
    try {
      const r = await api<ResultatTest>(`/reglages/tester/${carte}`, {
        method: "POST",
        ...(corps ? { body: JSON.stringify(corps) } : {}),
      });
      const garde = r.enregistre ? r.test : undefined;
      if (garde) {
        // C'est la valeur enregistrée qui a été testée : le serveur a gardé son test, la pastille le montre daté.
        setCharge((c) => (c ? avecTest(c, carte, garde) : c));
        setEssais((e) => ({ ...e, [carte]: undefined }));
      } else {
        setEssais((e) => ({
          ...e,
          [carte]: {
            signature: testee,
            etat: r.etat,
            message: r.message,
            ok: r.ok,
          },
        }));
      }
    } catch (e) {
      setEssais((es) => ({
        ...es,
        [carte]: {
          signature: testee,
          etat: "Erreur",
          message: messageErreur(e),
          ok: false,
        },
      }));
    } finally {
      setEnTest((t) => ({ ...t, [carte]: false }));
    }
  };

  /** Après un geste d'une carte (« Utiliser », « Relancer les N travaux en échec ») : l'écran relit ses pastilles
   *  et ses boutons. Un chemin que le geste a enregistré remplace ce qui était tapé ; le reste du brouillon est
   *  gardé. */
  const relire = async (outil: OutilReparable) => {
    const avant = charge;
    try {
      const r = await api<ReglagesApi>("/reglages");
      setCharge(r);
      setBrouillon((b) => {
        if (!b || !avant) return b;
        const copie = JSON.parse(JSON.stringify(b)) as Brouillon;
        for (const o of ["blender", "gltf_validator", "butler"] as const)
          if (avant.outils[o].chemin !== r.outils[o].chemin)
            copie.outils[o].chemin = r.outils[o].chemin;
        return copie;
      });
      // Un chemin que le geste a enregistré est ce que la page a lu : il n'est pas un changement à enregistrer.
      if (avant)
        setLu((l) => {
          const suite = { ...l };
          for (const o of ["blender", "gltf_validator", "butler"] as const)
            if (avant.outils[o].chemin !== r.outils[o].chemin)
              suite[`outils.${o}.chemin`] = r.lu[`outils.${o}.chemin`];
          return suite;
        });
      setRefus((x) => ({ ...x, [outil]: undefined }));
    } catch (e) {
      setRefus((x) => ({ ...x, [outil]: messageErreur(e) }));
    }
  };

  /** Après « Retirer » un appareil du réseau : la carte des appareils se relit ; le reste de la page, et ce qui y est
   *  tapé, ne bouge pas. */
  const relireAppareils = async () => {
    try {
      const r = await api<ReglagesApi>("/reglages");
      setCharge((c) =>
        c ? { ...c, etat: { ...c.etat, appareils: r.etat.appareils } } : c,
      );
      setRefusAppareils(null);
    } catch (e) {
      setRefusAppareils(messageErreur(e));
    }
  };

  /** L'interrupteur d'un service payant : « Réel » pose d'abord la question, avec le prix que donne l'API ; le
   *  retour en simulé ne demande rien. */
  const changerMode = (service: ServicePayant, m: ModeService) => {
    retape(`services.${service}.mode`);
    if (m === "reel" && brouillon?.services[service].mode !== "reel") {
      setQuestion(service);
      return;
    }
    modifier((b) => (b.services[service].mode = m));
  };

  // Quitter Réglages avec des changements non enregistrés (un réglage changé, une clé tapée ou effacée, un nombre
  // vidé) : la question d'abord ; fermer l'onglet ou recharger, l'avertissement du navigateur.
  const aDesChangements =
    brouillon !== null &&
    (Object.keys(changements(brouillon)).some((k) => k !== "lu") ||
      Object.values(vides).some(Boolean));
  const bloqueur = useQuitterSansPerdre(aDesChangements);

  if (erreurChargement) {
    return (
      <div className="reglages">
        <Entete />
        <Erreur message={erreurChargement} onReessayer={charger} />
      </div>
    );
  }
  if (!charge || !brouillon) {
    return (
      <div className="reglages">
        <Entete />
        <Chargement texte="Lecture des réglages…" />
      </div>
    );
  }

  // Les réglages qui ne font encore rien (notifications, bibliothèque, itch.io, carte graphique) ne s'affichent
  // pas ; leurs valeurs restent dans la configuration et repartent telles quelles à l'enregistrement.
  const { services, outils, files } = brouillon;
  const { etat } = charge;
  const solde = etat.meshy_solde;

  const enregistres = sansEtat(charge);

  /** Ce que la pastille d'une carte dit. La carte telle qu'elle est enregistrée : son dernier test, gardé par le
   *  serveur et daté. Dès qu'elle change : « Non testé », puis le résultat de « Tester » pour ce qui est tapé, qui
   *  n'est jamais vert tant que rien n'est enregistré. */
  const affichage = (
    carte: Carte,
  ): { texte: string; ton: TonPastille; message: string; rate: boolean } => {
    if (enTest[carte])
      return {
        texte: "Test en cours…",
        ton: "neutre",
        message: "",
        rate: false,
      };
    const tapee = signatureTapee(carte, brouillon);
    const essai = essais[carte];
    if (essai && essai.signature === tapee)
      return {
        texte: essai.etat,
        ton: essai.ok === false ? "erreur" : "neutre",
        message: essai.ok
          ? `${essai.message} · pas encore enregistré`
          : essai.message,
        rate: essai.ok === false,
      };
    if (tapee !== signature(carte, enregistres))
      return { texte: NON_TESTE, ton: "neutre", message: "", rate: false };
    const test = testGarde(etat, carte);
    return {
      texte: test.texte,
      ton: tonDuTest(test.ok),
      message: test.message,
      rate: test.ok === false,
    };
  };

  /** Un réglage changé sur un autre appareil depuis la lecture de la page : ce que l'API en dit (« Changé sur un autre
   *  appareil à 10 h 12 : 90 % »), sauf quand le champ le dit déjà lui-même (`texte` faux), et le choix de garder
   *  l'une ou l'autre valeur. */
  const conflit = (chemin: string, texte = true) => {
    if (!conflits.includes(chemin)) return null;
    const nom = NOMS_DES_REGLAGES[chemin] ?? chemin;
    return (
      <div className="reglages__conflit">
        {texte && champs[chemin] ? (
          <span
            role="alert"
            className="reglages__message-test reglages__message-test--erreur"
          >
            {champs[chemin]}
          </span>
        ) : null}
        <button
          type="button"
          className="bouton bouton--petit"
          aria-label={`Garder celle de l'autre appareil : ${nom}`}
          onClick={() => garderLaSienne(chemin)}
        >
          Garder celle de l'autre appareil
        </button>
        <button
          type="button"
          className="bouton bouton--petit"
          aria-label={`Garder la mienne : ${nom}`}
          onClick={() => retape(chemin)}
        >
          Garder la mienne
        </button>
      </div>
    );
  };

  /** Le refus d'« Enregistrer » sous l'interrupteur d'un service passé en réel sans test réussi de sa clé
   *  (« Teste d'abord ta clé Meshy »). */
  const refusDuMode = (service: ServicePayant) => {
    const refuse = champs[`services.${service}.mode`];
    return refuse ? (
      <span
        role="alert"
        className="reglages__message-test reglages__message-test--erreur"
      >
        {refuse}
      </span>
    ) : null;
  };

  const pastille = (carte: Carte) => {
    const a = affichage(carte);
    return <Pastille texte={a.texte} ton={a.ton} />;
  };

  const messageTest = (carte: Carte) => {
    const a = affichage(carte);
    if (!a.message) return null;
    return (
      <span
        className={`reglages__message-test${a.rate ? " reglages__message-test--erreur" : ""}`}
      >
        {a.message}
      </span>
    );
  };

  /** « Tester » le chemin d'un outil : sur l'ordinateur seulement ; lue d'un appareil du réseau, la carte ne se
   *  teste pas (l'API le refuserait). */
  const boutonTester = (outil: OutilReparable) =>
    etat.outils[outil].verrou ? null : (
      <button
        type="button"
        className="bouton bouton--petit"
        onClick={() => tester(outil)}
        disabled={enTest[outil] === true}
      >
        Tester
      </button>
    );

  /** Lue d'un appareil du réseau, la carte d'un outil dit pourquoi son chemin ne se change pas ici. */
  const verrou = (outil: OutilReparable) => {
    const texte = etat.outils[outil].verrou;
    return texte ? (
      <p id={`${outil}-verrou`} className="reglages__verrou">
        {texte}
      </p>
    ) : null;
  };

  /** Les boutons que l'API propose sur la carte d'un outil : « Utiliser » (Blender trouvé ailleurs sur la machine),
   *  « Relancer les N travaux en échec » (l'outil réparé), avec dessous ce que l'app peut commander seule ensuite.
   *  Un geste refusé se dit dans la carte. */
  const boutonsOutil = (outil: OutilReparable, nom: string) => {
    const actions = etat.outils[outil].actions;
    const refuse = refus[outil];
    if (actions.length === 0 && !refuse) return null;
    return (
      <div className="reglages__gestes">
        {actions.map((a) => (
          <BoutonAction
            key={a.texte}
            action={a}
            className="bouton bouton--petit"
            ariaLabel={`${a.texte} : ${nom}`}
            onFait={() => relire(outil)}
            onErreur={(m) => setRefus((x) => ({ ...x, [outil]: m }))}
          />
        ))}
        {actions.map((a) =>
          a.ensuite ? (
            <p key={a.texte} className="reglages__ensuite">
              {a.ensuite}
            </p>
          ) : null,
        )}
        {refuse ? (
          <span
            role="alert"
            className="reglages__message-test reglages__message-test--erreur"
          >
            {refuse}
          </span>
        ) : null}
      </div>
    );
  };

  return (
    <form
      ref={refFormulaire}
      className="reglages"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        enregistrer();
      }}
    >
      <Entete />

      {/* ---------- Services en ligne ---------- */}
      <section aria-labelledby="svc-h" className="reglages__section">
        <h2 id="svc-h" className="reglages__h2">
          Services en ligne
        </h2>

        <div className="reglages__carte">
          <div className="reglages__entete">
            <h3>Meshy</h3>
            {pastille("meshy")}
            <span className="reglages__description">
              Fabrique les objets faits par IA et dessine les images de leur
              look
            </span>
            <Interrupteur
              nom="meshy"
              libelle="Mode Meshy"
              valeur={services.meshy.mode}
              onChange={(m) => changerMode("meshy", m)}
            />
            {refusDuMode("meshy")}
            {conflit("services.meshy.mode", false)}
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => tester("meshy")}
              disabled={enTest.meshy === true}
            >
              Tester la connexion
            </button>
            {messageTest("meshy")}
          </div>
          <dl className="reglages__dl">
            <Ligne libelle="Clé API" htmlFor="meshy-key">
              <ChampCle
                id="meshy-key"
                definie={services.meshy.cle_api_definie}
                apercu={services.meshy.cle_api_apercu}
                valeur={cles.meshy}
                effacee={effacees.meshy}
                note="Jamais écrite dans la bibliothèque"
                onChange={(v) => {
                  retape("services.meshy.cle_api");
                  setCles((c) => ({ ...c, meshy: v }));
                }}
                onEffacer={(v) => {
                  retape("services.meshy.cle_api");
                  setEffacees((e) => ({ ...e, meshy: v }));
                }}
              />
              {conflit("services.meshy.cle_api")}
            </Ligne>
            <Ligne libelle="Solde">
              {solde ? (
                <span>
                  {solde.texte} sur {formatNombre.format(solde.total)}{" "}
                  <span className="secondaire">
                    {solde.mode === "simule"
                      ? "· rien n'est relié à Meshy, rien n'est payé"
                      : "· lu chez Meshy à l'ouverture de l'app"}
                  </span>
                </span>
              ) : (
                <span className="secondaire">Solde non lu</span>
              )}
            </Ligne>
            <Ligne libelle="Crédits mensuels" htmlFor="meshy-credits">
              <ChampNombre
                id="meshy-credits"
                valeur={nombre(
                  "services.meshy.credits_mensuels",
                  services.meshy.credits_mensuels,
                )}
                erreur={champs["services.meshy.credits_mensuels"]}
                onChange={(v) =>
                  changerNombre(
                    "services.meshy.credits_mensuels",
                    v,
                    (b, n) => (b.services.meshy.credits_mensuels = n),
                  )
                }
              />
              {conflit("services.meshy.credits_mensuels", false)}
              <span className="note">
                Total de ton offre : base de la jauge du menu et de l'alerte.
              </span>
            </Ligne>
            <Ligne libelle="Plafond Meshy" htmlFor="meshy-plafond">
              <ChampNombre
                id="meshy-plafond"
                valeur={nombre(
                  "services.meshy.plafond_mensuel_credits",
                  services.meshy.plafond_mensuel_credits,
                )}
                erreur={champs["services.meshy.plafond_mensuel_credits"]}
                onChange={(v) =>
                  changerNombre(
                    "services.meshy.plafond_mensuel_credits",
                    v,
                    (b, n) => (b.services.meshy.plafond_mensuel_credits = n),
                  )
                }
              />
              {conflit("services.meshy.plafond_mensuel_credits", false)}
              <span className="note">
                Ce que l'app peut dépenser chez Meshy par mois, relances
                comprises : d'office tes crédits mensuels, jamais plus.
              </span>
            </Ligne>
            <Ligne libelle="Renouvellement" htmlFor="meshy-renew">
              <ChampNombre
                id="meshy-renew"
                valeur={nombre(
                  "services.meshy.renouvellement_jour",
                  services.meshy.renouvellement_jour,
                )}
                erreur={champs["services.meshy.renouvellement_jour"]}
                onChange={(v) =>
                  changerNombre(
                    "services.meshy.renouvellement_jour",
                    v,
                    (b, n) => (b.services.meshy.renouvellement_jour = n),
                  )
                }
              />
              {conflit("services.meshy.renouvellement_jour", false)}
              <span className="note">
                Le jour du mois où tes crédits reviennent, du 1er au 28 : Meshy
                donne le solde, pas cette date.
              </span>
            </Ligne>
            <Ligne libelle="Alerte" htmlFor="meshy-alert">
              <select
                id="meshy-alert"
                className="champ"
                value={services.meshy.alerte_pct}
                onChange={(e) =>
                  changer(
                    "services.meshy.alerte_pct",
                    (b) =>
                      (b.services.meshy.alerte_pct = Number(
                        e.target.value,
                      ) as AlertePct),
                  )
                }
              >
                <option value={80}>Prévenir à 80 % des crédits du mois</option>
                <option value={90}>Prévenir à 90 %</option>
                <option value={0}>Ne pas prévenir</option>
              </select>
              {conflit("services.meshy.alerte_pct")}
            </Ligne>
          </dl>
        </div>

        <div className="reglages__carte">
          <div className="reglages__entete">
            <h3>API Claude</h3>
            {pastille("claude")}
            <span className="reglages__description">
              Propose la liste d'objets et donne son avis sur un objet fabriqué
              ; distincte de ton abonnement Claude Code
            </span>
            <Interrupteur
              nom="claude"
              libelle="Mode API Claude"
              valeur={services.claude.mode}
              onChange={(m) => changerMode("claude", m)}
            />
            {refusDuMode("claude")}
            {conflit("services.claude.mode", false)}
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => tester("claude")}
              disabled={enTest.claude === true}
            >
              Tester la connexion
            </button>
            {messageTest("claude")}
          </div>
          <dl className="reglages__dl">
            <Ligne libelle="Clé API" htmlFor="claude-key">
              <ChampCle
                id="claude-key"
                definie={services.claude.cle_api_definie}
                apercu={services.claude.cle_api_apercu}
                valeur={cles.claude}
                effacee={effacees.claude}
                note="Créée dans la Console Anthropic"
                onChange={(v) => {
                  retape("services.claude.cle_api");
                  setCles((c) => ({ ...c, claude: v }));
                }}
                onEffacer={(v) => {
                  retape("services.claude.cle_api");
                  setEffacees((e) => ({ ...e, claude: v }));
                }}
              />
              {conflit("services.claude.cle_api")}
            </Ligne>
            <Ligne libelle="Modèle" htmlFor="claude-model">
              <select
                id="claude-model"
                className="champ"
                value={services.claude.modele}
                onChange={(e) =>
                  changer(
                    "services.claude.modele",
                    (b) =>
                      (b.services.claude.modele = e.target
                        .value as ModeleClaude),
                  )
                }
              >
                <option value="claude-sonnet-5-5">Sonnet 5.5</option>
                <option value="claude-haiku-5-5">Haiku 5.5</option>
              </select>
              {conflit("services.claude.modele")}
            </Ligne>
            <Ligne libelle="Plafond mensuel" htmlFor="claude-cap">
              <ChampNombre
                id="claude-cap"
                entier={false}
                valeur={nombre(
                  "services.claude.plafond_mensuel_usd",
                  services.claude.plafond_mensuel_usd,
                )}
                erreur={champs["services.claude.plafond_mensuel_usd"]}
                onChange={(v) =>
                  changerNombre(
                    "services.claude.plafond_mensuel_usd",
                    v,
                    (b, n) => (b.services.claude.plafond_mensuel_usd = n),
                  )
                }
              />
              {conflit("services.claude.plafond_mensuel_usd", false)}
              <span>$</span>
              <span className="note">
                Règle le même plafond dans la Console Anthropic : c'est elle qui
                bloque vraiment.
              </span>
            </Ligne>
            <Ligne libelle="Dépensé ce mois">
              <span>{texteDepense(etat.claude_depense_mois)}</span>
            </Ligne>
          </dl>
        </div>
      </section>

      {/* ---------- Outils sur ta machine ---------- */}
      <section aria-labelledby="tools-h" className="reglages__section">
        <h2 id="tools-h" className="reglages__h2">
          Outils sur ta machine
        </h2>
        <div className="reglages__grille">
          <div className="reglages__carte reglages__carte--outil">
            <div className="reglages__entete reglages__entete--outil">
              <h3>Blender</h3>
              {pastille("blender")}
              {boutonTester("blender")}
              {messageTest("blender")}
            </div>
            <label htmlFor="blender-path" className="reglages__etiquette">
              Où est Blender sur ton ordinateur
            </label>
            <input
              id="blender-path"
              type="text"
              className="champ champ--mono"
              value={outils.blender.chemin}
              readOnly={Boolean(etat.outils.blender.verrou)}
              aria-describedby={
                etat.outils.blender.verrou ? "blender-verrou" : undefined
              }
              onChange={(e) =>
                changer(
                  "outils.blender.chemin",
                  (b) => (b.outils.blender.chemin = e.target.value),
                )
              }
            />
            {conflit("outils.blender.chemin")}
            {verrou("blender")}
            {etat.outils.blender.suggestion && !etat.outils.blender.verrou ? (
              <p className="reglages__trouve">
                Blender trouvé sur cette machine :{" "}
                <span className="mono">{etat.outils.blender.suggestion}</span>
              </p>
            ) : null}
            {boutonsOutil("blender", "Blender")}
            <p className="note">
              Construit les objets faits par script, finit chaque objet, le
              contrôle et dessine ses vues. Tous les projets passent par le même
              Blender.
            </p>
          </div>

          <div className="reglages__carte reglages__carte--outil">
            <div className="reglages__entete reglages__entete--outil">
              <h3>Vérificateur de fichiers</h3>
              {pastille("gltf_validator")}
              {boutonTester("gltf_validator")}
              {messageTest("gltf_validator")}
            </div>
            <label htmlFor="validator-path" className="reglages__etiquette">
              Où est le vérificateur de fichiers sur ton ordinateur
            </label>
            <input
              id="validator-path"
              type="text"
              className="champ champ--mono"
              value={outils.gltf_validator.chemin}
              readOnly={Boolean(etat.outils.gltf_validator.verrou)}
              aria-describedby={
                etat.outils.gltf_validator.verrou
                  ? "gltf_validator-verrou"
                  : undefined
              }
              onChange={(e) =>
                changer(
                  "outils.gltf_validator.chemin",
                  (b) => (b.outils.gltf_validator.chemin = e.target.value),
                )
              }
            />
            {conflit("outils.gltf_validator.chemin")}
            {verrou("gltf_validator")}
            {boutonsOutil("gltf_validator", "glTF-Validator")}
            <p className="note">
              Vérifie que chaque objet fini respecte la norme des fichiers 3D
              (glTF-Validator) ; ce qu'il relève compte dans les contrôles.
            </p>
          </div>
        </div>
      </section>

      {/* ---------- Appareils du réseau ---------- */}
      <section aria-labelledby="appareils-h" className="reglages__carte">
        <h2 id="appareils-h" className="reglages__h2">
          Appareils de ton réseau
        </h2>
        <p className="reglages__ouverture">{etat.appareils.texte}</p>
        {etat.appareils.appareils.length > 0 ? (
          <ul role="list" className="reglages__appareils">
            {etat.appareils.appareils.map((a) => (
              <li key={a.id} className="reglages__appareil">
                <span className="mono">{a.texte}</span>
                {a.actions.map((action) => (
                  <BoutonAction
                    key={action.texte}
                    action={action}
                    className="bouton bouton--petit"
                    ariaLabel={`${action.texte} : ${a.texte}`}
                    onFait={relireAppareils}
                    onErreur={setRefusAppareils}
                  />
                ))}
              </li>
            ))}
          </ul>
        ) : null}
        <p className="note reglages__note-appareils">{etat.appareils.note}</p>
        {refusAppareils ? (
          <span
            role="alert"
            className="reglages__message-test reglages__message-test--erreur"
          >
            {refusAppareils}
          </span>
        ) : null}
      </section>

      {/* ---------- File de tâches ---------- */}
      <section aria-labelledby="queue-h" className="reglages__carte">
        <h2 id="queue-h" className="reglages__h2">
          Travaux de l'app
        </h2>
        <dl className="reglages__dl">
          <Ligne libelle="Objets chez Meshy en même temps" htmlFor="q-meshy">
            <select
              id="q-meshy"
              className="champ"
              value={files.meshy}
              onChange={(e) =>
                changer(
                  "files.meshy",
                  (b) => (b.files.meshy = Number(e.target.value)),
                )
              }
            >
              {optionsTaches([1, 3, 5], files.meshy)}
            </select>
            {conflit("files.meshy")}
            <span className="note">
              Les calculs se font chez Meshy ; reste sous la limite de ton
              offre.
            </span>
          </Ligne>
          <Ligne
            libelle="Objets dans Blender en même temps"
            htmlFor="q-blender"
          >
            <select
              id="q-blender"
              className="champ"
              value={files.blender}
              onChange={(e) =>
                changer(
                  "files.blender",
                  (b) => (b.files.blender = Number(e.target.value)),
                )
              }
            >
              {optionsTaches([1, 2], files.blender)}
            </select>
            {conflit("files.blender")}
            <span className="note">
              Construction par script, finition, contrôles et vues, sur ton
              ordinateur.
            </span>
          </Ligne>
          <Ligne libelle="Relances automatiques" htmlFor="q-retries">
            <ChampNombre
              id="q-retries"
              valeur={nombre("files.relances_max", files.relances_max)}
              erreur={champs["files.relances_max"]}
              onChange={(v) =>
                changerNombre(
                  "files.relances_max",
                  v,
                  (b, n) => (b.files.relances_max = n),
                )
              }
            />
            {conflit("files.relances_max", false)}
            <span className="note">
              De 0 à 3 par objet, seulement quand la finition ne peut pas
              corriger. {etat.notes["files.relances_max"]}
            </span>
          </Ligne>
        </dl>
        <FileDeTaches />
      </section>

      <div className="reglages__barre">
        {/* Le refus d'« Enregistrer » se dit près du bouton, dans la barre qui reste à l'écran. */}
        {erreurEnregistrement ? (
          <span
            ref={refRefus}
            className="refus-du-geste reglages__refus"
            role="alert"
          >
            {erreurEnregistrement}
          </span>
        ) : null}
        {confirmation ? (
          <span
            className="reglages__confirmation"
            role="status"
            aria-live="polite"
          >
            {confirmation}
          </span>
        ) : null}
        <button
          type="button"
          className="bouton"
          onClick={charger}
          disabled={enregistrement}
        >
          Annuler
        </button>
        <button
          type="submit"
          className="bouton bouton--primaire"
          disabled={enregistrement}
        >
          {enregistrement ? "Enregistrement…" : "Enregistrer"}
        </button>
      </div>
      <QuestionDeSortie
        ouverte={bloqueur.state === "blocked"}
        texte="Des réglages changés sur cette page ne sont pas enregistrés : abandonnés, ils restent comme avant."
        occupe={enregistrement}
        onEnregistrer={async () => {
          // Refusé, l'enregistrement le dit sous ses champs : la page reste.
          if (await enregistrer()) bloqueur.proceed?.();
          else bloqueur.reset?.();
        }}
        onAbandonner={() => bloqueur.proceed?.()}
        onRester={() => bloqueur.reset?.()}
      />
      <Fenetre
        ouverte={question !== null}
        titre={question ? `Passer ${NOMS_PAYANTS[question]} en réel ?` : ""}
        onFermer={() => setQuestion(null)}
      >
        <div className="reglages__question">
          <p>{question ? etat.reel[question] : null}</p>
        </div>
        <div className="reglages__question-pied">
          <button
            type="button"
            className="bouton"
            onClick={() => setQuestion(null)}
          >
            Rester en simulé
          </button>
          <button
            type="button"
            className="bouton bouton--primaire"
            onClick={() => {
              const service = question;
              setQuestion(null);
              if (service) modifier((b) => (b.services[service].mode = "reel"));
            }}
          >
            Passer en réel
          </button>
        </div>
      </Fenetre>
    </form>
  );
}

/** Le dernier test de la valeur enregistrée d'une carte, tel que le serveur le garde. */
function testGarde(etat: ReglagesApi["etat"], carte: Carte): DernierTest {
  return carte === "blender" ||
    carte === "gltf_validator" ||
    carte === "git_lfs"
    ? etat.outils[carte].test
    : etat.services[carte].test;
}

/** Réglages avec le dernier test d'une carte remplacé (« Tester » vient de le refaire sur la valeur enregistrée). */
function avecTest(
  r: ReglagesApi,
  carte: Carte,
  test: DernierTest,
): ReglagesApi {
  const copie = JSON.parse(JSON.stringify(r)) as ReglagesApi;
  if (carte === "blender" || carte === "gltf_validator" || carte === "git_lfs")
    copie.etat.outils[carte].test = test;
  else copie.etat.services[carte].test = test;
  return copie;
}

function Entete() {
  return (
    <div>
      <h1 className="page-titre">Réglages</h1>
      <p className="page-sous-titre">
        Les clés des services, les outils de ta machine et les limites que l'app
        respecte. Tout est gardé sur ton ordinateur, dans un fichier de réglages
        à part.
      </p>
    </div>
  );
}
