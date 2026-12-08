"""Arelle resolves Inline XBRL values, contexts, units, and taxonomy concepts."""

import hashlib
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from urllib.parse import urljoin, urlparse

from lxml import etree  # type: ignore[attr-defined]

from domains.sec_modeling.inline_document_set import INLINE, XHTML, resolve_document_set_header
from domains.sec_modeling.sec_taxonomy import SubmissionTaxonomyFallback
from domains.tenk.document_structure import (
    SUPPORTED_FILING_FORMS,
    current_report_cover_date,
    is_sec_filing_document_url,
    matches_8k_report_dates,
)

_XBRL_MARKUP = re.compile(
    r'<!--(?s:.*?)-->|(?P<xbrl>'
    r'<(?:ix:[\w.-]+|(?:[\w.-]+:)?(?:xbrl|nonfraction|nonnumeric|fraction)'
    r'|[\w.-]+:(?:references|resources))(?=[\s/>]))',
    re.IGNORECASE,
)
_PLAIN_FILING_MARKUP = re.compile(r"<(?:html|body|document)(?=[\s/>])", re.IGNORECASE)
_PLAIN_FILING_HEADER = re.compile(r"\bFORM\s+(?:10-K|10-Q|8-K)\b", re.IGNORECASE)
_DEI_NAMESPACE = re.compile(r"https?://xbrl\.sec\.gov/dei/[0-9]{4}")
_AMENDMENT_NUMBER = re.compile(r"\(Amendment No\. [1-9][0-9]*\)")


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str).encode()
    ).hexdigest()


def qname(value):
    return f"{{{value.namespaceURI}}}{value.localName}" if value is not None else ""


def source_xpath(element):
    """Namespace-independent locator, also valid for Inline XBRL without an id."""
    steps = []
    current = element
    while current is not None:
        ordinal = 1 + sum(
            1
            for sibling in current.itersiblings(preceding=True)
            if isinstance(sibling.tag, str)
        )
        steps.append(f"*[{ordinal}]")
        current = current.getparent()
    return "/" + "/".join(reversed(steps))


def _validate_source_url(source_url):
    origin = urlparse(source_url)
    if (
        origin.scheme != "https"
        or origin.hostname not in {"www.sec.gov", "sec.gov"}
        or not origin.path.startswith("/Archives/")
    ):
        raise ValueError("sourceUrl must identify an HTTPS SEC archive document")


def _normalize_amendment_document_type(root):
    """Detach an unambiguous cover suffix in the temporary Arelle input only."""
    document_types = []
    for fact in root.iter(INLINE + "nonNumeric"):
        if not fact.get("continuedAt") or not fact.get("id") or fact.get("format"):
            continue
        prefix, _, concept = fact.get("name", "").partition(":")
        if concept == "DocumentType" and _DEI_NAMESPACE.fullmatch(
            fact.nsmap.get(prefix, "")
        ):
            document_types.append(fact)
    if not document_types:
        return {}

    ids = Counter(element.get("id") for element in root.iter())
    references = Counter(element.get("continuedAt") for element in root.iter())
    continuations = {
        element.get("id"): element for element in root.iter(INLINE + "continuation")
    }
    raw_values = {}
    for fact in document_types:
        fact_id = fact.get("id")
        reference = fact.get("continuedAt")
        suffix = continuations.get(reference)
        if (
            suffix is None
            or suffix.get("continuedAt") is not None
            or ids[fact_id] != 1
            or ids[reference] != 1
            or references[reference] != 1
            or any(fact.iterdescendants(INLINE + "exclude"))
            or any(suffix.iterdescendants(INLINE + "*"))
        ):
            continue
        form = "".join(fact.itertext())
        label = "".join(suffix.itertext())
        if (
            form.strip() not in {"10-K/A", "10-Q/A", "8-K/A"}
            or not _AMENDMENT_NUMBER.fullmatch(label.strip())
        ):
            continue
        raw_values[fact_id] = form + label
        del fact.attrib["continuedAt"]
        # Keep its text and element position so original evidence paths remain valid.
        suffix.tag = XHTML + "div"
    return raw_values


