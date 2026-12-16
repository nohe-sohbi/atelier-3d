/* Types du contrat API (voir api/). Codés exactement contre le contrat ; pas de champ inventé. */

export interface Sante {
  statut: string;
  version: string;
}

export interface MenuBadges {
  lots: number;
  bibliotheque: number;
  generateurs: number;
}

export interface MenuCollection {
  id: number | string;
  nom: string;
  couleur: string;
  nombre: number;
}

export interface MenuCredits {
  utilises: number;
  total: number;
  restants: number;
  /** Mode de l'adaptateur qui a donné ce solde : « simule » doit se voir à l'écran. */
  mode: "simule" | "reel";
  /** Le compteur, en toutes lettres, donné par le serveur : « 988 crédits (simulé) », « 988 crédits » en réel. */
  texte: string;
  renouvellement: string | null;
}

/** Ce que l'app dit d'elle-même en tête de l'accueil : « Blender est introuvable : rien ne peut être fabriqué »
 *  (avec « Régler »), « L'app ne fabrique plus » (avec « Relancer ») ; sur l'ordinateur, « Un appareil demande
 *  l'accès : 192.168.1.42 · Safari sur iPhone » (avec « Accepter » et « Refuser »), d'id `demande_acces_<n>`. */
export interface Bandeau {
  id: string;
  texte: string;
  actions: ActionApi[];
}

export interface Menu {
  badges: MenuBadges;
  collections: MenuCollection[];
  /** null quand le solde Meshy n'a pas pu être lu : on le dit, on n'invente rien. */
  credits: MenuCredits | null;
  bandeaux: Bandeau[];
  /** L'app travaille (un travail tourne ou attend son tour) : le compteur de crédits se relit plus souvent. */
  travail_en_cours: boolean;
}

export interface Notification {
  id: number | string;
  date: string;
  type: string;
  niveau: string;
  titre: string;
  texte: string;
  lien: string | null;
  lu: boolean;
}

/** Réponse de GET /api/notifications. */
export interface Notifications {
  notifications: Notification[];
  non_lues: number;
}

export interface ResultatRecherche {
  type: string;
  id: number | string;
  titre: string;
  lien: string;
}

export interface Recherche {
  resultats: ResultatRecherche[];
}

export type ModeService = "simule" | "reel";
export type ModeleClaude = "claude-sonnet-5-5" | "claude-haiku-5-5";
/** Le jour du mois où les crédits de Meshy reviennent, du 1er au 28. */
export type RenouvellementJour = number;
export type AlertePct = 80 | 90 | 0;

export interface ServiceMeshy {
  mode: ModeService;
  cle_api_definie: boolean;
  cle_api_apercu: string;
  credits_mensuels: number;
  /** « Plafond Meshy » : de 0 aux crédits mensuels ; d'office, les crédits mensuels. */
  plafond_mensuel_credits: number;
  renouvellement_jour: RenouvellementJour;
  alerte_pct: AlertePct;
}

export interface ServiceClaude {
  mode: ModeService;
  cle_api_definie: boolean;
  cle_api_apercu: string;
  modele: ModeleClaude;
  plafond_mensuel_usd: number;
}

export interface ServiceComfyui {
  mode: ModeService;
  url: string;
}

export interface ServiceItchio {
  mode: ModeService;
  cle_api_definie: boolean;
  cle_api_apercu: string;
  compte: string;
  canal: string;
}

export interface ReglagesServices {
  meshy: ServiceMeshy;
  claude: ServiceClaude;
  comfyui: ServiceComfyui;
  itchio: ServiceItchio;
}

export interface ReglagesOutils {
  blender: { chemin: string };
  gltf_validator: { chemin: string };
  butler: { chemin: string };
}

export interface ReglagesBibliotheque {
  dossier: string;
  purge_rejets_jours: number;
}

export interface ReglagesFiles {
  gpu: number;
  meshy: number;
  blender: number;
  relances_max: number;
}

export interface ReglagesNotifications {
  app: boolean;
  bureau: boolean;
}

export interface MeshySolde {
  restants: number;
  total: number;
  utilises: number;
  /** Mode de l'adaptateur qui a donné ce solde : « simule » doit se voir à l'écran. */
  mode: "simule" | "reel";
  /** Le solde, en toutes lettres : « 988 crédits (simulé) », « 988 crédits » en réel. */
  texte: string;
}

/** Le dernier test de la valeur enregistrée d'un outil ou d'un service, gardé par le serveur : son mot (`etat` :
 *  « Trouvé », « Introuvable », « Connecté », « Erreur », ou « Non testé »), le même avec sa date (`texte` :
 *  « Trouvé · testé à 9 h 12 »), et s'il a réussi (`ok` : null quand rien n'a été éprouvé). */
export interface DernierTest {
  etat: string;
  texte: string;
  ok: boolean | null;
  message: string;
  teste_le: string | null;
}

/** La carte d'un outil : sa présence (sans le lancer), le dernier test de son chemin enregistré, et ses boutons
 *  (« Utiliser », « Relancer les 2 travaux en échec »). `verrou` : lue d'un appareil du réseau, la carte ne se change
 *  ni ne se teste, et dit pourquoi (« Le chemin d'un outil se change sur l'ordinateur où tourne l'app ») ; null sur
 *  l'ordinateur. */
export interface CarteOutil {
  present: boolean;
  test: DernierTest;
  actions: ActionApi[];
  verrou: string | null;
}

/** Blender introuvable à son chemin enregistré, mais trouvé ailleurs sur la machine : `suggestion`. */
export interface PresenceOutils {
  blender: CarteOutil & { suggestion: string | null };
  gltf_validator: CarteOutil;
  butler: CarteOutil;
  git_lfs: CarteOutil;
}

export type ServiceEnLigne = "meshy" | "claude" | "comfyui" | "itchio";

