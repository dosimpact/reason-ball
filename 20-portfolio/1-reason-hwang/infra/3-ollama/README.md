# Ollama

Apple Silicon에서 EmbeddingGemma 2를 MLX GPU로 실행하려면 macOS 네이티브 Ollama를 사용한다. Docker Compose는 Linux 컨테이너로 별도의 CPU 실행 경로를 제공한다. 포트, 모델 저장소, 검증 범위는 [Ollama 운영 설계](../../docs/stock/tech-shared/infra/3-ollama/INDEX.md)에서 확인한다.

## Apple Silicon 네이티브

[Ollama 공식 macOS 릴리스](https://github.com/ollama/ollama/releases/latest)에서 설치한다. CLI 아카이브를 사용하는 경우 실행 파일과 함께 배포되는 러너 및 라이브러리를 같은 디렉터리에 유지한다. 기존 서비스가 있으면 해당 서비스의 설치 방식으로 업그레이드하거나 이전 서비스를 종료한 후 새 서비스를 기동한다.

```sh
ollama --version
curl -fsS http://127.0.0.1:11434/api/version
ollama pull embeddinggemma-2:270m-nvfp4-text
curl -fsS http://127.0.0.1:11434/v1/embeddings \
  -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer ollama' \
  -d '{"model":"embeddinggemma-2:270m-nvfp4-text","input":["연차 보고서","Annual report"]}' \
  | jq '[.data[].embedding | length]'
```

예상 결과는 `[768, 768]`이다. OpenAI SDK를 사용하는 경우 `base_url`은 `http://127.0.0.1:11434/v1`, 형식상 필요한 `api_key`는 `ollama`로 지정한다. 모델 로드 시 서버 로그에서 `MLX engine initialized`, `device=gpu` 및 `EmbeddingGemma2Model`을 확인한다.

## Docker Compose

프로젝트 루트에서 실행한다. 네이티브 Ollama와 함께 실행하기 위해 아래 예시는 별도 포트 `11435`를 사용한다. `OLLAMA_PORT`를 생략하면 호스트의 기본 포트는 `11434`다. Compose 플러그인 대신 독립 CLI가 설치된 환경에서는 `docker compose`를 `docker-compose`로 바꾼다.

```sh
OLLAMA_PORT=11435 docker compose -f infra/3-ollama/compose.yaml up -d --wait
OLLAMA_PORT=11435 docker compose -f infra/3-ollama/compose.yaml exec -T ollama ollama pull qwen3-embedding:0.6b
curl -fsS http://127.0.0.1:11435/v1/embeddings \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3-embedding:0.6b","input":"Annual report"}' \
  | jq '[.data[].embedding | length]'
OLLAMA_PORT=11435 docker compose -f infra/3-ollama/compose.yaml down
```

예상 결과는 `[1024]`다. Docker 모델은 Compose 볼륨에 보존된다. `down`은 컨테이너와 네트워크를 제거하며 모델 볼륨은 유지한다. 모델을 변경하면 임베딩과 인덱스를 해당 모델로 다시 생성해야 한다.
