import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Generation, Reglages, TacheVue } from "../../api/types";
import {
  FABRICATION_RELANCEE,
  GENERATION,
  GENERATION_ECHEC,
  GENERATION_ECHECS,
  GENERATION_REFAIT,
  JOURNAL,
  LOT_ENTETE_ECHEC,
  LOT_ENTETE_PROPOSE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJET_REMIS,
  OBJET_RETIRE,
  REFERENCES,
  REFUS_RELANCE,
  REFUS_RETRAIT,
  REGLAGES,
  TACHES_RECENTES,
  mockApi,
  reponseErreur,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const LID = GENERATION.lot_id;
const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  [`GET /api/lots/${LID}`]: { ...LOT_ENTETE_PROPOSE, id: LID },
};
const PROPOSITION = GENERATION.taches.find((t) => t.type === "proposer_liste")!;

/** Le même lot, plus avancé : dérivé du contrat (même forme), comme le serait la réponse de l'API à l'étape 5. */
function avancee(): Generation {
  const [a, b, ...reste] = GENERATION.objets;
  const echec: TacheVue = {
    ...PROPOSITION,
    id: 99,
    etat: "echouee",
    tentatives: 4,
    erreur: "RuntimeError: Meshy injoignable",
    peut_relancer: true,
  };
  return {
    ...GENERATION,
    tuiles: {
      ...GENERATION.tuiles,
      prets_revue: 1,
      en_cours: 1,
      relances: 3,
      credits_utilises: 60,
      credits_simules: true,
    },
    objets: [
      {
        ...a!,
        statut: "Finition",
        ton: "run",
        pct: 40,
        etapes: a!.etapes.map((p, i) => ({
          ...p,
          etat: i < 2 ? "fait" : i === 2 ? "en_cours" : "a_faire",
        })),
      },
      {
        ...b!,
        statut: "Prêt à valider",
        ton: "good",
        pct: 100,
        etapes: b!.etapes.map((p) => ({ ...p, etat: "fait" })),
      },
      ...reste,
    ],
    taches: [echec, PROPOSITION],
  };
}

