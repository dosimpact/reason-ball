import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

import { representativeQuestions, researchCanvasStarterGroups, secPilotStarterQuestions } from "../model/starter-groups";

type Props = {
  disabled: boolean;
  secPilotAvailable?: boolean;
  onFillQuestion: (question: string) => void;
  topicExamples?: ReactNode;
};

export function ResearchCanvasStarters({ disabled, onFillQuestion, secPilotAvailable = false, topicExamples }: Props) {
  function renderQuestion(question: string) {
    return (
      <li key={question}>
        <button type="button" disabled={disabled} onClick={() => onFillQuestion(question)}>
          <span>{question}</span>
          <span className="research-canvas-example-action">질문에 넣기</span>
        </button>
      </li>
    );
  }

  return (
    <section className="research-canvas-starters" aria-labelledby="research-canvas-starters-title">
      <h2 id="research-canvas-starters-title">시작 질문</h2>
      <ul className="research-canvas-representative-questions" aria-label="대표 질문">
        {representativeQuestions.map(renderQuestion)}
      </ul>
      <div className="research-canvas-home-resources">
        <details className="research-canvas-more-examples">
          <summary>시작 질문 더 보기<ChevronDown aria-hidden="true" /></summary>
          <div className="research-canvas-starter-groups">
            {researchCanvasStarterGroups.map(group => (
              <details key={group.id}>
                <summary>{group.label}<ChevronDown aria-hidden="true" /></summary>
                <ul>
                  {group.questions.filter(question => !representativeQuestions.includes(question)
                    && (secPilotAvailable || !secPilotStarterQuestions.includes(question))).map(renderQuestion)}
                </ul>
              </details>
            ))}
          </div>
        </details>
        {topicExamples && (
          <details className="research-canvas-more-examples">
            <summary id="research-canvas-workbooks-title">주제별 캔버스<ChevronDown aria-hidden="true" /></summary>
            {topicExamples}
          </details>
        )}
      </div>
    </section>
  );
}
