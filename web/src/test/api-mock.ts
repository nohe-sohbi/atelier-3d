import { vi } from "vitest";
import type {
  AccesAppareil,
  AppareilAccepte,
  DemandeClaudeCode,
  EnTeteLot,
  EssaiVue,
  EstimationAjout,
  EstimationAppliquerStyle,
  EstimationPlanche,
  EstimationProposition,
  EtatWorker,
  Generation,
  JeuVue,
  JournalTache,
  Lancement,
  LotResume,
  Lots,
  Menu,
  Notifications,
  ObjetAjoute,
  ObjetLot,
  ObjetsLot,
  ObjetReferences,
  Recherche,
  References,
  Reglages,
  ResultatTest,
  StyleDetail,
  Styles,
  Tache,
  TacheLancee,
  TachesRecentes,
  ObjetValidation,
  ValidationVue,
} from "../api/types";
import contrat from "./contrat.json";

type Reponse = unknown | ((init: RequestInit | undefined, url: URL) => unknown);

export interface AppelApi {
  methode: string;
  chemin: string;
  corps: unknown;
}

/** Monte un fetch simulé : clés "GET /api/menu", "POST /api/notifications/1/lu"… ; enregistre les appels. */
export function mockApi(reponses: Record<string, Reponse>) {
  const appels: AppelApi[] = [];
  const fetchMock = vi.fn(
    async (entree: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(entree), "http://localhost");
      const methode = (init?.method ?? "GET").toUpperCase();
      const cle = `${methode} ${url.pathname}`;
      const corps =
        typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      appels.push({ methode, chemin: url.pathname + url.search, corps });
      const r = reponses[cle];
      if (r === undefined) {
        return new Response(
          JSON.stringify({ erreur: "Introuvable", detail: cle }),
          { status: 404, headers: { "Content-Type": "application/json" } },
        );
      }
      const valeur =
        typeof r === "function"
          ? (r as (i: RequestInit | undefined, u: URL) => unknown)(init, url)
          : r;
      if (valeur instanceof Response) return valeur;
      return new Response(JSON.stringify(valeur), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  return { appels, fetchMock };
}

export function reponseErreur(
  statut: number,
  erreur: string,
  detail?: unknown,
) {
  return new Response(JSON.stringify({ erreur, detail }), {
    status: statut,
    headers: { "Content-Type": "application/json" },
  });
}

/** Un refus de l'API qui vient de champs (api/services/refus.py) : {erreur, champs, detail}. La phrase d'ensemble est
 *  celle du champ quand il est seul. */
export function reponseRefus(
  statut: number,
  champs: Record<string, string>,
  erreur = Object.values(champs).length === 1
    ? Object.values(champs)[0]!
    : `${Object.values(champs).length} valeurs ne suivent pas leur règle : chacune la dit sous son champ`,
) {
  return new Response(JSON.stringify({ erreur, champs, detail: null }), {
    status: statut,
    headers: { "Content-Type": "application/json" },
  });
}

/* Les données simulées viennent de web/src/test/contrat.json, généré depuis la vraie API par
   `python -m tests.api.contrat_web --ecrire`. Rien n'est écrit à la main ici : si l'API change de forme,
   le fichier change et les tests le voient. */
const c = contrat as unknown as Record<string, unknown>;
const depuis = <T>(cle: string): T => {
  if (!(cle in c))
    throw new Error(`contrat.json ne contient pas « ${cle} » : régénère-le`);
  return c[cle] as T;
};

export const MENU_VIDE = depuis<Menu>("GET /api/menu");
export const MENU_REMPLI = depuis<Menu>("GET /api/menu#rempli");
export const NOTIFICATIONS_VIDES = depuis<Notifications>(
  "GET /api/notifications",
);
export const NOTIFICATIONS = depuis<Notifications>(
  "GET /api/notifications#rempli",
);
export const RECHERCHE_VIDE = depuis<Recherche>("GET /api/recherche?q=");
export const REGLAGES_DEFAUT = depuis<Reglages>("GET /api/reglages");
export const REGLAGES = depuis<Reglages>("GET /api/reglages#rempli");
export const STYLES = depuis<Styles>("GET /api/styles");
export const STYLE_DETAIL = depuis<StyleDetail>("GET /api/styles/{id}");
export const ESTIMATION_PLANCHE = depuis<EstimationPlanche>(
  "GET /api/styles/estimation-planche",
);
/** La palette tirée d'une image d'inspiration (4 couleurs sur fond blanc), complétée à 8. */
export const PALETTE_DES_IMAGES = depuis<{
  palette: Array<{ nom: string; hex: string }>;
  images: number;
}>("POST /api/styles/palette");
/** Un style créé (brouillon), puis le même avec sa planche simulée rangée par le worker. */
export const STYLE_CREE = depuis<StyleDetail>("POST /api/styles");
export const PLANCHE_LANCEE = depuis<TacheLancee>(
  "POST /api/styles/{id}/planche",
);
export const STYLE_PLANCHE = depuis<StyleDetail>(
  "GET /api/styles/{id}#planche",
);
export const TACHE_TERMINEE = depuis<Tache>("GET /api/taches/{id}");
export const TACHE_ECHOUEE = depuis<Tache>("GET /api/taches/{id}#echouee");
export const TEST_CONNEXION = (service: string) =>
  depuis<ResultatTest>(`POST /api/reglages/tester/${service}`);
/** Réglages quand Blender n'est pas à son chemin enregistré mais ailleurs sur la machine : sa carte propose
 *  « Utiliser ». « Tester » avec un chemin tapé, pas enregistré : introuvable, puis trouvé « à cet endroit ».
 *  « Utiliser » : le chemin est enregistré et trouvé, et la carte propose de relancer l'objet resté en échec faute
 *  de Blender ; puis l'écran une fois relancé. */
export const REGLAGES_BLENDER_AILLEURS = depuis<Reglages>(
  "GET /api/reglages#blender_ailleurs",
);
export const TEST_CHEMIN_TAPE = depuis<ResultatTest>(
  "POST /api/reglages/tester/blender#tape",
);
export const TEST_CHEMIN_TAPE_TROUVE = depuis<ResultatTest>(
  "POST /api/reglages/tester/blender#tape_trouve",
);
export const REGLAGES_BLENDER_UTILISE = depuis<Reglages>(
  "POST /api/reglages/utiliser/blender",
);
export const REGLAGES_RELANCES = depuis<Reglages & { taches: number[] }>(
  "POST /api/reglages/relancer/blender",
);

/* Ouverte au réseau : un téléphone (192.168.1.42) attend l'accord de l'ordinateur, qui voit sa demande à l'accueil et
   l'accepte ; Réglages le montre, lu de l'ordinateur (« Retirer ») comme du téléphone. Un autre appareil, refusé. */
export const ACCES_ORDINATEUR = depuis<AccesAppareil>("GET /api/appareils/moi");
export const ACCES_EN_ATTENTE = depuis<AccesAppareil>(
  "GET /api/appareils/moi#en_attente",
);
export const ACCES_ACCEPTE = depuis<AccesAppareil>(
  "GET /api/appareils/moi#accepte",
);
export const ACCES_REFUSE = depuis<AccesAppareil>(
  "GET /api/appareils/moi#refuse",
);
/** Ce que toute route répond à un appareil en attente (403). */
export const REFUS_EN_ATTENTE = depuis<{ erreur: string; detail: unknown }>(
  "GET /api/menu#en_attente",
);
export const MENU_DEMANDE_ACCES = depuis<Menu>("GET /api/menu#demande_acces");
export const APPAREIL_ACCEPTE = depuis<
  Omit<AppareilAccepte, "accepte_le" | "actions">
>("POST /api/appareils/{id}/accepter");
export const APPAREIL_RETIRE = depuis<{ id: number; retire: boolean }>(
  "POST /api/appareils/{id}/retirer",
);
export const REGLAGES_APPAREIL_ACCEPTE = depuis<Reglages>(
  "GET /api/reglages#appareil_accepte",
);
export const REGLAGES_TELEPHONE = depuis<Reglages>(
  "GET /api/reglages#telephone",
);

/* Un lot de bout en bout (vraie API, Claude simulé, vrai passage du worker) : créé vide, brief rempli, liste proposée,
   demande pour Claude Code écrite, un objet décoché, validation refusée puis acceptée, version plus récente du style. */
export const LOTS_VIDES = depuis<Lots>("GET /api/lots");
export const LOTS = depuis<Lots>("GET /api/lots#rempli");
/** Créer, avant le clic : le prix de « Proposer les objets », et de « Réessayer » après un envoi raté. */
export const ESTIMATION_PROPOSITION = depuis<EstimationProposition>(
  "POST /api/lots/estimation-proposition",
);
export const LOT_CREE = depuis<EnTeteLot>("POST /api/lots");
export const LOT_MODIFIE = depuis<EnTeteLot>("PATCH /api/lots/{id}");
export const LOT_ENTETE = depuis<EnTeteLot>("GET /api/lots/{id}");
export const LOT_ENTETE_PROPOSE = depuis<EnTeteLot>(
  "GET /api/lots/{id}#propose",
);
export const LOT_ENTETE_STYLE_PLUS_RECENT = depuis<EnTeteLot>(
  "GET /api/lots/{id}#style_plus_recent",
);
export const LOT_DUPLIQUE = depuis<EnTeteLot>("POST /api/lots/{id}/dupliquer");
export const LOT_VALIDE = depuis<EnTeteLot>(
  "POST /api/lots/{id}/valider-brief",
);
export const REFUS_VALIDATION = depuis<{ erreur: string; detail: unknown }>(
  "POST /api/lots/{id}/valider-brief#409",
);
export const OBJETS_VIDES = depuis<ObjetsLot>("GET /api/lots/{id}/objets");
/** Juste après « Proposer les objets », tant que Claude n'a pas répondu : l'étape dit « Claude écrit ta liste… »,
 *  et le projet porte le début de la demande pour nom. */
export const OBJETS_EN_ATTENTE = depuis<ObjetsLot>(
  "GET /api/lots/{id}/objets#attente",
);
export const LOT_ENTETE_EN_ATTENTE = depuis<EnTeteLot>(
  "GET /api/lots/{id}#attente",
);
export const LOTS_EN_ATTENTE = depuis<Lots>("GET /api/lots#attente");
export const OBJETS = depuis<ObjetsLot>("GET /api/lots/{id}/objets#propose");
export const OBJETS_UN_DECOCHE = depuis<ObjetsLot>(
  "PATCH /api/lots/{id}/objets/{oid}",
);
export const OBJETS_PASSE_EN_IA = depuis<ObjetsLot>(
  "PATCH /api/lots/{id}/objets/{oid}#ia",
);
/** L'étape Objets d'un projet lancé (ses objets en échec à la Fabrication) : « Ajouter · 12 crédits », et la question
 *  de la case d'un objet lancé, qui dit ce qui est perdu. */
export const OBJETS_LANCE = depuis<ObjetsLot>(
  "GET /api/lots/{id}/objets#lance",
);
/** Une liste reproposée qui ferait perdre un choix attend : « 1 choix sera perdu : … », « Reproposer », « Annuler ». */
export const OBJETS_REPROPOSITION = depuis<ObjetsLot>(
  "GET /api/lots/{id}/objets#reproposition",
);
/** La fenêtre d'ajout, le nom tapé : la façon qu'il prendra. */
export const ESTIMATION_AJOUT = depuis<EstimationAjout>(
  "POST /api/lots/{id}/estimation-ajout",
);
/** « Lanterne » ajoutée au projet lancé : l'étape Objets relue, et l'objet (sa série de looks demandée). */
export const OBJET_AJOUTE = depuis<ObjetAjoute>("POST /api/lots/{id}/objets");
/** Un objet sans nom : refusé sous son champ. */
export const REFUS_AJOUT = depuis<{
  erreur: string;
  champs: Record<string, string>;
}>("POST /api/lots/{id}/objets#422");
export const PROPOSITION_LANCEE = depuis<{ tache_id: number }>(
  "POST /api/lots/{id}/proposition",
);
export const DEMANDE = depuis<DemandeClaudeCode>(
  "GET /api/lots/{id}/objets/{oid}/demande",
);
export const DEMANDE_ECRITE = depuis<DemandeClaudeCode>(
  "POST /api/lots/{id}/objets/{oid}/demande",
);
export const ESTIMATION_APPLIQUER = depuis<EstimationAppliquerStyle>(
  "GET /api/lots/{id}/appliquer-style",
);
/* Les Références du même lot : en préparation (le worker n'est pas passé), puis les images simulées arrivées ; un
   choix, une consigne réécrite, « 4 autres » (et le même renvoyé pendant la préparation), une image donnée, le
   lancement. */
export const REFERENCES_EN_PREPARATION = depuis<References>(
  "GET /api/lots/{id}/references#preparation",
);
export const REFERENCES = depuis<References>("GET /api/lots/{id}/references");
export const REFERENCES_CHOIX = depuis<References>(
  "GET /api/lots/{id}/references#choix",
);
export const OBJET_REFERENCE_CHOISIE = depuis<ObjetReferences>(
  "PUT /api/lots/{id}/objets/{oid}/reference",
);
export const OBJET_CONSIGNE = depuis<ObjetReferences>(
  "PUT /api/lots/{id}/objets/{oid}/consigne",
);
export const QUATRE_AUTRES = depuis<{
  tache_id: number;
  objet: ObjetReferences;
}>("POST /api/lots/{id}/objets/{oid}/propositions");
/** « 4 autres » renvoyé pendant la préparation (deux onglets) : la même série, rien de plus à payer. */
export const QUATRE_AUTRES_ENCORE = depuis<{
  tache_id: number;
  objet: ObjetReferences;
}>("POST /api/lots/{id}/objets/{oid}/propositions#encore");
export const OBJET_IMAGE_DONNEE = depuis<ObjetReferences>(
  "POST /api/lots/{id}/objets/{oid}/image",
);
export const LOT_ENTETE_REFERENCES = depuis<EnTeteLot>(
  "GET /api/lots/{id}#references",
);
export const LANCEMENT = depuis<Lancement>("POST /api/lots/{id}/lancer");
export const GENERATION = depuis<Generation>("GET /api/lots/{id}/generation");
export const JOURNAL = depuis<JournalTache>("GET /api/taches/{id}/journal");
/** Le worker arrêté alors que des travaux attendent : « L'app ne fabrique plus », avec « Relancer ». Le menu le dit
 *  aussi, en bandeau de l'accueil ; « Relancer » enregistre la demande et répond l'état du worker. */
export const WORKER_ARRETE = depuis<EtatWorker>("GET /api/worker");
export const TACHES_RECENTES = depuis<TachesRecentes>("GET /api/worker/taches");
export const MENU_NE_FABRIQUE_PLUS = depuis<Menu>(
  "GET /api/menu#ne_fabrique_plus",
);
export const RELANCE_DEMANDEE = depuis<{ worker: EtatWorker }>(
  "POST /api/worker/relancer",
);

/** Le projet du lancement, sur une machine sans Blender : ses deux objets en échec à la Fabrication (l'annonce au
 *  pluriel), puis l'un retiré du projet (la question d'abord, « Retiré » ensuite) ;
 *  le projet dans Projets et dans « À toi de jouer », son en-tête, sa Validation ; l'objet remis, l'autre refait
 *  (« Refaire · gratuit ») : la tâche de la fabrication remplacée ne se relance plus. */
export const GENERATION_ECHECS = depuis<Generation>(
  "GET /api/lots/{id}/generation#echecs",
);
export const REFUS_RETRAIT = depuis<{ erreur: string; detail: unknown }>(
  "POST /api/lots/{id}/objets/{oid}/retirer#409",
);
export const OBJET_RETIRE = depuis<ObjetLot>(
  "POST /api/lots/{id}/objets/{oid}/retirer",
);
export const GENERATION_ECHEC = depuis<Generation>(
  "GET /api/lots/{id}/generation#echec",
);
export const LOT_ENTETE_ECHEC = depuis<EnTeteLot>("GET /api/lots/{id}#echec");
export const LOTS_ECHEC = depuis<Lots>("GET /api/lots#echec");
export const LOTS_A_TOI = depuis<Lots>("GET /api/lots#a_toi");
export const VALIDATION_ECHEC = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#echec",
);
export const OBJET_REMIS = depuis<ObjetLot>(
  "POST /api/lots/{id}/objets/{oid}/remettre",
);
export const FABRICATION_RELANCEE = depuis<{ taches: number[] }>(
  "POST /api/lots/{id}/fabriquer",
);
export const GENERATION_REFAIT = depuis<Generation>(
  "GET /api/lots/{id}/generation#refait",
);
export const REFUS_RELANCE = depuis<{ erreur: string; detail: unknown }>(
  "POST /api/taches/{id}/relancer#409",
);

/** La Validation d'un projet : un objet net et un objet « à regarder », mesurés sur un vrai fichier 3D. */
export const VALIDATION = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation",
);
export const VALIDATION_TERMINEE = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#termine",
);
/** La Validation d'un projet resté à l'étape Objets, ouverte par une adresse : rien n'a été fabriqué. */
export const LOT_ENTETE_OBJETS_A_LA_VALIDATION = depuis<EnTeteLot>(
  "GET /api/lots/{id}#objets_a_la_validation",
);
export const VALIDATION_RIEN_DE_FABRIQUE = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#objets",
);
export const OBJET_GARDE = depuis<ObjetValidation>(
  "POST /api/lots/{id}/objets/{oid}/decision#garder",
);
export const OBJET_JETE = depuis<ObjetValidation>(
  "POST /api/lots/{id}/objets/{oid}/decision#jeter",
);
export const LOT_ENTETE_VALIDATION = depuis<EnTeteLot>(
  "GET /api/lots/{id}#validation",
);
export const LOT_ENTETE_ESSAI = depuis<EnTeteLot>("GET /api/lots/{id}#essai");
export const ESSAI = depuis<EssaiVue>("GET /api/lots/{id}/essai");
export const ESSAI_ACCEPTE = depuis<EssaiVue>(
  "POST /api/lots/{id}/essai/accepter",
);
/** L'Essai pendant qu'un objet reste à valider : l'objet gardé, et le compte de la Validation. */
export const ESSAI_PAS_PRET = depuis<EssaiVue>(
  "GET /api/lots/{id}/essai#pas_pret",
);

