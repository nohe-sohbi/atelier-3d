import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import type { Afficheur } from "../../components/afficheur3d/afficheur";
import type { ObjetValidation, ValidationVue } from "../../api/types";
import {
  AVIS_DEMANDE,
  LOT_ARCHIVE,
  LOT_ENTETE_ECHEC,
  LOT_ENTETE_OBJETS_A_LA_VALIDATION,
  LOT_ENTETE_VALIDATION,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  REFERENCES,
  VALIDATION,
  VALIDATION_AUCUN_GARDE,
  VALIDATION_AVIS,
  VALIDATION_AVIS_ECHEC,
  VALIDATION_AVIS_EN_COURS,
  VALIDATION_ECHEC,
  VALIDATION_JEU,
  VALIDATION_RIEN_DE_FABRIQUE,
  VALIDATION_TERMINEE,
  mockApi,
  reponseErreur,
  reponseRefus,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

// jsdom n'a pas de WebGL : l'afficheur est remplacé par un double qui note ce qu'on lui demande.
const mocks = vi.hoisted(() => ({
  instances: [] as Array<Record<string, unknown>>,
  echec: false,
}));
vi.mock("../../components/afficheur3d/afficheur", () => ({
  creerAfficheur: () => {
    if (mocks.echec) throw new Error("WebGL indisponible");
    const a = {
      charger: vi.fn().mockResolvedValue({
        largeur: 0.35,
        hauteur: 0.9,
        profondeur: 0.35,
        pied: 0,
        niveaux: 3,
      }),
      niveau: vi.fn(),
      mode: vi.fn(),
      lumiere: vi.fn(),
      reperes: vi.fn(),
      personnage: vi.fn(),
      tourner: vi.fn(),
      tournerDe: vi.fn(),
      recentrer: vi.fn(),
      pointage: vi.fn(),
      effacerPastilles: vi.fn(),
      detruire: vi.fn(),
      surPointage: null,
      surPastille: null,
      surArretRotation: null,
    };
    mocks.instances.push(a);
    return a;
  },
}));

const LID = LOT_ENTETE_VALIDATION.id;
const [NET, A_REGARDER] = VALIDATION.objets as [
  ObjetValidation,
  ObjetValidation,
];

let etat: ValidationVue;
function servir(
  extra: Record<string, unknown> = {},
  depart: ValidationVue = VALIDATION,
) {
  etat = structuredClone(depart);
  return mockApi({
    "GET /api/menu": MENU_VIDE,
    "GET /api/notifications": NOTIFICATIONS_VIDES,
    [`GET /api/lots/${LID}`]: LOT_ENTETE_VALIDATION,
    [`GET /api/lots/${LID}/validation`]: () => etat,
    ...extra,
  });
}
/** Applique une décision à l'état simulé et recalcule le résumé et la fin, comme le ferait le serveur (la fin vient
 *  du contrat : « Tout est validé » s'il reste un objet gardé, sinon « Aucun objet gardé »). */
function appliquer(
  id: number,
  nouvelEtat: ObjetValidation["etat"],
  decisionTexte: string | null = null,
) {
  const o = etat.objets.find((x) => x.id === id)!;
  o.etat = nouvelEtat;
  o.peut_annuler = nouvelEtat === "garde" || nouvelEtat === "jete";
  o.decision_texte =
    decisionTexte ??
    (nouvelEtat === "garde" ? "Gardé" : nouvelEtat === "jete" ? "Jeté" : null);
  const n = (e: string) => etat.objets.filter((x) => x.etat === e).length;
  const reste = [
    n("a_valider")
      ? `${n("a_valider")} objet${n("a_valider") > 1 ? "s" : ""} à valider`
      : "",
    n("en_fabrication") ? `${n("en_fabrication")} encore en fabrication` : "",
    n("look") ? `${n("look")} encore au Look` : "",
  ]
    .filter(Boolean)
    .join(", ");
  etat.resume = {
    total: etat.objets.length,
    a_valider: n("a_valider"),
    gardes: n("garde"),
    jetes: n("jete"),
    pas_prets: n("look") + n("en_fabrication"),
    texte: reste || null,
  };
  etat.termine = !reste;
  etat.fin = reste
    ? null
    : n("garde")
      ? VALIDATION_TERMINEE.fin
      : VALIDATION_AUCUN_GARDE.fin;
  return o;
}
const posts = <T extends { methode: string }>(appels: T[]) =>
  appels.filter((a) => a.methode === "POST");
/** Le panneau de décision d'un objet (la barre du téléphone répète ses boutons principaux). */
const panneau = (nom: string) => screen.getByRole("region", { name: nom });
const derniereInstance = () =>
  mocks.instances.at(-1) as unknown as Afficheur & {
    charger: ReturnType<typeof vi.fn>;
  };

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
});
beforeEach(() => {
  mocks.instances.length = 0;
  mocks.echec = false;
});
afterEach(() => vi.unstubAllGlobals());

async function ouvrir() {
  rendreApp(`/projets/${LID}/validation`);
  return screen.findByRole("heading", { level: 2, name: NET.nom });
}

