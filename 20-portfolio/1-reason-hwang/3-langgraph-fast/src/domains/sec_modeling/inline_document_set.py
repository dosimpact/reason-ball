"""Resolve references for a primary Inline XBRL document in an SEC document set."""

from collections import Counter, defaultdict
from copy import deepcopy

from lxml import etree

INLINE = "{http://www.xbrl.org/2013/inlineXBRL}"
INSTANCE = "{http://www.xbrl.org/2003/instance}"
XHTML = "{http://www.w3.org/1999/xhtml}"
FACT_TAGS = tuple(INLINE + kind for kind in ("nonNumeric", "nonFraction", "fraction"))
FOOTNOTE = INLINE + "footnote"
RELATIONSHIP = INLINE + "relationship"
FACT_FOOTNOTE = "http://www.xbrl.org/2003/arcrole/fact-footnote"


def _parse(source):
    try:
        root = etree.fromstring(
            source.strip(), etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
        )
    except etree.XMLSyntaxError:
        return None
    return root if root.tag == XHTML + "html" and not root.getroottree().docinfo.doctype else None


def _inline_values(root):
    return [
        (element.tag, dict(element.attrib), element.nsmap, "".join(element.itertext()))
        for element in root.iter(*FACT_TAGS, INLINE + "continuation", FOOTNOTE, RELATIONSHIP)
    ]


def _header_with_resources(root, required):
    original = root.findall(".//" + INLINE + "header")
    if len(original) != 1:
        return None
    original = original[0]
    references = original.findall(INLINE + "references")
    resources = original.findall(INLINE + "resources")
    if not references or len(resources) != 1:
        return None
    parts = [part for part in resources[0] if (part.tag, part.get("id")) in required]
    if Counter((part.tag, part.get("id")) for part in parts) != Counter(required):
        return None
    header = etree.Element(original.tag, nsmap=original.nsmap)
    for reference in references:
        header.append(deepcopy(reference))
    resource = etree.SubElement(header, INLINE + "resources", attrib=resources[0].attrib)
    for part in parts:
        resource.append(deepcopy(part))
    return header


def _external_footnote_relationships(root):
    relationships = [
        link for link in root.iter(RELATIONSHIP) if link.get("arcrole") == FACT_FOOTNOTE
    ]
    if not relationships:
        return []
    local_ids = {element.get("id") for element in root.iter()}
    external = []
    for link in relationships:
        sources = link.get("fromRefs", "").split()
        targets = link.get("toRefs", "").split()
        resources = link.getparent()
        if (
            sources
            and targets
            and local_ids.isdisjoint(sources + targets)
            and resources.tag == INLINE + "resources"
            and not any(resources.iterdescendants(*FACT_TAGS))
        ):
            external.append((link, sources, targets))
    return external


def _exclude_exhibit_footnote_relationships(relationships, siblings):
    if not relationships:
        return
    referenced = {ref for _, sources, targets in relationships for ref in sources + targets}
    locations = defaultdict(list)
    for index, sibling in enumerate(siblings):
        for element in sibling.iter():
            if (identity := element.get("id")) in referenced:
                locations[identity].append((index, element.tag))
    for link, sources, targets in relationships:
        if any(len(locations[ref]) != 1 for ref in sources + targets):
            continue
        if (
            len({locations[ref][0][0] for ref in sources + targets}) == 1
            and all(locations[ref][0][1] in FACT_TAGS for ref in sources)
            and all(locations[ref][0][1] == FOOTNOTE for ref in targets)
        ):
            # Resources contains no source facts whose paths could shift.
            link.getparent().remove(link)


def resolve_document_set(root, archive):
    """Resolve primary-document references while retaining the archived fact paths."""
    body = root.find(XHTML + "body")
    facts = list(root.iter(*FACT_TAGS))
    if body is None or not facts:
        return
    needs_header = root.find(".//" + INLINE + "header") is None
    relationships = _external_footnote_relationships(root)
    if not needs_header and not relationships:
        return

    primary, siblings = archive.inline_document_sources()
    official = _parse(primary) if primary is not None else None
    if official is None or _inline_values(official) != _inline_values(root):
        return
    official_ids = {element.get("id") for element in official.iter()}
    relationships = [
        (link, sources, targets) for link, sources, targets in relationships
        if official_ids.isdisjoint(sources + targets)
    ]
    parsed_siblings = [parsed for sibling in siblings if (parsed := _parse(sibling)) is not None]
    _exclude_exhibit_footnote_relationships(relationships, parsed_siblings)
    if not needs_header:
        return

    required = {
        (INSTANCE + kind, identity)
        for fact in facts for kind in ("context", "unit")
        if (identity := fact.get(kind + "Ref"))
    }
    headers = []
    for sibling in parsed_siblings:
        if (header := _header_with_resources(sibling, required)) is not None:
            headers.append(header)
            if len(headers) > 1:
                return
    if headers:
        wrapper = etree.SubElement(body, XHTML + "div", style="display:none")
        wrapper.append(headers[0])
