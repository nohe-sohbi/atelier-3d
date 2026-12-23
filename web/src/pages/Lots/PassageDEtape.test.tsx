import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ESSAI,
  ESTIMATION_PROPOSITION,
  ESSAI_ACCEPTE,
  GENERATION,
  JEU,
  LOTS_VIDES,
  LOT_ENTETE_ESSAI,
  LOT_ENTETE_JEU,
  LOT_ENTETE_PROPOSE,
  LOT_ENTETE_REFERENCES,
  LOT_ENTETE_VALIDATION,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJETS,
  REFERENCES,
  STYLES,
  VALIDATION,
  VALIDATION_TERMINEE,
  mockApi,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

/* Passer d'une étape à l'autre : un même rôle, une même apparence, une flèche au plus (point 58 de la refonte).
   « Aller plus loin » : un bouton primaire, « → » à la fin de son texte, sans icône de flèche en plus. « Revenir » à une
   étape d'avant : un bouton simple, jamais primaire, « ← » au début de son texte. Les autres boutons n'ont pas de
   flèche. */

// jsdom n'a pas de WebGL : les deux vues 3D sont remplacées par des doubles muets.
vi.mock("../../components/afficheur3d/afficheur", () => ({
  creerAfficheur: () => {
    throw new Error("WebGL indisponible");
  },
}));
vi.mock("../../components/afficheur3d/sceneEssai", () => ({
  creerSceneEssai: () => {
    throw new Error("WebGL indisponible");
  },
}));

afterEach(() => vi.unstubAllGlobals());

const COMMUN = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
};

/** Les boutons et liens de l'écran qui s'écartent de la règle des rôles : une liste vide quand tout va. */
function ecartsDesRoles(): string[] {
  const ecarts: string[] = [];
  for (const el of Array.from(
    document.body.querySelectorAll<HTMLElement>("button, a"),
  )) {
    const texte = (el.textContent ?? "").replace(/\s+/g, " ").trim();
    const fleches = texte.match(/[←→]/g) ?? [];
    if (fleches.length === 0) continue;
    const primaire = el.classList.contains("bouton--primaire");
    if (fleches.length > 1) ecarts.push(`« ${texte} » : plus d'une flèche`);
    else if (el.querySelector("svg"))
      ecarts.push(`« ${texte} » : une icône en plus de sa flèche`);
    else if (texte.endsWith("→")) {
      if (!primaire)
        ecarts.push(`« ${texte} » : aller plus loin, pas en bouton primaire`);
    } else if (texte.startsWith("←")) {
      if (primaire || !el.classList.contains("bouton"))
        ecarts.push(`« ${texte} » : revenir, pas en bouton simple`);
    } else ecarts.push(`« ${texte} » : une flèche au milieu du texte`);
  }
  return ecarts;
}

/** « Aller plus loin » : primaire, « → » au bout, aucune icône. */
function avancer(el: HTMLElement) {
  expect(el).toHaveClass("bouton", "bouton--primaire");
  expect(el.textContent).toMatch(/ →$/);
  expect(el.querySelector("svg")).toBeNull();
}

/** « Revenir » : un bouton simple, « ← » au début. */
function revenir(el: HTMLElement) {
  expect(el).toHaveClass("bouton");
  expect(el).not.toHaveClass("bouton--primaire");
  expect(el.textContent).toMatch(/^← /);
}

