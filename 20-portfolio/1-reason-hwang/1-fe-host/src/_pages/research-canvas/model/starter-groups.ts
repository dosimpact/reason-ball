export type ResearchCanvasStarterGroup = {
  id: string;
  label: string;
  questions: string[];
};

export const secPilotStarterQuestions = [
  "SEC 어휘 그래프 파일럿에서 AI 데이터센터의 전력·냉각에 관여하는 기업을 찾아줘. 공시 링크와 근거 문장을 캔버스에 표로 정리해줘.",
  "SEC 어휘 그래프 파일럿에서 HBM과 반도체 제조 장비의 공급망 의존을 공시로 비교해줘. 직접 거래 관계와 공통 제품 언급을 구분해줘.",
];

const quarterlyRevenueQuestion = "AAPL 분기 매출을 표로 보여줘";
const stockRsiQuestion = "NVDA 최근 3개월 주가와 RSI를 보여줘";
const policyRateQuestion = "FRED 미국 기준금리 추이를 보여줘";

export const representativeQuestions = [quarterlyRevenueQuestion, stockRsiQuestion, policyRateQuestion];

export const researchCanvasStarterGroups: ResearchCanvasStarterGroup[] = [
  {
    id: "company-filings",
    label: "기업과 SEC 공시",
    questions: [
      "NVDA에 대해서 소개하는 캔버스 만들어주세요.",
      quarterlyRevenueQuestion,
      "MSFT의 주요 사업과 최근 3개 회계연도 매출·영업이익률을 담은 기업 소개 캔버스를 만들어 줘.",
      "AAPL의 최근 4개 공시 분기 순이익을 SEC 자료로 표에 정리하고 분기 말과 공시 링크를 보여줘.",
    ],
  },
  {
    id: "sec-graph",
    label: "SEC 그래프로 보는 기업 관계",
    questions: [
      "AAPL과 NVDA의 10-K 그래프에서 공급업체 의존 위험을 찾아줘. 회사별 근거 문장과 공시 링크를 담은 비교표를 캔버스에 만들어줘.",
      "NVDA의 10-K 그래프에서 이름이 명시된 고객사나 공급사를 찾아줘. 어떤 관계인지 원문으로 확인하고 익명으로만 언급된 회사는 따로 표시해줘.",
      "AAPL의 주요 공급업체 수와 NVDA의 초과 재고 구매 의무 금액은 각각 얼마야? 두 회사의 10-K 그래프에서 XBRL 수치를 찾아 지표의 뜻·값·단위·기준일·공시 링크를 캔버스에 표로 정리해줘.",
      ...secPilotStarterQuestions,
    ],
  },
  {
    id: "price-and-volume",
    label: "주가·기술지표·거래량",
    questions: [
      stockRsiQuestion,
      "SPY 최근 52개 완료 주봉의 주가를 캔들 차트로 보여줘.",
      "삼성전자에서 거래량이 몰린 지지·저항 가격대를 찾고 주봉으로도 확인할 수 있게 해 줘.",
      "AAPL 최근 60거래일 주가와 거래량을 같은 기간의 차트로 보여줘.",
    ],
  },
  {
    id: "macro",
    label: "금리·유동성·경기순환",
    questions: [
      policyRateQuestion,
      "글로벌 유동성 대시보드 만들어줘",
      "최근 13주 연준 순유동성 변화를 보여주고, 어떤 항목이 변화에 가장 크게 기여했는지 비교해 줘.",
      "미국 OECD 경기선행지수와 내가 매달 기록하는 경기 판단을 비교할 체크리스트를 만들어 줘.",
      "FRED의 미국 10년 만기 국채 수익률(DGS10)을 선 그래프로 보여주고 마지막 관측일을 표시해 줘.",
    ],
  },
  {
    id: "inflation",
    label: "미국 물가와 가격 전가",
    questions: [
      "미국 물가 모니터를 만들어줘. CPI·근원 CPI·PCE·근원 PCE의 최근 발표와 3년 추이를 전년동월비와 전월비로 바꿔 보고 싶어.",
      "미국에서 원가 상승이 소비자 가격과 임금까지 번졌어? 원유·생산자 가격, 기업의 가격 설문, 상품·서비스 물가와 임금을 비교해줘.",
      "시장이 보는 기대인플레이션과 앞으로 PCE 상승률이 2.5%를 넘을 확률은 최근 어떻게 움직였어?",
    ],
  },
  {
    id: "commodities",
    label: "원자재·석유 산업",
    questions: [
      "CFTC 보고서에서 금·은·구리 선물의 최근 4주 순포지션과 참여자별 전주 대비 변화를 보여줘.",
      "원유가 시추 현장에서 정유소와 소비자까지 어떻게 이동하는지 배관과 유조선별로 정리해 줘.",
      "FRED의 WTI 현물 가격(DCOILWTICO)을 선 그래프로 보여주고 관측일과 배럴당 달러 단위를 표시해 줘.",
      "FRED의 구리 가격(PCOPPUSDM)을 월별 선 그래프로 보여주고 톤당 달러 단위를 표시해 줘.",
    ],
  },
  {
    id: "valuation",
    label: "밸류에이션·퀄리티 투자",
    questions: [
      "밸류에이션 가정을 바꾸는 폭포 차트를 만들어 줘",
      "AAPL의 최근 완료 종가와 SEC에 보고된 최근 4개 연속 분기 희석 EPS를 사용해 TTM PER을 보여줘.",
      "Tiger Cub의 투자 방식과 퀄리티 투자 원칙을 비교하고 Fundsmith의 공시 보유 종목도 보여줘.",
      "가상의 EPS를 5달러, 목표 PER을 20배로 두고 두 값을 바꿨을 때 적정 주가가 어떻게 변하는지 보여주는 캔버스를 만들어 줘.",
    ],
  },
  {
    id: "market-drawdowns",
    label: "시장 하락과 변동성",
    questions: [
      "코스피의 연도별 최대낙폭과 하락폭이 가장 컸던 10개 연도의 고점·저점을 표로 보여줘.",
      "FRED의 VIX 지수(VIXCLS)를 관측일별 선 그래프로 보여줘.",
      "QQQ의 최근 60거래일 일봉과 20일 볼린저 밴드(표준편차 2배)를 보여줘.",
      "SPY의 최근 60거래일 일봉과 14일 ATR을 별도 차트로 보여줘.",
    ],
  },
  {
    id: "canvas-examples",
    label: "리서치 캔버스 사용 예제",
    questions: [
      "예제 데이터로 가상 기업의 실적과 사업 구성을 비교해 줘.",
      "예제 데이터로 종목을 바꾸고 RSI와 적정가 가정을 조정해 줘.",
      "실습 예제로 AAPL 주가와 기술지표 조회 설정을 보여줘.",
      "실습 예제로 AAPL 공시와 FRED 금리의 조회·근거를 보여줘.",
      "예제 데이터로 가상 기업의 사업장 지도와 현장 조사 메모를 만들어 줘.",
    ],
  },
];
