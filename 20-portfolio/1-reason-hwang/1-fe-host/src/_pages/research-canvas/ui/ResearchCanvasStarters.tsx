import { ChevronDown, Pencil } from "lucide-react";

import { researchCanvasStarterGroups, secPilotStarterQuestions } from "../model/starter-groups";

type Props = {
  disabled: boolean;
  secPilotAvailable?: boolean;
  onFillQuestion: (question: string) => void;
};

export function ResearchCanvasStarters({ disabled, onFillQuestion, secPilotAvailable = false }: Props) {
  return (
    <section className="research-canvas-starters" aria-labelledby="research-canvas-starters-title">
      <h2 id="research-canvas-starters-title" tabIndex={-1}>시작 질문</h2>
      <p id="research-canvas-starters-help" className="research-canvas-example-help">예시를 선택해 질문을 채우고, 원하는 내용으로 편집하세요.</p>
      <div className="research-canvas-starter-groups">
        {researchCanvasStarterGroups.map((group, index) => (
          <details key={group.id} open={index === 0}>
            <summary>{group.label}<ChevronDown aria-hidden="true" /></summary>
            <ul>
              {group.questions.filter(question => secPilotAvailable || !secPilotStarterQuestions.includes(question)).map(question => (
                <li key={question}>
                  <button type="button" aria-describedby="research-canvas-starters-help" disabled={disabled} onClick={() => onFillQuestion(question)}>
                    <span>{question}</span><Pencil aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          </details>
        ))}
      </div>
    </section>
  );
}