def parse_xbrl(html, source_url):
    _validate_source_url(source_url)
    root = etree.fromstring(
        html.encode(),
        parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True),
    )
    if etree.QName(root).localname.lower() == "xbrl":
        raise ValueError("Expected the SEC primary filing document, not an XBRL exhibit")
    from arelle import Cntlr, ModelManager, XmlValidate

    controller = Cntlr.Cntlr(logFileName="logToBuffer")
    controller.webCache.timeout = 30
    controller.webCache.httpUserAgent = os.getenv(
        "SEC_USER_AGENT", "ReasonHwang research contact@example.com"
    )
    original_getfilename = controller.webCache.getfilename
    archive_fallback = None

    def taxonomy_file(url, *args, **kwargs):
        parsed = urlparse(str(url))
        if parsed.scheme in ("http", "https") and parsed.hostname not in {
            "www.sec.gov",
            "sec.gov",
            "xbrl.sec.gov",
            "fasb.org",
            "xbrl.fasb.org",
            "www.xbrl.org",
            "xbrl.org",
            "xbrl.ifrs.org",
            "taxonomies.xbrl.org",
            "www.w3.org",
        }:
            raise ValueError("Taxonomy host is not allowed")
        if parsed.scheme not in ("", "file", "http", "https"):
            raise ValueError("Taxonomy scheme is not allowed")
        filename = original_getfilename(url, *args, **kwargs)
        if filename is None and archive_fallback is not None:
            return archive_fallback.file(str(url))
        return filename

    controller.webCache.getfilename = taxonomy_file
    manager = ModelManager.initialize(controller)
    from infrastructure.edgar_transforms import loadSECtransforms

    manager.customTransforms = {}
    loadSECtransforms(manager.customTransforms)
    manager.validateDisclosureSystem = False
    with (
        closing(controller),
        tempfile.TemporaryDirectory(prefix="sec-xbrl-") as directory,
    ):
        archive_fallback = SubmissionTaxonomyFallback(
            source_url, controller.webCache.httpUserAgent, directory
        )
        resolve_document_set_header(root, archive_fallback)
        original_document_types = _normalize_amendment_document_type(root)
        for ref in root.xpath('//*[local-name()="schemaRef"]'):
            attr = "{http://www.w3.org/1999/xlink}href"
            schema_url = urljoin(source_url, ref.get(attr, ""))
            if urlparse(schema_url).scheme not in ("http", "https"):
                raise ValueError("Schema references must use HTTP(S) taxonomy URLs")
            ref.set(attr, schema_url)
        path = Path(directory) / "filing.htm"
        path.write_bytes(etree.tostring(root))
        model = manager.load(str(path))
        try:
            if model is None or not model.facts:
                raise ValueError("Arelle could not load Inline XBRL facts")
            if model.errors or any(f.concept is None for f in model.facts):
                raise ValueError(
                    "Unresolved XBRL taxonomy or load errors: "
                    + ",".join(str(e) for e in model.errors[:8])
                )
            taxonomy_hash = digest(
                sorted(
                    (uri, hashlib.sha256(Path(doc.filepath).read_bytes()).hexdigest())
                    for uri, doc in model.urlDocs.items()
                    if doc.filepath
                    and Path(doc.filepath).is_file()
                    and doc is not model.modelDocument
                )
            )
            result = []
            for fact in model.facts:
                if fact.concept is None:
                    raise ValueError("Unresolved fact concept")
                context = fact.context
                if context is None:
                    raise ValueError("Fact missing context")
                dimensions = []
                for axis, value in context.qnameDims.items():
                    dimensions.append(
                        {
                            "dimension": qname(axis),
                            "namespaceUri": axis.namespaceURI,
                            "localName": axis.localName,
                            "label": model.qnameConcepts[axis].label()
                            if axis in model.qnameConcepts
                            else axis.localName,
                            "kind": "explicit" if value.isExplicit else "typed",
                            "member": qname(value.memberQname)
                            if value.isExplicit
                            else None,
                            "memberLabel": model.qnameConcepts[
                                value.memberQname
                            ].label()
                            if value.isExplicit
                            and value.memberQname is not None
                            and value.memberQname in model.qnameConcepts
                            else None,
                            "typedValue": etree.tostring(
                                value.typedMember, method="c14n"
                            ).decode()
                            if value.isTyped
                            else None,
                        }
                    )
                period = {
                    "periodType": "instant"
                    if context.isInstantPeriod
                    else "duration"
                    if context.isStartEndPeriod
                    else "forever"
                }
                # Arelle end/instant datetime adds a day for XBRL exclusive end; retain lexical dates.
                for name in ("startDate", "endDate", "instant"):
                    found = context.find(
                        f"{{http://www.xbrl.org/2003/instance}}period/{{http://www.xbrl.org/2003/instance}}{name}"
                    )
                    if found is not None:
                        period["instantDate" if name == "instant" else name] = (
                            found.text
                        )
                unit = None
                if fact.unit:
                    unit = {
                        "numerator": sorted(qname(m) for m in fact.unit.measures[0]),
                        "denominator": sorted(qname(m) for m in fact.unit.measures[1]),
                    }
                XmlValidate.validate(model, fact)
                if getattr(fact, "xValid", 0) == 1 or (
                    not fact.isNil and not hasattr(fact, "xValue")
                ):
                    raise ValueError("Invalid typed XBRL fact value")
                normalized = None if fact.isNil else str(fact.xValue)
                result.append(
                    {
                        "sourceFactId": fact.id,
                        "sourceXPath": source_xpath(fact),
                        "conceptQName": qname(fact.qname),
                        "namespaceUri": fact.qname.namespaceURI,
                        "localName": fact.qname.localName,
                        "label": fact.concept.label(),
                        "dataType": qname(fact.concept.typeQname),
                        "balance": fact.concept.balance,
                        "conceptPeriodType": fact.concept.periodType,
                        "rawValue": original_document_types.get(fact.id, fact.rawValue),
                        "normalizedValue": normalized,
                        "valueType": "numeric" if fact.isNumeric else "text",
                        "isNil": fact.isNil,
                        "decimals": fact.decimals,
                        "scale": fact.get("scale"),
                        "sign": fact.get("sign"),
                        "format": fact.get("format"),
                        "context": {
                            "sourceContextIds": [context.id],
                            **period,
                            "entityIdentifier": context.entityIdentifier[1],
                            "entityScheme": context.entityIdentifier[0],
                        },
                        "dimensions": sorted(dimensions, key=lambda d: d["dimension"]),
                        "unit": unit,
                        "parserVersion": "arelle-release/2.47.5",
                        "taxonomyHash": taxonomy_hash,
                    }
                )
            if model.errors:
                raise ValueError("XBRL value validation failed")
            return result
        finally:
            if model:
                model.close()


