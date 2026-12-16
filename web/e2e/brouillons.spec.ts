import { expect, test } from "./garde-fous";

/* Rien de tapé ne se perd (point 153) : Créer, l'étape Objets (sa demande, la fenêtre « + Ajouter un objet ») et
   « Nouveau style » gardent ce qui est tapé dans le navigateur, à chaque frappe ; la page rechargée, ou quittée puis
   retrouvée par « retour », le rend tel quel. Une image choisie ne se garde pas : l'écran le dit. Chaque test a son
   navigateur neuf : les brouillons d'un test ne passent pas à l'autre. */

/** Une image d'inspiration : vert forêt, bois, fer et or sur un fond blanc (la même que styles.spec.ts). */
const INSPIRATION = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAUAAAADICAIAAAAWZq/8AAACrElEQVR4nO3VsU2CURiGUSDuY0ejm2jUghWcghUslOAm2tA50XWFP+CVPMk59XeTt3ly12OMFdC0ufYA4HwChjABQ5iAIUzAECZgCBMwhAkYwgQMYQKGMAFDmIAhTMAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAEHZzyePbh+1f7fhPP5+nhZf7l7upSyZ5ff9eePn4vJu6ZJLjx9vCy9PhfuqSSbZPXwsv/cAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAECZgCBMwhAkYwgQMYQKGMAFDmIAhTMAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAECZgCBMwhAkYwgQMYQKGMAFDmIAhTMAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAECZgCBMwhAkYwgQMYQKGMAFDmIAhTMAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAECZgCBMwhAkYwgQMYQKGMAFDmIAhTMAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAECZgCBMwhAkYwgQMYQKGMAFDmIAhTMAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAECZgCBMwhAkYwtZjjGtvAM7kB4YwAUOYgCFMwBAmYAgTMIQJGMIEDGEChjABQ5iAIUzAECZgCBMwhAkYwgQMYQKGMAFDmIAhTMAQJmAIEzCECRjCBAxhAoYwAUOYgCFMwBD2C1UIE4tFbd8cAAAAAElFTkSuQmCC",
  "base64",
);

