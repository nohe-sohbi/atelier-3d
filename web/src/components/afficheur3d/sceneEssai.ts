/*
 * Scène d'essai (étape Essai) : les objets gardés d'un projet ensemble, sur un sol dallé, à côté d'un personnage de
 * 1,75 m ; vue d'ensemble ou vue du joueur, trois lumières (jour, soir, intérieur). Portée de la scène de la maquette
 * (docs/maquette/visionneuse.js). Un fichier .glb de l'app contient les niveaux de détail et la collision : seul le
 * niveau le plus fin est montré, jamais la collision. Chaque objet est à la place que l'API lui donne (`position`,
 * celle où le verdict mesure ce qui flotte et ce qui se chevauche), et posé là où son fichier le met : un objet qui
 * flotte flotte aussi ici, deux objets qui se chevauchent se chevauchent aussi ici.
 */
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { chargerGlb, construirePersonnage, RE_COL, RE_LOD } from "./afficheur";

export type VueEssai = "ensemble" | "joueur";
export type LumiereEssai = "jour" | "soir" | "interieur";

export interface ObjetScene {
  id: number;
  nom: string;
  /** Adresse du fichier .glb de l'objet. */
  url: string;
  /** Sa place, calculée par l'API : son point d'ancrage en mètres, repère de l'app (Z en haut, face avant -Y). */
  position: { x: number; y: number; z: number };
}

export interface SceneEssai {
  /** Charge les objets ; renvoie les ids de ceux dont le fichier n'a pas pu être lu (les autres sont montrés). */
  charger(objets: ObjetScene[]): Promise<number[]>;
  vue(nom: VueEssai): void;
  lumiere(nom: LumiereEssai): void;
  /** Tourne la scène autour de son centre, de tant de degrés (positif : vers la gauche), comme le doigt qui glisse. */
  tournerDe(degres: number): void;
  selectionner(id: number | null): void;
  /** Appelé quand on touche un objet (ou le vide : null). */
  surSelection: ((o: { id: number; nom: string } | null) => void) | null;
  detruire(): void;
}

/** Espace entre le dernier objet et le personnage, en mètres (le même qu'entre deux objets, dans l'API). */
export const ECART_M = 0.4;
/** Hauteur des yeux du personnage de 1,75 m : la vue du joueur. */
export const YEUX_M = 1.65;
/** Demi-largeur occupée par le personnage. */
export const PERSONNAGE_DEMI_M = 0.32;

/** Une place du repère de l'app (Z en haut, face avant -Y) dans celui de three.js et du glTF (Y en haut, face avant
 *  +Z). */
export function versThree(p: {
  x: number;
  y: number;
  z: number;
}): [number, number, number] {
  return [p.x, p.z, -p.y];
}

/** La place X du personnage : au bout du rang, `ecart` après le bord droit de l'objet qui va le plus loin (`droites` :
 *  le bord droit de chaque objet montré, à sa place) ; 0 sans objet. */
export function placePersonnage(droites: number[], ecart = ECART_M): number {
  return droites.length ? Math.max(...droites) + ecart + PERSONNAGE_DEMI_M : 0;
}

const LUMIERES: Record<
  LumiereEssai,
  {
    couleur: number;
    intensite: number;
    direction: number;
    hauteur: number;
    env: number;
    lampe: number;
  }
> = {
  jour: {
    couleur: 0xfff3dc,
    intensite: 2.6,
    direction: 40,
    hauteur: 50,
    env: 0.6,
    lampe: 0,
  },
  soir: {
    couleur: 0xff9a55,
    intensite: 1.7,
    direction: 250,
    hauteur: 11,
    env: 0.16,
    lampe: 0,
  },
  interieur: {
    couleur: 0xaab8ff,
    intensite: 0.25,
    direction: 40,
    hauteur: 40,
    env: 0.12,
    lampe: 22,
  },
};

/** Ce que la scène montre d'un fichier de l'app : son niveau de détail le plus fin (`_LOD0`), jamais les autres niveaux
 * ni la collision (`_COL`), qui sont cachés. Un fichier sans niveaux est montré entier, sa collision cachée. */
