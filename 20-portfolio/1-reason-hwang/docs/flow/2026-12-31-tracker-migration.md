# 2026-12-31 · 금·구리·BTC Tracker 이관 기록

- **기준 커밋**: 대상 `feature/trackers` @ `ee172737`, 비공개 원본 `4-valley-anlaysis/2-gold-tracker` @ `76d538aa`
- **영향 stock 절**: [docs/stock/INDEX.md#trackers](../stock/INDEX.md#trackers)

## 확정된 설계 결정

1. **게스트 포함 세션 허용**: `TRACKERS_ENABLED=true`와 기존 `canvasUser()`(`claims.role === "authenticated"`) 조합으로 비인증 `401`, 비활성 `404`를 적용한다.
2. **비공개 콘텐츠 분리**: 실제 `2-gold-tracker` 데이터·시나리오·엑셀은 Git 밖 `TRACKERS_DATA_DIR`에만 게시하고, 저장소에는 코드·템플릿·합성 fixture만 둔다.
3. **BTC 모델 비교 UI 포함**: `GET /projects/btc/model-comparison` API와 함께 BTC 대시보드에 A/B/C/D 진단 표/유의사항 카드를 포함한다(계산은 CLI 전용).
4. **ARCH-006 준수 및 wheel 포함**: `server/trackers`는 `application/trackers/queries.py`를 통해 `domains/trackers/snapshot.py`만 읽기 전용으로 호출하고, `pyproject.toml` wheel `only-include`에 `src/application`을 추가한다.
5. **Host 라우팅·프록시 방어**: `middleware.ts`의 조건문과 `matcher`에 `/trackers`·`/trackers/:path*`·`/api/trackers/:path*`를 함께 추가해 운영 환경 404 함정을 제거하고, `graph-access.ts`에서 `trackers`를 차단 목록에 넣어 범용 프록시 3곳의 우회 접근을 막는다.

## 원본 대비 변경·기준 대조

- `GET /api/status`의 XAUS 실시간 호출·자동 수집 및 GET 시 캐시 쓰기 부수효과를 제거하고 CLI(`scripts/trackers.py`)로 이전했다.
- 원본 데이터 격리 리허설(`snap-legacy-v1`): `gold_composite=0.686625`(원본 일치), `gold_corr_pairs=15`(일치), `gold_4axis_1y` `n=12, r2=0.517624`, `gold_legacy_reg` `n=735, r2=0.181454`(원본 캐시 `n=734, r2=0.180705` 대비 최신 시계열 1행 차이), `copper_corr_pairs=0`(일치), `btc_corr_pairs=11`(일치), `btc_reg_3y_lag0` `n=35, r2=0.326045`, BTC `model_comparison` 4개 모델 모두 `ready`.
- `gold`+`four-axis`+`lag=1` 및 `gold`+`legacy`+`years|lag`는 명시적으로 `422`를 반환한다.

## 검증 결과 및 미실행 범위

- **통과**: `lint:architecture` (0 violations, 0 stale), `ruff check` (tracker 0건), `pyright` (`server/trackers`, `application/trackers` 0건), `pytest` 5/5, `test:wheel`, Bruno `01-langgraph/trackers` 5/5 (10/10 assertion, 임시 포트 2991 종료 확인), Host `steiger` 0건, 변경 파일 `eslint` 0건, `node --test` 22/22(원본 5종 + 프록시 차단), Storybook 빌드 및 헤드리스 Chromium 5개 스토리 무오류 확인, 원본 데이터 `publish v1 → validate → publish v2 → rollback v1` 리허설.
- **참고/기존 진단**: Host 전체 `eslint .`의 `llm-e2e/test-assets/register-canvas-cases.ts` 오류 1건 및 `tsc --noEmit`의 `llm-e2e/reports/runs/graph-dec13-followup/*.spec.ts` 오류 19건은 본 작업 이전/무관 파일이다.
- **후속 검증**: 실제 Supabase 로그인 세션 연동 브라우저 E2E 및 운영 배포 시 FastAPI 포트 외부 차단 확인.
