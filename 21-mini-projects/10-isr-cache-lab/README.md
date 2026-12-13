# ISR 캐시 실험실

Vercel 없이 실행한 Next.js 인스턴스 A·B에서 Streaming SSR, 인스턴스별 ISR과 Redis 공유 ISR을 비교합니다. [피클플러스의 ISR 운영 사례](https://pickle.plus/tech-blog/posts/isr-without-vercel/)에서 다룬 다중 인스턴스 캐시 문제를 로컬 Docker Compose로 재현합니다.

## 실행

Docker Engine 및 Compose v2, Node.js 22 이상, pnpm이 필요합니다. 저장소 루트에서 실행합니다.

```sh
cd 21-mini-projects/10-isr-cache-lab
pnpm install --frozen-lockfile
pnpm lab:up
```

[인스턴스 A](http://127.0.0.1:3411)에서 아래 순서로 진행합니다. [인스턴스 B](http://127.0.0.1:3412)에서도 상품 페이지를 직접 열 수 있습니다. 포트는 `LAB_PORT_A`, `LAB_PORT_B`로 바꿀 수 있습니다.

1. **A → B 응답 조회**를 눌러 두 인스턴스에 상품 페이지를 요청합니다. 같은 가격과 서로 다른 HTML 렌더 ID가 표시됩니다.
2. 새 가격을 입력하고 **저장 · 경로 무효화**를 누릅니다. A에만 무효화 요청이 도착합니다.
3. **A → B 응답 조회**를 다시 누릅니다. A에는 새 가격, B에는 이전 가격이 표시됩니다. 비교는 최초 조회 후 5분 안에 진행합니다.
4. 같은 디렉터리에서 `CACHE_MODE=shared pnpm lab:up`을 실행해 A와 B를 공유 캐시 모드로 다시 시작합니다. 1–3단계를 반복하면 B는 A와 같은 렌더 ID를 보여주고, 가격 변경 후에도 두 응답이 일치합니다. 모드를 바꿔도 원본 가격은 유지됩니다.

대시보드는 실제 상품 HTTP 응답의 `x-nextjs-cache` 헤더와 초기 HTML의 가격 및 렌더 정보를 보여줍니다. 실험을 끝내려면 `pnpm lab:down`을 실행합니다.

## 60개 상품 비교 실험

카탈로그는 인기 상품 5개, 일반 상품 15개, 롱테일 상품 40개로 구성합니다. 상품 하나를 렌더링할 때 별도 HTTP 백엔드에서 다섯 API를 호출합니다. 벤치마크는 모드별로 콜드 조회, 인기 상품에 집중된 예열 후 조회, 4개 상품 가격 인상·인하, 변경 직후 조회를 실행합니다. 세 모드가 각 회차에서 동일한 요청 순서를 쓰고 시작 순서는 회차마다 바뀝니다.

```sh
pnpm bench:traffic --output /tmp/isr-benchmark.json
```

[AS-IS / TO-BE 비교 보고서](docs/flow/2026-11-24-isr-as-is-to-be.md) · [회차별 측정 JSON](docs/flow/2026-11-24-isr-benchmark.json)

## 검증

| 명령 | 확인 대상 |
| --- | --- |
| `pnpm build` | Next.js 프로덕션 빌드 |
| `pnpm test` | RSC 직렬화 왕복과 시드 기반 상품 트래픽 구성 |
| `pnpm verify` | 별도 Compose 프로젝트에서 두 모드의 가격·렌더 ID와 RSC 응답 검증. 임시 포트 사용 후 컨테이너 정리 |
| `pnpm bench:traffic` | SSR·로컬 ISR·Redis ISR을 3회씩 비교. 임시 포트 사용 후 컨테이너 정리 |
| `pnpm bench:codec` | 동일한 256 KiB Buffer의 숫자 배열·Base64 저장 크기, reviver 호출 수, 파싱 시간 비교 |

[실습 설계](docs/stock/business.md) · [시스템 설계](docs/stock/system.md)
