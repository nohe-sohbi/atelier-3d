import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import type {
  AlertePct,
  DepenseClaude,
  DernierTest,
  ModeleClaude,
  Reglages as ReglagesApi,
  ReglagesEnvoyes,
  RenouvellementJour,
  ResultatTest,
  ServiceEnLigne,
} from "../../api/types";
import { ChampNombre, ChampTexte } from "../../components/Champ";
import {
  INDIQUE_UN_NOMBRE,
  allerA,
  allerAuPremierChampEnErreur,
} from "../../components/champs";
import { Chargement, Erreur } from "../../components/Etats";
import { BoutonAction } from "../Lots/BoutonAction";
import {
  ChampCle,
  Interrupteur,
  Ligne,
  Pastille,
  type TonPastille,
} from "./Composants";
import { FileDeTaches } from "./FileDeTaches";
import "./Reglages.css";

type ServiceAvecCle = "meshy" | "claude" | "itchio";
type Brouillon = Omit<ReglagesApi, "etat">;
/** Les cartes qui ont une pastille et un bouton « Tester ». */
type Carte = ServiceEnLigne | "blender" | "gltf_validator" | "git_lfs";
/** Les outils dont la carte porte des boutons donnés par l'API (« Utiliser », « Relancer les N travaux en échec »). */
type OutilReparable = "blender" | "gltf_validator";

/** Le résultat d'un clic sur « Tester » pour ce qui était tapé à ce moment-là (`signature`) : il ne vaut que tant
 *  que la carte n'a pas changé, et n'est jamais vert, puisque rien n'est enregistré. */
interface Essai {
  signature: string;
  etat: string;
  message: string;
  ok: boolean | null;
}

const NON_TESTE = "Non testé";
const DUREE_CONFIRMATION_MS = 4000;

/** Ce que le test d'une carte éprouve, tel qu'il est tapé : son chemin, ou les réglages de son service (avec la clé
 *  tapée). Dès qu'il change, la pastille de la carte repasse à « Non testé ». */
function signature(
  carte: Carte,
  b: Brouillon,
  cle = "",
  effacee = false,
): string {
  const s = b.services;
  switch (carte) {
    case "blender":
      return b.outils.blender.chemin;
    case "gltf_validator":
      return b.outils.gltf_validator.chemin;
    case "git_lfs":
      return "";
    case "meshy":
      return JSON.stringify([s.meshy.mode, cle, effacee]);
    case "claude":
      return JSON.stringify([s.claude.mode, s.claude.modele, cle, effacee]);
    case "comfyui":
      return JSON.stringify([s.comfyui.mode, s.comfyui.url]);
    case "itchio":
      return JSON.stringify([
        s.itchio.mode,
        s.itchio.compte,
        b.outils.butler.chemin,
        cle,
        effacee,
      ]);
  }
}

function tonDuTest(ok: boolean | null): TonPastille {
  return ok === true ? "succes" : ok === false ? "erreur" : "neutre";
}

const formatNombre = new Intl.NumberFormat("fr-FR");

function sansEtat(r: ReglagesApi): Brouillon {
  // Copie profonde : le brouillon ne doit jamais modifier l'objet chargé.
  const copie = JSON.parse(JSON.stringify(r)) as Partial<ReglagesApi>;
  delete copie.etat;
  return copie as Brouillon;
}

function pluriel(n: number, singulier: string, plurielMot: string): string {
  return `${formatNombre.format(n)} ${n > 1 ? plurielMot : singulier}`;
}

/** Options d'un select numérique ; la valeur courante est toujours proposée, même hors liste. */
const dollars = new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

/** « 0,03 $ · 2 briefs, 1 avis » ; les appels simulés sont gratuits et comptés à part. */
function texteDepense(d: DepenseClaude): string {
  const simules =
    d.appels_simules > 0
      ? `${pluriel(d.appels_simules, "appel simulé", "appels simulés")}, gratuits`
      : "";
  if (d.appels === 0)
    return ["Rien dépensé ce mois", simules].filter(Boolean).join(" · ");
  const detail = [
    pluriel(d.briefs, "brief", "briefs"),
    pluriel(d.avis, "avis", "avis"),
  ].join(", ");
  const sansTarif =
    d.sans_tarif > 0
      ? `${pluriel(d.sans_tarif, "appel", "appels")} sans tarif connu, non chiffré${d.sans_tarif > 1 ? "s" : ""}`
      : "";
  return [`${dollars.format(d.usd)} $ · ${detail}`, sansTarif, simules]
    .filter(Boolean)
    .join(" · ");
}