def _filing_facts(source, source_url):
    if any(match.group("xbrl") for match in _XBRL_MARKUP.finditer(source)):
        return parse_xbrl(source, source_url)
    _validate_source_url(source_url)
    if _PLAIN_FILING_MARKUP.search(source):
        root = etree.HTML(
            source.encode(),
            parser=etree.HTMLParser(encoding="utf-8", no_network=True, huge_tree=True),
        )
        body = root.find("body") if root is not None else None
        if body is not None and any(part.strip() for part in body.itertext()):
            return []
    elif _PLAIN_FILING_HEADER.search(source):
        return []
    raise ValueError("Expected a non-empty archived SEC filing document")


def _legal_entity_members(fact):
    return (
        dimension["member"]
        for dimension in fact.get("dimensions", [])
        if "xbrl.sec.gov/dei/" in dimension["namespaceUri"]
        and dimension["localName"] == "LegalEntityAxis"
        and dimension["member"]
    )


def _current_report_cover_date(source_html):
    root = etree.HTML(
        source_html.encode(),
        parser=etree.HTMLParser(encoding="utf-8", no_network=True, remove_comments=True),
    )
    body = root.find("body") if root is not None else None
    if body is None:
        return None
    for hidden in body.xpath(".//script | .//style | .//*[@hidden] | .//*[name()='ix:header']"):
        if hidden.getparent() is not None:
            hidden.getparent().remove(hidden)
    return current_report_cover_date(" ".join(body.itertext()))


