import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  StyleDetail,
  StyleEnvoye,
  StyleModifie,
  Tache,
} from "../../api/types";
import {
  ESTIMATION_PLANCHE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  PLANCHE_LANCEE,
  PALETTE_DES_IMAGES,
  STYLES,
  STYLE_CREE,
  STYLE_DETAIL,
  STYLE_PLANCHE,
  TACHE_ECHOUEE,
  TACHE_TERMINEE,
  mockApi,
  reponseErreur,
  reponseRefus,
} from "../../test/api-mock";
import { rendreApp, routeurDeTest } from "../../test/rendre";
import { lireDimensions, slug } from "./commun";

afterEach(() => vi.unstubAllGlobals());

const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
  [`GET /api/styles/${STYLE_DETAIL.id}`]: STYLE_DETAIL,
  "GET /api/styles/estimation-planche": ESTIMATION_PLANCHE,
};

/* Un style créé puis sa planche simulée, la tâche terminée et une tâche échouée : tout vient du contrat
   (vraie API, vrai passage du worker). */
const SID = STYLE_PLANCHE.id;
const IMAGES = STYLE_PLANCHE.planche;
/** La page Styles avec, en plus du pilote, le style brouillon et sa planche. */
const AVEC_PLANCHE = {
  ...BASE,
  "GET /api/styles": { styles: [...STYLES.styles, STYLE_PLANCHE] },
  [`GET /api/styles/${SID}`]: STYLE_PLANCHE,
};

