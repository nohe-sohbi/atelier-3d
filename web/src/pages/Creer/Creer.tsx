import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { Link, useNavigate } from "react-router-dom";
import { adresseProjet } from "../../adresses";
import { api, champsRefuses, messageErreur } from "../../api/client";
import {
  signalerChangement,
  surChangementEtPeriodique,
} from "../../api/rafraichissement";
import type {
  Bandeau as BandeauApi,
  EnTeteLot,
  EstimationProposition,
  LotResume,
  Lots,
  Menu,
  StyleResume,
  Styles,
} from "../../api/types";
import { Bandeau, NeFabriquePlus } from "../../components/Bandeau";
import { estDemandeDAcces } from "../../components/demandesDAcces";
import { BROUILLONS, useBrouillon } from "../../components/brouillon";
import { ZoneDeTexte } from "../../components/Champ";
import { Erreur } from "../../components/Etats";
import { nomDuLot } from "../Lots/commun";
import "./Creer.css";

/** « À toi de jouer » montre les premiers projets qui attendent un geste : l'API dit lesquels (`groupe=a_toi` : un
 *  objet en échec, des objets à valider, un look à choisir, un pack à télécharger), la pastille du menu les compte. */
const MONTRES = 3;
/** Une demande : 4 000 caractères au plus (la règle de l'API). */
const DEMANDE_MAX = 4000;

/**
 * Créer (la page d'accueil) : une phrase, un style, et l'app propose la liste des objets.
 * Les projets qui t'attendent passent avant le formulaire ; et, avant tout, ce que l'app dit d'elle-même quand elle
 * ne peut pas fabriquer (Blender introuvable, l'app qui ne fabrique plus) : les bandeaux que donne le menu.
 */
