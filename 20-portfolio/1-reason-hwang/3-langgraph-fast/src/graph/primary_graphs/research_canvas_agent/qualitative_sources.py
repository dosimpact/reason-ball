"""Curated primary-source excerpts summarized as reusable research evidence."""

from typing import Literal

from langchain_core.tools import tool


ReferenceTopic = Literal[
    "oil_routes", "tanker_classes", "oil_price_transmission", "quality_investing", "tiger_lineage"
]

_REFERENCES = {
    "PHMSA": "https://www.phmsa.dot.gov/faqs/general-pipeline-faqs",
    "EIA AFRA": "https://www.eia.gov/todayinenergy/detail.php?id=17991",
    "EIA gas liquids": "https://www.eia.gov/todayinEnergy/detail.php?id=51458",
    "EIA products": "https://www.eia.gov/finance/markets/products/prices.php",
    "BLS motor fuel": "https://www.bls.gov/cpi/factsheets/motor-fuel.htm",
    "Fundsmith 2023 letter": "https://www.fundsmith.co.uk/media/31plodnq/2023-fef-annual-letter-to-shareholders.pdf",
    "Tiger Global": "https://www.tigerglobal.com/chase-coleman",
    "Coatue": "https://www.coatue.com/ctek/why-ctek",
    "Viking Global": "https://vikingglobal.com/ourteams/andreas-halvorsen/",
    "Lone Pine Capital": "https://www.lonepinecapital.com/team/steve-mandel/",
}

_GUIDES: dict[ReferenceTopic, tuple[str, str, tuple[tuple[str, str, str], ...]]] = {
    "oil_routes": (
        "배관 노선과 시설",
        "미국 배관의 기능과 연결 시설을 설명하는 자료입니다. 개별 노선과 용량은 자료 범위 밖입니다.",
        (
            ("집하", "집하관은 여러 유정의 생산물을 모아 다음 시설로 보냅니다.", "PHMSA"),
            ("원유", "원유 간선은 원유를 먼 정유소까지 옮깁니다.", "PHMSA"),
            ("정유 제품", "제품관은 연료를 공항 또는 트럭 배송을 위한 터미널에 공급합니다.", "PHMSA"),
            ("천연가스", "가스 간선은 발전소, 대규모 산업 수요처, 지역 가스망에 공급합니다.", "PHMSA"),
            ("천연가스액(NGL)", "가스 처리시설에서 분리한 액체 혼합물을 배관으로 분별 시설에 보낼 수 있습니다.", "EIA gas liquids"),
        ),
    ),
    "tanker_classes": (
        "유조선 등급과 화물",
        "미국 EIA의 선종 분류 예시입니다. 분류 방식과 화물에 따라 수송 능력은 달라집니다.",
        (
            ("GP·MR", "비교적 작은 GP·MR선은 주로 정유 제품을 운반하며 더 많은 항만에 접근할 수 있습니다.", "EIA AFRA"),
            ("LR1·LR2", "장거리 운항용인 LR급은 정유 제품과 원유를 운송할 수 있습니다.", "EIA AFRA"),
            ("Aframax", "EIA가 제시한 재화중량톤수 범위는 80,000~120,000 DWT입니다. AFRA의 공식 등급 체계에서는 별도 범주로 두지 않습니다.", "EIA AFRA"),
            ("VLCC·ULCC", "대형 선종으로 원유를 운반합니다.", "EIA AFRA"),
            ("ULCC 접안 조건", "초대형 선박을 수용할 수 있는 터미널에서만 적재·하역할 수 있습니다.", "EIA AFRA"),
        ),
    ),
    "oil_price_transmission": (
        "유가, 정유 제품과 자동차 연료 CPI",
        "미국 석유제품 가격과 CPI 산정 개념을 다룹니다. 가격 전가율 추정치는 제공하지 않습니다.",
        (
            ("크랙 스프레드", "정유 제품 도매가와 원유 가격의 차이는 정유 마진을 가늠하는 지표입니다.", "EIA products"),
            ("정유 제품 가격", "지역별 수요와 공급 여건에 따라 휘발유·경유 스프레드가 달라질 수 있습니다.", "EIA products"),
            ("자동차 연료 CPI", "BLS는 연료 소매 가격을 사용해 CPI 자동차 연료 항목의 가격 변화를 산출합니다.", "BLS motor fuel"),
        ),
    ),
    "quality_investing": (
        "Fundsmith Equity Fund 투자 원칙",
        "Fundsmith Equity Fund의 2023년 주주 서한을 요약했습니다.",
        (
            ("기업의 품질", "투하자본수익률 등을 살펴 보유 기업의 사업성을 평가합니다.", "Fundsmith 2023 letter"),
            ("매수 가격", "기업 가치에 비춰 지불할 가격이 적정한지 판단합니다.", "Fundsmith 2023 letter"),
            ("보유 원칙", "불필요한 매매를 줄이고 장기적인 투자 근거가 실현되는지 지켜봅니다.", "Fundsmith 2023 letter"),
        ),
    ),
    "tiger_lineage": (
        "Tiger Management 출신 주요 운용자",
        "각 운용사의 공식 약력을 요약했습니다. 포트폴리오 구성과 성과는 별도 자료가 필요합니다.",
        (
            ("Chase Coleman", "Tiger Management에서 애널리스트와 파트너를 거쳐 Tiger Global을 설립했습니다.", "Tiger Global"),
            ("Philippe Laffont", "Tiger Management에서 통신 분야를 분석한 뒤 Coatue를 설립했습니다.", "Coatue"),
            ("Andreas Halvorsen", "Tiger Management에서 근무한 뒤 Viking Global을 공동 설립했습니다.", "Viking Global"),
            ("Steve Mandel", "Tiger Management에서 소비재를 분석하고 포트폴리오를 운용한 뒤 Lone Pine Capital을 설립했습니다.", "Lone Pine Capital"),
        ),
    ),
}

_RELATIONSHIPS = {
    "집하": ("유정", "집하관"),
    "원유": ("원유 생산지", "정유소"),
    "정유 제품": ("정유소", "공항·제품 터미널"),
    "천연가스": ("가스 간선", "발전소·산업 수요처·지역 공급망"),
    "천연가스액(NGL)": ("가스 처리시설", "분별 시설"),
    "Chase Coleman": ("Tiger Management", "Tiger Global"),
    "Philippe Laffont": ("Tiger Management", "Coatue"),
    "Andreas Halvorsen": ("Tiger Management", "Viking Global"),
    "Steve Mandel": ("Tiger Management", "Lone Pine Capital"),
}


@tool
def read_qualitative_references(topic: ReferenceTopic) -> dict:
    """Read curated source summaries about oil logistics, tanker classes, oil price transmission,
    Fundsmith quality investing, or former Tiger Management investors. These are reference facts,
    not live provider observations or exhaustive coverage.
    """
    title, scope, items = _GUIDES[topic]
    source_ids = dict.fromkeys(source for _, _, source in items)
    rows = []
    for subject, fact, source in items:
        row = {"subject": subject, "fact": fact, "reference": source}
        if subject in _RELATIONSHIPS:
            row["origin"], row["destination"] = _RELATIONSHIPS[subject]
        rows.append(row)
    return {
        "status": "ready",
        "evidenceKind": "curated_reference",
        "title": title,
        "scopeNote": scope,
        "sources": [{"id": source, "url": _REFERENCES[source]} for source in source_ids],
        "rows": rows,
    }
