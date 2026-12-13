"""Review transport routes separately from the SEC fleet-size classification."""

import re

from bs4 import BeautifulSoup
from evidence_checks import tables

from domains.research_canvas.data import read_source

FLEET = "https://www.sec.gov/Archives/edgar/data/1483934/000148393425000021/stng-20241231.htm"
PHMSA = "https://www.phmsa.dot.gov/faqs/general-pipeline-faqs"
AFRA = "https://www.eia.gov/todayinenergy/detail.php?id=17991"


def fleet_ranges(text):
    crude, products = text.split("Crude Tankers VLCC 200,000+", 1)[1].split(
        "Product Tankers Long Range 3 (LR3)", 1
    )
    result = {"VLCC": "200,000+"}
    for name in ["Suezmax", "Aframax", "LR3", "LR2", "LR1", "MR2", "MR1", "Handy"]:
        section = crude if name in ("Suezmax", "Aframax") else " (LR3)" + products
        match = re.search(rf"{name}\)? (\d+,\d+[-–]\d+,\d+)", section[:520])
        if not match:
            raise ValueError("missing vessel class " + name)
        result[name] = match[1].replace("–", "-")
    return result


def collect_fleet():
    return fleet_ranges(
        " ".join(BeautifulSoup(read_source(FLEET, sec=True), "lxml").stripped_strings)
    )


def route_edges(program):
    lines = dict(line.split(" = ", 1) for line in program.splitlines() if " = " in line)
    paths = {}
    for body in lines.values():
        card = re.match(r'Card\(\[Title\("([^"]+)"\),\s*(\w+)\]', body)
        if not card:
            continue
        row = lines.get(card[2], "")
        if not row.startswith("Row([Badge("):
            continue
        parts = [row] + [
            lines.get(k, "") for k in re.findall(r",\s*(\w+)", row.split("]")[0])
        ]
        paths[card[1]] = [
            m[1] for part in parts if (m := re.search(r'Badge\("([^"]+)"', part))
        ]
    return paths


def transport(program, read, check):
    # Reviewed PHMSA/EIA topology, including before vs after refining.
    routes = route_edges(program)
    for route, stops in [
        ("원유 · 배관", ["유정", "탱크", "원유 간선", "정유소"]),
        ("원유 · 유조선", ["유정", "선적 터미널", "유조선", "하역 터미널", "정유소"]),
        ("정유 제품", ["정유소", "제품관", "제품 터미널", "주유소"]),
    ]:
        nodes = routes.get(route, [])
        check(
            "fulfillment",
            len(nodes) == len(stops)
            and all(target in node for target, node in zip(stops, nodes)),
            [route, nodes],
        )
    fleet = read("fleet")
    check(
        "provenance",
        fleet["source"] == FLEET
        and all("](" + url + ")" in program for url in (PHMSA, AFRA, FLEET)),
        [PHMSA, AFRA, FLEET],
    )
    rows = next(
        rows
        for h, rows in tables(program)
        if h[:3] == ["선종", "DWT", "주로 나르는 화물"]
    )
    by_class = {r[0]: r for r in rows}
    for name, span in fleet["data"].items():
        actual = by_class[name]
        check(
            "number",
            len(rows) == len(by_class)
            and actual[1].replace("–", "-").replace(" 이상", "+") == span,
            [name, span],
        )
    check(
        "fulfillment",
        all("원유" in by_class[n][2] for n in ("VLCC", "Aframax", "Suezmax"))
        and all("제품" in by_class[n][2] for n in ("LR1", "LR2", "LR3", "MR1")),
        "crude versus product cargo",
    )