test.describe("Rien de tapé ne se perd", () => {
  test("Créer : la demande tapée revient après un rechargement, et après une autre page puis « retour »", async ({
    page,
  }) => {
    const texte = "Des lanternes et des cordages pour un phare breton";
    await page.goto("/");
    await page.getByLabel("Ta demande").fill(texte);
    await page.reload();
    await expect(page.getByLabel("Ta demande")).toHaveValue(texte);
    await page.goto("/projets");
    await expect(
      page.getByRole("heading", { level: 1, name: "Projets" }),
    ).toBeVisible();
    await page.goBack();
    await expect(page.getByLabel("Ta demande")).toHaveValue(texte);
  });

  test("Objets : la demande et la fenêtre d'ajout reviennent après un rechargement et une autre page ; l'objet ajouté, son brouillon s'efface", async ({
    page,
    request,
  }) => {
    // Un projet, sans liste encore : l'étape Objets s'ouvre sur sa demande, et « + Ajouter un objet ».
    const reponse = await request.post("/api/lots", {
      data: { besoin: "Un petit port.", nom: "Port des brouillons" },
    });
    expect(reponse.status()).toBe(201);
    const { id } = (await reponse.json()) as { id: number };
    await page.goto(`/projets/${id}/objets`);

    // La demande, tapée sans quitter le champ : rien n'est encore enregistré, mais rien ne se perd.
    const demande = "Un petit port de pêche, avec ses barques et ses filets";
    await page.getByRole("textbox", { name: "Ta demande" }).fill(demande);
    await page.reload();
    await expect(page.getByRole("textbox", { name: "Ta demande" })).toHaveValue(
      demande,
    );

    // La fenêtre d'ajout : ce qui est tapé revient, la page rechargée puis la fenêtre rouverte.
    const ouvrir = page.getByRole("button", { name: "+ Ajouter un objet" });
    const fenetre = page.getByRole("dialog", { name: "Ajouter un objet" });
    await ouvrir.click();
    await fenetre.getByLabel("Nom", { exact: true }).fill("Lanterne");
    await fenetre.getByLabel("Hauteur").fill("0,9");
    await page.reload();
    await ouvrir.click();
    await expect(fenetre.getByLabel("Nom", { exact: true })).toHaveValue(
      "Lanterne",
    );
    await expect(fenetre.getByLabel("Hauteur")).toHaveValue("0,9");

    // Une autre page, puis « retour » : de même, la demande comprise.
    await page.goto("/projets");
    await expect(
      page.getByRole("heading", { level: 1, name: "Projets" }),
    ).toBeVisible();
    await page.goBack();
    await expect(page.getByRole("textbox", { name: "Ta demande" })).toHaveValue(
      demande,
    );
    await ouvrir.click();
    await expect(fenetre.getByLabel("Nom", { exact: true })).toHaveValue(
      "Lanterne",
    );

    // L'objet ajouté : il est dans la liste, marqué, et la fenêtre rouverte est neuve.
    await fenetre.getByLabel("Largeur").fill("0,35");
    await fenetre.getByLabel("Profondeur").fill("0,35");
    await expect(fenetre.getByText("Par IA · 42 crédits")).toBeVisible();
    await fenetre.getByRole("button", { name: "Ajouter", exact: true }).click();
    await expect(fenetre).toHaveCount(0);
    const ligne = page
      .getByRole("list", { name: "Objets proposés" })
      .getByRole("listitem")
      .filter({ hasText: "Lanterne" });
    await expect(ligne.getByText("Ajouté à la main")).toBeVisible();
    // Sa taille, ses trois côtés : largeur × profondeur × hauteur, dite « à la main ».
    await expect(ligne.getByText("0,35 × 0,35 × 0,90 m")).toBeVisible();
    await expect(ligne.getByText("à la main", { exact: true })).toBeVisible();

    // Sa taille changée sur sa ligne, pas encore enregistrée : la page rechargée, elle revient ; enregistrée, son
    // brouillon s'efface et la ligne la dit.
    const taille = page.getByRole("dialog", { name: "Taille de « Lanterne »" });
    await ligne
      .getByRole("button", { name: "Changer la taille de Lanterne" })
      .click();
    await taille.getByLabel("Hauteur").fill("1,1");
    await page.reload();
    await ligne
      .getByRole("button", { name: "Changer la taille de Lanterne" })
      .click();
    await expect(taille.getByLabel("Hauteur")).toHaveValue("1,1");
    await expect(taille.getByLabel("Largeur")).toHaveValue("0,35");
    await taille.getByRole("button", { name: "Changer la taille" }).click();
    await expect(taille).toHaveCount(0);
    await expect(ligne.getByText("0,35 × 0,35 × 1,10 m")).toBeVisible();
    expect(
      await page.evaluate(() =>
        Object.keys(window.localStorage).filter((k) => k.includes(".taille.")),
      ),
    ).toEqual([]);
    await ouvrir.click();
    await expect(fenetre.getByLabel("Nom", { exact: true })).toHaveValue("");
  });

  test("Nouveau style : le nom et la palette reviennent après un rechargement ; l'image choisie, non, et l'écran le dit", async ({
    page,
  }) => {
    await page.goto("/styles");
    await page.getByRole("button", { name: "Nouveau style" }).click();
    const fenetre = page.getByRole("dialog", { name: "Nouveau style" });
    await fenetre
      .getByLabel("Nom", { exact: true })
      .fill("Médiéval des brouillons");
    await fenetre.getByLabel("Choisir des images d'inspiration").setInputFiles({
      name: "inspiration.png",
      mimeType: "image/png",
      buffer: INSPIRATION,
    });
    await expect(fenetre.getByText(/Tirée de ton image/)).toBeVisible();
    await fenetre.getByLabel("Nom de la couleur 1").fill("bois sombre");

    await page.reload();
    await page.getByRole("button", { name: "Nouveau style" }).click();
    await expect(fenetre.getByLabel("Nom", { exact: true })).toHaveValue(
      "Médiéval des brouillons",
    );
    await expect(fenetre.getByLabel("Nom de la couleur 1")).toHaveValue(
      "bois sombre",
    );
    await expect(
      fenetre.getByText(
        "Tes images (inspiration.png) ne se gardent pas d'une visite à l'autre : choisis-les de nouveau.",
      ),
    ).toBeVisible();

    // Une autre page, puis « retour » : de même.
    await page.goto("/projets");
    await page.goBack();
    await page.getByRole("button", { name: "Nouveau style" }).click();
    await expect(fenetre.getByLabel("Nom", { exact: true })).toHaveValue(
      "Médiéval des brouillons",
    );
  });
});