describe("Styles", () => {
  it("liste les styles et ouvre le premier, avec palette, budgets libellés et versions depuis l'API", async () => {
    mockApi(BASE);
    rendreApp("/styles");
    expect(
      screen.getByRole("heading", { level: 1, name: "Styles" }),
    ).toBeInTheDocument();
    const carte = await screen.findByRole("button", {
      name: /Rome antique stylisée/,
    });
    // Le premier style s'ouvre juste après le chargement de la liste.
    await waitFor(() => expect(carte).toHaveAttribute("aria-pressed", "true"));
    expect(within(carte).getByText("Actif")).toBeInTheDocument();
    // Le style se nomme par son nom et sa version, comptée à partir de 1 ; son code ne s'affiche pas.
    expect(
      within(carte).getByText("Rome antique stylisée · v1"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/rome-stylise-v0/)).not.toBeInTheDocument();
    expect(within(carte).getByText("Aucun objet")).toBeInTheDocument();

    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Rome antique stylisée · v1",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("Petit objet")).toBeInTheDocument();
    expect(
      screen.getByText(/2[\s\u202f\u00a0]000 triangles/),
    ).toBeInTheDocument();
    expect(screen.getByText(/512 px\/m/)).toBeInTheDocument();
    expect(
      screen.getByText("Aucune image validée pour ce style"),
    ).toBeInTheDocument();
    expect(screen.getByText("v1")).toBeInTheDocument();
    expect(screen.queryByText("v0")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Dupliquer en v2" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Modifier" })).toBeEnabled();
    // Palette : une nuance par couleur du style, jamais inventée
    expect(screen.getAllByText(/^#[0-9A-F]{6}$/)).toHaveLength(
      STYLE_DETAIL.palette.length,
    );
  });

  it("sans style : état vide et bouton Nouveau style", async () => {
    mockApi({ ...BASE, "GET /api/styles": { styles: [] } });
    rendreApp("/styles");
    expect(
      await screen.findByText("Aucun style pour l'instant"),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: "Nouveau style" }).length,
    ).toBeGreaterThan(0);
  });

  it("erreur d'API : message et Réessayer, rien d'inventé", async () => {
    mockApi({ ...BASE, "GET /api/styles": () => reponseErreur(500, "Panne") });
    rendreApp("/styles");
    expect(await screen.findByRole("alert")).toHaveTextContent("Panne");
    expect(
      screen.getByRole("button", { name: "Réessayer" }),
    ).toBeInTheDocument();
  });

  it("Modifier est désactivé quand un projet utilise la version", async () => {
    mockApi({
      ...BASE,
      [`GET /api/styles/${STYLE_DETAIL.id}`]: {
        ...STYLE_DETAIL,
        peut_modifier: false,
        lots: [{ id: 1, nom: "Lot A" }],
      },
    });
    rendreApp("/styles");
    expect(
      await screen.findByRole("button", { name: "Modifier" }),
    ).toBeDisabled();
    expect(screen.getByText(/utilisé par 1 projet/)).toBeInTheDocument();
  });

  it("Nouveau style : tes images d'inspiration proposent la palette, tu la retouches, elle part telle quelle", async () => {
    let envoye: StyleEnvoye | null = null;
    const { appels } = mockApi({
      ...BASE,
      "POST /api/styles/palette": PALETTE_DES_IMAGES,
      "POST /api/styles": (init: RequestInit | undefined) => {
        envoye = JSON.parse(String(init?.body)) as StyleEnvoye;
        return STYLE_CREE;
      },
      [`POST /api/styles/${STYLE_CREE.id}/inspirations`]: {
        inspirations: ["inspiration.png"],
      },
      [`POST /api/styles/${STYLE_CREE.id}/planche`]: PLANCHE_LANCEE,
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: TACHE_TERMINEE,
      [`GET /api/styles/${STYLE_CREE.id}`]: STYLE_PLANCHE,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = screen.getByRole("dialog", { name: "Nouveau style" });
    await utilisateur.type(within(fenetre).getByLabelText("Nom"), "Forêt");
    // Les images viennent avant la palette : les déposer la remplit.
    const image = new File(["png"], "inspiration.png", { type: "image/png" });
    await utilisateur.upload(
      within(fenetre).getByLabelText("Choisir des images d'inspiration"),
      image,
    );
    expect(
      await within(fenetre).findByText(
        /Tirée de ton image : retouche une couleur/,
      ),
    ).toBeInTheDocument();
    const noms = within(fenetre).getAllByLabelText(/^Nom de la couleur/);
    expect(noms.map((n) => (n as HTMLInputElement).value)).toEqual(
      PALETTE_DES_IMAGES.palette.map((c) => c.nom),
    );
    // Tu la retouches : un nom changé, une couleur retirée.
    await utilisateur.clear(noms[0]!);
    await utilisateur.type(noms[0]!, "fer forgé");
    await utilisateur.click(
      within(fenetre).getByRole("button", {
        name: `Retirer ${PALETTE_DES_IMAGES.palette.at(-1)!.nom}`,
      }),
    );
    // Changer les budgets de référence n'écrase plus ta palette.
    await utilisateur.selectOptions(
      within(fenetre).getByLabelText("Budgets et échelle"),
      "vide",
    );
    await utilisateur.selectOptions(
      within(fenetre).getByLabelText("Budgets et échelle"),
      String(STYLE_DETAIL.id),
    );
    expect(
      within(fenetre).getAllByLabelText(/^Nom de la couleur/),
    ).toHaveLength(PALETTE_DES_IMAGES.palette.length - 1);
    expect(within(fenetre).getByLabelText("Nom de la couleur 1")).toHaveValue(
      "fer forgé",
    );
    await utilisateur.click(
      within(fenetre).getByRole("button", {
        name: /Dessiner la première planche/,
      }),
    );
    await waitFor(() => expect(envoye).not.toBeNull());
    const attendu = Object.fromEntries(
      PALETTE_DES_IMAGES.palette
        .slice(0, -1)
        .map((c, i) => [i === 0 ? "fer forgé" : c.nom, c.hex]),
    );
    expect(envoye!.palette).toEqual(attendu);
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.chemin === `/api/styles/${STYLE_CREE.id}/inspirations`,
        ),
      ).toBe(true),
    );
  });

  it("Nouveau style : un fichier que la palette refuse n'est pas déposé avec le style ; le refus se dit sous le champ des images", async () => {
    const { appels } = mockApi({
      ...BASE,
      "POST /api/styles/palette": reponseErreur(
        422,
        "une des images n'est pas lisible (.png, .jpg, .webp attendus)",
      ),
      "POST /api/styles": STYLE_CREE,
      [`POST /api/styles/${STYLE_CREE.id}/planche`]: PLANCHE_LANCEE,
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: TACHE_TERMINEE,
      [`GET /api/styles/${STYLE_CREE.id}`]: STYLE_PLANCHE,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = screen.getByRole("dialog", { name: "Nouveau style" });
    await utilisateur.type(within(fenetre).getByLabelText("Nom"), "Forêt");
    const texte = new File(["un texte"], "vue-du-port.png", {
      type: "image/png",
    });
    await utilisateur.upload(
      within(fenetre).getByLabelText("Choisir des images d'inspiration"),
      texte,
    );
    expect(
      await within(fenetre).findByText(
        "une des images n'est pas lisible (.png, .jpg, .webp attendus)",
      ),
    ).toBeInTheDocument();
    expect(within(fenetre).queryByText(/vue-du-port\.png/)).toBeNull();
    await utilisateur.click(
      within(fenetre).getByRole("button", {
        name: /Dessiner la première planche/,
      }),
    );
    await waitFor(() =>
      expect(appels.some((a) => a.chemin === "/api/styles")).toBe(true),
    );
    expect(appels.some((a) => a.chemin.endsWith("/inspirations"))).toBe(false);
  });

  it("Nouveau style : « Dessiner la première planche » attend que la palette ait lu et vérifié les images choisies", async () => {
    let liberer: () => void = () => {};
    const lue = new Promise<void>((r) => {
      liberer = r;
    });
    const { fetchMock } = mockApi({
      ...BASE,
      "POST /api/styles/palette": PALETTE_DES_IMAGES,
    });
    const repondre = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (entree, init) => {
      if (String(entree).endsWith("/styles/palette")) await lue;
      return repondre(entree, init);
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = screen.getByRole("dialog", { name: "Nouveau style" });
    await utilisateur.type(within(fenetre).getByLabelText("Nom"), "Forêt");
    const dessiner = within(fenetre).getByRole("button", {
      name: /Dessiner la première planche/,
    });
    expect(dessiner).toBeEnabled();
    await utilisateur.upload(
      within(fenetre).getByLabelText("Choisir des images d'inspiration"),
      new File(["png"], "inspiration.png", { type: "image/png" }),
    );
    expect(
      await within(fenetre).findByText("Lecture des couleurs de tes images…"),
    ).toBeInTheDocument();
    expect(dessiner).toBeDisabled();
    liberer();
    expect(
      await within(fenetre).findByText(/Tirée de ton image/),
    ).toBeInTheDocument();
    expect(dessiner).toBeEnabled();
  });

  it("Nouveau style : des images refusées après la création du style ne le recréent pas ; seules elles repartent, jamais « Ce nom est déjà pris »", async () => {
    let creations = 0;
    let depots = 0;
    const { appels } = mockApi({
      ...BASE,
      "POST /api/styles/palette": PALETTE_DES_IMAGES,
      "POST /api/styles": () => {
        creations += 1;
        return creations === 1
          ? STYLE_CREE
          : reponseRefus(
              409,
              { nom: "Ce nom est déjà pris" },
              "Ce nom est déjà pris : choisis-en un autre",
            );
      },
      [`POST /api/styles/${STYLE_CREE.id}/inspirations`]: () => {
        depots += 1;
        return depots === 1
          ? reponseRefus(
              422,
              {
                fichiers:
                  "Une image de 32 × 32 px au moins (16 × 16 aujourd'hui)",
              },
              "« petite.png » est trop petite : 32 × 32 px au moins",
            )
          : { inspirations: ["grande.png"] };
      },
      [`POST /api/styles/${STYLE_CREE.id}/planche`]: PLANCHE_LANCEE,
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: TACHE_TERMINEE,
      [`GET /api/styles/${STYLE_CREE.id}`]: STYLE_PLANCHE,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = screen.getByRole("dialog", { name: "Nouveau style" });
    await utilisateur.type(within(fenetre).getByLabelText("Nom"), "Forêt");
    const choisir = within(fenetre).getByLabelText(
      "Choisir des images d'inspiration",
    );
    await utilisateur.upload(
      choisir,
      new File(["png"], "petite.png", { type: "image/png" }),
    );
    await within(fenetre).findByText(/Tirée de ton image/);
    const dessiner = within(fenetre).getByRole("button", {
      name: /Dessiner la première planche/,
    });
    await utilisateur.click(dessiner);
    // Le style est créé, ses images refusées : la fenêtre le sait, et le refus se dit sous le champ des images.
    expect(
      await within(fenetre).findByText(
        "Une image de 32 × 32 px au moins (16 × 16 aujourd'hui)",
      ),
    ).toBeInTheDocument();
    expect(
      within(fenetre).getByText(
        `Le style « ${STYLE_CREE.nom} » est créé : choisis d'autres images, ou dessine sa planche sans elles.`,
      ),
    ).toBeInTheDocument();
    // Ce qui est enregistré avec lui ne se retouche plus ici : rien ne serait envoyé.
    expect(within(fenetre).getByLabelText("Nom")).toBeDisabled();
    expect(within(fenetre).getByLabelText("Budgets et échelle")).toBeDisabled();
    expect(
      within(fenetre).getByLabelText("Nom de la couleur 1"),
    ).toBeDisabled();
    await utilisateur.upload(
      choisir,
      new File(["png"], "grande.png", { type: "image/png" }),
    );
    await utilisateur.click(dessiner);
    await waitFor(() =>
      expect(
        appels.some((a) => a.chemin === `/api/styles/${STYLE_CREE.id}/planche`),
      ).toBe(true),
    );
    expect(creations).toBe(1);
    expect(depots).toBe(2);
    expect(screen.queryByText(/Ce nom est déjà pris/)).toBeNull();
  });

  it("une planche qui dépasserait le plafond Meshy le dit et ne se demande pas", async () => {
    const sansPlanche: StyleDetail = { ...STYLE_PLANCHE, planche: [] };
    mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: sansPlanche,
      "GET /api/styles/estimation-planche": {
        ...ESTIMATION_PLANCHE,
        plafond_restant: 10,
      },
    });
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    expect(
      await screen.findByRole("button", {
        name: /^Dessiner la planche · 6 images, 18 crédits.* · dépasse ton plafond Meshy de 8$/,
      }),
    ).toBeDisabled();
  });

  it("la dépense dépasse déjà le plafond Meshy : la planche dit de combien elle le dépasserait, comme le serveur", async () => {
    const sansPlanche: StyleDetail = { ...STYLE_PLANCHE, planche: [] };
    mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: sansPlanche,
      // 24 dépensés pour un plafond de 10 : il reste −14, jamais ramené à 0.
      "GET /api/styles/estimation-planche": {
        ...ESTIMATION_PLANCHE,
        plafond_restant: -14,
      },
    });
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    expect(
      await screen.findByRole("button", {
        name: /^Dessiner la planche · 6 images, 18 crédits.* · dépasse ton plafond Meshy de 32$/,
      }),
    ).toBeDisabled();
  });

  it("une planche qui se dessine : la page et la fenêtre disent « Planche en cours · 3 images sur 6 », sans bouton qui la repaie", async () => {
    const enCours: StyleDetail = {
      ...STYLE_PLANCHE,
      planche: [],
      planche_en_cours: {
        tache_id: PLANCHE_LANCEE.tache_id,
        recues: 3,
        demandees: 6,
        texte: "Planche en cours · 3 images sur 6",
      },
    };
    const { appels } = mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: enCours,
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: {
        ...TACHE_TERMINEE,
        id: PLANCHE_LANCEE.tache_id,
        etat: "en_cours",
      } satisfies Tache,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    expect(
      await screen.findByText("Planche en cours · 3 images sur 6"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Dessiner la planche/ }),
    ).not.toBeInTheDocument();
    await utilisateur.click(screen.getByRole("button", { name: "La suivre" }));
    const fenetre = await screen.findByRole("dialog");
    expect(
      within(fenetre).queryByRole("button", { name: /Dessiner la planche/ }),
    ).not.toBeInTheDocument();
    // La fenêtre suit le travail déjà demandé : rien n'est recommandé.
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.chemin === `/api/taches/${PLANCHE_LANCEE.tache_id}`,
        ),
      ).toBe(true),
    );
    expect(appels.some((a) => a.methode === "POST")).toBe(false);
  });

  it("une planche arrêtée sur une image ratée : la page et la fenêtre proposent « Réessayer · 3 crédits », qui porte son prix ; « Dessiner la planche » ne reste que pour une planche neuve", async () => {
    const arretee: StyleDetail = {
      ...STYLE_PLANCHE,
      planche: [],
      planche_en_cours: null,
      planche_en_echec: {
        tache_id: PLANCHE_LANCEE.tache_id,
        message: "Meshy simulé a échoué sur « amphore » : contenu refusé",
        relancer: "Réessayer · 3 crédits",
        corps: { prix: 3 },
      },
    };
    let fiche = arretee;
    const { appels } = mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: () => fiche,
      [`POST /api/taches/${PLANCHE_LANCEE.tache_id}/relancer`]: () => {
        fiche = { ...STYLE_PLANCHE, planche_en_echec: null };
        return {};
      },
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: {
        ...TACHE_TERMINEE,
        id: PLANCHE_LANCEE.tache_id,
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    // La page : le motif, et « Réessayer · 3 crédits ».
    const alerte = await screen.findByRole("alert");
    expect(alerte).toHaveTextContent(
      "La planche s'est arrêtée : Meshy simulé a échoué sur « amphore » : contenu refusé",
    );
    expect(
      within(alerte).getByRole("button", { name: "Réessayer · 3 crédits" }),
    ).toBeEnabled();
    // La fenêtre : « Réessayer » d'abord ; une planche neuve reste possible, jamais seule.
    await utilisateur.click(
      screen.getByRole("button", { name: /Dessiner la planche/ }),
    );
    const fenetre = await screen.findByRole("dialog");
    expect(
      within(fenetre).getByText(/Ou une planche neuve/),
    ).toBeInTheDocument();
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: "Réessayer · 3 crédits" }),
    );
    await waitFor(() =>
      expect(
        appels.find(
          (a) => a.chemin === `/api/taches/${PLANCHE_LANCEE.tache_id}/relancer`,
        )?.corps,
      ).toEqual({ prix: 3 }),
    );
    // Le travail relancé est suivi : rien d'autre n'est demandé, ni une planche neuve.
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.chemin === `/api/taches/${PLANCHE_LANCEE.tache_id}`,
        ),
      ).toBe(true),
    );
    expect(appels.some((a) => a.chemin === `/api/styles/${SID}/planche`)).toBe(
      false,
    );
  });

  it("sur la page du style, « Réessayer · 3 crédits » relance la planche arrêtée en portant son prix, puis la page se relit", async () => {
    const enCours: StyleDetail = {
      ...STYLE_PLANCHE,
      planche: [],
      planche_en_echec: null,
      planche_en_cours: {
        tache_id: PLANCHE_LANCEE.tache_id,
        recues: 5,
        demandees: 6,
        texte: "Planche en cours · 5 images sur 6",
      },
    };
    let fiche: StyleDetail = {
      ...STYLE_PLANCHE,
      planche: [],
      planche_en_cours: null,
      planche_en_echec: {
        tache_id: PLANCHE_LANCEE.tache_id,
        message: "Meshy simulé a échoué sur « amphore » : contenu refusé",
        relancer: "Réessayer · 3 crédits",
        corps: { prix: 3 },
      },
    };
    const { appels } = mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: () => fiche,
      [`POST /api/taches/${PLANCHE_LANCEE.tache_id}/relancer`]: () => {
        fiche = enCours;
        return {};
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    await utilisateur.click(
      await screen.findByRole("button", { name: "Réessayer · 3 crédits" }),
    );
    expect(
      await screen.findByText("Planche en cours · 5 images sur 6"),
    ).toBeInTheDocument();
    expect(
      appels.find(
        (a) => a.chemin === `/api/taches/${PLANCHE_LANCEE.tache_id}/relancer`,
      )?.corps,
    ).toEqual({ prix: 3 });
  });

  it("Nouveau style : code depuis le nom, palette reprise du style de référence, création, planche simulée, garder, valider", async () => {
    const appels: Array<{ cle: string; corps: unknown }> = [];
    let cree: StyleDetail = STYLE_CREE;
    const premiere = IMAGES[0]!;
    const { appels: journal } = mockApi({
      ...BASE,
      "POST /api/styles": (init: RequestInit | undefined) => {
        appels.push({
          cle: "POST /api/styles",
          corps: JSON.parse(String(init?.body)),
        });
        return cree;
      },
      [`POST /api/styles/${SID}/planche`]: () => {
        cree = STYLE_PLANCHE;
        return PLANCHE_LANCEE;
      },
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: TACHE_TERMINEE,
      [`GET /api/styles/${SID}`]: () => cree,
      [`PUT /api/styles/${SID}/planche/${premiere.id}`]: () => {
        cree = {
          ...cree,
          planche: cree.planche.map((i) =>
            i.id === premiere.id ? { ...i, gardee: true } : i,
          ),
        };
        return cree;
      },
      [`POST /api/styles/${SID}/valider`]: () => ({ ...cree, etat: "valide" }),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = screen.getByRole("dialog", { name: "Nouveau style" });
    expect(
      within(fenetre).getByRole("listitem", { current: "step" }),
    ).toHaveTextContent("Définir");

    await utilisateur.type(
      within(fenetre).getByLabelText("Nom"),
      "Médiéval stylisé",
    );
    expect(within(fenetre).getByLabelText("Code")).toHaveValue(
      "medieval-stylise-v0",
    );
    // La palette vient du style de référence (10 couleurs), pas d'une liste inventée
    expect(
      within(fenetre).getAllByLabelText(/^Nom de la couleur/),
    ).toHaveLength(STYLE_DETAIL.palette.length);
    expect(within(fenetre).getByLabelText("Budgets et échelle")).toHaveValue(
      String(STYLE_DETAIL.id),
    );
    await utilisateur.type(
      within(fenetre).getByLabelText("Description"),
      "Formes simples.",
    );

    // Le tarif vient de l'adaptateur (estimation), le nombre d'images du style de référence.
    await utilisateur.click(
      within(fenetre).getByRole("button", {
        name: "Dessiner la première planche · 6 images, 18 crédits · simulé",
      }),
    );
    await waitFor(() => expect(appels).toHaveLength(1));
    const corps = appels[0]!.corps as StyleEnvoye;
    expect(corps.nom).toBe("Médiéval stylisé");
    expect(corps.code).toBeUndefined();
    expect(corps.budgets_depuis).toBe(STYLE_DETAIL.id);
    expect(Object.keys(corps.palette)).toHaveLength(
      STYLE_DETAIL.palette.length,
    );
    expect(corps.description).toBe("Formes simples.");

    // Étape 2 : 6 tuiles simulées, « 0 image gardée sur 6 », Valider désactivé
    const tuiles = await within(fenetre).findAllByRole("listitem", {
      name: "",
    });
    expect(tuiles.length).toBeGreaterThanOrEqual(6);
    expect(within(fenetre).getAllByText("simulé")).toHaveLength(6);
    expect(
      within(fenetre).getByText("0 image gardée sur 6"),
    ).toBeInTheDocument();
    expect(
      within(fenetre).getByText(/18 crédits dépensés/),
    ).toBeInTheDocument();
    expect(
      within(fenetre).getByRole("button", { name: "Valider le style" }),
    ).toBeDisabled();
    expect(
      journal.some(
        (a) => a.chemin === `/api/taches/${PLANCHE_LANCEE.tache_id}`,
      ),
    ).toBe(true);
    expect(
      within(fenetre).getByText(/« Refaire » relance une image à 3 crédits/),
    ).toBeInTheDocument();

    await utilisateur.click(
      within(fenetre).getAllByRole("button", { name: "Garder" })[0]!,
    );
    expect(
      await within(fenetre).findByRole("button", { name: "Gardée" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      within(fenetre).getByText("1 image gardée sur 6"),
    ).toBeInTheDocument();
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: "Valider le style" }),
    );
    await waitFor(() =>
      expect(
        journal.some(
          (a) =>
            a.methode === "POST" && a.chemin === `/api/styles/${SID}/valider`,
        ),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("une planche qui échoue : l'erreur de la tâche est affichée, telle que l'API la donne", async () => {
    mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: { ...STYLE_PLANCHE, planche: [] },
      [`POST /api/styles/${SID}/planche`]: {
        ...PLANCHE_LANCEE,
        tache_id: TACHE_ECHOUEE.id,
      },
      [`GET /api/taches/${TACHE_ECHOUEE.id}`]: TACHE_ECHOUEE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    await utilisateur.click(
      await screen.findByRole("button", {
        name: /^Dessiner la planche · 6 images, 18 crédits/,
      }),
    );
    const fenetre = screen.getByRole("dialog");
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: /^Dessiner la planche/ }),
    );
    expect(await within(fenetre).findByRole("alert")).toHaveTextContent(
      TACHE_ECHOUEE.erreur!,
    );
    expect(
      within(fenetre).getByRole("button", { name: /^Dessiner la planche/ }),
    ).toBeEnabled();
  });

  it("Refaire relance une seule image puis relit le style", async () => {
    const { appels } = mockApi({
      ...AVEC_PLANCHE,
      [`POST /api/styles/${SID}/planche/${IMAGES[1]!.id}/refaire`]:
        PLANCHE_LANCEE,
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: TACHE_TERMINEE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    await utilisateur.click(
      await screen.findByRole("button", {
        name: "Compléter la planche et valider",
      }),
    );
    const fenetre = screen.getByRole("dialog");
    expect(
      within(fenetre).getAllByRole("button", { name: "Refaire · 3 crédits" }),
    ).toHaveLength(IMAGES.length);
    const lectures = () =>
      appels.filter((a) => a.chemin === `/api/styles/${SID}`).length;
    const avant = lectures();
    await utilisateur.click(
      within(fenetre).getAllByRole("button", {
        name: "Refaire · 3 crédits",
      })[1]!,
    );
    await waitFor(() => expect(lectures()).toBeGreaterThan(avant));
    expect(
      appels.filter((a) => a.methode === "POST").map((a) => a.chemin),
    ).toEqual([`/api/styles/${SID}/planche/${IMAGES[1]!.id}/refaire`]);
  });

  it("sans worker : la tâche en attente le dit au lieu d'attendre en silence ; fermer arrête de l'interroger", async () => {
    const enAttente: Tache = {
      ...TACHE_TERMINEE,
      etat: "en_attente",
      resultat: null,
    };
    const { appels } = mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: { ...STYLE_PLANCHE, planche: [] },
      [`POST /api/styles/${SID}/planche`]: PLANCHE_LANCEE,
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: enAttente,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    await utilisateur.click(
      await screen.findByRole("button", { name: /^Dessiner la planche/ }),
    );
    const fenetre = screen.getByRole("dialog");
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: /^Dessiner la planche/ }),
    );
    expect(
      await within(fenetre).findByText(
        /l'app la prendra dès qu'elle fabrique de nouveau/,
        {},
        { timeout: 5000 },
      ),
    ).toBeInTheDocument();
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: "Plus tard" }),
    );
    const lectures = () =>
      appels.filter(
        (a) => a.chemin === `/api/taches/${PLANCHE_LANCEE.tache_id}`,
      ).length;
    const aLaFermeture = lectures();
    await new Promise((r) => setTimeout(r, 1500));
    expect(lectures()).toBe(aLaFermeture);
  }, 15000);

  it("Modifier : renommer une couleur et changer un budget envoient la palette dans l'ordre et les budgets", async () => {
    const corps: StyleModifie[] = [];
    mockApi({
      ...BASE,
      [`PUT /api/styles/${STYLE_DETAIL.id}`]: (
        init: RequestInit | undefined,
      ) => {
        corps.push(JSON.parse(String(init?.body)) as StyleModifie);
        return {
          ...STYLE_DETAIL,
          palette: [
            { ...STYLE_DETAIL.palette[0]!, nom: "terre_rouge" },
            ...STYLE_DETAIL.palette.slice(1),
          ],
        };
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await utilisateur.click(
      await screen.findByRole("button", { name: "Modifier" }),
    );
    const fenetre = screen.getByRole("dialog", {
      name: `Modifier · ${STYLE_DETAIL.nom}`,
    });
    const nomCouleur = within(fenetre).getByLabelText("Nom de la couleur 1");
    await utilisateur.clear(nomCouleur);
    await utilisateur.type(nomCouleur, "Terre rouge");
    const budget = within(fenetre).getByLabelText("Petit objet (triangles)");
    await utilisateur.clear(budget);
    await utilisateur.type(budget, "2500");
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: "Enregistrer" }),
    );
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(Object.keys(corps[0]!.palette!)).toEqual([
      "Terre rouge",
      ...STYLE_DETAIL.palette.slice(1).map((c) => c.nom),
    ]);
    expect(corps[0]!.budgets_tris!.petit_prop).toBe(2500);
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(await screen.findByText("terre rouge")).toBeInTheDocument();
  });

  it("les noms lus ne portent aucun nom interne : « Couleur terre cuite », « Retirer terre cuite », l'image « lampe huile »", async () => {
    const sansNomInterne = (racine: HTMLElement) =>
      Array.from(racine.querySelectorAll("[aria-label], img[alt]"))
        .map((e) => e.getAttribute("aria-label") ?? e.getAttribute("alt")!)
        .filter((nom) => nom.includes("_"));
    expect(STYLE_DETAIL.palette[0]!.nom).toBe("terre_cuite");
    mockApi({
      ...AVEC_PLANCHE,
      [`GET /api/styles/${SID}`]: {
        ...STYLE_PLANCHE,
        planche: [{ ...IMAGES[0]!, objet: "lampe_huile" }],
      },
    });
    const u = userEvent.setup();
    const { unmount } = rendreApp("/styles");
    // Nouveau style : la palette reprise du style de référence.
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await u.click(screen.getByRole("button", { name: "Nouveau style" }));
    const nouveau = screen.getByRole("dialog", { name: "Nouveau style" });
    expect(
      within(nouveau).getByLabelText("Couleur terre cuite"),
    ).toBeInTheDocument();
    expect(
      within(nouveau).getByRole("button", { name: "Retirer terre cuite" }),
    ).toBeInTheDocument();
    expect(sansNomInterne(nouveau)).toEqual([]);
    await u.keyboard("{Escape}");
    // Modifier le style : la même palette.
    await u.click(screen.getByRole("button", { name: "Modifier" }));
    const modifier = screen.getByRole("dialog", {
      name: `Modifier · ${STYLE_DETAIL.nom}`,
    });
    expect(
      within(modifier).getByLabelText("Couleur terre cuite"),
    ).toBeInTheDocument();
    expect(sansNomInterne(modifier)).toEqual([]);
    unmount();
    // La planche d'un style : chaque image se lit par le nom de son objet.
    rendreApp(`/styles?style=${STYLE_PLANCHE.code}`);
    expect(
      await screen.findByRole("img", { name: "lampe huile" }),
    ).toBeInTheDocument();
    expect(sansNomInterne(document.body)).toEqual([]);
  });

  it("un ?style= inconnu le dit, puis ouvre le premier style", async () => {
    mockApi(BASE);
    rendreApp("/styles?style=inconnu-v0");
    expect(
      await screen.findByText(/Ce style n'existe pas \(ou plus\)/),
    ).toBeInTheDocument();
    // L'adresse tapée ne s'affiche pas : un code de style n'est jamais montré.
    expect(screen.queryByText(/inconnu-v0/)).not.toBeInTheDocument();
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: STYLE_DETAIL.libelle,
      }),
    ).toBeInTheDocument();
  });

  it("saisie à la main : budgets, texels et dimensions envoyés ; une image par type saisi", async () => {
    const corps: StyleEnvoye[] = [];
    mockApi({
      ...BASE,
      "POST /api/styles": (init: RequestInit | undefined) => {
        corps.push(JSON.parse(String(init?.body)) as StyleEnvoye);
        return reponseRefus(
          409,
          { nom: "Ce nom est déjà pris" },
          "Ce nom est déjà pris : choisis-en un autre",
        );
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = screen.getByRole("dialog", { name: "Nouveau style" });
    await utilisateur.type(within(fenetre).getByLabelText("Nom"), "Sci-fi");
    await utilisateur.selectOptions(
      within(fenetre).getByLabelText("Budgets et échelle"),
      "vide",
    );
    expect(
      within(fenetre).getByLabelText("Finesse des textures (px/m)"),
    ).toHaveValue(""); // rien d'inventé
    for (const [libelle, valeur] of [
      ["Petit objet (triangles)", "4000"],
      ["Objet moyen (triangles)", "12000"],
      ["Grand objet (triangles)", "30000"],
      ["Module d'architecture (triangles)", "16000"],
      ["Finesse des textures (px/m)", "1024"],
    ] as const) {
      await utilisateur.type(within(fenetre).getByLabelText(libelle), valeur);
    }
    expect(
      within(fenetre).getByRole("button", {
        name: /^Dessiner la première planche/,
      }),
    ).toBeDisabled(); // aucun type : aucune image
    await utilisateur.type(
      within(fenetre).getByLabelText("Dimensions réelles par type"),
      "caisse 0.6 0.4 0.4{Enter}lampe 0.1 0.1 0.3",
    );
    await utilisateur.click(
      within(fenetre).getByRole("button", {
        name: "Dessiner la première planche · 2 images, 6 crédits · simulé",
      }),
    );
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({
      nom: "Sci-fi",
      budgets_depuis: null,
      budgets: {
        petit_prop: 4000,
        prop_moyen: 12000,
        grand_prop: 30000,
        module_archi: 16000,
      },
      texel_density: 1024,
      dimensions_m: { caisse: [0.6, 0.4, 0.4], lampe: [0.1, 0.1, 0.3] },
    });
    // Le nom pris se dit sous le champ du nom, qui reçoit le focus.
    const nom = within(fenetre).getByLabelText("Nom");
    expect(
      await within(fenetre).findByText("Ce nom est déjà pris"),
    ).toBeInTheDocument();
    expect(nom).toHaveAttribute("aria-invalid", "true");
    await waitFor(() => expect(nom).toHaveFocus());
  });

  it("Nouveau style : une palette trop courte se dit sous la palette, avec la règle ; jamais « Valeurs invalides »", async () => {
    mockApi({
      ...BASE,
      "POST /api/styles": () =>
        reponseRefus(422, {
          palette: "La palette compte 8 couleurs au moins (5 aujourd'hui)",
        }),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = screen.getByRole("dialog", { name: "Nouveau style" });
    await utilisateur.type(within(fenetre).getByLabelText("Nom"), "Médiéval");
    await utilisateur.click(
      within(fenetre).getByRole("button", {
        name: /^Dessiner la première planche/,
      }),
    );
    const refus = await within(fenetre).findByText(
      "La palette compte 8 couleurs au moins (5 aujourd'hui)",
    );
    // La palette refusée : la liste des couleurs nomme le refus, qui est juste sous elle.
    expect(
      within(fenetre)
        .getAllByRole("list")
        .some((l) => l.getAttribute("aria-describedby") === refus.id),
    ).toBe(true);
    expect(within(fenetre).queryByText(/Valeurs invalides/)).toBeNull();
    // Retoucher la palette efface le refus.
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: "Ajouter une couleur" }),
    );
    expect(
      within(fenetre).queryByText(
        "La palette compte 8 couleurs au moins (5 aujourd'hui)",
      ),
    ).toBeNull();
  });

  it("Échap ferme la fenêtre et rend le focus au bouton Nouveau style", async () => {
    mockApi(BASE);
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    const bouton = screen.getByRole("button", { name: "Nouveau style" });
    await utilisateur.click(bouton);
    expect(
      screen.getByRole("dialog", { name: "Nouveau style" }),
    ).toBeInTheDocument();
    await utilisateur.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(bouton).toHaveFocus();
  });

  it("Dupliquer en v2 appelle /versions puis ouvre la nouvelle version", async () => {
    const v1: StyleDetail = {
      ...STYLE_DETAIL,
      id: 9,
      code: "rome-stylise-v1",
      version: 1,
      libelle: "Rome antique stylisée · v2",
      note_version: "Version 2",
    };
    const { appels } = mockApi({
      ...BASE,
      "POST /api/styles/1/versions": v1,
      "GET /api/styles": {
        styles: [
          ...STYLES.styles,
          {
            ...STYLES.styles[0]!,
            id: 9,
            code: "rome-stylise-v1",
            version: 1,
            libelle: "Rome antique stylisée · v2",
          },
        ],
      },
      "GET /api/styles/9": v1,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("heading", {
      level: 2,
      name: STYLE_DETAIL.libelle,
    });
    await utilisateur.click(
      screen.getByRole("button", { name: "Dupliquer en v2" }),
    );
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.methode === "POST" && a.chemin === "/api/styles/1/versions",
        ),
      ).toBe(true),
    );
    expect(
      await screen.findByText(/Rome antique stylisée · v2 créée/),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Rome antique stylisée · v2/ }),
      ).toHaveAttribute("aria-pressed", "true"),
    );
  });
});

