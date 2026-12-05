"""Export question-level measurements and render them in the experiment report."""
import argparse
import json
from pathlib import Path

from resources import DATA, table, triplet
from summarize import summarize

OUTPUT = DATA / "industry-pilot-question-costs.json"
RUNS = Path(__file__).resolve().parents[1] / "runs"


def collect(usage):
    rounds = []
    for mode in "ABC":
        for run in (f"graph-{mode.lower()}-v1-full", f"sec-confirmation-v2-{mode.lower()}"):
            rounds.append(summarize(usage, RUNS / run / "cases", mode))
    OUTPUT.write_text(json.dumps(rounds, ensure_ascii=False, indent=2) + "\n")


def render_question_metrics():
    rounds = json.loads(OUTPUT.read_text())
    headers = ["화면 응답(초)", "검색(초)", "OAuth 공개가 환산($)", "직접 임베딩($)"]
    columns = [("browserSeconds", 2), ("searchSeconds", 3), ("oauthEquivalentUsd", 6), ("embeddingUsd", 7)]
    summaries = []
    details = []
    for run in rounds:
        cases = run["cases"]
        if not cases:
            continue
        summary = []
        for name, precision in columns:
            measured = [r[name] for r in cases if r[name] is not None]
            summary.append(triplet(measured, precision) if measured else "미계측")
        summaries.append([run["run"], len(cases), sum(r["completedAnswer"] for r in cases), *summary])
        rows = []
        for case in cases:
            values = [f"{case[name]:.{precision}f}" if case[name] is not None else "미계측" for name, precision in columns]
            rows.append([case["id"], *values, case["searchCalls"], case["modelCalls"], case["openedCitations"]])
        details.append("<details><summary>" + run["run"] + "</summary>" + table(
            "문항별 관측치", ["문항", *headers, "검색 횟수", "OAuth 호출", "열린 인용"], rows) + "</details>")
    return ("<h3>질문당 시간과 비용</h3><p>화면 응답 시간에는 검증 제한시간에 도달한 실행도 포함한다. "
            "검색 시간은 같은 질문에서 겹치는 검색 구간을 한 번만 센다. OAuth 금액은 관측된 모델 토큰의 공개 단가 환산액이다. "
            "v2의 직접 임베딩은 질의 벡터를 재사용하면 0이며, 실험군끼리 캐시를 공유했으므로 비용은 실행 순서의 영향을 받는다.</p>"
            + table("관측 문항의 최소 / 최대 / 평균", ["실험", "문항", "답변 수집", *headers], summaries)
            + "".join(details))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("usage_dir", type=Path)
    collect(parser.parse_args().usage_dir)
