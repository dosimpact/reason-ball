"""Render reviewed Graph RAG rounds with screenshots from the matching run."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import html
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import NamedTemporaryFile

from question_metrics import render_question_metrics
from resources import render_resources, table

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
RUNBOOK = PROJECT / "docs/human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html"
PHOTOS = PROJECT / "assets/sec-modeling/graph-rag-screens"
ENCODER_OPTIONS = ("-quiet", "-resize", "1160", "0", "-q", "72")
SAFE_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")


def photo(file, alt, *, run_id, case_id, role):
    if not all(SAFE_SEGMENT.fullmatch(segment) for segment in (run_id, case_id, role)):
        raise ValueError("Unsafe Graph RAG screen path")
    key = sha256(b"\x00".join(option.encode() for option in ENCODER_OPTIONS) + b"\x00" + file.read_bytes()).hexdigest()
    output = PHOTOS / run_id / case_id / f"{role}-{key[:20]}.webp"
    if not output.is_file():
        output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=output.parent, suffix=".webp", delete=False) as temporary:
            pending = Path(temporary.name)
        try:
            subprocess.run(["cwebp", *ENCODER_OPTIONS, str(file), "-o", str(pending)], check=True)
            pending.replace(output)
        finally:
            pending.unlink(missing_ok=True)
    relative = Path(os.path.relpath(output, RUNBOOK.parent)).as_posix()
    return (
        '<figure><img loading="lazy" style="max-width:100%;height:auto" '
        f'alt="{html.escape(alt)}" src="{html.escape(relative)}"></figure>'
    )


def render(review):
    doc = json.loads(review.read_text())
    folder = HERE.parent / "runs" / doc["runId"] / "cases"
    entries = {}
    for file in folder.glob("*/evidence.json"):
        entry = json.loads(file.read_text())
        entries[entry["id"]] = (entry, file.parent)
    out = [f'<h4>{html.escape(doc["runId"])} · {html.escape(doc["mode"])}</h4>']
    for case in doc["cases"]:
        entry, path = entries[case["id"]]
        title = html.escape(entry["input"])
        out.extend([f'<details><summary>{html.escape(case["outcome"])} · {title}</summary>',
                    f'<p>{html.escape(case["finding"])}</p><ul>'])
        out.extend(f'<li>{html.escape(k)} · {html.escape(str(v))}</li>' for k,v in case["criteria"].items())
        out.append('</ul>')
        answer = entry["chat"].partition("\n답변\n")[2].strip()
        if answer:
            out.append('<details><summary>수집한 답변 전문</summary><p style="white-space:pre-wrap">'
                       + html.escape(answer) + '</p></details>')
        identity = {"run_id": doc["runId"], "case_id": case["id"]}
        out.append(photo(path / "canvas.png", f'{entry["input"]} — 실제 캔버스와 최종 답변',
                         **identity, role="canvas"))
        opened = [item for item in json.loads((path / "citations.json").read_text()) if item["status"] == 200]
        if opened:
            out.append(f"<p>열기 성공한 발췌 {len(opened)}개 · 앞 두 건의 원문 화면</p>")
        for ordinal, citation in enumerate(opened[:2], 1):
            filename = citation["filename"]
            if Path(filename).name != filename or Path(filename).suffix != ".png":
                raise ValueError("Unexpected Graph RAG citation screenshot filename")
            out.append(photo(path / filename, f'{entry["input"]} — 인용 원문',
                             **identity, role=f"citation-{ordinal:02}"))
        out.append("</details>")
    return "\n".join(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--metrics-only", action="store_true", help="Refresh metrics without replay capture files")
    mode.add_argument("--preserve-metrics", action="store_true", help="Retain the runbook's published metrics")
    args = parser.parse_args()
    start, end = "<!-- sec-lexical-rounds -->", "<!-- end-sec-lexical-rounds -->"
    heading = "\n<h3>실제 LLM 답변과 문항별 판정</h3>\n"
    text = RUNBOOK.read_text()
    before, after = text.split(start, 1)
    published = after
    if end in after:
        published, after = after.split(end, 1)
    if args.metrics_only:
        if heading not in published:
            parser.error("No published answer assessments to preserve")
        evidence = published.split(heading, 1)[1]
        metrics = "\n" + render_resources() + render_question_metrics()
        RUNBOOK.write_text(before + start + metrics + heading + evidence + end + after)
        raise SystemExit(0)
    files = sorted(HERE.glob("*.json"))
    rows = []
    for path in files:
        review = json.loads(path.read_text())
        counts = Counter(case["outcome"] for case in review["cases"])
        rows.append([review["runId"], len(review["cases"]), *(counts[key] for key in ("PASS","PARTIAL","FAIL","BLOCKED"))])
    counts_table = table("실행별 문항 판정", ["실행","문항","통과","부분","실패","중단"], rows)
    with ThreadPoolExecutor(max_workers=4) as executor:
        rounds = [counts_table, *executor.map(render, files)]
    if args.preserve_metrics and heading not in published:
        parser.error("Runbook has no published metrics to preserve")
    metrics = published.split(heading, 1)[0] if args.preserve_metrics else None
    if metrics is None:
        metrics = "\n" + render_resources() + render_question_metrics()
    RUNBOOK.write_text(before + start + metrics + heading + "\n".join(rounds) + "\n" + end + after)
