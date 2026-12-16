import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { adresseProjet } from "../../adresses";
import {
  api,
  champsRefuses,
  messageErreur,
  type ChampsRefuses,
} from "../../api/client";
import { signalerChangement } from "../../api/rafraichissement";
import { AttenteAbandonnee, attendreTache } from "../../api/taches";
import type {
  EnTeteLot,
  FaconDeLaLigne,
  ObjetAjoute,
  ObjetLot,
  ObjetsLot,
  StyleResume,
  Styles,
} from "../../api/types";
import {
  BROUILLONS,
  ecrireBrouillon,
  effacerBrouillon,
  lireBrouillon,
} from "../../components/brouillon";
import { ZoneDeTexte } from "../../components/Champ";
import { allerA, allerAuPremierChampEnErreur } from "../../components/champs";
import { Chargement, Erreur, EtatVide } from "../../components/Etats";
import { Fenetre } from "../../components/Fenetre";
import { AjouterObjet } from "./AjouterObjet";
import { BoutonAction } from "./BoutonAction";
import { DemandeClaudeCode } from "./DemandeClaudeCode";
import { TailleObjet } from "./TailleObjet";
import {
  LIBELLES_VOIES,
  pluriel,
  texteDimensions,
  texteResume,
} from "./commun";

interface Props {
  lotId: number;
  /** Le lot a changé (champs, liste, choix) : l'en-tête se relit. */
  onChangement: () => void;
}

/** Projet · 1 Objets : la demande et le style repris de Créer ; Claude propose la liste, l'app choisit comment
 *  fabriquer chaque objet, tu coches. */
