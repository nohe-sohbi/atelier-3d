import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ObjetReferences, References } from "../../api/types";
import {
  GENERATION,
  LANCEMENT,
  LOT_ENTETE_REFERENCES,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJET_CONSIGNE,
  OBJET_IMAGE_DONNEE,
  OBJET_REFERENCE_CHOISIE,
  QUATRE_AUTRES,
  REFERENCES,
  REFERENCES_CHOIX,
  REFERENCES_EN_PREPARATION,
  mockApi,
  reponseRefus,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

afterEach(() => {
  vi.unstubAllGlobals();
});

const LID = REFERENCES.lot_id;
const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  [`GET /api/lots/${LID}`]: LOT_ENTETE_REFERENCES,
};
const [PREMIER, DEUXIEME] = REFERENCES.objets;

/** La vue du lot avec un objet remplacé (comme la relirait l'API après une action). */
function avec(r: References, o: ObjetReferences): References {
  const objets = r.objets.map((x) => (x.id === o.id ? o : x));
  const choisies = objets.filter(
    (x) => x.peut_changer && x.choix_id !== null,
  ).length;
  return {
    ...r,
    objets,
    choisies,
    sans_choix: objets.filter((x) => x.choix_id === null).map((x) => x.nom),
    peut_lancer: choisies > 0,
  };
}