def _validate_filing_facts(
    facts, cik, form, report_date, *, filing_date=None, accession_no="",
    source_url=None, source_html=None, accepted_at=None,
):
    declared_by_context = defaultdict(set)
    declared_by_member = defaultdict(set)
    explicit_leads = set()
    joint_leads = set()
    joint_members = set()
    for fact in facts:
        if (
            fact["localName"] != "EntityCentralIndexKey"
            or "xbrl.sec.gov/dei/" not in fact["namespaceUri"]
            or not fact["normalizedValue"]
        ):
            continue
        declared = str(fact["normalizedValue"]).zfill(10)
        context_issuer = str(fact["context"]["entityIdentifier"]).zfill(10)
        members = tuple(_legal_entity_members(fact))
        if not fact.get("dimensions") and context_issuer == declared:
            explicit_leads.add(declared)
        elif declared == cik and members and context_issuer != cik:
            joint_leads.add(context_issuer)
            joint_members.update(members)
        for context_id in fact["context"].get("sourceContextIds", []):
            declared_by_context[context_id].add(declared)
        for member in members:
            declared_by_member[member].add(declared)

    def entity_identifiers(fact):
        # Joint filings can assign every context the primary filer's identifier.
        # An explicit CIK, including one on the same legal-entity member in
        # another context, identifies the filer of the dimensional fact.
        context = fact["context"]
        declared_context = {
            identifier
            for context_id in context.get("sourceContextIds", [])
            for identifier in declared_by_context.get(context_id, ())
        }
        declared_member = {
            identifier
            for member in _legal_entity_members(fact)
            for identifier in declared_by_member.get(member, ())
        }
        return declared_context or declared_member or {str(context["entityIdentifier"]).zfill(10)}

    issuer_facts = [
        fact
        for fact in facts
        if entity_identifiers(fact) == {cik}
    ]
    if not issuer_facts:
        raise ValueError("XBRL context entity does not match requested CIK")
    dei = (
        (fact["localName"], fact["normalizedValue"])
        for fact in issuer_facts
        if "xbrl.sec.gov/dei/" in fact["namespaceUri"]
    )
    identity = {"DocumentType": set(), "DocumentPeriodEndDate": set()}
    for concept, value in dei:
        if concept in identity:
            identity[concept].add(value)
    missing = {concept for concept, values in identity.items() if not values}
    if (
        missing and len(joint_leads) == 1 and joint_leads <= explicit_leads
        and all(declared_by_member[member] == {cik} for member in joint_members)
        and is_sec_filing_document_url(cik, accession_no, source_url)
    ):
        # Common cover declarations identify the document, while the output
        # facts stay scoped to the requested issuer's own XBRL contexts.
        for fact in facts:
            if (
                fact["localName"] in missing
                and "xbrl.sec.gov/dei/" in fact["namespaceUri"]
                and not fact.get("dimensions")
                and entity_identifiers(fact) == joint_leads
            ):
                identity[fact["localName"]].add(fact["normalizedValue"])
    # EDGAR prefers the underlying form type in this DEI fact for an amendment.
    document_types = identity["DocumentType"]
    if len(document_types) != 1 or not document_types <= {form, form.removesuffix("/A")}:
        raise ValueError("XBRL DocumentType does not match filing metadata")
    source_dates = identity["DocumentPeriodEndDate"]
    if (
        not source_dates
        and report_date
        and form in {"8-K", "8-K/A"}
        and source_html
        and _current_report_cover_date(source_html) == report_date
    ):
        source_dates = {report_date}
    if report_date and source_dates != {report_date} and not matches_8k_report_dates(
        source_dates,
        cik=cik,
        accession_no=accession_no,
        form=form,
        filing_date=filing_date,
        report_date=report_date,
        source_url=source_url,
        source_html=source_html,
        accepted_at=accepted_at,
    ):
        raise ValueError("XBRL DocumentPeriodEndDate does not match filing metadata")
    return issuer_facts