export function Brief({ lotId, onChangement }: Props) {
  const naviguer = useNavigate();
  const [lot, setLot] = useState<EnTeteLot | null>(null);
  const [styles, setStyles] = useState<StyleResume[]>([]);
  const [objets, setObjets] = useState<ObjetsLot | null>(null);
  const [besoin, setBesoin] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);
  const [alerte, setAlerte] = useState<string | null>(null);
  // Un refus se dit là où l'on a agi : sous le champ en cause (« besoin »), près de « Proposer la liste »,
  // de « Choisir les looks », ou sous la ligne de l'objet ; la page y descend.
  const [champs, setChamps] = useState<ChampsRefuses>({});
  const [refusDemande, setRefusDemande] = useState<string | null>(null);
  const [refusValider, setRefusValider] = useState<string | null>(null);
  const [refusLigne, setRefusLigne] = useState<{
    id: number;
    texte: string;
  } | null>(null);
  const [refusVu, setRefusVu] = useState(0);
  const refDemande = useRef<HTMLElement>(null);
  const refRefus = useRef<HTMLParagraphElement>(null);
  const [occupe, setOccupe] = useState(false);
  const [demande, setDemande] = useState<ObjetLot | null>(null);
  /** L'objet dont la case pose d'abord sa question (un objet lancé qu'on décoche, un projet dont l'essai est
   *  accepté) : elle est à l'écran. */
  const [aConfirmer, setAConfirmer] = useState<ObjetLot | null>(null);
  /** La fenêtre « + Ajouter un objet », et celle de la taille d'un objet. */
  const [ajoutOuvert, setAjoutOuvert] = useState(false);
  const [tailleDe, setTailleDe] = useState<ObjetLot | null>(null);
  /** Un objet ajouté une fois la liste validée : il est au Look, où ses looks se préparent. */
  const [ajouteAuLook, setAjouteAuLook] = useState<string | null>(null);
  const attente = useRef<AbortController | null>(null);
  // La demande déjà envoyée, et l'enregistrement en cours : la proposition l'attend et ne renvoie rien en double.
  const envoye = useRef({ besoin: "" });
  const sauvegarde = useRef<Promise<unknown>>(Promise.resolve());

  const changer = useCallback(() => {
    onChangement();
    signalerChangement();
  }, [onChangement]);

  const suivre = useCallback(
    async (tacheId: number) => {
      attente.current?.abort();
      const controle = new AbortController();
      attente.current = controle;
      setOccupe(true);
      try {
        const t = await attendreTache(tacheId, undefined, {
          signal: controle.signal,
        });
        if (t.etat !== "terminee")
          setAlerte(t.erreur ?? `La proposition est ${t.etat}.`);
        setObjets(
          await api<ObjetsLot>(`/lots/${lotId}/objets`, {
            signal: controle.signal,
          }),
        );
        setLot(
          await api<EnTeteLot>(`/lots/${lotId}`, { signal: controle.signal }),
        );
        changer();
      } catch (e) {
        if (e instanceof AttenteAbandonnee || controle.signal.aborted) return;
        setAlerte(messageErreur(e));
      } finally {
        if (!controle.signal.aborted) setOccupe(false);
      }
    },
    [lotId, changer],
  );

  const charger = useCallback(async () => {
    try {
      const [l, s, o] = await Promise.all([
        api<EnTeteLot>(`/lots/${lotId}`),
        api<Styles>("/styles"),
        api<ObjetsLot>(`/lots/${lotId}/objets`),
      ]);
      setLot(l);
      // Une demande tapée et pas encore enregistrée (page rechargée, quittée) revient telle quelle, tant que la liste
      // n'est pas validée.
      const brouillon = lireBrouillon<string>(BROUILLONS.demande(lotId));
      setBesoin(brouillon !== null && !l.liste_validee ? brouillon : l.besoin);
      // La liste validée, la demande ne change plus : un brouillon d'avant ne sert plus.
      if (l.liste_validee) effacerBrouillon(BROUILLONS.demande(lotId));
      envoye.current = { besoin: l.besoin };
      setStyles(s.styles);
      setObjets(o);
      setErreur(null);
      // Une proposition partie avant (écran quitté, rechargé) : on reprend son suivi.
      if (
        o.proposition &&
        (o.proposition.etat === "en_attente" ||
          o.proposition.etat === "en_cours")
      )
        suivre(o.proposition.id);
      else if (o.proposition?.etat === "echouee")
        setAlerte(o.proposition.erreur ?? "La dernière proposition a échoué.");
    } catch (e) {
      setErreur(messageErreur(e));
    }
  }, [lotId, suivre]);

  useEffect(() => {
    charger();
    return () => attente.current?.abort();
  }, [charger]);

  const enregistrer = (champs: { besoin?: string; style_id?: number }) => {
    envoye.current = {
      ...envoye.current,
      ...Object.fromEntries(
        Object.entries(champs).filter(([k]) => k !== "style_id"),
      ),
    };
    const envoi = sauvegarde.current
      .catch(() => undefined)
      .then(() =>
        api<EnTeteLot>(`/lots/${lotId}`, {
          method: "PATCH",
          body: JSON.stringify(champs),
        }),
      )
      .then((l) => {
        setLot(l);
        // La demande enregistrée : son brouillon a servi.
        if (champs.besoin !== undefined)
          effacerBrouillon(BROUILLONS.demande(lotId));
        changer();
      });
    sauvegarde.current = envoi;
    return envoi;
  };

  /** La demande tapée : gardée en brouillon à chaque frappe. */
  const taperBesoin = (v: string) => {
    setBesoin(v);
    ecrireBrouillon(BROUILLONS.demande(lotId), v);
  };

  /** Un objet ajouté : l'étape Objets relue ; la liste validée, il est au Look, et l'écran le dit. */
  const ajoute = (vue: ObjetAjoute, nom: string) => {
    setAjoutOuvert(false);
    setObjets(vue);
    setAjouteAuLook(vue.ajoute.tache_id !== null ? nom : null);
    changer();
  };

  const relire = useCallback(async () => {
    setObjets(await api<ObjetsLot>(`/lots/${lotId}/objets`));
    changer();
  }, [lotId, changer]);

  /** Un refus de la demande (un champ, ou « Proposer la liste ») : sous le champ, sinon près du bouton. */
  const refuserDemande = (e: unknown) => {
    const sousLesChamps = champsRefuses(e);
    setChamps(sousLesChamps);
    setRefusDemande(
      Object.keys(sousLesChamps).length > 0 ? null : messageErreur(e),
    );
    setRefusVu((n) => n + 1);
  };

  const enregistrerChamp = async (aEnvoyer: {
    besoin?: string;
    style_id?: number;
  }) => {
    try {
      await enregistrer(aEnvoyer);
      setChamps((c) => {
        const reste = { ...c };
        for (const k of Object.keys(aEnvoyer)) delete reste[k];
        return reste;
      });
    } catch (e) {
      refuserDemande(e);
    }
  };

  const proposer = async () => {
    if (!lot) return;
    setAlerte(null);
    setRefusDemande(null);
    setOccupe(true);
    try {
      // Ce qui est tapé et pas encore enregistré part avant la demande ; un enregistrement en cours est attendu.
      if (besoin !== envoye.current.besoin) enregistrer({ besoin });
      await sauvegarde.current;
      const { tache_id } = await api<{ tache_id: number }>(
        `/lots/${lotId}/proposition`,
        { method: "POST" },
      );
      // L'étape relit sa liste : elle porte ce que l'app dit en attendant Claude, et le projet son nom du moment.
      setObjets(await api<ObjetsLot>(`/lots/${lotId}/objets`));
      changer();
      await suivre(tache_id);
    } catch (e) {
      refuserDemande(e);
      setOccupe(false);
    }
  };

  const basculer = async (o: ObjetLot, confirme = false) => {
    setAlerte(null);
    // Une case qui pose sa question (un objet lancé qu'on décoche, un projet dont l'essai est accepté) : la question
    // d'abord, rien ne part.
    if (questionDeLaCase(o) && !confirme) {
      setAConfirmer(o);
      return;
    }
    const poser = (retire: boolean) =>
      setObjets(
        (avant) =>
          avant && {
            ...avant,
            objets: avant.objets.map((x) =>
              x.id === o.id ? { ...x, retire } : x,
            ),
          },
      );
    // La case répond tout de suite ; la réponse de l'API (compteur, résumé) suit, ou l'annule.
    poser(!o.retire);
    try {
      setObjets(
        await api<ObjetsLot>(`/lots/${lotId}/objets/${o.id}`, {
          method: "PATCH",
          body: JSON.stringify(
            confirme
              ? { retenu: o.retire, confirme: true }
              : { retenu: o.retire },
          ),
        }),
      );
      changer();
    } catch (e) {
      poser(o.retire);
      setRefusLigne({ id: o.id, texte: messageErreur(e) });
      setRefusVu((n) => n + 1);
    }
  };

  /** La façon choisie sur sa ligne, tant qu'il n'est pas parti à la Fabrication ; au Look, le clic porte le prix
   *  de sa série nouvelle (`corps`), et l'app le refuse s'il a changé. */
  const choisirFacon = async (o: ObjetLot, f: FaconDeLaLigne) => {
    setAlerte(null);
    setRefusLigne(null);
    try {
      setObjets(
        await api<ObjetsLot>(`/lots/${lotId}/objets/${o.id}`, {
          method: "PATCH",
          body: JSON.stringify(f.corps ?? { voie: f.voie }),
        }),
      );
      changer();
    } catch (e) {
      setRefusLigne({ id: o.id, texte: messageErreur(e) });
      setRefusVu((n) => n + 1);
    }
  };

  const valider = async () => {
    if (!objets) return;
    setAlerte(null);
    setRefusValider(null);
    setOccupe(true);
    try {
      // Le prix affiché part avec le clic : l'app refuse le geste s'il a changé (« Le prix a changé »).
      await api<EnTeteLot>(`/lots/${lotId}/valider-brief`, {
        method: "POST",
        body: JSON.stringify(objets.looks.corps ?? {}),
      });
      signalerChangement();
      naviguer(adresseProjet(lotId, "references"));
    } catch (e) {
      // Refusé (un objet coché « à créer », un prix qui a changé…) : dit près du bouton, et la page y descend ; la
      // liste se relit, avec le prix d'aujourd'hui.
      setRefusValider(messageErreur(e));
      setRefusVu((n) => n + 1);
      try {
        setObjets(await api<ObjetsLot>(`/lots/${lotId}/objets`));
      } catch {
        // la liste affichée reste celle d'avant
      }
    } finally {
      setOccupe(false);
    }
  };

  // Un refus : la page descend jusqu'au premier champ en cause (le focus y va), sinon jusqu'au refus dit près du
  // geste.
  useEffect(() => {
    if (!refusVu) return;
    if (!allerAuPremierChampEnErreur(refDemande.current ?? document))
      allerA(refRefus.current);
  }, [refusVu]);

  const fermerDemande = useCallback(() => setDemande(null), []);
  const fermerAjout = useCallback(() => setAjoutOuvert(false), []);
  const fermerTaille = useCallback(() => setTailleDe(null), []);
  const fermerConfirmation = useCallback(() => setAConfirmer(null), []);
  const voieChangee = useCallback(async () => {
    setObjets(await api<ObjetsLot>(`/lots/${lotId}/objets`));
    changer();
  }, [lotId, changer]);

  if (erreur) return <Erreur message={erreur} onReessayer={charger} />;
  if (!lot || !objets) return <Chargement />;

  const resume = objets.resume;
  // La liste validée, le projet est lancé : sa demande, son style et sa liste ne changent plus (ses looks en
  // dépendent). L'API le dit, d'après ses objets : l'étape du projet ne le dit pas toujours.
  const lance = lot.liste_validee;
  const aDesObjets = objets.objets.length > 0;
  // Tant que Claude n'a pas répondu, l'API donne ce que l'étape dit (« Claude écrit ta liste… »), et rien d'autre
  // ne parle d'une liste qui n'existe pas encore.
  const texteAttente = objets.proposition?.texte ?? null;

  return (
    <div className="brief">
      <section
        ref={refDemande}
        aria-labelledby="brief-titre"
        className="brief__panneau brief__panneau--champs"
      >
        <div>
          <h2 id="brief-titre" className="brief__titre">
            Ta demande et ton style
          </h2>
          <p className="brief__texte">
            {lance
              ? "La liste est validée : sa demande et son style ne changent plus."
              : "Repris de Créer : change-les si besoin, puis Claude propose la liste d'objets à fabriquer."}
          </p>
        </div>
        <div className="brief__champ">
          <label htmlFor="brief-style">Style</label>
          <select
            id="brief-style"
            className="champ brief__saisie"
            value={lot.style ? String(lot.style.id) : ""}
            disabled={lance}
            onChange={(e) =>
              e.target.value &&
              enregistrerChamp({ style_id: Number(e.target.value) })
            }
          >
            {lot.style ? null : <option value="">Choisis un style</option>}
            {styles.map((s) => (
              <option key={s.id} value={s.id}>
                {s.libelle}
                {s.etat === "brouillon" ? " · brouillon" : ""}
              </option>
            ))}
          </select>
          <p className="brief__aide">
            Le style fixe la palette, les matériaux et les budgets de tout le
            projet. <Link to="/styles">Voir les styles</Link>
          </p>
        </div>
        <div className="brief__champ">
          <label htmlFor="brief-besoin">Ta demande</label>
          <ZoneDeTexte
            id="brief-besoin"
            rows={4}
            className="brief__saisie"
            large
            max={4000}
            valeur={besoin}
            readOnly={lance}
            erreur={champs.besoin}
            onChange={taperBesoin}
            onBlur={() =>
              besoin !== envoye.current.besoin && enregistrerChamp({ besoin })
            }
          />
        </div>
        {lance ? null : (
          <button
            type="button"
            className="bouton"
            onClick={proposer}
            disabled={occupe}
          >
            <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
              <path
                d="M13 3 V6.5 H9.5 M12.6 6.2 A5 5 0 1 0 13 9.5"
                style={{
                  fill: "none",
                  stroke: "currentColor",
                  strokeWidth: 1.6,
                  strokeLinecap: "round",
                  strokeLinejoin: "round",
                }}
              />
            </svg>
            {objets.proposer}
          </button>
        )}
        {refusDemande ? (
          <p ref={refRefus} role="alert" className="refus-du-geste">
            {refusDemande}
          </p>
        ) : null}
        {texteAttente ? (
          <p role="status" className="brief__progression">
            {texteAttente}
          </p>
        ) : null}
      </section>

      {texteAttente && !aDesObjets ? null : (
        <section
          aria-labelledby="liste-titre"
          className="brief__panneau brief__panneau--liste"
        >
          <div className="brief__liste-entete">
            <h2 id="liste-titre" className="brief__titre brief__titre--liste">
              Liste proposée
            </h2>
            <span className="secondaire">
              {pluriel(resume.retenus, "objet retenu", "objets retenus")}
            </span>
            <span className="brief__espace" />
            <button
              type="button"
              className="bouton bouton--petit"
              onClick={() => setAjoutOuvert(true)}
            >
              {objets.ajout.texte}
            </button>
          </div>
          <p className="brief__texte">
            Claude décrit chaque objet, puis l'app choisit comment le fabriquer
            : repris de ta bibliothèque s'il y est déjà, par script quand un
            script sait le construire, sinon par IA. Un objet qu'aucun script ne
            sait construire est « À créer ».
          </p>
          {objets.simule ? (
            <p className="brief__simule">
              <span className="pastille pastille--neutre">simulé</span> Liste
              simulée : Claude est en mode simulé (Réglages). Ces objets servent
              à essayer l'écran.
            </p>
          ) : null}
          {alerte ? (
            <div role="alert" className="brief__alerte">
              {alerte}
            </div>
          ) : null}
          {/* Une liste reproposée qui ferait perdre un choix attend la réponse : rien ne change avant. */}
          {objets.reproposition ? (
            <div role="alert" className="brief__reproposition">
              <p>{objets.reproposition.texte}</p>
              <div className="brief__reproposition-actions">
                {objets.reproposition.actions.map((a, i) => (
                  <BoutonAction
                    key={a.texte}
                    action={a}
                    className={
                      i === 0
                        ? "bouton bouton--primaire bouton--petit"
                        : "bouton bouton--petit"
                    }
                    onFait={() => void relire()}
                    onErreur={(m) => setAlerte(m)}
                  />
                ))}
              </div>
            </div>
          ) : null}
          {ajouteAuLook ? (
            <p role="status" className="brief__progression">
              « {ajouteAuLook} » est au Look : ses looks se préparent.{" "}
              <Link to={adresseProjet(lotId, "references")}>Le voir</Link>
            </p>
          ) : null}

          {aDesObjets ? (
            <ul
              role="list"
              aria-label="Objets proposés"
              className="brief__objets"
            >
              {objets.objets.map((o) => (
                <li
                  key={o.id}
                  className={`brief__objet${o.retire ? " brief__objet--retire" : ""}`}
                >
                  {/* Au doigt, la case se touche dans une zone de 44 px autour de son dessin. */}
                  <label className="brief__case-zone">
                    <input
                      type="checkbox"
                      id={`objet-${o.id}`}
                      className="brief__case"
                      checked={!o.retire}
                      disabled={o.voie === "hors_perimetre"}
                      onChange={() => basculer(o)}
                    />
                  </label>
                  <div className="brief__objet-texte">
                    <label
                      htmlFor={`objet-${o.id}`}
                      className="brief__objet-nom"
                    >
                      {o.nom}
                    </label>
                    {o.marque ? (
                      <span className="pastille pastille--neutre brief__marque">
                        {o.marque}
                      </span>
                    ) : null}
                    {o.description ? (
                      <div className="brief__objet-desc">{o.description}</div>
                    ) : null}
                    {o.pieces.length > 0 ? (
                      <div className="brief__objet-desc">
                        {pluriel(o.pieces.length, "pièce", "pièces")} :{" "}
                        {o.pieces
                          .map((p) => `${p.nom} (${LIBELLES_VOIES[p.voie]})`)
                          .join(" · ")}
                      </div>
                    ) : null}
                    {o.raison_voie ? (
                      <div className="brief__objet-raison">{o.raison_voie}</div>
                    ) : null}
                    {o.voie === "a_creer" ? (
                      <button
                        type="button"
                        className="brief__lien"
                        onClick={() => setDemande(o)}
                      >
                        Préparer la demande pour Claude Code
                      </button>
                    ) : null}
                    {o.facons?.length ? (
                      <div
                        role="group"
                        aria-label={`Façon de fabriquer ${o.nom}`}
                        className="brief__facons"
                      >
                        <span>
                          {o.voie === "mixte" || o.voie === "cc0"
                            ? "L'app ne sait pas le fabriquer ainsi :"
                            : "Changer de façon :"}
                        </span>
                        {o.facons.map((f) => (
                          <button
                            key={f.voie}
                            type="button"
                            className="bouton bouton--petit"
                            title={f.aide}
                            disabled={f.desactive}
                            onClick={() => choisirFacon(o, f)}
                          >
                            {f.texte}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>
                  <span className={`voie voie--${o.voie}`}>
                    {o.voie_texte ?? LIBELLES_VOIES[o.voie]}
                  </span>
                  <span className="brief__dimensions">
                    <span className="mono">
                      {texteDimensions(o.dimensions)}
                    </span>
                    {o.dimensions?.origine ? (
                      <span className="brief__origine">
                        {o.dimensions.origine}
                      </span>
                    ) : null}
                    {o.changer_taille ? (
                      <button
                        type="button"
                        className="brief__lien"
                        aria-label={`Changer la taille de ${o.nom}`}
                        onClick={() => setTailleDe(o)}
                      >
                        Changer
                      </button>
                    ) : null}
                  </span>
                  {refusLigne?.id === o.id ? (
                    <p
                      ref={refRefus}
                      role="alert"
                      className="refus-du-geste brief__refus-ligne"
                    >
                      {refusLigne.texte}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <EtatVide
              titre="Aucune liste pour l'instant"
              texte="Écris ta demande, puis « Proposer la liste » : Claude propose les objets, l'app choisit comment fabriquer chacun."
            />
          )}

          {aDesObjets ? (
            <div className="brief__pied barre-etape">
              <p className="brief__resume">{texteResume(resume)}</p>
              {refusValider ? (
                <p
                  ref={refRefus}
                  role="alert"
                  className="refus-du-geste brief__refus"
                >
                  {refusValider}
                </p>
              ) : null}
              {objets.looks.vers ? (
                <Link
                  to={objets.looks.vers}
                  className="bouton bouton--primaire"
                >
                  {objets.looks.texte} →
                </Link>
              ) : (
                <button
                  type="button"
                  className="bouton bouton--primaire"
                  onClick={valider}
                  disabled={
                    occupe ||
                    resume.retenus === 0 ||
                    Boolean(objets.looks.desactive)
                  }
                >
                  {objets.looks.texte} →
                </button>
              )}
            </div>
          ) : null}
        </section>
      )}

      <DemandeClaudeCode
        lotId={lotId}
        objet={demande}
        onFermer={fermerDemande}
        onVoieChangee={voieChangee}
      />
      <AjouterObjet
        lotId={lotId}
        ouverte={ajoutOuvert}
        ajout={objets.ajout}
        onFermer={fermerAjout}
        onAjoute={ajoute}
      />
      <TailleObjet
        lotId={lotId}
        objet={tailleDe}
        onFermer={fermerTaille}
        onChangee={(vue) => {
          setTailleDe(null);
          setObjets(vue);
          changer();
        }}
      />
      {/* La question d'une case (un objet lancé décoché, l'essai accepté), avant que rien ne parte. */}
      <Fenetre
        ouverte={aConfirmer !== null}
        titre={gesteDeLaCase(aConfirmer)}
        onFermer={fermerConfirmation}
      >
        <div className="fenetre-lot__corps">
          <p>{aConfirmer ? questionDeLaCase(aConfirmer) : null}</p>
        </div>
        <div className="fenetre-lot__pied">
          <span className="fenetre-lot__espace" />
          <button type="button" className="bouton" onClick={fermerConfirmation}>
            Annuler
          </button>
          <button
            type="button"
            className="bouton bouton--primaire"
            onClick={() => {
              const o = aConfirmer;
              setAConfirmer(null);
              if (o) void basculer(o, true);
            }}
          >
            {gesteDeLaCase(aConfirmer)}
          </button>
        </div>
      </Fenetre>
    </div>
  );
}

/** Ce que la case d'un objet demande avant de changer : décocher un objet lancé le retire du projet (la question dit
 *  ce qui est perdu) ; dans un projet dont l'essai est accepté, le recocher l'y remet. null : elle change sans
 *  question. */
function questionDeLaCase(o: ObjetLot): string | null {
  return o.retire ? o.confirmation_remise : o.confirmation_retrait;
}

/** Le geste que fait la case, dit par le titre de sa question et par son bouton. */
function gesteDeLaCase(o: ObjetLot | null): string {
  return o?.retire ? "Remettre dans le projet" : "Retirer du projet";
}
