import { Brain, ChevronRight, Circle, CircleCheck, CircleDot, CircleMinus, CircleX, ListTodo, Wrench } from "lucide-react";
import { useId, useState } from "react";
import { ConversationText } from "@/shared/ui/agent-conversation";
import type { CanvasActivity } from "../model/run-activity";

export function ResearchCanvasActivity({ activities, initialStatus, latest = activities.at(-1) }: {
  activities: CanvasActivity[];
  initialStatus?: string;
  latest?: CanvasActivity;
}) {
  const id = useId();
  const running = initialStatus !== undefined;
  const [expanded, setExpanded] = useState<boolean>();
  const open = expanded ?? running;
  const todos = activities.findLast(item => item.type === "todos")?.todos ?? [];
  const steps = activities.filter(item => item.type === "status" || item.type === "reasoning_summary");
  const tools = activities.filter(item => item.type === "tool");
  const completed = todos.filter(todo => todo.status === "completed").length;
  const currentTodo = todos.find(todo => todo.status === "in_progress");
  const currentTool = tools.findLast(item => item.status === "running");
  const currentToolLabel = currentTool && toolLabel(currentTool.name);
  const current = running && !open
    ? currentTodo?.content || currentToolLabel || (latest?.type === "status" ? latest.message : initialStatus)
    : running && !currentTodo ? currentToolLabel : undefined;

  if (!activities.length) return <p role="status" className="research-canvas-activity">
    {initialStatus}
  </p>;

  return <div className="research-canvas-activity">
    <div className="research-canvas-activity-header">
      <button type="button" className="research-canvas-activity-toggle" aria-expanded={open} aria-controls={id}
        onClick={() => setExpanded(!open)}>
        <ChevronRight className="research-canvas-activity-chevron" size={14} aria-hidden="true" />
        실행 활동
      </button>
      {(todos.length > 0 || current) && <div role={running ? "status" : undefined} className="research-canvas-activity-progress">
        {todos.length > 0 && <span>
          <ListTodo size={14} aria-hidden="true" />
          할 일 {completed}/{todos.length} 완료
        </span>}
        {current && <span className="research-canvas-activity-current">
          <CircleDot size={14} aria-hidden="true" />
          <span>현재 작업 · {current}</span>
        </span>}
      </div>}
    </div>
    <div id={id} hidden={!open}>
      {todos.length > 0 && <ul className="research-canvas-activity-items research-canvas-activity-checklist" aria-label="할 일 목록">
        {todos.map((todo, index) => <ActivityItem key={`${index}-${todo.content}`}
          name={todo.content} status={todo.status === "in_progress" && !running ? "unconfirmed" : todo.status} />)}
      </ul>}
      {steps.length > 0 && <ol className="research-canvas-activity-items" aria-label="실행 단계">
        {steps.map((item, index) => item.type === "status"
          ? <li key={`status-${index}`}>{item.message}</li>
          : <li className="research-canvas-activity-item" key={`reasoning-summary-${item.id}`}>
            <Brain size={14} role="img" aria-label="추론 요약" />
            <div className="research-canvas-reasoning-summary">
              <ConversationText text={item.summary} />
            </div>
          </li>)}
      </ol>}
      {tools.length > 0 && <details className="research-canvas-activity-tool-log">
        <summary>
          <ChevronRight className="research-canvas-activity-chevron" size={14} aria-hidden="true" />
          <Wrench size={14} aria-hidden="true" />
          도구 실행 기록 <span className="research-canvas-activity-tool-count">{tools.length}건</span>
        </summary>
        <ol className="research-canvas-activity-items" aria-label="도구 호출 목록">
          {tools.map(item => <ActivityItem key={item.id} name={toolLabel(item.name)} status={toolStatus(item.status, running)} />)}
        </ol>
      </details>}
    </div>
  </div>;
}

const statuses = {
  pending: { label: "대기 중", Icon: Circle },
  in_progress: { label: "진행 중", Icon: CircleDot },
  completed: { label: "완료", Icon: CircleCheck },
  error: { label: "실패", Icon: CircleX },
  unconfirmed: { label: "결과 미확인", Icon: CircleMinus },
};

function ActivityItem({ name, status }: { name: string; status: keyof typeof statuses }) {
  const { Icon, label } = statuses[status];
  return <li className="research-canvas-activity-item" data-status={status}>
    <Icon size={14} aria-hidden="true" />
    <span className="research-canvas-activity-item-name">{name}</span>{" "}
    <span className="research-canvas-activity-item-status">{label}</span>
  </li>;
}

function toolStatus(status: Extract<CanvasActivity, { type: "tool" }>["status"], running: boolean) {
  if (status === "success") return "completed";
  if (status === "error") return "error";
  return running ? "in_progress" : "unconfirmed";
}

const toolLabels = new Map([
  ["read_macro_measure", "금융 여건·금리 비교 자료"],
  ["compare_conditional_monthly_returns", "거시 조건별 월간 상대성과"],
  ["compare_liquidity_stocks", "유동성 잔액 공통 기간 비교"],
  ["compare_monthly_series", "월별 시계열 공통기간 비교"],
  ["calculate_monthly_index_changes", "월별 물가지수 전년·전월 대비 변화"],
  ["analyze_monthly_threshold", "월별 기준선과 전월 방향 분석"],
  ["compare_market_strength", "종목 간 상대강도"],
  ["read_series_window", "시계열 관측 기간과 기준선 교차"],
  ["calculate_series_changes", "FRED 시계열 변화"],
  ["calculate_usd_net_liquidity", "연준 순유동성"],
  ["read_offshore_usd_credit", "BIS 역외 달러 신용"],
  ["futures_positioning", "CFTC 선물 포지션"],
  ["kospi_drawdowns", "코스피 연간 최대낙폭"],
  ["fundsmith_filing", "Fundsmith 13F 공시"],
  ["calculate_volume_profile", "가격대별 거래량"],
  ["read_qualitative_references", "공개 참고자료"],
  ["list_fred_series", "FRED 시계열 목록"],
  ["read_fred_series", "FRED 시계열 조회"],
  ["read_company_filings", "기업 공시 조회"],
  ["read_sec_quarters", "SEC 분기 실적 조회"],
  ["collect_missing_sec_filings", "누락된 SEC 공시 수집"],
  ["read_filing_report", "기업 공시 원문 확인"],
  ["list_sec_filings", "저장된 SEC 공시 목록 조회"],
  ["get_sec_filing_content", "저장된 SEC 공시 원문 조회"],
  ["search_sec_lexical_pilot", "SEC 어휘 그래프 파일럿 검색"],
  ["graph_search_evidence_sec", "SEC 공시 그래프 검색"],
  ["graph_query_xbrl_facts_sec", "공시 그래프 XBRL 수치 조회"],
  ["read_market_closes", "시장 종가 조회"],
  ["edit_canvas", "캔버스 편집"],
  ["add_canvas_template", "캔버스 템플릿 추가"],
]);

function toolLabel(name: string) {
  return toolLabels.get(name) ?? (/^[a-z]+(?:_[a-z0-9]+)+$/.test(name) ? name.replaceAll("_", " ") : name);
}
