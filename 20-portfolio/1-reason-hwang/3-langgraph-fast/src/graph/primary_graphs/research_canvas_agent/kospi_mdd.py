"""Editable KOSPI MDD reference case with one shared refresh query."""

from domains.research_canvas.kospi import EVENTS

from .program import literal


def kospi_overview() -> list[tuple[list[str], list[str]]]:
    event_sources = "\n".join(
        f"- [{stamp} {label}]({url})" for stamp, label, url in EVENTS
    )
    return [
        (
            ["kospiIntro"],
            [
                'kospiIntro = Card([Title("코스피 연간 최대낙폭 (MDD)","lg"),Text("매년 첫 거래일부터 고점을 새로 추적합니다. 먼저 나온 장중 고가와 이후 거래일의 장중 저가를 비교해 하락률이 가장 큰 한 구간을 고릅니다."),Caption("같은 날의 고가·저가는 비교에서 제외합니다. 경과 거래일은 원자료에서 고점일 다음 관측부터 저점일까지 셉니다. 결측 거래일이 있으면 거래일 수와 MDD가 실제 시장 값과 다를 수 있습니다.")],"soft")',
            ],
        ),
        (
            ["kospiVerification"],
            [
                'kospiData = Query("research_canvas_kospi_mdd",{},{rows:[],top:[],status:"loading",asOf:"—",firstDate:"—",fetchedAt:"—",unavailableYears:[],missingDates:[]})',
                "kospiVerification = QueryPanel([kospiDates],Action([@Run(kospiData)]))",
                'kospiDates = Card([Title("검토 완료일·시세 반영 기준"),Row([Card([Caption("산식 검증일"),Title("2026-11-25","xl"),Caption("연도 경계·고점과 저점의 순서·결측 처리에 대한 자동 테스트 기준일입니다.")],"soft"),Card([Caption("표에 반영된 마지막 확정 일봉"),Title(kospiData.asOf,"xl"),Caption("서버 조회 시각 " + kospiData.fetchedAt)],"soft")],3),Text("새로고침하면 원자료를 다시 받아 연간 표와 Top 10을 함께 갱신합니다. 한국 시간 기준 오늘 일봉은 제외하므로 장 마감 자료는 다음 날부터 반영됩니다."),Caption("최신 봉이 추가돼도 기존 최대낙폭보다 큰 하락이 발생하기 전에는 값이 유지됩니다. 시세 갱신은 사건 해설의 검토 완료와 별개입니다.")])',
            ],
        ),
        (
            ["kospiAnnual", "kospiTop"],
            [
                'kospiColumns = ["연도","고점일","장중 고가 (pt)","저점일","장중 저가 (pt)","경과일","경과 거래일","하락폭 (pt)","하락률 (%)","구간 내 확인 사건"]',
                'kospiAnnualRows = @Each(kospiData.rows,"row",[row.period,row.peakDate,row.peakHigh,row.troughDate,row.troughLow,row.days,row.sessions,row.points,row.drawdownPct,row.event])',
                'kospiRankRows = @Each(kospiData.top,"row",[row.period,row.peakDate,row.peakHigh,row.troughDate,row.troughLow,row.days,row.sessions,row.points,row.drawdownPct,row.event])',
                'kospiAnnual = Card([Title("전체 연도별 최대낙폭"),Caption(kospiData.firstDate + " ~ " + kospiData.asOf + " · 현재 연도는 연중 누적(YTD)"),Table(kospiColumns,kospiAnnualRows)])',
                'kospiTop = Card([Title("하락률 Top 10"),Caption("확인 가능한 일봉 범위에서 낙폭이 큰 순서"),Table(kospiColumns,kospiRankRows)])',
            ],
        ),
        (
            ["kospiSources"],
            [
                f"kospiEventSources = Markdown({literal(event_sources)})",
                'kospiSources = Card([Title("원자료와 확인 범위"),Markdown("[Npay 증권 코스피 차트·시세](https://stock.naver.com/domestic/index/KOSPI/price)"),Text("요청 범위는 1988년부터입니다. Npay 일봉 제공 범위는 1990년 1월 4일부터이며 1988·1989년은 표와 순위에서 제외합니다."),@Count(kospiData.missingDates) > 0 ? Caption("장중 고가·저가 누락으로 제외된 원자료 행 " + @Count(kospiData.missingDates) + "개") : Caption(""),Caption("하락률은 (저가 ÷ 앞선 고가 − 1) × 100으로 계산합니다. 구간 내 확인 사건은 공개 기록에서 날짜를 확인한 사건으로, 시세 하락의 인과관계는 별도 검토가 필요합니다."),Disclosure("사건 원문",[kospiEventSources])])',
            ],
        ),
    ]
