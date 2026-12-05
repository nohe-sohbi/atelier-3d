import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { disposer, ECART_M, niveauLePlusFin } from "./sceneEssai";

describe("disposer : le rang de la scène d'essai", () => {
  it("place les objets de gauche à droite, séparés de l'écart, sans chevauchement, le rang centré", () => {
    // Une caisse centrée, une épée dont l'origine est à la poignée (boîte décalée), le personnage.
    const etendues = [
      { min: -0.3, max: 0.3 },
      { min: -0.05, max: 0.6 },
      { min: -0.32, max: 0.32 },
    ];
    const x = disposer(etendues);
    const boites = etendues.map((e, i) => ({
      gauche: x[i]! + e.min,
      droite: x[i]! + e.max,
    }));
    for (let i = 1; i < boites.length; i++)
      expect(boites[i]!.gauche - boites[i - 1]!.droite).toBeCloseTo(ECART_M);
    expect(boites[0]!.gauche + boites.at(-1)!.droite).toBeCloseTo(0);
  });

  it("un seul élément est centré sur 0", () => {
    expect(disposer([{ min: -0.32, max: 0.32 }])[0]).toBeCloseTo(0);
  });
});

describe("niveauLePlusFin : ce que la scène montre d'un fichier", () => {
  const maillage = (nom: string) => {
    const m = new THREE.Mesh(
      new THREE.BoxGeometry(),
      new THREE.MeshBasicMaterial(),
    );
    m.name = nom;
    return m;
  };

  it("le niveau le plus fin seulement : les autres niveaux et la collision sont cachés", () => {
    const racine = new THREE.Group();
    const noms = [
      "ROM_PROP_Caisse_A_LOD0",
      "ROM_PROP_Caisse_A_LOD1",
      "ROM_PROP_Caisse_A_LOD2",
      "ROM_PROP_Caisse_A_COL",
    ];
    for (const nom of noms) racine.add(maillage(nom));
    const montres = niveauLePlusFin(racine);
    expect(montres.map((n) => n.name)).toEqual(["ROM_PROP_Caisse_A_LOD0"]);
    const visibles = racine.children
      .filter((n) => n.visible)
      .map((n) => n.name);
    expect(visibles).toEqual(["ROM_PROP_Caisse_A_LOD0"]);
  });

  it("un fichier sans niveaux est montré entier, sa collision cachée", () => {
    const racine = new THREE.Group();
    racine.add(maillage("Caisse"), maillage("Caisse_COL"));
    expect(niveauLePlusFin(racine)).toEqual([racine]);
    expect(racine.children.map((n) => n.visible)).toEqual([true, false]);
  });
});