export interface ReglagesEtat {
  meshy_solde: MeshySolde | null;
  /** Dépense réelle de l'API Claude ce mois (les appels simulés sont comptés à part, gratuits). */
  claude_depense_mois: DepenseClaude;
  outils: PresenceOutils;
  /** Un service n'est testé qu'au clic : son dernier test, s'il a porté sur ses réglages enregistrés. */
  services: Record<ServiceEnLigne, { test: DernierTest }>;
  /** Ce qu'un réglage coûte, dit sous son champ (chemin pointé : « files.relances_max »), au tarif de l'adaptateur. */
  notes: Record<string, string>;
  /** Ce que l'écran demande avant de passer un service en « Réel », d'après les tarifs de son adaptateur réel. */
  reel: Record<"meshy" | "claude", string>;
  /** Les appareils du réseau que l'ordinateur a acceptés. */
  appareils: CarteAppareils;
}

/** Un appareil du réseau accepté : ce qui le reconnaît (« 192.168.1.42 · Safari sur iPhone ») et, sur l'ordinateur
 *  seulement, « Retirer ». */
export interface AppareilAccepte {
  id: number;
  etat: "accepte";
  texte: string;
  accepte_le: string | null;
  actions: ActionApi[];
}

/** La carte « Appareils de ton réseau » de Réglages : « Ouverte aux appareils de ton réseau » et les appareils
 *  acceptés, ou « Seul cet ordinateur se sert de l'app » ; `note` dit comment en accepter un (sur l'ordinateur), ou
 *  que seul l'ordinateur le fait (lue d'un appareil). */
export interface CarteAppareils {
  texte: string;
  note: string;
  appareils: AppareilAccepte[];
}

/** D'où l'écran est ouvert (GET /api/appareils/moi) : l'ordinateur où tourne l'app, un appareil accepté, ou un
 *  appareil qui attend l'accord de l'ordinateur, ou qu'il a refusé. */
export interface AccesAppareil {
  acces: "ordinateur" | "accepte" | "en_attente" | "refuse";
  texte: string | null;
  aide: string | null;
  adresse: string | null;
}

export interface Reglages {
  services: ReglagesServices;
  outils: ReglagesOutils;
  bibliotheque: ReglagesBibliotheque;
  files: ReglagesFiles;
  notifications: ReglagesNotifications;
  /** Ce que la page a lu : chaque réglage par son chemin pointé (« services.meshy.alerte_pct »), une clé d'API par son
   *  empreinte (« services.meshy.cle_api »). « Enregistrer » le renvoie pour les réglages changés. */
  lu: Record<string, unknown>;
  etat: ReglagesEtat;
}

/** Clé API envoyée au PUT : string non vide = remplace ; absent = inchangée ; null = effacée. */
export type CleApiEnvoyee = { cle_api?: string | null };

/** « Enregistrer » : les seuls réglages changés sur la page, et ce qu'elle avait lu pour chacun (`lu`, par chemin
 *  pointé). L'app écrit ceux qui n'ont pas bougé depuis ; un réglage changé des deux côtés est refusé (409) sous son
 *  champ, avec l'heure et la valeur de l'autre changement. */
export interface ReglagesEnvoyes {
  services?: {
    meshy?: Partial<ServiceMeshy> & CleApiEnvoyee;
    claude?: Partial<ServiceClaude> & CleApiEnvoyee;
    comfyui?: Partial<ServiceComfyui>;
    itchio?: Partial<ServiceItchio> & CleApiEnvoyee;
  };
  outils?: Partial<ReglagesOutils>;
  bibliotheque?: Partial<ReglagesBibliotheque>;
  files?: Partial<ReglagesFiles>;
  notifications?: Partial<ReglagesNotifications>;
  lu?: Record<string, unknown>;
}

export type ServiceTestable =
  | "meshy"
  | "claude"
  | "comfyui"
  | "itchio"
  | "blender"
  | "gltf_validator"
  | "butler"
  | "git_lfs";

/** La réponse de « Tester » : ce qui était tapé dans la carte a été essayé, sans être enregistré. `etat` : le mot
 *  du résultat (« Trouvé », « Introuvable », « Connecté », « Erreur » ; pour un chemin tapé et pas enregistré,
 *  « Trouvé à cet endroit » ou « Introuvable à cet endroit »). `enregistre` : ce qui a été testé est la valeur
 *  enregistrée ; son test est alors gardé, daté (`test`). Sinon rien n'est gardé, et rien n'est vert. */
export interface ResultatTest {
  ok: boolean | null;
  etat: string;
  message: string;
  details: Record<string, unknown>;
  enregistre: boolean;
  test?: DernierTest;
}

/* ---------- Styles (étape 2) ---------- */

export interface Couleur {
  nom: string;
  hex: string;
}

export interface StyleResume {
  id: number;
  /** L'identifiant du style (son dossier, ses liens ?style=) : il ne s'affiche pas. */
  code: string;
  nom: string;
  version: number;
  /** Son nom à l'écran, avec sa version comptée à partir de 1 : « Rome antique stylisée · v1 ». */
  libelle: string;
  etat: "brouillon" | "valide";
  direction: "stylise" | "semi_realiste";
  description: string;
  palette: Couleur[];
  /** Images de la planche : une par objet à dessiner, 6 au plus. */
  images_planche: number;
  usage: { lots: number; assets: number };
  cree_le: string;
  valide_le: string | null;
  /** Présent quand le fichier style.yaml ne se lit plus. */
  erreur?: string;
}

export interface Styles {
  styles: StyleResume[];
}

export interface MateriauStyle {
  nom: string;
  base: string;
  hex: string;
  roughness: number;
  metallic: number;
  /** null : aucun asset ne note encore ses matériaux (bibliothèque, étape 9). */
  usage_assets: number | null;
}

export interface BudgetStyle {
  cle: string;
  libelle: string;
  tris: number | null;
  textures_px: number | null;
}

