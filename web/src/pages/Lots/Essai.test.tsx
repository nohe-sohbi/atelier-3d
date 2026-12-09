import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { EssaiVue } from "../../api/types";
import {
  ESSAI,
  ESSAI_ACCEPTE,
  JEU_PREPARATION,
  LOT_ENTETE_ESSAI,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  mockApi,
  reponseErreur,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

// jsdom n'a pas de WebGL : la scène d'essai est remplacée par un double qui note ce qu'on lui demande.
interface DoubleScene {
  charger: ReturnType<typeof vi.fn>;
  vue: ReturnType<typeof vi.fn>;
  lumiere: ReturnType<typeof vi.fn>;
  selectionner: ReturnType<typeof vi.fn>;
  detruire: ReturnType<typeof vi.fn>;
  surSelection: null | ((o: { id: number; nom: string } | null) => void);
}
const mocks = vi.hoisted(() => ({
  instances: [] as DoubleScene[],
  echec: false,
  manquants: [] as number[],
}));
vi.mock("../../components/afficheur3d/sceneEssai", () => ({
  creerSceneEssai: () => {
    if (mocks.echec) throw new Error("WebGL indisponible");
    const s = {
      charger: vi.fn().mockImplementation(async () => mocks.manquants),
      vue: vi.fn(),
      lumiere: vi.fn(),
      selectionner: vi.fn(),
      detruire: vi.fn(),
      surSelection: null as DoubleScene["surSelection"],
    };
    mocks.instances.push(s);
    return s;
  },
}));

const LID = LOT_ENTETE_ESSAI.id;

function servir(essai: EssaiVue = ESSAI, extra: Record<string, unknown> = {}) {
  return mockApi({
    "GET /api/menu": MENU_VIDE,
    "GET /api/notifications": NOTIFICATIONS_VIDES,
    [`GET /api/lots/${LID}`]: LOT_ENTETE_ESSAI,
    [`GET /api/lots/${LID}/essai`]: essai,
    ...extra,
  });
}

async function scene() {
  await waitFor(() => expect(mocks.instances.length).toBeGreaterThan(0));
  return mocks.instances.at(-1)!;
}

beforeEach(() => {
  mocks.instances.length = 0;
  mocks.echec = false;
  mocks.manquants = [];
});

describe("Essai", () => {
  it("montre les objets gardés dans la scène, le verdict de l'app et ses raisons", async () => {
    servir();
    rendreApp(`/lots/${LID}/essai`);
    expect(
      await screen.findByRole("heading", { name: "Tes objets ensemble" }),
    ).toBeInTheDocument();
    expect(screen.getByText(ESSAI.verdict.titre)).toBeInTheDocument();
    for (const r of ESSAI.verdict.raisons)
      // Les milliers sont séparés par une espace fine insécable : le texte est comparé tel quel.
      expect(
        screen.getByText(r.texte, { normalizer: (s) => s }),
      ).toBeInTheDocument();
    const s = await scene();
    expect(s.charger).toHaveBeenCalledWith(
      ESSAI.objets.map((o) => ({ id: o.id, nom: o.nom, url: o.modele })),
    );
    expect(
      screen.getByText("Ici, tu vois tous tes objets ensemble."),
    ).toBeInTheDocument();
  });

  it("change de vue et de lumière, et les questions y mènent", async () => {
    servir();
    rendreApp(`/lots/${LID}/essai`);
    const s = await scene();
    await waitFor(() => expect(s.charger).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("button", { name: "Soir" }));
    expect(s.lumiere).toHaveBeenLastCalledWith("soir");
    await userEvent.click(screen.getByRole("button", { name: "Intérieur" }));
    expect(s.lumiere).toHaveBeenLastCalledWith("interieur");
    await userEvent.click(
      screen.getByRole("button", { name: "Passer en vue du joueur" }),
    );
    await waitFor(() => expect(s.vue).toHaveBeenLastCalledWith("joueur"));
    expect(
      screen.getByRole("button", { name: "Vue du joueur" }),
    ).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(
      screen.getByRole("button", { name: "Voir la scène le soir" }),
    );
    expect(s.lumiere).toHaveBeenLastCalledWith("soir");
  });

  it("un « Non » montre la suggestion et le chemin vers la validation ; deux « Oui » font le bilan", async () => {
    servir();
    rendreApp(`/lots/${LID}/essai`);
    const tailles = within(
      await screen.findByRole("group", {
        name: "Les tailles se tiennent bien entre elles ?",
      }),
    );
    await userEvent.click(tailles.getByRole("button", { name: "Non" }));
    expect(
      screen.getByText(
        "Corrige la taille de l'objet concerné depuis la validation.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Revoir un objet" }),
    ).toHaveAttribute("href", `/lots/${LID}/revue`);
    await userEvent.click(tailles.getByRole("button", { name: "Oui" }));
    const ambiance = within(
      screen.getByRole("group", { name: "L'ambiance te plaît ?" }),
    );
    await userEvent.click(ambiance.getByRole("button", { name: "Oui" }));
    expect(
      screen.getByText(
        "✓ Tout te plaît : tu peux récupérer les objets pour ton jeu.",
      ),
    ).toBeInTheDocument();
  });

  it("toucher un objet le désigne, avec « Revoir cet objet »", async () => {
    servir();
    rendreApp(`/lots/${LID}/essai`);
    const s = await scene();
    const o = ESSAI.objets[0]!;
    s.surSelection!({ id: o.id, nom: o.nom });
    expect(await screen.findByText(`${o.nom} sélectionné`)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Revoir cet objet" }),
    ).toHaveAttribute("href", `/lots/${LID}/revue`);
  });

  it("« Récupérer pour mon jeu » accepte l'essai et ouvre l'étape Jeu", async () => {
    const api = servir(ESSAI, {
      [`POST /api/lots/${LID}/essai/accepter`]: ESSAI_ACCEPTE,
      [`GET /api/lots/${LID}/jeu`]: JEU_PREPARATION,
    });
    rendreApp(`/lots/${LID}/essai`);
    await userEvent.click(
      await screen.findByRole("button", { name: "Récupérer pour mon jeu →" }),
    );
    await waitFor(() =>
      expect(
        api.appels.some(
          (a) =>
            a.methode === "POST" &&
            a.chemin === `/api/lots/${LID}/essai/accepter`,
        ),
      ).toBe(true),
    );
    // Le pack se prépare dès l'essai accepté : l'écran Jeu le montre en préparation.
    expect(
      await screen.findByText(JEU_PREPARATION.pack.progression!),
    ).toBeInTheDocument();
  });

  it("un objet repris de la bibliothèque est dans la scène, marqué « Déjà dans ta bibliothèque »", async () => {
    const repris = { ...ESSAI.objets[0]!, marque: "Déjà dans ta bibliothèque" };
    servir({ ...ESSAI, objets: [repris] });
    rendreApp(`/lots/${LID}/essai`);
    const liste = await screen.findByRole("list", { name: "Objets repris" });
    expect(liste).toHaveTextContent(`${repris.nom} Déjà dans ta bibliothèque`);
    const s = await scene();
    expect(s.charger).toHaveBeenCalledWith([
      { id: repris.id, nom: repris.nom, url: repris.modele },
    ]);
  });

  it("un objet fabriqué dans le projet ne porte pas de marque", async () => {
    servir();
    rendreApp(`/lots/${LID}/essai`);
    expect(
      await screen.findByRole("heading", { name: "Tes objets ensemble" }),
    ).toBeInTheDocument();
    expect(ESSAI.objets.every((o) => o.marque === null)).toBe(true);
    expect(
      screen.queryByRole("list", { name: "Objets repris" }),
    ).not.toBeInTheDocument();
  });

  it("un refus du serveur s'affiche avec sa raison", async () => {
    servir(ESSAI, {
      [`POST /api/lots/${LID}/essai/accepter`]: () =>
        reponseErreur(
          409,
          "Décide d'abord chaque objet à la Validation (1 reste à décider).",
        ),
    });
    rendreApp(`/lots/${LID}/essai`);
    await userEvent.click(
      await screen.findByRole("button", { name: "Récupérer pour mon jeu →" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Décide d'abord chaque objet à la Validation",
    );
  });

  it("tant que tout n'est pas décidé, « Récupérer pour mon jeu » est désactivé et dit pourquoi", async () => {
    servir({
      ...ESSAI,
      peut_accepter: false,
      refus: "Décide d'abord chaque objet à la Validation (1 reste à décider).",
    });
    rendreApp(`/lots/${LID}/essai`);
    expect(
      await screen.findByRole("button", { name: "Récupérer pour mon jeu →" }),
    ).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Décide d'abord chaque objet à la Validation",
    );
  });

  it("sans objet gardé : pas de scène, le chemin vers la validation", async () => {
    servir({
      ...ESSAI,
      objets: [],
      verdict: { etat: "vide", titre: "Aucun objet gardé", raisons: [] },
      peut_accepter: false,
      refus: "Aucun objet gardé : rien à essayer ni à récupérer",
    });
    rendreApp(`/lots/${LID}/essai`);
    expect(
      await screen.findByText(
        "Aucun objet gardé : rien à essayer ni à récupérer",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Garde au moins un objet à la validation pour l'essayer ici.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "← Revenir à la validation" }),
    ).toHaveAttribute("href", `/lots/${LID}/revue`);
    expect(mocks.instances).toHaveLength(0);
  });

  it("sans WebGL, le verdict et « Récupérer pour mon jeu » restent là", async () => {
    mocks.echec = true;
    servir();
    rendreApp(`/lots/${LID}/essai`);
    expect(
      await screen.findByText("La 3D ne peut pas s'afficher sur cet appareil."),
    ).toBeInTheDocument();
    expect(screen.getByText(ESSAI.verdict.titre)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Récupérer pour mon jeu →" }),
    ).toBeEnabled();
  });

  it("un fichier 3D illisible : l'objet manque à la scène, et l'écran le dit", async () => {
    mocks.manquants = [ESSAI.objets[0]!.id];
    servir();
    rendreApp(`/lots/${LID}/essai`);
    expect(
      await screen.findByText(
        `Absent de la scène : ${ESSAI.objets[0]!.nom} (fichier 3D illisible).`,
      ),
    ).toBeInTheDocument();
  });

  it("un fichier 3D disparu : l'objet manque à la scène, et l'écran le dit", async () => {
    const [premier, ...autres] = ESSAI.objets;
    servir({ ...ESSAI, objets: [{ ...premier!, modele: null }, ...autres] });
    rendreApp(`/lots/${LID}/essai`);
    expect(
      await screen.findByText(
        `Absent de la scène : ${premier!.nom} (fichier 3D illisible).`,
      ),
    ).toBeInTheDocument();
    const s = await scene();
    await waitFor(() =>
      expect(s.charger).toHaveBeenCalledWith(
        autres.map((o) => ({ id: o.id, nom: o.nom, url: o.modele })),
      ),
    );
  });
});
