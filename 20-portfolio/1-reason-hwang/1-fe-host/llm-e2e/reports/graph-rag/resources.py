"""Summarize the matched five filings, retaining failed and retried work."""
import html
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[4]
DATA = ROOT / "assets/sec-modeling"
RATE = {"gpt-5.6-sol": (5, 30), "gpt-6-luna": (.10, .50)}


def table(caption, headers, rows):
    return ('<div class="table"><table><caption>' + html.escape(caption)
            + '</caption><thead><tr>' + ''.join('<th>' + html.escape(h) + '</th>' for h in headers)
            + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(
                '<td>' + html.escape(str(value)) + '</td>' for value in row) + '</tr>' for row in rows)
            + '</tbody></table></div>')


def triplet(values, precision):
    return " / ".join(f"{v:,.{precision}f}" for v in (min(values), max(values), mean(values)))


def oauth_price(provider):
    models = provider["models"]
    if len(models) != 1 or models[0] not in RATE:
        return None
    inp, out = RATE[models[0]]
    usage = provider["usage"]
    return (inp * usage.get("input_tokens", usage.get("prompt_tokens", 0))
            + out * usage.get("output_tokens", usage.get("completion_tokens", 0))) / 1e6


def render_substages(data):
    labels = {
        "chunking": "본문 분할", "statements": "진술 추출",
        "entitiesAndValidation": "개체·관계 추출 및 검증", "topicScoring": "주제 분류",
        "embeddingAndIndex": "임베딩 및 색인", "validationAndPublication": "검증 및 게시",
    }
    rows = []
    for status, state in (("published", "게시"), ("failed", "실패까지")):
        for phase, label in labels.items():
            samples = []
            for run in data["runs"]:
                measure = run.get("model2Substages", {}).get(phase, {})
                if run["status"] != status or measure.get("elapsedSeconds") is None:
                    continue
                provider = measure.get("provider", {})
                oauth = direct = 0
                if phase == "embeddingAndIndex":
                    direct = provider.get("embeddingTokensWithReservations", 0) * .02 / 1e6
                elif provider:
                    oauth = oauth_price(provider)
                samples.append([measure["elapsedSeconds"], oauth, direct])
            values = []
            for col, precision in enumerate((2, 5, 6)):
                observed = [x[col] for x in samples if x[col] is not None]
                values.append(triplet(observed, precision) if observed else "미계측")
            rows.append([state, label, len(samples), *values])
    completed = table("모델링 2 세부 단계 · 계측 실행별 최소 / 최대 / 평균",
                      ["실행 결과","단계","표본 수","시간(초)","OAuth 환산($)","임베딩($)"], rows)
    partial = []
    for run in data.get("inFlightModeling2Milestones", []):
        for phase, record in run["measuredSubstagesSoFar"].items():
            provider = record.get("providerSoFar", {})
            oauth = oauth_price(provider) if provider and phase != "embeddingAndIndex" else 0
            emb = provider.get("embeddingTokensWithReservations", 0) * .02 / 1e6
            seconds = record["elapsedSeconds"]
            partial.append([run["accession"],labels[phase],record["observedSpans"],
                            f"{seconds:.2f}" if seconds is not None else "미계측",
                            f"{oauth:.5f}" if oauth is not None else "미계측",f"{emb:.6f}"])
    return completed + (table("진행 중 공시 · 측정 시각까지 집계한 부분값",
                              ["공시","단계","측정 구간 수","시간(초)","OAuth 환산($)","임베딩($)"], partial) if partial else "")


