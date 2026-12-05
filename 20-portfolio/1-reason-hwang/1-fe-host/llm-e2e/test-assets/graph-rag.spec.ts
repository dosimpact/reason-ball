import { readFileSync } from "node:fs";
import path from "node:path";
import { registerCanvasCases } from "./register-canvas-cases";

type Question = {
  id: string;
  group: string;
  prompt: string;
  asOf: string;
  expected: string;
  required: { accession: string; quote: string }[];
};

const questions: Question[] = JSON.parse(readFileSync(
  path.join(__dirname, "../../../assets/sec-modeling/industry-pilot-gold.json"), "utf8",
));
const cases = questions.map(question => ({
  id: question.id,
  groupId: question.group,
  prompt: `${question.prompt} (제출일 기준 ${question.asOf}, 각 기업의 해당 시점 최신 공시 우선. 공시별 근거를 인용해 줘.)`,
  criteria: [question.expected, ...question.required.map(item => `${item.accession} · ${item.quote}`)],
}));

registerCanvasCases(cases, [
  "요청 기준일까지 공개된 원문으로 주장과 관계 방향을 확인한다.",
  "근거가 부족한 거래나 상대방 신원은 유보한다.",
  "검색 경로와 원문 인용을 확인하고 질문에 대한 실제 답변을 직접 평가한다.",
], true);
