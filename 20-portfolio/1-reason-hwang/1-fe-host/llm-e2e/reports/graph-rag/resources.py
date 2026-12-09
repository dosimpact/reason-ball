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


def qualifying_chunker(run, data):
    if run.get("chunkerVersion") == "sec-chunker/7":
        return True
    return run.get("chunkerVersion") == "sec-chunker/6" and any(
        x["accession"] == run["accession"] and x["sameRawChunksAndNoteTreatment"]
        for x in data.get("modeling2ChunkerV6V7Equivalence", []))


def render_substages(data):
    labels = {
        "chunking": "본문 분할", "statements": "진술 추출",
        "entitiesAndValidation": "개체·관계 추출 및 검증", "topicScoring": "주제 분류",
        "embeddingAndIndex": "임베딩 및 색인", "validationAndPublication": "검증 및 게시",
    }
    rows = []
    for status, state in (("published", "현행·동등 게시"), ("published", "이전 버전 게시"), ("failed", "실패까지")):
        for phase, label in labels.items():
            samples = []
            for run in data["runs"]:
                measure = run.get("model2Substages", {}).get(phase, {})
                if run["status"] != status or measure.get("elapsedSeconds") is None:
                    continue
                if status == "published" and qualifying_chunker(run, data) != (state == "현행·동등 게시"):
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
    eligibility = [[row["ticker"], row["model1ItemCount"], row["originalChunks"], row["eligibleChunks"]]
                   for row in data.get("chunkerV7Preflight", [])]
    return (f'<h3>모델링 2에 시간이 걸리는 이유와 개선 결과</h3><p>한 공시에서 Item마다 진술 추출, '
            f'개체·관계 추출 및 복원 검증, 분류를 수행한다. 입력이 커지면 외부 모델 호출과 재시도가 늘어난다. '
            f'LRCX의 실패한 444.9초 실행에서는 개체·관계 및 검증 구간 251.2초, 진술 추출 102.8초, 주제 분류 79.6초가 관측됐다. '
            f'구간은 서로 겹칠 수 있다. 문서 1건의 예만으로 모든 공시에 같은 비율을 적용할 수 없다.</p>'
            f'<p>동일한 MU Item 1의 진술 {control["propositionCount"]}개를 분류할 때 워커 하나에서 '
            f'{baseline["durationSeconds"]:.1f}초, 워커 넷에서 {parallel["durationSeconds"]:.1f}초가 걸렸다. '
            f'주제 배정이 일치한 진술은 148개였다. 병렬화는 시간을 줄였지만, 재실행 결과의 변동을 정기적으로 확인해야 한다.</p>'
            '<p>QCOM의 463초 실패를 조사해 원문이 “Item 6. (Reserved)” 한 줄인 항목에서 오류를 3.4초 만에 재현했다. '
            '모델링 1에 해당 제목을 보존하고 모델링 2에서는 이 형태만 제외한다. 실질적인 진술이나 잘못된 분류 결과의 검증은 유지한다. '
            '추출이 비싼 산업 규모에서는 본문과 벡터를 재사용하고, 정밀 추출은 질문에 필요한 문단부터 추가하는 경로를 비교했다.</p>'
            '<p>SNPS Item 1에서는 제목 한 줄만 본 모델이 “추출할 진술이 없다”는 설명을 생성했고 그 설명을 다시 분류하다 실패했다. '
            '제목 단독 조각을 구분한 뒤 실제 본문 14조각에서 진술 113개와 사실 144개가 나왔다. MU의 재고 주석은 단독 제목을 원문으로 남기되 진술 0개로 처리하고, 이웃 조각의 실제 재고 설명에서 진술을 추출했다. '
            '두 수치는 해당 Item 재현 실험이며 공시 전체의 게시 결과는 위 표에서 확인할 수 있다.</p>'
            + table("다섯 공시의 조각 전처리 검증", ["기업","모델링 1 Item","최초 조각","처리 대상 조각"],eligibility))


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


