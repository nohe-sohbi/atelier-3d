import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  APPAREIL_ACCEPTE,
  ESTIMATION_PROPOSITION,
  LOTS_VIDES,
  MENU_DEMANDE_ACCES,
  MENU_REMPLI,
  MENU_VIDE,
  NOTIFICATIONS,
  NOTIFICATIONS_VIDES,
  REGLAGES,
  STYLES,
  TACHES_RECENTES,
  mockApi,
  reponseErreur,
} from "../test/api-mock";
import { rendreApp } from "../test/rendre";
import { PERIODE_TRAVAIL_MS } from "./EnTete";

beforeEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});
afterEach(() => vi.unstubAllGlobals());

describe("En-tête", () => {
  it("lit /api/menu : badges non nuls, crédits restants et crédits utilisés", async () => {
    const { appels } = mockApi({
      "GET /api/menu": MENU_REMPLI,
      "GET /api/notifications": NOTIFICATIONS,
    });
    rendreApp("/");
    const menu = within(
      screen.getByRole("navigation", { name: "Menu principal" }),
    );

    expect(await menu.findByText("3")).toBeInTheDocument();
    expect(
      within(menu.getByRole("link", { name: /Projets/ })).getByText("3"),
    ).toBeInTheDocument();
    // La barre d'onglets du téléphone porte les mêmes badges.
    const onglets = within(
      screen.getByRole("navigation", { name: "Menu du téléphone" }),
    );
    expect(
      within(onglets.getByRole("link", { name: /Projets/ })).getByText("3"),
    ).toBeInTheDocument();

    // Le compteur dit le solde restant en toutes lettres, simulé compris, au doigt comme à la souris ; la jauge dit
    // ce qui est utilisé (60 sur 1 000).
    expect(MENU_REMPLI.credits!.texte).toBe("940 crédits (simulé)");
    expect(screen.getByText("940 crédits (simulé)")).toBeVisible();
    const jauge = screen.getByRole("progressbar", {
      name: "Crédits Meshy utilisés",
    });
    expect(jauge).toHaveAttribute("aria-valuenow", "60");
    expect(jauge).toHaveAttribute("aria-valuemax", "1000");
    // Le solde vient du simulateur : l'écran le dit.
    expect(screen.getByText(/solde simulé/)).toBeInTheDocument();
    expect(appels.some((a) => a.chemin === "/api/menu")).toBe(true);
  });

  it("le compteur de crédits suit une dépense sans recharger la page, tant que l'app travaille", async () => {
    // L'app travaille : le menu le dit, et l'en-tête le relit à intervalle court. Une dépense part entre deux
    // lectures (les 4 images d'un objet, 12 crédits).
    let credits = { ...MENU_REMPLI.credits!, restants: 1000, utilises: 0 };
    credits.texte = "1\u202f000 crédits (simulé)";
    const { appels } = mockApi({
      "GET /api/menu": () => ({
        ...MENU_REMPLI,
        credits,
        travail_en_cours: true,
      }),
      "GET /api/notifications": NOTIFICATIONS,
    });
    rendreApp("/");
    expect(await screen.findByText(/^1.000 crédits \(simulé\)$/)).toBeVisible();
    const lectures = () =>
      appels.filter((a) => a.chemin === "/api/menu").length;
    const avant = lectures();
    credits = {
      ...credits,
      restants: 988,
      utilises: 12,
      texte: "988 crédits (simulé)",
    };
    // Sans rien toucher : l'en-tête se relit de lui-même et montre le nouveau solde.
    expect(
      await screen.findByText(
        "988 crédits (simulé)",
        {},
        { timeout: PERIODE_TRAVAIL_MS + 2000 },
      ),
    ).toBeVisible();
    expect(lectures()).toBeGreaterThan(avant);
  });

  it("quand l'app ne travaille pas, le menu ne se relit pas à intervalle court", async () => {
    const { appels } = mockApi({
      "GET /api/menu": { ...MENU_REMPLI, travail_en_cours: false },
      "GET /api/notifications": NOTIFICATIONS,
    });
    rendreApp("/");
    await screen.findByText("940 crédits (simulé)");
    const lectures = () =>
      appels.filter((a) => a.chemin === "/api/menu").length;
    const avant = lectures();
    await new Promise((r) => setTimeout(r, PERIODE_TRAVAIL_MS + 500));
    expect(lectures()).toBe(avant);
  });

  it("sans badge : aucun badge n'est affiché", async () => {
    mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
    });
    rendreApp("/");
    await screen.findByText(/Renouvelés le 1er novembre/);
    const menu = within(
      screen.getByRole("navigation", { name: "Menu principal" }),
    );
    expect(menu.queryByText("0")).not.toBeInTheDocument();
    expect(menu.getByRole("link", { name: "Projets" })).toHaveTextContent(
      /^Projets$/,
    );
  });

  it("signale une erreur de chargement sans inventer de chiffre", async () => {
    mockApi({
      "GET /api/menu": () => reponseErreur(500, "Panne"),
      "GET /api/notifications": NOTIFICATIONS_VIDES,
    });
    rendreApp("/");
    expect(
      await screen.findByText(/Menu non chargé : Panne/),
    ).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
  });

  it("dit « Solde Meshy non lu » quand l'API renvoie credits: null, sans chiffre inventé", async () => {
    mockApi({
      "GET /api/menu": { ...MENU_VIDE, credits: null },
      "GET /api/notifications": NOTIFICATIONS_VIDES,
    });
    rendreApp("/");
    expect(
      await screen.findByText("Solde Meshy non lu (voir Réglages)"),
    ).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", { name: "Crédits Meshy utilisés" }),
    ).toHaveAttribute("aria-valuenow", "0");
  });

  it.each([
    ["/lots/nouveau", "Créer"],
    ["/projets", "Projets"],
    ["/projets/12/objets", "Projets"],
    ["/styles", "Styles"],
  ])("%s : seul « %s » est l'entrée en cours", async (chemin, libelle) => {
    mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
    });
    rendreApp(chemin);
    for (const nom of ["Menu principal", "Menu du téléphone"]) {
      const liens = within(
        screen.getByRole("navigation", { name: nom }),
      ).getAllByRole("link");
      expect(
        liens
          .filter((l) => l.getAttribute("aria-current") === "page")
          .map((l) => l.textContent),
      ).toEqual([libelle]);
    }
    await screen.findByText(/Renouvelés le 1er novembre/);
  });

  it("le menu du téléphone propose les mêmes trois entrées que l'ordinateur", async () => {
    mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
    });
    rendreApp("/");
    const noms = (nav: string) =>
      within(screen.getByRole("navigation", { name: nav }))
        .getAllByRole("link")
        .map((l) => l.textContent);
    expect(noms("Menu du téléphone")).toEqual(noms("Menu principal"));
    expect(noms("Menu principal")).toEqual(["Créer", "Projets", "Styles"]);
    await screen.findByText(/Renouvelés le 1er novembre/);
  });

  it("le bouton de thème passe du clair au sombre, et le choix est gardé", async () => {
    mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await utilisateur.click(
      screen.getByRole("button", { name: "Activer le mode sombre" }),
    );
    expect(document.documentElement.dataset.theme).toBe("sombre");
    expect(localStorage.getItem("theme-atelier")).toBe("sombre");
    await utilisateur.click(
      screen.getByRole("button", { name: "Activer le mode clair" }),
    );
    expect(document.documentElement.dataset.theme).toBe("clair");
    await screen.findByText(/Renouvelés le 1er novembre/);
  });

  it("la loupe ouvre le champ de recherche, qui garde son nom accessible", async () => {
    mockApi({
      "GET /api/menu": MENU_VIDE,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    const loupe = screen.getByRole("button", { name: "Rechercher" });
    expect(loupe).toHaveAttribute("aria-expanded", "false");
    await utilisateur.click(loupe);
    expect(loupe).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByRole("combobox", { name: "Rechercher partout" }),
    ).toBeInTheDocument();
    await screen.findByText(/Renouvelés le 1er novembre/);
  });

  it("sur l'ordinateur, une demande d'accès se montre sous l'en-tête de chaque page, avec « Accepter » et « Refuser »", async () => {
    const demande =
      "Un appareil demande l'accès : 192.168.1.42 · Safari sur iPhone";
    let menu = MENU_DEMANDE_ACCES;
    const { appels } = mockApi({
      "GET /api/menu": () => menu,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
      "GET /api/reglages": REGLAGES,
      "GET /api/worker/taches": TACHES_RECENTES,
      "POST /api/appareils/1/accepter": () => {
        menu = MENU_VIDE;
        return APPAREIL_ACCEPTE;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const bandeau = (await screen.findByText(demande)).closest(
      ".bandeau",
    ) as HTMLElement;
    expect(
      within(bandeau).getByRole("button", {
        name: "Refuser : 192.168.1.42 · Safari sur iPhone",
      }),
    ).toBeInTheDocument();
    await utilisateur.click(
      within(bandeau).getByRole("button", {
        name: "Accepter : 192.168.1.42 · Safari sur iPhone",
      }),
    );
    expect(
      appels.some(
        (a) => a.methode === "POST" && a.chemin === "/api/appareils/1/accepter",
      ),
    ).toBe(true);
    // Accepté : l'en-tête se relit, la demande n'y est plus.
    await waitFor(() =>
      expect(screen.queryByText(demande)).not.toBeInTheDocument(),
    );
  });

  it("à l'accueil, la demande d'accès ne se dit qu'une fois, sous l'en-tête ; les autres bandeaux restent à l'accueil", async () => {
    mockApi({
      "GET /api/menu": MENU_DEMANDE_ACCES,
      "GET /api/notifications": NOTIFICATIONS_VIDES,
      "GET /api/styles": STYLES,
      "GET /api/lots": LOTS_VIDES,
      "POST /api/lots/estimation-proposition": ESTIMATION_PROPOSITION,
    });
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    const demandes = await screen.findAllByText(
      "Un appareil demande l'accès : 192.168.1.42 · Safari sur iPhone",
    );
    expect(demandes).toHaveLength(1);
    // Sous l'en-tête, comme sur chaque page.
    expect(demandes[0]!.closest(".demandes-d-acces")).not.toBeNull();
    expect(
      await screen.findByText(
        "Blender est introuvable : rien ne peut être fabriqué",
      ),
    ).toBeInTheDocument();
  });
});
