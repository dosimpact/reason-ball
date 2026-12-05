# Ollama 운영 설계

## OLLAMA-RUNTIME-001

[Ollama 실행 가이드](../../../../../infra/3-ollama/README.md)는 Apple Silicon 네이티브와 독립 Docker Compose 사용법을 제공한다. 네이티브 기본 주소는 `http://127.0.0.1:11434`다. OpenAI 호환 클라이언트의 base URL은 같은 주소의 `/v1`이다.

- 네이티브는 `~/.ollama/models`를 기본 모델 저장소로 사용한다. 관리 중인 기존 서비스에서 Ollama를 교체할 때도 이 저장소를 공유한다.
- Compose는 공식 `ollama/ollama:0.40.21` Linux 이미지를 사용한다. 호스트에는 루프백으로만 공개하며 `OLLAMA_PORT`로 호스트 포트를 변경한다. 모델 볼륨은 프로젝트에 귀속된다.
- Compose는 선택적으로 단독 기동한다. 루트 `pnpm infra:up`이나 Graph RAG Compose에는 Ollama가 포함되지 않는다.
- macOS의 Linux 컨테이너에서는 Apple Metal을 사용할 수 없다. `embeddinggemma-2:270m-nvfp4-text`의 검증된 실행 경로는 Apple Silicon 네이티브 MLX GPU다. 기본 CPU Compose에서는 `qwen3-embedding:0.6b`로 OpenAI 호환 경로를 확인한다.

## 검증

2026-12-06 기준 [Ollama 0.40.21](https://github.com/ollama/ollama/releases/tag/v0.40.21)에서 CLI와 네이티브 기본 포트의 `/api/version`이 일치했다. `/api/embed`와 `/v1/embeddings`의 한국어·영어 배치가 각각 768차원 벡터 2개를 반환했다. 서버 로그에서 Apple M2 Max, MLX `device=gpu`, 모델 아키텍처 `EmbeddingGemma2Model`을 확인했다. 재현 명령은 위 [실행 가이드](../../../../../infra/3-ollama/README.md)에 있다.

Linux arm64 Compose에서 구성 확인, 헬스체크, `qwen3-embedding:0.6b`의 `/v1/embeddings` 1,024차원 응답과 `down` 후 재기동 시 모델 영속성을 검증했다. 검증 전용 컨테이너·네트워크·볼륨은 정리했다.
