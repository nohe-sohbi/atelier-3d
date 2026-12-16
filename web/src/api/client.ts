/** Client HTTP minimal : JSON, préfixe /api, erreurs typées {erreur, champs, detail}. */

/** Sous chaque champ refusé, la phrase de sa règle : la clé est le chemin du champ dans la requête, avec des points
 *  pour un champ imbriqué (« nom », « services.meshy.credits_mensuels »). */
export type ChampsRefuses = Record<string, string>;

export class ErreurApi extends Error {
  readonly statut: number;
  readonly erreur: string;
  readonly detail: unknown;
  readonly champs: ChampsRefuses;

  constructor(
    statut: number,
    erreur: string,
    detail?: unknown,
    champs: ChampsRefuses = {},
  ) {
    super(erreur);
    this.name = "ErreurApi";
    this.statut = statut;
    this.erreur = erreur;
    this.detail = detail;
    this.champs = champs;
  }
}

const PREFIXE = "/api";
/** Un appareil du réseau que l'API ne sert pas (pas encore accepté sur l'ordinateur, ou refusé) : elle répond 403
 *  avec `detail.acces`. L'écran passe alors à la page d'attente (components/Acces.tsx). */
export const EVENEMENT_ACCES = "atelier:acces";

/** Le refus d'un appareil que l'API ne sert pas : son état (« en_attente », « refuse »), ou null. */
export function accesRefuse(statut: number, detail: unknown): string | null {
  if (statut !== 403 || !detail || typeof detail !== "object") return null;
  const acces = (detail as { acces?: unknown }).acces;
  return typeof acces === "string" ? acces : null;
}

export async function api<T>(chemin: string, init?: RequestInit): Promise<T> {
  const entetes = new Headers(init?.headers);
  entetes.set("Accept", "application/json");
  if (
    init?.body !== undefined &&
    !(init.body instanceof FormData) &&
    !entetes.has("Content-Type")
  ) {
    entetes.set("Content-Type", "application/json");
  }

  let reponse: Response;
  try {
    reponse = await fetch(PREFIXE + chemin, { ...init, headers: entetes });
  } catch (e) {
    if (init?.signal?.aborted) throw e; // abandon voulu (écran quitté) : pas une panne de l'API
    throw new ErreurApi(
      0,
      "L'app ne répond pas",
      "vérifie qu'elle tourne toujours sur ton ordinateur.",
    );
  }

  const texte = await reponse.text();
  let corps: unknown = null;
  if (texte) {
    try {
      corps = JSON.parse(texte);
    } catch {
      corps = texte;
    }
  }

  if (!reponse.ok) {
    const c = (corps ?? {}) as {
      erreur?: unknown;
      detail?: unknown;
      champs?: unknown;
    };
    const erreur =
      typeof c.erreur === "string"
        ? c.erreur
        : `L'app a répondu par une erreur (code ${reponse.status})`;
    if (accesRefuse(reponse.status, c.detail))
      window.dispatchEvent(new Event(EVENEMENT_ACCES));
    throw new ErreurApi(reponse.status, erreur, c.detail, lireChamps(c.champs));
  }
  return corps as T;
}

function lireChamps(champs: unknown): ChampsRefuses {
  if (!champs || typeof champs !== "object") return {};
  return Object.fromEntries(
    Object.entries(champs).filter(
      (e): e is [string, string] => typeof e[1] === "string",
    ),
  );
}

/** Les phrases à afficher sous les champs refusés d'une erreur de l'API ({} pour une autre erreur). */
export function champsRefuses(e: unknown): ChampsRefuses {
  return e instanceof ErreurApi ? e.champs : {};
}

/** Le projet, ou ce que l'adresse désigne, n'existe pas (ou plus) : l'API répond 404. */
export function estIntrouvable(e: unknown): boolean {
  return e instanceof ErreurApi && e.statut === 404;
}

export function messageErreur(e: unknown): string {
  if (e instanceof ErreurApi) {
    if (typeof e.detail === "string" && e.detail)
      return `${e.erreur} : ${e.detail}`;
    return e.erreur;
  }
  if (e instanceof Error) return e.message;
  return "Erreur inconnue";
}

/** La clé d'un clic, envoyée avec un geste qui ne laisse pas d'état à relire (« Dupliquer le projet ») dans l'en-tête
 *  Idempotency-Key : l'app reconnaît le même clic envoyé deux fois, et ne fait le geste qu'une fois. Tirée au hasard ;
 *  sur le réseau local (une adresse en http, pour le téléphone), le navigateur n'offre pas `randomUUID`. */
export function cleDuClic(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const octets = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(octets, (o) => o.toString(16).padStart(2, "0")).join("");
}
