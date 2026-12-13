import { cases, commonCriteria } from "./cases";
import fixed from "./fixed.json";
import transfer from "./transfer.json";
import { registerCanvasCases } from "./register-canvas-cases";

const suite = process.env.CANVAS_SUITE;
const additional = [
  "FCFF 12.4621189 USD/주와 민감도", "역산 성장률 4.2214537%",
  "고정 환원율 1871.54164점", "잔여이익 소멸 108.45336 USD/주",
  "52 USD/주와 ±1%p 민감도", "발산 차단, 유효 가격 없음",
  "연속 네 분기 매출, YoY와 SEC 원문", "순현금 가산 11,000원/주와 민감도",
  "7봉 RSI와 마지막 거래일, 차트 설정 일치",
];
const transferChecks = [
  "공시와 종가, 정상화·역산 한계, 비교·반증, 편집 가능한 세 가지 가치",
  "공통 4분기 CFO·현금 설비투자·FCF 마진 및 대안 가설",
  "표준 60억원, 차이 30억원과 주식보상 이중 계산 검증",
];
if (suite && !["fixed", "transfer"].includes(suite)) throw new Error("Unknown CANVAS_SUITE");
registerCanvasCases(suite ? (suite === "fixed" ? fixed : transfer).map((prompt, index) => ({
  id: suite + "-" + String(index + 1).padStart(2, "0"), groupId: suite, prompt,
  criteria: suite === "fixed" ? cases.find(c => c.prompt === prompt)?.criteria ?? [additional[index - 38]] : [transferChecks[index]],
})) : cases, commonCriteria);
