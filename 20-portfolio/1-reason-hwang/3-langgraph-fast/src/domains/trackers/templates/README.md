# Tracker Template Guide

공개 저장소에는 이 템플릿과 합성 테스트 fixture만 보관합니다.
실제 프로젝트 정의(`sources.json`, `causalPaths.json`, `decisionVersions.json`), 공급자 다운로드 원본, 게시 스냅샷(`TRACKERS_DATA_DIR`)은 저장소 바깥 관리 경로에 둡니다.

- 수치마다 출처·단위·관측일을 명시합니다.
- 발표 시각과 관측일을 구분합니다.
- 미확인 값은 `null`로 유지하고 이전값을 최신값처럼 표시하지 않습니다.
