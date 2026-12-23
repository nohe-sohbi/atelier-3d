import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { ChampNombre, ChampTexte } from "./Champ";
import {
  INDIQUE_UN_NOMBRE,
  allerAuPremierChampEnErreur,
  lireNombre,
} from "./champs";

/** Un écran minimal : un champ de nombre, et « Enregistrer » qui refuse un nombre vide sous le champ. */
function Formulaire({
  depart,
  onEnvoi,
}: {
  depart: number;
  onEnvoi: (n: number) => void;
}) {
  const [valeur, setValeur] = useState<number | null>(depart);
  const [erreur, setErreur] = useState<string | null>(null);
  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (valeur === null) {
          setErreur(INDIQUE_UN_NOMBRE);
          return;
        }
        onEnvoi(valeur);
      }}
    >
      <label htmlFor="credits">Crédits mensuels</label>
      <ChampNombre
        id="credits"
        valeur={valeur}
        erreur={erreur}
        onChange={(v) => {
          setValeur(v);
          setErreur(null);
        }}
      />
      <button type="submit">Enregistrer</button>
    </form>
  );
}

describe("Le champ de nombre", () => {
  it("vidé, il reste vide et l'enregistrement est refusé sous lui ; « 500 » reste « 500 », jamais « 0500 »", async () => {
    const envoi = vi.fn();
    const utilisateur = userEvent.setup();
    render(<Formulaire depart={1000} onEnvoi={envoi} />);
    const champ = screen.getByLabelText("Crédits mensuels");
    expect(champ).toHaveValue("1000");

    await utilisateur.clear(champ);
    expect(champ).toHaveValue("");
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    expect(envoi).not.toHaveBeenCalled();
    const refus = screen.getByText(INDIQUE_UN_NOMBRE);
    expect(champ).toHaveAttribute("aria-invalid", "true");
    expect(champ.getAttribute("aria-describedby")).toBe(refus.id);
    // Le champ reste vide : rien ne le remplit d'un 0.
    expect(champ).toHaveValue("");

    await utilisateur.type(champ, "500");
    expect(champ).toHaveValue("500");
    expect(screen.queryByText(INDIQUE_UN_NOMBRE)).not.toBeInTheDocument();
    await utilisateur.click(
      screen.getByRole("button", { name: "Enregistrer" }),
    );
    expect(envoi).toHaveBeenCalledWith(500);
  });

  it("lit « 1,5 » comme « 1.5 », un entier seulement quand il en faut un, et rien d'un texte", () => {
    expect(lireNombre("1,5")).toBe(1.5);
    expect(lireNombre("1 000")).toBe(1000);
    expect(lireNombre("1,5", true)).toBeNull();
    expect(lireNombre("")).toBeNull();
    expect(lireNombre("abc")).toBeNull();
    expect(lireNombre("0500", true)).toBe(500);
  });
});

describe("Le champ de texte", () => {
  it("s'arrête à sa limite et compte les caractères, accents compris ; un refus se lit sous lui", async () => {
    function Nom() {
      const [nom, setNom] = useState("");
      return (
        <>
          <label htmlFor="nom">Nom</label>
          <ChampTexte
            id="nom"
            valeur={nom}
            onChange={setNom}
            max={120}
            compteur
            erreur={nom === "Port" ? "Ce nom est déjà pris" : null}
          />
        </>
      );
    }
    const utilisateur = userEvent.setup();
    render(<Nom />);
    const champ = screen.getByLabelText("Nom");
    expect(champ).toHaveAttribute("maxlength", "120");
    await utilisateur.type(champ, "Pêche");
    expect(screen.getByText("5/120")).toBeInTheDocument();
    await utilisateur.clear(champ);
    await utilisateur.type(champ, "Port");
    const refus = screen.getByText("Ce nom est déjà pris");
    expect(champ).toHaveAttribute("aria-invalid", "true");
    expect(champ.getAttribute("aria-describedby")).toContain(refus.id);
  });

  it("après un refus, la page descend jusqu'au premier champ en erreur, qui reçoit le focus", () => {
    render(
      <form>
        <input aria-label="Bon" />
        <input aria-label="Refusé" aria-invalid="true" />
        <input aria-label="Refusé aussi" aria-invalid="true" />
      </form>,
    );
    const premier = screen.getByLabelText("Refusé");
    const defiler = vi.fn();
    premier.scrollIntoView = defiler;
    expect(allerAuPremierChampEnErreur()).toBe(true);
    expect(defiler).toHaveBeenCalled();
    expect(premier).toHaveFocus();
  });
});