describe("Validation", () => {
  it("ouvre le premier objet à valider : sa 3D, son verdict en mots simples, ses raisons", async () => {
    servir();
    await ouvrir();
    await waitFor(() =>
      expect(derniereInstance().charger).toHaveBeenCalledWith(NET.modele),
    );
    // Sans défaut : le verdict dit le compte des vérifications, sans réussite en plus.
    const verdict = within(
      screen.getByText("Prêt à garder").closest(".verdict") as HTMLElement,
    );
    expect(NET.verdict!.compte).toBe("10 réussies sur 10");
    expect(verdict.getByText("10 réussies sur 10")).toBeInTheDocument();
    expect(verdict.queryAllByRole("listitem")).toHaveLength(0);
    expect(screen.getByText(NET.source!)).toBeInTheDocument();
    // Un passage par la fabrication se compte « Fabrication n° », jamais « essai » (fiches/essai.md, R9), et la
    // ligne ne s'accorde pas avec le nom de l'objet : « Fabrication n° 1 · par Meshy, d'après ton look ».
    expect(NET.source).toMatch(/^Fabrication n° 1 · par /);
    expect(
      screen.getByText(/^\d+ crédits? · 1 fabrication$/),
    ).toBeInTheDocument();
    // La file : les deux objets, le premier est en cours.
    const file = within(screen.getByRole("list", { name: "Objets à valider" }));
    expect(file.getAllByRole("button")).toHaveLength(2);
    expect(file.getByRole("button", { name: NET.nom })).toHaveAttribute(
      "aria-current",
      "true",
    );
    // Le compte de ce qui reste à décider, le même qu'à l'Essai.
    expect(screen.getByText("2 objets à valider")).toBeInTheDocument();
  });

  it("un objet à regarder : le verdict est orange et met le défaut en premier", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    await u.click(screen.getByRole("button", { name: A_REGARDER.nom }));
    expect(
      await screen.findByRole("heading", { level: 2, name: A_REGARDER.nom }),
    ).toBeInTheDocument();
    const verdict = screen
      .getByText("À regarder avant de garder")
      .closest(".verdict") as HTMLElement;
    expect(verdict).toHaveClass("verdict--attention");
    const raisons = within(verdict).getAllByRole("listitem");
    expect(raisons).toHaveLength(1);
    expect(raisons[0]).toHaveTextContent("Des surfaces sont à l'envers");
    expect(raisons[0]).toHaveClass("est-ko");
    expect(within(verdict).getByText("4 réussies sur 5")).toBeInTheDocument();
    // Une nouvelle 3D est chargée pour cet objet.
    await waitFor(() => expect(mocks.instances.length).toBeGreaterThan(1));
  });

  it("les trois questions guident : « Non » propose quoi faire, trois « Oui » mettent « Garder » en avant", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    const guide = within(
      screen.getByRole("group", { name: "Regarde l'objet en 3 questions" }),
    );
    const reponse = (q: string, r: "Oui" | "Non") =>
      within(guide.getByRole("group", { name: q })).getByRole("button", {
        name: r,
      });

    await u.click(reponse("Tourne-le : tout est bien de chaque côté ?", "Non"));
    expect(guide.getByText(/pointe le défaut sur l'objet/)).toBeInTheDocument();
    await u.click(reponse("Ressemble-t-il à ton image ?", "Oui"));
    await u.click(reponse("La taille te paraît juste ?", "Oui"));
    expect(guide.getByText(/Suis la suggestion en orange/)).toBeInTheDocument();
    // « ✓ Garder », sans le nom du projet : les mêmes mots que la barre du téléphone.
    const garder = within(panneau(NET.nom)).getByRole("button", {
      name: "✓ Garder",
    });
    expect(garder).not.toHaveClass("est-conseille");

    await u.click(reponse("Tourne-le : tout est bien de chaque côté ?", "Oui"));
    expect(guide.getByText(/Tout te paraît bon/)).toBeInTheDocument();
    expect(garder).toHaveClass("est-conseille");
  });

  it("les décisions ne s'affichent qu'une fois : là où la barre « Décider » existe (téléphone, tablette), la fiche ne les répète pas, et leurs panneaux s'ouvrent depuis la barre", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    const barre = within(screen.getByRole("group", { name: "Décider" }));
    expect(barre.getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Jeter",
      "Refaire",
      "Corriger",
      "✓ Garder",
    ]);
    // Chaque décision de la fiche que la barre porte se retire là où la barre s'affiche (Validation.css, jusqu'à
    // 1 000 px de large) ; « Garder », « Corriger » et « Refaire » s'y disent avec les mêmes mots.
    const fiche = within(panneau(NET.nom));
    for (const [nom, declencheur] of [
      ["✓ Garder", (b: HTMLElement) => b],
      ["Corriger", (b: HTMLElement) => b.parentElement!],
      ["Refaire", (b: HTMLElement) => b.parentElement!],
      ["Jeter cet objet", (b: HTMLElement) => b],
    ] as const)
      expect(declencheur(fiche.getByRole("button", { name: nom }))).toHaveClass(
        "validation__declencheur",
      );
    // « Jeter » de la barre ouvre le panneau de la fiche, qui reste là, avec ses motifs.
    await u.click(barre.getByRole("button", { name: "Jeter" }));
    const jeter = within(fiche.getByRole("group", { name: "Jeter" }));
    expect(
      jeter.getByRole("button", { name: "Jeter l'objet" }),
    ).not.toHaveClass("validation__declencheur");
  });

  it("ouvert depuis la barre « Décider », un panneau vient lui-même à l'écran par son bas, où est ce qui confirme, et le focus y entre", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    const defiler = vi.mocked(Element.prototype.scrollIntoView);
    const barre = within(screen.getByRole("group", { name: "Décider" }));
    for (const [decision, confirmation] of [
      ["Jeter", "Jeter l'objet"],
      ["Refaire", "Revenir au Look"],
      ["Corriger", "Redessiner les looks · 12 crédits"],
    ] as const) {
      defiler.mockClear();
      await u.click(barre.getByRole("button", { name: decision }));
      const sous = within(panneau(NET.nom)).getByRole("group", {
        name: decision,
      });
      expect(
        within(sous).getByRole("button", { name: confirmation }),
      ).toBeInTheDocument();
      await waitFor(() => expect(sous).toHaveFocus());
      // Le panneau, pas toute la fiche (plus haute que l'écran d'un téléphone) : aligné par son bas, sa marge de
      // défilement le garde au-dessus de la barre et des onglets.
      expect(defiler.mock.contexts).toEqual([sous]);
      expect(defiler).toHaveBeenCalledWith(
        expect.objectContaining({ block: "end" }),
      );
    }
  });

  it("les liens d'aide pilotent la 3D : tourner tout seul, personnage à côté de l'objet", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    await waitFor(() => expect(derniereInstance().charger).toHaveBeenCalled());
    await u.click(
      screen.getByRole("button", { name: "Le faire tourner tout seul" }),
    );
    await waitFor(() =>
      expect(derniereInstance().tourner).toHaveBeenLastCalledWith(true),
    );
    await u.click(
      screen.getByRole("button", { name: "Le voir à côté d'un personnage" }),
    );
    await waitFor(() =>
      expect(derniereInstance().personnage).toHaveBeenLastCalledWith(true),
    );
    expect(
      screen.getByRole("button", { name: "Voir à côté d'un personnage" }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("garder : POST, notification avec « Annuler », l'objet suivant s'ouvre ; Annuler revient sur lui", async () => {
    const { appels } = servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: (
        init: RequestInit | undefined,
      ) => {
        const d = JSON.parse(String(init?.body)).decision as string;
        // Le serveur dit la décision, accordée avec l'objet.
        return d === "annuler"
          ? { ...appliquer(NET.id, "a_valider"), annonce: null }
          : {
              ...appliquer(NET.id, "garde"),
              annonce: `${NET.nom} gardée dans « ${VALIDATION.collection} »`,
            };
      },
    });
    const u = userEvent.setup();
    await ouvrir();
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "✓ Garder" }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      `${NET.nom} gardée dans « ${VALIDATION.collection} »`,
    );
    expect(appels.find((a) => a.methode === "POST")?.corps).toEqual({
      decision: "garder",
    });
    expect(
      await screen.findByRole("heading", { level: 2, name: A_REGARDER.nom }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: `${NET.nom} : Gardé` }),
    ).toBeInTheDocument();

    await u.click(
      within(screen.getByRole("status")).getByRole("button", {
        name: "Annuler",
      }),
    );
    expect(
      await screen.findByRole("heading", { level: 2, name: NET.nom }),
    ).toBeInTheDocument();
    expect(
      appels
        .filter((a) => a.methode === "POST")
        .map((a) => (a.corps as { decision: string }).decision),
    ).toEqual(["garder", "annuler"]);
  });

  it("garder un objet déjà gardé dans un autre onglet : « Déjà gardé à 10 h 12 », sans « Annuler » ; jeter, refusé, relit l'écran", async () => {
    const { appels } = servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: (
        init: RequestInit | undefined,
      ) => {
        const d = JSON.parse(String(init?.body)).decision as string;
        // Un autre onglet l'a gardé à 10 h 12 : la même décision répond sans erreur, la contraire est refusée.
        appliquer(NET.id, "garde");
        return d === "garder"
          ? {
              ...etat.objets.find((x) => x.id === NET.id)!,
              annonce: "Déjà gardé à 10 h 12",
              deja: true,
            }
          : reponseErreur(
              409,
              "Déjà gardé à 10 h 12 : reviens dessus pour le jeter",
            );
      },
    });
    const u = userEvent.setup();
    await ouvrir();
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "✓ Garder" }),
    );
    const annonce = await screen.findByRole("status");
    expect(annonce).toHaveTextContent("Déjà gardé à 10 h 12");
    // Rien n'a changé : il n'y a rien à annuler.
    expect(
      within(annonce).queryByRole("button", { name: "Annuler" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: `${NET.nom} : Gardé` }),
    ).toBeInTheDocument();
    expect(posts(appels)).toHaveLength(1);
  });

  it("jeter un objet déjà gardé dans un autre onglet : le refus dit quand, et l'écran se relit", async () => {
    servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: () => {
        // Gardé entre-temps dans un autre onglet : la décision contraire est refusée, avec l'heure.
        appliquer(NET.id, "garde");
        return reponseErreur(
          409,
          "Déjà gardé à 10 h 12 : reviens dessus pour le jeter",
        );
      },
    });
    const u = userEvent.setup();
    await ouvrir();
    await u.click(screen.getByRole("button", { name: "Jeter cet objet" }));
    const jeter = within(screen.getByRole("group", { name: "Jeter" }));
    await u.click(jeter.getByRole("button", { name: "Proportions" }));
    await u.click(jeter.getByRole("button", { name: "Jeter l'objet" }));
    expect(
      await screen.findByText(
        "Déjà gardé à 10 h 12 : reviens dessus pour le jeter",
      ),
    ).toBeInTheDocument();
    // L'écran s'est relu : la file montre l'objet gardé.
    expect(
      await screen.findByRole("button", { name: `${NET.nom} : Gardé` }),
    ).toBeInTheDocument();
  });

  it("un objet choisi dans la file pendant qu'une décision part reste à l'écran : la fin de la décision ne le reprend pas", async () => {
    const { fetchMock } = servir({
      [`POST /api/lots/${LID}/objets/${A_REGARDER.id}/decision`]: (
        init: RequestInit | undefined,
      ) =>
        JSON.parse(String(init?.body)).decision === "annuler"
          ? appliquer(A_REGARDER.id, "a_valider")
          : appliquer(A_REGARDER.id, "jete", "Jeté · Proportions"),
    });
    // « Annuler » attend le serveur tant que le test ne le libère pas.
    const repondre = fetchMock.getMockImplementation()!;
    let liberer = () => {};
    const retenue = new Promise<void>((r) => (liberer = r));
    fetchMock.mockImplementation(async (entree, init) => {
      if (String(init?.body).includes('"annuler"')) await retenue;
      return repondre(entree, init);
    });
    const u = userEvent.setup();
    await ouvrir();
    await u.click(screen.getByRole("button", { name: A_REGARDER.nom }));
    const fiche = within(panneau(A_REGARDER.nom));
    await u.click(fiche.getByRole("button", { name: "Jeter cet objet" }));
    await u.click(fiche.getByRole("button", { name: "Proportions" }));
    await u.click(fiche.getByRole("button", { name: "Jeter l'objet" }));
    // Jeté : l'écran passe à l'objet suivant, et l'annonce propose « Annuler ».
    await screen.findByRole("heading", { level: 2, name: NET.nom });
    await u.click(
      within(screen.getByRole("status")).getByRole("button", {
        name: "Annuler",
      }),
    );
    // Pendant que l'annulation part, « ✓ Garder » attend ; l'utilisateur choisit un objet dans la file.
    expect(
      within(panneau(NET.nom)).getByRole("button", { name: "✓ Garder" }),
    ).toBeDisabled();
    await u.click(screen.getByRole("button", { name: NET.nom }));
    liberer();
    // L'annulation finie, son objet est de nouveau à valider, et l'écran reste sur celui que l'utilisateur a choisi.
    expect(
      await screen.findByRole("button", { name: A_REGARDER.nom }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        within(panneau(NET.nom)).getByRole("button", { name: "✓ Garder" }),
      ).toBeEnabled(),
    );
    expect(
      screen.getByRole("heading", { level: 2, name: NET.nom }),
    ).toBeInTheDocument();
  });

  it("un objet choisi dans la file pendant que « ✓ Garder » part reste à l'écran ; l'annonce nomme l'objet gardé, et son « Annuler » vise celui-là", async () => {
    const annonce = `${NET.nom} gardée dans « ${VALIDATION.collection} »`;
    const { appels, fetchMock } = servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: (
        init: RequestInit | undefined,
      ) =>
        JSON.parse(String(init?.body)).decision === "annuler"
          ? { ...appliquer(NET.id, "a_valider"), annonce: null }
          : { ...appliquer(NET.id, "garde"), annonce },
    });
    // Un troisième objet à valider : celui que l'utilisateur choisit n'est pas l'objet suivant (A_REGARDER), où la
    // décision finie mènerait l'écran sans son choix.
    const tonneau = {
      ...structuredClone(NET),
      id: NET.id + 100,
      nom: "Tonneau",
    };
    etat.objets.push(tonneau);
    appliquer(tonneau.id, "a_valider");
    // « ✓ Garder » attend le serveur tant que le test ne le libère pas.
    const repondre = fetchMock.getMockImplementation()!;
    let liberer = () => {};
    const retenue = new Promise<void>((r) => (liberer = r));
    fetchMock.mockImplementation(async (entree, init) => {
      if (String(init?.body).includes('"garder"')) await retenue;
      return repondre(entree, init);
    });
    const u = userEvent.setup();
    await ouvrir();
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "✓ Garder" }),
    );
    // Pendant que la décision part, l'utilisateur choisit un autre objet dans la file.
    await u.click(screen.getByRole("button", { name: tonneau.nom }));
    await screen.findByRole("heading", { level: 2, name: tonneau.nom });
    liberer();
    // Gardé : l'annonce nomme l'objet gardé, et l'écran reste sur celui que l'utilisateur a choisi.
    expect(await screen.findByRole("status")).toHaveTextContent(annonce);
    await waitFor(() =>
      expect(
        within(panneau(tonneau.nom)).getByRole("button", { name: "✓ Garder" }),
      ).toBeEnabled(),
    );
    expect(
      screen.getByRole("heading", { level: 2, name: tonneau.nom }),
    ).toBeInTheDocument();
    // « Annuler » de l'annonce revient sur l'objet gardé, pas sur celui qui est à l'écran.
    await u.click(
      within(screen.getByRole("status")).getByRole("button", {
        name: "Annuler",
      }),
    );
    expect(
      await screen.findByRole("heading", { level: 2, name: NET.nom }),
    ).toBeInTheDocument();
    expect(posts(appels).map((a) => [a.chemin, a.corps])).toEqual([
      [`/api/lots/${LID}/objets/${NET.id}/decision`, { decision: "garder" }],
      [`/api/lots/${LID}/objets/${NET.id}/decision`, { decision: "annuler" }],
    ]);
  });

  it("jeter envoie le motif choisi ; quand tout est décidé, l'écran de fin propose l'Essai", async () => {
    const u = userEvent.setup();
    const { appels } = servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: () =>
        appliquer(NET.id, "garde"),
      [`POST /api/lots/${LID}/objets/${A_REGARDER.id}/decision`]: () =>
        appliquer(A_REGARDER.id, "jete"),
    });
    await ouvrir();
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "✓ Garder" }),
    );
    await screen.findByRole("heading", { level: 2, name: A_REGARDER.nom });
    await u.click(screen.getByRole("button", { name: "Jeter cet objet" }));
    const jeter = within(screen.getByRole("group", { name: "Jeter" }));
    await u.click(jeter.getByRole("button", { name: "Proportions" }));
    await u.click(jeter.getByRole("button", { name: "Jeter l'objet" }));

    const fin = await screen.findByRole("heading", { name: "Tout est validé" });
    expect(fin).toBeInTheDocument();
    expect(appels.filter((a) => a.methode === "POST").at(-1)?.corps).toEqual({
      decision: "jeter",
      motif: "proportions",
    });
    expect(screen.getByText(/1 objet gardé, 1 jeté/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Essayer les objets ensemble/ }),
    ).toHaveAttribute("href", `/projets/${LID}/essai`);
    expect(
      screen.getByRole("button", {
        name: `Revenir sur la décision : ${NET.nom}`,
      }),
    ).toBeInTheDocument();
  });

  it("« Revoir cet objet » (?objet=) ouvre cet objet, même quand tout est décidé ; une décision ramène à la fin", async () => {
    const u = userEvent.setup();
    servir({
      [`POST /api/lots/${LID}/objets/${A_REGARDER.id}/decision`]: () =>
        appliquer(A_REGARDER.id, "a_valider"),
    });
    appliquer(NET.id, "garde");
    appliquer(A_REGARDER.id, "jete");
    rendreApp(`/projets/${LID}/validation?objet=${A_REGARDER.id}`);

    expect(
      await screen.findByRole("heading", { level: 2, name: A_REGARDER.nom }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Tout est validé" }),
    ).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Revenir dessus" }));
    // L'objet repart à valider : l'écran reste sur lui, sans revenir à la fin.
    expect(
      await screen.findByRole("heading", { level: 2, name: A_REGARDER.nom }),
    ).toBeInTheDocument();
    expect(
      await within(panneau(A_REGARDER.nom)).findByRole("button", {
        name: "✓ Garder",
      }),
    ).toBeInTheDocument();
  });

  it("« Changer les looks » (?gardes=1) : les objets gardés seulement, chacun avec « Revenir dessus »", async () => {
    const u = userEvent.setup();
    const { appels } = servir({
      [`POST /api/lots/${LID}/objets/${A_REGARDER.id}/decision`]: () =>
        appliquer(A_REGARDER.id, "a_valider"),
    });
    // Tout est décidé : deux objets gardés, un jeté.
    const jete = { ...structuredClone(NET), id: NET.id + 100, nom: "Tonneau" };
    etat.objets.push(jete);
    appliquer(NET.id, "garde");
    appliquer(A_REGARDER.id, "garde");
    appliquer(jete.id, "jete");
    rendreApp(`/projets/${LID}/validation?gardes=1`);

    const file = within(
      await screen.findByRole("list", { name: "Objets gardés" }),
    );
    expect(
      file.getAllByRole("button").map((b) => b.getAttribute("aria-label")),
    ).toEqual([`${NET.nom} : Gardé`, `${A_REGARDER.nom} : Gardé`]);
    expect(
      screen.getByText(
        "Tes objets gardés : reviens sur l'un d'eux pour changer son look.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Tout est validé" }),
    ).not.toBeInTheDocument();
    // Chaque objet gardé, ouvert, porte « Revenir dessus ».
    await screen.findByRole("heading", { level: 2, name: NET.nom });
    expect(
      within(panneau(NET.nom)).getByRole("button", { name: "Revenir dessus" }),
    ).toBeInTheDocument();
    await u.click(
      file.getByRole("button", { name: `${A_REGARDER.nom} : Gardé` }),
    );
    await screen.findByRole("heading", { level: 2, name: A_REGARDER.nom });
    await u.click(
      within(panneau(A_REGARDER.nom)).getByRole("button", {
        name: "Revenir dessus",
      }),
    );
    // L'objet repart à valider : l'écran reste sur lui, avec ses décisions (dont refaire son look), et la file reprend
    // tous les objets.
    expect(
      await within(panneau(A_REGARDER.nom)).findByRole("button", {
        name: "✓ Garder",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: A_REGARDER.nom }),
    ).toBeInTheDocument();
    expect(posts(appels).at(-1)?.corps).toEqual({ decision: "annuler" });
    expect(
      within(
        screen.getByRole("list", { name: "Objets à valider" }),
      ).getAllByRole("button"),
    ).toHaveLength(3);
  });

  it("?gardes=1 sans objet gardé : la Validation telle quelle", async () => {
    servir();
    appliquer(NET.id, "jete");
    appliquer(A_REGARDER.id, "jete");
    rendreApp(`/projets/${LID}/validation?gardes=1`);
    expect(
      await screen.findByRole("heading", {
        name: VALIDATION_AUCUN_GARDE.fin!.titre,
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("list", { name: "Objets gardés" }),
    ).not.toBeInTheDocument();
  });

  it("corriger : une pastille posée sur la 3D ouvre sa ligne ; les remarques partent avec la demande", async () => {
    const { appels } = servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: () =>
        appliquer(NET.id, "look"),
    });
    const u = userEvent.setup();
    await ouvrir();
    await waitFor(() => expect(derniereInstance().charger).toHaveBeenCalled());
    const a = derniereInstance() as unknown as {
      surPointage: (n: number) => void;
    };
    // L'utilisateur touche l'objet : l'afficheur annonce la pastille 1.
    await waitFor(() => expect(a.surPointage).toBeTypeOf("function"));
    a.surPointage(1);
    const ligne = await screen.findByLabelText("Défaut 1");
    await u.type(ligne, "anse trop fine");
    await u.type(
      screen.getByLabelText("Tes remarques"),
      "terre cuite plus claire",
    );
    expect(
      screen.getByText(/4 nouveaux looks en tenant compte de tes remarques/),
    ).toHaveTextContent("12 crédits");
    await u.click(
      screen.getByRole("button", {
        name: "Redessiner les looks · 12 crédits",
      }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "4 nouveaux looks arrivent, avec tes remarques",
    );
    expect(appels.find((a) => a.methode === "POST")?.corps).toEqual({
      decision: "corriger",
      notes: ["anse trop fine"],
      texte: "terre cuite plus claire",
    });
    expect(
      within(screen.getByRole("status")).getByRole("link", {
        name: "Ouvrir le Look",
      }),
    ).toHaveAttribute("href", `/projets/${LID}/look`);
  });

  it("corriger : des remarques refusées se disent sous leur champ, avec la règle ; le champ s'arrête à 600 et compte", async () => {
    servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: () =>
        reponseRefus(422, {
          texte: "412 caractères au plus (450 aujourd'hui)",
        }),
    });
    const u = userEvent.setup();
    await ouvrir();
    await waitFor(() => expect(derniereInstance().charger).toHaveBeenCalled());
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "Corriger" }),
    );
    const remarques = screen.getByLabelText("Tes remarques");
    expect(remarques).toHaveAttribute("maxlength", "600");
    await u.type(remarques, "terre cuite plus claire");
    expect(screen.getByText("23/600")).toBeInTheDocument();
    await u.click(
      screen.getByRole("button", {
        name: "Redessiner les looks · 12 crédits",
      }),
    );
    const refus = await screen.findByText(
      "412 caractères au plus (450 aujourd'hui)",
    );
    expect(remarques).toHaveAttribute("aria-invalid", "true");
    expect(remarques.getAttribute("aria-describedby")).toContain(refus.id);
    await waitFor(() => expect(remarques).toHaveFocus());
    // Le refus vient d'un champ : il ne se répète pas sous les décisions.
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("corriger au-delà du plafond Meshy : « Redessiner les looks » le dit et ne se clique pas", async () => {
    const depasse = "dépasse ton plafond Meshy de 4";
    const depart = structuredClone(VALIDATION);
    depart.objets.find((o) => o.id === NET.id)!.correction_depasse = depasse;
    servir({}, depart);
    const u = userEvent.setup();
    await ouvrir();
    await waitFor(() => expect(derniereInstance().charger).toHaveBeenCalled());
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "Corriger" }),
    );
    await u.type(screen.getByLabelText("Tes remarques"), "plus claire");
    expect(
      screen.getByRole("button", {
        name: `Redessiner les looks · 12 crédits · ${depasse}`,
      }),
    ).toBeDisabled();
  });

  it("refaire ramène au Look sans rien dépenser ; un refus du serveur s'affiche tel quel", async () => {
    let refuser = true;
    const { appels } = servir({
      [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: () =>
        refuser
          ? reponseErreur(409, "Refaire : cet objet n'est pas à valider")
          : appliquer(NET.id, "look"),
    });
    const u = userEvent.setup();
    await ouvrir();
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "Refaire" }),
    );
    expect(screen.getByText(/Gratuit : rien n'est refait/)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Revenir au Look" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Refaire : cet objet n'est pas à valider",
    );
    refuser = false;
    await u.click(screen.getByRole("button", { name: "Revenir au Look" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      `${NET.nom} retourne au Look`,
    );
    expect(appels.filter((a) => a.methode === "POST")).toHaveLength(2);
  });

  it.each([
    {
      cas: "des remarques refusées, sous leur champ",
      refus: "593 caractères au plus (594 aujourd'hui)",
      reponse: () =>
        reponseRefus(422, {
          texte: "593 caractères au plus (594 aujourd'hui)",
        }),
      decider: async (
        u: ReturnType<typeof userEvent.setup>,
        fiche: ReturnType<typeof within>,
      ) => {
        await u.click(fiche.getByRole("button", { name: "Corriger" }));
        await u.type(
          fiche.getByLabelText("Tes remarques"),
          "anses plus épaisses",
        );
        await u.click(
          fiche.getByRole("button", {
            name: "Redessiner les looks · 12 crédits",
          }),
        );
      },
    },
    {
      cas: "un refus sous les décisions",
      refus: "Refaire : cet objet n'est pas à valider",
      reponse: () =>
        reponseErreur(409, "Refaire : cet objet n'est pas à valider"),
      decider: async (
        u: ReturnType<typeof userEvent.setup>,
        fiche: ReturnType<typeof within>,
      ) => {
        await u.click(fiche.getByRole("button", { name: "Refaire" }));
        await u.click(fiche.getByRole("button", { name: "Revenir au Look" }));
      },
    },
  ])(
    "le refus d'une décision ne se dit que sur la fiche de son objet ($cas) : ni sur celle d'un objet choisi pendant qu'elle partait, ni sur la sienne rouverte",
    async ({ refus, reponse, decider }) => {
      const { fetchMock } = servir({
        [`POST /api/lots/${LID}/objets/${NET.id}/decision`]: reponse,
      });
      // La décision attend le serveur tant que le test ne la libère pas.
      const repondre = fetchMock.getMockImplementation()!;
      let liberer = () => {};
      const retenue = new Promise<void>((r) => (liberer = r));
      fetchMock.mockImplementation(async (entree, init) => {
        if (init?.method === "POST") await retenue;
        return repondre(entree, init);
      });
      const u = userEvent.setup();
      await ouvrir();
      await decider(u, within(panneau(NET.nom)));
      // Pendant qu'elle part, l'utilisateur choisit un autre objet dans la file, et ouvre ses remarques.
      await u.click(screen.getByRole("button", { name: A_REGARDER.nom }));
      await screen.findByRole("heading", { level: 2, name: A_REGARDER.nom });
      const autre = within(panneau(A_REGARDER.nom));
      await u.click(autre.getByRole("button", { name: "Corriger" }));
      liberer();
      // La décision refusée, rien ne s'en dit sur la fiche de l'objet choisi entre-temps.
      await waitFor(() =>
        expect(autre.getByRole("button", { name: "✓ Garder" })).toBeEnabled(),
      );
      expect(screen.queryByText(refus)).not.toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      expect(autre.getByLabelText("Tes remarques")).not.toHaveAttribute(
        "aria-invalid",
      );
      // Rouverte, la fiche de l'objet décidé repart de zéro : ses remarques sont vides, sans refus.
      await u.click(screen.getByRole("button", { name: NET.nom }));
      await screen.findByRole("heading", { level: 2, name: NET.nom });
      const sienne = within(panneau(NET.nom));
      await u.click(sienne.getByRole("button", { name: "Corriger" }));
      expect(sienne.getByLabelText("Tes remarques")).toHaveValue("");
      expect(sienne.getByLabelText("Tes remarques")).not.toHaveAttribute(
        "aria-invalid",
      );
      expect(screen.queryByText(refus)).not.toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    },
  );

  it("un objet fait par script ne se corrige pas : l'écran renvoie vers « Refaire »", async () => {
    servir();
    etat.objets[0] = {
      ...NET,
      voie: "code",
      peut_corriger: false,
      credits_correction: 0,
    };
    const u = userEvent.setup();
    await ouvrir();
    await u.click(
      within(panneau(NET.nom)).getByRole("button", { name: "Corriger" }),
    );
    expect(screen.getByText(/se règle par ses versions/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^Redessiner les looks/ }),
    ).not.toBeInTheDocument();
  });

  it("sans WebGL : le message le dit, les vues et les vérifications restent", async () => {
    mocks.echec = true;
    servir();
    const u = userEvent.setup();
    await ouvrir();
    expect(
      await screen.findByText(/La 3D ne peut pas s'afficher ici/),
    ).toBeInTheDocument();
    await u.click(screen.getByRole("tab", { name: /Vérifications/ }));
    expect(screen.getByText("Forme fermée, sans trou")).toBeInTheDocument();
    // Les vues manquent : l'avis ne se demande pas, et l'onglet dit pourquoi.
    await u.click(screen.getByRole("tab", { name: "Avis de l'IA" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      /^Il manque des vues de l'objet : /,
    );
    expect(
      screen.queryByRole("button", { name: /Demander l'avis de l'IA/ }),
    ).not.toBeInTheDocument();
  });

  it("un projet sans objet fabriqué renvoie vers la Fabrication, sans rien inventer", async () => {
    servir({
      [`GET /api/lots/${LID}/validation`]: {
        ...VALIDATION,
        objets: [],
        resume: {
          total: 0,
          a_valider: 0,
          gardes: 0,
          jetes: 0,
          pas_prets: 0,
          texte: null,
        },
        fin: null,
      },
    });
    rendreApp(`/projets/${LID}/validation`);
    expect(
      await screen.findByText("Rien à valider pour l'instant"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "← Voir la fabrication" }),
    ).toHaveAttribute("href", `/projets/${LID}/fabrication`);
  });
  it("un projet resté à l'étape Objets, ouvert par un vieux favori : « Rien à valider pour l'instant » sous le bandeau d'étape, sans vignette, sans fiche, sans vue 3D", async () => {
    const id = LOT_ENTETE_OBJETS_A_LA_VALIDATION.id;
    // L'API ne rend que les objets qui ont une fabrication : ici, aucun.
    expect(VALIDATION_RIEN_DE_FABRIQUE.objets).toEqual([]);
    mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
      [`GET /api/lots/${id}`]: LOT_ENTETE_OBJETS_A_LA_VALIDATION,
      [`GET /api/lots/${id}/validation`]: VALIDATION_RIEN_DE_FABRIQUE,
    });
    rendreApp(`/lots/${id}/revue`);
    expect(
      await screen.findByText("Rien à valider pour l'instant"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Le projet en est à l'étape 1, Objets."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Aller à l'étape en cours" }),
    ).toHaveAttribute("href", `/projets/${id}/objets`);
    // Rien d'inventé : ni vignettes « ? », ni « Retourné au Look », ni fiche, ni vue 3D, ni « Précédent ».
    expect(
      screen.queryByRole("list", { name: "Objets à valider" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/au Look|Le fichier 3D de cet objet/),
    ).not.toBeInTheDocument();
    for (const nom of ["Précédent", "Suivant"])
      expect(
        screen.queryByRole("button", { name: nom }),
      ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("group", { name: "Décider" }),
    ).not.toBeInTheDocument();
    expect(mocks.instances).toHaveLength(0);
  });

  it("un objet en échec n'est ni à valider ni en fabrication : sa vignette le dit, le compte aussi", async () => {
    const id = VALIDATION_ECHEC.lot_id;
    mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
      [`GET /api/lots/${id}`]: LOT_ENTETE_ECHEC,
      [`GET /api/lots/${id}/validation`]: VALIDATION_ECHEC,
    });
    rendreApp(`/projets/${id}/validation`);
    const o = VALIDATION_ECHEC.objets.find((x) => x.etat === "en_echec")!;
    const vignette = await screen.findByRole("button", {
      name: `${o.nom} : En échec`,
    });
    expect(vignette).toBeDisabled();
    expect(VALIDATION_ECHEC.resume.texte).toBe("1 en échec");
    expect(screen.getByText("1 en échec")).toBeInTheDocument();
    // Rien à décider sur lui ici : ni les trois questions, ni la barre des décisions.
    for (const nom of ["Regarde l'objet en 3 questions", "Décider"])
      expect(
        screen.queryByRole("group", { name: nom }),
      ).not.toBeInTheDocument();
  });

  it("le verdict et l'onglet « Vérifications » disent le même compte ; taille, sol et centrage y sont des lignes", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    const v = NET.verifications!;
    expect(NET.verdict!.compte).toBe(v.compte);
    await u.click(
      screen.getByRole("tab", {
        name: `Vérifications ${v.reussies}/${v.total}`,
      }),
    );
    const onglet = within(screen.getByRole("tabpanel"));
    expect(onglet.getByText(v.compte)).toBeInTheDocument();
    expect(onglet.getAllByRole("listitem")).toHaveLength(v.total);
    for (const l of v.lignes)
      expect(onglet.getByText(l.texte)).toBeInTheDocument();
    expect(onglet.getAllByText(/^Taille : /)).toHaveLength(1);
    expect(onglet.getAllByText("Posé au sol")).toHaveLength(1);
    expect(onglet.getAllByText("Centré sur son point d'ancrage")).toHaveLength(
      1,
    );
    // Le détail technique reste à côté de la ligne.
    expect(onglet.getByText("· à 0,3 cm près")).toBeInTheDocument();
  });

  it("l'essai accepté : « Revenir dessus » pose d'abord la question ; « Annuler » n'envoie rien, la confirmation oui", async () => {
    const [garde] = VALIDATION_JEU.objets as [ObjetValidation];
    const { appels } = servir(
      {
        [`POST /api/lots/${LID}/objets/${garde.id}/decision`]: () => {
          const o = appliquer(garde.id, "a_valider");
          etat.confirmation_retour = null;
          return o;
        },
      },
      VALIDATION_JEU,
    );
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/validation`);
    await screen.findByRole("heading", { name: "Tout est validé" });
    const revenir = () =>
      screen.getByRole("button", {
        name: `Revenir sur la décision : ${garde.nom}`,
      });

    await u.click(revenir());
    const question = await screen.findByRole("dialog");
    expect(question).toHaveTextContent(
      "L'essai accepté sera à refaire. Revenir dessus ?",
    );
    await u.click(within(question).getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(posts(appels)).toHaveLength(0);

    await u.click(revenir());
    await u.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Revenir dessus",
      }),
    );
    expect(
      await screen.findByRole("heading", { level: 2, name: garde.nom }),
    ).toBeInTheDocument();
    expect(posts(appels).map((a) => a.corps)).toEqual([
      { decision: "annuler", confirme: true },
    ]);
    expect(
      await within(panneau(garde.nom)).findByRole("button", {
        name: "✓ Garder",
      }),
    ).toBeInTheDocument();
  });

  it("un objet jeté montre son motif : « Jeté · Proportions », à la fin comme sur sa fiche", async () => {
    const jete = VALIDATION_JEU.objets.find((o) => o.etat === "jete")!;
    expect(jete.decision_texte).toBe("Jeté · Proportions");
    servir({}, VALIDATION_JEU);
    rendreApp(`/projets/${LID}/validation`);
    const bilan = within(
      (await screen.findByText(jete.nom)).closest("li") as HTMLElement,
    );
    expect(bilan.getByText("Jeté · Proportions")).toBeInTheDocument();
  });

  it("un objet jeté peut repartir par l'autre façon : « Refaire par IA · 42 crédits » dit sa question et ses prix ; son histoire se lit", async () => {
    const jete = VALIDATION_JEU.objets.find((o) => o.etat === "jete")!;
    // Le contrat : un objet fait par IA, sans script pour lui, n'a rien à proposer, et son histoire tient en une ligne.
    expect(jete.actions).toEqual([]);
    expect(jete.histoire).toEqual([
      { numero: 1, facon: "par Meshy", devenue: "jetée · Proportions" },
    ]);
    const texte = "Refaire par IA · 42 crédits";
    const question = `« ${jete.nom} » repart par IA : 4 images maintenant (12 crédits), puis l'objet (30 crédits) quand tu lances sa fabrication. Le projet revient au Look.`;
    const adresse = `/api/lots/${LID}/objets/${jete.id}/facon`;
    // Dérivé du contrat (même forme) : le même objet, fait par script, refait une fois avant d'être jeté.
    const vue: ValidationVue = {
      ...VALIDATION_JEU,
      objets: VALIDATION_JEU.objets.map((o) =>
        o.id === jete.id
          ? {
              ...o,
              voie: "code",
              actions: [
                {
                  texte,
                  post: adresse,
                  corps: { voie: "ia" },
                  confirmation: question,
                  puis: `/projets/${LID}/look`,
                },
              ],
              histoire: [
                { numero: 1, facon: "par script", devenue: "remplacée" },
                {
                  numero: 2,
                  facon: "par script",
                  devenue: "jetée · Proportions",
                },
              ],
            }
          : o,
      ),
    };
    const { appels } = servir(
      {
        [`POST ${adresse}`]: { tache_id: 5 },
        [`GET /api/lots/${LID}/references`]: REFERENCES,
      },
      vue,
    );
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/validation?objet=${jete.id}`);
    await screen.findByRole("heading", { level: 2, name: jete.nom });
    // Son histoire : chaque fabrication, sa façon, ce qu'elle est devenue.
    const histoire = within(
      screen.getByRole("list", { name: `Fabrications de ${jete.nom}` }),
    );
    expect(
      histoire.getAllByRole("listitem").map((li) => li.textContent),
    ).toEqual([
      "Fabrication n° 1 par script : remplacée",
      "Fabrication n° 2 par script : jetée · Proportions",
    ]);
    // Le bouton dit son prix ; sa question dit ce qui se paie maintenant et ce qui se paiera au lancement.
    await u.click(screen.getByRole("button", { name: texte }));
    const fenetre = within(await screen.findByRole("dialog", { name: texte }));
    expect(fenetre.getByText(question)).toBeInTheDocument();
    expect(question).toMatch(
      /4 images maintenant \(12 crédits\), puis l'objet \(30 crédits\)/,
    );
    expect(posts(appels)).toEqual([]);
    await u.click(fenetre.getByRole("button", { name: texte }));
    await waitFor(() => expect(posts(appels)).toHaveLength(1));
    expect(posts(appels)[0]!.chemin).toBe(adresse);
    expect(posts(appels)[0]!.corps).toEqual({ voie: "ia", confirme: true });
    // Le projet revient au Look avec lui.
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
  });

  it("tout décidé, le bilan propose aussi l'autre façon d'un objet jeté : son prix, puis sa question avant que rien ne parte", async () => {
    const jete = VALIDATION_JEU.objets.find((o) => o.etat === "jete")!;
    const garde = VALIDATION_JEU.objets.find((o) => o.etat === "garde")!;
    const texte = "Refaire par IA · 42 crédits";
    const question = `« ${jete.nom} » repart par IA : 4 images maintenant (12 crédits), puis l'objet (30 crédits) quand tu lances sa fabrication. Le projet revient au Look.`;
    const adresse = `/api/lots/${LID}/objets/${jete.id}/facon`;
    // Dérivé du contrat (même forme) : l'objet jeté, fait par script, peut repartir par IA.
    const vue: ValidationVue = {
      ...VALIDATION_JEU,
      objets: VALIDATION_JEU.objets.map((o) =>
        o.id === jete.id
          ? {
              ...o,
              voie: "code",
              actions: [
                {
                  texte,
                  post: adresse,
                  corps: { voie: "ia", prix: 42 },
                  confirmation: question,
                  puis: `/projets/${LID}/look`,
                },
              ],
            }
          : o,
      ),
    };
    const { appels } = servir(
      {
        [`POST ${adresse}`]: { tache_id: 5 },
        [`GET /api/lots/${LID}/references`]: REFERENCES,
      },
      vue,
    );
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/validation`);
    await screen.findByRole("heading", { name: "Tout est validé" });
    // Sur la ligne de l'objet jeté, après « Revenir dessus » : le bouton, avec son prix. L'objet gardé n'en a pas.
    const ligne = (nom: string) =>
      within(screen.getByText(nom).closest("li") as HTMLElement);
    const boutons = (nom: string) =>
      ligne(nom)
        .getAllByRole("button")
        .map((b) => b.textContent);
    expect(boutons(jete.nom)).toEqual(["Revenir dessus", texte]);
    expect(boutons(garde.nom)).toEqual(["Revenir dessus"]);
    const refaire = ligne(jete.nom).getByRole("button", {
      name: `${texte} : ${jete.nom}`,
    });
    // Sa question d'abord, comme sur sa fiche : « Annuler » n'envoie rien.
    await u.click(refaire);
    let fenetre = within(await screen.findByRole("dialog", { name: texte }));
    expect(fenetre.getByText(question)).toBeInTheDocument();
    await u.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(posts(appels)).toEqual([]);
    // Le oui : l'objet repart par IA, au prix du bouton, et le Look s'ouvre.
    await u.click(refaire);
    fenetre = within(await screen.findByRole("dialog", { name: texte }));
    await u.click(fenetre.getByRole("button", { name: texte }));
    await waitFor(() => expect(posts(appels)).toHaveLength(1));
    expect(posts(appels)[0]!.chemin).toBe(adresse);
    expect(posts(appels)[0]!.corps).toEqual({
      voie: "ia",
      prix: 42,
      confirme: true,
    });
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
  });

  it.each([
    [true, "42 crédits (simulé) · 1 fabrication"],
    [false, "42 crédits · 1 fabrication"],
  ])(
    "« Détails techniques » : une dépense faite en simulé le dit (simulé : %s)",
    async (simule, attendu) => {
      // Dérivé du contrat (même forme) : la même fabrication, faite par Meshy simulé ou par le vrai.
      const vue: ValidationVue = {
        ...VALIDATION,
        objets: VALIDATION.objets.map((o) =>
          o.id === NET.id
            ? { ...o, faits: { ...o.faits!, credits_simules: simule } }
            : o,
        ),
      };
      servir({}, vue);
      rendreApp(`/projets/${LID}/validation?objet=${NET.id}`);
      await screen.findByRole("heading", { level: 2, name: NET.nom });
      const cout = screen.getByText("Coût").nextElementSibling;
      expect(cout).toHaveTextContent(attendu);
      expect(cout?.textContent).toBe(attendu);
    },
  );

  it("le refus de changer de façon se dit près du bouton, tel quel", async () => {
    const jete = VALIDATION_JEU.objets.find((o) => o.etat === "jete")!;
    const texte = "Refaire par IA · 42 crédits";
    const adresse = `/api/lots/${LID}/objets/${jete.id}/facon`;
    const refus =
      "un travail tourne pour cet objet : attends qu'il finisse pour changer de façon";
    // Dérivé du contrat (même forme) : l'objet jeté, fait par script.
    const vue: ValidationVue = {
      ...VALIDATION_JEU,
      objets: VALIDATION_JEU.objets.map((o) =>
        o.id === jete.id
          ? {
              ...o,
              voie: "code",
              actions: [
                {
                  texte,
                  post: adresse,
                  corps: { voie: "ia" },
                  confirmation: "Question",
                  puis: `/projets/${LID}/look`,
                },
              ],
            }
          : o,
      ),
    };
    servir({ [`POST ${adresse}`]: () => reponseErreur(409, refus) }, vue);
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/validation?objet=${jete.id}`);
    await screen.findByRole("heading", { level: 2, name: jete.nom });
    await u.click(screen.getByRole("button", { name: texte }));
    await u.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: texte,
      }),
    );
    expect(await screen.findByText(refus)).toHaveAttribute("role", "alert");
    // Refusé, l'écran reste sur l'objet.
    expect(
      screen.getByRole("heading", { level: 2, name: jete.nom }),
    ).toBeInTheDocument();
  });

  it("« Demander l'avis de l'IA · simulé, gratuit » : l'attente, puis ce qui va, ce qui cloche et le conseil, marqués « simulé »", async () => {
    const [garde] = VALIDATION_JEU.objets as [ObjetValidation];
    let vue: ValidationVue = VALIDATION_JEU;
    const { appels } = mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
      [`GET /api/lots/${LID}`]: LOT_ENTETE_VALIDATION,
      [`GET /api/lots/${LID}/validation`]: () => vue,
      [`POST /api/lots/${LID}/objets/${garde.id}/avis`]: () => {
        vue = VALIDATION_AVIS_EN_COURS;
        return AVIS_DEMANDE;
      },
    });
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/validation?objet=${garde.id}`);
    await screen.findByRole("heading", { level: 2, name: garde.nom });
    await u.click(screen.getByRole("tab", { name: "Avis de l'IA" }));
    await u.click(
      screen.getByRole("button", {
        name: "Demander l'avis de l'IA · simulé, gratuit",
      }),
    );
    expect(
      await screen.findByText("L'IA regarde les 5 vues de l'objet…"),
    ).toBeInTheDocument();
    expect(posts(appels).map((a) => a.chemin)).toEqual([
      `/api/lots/${LID}/objets/${garde.id}/avis`,
    ]);

    // Le worker a rangé l'avis : l'écran, qui suit la demande, le montre.
    vue = VALIDATION_AVIS;
    const avis = VALIDATION_AVIS.objets[0]!.avis!;
    expect(
      await screen.findByText(avis.conseil!, {}, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(screen.getByText("simulé")).toBeInTheDocument();
    expect(
      within(screen.getByRole("list", { name: "Ce qui va" }))
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(avis.va);
    expect(
      within(screen.getByRole("list", { name: "Ce qui cloche" }))
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(avis.cloche);
    expect(
      screen.getByText(
        "Avis indicatif, c'est toi qui décides · simulé, gratuit",
      ),
    ).toBeInTheDocument();
    expect(posts(appels)).toHaveLength(1);
  });

  it("un avis en échec dit pourquoi et propose « Réessayer », avec son prix", async () => {
    const enEchec = VALIDATION_AVIS_ECHEC.objets.find(
      (o) => o.avis?.etat === "echec",
    )!;
    const { appels } = servir(
      {
        [`POST /api/lots/${LID}/objets/${enEchec.id}/avis`]: AVIS_DEMANDE,
      },
      VALIDATION_AVIS_ECHEC,
    );
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/validation?objet=${enEchec.id}`);
    await screen.findByRole("heading", { level: 2, name: enEchec.nom });
    await u.click(screen.getByRole("tab", { name: "Avis de l'IA" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "L'avis de l'IA n'a pas pu être demandé : Claude ne répond pas",
    );
    await u.click(
      screen.getByRole("button", { name: "Réessayer · simulé, gratuit" }),
    );
    await waitFor(() =>
      expect(posts(appels).map((a) => a.chemin)).toEqual([
        `/api/lots/${LID}/objets/${enEchec.id}/avis`,
      ]),
    );
  });

  it("tout jeté : « Aucun objet gardé », « Revenir dessus » et « Archiver ce projet », rien n'invite à essayer", async () => {
    const { appels } = servir(
      { [`POST /api/lots/${LID}/archiver`]: LOT_ARCHIVE },
      VALIDATION_AUCUN_GARDE,
    );
    const u = userEvent.setup();
    rendreApp(`/projets/${LID}/validation`);
    expect(
      await screen.findByRole("heading", { name: "Aucun objet gardé" }),
    ).toBeInTheDocument();
    for (const o of VALIDATION_AUCUN_GARDE.objets)
      expect(
        screen.getByRole("button", {
          name: `Revenir sur la décision : ${o.nom}`,
        }),
      ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Essayer/ })).toBeNull();

    const lectures = () =>
      appels.filter(
        (a) =>
          a.methode === "GET" && a.chemin === `/api/lots/${LID}/validation`,
      ).length;
    const avant = lectures();
    await u.click(screen.getByRole("button", { name: "Archiver ce projet" }));
    await waitFor(() =>
      expect(posts(appels).map((a) => a.chemin)).toEqual([
        `/api/lots/${LID}/archiver`,
      ]),
    );
    // Le projet archivé, l'écran se relit.
    await waitFor(() => expect(lectures()).toBeGreaterThan(avant));
  });
});

