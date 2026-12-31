# 금·구리·BTC Tracker 이관 계획

상태: 구현 전 · 작업 브랜치: `feature/trackers`

## 목표와 범위

비공개 원본 `4-valley-anlaysis/2-gold-tracker`의 금 전용 화면, 구리·BTC 범용 화면, 프로젝트 전환과 수집기를 함께 이관한다. 기존 계산·콘텐츠 구조는 재사용하고 화면은 Host의 디자인에 맞춘다.

데이터 흐름은 **로컬 LLM 리서치 초안 → 로컬 CLI 수집·검증 → 승인 스냅샷 게시 → 내부 FastAPI 조회 → 기존 로그인 사용자의 Host 열람**이다. 기존 리서치 캔버스·BFF·LangGraph의 URL, 기동 요건, 데이터와 운영 흐름을 변경하지 않는다.

## 1. 프론트엔드 · 1-fe-host

- `/trackers`는 `/trackers/gold`로 연결한다. `/trackers/copper`와 `/trackers/btc`를 같은 프로젝트 전환 UI로 제공한다. URL에 프로젝트를 반영해 직접 링크와 새로고침을 지원한다.
- `1-fe-host/app/`에는 얇은 Next 라우트, `1-fe-host/src/_pages/trackers/`에는 페이지 UI·상태·API를 둔다. 기존 FSD 공개 API 경계와 ESLint·Steiger 규칙을 적용한다.
- 금의 점수·추이·인과맵·지표·상관/회귀·시나리오·런북과 구리·BTC 범용 화면을 이관한다. 기간 선택, 차트 변환, 산점도, 가중치 시뮬레이션 등 원본 로직과 관련 테스트를 재사용한다. 실제 수집 시점의 점수 기록과 과거 참고 재계산은 별도 계열로 표시한다.
- Host의 테마·글꼴·카드·탭·표를 사용한다. Vite 진입점, 원본 전역 CSS, 별도 테마 저장은 옮기지 않는다. React Flow·Dagre 기반 인과맵의 조작은 유지하고 스타일은 Tracker 영역에 한정한다.
- Next 서버가 기존 Supabase 세션을 검증한 뒤 화면과 `/api/trackers/v1/*` 읽기 요청을 제공한다. 세션 없는 API 요청은 `401`이다. 현 구현 계획은 유효한 게스트 세션 포함을 기본값으로 두며, 실제 운영 활성화 전에 허용 범위를 확정한다. Tracker 연결 설정이 없으면 메뉴와 경로를 비활성화한다.

## 2. 백엔드 · 3-langgraph-fast