describe("Génération", () => {
  it("objets IA lancés vers Meshy : tuiles réelles, worker arrêté, 1re étape en cours, tâches du lot et leur journal", async () => {
    const g: Generation = { ...GENERATION, taches: [PROPOSITION] };
    mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/generation`]: g,
      [`GET /api/taches/${PROPOSITION.id}/journal`]: JOURNAL,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/fabrication`);
    const tuiles = within(
      await screen.findByRole("list", { name: "Où en est la fabrication" }),
    );
    expect(
      tuiles.getByText(`/ ${GENERATION.tuiles.fabriques}`),
    ).toBeInTheDocument();
    expect(
      tuiles.getByText(
        new RegExp(`sur ${GENERATION.tuiles.credits_prevus}.prévus`),
      ),
    ).toBeInTheDocument();
    // Des travaux attendent et rien ne les prend : l'écran le dit, avec son geste, sans commande à taper.
    expect(screen.getByText("L'app ne fabrique plus")).toHaveAttribute(
      "role",
      "alert",
    );
    expect(
      screen.getByRole("button", { name: "Relancer la fabrication" }),
    ).toHaveTextContent("Relancer");
    expect(screen.queryByText(/python dev\.py/)).not.toBeInTheDocument();
    // Aucune promesse d'une fabrication que l'app ne sait pas faire.
    expect(screen.queryByText(/étape 7/)).not.toBeInTheDocument();
    // Chaque carte dit l'étape où en est l'objet, seule, et depuis quand (l'heure vient du serveur).
    expect(GENERATION.objets.map((o) => o.statut)).toEqual(
      GENERATION.objets.map(() => "Meshy"),
    );
    expect(screen.getAllByText(/^Meshy · depuis \d+ (min|h)$/)).toHaveLength(
      GENERATION.objets.length,
    );
    expect(screen.queryByText("Génération en cours")).not.toBeInTheDocument();
    const objets = within(
      screen.getByRole("list", { name: "Objets du projet" }),
    );
    expect(
      objets.getAllByRole("listitem", { name: "" }).length,
    ).toBeGreaterThan(0);
    for (const o of GENERATION.objets) {
      const puces = within(
        screen.getByRole("list", { name: `Étapes de ${o.nom}` }),
      );
      // Le parcours d'un objet fait par IA : Meshy, Import, Finition, Contrôles, Rendus.
      expect(puces.getAllByRole("listitem")[0]).toHaveTextContent(
        "Meshy : en cours",
      );
      expect(puces.getAllByText(/: à faire/)).toHaveLength(4);
      expect(puces.getByText(/Contrôles/)).toBeInTheDocument();
      expect(puces.queryByText(/Tests/)).not.toBeInTheDocument();
      // L'image choisie aux Références sert de vignette tant que l'objet n'est pas rendu.
      expect(
        screen
          .getByRole("img", { name: `Vignette de ${o.nom}` })
          .getAttribute("src"),
      ).toMatch(/^\/api\/fichiers\/references\/\d+$/);
    }
    expect(
      screen.getByRole("button", { name: "Valider les objets · 0 prêt →" }),
    ).toBeDisabled();

    // Un seul mot pour le travail de l'app : « Travaux du projet », jamais « tâche » ; le bloc des objets se nomme
    // par ses objets, et ne se confond pas avec lui.
    expect(
      screen.getByRole("heading", { name: "Travaux du projet" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Les objets du projet" }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: /travaux/i })).toHaveLength(
      1,
    );
    expect(screen.getByText(PROPOSITION.libelle)).toBeInTheDocument();
    expect(screen.getByText("Terminé")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Relancer" }),
    ).not.toBeInTheDocument();
    await utilisateur.click(
      screen.getByRole("button", { name: `Journal : ${PROPOSITION.libelle}` }),
    );
    const journal = within(
      await screen.findByRole("list", {
        name: `Journal du travail ${PROPOSITION.id}`,
      }),
    );
    expect(
      await journal.findByText(new RegExp(JOURNAL.evenements[0]!.titre)),
    ).toBeInTheDocument();
    // Le journal dit le travail, puis ce qui lui arrive : « Proposition de la liste par Claude : créé ».
    expect(JOURNAL.evenements.map((e) => e.titre)).toContain(
      `${PROPOSITION.libelle} : terminé`,
    );
    expect(journal.queryByText(/[Tt]âche/)).not.toBeInTheDocument();
    expect(journal.getAllByRole("listitem")).toHaveLength(
      JOURNAL.evenements.length,
    );
  });

  it("en cours : puces, prêts pour la revue, relances, crédits simulés ; Relancer une tâche en échec", async () => {
    let g = avancee();
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/generation`]: () => g,
      "POST /api/taches/99/relancer": () => {
        g = {
          ...g,
          taches: g.taches.map((t) =>
            t.id === 99
              ? {
                  ...t,
                  etat: "en_attente",
                  erreur: null,
                  peut_relancer: false,
                  peut_annuler: true,
                }
              : t,
          ),
        };
        return {};
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/fabrication`);
    const premier = GENERATION.objets[0]!;
    const puces = within(
      await screen.findByRole("list", { name: `Étapes de ${premier.nom}` }),
    );
    expect(puces.getAllByText(/: fait/)).toHaveLength(2);
    expect(puces.getAllByRole("listitem")[2]).toHaveTextContent(
      "Finition : en cours",
    );
    expect(
      screen.getByRole("link", { name: "Valider les objets · 1 prêt →" }),
    ).toHaveAttribute("href", `/projets/${LID}/validation`);
    // La tuile compare la dépense à la prévision, et dit que rien n'est payé en simulé.
    expect(
      screen.getByText(
        new RegExp(`utilisés sur ${GENERATION.tuiles.credits_prevus} prévus`),
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/Simulé : rien n'est payé/)).toBeInTheDocument();
    expect(
      screen.getByText("RuntimeError: Meshy injoignable"),
    ).toBeInTheDocument();
    await utilisateur.click(screen.getByRole("button", { name: "Relancer" }));
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.methode === "POST" && a.chemin === "/api/taches/99/relancer",
        ),
      ).toBe(true),
    );
    expect(
      await screen.findByRole("button", { name: /^Annuler : / }),
    ).toBeInTheDocument();
  });

  it("une tâche qui tourne : l'écran se relit toutes les 2 s", async () => {
    const enCours: Generation = {
      ...GENERATION,
      taches: [
        {
          ...PROPOSITION,
          etat: "en_cours",
          progression: { pct: 40, texte: "Claude réfléchit" },
        },
      ],
    };
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/generation`]: enCours,
    });
    rendreApp(`/projets/${LID}/fabrication`);
    expect(await screen.findByText("Claude réfléchit")).toBeInTheDocument();
    const lectures = () =>
      appels.filter((a) => a.chemin === `/api/lots/${LID}/generation`).length;
    const avant = lectures();
    await waitFor(() => expect(lectures()).toBeGreaterThan(avant), {
      timeout: 3500,
    });
  });
});

describe("Génération · en-tête du lot", () => {
  it("le worker fait avancer un objet : l'en-tête du lot se relit (étapes et ligne d'état à jour)", async () => {
    const tourne: Generation = {
      ...GENERATION,
      taches: [
        {
          ...PROPOSITION,
          etat: "en_cours",
          progression: { pct: 40, texte: "Meshy simulé : objet 3D · 40 %" },
        },
      ],
    };
    let lectures = 0;
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/generation`]: () => {
        lectures += 1;
        const o = GENERATION.objets[0]!;
        return lectures < 2
          ? tourne
          : {
              ...tourne,
              objets: [
                { ...o, statut: "Prêt à valider", ton: "good", pct: 100 },
                ...GENERATION.objets.slice(1),
              ],
            };
      },
    });
    rendreApp(`/projets/${LID}/fabrication`);
    await screen.findByText("Meshy simulé : objet 3D · 40 %");
    const entetes = () =>
      appels.filter(
        (x) =>
          x.chemin.startsWith(`/api/lots/${LID}?`) ||
          x.chemin === `/api/lots/${LID}`,
      ).length;
    const avant = entetes();
    await waitFor(() => expect(entetes()).toBeGreaterThan(avant), {
      timeout: 3500,
    });
  });
});

