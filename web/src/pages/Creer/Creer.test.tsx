import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  LOTS_A_TOI,
  LOTS_VIDES,
  LOT_CREE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJETS_VIDES,
  STYLES,
  mockApi,
  reponseErreur,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";

const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
  "GET /api/lots": LOTS_VIDES,
};

afterEach(() => vi.unstubAllGlobals());

describe("Créer", () => {
  it("propose le formulaire : une phrase, un style prêt déjà choisi, et un bouton qui attend la phrase", async () => {
    mockApi(BASE);
    rendreApp("/");
    expect(
      screen.getByRole("heading", { level: 1, name: "Que veux-tu créer ?" }),
    ).toBeInTheDocument();
    const styles = within(
      await screen.findByRole("radiogroup", { name: "Style" }),
    );
    const prets = STYLES.styles.filter((s) => s.etat === "valide");
    expect(styles.getAllByRole("radio")).toHaveLength(prets.length);
    expect(
      styles.getByRole("radio", { name: new RegExp(prets[0]!.nom) }),
    ).toBeChecked();
    expect(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    ).toBeDisabled();
  });

  it("crée le projet avec la phrase et le style, demande la liste d'objets, puis ouvre l'écran Objets", async () => {
    const { appels } = mockApi({
      ...BASE,
      "POST /api/lots": LOT_CREE,
      [`POST /api/lots/${LOT_CREE.id}/proposition`]: { tache_id: 7 },
      [`GET /api/lots/${LOT_CREE.id}`]: LOT_CREE,
      [`GET /api/lots/${LOT_CREE.id}/objets`]: OBJETS_VIDES,
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.type(
      screen.getByLabelText("Ta demande"),
      "  Des tonneaux et des caisses  ",
    );
    await utilisateur.click(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    );

    expect(
      await screen.findByRole("heading", { level: 2, name: "Ta demande" }),
    ).toBeInTheDocument();
    const creation = appels.find(
      (a) => a.methode === "POST" && a.chemin === "/api/lots",
    );
    expect(creation?.corps).toEqual({
      besoin: "Des tonneaux et des caisses",
      style_id: STYLES.styles.find((s) => s.etat === "valide")!.id,
    });
    expect(
      appels.filter(
        (a) =>
          a.methode === "POST" &&
          a.chemin === `/api/lots/${LOT_CREE.id}/proposition`,
      ),
    ).toHaveLength(1);
  });

  it("dit l'erreur du serveur et reste sur le formulaire", async () => {
    mockApi({
      ...BASE,
      "POST /api/lots": () => reponseErreur(500, "Disque plein"),
    });
    const utilisateur = userEvent.setup();
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    await utilisateur.type(screen.getByLabelText("Ta demande"), "Une lanterne");
    await utilisateur.click(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    );
    expect(await screen.findByText(/Disque plein/)).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 1, name: "Que veux-tu créer ?" }),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /Proposer les objets/ }),
      ).toBeEnabled(),
    );
  });

  it("sans style prêt : l'écran le dit et renvoie vers Styles, sans rien inventer", async () => {
    mockApi({
      ...BASE,
      "GET /api/styles": {
        ...STYLES,
        styles: STYLES.styles.map((s) => ({
          ...s,
          etat: "brouillon" as const,
        })),
      },
    });
    rendreApp("/");
    expect(await screen.findByText(/Aucun style prêt/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Crée ou valide un style/ }),
    ).toHaveAttribute("href", "/styles");
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Proposer les objets/ }),
    ).toBeDisabled();
  });

  it("met « À toi de jouer » avant le formulaire : les premiers projets qui attendent un geste, ceux que dit l'API", async () => {
    const { appels } = mockApi({ ...BASE, "GET /api/lots": LOTS_A_TOI });
    rendreApp("/");
    const section = within(
      await screen.findByRole("region", { name: "À toi de jouer" }),
    );
    // Le même groupe que la pastille « Projets » du menu : rien n'est recompté ici.
    expect(
      appels
        .filter((a) => a.chemin.startsWith("/api/lots"))
        .map((a) => a.chemin),
    ).toEqual(["/api/lots?groupe=a_toi"]);
    expect(LOTS_A_TOI.lots.length).toBeGreaterThan(3);
    expect(LOTS_A_TOI.lots.every((l) => l.a_toi)).toBe(true);
    const montres = LOTS_A_TOI.lots.slice(0, 3);
    const liens = section.getAllByRole("link");
    expect(liens).toHaveLength(montres.length);
    montres.forEach((l, i) => {
      expect(liens[i]).toHaveAttribute("href", l.lien);
      expect(liens[i]).toHaveTextContent(l.statut);
    });
    // Un projet dont un objet est en échec attend un geste : il y est, et mène à sa Fabrication.
    const echec = montres.find((l) => l.ton === "echec")!;
    expect(echec.statut).toBe("1 objet en échec");
    expect(
      section.getByRole("link", { name: new RegExp(echec.statut) }),
    ).toHaveAttribute("href", `/lots/${echec.id}/generation`);
    const titres = screen.getAllByRole("heading").map((h) => h.textContent);
    expect(titres.indexOf("À toi de jouer")).toBeLessThan(
      titres.indexOf("Que veux-tu créer ?"),
    );
  });

  it("aucun projet n'attend : pas de « À toi de jouer »", async () => {
    mockApi(BASE);
    rendreApp("/");
    await screen.findByRole("radiogroup", { name: "Style" });
    expect(
      screen.queryByRole("heading", { name: "À toi de jouer" }),
    ).not.toBeInTheDocument();
  });
});