describe("outils du formulaire", () => {
  it("slug et lecture des dimensions", () => {
    expect(slug("Médiéval stylisé !")).toBe("medieval-stylise");
    expect(
      lireDimensions("caisse 0.6 0.4 0.4\nlampe 0,12 0,08 0,06\nincomplet 1"),
    ).toEqual({ caisse: [0.6, 0.4, 0.4], lampe: [0.12, 0.08, 0.06] });
  });
});

describe("Nouveau style · rien de tapé ne se perd", () => {
  it("fermée puis rouverte, l'écran quitté puis rouvert, la fenêtre rend ce qui était tapé ; ses images, non : elle redemande de les choisir", async () => {
    mockApi({ ...BASE, "POST /api/styles/palette": PALETTE_DES_IMAGES });
    const utilisateur = userEvent.setup();
    const { unmount } = rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    let fenetre = within(screen.getByRole("dialog", { name: "Nouveau style" }));
    await utilisateur.type(fenetre.getByLabelText("Nom"), "Forêt");
    await utilisateur.upload(
      fenetre.getByLabelText("Choisir des images d'inspiration"),
      new File(["png"], "inspiration.png", { type: "image/png" }),
    );
    await fenetre.findByText(/Tirée de ton image/);
    await utilisateur.clear(fenetre.getByLabelText("Nom de la couleur 1"));
    await utilisateur.type(
      fenetre.getByLabelText("Nom de la couleur 1"),
      "fer forgé",
    );
    // Fermée (« Annuler », puis « Enregistrer » à la question : le brouillon reste), puis rouverte : tout revient,
    // sauf les images, que le navigateur ne garde pas.
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(
      fenetre.getByText("Enregistrer, abandonner ou rester ?"),
    ).toBeInTheDocument();
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Enregistrer" }),
    );
    expect(
      screen.queryByRole("dialog", { name: "Nouveau style" }),
    ).not.toBeInTheDocument();
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    fenetre = within(screen.getByRole("dialog", { name: "Nouveau style" }));
    expect(fenetre.getByLabelText("Nom")).toHaveValue("Forêt");
    expect(fenetre.getByLabelText("Nom de la couleur 1")).toHaveValue(
      "fer forgé",
    );
    expect(
      fenetre.getByText(
        /Ton style en cours est repris tel que tu l'avais laissé/,
      ),
    ).toBeInTheDocument();
    expect(
      fenetre.getByText(
        "Tes images (inspiration.png) ne se gardent pas d'une visite à l'autre : choisis-les de nouveau.",
      ),
    ).toBeInTheDocument();
    // L'écran quitté puis rouvert (une page rechargée) : de même.
    unmount();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    fenetre = within(screen.getByRole("dialog", { name: "Nouveau style" }));
    expect(fenetre.getByLabelText("Nom")).toHaveValue("Forêt");
    // « Repartir de zéro » : la fenêtre redevient neuve, et rien n'est plus gardé.
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Repartir de zéro" }),
    );
    expect(fenetre.getByLabelText("Nom")).toHaveValue("");
    expect(
      fenetre.queryByText(/ne se gardent pas d'une visite à l'autre/),
    ).not.toBeInTheDocument();
    await waitFor(() =>
      expect(
        window.localStorage.getItem("atelier.brouillon.nouveau-style"),
      ).toBeNull(),
    );
  });

  it("rouverte avant que la liste des styles n'arrive (un retour en arrière), la fenêtre rend aussi ce qui était tapé", async () => {
    mockApi(BASE);
    const utilisateur = userEvent.setup();
    const avant = rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = within(
      screen.getByRole("dialog", { name: "Nouveau style" }),
    );
    await utilisateur.type(fenetre.getByLabelText("Nom"), "Forêt");
    await utilisateur.clear(fenetre.getByLabelText("Nom de la couleur 1"));
    await utilisateur.type(
      fenetre.getByLabelText("Nom de la couleur 1"),
      "fer forgé",
    );
    avant.unmount();

    // L'écran rouvert comme l'app le monte (en mode strict), « Nouveau style » cliqué pendant que la liste se charge :
    // la fenêtre s'ouvre en même temps qu'elle arrive.
    let listeArrivee = () => {};
    const liste = new Promise<void>((r) => (listeArrivee = r));
    const { fetchMock } = mockApi(BASE);
    const repondre = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (entree, init) => {
      if (
        new URL(String(entree), "http://localhost").pathname === "/api/styles"
      )
        await liste;
      return repondre(entree, init);
    });
    render(
      <StrictMode>
        <RouterProvider router={routeurDeTest("/styles")} />
      </StrictMode>,
    );
    await utilisateur.click(
      await screen.findByRole("button", { name: "Nouveau style" }),
    );
    listeArrivee();
    const rouverte = within(
      await screen.findByRole("dialog", { name: "Nouveau style" }),
    );
    await waitFor(() =>
      expect(rouverte.getByLabelText("Nom")).toHaveValue("Forêt"),
    );
    expect(rouverte.getByLabelText("Nom de la couleur 1")).toHaveValue(
      "fer forgé",
    );
    expect(
      JSON.parse(
        window.localStorage.getItem("atelier.brouillon.nouveau-style") ?? "{}",
      ),
    ).toMatchObject({ nom: "Forêt" });
  });

  it("le style créé, son brouillon a servi : il s'efface", async () => {
    mockApi({
      ...BASE,
      "POST /api/styles": STYLE_CREE,
      [`POST /api/styles/${STYLE_CREE.id}/planche`]: PLANCHE_LANCEE,
      [`GET /api/taches/${PLANCHE_LANCEE.tache_id}`]: TACHE_TERMINEE,
      [`GET /api/styles/${STYLE_CREE.id}`]: STYLE_PLANCHE,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    const fenetre = within(
      screen.getByRole("dialog", { name: "Nouveau style" }),
    );
    await utilisateur.type(fenetre.getByLabelText("Nom"), "Forêt");
    expect(
      window.localStorage.getItem("atelier.brouillon.nouveau-style"),
    ).not.toBeNull();
    await utilisateur.click(
      fenetre.getByRole("button", { name: /Dessiner la première planche/ }),
    );
    await waitFor(() =>
      expect(
        window.localStorage.getItem("atelier.brouillon.nouveau-style"),
      ).toBeNull(),
    );
  });
});

