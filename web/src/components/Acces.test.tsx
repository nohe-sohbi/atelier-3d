import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import {
  ACCES_ACCEPTE,
  ACCES_EN_ATTENTE,
  ACCES_ORDINATEUR,
  ACCES_REFUSE,
  REFUS_EN_ATTENTE,
  mockApi,
} from "../test/api-mock";
import { Acces, RELECTURE_ACCES_MS } from "./Acces";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function rendre() {
  return render(
    <Acces>
      <p>L'app</p>
    </Acces>,
  );
}

describe("Ouverte au réseau, l'app attend l'accord de l'ordinateur", () => {
  it("sur l'ordinateur, l'app s'ouvre aussitôt", async () => {
    mockApi({ "GET /api/appareils/moi": ACCES_ORDINATEUR });
    rendre();
    expect(await screen.findByText("L'app")).toBeInTheDocument();
    expect(
      screen.queryByText("En attente de ton accord sur l'ordinateur"),
    ).not.toBeInTheDocument();
  });

  it("un appareil en attente voit la page d'attente, en grand, puis l'app une fois accepté", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let accepte = false;
    const { appels } = mockApi({
      "GET /api/appareils/moi": () =>
        accepte ? ACCES_ACCEPTE : ACCES_EN_ATTENTE,
    });
    rendre();
    const titre = await screen.findByRole("heading", {
      level: 1,
      name: "En attente de ton accord sur l'ordinateur",
    });
    expect(titre.closest('[role="status"]')).toHaveTextContent(
      "Cet appareil : 192.168.1.42",
    );
    expect(screen.getByText(ACCES_EN_ATTENTE.aide!)).toBeInTheDocument();
    expect(screen.queryByText("L'app")).not.toBeInTheDocument();

    // L'ordinateur l'accepte : la page d'attente le lit à sa relecture suivante, et l'app s'ouvre.
    accepte = true;
    await act(() => vi.advanceTimersByTimeAsync(RELECTURE_ACCES_MS));
    expect(await screen.findByText("L'app")).toBeInTheDocument();
    expect(
      appels.filter((a) => a.chemin === "/api/appareils/moi").length,
    ).toBeGreaterThanOrEqual(2);
  });

  it("un appareil retiré en route revient à la page d'attente dès le premier refus de l'API", async () => {
    let retire = false;
    mockApi({
      "GET /api/appareils/moi": () =>
        retire ? ACCES_EN_ATTENTE : ACCES_ACCEPTE,
      "GET /api/lots": () =>
        new Response(JSON.stringify(REFUS_EN_ATTENTE), {
          status: 403,
          headers: { "Content-Type": "application/json" },
        }),
    });
    rendre();
    expect(await screen.findByText("L'app")).toBeInTheDocument();
    retire = true;
    await expect(api("/lots")).rejects.toThrow(
      "En attente de ton accord sur l'ordinateur",
    );
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "En attente de ton accord sur l'ordinateur",
      }),
    ).toBeInTheDocument();
    expect(screen.queryByText("L'app")).not.toBeInTheDocument();
  });

  it("un appareil refusé reste dehors, sans relire", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { appels } = mockApi({ "GET /api/appareils/moi": ACCES_REFUSE });
    rendre();
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "L'ordinateur a refusé l'accès à cet appareil",
      }),
    ).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(RELECTURE_ACCES_MS * 3));
    expect(
      appels.filter((a) => a.chemin === "/api/appareils/moi"),
    ).toHaveLength(1);
    expect(screen.queryByText("L'app")).not.toBeInTheDocument();
  });

  it("une API qui ne répond pas ne bloque rien : l'app s'ouvre et le dit elle-même", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    rendre();
    expect(await screen.findByText("L'app")).toBeInTheDocument();
  });
});