function optionsTaches(valeurs: number[], courante: number) {
  const liste = valeurs.includes(courante) ? valeurs : [courante, ...valeurs];
  return liste.map((v) => (
    <option key={v} value={v}>
      {v > 1 ? `${v} tâches à la fois` : "1 tâche à la fois"}
    </option>
  ));
}

export function Reglages() {
  const [charge, setCharge] = useState<ReglagesApi | null>(null);
  const [brouillon, setBrouillon] = useState<Brouillon | null>(null);
  const [erreurChargement, setErreurChargement] = useState<string | null>(null);
  const [erreurEnregistrement, setErreurEnregistrement] = useState<
    string | null
  >(null);
  const [cles, setCles] = useState<Record<ServiceAvecCle, string>>({
    meshy: "",
    claude: "",
    itchio: "",
  });
  const [effacees, setEffacees] = useState<Record<ServiceAvecCle, boolean>>({
    meshy: false,
    claude: false,
    itchio: false,
  });
  const [essais, setEssais] = useState<Partial<Record<Carte, Essai>>>({});
  const [enTest, setEnTest] = useState<Partial<Record<Carte, boolean>>>({});
  const [refus, setRefus] = useState<Partial<Record<OutilReparable, string>>>(
    {},
  );
  const [enregistrement, setEnregistrement] = useState(false);
  const [confirmation, setConfirmation] = useState<string | null>(null);
  const refMinuteur = useRef<number | undefined>(undefined);
  // Ce que dit le refus d'« Enregistrer » sous chaque champ en cause (chemin pointé : « files.relances_max »), et les
  // champs de nombre vidés ou mal tapés, qui ne s'enregistrent pas.
  const [champs, setChamps] = useState<ChampsRefuses>({});
  const [vides, setVides] = useState<Record<string, boolean>>({});
  const [refusVu, setRefusVu] = useState(0);
  const refFormulaire = useRef<HTMLFormElement>(null);
  const refRefus = useRef<HTMLSpanElement>(null);

  // Un refus : la page descend jusqu'au premier champ en cause, qui reçoit le focus ; sans champ affiché, jusqu'au
  // refus, près d'« Enregistrer ».
  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refFormulaire.current ?? document))
      allerA(refRefus.current);
  }, [refusVu]);

  const charger = useCallback(async () => {
    setErreurChargement(null);
    try {
      const r = await api<ReglagesApi>("/reglages");
      setCharge(r);
      setBrouillon(sansEtat(r));
      setCles({ meshy: "", claude: "", itchio: "" });
      setEffacees({ meshy: false, claude: false, itchio: false });
      setEssais({});
      setRefus({});
      setChamps({});
      setVides({});
      setErreurEnregistrement(null);
    } catch (e) {
      setErreurChargement(messageErreur(e));
    }
  }, []);

  useEffect(() => {
    charger();
    return () => window.clearTimeout(refMinuteur.current);
  }, [charger]);

  const modifier = (fn: (b: Brouillon) => void) => {
    setBrouillon((b) => {
      if (!b) return b;
      const copie = JSON.parse(JSON.stringify(b)) as Brouillon;
      fn(copie);
      return copie;
    });
  };

  const cleEnvoyee = (s: ServiceAvecCle): { cle_api?: string | null } => {
    if (effacees[s]) return { cle_api: null };
    const v = cles[s];
    return v ? { cle_api: v } : {};
  };

  /** Un champ retapé n'est plus refusé. */
  const retape = (chemin: string) =>
    setChamps((c) => {
      if (!(chemin in c)) return c;
      const reste = { ...c };
      delete reste[chemin];
      return reste;
    });

  /** Un champ de nombre : vidé ou mal tapé, il le reste à l'écran et l'enregistrement le refuse. */
  const changerNombre = (
    chemin: string,
    valeur: number | null,
    ecrire: (b: Brouillon, n: number) => void,
  ) => {
    setVides((v) => ({ ...v, [chemin]: valeur === null }));
    retape(chemin);
    if (valeur !== null) modifier((b) => ecrire(b, valeur));
  };
  const nombre = (chemin: string, valeur: number) =>
    vides[chemin] ? null : valeur;

  const enregistrer = async () => {
    if (!brouillon) return;
    // Un nombre vidé ou mal tapé : refusé sous son champ, rien ne part.
    const sansNombre = Object.keys(vides).filter((k) => vides[k]);
    if (sansNombre.length > 0) {
      setChamps(
        Object.fromEntries(sansNombre.map((k) => [k, INDIQUE_UN_NOMBRE])),
      );
      setErreurEnregistrement(
        sansNombre.length > 1
          ? `${sansNombre.length} réglages attendent un nombre : rien n'est enregistré`
          : "Un réglage attend un nombre : rien n'est enregistré",
      );
      setRefusVu((n) => n + 1);
      return;
    }
    const corps: ReglagesEnvoyes = {
      services: {
        meshy: { ...brouillon.services.meshy, ...cleEnvoyee("meshy") },
        claude: { ...brouillon.services.claude, ...cleEnvoyee("claude") },
        comfyui: { ...brouillon.services.comfyui },
        itchio: { ...brouillon.services.itchio, ...cleEnvoyee("itchio") },
      },
      outils: brouillon.outils,
      bibliotheque: brouillon.bibliotheque,
      files: brouillon.files,
      notifications: brouillon.notifications,
    };
    setEnregistrement(true);
    setErreurEnregistrement(null);
    try {
      const r = await api<ReglagesApi>("/reglages", {
        method: "PUT",
        body: JSON.stringify(corps),
      });
      setCharge(r);
      setBrouillon(sansEtat(r));
      setCles({ meshy: "", claude: "", itchio: "" });
      setEffacees({ meshy: false, claude: false, itchio: false });
      setEssais({});
      setChamps({});
      setConfirmation("Réglages enregistrés");
      window.clearTimeout(refMinuteur.current);
      refMinuteur.current = window.setTimeout(
        () => setConfirmation(null),
        DUREE_CONFIRMATION_MS,
      );
    } catch (e) {
      // Chaque valeur refusée se dit sous son champ ; le refus, en une phrase, près d'« Enregistrer ».
      setChamps(champsRefuses(e));
      setErreurEnregistrement(messageErreur(e));
      setRefusVu((n) => n + 1);
    } finally {
      setEnregistrement(false);
    }
  };

  /** Ce qui est tapé dans la carte, envoyé à « Tester » : il l'essaie sans rien enregistrer. */
  const tape = (carte: Carte, b: Brouillon): object | undefined => {
    switch (carte) {
      case "blender":
      case "gltf_validator":
        return { chemin: b.outils[carte].chemin };
      case "git_lfs":
        return undefined;
      case "meshy":
      case "claude":
        return { ...b.services[carte], ...cleEnvoyee(carte) };
      case "comfyui":
        return { ...b.services.comfyui };
      case "itchio":
        return {
          ...b.services.itchio,
          ...cleEnvoyee("itchio"),
          butler: b.outils.butler.chemin,
        };
    }
  };

  const signatureTapee = (carte: Carte, b: Brouillon) =>
    carte === "meshy" || carte === "claude" || carte === "itchio"
      ? signature(carte, b, cles[carte], effacees[carte])
      : signature(carte, b);

  const tester = async (carte: Carte) => {
    if (!brouillon) return;
    const testee = signatureTapee(carte, brouillon);
    const corps = tape(carte, brouillon);
    setEnTest((t) => ({ ...t, [carte]: true }));
    try {
      const r = await api<ResultatTest>(`/reglages/tester/${carte}`, {
        method: "POST",
        ...(corps ? { body: JSON.stringify(corps) } : {}),
      });
      const garde = r.enregistre ? r.test : undefined;
      if (garde) {
        // C'est la valeur enregistrée qui a été testée : le serveur a gardé son test, la pastille le montre daté.
        setCharge((c) => (c ? avecTest(c, carte, garde) : c));
        setEssais((e) => ({ ...e, [carte]: undefined }));
      } else {
        setEssais((e) => ({
          ...e,
          [carte]: {
            signature: testee,
            etat: r.etat,
            message: r.message,
            ok: r.ok,
          },
        }));
      }
    } catch (e) {
      setEssais((es) => ({
        ...es,
        [carte]: {
          signature: testee,
          etat: "Erreur",
          message: messageErreur(e),
          ok: false,
        },
      }));
    } finally {
      setEnTest((t) => ({ ...t, [carte]: false }));
    }
  };

  /** Après un geste d'une carte (« Utiliser », « Relancer les N travaux en échec ») : l'écran relit ses pastilles
   *  et ses boutons. Un chemin que le geste a enregistré remplace ce qui était tapé ; le reste du brouillon est
   *  gardé. */
  const relire = async (outil: OutilReparable) => {
    const avant = charge;
    try {
      const r = await api<ReglagesApi>("/reglages");
      setCharge(r);
      setBrouillon((b) => {
        if (!b || !avant) return b;
        const copie = JSON.parse(JSON.stringify(b)) as Brouillon;
        for (const o of ["blender", "gltf_validator", "butler"] as const)
          if (avant.outils[o].chemin !== r.outils[o].chemin)
            copie.outils[o].chemin = r.outils[o].chemin;
        return copie;
      });
      setRefus((x) => ({ ...x, [outil]: undefined }));
    } catch (e) {
      setRefus((x) => ({ ...x, [outil]: messageErreur(e) }));
    }
  };

  if (erreurChargement) {
    return (
      <div className="reglages">
        <Entete />
        <Erreur message={erreurChargement} onReessayer={charger} />
      </div>
    );
  }
  if (!charge || !brouillon) {
    return (
      <div className="reglages">
        <Entete />
        <Chargement texte="Lecture des réglages…" />
      </div>
    );
  }

  const { services, outils, bibliotheque, files, notifications } = brouillon;
  const { etat } = charge;
  const solde = etat.meshy_solde;

  const enregistres = sansEtat(charge);

  /** Ce que la pastille d'une carte dit. La carte telle qu'elle est enregistrée : son dernier test, gardé par le
   *  serveur et daté. Dès qu'elle change : « Non testé », puis le résultat de « Tester » pour ce qui est tapé, qui
   *  n'est jamais vert tant que rien n'est enregistré. */
  const affichage = (
    carte: Carte,
  ): { texte: string; ton: TonPastille; message: string; rate: boolean } => {
    if (enTest[carte])
      return {
        texte: "Test en cours…",
        ton: "neutre",
        message: "",
        rate: false,
      };
    const tapee = signatureTapee(carte, brouillon);
    const essai = essais[carte];
    if (essai && essai.signature === tapee)
      return {
        texte: essai.etat,
        ton: essai.ok === false ? "erreur" : "neutre",
        message: essai.ok
          ? `${essai.message} · pas encore enregistré`
          : essai.message,
        rate: essai.ok === false,
      };
    if (tapee !== signature(carte, enregistres))
      return { texte: NON_TESTE, ton: "neutre", message: "", rate: false };
    const test = testGarde(etat, carte);
    return {
      texte: test.texte,
      ton: tonDuTest(test.ok),
      message: test.message,
      rate: test.ok === false,
    };
  };

  const pastille = (carte: Carte) => {
    const a = affichage(carte);
    return <Pastille texte={a.texte} ton={a.ton} />;
  };

  const messageTest = (carte: Carte) => {
    const a = affichage(carte);
    if (!a.message) return null;
    return (
      <span
        className={`reglages__message-test${a.rate ? " reglages__message-test--erreur" : ""}`}
      >
        {a.message}
      </span>
    );
  };

  /** Les boutons que l'API propose sur la carte d'un outil : « Utiliser » (Blender trouvé ailleurs sur la machine),
   *  « Relancer les N travaux en échec » (l'outil réparé), avec dessous ce que l'app peut commander seule ensuite.
   *  Un geste refusé se dit dans la carte. */
  const boutonsOutil = (outil: OutilReparable, nom: string) => {
    const actions = etat.outils[outil].actions;
    const refuse = refus[outil];
    if (actions.length === 0 && !refuse) return null;
    return (
      <div className="reglages__gestes">
        {actions.map((a) => (
          <BoutonAction
            key={a.texte}
            action={a}
            className="bouton bouton--petit"
            ariaLabel={`${a.texte} : ${nom}`}
            onFait={() => relire(outil)}
            onErreur={(m) => setRefus((x) => ({ ...x, [outil]: m }))}
          />
        ))}
        {actions.map((a) =>
          a.ensuite ? (
            <p key={a.texte} className="reglages__ensuite">
              {a.ensuite}
            </p>
          ) : null,
        )}
        {refuse ? (
          <span
            role="alert"
            className="reglages__message-test reglages__message-test--erreur"
          >
            {refuse}
          </span>
        ) : null}
      </div>
    );
  };

  return (
    <form
      ref={refFormulaire}
      className="reglages"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        enregistrer();
      }}
    >
      <Entete />

      {/* ---------- Services en ligne ---------- */}
      <section aria-labelledby="svc-h" className="reglages__section">
        <h2 id="svc-h" className="reglages__h2">
          Services en ligne
        </h2>

        <div className="reglages__carte">
          <div className="reglages__entete">
            <h3>Meshy</h3>
            {pastille("meshy")}
            <span className="reglages__description">
              Voie IA et images de référence
            </span>
            <Interrupteur
              nom="meshy"
              libelle="Mode Meshy"
              valeur={services.meshy.mode}
              onChange={(m) => modifier((b) => (b.services.meshy.mode = m))}
            />
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => tester("meshy")}
              disabled={enTest.meshy === true}
            >
              Tester la connexion
            </button>
            {messageTest("meshy")}
          </div>
          <dl className="reglages__dl">
            <Ligne libelle="Clé API" htmlFor="meshy-key">
              <ChampCle
                id="meshy-key"
                definie={services.meshy.cle_api_definie}
                apercu={services.meshy.cle_api_apercu}
                valeur={cles.meshy}
                effacee={effacees.meshy}
                note="Jamais écrite dans la bibliothèque"
                onChange={(v) => setCles((c) => ({ ...c, meshy: v }))}
                onEffacer={(v) => setEffacees((e) => ({ ...e, meshy: v }))}
              />
            </Ligne>
            <Ligne libelle="Solde">
              {solde ? (
                <span>
                  {solde.texte} sur {formatNombre.format(solde.total)}{" "}
                  <span className="secondaire">
                    {solde.mode === "simule"
                      ? "· rien n'est relié à Meshy, rien n'est payé"
                      : "· lu par l'API à l'ouverture de l'app"}
                  </span>
                </span>
              ) : (
                <span className="secondaire">Solde non lu</span>
              )}
            </Ligne>
            <Ligne libelle="Crédits mensuels" htmlFor="meshy-credits">
              <ChampNombre
                id="meshy-credits"
                valeur={nombre(
                  "services.meshy.credits_mensuels",
                  services.meshy.credits_mensuels,
                )}
                erreur={champs["services.meshy.credits_mensuels"]}
                onChange={(v) =>
                  changerNombre(
                    "services.meshy.credits_mensuels",
                    v,
                    (b, n) => (b.services.meshy.credits_mensuels = n),
                  )
                }
              />
              <span className="note">
                Total de ton offre : base de la jauge du menu et de l'alerte.
              </span>
            </Ligne>
            <Ligne libelle="Renouvellement" htmlFor="meshy-renew">
              <select
                id="meshy-renew"
                className="champ"
                value={services.meshy.renouvellement_jour}
                onChange={(e) =>
                  modifier(
                    (b) =>
                      (b.services.meshy.renouvellement_jour = Number(
                        e.target.value,
                      ) as RenouvellementJour),
                  )
                }
              >
                <option value={1}>Le 1er de chaque mois</option>
                <option value={15}>Le 15 de chaque mois</option>
              </select>
              <span className="note">
                L'API donne le solde, pas la date : elle se règle ici.
              </span>
            </Ligne>
            <Ligne libelle="Alerte" htmlFor="meshy-alert">
              <select
                id="meshy-alert"
                className="champ"
                value={services.meshy.alerte_pct}
                onChange={(e) =>
                  modifier(
                    (b) =>
                      (b.services.meshy.alerte_pct = Number(
                        e.target.value,
                      ) as AlertePct),
                  )
                }
              >
                <option value={80}>Prévenir à 80 % des crédits du mois</option>
                <option value={90}>Prévenir à 90 %</option>
                <option value={0}>Ne pas prévenir</option>
              </select>
            </Ligne>
          </dl>
        </div>

        <div className="reglages__carte">
          <div className="reglages__entete">
            <h3>API Claude</h3>
            {pastille("claude")}
            <span className="reglages__description">
              Liste du brief et avis IA ; distincte de ton abonnement Claude
              Code
            </span>
            <Interrupteur
              nom="claude"
              libelle="Mode API Claude"
              valeur={services.claude.mode}
              onChange={(m) => modifier((b) => (b.services.claude.mode = m))}
            />
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => tester("claude")}
              disabled={enTest.claude === true}
            >
              Tester la connexion
            </button>
            {messageTest("claude")}
          </div>
          <dl className="reglages__dl">
            <Ligne libelle="Clé API" htmlFor="claude-key">
              <ChampCle
                id="claude-key"
                definie={services.claude.cle_api_definie}
                apercu={services.claude.cle_api_apercu}
                valeur={cles.claude}
                effacee={effacees.claude}
                note="Créée dans la Console Anthropic"
                onChange={(v) => setCles((c) => ({ ...c, claude: v }))}
                onEffacer={(v) => setEffacees((e) => ({ ...e, claude: v }))}
              />
            </Ligne>
            <Ligne libelle="Modèle" htmlFor="claude-model">
              <select
                id="claude-model"
                className="champ"
                value={services.claude.modele}
                onChange={(e) =>
                  modifier(
                    (b) =>
                      (b.services.claude.modele = e.target
                        .value as ModeleClaude),
                  )
                }
              >
                <option value="claude-sonnet-5-5">Sonnet 5.5</option>
                <option value="claude-haiku-5-5">Haiku 5.5</option>
              </select>
            </Ligne>
            <Ligne libelle="Plafond mensuel" htmlFor="claude-cap">
              <ChampNombre
                id="claude-cap"
                entier={false}
                valeur={nombre(
                  "services.claude.plafond_mensuel_usd",
                  services.claude.plafond_mensuel_usd,
                )}
                erreur={champs["services.claude.plafond_mensuel_usd"]}
                onChange={(v) =>
                  changerNombre(
                    "services.claude.plafond_mensuel_usd",
                    v,
                    (b, n) => (b.services.claude.plafond_mensuel_usd = n),
                  )
                }
              />
              <span>$</span>
              <span className="note">
                Règle le même plafond dans la Console : c'est elle qui bloque
                vraiment.
              </span>
            </Ligne>
            <Ligne libelle="Dépensé ce mois">
              <span>{texteDepense(etat.claude_depense_mois)}</span>
            </Ligne>
          </dl>
        </div>

        <div className="reglages__carte">
          <div className="reglages__entete">
            <h3>itch.io</h3>
            {pastille("itchio")}
            <span className="reglages__description">
              Publication des packs avec butler
            </span>
            <Interrupteur
              nom="itchio"
              libelle="Mode itch.io"
              valeur={services.itchio.mode}
              onChange={(m) => modifier((b) => (b.services.itchio.mode = m))}
            />
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => tester("itchio")}
              disabled={enTest.itchio === true}
            >
              Tester butler
            </button>
            {messageTest("itchio")}
          </div>
          <dl className="reglages__dl">
            <Ligne libelle="Clé API" htmlFor="itch-key">
              <ChampCle
                id="itch-key"
                definie={services.itchio.cle_api_definie}
                apercu={services.itchio.cle_api_apercu}
                valeur={cles.itchio}
                effacee={effacees.itchio}
                note="Clé butler, créée sur itch.io"
                onChange={(v) => setCles((c) => ({ ...c, itchio: v }))}
                onEffacer={(v) => setEffacees((e) => ({ ...e, itchio: v }))}
              />
            </Ligne>
            <Ligne libelle="Compte itch.io" htmlFor="itch-project">
              <ChampTexte
                id="itch-project"
                className="champ champ--mono champ--large"
                max={100}
                valeur={services.itchio.compte}
                erreur={champs["services.itchio.compte"]}
                onChange={(v) => {
                  retape("services.itchio.compte");
                  modifier((b) => (b.services.itchio.compte = v));
                }}
              />
              <span className="note">
                Chaque pack a sa propre page :{" "}
                {services.itchio.compte || "ton-compte"}/nom-du-pack
              </span>
            </Ligne>
            <Ligne libelle="Canal" htmlFor="itch-channel">
              <ChampTexte
                id="itch-channel"
                className="champ champ--mono champ--canal"
                max={50}
                valeur={services.itchio.canal}
                erreur={champs["services.itchio.canal"]}
                onChange={(v) => {
                  retape("services.itchio.canal");
                  modifier((b) => (b.services.itchio.canal = v));
                }}
              />
              <span className="note">
                Le dossier part sur ce canal à chaque publication
              </span>
            </Ligne>
            <Ligne libelle="butler" htmlFor="butler-path">
              <input
                id="butler-path"
                type="text"
                className="champ champ--mono champ--large"
                value={outils.butler.chemin}
                onChange={(e) =>
                  modifier((b) => (b.outils.butler.chemin = e.target.value))
                }
              />
              <span className="note">
                Exécutable butler sur ta machine ·{" "}
                {etat.outils.butler.present
                  ? "présent"
                  : "introuvable (le test en mode réel le dira ; en simulé, butler n'est pas appelé)"}
              </span>
            </Ligne>
            <Ligne libelle="Déclaration IA">
              <span>
                Faite à la main sur la page itch.io{" "}
                <span className="secondaire">
                  · à revoir si un pack contient un nouveau générateur
                </span>
              </span>
            </Ligne>
          </dl>
        </div>
      </section>

      {/* ---------- Outils sur ta machine ---------- */}
      <section aria-labelledby="tools-h" className="reglages__section">
        <h2 id="tools-h" className="reglages__h2">
          Outils sur ta machine
        </h2>
        <div className="reglages__grille">
          <div className="reglages__carte reglages__carte--outil">
            <div className="reglages__entete reglages__entete--outil">
              <h3>Blender</h3>
              {pastille("blender")}
              <button
                type="button"
                className="bouton bouton--petit"
                onClick={() => tester("blender")}
                disabled={enTest.blender === true}
              >
                Tester
              </button>
              {messageTest("blender")}
            </div>
            <label htmlFor="blender-path" className="reglages__etiquette">
              Exécutable
            </label>
            <input
              id="blender-path"
              type="text"
              className="champ champ--mono"
              value={outils.blender.chemin}
              onChange={(e) =>
                modifier((b) => (b.outils.blender.chemin = e.target.value))
              }
            />
            {etat.outils.blender.suggestion ? (
              <p className="reglages__trouve">
                Blender trouvé sur cette machine :{" "}
                <span className="mono">{etat.outils.blender.suggestion}</span>
              </p>
            ) : null}
            {boutonsOutil("blender", "Blender")}
            <p className="note">
              Générateurs code, finition, contrôles, rendus et export FBX.
              Version figée : tous les projets passent par le même Blender.
            </p>
          </div>

          <div className="reglages__carte reglages__carte--outil">
            <div className="reglages__entete reglages__entete--outil">
              <h3>ComfyUI</h3>
              {pastille("comfyui")}
              <Interrupteur
                nom="comfyui"
                libelle="Mode ComfyUI"
                valeur={services.comfyui.mode}
                onChange={(m) => modifier((b) => (b.services.comfyui.mode = m))}
              />
              <button
                type="button"
                className="bouton bouton--petit"
                onClick={() => tester("comfyui")}
                disabled={enTest.comfyui === true}
              >
                Tester
              </button>
              {messageTest("comfyui")}
            </div>
            <label htmlFor="comfy-url" className="reglages__etiquette">
              Adresse
            </label>
            <ChampTexte
              id="comfy-url"
              className="champ champ--mono"
              large
              valeur={services.comfyui.url}
              erreur={champs["services.comfyui.url"]}
              onChange={(v) => {
                retape("services.comfyui.url");
                modifier((b) => (b.services.comfyui.url = v));
              }}
            />
            <p className="note">
              Les workflows disponibles, la carte graphique et sa mémoire sont
              lus au test de connexion.
            </p>
          </div>

          <div className="reglages__carte reglages__carte--outil">
            <div className="reglages__entete reglages__entete--outil">
              <h3>glTF-Validator</h3>
              {pastille("gltf_validator")}
              <button
                type="button"
                className="bouton bouton--petit"
                onClick={() => tester("gltf_validator")}
                disabled={enTest.gltf_validator === true}
              >
                Tester
              </button>
              {messageTest("gltf_validator")}
            </div>
            <label htmlFor="validator-path" className="reglages__etiquette">
              Exécutable
            </label>
            <input
              id="validator-path"
              type="text"
              className="champ champ--mono"
              value={outils.gltf_validator.chemin}
              onChange={(e) =>
                modifier(
                  (b) => (b.outils.gltf_validator.chemin = e.target.value),
                )
              }
            />
            {boutonsOutil("gltf_validator", "glTF-Validator")}
            <p className="note">
              Vérifie chaque GLB contre la norme glTF 2.0 ; son rapport JSON
              alimente les contrôles.
            </p>
          </div>

          <div className="reglages__carte reglages__carte--outil">
            <div className="reglages__entete reglages__entete--outil">
              <h3>Bibliothèque</h3>
              {pastille("git_lfs")}
              <button
                type="button"
                className="bouton bouton--petit"
                onClick={() => tester("git_lfs")}
                disabled={enTest.git_lfs === true}
              >
                Tester Git LFS
              </button>
              {messageTest("git_lfs")}
            </div>
            <label htmlFor="lib-path" className="reglages__etiquette">
              Dossier
            </label>
            <ChampTexte
              id="lib-path"
              className="champ champ--mono"
              large
              max={200}
              valeur={bibliotheque.dossier}
              erreur={champs["bibliotheque.dossier"]}
              onChange={(v) => {
                retape("bibliotheque.dossier");
                modifier((b) => (b.bibliotheque.dossier = v));
              }}
            />
            <label htmlFor="lib-purge" className="reglages__etiquette">
              Effacer les fichiers des essais rejetés après (jours)
            </label>
            <ChampNombre
              id="lib-purge"
              valeur={nombre(
                "bibliotheque.purge_rejets_jours",
                bibliotheque.purge_rejets_jours,
              )}
              erreur={champs["bibliotheque.purge_rejets_jours"]}
              onChange={(v) =>
                changerNombre(
                  "bibliotheque.purge_rejets_jours",
                  v,
                  (b, n) => (b.bibliotheque.purge_rejets_jours = n),
                )
              }
            />
            <p className="note">
              Relatif au dossier du projet. Seules les versions gardées passent
              par Git LFS. Les fichiers des essais rejetés restent en local et
              sont effacés après{" "}
              {pluriel(bibliotheque.purge_rejets_jours, "jour", "jours")} ; leur
              motif et leur image sont conservés.
            </p>
          </div>
        </div>
      </section>

      {/* ---------- File de tâches ---------- */}
      <section aria-labelledby="queue-h" className="reglages__carte">
        <h2 id="queue-h" className="reglages__h2">
          File de tâches
        </h2>
        <dl className="reglages__dl">
          <Ligne libelle="File carte graphique" htmlFor="q-gpu">
            <select
              id="q-gpu"
              className="champ"
              value={files.gpu}
              onChange={(e) =>
                modifier((b) => (b.files.gpu = Number(e.target.value)))
              }
            >
              {optionsTaches([1], files.gpu)}
            </select>
            <span className="note">
              ComfyUI : ta carte ne fait tourner qu'un modèle à la fois.
            </span>
          </Ligne>
          <Ligne libelle="File Meshy" htmlFor="q-meshy">
            <select
              id="q-meshy"
              className="champ"
              value={files.meshy}
              onChange={(e) =>
                modifier((b) => (b.files.meshy = Number(e.target.value)))
              }
            >
              {optionsTaches([1, 3, 5], files.meshy)}
            </select>
            <span className="note">
              Les calculs se font chez Meshy ; reste sous la limite de ton
              offre.
            </span>
          </Ligne>
          <Ligne libelle="File Blender" htmlFor="q-blender">
            <select
              id="q-blender"
              className="champ"
              value={files.blender}
              onChange={(e) =>
                modifier((b) => (b.files.blender = Number(e.target.value)))
              }
            >
              {optionsTaches([1, 2], files.blender)}
            </select>
            <span className="note">
              Générateurs code, finition, contrôles et rendus, sur ton
              processeur.
            </span>
          </Ligne>
          <Ligne libelle="Relances automatiques" htmlFor="q-retries">
            <ChampNombre
              id="q-retries"
              valeur={nombre("files.relances_max", files.relances_max)}
              erreur={champs["files.relances_max"]}
              onChange={(v) =>
                changerNombre(
                  "files.relances_max",
                  v,
                  (b, n) => (b.files.relances_max = n),
                )
              }
            />
            <span className="note">
              par objet, seulement quand la finition ne peut pas corriger
            </span>
          </Ligne>
          <Ligne libelle="Notifications" colonne>
            <label className="case">
              <input
                type="checkbox"
                checked={notifications.app}
                onChange={(e) =>
                  modifier((b) => (b.notifications.app = e.target.checked))
                }
              />
              Dans l'app : revue prête, échec après{" "}
              {pluriel(files.relances_max, "relance", "relances")}, banc
              terminé, crédits à{" "}
              {services.meshy.alerte_pct > 0
                ? `${services.meshy.alerte_pct} %`
                : "l'alerte réglée"}
            </label>
            <label className="case">
              <input
                type="checkbox"
                checked={notifications.bureau}
                onChange={(e) =>
                  modifier((b) => (b.notifications.bureau = e.target.checked))
                }
              />
              Aussi en notification de l'ordinateur, même onglet fermé : revue
              prête, échec après{" "}
              {pluriel(files.relances_max, "relance", "relances")}
            </label>
          </Ligne>
        </dl>
        <FileDeTaches />
      </section>

      <div className="reglages__barre">
        {/* Le refus d'« Enregistrer » se dit près du bouton, dans la barre qui reste à l'écran. */}
        {erreurEnregistrement ? (
          <span
            ref={refRefus}
            className="refus-du-geste reglages__refus"
            role="alert"
          >
            {erreurEnregistrement}
          </span>
        ) : null}
        {confirmation ? (
          <span
            className="reglages__confirmation"
            role="status"
            aria-live="polite"
          >
            {confirmation}
          </span>
        ) : null}
        <button
          type="button"
          className="bouton"
          onClick={charger}
          disabled={enregistrement}
        >
          Annuler
        </button>
        <button
          type="submit"
          className="bouton bouton--primaire"
          disabled={enregistrement}
        >
          {enregistrement ? "Enregistrement…" : "Enregistrer"}
        </button>
      </div>
    </form>
  );
}