describe("Styles : fermer une fenêtre sans perdre ce qui est tapé", () => {
  const QUESTION = "Enregistrer, abandonner ou rester ?";
  const MODIFIER = `Modifier · ${STYLE_DETAIL.nom}`;

  it("fermer « Modifier » avec des changements demande « Enregistrer, abandonner ou rester ? » ; « Rester » rend ce qui est tapé, « Abandonner » ferme sans rien envoyer", async () => {
    const { appels } = mockApi(BASE);
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await utilisateur.click(
      await screen.findByRole("button", { name: "Modifier" }),
    );
    const fenetre = within(screen.getByRole("dialog", { name: MODIFIER }));
    const nom = fenetre.getByLabelText("Nom");
    await utilisateur.clear(nom);
    await utilisateur.type(nom, "Rome du soir");

    // Échap : la question, dans la fenêtre ; « Rester » rend le formulaire, tel quel.
    await utilisateur.keyboard("{Escape}");
    expect(fenetre.getByText(QUESTION)).toBeInTheDocument();
    await utilisateur.click(fenetre.getByRole("button", { name: "Rester" }));
    expect(fenetre.getByLabelText("Nom")).toHaveValue("Rome du soir");

    // « Fermer », puis « Abandonner » : la fenêtre se ferme, rien n'est envoyé ; rouverte, le style comme avant.
    await utilisateur.click(fenetre.getByRole("button", { name: "Fermer" }));
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Abandonner" }),
    );
    expect(
      screen.queryByRole("dialog", { name: MODIFIER }),
    ).not.toBeInTheDocument();
    expect(appels.some((a) => a.methode === "PUT")).toBe(false);
    await utilisateur.click(screen.getByRole("button", { name: "Modifier" }));
    expect(
      within(screen.getByRole("dialog", { name: MODIFIER })).getByLabelText(
        "Nom",
      ),
    ).toHaveValue(STYLE_DETAIL.nom);
  });

  it("« Enregistrer » à la question de « Modifier » enregistre le style, puis ferme ; sans changement, « Annuler » ferme sans question", async () => {
    const corps: StyleModifie[] = [];
    mockApi({
      ...BASE,
      [`PUT /api/styles/${STYLE_DETAIL.id}`]: (
        init: RequestInit | undefined,
      ) => {
        const envoye = JSON.parse(String(init?.body)) as StyleModifie;
        corps.push(envoye);
        return { ...STYLE_DETAIL, nom: envoye.nom };
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await utilisateur.click(
      await screen.findByRole("button", { name: "Modifier" }),
    );
    let fenetre = within(screen.getByRole("dialog", { name: MODIFIER }));
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(
      screen.queryByRole("dialog", { name: MODIFIER }),
    ).not.toBeInTheDocument();

    await utilisateur.click(screen.getByRole("button", { name: "Modifier" }));
    fenetre = within(screen.getByRole("dialog", { name: MODIFIER }));
    const nom = fenetre.getByLabelText("Nom");
    await utilisateur.clear(nom);
    await utilisateur.type(nom, "Rome du soir");
    // Fermer l'onglet ou recharger, la fenêtre ouverte avec un changement : le navigateur prévient.
    const fermerLOnglet = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(fermerLOnglet);
    expect(fermerLOnglet.defaultPrevented).toBe(true);
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(fenetre.getByText(QUESTION)).toBeInTheDocument();
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Enregistrer" }),
    );
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]!.nom).toBe("Rome du soir");
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: MODIFIER }),
      ).not.toBeInTheDocument(),
    );
  });

  it("fermer « Nouveau style » avec quelque chose de tapé demande la même chose : « Abandonner » efface le brouillon", async () => {
    mockApi(BASE);
    const utilisateur = userEvent.setup();
    rendreApp("/styles");
    await screen.findByRole("button", { name: /Rome antique stylisée/ });
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    let fenetre = within(screen.getByRole("dialog", { name: "Nouveau style" }));
    // Rien de tapé : « Annuler » ferme sans question.
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(
      screen.queryByRole("dialog", { name: "Nouveau style" }),
    ).not.toBeInTheDocument();

    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    fenetre = within(screen.getByRole("dialog", { name: "Nouveau style" }));
    await utilisateur.type(fenetre.getByLabelText("Nom"), "Forêt");
    await utilisateur.keyboard("{Escape}");
    expect(fenetre.getByText(QUESTION)).toBeInTheDocument();
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Abandonner" }),
    );
    expect(
      screen.queryByRole("dialog", { name: "Nouveau style" }),
    ).not.toBeInTheDocument();
    expect(
      window.localStorage.getItem("atelier.brouillon.nouveau-style"),
    ).toBeNull();
    await utilisateur.click(
      screen.getByRole("button", { name: "Nouveau style" }),
    );
    expect(
      within(
        screen.getByRole("dialog", { name: "Nouveau style" }),
      ).getByLabelText("Nom"),
    ).toHaveValue("");
  });
});