- 기존 FastAPI 앱 한 벌을 사용한다. 로컬 포트는 기존 `2981`, 배포 주소는 Host의 기존 `FASTAPI_RUNTIME_API_URL`을 그대로 사용한다. `server/trackers`에 전용 `APIRouter`를 두고 기존 앱에 `/trackers/v1` 접두사로 등록한다. 데이터·분석 로직은 `domains/trackers`에 두며 기존 리서치 캔버스나 LangGraph 업무 모듈을 참조하지 않는다.
- Host의 전용 `/api/trackers/v1/*` 경로는 세션 검증 뒤 기존 FastAPI로 연결한다. 범용 그래프 프록시를 통한 Tracker 접근은 차단한다. Tracker 설정이나 스냅샷이 없어도 기존 앱은 정상 기동하며, 스냅샷 검증과 오류 응답은 Tracker 라우터 경계에서 처리한다.
- 브라우저 API와 FastAPI의 경로, 조회 옵션, 오류 응답은 아래 [API 계약](#5-api-계약)을 따른다. 화면에서 선택하는 회귀 기간과 시차는 수집 단계에서 만들어 둔 보고서에 매핑한다.
- 금의 수집·점수·회귀·상관 코드와 구리·BTC 범용 수집기 및 BTC 모델 비교를 재사용한다. 계산·보고서 생성·파일 저장은 로컬 CLI에서 수행한다. 조회는 외부 공급자를 호출하거나 수집을 시작하지 않는다. 화면의 갱신 버튼은 게시본을 다시 읽고, 금 현물은 실제 수집 시각을 표시한다.

## 3. 로컬 작성·수집과 배포

1. **기존 자료 이관.** 원본의 프로젝트 정의, 출처 목록, 인과 경로, 날짜별 시나리오와 관측 기록을 별도 로컬 데이터 디렉터리로 가져온다. 원본 저장소는 읽기 전용으로 사용한다.
2. **로컬 갱신.** LLM은 프로젝트 템플릿을 따라 초안을 작성한다. `uv` 기반 CLI에 `import-legacy`, `collect --project gold|copper|btc|all`, `validate`, `publish`를 제공한다. FRED는 기존 `FRED_API_KEY`를 사용한다. 값에는 출처·단위·관측일을 남기고, 발표 시각과 관측일은 구분한다. 미확인 값은 `null`로 유지하며 이전값을 유지할 경우 최신값으로 표시하지 않는다.
3. **운영 게시.** 검증과 열람 범위 확인이 끝난 스냅샷만 운영자가 내부 배포 경로로 전달한다. 버전별 파일은 읽기 전용으로 제공하고 검증이 끝난 뒤 현재 버전 포인터를 교체한다. 화면에서 한 번 조회를 시작하면 같은 스냅샷 ID를 사용한다. 검증 실패 시 기존 게시본을 유지하고, 복구 시 이전 포인터로 되돌린다.
4. **공개 저장소 경계.** 공개 Git에는 이관이 승인된 코드·템플릿과 합성 테스트 데이터만 둔다. 실제 리서치 자료·공급자 다운로드 파일·운영 스냅샷·키는 관리 경로에 보관한다. 기존 로그인 사용자가 열람해도 되는 콘텐츠만 게시한다.

## 4. 순서와 완료 기준

| 순서 | 구현 및 검증 |
| --- | --- |
| 1. 이관 기준 고정 | 금·구리·BTC 각각에서 고정 입력과 기대 결과를 확보한다. 최신값, 점수, 표본 수, 회귀·상관 결과와 결측·출처를 비교 대상으로 둔다. |
| 2. 데이터에서 첫 화면까지 | 임시 데이터 디렉터리에서 CLI→스냅샷→FastAPI→Next 순으로 연결한다. 세 프로젝트 조회, 잘못된 ID·옵션, 비로그인 `401`, 미게시 데이터, 잘못된 스냅샷의 게시 차단을 Bruno로 검증한다. |
| 3. 화면과 회귀 | Storybook에서는 빈 데이터·오래된 데이터·오류를 확인한다. Playwright MCP 또는 Chrome DevTools MCP에서는 프로젝트 전환·직접 링크·새로고침, 인과맵·차트·회귀 조작, 모바일·테마와 기존 캔버스 진입을 확인한다. Host lint·Steiger·타입 검사와 FastAPI 아키텍처 검사 후 검증 자원을 종료한다. |
| 4. 운영 준비 | 격리 환경에서 승인 스냅샷 게시와 이전 버전 복구를 검증한다. 운영에서 Host만 Tracker API에 접근할 수 있는지 검사하고, 게스트 허용과 게시 콘텐츠 범위를 확정한 후 활성화한다. |

구현과 함께 [프로젝트 README](../../README.md)에 Tracker 주소와 로컬 수집·기동·조회 명령을 추가한다. 현재 데이터 계약·접근 정책·복구 방법은 [stock 설계](../../docs/stock/INDEX.md)에, 원본 대비 차이와 검증 결과는 날짜별 flow 문서에 남긴다. 검증과 정리는 [프로젝트 문서 지도](../../docs/INDEX.md)의 기준을 따른다.


## 5. API 계약

브라우저는 **`/api/trackers/v1`**, Host 서버는 **`/trackers/v1`**을 접두사로 사용한다. 아래 경로는 두 접두사에 동일하게 붙는다. 내부 요청은 기존 `FASTAPI_RUNTIME_API_URL`로 전달한다. 웹 API는 모두 읽기 전용이다.

| Method · 상대 경로 | 대상 · 조회 옵션 | 성공 응답과 사용처 |
| --- | --- | --- |
| `GET /projects` | 전체 | 현재 `snapshotId`, `publishedAt`, `defaultProject`와 프로젝트 ID·표시명·티커·모드. 최초 진입과 프로젝트 전환에 사용한다. |
| `GET /projects/{id}` | 금·구리·BTC | 프로젝트 정의, 최신 점수·요약·수집 상태, 출처 카탈로그, 인과 경로, 날짜별 시나리오, 지원 화면과 조회 옵션. |
| `GET /projects/{id}/series` | 금·구리·BTC · `key` 선택 | 지표별 관측일·값·단위·주기·출처. `key`가 있으면 지표 하나를 반환한다. 관측 구간 필터와 차트 변환은 원본 프론트 로직을 재사용한다. |
| `GET /projects/{id}/history` | 금 전용 | 기존 일간 관측 CSV, `text/csv; charset=utf-8`. 기존 CSV 파서와 일별 차트에 사용한다. 구리·BTC 원시 관측은 `series`에서 읽는다. |
| `GET /projects/{id}/score-history` | 금·구리·BTC | 실제 기록과 과거 재계산 자료를 별도 필드에 담는다. 해당 프로젝트에 없는 계열은 빈 배열 또는 원본 데이터의 결측 상태로 표현한다. |
| `GET /projects/{id}/correlations` | 금·구리·BTC · `pair` 선택 | 기본 응답은 경로별 요약. `pair`를 지정하면 해당 경로의 산점도 원자료와 지원 변환을 포함한다. |
| `GET /projects/{id}/regression` | 금·구리·BTC · `years=1\|3\|5\|10`, `lag=0\|1`, `model` | 저장한 회귀 결과의 표본 기간·개수, 계수·통계 및 진단. 금은 기본 `model=four-axis`에 `years=1`과 `lag=0`을 사용하고, 기존 금 회귀는 `model=legacy`로 구분한다. 구리·BTC는 `model=project`에 `years=3`, `lag=0`이 기본이며 원본의 시차 0·1을 유지한다. `legacy`는 고정 보고서라 기간·시차 옵션을 받지 않는다. |
| `GET /projects/{id}/model-comparison` | BTC 전용 | 원본 BTC 모델 비교의 저장 결과. 회귀 응답과 별도이며 새 모델 계산을 시작하지 않는다. |

- `id`는 게시된 레지스트리에 있는 프로젝트만 받는다. `/projects`에서 받은 `snapshotId`를 이후 프로젝트 조회에 `?snapshotId=…`로 필수 전달한다. 서버는 해당 버전만 읽고, 찾을 수 없으면 `404`를 반환한다. 화면은 명시적으로 새 목록을 다시 불러오며 다른 버전의 수치를 섞지 않는다.
- Host는 인증 없는 요청에 `401`, 연결 비활성화 시 `404`를 반환한다. FastAPI는 미등록 프로젝트·지표·지원하지 않는 자료에 `404`, 잘못된 쿼리 또는 지원하지 않는 기간·시차 조합에 `422`, 게시본 부재·손상에 `503`을 반환한다. 파일은 정상인데 표본이 부족한 분석은 `200`과 `status: "unavailable"`로 구분한다. 성공·실패 응답은 공용 캐시에 저장하지 않는다.
- 인증 확인은 Tracker 전용 Host 경로에서 한다. 범용 그래프 프록시의 접근 검사에 `trackers` 차단을 추가하고, 배포에서 FastAPI 포트의 외부 접근을 막는다. 브라우저의 쿠키·인증 헤더는 내부 Tracker 요청에 전달하지 않는다. `POST /refresh` 및 데이터 게시 API는 제공하지 않는다.

## 6. 변경 후 파일 구조

다음은 구현 시 만들거나 수정할 파일이다. 세부 UI 하위 컴포넌트는 아래 파일의 책임을 기준으로 나누며, 원본 파일을 그대로 복제해 별도 앱을 만들지 않는다.

```text
1-fe-host/
├── app/
│   ├── trackers/{page.tsx,[projectId]/page.tsx}
│   └── api/trackers/v1/[...path]/route.ts
└── src/
    ├── _app/api/trackers-access.ts
    └── _pages/trackers/
        ├── index.ts
        ├── api/{client.ts,contracts.ts}
        ├── model/{use-tracker-project.ts,series.ts,simulator.ts,graph-layout.ts}
        └── ui/{TrackerWorkspace.tsx,GoldDashboard.tsx,GenericDashboard.tsx,
                TrackerCharts.tsx,TrackerCausalMap.tsx,TrackerSources.tsx,
                TrackerScenarios.tsx,TrackerRunbook.tsx,trackers.module.css}

3-langgraph-fast/
├── src/
│   ├── server/trackers/{__init__.py,router.py,schemas.py}
│   └── domains/trackers/
│       ├── __init__.py
│       ├── snapshot.py
│       ├── collectors/{__init__.py,providers.py,gold.py,generic.py}
│       ├── analysis/{__init__.py,scoring.py,score_history.py,
│       │             correlations.py,regression.py,btc_comparison.py}
│       └── templates/
├── scripts/trackers.py
├── tests/{domains/trackers/,server/test_trackers_api.py}
└── bruno-api-tests/01-langgraph/trackers/

tasks/3.tracker-migration/PLAN.md
```

운영 파일은 위 소스 트리 바깥에 둔다. 로컬 작성 디렉터리는 프로젝트 정의·수동 보완·다운로드 원본을 담고, `TRACKERS_DATA_DIR`은 API가 읽는 게시 루트다. 게시 루트에는 `current.json`과 `snapshots/{snapshotId}/`만 두고, 매니페스트에 포함된 프로젝트와 산출물만 제공한다.

## 7. 변경 파일 목록과 작업 목표

### Host · 라우팅, 인증, 화면

| 경로 | 변경 | 작업 목표 |
| --- | --- | --- |
| `1-fe-host/app/trackers/page.tsx` | 추가 | 접근 정책을 적용하고 기본 프로젝트로 이동한다. |
| `1-fe-host/app/trackers/[projectId]/page.tsx` | 추가 | 서버에서 세션을 검사하고, 프로젝트 ID를 화면 진입점에 전달한다. |
| `1-fe-host/app/api/trackers/v1/[...path]/route.ts` | 추가 | 인증된 GET만 기존 FastAPI의 Tracker 접두사로 전달한다. 허용 경로 확인, 오류 매핑, 캐시 금지, 요청 취소 전달을 담당한다. |
| `1-fe-host/src/_app/api/trackers-access.ts` | 추가 | 서버 전용 활성화·세션 확인을 재사용 가능한 함수로 제공한다. 기존 `canvasUser()`로 검증된 Supabase 사용자 ID를 확인한다. |
| `1-fe-host/src/_app/api/graph-access.ts` | 수정 | 범용 그래프 API를 통한 Tracker 라우트 접근을 차단한다. |
| `1-fe-host/middleware.ts` | 수정 | Tracker 화면·API를 기존 세션 갱신과 캐시 방지 범위에 추가한다. 운영 요청에 개발 전용 경로의 차단 로직을 적용하지 않는다. |
| `1-fe-host/src/_app/layouts/root-layout.tsx` | 수정 | 서버 설정 `TRACKERS_ENABLED`를 읽어 사이드바에 Tracker 노출 여부를 전달한다. |
| `1-fe-host/src/widgets/host-navigation/ui/app-sidebar.tsx` | 수정 | 활성화 시 Tracker 링크를 추가한다. 기존 캔버스 링크와 개발 메뉴 동작은 유지한다. |
| `1-fe-host/src/_pages/trackers/index.ts` | 추가 | 페이지의 FSD 공개 진입점을 export한다. |
| `1-fe-host/src/_pages/trackers/api/contracts.ts` | 추가 | Pydantic 응답과 일치하는 DTO 및 런타임 응답 검증을 정의한다. |
| `1-fe-host/src/_pages/trackers/api/client.ts` | 추가 | 화면의 모든 Tracker 호출을 전용 Host API로 모으고 스냅샷 ID를 전달한다. |
| `1-fe-host/src/_pages/trackers/model/use-tracker-project.ts` | 추가 | 재조회와 프로젝트 전환을 처리하고 이전 요청을 취소한다. 하나의 화면에 서로 다른 스냅샷이 섞이지 않게 한다. |
| `1-fe-host/src/_pages/trackers/model/series.ts` | 추가 | 원본의 일간 CSV 파서, 점수 시계열과 기간·지표 변환을 순수 함수로 이관한다. |
| `1-fe-host/src/_pages/trackers/model/simulator.ts` | 추가 | 원본의 가중치 시뮬레이션과 입력 검증을 이관한다. |
| `1-fe-host/src/_pages/trackers/model/graph-layout.ts` | 추가 | 원본 경로 탐색과 Dagre 레이아웃 계산을 화면에서 분리한다. |
| `1-fe-host/src/_pages/trackers/ui/TrackerWorkspace.tsx` | 추가 | 프로젝트 전환과 탭, 로딩·빈 데이터·오류 상태를 공통 조립한다. |
| `1-fe-host/src/_pages/trackers/ui/GoldDashboard.tsx` | 추가 | 금의 현물·종가·점수와 금 전용 분석을 구성한다. 실측 및 재계산을 구분한다. |
| `1-fe-host/src/_pages/trackers/ui/GenericDashboard.tsx` | 추가 | 구리·BTC를 같은 설정 기반 뷰로 그린다. 프로젝트별 계산 규칙은 서버 산출물에서 읽는다. |
| `1-fe-host/src/_pages/trackers/ui/TrackerCharts.tsx` | 추가 | 시계열·회귀·산점도와 기간·시차 제어를 조립하고 차트 리소스를 해제한다. |
| `1-fe-host/src/_pages/trackers/ui/TrackerCausalMap.tsx` | 추가 | React Flow 인과맵과 노드·엣지 선택, 경로 강조를 이관한다. |
| `1-fe-host/src/_pages/trackers/ui/TrackerSources.tsx` | 추가 | 지표별 출처·실제 관측일·단위·갱신 지연을 표시한다. |
| `1-fe-host/src/_pages/trackers/ui/TrackerScenarios.tsx` | 추가 | 승인된 날짜별 시나리오와 비교 표를 출력한다. |
| `1-fe-host/src/_pages/trackers/ui/TrackerRunbook.tsx` | 추가 | 공개 가능한 수집·지표 읽기 안내를 표시한다. 운영자 환경값이나 비공개 원본 경로를 노출하지 않는다. |
| `1-fe-host/src/_pages/trackers/ui/trackers.module.css` | 추가 | Host 테마 변수를 적용하고 Tracker 레이아웃과 외부 차트 CSS가 다른 페이지를 바꾸지 않도록 범위를 제한한다. |
| `1-fe-host/.env.example` | 수정 | `TRACKERS_ENABLED=false`를 문서화한다. 새 FastAPI URL이나 포트를 추가하지 않는다. |
| `1-fe-host/package.json`, `pnpm-lock.yaml` | 수정 | 인과맵에 필요한 React Flow·Dagre를 Host 의존성으로 추가한다. 기존 Lightweight Charts 버전에서 원본이 쓰는 API를 확인하고 차이만 Tracker 어댑터에서 조정한다. |

### FastAPI · 로컬 CLI · 배포 데이터

| 경로 | 변경 | 작업 목표 |
| --- | --- | --- |
| `3-langgraph-fast/src/server/server.py` | 수정 | 기존 앱에 `tracker_router`를 등록한다. 기존 lifespan, 그래프 등록, 프로세스와 포트는 건드리지 않는다. |
| `3-langgraph-fast/src/server/trackers/__init__.py` | 추가 | Tracker HTTP 패키지 경계를 정의한다. import 시 데이터 조회나 계산은 하지 않는다. |
| `3-langgraph-fast/src/server/trackers/router.py` | 추가 | 조회 API와 FastAPI 의존성·HTTP 오류를 조립한다. 계산·수집 모듈은 불러오지 않는다. |
| `3-langgraph-fast/src/server/trackers/schemas.py` | 추가 | 프로젝트 ID, 스냅샷 ID, 기간·시차와 JSON 응답을 검증한다. |
| `3-langgraph-fast/src/domains/trackers/__init__.py` | 추가 | 기존 업무와 독립된 Tracker 도메인 경계를 정의한다. |
| `3-langgraph-fast/src/domains/trackers/snapshot.py` | 추가 | 버전 고정 조회, 매니페스트 검증, 게시 및 포인터 교체를 담당한다. HTTP 프로세스는 읽기 함수만 사용한다. |
| `3-langgraph-fast/src/domains/trackers/collectors/__init__.py` | 추가 | 로컬 수집기 패키지 경계를 만든다. |
| `3-langgraph-fast/src/domains/trackers/collectors/providers.py` | 추가 | FRED·XAUS·CFTC·Yahoo 조회와 WGC 파일 입력을 수집기 뒤에 둔다. API 키와 공급자 오류 메시지는 응답·산출물에 넣지 않는다. |
| `3-langgraph-fast/src/domains/trackers/collectors/gold.py` | 추가 | 원본 `server/main.py`의 금 수집·시계열 정렬·수동 보완을 재사용하고 입력 및 출력 경로를 주입받는다. |
| `3-langgraph-fast/src/domains/trackers/collectors/generic.py` | 추가 | 원본 `collect_project.py`의 구리·BTC 설정 기반 수집을 이관한다. 요청을 시작한 브라우저와 무관하게 CLI에서만 실행한다. |
| `3-langgraph-fast/src/domains/trackers/analysis/__init__.py` | 추가 | 계산 코드의 경계를 만든다. |
| `3-langgraph-fast/src/domains/trackers/analysis/scoring.py` | 추가 | 금·범용 점수 공식과 결측 처리를 이관한다. |
| `3-langgraph-fast/src/domains/trackers/analysis/score_history.py` | 추가 | 원본 수집 스냅샷·참고 재계산을 보존하고 분리해서 저장한다. |
| `3-langgraph-fast/src/domains/trackers/analysis/correlations.py` | 추가 | 공통 기간·변환을 적용하고 경로별 요약 및 산점도 자료를 사전 계산한다. |
| `3-langgraph-fast/src/domains/trackers/analysis/regression.py` | 추가 | 원본 금·범용 회귀를 이관하고 지원 기간·시차별 결과를 게시 전에 계산한다. |
| `3-langgraph-fast/src/domains/trackers/analysis/btc_comparison.py` | 추가 | BTC 비교 모형과 저장 리포트를 로컬 계산에 포함한다. |
| `3-langgraph-fast/src/domains/trackers/templates/` | 추가 | LLM 작성용 빈 레지스트리 예시와 프로젝트·출처·인과 경로·시나리오 템플릿을 제공한다. 실제 자료는 여기에 넣지 않는다. |
| `3-langgraph-fast/scripts/trackers.py` | 추가 | `import-legacy`, `collect`, `validate`, `publish` 진입점을 제공한다. 입력·출력 경로와 프로젝트 선택을 명시하고 게시 전 검증을 강제한다. |
| `3-langgraph-fast/.env.example` | 수정 | `TRACKERS_DATA_DIR`의 미설정 동작과 로컬 수집기의 기존 `FRED_API_KEY` 재사용을 문서화한다. |
| `3-langgraph-fast/pyproject.toml`, `3-langgraph-fast/uv.lock` | 수정 | pandas·statsmodels·openpyxl 등은 로컬 수집·분석용 `trackers` extra로 관리한다. 기존 앱 기동에 분석 extra나 스냅샷이 필수가 되지 않도록 한다. |

### 검증과 문서

| 경로 | 변경 | 작업 목표 |
| --- | --- | --- |
| `1-fe-host/src/_pages/trackers/model/series.test.ts`, `simulator.test.ts` | 추가 | 원본 변환 및 가중치 테스트를 현 프로젝트 테스트 러너로 이관한다. |
| `1-fe-host/src/_pages/trackers/ui/TrackerWorkspace.stories.tsx` | 추가 | 금·구리·BTC 기본 화면과 빈 데이터·오류·오래된 데이터 상태를 검증한다. |
| `1-fe-host/tests/e2e/trackers.spec.ts` | 추가 | 인증, 프로젝트 전환, 새로고침, 차트·회귀 조작과 기존 화면 회귀를 고정한다. |
| `3-langgraph-fast/tests/domains/trackers/` | 추가 | 합성 입력으로 결과 대조, 게시 전 검증, 버전 고정과 복구를 검사한다. |
| `3-langgraph-fast/tests/server/test_trackers_api.py` | 추가 | HTTP 계약, 입력 오류, 게시본 부재, 읽기 전용 동작과 기존 서버 기동을 검사한다. |
| `3-langgraph-fast/bruno-api-tests/01-langgraph/trackers/` | 추가 | 전용 API 정상·오류와 Host 인증·우회 차단 시나리오를 실제 HTTP로 실행한다. |
| `README.md`, `docs/stock/INDEX.md`, `docs/flow/<날짜>-tracker-migration.md` | 수정·추가 | 사용자가 볼 진입점·명령어, 현재 계약·운영 방식, 결정·검증 결과를 각각 기록한다. |

위 파일 목록은 구현 기준이다. 수정된 기능이 OpenUI 컴포넌트 등록을 요구하지 않도록 Tracker 화면은 Host 전용 컴포넌트로 구성한다.

## 8. 구현 에이전트를 위한 인수인계

### 시작 전 확인

- 대상 프로젝트 루트는 `/Users/studio/workspace/projects/reason-ball/20-portfolio/1-reason-hwang`, 독립 pnpm/Turborepo 워크스페이스다. 계획 당시 브랜치는 `feature/trackers`, 대상 기준 커밋은 `ee172737`이었다. `git status --short --branch`로 현재 상태를 다시 확인하고 사용자가 작성한 계획서 및 다른 변경을 보존한다.
- 원본은 `/Users/studio/workspace/projects/private-reason-ball/4-valley-anlaysis/2-gold-tracker`이며 계획 당시 private 저장소 HEAD는 `76d538aa`였다. 실제 이관 전 원본 상태와 diff를 확인해 변경이 있으면 기준을 기록한다. 원본이 없으면 파일을 추정해 재구성하지 말고 접근 경로를 요청한다.
- [문서 지도](../../docs/INDEX.md), [서비스와 용어](../../docs/stock/INDEX.md#overview), [Host·FastAPI 아키텍처](../../docs/stock/INDEX.md#architecture), [검증](../../docs/stock/INDEX.md#validation)과 [자원 정리](../../docs/stock/INDEX.md#val-cleanup-001)를 먼저 읽는다. 프로젝트의 모든 `human-docs/`는 수정하지 않는다. 테스트 서버와 브라우저는 직접 생성한 것만 종료한다.
- 현재 Host 인증은 `1-fe-host/src/_app/api/canvas-access.ts`의 `canvasUser()`, 기존 서버 프록시는 `src/_app/api/proxy.ts`·`graph-access.ts`가 담당한다. `graphAccess`는 알려지지 않은 경로를 통과시킬 수 있으므로 Tracker 우회 차단을 명시적으로 테스트한다. `middleware.ts`는 matcher에 추가한 경로에만 실행된다.
- 원본은 비공개 저장소다. 코드 이관 요청은 승인됐지만 기존 시나리오·리서치·관측값을 공개 Git과 배포 사용자에게 공개한다는 결정은 별도다. 원본의 실제 콘텐츠는 로컬 임시 디렉터리에 보관하며, 테스트 fixture는 합성한다. 공급자 다운로드 파일과 런타임 데이터는 커밋하지 않는다.

### 원본을 읽을 순서와 대응 관계

| 원본 경로 | 확인할 책임 |
| --- | --- |
| `AGENTS.md`, `README.md`, `projects/_template/` | 신규 자산 작성 절차, 4축 계산 의미, 수집·수동 보완·발표 지연과 템플릿 필드 |
| `web/src/main.tsx`, `ProjectWorkspace.tsx` | 금 전용 화면과 구리·BTC 공용 화면, 프로젝트 전환, 탭·해시·갱신 흐름 |
| `web/src/MacroFlow.tsx`, `CausalMap.tsx`, `DailySignals.tsx`, `ScoreTracking.tsx` | 금 점수·인과맵·관측값 표시와 실제 수집 기록 대 참고 재계산 |
| `web/src/RegressionAnalysis.tsx`, `FourAxisRegression.tsx`, `PairScatter.tsx`, `WeightSimulator.tsx`, `DecisionPage.tsx`, `DataSources.tsx`, `Runbook.tsx` | 분석과 시뮬레이션, 시나리오 버전, 자료 출처, 화면별 사용법 |
| `web/src/causalPaths.json`, `decisionVersions.ts`, `sourceCatalog.ts` | 금의 프론트에 하드코딩된 설정. 기존 backend 상관 계산도 `causalPaths.json`을 직접 읽으므로 로컬 데이터와 UI의 단일 설정으로 옮긴다. 콘텐츠는 공개 범위를 확인한다. |
| `projects/registry.json`, `projects/{gold,copper,btc}/` | 기본 프로젝트와 gold-legacy / generic 차이, 프로젝트·시나리오·지표 스키마. `projects/btc/data/model_comparison.json`은 BTC 비교 리포트다. |
| `server/dashboard.py` | 기존 응답과 호출 경로. `GET /api/status`는 오래된 데이터에서 자동 수집을 시작하며, 상관·회귀 읽기도 캐시 파일을 쓸 수 있다. 이 부수효과는 CLI로 이전한다. |
| `server/main.py`, `collect_project.py`, `scoring.py`, `score_history.py` | 금 및 범용 수집과 점수, 실제 이력·참고 이력 생성. 하드코딩된 경로와 import를 주입 가능한 경계로 바꾼다. |
| `server/correlations.py`, `econometrics.py`, `four_axis_regression.py`, `compare_btc_models.py` | 상관·원본 금 회귀·기간별 금 4축 회귀·범용 및 BTC 비교. 결과와 표본, 미지원·표본 부족 상태를 보존한다. |
| `server/data/`, `server/download/`, `projects/{copper,btc}/data/` | 원본 스냅샷과 WGC 엑셀·수동 관측. 최신값과 수집 시각, 출처를 확인해 로컬 이관 입력에 사용한다. |
| `server/tests/`, `web/tests/` | 기존 공식·시차·상관·차트 변환 회귀 기준. 원본 프로젝트 명령은 `npm test`, `npm run build`이며, 구현 결과는 대상 워크스페이스 명령으로 검증한다. |

### 완료 판정과 미확정 사항

- API 옵션, 스냅샷 식별자와 파일 형식은 프론트·백엔드·CLI에서 한 계약을 사용한다. `/projects`에서 획득한 ID를 후속 요청에 전달하고, 존재하지 않거나 손상된 스냅샷은 실패로 표시한다. 기존 스냅샷을 읽는 동안 새 버전이 게시돼도 결과가 섞이지 않아야 한다.
- 일괄 수집 및 리포트 생성은 임시 위치에서 끝내고 검증 후 게시한다. 공급자별 실패, 실제 관측일과 데이터 신선도는 숨기지 않는다. 동시 게시·중단·실패 후에도 이전 버전을 읽을 수 있어야 한다.
- 1차 적용 시 금·구리·BTC의 전환·분석과 사용자 가시 콘텐츠를 모두 검증한다. 기능의 내부 파일명은 FSD와 계층 규칙을 지키면서 조정 가능하지만 API 동작과 원본 계산 결과를 빠뜨리면 안 된다.
- 유효한 Supabase 게스트 세션 허용은 계획상의 기본값이며 사용자의 명시 답변을 받지 못했다. 비공개 콘텐츠를 Git이나 배포 환경에 게시할 범위도 미확정이다. 합성 데이터와 격리 환경으로 독립 작업을 완료하고, 실제 사용자 접근을 활성화하거나 비공개 자료를 게시하기 전 이 두 결정을 사용자에게 확인한다.
- 필수 검증의 성공·실패·미실행을 stock 검증 절과 flow에 정확히 기록한다. 특히 기존 서비스 기동·경계 테스트, Bruno 실제 HTTP, Storybook, Playwright MCP 또는 Chrome DevTools MCP의 실제 사용자 조작 및 소유 자원 정리 확인이 빠지면 완료로 보고하지 않는다.

## 9. 실구동 회귀 검증 보고 (One-Page Report · PNG)

상태: **검증 통과 (`22/22 PASS`, `0 FAILED`)** · 기준선: [reports.zip](reports.zip) (`20/22 PASS`, `2 FAILED`)

- **원페이지 HTML 리포트**: [verification-report.html](verification-report.html)
- **원본 측정 JSON**: [report-assets/results.json](report-assets/results.json)
- **검증 환경**: 격리 Auth fixture(`33987`) → Host Next.js(`33983`, `TRACKERS_ENABLED=true`) → FastAPI(`33981`, `TRACKERS_DATA_DIR=.../published`) → `snap-legacy-v1` (실제 `2-gold-tracker` `import-legacy` 스냅샷). 검증 종료 후 임시 `.next-trackers-e2e` 삭제, `tsconfig.json`·`next-env.d.ts` 원복, 포트 `33981`/`33983`/`33987` 해제 확인.

### 핵심 개선 사항 (As-Is 대비)

1. **기준선 실패 2건 해결**: `T19` 테마 토글(`light → dark` 전환 및 모바일 390px `overflowPx=0`), `T20` 콘솔 오류(`[]`, `0`건).
2. **금 `PCE`/`근원 PCE` 상관 복구**: `import-legacy`에서 금 TS 메타데이터(`decisionVersions.ts`, `sourceCatalog.ts`)와 `causalPaths.json` 노드·그룹을 JSON으로 추출하고, 누락됐던 `PCE`·`근원 PCE` 노드/상관값을 정상 표출.
3. **구리·BTC `proxy` 점수 fallback**: `generic.py`가 `points`를 제거한 `latest.score` 구조를 UI가 `score ?? latest?.score`로 읽도록 수정해 구리 `-0.41`, BTC `단순 일간 +0.29` 표시를 복구.
4. **BTC A/B/C/D 모델 비교 UI 추가**: 기존 API 전용이던 `model_comparison.json`을 BTC 분석 탭 표·유의사항 카드로 통합.

### T01–T22 회귀 결과 요약

| ID | 프로젝트 | 검증 항목 | As-Is | To-Be | 주요 측정치 |
| --- | --- | --- | --- | --- | --- |
| T01 | gold | Macro Flow KPI·점수 차트·인과맵 | PASS | PASS | `h1="Gold Macro Flow"`, `kpis=4`, `nodes=19`, `canvas=10` |
| T02 | gold | 인과맵 경로 강조 및 초기화 | PASS | PASS | `dimmedNodes=5` |
| T03 | gold | 4축 월별 회귀 R²·표본 | PASS | PASS | `12개월`, `R²=0.518`, `α=-4.19` |
| T04 | gold | 일간 분석 산점도·상관표 | PASS | PASS | `corrRows=15`, `scatter=true` |
| T05 | gold | 투자 시나리오·위험표 | PASS | PASS | `tables=3` |
| T06 | gold | 출처 필터·SeriesViewer 모달 | PASS | PASS | `all=17`, `lagging=5`, `modal=1` |
| T07 | copper | 프로젝트 전환·KPI | PASS | PASS | `h1="Copper (구리) · Macro Flow"`, `kpis=4`, `proxy=-0.41` |
| T08 | copper | 구리 인과 노드·정직한 null | PASS | PASS | `nodes=10`, `honestNull=true` |
| T09 | copper | 중복 `#regression` 없음 | PASS | PASS | `regressionSections=1` |
| T10 | copper | 구리 출처·미확인·오버플로우 | PASS | PASS | `rows=15`, `unconfirmed=2`, `overflowPx=0` |
| T11 | btc | BTC KPI 4종 | PASS | PASS | `$49,345.75`, `$49,206.2`, `S_extended +0.12`, `단순 일간 +0.29` |
| T12 | btc | 이중 점수 전환 | PASS | PASS | `S_extended ↔ S_daily` |
| T13 | btc | 인과맵 필터·노드 모달 | PASS | PASS | `dimmedNodes=5`, `modalVisible=true` |
| T14 | btc | 월별 OLS lag 0/1 전환 | PASS | PASS | `lag=0 (R²=0.326, n=35)` ↔ `lag=1 (R²=0.181, n=34)` |
| T15 | btc | PairScatter 변환 토글 | PASS | PASS | `log_change(0.355)` ↔ `level(0.032)` |
| T16 | btc | 상관표 정렬·포맷 | PASS | PASS | `rows=11`, `abs` 정렬, `00:00:00` 없음 |
| T17 | btc | 실시간 P&L 재계산 | PASS | PASS | `$10k → +$475`, `$20k → +$950` |
| T18 | btc | BTC 출처 필터·오버플로우 | PASS | PASS | `all=12`, `타깃(2)`, `후행(4)`, `overflowPx=0` |
| T19 | btc+gold | 테마 전환·모바일·왕복 | FAIL | **PASS** | `light→dark`, `mobOverflow=0`, `Gold Macro Flow` |
| T20 | global | 콘솔 오류 0건 | FAIL | **PASS** | `[]` |
| T21 | global | 미포착 pageerror 0건 | PASS | PASS | `[]` |
| T22 | global | HTTP ≥ 400 응답 0건 | PASS | PASS | `[]` |

### 대표 스크린샷 (PNG)

| 화면 | As-Is (reports.zip) | To-Be (1-reason-hwang) |
| --- | --- | --- |
| Gold Macro Flow | ![asis gold flow](report-assets/asis-gold-flow.png) | ![tobe gold flow](report-assets/tobe-gold-flow.png) |
| Gold 지표 추이 및 분석 | ![asis gold daily](report-assets/asis-gold-daily.png) | ![tobe gold daily](report-assets/tobe-gold-daily.png) |
| Copper Macro Flow | ![asis copper flow](report-assets/asis-copper-flow.png) | ![tobe copper flow](report-assets/tobe-copper-flow.png) |
| BTC Macro Flow | ![asis btc flow](report-assets/asis-btc-flow.png) | ![tobe btc flow](report-assets/tobe-btc-flow.png) |
| BTC 지표 추이·회귀·모델 비교 | ![asis btc daily](report-assets/asis-btc-daily.png) | ![tobe btc daily](report-assets/tobe-btc-daily.png) |
| BTC 모바일 (390px) | ![asis btc mobile](report-assets/asis-btc-mobile.png) | ![tobe btc mobile](report-assets/tobe-btc-mobile.png) |

추가 화면: [Gold 시나리오](report-assets/tobe-gold-decision.png) · [Copper 출처](report-assets/tobe-copper-sources.png) · [BTC 시나리오](report-assets/tobe-btc-decision.png) · [BTC 출처](report-assets/tobe-btc-sources.png)