describe("Génération · fabrication par code", () => {
  it("un échec : « En échec », son motif, « Refaire · gratuit », ou « Choisir une autre version · gratuit » (retour aux Références) ; un objet fini : vignette et planche", async () => {
    const [a, b] = GENERATION.objets;
    const essai = (id: number, etat: string, erreur: string | null = null) => ({
      id,
      numero: 1,
      etat,
      erreur,
    });
    // Dérivé du contrat (même forme) : le contrat n'a pas d'objet fait par script en échec.
    const g: Generation = {
      ...GENERATION,
      objets: [
        {
          ...a!,
          voie: "code",
          peut_fabriquer: true,
          peut_rechoisir: true,
          motif: null,
          essai: essai(40, "echec", "contrôles en échec : Dimensions"),
          ton: "echec",
          statut: "En échec",
          en_echec: true,
          detail: "Les contrôles ratent · Choisir une autre version",
          actions: [
            {
              texte: "Choisir une autre version · gratuit",
              post: `/api/lots/${LID}/objets/${a!.id}/rouvrir`,
              puis: `/projets/${LID}/look`,
            },
            {
              texte: "Refaire · gratuit",
              post: `/api/lots/${LID}/fabriquer`,
              corps: { objet_id: a!.id },
            },
          ],
          etapes: a!.etapes.map((p, i) => ({
            ...p,
            etat: i < 2 ? "fait" : i === 2 ? "echec" : "a_faire",
          })),
        },
        {
          ...b!,
          voie: "code",
          peut_fabriquer: false,
          peut_rechoisir: false,
          motif: "déjà fabriqué : il attend la revue",
          essai: essai(41, "pret"),
          vignette: "/api/fichiers/essais/41/vignette.png",
          planche: "/api/fichiers/essais/41/planche.png",
          asset_id: "TST_PROP_Objet_A",
          statut: "Prêt à valider",
          ton: "good",
          pct: 100,
          etapes: b!.etapes.map((p) => ({ ...p, etat: "fait" })),
        },
      ],
    };
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/generation`]: g,
      [`POST /api/lots/${LID}/fabriquer`]: { taches: [1] },
      [`POST /api/lots/${LID}/objets/${a!.id}/rouvrir`]: {},
      [`GET /api/lots/${LID}/references`]: REFERENCES,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/fabrication`);
    expect(
      await screen.findByRole("img", { name: `Vignette de ${b!.nom}` }),
    ).toHaveAttribute("src", "/api/fichiers/essais/41/vignette.png");
    expect(
      screen.getByRole("link", { name: "Voir la planche" }),
    ).toHaveAttribute("href", "/api/fichiers/essais/41/planche.png");
    expect(screen.getByText("TST_PROP_Objet_A")).toBeInTheDocument();
    expect(screen.getByText(/: en échec/)).toBeInTheDocument();
    const carte = within(document.getElementById(`objet-${a!.id}`)!);
    expect(carte.getByText("En échec")).toBeInTheDocument();
    expect(
      carte.getByText("Les contrôles ratent · Choisir une autre version"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Fabriquer les objets code/ }),
    ).not.toBeInTheDocument(); // on lance depuis les Références
    await utilisateur.click(
      screen.getByRole("button", { name: `Refaire · gratuit : ${a!.nom}` }),
    );
    await waitFor(() =>
      expect(
        appels.some(
          (x) =>
            x.methode === "POST" && x.chemin === `/api/lots/${LID}/fabriquer`,
        ),
      ).toBe(true),
    );
    expect(
      appels.find((x) => x.chemin === `/api/lots/${LID}/fabriquer`)!.corps,
    ).toEqual({ objet_id: a!.id });
    await utilisateur.click(
      screen.getByRole("button", {
        name: `Choisir une autre version · gratuit : ${a!.nom}`,
      }),
    );
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
    expect(
      appels.some(
        (x) =>
          x.methode === "POST" &&
          x.chemin === `/api/lots/${LID}/objets/${a!.id}/rouvrir`,
      ),
    ).toBe(true);
  });
});

/* Le projet du contrat sur une machine sans Blender : un objet en échec, l'autre retiré du projet. */
const EID = GENERATION_ECHEC.lot_id;
const ECHOUE = GENERATION_ECHEC.objets.find((o) => o.en_echec && !o.retire)!;
const RETIRE = GENERATION_ECHEC.objets.find((o) => o.retire)!;
const BASE_ECHEC = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  [`GET /api/lots/${EID}`]: LOT_ENTETE_ECHEC,
};
const action = (o: typeof ECHOUE, debut: string) =>
  o.actions.find((a) => a.texte.startsWith(debut))!;

