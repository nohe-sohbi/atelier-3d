import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ESTIMATION_PROPOSITION,
  LOTS_A_TOI,
  LOTS_VIDES,
  LOT_CREE,
  MENU_NE_FABRIQUE_PLUS,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJETS_VIDES,
  REGLAGES,
  RELANCE_DEMANDEE,
  STYLES,
  TACHES_RECENTES,
  mockApi,
  reponseErreur,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
  "GET /api/lots": LOTS_VIDES,
  "POST /api/lots/estimation-proposition": ESTIMATION_PROPOSITION,
};

afterEach(() => vi.unstubAllGlobals());

describe("Créer", () => {
  it("propose le formulaire : une phrase, un style prêt déjà choisi, et un bouton qui attend la phrase", async () => {
    mockApi(BASE);
    rendreApp("/");
    expect(
      screen.getByRole("heading", { level: 1, name: "Que veux-tu créer ?" }),
    ).toBeInTheDocument();
    const styles = within(
      await screen.findByRole("radiogroup", { name: "Style" }),
    );
    const prets = STYLES.styles.filter((s) => s.etat === "valide");
    expect(styles.getAllByRole("radio")).toHaveLength(prets.length);
    expect(
      styles.getByRole("radio", { name: new RegExp(prets[0]!.nom) }),
    ).toBeChecked();
    // Le style se choisit par son nom et sa version, comptée à partir de 1 ; jamais par son code.
    expect(styles.getByText("Rome antique stylisée · v1")).toBeInTheDocument();
    expect(styles.queryByText(/rome-stylise/)).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    ).toBeDisabled();
  });

  it("« Proposer les objets » dit son prix avant le clic, donné par l'API pour la phrase et le style, la flèche au bout", async () => {
    expect(ESTIMATION_PROPOSITION.proposer).toBe(
      "Proposer les objets · simulé, gratuit",
    );
    const { appels } = mockApi(BASE);
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.type(screen.getByLabelText("Ta demande"), "Une lanterne");
    expect(
      await screen.findByRole("button", {
        name: "Proposer les objets · simulé, gratuit →",
      }),
    ).toBeEnabled();
    // Le prix suit ce qui est tapé et le style choisi : l'API le chiffre, rien n'est enregistré.
    await waitFor(() =>
      expect(
        appels
          .filter((a) => a.chemin === "/api/lots/estimation-proposition")
          .at(-1)?.corps,
      ).toEqual({
        besoin: "Une lanterne",
        style_id: STYLES.styles.find((s) => s.etat === "valide")!.id,
      }),
    );
    expect(appels.some((a) => a.chemin === "/api/lots")).toBe(false);
  });

  it("crée le projet avec la phrase et le style, demande la liste d'objets, puis ouvre l'écran Objets", async () => {
    const { appels } = mockApi({
      ...BASE,
      "POST /api/lots": LOT_CREE,
      [`POST /api/lots/${LOT_CREE.id}/proposition`]: { tache_id: 7 },
      [`GET /api/lots/${LOT_CREE.id}`]: LOT_CREE,
      [`GET /api/lots/${LOT_CREE.id}/objets`]: OBJETS_VIDES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.type(
      screen.getByLabelText("Ta demande"),
      "  Des tonneaux et des caisses  ",
    );
    await utilisateur.click(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    );

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Ta demande et ton style",
      }),
    ).toBeInTheDocument();
    const creation = appels.find(
      (a) => a.methode === "POST" && a.chemin === "/api/lots",
    );
    expect(creation?.corps).toEqual({
      besoin: "Des tonneaux et des caisses",
      style_id: STYLES.styles.find((s) => s.etat === "valide")!.id,
    });
    expect(
      appels.filter(
        (a) =>
          a.methode === "POST" &&
          a.chemin === `/api/lots/${LOT_CREE.id}/proposition`,
      ),
    ).toHaveLength(1);
  });

  it("dit l'erreur du serveur et reste sur le formulaire", async () => {
    mockApi({
      ...BASE,
      "POST /api/lots": () => reponseErreur(500, "Disque plein"),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.type(screen.getByLabelText("Ta demande"), "Une lanterne");
    await utilisateur.click(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    );
    expect(await screen.findByText(/Disque plein/)).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "Que veux-tu créer ?" }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Proposer les objets/ }),
      ).toBeEnabled(),
    );
  });

  it("sans style prêt : l'écran le dit et renvoie vers Styles, sans rien inventer", async () => {
    mockApi({
      ...BASE,
      "GET /api/styles": {
        ...STYLES,
        styles: STYLES.styles.map((s) => ({
          ...s,
          etat: "brouillon" as const,
        })),
      },
    });
    rendreApp("/");
    expect(await screen.findByText(/Aucun style prêt/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Crée ou valide un style/ }),
    ).toHaveAttribute("href", "/styles");
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    ).toBeDisabled();
  });

  it("met « À toi de jouer » avant le formulaire : les premiers projets qui attendent un geste, ceux que dit l'API", async () => {
    const { appels } = mockApi({ ...BASE, "GET /api/lots": LOTS_A_TOI });
    rendreApp("/");
    const section = within(
      await screen.findByRole("region", { name: "À toi de jouer" }),
    );
    // Le même groupe que la pastille « Projets » du menu : rien n'est recompté ici.
    expect(
      appels
        .filter((a) => a.methode === "GET" && a.chemin.startsWith("/api/lots"))
        .map((a) => a.chemin),
    ).toEqual(["/api/lots?groupe=a_toi"]);
    expect(LOTS_A_TOI.lots.length).toBeGreaterThan(3);
    expect(LOTS_A_TOI.lots.every((l) => l.a_toi)).toBe(true);
    const montres = LOTS_A_TOI.lots.slice(0, 3);
    const liens = section.getAllByRole("link");
    expect(liens).toHaveLength(montres.length);
    montres.forEach((l, i) => {
      expect(liens[i]).toHaveAttribute("href", l.lien);
      expect(liens[i]).toHaveTextContent(l.statut);
    });
    // Un projet dont un objet est en échec attend un geste : il y est, et mène à sa Fabrication.
    const echec = montres.find((l) => l.ton === "echec")!;
    expect(echec.statut).toBe("1 objet en échec");
    expect(
      section.getByRole("link", { name: new RegExp(echec.statut) }),
    ).toHaveAttribute("href", `/projets/${echec.id}/fabrication`);
    const titres = screen.getAllByRole("heading").map((h) => h.textContent);
    expect(titres.indexOf("À toi de jouer")).toBeLessThan(
      titres.indexOf("Que veux-tu créer ?"),
    );
  });

  it("aucun projet n'attend : pas de « À toi de jouer »", async () => {
    mockApi(BASE);
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    expect(
      screen.queryByRole("heading", { name: "À toi de jouer" }),
    ).not.toBeInTheDocument();
  });

  it("Blender introuvable : un bandeau le dit avant tout, et « Régler » ouvre Réglages", async () => {
    // Le menu du contrat vient d'une machine sans Blender : il porte ce bandeau.
    expect(MENU_VIDE.bandeaux.map((b) => b.texte)).toEqual([
      "Blender est introuvable : rien ne peut être fabriqué",
    ]);
    mockApi({
      ...BASE,
      "GET /api/reglages": REGLAGES,
      "GET /api/worker/taches": TACHES_RECENTES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    const bandeau = await screen.findByText(
      "Blender est introuvable : rien ne peut être fabriqué",
    );
    expect(bandeau).toHaveAttribute("role", "status");
    // Avant le formulaire, dans la page.
    const titre = screen.getByRole("heading", { level: 1 });
    expect(
      bandeau.compareDocumentPosition(titre) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      screen.queryByText("L'app ne fabrique plus"),
    ).not.toBeInTheDocument();
    const regler = screen.getByRole("link", { name: "Régler" });
    expect(regler).toHaveAttribute("href", "/reglages");
    await utilisateur.click(regler);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Réglages" }),
    ).toBeInTheDocument();
  });

  it("sans rien à dire, l'accueil n'a aucun bandeau", async () => {
    mockApi({ ...BASE, "GET /api/menu": { ...MENU_VIDE, bandeaux: [] } });
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    expect(
      screen.queryByText(/Blender est introuvable/),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("« L'app ne fabrique plus » : « Relancer » envoie la demande, le dit, et le bandeau disparaît quand elle refabrique", async () => {
    let menu = MENU_NE_FABRIQUE_PLUS;
    let refabrique = false;
    const { appels } = mockApi({
      ...BASE,
      "GET /api/menu": () => {
        // Le lanceur relance le travail de fond un instant après la demande : le menu suivant ne le dit plus.
        if (refabrique)
          menu = {
            ...MENU_NE_FABRIQUE_PLUS,
            bandeaux: MENU_NE_FABRIQUE_PLUS.bandeaux.filter(
              (b) => b.id !== "ne_fabrique_plus",
            ),
          };
        return menu;
      },
      "POST /api/worker/relancer": RELANCE_DEMANDEE,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    const message = await screen.findByText("L'app ne fabrique plus");
    expect(message).toHaveAttribute("role", "alert");
    expect(
      screen.getByText("Blender est introuvable : rien ne peut être fabriqué"),
    ).toBeInTheDocument();
    const relancer = screen.getByRole("button", {
      name: "Relancer la fabrication",
    });
    expect(relancer).toHaveTextContent("Relancer");

    await utilisateur.click(relancer);
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.methode === "POST" && a.chemin === "/api/worker/relancer",
        ),
      ).toBe(true),
    );
    // Tant qu'elle n'est pas repartie, l'écran dit que c'est demandé.
    expect(
      await screen.findByText("C'est demandé : l'app repart dans un instant."),
    ).toHaveAttribute("role", "status");
    expect(screen.getByText("L'app ne fabrique plus")).toBeInTheDocument();
    // Elle refabrique : à la relecture suivante, le bandeau n'y est plus ; celui de Blender reste.
    refabrique = true;
    await waitFor(
      () =>
        expect(
          screen.queryByText("L'app ne fabrique plus"),
        ).not.toBeInTheDocument(),
      { timeout: 4000 },
    );
    expect(
      screen.getByText("Blender est introuvable : rien ne peut être fabriqué"),
    ).toBeInTheDocument();
  });

  it("« Relancer » refusé : le bandeau dit pourquoi", async () => {
    mockApi({
      ...BASE,
      "GET /api/menu": MENU_NE_FABRIQUE_PLUS,
      "POST /api/worker/relancer": () =>
        reponseErreur(500, "Erreur interne : voir le journal de l'API"),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await utilisateur.click(
      await screen.findByRole("button", { name: "Relancer la fabrication" }),
    );
    expect(
      await screen.findByText("Erreur interne : voir le journal de l'API"),
    ).toHaveAttribute("role", "alert");
    expect(
      screen.queryByText("C'est demandé : l'app repart dans un instant."),
    ).not.toBeInTheDocument();
  });

  it("« Réessayer » après un échec renvoie la même demande, sans la retaper : le texte et le style choisi sont gardés", async () => {
    let pannes = 1;
    const { appels } = mockApi({
      ...BASE,
      "POST /api/lots": () =>
        pannes-- > 0
          ? reponseErreur(500, "Erreur interne : voir le journal de l'API")
          : LOT_CREE,
      [`POST /api/lots/${LOT_CREE.id}/proposition`]: { tache_id: 7 },
      [`GET /api/lots/${LOT_CREE.id}`]: LOT_CREE,
      [`GET /api/lots/${LOT_CREE.id}/objets`]: OBJETS_VIDES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    const demande = screen.getByLabelText("Ta demande");
    await utilisateur.type(demande, "Des tonneaux et des caisses");
    await utilisateur.click(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    );
    expect(
      await screen.findByText("Erreur interne : voir le journal de l'API"),
    ).toBeInTheDocument();
    // Rien de ce qui a été tapé n'est perdu.
    expect(demande).toHaveValue("Des tonneaux et des caisses");
    const style = STYLES.styles.find((x) => x.etat === "valide")!;
    expect(
      screen.getByRole("radio", { name: new RegExp(style.nom) }),
    ).toBeChecked();

    // « Réessayer » : la même demande repart, telle quelle.
    // Il renvoie la même demande : il dit le même prix que « Proposer les objets ».
    await utilisateur.click(
      await screen.findByRole("button", {
        name: ESTIMATION_PROPOSITION.reessayer,
      }),
    );
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Ta demande et ton style",
      }),
    ).toBeInTheDocument();
    const creations = appels.filter(
      (a) => a.methode === "POST" && a.chemin === "/api/lots",
    );
    expect(creations).toHaveLength(2);
    expect(creations[1]!.corps).toEqual(creations[0]!.corps);
    expect(creations[1]!.corps).toEqual({
      besoin: "Des tonneaux et des caisses",
      style_id: style.id,
    });
  });

  it("le projet créé, la demande de liste échoue : « Réessayer » redemande la liste sans créer un second projet", async () => {
    let pannes = 1;
    const { appels } = mockApi({
      ...BASE,
      "POST /api/lots": LOT_CREE,
      [`POST /api/lots/${LOT_CREE.id}/proposition`]: () =>
        pannes-- > 0
          ? reponseErreur(409, "une proposition est déjà en cours")
          : { tache_id: 7 },
      [`GET /api/lots/${LOT_CREE.id}`]: LOT_CREE,
      [`GET /api/lots/${LOT_CREE.id}/objets`]: OBJETS_VIDES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.type(screen.getByLabelText("Ta demande"), "Des caisses");
    await utilisateur.click(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    );
    await screen.findByText("une proposition est déjà en cours");
    // Il renvoie la même demande : il dit le même prix que « Proposer les objets ».
    await utilisateur.click(
      await screen.findByRole("button", {
        name: ESTIMATION_PROPOSITION.reessayer,
      }),
    );
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Ta demande et ton style",
      }),
    ).toBeInTheDocument();
    // Les envois (le prix de la demande, lu avant le clic, n'en est pas un).
    const posts = appels
      .filter(
        (a) =>
          a.methode === "POST" &&
          a.chemin !== "/api/lots/estimation-proposition",
      )
      .map((a) => a.chemin);
    expect(posts).toEqual([
      "/api/lots",
      `/api/lots/${LOT_CREE.id}/proposition`,
      `/api/lots/${LOT_CREE.id}/proposition`,
    ]);
  });

  it("la lecture de l'écran échoue : « Réessayer » relit l'écran, et la demande tapée entre-temps est gardée", async () => {
    let pannes = 1;
    const { appels } = mockApi({
      ...BASE,
      "GET /api/styles": () =>
        pannes-- > 0 ? reponseErreur(500, "Styles illisibles") : STYLES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByText("Styles illisibles");
    await utilisateur.type(screen.getByLabelText("Ta demande"), "Des amphores");
    await utilisateur.click(screen.getByRole("button", { name: "Réessayer" }));
    await screen.findByRole("radio", {
      name: new RegExp(STYLES.styles.find((x) => x.etat === "valide")!.nom),
    });
    expect(screen.getByLabelText("Ta demande")).toHaveValue("Des amphores");
    expect(appels.some((a) => a.methode === "POST")).toBe(false);
  });
  it("la demande tapée se garde : l'écran quitté puis rouvert (une page rechargée) la rend telle quelle ; le projet créé, elle s'efface", async () => {
    mockApi({
      ...BASE,
      "POST /api/lots": LOT_CREE,
      [`POST /api/lots/${LOT_CREE.id}/proposition`]: { tache_id: 7 },
      [`GET /api/lots/${LOT_CREE.id}`]: LOT_CREE,
      [`GET /api/lots/${LOT_CREE.id}/objets`]: OBJETS_VIDES,
    });
    const utilisateur = userEvent.setup();
    const { unmount } = rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.type(
      screen.getByLabelText("Ta demande"),
      "Des lanternes pour un phare",
    );
    unmount();
    rendreApp("/");
    expect(await screen.findByLabelText("Ta demande")).toHaveValue(
      "Des lanternes pour un phare",
    );
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.click(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    );
    await screen.findByRole("heading", {
      level: 2,
      name: "Ta demande et ton style",
    });
    // Le projet créé et sa liste demandée : la demande a servi, son brouillon s'efface.
    expect(window.localStorage.getItem("atelier.brouillon.creer")).toBeNull();
  });
});
