const headerLabels: Record<string, string> = {
  RevenueFromContractWithCustomerExcludingAssessedTax: "매출", Revenues: "매출",
  OperatingIncomeLoss: "영업이익", NetIncomeLoss: "순이익", EarningsPerShareDiluted: "희석 주당순이익",
  quarterlySource: "분기 수치 출처", netIncome: "순이익", dilutedEps: "희석 주당순이익",
  fiscalYear: "회계연도", fiscalQuarter: "회계분기", periodStart: "기간 시작일", periodEnd: "기간 종료일",
  year: "연도", quarter: "분기", filingUrl: "공시 원문", filed: "제출일", form: "공시 유형",
  revenueBillions: "매출 (십억)", operatingIncomeBillions: "영업이익 (십억)",
  operatingMarginPct: "영업이익률 (%)", operatingIncome: "영업이익",
  revenue: "매출", value: "값", yoy: "전년 동기 대비", yoyPct: "전년 동기 대비 (%)",
  date: "관측일", unit: "단위", sourceUrl: "출처", accession: "접수번호",
};

/** Translate known field names at render time only. Keep authored labels and units intact. */
export function fieldLabel(key: string): string {
  return Object.hasOwn(headerLabels, key) ? headerLabels[key] : key;
}
