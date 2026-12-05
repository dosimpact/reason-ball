"""Render reviewed Graph RAG rounds with screenshots from the matching run."""
import base64
from collections import Counter
import html
import json
import subprocess

from question_metrics import render_question_metrics
from resources import render_resources, table
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[3]
RUNBOOK = PROJECT / "docs/human-docs/3.dynamic-canvas-openui/runbook/research-canvas.html"


def photo(file, alt):
    picture = subprocess.check_output(["cwebp", "-quiet", "-resize", "1160", "0", "-q", "72", str(file), "-o", "-"])
    data = base64.b64encode(picture).decode()
    return f'<figure><img loading="lazy" style="max-width:100%;height:auto" alt="{html.escape(alt)}" src="data:image/webp;base64,{data}"></figure>'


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
        out.append(photo(path / "canvas.png", f'{title} — 실제 캔버스와 최종 답변'))
        opened = [item for item in json.loads((path / "citations.json").read_text()) if item["status"] == 200]
        if opened:
            out.append(f"<p>열기 성공한 발췌 {len(opened)}개 · 앞 두 건의 원문 화면</p>")
        for citation in opened[:2]:
            out.append(photo(path / citation["filename"], f'{title} — 인용 원문'))
        out.append("</details>")
    return "\n".join(out)


if __name__ == "__main__":
    start, end = "<!-- sec-lexical-rounds -->", "<!-- end-sec-lexical-rounds -->"
    text = RUNBOOK.read_text()
    before, after = text.split(start, 1)
    if end in after:
        _, after = after.split(end, 1)
    files = sorted(HERE.glob("*.json"))
    rows = []
    for path in files:
        review = json.loads(path.read_text())
        counts = Counter(case["outcome"] for case in review["cases"])
        rows.append([review["runId"], len(review["cases"]), *(counts[key] for key in ("PASS","PARTIAL","FAIL","BLOCKED"))])
    counts_table = table("실행별 문항 판정", ["실행","문항","통과","부분","실패","중단"], rows)
    rounds = [counts_table, *(render(p) for p in files)]
    RUNBOOK.write_text(before + start + "\n" + render_resources() + render_question_metrics() + "\n<h3>실제 LLM 답변과 문항별 판정</h3>\n"
                       + "\n".join(rounds) + "\n" + end + after)