def render_bottlenecks(data):
    control = json.loads((DATA / "industry-pilot-topic-worker-comparison.json").read_text())
    baseline, parallel = control["runs"]
    return (f'<h3>모델링 2에 시간이 걸리는 이유와 개선 결과</h3><p>한 공시에서 Item마다 진술 추출, '
            f'개체·관계 추출 및 복원 검증, 분류를 수행한다. 입력이 커지면 외부 모델 호출과 재시도가 늘어난다. '
            f'LRCX의 실패한 444.9초 실행에서는 개체·관계 및 검증 구간 251.2초, 진술 추출 102.8초, 주제 분류 79.6초가 관측됐다. '
            f'구간은 서로 겹칠 수 있다. 문서 1건의 예만으로 모든 공시에 같은 비율을 적용할 수 없다.</p>'
            f'<p>동일한 MU Item 1의 진술 {control["propositionCount"]}개를 분류할 때 워커 하나에서 '
            f'{baseline["durationSeconds"]:.1f}초, 워커 넷에서 {parallel["durationSeconds"]:.1f}초가 걸렸다. '
            f'주제 배정이 일치한 진술은 148개였다. 병렬화는 시간을 줄였지만, 재실행 결과의 변동을 정기적으로 확인해야 한다.</p>'
            '<p>QCOM의 463초 실패를 조사해 원문이 “Item 6. (Reserved)” 한 줄인 항목에서 오류를 3.4초 만에 재현했다. '
            '모델링 1에 해당 제목을 보존하고 모델링 2에서는 이 형태만 제외한다. 실질적인 진술이나 잘못된 분류 결과의 검증은 유지한다. '
            '추출이 비싼 산업 규모에서는 본문과 벡터를 재사용하고, 정밀 추출은 질문에 필요한 문단부터 추가하는 경로를 비교했다.</p>')


def render_indexes():
    tests = json.loads((DATA / "industry-index-validation.json").read_text())
    rows = []
    for run in tests["runs"]:
        results = run["results"]
        rows.append([run["asOf"], run["mode"], median(results["sec-index-baseline"]["elapsedMs"]),
                     median(results["sec-index-ann"]["elapsedMs"]), run["evidenceOverlap"]])
    return ("<h3>Neo4j 물리 색인과 롤백 확인</h3><p>동일한 본문 조각 3,245개와 벡터를 격리 DB에 복제했다. "
            "전문 검색과 벡터 색인이 모두 ONLINE 상태가 되었고 생성까지 6.4초가 걸렸다. 날짜 제한이 강한 경우 후보를 다시 채우면서 지연이 늘었다. "
            "각 조건은 3회 측정했다. 원래 DB의 게시 포인터 26개는 실험 전후 동일했다. "
            "정렬한 게시 ID·세대 ID 파일의 SHA-256은 6b1295a10bda9f9e20c4fbd521a9fa85a4123fb4e12d784944a9911de797953e였다.</p>"
            + table("동일 질의·기준일별 검색 시간 중앙값과 근거 일치", ["기준일","방식","정확 검색(ms)","색인 검색(ms)","상위 10개 중 일치"], rows))


def render_published_profile(data):
    stages = defaultdict(list)
    decision = defaultdict(list)
    for run in data["runs"]:
        if run["status"] != "published":
            continue
        if run["stage"] == 1:
            if run["schedule"] != "initial graph":
                continue
        elif run.get("classificationProfile") != "sec-oauth-ordinal/2":
            continue
        providers = run["providers"]
        direct = providers.get("embedding", {}).get("embeddingTokensWithReservations", 0) * .02 / 1e6
        oauth = sum(oauth_price(provider) for purpose, provider in providers.items() if purpose != "embedding")
        stages[run["stage"]].append([run["durationSeconds"], oauth, direct])
        for purpose in ("model2-topic", "model3-selection"):
            if purpose in providers:
                provider = providers[purpose]
                decision[purpose].append([provider["attempts"], oauth_price(provider)])
    rows = []
    for stage in (1, 2, 3):
        samples = stages[stage]
        values = [triplet([r[col] for r in samples], p) if samples else "미계측"
                  for col, p in enumerate((2, 5, 6))]
        rows.append([stage, len(samples), *values])
    detail = []
    for purpose, values in sorted(decision.items()):
        detail.append([purpose, len(values), triplet([v[0] for v in values], 1),
                       triplet([v[1] for v in values], 5), "$0"])
    return (table("현재 분류 방식으로 게시한 실행만 집계 · 공시당 최소 / 최대 / 평균",
                  ["단계","표본 수","시간(초)","전체 OAuth 환산($)","직접 임베딩($)"], rows)
            + table("분류·선택 호출만 집계 · 게시 실행의 최소 / 최대 / 평균",
                    ["호출 목적","표본 수","OAuth 호출 수","OAuth 환산($)","별도 Decisions 청구"], detail))


