import { ArrowUpRight, ChevronDown } from "lucide-react";

import { researchCanvasStarterGroups, secPilotStarterQuestions } from "../model/starter-groups";

type Props = {
  disabled: boolean;
  secPilotAvailable?: boolean;
  onRun: (question: string) => void;
};

export function ResearchCanvasStarters({ disabled, onRun, secPilotAvailable = false }: Props) {
  return (
    <section className="research-canvas-starters" aria-labelledby="research-canvas-starters-title">
      <h2 id="research-canvas-starters-title" tabIndex={-1}>시작 질문</h2>
      <div className="research-canvas-starter-groups">
        {researchCanvasStarterGroups.map((group, index) => (
          <details key={group.id} open={index === 0}>
            <summary>{group.label}<ChevronDown aria-hidden="true" /></summary>
            <ul>
              {group.questions.filter(question => secPilotAvailable || !secPilotStarterQuestions.includes(question)).map(question => (
                <li key={question}>
                  <button type="button" disabled={disabled} onClick={() => onRun(question)}>
                    <span>{question}</span><ArrowUpRight aria-hidden="true" />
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