describe("Passer d'une étape à l'autre", () => {
  it("Créer et Objets : « Proposer les objets · … → », « Choisir les looks · … → »", async () => {
    mockApi({
      ...COMMUN,
      "GET /api/lots": LOTS_VIDES,
      "POST /api/lots/estimation-proposition": ESTIMATION_PROPOSITION,
    });
    const { unmount } = rendreApp("/");
    // Son prix, donné par l'API, passe avant la flèche : « Proposer les objets · simulé, gratuit → ».
    avancer(
      await screen.findByRole("button", {
        name: `${ESTIMATION_PROPOSITION.proposer} →`,
      }),
    );
    expect(ecartsDesRoles()).toEqual([]);
    unmount();

    const id = LOT_ENTETE_PROPOSE.id;
    mockApi({
      ...COMMUN,
      [`GET /api/lots/${id}`]: LOT_ENTETE_PROPOSE,
      [`GET /api/lots/${id}/objets`]: OBJETS,
    });
    rendreApp(`/projets/${id}/objets`);
    avancer(
      await screen.findByRole("button", {
        name: /^Choisir les looks · .+ →$/,
      }),
    );
    expect(ecartsDesRoles()).toEqual([]);
  });

  it("Look : « Lancer la fabrication 3D → » sans icône de flèche, et « ← Retour aux Objets » en bouton simple", async () => {
    const id = REFERENCES.lot_id;
    mockApi({
      ...COMMUN,
      [`GET /api/lots/${id}`]: LOT_ENTETE_REFERENCES,
      [`GET /api/lots/${id}/references`]: REFERENCES,
    });
    rendreApp(`/projets/${id}/look`);
    avancer(
      await screen.findByRole("button", { name: "Lancer la fabrication 3D →" }),
    );
    revenir(screen.getByRole("link", { name: "← Retour aux Objets" }));
    expect(ecartsDesRoles()).toEqual([]);
  });

  it("Fabrication : « Valider les objets · 1 prêt → », grisé tant que rien n'est prêt, et « ← Retour au Look »", async () => {
    const id = GENERATION.lot_id;
    let g = GENERATION;
    mockApi({
      ...COMMUN,
      [`GET /api/lots/${id}`]: { ...LOT_ENTETE_PROPOSE, id },
      [`GET /api/lots/${id}/generation`]: () => g,
    });
    const { unmount } = rendreApp(`/projets/${id}/fabrication`);
    const grise = await screen.findByRole("button", {
      name: "Valider les objets · 0 prêt →",
    });
    expect(grise).toBeDisabled();
    avancer(grise);
    const retour = screen.getByRole("link", {
      name: "← Retour au Look",
    });
    revenir(retour);
    expect(ecartsDesRoles()).toEqual([]);
    // Les gestes de l'étape viennent après l'encart « Ce qui fabrique tes objets », comme on lit la page : le clavier
    // les atteint en dernier.
    const encart = screen.getByRole("heading", {
      name: "Ce qui fabrique tes objets",
    });
    expect(
      encart.compareDocumentPosition(retour) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    // Au téléphone, ils restent en bas de l'écran, au-dessus des onglets, comme aux autres étapes : dans la barre de
    // l'étape, pas au bout de la page.
    expect(retour.closest(".barre-etape")).toContainElement(grise);
    unmount();

    g = { ...GENERATION, tuiles: { ...GENERATION.tuiles, prets_revue: 1 } };
    rendreApp(`/projets/${id}/fabrication`);
    avancer(
      await screen.findByRole("link", {
        name: "Valider les objets · 1 prêt →",
      }),
    );
    expect(ecartsDesRoles()).toEqual([]);
  });

  it("Validation : « Précédent » et « Suivant » sans flèche, « Essayer les objets ensemble → » à la fin, « ← Voir la fabrication » quand rien n'est prêt", async () => {
    const id = LOT_ENTETE_VALIDATION.id;
    let v = VALIDATION;
    mockApi({
      ...COMMUN,
      [`GET /api/lots/${id}`]: LOT_ENTETE_VALIDATION,
      [`GET /api/lots/${id}/validation`]: () => v,
    });
    const premier = rendreApp(`/projets/${id}/validation`);
    expect(
      await screen.findByRole("button", { name: "Suivant" }),
    ).not.toHaveClass("bouton--primaire");
    expect(screen.getByRole("button", { name: "Précédent" })).toBeVisible();
    expect(ecartsDesRoles()).toEqual([]);
    premier.unmount();

    v = VALIDATION_TERMINEE;
    const fin = rendreApp(`/projets/${id}/validation`);
    avancer(
      await screen.findByRole("link", {
        name: "Essayer les objets ensemble →",
      }),
    );
    expect(ecartsDesRoles()).toEqual([]);
    fin.unmount();

    v = { ...VALIDATION, objets: [], fin: null };
    rendreApp(`/projets/${id}/validation`);
    revenir(await screen.findByRole("link", { name: "← Voir la fabrication" }));
    expect(ecartsDesRoles()).toEqual([]);
  });

  it("Essai : « Récupérer pour mon jeu → », puis « Aller au Jeu → » ; « ← Retour à la Validation » toujours en bouton simple", async () => {
    const id = LOT_ENTETE_ESSAI.id;
    let e = ESSAI;
    mockApi({
      ...COMMUN,
      [`GET /api/lots/${id}`]: LOT_ENTETE_ESSAI,
      [`GET /api/lots/${id}/essai`]: () => e,
    });
    const essai = rendreApp(`/projets/${id}/essai`);
    avancer(
      await screen.findByRole("button", { name: "Récupérer pour mon jeu →" }),
    );
    revenir(screen.getByRole("link", { name: "← Retour à la Validation" }));
    expect(ecartsDesRoles()).toEqual([]);
    essai.unmount();

    e = ESSAI_ACCEPTE;
    const accepte = rendreApp(`/projets/${id}/essai`);
    // Le texte vient du serveur, flèche comprise : il n'en reçoit pas une seconde.
    avancer(await screen.findByRole("link", { name: "Aller au Jeu →" }));
    expect(ecartsDesRoles()).toEqual([]);
    accepte.unmount();

    // Sans objet gardé, le seul geste revient à la Validation : un bouton simple, jamais primaire.
    e = {
      ...ESSAI,
      objets: [],
      verdict: { etat: "vide", titre: "Aucun objet gardé", raisons: [] },
      peut_accepter: false,
      refus: "Aucun objet gardé : rien à essayer ni à récupérer",
    };
    const vide = rendreApp(`/projets/${id}/essai`);
    revenir(
      await screen.findByRole("link", { name: "← Retour à la Validation" }),
    );
    expect(ecartsDesRoles()).toEqual([]);
    vide.unmount();

    // Un objet reste à décider : le lien du serveur (« Aller à la Validation ») prend la flèche de son rôle.
    e = {
      ...e,
      pas_pret: {
        texte: "1 objet à valider",
        lien: {
          texte: "Aller à la Validation",
          vers: `/projets/${id}/validation`,
        },
      },
    };
    rendreApp(`/projets/${id}/essai`);
    revenir(
      await screen.findByRole("link", { name: "← Aller à la Validation" }),
    );
    expect(ecartsDesRoles()).toEqual([]);
  });

  it("Jeu sans objet gardé : « ← Retour à la Validation » en bouton simple", async () => {
    const id = LOT_ENTETE_JEU.id;
    mockApi({
      ...COMMUN,
      [`GET /api/lots/${id}`]: LOT_ENTETE_JEU,
      [`GET /api/lots/${id}/jeu`]: { ...JEU, objets: 0 },
    });
    rendreApp(`/projets/${id}/jeu`);
    revenir(
      await screen.findByRole("link", { name: "← Retour à la Validation" }),
    );
    expect(ecartsDesRoles()).toEqual([]);
  });
});
