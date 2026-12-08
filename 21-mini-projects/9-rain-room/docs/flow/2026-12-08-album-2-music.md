# 2집 앨범 음악 반입

- 날짜: 2026-12-08
- 맥락: 사용자가 Focus_Journeys 68곡과 2집 곡을 합친 앨범을 앱에서 재생하길 요청함.
- 변경:
  - 해시가 같은 중복 2개(`Terrace_at_Seven copy`, `Evening_Breeze_on_the_Terrace`)를 제외하고 `Terrace_at_Seven`을 유지함.
  - 128곡을 `Focus_Journeys_001`~`128`로 통일함. 001–068은 기존 Focus_Journeys 순서, 069–128은 2집 원제 알파벳순.
  - 원본을 `sample/Focus_Journeys_NNN/`(MP3 + 태그 MD)로 옮기고 `copy-music-assets.mjs --replace-all`로 서비스 복제본 151곡을 갱신함. 임시 폴더 `앨범2집/`은 제거함.
  - `MUSIC_CATEGORIES`에 `album-2`(2집 앨범)를 추가하고 128곡을 카탈로그 끝에 등록함. ko/en/zh `musicCategories`·`musicTags`를 추가함.
- 태그: 사용자 태그가 있는 105(원제 Sunlight_on_Porcelain: 차분,평온,신비)·120(원제 Unfinished_Notebook: 새벽,차가움,집중)은 `user-provided`. 나머지는 임시 `2집,포커스,여정` + `provisional-context`. 071(Amber_Morning_Breeze)·107(Terrace_at_Seven)은 태그 메모가 비어 있었음.
- 이유: 기존 카테고리 필터·큐·설정 저장 흐름을 그대로 재사용하여 앨범 그룹을 최소 변경으로 제공함.
- 현재 설계: `../../aidlc/spaces/default/knowledge/documents/frontend-architecture.md` 음원 반입 절, `business-book.md` 음악 행.
- 검증: `validate:music` 151곡 통과, `tests/music.test.ts`·`tests/music-queue.test.ts` 12개 통과. 로컬 의존성 미설치(pnpm 12.4.1 전환 실패)로 전체 테스트·타입 검사·빌드는 미실행.
- 후속: 임시 태그를 실제 태그로 교체, 서비스 음원 약 650MB에 따른 저장소·번들 용량 검토.

## SSOT 전환 (`sample/` 제거)

- 날짜: 2026-12-08
- 맥락: 원본 보관용 `sample/` 폴더가 불필요하며 `apps/web/src/shared/audio/assets/music/`만으로 단일 원천(SSOT)을 유지하기로 결정함.
- 변경:
  - `sample/` 폴더 및 `apps/web/scripts/copy-music-assets.mjs` 삭제.
  - `README.md`, `biome.json`, `aidlc/spaces/default/memory/project.md`, `aidlc/spaces/default/knowledge/documents/frontend-architecture.md`에서 `sample/` 및 복사 스크립트 참조를 제거하고 `assets/music/` SSOT 기준으로 갱신.
  - `aidlc/spaces/default/knowledge/documentkb/` 복제본 및 해시(`index.json`, `metadata.json`, `content.md`) 동기화.
- 검증: `validate:music` 151곡 통과, `tests/music.test.ts`·`tests/music-queue.test.ts` 12개 통과.