export interface ImagePlanche {
  id: number;
  fichier: string;
  objet: string;
  gardee: boolean;
  simule: boolean;
  credits: number;
  cree_le: string;
  url: string;
}

export interface VersionStyle {
  id: number;
  code: string;
  version: number;
  libelle: string;
  note: string;
  date: string;
  etat: string;
}

export interface StyleDetail extends StyleResume {
  theme: string;
  note_version: string;
  parent_id: number | null;
  racine_id: number;
  materiaux: MateriauStyle[];
  budgets: BudgetStyle[];
  texel_density: number;
  unite: string;
  tolerances: Record<string, number>;
  dimensions_m: Record<string, number[]>;
  objets_planche: string[];
  prompts_reference: Record<string, string>;
  planche: ImagePlanche[];
  /** La planche qui se dessine (« Planche en cours · 3 images sur 6 ») : aucun bouton ne la repaie. */
  planche_en_cours: {
    tache_id: number;
    recues: number;
    demandees: number;
    texte: string;
  } | null;
  /** La planche arrêtée (une image que Meshy a ratée) : son motif, et « Réessayer · 3 crédits », qui relance son
   *  travail (`tache_id`) en reprenant les images reçues, et porte son prix (`corps`). */
  planche_en_echec: PlancheEnEchec | null;
  credits_planche: number;
  inspirations: string[];
  versions: VersionStyle[];
  lots: { id: number; nom: string }[];
  peut_modifier: boolean;
}

/** Corps de POST /api/styles. */
export interface StyleEnvoye {
  nom: string;
  code?: string;
  description: string;
  direction?: "stylise" | "semi_realiste";
  palette: Record<string, string>;
  budgets_depuis: number | null;
  budgets?: Record<string, number>;
  texel_density?: number;
  dimensions_m?: Record<string, number[]>;
}

/** Corps de PUT /api/styles/{id} (tous facultatifs). */
export interface StyleModifie {
  nom?: string;
  description?: string;
  palette?: Record<string, string>;
  budgets_tris?: Record<string, number>;
  texel_density_px_per_m?: number;
}

export interface PlancheEnEchec {
  tache_id: number;
  message: string;
  relancer: string;
  corps: { prix: number };
  /** « Réessayer » ferait passer le plafond Meshy : il le dit et ne se clique pas. */
  desactive?: boolean;
}

/** GET /api/styles/estimation-planche : le tarif de l'adaptateur Meshy, seul chiffre affiché. */
export interface EstimationPlanche {
  credits_par_image: number;
  images_max: number;
  simule: boolean;
  /** Ce que le plafond Meshy laisse à dépenser dans la période (le plafond moins ce qui est engagé) : négatif quand la
   *  dépense le dépasse déjà, jamais ramené à 0. Une planche plus chère le dit et ne se demande pas. */
  plafond_restant: number;
}

export interface TacheLancee {
  tache_id: number;
  credits_estimes: number;
}

/* ---------- Tâches ---------- */

export type EtatTache =
  | "en_attente"
  | "en_cours"
  | "terminee"
  | "echouee"
  | "annulee";

export interface Tache {
  id: number;
  type: string;
  file: string;
  etat: EtatTache;
  erreur: string | null;
  tentatives: number;
  max_tentatives: number;
  resultat: { progression?: { pct: number; texte: string } } | null;
}

/* ---------- Lots et Brief ---------- */

export type GroupeLots =
  | "tous"
  | "en_cours"
  | "termines"
  | "brouillons"
  | "archives"
  /** « À toi de jouer » : les projets qui attendent un geste (un objet en échec, à valider, un look à choisir, un
   *  pack à télécharger). L'accueil et la pastille du menu comptent comme lui. */
  | "a_toi";
export type TonLot = "accent" | "run" | "warn" | "good" | "idle" | "echec";
export type CleEtapeLot =
  | "brief"
  | "references"
  | "generation"
  | "revue"
  | "essai"
  | "jeu";
export type Voie =
  | "code"
  | "ia"
  | "mixte"
  | "cc0"
  | "a_creer"
  | "reutilise"
  | "hors_perimetre";

export interface StyleDuLot {
  id: number;
  code: string;
  nom: string;
  version: number;
  /** « Rome antique stylisée · v1 » : le code ne s'affiche pas. */
  libelle: string;
  racine_id: number;
}

export interface CompteursLot {
  total: number;
  fabriques: number;
  reutilises: number;
  hors_perimetre: number;
  a_creer: number;
  references_a_choisir: number;
  en_generation: number;
  /** Les objets dont la dernière fabrication a échoué, sans travail en cours : jamais comptés « en génération ». */
  en_echec: number;
  prets_revue: number;
  gardes: number;
  rejetes: number;
  finis: number;
}

/** Une action proposée par l'API : un lien (`vers`, un écran de l'app ou une adresse /api/… à télécharger), ou une
 *  requête à envoyer (`post`, une adresse /api/…, avec son `corps` s'il y en a un), après quoi l'écran se relit, ou
 *  s'ouvre sur `puis`. `confirmation` : la question à poser d'abord ; la requête part alors avec `confirme: true`. */
export interface ActionApi {
  texte: string;
  vers?: string;
  post?: string;
  corps?: Record<string, unknown>;
  confirmation?: string;
  puis?: string;
  /** Sous le bouton : ce que l'app peut commander seule après le clic, et son prix (« Relancer les 2 travaux en
   *  échec », dans Réglages). */
  ensuite?: string | null;
  /** Le clic ferait passer le plafond Meshy : le texte le dit (« · dépasse ton plafond Meshy de 10 »), et le bouton
   *  ne se clique pas. */
  desactive?: boolean;
}

/** Où en est un lot : étape 1 à 6, 7 = terminé ; statut, ton et lien calculés par l'API. Le lien mène à l'écran où
 *  reprendre, ou, pour un projet terminé, au .zip de son pack (une adresse /api/…, à télécharger). `actions` : ce que
 *  la ligne propose (« Revenir dessus » et « Archiver ce projet » quand aucun objet n'est gardé, « Désarchiver »
 *  pour un projet archivé). */