def render_followups():
    data = json.loads((DATA / "industry-enterprise-synthesis-results.json").read_text())
    rows = []
    for arm, label in (("control","기존 발췌"), ("treatment","공시 ID와 확장 발췌")):
        measure = data["summary"][arm]
        rows.append([label, measure["responses"], measure["passes"], measure["synthesisVisibleAnchors"],
                     f'{measure["inputTokens"]:,}', f'{measure["outputTokens"]:,}', f'{measure["medianResponseSeconds"]:.2f}'])
    return ("<h3>검색 결과를 고정한 후속 실험</h3><p>별도로 고정한 한·영 기업 생태계 문항 15개에서 같은 검색 순위와 같은 8개 근거를 사용했다. "
            "기존 답변에는 최대 420자를 제공했다. 실험 답변에는 공시 ID와 최대 2,400자의 연속된 문맥을 제공했다. "
            "기대 근거 30개 중 검색에서 잡힌 것은 10개였다. 더 긴 문맥은 실제 답변에 쓰인 근거를 늘렸고 입력 토큰도 늘렸다. "
            "실제 UI 비교 3문항에서 기존 0건, 개선 2건이 통과했다. 2번 문항은 QCOM 근거가 검색 단계에서 빠져 두 방식 모두 실패했다. "
            "이 결과는 발췌 전달 개선의 효과이며 그래프 탐색의 효과는 여전히 검증 과제다.</p>"
            + table("같은 근거에 대한 합성 결과", ["방식","질문","통과","모델에 보인 기대 근거","입력 토큰","출력 토큰","모델 응답 중앙값(초)"], rows)
            + "<h3>새 공시는 기존 엔터티에 어떻게 연결되는가</h3><p>격리된 Neo4j에서 Lam Research의 10-K에 Micron의 10-K를 추가했다. "
              "Lam의 HBM 적층 장비 설명과 Micron의 HBM4 양산 설명이 공통 제품 엔터티인 HBM에 연결됐다. 두 근거 사이에는 두 단계의 무방향 경로가 생긴다. "
              "이 경로만으로 두 회사 사이의 납품 계약을 결론낼 수 없다. 저장된 벡터와 엔터티를 사용해 추가 API 호출은 0회였다.</p>"
              "<p>기존 세대는 조각 1개와 관계 1개, 새 세대는 조각 2개와 관계 2개, 공통 엔터티 1개였다. "
              "동일 목적 세대 재시도는 쓰기 전에 거부됐고, 기준일과 양식 필터는 새 공시에 적용됐다. "
              "현재 CLI는 새 세대의 레코드와 관계를 다시 작성하므로 백만 건에서 같은 속도를 보장할 수 없다.</p>")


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
        if run["stage"] == 2 and not qualifying_chunker(run, data):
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
    history = table("동일한 10-K 다섯 건의 기존 측정 · 공시별 실패 포함 최소 / 최대 / 평균",
                    ["단계","시간(초)","직접 API($)","OAuth 환산($)"],
                    [[1,"0.86 / 1.39 / 1.04","0 / 0 / 0","0 / 0 / 0"],
                     [2,"621.60 / 1,255.36 / 1,019.68","0.0273 / 0.0527 / 0.0420","4.4421 / 11.4042 / 8.2739"],
                     [3,"6.29 / 18.70 / 9.99","0.0320 / 0.0956 / 0.0517","0 / 0 / 0"]])
    versions = [[run["ticker"], run.get("chunkerVersion","미기록"),
                 "현행·동등" if qualifying_chunker(run,data) else "이전",
                 f'{run["durationSeconds"]:.2f}', run.get("unresolvedFactPolicy") or "기본 엄격 검증",
                 str(run["unresolvedFactAlignment"]["statements"]) if run.get("unresolvedFactAlignment") else "별도 미계측"]
                for run in data["runs"] if run["stage"] == 2 and run["status"] == "published"]
    return (table("모델링 2 게시 실행별 실제 전처리 버전",["기업","버전","구분","게시 소요 시간(초)","대응 불명 진술 정책","관계를 생략한 진술"], versions)
            + history + "<p>기존 runbook에서 시점이 같은 다섯 공시의 결과를 옮겼다. 기존 직접 호출은 Decisions $0.4542와 임베딩 $0.0142였다. "
            "이번 실험은 분류를 OAuth로 옮겼다. 기존 모델링 3 평균 9.99초에 비해 이번 게시 실행 평균은 187.47초였다. "
            "공개가 환산액과 실제 유료 API 지출은 성격이 다르며 캐시 상태와 분류 모델도 다르다.</p>"
            + table("현재 분류 방식으로 게시한 실행만 집계 · 공시당 최소 / 최대 / 평균",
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
    storage = []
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
        db_memory = max((r.get("neo4jSampledPeakBytes") or 0) for r in rows)
        tx = sum((r.get("neo4jDiskDeltaBytes") or {}).get("transactions", 0) for r in rows)
        cache = sum((r.get("workerCacheDeltaBytes") or 0) for r in rows)
        storage.append([stage,ticker,f"{rss/1048576:.1f}",f"{db_memory/1048576:.1f}",
                        f"{db_bytes/1048576:.2f}",f"{tx/1048576:.2f}",f"{cache/1048576:.2f}"])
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
    output.append(table("공시별 메모리와 디스크(MiB) · 완료·실패 시도 포함",
                        ["단계","기업","워커 최대 RSS","Neo4j 관측 최대 메모리","DB 파일 증감","트랜잭션 로그 증감","워커 캐시 증감"],storage))
    output.append('<p>OAuth는 구독 경로의 입력·출력 토큰을 캐시 할인 없이 환산한 비교 금액이다. 별도 생성 API 사용액은 0이다. 직접 임베딩은 응답 사용량과 미확정 예약분에 백만 토큰당 $0.02를 적용한다. DB 파일 증가량에는 Neo4j의 선할당이 영향을 준다. <a href="https://developers.openai.com/api/docs/pricing/">공개 API 단가</a></p>')
    output.extend([render_published_profile(data), render_substages(data), render_bottlenecks(data), render_indexes(), render_followups()])
    return "\n".join(output)
