import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { Etapes } from "./Etapes";
import { LIBELLES_ETAPES } from "./libellesEtapes";

const ETAPES = LIBELLES_ETAPES.map((libelle) => ({
  cle: libelle.toLowerCase(),
  libelle,
}));

function rendre(courante: number, etapes = ETAPES) {
  return render(
    <MemoryRouter>
      <Etapes etapes={etapes} courante={courante} />
    </MemoryRouter>,
  );
}

describe("Etapes", () => {
  it("affiche les six étapes dans l'ordre de la maquette", () => {
    rendre(0);
    const liste = within(
      screen.getByRole("list", { name: "Étapes du projet" }),
    );
    expect(liste.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "1Objets",
      "2Look",
      "3Fabrication",
      "4Validation",
      "5Essai",
      "6Jeu",
    ]);
  });

  it("marque l'étape en cours, coche les précédentes et laisse les suivantes à venir", () => {
    rendre(3);
    const items = screen.getAllByRole("listitem");
    expect(items[3]).toHaveAttribute("aria-current", "step");
    expect(items.filter((li) => li.hasAttribute("aria-current"))).toHaveLength(
      1,
    );
    expect(items[0]).toHaveTextContent("✓Objets (terminée)");
    expect(items[2]).toHaveTextContent("✓Fabrication (terminée)");
    expect(items[4]).toHaveTextContent("5Essai");
    expect(items[4]).not.toHaveTextContent("terminée");
  });

  it("affiche le détail de l'étape (« 2 à valider ») ; une étape à venir s'affiche verrouillée", () => {
    const etapes = ETAPES.map((e) => ({
      ...e,
      lien: `/projets/1/${e.cle}`,
      detail: e.cle === "validation" ? "2 à valider" : undefined,
    }));
    rendre(3, etapes);
    expect(screen.getByText("2 à valider")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Objets/ })).toHaveAttribute(
      "href",
      "/projets/1/objets",
    );
    expect(screen.getByRole("link", { name: /Validation/ })).toHaveAttribute(
      "href",
      "/projets/1/validation",
    );
    expect(screen.getByRole("link", { name: /Essai/ })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(screen.getByRole("link", { name: /Jeu/ })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });

  it("suit l'avancement du projet : on regarde l'étape 2 alors que le projet en est à la 4", () => {
    const etapes = ETAPES.map((e, i) => ({
      ...e,
      lien: `/projets/1/${e.cle}`,
      faite: i < 3,
      atteinte: i <= 3,
    }));
    rendre(1, etapes);
    const items = screen.getAllByRole("listitem");
    expect(items[1]).toHaveAttribute("aria-current", "step");
    expect(items[0]).toHaveTextContent("terminée");
    expect(items[2]).toHaveTextContent("terminée");
    // L'étape 4 est atteinte : on peut l'ouvrir. Les étapes 5 et 6 sont verrouillées et le disent.
    expect(screen.getByRole("link", { name: /Validation/ })).toHaveAttribute(
      "href",
      "/projets/1/validation",
    );
    expect(screen.getByRole("link", { name: /Essai/ })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(screen.getByRole("link", { name: /Jeu/ })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });

  it("une étape passée rouverte : l'étape regardée garde aria-current, celle du projet est mise en avant, dite « en cours », et « Aller à l'étape en cours » y mène", () => {
    const etapes = ETAPES.map((e, i) => ({
      ...e,
      lien: `/projets/1/${e.cle}`,
      faite: i < 2,
      atteinte: i <= 2,
    }));
    render(
      <MemoryRouter>
        <Etapes etapes={etapes} courante={0} enCours={2} />
      </MemoryRouter>,
    );
    const items = screen.getAllByRole("listitem");
    // L'étape regardée : Objets, une étape passée.
    expect(items[0]).toHaveAttribute("aria-current", "step");
    expect(items.filter((li) => li.hasAttribute("aria-current"))).toHaveLength(
      1,
    );
    // L'étape où en est le projet : Fabrication, dite en toutes lettres, pas seulement par sa couleur.
    expect(items[2]).toHaveClass("etapes__etape--en-cours");
    expect(items[2]).toHaveTextContent("3Fabricationen cours");
    expect(within(items[2]!).getByText("en cours")).toBeVisible();
    expect(items[1]).toHaveTextContent("✓Look (terminée)");
    expect(items[3]).not.toHaveTextContent("en cours");
    // Le geste pour y revenir, avec l'étape nommée à côté.
    const aller = screen.getByRole("link", {
      name: "Aller à l'étape en cours",
    });
    expect(aller).toHaveAttribute("href", "/projets/1/fabrication");
    expect(
      screen.getByText("Le projet en est à l'étape 3, Fabrication."),
    ).toBeInTheDocument();
  });

  it("on regarde l'étape où en est le projet, ou le projet est terminé : pas de « Aller à l'étape en cours »", () => {
    const etapes = ETAPES.map((e) => ({ ...e, lien: `/projets/1/${e.cle}` }));
    const { unmount } = render(
      <MemoryRouter>
        <Etapes etapes={etapes} courante={2} enCours={2} />
      </MemoryRouter>,
    );
    expect(
      screen.queryByRole("link", { name: "Aller à l'étape en cours" }),
    ).not.toBeInTheDocument();
    const items = screen.getAllByRole("listitem");
    expect(items[2]).toHaveAttribute("aria-current", "step");
    expect(items[2]).toHaveTextContent("3Fabrication (en cours)");
    expect(document.querySelector(".etapes__etape--en-cours")).toBeNull();
    unmount();
    // Un projet terminé n'a plus d'étape en cours : on regarde ses étapes sans rien à rejoindre.
    render(
      <MemoryRouter>
        <Etapes etapes={etapes} courante={1} />
      </MemoryRouter>,
    );
    expect(
      screen.queryByRole("link", { name: "Aller à l'étape en cours" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("en cours")).not.toBeInTheDocument();
  });
});