export interface SituationLot {
  etape: number;
  libelle_etape: string;
  statut: string;
  ton: TonLot;
  detail: string;
  lien: string;
  action: string;
  actions: ActionApi[];
  /** Le projet attend un geste : il est dans « À toi de jouer ». */
  a_toi: boolean;
  compteurs: CompteursLot;
}

export interface LotResume extends SituationLot {
  id: number;
  nom: string;
  theme: string;
  nb_objets: number;
  style: StyleDuLot | null;
  etat: string;
  cree_le: string;
  maj_le: string;
}

export interface Lots {
  compteurs: Record<GroupeLots, number>;
  lots: LotResume[];
}

export interface EtapeLot {
  cle: CleEtapeLot;
  libelle: string;
  numero: number;
  lien: string;
  atteinte: boolean;
  faite: boolean;
}

/** GET /api/lots/{id}?etape= : l'en-tête des écrans de lot. */
export interface EnTeteLot extends SituationLot {
  id: number;
  nom: string;
  theme: string;
  besoin: string;
  style: StyleDuLot | null;
  style_plus_recent: {
    id: number;
    code: string;
    nom: string;
    version: number;
    libelle: string;
  } | null;
  etat: string;
  cree_le: string;
  maj_le: string;
  duplique_de_id: number | null;
  credits_prevus: number;
  proposition_tache_id: number | null;
  nom_propose: string | null;
  /** La liste validée, sa demande, son style et sa liste ne changent plus. */
  liste_validee: boolean;
  etape_courante: number;
  etapes: EtapeLot[];
  ligne_etat: string;
}

export interface PieceObjet {
  id: number;
  ordre: number;
  nom: string;
  nature: string;
  type_objet: string;
  voie: Voie;
  generateur: string | null;
  etape: string;
}

export interface ObjetLot {
  id: number;
  lot_id: number;
  nom: string;
  type_objet: string;
  description: string;
  categorie: string;
  nature: string;
  voie: Voie;
  raison_voie: string;
  /** La façon de fabriquer l'objet, avec son prix : « Par IA · 42 crédits », « Par script · gratuit » ; null pour une
   *  voie qui n'est pas une façon de fabriquer (à créer, réutilisé, hors périmètre). */
  voie_texte: string | null;
  /** Tant qu'il n'est pas parti à la Fabrication : les autres façons qu'il peut prendre. À l'étape Objets, la façon
   *  et son prix (« Par IA · 42 crédits »), rien ne se paie au clic ; au Look, ce que le clic commande (« Passer par
   *  IA · 12 crédits »), avec le prix qu'il porte (`corps`). Vide pour un objet lancé. */
  facons: FaconDeLaLigne[];
  /** Le bouton qui enregistre sa taille tant qu'il n'est pas parti à la Fabrication (« Changer la taille », au Look
   *  « Changer la taille · 12 crédits » pour un objet fait par IA, dont les images se redessinent) ; null ensuite. */
  changer_taille: {
    texte: string;
    prix?: number;
    corps: { prix?: number };
    aide?: string;
    desactive?: boolean;
    /** Au Look, les tailles où une série de sa façon l'attend déjà : revenir à l'une d'elles ne paie rien. La fenêtre
     *  prend le bouton de la taille tapée (« Changer la taille · gratuit », « Ses 4 images à cette taille, déjà
     *  payées, reviennent. »), et le clic porte son prix. */
    tailles_retrouvees?: TailleRetrouvee[];
  } | null;
  /** Un objet retiré d'un projet dont l'essai est accepté : la question à poser avant de le recocher (« L'essai
   *  accepté sera à refaire. ») ; null quand il se recoche sans question. */
  confirmation_remise: string | null;
  /** La question à poser avant de le décocher : un objet lancé sort du projet, et elle dit ce qui est perdu
   *  (« Retirer « … » du projet ? 42 crédits dépensés pour lui ne reviennent pas ; tu peux le remettre sans rien
   *  payer. »), et, dans un projet dont l'essai est accepté, « L'essai accepté sera à refaire. » ; null quand il se
   *  décoche sans question. */
  confirmation_retrait: string | null;
  voie_forcee: boolean;
  retire: boolean;
  etape: string;
  /** Décrit par l'utilisateur (« + Ajouter un objet »), pas proposé par Claude : « Reproposer la liste » le garde. */
  ajoute_a_la_main: boolean;
  /** La marque de sa ligne : « Ajouté à la main » ; null pour un objet de la liste de Claude. */
  marque: string | null;
  /** Sa dernière fabrication a échoué et aucun travail ne tourne pour lui. */
  en_echec: boolean;
  dimensions: {
    largeur: number;
    profondeur: number;
    hauteur: number;
    source: string;
    /** D'où vient sa taille, en mots de l'écran : « du style », « proposée par Claude », « à la main ». */
    origine: string | null;
  } | null;
  generateur: string | null;
  pieces: PieceObjet[];
}

export interface ResumeBrief {
  retenus: number;
  a_fabriquer: number;
  cc0: number;
  reutilises: number;
  hors_perimetre: number;
  a_creer: number;
  credits_estimes: number;
  credits_par_objet_ia: number;
}

/** Une façon que la ligne d'un objet propose : à l'étape Objets, la façon et son prix ; au Look, ce que le clic
 *  commande (sa série nouvelle de looks), avec son prix (`corps.prix`) et ce qui suit (`aide`). */
/** Une taille où une série de la façon de l'objet l'attend déjà, et le bouton de la fenêtre pour y revenir. */
export interface TailleRetrouvee {
  taille: { largeur: number; profondeur: number; hauteur: number };
  texte: string;
  prix: number;
  corps: { prix: number };
  aide: string;
  desactive: boolean;
}

