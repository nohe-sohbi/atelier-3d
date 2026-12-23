import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ObjetsLot } from "../../api/types";
import {
  ESTIMATION_AJOUT,
  LOT_ENTETE_ECHEC,
  LOT_ENTETE_PROPOSE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJETS,
  OBJETS_LANCE,
  OBJETS_REPROPOSITION,
  OBJET_AJOUTE,
  REFUS_AJOUT,
  STYLES,
  mockApi,
  reponseRefus,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

/* L'étape Objets ne défait rien : « + Ajouter un objet », la taille et la façon sur la ligne, la case d'un objet lancé,
   la liste reproposée qui attend, et ce qui est tapé gardé en brouillon. Les réponses viennent du contrat. */

afterEach(() => vi.unstubAllGlobals());

const LID = LOT_ENTETE_PROPOSE.id;
const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
};
/** L'étape Objets d'un projet dont la liste est proposée, pas encore validée. */
const AVANT = {
  ...BASE,
  [`GET /api/lots/${LID}`]: LOT_ENTETE_PROPOSE,
  [`GET /api/lots/${LID}/objets`]: OBJETS,
  [`POST /api/lots/${LID}/estimation-ajout`]: ESTIMATION_AJOUT,
};
/** Le même projet, lancé : ses objets sont partis à la Fabrication. */
const LANCE = {
  ...BASE,
  [`GET /api/lots/${OBJETS_LANCE.lot_id}`]: LOT_ENTETE_ECHEC,
  [`GET /api/lots/${OBJETS_LANCE.lot_id}/objets`]: OBJETS_LANCE,
  [`POST /api/lots/${OBJETS_LANCE.lot_id}/estimation-ajout`]: ESTIMATION_AJOUT,
};
const LANTERNE = OBJET_AJOUTE.objets.find((o) => o.nom === "Lanterne")!;
const TAILLE = { largeur: "0,35", profondeur: "0,35", hauteur: "0,9" };

/** La fenêtre d'ajout, ouverte depuis l'étape Objets. */
async function ouvrirAjout(utilisateur: ReturnType<typeof userEvent.setup>) {
  await utilisateur.click(
    await screen.findByRole("button", { name: "+ Ajouter un objet" }),
  );
  return within(screen.getByRole("dialog", { name: "Ajouter un objet" }));
}

async function decrire(
  utilisateur: ReturnType<typeof userEvent.setup>,
  fenetre: ReturnType<typeof within>,
  nom = "Lanterne",
) {
  await utilisateur.type(fenetre.getByLabelText("Nom"), nom);
  for (const [cote, valeur] of [
    ["Largeur", TAILLE.largeur],
    ["Profondeur", TAILLE.profondeur],
    ["Hauteur", TAILLE.hauteur],
  ] as const)
    await utilisateur.type(fenetre.getByLabelText(cote), valeur);
}

