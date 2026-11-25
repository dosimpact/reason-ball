import { researchCanvasStarterGroups } from "../model/starter-groups";

type Props = {
  disabled: boolean;
  onRun: (question: string) => void;
};

export function ResearchCanvasStarters({ disabled, onRun }: Props) {
  return (
    <section className="research-canvas-starters" aria-label="시작 질문">
      <h2>시작 질문</h2>
      {researchCanvasStarterGroups.map((group, index) => (
        <details key={group.id} open={index === 0}>
          <summary>{group.label}</summary>
          <ul>
            {group.questions.map(question => (
              <li key={question}>
                <button type="button" disabled={disabled} onClick={() => onRun(question)}>{question}</button>
              </li>
            ))}
          </ul>
        </details>
      ))}
    </section>
  );
}