def render_resources():
    data = json.loads((DATA / "industry-pilot-full-resource.json").read_text())
    output = ['<h3>동일한 다섯 공시의 모델링 자원</h3>',
              f'<p>측정 시각 {html.escape(data["asOfUtc"])} · 완료·실패한 실행을 공시별로 먼저 합산했다. 진행 중인 호출은 표본 통계에서 제외한다. 모델링 1을 별도 DB 초기화용으로 반복 실행한 건은 한 번만 센다. 워커 RSS는 공시별 최고값, 시간은 실패 포함 시도 합이다.</p>']
    totals = defaultdict(list)
    for row in data["runs"]:
        key = (row["stage"], row["ticker"])
        if row["stage"] == 1 and key in totals:
            continue
        if row["status"] in ("published", "failed"):
            totals[key].append(row)
    details = []
    stats = defaultdict(list)
    for (stage,ticker), rows in sorted(totals.items()):
        oauth = embedding = seconds = 0
        db_bytes = rss = 0
        for row in rows:
            seconds += row["durationSeconds"]
            rss = max(rss, row.get("workerPeakRssBytes") or 0)
            db_bytes += (row.get("neo4jDiskDeltaBytes") or {}).get("databases", 0)
            for purpose, provider in row["providers"].items():
                usage = provider["usage"]
                if purpose == "embedding":
                    embedding += provider["embeddingTokensWithReservations"] * .02 / 1e6
                else:
                    amount = oauth_price(provider)
                    if amount is None:
                        raise ValueError(f"Unpriced OAuth usage for {purpose}")
                    oauth += amount
        published = any(r["status"] == "published" for r in rows)
        metrics = [seconds,oauth,embedding,rss/1048576,db_bytes/1048576]
        stats[stage].append((published, metrics))
        details.append([stage,ticker,len(rows),"게시" if published else "실패",f"{seconds:.1f}",
                        f"{oauth:.5f}",f"{embedding:.6f}",f"{metrics[3]:.1f}",f"{metrics[4]:.1f}"])
    phases = []
    for stage,items in sorted(stats.items()):
        metrics = [i[1] for i in items]
        phases.append([stage,f"{sum(i[0] for i in items)}/{len(items)}"]+
                      [triplet([m[j] for m in metrics],p) for j,p in enumerate((1,5,6,1,1))])
    units=["실행 시간(초)","OAuth 공개가 환산(USD)","직접 임베딩(USD)","워커 RSS(MiB)","DB 증가(MiB)"]
    output.append(table("관측 공시당 최소 / 최대 / 평균", ["단계","관측 공시 중 게시"]+units, phases))
    output.append(table("공시별 시도 합계",["단계","기업","시도","게시 상태"]+units,details))
    output.append('<p>OAuth는 구독 경로의 입력·출력 토큰을 캐시 할인 없이 환산한 비교 금액이다. 별도 생성 API 사용액은 0이다. 직접 임베딩은 응답 사용량과 미확정 예약분에 백만 토큰당 $0.02를 적용한다. DB 파일 증가량에는 Neo4j의 선할당이 영향을 준다. <a href="https://developers.openai.com/api/docs/pricing/">공개 API 단가</a></p>')
    output.extend([render_published_profile(data), render_substages(data), render_bottlenecks(data), render_indexes()])
    return "\n".join(output)