describe("+ Ajouter un objet", () => {
  it("le nom tapé, l'API dit sa façon ; « Ajouter » envoie le nom, la taille et le prix avec la clé du clic ; l'objet arrive marqué", async () => {
    const vue = {
      ...OBJETS,
      objets: [...OBJETS.objets, LANTERNE],
      ajoute: { objet_id: LANTERNE.id, tache_id: null },
    };
    const { appels, fetchMock } = mockApi({
      ...AVANT,
      [`POST /api/lots/${LID}/objets`]: vue,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const fenetre = await ouvrirAjout(utilisateur);
    await decrire(utilisateur, fenetre);
    // La façon que l'objet prendra, avec son prix, avant le clic.
    expect(
      await fenetre.findByText(ESTIMATION_AJOUT.voie_texte!),
    ).toBeInTheDocument();
    await utilisateur.click(fenetre.getByRole("button", { name: "Ajouter" }));
    await waitFor(() =>
      expect(
        appels.find(
          (a) => a.methode === "POST" && a.chemin === `/api/lots/${LID}/objets`,
        )?.corps,
      ).toEqual({
        nom: "Lanterne",
        dimensions: { largeur: 0.35, profondeur: 0.35, hauteur: 0.9 },
        prix: 0,
      }),
    );
    // La clé du clic part avec lui : un double envoi n'ajoute qu'un objet.
    const envoi = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith(`/lots/${LID}/objets`) && init?.method === "POST",
    );
    expect(new Headers(envoi?.[1]?.headers).get("Idempotency-Key")).toMatch(
      /^[0-9a-f-]{32,36}$/,
    );
    const liste = within(
      await screen.findByRole("list", { name: "Objets proposés" }),
    );
    const ligne = within(liste.getByText("Lanterne").closest("li")!);
    expect(ligne.getByText("Ajouté à la main")).toBeInTheDocument();
    expect(
      screen.queryByRole("dialog", { name: "Ajouter un objet" }),
    ).not.toBeInTheDocument();
  });

  it("un nom vide ou un côté vide se refusent sous leur champ sans rien envoyer ; un refus de l'API se dit sous son champ", async () => {
    const regle = "Un nombre entre 0,01 et 100 mètres";
    const { appels } = mockApi({
      ...AVANT,
      [`POST /api/lots/${LID}/objets`]: reponseRefus(422, {
        "dimensions.hauteur": regle,
      }),
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const fenetre = await ouvrirAjout(utilisateur);
    await utilisateur.click(fenetre.getByRole("button", { name: "Ajouter" }));
    expect(fenetre.getByText(REFUS_AJOUT.champs.nom!)).toBeInTheDocument();
    expect(fenetre.getAllByText("Indique un nombre")).toHaveLength(3);
    expect(fenetre.getByLabelText("Nom")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(appels.filter((a) => a.methode === "POST")).toEqual([]);
    // Décrit, il part ; refusé par l'API, la règle se dit sous la hauteur.
    await decrire(utilisateur, fenetre);
    await fenetre.findByText(ESTIMATION_AJOUT.voie_texte!);
    await utilisateur.click(fenetre.getByRole("button", { name: "Ajouter" }));
    expect(await fenetre.findByText(regle)).toBeInTheDocument();
    expect(fenetre.getByLabelText("Hauteur")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
  });

  it("la liste validée : « Ajouter · 12 crédits », dont le clic porte le prix ; l'objet est au Look, et l'étape le dit", async () => {
    const lid = OBJETS_LANCE.lot_id;
    expect(OBJETS_LANCE.ajout.boutons.ia.texte).toBe("Ajouter · 12 crédits");
    const { appels } = mockApi({
      ...LANCE,
      [`POST /api/lots/${lid}/objets`]: OBJET_AJOUTE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${lid}/objets`);
    const fenetre = await ouvrirAjout(utilisateur);
    expect(fenetre.getByText(OBJETS_LANCE.ajout.aide!)).toBeInTheDocument();
    await decrire(utilisateur, fenetre);
    await utilisateur.click(
      await fenetre.findByRole("button", { name: "Ajouter · 12 crédits" }),
    );
    await waitFor(() =>
      expect(
        appels.find(
          (a) => a.methode === "POST" && a.chemin === `/api/lots/${lid}/objets`,
        )?.corps,
      ).toMatchObject({ nom: "Lanterne", prix: 12 }),
    );
    const annonce = await screen.findByText(
      /« Lanterne » est au Look : ses looks se préparent\./,
    );
    expect(
      within(annonce).getByRole("link", { name: "Le voir" }),
    ).toHaveAttribute("href", `/projets/${lid}/look`);
  });

  it("dans un projet dont l'essai est accepté, l'ajout pose d'abord sa question : rien ne part avant le second clic", async () => {
    const lid = OBJETS_LANCE.lot_id;
    const question =
      "Ajouter cet objet au projet ? L'essai accepté sera à refaire.";
    // Dérivé du contrat (même forme) : l'essai du projet est accepté.
    const accepte: ObjetsLot = {
      ...OBJETS_LANCE,
      ajout: { ...OBJETS_LANCE.ajout, confirmation: question },
    };
    const { appels } = mockApi({
      ...LANCE,
      [`GET /api/lots/${lid}/objets`]: accepte,
      [`POST /api/lots/${lid}/objets`]: OBJET_AJOUTE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${lid}/objets`);
    const fenetre = await ouvrirAjout(utilisateur);
    await decrire(utilisateur, fenetre);
    const bouton = await fenetre.findByRole("button", {
      name: "Ajouter · 12 crédits",
    });
    await utilisateur.click(bouton);
    expect(fenetre.getByRole("alert")).toHaveTextContent(question);
    expect(
      appels.filter(
        (a) => a.methode === "POST" && a.chemin.endsWith("/objets"),
      ),
    ).toEqual([]);
    await utilisateur.click(bouton);
    await waitFor(() =>
      expect(
        appels.find(
          (a) => a.methode === "POST" && a.chemin === `/api/lots/${lid}/objets`,
        )?.corps,
      ).toMatchObject({ prix: 12, confirme: true }),
    );
  });
});

describe("La ligne d'un objet", () => {
  it("dit d'où vient sa taille, et « Changer » l'ouvre : ses trois côtés, le bouton de l'API, le clic envoie la taille", async () => {
    const objet = OBJETS.objets[0]!;
    expect(objet.dimensions?.origine).toBe("du style");
    const { appels } = mockApi({
      ...AVANT,
      [`PATCH /api/lots/${LID}/objets/${objet.id}`]: OBJETS,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const liste = within(
      await screen.findByRole("list", { name: "Objets proposés" }),
    );
    // Ses trois côtés, comme la fenêtre et la Validation : largeur × profondeur × hauteur.
    const ligne = within(liste.getByText(objet.nom).closest("li")!);
    expect(ligne.getByText("0,65 × 0,20 × 1,10 m")).toBeInTheDocument();
    expect(ligne.getByText("du style")).toBeInTheDocument();
    await utilisateur.click(
      liste.getByRole("button", { name: `Changer la taille de ${objet.nom}` }),
    );
    const fenetre = within(
      screen.getByRole("dialog", { name: `Taille de « ${objet.nom} »` }),
    );
    expect(fenetre.getByLabelText("Largeur")).toHaveValue("0,65");
    await utilisateur.clear(fenetre.getByLabelText("Hauteur"));
    await utilisateur.type(fenetre.getByLabelText("Hauteur"), "1,2");
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Changer la taille" }),
    );
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
        dimensions: { largeur: 0.65, profondeur: 0.2, hauteur: 1.2 },
      }),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: `Taille de « ${objet.nom} »` }),
      ).not.toBeInTheDocument(),
    );
  });

  it("au Look, le bouton de la taille dit ce que son clic commande, et le clic porte ce prix", async () => {
    const objet = OBJETS.objets[2]!;
    // Dérivé du contrat (même forme) : l'objet, fait par IA, est au Look ; ses 4 images se redessineraient.
    const auLook: ObjetsLot = {
      ...OBJETS,
      objets: OBJETS.objets.map((o) =>
        o.id === objet.id
          ? {
              ...o,
              etape: "references",
              changer_taille: {
                texte: "Changer la taille · 12 crédits",
                prix: 12,
                corps: { prix: 12 },
                aide: "Ses 4 images se redessinent à cette taille.",
                desactive: false,
              },
            }
          : o,
      ),
    };
    const { appels } = mockApi({
      ...AVANT,
      [`GET /api/lots/${LID}/objets`]: auLook,
      [`PATCH /api/lots/${LID}/objets/${objet.id}`]: auLook,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    await utilisateur.click(
      await screen.findByRole("button", {
        name: `Changer la taille de ${objet.nom}`,
      }),
    );
    const fenetre = within(screen.getByRole("dialog"));
    expect(
      fenetre.getByText("Ses 4 images se redessinent à cette taille."),
    ).toBeInTheDocument();
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Changer la taille · 12 crédits" }),
    );
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "PATCH")?.corps).toMatchObject({
        prix: 12,
      }),
    );
  });

  it("au Look, revenir à une taille déjà demandée ne paie rien : la fenêtre le dit pour la taille tapée, et le clic porte ce prix", async () => {
    const objet = OBJETS.objets[2]!;
    const d = objet.dimensions!;
    // Dérivé du contrat (même forme) : l'objet, fait par IA, est au Look ; une série l'attend déjà à 1,20 m de haut.
    const auLook: ObjetsLot = {
      ...OBJETS,
      objets: OBJETS.objets.map((o) =>
        o.id === objet.id
          ? {
              ...o,
              etape: "references",
              changer_taille: {
                texte: "Changer la taille · 12 crédits",
                prix: 12,
                corps: { prix: 12 },
                aide: "Ses 4 images se redessinent à cette taille.",
                desactive: false,
                tailles_retrouvees: [
                  {
                    taille: {
                      largeur: d.largeur,
                      profondeur: d.profondeur,
                      hauteur: 1.2,
                    },
                    texte: "Changer la taille · gratuit",
                    prix: 0,
                    corps: { prix: 0 },
                    aide: "Ses 4 images à cette taille, déjà payées, reviennent.",
                    desactive: false,
                  },
                ],
              },
            }
          : o,
      ),
    };
    const { appels } = mockApi({
      ...AVANT,
      [`GET /api/lots/${LID}/objets`]: auLook,
      [`PATCH /api/lots/${LID}/objets/${objet.id}`]: auLook,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    await utilisateur.click(
      await screen.findByRole("button", {
        name: `Changer la taille de ${objet.nom}`,
      }),
    );
    const fenetre = within(screen.getByRole("dialog"));
    // Une taille jamais demandée : 4 images nouvelles, 12 crédits.
    await utilisateur.clear(fenetre.getByLabelText("Hauteur"));
    await utilisateur.type(fenetre.getByLabelText("Hauteur"), "1,3");
    expect(
      fenetre.getByRole("button", { name: "Changer la taille · 12 crédits" }),
    ).toBeInTheDocument();
    // La taille où sa série l'attend : elle revient, gratuite, et la fenêtre le dit avant le clic.
    await utilisateur.clear(fenetre.getByLabelText("Hauteur"));
    await utilisateur.type(fenetre.getByLabelText("Hauteur"), "1,2");
    expect(
      fenetre.getByText(
        "Ses 4 images à cette taille, déjà payées, reviennent.",
      ),
    ).toBeInTheDocument();
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Changer la taille · gratuit" }),
    );
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
        dimensions: {
          largeur: d.largeur,
          profondeur: d.profondeur,
          hauteur: 1.2,
        },
        prix: 0,
      }),
    );
  });

  it("propose l'autre façon : à l'étape Objets la façon et son prix, au Look le clic porte le prix de sa série", async () => {
    const aCreer = OBJETS.objets.find((o) => o.facons.length > 0)!;
    const parIa = OBJETS.objets.find((o) => o.voie === "ia")!;
    // Dérivé du contrat (même forme) : un objet fait par IA, au Look, qu'un script sait construire.
    const auLook: ObjetsLot = {
      ...OBJETS,
      objets: OBJETS.objets.map((o) =>
        o.id === parIa.id
          ? {
              ...o,
              etape: "references",
              facons: [
                {
                  texte: "Passer par script · gratuit",
                  voie: "code" as const,
                  prix: 0,
                  corps: { voie: "code" as const, prix: 0 },
                  aide: "Blender dessine 4 versions, sans crédit.",
                  desactive: false,
                },
              ],
            }
          : o,
      ),
    };
    const { appels } = mockApi({
      ...AVANT,
      [`GET /api/lots/${LID}/objets`]: auLook,
      [`PATCH /api/lots/${LID}/objets/${aCreer.id}`]: auLook,
      [`PATCH /api/lots/${LID}/objets/${parIa.id}`]: auLook,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const liste = within(
      await screen.findByRole("list", { name: "Objets proposés" }),
    );
    const choix = within(
      liste.getByRole("group", { name: `Façon de fabriquer ${aCreer.nom}` }),
    );
    expect(choix.getByText("Changer de façon :")).toBeInTheDocument();
    await utilisateur.click(
      choix.getByRole("button", { name: "Par IA · 42 crédits" }),
    );
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
        voie: "ia",
      }),
    );
    await utilisateur.click(
      within(
        liste.getByRole("group", { name: `Façon de fabriquer ${parIa.nom}` }),
      ).getByRole("button", { name: "Passer par script · gratuit" }),
    );
    await waitFor(() =>
      expect(appels.filter((a) => a.methode === "PATCH")[1]?.corps).toEqual({
        voie: "code",
        prix: 0,
      }),
    );
  });

  it("décocher un objet lancé pose d'abord sa question, qui dit ce qui est perdu : rien ne part avant le oui", async () => {
    const lid = OBJETS_LANCE.lot_id;
    const lance = OBJETS_LANCE.objets.find((o) => o.confirmation_retrait)!;
    expect(lance.confirmation_retrait).toBe(
      `Retirer « ${lance.nom} » du projet ? 42 crédits dépensés pour lui ne reviennent pas ; tu peux le remettre sans rien payer.`,
    );
    const { appels } = mockApi({
      ...LANCE,
      [`PATCH /api/lots/${lid}/objets/${lance.id}`]: OBJETS_LANCE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${lid}/objets`);
    const patchs = () => appels.filter((a) => a.methode === "PATCH");
    await utilisateur.click(
      await screen.findByRole("checkbox", { name: lance.nom }),
    );
    const fenetre = within(
      await screen.findByRole("dialog", { name: "Retirer du projet" }),
    );
    expect(fenetre.getByText(lance.confirmation_retrait!)).toBeInTheDocument();
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(patchs()).toHaveLength(0);
    await utilisateur.click(screen.getByRole("checkbox", { name: lance.nom }));
    await utilisateur.click(
      within(
        await screen.findByRole("dialog", { name: "Retirer du projet" }),
      ).getByRole("button", { name: "Retirer du projet" }),
    );
    await waitFor(() =>
      expect(patchs()[0]?.corps).toEqual({ retenu: false, confirme: true }),
    );
  });
});

describe("« Reproposer la liste »", () => {
  it("une liste qui ferait perdre un choix attend : la question, et « Annuler » envoie son corps ; la liste ne change pas", async () => {
    const lid = OBJETS_REPROPOSITION.lot_id;
    const question = OBJETS_REPROPOSITION.reproposition!;
    expect(question.texte).toBe(
      "1 choix sera perdu : « Objet simulé 6 » décoché",
    );
    let repondu = false;
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${lid}`]: { ...LOT_ENTETE_PROPOSE, id: lid },
      [`GET /api/lots/${lid}/objets`]: () =>
        repondu
          ? { ...OBJETS_REPROPOSITION, reproposition: null }
          : OBJETS_REPROPOSITION,
      [`POST /api/lots/${lid}/proposition/oublier`]: () => {
        repondu = true;
        return { ...OBJETS_REPROPOSITION, reproposition: null };
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${lid}/objets`);
    const alerte = await screen.findByText(question.texte);
    const bloc = within(alerte.closest("[role=alert]") as HTMLElement);
    expect(bloc.getByRole("button", { name: "Reproposer" })).toBeEnabled();
    await utilisateur.click(bloc.getByRole("button", { name: "Annuler" }));
    await waitFor(() =>
      expect(
        appels.find((a) => a.chemin === `/api/lots/${lid}/proposition/oublier`)
          ?.corps,
      ).toEqual(question.actions[1]!.corps),
    );
    await waitFor(() =>
      expect(screen.queryByText(question.texte)).not.toBeInTheDocument(),
    );
    expect(
      within(
        screen.getByRole("list", { name: "Objets proposés" }),
      ).getAllByRole("listitem"),
    ).toHaveLength(OBJETS_REPROPOSITION.objets.length);
  });
});

describe("Rien de tapé ne se perd à l'étape Objets", () => {
  it("la fenêtre d'ajout garde ce qui est tapé : fermée puis rouverte, l'écran remonté, il revient ; ajouté, il s'efface", async () => {
    const vue = {
      ...OBJETS,
      ajoute: { objet_id: LANTERNE.id, tache_id: null },
    };
    mockApi({ ...AVANT, [`POST /api/lots/${LID}/objets`]: vue });
    const utilisateur = userEvent.setup();
    const { unmount } = rendreApp(`/projets/${LID}/objets`);
    let fenetre = await ouvrirAjout(utilisateur);
    await utilisateur.type(fenetre.getByLabelText("Nom"), "Lanterne");
    await utilisateur.type(fenetre.getByLabelText("Hauteur"), "0,9");
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    fenetre = await ouvrirAjout(utilisateur);
    expect(fenetre.getByLabelText("Nom")).toHaveValue("Lanterne");
    expect(fenetre.getByLabelText("Hauteur")).toHaveValue("0,9");
    // L'écran quitté puis rouvert (une page rechargée) : rien n'est perdu.
    unmount();
    rendreApp(`/projets/${LID}/objets`);
    fenetre = await ouvrirAjout(utilisateur);
    expect(fenetre.getByLabelText("Nom")).toHaveValue("Lanterne");
    await utilisateur.type(fenetre.getByLabelText("Largeur"), "0,35");
    await utilisateur.type(fenetre.getByLabelText("Profondeur"), "0,35");
    await fenetre.findByText(ESTIMATION_AJOUT.voie_texte!);
    await utilisateur.click(fenetre.getByRole("button", { name: "Ajouter" }));
    // Ajouté : son brouillon a servi.
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "Ajouter un objet" }),
      ).not.toBeInTheDocument(),
    );
    fenetre = await ouvrirAjout(utilisateur);
    expect(fenetre.getByLabelText("Nom")).toHaveValue("");
  });

  it("la fenêtre de la taille garde ce qui est tapé, par objet : fermée puis rouverte, l'écran remonté, il revient ; enregistrée, il s'efface", async () => {
    const objet = OBJETS.objets[0]!;
    const { appels } = mockApi({
      ...AVANT,
      [`PATCH /api/lots/${LID}/objets/${objet.id}`]: OBJETS,
    });
    const utilisateur = userEvent.setup();
    const ouvrirTaille = async () => {
      await utilisateur.click(
        await screen.findByRole("button", {
          name: `Changer la taille de ${objet.nom}`,
        }),
      );
      return within(
        screen.getByRole("dialog", { name: `Taille de « ${objet.nom} »` }),
      );
    };
    const { unmount } = rendreApp(`/projets/${LID}/objets`);
    let fenetre = await ouvrirTaille();
    await utilisateur.clear(fenetre.getByLabelText("Hauteur"));
    await utilisateur.type(fenetre.getByLabelText("Hauteur"), "1,25");
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    fenetre = await ouvrirTaille();
    expect(fenetre.getByLabelText("Hauteur")).toHaveValue("1,25");
    expect(fenetre.getByLabelText("Largeur")).toHaveValue("0,65");
    // L'écran quitté puis rouvert (une page rechargée) : rien n'est perdu.
    unmount();
    rendreApp(`/projets/${LID}/objets`);
    fenetre = await ouvrirTaille();
    await waitFor(() =>
      expect(fenetre.getByLabelText("Hauteur")).toHaveValue("1,25"),
    );
    // Enregistrée : son brouillon a servi, il s'efface.
    await utilisateur.click(
      fenetre.getByRole("button", { name: "Changer la taille" }),
    );
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
        dimensions: { largeur: 0.65, profondeur: 0.2, hauteur: 1.25 },
      }),
    );
    await waitFor(() =>
      expect(
        window.localStorage.getItem(
          `atelier.brouillon.objets.${LID}.taille.${objet.id}`,
        ),
      ).toBeNull(),
    );
  });

  it("la demande tapée revient telle quelle sur l'écran remonté ; enregistrée, son brouillon s'efface", async () => {
    const { appels } = mockApi({
      ...AVANT,
      [`PATCH /api/lots/${LID}`]: LOT_ENTETE_PROPOSE,
    });
    const utilisateur = userEvent.setup();
    const { unmount } = rendreApp(`/projets/${LID}/objets`);
    const besoin = await screen.findByLabelText("Ta demande");
    await utilisateur.clear(besoin);
    await utilisateur.type(besoin, "Des barques et des filets.");
    // Rien n'est encore enregistré : la page quittée, puis rouverte.
    expect(appels.filter((a) => a.methode === "PATCH")).toEqual([]);
    unmount();
    rendreApp(`/projets/${LID}/objets`);
    const rendue = await screen.findByLabelText("Ta demande");
    await waitFor(() =>
      expect(rendue).toHaveValue("Des barques et des filets."),
    );
    // Le champ quitté : la demande s'enregistre, et son brouillon s'efface.
    await utilisateur.click(rendue);
    await utilisateur.tab();
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
        besoin: "Des barques et des filets.",
      }),
    );
    await waitFor(() =>
      expect(
        window.localStorage.getItem(`atelier.brouillon.objets.${LID}.demande`),
      ).toBeNull(),
    );
  });
});
