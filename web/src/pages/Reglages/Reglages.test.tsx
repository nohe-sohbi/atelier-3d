import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Reglages as ReglagesApi, ReglagesEnvoyes } from "../../api/types";
import {
  APPAREIL_RETIRE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  REGLAGES,
  REGLAGES_APPAREIL_ACCEPTE,
  REGLAGES_TELEPHONE,
  STYLES,
  REGLAGES_BLENDER_AILLEURS,
  REGLAGES_BLENDER_UTILISE,
  REGLAGES_RELANCES,
  RELANCE_DEMANDEE,
  TACHES_RECENTES,
  TEST_CHEMIN_TAPE,
  TEST_CHEMIN_TAPE_TROUVE,
  TEST_CONNEXION,
  mockApi,
  reponseErreur,
  reponseRefus,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

afterEach(() => vi.unstubAllGlobals());

/** Réglages tels que l'API les répond après « Enregistrer » : les réglages envoyés (les seuls changés) posés sur ceux
 *  d'avant, et ce que la page lit de nouveau. */
function enregistres(avant: ReglagesApi, corps: ReglagesEnvoyes): ReglagesApi {
  const apres = JSON.parse(JSON.stringify(avant)) as ReglagesApi;
  const poser = (cible: Record<string, unknown>, valeurs: object) => {
    for (const [cle, v] of Object.entries(valeurs)) {
      if (cle === "cle_api") continue;
      if (v && typeof v === "object")
        poser(cible[cle] as Record<string, unknown>, v);
      else cible[cle] = v;
    }
  };
  const changes: Record<string, unknown> = { ...corps };
  delete changes.lu;
  poser(apres as unknown as Record<string, unknown>, changes);
  for (const section of [
    "services",
    "outils",
    "bibliotheque",
    "files",
    "notifications",
  ] as const)
    for (const [cle, v] of Object.entries(apres[section]))
      if (v && typeof v === "object")
        for (const [champ, valeur] of Object.entries(v))
          if (!champ.startsWith("cle_api"))
            apres.lu[`${section}.${cle}.${champ}`] = valeur;
          else apres.lu[`${section}.${cle}`] = v;
  return apres;
}

function monter(extra: Record<string, unknown> = {}) {
  return mockApi({
    "GET /api/menu": MENU_VIDE,
    "GET /api/notifications": NOTIFICATIONS_VIDES,
    "GET /api/reglages": REGLAGES,
    "GET /api/worker/taches": TACHES_RECENTES,
    "PUT /api/reglages": (init: RequestInit | undefined) =>
      enregistres(REGLAGES, JSON.parse(String(init?.body)) as ReglagesEnvoyes),
    ...extra,
  });
}

/** La carte d'un service ou d'un outil, par son titre. */
function carte(nom: string) {
  return within(
    screen
      .getByRole("heading", { level: 3, name: nom })
      .closest(".reglages__carte") as HTMLElement,
  );
}

describe("Réglages : quitter sans perdre", () => {
  const QUESTION = "Enregistrer, abandonner ou rester ?";
  const API_STYLES = { "GET /api/styles": STYLES };

  /** Le lien « Styles » du menu de l'en-tête : une autre page de l'app. */
  const versStyles = () =>
    within(
      screen.getByRole("navigation", { name: "Menu principal" }),
    ).getByRole("link", { name: /Styles/ });

  it("quitter Réglages avec un changement non enregistré demande « Enregistrer, abandonner ou rester ? » ; « Rester » garde la page, « Abandonner » la quitte sans rien enregistrer", async () => {
    const { appels } = monter(API_STYLES);
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const alerte = await screen.findByLabelText("Alerte");
    await utilisateur.selectOptions(alerte, "0");

    await utilisateur.click(versStyles());
    let question = await screen.findByRole("dialog", {
      name: "Des changements ne sont pas enregistrés",
    });
    expect(question).toHaveTextContent(QUESTION);
    await utilisateur.click(
      within(question).getByRole("button", { name: "Rester" }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "Réglages" }),
    ).toBeInTheDocument();
    expect(alerte).toHaveValue("0");

    await utilisateur.click(versStyles());
    question = await screen.findByRole("dialog", {
      name: "Des changements ne sont pas enregistrés",
    });
    await utilisateur.click(
      within(question).getByRole("button", { name: "Abandonner" }),
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Styles" }),
    ).toBeInTheDocument();
    expect(appels.some((a) => a.methode === "PUT")).toBe(false);
  });

  it("« Enregistrer » à la question enregistre les changements, puis quitte la page ; refusé, la page reste et dit pourquoi", async () => {
    let refuse = true;
    const { appels } = monter({
      ...API_STYLES,
      "PUT /api/reglages": (init: RequestInit | undefined) => {
        if (refuse) {
          refuse = false;
          return reponseRefus(422, {
            "files.relances_max": "Un nombre entre 0 et 3",
          });
        }
        return enregistres(
          REGLAGES,
          JSON.parse(String(init?.body)) as ReglagesEnvoyes,
        );
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const relances = await screen.findByLabelText("Relances automatiques");
    await utilisateur.clear(relances);
    await utilisateur.type(relances, "1");

    // Refusé : la page reste, le refus sous son champ.
    await utilisateur.click(versStyles());
    await utilisateur.click(
      within(
        await screen.findByRole("dialog", {
          name: "Des changements ne sont pas enregistrés",
        }),
      ).getByRole("button", { name: "Enregistrer" }),
    );
    expect(
      await screen.findByText("Un nombre entre 0 et 3", {
        selector: ".champ-bloc__erreur",
      }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "Réglages" }),
    ).toBeInTheDocument();

    // Accepté : enregistré, puis la page change.
    await utilisateur.click(versStyles());
    await utilisateur.click(
      within(
        await screen.findByRole("dialog", {
          name: "Des changements ne sont pas enregistrés",
        }),
      ).getByRole("button", { name: "Enregistrer" }),
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Styles" }),
    ).toBeInTheDocument();
    const puts = appels.filter((a) => a.methode === "PUT");
    expect(puts).toHaveLength(2);
    expect(puts[1]!.corps).toEqual({
      files: { relances_max: 1 },
      lu: { "files.relances_max": 3 },
    });
  });

  it("sans changement, Réglages se quitte sans question ; fermer l'onglet ou recharger ne prévient qu'avec des changements", async () => {
    monter(API_STYLES);
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const alerte = await screen.findByLabelText("Alerte");
    const fermerLOnglet = () => {
      const e = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    };
    expect(fermerLOnglet()).toBe(false);
    await utilisateur.selectOptions(alerte, "0");
    expect(fermerLOnglet()).toBe(true);
    // Remis comme il était lu : plus rien n'est à enregistrer.
    await utilisateur.selectOptions(alerte, "80");
    expect(fermerLOnglet()).toBe(false);
    await utilisateur.click(versStyles());
    expect(
      await screen.findByRole("heading", { level: 1, name: "Styles" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("Réglages", () => {
  /** Réglages tels qu'un autre appareil les a laissés : « Prévenir à 90 % » enregistré après l'ouverture de la page. */
  const AILLEURS: ReglagesApi = {
    ...REGLAGES,
    services: {
      ...REGLAGES.services,
      meshy: { ...REGLAGES.services.meshy, alerte_pct: 90 },
    },
    lu: { ...REGLAGES.lu, "services.meshy.alerte_pct": 90 },
  };
  const CHANGE = "Changé sur un autre appareil à 10 h 12 : 90 %";

  /** La page ouverte avant que l'autre appareil n'enregistre ; le premier « Enregistrer » de l'alerte est refusé. */
  function monterLeConflit() {
    let refuse = false;
    return monter({
      "GET /api/reglages": () => (refuse ? AILLEURS : REGLAGES),
      "PUT /api/reglages": (init: RequestInit | undefined) => {
        const corps = JSON.parse(String(init?.body)) as ReglagesEnvoyes;
        if (
          !refuse &&
          corps.services?.meshy?.alerte_pct !== undefined &&
          corps.lu?.["services.meshy.alerte_pct"] === 80
        ) {
          refuse = true;
          return reponseRefus(409, { "services.meshy.alerte_pct": CHANGE });
        }
        return enregistres(AILLEURS, corps);
      },
    });
  }

  it("un réglage changé sur un autre appareil : refusé sous son champ ; « Garder la mienne » l'enregistre de nouveau, d'après ce qui est enregistré", async () => {
    const { appels } = monterLeConflit();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const alerte = await screen.findByLabelText("Alerte");
    await utilisateur.selectOptions(alerte, "0");
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    const ligne = alerte.closest(".ligne") as HTMLElement;
    expect(await within(ligne).findByRole("alert")).toHaveTextContent(CHANGE);
    expect(
      screen
        .getByRole("button", { name: "Enregistrer" })
        .closest(".reglages__barre"),
    ).toHaveTextContent(
      `Alerte de Meshy : changé sur un autre appareil à 10 h 12 : 90 %. Rien n'est enregistré.`,
    );
    // Ce qui est tapé reste ; la page relit ce qui est enregistré.
    expect(alerte).toHaveValue("0");

    await utilisateur.click(
      within(ligne).getByRole("button", {
        name: "Garder la mienne : Alerte de Meshy",
      }),
    );
    expect(within(ligne).queryByRole("alert")).not.toBeInTheDocument();
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    expect(await screen.findByText("Réglages enregistrés")).toBeInTheDocument();
    const puts = appels.filter((a) => a.methode === "PUT");
    expect(puts).toHaveLength(2);
    expect(puts[1]!.corps).toEqual({
      services: { meshy: { alerte_pct: 0 } },
      lu: { "services.meshy.alerte_pct": 90 },
    });
  });

  it("un réglage changé sur un autre appareil : « Garder celle de l'autre appareil » reprend sa valeur, qui ne repart pas", async () => {
    const { appels } = monterLeConflit();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const alerte = await screen.findByLabelText("Alerte");
    await utilisateur.selectOptions(alerte, "0");
    const relances = screen.getByLabelText("Relances automatiques");
    await utilisateur.clear(relances);
    await utilisateur.type(relances, "1");
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    const ligne = alerte.closest(".ligne") as HTMLElement;
    await within(ligne).findByRole("alert");
    await utilisateur.click(
      within(ligne).getByRole("button", {
        name: "Garder celle de l'autre appareil : Alerte de Meshy",
      }),
    );
    expect(alerte).toHaveValue("90");
    expect(within(ligne).queryByRole("alert")).not.toBeInTheDocument();
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    expect(await screen.findByText("Réglages enregistrés")).toBeInTheDocument();
    // L'alerte n'est plus un changement de la page : seul ce qui reste changé part.
    expect(appels.filter((a) => a.methode === "PUT")[1]!.corps).toEqual({
      files: { relances_max: 1 },
      lu: { "files.relances_max": 3 },
    });
  });

  it("« Ouverte aux appareils de ton réseau » : chaque appareil accepté avec « Retirer », qui relit la carte sans rien perdre de ce qui est tapé", async () => {
    let lu = REGLAGES_APPAREIL_ACCEPTE;
    const { appels } = monter({
      "GET /api/reglages": () => lu,
      "POST /api/appareils/1/retirer": () => {
        lu = {
          ...REGLAGES_APPAREIL_ACCEPTE,
          etat: {
            ...REGLAGES_APPAREIL_ACCEPTE.etat,
            appareils: REGLAGES.etat.appareils,
          },
        };
        return APPAREIL_RETIRE;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const carteAppareils = within(
      await screen.findByRole("region", { name: "Appareils de ton réseau" }),
    );
    expect(
      carteAppareils.getByText("Ouverte aux appareils de ton réseau"),
    ).toBeInTheDocument();
    expect(
      carteAppareils.getByText("192.168.1.42 · Safari sur iPhone"),
    ).toBeInTheDocument();
    const credits = screen.getByLabelText("Crédits mensuels");
    await utilisateur.clear(credits);
    await utilisateur.type(credits, "2000");

    await utilisateur.click(
      carteAppareils.getByRole("button", {
        name: "Retirer : 192.168.1.42 · Safari sur iPhone",
      }),
    );
    expect(
      appels.some(
        (a) => a.methode === "POST" && a.chemin === "/api/appareils/1/retirer",
      ),
    ).toBe(true);
    expect(
      await carteAppareils.findByText("Seul cet ordinateur se sert de l'app"),
    ).toBeInTheDocument();
    expect(
      carteAppareils.queryByText("192.168.1.42 · Safari sur iPhone"),
    ).not.toBeInTheDocument();
    expect(
      carteAppareils.getByText(REGLAGES.etat.appareils.note),
    ).toBeVisible();
    // Ce qui était tapé ailleurs dans la page reste.
    expect(credits).toHaveValue("2000");
  });

  it("lue d'un appareil du réseau, la carte d'un outil se montre sans pouvoir se changer, et dit pourquoi", async () => {
    const phrase =
      "Le chemin d'un outil se change sur l'ordinateur où tourne l'app";
    expect(REGLAGES_TELEPHONE.etat.outils.blender.verrou).toBe(phrase);
    const { appels } = monter({ "GET /api/reglages": REGLAGES_TELEPHONE });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const champ = await screen.findByLabelText(
      "Où est Blender sur ton ordinateur",
    );
    const carteBlender = carte("Blender");
    expect(champ).toHaveAttribute("readonly");
    expect(champ).toHaveAccessibleDescription(phrase);
    expect(
      carteBlender.queryByRole("button", { name: "Tester" }),
    ).not.toBeInTheDocument();
    expect(
      carteBlender.queryByRole("button", { name: /Utiliser/ }),
    ).not.toBeInTheDocument();
    expect(
      carte("Vérificateur de fichiers").getByText(phrase),
    ).toBeInTheDocument();
    // Le chemin ne se tape pas : rien ne change, et rien ne part vers « Tester ».
    await utilisateur.type(champ, "/ailleurs");
    expect(champ).toHaveValue(REGLAGES_TELEPHONE.outils.blender.chemin);
    expect(
      appels.some((a) => a.chemin.startsWith("/api/reglages/tester")),
    ).toBe(false);
  });

  it("sur l'ordinateur, la carte d'un outil se change et se teste", async () => {
    monter();
    rendreApp("/reglages");
    const champ = await screen.findByLabelText(
      "Où est Blender sur ton ordinateur",
    );
    expect(champ).not.toHaveAttribute("readonly");
    expect(
      carte("Blender").getByRole("button", { name: "Tester" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(
        "Le chemin d'un outil se change sur l'ordinateur où tourne l'app",
      ),
    ).not.toBeInTheDocument();
  });

  it("lue d'un appareil du réseau, la carte des appareils ne propose pas de retirer : seul l'ordinateur le fait", async () => {
    monter({ "GET /api/reglages": REGLAGES_TELEPHONE });
    rendreApp("/reglages");
    const carteAppareils = within(
      await screen.findByRole("region", { name: "Appareils de ton réseau" }),
    );
    expect(
      carteAppareils.getByText("192.168.1.42 · Safari sur iPhone"),
    ).toBeInTheDocument();
    expect(
      carteAppareils.queryByRole("button", { name: /Retirer/ }),
    ).not.toBeInTheDocument();
    expect(
      carteAppareils.getByText(
        "Seul l'ordinateur où tourne l'app accepte, refuse ou retire un appareil",
      ),
    ).toBeInTheDocument();
  });

  it("« Relances automatiques » dit son prix, au tarif que donne l'API", async () => {
    monter();
    rendreApp("/reglages");
    const champ = await screen.findByLabelText("Relances automatiques");
    expect(champ.closest(".ligne")).toHaveTextContent(
      "Un objet fait par IA qui rate ses contrôles est recommandé à Meshy : 30 crédits chaque fois.",
    );
  });

  it("« Plafond Meshy » vaut d'office les crédits mensuels, part avec la page, et son refus se dit dessous", async () => {
    const regle = "Un nombre entre 0 et 1\u202f000, tes crédits mensuels";
    const { appels } = monter({
      "PUT /api/reglages": () =>
        reponseRefus(422, {
          "services.meshy.plafond_mensuel_credits": regle,
        }),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const plafond = await screen.findByLabelText("Plafond Meshy");
    expect(plafond).toHaveValue("1000");
    await utilisateur.clear(plafond);
    await utilisateur.type(plafond, "1200");
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    expect(
      await screen.findByText(regle.replace(/\u202f/g, " "), {
        selector: ".champ-bloc__erreur",
      }),
    ).toBeInTheDocument();
    expect(plafond).toHaveAttribute("aria-invalid", "true");
    const put = appels.find((a) => a.methode === "PUT")!;
    expect(
      (put.corps as ReglagesEnvoyes).services?.meshy?.plafond_mensuel_credits,
    ).toBe(1200);
    expect(
      screen
        .getByRole("button", { name: "Enregistrer" })
        .closest(".reglages__barre"),
    ).toHaveTextContent("Plafond Meshy : un nombre entre 0 et 1");
  });

  it("passer Meshy en « Réel » pose d'abord la question avec son prix ; sans clé testée, le refus se dit sous l'interrupteur", async () => {
    const question = REGLAGES.etat.reel.meshy;
    expect(question).toContain("3 crédits l'image, 30 l'objet");
    const refus = "Teste d'abord ta clé Meshy";
    const { appels } = monter({
      "PUT /api/reglages": () =>
        reponseRefus(422, { "services.meshy.mode": refus }),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const interrupteur = await screen.findByRole("radiogroup", {
      name: "Mode Meshy",
    });
    const reel = within(interrupteur).getByRole("radio", { name: "Réel" });
    const simule = within(interrupteur).getByRole("radio", { name: "Simulé" });

    // « Réel » : la question, avec le prix que donne l'API ; « Rester en simulé » ne change rien.
    await utilisateur.click(reel);
    let fenetre = await screen.findByRole("dialog");
    expect(fenetre).toHaveTextContent(question);
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: "Rester en simulé" }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(simule).toBeChecked();

    // « Passer en réel » : le brouillon passe en réel ; « Enregistrer » refusé, le refus sous l'interrupteur.
    await utilisateur.click(reel);
    fenetre = await screen.findByRole("dialog");
    await utilisateur.click(
      within(fenetre).getByRole("button", { name: "Passer en réel" }),
    );
    expect(reel).toBeChecked();
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    const carteMeshy = carte("Meshy");
    expect(await carteMeshy.findByRole("alert")).toHaveTextContent(refus);
    expect(
      (appels.find((a) => a.methode === "PUT")!.corps as ReglagesEnvoyes)
        .services?.meshy?.mode,
    ).toBe("reel");

    // Le retour en simulé ne demande rien.
    await utilisateur.click(simule);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(simule).toBeChecked();
  });

  it("charge GET /api/reglages et affiche les valeurs", async () => {
    monter();
    rendreApp("/reglages");
    const cle = await screen.findByLabelText("Clé API", {
      selector: "#meshy-key",
    });
    expect(
      screen.getByRole("heading", { level: 1, name: "Réglages" }),
    ).toBeInTheDocument();
    expect(cle).toHaveValue("");
    expect(cle).toHaveAttribute("placeholder", "••••ab12");
    expect(
      screen.getByLabelText("Clé API", { selector: "#claude-key" }),
    ).toHaveAttribute("placeholder", "Aucune clé");

    // Le solde de Meshy, en toutes lettres : simulé, il le dit, et rien n'est relié.
    expect(REGLAGES.etat.meshy_solde!.texte).toBe("940 crédits (simulé)");
    const solde = screen.getByText(/940 crédits \(simulé\) sur/);
    expect(solde).toHaveTextContent(
      /940 crédits \(simulé\) sur 1[\s\u202f\u00a0]000/,
    );
    expect(solde).toHaveTextContent("rien n'est relié à Meshy");
    expect(solde).not.toHaveTextContent("lu par l'API");
    expect(screen.getByText("Rien dépensé ce mois")).toBeInTheDocument(); // dépense réelle de l'API Claude (étape 4)
    expect(screen.getByLabelText("Renouvellement")).toHaveValue("1");
    expect(screen.getByLabelText("Alerte")).toHaveValue("80");
    expect(screen.getByLabelText("Modèle")).toHaveValue("claude-sonnet-5-5");
    expect(screen.getByLabelText("Plafond mensuel")).toHaveValue("5");
    // Chaque réglage dit ce qu'il fait, en mots de tous les jours.
    expect(
      screen.getByLabelText("Où est Blender sur ton ordinateur"),
    ).toHaveValue("/chemin/sans/blender/blender");
    expect(
      screen.getByText(/Propose la liste d'objets et donne son avis/),
    ).toBeInTheDocument();
    expect(
      screen.getByLabelText("Objets chez Meshy en même temps"),
    ).toHaveValue("3");
    expect(
      screen.getByLabelText("Objets dans Blender en même temps"),
    ).toHaveValue("2");
    expect(screen.getByLabelText("Relances automatiques")).toHaveValue("3");
    // Les réglages qui ne font encore rien ne s'affichent pas : notifications, bibliothèque, itch.io, carte
    // graphique.
    for (const absent of [
      /Dans l'app/,
      /Aussi en notification de l'ordinateur/,
      "Compte itch.io",
      "Canal",
      "Adresse",
      "Dossier",
      /carte graphique/,
    ])
      expect(screen.queryByLabelText(absent)).not.toBeInTheDocument();
    for (const carteAbsente of ["itch.io", "ComfyUI", "Bibliothèque"])
      expect(
        screen.queryByRole("heading", { level: 3, name: carteAbsente }),
      ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Exécutable|butler|Git LFS|GLB|Générateurs/),
    ).not.toBeInTheDocument();
    // Un service n'est testé qu'au clic : rien de gardé, « Non testé ».
    expect(screen.getAllByText("Non testé").length).toBeGreaterThan(0);
    // Mode simulé coché par défaut
    expect(
      within(screen.getByRole("radiogroup", { name: "Mode Meshy" })).getByRole(
        "radio",
        { name: "Simulé" },
      ),
    ).toBeChecked();
  });

  it("affiche « Solde non lu » quand meshy_solde est null", async () => {
    monter({
      "GET /api/reglages": {
        ...REGLAGES,
        etat: { ...REGLAGES.etat, meshy_solde: null },
      },
    });
    rendreApp("/reglages");
    expect(await screen.findByText("Solde non lu")).toBeInTheDocument();
  });

  it("modifie des valeurs : « Enregistrer » n'envoie que les réglages changés, avec ce que la page avait lu (clé absente si vide), puis confirme", async () => {
    const { appels } = monter();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    await screen.findByLabelText("Renouvellement");

    const renouvellement = screen.getByLabelText("Renouvellement");
    await utilisateur.clear(renouvellement);
    await utilisateur.type(renouvellement, "15");
    await utilisateur.selectOptions(screen.getByLabelText("Alerte"), "0");
    await utilisateur.selectOptions(
      screen.getByLabelText("Modèle"),
      "claude-haiku-5-5",
    );
    await utilisateur.selectOptions(
      screen.getByLabelText("Objets chez Meshy en même temps"),
      "5",
    );
    const relances = screen.getByLabelText("Relances automatiques");
    await utilisateur.clear(relances);
    await utilisateur.type(relances, "2");
    await utilisateur.click(
      within(screen.getByRole("radiogroup", { name: "Mode Meshy" })).getByRole(
        "radio",
        { name: "Réel" },
      ),
    );
    // Passer en réel se confirme : la question dit le prix, et « Passer en réel » le garde.
    await utilisateur.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Passer en réel",
      }),
    );

    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );

    await waitFor(() =>
      expect(
        appels.some((a) => a.methode === "PUT" && a.chemin === "/api/reglages"),
      ).toBe(true),
    );
    const put = appels.find((a) => a.methode === "PUT")!;
    const corps = put.corps as ReglagesEnvoyes & { etat?: unknown };
    // Seuls les réglages changés partent, chacun avec ce que la page avait lu : ce qu'un autre appareil a changé
    // entre-temps sur les autres reste.
    expect(corps).toEqual({
      services: {
        meshy: { mode: "reel", renouvellement_jour: 15, alerte_pct: 0 },
        claude: { modele: "claude-haiku-5-5" },
      },
      files: { meshy: 5, relances_max: 2 },
      lu: {
        "services.meshy.mode": "simule",
        "services.meshy.renouvellement_jour": 1,
        "services.meshy.alerte_pct": 80,
        "services.claude.modele": "claude-sonnet-5-5",
        "files.meshy": 3,
        "files.relances_max": 3,
      },
    });

    expect(await screen.findByText("Réglages enregistrés")).toBeInTheDocument();
    // Rechargé depuis la réponse du PUT
    expect(screen.getByLabelText("Renouvellement")).toHaveValue("15");
  });

  it("une clé tapée est envoyée, une clé effacée est envoyée à null", async () => {
    const { appels } = monter();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const cleClaude = await screen.findByLabelText("Clé API", {
      selector: "#claude-key",
    });
    await utilisateur.type(cleClaude, "sk-nouvelle");

    // Meshy : clé définie, bouton Effacer
    const carteMeshy = screen
      .getByRole("heading", { level: 3, name: "Meshy" })
      .closest(".reglages__carte")!;
    await utilisateur.click(
      within(carteMeshy as HTMLElement).getByRole("button", {
        name: "Effacer la clé",
      }),
    );
    expect(
      within(carteMeshy as HTMLElement).getByRole("button", {
        name: "Garder la clé",
      }),
    ).toBeInTheDocument();

    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    await waitFor(() =>
      expect(appels.some((a) => a.methode === "PUT")).toBe(true),
    );
    const corps = appels.find((a) => a.methode === "PUT")!
      .corps as ReglagesEnvoyes;
    // Une clé tapée ou effacée part avec l'empreinte de celle que la page avait lue ; rien d'autre n'a changé.
    expect(corps).toEqual({
      services: {
        meshy: { cle_api: null },
        claude: { cle_api: "sk-nouvelle" },
      },
      lu: {
        "services.meshy.cle_api": REGLAGES.lu["services.meshy.cle_api"],
        "services.claude.cle_api": REGLAGES.lu["services.claude.cle_api"],
      },
    });

    // Après enregistrement, les champs de clé sont vidés
    await screen.findByText("Réglages enregistrés");
    expect(
      screen.getByLabelText("Clé API", { selector: "#claude-key" }),
    ).toHaveValue("");
  });

  it("Annuler recharge depuis l'API et oublie les modifications", async () => {
    const { appels } = monter();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const plafond = await screen.findByLabelText("Plafond mensuel");
    await utilisateur.clear(plafond);
    await utilisateur.type(plafond, "12");
    expect(plafond).toHaveValue("12");

    const avant = appels.filter((a) => a.chemin === "/api/reglages").length;
    await utilisateur.click(screen.getByRole("button", { name: "Annuler" }));
    await waitFor(() =>
      expect(appels.filter((a) => a.chemin === "/api/reglages").length).toBe(
        avant + 1,
      ),
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Plafond mensuel")).toHaveValue("5"),
    );
    expect(appels.some((a) => a.methode === "PUT")).toBe(false);
  });

  it("une valeur que l'API refuse se dit sous son champ, avec sa règle ; le refus, près d'« Enregistrer » ; le focus va au champ", async () => {
    const regle = "Un nombre entre 0 et 1\u202f000\u202f000";
    monter({
      "PUT /api/reglages": () =>
        reponseRefus(422, { "services.meshy.credits_mensuels": regle }),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const credits = await screen.findByLabelText("Crédits mensuels");
    await utilisateur.clear(credits);
    await utilisateur.type(credits, "2000000");
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    // Le texte d'un nœud se lit avec des espaces ordinaires (les espaces fines du nombre aussi).
    const lu = regle.replace(/\u202f/g, " ");
    const sousLeChamp = await screen.findByText(lu, {
      selector: ".champ-bloc__erreur",
    });
    expect(credits).toHaveAttribute("aria-invalid", "true");
    expect(credits.getAttribute("aria-describedby")).toContain(sousLeChamp.id);
    await waitFor(() => expect(credits).toHaveFocus());
    // Le refus en une phrase, dans la barre d'« Enregistrer » : quel réglage, sa règle, et que rien n'est enregistré ;
    // jamais « Valeurs invalides ».
    const barre = screen
      .getByRole("button", { name: "Enregistrer" })
      .closest(".reglages__barre") as HTMLElement;
    expect(within(barre).getByRole("alert")).toHaveTextContent(
      "Crédits mensuels de Meshy : un nombre entre 0 et 1 000 000. Rien n'est enregistré.",
    );
    expect(screen.queryByText(/Valeurs invalides/)).not.toBeInTheDocument();
    // Retapé, le champ n'est plus refusé.
    await utilisateur.clear(credits);
    await utilisateur.type(credits, "500");
    expect(credits).not.toHaveAttribute("aria-invalid");
    expect(credits).toHaveValue("500");
  });

  it("un nombre vidé reste vide et refuse l'enregistrement sous son champ, sans rien envoyer", async () => {
    const { appels } = monter();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const relances = await screen.findByLabelText("Relances automatiques");
    await utilisateur.clear(relances);
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    expect(relances).toHaveValue("");
    expect(relances).toHaveAttribute("aria-invalid", "true");
    expect(
      screen.getByText("Indique un nombre", {
        selector: ".champ-bloc__erreur",
      }),
    ).toBeInTheDocument();
    await waitFor(() => expect(relances).toHaveFocus());
    expect(appels.some((a) => a.methode === "PUT")).toBe(false);
    // Près d'« Enregistrer », le refus dit lequel, et que rien n'est enregistré.
    const barre = screen
      .getByRole("button", { name: "Enregistrer" })
      .closest(".reglages__barre") as HTMLElement;
    expect(within(barre).getByRole("alert")).toHaveTextContent(
      /^Relances automatiques : indique un nombre\. Rien n'est enregistré\.$/,
    );
    // « Annuler » remet la valeur enregistrée.
    await utilisateur.click(screen.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(relances).toHaveValue("3"));
  });

  it("« Tester » la valeur enregistrée : la pastille dit le résultat et son heure, que le serveur garde", async () => {
    const { appels } = monter({
      "POST /api/reglages/tester/meshy": TEST_CONNEXION("meshy"),
      "POST /api/reglages/tester/claude": {
        ok: false,
        etat: "Erreur",
        message: "Clé absente",
        details: {},
        enregistre: true,
        test: {
          ...TEST_CONNEXION("claude").test!,
          etat: "Erreur",
          texte: "Erreur · testé à 8 h 00",
          ok: false,
          message: "Clé absente",
        },
      },
      "POST /api/reglages/tester/comfyui": TEST_CONNEXION("comfyui"),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    await screen.findByLabelText("Plafond mensuel");
    expect(carte("Meshy").getByText("Non testé")).toHaveClass(
      "pastille--neutre",
    );

    await utilisateur.click(
      carte("Meshy").getByRole("button", { name: "Tester la connexion" }),
    );
    // Meshy est simulé : rien n'est relié, la pastille reste grise, jamais « Connecté » ni verte.
    const meshy = TEST_CONNEXION("meshy");
    expect(meshy.test!.texte).toMatch(
      /^Simulé · rien n'est relié · testé à \d+ h \d\d$/,
    );
    const pastille = await carte("Meshy").findByText(meshy.test!.texte);
    expect(pastille).toHaveClass("pastille--neutre");
    expect(pastille).not.toHaveClass("pastille--succes");
    expect(carte("Meshy").queryByText(/Connecté/)).not.toBeInTheDocument();
    expect(carte("Meshy").getByText(meshy.message)).toBeInTheDocument();

    await utilisateur.click(
      carte("API Claude").getByRole("button", { name: "Tester la connexion" }),
    );
    expect(
      await carte("API Claude").findByText("Erreur · testé à 8 h 00"),
    ).toHaveClass("pastille--erreur");
    expect(carte("API Claude").getByText("Clé absente")).toBeInTheDocument();

    const tests = appels.filter(
      (a) =>
        a.methode === "POST" && a.chemin.startsWith("/api/reglages/tester/"),
    );
    expect(tests.map((a) => a.chemin)).toEqual([
      "/api/reglages/tester/meshy",
      "/api/reglages/tester/claude",
    ]);
    // Ce qui est dans la carte part avec le test : ici, les réglages enregistrés, sans clé tapée.
    const corps = tests[0]!.corps as Record<string, unknown>;
    expect(corps.mode).toBe("simule");
    expect("cle_api" in corps).toBe(false);
  });

  it("à l'ouverture, chaque outil montre son dernier test, daté ; changer le champ le remet à « Non testé »", async () => {
    monter();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const champ = await screen.findByLabelText(
      "Où est Blender sur ton ordinateur",
    );
    const blender = REGLAGES.etat.outils.blender.test;
    expect(blender.texte).toBe("Introuvable · testé à 8 h 00");
    expect(carte("Blender").getByText(blender.texte)).toHaveClass(
      "pastille--erreur",
    );
    expect(carte("Blender").getByText(blender.message)).toBeInTheDocument();
    expect(
      carte("Vérificateur de fichiers").getByText(
        REGLAGES.etat.outils.gltf_validator.test.texte,
      ),
    ).toHaveClass("pastille--erreur");

    // Le champ change : ce qui est tapé n'a été ni testé ni enregistré.
    await utilisateur.type(champ, "-5.2");
    expect(carte("Blender").getByText("Non testé")).toHaveClass(
      "pastille--neutre",
    );
    expect(carte("Blender").queryByText(blender.texte)).not.toBeInTheDocument();
    expect(
      carte("Blender").queryByText(blender.message),
    ).not.toBeInTheDocument();
    // Les autres cartes gardent leur pastille.
    expect(
      carte("Vérificateur de fichiers").getByText(
        REGLAGES.etat.outils.gltf_validator.test.texte,
      ),
    ).toBeInTheDocument();
    // Revenu à la valeur enregistrée : son dernier test est de nouveau le sien.
    await utilisateur.clear(champ);
    await utilisateur.type(champ, REGLAGES.outils.blender.chemin);
    expect(carte("Blender").getByText(blender.texte)).toBeInTheDocument();

    // Une clé tapée remet aussi la pastille de son service à « Non testé ».
    await utilisateur.type(
      screen.getByLabelText("Clé API", { selector: "#claude-key" }),
      "sk-nouvelle",
    );
    expect(carte("API Claude").getByText("Non testé")).toBeInTheDocument();
  });

  it("« Tester » essaie le chemin tapé, sans l'enregistrer : « Introuvable à cet endroit », ou trouvé mais jamais vert", async () => {
    let reponse = TEST_CHEMIN_TAPE;
    const { appels } = monter({
      "POST /api/reglages/tester/blender": () => reponse,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const champ = await screen.findByLabelText(
      "Où est Blender sur ton ordinateur",
    );
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "/ailleurs/blender");
    await utilisateur.click(
      carte("Blender").getByRole("button", { name: "Tester" }),
    );
    expect(
      await carte("Blender").findByText("Introuvable à cet endroit"),
    ).toHaveClass("pastille--erreur");
    expect(
      carte("Blender").getByText(TEST_CHEMIN_TAPE.message),
    ).toBeInTheDocument();
    const test = appels.find(
      (a) => a.chemin === "/api/reglages/tester/blender",
    )!;
    expect(test.corps).toEqual({ chemin: "/ailleurs/blender" });
    expect(appels.some((a) => a.methode === "PUT")).toBe(false);

    // Un autre chemin tapé : le résultat d'avant ne vaut plus. Testé, il est trouvé, mais pas enregistré.
    reponse = TEST_CHEMIN_TAPE_TROUVE;
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "/opt/blender-5.2/blender");
    expect(carte("Blender").getByText("Non testé")).toBeInTheDocument();
    await utilisateur.click(
      carte("Blender").getByRole("button", { name: "Tester" }),
    );
    const trouve = await carte("Blender").findByText("Trouvé à cet endroit");
    expect(trouve).toHaveClass("pastille--neutre");
    expect(trouve).not.toHaveClass("pastille--succes");
    expect(
      carte("Blender").getByText(
        `${TEST_CHEMIN_TAPE_TROUVE.message} · pas encore enregistré`,
      ),
    ).toBeInTheDocument();
  });

  it("une clé tapée part avec « Tester la connexion », sans être enregistrée", async () => {
    const { appels } = monter({
      "POST /api/reglages/tester/claude": {
        ok: true,
        etat: "Connecté",
        message: "API Claude : 3 modèles accessibles",
        details: {},
        enregistre: false,
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    await utilisateur.type(
      await screen.findByLabelText("Clé API", { selector: "#claude-key" }),
      "sk-nouvelle",
    );
    await utilisateur.click(
      within(
        screen.getByRole("radiogroup", { name: "Mode API Claude" }),
      ).getByRole("radio", { name: "Réel" }),
    );
    // Passer en réel se confirme : la question dit le prix, et « Passer en réel » le garde.
    await utilisateur.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Passer en réel",
      }),
    );
    await utilisateur.click(
      carte("API Claude").getByRole("button", { name: "Tester la connexion" }),
    );
    // Réussi, mais sur une valeur qui n'est pas enregistrée : la pastille n'est pas verte, et le dit.
    expect(await carte("API Claude").findByText("Connecté")).toHaveClass(
      "pastille--neutre",
    );
    expect(
      carte("API Claude").getByText(
        "API Claude : 3 modèles accessibles · pas encore enregistré",
      ),
    ).toBeInTheDocument();
    const corps = appels.find(
      (a) => a.chemin === "/api/reglages/tester/claude",
    )!.corps as Record<string, unknown>;
    expect(corps.cle_api).toBe("sk-nouvelle");
    expect(corps.mode).toBe("reel");
    expect(appels.some((a) => a.methode === "PUT")).toBe(false);
  });

  it("affiche une erreur claire si GET échoue", async () => {
    monter({
      "GET /api/reglages": () => reponseErreur(500, "Fichier illisible"),
    });
    rendreApp("/reglages");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Fichier illisible",
    );
    expect(
      screen.getByRole("button", { name: "Réessayer" }),
    ).toBeInTheDocument();
  });

  it("Blender introuvable mais trouvé ailleurs : « Utiliser » l'enregistre et le teste ; réparé, sa carte relance les travaux en échec", async () => {
    let ecran: ReglagesApi = REGLAGES_BLENDER_AILLEURS;
    const { appels } = monter({
      "GET /api/reglages": () => ecran,
      "POST /api/reglages/utiliser/blender": () => {
        ecran = REGLAGES_BLENDER_UTILISE;
        return REGLAGES_BLENDER_UTILISE;
      },
      "POST /api/reglages/relancer/blender": () => {
        ecran = REGLAGES_RELANCES;
        return REGLAGES_RELANCES;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    const champ = await screen.findByLabelText(
      "Où est Blender sur ton ordinateur",
    );
    const ailleurs = REGLAGES_BLENDER_AILLEURS.etat.outils.blender.suggestion!;
    expect(champ).toHaveValue(REGLAGES_BLENDER_AILLEURS.outils.blender.chemin);
    expect(champ).not.toHaveValue(ailleurs);
    expect(
      carte("Blender").getByText("Introuvable · testé à 8 h 00"),
    ).toHaveClass("pastille--erreur");
    expect(
      carte("Blender").getByText(/Blender trouvé sur cette machine/),
    ).toHaveTextContent(ailleurs);
    // Un autre réglage, changé et pas encore enregistré : « Utiliser » ne le perd pas.
    const plafond = screen.getByLabelText("Plafond mensuel");
    await utilisateur.clear(plafond);
    await utilisateur.type(plafond, "12");

    // Un clic : rien à recopier à la main.
    await utilisateur.click(
      carte("Blender").getByRole("button", { name: "Utiliser : Blender" }),
    );
    expect(
      await carte("Blender").findByText("Trouvé · testé à 8 h 00"),
    ).toHaveClass("pastille--succes");
    expect(champ).toHaveValue(ailleurs);
    expect(plafond).toHaveValue("12");
    const clic = appels.find(
      (a) => a.chemin === "/api/reglages/utiliser/blender",
    )!;
    expect(clic.corps).toEqual({ chemin: ailleurs });
    expect(appels.some((a) => a.methode === "PUT")).toBe(false);
    expect(
      carte("Blender").queryByRole("button", { name: /Utiliser/ }),
    ).not.toBeInTheDocument();
    expect(
      carte("Blender").queryByText(/trouvé sur cette machine/),
    ).not.toBeInTheDocument();

    // Blender réparé : sa carte propose de relancer ce qui avait échoué faute de lui.
    const relancer = carte("Blender").getByRole("button", {
      name: "Relancer le travail en échec : Blender",
    });
    expect(relancer).toHaveTextContent("Relancer le travail en échec");
    await utilisateur.click(relancer);
    await waitFor(() =>
      expect(
        appels.some((a) => a.chemin === "/api/reglages/relancer/blender"),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(
        carte("Blender").queryByRole("button", { name: /Relancer/ }),
      ).not.toBeInTheDocument(),
    );
    expect(
      carte("Blender").getByText("Trouvé · testé à 8 h 00"),
    ).toBeInTheDocument();
  });

  it("le vérificateur de fichiers réparé : sa carte aussi propose de relancer ce qui avait échoué faute de lui, et dit dessous ce que l'app peut commander ensuite", async () => {
    const ensuite =
      "Ensuite, si les contrôles ratent, l'app commande seule un nouvel objet : 30 crédits, 3 fois au plus par objet.";
    const relancer = {
      texte: "Relancer les 3 travaux en échec",
      post: "/api/reglages/relancer/gltf_validator",
      ensuite,
    };
    const avecBouton = (actions: (typeof relancer)[]): ReglagesApi => ({
      ...REGLAGES_RELANCES,
      etat: {
        ...REGLAGES_RELANCES.etat,
        outils: {
          ...REGLAGES_RELANCES.etat.outils,
          gltf_validator: {
            ...REGLAGES_RELANCES.etat.outils.gltf_validator,
            test: REGLAGES_RELANCES.etat.outils.blender.test,
            actions,
          },
        },
      },
    });
    let ecran = avecBouton([relancer]);
    const { appels } = monter({
      "GET /api/reglages": () => ecran,
      "POST /api/reglages/relancer/gltf_validator": () => {
        ecran = avecBouton([]);
        return { ...ecran, taches: [21, 22, 23] };
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    await screen.findByLabelText("Plafond mensuel");
    // Le bouton est sur la carte du vérificateur, pas sur celle de Blender.
    expect(
      carte("Blender").queryByRole("button", { name: /Relancer/ }),
    ).not.toBeInTheDocument();
    const bouton = carte("Vérificateur de fichiers").getByRole("button", {
      name: "Relancer les 3 travaux en échec : glTF-Validator",
    });
    // Le clic ne coûte rien ; ce qui peut suivre se dit sous le bouton, dans la même carte.
    const suite = carte("Vérificateur de fichiers").getByText(ensuite);
    expect(
      bouton.compareDocumentPosition(suite) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(carte("Blender").queryByText(/Ensuite/)).not.toBeInTheDocument();
    await utilisateur.click(bouton);
    await waitFor(() =>
      expect(
        carte("Vérificateur de fichiers").queryByRole("button", {
          name: /Relancer/,
        }),
      ).not.toBeInTheDocument(),
    );
    // Plus rien à relancer : plus rien à prévenir.
    expect(screen.queryByText(/Ensuite/)).not.toBeInTheDocument();
    const clic = appels.find(
      (a) => a.chemin === "/api/reglages/relancer/gltf_validator",
    )!;
    expect(clic.methode).toBe("POST");
    expect(clic.corps).toBeUndefined();
  });

  it("un geste refusé par l'API se dit dans la carte de l'outil", async () => {
    monter({
      "GET /api/reglages": REGLAGES_BLENDER_UTILISE,
      "POST /api/reglages/relancer/blender": () =>
        reponseErreur(
          409,
          "Blender est introuvable : règle d'abord son chemin",
        ),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    await screen.findByLabelText("Plafond mensuel");
    await utilisateur.click(
      carte("Blender").getByRole("button", {
        name: "Relancer le travail en échec : Blender",
      }),
    );
    expect(
      await carte("Blender").findByText(
        "Blender est introuvable : règle d'abord son chemin",
      ),
    ).toHaveAttribute("role", "alert");
  });

  it("File de tâches : « L'app ne fabrique plus » avec « Relancer », sans commande à taper ; elle refabrique, le message disparaît", async () => {
    let taches = TACHES_RECENTES;
    const { appels } = monter({
      "GET /api/worker/taches": () => taches,
      "POST /api/worker/relancer": () => {
        taches = {
          ...TACHES_RECENTES,
          worker: {
            ...TACHES_RECENTES.worker,
            actif: true,
            arrete_le: null,
            texte: null,
            actions: [],
          },
        };
        return RELANCE_DEMANDEE;
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    expect(TACHES_RECENTES.worker.texte).toBe("L'app ne fabrique plus");
    const message = await screen.findByText("L'app ne fabrique plus");
    expect(message).toHaveAttribute("role", "alert");
    expect(screen.queryByText(/python dev\.py/)).not.toBeInTheDocument();
    expect(screen.queryByText(/worker ne tourne pas/)).not.toBeInTheDocument();
    await utilisateur.click(
      screen.getByRole("button", { name: "Relancer la fabrication" }),
    );
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.methode === "POST" && a.chemin === "/api/worker/relancer",
        ),
      ).toBe(true),
    );
    await waitFor(() =>
      expect(
        screen.queryByText("L'app ne fabrique plus"),
      ).not.toBeInTheDocument(),
    );
    expect(screen.getByText(/L.app fabrique ·/)).toBeInTheDocument();
  });
});
