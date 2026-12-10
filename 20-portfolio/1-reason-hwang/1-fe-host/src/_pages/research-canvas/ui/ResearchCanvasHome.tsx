import { useEffect, useState, type ReactNode } from "react";
import {
  ArrowDown, BriefcaseBusiness, ChartCandlestick, Layers3, ListChecks, Map, Pencil, TrendingDown, Waves,
} from "lucide-react";

import { readSecPilotAvailability } from "../api/research-canvas";
import { ResearchCanvasStarters } from "./ResearchCanvasStarters";

const topicExamples = [
  {
    icon: Waves,
    title: "글로벌 유동성 대시보드 예제",
    description: "연준 순유동성 · 금융 여건 · 달러 신용",
    question: "글로벌 유동성 대시보드를 만들어 줘. 최근 13주의 연준 순유동성 변화를 항목별로 비교하고, 금융 여건과 역외 달러 신용이 같은 방향으로 움직였는지 확인해 줘.",
  },
  {
    icon: ChartCandlestick,
    title: "거래량 가중 자동 지지·저항",
    description: "삼성전자 · 가격대별 거래량",
    question: "삼성전자의 최근 1년 거래량이 집중된 가격대를 찾아 현재가 아래의 지지 후보와 위의 저항 후보를 비교해 줘. 기간과 종목을 바꿔 같은 분석을 할 수 있게 해 줘.",
  },
  {
    icon: Layers3,
    title: "금·은·구리 CFTC 주간 포지션",
    description: "COMEX · 참여자별 순포지션과 증감",
    question: "최근 4주의 CFTC COMEX 금·은·구리 선물 보고서로 참여자별 순포지션과 전주 대비 변화를 비교해 줘. 금속을 바꾸면서 어떤 참여자군이 방향을 바꿨는지 확인하고 싶어.",
  },
  {
    icon: Map,
    title: "석유 산업 학습 지도",
    description: "시추 · 배관 · 해운 · 소비자가격",
    question: "석유 산업의 공급망을 학습할 캔버스를 만들어 줘. 시추에서 정유와 판매까지 원유와 석유제품이 어떻게 이동하는지 배관과 선박의 역할을 구분하고, 원유 가격 변화가 소비자 연료 가격으로 전달되는 경로를 근거와 함께 설명해 줘.",
  },
  {
    icon: BriefcaseBusiness,
    title: "Tiger Cub와 퀄리티 투자",
    description: "투자 원칙 · Fundsmith 13F 포트폴리오",
    question: "Tiger Cub와 퀄리티 투자의 기업 선택 기준을 비교해 줘. 확인 가능한 Fundsmith의 SEC 13F를 근거로 주요 보유 종목과 집중도를 살펴보고, 공시에서 확인할 수 있는 범위를 표시해 줘.",
  },
  {
    icon: ListChecks,
    title: "경기순환 체크리스트",
    description: "미국 OECD CLI · 나의 경기 판단",
    question: "미국 OECD 경기선행지수의 최근 월별 흐름을 보여줘. 주문·수요, 신용 여건, 고용에 대한 내 판단을 관측월별로 기록하고 지수 움직임과 비교할 수 있는 체크리스트를 만들어 줘.",
  },
  {
    icon: TrendingDown,
    title: "코스피 연간 최대낙폭",
    description: "연도별 고점·저점 · 하락 구간",
    question: "코스피 일봉에서 같은 해 먼저 발생한 장중 고가와 이후 거래일의 저가로 연간 최대낙폭을 계산해 줘. 하락폭이 가장 컸던 10개 연도의 고점·저점 날짜와 값을 비교해 줘.",
  },
] as const;

type Props = {
  composer: ReactNode;
  savedPicker?: ReactNode;
  disabled: boolean;
  onFillQuestion: (question: string) => void;
};

export function ResearchCanvasHome({ composer, savedPicker, disabled, onFillQuestion }: Props) {
  const [secPilotAvailable, setSecPilotAvailable] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void readSecPilotAvailability(controller.signal).then(available => {
      if (!controller.signal.aborted) setSecPilotAvailable(available);
    }).catch(() => {});
    return () => controller.abort();
  }, []);

  return (
    <section className="research-canvas-home" aria-labelledby="research-canvas-home-title" lang="ko">
      <div className="research-canvas-hero">
        <div className="research-canvas-home-copy">
          <h1 id="research-canvas-home-title">
            분석을 한{" "}<span className="research-canvas-home-title-line">캔버스에서<span>.</span></span>
          </h1>
          <p>종목과 질문을 입력해 차트, 공시, 경제지표를 한 화면에 모으세요.</p>
          {composer}
        </div>
      </div>
      {savedPicker}
      <nav className="research-canvas-home-jumps" aria-label="예제 바로가기">
        <a href="#research-canvas-starters-title">시작 질문 <ArrowDown aria-hidden="true" /></a>
        <a href="#research-canvas-workbooks-title">주제별 캔버스 <ArrowDown aria-hidden="true" /></a>
      </nav>
      <div className="research-canvas-home-resources">
        <ResearchCanvasStarters disabled={disabled} onFillQuestion={onFillQuestion} secPilotAvailable={secPilotAvailable} />
        <section className="research-canvas-workbooks" aria-labelledby="research-canvas-workbooks-title">
          <h2 id="research-canvas-workbooks-title" tabIndex={-1}>주제별 캔버스</h2>
          <p id="research-canvas-workbooks-help" className="research-canvas-example-help">카드를 선택해 질문을 채우고, 원하는 내용으로 편집하세요.</p>
          <ul>
            {topicExamples.map(({ title, description, question, icon: Icon }) => (
              <li key={title}>
                <button type="button" aria-describedby="research-canvas-workbooks-help" disabled={disabled} onClick={() => onFillQuestion(question)}>
                  <span className="research-canvas-workbook-icon"><Icon aria-hidden="true" /></span>
                  <span className="research-canvas-workbook-copy"><strong>{title}</strong><span>{description}</span></span>
                  <Pencil className="research-canvas-workbook-action" aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </section>
  );
}
