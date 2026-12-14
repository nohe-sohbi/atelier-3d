import { expect, test } from "./garde-fous";
import { semerValidation } from "./semer";

test.describe("Essai · les objets gardés ensemble", () => {
  // La 3D logicielle de Chromium charge deux vrais .glb à niveaux de détail.
  test.setTimeout(120_000);

  test("la scène montre les objets gardés, vues et lumières changent, « Récupérer pour mon jeu » mène au Jeu", async ({
    page,
    request,
  }) => {
    const p = semerValidation("Essai e2e", { enFabrication: false });
    for (const [id, decision] of [
      [p.amphore, "garder"],
      [p.caisse, "garder"],
    ] as const) {
      const r = await request.post(
        `/api/lots/${p.lot_id}/objets/${id}/decision`,
        { data: { decision } },
      );
      expect(r.ok()).toBe(true);
    }

    // Depuis la fin de la Validation, le bouton ouvre l'Essai.
    await page.goto(`/projets/${p.lot_id}/validation`);
    await page
      .getByRole("link", { name: "Essayer les objets ensemble →" })
      .click();
    await expect(page).toHaveURL(new RegExp(`/projets/${p.lot_id}/essai$`));
    await expect(
      page.getByRole("heading", { level: 2, name: "Tes objets ensemble" }),
    ).toBeVisible();

    // La scène se dessine : la toile 3D est là, le chargement est fini.
    const scene = page.getByRole("img", {
      name: "Tes objets ensemble dans une scène : glisse pour tourner",
    });
    await expect(scene.locator("canvas")).toBeVisible();
    await expect(page.getByText("Chargement de la scène…")).toHaveCount(0);
    await expect(
      page.getByText("La 3D ne peut pas s'afficher sur cet appareil."),
    ).toHaveCount(0);

    // Le verdict vient du serveur : une raison par mesure.
    await expect(page.getByText(/^Proportions réalistes : /)).toBeVisible();
    await expect(page.getByText(/personnage 1,75 m$/)).toBeVisible();

    // Vues et lumières.
    await page.getByRole("button", { name: "Soir", exact: true }).click();
    await expect(page.locator(".essai3d")).toHaveAttribute(
      "data-lumiere",
      "soir",
    );
    await page
      .getByRole("button", { name: "Vue du joueur", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: "Vue du joueur", exact: true }),
    ).toHaveAttribute("aria-pressed", "true");

    // Deux « Oui », puis récupérer : le projet passe à l'étape Jeu.
    for (const q of [
      "Les tailles se tiennent bien entre elles ?",
      "L'ambiance te plaît ?",
    ]) {
      await page
        .getByRole("group", { name: q })
        .getByRole("button", { name: "Oui" })
        .click();
    }
    await expect(page.getByText(/Tout te plaît/)).toBeVisible();
    await page
      .getByRole("button", { name: "Récupérer pour mon jeu →" })
      .click();
    await expect(page).toHaveURL(new RegExp(`/projets/${p.lot_id}/jeu$`));
    const projet = (await (
      await request.get(`/api/lots/${p.lot_id}`)
    ).json()) as { libelle_etape: string };
    expect(projet.libelle_etape).toBe("Étape 6 sur 6 · Jeu");
  });
});
