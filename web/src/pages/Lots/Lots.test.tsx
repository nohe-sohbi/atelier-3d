import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ObjetsLot } from "../../api/types";
import {
  DEMANDE,
  DEMANDE_ECRITE,
  ESTIMATION_APPLIQUER,
  LOTS,
  LOTS_ARCHIVES,
  LOTS_AUCUN_GARDE,
  LOTS_ECHEC,
  LOTS_TERMINE,
  LOTS_VIDES,
  LOT_ARCHIVE,
  LOT_DUPLIQUE,
  LOT_ENTETE,
  LOT_ENTETE_PROPOSE,
  LOT_ENTETE_STYLE_PLUS_RECENT,
  LOT_VALIDE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJETS,
  OBJETS_PASSE_EN_IA,
  OBJETS_UN_DECOCHE,
  OBJETS_VIDES,
  PROPOSITION_LANCEE,
  REFERENCES,
  REFERENCES_EN_PREPARATION,
  REFUS_VALIDATION,
  STYLES,
  TACHE_TERMINEE,
  mockApi,
  reponseErreur,
  reponseRefus,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";
import { ilYA, texteDimensions, texteResume } from "./commun";

/** « Choisir les looks · 12 crédits → » : le libellé et le prix viennent de l'API. */
const CHOISIR_LES_LOOKS = /^Choisir les looks · .+ →$/;

afterEach(() => vi.unstubAllGlobals());

const LID = LOT_ENTETE_PROPOSE.id;
const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
};
/** Le Brief d'un lot dont la liste a été proposée (Claude simulé). */
const BRIEF = {
  ...BASE,
  [`GET /api/lots/${LID}`]: LOT_ENTETE_PROPOSE,
  [`GET /api/lots/${LID}/objets`]: OBJETS,
};
const A_CREER = OBJETS.objets.find((o) => o.voie === "a_creer")!;
const DECOCHE = OBJETS.objets.find((o) =>
  OBJETS_UN_DECOCHE.objets.some((x) => x.id === o.id && x.retire && !o.retire),
)!;

