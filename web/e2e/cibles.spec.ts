import type { APIRequestContext, Locator, Page } from "@playwright/test";
import { expect, test } from "./garde-fous";
import { semerValidation } from "./semer";

/* Au doigt, sur un téléphone de 390 px : sur chaque écran d'un projet, chaque bouton, lien isolé, case, segment et
   commande offre une cible de 44 × 44 px au moins. Une case compte par son étiquette (la toucher coche la case) ; un
   lien dans une phrase reste dans la phrase et ne compte pas. Le test nomme chaque cible trop petite. */

test.use({ viewport: { width: 390, height: 844 } });

const CIBLE_PX = 44;

interface Cible {
  nom: string;
  quoi: string;
  largeur: number;
  hauteur: number;
}

/** Dans la page : les cibles visibles de moins de 44 × 44 px. */
function ciblesTropPetites(minimum: number): Cible[] {
  const SELECTEUR =
    'a[href], button, input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [role=radio], [role=checkbox], [role=menuitemradio], [role=option], [tabindex]:not([tabindex="-1"])';
  const style = (el: Element) => getComputedStyle(el);
  const visible = (el: Element) => {
    const s = style(el);
    if (s.display === "none" || s.visibility === "hidden") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const texte = (el: Element) =>
    ((el as HTMLElement).innerText ?? el.textContent ?? "")
      .replace(/\s+/g, " ")
      .trim();
  const nom = (el: Element): string => {
    const etiquette = el.getAttribute("aria-label");
    if (etiquette) return etiquette;
    const champ = el as HTMLInputElement;
    if (champ.labels?.length)
      return Array.from(champ.labels).map(texte).join(" ").trim();
    return (
      texte(el) ||
      champ.value ||
      el.getAttribute("title") ||
      el.getAttribute("placeholder") ||
      ""
    );
  };
  // Un lien dans une phrase : en ligne, avec du texte à côté de lui sur la même ligne.
  const dansUnePhrase = (el: Element) => {
    if (el.tagName !== "A" || style(el).display !== "inline") return false;
    let n: Element = el;
    while (n.parentElement) {
      for (const voisin of Array.from(n.parentElement.childNodes)) {
        if (voisin === n) continue;
        if (voisin.nodeType === Node.TEXT_NODE && voisin.textContent?.trim())
          return true;
        if (
          voisin instanceof Element &&
          style(voisin).display === "inline" &&
          texte(voisin)
        )
          return true;
      }
      if (style(n.parentElement).display !== "inline") return false;
      n = n.parentElement;
    }
    return false;
  };
  const trop: Cible[] = [];
  for (const el of Array.from(document.querySelectorAll(SELECTEUR))) {
    if (dansUnePhrase(el)) continue;
    const champ = el as HTMLInputElement;
    const caseOuRadio =
      el.tagName === "INPUT" && ["checkbox", "radio"].includes(champ.type);
    // Un champ caché, actionné par un bouton visible (choisir un fichier), n'est pas une cible : son bouton l'est.
    const r = el.getBoundingClientRect();
    if (!caseOuRadio && r.width <= 1 && r.height <= 1) continue;
    // Une case ou un bouton radio compte par la plus grande de ses zones : lui-même ou son étiquette.
    const zones = caseOuRadio ? [el, ...Array.from(champ.labels ?? [])] : [el];
    const montrees = zones.filter(visible);
    if (montrees.length === 0) continue;
    const boites = montrees.map((z) => z.getBoundingClientRect());
    const meilleure = boites.reduce((a, b) =>
      Math.min(b.width, b.height) > Math.min(a.width, a.height) ? b : a,
    );
    if (meilleure.width < minimum - 0.5 || meilleure.height < minimum - 0.5) {
      const classe =
        typeof (el as HTMLElement).className === "string"
          ? (el as HTMLElement).className.split(" ")[0]
          : "";
      trop.push({
        nom: nom(el).slice(0, 70),
        quoi: `${el.tagName.toLowerCase()}${champ.type && el.tagName === "INPUT" ? `[${champ.type}]` : ""}${classe ? `.${classe}` : ""}`,
        largeur: Math.round(meilleure.width),
        hauteur: Math.round(meilleure.height),
      });
    }
  }
  return trop;
}

async function relever(page: Page, ecran: string, fautives: string[]) {
  const trop = await page.evaluate(ciblesTropPetites, CIBLE_PX);
  for (const c of trop)
    fautives.push(
      `${ecran} · ${c.quoi} « ${c.nom} » : ${c.largeur} × ${c.hauteur} px`,
    );
}

interface Objet {
  id: number;
  voie: string;
  retire: boolean;
}

async function json<T>(r: Promise<{ json(): Promise<unknown> }>): Promise<T> {
  return (await (await r).json()) as T;
}

/** Un projet dont Claude (simulé) a proposé la liste, tout en voie IA : la config de test n'a pas Blender. */
async function projetAvecListe(
  request: APIRequestContext,
  besoin: string,
): Promise<{ id: number; objets: Objet[] }> {
  const styles = await json<{ styles: Array<{ id: number; etat: string }> }>(
    request.get("/api/styles"),
  );
  const style = styles.styles.find((s) => s.etat === "valide");
  const lot = await json<{ id: number }>(
    request.post("/api/lots", { data: { besoin, style_id: style?.id } }),
  );
  const { tache_id } = await json<{ tache_id: number }>(
    request.post(`/api/lots/${lot.id}/proposition`),
  );
  await expect
    .poll(
      async () =>
        (await json<{ etat: string }>(request.get(`/api/taches/${tache_id}`)))
          .etat,
      { timeout: 30_000 },
    )
    .toBe("terminee");
  const { objets } = await json<{ objets: Objet[] }>(
    request.get(`/api/lots/${lot.id}/objets`),
  );
  return { id: lot.id, objets };
}

/** Le même projet, au Look : deux objets par IA gardés, la liste validée, leurs 4 images arrivées. */
async function projetAuLook(
  request: APIRequestContext,
  besoin: string,
): Promise<{
  id: number;
  objets: Array<{ id: number; propositions: Array<{ id: number }> }>;
}> {
  const { id, objets } = await projetAvecListe(request, besoin);
  const gardes = objets.filter((o) => !o.retire).slice(0, 2);
  for (const o of objets) {
    if (o.retire) continue;
    if (!gardes.includes(o))
      await request.patch(`/api/lots/${id}/objets/${o.id}`, {
        data: { retenu: false },
      });
    else if (o.voie !== "ia")
      await request.patch(`/api/lots/${id}/objets/${o.id}`, {
        data: { voie: "ia" },
      });
  }
  expect((await request.post(`/api/lots/${id}/valider-brief`)).ok()).toBe(true);
  let looks: Array<{ id: number; propositions: Array<{ id: number }> }> = [];
  await expect
    .poll(
      async () => {
        looks = (
          await json<{
            objets: Array<{ id: number; propositions: Array<{ id: number }> }>;
          }>(request.get(`/api/lots/${id}/references`))
        ).objets;
        return (
          looks.length > 0 && looks.every((o) => o.propositions.length >= 4)
        );
      },
      { timeout: 60_000 },
    )
    .toBe(true);
  return { id, objets: looks };
}

async function ouvrir(page: Page, chemin: string, titre: string | RegExp) {
  await page.goto(chemin);
  await expect(
    page.getByRole("heading", { name: titre }).first(),
  ).toBeVisible();
}

test.describe("Au doigt · des cibles de 44 px sur téléphone", () => {
  // Six projets semés par l'API et la 3D logicielle de Chromium : le parcours est long.
  test.setTimeout(300_000);

  test("sur chaque écran d'un projet, aucun bouton, lien isolé, case, segment ni commande ne fait moins de 44 × 44 px", async ({
    page,
    request,
  }) => {
    const fautives: string[] = [];

    // Les projets, semés par l'API comme le ferait l'interface.
    const objets = await projetAvecListe(
      request,
      "Des lanternes et des cordages pour un phare breton.",
    );
    const look = await projetAuLook(
      request,
      "Des amphores et des caisses pour le quai d'un petit port.",
    );
    const echec = await projetAuLook(
      request,
      "Une lanterne et des cordages pour un phare.",
    );
    for (const o of echec.objets)
      await request.put(`/api/lots/${echec.id}/objets/${o.id}/reference`, {
        data: { proposition_id: o.propositions[0]!.id },
      });
    expect((await request.post(`/api/lots/${echec.id}/lancer`)).ok()).toBe(
      true,
    );
    // Sans Blender, la finition échoue : l'objet attend « En échec » à la Fabrication.
    await expect
      .poll(
        async () => {
          const g = await json<{
            tuiles: { en_echec: number; en_cours: number };
          }>(request.get(`/api/lots/${echec.id}/generation`));
          return g.tuiles.en_echec > 0 && g.tuiles.en_cours === 0;
        },
        { timeout: 120_000 },
      )
      .toBe(true);
    const validation = semerValidation("Cibles · Validation");
    const essai = semerValidation("Cibles · Essai", { enFabrication: false });
    for (const id of [essai.amphore, essai.caisse])
      expect(
        (
          await request.post(
            `/api/lots/${essai.lot_id}/objets/${id}/decision`,
            {
              data: { decision: "garder" },
            },
          )
        ).ok(),
      ).toBe(true);

    // Créer et Projets.
    await ouvrir(page, "/", "Que veux-tu créer ?");
    await relever(page, "Créer", fautives);
    await ouvrir(page, "/projets", "Projets");
    await relever(page, "Projets", fautives);
    await page.getByRole("button", { name: /^Notifications/ }).click();
    await expect(
      page.getByRole("region", { name: "Notifications" }),
    ).toBeVisible();
    await relever(page, "Projets, la cloche ouverte", fautives);
    await page.keyboard.press("Escape");

    // Les six étapes d'un projet.
    await ouvrir(page, `/projets/${objets.id}/objets`, "Liste proposée");
    await relever(page, "Objets", fautives);
    // Une fenêtre au titre long : « Demande pour Claude Code · <objet> ». Son « Fermer » garde ses 44 × 44 px.
    await page
      .getByRole("button", { name: /Préparer la demande pour Claude Code/ })
      .first()
      .click();
    await expect(
      page.getByRole("dialog", { name: /^Demande pour Claude Code · / }),
    ).toBeVisible();
    await relever(
      page,
      "Objets, « Demande pour Claude Code » ouverte",
      fautives,
    );
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await ouvrir(page, `/projets/${look.id}/look`, "Choisis un look par objet");
    await expect(
      page.getByRole("button", { name: /^Image \d sur 4 pour/ }).first(),
    ).toBeVisible();
    await relever(page, "Look", fautives);
    await ouvrir(page, `/projets/${echec.id}/fabrication`, "Fabrication");
    await expect(page.getByText("En échec").first()).toBeVisible();
    await relever(page, "Fabrication, un objet en échec", fautives);

    await ouvrir(page, `/projets/${validation.lot_id}/validation`, "Amphore");
    await expect(
      page.getByRole("button", { name: "Recentrer la vue" }),
    ).toBeVisible({
      timeout: 30_000,
    });
    await relever(page, "Validation", fautives);
    // Au téléphone, les décisions sont dans la barre « Décider » ; la fiche ne les répète pas, elle ouvre leurs panneaux.
    const decider = page.getByRole("group", { name: "Décider" });
    await decider.getByRole("button", { name: "Jeter", exact: true }).click();
    await relever(page, "Validation, « Jeter » ouvert", fautives);
    await decider
      .getByRole("button", { name: "Corriger", exact: true })
      .click();
    await relever(page, "Validation, « Corriger » ouvert", fautives);

    await ouvrir(page, `/projets/${essai.lot_id}/essai`, "Tes objets ensemble");
    await expect(page.getByText("Chargement de la scène…")).toHaveCount(0, {
      timeout: 30_000,
    });
    await relever(page, "Essai", fautives);
    await page.getByRole("button", { name: /^Récupérer pour mon jeu/ }).click();
    await expect(page).toHaveURL(new RegExp(`/projets/${essai.lot_id}/jeu$`));
    await expect(page.getByText("Pour quel logiciel ?")).toBeVisible();
    await relever(page, "Jeu", fautives);
    // Le pack se prépare seul après « Récupérer pour mon jeu » : l'écran se mesure aussi une fois le pack prêt, sa
    // vérification finale affichée avec ses liens (« Revoir cet objet », « Ouvrir les Réglages »). Sans cette attente,
    // ce qui est mesuré dépendait de la vitesse du worker.
    await expect(
      page
        .getByRole("region", { name: "Vérification finale" })
        .getByRole("listitem")
        .first(),
    ).toBeVisible({ timeout: 60_000 });
    await relever(page, "Jeu, le pack prêt", fautives);

    // Styles, avec « Nouveau style » ouvert, et Réglages.
    await ouvrir(page, "/styles", "Styles");
    await relever(page, "Styles", fautives);
    await page.getByRole("button", { name: "Nouveau style" }).first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await relever(page, "Styles, « Nouveau style » ouvert", fautives);
    await page.keyboard.press("Escape");
    await ouvrir(page, "/reglages", "Réglages");
    await relever(page, "Réglages", fautives);

    expect(fautives, "cibles de moins de 44 × 44 px").toEqual([]);
  });
});

/** Ce qui recouvre la cible là où le doigt la touche (son centre, et à mi-chemin de ses bords) : rien quand elle se
 *  touche ; sinon, l'élément posé par-dessus (une barre fixée en bas de l'écran). */
async function recouvert(cible: Locator): Promise<string[]> {
  return cible.evaluate((el) => {
    const r = el.getBoundingClientRect();
    const points: Array<[number, number]> = [
      [r.left + r.width / 2, r.top + r.height / 2],
      [r.left + r.width / 4, r.top + r.height / 2],
      [r.left + (3 * r.width) / 4, r.top + r.height / 2],
      [r.left + r.width / 2, r.top + r.height / 4],
      [r.left + r.width / 2, r.top + (3 * r.height) / 4],
    ];
    const dessus: string[] = [];
    for (const [x, y] of points) {
      const touche = document.elementFromPoint(x, y);
      if (touche !== null && el.contains(touche)) continue;
      const classe =
        touche && typeof touche.className === "string"
          ? `.${touche.className.split(" ")[0]}`
          : "";
      dessus.push(
        `${touche ? touche.tagName.toLowerCase() + classe : "rien"} en (${Math.round(x)}, ${Math.round(y)})`,
      );
    }
    return dessus;
  });
}

test.describe("Au doigt · une fenêtre passe au-dessus des barres du bas", () => {
  test("au téléphone, « + Ajouter un objet » s'ouvre au-dessus de la barre de l'étape et des onglets : ses boutons se voient et se touchent", async ({
    page,
    request,
  }) => {
    const { id } = await projetAvecListe(
      request,
      "Des filets et des nasses pour une cabane de pêcheur.",
    );
    await ouvrir(page, `/projets/${id}/objets`, "Liste proposée");
    // Les deux barres du bas sont là : celle de l'étape (« Choisir les looks ») et les onglets du téléphone.
    await expect(
      page.getByRole("button", { name: /^Choisir les looks/ }),
    ).toBeVisible();
    await expect(
      page.getByRole("navigation", { name: "Menu du téléphone" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "+ Ajouter un objet" }).click();
    const fenetre = page.getByRole("dialog", { name: "Ajouter un objet" });
    await fenetre.getByLabel("Nom", { exact: true }).fill("Lanterne");
    await fenetre.getByLabel("Largeur").fill("0,35");
    await fenetre.getByLabel("Profondeur").fill("0,35");
    await fenetre.getByLabel("Hauteur").fill("0,9");
    for (const nom of ["Annuler", "Ajouter"]) {
      const bouton = fenetre.getByRole("button", { name: nom, exact: true });
      await bouton.scrollIntoViewIfNeeded();
      await expect(bouton).toBeInViewport({ ratio: 1 });
      expect(
        await recouvert(bouton),
        `« ${nom} » se touche, au-dessus des barres du bas`,
      ).toEqual([]);
    }
    await fenetre.getByRole("button", { name: "Ajouter", exact: true }).click();
    await expect(fenetre).toBeHidden();
    await expect(
      page
        .getByRole("list", { name: "Objets proposés" })
        .getByRole("listitem")
        .filter({ hasText: "Lanterne" }),
    ).toBeVisible();
  });
});