export interface FaconDeLaLigne {
  texte: string;
  voie: "ia" | "code";
  prix?: number;
  corps?: { voie: "ia" | "code"; prix: number };
  aide?: string;
  desactive?: boolean;
}

/** Le bouton de la fenêtre « + Ajouter un objet » pour une façon : « Ajouter » avant la validation de la liste (rien
 *  ne se paie), ensuite « Ajouter · 12 crédits » par IA, « Ajouter · gratuit » par script ; son clic porte `corps.prix`,
 *  refusé s'il a changé. */
export interface BoutonAjout {
  texte: string;
  prix: number;
  corps: { prix: number };
  /** Le clic ferait passer le plafond Meshy : le texte le dit, et le bouton ne se clique pas. */
  desactive: boolean;
}

/** « + Ajouter un objet », tel que l'API le donne à l'étape Objets. */
export interface AjoutObjet {
  texte: string;
  /** Le bouton de la fenêtre, selon la façon que prendra l'objet au nom tapé (POST …/estimation-ajout). */
  boutons: { ia: BoutonAjout; code: BoutonAjout };
  /** Dans un projet dont l'essai est accepté : la question à poser avant d'ajouter. */
  confirmation: string | null;
  /** Ce que fait l'ajout une fois la liste validée ; null avant. */
  aide: string | null;
}

/** POST /api/lots/{id}/estimation-ajout : la façon que prendra l'objet au nom tapé, avec son prix ; null sans nom. */
export interface EstimationAjout {
  voie: "ia" | "code" | null;
  voie_texte: string | null;
}

/** POST /api/lots/{id}/objets : l'étape Objets relue, et l'objet ajouté (sa série de looks, une fois la liste
 *  validée). */
export interface ObjetAjoute extends ObjetsLot {
  ajoute: { objet_id: number; tache_id: number | null };
}

/** GET /api/lots/{id}/objets (et la réponse de PATCH …/objets/{oid}). */
export interface ObjetsLot {
  lot_id: number;
  objets: ObjetLot[];
  resume: ResumeBrief;
  /** La liste demandée à Claude. `texte` : « Claude écrit ta liste… » tant qu'il n'a pas répondu. */
  proposition: {
    id: number;
    etat: EtatTache;
    erreur: string | null;
    texte: string | null;
  } | null;
  simule: boolean;
  /** Le bouton de l'étape, donné par l'API : « Choisir les looks · 24 crédits » (son clic porte `corps.prix`, refusé
   *  s'il a changé), ou « Looks déjà demandés · Les voir » une fois tout demandé (`vers`). */
  looks: {
    texte: string;
    prix?: number;
    corps?: { prix: number };
    vers?: string;
    /** Le clic ferait passer le plafond Meshy : le texte le dit, et le bouton ne se clique pas. */
    desactive?: boolean;
  };
  /** Le bouton de la demande de liste, avec son prix : « Proposer la liste · simulé, gratuit », en réel « Proposer la
   *  liste · 0,12 $ au plus » (« Reproposer la liste » quand une liste est là). */
  proposer: string;
  /** « + Ajouter un objet » : le bouton de sa fenêtre, par façon, avec son prix. */
  ajout: AjoutObjet;
  /** Une liste reproposée qui ferait perdre un choix attend la réponse : ce qui se perdrait (« 1 choix sera perdu :
   *  « Objet simulé 6 » décoché »), avec « Reproposer » et « Annuler » (ce qu'ils envoient). null sinon. */
  reproposition: {
    texte: string;
    actions: Array<{
      texte: string;
      post: string;
      corps: { proposition: number | null };
    }>;
  } | null;
}

/** POST /api/lots/estimation-proposition : Créer dit le prix de sa demande avant le clic, par la règle de
 *  « Proposer la liste » (« Proposer les objets · simulé, gratuit », en réel « · 0,12 $ au plus »). */
export interface EstimationProposition {
  proposer: string;
  /** « Réessayer » après un envoi raté : la même demande, au même prix. */
  reessayer: string;
}

/** GET/POST /api/lots/{id}/objets/{oid}/demande : la fenêtre « Demande pour Claude Code ». */
export interface DemandeClaudeCode {
  lot_id: number;
  objet_id: number;
  objet: string;
  type_objet: string;
  chemin_md: string;
  script_attendu: string;
  markdown: string;
  texte_a_coller: string;
  etat: "a_ecrire" | "ecrite" | "script_detecte";
  libelle_etat: string;
  ecrite_le: string | null;
  script_detecte_le: string | null;
  tests: { disponibles: boolean; raison: string };
  voie_objet: Voie;
}

/** GET /api/lots/{id}/appliquer-style?style_id= : l'estimation de « Appliquer la vN ». */
export interface EstimationAppliquerStyle {
  objets_code: string[];
  objets_ia: string[];
  credits: number;
  lancement_possible: boolean;
  raison: string;
}

/* ---------- File de tâches, coûts, Génération ---------- */

export interface DepenseClaude {
  usd: number;
  appels: number;
  briefs: number;
  avis: number;
  appels_simules: number;
  /** Appels réels dont le modèle n'a pas de tarif connu : comptés, mais pas chiffrés. */
  sans_tarif: number;
}

export interface EtatWorker {
  actif: boolean;
  battu_le: string | null;
  demarre_le: string | null;
  arrete_le: string | null;
  en_cours: number;
  en_attente: number;
  /** « L'app ne fabrique plus » quand des travaux attendent et que rien ne les prend, avec « Relancer » dans
   *  `actions` ; null dès qu'elle refabrique ou que rien n'attend. */
  texte: string | null;
  actions: ActionApi[];
}