describe("Lots", () => {
  it("liste les lots de l'API : filtres avec compteurs, étape, où il en est, lien vers l'étape", async () => {
    const { appels } = mockApi({
      ...BASE,
      "GET /api/lots": (_i: unknown, url: URL) =>
        url.searchParams.get("groupe") === "termines"
          ? { ...LOTS, lots: [] }
          : LOTS,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/projets");
    expect(
      screen.getByRole("heading", { level: 1, name: "Projets" }),
    ).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "Projets" });
    const lot = LOTS.lots[0]!;
    const ligne = within(table).getByRole("row", { name: new RegExp(lot.nom) });
    expect(within(ligne).getByRole("link", { name: lot.nom })).toHaveAttribute(
      "href",
      lot.lien,
    );
    expect(within(ligne).getByText(lot.libelle_etape)).toBeInTheDocument();
    expect(within(ligne).getByText(lot.statut)).toHaveClass(`ton--${lot.ton}`);
    expect(within(ligne).getByText(lot.detail)).toBeInTheDocument();
    // Le style se nomme par son nom et sa version, jamais par son code.
    expect(within(ligne).getByText(lot.style!.libelle)).toBeInTheDocument();
    expect(lot.style!.libelle).toBe("Rome antique stylisée · v1");
    expect(within(ligne).queryByText(lot.style!.code)).not.toBeInTheDocument();
    expect(within(table).getAllByRole("row")).toHaveLength(
      LOTS.lots.length + 1,
    );

    const filtres = within(
      screen.getByRole("group", { name: "Filtrer les projets" }),
    );
    expect(
      filtres.getByRole("button", { name: `Tous · ${LOTS.compteurs.tous}` }),
    ).toHaveAttribute("aria-pressed", "true");
    await utilisateur.click(
      filtres.getByRole("button", {
        name: `Terminés · ${LOTS.compteurs.termines}`,
      }),
    );
    expect(await screen.findByText("Aucun projet terminé")).toBeInTheDocument();
    expect(appels.some((a) => a.chemin === "/api/lots?groupe=termines")).toBe(
      true,
    );
    expect(filtres.getByRole("button", { name: /^Terminés/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("un projet dont un objet est en échec : « 1 objet en échec », et « Réparer » ouvre sa Fabrication", async () => {
    mockApi({ ...BASE, "GET /api/lots": LOTS_ECHEC });
    rendreApp("/projets");
    await screen.findByRole("table", { name: "Projets" });
    const lot = LOTS_ECHEC.lots.find((l) => l.ton === "echec")!;
    expect(lot.statut).toBe("1 objet en échec");
    const reparer = screen.getByRole("link", { name: `Réparer : ${lot.nom}` });
    expect(reparer).toHaveAttribute("href", `/projets/${lot.id}/fabrication`);
    const ligne = within(reparer.closest("tr")!);
    // L'échec se lit en mots, pas seulement à sa couleur.
    expect(ligne.getByText("1 objet en échec")).toHaveClass("ton--echec");
    expect(ligne.getByText(lot.detail)).toBeInTheDocument();
    expect(ligne.getByText(lot.libelle_etape)).toBeInTheDocument();
    // Les autres lignes disent ce qui les attend, avec leur geste.
    for (const l of LOTS_ECHEC.lots)
      for (const a of l.actions)
        expect(
          screen.getByRole("link", { name: `${a.texte} : ${l.nom}` }),
        ).toHaveAttribute("href", a.vers);
  });

  it("un projet terminé : « Télécharger à nouveau » donne son pack, son nom ouvre l'étape Jeu", async () => {
    mockApi({ ...BASE, "GET /api/lots": LOTS_TERMINE });
    rendreApp("/projets");
    const table = await screen.findByRole("table", { name: "Projets" });
    const lot = LOTS_TERMINE.lots.find((l) => l.statut === "Terminé")!;
    expect(lot.lien).toMatch(/^\/api\/fichiers\/packs\/.+\.zip$/);
    const ligne = within(table).getByRole("row", { name: new RegExp(lot.nom) });
    expect(within(ligne).getByText(lot.detail)).toBeInTheDocument();
    const action = within(ligne).getByRole("link", {
      name: `Télécharger à nouveau : ${lot.nom}`,
    });
    expect(action).toHaveAttribute("href", lot.lien);
    expect(action).toHaveAttribute("download");
    expect(within(ligne).getByRole("link", { name: lot.nom })).toHaveAttribute(
      "href",
      `/projets/${lot.id}/jeu`,
    );
  });

  it("tout jeté : la ligne dit « Aucun objet gardé » et propose « Revenir dessus » et « Archiver ce projet »", async () => {
    const lot = LOTS_AUCUN_GARDE.lots.find(
      (l) => l.statut === "Aucun objet gardé",
    )!;
    let archive = false;
    const { appels } = mockApi({
      ...BASE,
      "GET /api/lots": (_i: unknown, url: URL) =>
        url.searchParams.get("groupe") === "archives"
          ? LOTS_ARCHIVES
          : archive
            ? { ...LOTS_ARCHIVES, lots: [] }
            : LOTS_AUCUN_GARDE,
      [`POST /api/lots/${lot.id}/archiver`]: () => {
        archive = true;
        return LOT_ARCHIVE;
      },
    });
    const u = userEvent.setup();
    rendreApp("/projets");
    const table = await screen.findByRole("table", { name: "Projets" });
    const ligne = within(
      within(table).getByRole("row", { name: new RegExp(lot.nom) }),
    );
    expect(ligne.getByText("Aucun objet gardé")).toBeInTheDocument();
    expect(
      ligne.getByRole("link", { name: `Revenir dessus : ${lot.nom}` }),
    ).toHaveAttribute("href", `/projets/${lot.id}/validation`);
    // Rien n'invite à essayer.
    expect(ligne.queryByRole("link", { name: /Essayer|Essai/ })).toBeNull();

    await u.click(
      ligne.getByRole("button", { name: `Archiver ce projet : ${lot.nom}` }),
    );
    expect(
      await screen.findByText("Aucun projet pour l'instant"),
    ).toBeInTheDocument();
    expect(
      appels.filter((a) => a.methode === "POST").map((a) => a.chemin),
    ).toEqual([`/api/lots/${lot.id}/archiver`]);
  });

  it("« Archivés » : le projet archivé y est seul, et « Désarchiver » le remet", async () => {
    const lot = LOTS_ARCHIVES.lots[0]!;
    expect(lot.statut).toBe("Archivé");
    const { appels } = mockApi({
      ...BASE,
      "GET /api/lots": LOTS_ARCHIVES,
      [`POST /api/lots/${lot.id}/desarchiver`]: LOT_ARCHIVE,
    });
    const u = userEvent.setup();
    rendreApp("/projets?groupe=archives");
    const filtres = within(
      screen.getByRole("group", { name: "Filtrer les projets" }),
    );
    expect(
      await filtres.findByRole("button", {
        name: `Archivés · ${LOTS_ARCHIVES.compteurs.archives}`,
      }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(appels.some((a) => a.chemin === "/api/lots?groupe=archives")).toBe(
      true,
    );
    const table = await screen.findByRole("table", { name: "Projets" });
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    await u.click(
      within(table).getByRole("button", { name: `Désarchiver : ${lot.nom}` }),
    );
    await waitFor(() =>
      expect(
        appels.filter((a) => a.methode === "POST").map((a) => a.chemin),
      ).toEqual([`/api/lots/${lot.id}/desarchiver`]),
    );
  });

  it("une action de ligne refusée par le serveur dit pourquoi", async () => {
    const lot = LOTS_AUCUN_GARDE.lots.find(
      (l) => l.statut === "Aucun objet gardé",
    )!;
    mockApi({
      ...BASE,
      "GET /api/lots": LOTS_AUCUN_GARDE,
      [`POST /api/lots/${lot.id}/archiver`]: () =>
        reponseErreur(
          409,
          "un travail du projet est encore en cours : attends qu'il finisse pour l'archiver",
        ),
    });
    const u = userEvent.setup();
    rendreApp("/projets");
    await u.click(
      await screen.findByRole("button", {
        name: `Archiver ce projet : ${lot.nom}`,
      }),
    );
    const refus = await screen.findByRole("alert");
    expect(refus).toHaveTextContent("un travail du projet est encore en cours");
    // Le refus se dit sur la ligne du projet, sous ses boutons, pas au-dessus du tableau.
    expect(refus.closest("tr")).toBe(
      screen
        .getByRole("button", { name: `Archiver ce projet : ${lot.nom}` })
        .closest("tr"),
    );
  });

  it("sans projet : état vide et Nouveau projet", async () => {
    mockApi({ ...BASE, "GET /api/lots": LOTS_VIDES });
    rendreApp("/projets");
    expect(
      await screen.findByText("Aucun projet pour l'instant"),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", { name: "Nouveau projet" }).length,
    ).toBeGreaterThan(1);
  });

  it("/lots/nouveau ramène à l'écran Créer, sans rien créer", async () => {
    const { appels } = mockApi({ ...BASE, "GET /api/styles": STYLES });
    rendreApp("/lots/nouveau");
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Que veux-tu créer ?",
      }),
    ).toBeInTheDocument();
    expect(appels.filter((a) => a.methode === "POST")).toHaveLength(0);
  });

  it("/projets/:id ouvre le projet sur l'étape où il en est", async () => {
    mockApi({
      ...BASE,
      [`GET /api/lots/${LID}`]: LOT_VALIDE,
      [`GET /api/lots/${LID}/references`]: REFERENCES,
    });
    rendreApp(`/projets/${LID}`);
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
  });
});

describe("En-tête de projet", () => {
  it("étapes non atteintes verrouillées, étape courante marquée, puce du style vers Styles, ligne d'état", async () => {
    mockApi(BRIEF);
    rendreApp(`/projets/${LID}/objets`);
    const etapes = within(
      await screen.findByRole("list", { name: "Étapes du projet" }),
    );
    expect(
      etapes
        .getAllByRole("listitem")
        .map((li) =>
          li.textContent?.replace(/\(terminée\)/, "").replace(/^\S/, ""),
        ),
    ).toEqual([
      // L'étape affichée est celle où en est le projet : la frise le dit en toutes lettres aux lecteurs d'écran.
      "Objets (en cours)",
      "Look",
      "Fabrication",
      "Validation",
      "Essai",
      "Jeu",
    ]);
    expect(etapes.getByText("Objets").closest("li")).toHaveAttribute(
      "aria-current",
      "step",
    );
    // On regarde l'étape où en est le projet : rien à rejoindre.
    expect(
      screen.queryByRole("link", { name: "Aller à l'étape en cours" }),
    ).not.toBeInTheDocument();
    for (const nom of [/Look/, /Fabrication/, /Validation/, /Essai/, /Jeu/])
      expect(etapes.getByRole("link", { name: nom })).toHaveAttribute(
        "aria-disabled",
        "true",
      );
    expect(
      screen.getByRole("heading", { level: 1, name: LOT_ENTETE_PROPOSE.nom }),
    ).toBeInTheDocument();
    // La puce du style dit son nom et sa version ; son code reste dans le lien qui l'ouvre dans Styles.
    expect(
      screen.getByRole("link", { name: "Rome antique stylisée · v1" }),
    ).toHaveAttribute(
      "href",
      `/styles?style=${LOT_ENTETE_PROPOSE.style!.code}`,
    );
    expect(
      screen.queryByText(LOT_ENTETE_PROPOSE.style!.code),
    ).not.toBeInTheDocument();
    expect(screen.getByText(LOT_ENTETE_PROPOSE.ligne_etat)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Appliquer la v/ }),
    ).not.toBeInTheDocument();
  });

  it("renommer envoie PATCH {nom} ; Dupliquer ouvre la copie", async () => {
    const { appels, fetchMock } = mockApi({
      ...BRIEF,
      [`PATCH /api/lots/${LID}`]: { ...LOT_ENTETE_PROPOSE, nom: "Mon lot" },
      [`POST /api/lots/${LID}/dupliquer`]: LOT_DUPLIQUE,
      [`GET /api/lots/${LOT_DUPLIQUE.id}`]: LOT_DUPLIQUE,
      [`GET /api/lots/${LOT_DUPLIQUE.id}/objets`]: OBJETS_VIDES,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    await utilisateur.click(
      await screen.findByRole("button", { name: "Renommer le projet" }),
    );
    const champ = screen.getByLabelText("Nom du projet");
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "Mon lot{Enter}");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Mon lot" }),
    ).toBeInTheDocument();
    expect(
      appels.find(
        (a) => a.methode === "PATCH" && a.chemin === `/api/lots/${LID}`,
      )?.corps,
    ).toEqual({ nom: "Mon lot" });

    await utilisateur.click(
      screen.getByRole("button", { name: "Dupliquer le projet" }),
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: LOT_DUPLIQUE.nom }),
    ).toBeInTheDocument();
    // Le clic porte sa clé : le même clic envoyé deux fois ne fait qu'une copie.
    const envoi = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).endsWith(`/lots/${LID}/dupliquer`) &&
        init?.method === "POST",
    );
    expect(new Headers(envoi?.[1]?.headers).get("Idempotency-Key")).toMatch(
      /^[0-9a-f-]{32,36}$/,
    );
  });

  it("renommer : 120 caractères au plus, comptés ; un nom vide se refuse sous le champ sans rien envoyer, comme le refus de l'API", async () => {
    let refuse = true;
    const { appels } = mockApi({
      ...BRIEF,
      [`PATCH /api/lots/${LID}`]: () =>
        refuse
          ? reponseRefus(422, { nom: "120 caractères au plus" })
          : { ...LOT_ENTETE_PROPOSE, nom: "Port de pêche" },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    await utilisateur.click(
      await screen.findByRole("button", { name: "Renommer le projet" }),
    );
    const champ = screen.getByLabelText("Nom du projet");
    // La saisie s'arrête à 120 caractères, et le champ les compte.
    expect(champ).toHaveAttribute("maxlength", "120");
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "Port de pêche");
    expect(screen.getByText("13/120")).toBeInTheDocument();

    // Vide : refusé sous le champ, avant tout envoi ; la page y descend et le champ reçoit le focus.
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "   {Enter}");
    const refus = screen.getByText("Donne un nom au projet");
    expect(champ).toHaveAttribute("aria-invalid", "true");
    expect(champ.getAttribute("aria-describedby")).toContain(refus.id);
    expect(champ).toHaveFocus();
    expect(appels.some((a) => a.methode === "PATCH")).toBe(false);

    // Retapé, le refus s'efface ; celui de l'API se dit aussi sous le champ.
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "Port de pêche");
    expect(
      screen.queryByText("Donne un nom au projet"),
    ).not.toBeInTheDocument();
    expect(champ).not.toHaveAttribute("aria-invalid");
    await utilisateur.keyboard("{Enter}");
    expect(
      await screen.findByText("120 caractères au plus"),
    ).toBeInTheDocument();
    expect(champ).toHaveAttribute("aria-invalid", "true");

    // Accepté : le titre prend le nom.
    refuse = false;
    await utilisateur.keyboard("{Enter}");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Port de pêche" }),
    ).toBeInTheDocument();
  });

  it("« Appliquer la v2 » quand le style a une version plus récente : l'estimation seulement", async () => {
    mockApi({
      ...BASE,
      [`GET /api/lots/${LID}`]: LOT_ENTETE_STYLE_PLUS_RECENT,
      [`GET /api/lots/${LID}/appliquer-style`]: ESTIMATION_APPLIQUER,
      [`GET /api/lots/${LID}/references`]: REFERENCES,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/look`);
    // La version plus récente (version 1) se compte à partir de 1 : « v2 », nommée par son libellé.
    const v = LOT_ENTETE_STYLE_PLUS_RECENT.style_plus_recent!;
    expect(v.version).toBe(1);
    await utilisateur.click(
      await screen.findByRole("button", { name: "Appliquer la v2" }),
    );
    const fenetre = screen.getByRole("dialog", {
      name: "Appliquer « Rome antique stylisée · v2 »",
    });
    expect(
      await within(fenetre).findByText(
        new RegExp(
          `${ESTIMATION_APPLIQUER.objets_ia.length} objets? faits? par IA à refaire`,
        ),
      ),
    ).toBeInTheDocument();
    expect(within(fenetre).getByRole("status")).toHaveTextContent(
      ESTIMATION_APPLIQUER.raison,
    );
    // La fenêtre ne promet que ce qu'elle fait : elle chiffre, sans « étape du plan » ni objet « régénéré ».
    expect(fenetre).not.toHaveTextContent(/du plan|régénér|objets? code/);
  });
});

describe("Brief", () => {
  it("liste simulée : bandeau, pastilles de voie, dimensions, raison, résumé ; hors périmètre non cochable", async () => {
    mockApi(BRIEF);
    rendreApp(`/projets/${LID}/objets`);
    const liste = within(
      await screen.findByRole("list", { name: "Objets proposés" }),
    );
    expect(screen.getByText(/Liste simulée/)).toBeInTheDocument();
    expect(liste.getAllByRole("listitem")).toHaveLength(OBJETS.objets.length);
    for (const o of OBJETS.objets) {
      const item = within(liste.getByText(o.nom).closest("li")!);
      expect(item.getByRole("checkbox", { name: o.nom })).toHaveProperty(
        "checked",
        !o.retire,
      );
      expect(item.getByText(texteDimensions(o.dimensions))).toBeInTheDocument();
      if (o.raison_voie)
        expect(item.getByText(o.raison_voie)).toBeInTheDocument();
    }
    const hors = OBJETS.objets.find((o) => o.voie === "hors_perimetre")!;
    expect(screen.getByRole("checkbox", { name: hors.nom })).toBeDisabled();
    expect(screen.getAllByText("À créer").length).toBe(
      OBJETS.objets.filter((o) => o.voie === "a_creer").length,
    );
    expect(
      screen.getAllByRole("button", {
        name: "Préparer la demande pour Claude Code",
      }),
    ).toHaveLength(OBJETS.objets.filter((o) => o.voie === "a_creer").length);
    expect(screen.getByText(texteResume(OBJETS.resume))).toBeInTheDocument();
    expect(
      screen.getByText(`${OBJETS.resume.retenus} objets retenus`),
    ).toBeInTheDocument();
  });

  it("chaque ligne dit sa façon de fabriquer avec son prix ; un objet d'avant, « mixte », offre les façons qu'il peut prendre", async () => {
    const parIa = OBJETS.objets.find((o) => o.voie === "ia")!;
    expect(parIa.voie_texte).toBe("Par IA · 42 crédits");
    // Dérivé du contrat (même forme) : un objet resté « mixte » dans une liste d'avant, pas encore validée.
    const mixte = {
      ...parIa,
      voie: "mixte" as const,
      voie_texte: null,
      facons: [
        { texte: "Par IA · 42 crédits", voie: "ia" as const },
        { texte: "Par script · gratuit", voie: "code" as const },
      ],
    };
    const avant = {
      ...OBJETS,
      objets: OBJETS.objets.map((o) => (o.id === parIa.id ? mixte : o)),
    };
    const { appels } = mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}/objets`]: avant,
      [`PATCH /api/lots/${LID}/objets/${parIa.id}`]: OBJETS,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const liste = within(
      await screen.findByRole("list", { name: "Objets proposés" }),
    );
    // Les autres lignes disent leur façon et leur prix, telles que l'API les donne.
    for (const o of avant.objets.filter((x) => x.voie_texte && !x.retire))
      expect(
        within(liste.getByText(o.nom).closest("li")!).getByText(o.voie_texte!),
      ).toBeInTheDocument();
    const choix = within(
      liste.getByRole("group", { name: `Façon de fabriquer ${mixte.nom}` }),
    );
    expect(choix.getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Par IA · 42 crédits",
      "Par script · gratuit",
    ]);
    await utilisateur.click(
      choix.getByRole("button", { name: "Par script · gratuit" }),
    );
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
        voie: "code",
      }),
    );
    // La liste relue : l'objet a sa façon, sa ligne n'offre plus de choix.
    await waitFor(() =>
      expect(
        screen.queryByRole("group", {
          name: `Façon de fabriquer ${mixte.nom}`,
        }),
      ).not.toBeInTheDocument(),
    );
  });

  it("décocher envoie PATCH {retenu: false} et le compteur suit la réponse", async () => {
    const { appels } = mockApi({
      ...BRIEF,
      [`PATCH /api/lots/${LID}/objets/${DECOCHE.id}`]: OBJETS_UN_DECOCHE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    await utilisateur.click(
      await screen.findByRole("checkbox", { name: DECOCHE.nom }),
    );
    expect(
      await screen.findByText(
        `${OBJETS_UN_DECOCHE.resume.retenus} objets retenus`,
      ),
    ).toBeInTheDocument();
    expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
      retenu: false,
    });
    expect(
      screen.getByRole("checkbox", { name: DECOCHE.nom }),
    ).not.toBeChecked();
  });

  it("recocher un objet retiré d'un projet dont l'essai est accepté pose d'abord sa question : rien ne part avant le oui", async () => {
    const question = `Remettre « ${DECOCHE.nom} » dans le projet ? L'essai accepté sera à refaire.`;
    // Dérivé du contrat (même forme) : l'objet décoché porte la question à poser avant de le recocher.
    const retire: typeof OBJETS = {
      ...OBJETS_UN_DECOCHE,
      objets: OBJETS_UN_DECOCHE.objets.map((o) =>
        o.id === DECOCHE.id ? { ...o, confirmation_remise: question } : o,
      ),
    };
    const { appels } = mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}/objets`]: retire,
      [`PATCH /api/lots/${LID}/objets/${DECOCHE.id}`]: OBJETS,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const patchs = () => appels.filter((a) => a.methode === "PATCH");
    await utilisateur.click(
      await screen.findByRole("checkbox", { name: DECOCHE.nom }),
    );
    const fenetre = within(
      await screen.findByRole("dialog", { name: "Remettre dans le projet" }),
    );
    expect(fenetre.getByText(question)).toBeInTheDocument();
    // « Annuler » : rien n'est envoyé, la case reste décochée.
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(patchs()).toHaveLength(0);
    expect(
      screen.getByRole("checkbox", { name: DECOCHE.nom }),
    ).not.toBeChecked();
    // Le oui part avec la case.
    await utilisateur.click(
      screen.getByRole("checkbox", { name: DECOCHE.nom }),
    );
    await utilisateur.click(
      within(
        await screen.findByRole("dialog", { name: "Remettre dans le projet" }),
      ).getByRole("button", { name: "Remettre dans le projet" }),
    );
    await waitFor(() => expect(patchs()).toHaveLength(1));
    expect(patchs()[0]!.corps).toEqual({ retenu: true, confirme: true });
    await waitFor(() =>
      expect(screen.getByRole("checkbox", { name: DECOCHE.nom })).toBeChecked(),
    );
  });

  it("décocher un objet d'un projet dont l'essai est accepté pose d'abord sa question : rien ne part avant le oui", async () => {
    const question = `Retirer « ${DECOCHE.nom} » du projet ? L'essai accepté sera à refaire.`;
    // Dérivé du contrat (même forme) : l'objet coché porte la question à poser avant de le décocher.
    const accepte: typeof OBJETS = {
      ...OBJETS,
      objets: OBJETS.objets.map((o) =>
        o.id === DECOCHE.id ? { ...o, confirmation_retrait: question } : o,
      ),
    };
    const { appels } = mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}/objets`]: accepte,
      [`PATCH /api/lots/${LID}/objets/${DECOCHE.id}`]: OBJETS_UN_DECOCHE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const patchs = () => appels.filter((a) => a.methode === "PATCH");
    await utilisateur.click(
      await screen.findByRole("checkbox", { name: DECOCHE.nom }),
    );
    const fenetre = within(
      await screen.findByRole("dialog", { name: "Retirer du projet" }),
    );
    expect(fenetre.getByText(question)).toBeInTheDocument();
    // « Annuler » : rien n'est envoyé, la case reste cochée.
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(patchs()).toHaveLength(0);
    expect(screen.getByRole("checkbox", { name: DECOCHE.nom })).toBeChecked();
    // Le oui part avec la case.
    await utilisateur.click(
      screen.getByRole("checkbox", { name: DECOCHE.nom }),
    );
    await utilisateur.click(
      within(
        await screen.findByRole("dialog", { name: "Retirer du projet" }),
      ).getByRole("button", { name: "Retirer du projet" }),
    );
    await waitFor(() => expect(patchs()).toHaveLength(1));
    expect(patchs()[0]!.corps).toEqual({ retenu: false, confirme: true });
    await waitFor(() =>
      expect(
        screen.getByRole("checkbox", { name: DECOCHE.nom }),
      ).not.toBeChecked(),
    );
  });

  it("Choisir les looks : son prix vient de l'API et part avec le clic ; un 409 s'affiche tel quel ; accepté, l'écran Look s'ouvre", async () => {
    let accepte = false;
    const { appels } = mockApi({
      ...BRIEF,
      [`POST /api/lots/${LID}/valider-brief`]: () =>
        accepte ? LOT_VALIDE : reponseErreur(409, REFUS_VALIDATION.erreur),
      [`GET /api/lots/${LID}/references`]: REFERENCES_EN_PREPARATION,
    });
    const utilisateur = userEvent.setup();
    // jsdom ne fait pas défiler la page : on note seulement vers quoi elle descend.
    const defiler = vi.fn();
    Element.prototype.scrollIntoView = defiler;
    rendreApp(`/projets/${LID}/objets`);
    await utilisateur.click(
      await screen.findByRole("button", { name: CHOISIR_LES_LOOKS }),
    );
    // Le prix que le bouton affiche part avec le clic : l'app le refuse s'il a changé.
    expect(
      appels.find((a) => a.chemin === `/api/lots/${LID}/valider-brief`)?.corps,
    ).toEqual({ prix: OBJETS.looks.prix });
    const refus = await screen.findByRole("alert");
    await waitFor(() => expect(defiler.mock.contexts).toContain(refus));
    delete (Element.prototype as Partial<Element>).scrollIntoView;
    expect(refus).toHaveTextContent(REFUS_VALIDATION.erreur);
    // Le refus se dit près du bouton qui l'a provoqué, dans sa barre, pas en haut de la liste ; la page y descend.
    const bouton = screen.getByRole("button", { name: CHOISIR_LES_LOOKS });
    expect(refus.parentElement).toBe(bouton.parentElement);
    accepte = true;
    await utilisateur.click(
      screen.getByRole("button", { name: CHOISIR_LES_LOOKS }),
    );
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/En attente/).length).toBeGreaterThan(0); // les 4 propositions se préparent
  });

  it("Choisir les looks qui dépasserait le plafond Meshy le dit et ne se clique pas", async () => {
    const texte = `Choisir les looks · ${OBJETS.looks.prix} crédits · dépasse ton plafond Meshy de 4`;
    mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}/objets`]: {
        ...OBJETS,
        looks: { ...OBJETS.looks, texte, desactive: true },
      },
    });
    rendreApp(`/projets/${LID}/objets`);
    expect(
      await screen.findByRole("button", { name: `${texte} →` }),
    ).toBeDisabled();
  });

  it("Les looks déjà demandés : l'étape Objets propose « Looks déjà demandés · Les voir », plus « Choisir les looks »", async () => {
    mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}/objets`]: {
        ...OBJETS,
        looks: {
          texte: "Looks déjà demandés · Les voir",
          vers: `/projets/${LID}/look`,
        },
      },
    });
    rendreApp(`/projets/${LID}/objets`);
    expect(
      await screen.findByRole("link", {
        name: "Looks déjà demandés · Les voir →",
      }),
    ).toHaveAttribute("href", `/projets/${LID}/look`);
    expect(
      screen.queryByRole("button", { name: /Choisir les looks/ }),
    ).not.toBeInTheDocument();
  });

  it("Proposer la liste : enregistre le besoin tapé, lance la tâche, suit la tâche, recharge la liste", async () => {
    let objets: ObjetsLot = OBJETS_VIDES;
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}`]: LOT_ENTETE,
      [`PATCH /api/lots/${LID}`]: LOT_ENTETE,
      [`GET /api/lots/${LID}/objets`]: () => objets,
      [`POST /api/lots/${LID}/proposition`]: () => {
        objets = OBJETS;
        return PROPOSITION_LANCEE;
      },
      [`GET /api/taches/${PROPOSITION_LANCEE.tache_id}`]: {
        ...TACHE_TERMINEE,
        id: PROPOSITION_LANCEE.tache_id,
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const besoin = await screen.findByLabelText("Ta demande");
    await utilisateur.clear(besoin);
    await utilisateur.type(besoin, "Des tonneaux et des caisses.");
    // Le bouton dit son prix, donné par l'API : en simulé, rien n'est payé.
    await utilisateur.click(
      screen.getByRole("button", {
        name: "Proposer la liste · simulé, gratuit",
      }),
    );
    expect(
      await screen.findByRole("list", { name: "Objets proposés" }),
    ).toBeInTheDocument();
    const ordre = appels
      .filter((a) => a.methode !== "GET")
      .map((a) => `${a.methode} ${a.chemin}`);
    expect(ordre).toEqual([
      `PATCH /api/lots/${LID}`,
      `POST /api/lots/${LID}/proposition`,
    ]);
    expect(appels.find((a) => a.methode === "PATCH")?.corps).toMatchObject({
      besoin: "Des tonneaux et des caisses.",
    });
    expect(
      screen.getByRole("button", {
        name: "Reproposer la liste · simulé, gratuit",
      }),
    ).toBeEnabled();
  });
});