describe("Génération · changer de façon", () => {
  it("« Refaire par script · gratuit » pose sa question dans une fenêtre ; confirmée, la façon part avec le oui et le Look s'ouvre", async () => {
    const [a] = GENERATION.objets;
    const texte = "Refaire par script · gratuit";
    const question = `« ${a!.nom} » repart par script : Blender dessine 4 versions, sans crédit. Le projet revient au Look.`;
    const adresse = `/api/lots/${LID}/objets/${a!.id}/facon`;
    // Dérivé du contrat (même forme) : le contrat n'a pas d'objet en échec dont le type a un script.
    const g: Generation = {
      ...GENERATION,
      objets: [
        {
          ...a!,
          ton: "echec",
          statut: "En échec",
          en_echec: true,
          detail: "Blender s'est arrêté pendant la finition · Refaire",
          actions: [
            {
              texte: "Refaire · gratuit",
              post: `/api/lots/${LID}/fabriquer`,
              corps: { objet_id: a!.id },
            },
            {
              texte,
              post: adresse,
              corps: { voie: "code" },
              confirmation: question,
              puis: `/projets/${LID}/look`,
            },
          ],
        },
      ],
    };
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/generation`]: g,
      [`POST ${adresse}`]: { tache_id: 9 },
      [`GET /api/lots/${LID}/references`]: REFERENCES,
    });
    const envoyes = () => appels.filter((x) => x.methode === "POST");
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${LID}/fabrication`);
    const bouton = await screen.findByRole("button", {
      name: `${texte} : ${a!.nom}`,
    });
    // Le prix est sur le bouton ; la question dit ce qui va se passer, dans une vraie fenêtre.
    await utilisateur.click(bouton);
    const fenetre = within(await screen.findByRole("dialog", { name: texte }));
    expect(fenetre.getByText(question)).toBeInTheDocument();
    await utilisateur.click(fenetre.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(envoyes()).toEqual([]);
    // Confirmée : la façon voulue part avec le oui, puis l'écran s'ouvre sur le Look.
    await utilisateur.click(bouton);
    await utilisateur.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: texte,
      }),
    );
    await waitFor(() => expect(envoyes()).toHaveLength(1));
    expect(envoyes()[0]!.chemin).toBe(adresse);
    expect(envoyes()[0]!.corps).toEqual({ voie: "code", confirme: true });
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
  });
});

