# 리서치 캔버스 문서

**처음 운영할 때는 [첫 10분과 로컬 기동](stock/INDEX.md#setup)부터 시작하세요.**

- 장애가 나면 [로그 위치](stock/INDEX.md#service-logs)와 [증상별 복구](stock/INDEX.md#triage)를 확인합니다.
- 검색 화면을 고칠 때는 [코드 경로와 회귀 검사](stock/INDEX.md#maintain-sec)를 따라갑니다.
- 버전 전환 전에는 [배포와 롤백](stock/INDEX.md#release), [리허설 결과와 미확인 범위](stock/INDEX.md#validation)를 확인합니다.

- [통합 설계 문서](stock/INDEX.md)에서 서비스 실행, 기능, 개발·운영과 검증 기준을 확인합니다.
- [시작 가이드](human-docs/시작가이드.md), [전체 시스템 런북](human-docs/system-runbook.html), [캔버스 실습 런북](human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html)은 작성자 참고 자료입니다.

워크스페이스 루트에서 `pnpm docs:view`를 실행하고 [로컬 문서 뷰어](http://127.0.0.1:4173/)를 엽니다.

왼쪽에서 **현재 설계** 또는 **원본 노트**를 열거나 제목과 본문을 검색합니다. 검색 결과를 선택하면 해당 문서나 절로 이동합니다. 뷰어는 루프백 주소에서 `docs/stock/`과 `docs/human-docs/`의 로컬 Markdown을 읽습니다. 로컬 설정 메모도 표시될 수 있으므로 서버를 외부에 공개하지 마세요.

본문은 로컬 자산을 사용하며 외부 이미지·스크립트를 자동으로 읽지 않습니다. 저장소의 코드나 패키지 문서 링크는 Markdown 원본에서 열 수 있습니다. 화면 검증 보고서는 인접한 `images/`가 필요하므로 체크아웃의 [보고서 HTML](assets/research-canvas/ux-review/report.html)을 열어 봅니다.

<a id="doc-stock-001"></a>

## DOC-STOCK-001 · 현재 상태와 변경 이력

현재 계약·검증 범위·미해결 사항은 [통합 설계 문서](stock/INDEX.md)에 기록합니다. 이전 설계 문서와 날짜별 기록은 Git에서 확인합니다.

```sh
git show 06379adf:20-portfolio/1-reason-hwang/docs/stock/tech-shared/workspace.md
git ls-tree -r --name-only 06379adf -- docs/flow
```