describe("Références", () => {
  it("pendant la préparation : 4 cases en attente par objet, « 4 autres » et le lancement attendent", async () => {
    mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: REFERENCES_EN_PREPARATION,
    });
    rendreApp(`/projets/${LID}/look`);
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
    // Le style du projet se nomme par son nom et sa version, pas par son code.
    const style = within(
      screen.getByRole("complementary", { name: "Style du projet" }),
    );
    expect(style.getByText("Rome antique stylisée · v1")).toBeInTheDocument();
    expect(style.queryByText(/rome-stylise/)).not.toBeInTheDocument();
    for (const o of REFERENCES_EN_PREPARATION.objets) {
      const carte = within(screen.getByRole("region", { name: o.nom }));
      expect(carte.getByText(/En attente/)).toBeInTheDocument();
      expect(
        carte.getByRole("button", { name: /4 autres · 12 crédits/ }),
      ).toBeDisabled();
    }
    // En simulé, à côté du prix des images : rien n'est payé, et le compteur baisse quand même.
    expect(REFERENCES_EN_PREPARATION.credits_note).toBe(
      "Rien n'est payé : le compteur simulé baisse comme en réel",
    );
    expect(
      screen.getByText(
        /Rien n'est payé : le compteur simulé baisse comme en réel/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Images simulées/)).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Lancer la fabrication 3D →" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("link", { name: "Modifier le style" }),
    ).toHaveAttribute("href", `/styles?style=${REFERENCES.style.code}`);
  });

  it("choisir une image par objet, puis lancer : les objets sans look sont annoncés mis de côté, on arrive sur Génération", async () => {
    let r = REFERENCES;
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: () => r,
      [`PUT /api/lots/${LID}/objets/${PREMIER!.id}/reference`]: () => {
        r = avec(r, OBJET_REFERENCE_CHOISIE);
        return OBJET_REFERENCE_CHOISIE;
      },
      [`POST /api/lots/${LID}/lancer`]: LANCEMENT,
      [`GET /api/lots/${LID}/generation`]: GENERATION,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/look`);
    const carte = within(
      await screen.findByRole("region", { name: PREMIER!.nom }),
    );
    const tuiles = carte.getAllByRole("button", {
      name: new RegExp(`^Image \\d sur 4 pour`),
    });
    expect(tuiles).toHaveLength(4);
    expect(
      tuiles.every((t) => t.getAttribute("aria-pressed") === "false"),
    ).toBe(true);
    expect(
      screen.getByRole("button", { name: "Lancer la fabrication 3D →" }),
    ).toBeDisabled();

    await utilisateur.click(tuiles[0]!);
    await waitFor(() =>
      expect(
        carte.getAllByRole("button", { name: /^Image 1 sur 4/ })[0],
      ).toHaveAttribute("aria-pressed", "true"),
    );
    const choix = appels.find((a) => a.methode === "PUT")!;
    expect(choix.corps).toEqual({
      proposition_id: PREMIER!.propositions[0]!.id,
    });
    expect(
      await screen.findByText(`1 sur ${REFERENCES.a_choisir} choisies`),
    ).toBeInTheDocument();
    expect(
      // Sans accord avec les noms : « objets sans look seront mis de côté : Amphore, Caisse ».
      screen.getByText(/objets sans look seront mis de côté : ./),
    ).toBeInTheDocument();

    await utilisateur.click(
      screen.getByRole("button", { name: "Lancer la fabrication 3D →" }),
    );
    expect(
      await screen.findByRole("list", { name: "Où en est la fabrication" }),
    ).toBeInTheDocument();
    expect(
      appels.some(
        (a) => a.methode === "POST" && a.chemin === `/api/lots/${LID}/lancer`,
      ),
    ).toBe(true);
  });

  it("le lancement dit son prix et le porte ; Blender introuvable se dit dessous ; tout déjà lancé, « Déjà lancé » puis « Fabrication lancée · La suivre »", async () => {
    // L'API donne le libellé avec son prix, et la phrase sous le bouton quand Blender est introuvable.
    expect(REFERENCES_CHOIX.lancer.texte).toBe(
      "Lancer la fabrication 3D · 60 crédits",
    );
    expect(REFERENCES_CHOIX.lancer.note).toBe(
      "Blender est introuvable : Meshy fabriquera ; la finition attendra Blender",
    );
    let r = REFERENCES_CHOIX;
    const toutLance: References = {
      ...REFERENCES_CHOIX,
      lancer: {
        texte: "Fabrication lancée · La suivre",
        vers: `/projets/${LID}/fabrication`,
        note: null,
      },
    };
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: () => r,
      // Un autre onglet a tout lancé entre-temps : rien n'est commandé, l'app le dit.
      [`POST /api/lots/${LID}/lancer`]: () => {
        r = toutLance;
        return {
          ...LANCEMENT,
          deja_lance: true,
          message: "Déjà lancé : Amphore, Caisse",
          taches: [],
        };
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/look`);
    const bouton = await screen.findByRole("button", {
      name: "Lancer la fabrication 3D · 60 crédits →",
    });
    expect(
      screen.getByText(
        "Blender est introuvable : Meshy fabriquera ; la finition attendra Blender",
      ),
    ).toBeInTheDocument();

    await utilisateur.click(bouton);
    // Le prix affiché part avec le clic.
    await waitFor(() =>
      expect(
        appels.find(
          (a) => a.methode === "POST" && a.chemin === `/api/lots/${LID}/lancer`,
        )?.corps,
      ).toEqual({ prix: 60 }),
    );
    expect(
      await screen.findByText("Déjà lancé : Amphore, Caisse"),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("link", {
        name: "Fabrication lancée · La suivre →",
      }),
    ).toHaveAttribute("href", `/projets/${LID}/fabrication`);
  });

  it("sous le lancement, ce que l'app peut commander seule ensuite, tel que l'API le dit", async () => {
    const ENSUITE =
      "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus.";
    expect(REFERENCES_CHOIX.lancer.ensuite).toBe(ENSUITE);
    mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: REFERENCES_CHOIX,
    });
    rendreApp(`/projets/${LID}/look`);
    const bouton = await screen.findByRole("button", {
      name: "Lancer la fabrication 3D · 60 crédits →",
    });
    expect(bouton.parentElement).toHaveTextContent(ENSUITE);
  });

  it("au-delà du plafond Meshy, « 4 autres » et le lancement le disent et ne se cliquent pas", async () => {
    const depasse = "dépasse ton plafond Meshy de 26";
    const r: References = {
      ...REFERENCES_CHOIX,
      serie_depasse: "dépasse ton plafond Meshy de 4",
      peut_lancer: false,
      lancer: {
        ...REFERENCES_CHOIX.lancer,
        texte: `Lancer la fabrication 3D · 60 crédits · ${depasse}`,
        desactive: true,
      },
    };
    mockApi({ ...BASE, [`GET /api/lots/${LID}/references`]: r });
    rendreApp(`/projets/${LID}/look`);
    const lancer = await screen.findByRole("button", {
      name: `Lancer la fabrication 3D · 60 crédits · ${depasse} →`,
    });
    expect(lancer).toBeDisabled();
    const autres = screen.getAllByRole("button", {
      name: "4 autres · 12 crédits · dépasse ton plafond Meshy de 4",
    });
    expect(autres.length).toBeGreaterThan(0);
    for (const b of autres) expect(b).toBeDisabled();
  });

  it("réécrire la consigne : la phrase de l'app s'affiche, ta version part avec « Refaire 4 images »", async () => {
    let r = REFERENCES;
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: () => r,
      [`PUT /api/lots/${LID}/objets/${PREMIER!.id}/consigne`]: OBJET_CONSIGNE,
      [`POST /api/lots/${LID}/objets/${PREMIER!.id}/propositions`]: () => {
        r = avec(r, QUATRE_AUTRES.objet);
        return QUATRE_AUTRES;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/look`);
    const carte = within(
      await screen.findByRole("region", { name: PREMIER!.nom }),
    );
    await utilisateur.click(
      carte.getByRole("button", {
        name: `Modifier la consigne de ${PREMIER!.nom}`,
      }),
    );
    const champ = carte.getByRole("textbox", {
      name: "Consigne envoyée à l'IA",
    });
    expect(champ).toHaveValue(PREMIER!.consigne);
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "Une consigne réécrite à la main.");
    await utilisateur.click(
      carte.getByRole("button", {
        name: /Refaire 4 images avec cette consigne · 12 crédits/,
      }),
    );
    await waitFor(() =>
      expect(carte.getAllByText(/En attente|Meshy/).length).toBeGreaterThan(0),
    );
    const ecrits = appels
      .filter((a) => a.methode !== "GET")
      .map((a) => [a.methode, a.corps]);
    expect(ecrits).toEqual([
      ["PUT", { consigne: "Une consigne réécrite à la main." }],
      ["POST", {}],
    ]);
    expect(carte.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("une consigne refusée se dit sous son champ, avec sa règle ; le champ s'arrête à 1 000 caractères et les compte", async () => {
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: REFERENCES,
      [`PUT /api/lots/${LID}/objets/${PREMIER!.id}/consigne`]: () =>
        reponseRefus(422, {
          consigne: "1 000 caractères au plus (1 004 aujourd'hui)",
        }),
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/look`);
    const carte = within(
      await screen.findByRole("region", { name: PREMIER!.nom }),
    );
    await utilisateur.click(
      carte.getByRole("button", {
        name: `Modifier la consigne de ${PREMIER!.nom}`,
      }),
    );
    const champ = carte.getByRole("textbox", {
      name: "Consigne envoyée à l'IA",
    });
    expect(champ).toHaveAttribute("maxlength", "1000");
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "Une amphore haute.");
    expect(carte.getByText(/^18\/1[\s\u202f]000$/)).toBeInTheDocument();
    await utilisateur.click(
      carte.getByRole("button", {
        name: /Refaire 4 images avec cette consigne/,
      }),
    );
    const refus = await carte.findByText(
      "1 000 caractères au plus (1 004 aujourd'hui)",
    );
    expect(champ).toHaveAttribute("aria-invalid", "true");
    expect(champ.getAttribute("aria-describedby")).toContain(refus.id);
    await waitFor(() => expect(champ).toHaveFocus());
    // Refusée, la consigne ne demande pas d'images.
    expect(appels.some((a) => a.chemin.endsWith("/propositions"))).toBe(false);
  });

  it("ta propre image : envoyée, elle devient le choix ; « 4 images d'après ton image » part avec elle comme modèle", async () => {
    let r = REFERENCES;
    const perso = OBJET_IMAGE_DONNEE.propositions.find(
      (p) => p.genre === "perso",
    )!;
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: () => r,
      [`POST /api/lots/${LID}/objets/${DEUXIEME!.id}/image`]: () => {
        r = avec(r, OBJET_IMAGE_DONNEE);
        return OBJET_IMAGE_DONNEE;
      },
      [`POST /api/lots/${LID}/objets/${DEUXIEME!.id}/propositions`]: {
        ...QUATRE_AUTRES,
        objet: {
          ...OBJET_IMAGE_DONNEE,
          preparation: QUATRE_AUTRES.objet.preparation,
        },
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/look`);
    const carte = within(
      await screen.findByRole("region", { name: DEUXIEME!.nom }),
    );
    const fichier = new File(["png"], "croquis.png", { type: "image/png" });
    await utilisateur.upload(
      carte.getByLabelText(`Choisir ton image pour ${DEUXIEME!.nom}`),
      fichier,
    );
    const tuile = await carte.findByRole("button", {
      name: `Ton image pour ${DEUXIEME!.nom}`,
    });
    expect(tuile).toHaveAttribute("aria-pressed", "true");
    expect(
      appels.some(
        (a) =>
          a.methode === "POST" &&
          a.chemin === `/api/lots/${LID}/objets/${DEUXIEME!.id}/image`,
      ),
    ).toBe(true);
    await utilisateur.click(
      carte.getByRole("button", {
        name: /4 images d'après ton image · 12 crédits/,
      }),
    );
    await waitFor(() =>
      expect(appels.some((a) => a.chemin.endsWith("/propositions"))).toBe(true),
    );
    expect(
      appels.find((a) => a.chemin.endsWith("/propositions"))!.corps,
    ).toEqual({ modele_id: perso.id });
  });

  it("une préparation en échec : le motif et Réessayer, avec son prix", async () => {
    const enEchec: References = {
      ...REFERENCES,
      objets: [
        {
          ...PREMIER!,
          propositions: [],
          preparation: null,
          erreur: {
            tache_id: 77,
            message: "crédits Meshy insuffisants",
            peut_relancer: true,
            relancer: "Réessayer · 12 crédits",
            prix: 12,
          },
        },
      ],
    };
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/references`]: enEchec,
      "POST /api/taches/77/relancer": {},
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/look`);
    const alerte = await screen.findByRole("alert");
    expect(alerte).toHaveTextContent(
      "Préparation en échec : crédits Meshy insuffisants",
    );
    await utilisateur.click(
      within(alerte).getByRole("button", { name: "Réessayer · 12 crédits" }),
    );
    // Le prix affiché part avec le clic : l'app le refuse s'il a changé.
    await waitFor(() =>
      expect(
        appels.find(
          (a) => a.methode === "POST" && a.chemin === "/api/taches/77/relancer",
        )?.corps,
      ).toEqual({ prix: 12 }),
    );
  });
});