def build_xbrl(
    request, generation, store, progress=lambda **_: None, cancelled=lambda: False
):
    from domains.sec_modeling.model3_selection import (
        dropped,
        link_evidence,
        select_facts,
    )

    form = request.metadata.get("formType")
    if form not in SUPPORTED_FILING_FORMS:
        raise ValueError("Model 3 does not support the requested filing form")
    if not request.sourceHtml:
        raise ValueError("sourceHtml required")
    parsed = _filing_facts(request.sourceHtml, request.metadata.get("sourceUrl", ""))
    facts = (
        _validate_filing_facts(
            parsed, request.cik, form, request.metadata.get("reportDate"),
            filing_date=request.metadata.get("filingDate"),
            accession_no=request.accessionNo,
            source_url=request.metadata.get("sourceUrl"),
            source_html=request.sourceHtml,
            accepted_at=request.metadata.get("acceptedAt"),
        )
        if parsed
        else []
    )
    records = []
    groups = {}
    for ordinal, fact in enumerate(facts):
        group = digest(
            [
                fact["conceptQName"],
                {k: v for k, v in fact["context"].items() if k != "sourceContextIds"},
                fact["dimensions"],
                fact["unit"],
            ]
        )
        groups.setdefault(group, set()).add(fact["normalizedValue"])
        fact.update(
            id=f"{generation}:fact:{ordinal}",
            type="XbrlFact",
            filingId=request.filing_id,
            generationId=generation,
            duplicateGroup=group,
        )
        records.append(fact)
    for fact in records:
        fact["conflict"] = len(groups[fact["duplicateGroup"]]) > 1
    candidates = [f for f in records if not dropped(f)]
    for fact in candidates:
        fact["candidateId"] = fact["id"]
    selected = []
    if candidates:
        link_evidence(request.sourceHtml, candidates)
        selected = select_facts(candidates, request.extractionModel, progress, cancelled)
    if cancelled():
        raise InterruptedError("Execution cancelled")
    store.query(
        "MERGE (co:Company {id:$company}) SET co.cik=$cik,co.name=coalesce($name,co.name),co.ticker=coalesce($ticker,co.ticker) "
        "MERGE (f:Filing {id:$filing}) SET f.accessionNo=$accession,f.formType=$form,"
        "f.reportDate=coalesce($report,f.reportDate),f.filingDate=coalesce($date,f.filingDate),"
        "f.sourceUrl=$url,f.sourceHash=$hash MERGE (co)-[:FILED]->(f)",
        company=f"company:{request.cik}",
        cik=request.cik,
        name=request.metadata.get("companyName") or request.metadata.get("name"),
        ticker=request.metadata.get("ticker"),
        filing=request.filing_id,
        accession=request.accessionNo,
        form=request.metadata["formType"],
        report=request.metadata.get("reportDate"),
        date=request.metadata.get("filingDate"),
        url=request.metadata.get("sourceUrl"),
        hash=request.sourceHash,
    )
    # SecRecord is a second label on the SAME fact, not another physical node.
    store.save_records(generation, request.filing_id, 3, selected)
    for offset in range(0, len(selected), 100):
        if cancelled():
            raise InterruptedError("Execution cancelled")
        rows = []
        for fact in selected[offset : offset + 100]:
            props = {k: v for k, v in fact.items() if not isinstance(v, (list, dict))}
            props.update(fact["context"])
            props.update(
                dimensionsJson=json.dumps(fact["dimensions"]),
                unitJson=json.dumps(fact["unit"]),
                evidenceJson=json.dumps(fact["evidence"], ensure_ascii=False),
                evidenceIds=fact["evidenceIds"],
                categoryProbabilitiesJson=json.dumps(fact.get("categoryProbabilities", [])),
            )
            rows.append(
                {
                    "id": fact["id"],
                    "props": props,
                    "conceptId": f"{generation}:concept:{digest(fact['conceptQName'])}",
                    "concept": {
                        "namespaceUri": fact["namespaceUri"],
                        "localName": fact["localName"],
                        "label": fact["label"],
                        "dataType": fact["dataType"],
                        "periodType": fact["conceptPeriodType"],
                        "balance": fact["balance"],
                        "taxonomyHash": fact["taxonomyHash"],
                        "generationId": generation,
                        "stage": 3,
                    },
                }
            )
        store.query(
            "MERGE (co:Company {id:$company}) SET co.cik=$cik "
            "MERGE (f:Filing {id:$filing}) SET f.accessionNo=$accession,f.formType=$form "
            "MERGE (co)-[:FILED]->(f) WITH f UNWIND $rows AS row "
            "MATCH (x:SecRecord {id:row.id}) SET x:XbrlFact SET x += row.props "
            "MERGE (f)-[:HAS_XBRL_FACT]->(x) "
            "MERGE (c:Concept {id:row.conceptId}) SET c += row.concept "
            "MERGE (x)-[:OF_CONCEPT]->(c)",
            company=f"company:{request.cik}",
            cik=request.cik,
            filing=request.filing_id,
            accession=request.accessionNo,
            form=request.metadata["formType"],
            rows=rows,
        )
    return {
        "hasInlineXbrl": int(bool(parsed)),
        "parsedFacts": len(parsed),
        "otherIssuerFacts": len(parsed) - len(facts),
        "droppedFacts": len(parsed) - len(candidates),
        "candidateFacts": len(candidates),
        "facts": len(selected),
        "rejectedFacts": len(candidates) - len(selected),
        "concepts": len({f["conceptQName"] for f in selected}),
        "conflicts": sum(f["conflict"] for f in selected),
    }