describe("Génération · un objet en échec", () => {
  it("commence par l'annonce et son bouton, avant l'aide ; la tuile « En échec » compte l'objet, l'en-tête aussi", async () => {
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: GENERATION_ECHEC,
    });
    rendreApp(`/projets/${EID}/fabrication`);
    const annonce = await screen.findByText(GENERATION_ECHEC.annonce!.texte);
    expect(annonce).toHaveAttribute("role", "status");
    expect(annonce).toHaveTextContent("1 objet a échoué : il t'attend");
    // Le geste que nomme le motif de l'objet, à côté de l'annonce.
    const geste = GENERATION_ECHEC.annonce!.actions[0]!;
    expect(
      within(annonce.parentElement!).getByRole("link", { name: geste.texte }),
    ).toHaveAttribute("href", geste.vers);
    expect(screen.queryByText(/Rien à faire ici/)).not.toBeInTheDocument();
    // L'aide dit ce que l'app fait d'un échec, avec les nombres de l'API ; elle passe après l'annonce.
    const aide = screen.getByRole("complementary", {
      name: "Aide de cet écran",
    });
    expect(aide).toHaveTextContent(GENERATION_ECHEC.aide);
    expect(aide).toHaveTextContent(
      /3 fois au plus, 30 crédits par nouvel objet/,
    );
    expect(aide).not.toHaveTextContent(/rien à faire/i);
    expect(
      annonce.compareDocumentPosition(aide) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    const tuiles = within(
      screen.getByRole("list", { name: "Où en est la fabrication" }),
    );
    expect(tuiles.getByText("En échec").closest("li")!).toHaveTextContent(
      `En échec${GENERATION_ECHEC.tuiles.en_echec}`,
    );
    expect(tuiles.getByText("En cours").closest("li")!).toHaveTextContent(
      "En cours0",
    );
    expect(
      await screen.findByText(LOT_ENTETE_ECHEC.ligne_etat),
    ).toHaveTextContent("1 en échec");
  });

  it("sa carte dit « En échec », ce qui ne va pas · quoi faire, et ses boutons avec leur prix ; le texte brut de l'outil est replié sous « Détails »", async () => {
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: GENERATION_ECHEC,
    });
    rendreApp(`/projets/${EID}/fabrication`);
    await screen.findByRole("list", { name: "Objets du projet" });
    const carte = within(document.getElementById(`objet-${ECHOUE.id}`)!);
    expect(carte.getByText("En échec")).toBeInTheDocument();
    expect(carte.getByText(ECHOUE.detail!)).toBeInTheDocument();
    expect(ECHOUE.detail).toBe("Blender est introuvable · Régler Blender");
    expect(
      carte.getByRole("link", { name: `Régler Blender : ${ECHOUE.nom}` }),
    ).toHaveAttribute("href", "/reglages");
    for (const texte of [
      "Refaire · gratuit",
      "Choisir une autre image · 30 crédits",
      "Retirer du projet",
    ])
      expect(
        carte.getByRole("button", { name: `${texte} : ${ECHOUE.nom}` }),
      ).toHaveTextContent(texte);
    // Tous les boutons que l'API propose, dans son ordre, et rien d'autre.
    expect(
      Array.from(
        document
          .getElementById(`objet-${ECHOUE.id}`)!
          .querySelectorAll("a, button"),
      ).map((b) => b.textContent),
    ).toEqual(ECHOUE.actions.map((a) => a.texte));
    const brut = carte.getByText(ECHOUE.essai!.erreur!);
    const details = brut.closest("details")!;
    expect(details).not.toHaveAttribute("open");
    expect(within(details).getByText("Détails").tagName).toBe("SUMMARY");
  });

  it("un bouton de carte qui dépasserait le plafond Meshy le dit et ne se clique pas", async () => {
    const autre = action(ECHOUE, "Choisir une autre image");
    const texte = `${autre.texte} · dépasse ton plafond Meshy de 22`;
    const echoue = {
      ...ECHOUE,
      actions: ECHOUE.actions.map((a) =>
        a === autre ? { ...a, texte, desactive: true } : a,
      ),
    };
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: {
        ...GENERATION_ECHEC,
        objets: GENERATION_ECHEC.objets.map((o) =>
          o.id === ECHOUE.id ? echoue : o,
        ),
      },
    });
    rendreApp(`/projets/${EID}/fabrication`);
    await screen.findByRole("list", { name: "Objets du projet" });
    const carte = within(document.getElementById(`objet-${ECHOUE.id}`)!);
    expect(
      carte.getByRole("button", { name: `${texte} : ${ECHOUE.nom}` }),
    ).toBeDisabled();
    expect(
      carte.getByRole("button", { name: `Refaire · gratuit : ${ECHOUE.nom}` }),
    ).toBeEnabled();
  });

  it("sous ses boutons, la carte d'un objet fait par IA dit ce que l'app peut commander ensuite ; pas celle d'un objet retiré", async () => {
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: GENERATION_ECHEC,
    });
    rendreApp(`/projets/${EID}/fabrication`);
    await screen.findByRole("list", { name: "Objets du projet" });
    expect(ECHOUE.ensuite).toBe(
      "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus.",
    );
    expect(RETIRE.ensuite).toBeNull();
    const carte = document.getElementById(`objet-${ECHOUE.id}`)!;
    const texte = within(carte).getByText(ECHOUE.ensuite!);
    // Après les boutons : leur prix est celui du clic, la suite se lit à côté.
    const dernier = Array.from(carte.querySelectorAll("a, button")).at(-1)!;
    expect(
      dernier.compareDocumentPosition(texte) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      within(document.getElementById(`objet-${RETIRE.id}`)!).queryByText(
        /Ensuite/,
      ),
    ).not.toBeInTheDocument();
  });

  it("l'avertissement suit le bouton : la carte d'un objet revenu au Look, qui n'est plus « En échec », le dit aussi sous « Refaire »", async () => {
    // Dérivé du contrat (même forme) : après « Choisir une autre image », l'objet est au Look, sa carte garde
    // « Refaire · 30 crédits », et ce que l'app peut commander seule ensuite.
    const refaire = {
      ...action(ECHOUE, "Refaire"),
      texte: "Refaire · 30 crédits",
    };
    const g: Generation = {
      ...GENERATION_ECHEC,
      annonce: null,
      objets: GENERATION_ECHEC.objets.map((o) =>
        o.id === ECHOUE.id
          ? {
              ...o,
              en_echec: false,
              statut: "Attend sa référence (écran Références)",
              ton: "idle",
              detail: null,
              actions: [refaire],
            }
          : o,
      ),
    };
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: g,
    });
    rendreApp(`/projets/${EID}/fabrication`);
    await screen.findByRole("list", { name: "Objets du projet" });
    const carte = document.getElementById(`objet-${ECHOUE.id}`)!;
    const bouton = within(carte).getByRole("button", {
      name: `Refaire · 30 crédits : ${ECHOUE.nom}`,
    });
    const texte = within(carte).getByText(ECHOUE.ensuite!);
    expect(texte).toHaveTextContent(
      "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus.",
    );
    expect(
      bouton.compareDocumentPosition(texte) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(within(carte).queryByText("En échec")).not.toBeInTheDocument();
  });

  it("l'objet ne repart que depuis sa carte : « Refaire · gratuit » relance sa fabrication, et aucune tâche de fabrication n'a « Relancer »", async () => {
    let g = GENERATION_ECHECS;
    const { appels } = mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: () => g,
      [`POST /api/lots/${EID}/fabriquer`]: () => {
        g = GENERATION_REFAIT;
        return FABRICATION_RELANCEE;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${EID}/fabrication`);
    await screen.findByRole("list", { name: "Objets du projet" });
    // Les tâches échouées des deux fabrications sont listées, sans « Relancer » : l'API ne le propose pas. Les images
    // du Look annulées au lancement non plus : leur objet a quitté le Look, elles ne serviraient plus.
    const fabrications = (x: Generation) =>
      x.taches.filter((t) =>
        ["fabriquer_code", "generer_ia", "finir_ia"].includes(t.type),
      );
    const relancables = (x: Generation) =>
      x.taches.filter((t) => t.peut_relancer);
    expect(
      fabrications(GENERATION_ECHECS).filter((t) => t.etat === "echouee"),
    ).toHaveLength(2);
    expect(fabrications(GENERATION_ECHECS).some((t) => t.peut_relancer)).toBe(
      false,
    );
    expect(relancables(GENERATION_ECHECS)).toEqual([]);
    expect(
      screen.queryAllByRole("button", { name: /^Relancer( · .+)?$/ }),
    ).toHaveLength(0);
    const refait = GENERATION_REFAIT.objets.find((o) => !o.en_echec)!;
    const bouton = action(
      GENERATION_ECHECS.objets.find((o) => o.id === refait.id)!,
      "Refaire",
    );
    expect(bouton.texte).toBe("Refaire · gratuit");
    await utilisateur.click(
      screen.getByRole("button", { name: `${bouton.texte} : ${refait.nom}` }),
    );
    // Le clic envoie le corps du bouton, tel que l'API l'a écrit (avec le prix qu'il affiche).
    expect(bouton.corps).toMatchObject({ objet_id: refait.id });
    await waitFor(() =>
      expect(
        appels.find((x) => x.chemin === `/api/lots/${EID}/fabriquer`)?.corps,
      ).toEqual(bouton.corps),
    );
    // L'écran relu : l'objet refait n'est plus en échec, et sa tâche échouée ne se relance toujours pas.
    await waitFor(() =>
      expect(
        screen.queryByRole("button", {
          name: `${bouton.texte} : ${refait.nom}`,
        }),
      ).not.toBeInTheDocument(),
    );
    expect(fabrications(GENERATION_REFAIT).some((t) => t.peut_relancer)).toBe(
      false,
    );
    expect(relancables(GENERATION_REFAIT)).toEqual([]);
    expect(
      screen.queryAllByRole("button", { name: /^Relancer( · .+)?$/ }),
    ).toHaveLength(0);
    expect(
      screen.getByText(GENERATION_REFAIT.annonce!.texte),
    ).toHaveTextContent("1 objet a échoué : il t'attend");
  });

  it("« Retirer du projet » pose d'abord sa question dans une fenêtre, fermable au clavier : rien ne part avant le oui", async () => {
    let g = GENERATION_ECHECS;
    const aRetirer = GENERATION_ECHECS.objets.find((o) => o.id === RETIRE.id)!;
    const retrait = action(aRetirer, "Retirer");
    const { appels } = mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: () => g,
      [`POST ${retrait.post}`]: (init: RequestInit | undefined) => {
        // Comme l'API : sans « confirme », 409 avec la question, et rien ne change.
        const corps = init?.body ? JSON.parse(String(init.body)) : {};
        if (!corps.confirme) return reponseErreur(409, REFUS_RETRAIT.erreur);
        g = GENERATION_ECHEC;
        return OBJET_RETIRE;
      },
    });
    const retraits = () => appels.filter((x) => x.chemin === retrait.post);
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${EID}/fabrication`);
    await screen.findByRole("list", { name: "Objets du projet" });
    const bouton = screen.getByRole("button", {
      name: `Retirer du projet : ${aRetirer.nom}`,
    });
    await utilisateur.click(bouton);
    const fenetre = await screen.findByRole("dialog", {
      name: "Retirer du projet",
    });
    expect(retrait.confirmation).toBe(
      `Retirer « ${aRetirer.nom} » du projet ? Le projet avance sans lui. Rien n'est dépensé, et tu peux le remettre.`,
    );
    expect(retrait.confirmation).toBe(REFUS_RETRAIT.erreur);
    expect(
      within(fenetre).getByText(retrait.confirmation!),
    ).toBeInTheDocument();
    // Échap ferme la fenêtre : rien n'est parti, et le bouton reprend le focus.
    await utilisateur.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(retraits()).toHaveLength(0);
    expect(bouton).toHaveFocus();
    // « Annuler » aussi.
    await utilisateur.click(bouton);
    await utilisateur.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Annuler",
      }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(retraits()).toHaveLength(0);
    // Le oui : la requête part avec « confirme », et l'objet reste visible, « Retiré ».
    await utilisateur.click(bouton);
    await utilisateur.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Retirer du projet",
      }),
    );
    await waitFor(() => expect(retraits()).toHaveLength(1));
    expect(retraits()[0]!.corps).toEqual({ confirme: true });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    const carte = within(
      await waitFor(() => {
        const li = document.getElementById(`objet-${RETIRE.id}`)!;
        expect(li).toHaveTextContent("Retiré");
        return li;
      }),
    );
    expect(carte.getByText(RETIRE.detail!)).toBeInTheDocument();
    expect(
      carte.getByRole("button", {
        name: `Remettre dans le projet : ${RETIRE.nom}`,
      }),
    ).toBeInTheDocument();
    expect(carte.queryByText("Détails")).not.toBeInTheDocument();
    expect(screen.getByText(GENERATION_ECHEC.annonce!.texte)).toHaveTextContent(
      "1 objet a échoué : il t'attend",
    );
  });

  it("« Remettre dans le projet » remet l'objet retiré, sans rien demander", async () => {
    let g = GENERATION_ECHEC;
    const remise = action(RETIRE, "Remettre");
    const { appels } = mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: () => g,
      [`POST ${remise.post}`]: () => {
        g = GENERATION_ECHECS;
        return OBJET_REMIS;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${EID}/fabrication`);
    await utilisateur.click(
      await screen.findByRole("button", {
        name: `Remettre dans le projet : ${RETIRE.nom}`,
      }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() =>
      expect(
        appels.filter((x) => x.methode === "POST").map((x) => x.chemin),
      ).toEqual([remise.post]),
    );
    expect(appels.find((x) => x.methode === "POST")!.corps).toBeUndefined();
    // Remis, il est de nouveau « En échec » : l'annonce compte les deux objets, sans bouton.
    const annonce = await screen.findByText(GENERATION_ECHECS.annonce!.texte);
    expect(annonce).toHaveTextContent("2 objets ont échoué : ils t'attendent");
    expect(within(annonce.parentElement!).queryByRole("button")).toBeNull();
    expect(within(annonce.parentElement!).queryByRole("link")).toBeNull();
  });

  it("tous les objets retirés : l'écran le dit en tête, avec « Remettre dans le projet »", async () => {
    // Dérivé du contrat (même forme) : le projet n'a plus que son objet retiré.
    const remise = action(RETIRE, "Remettre");
    const texte =
      "Tous les objets du projet sont retirés : remets-en un pour continuer";
    const g: Generation = {
      ...GENERATION_ECHEC,
      annonce: { texte, actions: [remise] },
      objets: [RETIRE],
    };
    const { appels } = mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: g,
      [`POST ${remise.post}`]: OBJET_REMIS,
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${EID}/fabrication`);
    const annonce = await screen.findByText(texte);
    expect(annonce).toHaveAttribute("role", "status");
    expect(screen.queryByText(/Rien à faire ici/)).not.toBeInTheDocument();
    await utilisateur.click(
      within(annonce.parentElement!).getByRole("button", {
        name: "Remettre dans le projet",
      }),
    );
    await waitFor(() =>
      expect(
        appels.filter((x) => x.methode === "POST").map((x) => x.chemin),
      ).toEqual([remise.post]),
    );
  });

  it("le refus d'un geste de l'annonce se dit sous l'annonce, tel quel", async () => {
    // Dérivé du contrat (même forme) : l'annonce porte le premier bouton de la carte, ici « Refaire · gratuit ».
    const refaire = action(ECHOUE, "Refaire");
    const g: Generation = {
      ...GENERATION_ECHEC,
      annonce: { ...GENERATION_ECHEC.annonce!, actions: [refaire] },
    };
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: g,
      [`POST /api/lots/${EID}/fabriquer`]: () =>
        reponseErreur(409, "déjà en cours de fabrication"),
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${EID}/fabrication`);
    const annonce = await screen.findByText(g.annonce!.texte);
    await utilisateur.click(
      within(annonce.parentElement!).getByRole("button", {
        name: refaire.texte,
      }),
    );
    const refus = await screen.findByRole("alert");
    expect(refus).toHaveTextContent("déjà en cours de fabrication");
    expect(
      annonce.compareDocumentPosition(refus) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      refus.compareDocumentPosition(
        screen.getByRole("list", { name: "Où en est la fabrication" }),
      ) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("un bouton dont le prix a changé : le refus se dit tel quel, et la carte se relit avec le prix d'aujourd'hui", async () => {
    // Dérivé du contrat (même forme) : le bouton porte le prix qu'il affiche, et l'envoie avec le clic.
    const refaire = (texte: string, prix: number): Generation => ({
      ...GENERATION_ECHEC,
      objets: GENERATION_ECHEC.objets.map((o) =>
        o.id === ECHOUE.id
          ? {
              ...o,
              actions: o.actions.map((a) =>
                a.texte.startsWith("Refaire ·")
                  ? { ...a, texte, corps: { objet_id: o.id, prix } }
                  : a,
              ),
            }
          : o,
      ),
    });
    const refus =
      "Le prix a changé : ce geste coûterait maintenant 30 crédits, pas « gratuit ». Relis la carte avant de recommencer.";
    // La carte restée à l'écran dit « gratuit » ; une autre image a été choisie depuis : l'API dit 30 crédits.
    let g = refaire("Refaire · gratuit", 0);
    const { appels } = mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: () => g,
      [`POST /api/lots/${EID}/fabriquer`]: () => {
        g = refaire("Refaire · 30 crédits", 30);
        return reponseErreur(409, refus);
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${EID}/fabrication`);
    await utilisateur.click(
      await screen.findByRole("button", {
        name: `Refaire · gratuit : ${ECHOUE.nom}`,
      }),
    );
    const dit = await screen.findByRole("alert");
    expect(dit).toHaveTextContent(refus);
    // Le refus se dit sur la carte de l'objet, là où le bouton a été cliqué.
    expect(dit.closest("li")).toBe(
      document.getElementById(`objet-${ECHOUE.id}`),
    );
    expect(
      appels.find((x) => x.chemin === `/api/lots/${EID}/fabriquer`)?.corps,
    ).toEqual({ objet_id: ECHOUE.id, prix: 0 });
    // La carte relue dit le prix d'aujourd'hui ; le refus reste à l'écran.
    expect(
      await screen.findByRole("button", {
        name: `Refaire · 30 crédits : ${ECHOUE.nom}`,
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: `Refaire · gratuit : ${ECHOUE.nom}`,
      }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(refus);
  });

  it("la notification d'un échec ouvre l'écran sur son objet (?objet=)", async () => {
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: GENERATION_ECHEC,
    });
    rendreApp(`/projets/${EID}/fabrication?objet=${ECHOUE.id}`);
    await screen.findByRole("list", { name: "Objets du projet" });
    await waitFor(() =>
      expect(document.getElementById(`objet-${ECHOUE.id}`)).toHaveFocus(),
    );
  });

  it("relancer la tâche d'une fabrication, sur un écran pas encore relu : le refus de l'API se dit tel quel", async () => {
    // Dérivé du contrat (même forme) : l'écran montre encore « Relancer » sur une tâche que l'API refuse désormais.
    const tache = {
      ...GENERATION_ECHECS.taches.find(
        (t) => t.type === "finir_ia" && t.etat === "echouee",
      )!,
      peut_relancer: true,
    };
    mockApi({
      ...BASE_ECHEC,
      [`GET /api/lots/${EID}/generation`]: {
        ...GENERATION_ECHECS,
        taches: [tache],
      },
      [`POST /api/taches/${tache.id}/relancer`]: () =>
        reponseErreur(409, REFUS_RELANCE.erreur),
    });
    const utilisateur = userEvent.setup();
    rendreApp(`/projets/${EID}/fabrication`);
    await utilisateur.click(
      await screen.findByRole("button", { name: "Relancer" }),
    );
    expect(REFUS_RELANCE.erreur).toMatch(
      /une fabrication ne se relance pas depuis la liste des travaux : fais repartir l'objet depuis sa carte/,
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      REFUS_RELANCE.erreur,
    );
  });
});

