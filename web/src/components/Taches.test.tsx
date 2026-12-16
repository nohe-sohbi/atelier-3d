import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EtatWorker, TacheVue } from "../api/types";
import { TACHES_RECENTES, WORKER_ARRETE, mockApi } from "../test/api-mock";
import { EtatDuWorker, ListeTaches } from "./Taches";

afterEach(() => vi.unstubAllGlobals());

function monter(worker: EtatWorker) {
  return render(
    <MemoryRouter>
      <EtatDuWorker worker={worker} onChangement={() => undefined} />
    </MemoryRouter>,
  );
}

describe("L'état du travail de fond", () => {
  it("des travaux attendent et rien ne les prend : « L'app ne fabrique plus », avec « Relancer »", () => {
    monter(WORKER_ARRETE);
    expect(screen.getByText("L'app ne fabrique plus")).toHaveAttribute(
      "role",
      "alert",
    );
    expect(
      screen.getByRole("button", { name: "Relancer la fabrication" }),
    ).toHaveTextContent("Relancer");
    expect(screen.queryByText(/L.app fabrique ·/)).not.toBeInTheDocument();
  });

  it("arrêté sans rien en attente : l'écran n'a rien à dire, ni commande à taper", () => {
    const { container } = monter({
      ...WORKER_ARRETE,
      en_attente: 0,
      texte: null,
      actions: [],
    });
    expect(container).toBeEmptyDOMElement();
  });

  it("prête, sans rien en cours ni en attente : « Rien ne se fabrique en ce moment », sans « 0 en cours · 0 en attente »", () => {
    monter({
      ...WORKER_ARRETE,
      actif: true,
      arrete_le: null,
      en_cours: 0,
      en_attente: 0,
      texte: null,
      actions: [],
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      /^Rien ne se fabrique en ce moment$/,
    );
    expect(screen.queryByText(/L.app fabrique ·/)).not.toBeInTheDocument();
  });

  it("elle fabrique : ce qui tourne et ce qui attend", () => {
    monter({
      ...WORKER_ARRETE,
      actif: true,
      arrete_le: null,
      en_cours: 1,
      texte: null,
      actions: [],
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      `L'app fabrique · 1 en cours · ${WORKER_ARRETE.en_attente} en attente`,
    );
    expect(
      screen.queryByText("L'app ne fabrique plus"),
    ).not.toBeInTheDocument();
  });
});

describe("La liste des travaux", () => {
  it("un travail qui attend le plafond Meshy le dit", () => {
    const libre = TACHES_RECENTES.taches.find(
      (t) => t.relancer && !t.relancer.corps,
    )!;
    const texte = "Plafond Meshy atteint : 50 crédits ce mois · Réglages";
    const attend: TacheVue = {
      ...libre,
      id: 9003,
      etat: "en_attente",
      erreur: null,
      relancer: null,
      peut_relancer: false,
      attend_plafond: texte,
    };
    render(
      <MemoryRouter>
        <ListeTaches
          taches={[attend]}
          onChangement={() => undefined}
          vide="Aucun travail"
        />
      </MemoryRouter>,
    );
    expect(screen.getByText(texte)).toBeInTheDocument();
  });

  it("« Relancer » qui dépasserait le plafond Meshy le dit et ne se clique pas", () => {
    const libre = TACHES_RECENTES.taches.find(
      (t) => t.relancer && !t.relancer.corps,
    )!;
    const texte = "Relancer · 3 crédits · dépasse ton plafond Meshy de 2";
    const payante: TacheVue = {
      ...libre,
      id: 9002,
      libelle: "Images du look (Meshy)",
      relancer: { texte, corps: { prix: 3 }, desactive: true },
    };
    render(
      <MemoryRouter>
        <ListeTaches
          taches={[payante]}
          onChangement={() => undefined}
          vide="Aucun travail"
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole("button", { name: texte })).toBeDisabled();
  });

  it("« Relancer » dit son prix quand il commande à Meshy ou à Claude, et son clic le porte ; sinon « Relancer » tout court", async () => {
    // Le travail qui échoue exprès ne commande rien : l'API le dit « Relancer », sans prix à porter.
    const libre = TACHES_RECENTES.taches.find(
      (t) => t.relancer && !t.relancer.corps,
    )!;
    expect(libre.relancer).toEqual({ texte: "Relancer" });
    const payante: TacheVue = {
      ...libre,
      id: 9001,
      libelle: "Images du look (Meshy)",
      relancer: { texte: "Relancer · 3 crédits", corps: { prix: 3 } },
    };
    const { appels } = mockApi({
      [`POST /api/taches/${payante.id}/relancer`]: {},
      [`POST /api/taches/${libre.id}/relancer`]: {},
    });
    const u = userEvent.setup();
    render(
      <MemoryRouter>
        <ListeTaches
          taches={[payante, libre]}
          onChangement={() => undefined}
          vide="Aucun travail"
        />
      </MemoryRouter>,
    );
    await u.click(screen.getByRole("button", { name: "Relancer · 3 crédits" }));
    await waitFor(() =>
      expect(
        appels.find((a) => a.chemin === `/api/taches/${payante.id}/relancer`)
          ?.corps,
      ).toEqual({ prix: 3 }),
    );
    await u.click(screen.getByRole("button", { name: "Relancer" }));
    await waitFor(() =>
      expect(
        appels.some((a) => a.chemin === `/api/taches/${libre.id}/relancer`),
      ).toBe(true),
    );
    expect(
      appels.find((a) => a.chemin === `/api/taches/${libre.id}/relancer`)
        ?.corps,
    ).toBeUndefined();
  });
});
