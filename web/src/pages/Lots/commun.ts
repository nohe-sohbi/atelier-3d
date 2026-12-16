import type { CleEtapeLot, ObjetLot, ResumeBrief, Voie } from "../../api/types";
import { dateCourte, formatNombre, pluriel } from "../Styles/commun";

export { formatNombre, pluriel };

export const LIBELLES_VOIES: Record<Voie, string> = {
  code: "Par script",
  ia: "Par IA",
  mixte: "Mixte",
  cc0: "CC0",
  a_creer: "À créer",
  reutilise: "Réutilisé",
  hors_perimetre: "Hors périmètre",
};

/** Les six étapes d'un projet, dans l'ordre. Les clés sont techniques : « brief » s'affiche « Objets », « revue » « Validation ». */
export const CLES_ETAPES: CleEtapeLot[] = [
  "brief",
  "references",
  "generation",
  "revue",
  "essai",
  "jeu",
];

/** Une adresse /api/… (le .zip d'un pack) est un fichier à télécharger, pas un écran de l'app. */
export function estUnFichier(lien: string): boolean {
  return lien.startsWith("/api/");
}

export function nomDuLot(nom: string): string {
  return nom.trim() || "Projet sans nom";
}

const decimales = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** « 0,65 × 0,20 × 1,10 m » : largeur × profondeur × hauteur, comme la fenêtre de la taille et la Validation (la
 *  maquette n'en montrait que deux ; la taille se change sur la ligne, profondeur comprise) ; « — » sans dimensions. */
export function texteDimensions(d: ObjetLot["dimensions"]): string {
  if (!d) return "—";
  return `${decimales.format(d.largeur)} × ${decimales.format(d.profondeur)} × ${decimales.format(d.hauteur)} m`;
}

/** « il y a 12 min », « il y a 5 h », « hier », puis la date courte. */
/** Depuis quand un objet en est à son étape : « à l'instant » sous une minute, puis « depuis 3 min »,
 *  « depuis 2 h ». L'heure vient du serveur ; l'écran la relit à chaque rafraîchissement. */
export function depuisQuand(
  iso: string,
  maintenant: Date = new Date(),
): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const minutes = Math.floor((maintenant.getTime() - d.getTime()) / 60000);
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return `depuis ${minutes} min`;
  return `depuis ${Math.floor(minutes / 60)} h`;
}

export function ilYA(iso: string, maintenant: Date = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const minutes = Math.floor((maintenant.getTime() - d.getTime()) / 60000);
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return `il y a ${minutes} min`;
  if (minutes < 24 * 60 && d.getDate() === maintenant.getDate())
    return `il y a ${Math.floor(minutes / 60)} h`;
  const hier = new Date(maintenant);
  hier.setDate(hier.getDate() - 1);
  if (d.toDateString() === hier.toDateString()) return "hier";
  return dateCourte(iso);
}

/** « 3 à fabriquer · 0 réutilisé · ≈ 42 crédits Meshy · 2 objets à créer avant de lancer ». */
export function texteResume(r: ResumeBrief): string {
  const parties = [
    `${formatNombre.format(r.a_fabriquer)} à fabriquer`,
    pluriel(r.reutilises, "réutilisé", "réutilisés"),
    `≈ ${pluriel(r.credits_estimes, "crédit", "crédits")} Meshy`,
  ];
  if (r.a_creer > 0)
    parties.push(
      `${pluriel(r.a_creer, "objet", "objets")} à créer avant de lancer`,
    );
  return parties.join(" · ");
}
