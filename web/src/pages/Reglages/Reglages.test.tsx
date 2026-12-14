import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Reglages as ReglagesApi, ReglagesEnvoyes } from "../../api/types";
import {
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  REGLAGES,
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

function monter(extra: Record<string, unknown> = {}) {
  return mockApi({
    "GET /api/menu": MENU_VIDE,
    "GET /api/notifications": NOTIFICATIONS_VIDES,
    "GET /api/reglages": REGLAGES,
    "GET /api/worker/taches": TACHES_RECENTES,
    "PUT /api/reglages": (init: RequestInit | undefined) => {
      const corps = JSON.parse(String(init?.body)) as ReglagesEnvoyes;
      const r: ReglagesApi = { ...REGLAGES, ...corps, etat: REGLAGES.etat };
      return r;
    },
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

describe("Réglages", () => {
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
    expect(screen.getByLabelText("Compte itch.io")).toHaveValue("mon-compte");
    expect(screen.getByLabelText("Canal")).toHaveValue("assets");
    expect(
      screen.getByLabelText("Exécutable", { selector: "#blender-path" }),
    ).toHaveValue("/chemin/sans/blender/blender");
    expect(screen.getByLabelText("Adresse")).toHaveValue(
      "http://127.0.0.1:8188",
    );
    expect(screen.getByLabelText("Dossier")).toHaveValue("assets");
    expect(screen.getByLabelText("File Meshy")).toHaveValue("3");
    expect(screen.getByLabelText("File Blender")).toHaveValue("2");
    expect(screen.getByLabelText("Relances automatiques")).toHaveValue("3");
    expect(screen.getByLabelText(/Dans l'app/)).toBeChecked();
    expect(
      screen.getByLabelText(/Aussi en notification de l'ordinateur/),
    ).not.toBeChecked();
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

  it("modifie une valeur, Enregistrer envoie PUT avec la bonne forme (clé absente si vide), puis confirme", async () => {
    const { appels } = monter();
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    await screen.findByLabelText("Renouvellement");

    await utilisateur.selectOptions(
      screen.getByLabelText("Renouvellement"),
      "15",
    );
    await utilisateur.selectOptions(screen.getByLabelText("Alerte"), "0");
    await utilisateur.selectOptions(
      screen.getByLabelText("Modèle"),
      "claude-haiku-5-5",
    );
    await utilisateur.selectOptions(screen.getByLabelText("File Meshy"), "5");
    const relances = screen.getByLabelText("Relances automatiques");
    await utilisateur.clear(relances);
    await utilisateur.type(relances, "2");
    await utilisateur.click(
      screen.getByLabelText(/Aussi en notification de l'ordinateur/),
    );
    await utilisateur.click(
      within(screen.getByRole("radiogroup", { name: "Mode Meshy" })).getByRole(
        "radio",
        { name: "Réel" },
      ),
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
    expect(corps.etat).toBeUndefined();
    expect(corps.services.meshy.mode).toBe("reel");
    expect(corps.services.meshy.renouvellement_jour).toBe(15);
    expect(corps.services.meshy.alerte_pct).toBe(0);
    expect(corps.services.meshy.credits_mensuels).toBe(1000);
    expect(corps.services.claude.modele).toBe("claude-haiku-5-5");
    expect(corps.services.claude.plafond_mensuel_usd).toBe(5);
    expect(corps.files).toEqual({
      gpu: 1,
      meshy: 5,
      blender: 2,
      relances_max: 2,
    });
    expect(corps.notifications).toEqual({ app: true, bureau: true });
    expect(corps.outils.blender.chemin).toBe("/chemin/sans/blender/blender");
    expect(corps.bibliotheque).toEqual({
      dossier: "assets",
      purge_rejets_jours: 30,
    });
    // Champs de clé vides : aucune cle_api envoyée
    expect("cle_api" in corps.services.meshy).toBe(false);
    expect("cle_api" in corps.services.claude).toBe(false);
    expect("cle_api" in corps.services.itchio).toBe(false);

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
    expect(corps.services.claude.cle_api).toBe("sk-nouvelle");
    expect(corps.services.meshy.cle_api).toBeNull();
    expect("cle_api" in corps.services.itchio).toBe(false);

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
    const canal = await screen.findByLabelText("Canal");
    await utilisateur.clear(canal);
    await utilisateur.type(canal, "autre");
    expect(canal).toHaveValue("autre");

    const avant = appels.filter((a) => a.chemin === "/api/reglages").length;
    await utilisateur.click(screen.getByRole("button", { name: "Annuler" }));
    await waitFor(() =>
      expect(appels.filter((a) => a.chemin === "/api/reglages").length).toBe(
        avant + 1,
      ),
    );
    await waitFor(() =>
      expect(screen.getByLabelText("Canal")).toHaveValue("assets"),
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
    // Le refus en une phrase, dans la barre d'« Enregistrer », jamais « Valeurs invalides ».
    const barre = screen
      .getByRole("button", { name: "Enregistrer" })
      .closest(".reglages__barre") as HTMLElement;
    expect(within(barre).getByRole("alert")).toHaveTextContent(lu);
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
    await screen.findByLabelText("Canal");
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

    await utilisateur.click(
      carte("ComfyUI").getByRole("button", { name: "Tester" }),
    );
    expect(
      await carte("ComfyUI").findByText(TEST_CONNEXION("comfyui").test!.texte),
    ).toHaveClass("pastille--neutre");

    const tests = appels.filter(
      (a) =>
        a.methode === "POST" && a.chemin.startsWith("/api/reglages/tester/"),
    );
    expect(tests.map((a) => a.chemin)).toEqual([
      "/api/reglages/tester/meshy",
      "/api/reglages/tester/claude",
      "/api/reglages/tester/comfyui",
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
    const champ = await screen.findByLabelText("Exécutable", {
      selector: "#blender-path",
    });
    const blender = REGLAGES.etat.outils.blender.test;
    expect(blender.texte).toBe("Introuvable · testé à 8 h 00");
    expect(carte("Blender").getByText(blender.texte)).toHaveClass(
      "pastille--erreur",
    );
    expect(carte("Blender").getByText(blender.message)).toBeInTheDocument();
    expect(
      carte("glTF-Validator").getByText(
        REGLAGES.etat.outils.gltf_validator.test.texte,
      ),
    ).toHaveClass("pastille--erreur");
    expect(carte("Bibliothèque").getByText("Non testé")).toBeInTheDocument();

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
      carte("glTF-Validator").getByText(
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
    const champ = await screen.findByLabelText("Exécutable", {
      selector: "#blender-path",
    });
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
    const champ = await screen.findByLabelText("Exécutable", {
      selector: "#blender-path",
    });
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
    const canal = screen.getByLabelText("Canal");
    await utilisateur.clear(canal);
    await utilisateur.type(canal, "beta");

    // Un clic : rien à recopier à la main.
    await utilisateur.click(
      carte("Blender").getByRole("button", { name: "Utiliser : Blender" }),
    );
    expect(
      await carte("Blender").findByText("Trouvé · testé à 8 h 00"),
    ).toHaveClass("pastille--succes");
    expect(champ).toHaveValue(ailleurs);
    expect(canal).toHaveValue("beta");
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
    await screen.findByLabelText("Canal");
    // Le bouton est sur la carte du vérificateur, pas sur celle de Blender.
    expect(
      carte("Blender").queryByRole("button", { name: /Relancer/ }),
    ).not.toBeInTheDocument();
    const bouton = carte("glTF-Validator").getByRole("button", {
      name: "Relancer les 3 travaux en échec : glTF-Validator",
    });
    // Le clic ne coûte rien ; ce qui peut suivre se dit sous le bouton, dans la même carte.
    const suite = carte("glTF-Validator").getByText(ensuite);
    expect(
      bouton.compareDocumentPosition(suite) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(carte("Blender").queryByText(/Ensuite/)).not.toBeInTheDocument();
    await utilisateur.click(bouton);
    await waitFor(() =>
      expect(
        carte("glTF-Validator").queryByRole("button", { name: /Relancer/ }),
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
    await screen.findByLabelText("Canal");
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

  it("Tester Git LFS appelle /api/reglages/tester/git_lfs et affiche le résultat", async () => {
    const { appels } = monter({
      "POST /api/reglages/tester/git_lfs": {
        ok: true,
        etat: "Trouvé",
        message: "Git LFS 3.4.1, suit .blend, .glb, .fbx, .png",
        details: {},
        enregistre: true,
        test: {
          etat: "Trouvé",
          texte: "Trouvé · testé à 8 h 00",
          ok: true,
          message: "Git LFS 3.4.1, suit .blend, .glb, .fbx, .png",
          teste_le: "2026-10-18T08:00:00Z",
        },
      },
    });
    const utilisateur = userEvent.setup();
    rendreApp("/reglages");
    await screen.findByLabelText("Canal");
    const bibliotheque = carte("Bibliothèque");
    await utilisateur.click(
      bibliotheque.getByRole("button", { name: "Tester Git LFS" }),
    );
    expect(
      await bibliotheque.findByText("Trouvé · testé à 8 h 00"),
    ).toHaveClass("pastille--succes");
    expect(bibliotheque.getByText(/suit \.blend/)).toBeInTheDocument();
    expect(
      appels.some(
        (a) =>
          a.methode === "POST" && a.chemin === "/api/reglages/tester/git_lfs",
      ),
    ).toBe(true);
  });
});
