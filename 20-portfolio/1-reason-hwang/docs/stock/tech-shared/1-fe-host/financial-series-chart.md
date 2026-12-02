# 일반 금융 시리즈 차트

## OPENUI-FIN-SERIES-001: 구성 가능한 시리즈

`FinancialSeriesChart(config)`는 서로 다른 실관측 날짜가 10개 이상이고 OHLC, 혼합 유형, 독립 축, 기준선·마커 중 하나가 필요한 시계열을 TradingView로 그린다. 여러 계열이 공유하는 날짜는 한 번만 센다. 값이 비어 있는 날짜는 집계에서 제외한다. 단순 추이와 10개 미만의 관측값은 일반 `Chart`를 사용한다. 이전 프로그램이 짧거나 단순한 시계열을 `FinancialSeriesChart`로 지정한 경우에도 Host가 일반 차트로 표시한다. 기술적 분석 스냅샷은 `FinancialChartPlot`에 전달하고 완료 봉이 10개 미만이면 일반 차트로 표시한다.

구현은 `1-fe-host/src/shared/ui/intelligent-ui/components/financial/series-chart/`에 schema, renderer, fixtures, Storybook을 분리한다. 기존 snapshot 스키마·Query API는 변경하지 않는다. Renderer는 검증 오류와 빈 데이터를 안내하며 resize/theme observer와 chart를 해제한다.

| config 필드 | 계약 |
| --- | --- |
| title | 선택 제목 |
| height | 선택 높이, 160~1200px; 기본 360px |
| series | 시리즈 목록; id는 목록 내 고유 |
| series[].type | candlestick / line / area / baseline / histogram |
| series[].data | 정렬된 고유 YYYY-MM-DD time과 OHLC 또는 value. `{time}`은 준비 구간·결측 표시 |
| series[].title / color | 선택 시리즈 명칭·색상. 단위는 명칭에 명시하고 색상은 `chart-1`~`chart-8` 또는 방향 토큰을 사용한다 |
| series[].priceScaleId | left / right, 기본 right. 사용하는 축만 표시 |
| series[].baseValue | baseline의 기준값, 기본 0 |
| series[].markers | time, position(aboveBar/belowBar/inBar), shape(circle/square/arrowUp/arrowDown), color, 선택 text |
| series[].priceLines | price, color, 선택 title과 lineStyle(solid/dashed/dotted; 기본 dashed) |

Candlestick만 open/high/low/close가 필요하다. 나머지는 time/value만 사용하므로 가격 캔들 없는 지표·단순 라인·거래량 차트를 만들 수 있다. OHLC 범위·유한 수치·시리즈 종류에 맞는 데이터 형태를 검사한다. 마커는 값이 있는 데이터 날짜를 참조하며 시간순이어야 한다. 두 가격 축은 여섯 번째 시리즈 유형이 아니라 시리즈별 축 선택의 조합이다. 마커·가격선은 모든 유형에 공통으로 연결한다. 현재 시간 입력은 일자 문자열이며 intraday timestamp는 지원 범위에 포함하지 않는다.

관측값이 두 개인 예시는 `Chart("line", [{date:"2026-01-01",value:45},{date:"2026-01-02",value:55}], "date", ["value"])`로 구성한다.

위 숫자는 문법 설명용 가상 값이다. 실제 생성 답변은 제공된 관측값·이벤트·임계값만 사용한다. 프롬프트에 신규 컴포넌트 선택 기준과 사용 예제를 등록하고 FE schema/prompt 및 Python mirror를 기존 `sec-ui:generate`로 동기화한다. 큰 TA 수치 배열을 DSL에 복제하는 방식으로 기존 Query를 대체하지 않는다.

## 탐색과 검증

`/open-ui/catalog`의 Canvas 탭에서 `FinancialSeriesChart` 한 항목을 열면 Candlestick, Line, Area, Baseline, Histogram과 좌우 축·마커·지표 전용 예제를 확인할 수 있다. 기술적 분석 쇼케이스 8개는 `/open-ui/gallery`에 있다.

Chromium Storybook은 5종 시리즈, 좌우 축, 마커·가격선, 빈 값·오류·테마를 검증한다. 실제 값이 있는 9개 날짜, 복잡한 10개 날짜, 30개 날짜의 단순 추이와 9개 봉의 가격 차트에서 렌더러가 선택되는 경계를 확인했다.
