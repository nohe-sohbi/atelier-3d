import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { JeuVue } from "../../api/types";
import {
  JEU,
  JEU_ECHEC,
  JEU_LOGICIEL_PRET,
  JEU_PREPARATION,
  JEU_TERMINE,
  LOGICIEL_CHOISI,
  LOT_ENTETE_JEU,
  LOT_ENTETE_TERMINE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  PACK_RELANCE,
  mockApi,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

afterEach(() => vi.unstubAllGlobals());

const LID = LOT_ENTETE_JEU.id;
const CHEMIN_JEU = `/api/lots/${LID}/jeu`;

/** L'API simulée : l'en-tête du projet, puis les réponses successives de l'écran Jeu (la dernière se répète). */
function servir(
  vues: JeuVue[],
  extra: Record<string, unknown> = {},
  entete = LOT_ENTETE_JEU,
) {
  let lectures = 0;
  return mockApi({
    "GET /api/menu": MENU_VIDE,
    "GET /api/notifications": NOTIFICATIONS_VIDES,
    [`GET /api/lots/${LID}`]: entete,
    [`GET ${CHEMIN_JEU}`]: () => vues[Math.min(lectures++, vues.length - 1)],
    ...extra,
  });
}

async function ouvrir() {
  rendreApp(`/projets/${LID}/jeu`);
  return screen.findByRole("heading", {
    level: 2,
    name: "Pour quel logiciel ?",
  });
}

describe("Jeu", () => {
  it("le pack prêt : ce qu'il contient, le logiciel choisi, la vérification finale et le téléchargement", async () => {
    servir([JEU]);
    await ouvrir();
    const pack = JEU.pack;

    // Ce que contient le pack : un fichier par objet (nom, fichier, poids), puis le LISEZ-MOI.
    const contenu = within(
      screen.getByRole("region", { name: "Ce que contient le pack" }),
    );
    const lignes = contenu.getAllByRole("listitem");
    expect(lignes).toHaveLength(pack.contenu.length);
    pack.contenu.forEach((f, i) => {
      expect(lignes[i]).toHaveTextContent(f.objet ?? f.fichier);
      expect(lignes[i]).toHaveTextContent(f.fichier);
      expect(lignes[i]).toHaveTextContent(f.poids);
    });
    expect(lignes.at(-1)).toHaveTextContent("LISEZ-MOI.txt");

    // Pour quel logiciel ? Les quatre choix, dans l'ordre, celui du projet coché.
    const choix = within(
      screen.getByRole("group", { name: "Pour quel logiciel ?" }),
    ).getAllByRole("button");
    expect(choix.map((b) => b.querySelector("b")?.textContent)).toEqual([
      "Je ne sais pas encore",
      "Godot",
      "Unity",
      "Unreal",
    ]);
    expect(choix.map((b) => b.getAttribute("aria-pressed"))).toEqual(
      JEU.logiciels.map((l) => String(l.choisi)),
    );

    // Vérification finale : chaque ligne, cochée ou en orange avec de quoi y remédier.
    const verifs = within(
      screen.getByRole("region", { name: "Vérification finale" }),
    ).getAllByRole("listitem");
    expect(verifs).toHaveLength(pack.verification.length);
    pack.verification.forEach((v, i) => {
      // Les milliers sont séparés par une espace fine insécable : le texte est comparé tel quel.
      const brut = { normalizeWhitespace: false };
      expect(verifs[i]).toHaveTextContent(v.libelle, brut);
      expect(verifs[i]).toHaveClass(v.ok ? "est-ok" : "est-ko");
      if (v.detail) expect(verifs[i]).toHaveTextContent(v.detail, brut);
      if (v.action)
        expect(
          within(verifs[i]!).getByRole("link", { name: v.action.libelle }),
        ).toHaveAttribute("href", v.action.lien);
    });
    const revoir = pack.verification.find(
      (v) => v.action?.libelle === "Revoir cet objet",
    )!;
    expect(revoir.action!.lien).toBe(
      `/projets/${LID}/validation?objet=${revoir.objet}`,
    );

    // Le téléchargement : le .zip du serveur, son nom, son nombre de fichiers et son poids.
    const zip = screen.getByRole("link", {
      name: "Télécharger le pack (.zip)",
    });
    expect(zip).toHaveAttribute("href", pack.telecharger!.url);
    expect(zip).toHaveAttribute("download");
    expect(
      screen.getByText(
        `${pack.nom_zip} · ${pack.nb_fichiers} fichiers · ${pack.poids}`,
      ),
    ).toBeInTheDocument();
    // Des points à regarder : le verdict le dit, le pack reste téléchargeable.
    expect(screen.getByText(/points? à regarder$/)).toBeInTheDocument();

    // Comment les utiliser, pour le logiciel choisi.
    expect(
      screen.getByText(`Comment les utiliser dans ${JEU.emploi.logiciel}`),
    ).toBeInTheDocument();
    for (const e of JEU.emploi.etapes)
      expect(screen.getByText(e)).toBeInTheDocument();
  });

  it("ni lien de partage ni itch.io : le pack se télécharge, c'est tout", async () => {
    servir([JEU]);
    await ouvrir();
    expect(screen.queryByText(/itch\.io/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/partag/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/autre appareil/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Copier|Publier/ }),
    ).not.toBeInTheDocument();
  });

  it("pendant la préparation : la progression, et l'on peut quitter l'écran ; il se relit jusqu'au pack prêt", async () => {
    servir([JEU_PREPARATION, JEU]);
    await ouvrir();
    const panneau = within(
      screen.getByRole("region", { name: "Préparation du pack" }),
    );
    expect(panneau.getByRole("status")).toHaveTextContent(
      JEU_PREPARATION.pack.progression!,
    );
    expect(
      screen.getByText(
        /Tu peux quitter l'écran : une notification te préviendra/,
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Télécharger le pack (.zip)" }),
    ).not.toBeInTheDocument();
    expect(
      await screen.findByRole(
        "link",
        { name: "Télécharger le pack (.zip)" },
        { timeout: 3500 },
      ),
    ).toHaveAttribute("href", JEU.pack.telecharger!.url);
  });

  it("choisir un logiciel prépare son pack ; en échec, l'objet, le message, « Réessayer » et les packs déjà prêts", async () => {
    const u = userEvent.setup();
    const { appels } = servir([JEU, JEU_ECHEC], {
      [`POST ${CHEMIN_JEU}/logiciel`]: LOGICIEL_CHOISI,
      [`POST ${CHEMIN_JEU}/preparer`]: PACK_RELANCE,
    });
    await ouvrir();
    await u.click(screen.getByRole("button", { name: /^Unity/ }));
    await waitFor(() =>
      expect(appels.find((a) => a.methode === "POST")).toEqual({
        methode: "POST",
        chemin: `${CHEMIN_JEU}/logiciel`,
        corps: { logiciel: "unity" },
      }),
    );

    const erreur = JEU_ECHEC.pack.erreur!;
    const alerte = await screen.findByRole("alert");
    expect(alerte).toHaveTextContent(`${erreur.objet} · ${erreur.fichier}`);
    expect(alerte).toHaveTextContent(erreur.message);
    expect(screen.getByRole("button", { name: /^Unity/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(
      screen.queryByRole("link", { name: "Télécharger le pack (.zip)" }),
    ).not.toBeInTheDocument();
    const autre = JEU_ECHEC.autres_packs[0]!;
    expect(
      screen.getByRole("link", { name: `${autre.libelle} · ${autre.nom_zip}` }),
    ).toHaveAttribute("href", autre.url);

    await u.click(screen.getByRole("button", { name: erreur.action.libelle }));
    await waitFor(() =>
      expect(
        appels.some(
          (a) => a.methode === "POST" && a.chemin === `${CHEMIN_JEU}/preparer`,
        ),
      ).toBe(true),
    );
  });

  it("revenir à un logiciel dont le pack est prêt le montre aussitôt", async () => {
    const u = userEvent.setup();
    servir([JEU_ECHEC, JEU_LOGICIEL_PRET], {
      [`POST ${CHEMIN_JEU}/logiciel`]: JEU_LOGICIEL_PRET,
    });
    await ouvrir();
    await u.click(
      screen.getByRole("button", { name: /^Je ne sais pas encore/ }),
    );
    expect(
      await screen.findByRole("link", { name: "Télécharger le pack (.zip)" }),
    ).toHaveAttribute("href", JEU_LOGICIEL_PRET.pack.telecharger!.url);
  });

  it("terminé : « Terminé · pack téléchargé le … » et « Télécharger à nouveau »", async () => {
    servir([JEU_TERMINE], {}, LOT_ENTETE_TERMINE);
    await ouvrir();
    const termine = JEU_TERMINE.termine!;
    expect(termine.texte).toMatch(
      /^Terminé · pack téléchargé le \d+(er)? \S+$/,
    );
    expect(screen.getByText(termine.texte)).toBeInTheDocument();
    const lien = screen.getByRole("link", { name: "Télécharger à nouveau" });
    expect(lien).toHaveAttribute("href", termine.url!);
    expect(
      screen.queryByRole("link", { name: "Télécharger le pack (.zip)" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Créer autre chose" }),
    ).toHaveAttribute("href", "/");
  });

  it("sans objet gardé : pas de pack, retour à la validation", async () => {
    servir([{ ...JEU, objets: 0 }]);
    rendreApp(`/projets/${LID}/jeu`);
    expect(
      await screen.findByText("Aucun objet gardé : pas de pack à récupérer"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "← Revenir à la validation" }),
    ).toHaveAttribute("href", `/projets/${LID}/validation`);
  });
});
