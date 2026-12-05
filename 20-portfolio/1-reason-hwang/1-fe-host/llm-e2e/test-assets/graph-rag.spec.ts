import { readFileSync } from "node:fs";
import path from "node:path";
import { registerCanvasCases } from "./register-canvas-cases";

type Question = {
  id: string;
  group: string;
  prompt: string;
  asOf: string;
  forms?: string[];
  required: { accession: string; quote: string }[];
} & ({ expected: string } | { criteria: string[] });

const isGemmaHoldout = process.env.SEC_PILOT_GEMMA_HOLDOUT === "1";
const questionFile = isGemmaHoldout ? "gemma-graph-holdout.json" : [
  ["SEC_PILOT_ENTERPRISE", "industry-enterprise-chain-gold.json"],
  ["SEC_PILOT_CONFIRMATION", "industry-confirmation-gold.json"],
].find(([flag]) => process.env[flag] === "1")?.[1] ?? "industry-pilot-gold.json";
const questions: Question[] = JSON.parse(readFileSync(
  path.join(__dirname, "../../../assets/sec-modeling", questionFile), "utf8",
));
const cases = questions.map(question => {
  const filingTypes = isGemmaHoldout && question.forms?.length ? ` ${question.forms.join(", ")}만 사용.` : "";
  const criteria = "criteria" in question ? question.criteria : [question.expected];
  return {
    id: question.id,
    groupId: question.group,
    prompt: `${question.prompt} (제출일 기준 ${question.asOf}, 각 기업의 해당 시점 최신 공시 우선.${filingTypes} 공시별 근거를 인용해 줘.)`,
    criteria: [...criteria, ...question.required.map(item => `${item.accession} · ${item.quote}`)],
  };
});

const starter = {
  id: "pilot-starter", groupId: "development", starterGroup: "SEC 그래프로 보는 기업 관계",
  prompt: "SEC 어휘 그래프 파일럿에서 HBM과 반도체 제조 장비의 공급망 의존을 공시로 비교해줘. 직접 거래 관계와 공통 제품 언급을 구분해줘.",
  criteria: ["메모리와 장비 발행사의 원문을 열고 명시적 거래와 공통 제품 언급을 구분한다."],
};

registerCanvasCases(process.env.SEC_PILOT_STARTER_ONLY === "1" ? [starter] : cases, [
  "요청 기준일까지 공개된 원문으로 주장과 관계 방향을 확인한다.",
  "근거가 부족한 거래나 상대방 신원은 유보한다.",
  "검색 경로와 원문 인용을 확인하고 질문에 대한 실제 답변을 직접 평가한다.",
], true);