describe("Validation au clavier", () => {
  it("l'objet 3D prend le focus et tourne avec les flèches gauche et droite ; les autres touches gardent leur rôle", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    const vue = await screen.findByRole("img", {
      name: `${NET.nom} en 3D : glisse pour tourner, pince pour zoomer ; flèches gauche et droite pour tourner au clavier`,
    });
    // Prête, la vue est dans l'ordre du clavier.
    await waitFor(() => expect(vue).toHaveAttribute("tabindex", "0"));
    const a = derniereInstance() as unknown as {
      tournerDe: ReturnType<typeof vi.fn>;
    };
    vue.focus();
    expect(vue).toHaveFocus();
    await u.keyboard("{ArrowLeft}");
    expect(a.tournerDe).toHaveBeenLastCalledWith(15);
    await u.keyboard("{ArrowRight}{ArrowRight}");
    expect(a.tournerDe).toHaveBeenLastCalledWith(-15);
    expect(a.tournerDe).toHaveBeenCalledTimes(3);
    await u.keyboard("{ArrowUp}{Enter}a");
    expect(a.tournerDe).toHaveBeenCalledTimes(3);
  });

  it("sans WebGL, la vue n'entre pas dans l'ordre du clavier", async () => {
    mocks.echec = true;
    servir();
    await ouvrir();
    expect(
      await screen.findByText(/La 3D ne peut pas s'afficher ici/),
    ).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /en 3D/ })).not.toHaveAttribute(
      "tabindex",
    );
  });

  it("« Pointer un défaut » sans toucher l'objet : « Décrire le défaut sans pointer » ouvre « Corriger » sur « Tes remarques »", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    await waitFor(() => expect(derniereInstance().charger).toHaveBeenCalled());
    const a = derniereInstance() as unknown as {
      pointage: ReturnType<typeof vi.fn>;
    };
    await u.click(
      await screen.findByRole("button", { name: "＋ Pointer un défaut" }),
    );
    await waitFor(() => expect(a.pointage).toHaveBeenLastCalledWith(true));
    expect(
      screen.getByText("Touche l'objet, là où ça ne va pas"),
    ).toBeVisible();
    await u.click(
      screen.getByRole("button", { name: "Décrire le défaut sans pointer" }),
    );
    // Plus de pointage : le défaut se dit en mots, sans point sur l'objet, dans le panneau « Corriger ».
    await waitFor(() => expect(a.pointage).toHaveBeenLastCalledWith(false));
    expect(
      screen.queryByRole("button", { name: "Décrire le défaut sans pointer" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Corriger" })).toBeVisible();
    await waitFor(() =>
      expect(screen.getByLabelText("Tes remarques")).toHaveFocus(),
    );
    expect(screen.queryByLabelText("Défaut 1")).not.toBeInTheDocument();
  });
});

