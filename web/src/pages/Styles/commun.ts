import type { EstimationPlanche, StyleResume } from "../../api/types";

export const formatNombre = new Intl.NumberFormat("fr-FR");

/** Le nom d'un style : 120 caractères au plus, jamais vide ; sa description, 2 000 au plus (les règles de l'API). */
export const NOM_STYLE_MAX = 120;
export const NOM_STYLE_VIDE = "Donne un nom au style";
export const DESCRIPTION_MAX = 2000;

export function dateCourte(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
}

export function pluriel(
  n: number,
  singulier: string,
  plurielMot: string,
): string {
  return `${formatNombre.format(n)} ${n > 1 ? plurielMot : singulier}`;
}

export function usageTexte(u: StyleResume["usage"]): string {
  if (u.assets === 0 && u.lots === 0) return "Aucun objet";
  return `${pluriel(u.assets, "objet", "objets")} · ${pluriel(u.lots, "projet", "projets")}`;
}

/** Même règle que l'API (api/services/styles.py::slug) : minuscules sans accent, tirets. */
export function slug(texte: string): string {
  const base = texte
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return base || "style";
}

/** Un nom tiré d'une clé du style (« terre_cuite », « lampe_huile »), tel qu'on le lit : « terre cuite ». */
export function lisible(cle: string): string {
  return cle.replace(/_/g, " ");
}

/** Le numéro d'une version tel qu'il s'affiche : les versions se comptent à partir de 1 (la version 0, celle du
 *  style livré, est la « v1 »). Même règle que l'API (api/services/styles.py, `numero_de_version`), qui donne aussi
 *  le nom d'un style avec sa version (« libelle » : « Rome antique stylisée · v1 »). */
export function versionAffichee(version: number): string {
  return `v${version + 1}`;
}

export function libelleEtat(etat: StyleResume["etat"]): "Actif" | "Brouillon" {
  return etat === "valide" ? "Actif" : "Brouillon";
}

/** De combien `images` images de planche feraient passer le plafond Meshy : leur prix moins ce qu'il laisse à dépenser
 *  (`plafond_restant`, donné par l'API, négatif quand la dépense le dépasse déjà), soit engagé + prix − plafond, la
 *  règle du serveur ; 0 quand elles passent, ou sans tarif lu. */
export function depassePlanche(
  images: number,
  estimation: EstimationPlanche | null,
): number {
  if (!estimation) return 0;
  return Math.max(
    0,
    images * estimation.credits_par_image - estimation.plafond_restant,
  );
}

/** « 6 images, 18 crédits » d'après le tarif de l'adaptateur ; sans tarif lu, le nombre d'images seul. Au-delà du
 *  plafond Meshy, il le dit : « · dépasse ton plafond Meshy de 8 ». */
export function coutPlanche(
  images: number,
  estimation: EstimationPlanche | null,
): string {
  const texte = pluriel(images, "image", "images");
  if (!estimation) return texte;
  const depasse = depassePlanche(images, estimation);
  return `${texte}, ${pluriel(images * estimation.credits_par_image, "crédit", "crédits")}${estimation.simule ? " · simulé" : ""}${depasse ? ` · dépasse ton plafond Meshy de ${depasse}` : ""}`;
}

/** « caisse 0.6 0.4 0.4 » par ligne → {caisse: [0.6, 0.4, 0.4]}. Les lignes incomplètes sont ignorées. */
export function lireDimensions(texte: string): Record<string, number[]> {
  const out: Record<string, number[]> = {};
  for (const ligne of texte.split("\n")) {
    const parties = ligne
      .trim()
      .split(/[\s;]+/)
      .filter(Boolean);
    if (parties.length < 4) continue;
    const nombres = parties.slice(1, 4).map((p) => Number(p.replace(",", ".")));
    if (nombres.every((n) => Number.isFinite(n) && n > 0))
      out[slug(parties[0]!).replace(/-/g, "_")] = nombres;
  }
  return out;
}
