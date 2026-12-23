import type { CleEtapeLot } from "./api/types";

/* Les adresses des pages, avec les mots de l'app : /projets, /projets/12 (le projet, ouvert à son étape),
   /projets/12/validation, /projets/12/fabrication?objet=3. Une seule table relie la clé interne d'une étape
   (brief, references, generation, revue, essai, jeu : elles ne changent pas) au mot de son adresse ; le serveur a la
   même (api/services/adresses.py). Les anciennes adresses (/lots/12/revue, favoris, liens restés) mènent à la même
   page. Les routes de l'API (/api/lots/…) ne changent pas. */

export const PROJETS = "/projets";

/** La clé interne d'une étape → le mot de son adresse. Une règle, à cet endroit seulement. */
export const MOTS_DES_ETAPES: Record<CleEtapeLot, string> = {
  brief: "objets",
  references: "look",
  generation: "fabrication",
  revue: "validation",
  essai: "essai",
  jeu: "jeu",
};

/** L'adresse d'une page de projet : le projet seul (ouvert à son étape), ou l'une de ses étapes, par sa clé
 *  interne ; les paramètres définis suivent (« /projets/12/fabrication?objet=3 »). */
export function adresseProjet(
  id: number | string,
  etape?: CleEtapeLot,
  parametres: Record<string, string | number | undefined> = {},
): string {
  const chemin = `${PROJETS}/${id}${etape ? `/${MOTS_DES_ETAPES[etape]}` : ""}`;
  const gardes = Object.entries(parametres).filter(
    (e): e is [string, string | number] => e[1] !== undefined,
  );
  const recherche = new URLSearchParams(
    gardes.map(([k, v]) => [k, String(v)]),
  ).toString();
  return recherche ? `${chemin}?${recherche}` : chemin;
}

/** L'identifiant d'un projet tel qu'une adresse le donne : un entier positif, sinon null (une adresse mal tapée,
 *  qui ne mène à aucun projet). */
export function idDeProjet(texte: string | undefined): number | null {
  return texte !== undefined && /^[1-9]\d*$/.test(texte) ? Number(texte) : null;
}

const CLES_ANCIENNES = new Map<string, string>(Object.entries(MOTS_DES_ETAPES));

/** L'adresse d'aujourd'hui d'une ancienne adresse /lots/… (ses paramètres et son ancre suivent), ou null quand elle ne
 *  menait à aucune page : /lots → /projets, /lots/12 → /projets/12, /lots/12/revue → /projets/12/validation… */
export function nouvelleAdresse(
  chemin: string,
  recherche = "",
  ancre = "",
): string | null {
  const m = /^\/lots(?:\/([^/]+)(?:\/([^/]+))?)?\/?$/.exec(chemin);
  if (!m) return null;
  const [, id, cle] = m;
  const suite = `${recherche}${ancre}`;
  if (id === undefined) return `${PROJETS}${suite}`;
  if (cle === undefined)
    return id === "nouveau" ? "/" : `${PROJETS}/${id}${suite}`;
  const mot = CLES_ANCIENNES.get(cle);
  return mot ? `${PROJETS}/${id}/${mot}${suite}` : null;
}
