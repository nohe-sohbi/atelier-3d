import { Fenetre } from "./Fenetre";
import { QUESTION_DE_SORTIE } from "./gardeDeSortie";
import "./QuitterSansPerdre.css";

interface Question {
  /** Ce qui n'est pas enregistré, et ce que deviennent les changements selon la réponse. */
  texte: string;
  /** L'enregistrement est en cours : « Enregistrer » ne se clique pas deux fois. */
  occupe?: boolean;
  onEnregistrer: () => void;
  onAbandonner: () => void;
  onRester: () => void;
}

/** La question, dans une fenêtre déjà ouverte (« Modifier », « Nouveau style ») : son texte, puis « Rester »,
 *  « Abandonner » et « Enregistrer ». */
export function ContenuQuestionDeSortie({
  texte,
  occupe,
  onEnregistrer,
  onAbandonner,
  onRester,
}: Question) {
  return (
    <>
      <div className="question-de-sortie">
        <p className="question-de-sortie__question">{QUESTION_DE_SORTIE}</p>
        <p>{texte}</p>
      </div>
      <div className="question-de-sortie__pied">
        <button type="button" className="bouton" onClick={onRester}>
          Rester
        </button>
        <button type="button" className="bouton" onClick={onAbandonner}>
          Abandonner
        </button>
        <button
          type="button"
          className="bouton bouton--primaire"
          onClick={onEnregistrer}
          disabled={occupe}
        >
          Enregistrer
        </button>
      </div>
    </>
  );
}

/** La question, dans sa propre fenêtre, avant de quitter une page (Réglages) ; la fermer, c'est rester. */
export function QuestionDeSortie({
  ouverte,
  ...question
}: Question & { ouverte: boolean }) {
  return (
    <Fenetre
      ouverte={ouverte}
      titre="Des changements ne sont pas enregistrés"
      onFermer={question.onRester}
    >
      <ContenuQuestionDeSortie {...question} />
    </Fenetre>
  );
}