export interface TacheVue {
  id: number;
  type: string;
  libelle: string;
  file: string;
  libelle_file: string;
  etat: EtatTache;
  tentatives: number;
  max_tentatives: number;
  erreur: string | null;
  progression: { pct: number; texte: string } | null;
  cree_le: string;
  debute_le: string | null;
  fini_le: string | null;
  reprise_le: string | null;
  lot_id: number | null;
  objet_id: number | null;
  peut_relancer: boolean;
  /** Le bouton « Relancer », donné par l'API : avec son prix quand il commande à Meshy ou à Claude (« Relancer · 3
   *  crédits », « Relancer · simulé, gratuit »), et le prix que son clic porte, refusé s'il a changé ; « Relancer »
   *  tout court sinon. null quand le travail ne se relance pas. */
  relancer: {
    texte: string;
    corps?: { prix: number };
    /** La relance ferait passer le plafond Meshy : le texte le dit, et le bouton ne se clique pas. */
    desactive?: boolean;
  } | null;
  /** Il attend le plafond Meshy : « Plafond Meshy atteint : 50 crédits ce mois · Réglages » ; null sinon. */
  attend_plafond?: string | null;
  peut_annuler: boolean;
  /** Réglages · File de tâches : le lot ou le style de la tâche. */
  contexte?: { libelle: string; lien: string } | null;
}

export interface TachesRecentes {
  worker: EtatWorker;
  taches: TacheVue[];
}

export interface JournalTache {
  tache_id: number;
  evenements: Array<{
    id: number;
    date: string;
    type: string;
    niveau: string;
    titre: string;
    texte: string;
  }>;
}

export interface PuceEtape {
  cle: string;
  libelle: string;
  etat: "fait" | "en_cours" | "a_faire" | "echec";
}

export interface ObjetGeneration {
  id: number;
  nom: string;
  voie: Voie;
  fournisseur: string;
  etapes: PuceEtape[];
  /** « En échec », « Retiré », « Prêt à valider », ou l'étape où il en est, seule : « Meshy », « Script »,
   *  « Import », « Finition », « Contrôles », « Rendus ». */
  statut: string;
  /** Pendant la fabrication : l'heure du serveur où l'objet est entré dans cette étape ; null sinon. */
  depuis: string | null;
  ton: TonLot;
  pct: number;
  en_echec: boolean;
  /** Retiré du projet depuis sa carte en échec : il reste visible, avec « Remettre dans le projet ». */
  retire: boolean;
  /** En échec : ce qui ne va pas · quoi faire. Le texte brut de l'outil reste dans `essai.erreur`. */
  detail: string | null;
  /** Les boutons de la carte, chacun avec son prix : « Refaire · gratuit », « Choisir une autre image · 30 crédits »,
   *  « Retirer du projet »… */
  actions: ActionApi[];
  /** Sous les boutons d'un objet fait par IA en échec : ce que l'app peut commander seule après le clic, et son
   *  prix. Le prix d'un bouton, lui, est celui du clic. */
  ensuite: string | null;
  /** Le dernier essai de fabrication (étape 5), s'il y en a un. */
  essai: {
    id: number;
    numero: number;
    etat: string;
    erreur: string | null;
  } | null;
  vignette: string | null;
  planche: string | null;
  asset_id: string | null;
  peut_fabriquer: boolean;
  /** Pourquoi l'objet ne peut pas être fabriqué maintenant. */
  motif: string | null;
  /** Objet code en échec : il peut repartir d'une autre variante, choisie aux Références. */
  peut_rechoisir: boolean;
}

/** GET /api/lots/{id}/generation */
export interface Generation {
  lot_id: number;
  /** Ce que l'écran dit d'abord quand des objets sont en échec, avec le geste de reprise quand il n'y en a qu'un. */
  annonce: { texte: string; actions: ActionApi[] } | null;
  /** Ce que l'app fait d'un objet qui échoue, avec le réglage des relances et le tarif de Meshy. */
  aide: string;
  tuiles: {
    prets_revue: number;
    fabriques: number;
    en_cours: number;
    en_echec: number;
    relances: number;
    credits_utilises: number;
    credits_simules: boolean;
    credits_prevus: number;
  };
  objets: ObjetGeneration[];
  reutilises: string[];
  taches: TacheVue[];
  generateurs: Array<{
    nom: string;
    detail: string;
    etat: string;
    ton: TonLot;
  }>;
  worker: EtatWorker;
  limites_files: Record<string, number>;
}

/** Une proposition de l'écran Références : image Meshy, variante Blender, ou image donnée par l'utilisateur. */
export interface Proposition {
  id: number;
  genre: "image" | "variante" | "perso";
  serie: number;
  rang: number;
  /** Variante : ce qui la distingue (« Motif foudre · Courbure 0,35 ») ; image donnée : « Ton image ». */
  legende: string;
  url: string;
  simule: boolean;
  choisie: boolean;
}

export interface ObjetReferences {
  id: number;
  nom: string;
  voie: Voie;
  /** « images » : voie IA ou mixte ; « variantes » : voie code. */
  genre: "images" | "variantes";
  etape: string;
  /** Objet mixte : la pièce faite par IA, seule à recevoir des images. */
  piece_ia: string | null;
  /** La phrase envoyée à l'IA (objets IA) ; null pour un objet code. */
  consigne: string | null;
  consigne_modifiee: boolean;
  /** Aux Références et pas encore lancé : on peut encore choisir. */
  peut_changer: boolean;
  choix_id: number | null;
  propositions: Proposition[];
  series: number;
  preparation: {
    tache_id: number;
    etat: EtatTache;
    pct: number | null;
    texte: string | null;
    /** La série attend le plafond Meshy : « Plafond Meshy atteint : 50 crédits ce mois · Réglages ». */
    plafond?: string | null;
  } | null;
  erreur: {
    tache_id: number;
    message: string;
    peut_relancer: boolean;
    /** « Réessayer · 3 crédits » : ce que le clic recommande à Meshy (une image ratée ne l'est jamais sans lui). */
    relancer: string;
    prix: number;
    /** « Réessayer » ferait passer le plafond Meshy : il le dit et ne se clique pas. */
    desactive?: boolean;
  } | null;
}