describe("Réglages · File de tâches et dépenses", () => {
  it("tâches récentes de tous les lots et styles, Relancer ; dépense réelle et appels simulés", async () => {
    const reglages: Reglages = {
      ...REGLAGES,
      etat: {
        ...REGLAGES.etat,
        claude_depense_mois: {
          usd: 0.0312,
          appels: 2,
          briefs: 2,
          avis: 0,
          appels_simules: 3,
          sans_tarif: 0,
        },
      },
    };
    const echec = TACHES_RECENTES.taches.find((t) => t.peut_relancer)!;
    const { appels } = mockApi({
      ...BASE,
      "GET /api/reglages": reglages,
      "GET /api/worker/taches": TACHES_RECENTES,
      ...Object.fromEntries(
        TACHES_RECENTES.taches
          .filter((t) => t.peut_relancer)
          .map((t) => [`POST /api/taches/${t.id}/relancer`, {}]),
      ),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    expect(
      await screen.findByText(
        "0,0312 $ · 2 listes, 0 avis · 3 appels simulés, gratuits",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Travaux récents" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Tâches récentes/)).not.toBeInTheDocument();
    for (const t of TACHES_RECENTES.taches.filter((x) => x.contexte)) {
      const liens = screen
        .getAllByRole("link", { name: t.contexte!.libelle })
        .map((l) => l.getAttribute("href"));
      expect(liens).toContain(t.contexte!.lien);
    }
    await utilisateur.click(
      screen.getAllByRole("button", { name: "Relancer" })[0]!,
    );
    await waitFor(() =>
      expect(
        appels.some(
          (a) =>
            a.methode === "POST" &&
            a.chemin === `/api/taches/${echec.id}/relancer`,
        ),
      ).toBe(true),
    );
  });
});

describe("Menu", () => {
  it("se relit tout seul toutes les 15 s (le worker travaille sans l'écran)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { appels } = mockApi({
      ...BASE,
      [`GET /api/lots/${LID}/generation`]: GENERATION,
    });
    rendreApp(`/projets/${LID}/fabrication`);
    await screen.findByText(/Renouvelés le 1er novembre/);
    const lectures = () =>
      appels.filter((a) => a.chemin === "/api/menu").length;
    const avant = lectures();
    await vi.advanceTimersByTimeAsync(15_000);
    await waitFor(() => expect(lectures()).toBeGreaterThan(avant));
  });
});