/** Le même projet, terminé : sa Validation (« Revenir dessus » se confirme), l'avis de l'IA demandé sur l'objet
 *  gardé (en cours, puis prêt, simulé), puis en échec sur l'objet jeté ; enfin tout jeté (« Aucun objet gardé »),
 *  et le projet archivé. */
export const VALIDATION_JEU = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#jeu",
);
export const AVIS_DEMANDE = depuis<{ tache_id: number }>(
  "POST /api/lots/{id}/objets/{oid}/avis",
);
export const VALIDATION_AVIS_EN_COURS = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#avis_en_cours",
);
export const VALIDATION_AVIS = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#avis",
);
export const VALIDATION_AVIS_ECHEC = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#avis_echec",
);
export const VALIDATION_AUCUN_GARDE = depuis<ValidationVue>(
  "GET /api/lots/{id}/validation#aucun_garde",
);
export const LOTS_AUCUN_GARDE = depuis<Lots>("GET /api/lots#aucun_garde");
export const LOT_ARCHIVE = depuis<LotResume>("POST /api/lots/{id}/archiver");
export const LOTS_ARCHIVES = depuis<Lots>("GET /api/lots#archives");

/** Le Jeu du même projet : le pack en préparation (« Récupérer pour mon jeu »), prêt après un passage du worker ;
 *  « Unity » choisi puis en échec (pas de Blender sur la machine du contrat) ; revenu au pack prêt et téléchargé. */
export const JEU_PREPARATION = depuis<JeuVue>(
  "GET /api/lots/{id}/jeu#preparation",
);
export const JEU = depuis<JeuVue>("GET /api/lots/{id}/jeu");
export const LOT_ENTETE_JEU = depuis<EnTeteLot>("GET /api/lots/{id}#jeu");
export const LOGICIEL_CHOISI = depuis<{ tache_id: number }>(
  "POST /api/lots/{id}/jeu/logiciel",
);
export const JEU_ECHEC = depuis<JeuVue>("GET /api/lots/{id}/jeu#echec");
export const PACK_RELANCE = depuis<{ tache_id: number }>(
  "POST /api/lots/{id}/jeu/preparer",
);
export const JEU_LOGICIEL_PRET = depuis<JeuVue>(
  "POST /api/lots/{id}/jeu/logiciel#pret",
);
export const JEU_TERMINE = depuis<JeuVue>("GET /api/lots/{id}/jeu#termine");
export const LOT_ENTETE_TERMINE = depuis<EnTeteLot>(
  "GET /api/lots/{id}#termine",
);
export const LOTS_TERMINE = depuis<Lots>("GET /api/lots#termine");