/** GET /api/lots/{id}/references */
export interface References {
  lot_id: number;
  objets: ObjetReferences[];
  choisies: number;
  a_choisir: number;
  /** Objets encore sans référence : mis de côté au lancement. */
  sans_choix: string[];
  /** Objets qui n'ont pas besoin de référence (import CC0). */
  sans_reference: string[];
  deja_lances: number;
  peut_lancer: boolean;
  /** Le bouton de lancement, donné par l'API : « Lancer la fabrication 3D · 60 crédits » (son clic porte `corps.prix`,
   *  refusé s'il a changé), ou « Fabrication lancée · La suivre » une fois tout lancé (`vers`) ; sous lui, ce que
   *  Blender introuvable change (`note`). */
  lancer: BoutonLancer;
  /** Crédits Meshy d'une série de 4 images. */
  credits_serie: number;
  /** Une série de 4 images de plus ferait passer le plafond Meshy (« dépasse ton plafond Meshy de 6 ») : ses boutons
   *  le disent et ne se cliquent pas ; null sinon. */
  serie_depasse: string | null;
  meshy_simule: boolean;
  /** À côté du prix des images, en simulé : « Rien n'est payé : le compteur simulé baisse comme en réel ». */
  credits_note: string | null;
  style: {
    id: number;
    code: string;
    nom: string;
    /** « Rome antique stylisée · v1 » : le code ne s'affiche pas. */
    libelle: string;
    palette: Array<{ nom: string; hex: string }>;
    materiaux: string[];
    budgets: Array<{ libelle: string; tris: number | null }>;
    texel_density: number;
    unite: string;
  };
}

export interface BoutonLancer {
  texte: string;
  prix?: number | null;
  corps?: { prix: number } | null;
  vers?: string;
  note: string | null;
  /** Sous le bouton : ce que l'app peut commander seule ensuite (« Ensuite, si les contrôles ratent… »), quand il
   *  lance un objet fait par IA ; null sinon. */
  ensuite?: string | null;
  /** Le clic ferait passer le plafond Meshy : le texte le dit, et le bouton ne se clique pas. */
  desactive?: boolean;
}

/** POST /api/lots/{id}/lancer */
export interface Lancement {
  /** Tout était déjà lancé (un second onglet, un écran pas relu) : rien n'est commandé, `message` le dit. */
  deja_lance: boolean;
  message: string | null;
  taches: number[];
  lances: number;
  par_code: number;
  par_ia: number;
  /** Objets lancés d'une façon que l'app ne sait pas fabriquer (des données d'avant) : ils sont en échec, et leur
   *  carte propose de les refaire par IA ou par script. */
  en_attente: number;
  mis_de_cote: string[];
}

/** GET /api/lots/{id}/validation : les objets fabriqués d'un projet, leur verdict et ce qui reste à décider. */
export type EtatObjetValidation =
  | "a_valider"
  | "garde"
  | "jete"
  | "en_fabrication"
  | "en_echec"
  | "look";
export type DecisionObjet =
  | "garder"
  | "jeter"
  | "refaire"
  | "corriger"
  | "annuler";
export type MotifJet =
  | "proportions"
  | "details_flous"
  | "ne_ressemble_pas"
  | "hors_style"
  | "inutile";

export interface RaisonVerdict {
  ok: boolean;
  texte: string;
  /** Les objets gardés dont la raison parle (leurs ids) ; vide quand elle vaut pour l'ensemble. */
  objets: number[];
}
/** Une ligne de l'onglet « Vérifications » : en mots de l'écran, le détail technique à part. */
export interface LigneVerifObjet {
  texte: string;
  ok: boolean;
  detail: string;
}
/** L'onglet « Vérifications » : ses lignes et leur compte (« 12 réussies sur 12 »), que le verdict reprend. */
export interface VerificationsObjet {
  compte: string;
  reussies: number;
  total: number;
  lignes: LigneVerifObjet[];
}
export interface VerdictObjet {
  etat: "ok" | "attention";
  /** Le compte de l'onglet « Vérifications », mot pour mot. */
  compte: string;
  /** Les lignes en défaut de l'onglet, dans son ordre (aucune quand l'objet est prêt à garder). */
  raisons: LigneVerifObjet[];
}
export type EtatAvis = "a_demander" | "en_cours" | "pret" | "echec";
/** L'onglet « Avis de l'IA » d'une fabrication. `bouton` : le texte du bouton avec son prix (« · simulé, gratuit »,
 *  « · 0,05 $ au plus »), null quand l'avis ne peut pas se demander (`erreur` dit pourquoi). */
