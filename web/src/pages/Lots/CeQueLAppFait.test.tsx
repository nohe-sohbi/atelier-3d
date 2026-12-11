import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Generation } from "../../api/types";
import {
  GENERATION,
  LOT_ENTETE_EN_ATTENTE,
  LOT_ENTETE_PROPOSE,
  MENU_VIDE,
  NOTIFICATIONS_VIDES,
  OBJETS_EN_ATTENTE,
  STYLES,
  TACHE_TERMINEE,
  mockApi,
} from "../../test/api-mock";
import { rendreApp } from "../../test/rendre";
import { depuisQuand } from "./commun";

afterEach(() => vi.unstubAllGlobals());

const BASE = {
  "GET /api/menu": MENU_VIDE,
  "GET /api/notifications": NOTIFICATIONS_VIDES,
  "GET /api/styles": STYLES,
};

describe("Objets · en attendant Claude", () => {
  it("l'étape dit seulement « Claude écrit ta liste… », et le projet porte le début de la demande", async () => {
    const lid = LOT_ENTETE_EN_ATTENTE.id;
    const tache = OBJETS_EN_ATTENTE.proposition!;
    expect(tache.texte).toBe("Claude écrit ta liste…");
    mockApi({
      ...BASE,
      [`GET /api/lots/${lid}`]: LOT_ENTETE_EN_ATTENTE,
      [`GET /api/lots/${lid}/objets`]: OBJETS_EN_ATTENTE,
      [`GET /api/taches/${tache.id}`]: {
        ...TACHE_TERMINEE,
        id: tache.id,
        etat: "en_attente",
      },
    });
    rendreApp(`/lots/${lid}/brief`);
    expect(await screen.findByText("Claude écrit ta liste…")).toHaveAttribute(
      "role",
      "status",
    );
    // Le projet n'a pas encore de nom : il porte le début de la demande, pas « Projet sans nom ».
    expect(LOT_ENTETE_EN_ATTENTE.nom).toMatch(/^Un besoin de test.*…$/);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      LOT_ENTETE_EN_ATTENTE.nom,
    );
    // Rien d'autre ne parle d'une liste qui n'existe pas encore, ni d'une commande à taper.
    const page = document.body.textContent ?? "";
    expect(page).not.toMatch(
      /Projet sans nom|Aucune liste pour l'instant|(?<!\d)0 objet/,
    );
    expect(page).not.toMatch(/python dev\.py|worker/i);
    expect(
      screen.queryByRole("heading", { name: "Liste proposée" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Proposer la liste" }),
    ).toBeDisabled();
  });
});

describe("Fabrication · où en est chaque objet, et depuis quand", () => {
  it("« à l'instant » sous une minute, puis « depuis 3 min », « depuis 2 h »", () => {
    const maintenant = new Date("2026-12-11T10:00:00Z");
    const ilYA = (s: number) =>
      new Date(maintenant.getTime() - s * 1000).toISOString();
    expect(depuisQuand(ilYA(0), maintenant)).toBe("à l'instant");
    expect(depuisQuand(ilYA(59), maintenant)).toBe("à l'instant");
    expect(depuisQuand(ilYA(60), maintenant)).toBe("depuis 1 min");
    expect(depuisQuand(ilYA(3 * 60 + 40), maintenant)).toBe("depuis 3 min");
    expect(depuisQuand(ilYA(59 * 60 + 59), maintenant)).toBe("depuis 59 min");
    expect(depuisQuand(ilYA(2 * 3600 + 60), maintenant)).toBe("depuis 2 h");
    // Une horloge en avance sur le serveur de quelques secondes ne dit pas un temps négatif.
    expect(depuisQuand(ilYA(-5), maintenant)).toBe("à l'instant");
    expect(depuisQuand("pas une heure", maintenant)).toBe("");
  });

  it("la carte dit l'étape seule, puis depuis quand ; un objet prêt ne dit pas « depuis »", async () => {
    const lid = GENERATION.lot_id;
    const [a, b, ...reste] = GENERATION.objets;
    const ilYA = (s: number) => new Date(Date.now() - s * 1000).toISOString();
    const g: Generation = {
      ...GENERATION,
      objets: [
        { ...a!, statut: "Import", depuis: ilYA(3 * 60 + 20) },
        { ...b!, statut: "Contrôles", depuis: ilYA(4) },
        ...reste.map((o) => ({
          ...o,
          statut: "Prêt à valider",
          ton: "good" as const,
          depuis: null,
        })),
      ],
    };
    mockApi({
      ...BASE,
      [`GET /api/lots/${lid}`]: { ...LOT_ENTETE_PROPOSE, id: lid },
      [`GET /api/lots/${lid}/generation`]: g,
    });
    rendreApp(`/lots/${lid}/generation`);
    const objets = within(
      await screen.findByRole("list", { name: "Objets du projet" }),
    );
    expect(objets.getByText("Import · depuis 3 min")).toBeInTheDocument();
    expect(objets.getByText("Contrôles · à l'instant")).toBeInTheDocument();
    for (const texte of objets
      .queryAllByText(/Prêt à valider/)
      .map((e) => e.textContent))
      expect(texte).toBe("Prêt à valider");
    expect(objets.queryByText(/(Import|Contrôles) en cours/)).toBeNull();
  });
});
