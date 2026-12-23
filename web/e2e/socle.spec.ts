import { expect, test } from "./garde-fous";

test.describe("Étape 1 · Socle", () => {
  test("l'API répond sur /sante et /api/sante, et une route inconnue répond en JSON", async ({
    request,
  }) => {
    for (const chemin of ["/sante", "/api/sante"]) {
      const r = await request.get(chemin);
      expect(r.ok()).toBe(true);
      expect((await r.json()).statut).toBe("ok");
    }
    const inconnue = await request.get("/api/nexistepas");
    expect(inconnue.status()).toBe(404);
    expect(await inconnue.json()).toEqual({
      erreur: "Not Found",
      detail: null,
    });
  });

  test("chaque entrée du menu ouvre sa page, l'entrée en cours est marquée, et le logo ramène à l'accueil", async ({
    page,
  }) => {
    await page.goto("/");
    const menu = page.getByRole("navigation", { name: "Menu principal" });
    for (const libelle of ["Créer", "Projets", "Styles"])
      await expect(menu.getByRole("link", { name: libelle })).toBeVisible();
    // La Bibliothèque n'existe pas encore : elle n'est pas au menu, et son adresse dit « Cette page n'existe pas ».
    await expect(menu.getByRole("link", { name: "Bibliothèque" })).toHaveCount(
      0,
    );
    await page.goto("/bibliotheque");
    await expect(
      page.getByRole("heading", { level: 1, name: "Cette page n'existe pas" }),
    ).toBeVisible();

    await menu.getByRole("link", { name: "Styles" }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: "Styles" }),
    ).toBeVisible();
    await expect(menu.getByRole("link", { name: "Styles" })).toHaveAttribute(
      "aria-current",
      "page",
    );

    // Les générateurs non plus : leur adresse dit « Cette page n'existe pas », jamais une « étape du plan ».
    await page.goto("/generateurs");
    await expect(
      page.getByRole("heading", { level: 1, name: "Cette page n'existe pas" }),
    ).toBeVisible();
    await expect(page.getByText(/étape \d+ du plan/)).toHaveCount(0);

    await page.getByRole("link", { name: "Atelier 3D, accueil" }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: "Que veux-tu créer ?" }),
    ).toBeVisible();
    await expect(menu.getByRole("link", { name: "Créer" })).toHaveAttribute(
      "aria-current",
      "page",
    );

    // Projets est construit (étape 3) : la page s'ouvre sur ses filtres.
    await menu.getByRole("link", { name: "Projets" }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: "Projets" }),
    ).toBeVisible();
    await expect(
      page.getByRole("group", { name: "Filtrer les projets" }),
    ).toBeVisible();
    await expect(menu.getByRole("link", { name: "Projets" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    // Les crédits viennent du simulateur et le disent.
    await expect(page.locator(".entete__credits")).toHaveAttribute(
      "title",
      /solde simulé/,
    );
  });

  test("le thème sombre se choisit, et il est gardé au rechargement", async ({
    page,
  }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Activer le mode sombre" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "sombre");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "sombre");
    await page.getByRole("button", { name: "Activer le mode clair" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "clair");
  });

  test("la cloche s'ouvre sur ce que l'API contient (« Aucune notification » quand il n'y en a pas)", async ({
    page,
    request,
  }) => {
    // D'autres scénarios ont pu écrire des notifications (une revue prête) : on compare avec l'API.
    const { notifications } = (await (
      await request.get("/api/notifications")
    ).json()) as { notifications: Array<{ titre: string }> };
    await page.goto("/");
    await page.getByRole("button", { name: /^Notifications/ }).click();
    const panneau = page.getByRole("region", { name: "Notifications" });
    if (notifications.length === 0)
      await expect(panneau.getByText("Aucune notification")).toBeVisible();
    else
      await expect(
        panneau.getByText(notifications[0]!.titre).first(),
      ).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(panneau).toBeHidden();
  });

  test("Réglages : une valeur enregistrée est conservée après rechargement ; Annuler oublie", async ({
    page,
  }) => {
    await page.goto("/reglages");
    await expect(
      page.getByRole("heading", { level: 1, name: "Réglages" }),
    ).toBeVisible();
    const renouvellement = page.getByLabel("Renouvellement");
    await expect(renouvellement).toHaveValue("1");
    await renouvellement.selectOption("15");
    await page.getByRole("button", { name: "Enregistrer" }).click();
    await expect(page.getByText("Réglages enregistrés")).toBeVisible();
    await page.reload();
    await expect(page.getByLabel("Renouvellement")).toHaveValue("15");

    const plafond = page.getByLabel("Plafond mensuel");
    const avant = await plafond.inputValue();
    await plafond.fill("123");
    await page.getByRole("button", { name: "Annuler", exact: true }).click();
    await expect(page.getByLabel("Plafond mensuel")).toHaveValue(avant);
  });

  test("Réglages : les tests de connexion répondent, simulés « rien n'est relié », outils absents Introuvable, jamais verts", async ({
    page,
    request,
  }) => {
    const presence = (await (await request.get("/api/reglages")).json()).etat
      .outils as Record<string, { present: boolean }>;
    await page.goto("/reglages");
    await expect(
      page.getByRole("heading", { level: 1, name: "Réglages" }),
    ).toBeVisible();
    const carte = (nom: string) =>
      page.locator(".reglages__carte", {
        has: page.getByRole("heading", { level: 3, name: nom }),
      });

    // Les services sont simulés : rien n'est relié, la pastille le dit, grise, jamais « Connecté ».
    const simule = /^Simulé · rien n'est relié · testé à \d+ h \d\d$/;
    await carte("Meshy")
      .getByRole("button", { name: "Tester la connexion" })
      .click();
    await expect(carte("Meshy").getByRole("status")).toHaveText(simule);
    await carte("API Claude")
      .getByRole("button", { name: "Tester la connexion" })
      .click();
    await expect(carte("API Claude").getByRole("status")).toHaveText(simule);
    // Les cartes de ce qui ne fait encore rien (carte graphique, itch.io, bibliothèque) ne s'affichent pas.
    for (const absente of ["ComfyUI", "itch.io", "Bibliothèque"])
      await expect(carte(absente)).toHaveCount(0);

    // La config de test laisse Blender vide : « Introuvable » dès l'ouverture (l'app l'a testé d'elle-même, sa
    // pastille dit quand), et toujours après le test, jamais en vert.
    // Le vérificateur de fichiers dépend de la machine : l'attente suit ce que l'API dit de sa présence.
    const blender = carte("Blender");
    const introuvable = /^Introuvable · testé à \d+ h \d\d$/;
    const trouveOuErreur = /^(Trouvé|Erreur) · testé à \d+ h \d\d$/;
    await expect(blender.getByRole("status")).toHaveText(introuvable);
    await blender.getByRole("button", { name: "Tester" }).click();
    await expect(blender.getByRole("status")).toHaveText(introuvable);
    await expect(blender.getByRole("status")).not.toHaveClass(
      /pastille--succes/,
    );
    await expect(
      blender.getByText(/Aucun Blender renseigné|introuvable/),
    ).toBeVisible();
    await carte("Vérificateur de fichiers")
      .getByRole("button", { name: "Tester" })
      .click();
    await expect(
      carte("Vérificateur de fichiers").getByRole("status"),
    ).toHaveText(
      presence.gltf_validator!.present ? trouveOuErreur : introuvable,
    );
  });
});