export interface AvisObjet {
  etat: EtatAvis;
  bouton: string | null;
  simule: boolean;
  va: string[];
  cloche: string[];
  /** « Mieux vaut le garder » ou « Mieux vaut ne pas le garder ». */
  conseil: string | null;
  phrase: string | null;
  /** Ce que l'avis a coûté (« simulé, gratuit », « 0,02 $ »). */
  prix: string | null;
  erreur: string | null;
}
export interface FaitsObjet {
  dimensions_m: [number, number, number] | null;
  tris: { lod0: number | null; lod1: number | null; lod2: number | null };
  credits: number;
  /** Cette dépense a été faite par un service simulé : « 30 crédits (simulé) ». */
  credits_simules: boolean;
  nombre_essais: number;
}
export interface ObjetValidation {
  id: number;
  nom: string;
  voie: Voie;
  etat: EtatObjetValidation;
  /** « Gardé », « Jeté · Proportions », « Jeté » ; null tant que l'objet n'est ni gardé ni jeté. */
  decision_texte: string | null;
  motif: MotifJet | null;
  peut_annuler: boolean;
  peut_corriger: boolean;
  credits_correction: number;
  /** « Corriger » ferait passer le plafond Meshy (« dépasse ton plafond Meshy de 6 ») : son bouton le dit et ne se
   *  clique pas ; null sinon. */
  correction_depasse?: string | null;
  essai_id: number | null;
  modele: string | null;
  reference: string | null;
  vues: Array<{ nom: string; url: string }>;
  planche: string | null;
  source: string | null;
  verifications: VerificationsObjet | null;
  verdict: VerdictObjet | null;
  faits: FaitsObjet | null;
  avis: AvisObjet | null;
  /** Jeté, l'objet peut repartir par l'autre façon, au prix affiché : « Refaire par IA · 42 crédits », « Refaire par
   *  script · gratuit ». Chaque bouton porte sa question. */
  actions: ActionApi[];
  /** Ses fabrications, de la n° 1 à la dernière : leur façon (« par Meshy », « par script ») et ce qu'elles sont
   *  devenues (« jetée · Proportions », « en échec · … », « remplacée », « à valider », « gardée »). */
  histoire: Array<{ numero: number; facon: string; devenue: string }>;
  /** Après une décision : ce que l'écran en dit, accordé avec l'objet (« Amphore gardée dans « Port de pêche » »,
   *  « « Amphore » : objet gardé » quand le genre de son nom est inconnu). */
  annonce?: string | null;
  /** Déjà décidé ainsi dans un autre onglet : rien n'a changé, l'annonce dit quand (« Déjà gardé à 10 h 12 »). */
  deja?: boolean;
}
export interface ValidationVue {
  lot_id: number;
  objets: ObjetValidation[];
  resume: {
    total: number;
    a_valider: number;
    gardes: number;
    jetes: number;
    pas_prets: number;
    /** Ce qui reste à décider, le même compte qu'à l'Essai (« 2 objets à valider, 1 encore en fabrication ») ;
     *  null quand tout est décidé. */
    texte: string | null;
  };
  termine: boolean;
  /** Tout est décidé : « Tout est validé » (essayer les objets gardés) ou « Aucun objet gardé » (archiver). */
  fin: { titre: string; actions: ActionApi[] } | null;
  /** La question à poser avant « Revenir dessus » quand l'essai est accepté ; null sinon. */
  confirmation_retour: string | null;
  collection: string;
}

/** GET /api/lots/{id}/essai : les objets gardés ensemble, le verdict de l'app sur l'ensemble, l'acceptation. */
export interface ObjetEssai {
  id: number;
  nom: string;
  /** Adresse du fichier .glb (niveaux de détail et collision) ; null si le fichier manque. */
  modele: string | null;
  hauteur_m: number | null;
  triangles: number | null;
  /** « Déjà dans ta bibliothèque » pour un objet repris d'un autre projet ; null pour un objet fabriqué ici. */
  marque: string | null;
  /** Sa place dans la scène, calculée par l'API : son point d'ancrage en mètres, repère de l'app (Z en haut). */
  position: { x: number; y: number; z: number };
  /** « Revoir cet objet » : la Validation ouverte sur lui (celle du projet qui l'a fait s'il est repris) ; null sans
   *  Validation où le revoir. */
  revoir: string | null;
}
export interface VerdictEssai {
  etat: "ok" | "attention" | "vide";
  titre: string;
  raisons: RaisonVerdict[];
}
export interface EssaiVue {
  lot_id: number;
  objets: ObjetEssai[];
  verdict: VerdictEssai;
  personnage_m: number;
  accepte: boolean;
  /** L'essai accepté : « Essai accepté le 9 déc. », et « Aller au Jeu → ». */
  acceptation: {
    texte: string;
    bouton: { texte: string; vers: string };
  } | null;
  /** Un objet fabriqué n'est pas décidé : le compte de la Validation, et « Aller à la Validation ». */
  pas_pret: { texte: string; lien: { texte: string; vers: string } } | null;
  peut_accepter: boolean;
  refus: string | null;
}

/** GET /api/lots/{id}/jeu : le pack des objets gardés, préparé pour le logiciel choisi. */
export type Logiciel = "aucun" | "godot" | "unity" | "unreal";
export interface ChoixLogiciel {
  code: Logiciel;
  libelle: string;
  detail: string;
  choisi: boolean;
}
export interface FichierPack {
  fichier: string;
  role: "objet" | "script" | "lisez_moi";
  objet: string | null;
  objet_id: number | null;
  image: string | null;
  poids_octets: number;
  poids: string;
  deja_bibliotheque: boolean;
  marque: string | null;
}
export interface LigneVerification {
  code: "noms" | "unite" | "sol" | "triangles" | "fichiers";
  libelle: string;
  ok: boolean;
  detail: string | null;
  objet: number | null;
  action: { libelle: string; lien: string } | null;
}
export interface ErreurPack {
  objet: string | null;
  objet_id: number | null;
  fichier: string | null;
  message: string;
  action: { libelle: string };
}
export type EtatPack = "a_preparer" | "preparation" | "pret" | "echec";
export interface Pack {
  id: number | null;
  etat: EtatPack;
  progression: string | null;
  tache_id: number | null;
  contenu: FichierPack[];
  nom_zip: string | null;
  nb_fichiers: number;
  nb_objets: number;
  poids_octets: number;
  poids: string | null;
  telecharger: { libelle: string; url: string } | null;
  verification: LigneVerification[];
  erreur: ErreurPack | null;
}
export interface AutrePack {
  logiciel: Logiciel;
  libelle: string;
  nom_zip: string;
  poids: string;
  url: string;
}
export interface JeuVue {
  lot_id: number;
  logiciel: Logiciel;
  logiciels: ChoixLogiciel[];
  /** Le nombre d'objets du pack (gardés ou repris de la bibliothèque). */
  objets: number;
  pack: Pack;
  autres_packs: AutrePack[];
  emploi: { logiciel: string; etapes: string[] };
  /** Le projet est terminé : la date et le .zip du dernier pack téléchargé (url null s'il n'est plus à jour). */
  termine: { date: string; texte: string; url: string | null } | null;
}