/** Le dernier test de la valeur enregistrée d'une carte, tel que le serveur le garde. */
function testGarde(etat: ReglagesApi["etat"], carte: Carte): DernierTest {
  return carte === "blender" ||
    carte === "gltf_validator" ||
    carte === "git_lfs"
    ? etat.outils[carte].test
    : etat.services[carte].test;
}

/** Réglages avec le dernier test d'une carte remplacé (« Tester » vient de le refaire sur la valeur enregistrée). */
function avecTest(
  r: ReglagesApi,
  carte: Carte,
  test: DernierTest,
): ReglagesApi {
  const copie = JSON.parse(JSON.stringify(r)) as ReglagesApi;
  if (carte === "blender" || carte === "gltf_validator" || carte === "git_lfs")
    copie.etat.outils[carte].test = test;
  else copie.etat.services[carte].test = test;
  return copie;
}

function Entete() {
  return (
    <div>
      <h1 className="page-titre">Réglages</h1>
      <p className="page-sous-titre">
        Les clés des services, les outils de ta machine et les limites que l'app
        respecte. Tout est rangé dans un fichier de configuration local, hors de
        la bibliothèque et de Git.
      </p>
      <p className="page-sous-titre">
        Les modèles d'objets fabriqués par code :{" "}
        <Link to="/generateurs">Générateurs</Link>.
      </p>
    </div>
  );
}
