import { render, screen, waitFor } from "@testing-library/react";
import { RouterProvider, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import {
  MOTS_DES_ETAPES,
  adresseProjet,
  idDeProjet,
  nouvelleAdresse,
} from "./adresses";
import {
  LOTS_VIDES,
  LOT_ENTETE_REFERENCES,
  LOT_ENTETE_VALIDATION,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  REFERENCES,
  REGLAGES,
  STYLES,
  STYLE_DETAIL,
  VALIDATION,
  mockApi,
  reponseErreur,
} from "./test/api-mock";
import { rendreApp, routeurDeTest } from "./test/rendre";

afterEach(() => vi.unstubAllGlobals());

const API = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
  [`GET /api/styles/${STYLE_DETAIL.id}`]: STYLE_DETAIL,
  "GET /api/reglages": REGLAGES,
  "GET /api/lots": LOTS_VIDES,
};

/** L'adresse où l'app se trouve, telle que la barre du navigateur la montrerait. */
function Adresse() {
  const { pathname, search } = useLocation();
  return <output data-testid="adresse">{`${pathname}${search}`}</output>;
}

function rendreAvecAdresse(chemin: string) {
  return render(
    <RouterProvider
      router={routeurDeTest(
        chemin,
        <>
          <App />
          <Adresse />
        </>,
      )}
    />,
  );
}

describe("Les adresses des pages", () => {
  it("une seule table : chaque étape a le mot de son écran, et les paramètres suivent", () => {
    expect(MOTS_DES_ETAPES).toEqual({
      brief: "objets",
      references: "look",
      generation: "fabrication",
      revue: "validation",
      essai: "essai",
      jeu: "jeu",
    });
    expect(adresseProjet(12)).toBe("/projets/12");
    expect(adresseProjet(12, "revue")).toBe("/projets/12/validation");
    expect(adresseProjet(12, "generation", { objet: 3 })).toBe(
      "/projets/12/fabrication?objet=3",
    );
    expect(adresseProjet(12, "revue", { gardes: 1, objet: undefined })).toBe(
      "/projets/12/validation?gardes=1",
    );
    // Un identifiant de projet est un entier positif : le reste est une adresse mal tapée.
    expect(idDeProjet("12")).toBe(12);
    for (const mal of ["abc", "12abc", "0", "-3", "1.5", "", undefined])
      expect(idDeProjet(mal)).toBeNull();
  });

  it.each([
    ["/lots", "/projets"],
    ["/lots?groupe=termines", "/projets?groupe=termines"],
    ["/lots/3/brief", "/projets/3/objets"],
    ["/lots/3/references", "/projets/3/look"],
    ["/lots/3/generation?objet=7", "/projets/3/fabrication?objet=7"],
    ["/lots/3/revue?objet=12", "/projets/3/validation?objet=12"],
    ["/lots/3/revue?gardes=1", "/projets/3/validation?gardes=1"],
    ["/lots/3/essai", "/projets/3/essai"],
    ["/lots/3/jeu", "/projets/3/jeu"],
  ])(
    "l'ancienne adresse %s mène à la même page : %s",
    async (ancienne, nouvelle) => {
      mockApi(API);
      rendreAvecAdresse(ancienne);
      expect(await screen.findByTestId("adresse")).toHaveTextContent(nouvelle);
      expect(nouvelleAdresse(...decouper(ancienne))).toBe(nouvelle);
    },
  );

  it("l'ancienne adresse d'un projet l'ouvre à l'étape où il en est", async () => {
    // Le projet en est au Look (étape 2).
    const id = LOT_ENTETE_REFERENCES.id;
    expect(LOT_ENTETE_REFERENCES.etape_courante).toBe(2);
    mockApi({
      ...API,
      [`GET /api/lots/${id}`]: LOT_ENTETE_REFERENCES,
      [`GET /api/lots/${id}/references`]: REFERENCES,
    });
    rendreAvecAdresse(`/lots/${id}`);
    expect(
      await screen.findByRole("heading", { name: "Choisis un look par objet" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("adresse")).toHaveTextContent(
      `/projets/${id}/look`,
    );
  });

  it("une ancienne adresse qui ne menait à aucune page le dit", async () => {
    mockApi(API);
    rendreAvecAdresse("/lots/3/inconnue");
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Cette page n'existe pas",
      }),
    ).toBeInTheDocument();
    expect(nouvelleAdresse("/lots/3/inconnue")).toBeNull();
    expect(nouvelleAdresse("/lots/nouveau")).toBe("/");
  });
});

