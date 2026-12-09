import * as THREE from "three";
import { describe, expect, it } from "vitest";
import {
  ECART_M,
  niveauLePlusFin,
  PERSONNAGE_DEMI_M,
  placePersonnage,
  versThree,
} from "./sceneEssai";

describe("versThree : la place donnée par l'API, dans la scène", () => {
  it("Z en haut et face avant -Y dans l'app ; Y en haut et face avant +Z dans three.js", () => {
    // 1 m à droite, 2 m vers l'arrière, 3 m de haut.
    expect(versThree({ x: 1, y: 2, z: 3 })).toEqual([1, 3, -2]);
    // Le rang de l'API (y = z = 0) reste sur l'axe X, au sol.
    const [x, y, z] = versThree({ x: 0.785, y: 0, z: 0 });
    expect([x, y, Math.abs(z)]).toEqual([0.785, 0, 0]);
  });
});

describe("placePersonnage : le personnage au bout du rang", () => {
  it("se tient après le bord droit de l'objet qui va le plus loin, à l'écart du rang", () => {
    // Deux objets à leur place : le premier va jusqu'à 0,53 m, le second jusqu'à 1,23 m.
    const x = placePersonnage([0.53, 1.23]);
    expect(x - PERSONNAGE_DEMI_M - 1.23).toBeCloseTo(ECART_M);
  });

  it("un objet plus large que prévu repousse le personnage, sans jamais le faire chevaucher", () => {
    expect(placePersonnage([2.4, 0.9])).toBeCloseTo(
      2.4 + ECART_M + PERSONNAGE_DEMI_M,
    );
  });

  it("sans objet montré, il est au centre", () => {
    expect(placePersonnage([])).toBe(0);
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