describe("Objets · la demande et le style de Créer", () => {
  it("reprend la demande et le style, sans champ « Thème » ; la liste validée, ni eux ni la liste ne changent plus", async () => {
    mockApi(BRIEF);
    const { unmount } = rendreApp(`/projets/${LID}/objets`);
    const besoin = await screen.findByLabelText("Ta demande");
    expect(besoin).toHaveValue(LOT_ENTETE_PROPOSE.besoin);
    expect(besoin).not.toHaveAttribute("readonly");
    expect(screen.getByLabelText("Style")).toBeEnabled();
    expect(screen.queryByLabelText("Thème")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", {
        name: "Reproposer la liste · simulé, gratuit",
      }),
    ).toBeEnabled();
    unmount();

    // L'API dit la liste validée, d'après ses objets : l'étape Objets ne la repropose plus.
    mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}`]: {
        ...LOT_ENTETE_PROPOSE,
        liste_validee: true,
        etape_courante: 2,
      },
    });
    rendreApp(`/projets/${LID}/objets`);
    expect(await screen.findByLabelText("Ta demande")).toHaveAttribute(
      "readonly",
    );
    expect(screen.getByLabelText("Style")).toBeDisabled();
    expect(
      screen.getByText(/sa demande et son style ne changent plus/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /proposer la liste/i }),
    ).not.toBeInTheDocument();
  });
});

describe("Demande pour Claude Code", () => {
  it("chemin, Markdown, Copier, Écrire dans le dépôt, Échap", async () => {
    const { appels } = mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}/objets/${A_CREER.id}/demande`]: DEMANDE,
      [`POST /api/lots/${LID}/objets/${A_CREER.id}/demande`]: DEMANDE_ECRITE,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const item = (await screen.findByText(A_CREER.nom)).closest("li")!;
    const ouvreur = within(item).getByRole("button", {
      name: "Préparer la demande pour Claude Code",
    });
    await utilisateur.click(ouvreur);
    const fenetre = within(
      screen.getByRole("dialog", {
        name: `Demande pour Claude Code · ${A_CREER.nom}`,
      }),
    );
    expect(await fenetre.findByText(DEMANDE.chemin_md)).toBeInTheDocument();
    expect(fenetre.getByText("Pas encore écrite")).toBeInTheDocument();
    expect(fenetre.getByText(/# Script à écrire/)).toBeInTheDocument();

    await utilisateur.click(
      fenetre.getByRole("button", { name: "Copier le texte" }),
    );
    expect(await navigator.clipboard.readText()).toBe(DEMANDE.texte_a_coller); // presse-papiers de user-event
    expect(
      fenetre.getByRole("button", { name: "Texte copié" }),
    ).toBeInTheDocument();

    await utilisateur.click(
      fenetre.getByRole("button", { name: "Écrire dans le dépôt" }),
    );
    expect(
      await fenetre.findByText(DEMANDE_ECRITE.libelle_etat),
    ).toBeInTheDocument();
    expect(
      fenetre.getByRole("button", { name: "Demande écrite" }),
    ).toBeDisabled();
    expect(fenetre.getByRole("status")).toHaveTextContent(
      DEMANDE_ECRITE.script_attendu,
    );
    expect(appels.filter((a) => a.methode === "POST")).toHaveLength(1);

    await utilisateur.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(ouvreur).toHaveFocus();
  });

  it("Le faire par IA à la place : PATCH {voie: ia}, puis l'étape Objets relit la liste", async () => {
    let objets = OBJETS;
    const { appels } = mockApi({
      ...BRIEF,
      [`GET /api/lots/${LID}/objets`]: () => objets,
      [`GET /api/lots/${LID}/objets/${A_CREER.id}/demande`]: DEMANDE,
      [`PATCH /api/lots/${LID}/objets/${A_CREER.id}`]: () => {
        objets = OBJETS_PASSE_EN_IA;
        return OBJETS_PASSE_EN_IA;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/objets`);
    const item = (await screen.findByText(A_CREER.nom)).closest("li")!;
    await utilisateur.click(
      within(item).getByRole("button", {
        name: "Préparer la demande pour Claude Code",
      }),
    );
    await utilisateur.click(
      await screen.findByRole("button", {
        name: "Le faire par IA à la place",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(appels.find((a) => a.methode === "PATCH")?.corps).toEqual({
      voie: "ia",
    });
    // Sa ligne dit sa façon, avec son prix.
    const apres = OBJETS_PASSE_EN_IA.objets.find((o) => o.id === A_CREER.id)!;
    expect(apres.voie_texte).toBe("Par IA · 42 crédits");
    expect(
      await within(
        (await screen.findByText(A_CREER.nom)).closest("li")!,
      ).findByText(apres.voie_texte!),
    ).toBeInTheDocument();
  });
});

describe("outils des lots", () => {
  it("dates relatives et dimensions", () => {
    const maintenant = new Date("2026-10-19T12:00:00Z");
    expect(ilYA("2026-10-19T11:48:00Z", maintenant)).toBe("il y a 12 min");
    expect(ilYA("2026-10-18T09:00:00Z", maintenant)).toBe("hier");
    expect(
      texteDimensions({
        largeur: 0.65,
        profondeur: 0.2,
        hauteur: 1.1,
        source: "style",
        origine: "du style",
      }),
    ).toBe("0,65 × 0,20 × 1,10 m");
    expect(texteDimensions(null)).toBe("—");
  });
});