/** « /lots/3/revue?gardes=1 » → ["/lots/3/revue", "?gardes=1"]. */
function decouper(adresse: string): [string, string] {
  const i = adresse.indexOf("?");
  return i < 0 ? [adresse, ""] : [adresse.slice(0, i), adresse.slice(i)];
}

describe("Les pages qui n'existent pas", () => {
  it("un projet qui n'existe pas le dit une fois, avec « Voir mes projets », sans « Réessayer » ni aide d'étape", async () => {
    const { appels } = mockApi({
      ...API,
      "GET /api/lots/9999": reponseErreur(404, "Ce projet n'existe pas"),
    });
    rendreApp("/projets/9999/objets");
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Ce projet n'existe pas (ou a été supprimé)",
      }),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Ce projet n'existe pas/)).toHaveLength(1);
    expect(
      screen.getByRole("link", { name: "Voir mes projets" }),
    ).toHaveAttribute("href", "/projets");
    expect(
      screen.queryByRole("button", { name: "Réessayer" }),
    ).not.toBeInTheDocument();
    // Ni l'aide de l'étape, ni son écran : il n'a rien demandé à l'API.
    expect(
      screen.queryByText("Ici, tu choisis ce qui sera fabriqué."),
    ).not.toBeInTheDocument();
    expect(appels.some((a) => a.chemin.startsWith("/api/lots/9999/"))).toBe(
      false,
    );
  });

  it.each(["/projets/abc/validation", "/projets/12abc", "/projets/0/jeu"])(
    "une adresse de projet mal tapée (%s) le dit, sans rien demander à l'API",
    async (chemin) => {
      const { appels } = mockApi(API);
      rendreApp(chemin);
      expect(
        await screen.findByRole("heading", {
          level: 1,
          name: "Ce projet n'existe pas (ou a été supprimé)",
        }),
      ).toBeInTheDocument();
      expect(appels.some((a) => a.chemin.startsWith("/api/lots/"))).toBe(false);
    },
  );

  it("/projets/:id d'un projet qui n'existe plus le dit aussi", async () => {
    mockApi({
      ...API,
      "GET /api/lots/9999": reponseErreur(404, "Ce projet n'existe pas"),
    });
    rendreApp("/projets/9999");
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Ce projet n'existe pas (ou a été supprimé)",
      }),
    ).toBeInTheDocument();
  });

  it.each(["/nimporte/quoi", "/projets/3/inconnue"])(
    "une adresse inconnue (%s) dit « Cette page n'existe pas », avec Créer et Projets",
    async (chemin) => {
      mockApi(API);
      rendreAvecAdresse(chemin);
      expect(
        await screen.findByRole("heading", {
          level: 1,
          name: "Cette page n'existe pas",
        }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("link", { name: "Créer un projet" }),
      ).toHaveAttribute("href", "/");
      expect(
        screen.getByRole("link", { name: "Voir mes projets" }),
      ).toHaveAttribute("href", "/projets");
      // L'adresse reste celle tapée : rien ne s'ouvre à sa place sans le dire.
      expect(screen.getByTestId("adresse")).toHaveTextContent(chemin);
      await waitFor(() =>
        expect(document.title).toBe("Cette page n'existe pas — Atelier 3D"),
      );
    },
  );
});

describe("Le titre de l'onglet", () => {
  it.each([
    ["/", "Créer — Atelier 3D"],
    ["/projets", "Projets — Atelier 3D"],
    ["/styles", "Styles — Atelier 3D"],
    ["/reglages", "Réglages — Atelier 3D"],
  ])("%s : « %s »", async (chemin, titre) => {
    mockApi(API);
    rendreApp(chemin);
    await screen.findAllByRole("heading", { level: 1 });
    // L'onglet prend son titre juste après l'affichage de la page.
    await waitFor(() => expect(document.title).toBe(titre));
  });

  it("une page de projet dit l'étape et le projet : « Validation · <projet> — Atelier 3D »", async () => {
    const id = LOT_ENTETE_VALIDATION.id;
    mockApi({
      ...API,
      [`GET /api/lots/${id}`]: LOT_ENTETE_VALIDATION,
      [`GET /api/lots/${id}/validation`]: VALIDATION,
    });
    rendreApp(`/projets/${id}/validation`);
    await screen.findByRole("heading", {
      level: 1,
      name: LOT_ENTETE_VALIDATION.nom,
    });
    await waitFor(() =>
      expect(document.title).toBe(
        `Validation · ${LOT_ENTETE_VALIDATION.nom} — Atelier 3D`,
      ),
    );
  });
});