export function niveauLePlusFin(objet: THREE.Object3D): THREE.Object3D[] {
  const fins: THREE.Object3D[] = [];
  let niveaux = 0;
  objet.traverse((n) => {
    const m = RE_LOD.exec(n.name);
    if (m) {
      niveaux++;
      if (m[1] === "0") fins.push(n);
      else n.visible = false;
    }
    if (RE_COL.test(n.name)) n.visible = false;
  });
  return niveaux ? fins : [objet];
}

function dalles(): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const g = c.getContext("2d")!;
  g.fillStyle = "#cfc7b6";
  g.fillRect(0, 0, 256, 256);
  g.strokeStyle = "rgba(90,80,60,.28)";
  g.lineWidth = 2;
  g.strokeRect(1, 1, 254, 254);
  g.beginPath();
  g.moveTo(128, 0);
  g.lineTo(128, 256);
  g.moveTo(0, 128);
  g.lineTo(256, 128);
  g.stroke();
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

interface Place {
  id: number;
  nom: string;
  racine: THREE.Object3D;
  /** Les maillages montrés (niveau le plus fin), pour toucher l'objet et l'encadrer. */
  visibles: THREE.Mesh[];
}

/** `racine` : élément positionné qui reçoit le canvas. Lance une erreur si WebGL n'est pas disponible. */
export function creerSceneEssai(racine: HTMLElement): SceneEssai {
  const rendu = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  rendu.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  rendu.shadowMap.enabled = true;
  rendu.shadowMap.type = THREE.PCFSoftShadowMap;
  rendu.toneMapping = THREE.NeutralToneMapping;
  rendu.domElement.className = "essai3d__toile";
  racine.prepend(rendu.domElement);
  const calque = document.createElement("div");
  calque.className = "essai3d__calque";
  racine.append(calque);
  const etiquette = document.createElement("span");
  etiquette.className = "essai3d__etiquette";
  etiquette.hidden = true;
  calque.append(etiquette);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(rendu);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 200);
  const controles = new OrbitControls(camera, rendu.domElement);
  controles.enableDamping = true;
  controles.dampingFactor = 0.12;
  controles.maxPolarAngle = Math.PI * 0.495;

  const soleil = new THREE.DirectionalLight(0xfff3dc, 2.6);
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(2048, 2048);
  soleil.shadow.bias = -0.0003;
  soleil.shadow.normalBias = 0.02;
  scene.add(soleil, soleil.target);
  const lampe = new THREE.PointLight(0xffc27a, 0, 9, 1.6);
  lampe.castShadow = true;
  scene.add(lampe);

  const texture = dalles();
  const sol = new THREE.Mesh(
    new THREE.CircleGeometry(1, 72),
    new THREE.MeshStandardMaterial({ map: texture, roughness: 1 }),
  );
  sol.rotation.x = -Math.PI / 2;
  sol.receiveShadow = true;
  scene.add(sol);

  const perso = construirePersonnage();
  perso.rotation.y = -0.6;
  scene.add(perso);
  const groupe = new THREE.Group();
  scene.add(groupe);
  const cadre = new THREE.Box3Helper(new THREE.Box3(), 0x3555d6);
  cadre.visible = false;
  (cadre.material as THREE.LineBasicMaterial).depthTest = false;
  cadre.renderOrder = 5;
  scene.add(cadre);

  let places: Place[] = [];
  let ensemble = new THREE.Box3(
    new THREE.Vector3(-1, 0, -1),
    new THREE.Vector3(1, 1.75, 1),
  );
  let lumiereActuelle: LumiereEssai = "jour";
  let sale = true;
  let detruit = false;
  let raf = 0;
  let anim: {
    depart: { p: THREE.Vector3; t: THREE.Vector3; f: number };
    arrivee: { p: THREE.Vector3; t: THREE.Vector3; f: number };
    t0: number;
  } | null = null;
  let positionEtiquette: THREE.Vector3 | null = null;
  const demander = () => {
    sale = true;
  };
  const visible = () => racine.offsetWidth > 0 && racine.offsetHeight > 0;

  /** Où regarder pour chaque vue, d'après l'étendue de la scène. */
  function cadrage(nom: VueEssai) {
    const centre = ensemble.getCenter(new THREE.Vector3());
    const taille = ensemble.getSize(new THREE.Vector3());
    const aspect = camera.aspect || 1.6;
    if (nom === "ensemble") {
      const f = 36;
      const r = Math.max(1, taille.length() / 2);
      const recul =
        (r / Math.sin(THREE.MathUtils.degToRad(f) / 2)) *
        (aspect < 1 ? 1.25 / aspect : 1.05);
      const dir = new THREE.Vector3(0.42, 0.44, 0.79).normalize();
      const cible = new THREE.Vector3(centre.x, taille.y * 0.35, centre.z);
      return { p: cible.clone().addScaledVector(dir, recul), t: cible, f };
    }
    const f = 58;
    const demi = THREE.MathUtils.degToRad(f) / 2;
    const horizontal = Math.atan(Math.tan(demi) * aspect);
    const recul = Math.max(
      2.6,
      (taille.x / 2 / Math.tan(horizontal)) * 1.1 + ensemble.max.z,
    );
    return {
      p: new THREE.Vector3(centre.x - 0.2, YEUX_M, recul),
      t: new THREE.Vector3(centre.x, Math.min(0.95, YEUX_M), 0),
      f,
    };
  }

  function placerLumieres() {
    const l = LUMIERES[lumiereActuelle];
    const centre = ensemble.getCenter(new THREE.Vector3());
    const r = Math.max(4, ensemble.getSize(new THREE.Vector3()).length());
    const d = THREE.MathUtils.degToRad(l.direction);
    const h = THREE.MathUtils.degToRad(l.hauteur);
    soleil.color.set(l.couleur);
    soleil.intensity = l.intensite;
    soleil.target.position.copy(centre).setY(0);
    soleil.position.set(
      centre.x + Math.sin(d) * Math.cos(h) * r * 2,
      Math.sin(h) * r * 2,
      centre.z + Math.cos(d) * Math.cos(h) * r * 2,
    );
    const c = soleil.shadow.camera;
    c.left = c.bottom = -r;
    c.right = c.top = r;
    c.near = 0.5;
    c.far = r * 5;
    c.updateProjectionMatrix();
    scene.environmentIntensity = l.env;
    lampe.intensity = l.lampe;
    lampe.position.set(
      centre.x + 0.4,
      Math.max(2.3, ensemble.max.y + 0.6),
      1.2,
    );
    demander();
  }

  const api: SceneEssai = {
    surSelection: null,
    charger: async (objets) => {
      const charges = await Promise.all(
        objets.map((o) =>
          chargerGlb(o.url).then(
            (g) => ({ o, g }),
            () => ({ o, g: null }),
          ),
        ),
      );
      if (detruit) throw new Error("scène détruite");
      groupe.clear();
      places = [];
      const manquants: number[] = [];
      const droites: number[] = [];
      for (const { o, g } of charges) {
        if (!g) {
          manquants.push(o.id);
          continue;
        }
        const objet = g.scene.clone(true);
        objet.updateMatrixWorld(true);
        const montres = niveauLePlusFin(objet);
        const visibles: THREE.Mesh[] = [];
        const boite = new THREE.Box3();
        for (const n of montres) {
          boite.union(new THREE.Box3().setFromObject(n));
          n.traverse((m) => {
            if (m instanceof THREE.Mesh) {
              m.castShadow = m.receiveShadow = true;
              visibles.push(m);
            }
          });
        }
        objet.userData = { id: o.id, nom: o.nom };
        const [x, y, z] = versThree(o.position);
        objet.position.set(x, y, z);
        groupe.add(objet);
        places.push({ id: o.id, nom: o.nom, racine: objet, visibles });
        if (!boite.isEmpty()) droites.push(x + boite.max.x);
      }
      perso.position.set(placePersonnage(droites), 0, 0);
      scene.updateMatrixWorld(true);
      ensemble = new THREE.Box3().setFromObject(perso);
      for (const p of places)
        for (const m of p.visibles) ensemble.expandByObject(m);
      const r = Math.max(6, ensemble.getSize(new THREE.Vector3()).length() * 3);
      sol.scale.setScalar(r);
      sol.position.set(ensemble.getCenter(new THREE.Vector3()).x, 0, 0);
      texture.repeat.set(r * 1.15, r * 1.15);
      controles.minDistance = 0.8;
      controles.maxDistance = r * 1.5;
      placerLumieres();
      anim = null;
      const v = cadrage("ensemble");
      camera.position.copy(v.p);
      controles.target.copy(v.t);
      camera.fov = v.f;
      camera.updateProjectionMatrix();
      controles.update();
      demander();
      return manquants;
    },
    vue: (nom) => {
      const v = cadrage(nom);
      anim = {
        depart: {
          p: camera.position.clone(),
          t: controles.target.clone(),
          f: camera.fov,
        },
        arrivee: v,
        t0: performance.now(),
      };
      demander();
    },
    lumiere: (nom) => {
      lumiereActuelle = nom;
      placerLumieres();
    },
    tournerDe: (degres) => {
      anim = null;
      controles.rotateLeft(THREE.MathUtils.degToRad(degres));
      demander();
    },
    selectionner: (id) => {
      const p = places.find((x) => x.id === id);
      if (!p) {
        cadre.visible = false;
        etiquette.hidden = true;
        positionEtiquette = null;
        demander();
        return;
      }
      const b = new THREE.Box3();
      for (const m of p.visibles) b.expandByObject(m);
      cadre.box.copy(b);
      cadre.visible = true;
      etiquette.textContent = p.nom;
      etiquette.hidden = false;
      positionEtiquette = b.getCenter(new THREE.Vector3()).setY(b.max.y + 0.08);
      demander();
    },
    detruire: () => undefined,
  };

  // --- toucher un objet ---
  const rayon = new THREE.Raycaster();
  let depart: { x: number; y: number } | null = null;
  const auBas = (e: PointerEvent) => {
    depart = { x: e.clientX, y: e.clientY };
    anim = null;
  };
  const auHaut = (e: PointerEvent) => {
    if (!depart) return;
    const bouge = Math.hypot(e.clientX - depart.x, e.clientY - depart.y);
    depart = null;
    if (bouge > 7) return;
    const r = rendu.domElement.getBoundingClientRect();
    rayon.setFromCamera(
      new THREE.Vector2(
        ((e.clientX - r.left) / r.width) * 2 - 1,
        -((e.clientY - r.top) / r.height) * 2 + 1,
      ),
      camera,
    );
    const touche = rayon.intersectObjects(
      places.flatMap((p) => p.visibles),
      false,
    )[0];
    const p = touche
      ? places.find((x) => x.visibles.includes(touche.object as THREE.Mesh))
      : undefined;
    api.selectionner(p ? p.id : null);
    api.surSelection?.(p ? { id: p.id, nom: p.nom } : null);
  };
  rendu.domElement.addEventListener("pointerdown", auBas);
  rendu.domElement.addEventListener("pointerup", auHaut);

  function redimensionner() {
    const w = racine.clientWidth;
    const h = racine.clientHeight;
    if (!w || !h) return;
    rendu.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    demander();
  }
  const observateur = new ResizeObserver(redimensionner);
  observateur.observe(racine);
  redimensionner();

  const v = new THREE.Vector3();
  function dessiner() {
    rendu.render(scene, camera);
    if (positionEtiquette && !etiquette.hidden) {
      v.copy(positionEtiquette).project(camera);
      etiquette.style.transform = `translate(${((v.x * 0.5 + 0.5) * racine.clientWidth).toFixed(1)}px,${((-v.y * 0.5 + 0.5) * racine.clientHeight).toFixed(1)}px)`;
    }
  }
  function boucle() {
    if (detruit) return;
    raf = requestAnimationFrame(boucle);
    if (!visible()) return;
    if (anim) {
      const k = Math.min(1, (performance.now() - anim.t0) / 650);
      const e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      camera.position.lerpVectors(anim.depart.p, anim.arrivee.p, e);
      controles.target.lerpVectors(anim.depart.t, anim.arrivee.t, e);
      camera.fov = anim.depart.f + (anim.arrivee.f - anim.depart.f) * e;
      camera.updateProjectionMatrix();
      if (k >= 1) anim = null;
      sale = true;
    }
    const bouge = controles.update();
    if (bouge || sale) {
      dessiner();
      sale = false;
    }
  }
  raf = requestAnimationFrame(boucle);
  controles.addEventListener("change", demander);
  placerLumieres();

  api.detruire = () => {
    detruit = true;
    cancelAnimationFrame(raf);
    observateur.disconnect();
    rendu.domElement.removeEventListener("pointerdown", auBas);
    rendu.domElement.removeEventListener("pointerup", auHaut);
    controles.dispose();
    texture.dispose();
    pmrem.dispose();
    rendu.dispose();
    rendu.domElement.remove();
    calque.remove();
  };
  return api;
}
