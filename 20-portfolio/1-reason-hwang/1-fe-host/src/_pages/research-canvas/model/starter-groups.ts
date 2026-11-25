export type ResearchCanvasStarterGroup = {
  id: string;
  label: string;
  questions: string[];
};

export const researchCanvasStarterGroups: ResearchCanvasStarterGroup[] = [
  {
    id: "company-filings",
    label: "기업과 SEC 공시",
    questions: [
      "NVDA에 대해서 소개하는 캔버스 만들어주세요.",
      "AAPL 분기 매출을 표로 보여줘",
      "MSFT의 주요 사업과 최근 3개 회계연도 매출·영업이익률을 담은 기업 소개 캔버스를 만들어 줘.",
      "AAPL의 최근 4개 공시 분기 순이익을 SEC 자료로 표에 정리하고 분기 말과 공시 링크를 보여줘.",
    ],
  },
  {
    id: "price-and-volume",
    label: "주가·기술지표·거래량",
    questions: [
      "NVDA 최근 3개월 주가와 RSI를 보여줘",
      "SPY 최근 52개 완료 주봉의 주가를 캔들 차트로 보여줘.",
      "삼성전자에서 거래량이 몰린 지지·저항 가격대를 찾고 주봉으로도 확인할 수 있게 해 줘.",
      "AAPL 최근 60거래일 주가와 거래량을 같은 기간의 차트로 보여줘.",
    ],
  },
  {
    id: "macro",
    label: "금리·유동성·경기순환",
    questions: [
      "FRED 미국 기준금리 추이를 보여줘",
      "글로벌 유동성 대시보드 만들어줘",
      "최근 13주 연준 순유동성 변화를 보여주고, 어떤 항목이 변화에 가장 크게 기여했는지 비교해 줘.",
      "미국 OECD 경기선행지수와 내가 매달 기록하는 경기 판단을 비교할 체크리스트를 만들어 줘.",
      "FRED의 미국 10년 만기 국채 수익률(DGS10)을 선 그래프로 보여주고 마지막 관측일을 표시해 줘.",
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
];