export function Creer() {
  const naviguer = useNavigate();
  // La demande tapée se garde à chaque frappe : un rechargement, une autre page puis celle-ci la rendent telle quelle.
  const [besoin, setBesoin, effacerBrouillon] = useBrouillon(
    BROUILLONS.creer,
    "",
  );
  const [styles, setStyles] = useState<StyleResume[] | null>(null);
  const [styleId, setStyleId] = useState<number | null>(null);
  const [attente, setAttente] = useState<LotResume[]>([]);
  const [bandeaux, setBandeaux] = useState<BandeauApi[]>([]);
  const [erreur, setErreur] = useState<string | null>(null);
  // La demande refusée (trop longue) : dit sous son champ.
  const [refusDemande, setRefusDemande] = useState<string | null>(null);
  // Ce qui a échoué : l'envoi de la demande (« Réessayer » la renvoie telle quelle) ou la lecture de l'écran.
  const [envoiRate, setEnvoiRate] = useState(false);
  const projetCree = useRef<{
    id: number;
    besoin: string;
    styleId: number;
  } | null>(null);
  const [occupe, setOccupe] = useState(false);
  // Le prix de la demande, avant le clic : l'API le dit pour la phrase tapée et le style choisi (en simulé « simulé,
  // gratuit », en réel le prix au plus d'un appel à Claude). Sans lui, le bouton ne dit pas de prix inventé.
  const [estimation, setEstimation] = useState<EstimationProposition | null>(
    null,
  );

  useEffect(() => {
    if (styleId === null) return;
    const controle = new AbortController();
    const minuteur = window.setTimeout(
      () => {
        api<EstimationProposition>("/lots/estimation-proposition", {
          method: "POST",
          body: JSON.stringify({ besoin: besoin.trim(), style_id: styleId }),
          signal: controle.signal,
        })
          .then(setEstimation)
          .catch(() => {
            if (!controle.signal.aborted) setEstimation(null);
          });
      },
      besoin ? 300 : 0,
    );
    return () => {
      window.clearTimeout(minuteur);
      controle.abort();
    };
  }, [besoin, styleId]);

  // Les bandeaux suivent l'app sans recharger la page : ils se relisent comme le menu. Sans réponse, l'accueil
  // garde ce qu'il montrait : le formulaire ne dépend pas d'eux.
  const lireBandeaux = useCallback(() => {
    api<Menu>("/menu")
      // Une demande d'accès d'un appareil se montre sous l'en-tête, sur chaque page : l'accueil ne la répète pas.
      .then((m) =>
        setBandeaux((m.bandeaux ?? []).filter((b) => !estDemandeDAcces(b))),
      )
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    lireBandeaux();
    return surChangementEtPeriodique(lireBandeaux);
  }, [lireBandeaux]);

  const charger = useCallback(async () => {
    try {
      const [s, l] = await Promise.all([
        api<Styles>("/styles"),
        api<Lots>("/lots?groupe=a_toi"),
      ]);
      const prets = s.styles.filter((x) => x.etat === "valide");
      setStyles(prets);
      setStyleId((courant) => courant ?? prets[0]?.id ?? null);
      setAttente(l.lots.slice(0, MONTRES));
      setErreur(null);
    } catch (e) {
      setErreur(messageErreur(e));
      setEnvoiRate(false);
    }
  }, []);

  useEffect(() => {
    charger();
  }, [charger]);

  /** « Proposer les objets », et « Réessayer » après un échec de l'envoi : la même demande repart, sans rien
   *  retaper. Le projet qu'un essai précédent a déjà créé pour cette demande sert de nouveau : il n'est pas créé
   *  deux fois quand seule la demande de liste avait échoué. */
  const envoyer = async () => {
    const demande = besoin.trim();
    if (!demande || styleId === null || occupe) return;
    setOccupe(true);
    setErreur(null);
    try {
      let cree = projetCree.current;
      if (!cree || cree.besoin !== demande || cree.styleId !== styleId) {
        const lot = await api<EnTeteLot>("/lots", {
          method: "POST",
          body: JSON.stringify({ besoin: demande, style_id: styleId }),
        });
        cree = { id: lot.id, besoin: demande, styleId };
        projetCree.current = cree;
      }
      await api(`/lots/${cree.id}/proposition`, { method: "POST" });
      // La demande a servi : son brouillon s'efface.
      effacerBrouillon();
      signalerChangement();
      naviguer(adresseProjet(cree.id, "brief"));
    } catch (err) {
      const sousLaDemande = champsRefuses(err).besoin;
      if (sousLaDemande) setRefusDemande(sousLaDemande);
      else {
        setErreur(messageErreur(err));
        setEnvoiRate(true);
      }
      setOccupe(false);
    }
  };

  const proposer = (e: FormEvent) => {
    e.preventDefault();
    void envoyer();
  };

  const sansStyle = styles !== null && styles.length === 0;

  return (
    <div className="creer">
      {bandeaux.map((b) =>
        b.id === "ne_fabrique_plus" ? (
          <NeFabriquePlus
            key={b.id}
            texte={b.texte}
            actions={b.actions}
            onFait={lireBandeaux}
          />
        ) : (
          <Bandeau
            key={b.id}
            texte={b.texte}
            actions={b.actions}
            ton="erreur"
            role="status"
            onFait={lireBandeaux}
          />
        ),
      )}
      {attente.length > 0 ? (
        <section aria-labelledby="creer-a-toi" className="creer__a-toi">
          <h2 id="creer-a-toi" className="creer__titre-section">
            À toi de jouer
          </h2>
          <ul role="list" className="creer__projets">
            {attente.map((p) => (
              <li key={p.id}>
                <Link to={p.lien} className="creer__projet">
                  <span className="creer__projet-nom">{nomDuLot(p.nom)}</span>
                  <span className="creer__projet-detail">{p.detail}</span>
                  <span className={`ton ton--${p.ton}`}>{p.statut}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <form
        className="creer__carte"
        onSubmit={proposer}
        aria-labelledby="creer-titre"
      >
        <div>
          <h1 id="creer-titre" className="page-titre">
            Que veux-tu créer ?
          </h1>
          <p className="page-sous-titre">
            Décris-le en une phrase. L'app propose les objets, tu choisis leur
            look, elle fabrique, tu valides.
          </p>
        </div>

        <div className="creer__champ">
          <label htmlFor="creer-besoin" className="creer__etiquette">
            Ta demande
          </label>
          <ZoneDeTexte
            id="creer-besoin"
            className="creer__saisie"
            rows={3}
            large
            max={DEMANDE_MAX}
            valeur={besoin}
            erreur={refusDemande}
            placeholder="Ex. des tonneaux, des caisses et une lanterne pour un petit port de pêche, un peu usés"
            onChange={(v) => {
              setBesoin(v);
              setRefusDemande(null);
            }}
          />
        </div>

        <fieldset className="creer__champ creer__styles" disabled={sansStyle}>
          <legend className="creer__etiquette">Style</legend>
          {styles === null ? (
            <p className="creer__note">Chargement des styles…</p>
          ) : null}
          {sansStyle ? (
            <p className="creer__note">
              Aucun style prêt.{" "}
              <Link to="/styles">Crée ou valide un style</Link> pour commencer.
            </p>
          ) : null}
          <div
            className="creer__liste-styles"
            role="radiogroup"
            aria-label="Style"
          >
            {(styles ?? []).map((s) => (
              <label
                key={s.id}
                className={`creer__style${s.id === styleId ? " creer__style--choisi" : ""}`}
              >
                <input
                  type="radio"
                  name="style"
                  className="visuellement-cache"
                  checked={s.id === styleId}
                  onChange={() => setStyleId(s.id)}
                />
                <span aria-hidden="true" className="creer__palette">
                  {s.palette.slice(0, 5).map((c) => (
                    <i key={c.hex} style={{ background: c.hex }} />
                  ))}
                </span>
                <span className="creer__style-nom">{s.libelle}</span>
                {s.description ? (
                  <span className="creer__style-texte">{s.description}</span>
                ) : null}
              </label>
            ))}
          </div>
        </fieldset>

        {erreur ? (
          <Erreur
            message={erreur}
            onReessayer={occupe ? undefined : envoiRate ? envoyer : charger}
            reessayer={envoiRate ? estimation?.reessayer : undefined}
          />
        ) : null}

        <div className="creer__action">
          <button
            type="submit"
            className="bouton bouton--primaire"
            disabled={!besoin.trim() || styleId === null || occupe}
          >
            {occupe
              ? "Préparation…"
              : `${estimation?.proposer ?? "Proposer les objets"} →`}
          </button>
          <span className="creer__note">
            L'app lit ta phrase et te propose une liste d'objets : tu la valides
            à l'étape suivante.
          </span>
        </div>
      </form>
    </div>
  );
}
