import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { EssaiVue } from "../../api/types";
import {
  ESSAI,
  ESSAI_ACCEPTE,
  ESSAI_PAS_PRET,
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
  tournerDe: ReturnType<typeof vi.fn>;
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
      tournerDe: vi.fn(),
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
    rendreApp(`/projets/${LID}/essai`);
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
    // Chaque objet à la place que l'API a calculée, celle où le verdict mesure les chevauchements.
    expect(s.charger).toHaveBeenCalledWith(
      ESSAI.objets.map((o) => ({
        id: o.id,
        nom: o.nom,
        url: o.modele,
        position: o.position,
      })),
    );
    expect(
      screen.getByText("Ici, tu vois tous tes objets ensemble."),
    ).toBeInTheDocument();
  });

  it("la scène place les objets là où l'API les met, pas ailleurs", async () => {
    const [premier] = ESSAI.objets;
    const ailleurs = { ...premier!, position: { x: 1.2, y: -0.3, z: 0 } };
    servir({ ...ESSAI, objets: [ailleurs] });
    rendreApp(`/projets/${LID}/essai`);
    const s = await scene();
    await waitFor(() =>
      expect(s.charger).toHaveBeenCalledWith([
        expect.objectContaining({
          id: ailleurs.id,
          position: { x: 1.2, y: -0.3, z: 0 },
        }),
      ]),
    );
  });

  it("au clavier, la scène prend le focus et tourne avec les flèches gauche et droite", async () => {
    servir();
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/essai`);
    const s = await scene();
    const vue = screen.getByRole("img", {
      name: "Tes objets ensemble dans une scène : glisse pour tourner ; flèches gauche et droite pour tourner au clavier",
    });
    await waitFor(() => expect(vue).toHaveAttribute("tabindex", "0"));
    vue.focus();
    await u.keyboard("{ArrowRight}");
    expect(s.tournerDe).toHaveBeenLastCalledWith(-15);
    await u.keyboard("{ArrowLeft}");
    expect(s.tournerDe).toHaveBeenLastCalledWith(15);
    await u.keyboard("{ArrowDown}{Tab}");
    expect(s.tournerDe).toHaveBeenCalledTimes(2);
  });

  it("« La scène en texte » : chaque objet gardé avec sa hauteur et ce que le verdict dit de lui, puis le personnage", async () => {
    const [premier] = ESSAI.objets;
    const caisse = {
      ...premier!,
      id: premier!.id + 1,
      nom: "Caisse ferrée",
      hauteur_m: 0.4,
      position: { x: 1.2, y: 0, z: 0 },
    };
    const lanterne = {
      ...premier!,
      id: premier!.id + 2,
      nom: "Lanterne",
      modele: null,
      hauteur_m: null,
    };
    // Le verdict nomme les objets dont chaque raison parle ; l'ensemble n'en nomme aucun.
    const verdict: EssaiVue["verdict"] = {
      etat: "attention",
      titre: "À regarder avant de récupérer",
      raisons: [
        {
          ok: false,
          texte: "Fichier 3D illisible : Lanterne",
          objets: [lanterne.id],
        },
        {
          ok: false,
          texte: "Caisse ferrée flotte à 3,0 cm au-dessus du sol",
          objets: [caisse.id],
        },
        {
          ok: false,
          texte: `${premier!.nom} et Caisse ferrée se chevauchent de 19,5 cm`,
          objets: [premier!.id, caisse.id],
        },
        { ok: true, texte: "Assez léger", objets: [] },
      ],
    };
    servir({ ...ESSAI, objets: [premier!, caisse, lanterne], verdict });
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/essai`);
    const repli = await screen.findByText("La scène en texte");
    await u.click(repli);
    const liste = within(
      repli.closest("details")!.querySelector("ul") as HTMLElement,
    );
    expect(liste.getAllByRole("listitem").map((l) => l.textContent)).toEqual([
      `${premier!.nom} · 0,90 m de haut · ${premier!.nom} et Caisse ferrée se chevauchent de 19,5 cm`,
      "Caisse ferrée · 0,40 m de haut · Caisse ferrée flotte à 3,0 cm au-dessus du sol ; " +
        `${premier!.nom} et Caisse ferrée se chevauchent de 19,5 cm`,
      "Lanterne · hauteur inconnue · absent de la scène · Fichier 3D illisible : Lanterne",
      "Personnage · 1,75 m de haut, pour l'échelle",
    ]);
    // Un lecteur d'écran l'entend sur la vue 3D elle-même.
    expect(
      screen.getByRole("img", { name: /^Tes objets ensemble dans une scène/ }),
    ).toHaveAccessibleDescription(
      expect.stringContaining("Caisse ferrée · 0,40 m de haut"),
    );
  });

  it("« La scène en texte » d'un essai sans défaut : « rien à signaler »", async () => {
    servir();
    rendreApp(`/projets/${LID}/essai`);
    const repli = await screen.findByText("La scène en texte");
    const [premier] = ESSAI.objets;
    expect(repli.closest("details")).toHaveTextContent(
      `${premier!.nom} · 0,90 m de haut · rien à signaler`,
    );
  });

  it("change de vue et de lumière, et les questions y mènent", async () => {
    servir();
    rendreApp(`/projets/${LID}/essai`);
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
    rendreApp(`/projets/${LID}/essai`);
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
    ).toHaveAttribute("href", `/projets/${LID}/validation`);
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

  it("un « Non » à l'ambiance : « Changer les looks » ouvre la Validation sur les objets gardés seulement", async () => {
    servir();
    rendreApp(`/projets/${LID}/essai`);
    const ambiance = within(
      await screen.findByRole("group", { name: "L'ambiance te plaît ?" }),
    );
    await userEvent.click(ambiance.getByRole("button", { name: "Non" }));
    expect(
      screen.getByRole("link", { name: "Changer les looks" }),
    ).toHaveAttribute("href", `/projets/${LID}/validation?gardes=1`);
  });

  it("toucher un objet le désigne, avec « Revoir cet objet » qui ouvre la Validation sur lui", async () => {
    servir();
    rendreApp(`/projets/${LID}/essai`);
    const s = await scene();
    const o = ESSAI.objets[0]!;
    act(() => s.surSelection!({ id: o.id, nom: o.nom }));
    expect(await screen.findByText(`Sélection : ${o.nom}`)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Revoir cet objet" }),
    ).toHaveAttribute("href", `/projets/${LID}/validation?objet=${o.id}`);
  });

  it("un objet repris se revoit dans la Validation du projet qui l'a fait ; sans Validation, pas de lien", async () => {
    const o = ESSAI.objets[0]!;
    const marque = "Déjà dans ta bibliothèque";
    const repris = { ...o, marque, revoir: "/projets/3/validation?objet=30" };
    const importe = {
      ...o,
      id: o.id + 1,
      nom: "Tonneau",
      marque,
      revoir: null,
    };
    servir({ ...ESSAI, objets: [repris, importe] });
    rendreApp(`/projets/${LID}/essai`);
    const s = await scene();
    act(() => s.surSelection!({ id: repris.id, nom: repris.nom }));
    expect(
      await screen.findByRole("link", { name: "Revoir cet objet" }),
    ).toHaveAttribute("href", "/projets/3/validation?objet=30");
    act(() => s.surSelection!({ id: importe.id, nom: importe.nom }));
    expect(await screen.findByText("Sélection : Tonneau")).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Revoir cet objet" }),
    ).not.toBeInTheDocument();
  });

  it("« Récupérer pour mon jeu » accepte l'essai et ouvre l'étape Jeu", async () => {
    const api = servir(ESSAI, {
      [`POST /api/lots/${LID}/essai/accepter`]: ESSAI_ACCEPTE,
      [`GET /api/lots/${LID}/jeu`]: JEU_PREPARATION,
    });
    rendreApp(`/projets/${LID}/essai`);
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
    rendreApp(`/projets/${LID}/essai`);
    const liste = await screen.findByRole("list", { name: "Objets repris" });
    expect(liste).toHaveTextContent(`${repris.nom} Déjà dans ta bibliothèque`);
    const s = await scene();
    expect(s.charger).toHaveBeenCalledWith([
      {
        id: repris.id,
        nom: repris.nom,
        url: repris.modele,
        position: repris.position,
      },
    ]);
  });

  it("un objet fabriqué dans le projet ne porte pas de marque", async () => {
    servir();
    rendreApp(`/projets/${LID}/essai`);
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
    rendreApp(`/projets/${LID}/essai`);
    await userEvent.click(
      await screen.findByRole("button", { name: "Récupérer pour mon jeu →" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Décide d'abord chaque objet à la Validation",
    );
  });

  it("tant qu'un objet reste à valider : le compte de la Validation en un seul message, avec « Aller à la Validation »", async () => {
    servir(ESSAI_PAS_PRET);
    rendreApp(`/projets/${LID}/essai`);
    expect(
      await screen.findByRole("button", { name: "Récupérer pour mon jeu →" }),
    ).toBeDisabled();
    const pasPret = ESSAI_PAS_PRET.pas_pret!;
    expect(pasPret.texte).toBe("1 objet à valider");
    const message = screen
      .getAllByRole("status")
      .find((m) => m.textContent?.startsWith(pasPret.texte))!;
    expect(message).toHaveTextContent(
      `${pasPret.texte} · ${pasPret.lien.texte}`,
    );
    expect(
      within(message).getByRole("link", { name: "Aller à la Validation" }),
    ).toHaveAttribute("href", `/projets/${LID}/validation`);
    // Un seul message : pas d'autre refus à côté.
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("de retour à l'Essai d'un projet dont l'essai est accepté : sa date, et « Aller au Jeu → »", async () => {
    servir(ESSAI_ACCEPTE);
    rendreApp(`/projets/${LID}/essai`);
    const acceptation = ESSAI_ACCEPTE.acceptation!;
    expect(acceptation.texte).toMatch(/^Essai accepté le \d+ \S+$/);
    expect(await screen.findByText(acceptation.texte)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Aller au Jeu →" }),
    ).toHaveAttribute("href", `/projets/${LID}/jeu`);
    expect(
      screen.queryByRole("button", { name: "Récupérer pour mon jeu →" }),
    ).not.toBeInTheDocument();
  });

  it("sans objet gardé : pas de scène, le chemin vers la validation", async () => {
    servir({
      ...ESSAI,
      objets: [],
      verdict: { etat: "vide", titre: "Aucun objet gardé", raisons: [] },
      peut_accepter: false,
      refus: "Aucun objet gardé : rien à essayer ni à récupérer",
    });
    rendreApp(`/projets/${LID}/essai`);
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
    ).toHaveAttribute("href", `/projets/${LID}/validation`);
    expect(mocks.instances).toHaveLength(0);
  });

  it("sans WebGL, le verdict et « Récupérer pour mon jeu » restent là", async () => {
    mocks.echec = true;
    servir();
    rendreApp(`/projets/${LID}/essai`);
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
    rendreApp(`/projets/${LID}/essai`);
    expect(
      await screen.findByText(
        `Absent de la scène : ${ESSAI.objets[0]!.nom} (fichier 3D illisible).`,
      ),
    ).toBeInTheDocument();
  });

  it("un fichier 3D disparu : l'objet manque à la scène, et l'écran le dit", async () => {
    const [premier, ...autres] = ESSAI.objets;
    servir({ ...ESSAI, objets: [{ ...premier!, modele: null }, ...autres] });
    rendreApp(`/projets/${LID}/essai`);
    expect(
      await screen.findByText(
        `Absent de la scène : ${premier!.nom} (fichier 3D illisible).`,
      ),
    ).toBeInTheDocument();
    const s = await scene();
    await waitFor(() =>
      expect(s.charger).toHaveBeenCalledWith(
        autres.map((o) => ({
          id: o.id,
          nom: o.nom,
          url: o.modele,
          position: o.position,
        })),
      ),
    );
  });
});