describe("Validation · l'objet en texte", () => {
  // Les milliers sont séparés comme à l'écran, par une espace fine insécable.
  const triangles = (n: number) =>
    `${new Intl.NumberFormat("fr-FR").format(n)} triangles`;
  it("sous la 3D, « L'objet en texte » dit sa taille et ce que la vue montre, et suit ce qu'on change", async () => {
    servir();
    const u = userEvent.setup();
    await ouvrir();
    await waitFor(() => expect(derniereInstance().charger).toHaveBeenCalled());
    const repli = await screen.findByText("L'objet en texte");
    await u.click(repli);
    const texte = () =>
      Array.from(repli.closest("details")!.querySelectorAll("li")).map(
        (l) => l.textContent,
      );
    expect(NET.faits!.dimensions_m).toEqual([0.35, 0.35, 0.9]);
    await waitFor(() =>
      expect(texte()).toEqual([
        `${NET.nom} · 0,90 m de haut, 0,35 m de large, 0,35 m de profondeur`,
        "Affichage : Texturé · Tel qu'il sera dans le jeu",
        `Niveau de détail : 1 sur 3 · ${triangles(NET.faits!.tris.lod0!)}`,
      ]),
    );
    // Le personnage à côté, puis un autre niveau de détail : le texte suit la vue.
    await u.click(
      screen.getByRole("button", { name: "Voir à côté d'un personnage" }),
    );
    await u.click(screen.getByRole("button", { name: /^Détail 2/ }));
    expect(texte()).toEqual([
      `${NET.nom} · 0,90 m de haut, 0,35 m de large, 0,35 m de profondeur`,
      "Affichage : Texturé · Tel qu'il sera dans le jeu",
      `Niveau de détail : 2 sur 3 · ${triangles(NET.faits!.tris.lod1!)}`,
      "À côté d'un personnage de 1,75 m, pour l'échelle",
    ]);
    // Un lecteur d'écran l'entend sur la vue 3D elle-même.
    expect(
      screen.getByRole("img", { name: new RegExp(`^${NET.nom} en 3D`) }),
    ).toHaveAccessibleDescription(
      expect.stringContaining("0,90 m de haut, 0,35 m de large"),
    );
  });

  it("sans WebGL, l'objet en texte garde sa taille", async () => {
    mocks.echec = true;
    servir();
    await ouvrir();
    const repli = await screen.findByText("L'objet en texte");
    expect(repli.closest("details")).toHaveTextContent(
      `${NET.nom} · 0,90 m de haut, 0,35 m de large, 0,35 m de profondeur`,
    );
    expect(repli.closest("details")).not.toHaveTextContent("Affichage");
  });
});
