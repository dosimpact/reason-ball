"""Resolve references for a primary Inline XBRL document in an SEC document set."""

from collections import Counter
from copy import deepcopy

from lxml import etree

INLINE = "{http://www.xbrl.org/2013/inlineXBRL}"
INSTANCE = "{http://www.xbrl.org/2003/instance}"
XHTML = "{http://www.w3.org/1999/xhtml}"
FACT_TAGS = tuple(INLINE + kind for kind in ("nonNumeric", "nonFraction", "fraction"))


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
        for element in root.iter(*FACT_TAGS, INLINE + "continuation")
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


def resolve_document_set_header(root, archive):
    """Add only resources for the archived primary facts and retain their XML paths."""
    body = root.find(XHTML + "body")
    facts = list(root.iter(*FACT_TAGS))
    if body is None or not facts or root.find(".//" + INLINE + "header") is not None:
        return
    primary, siblings = archive.inline_document_sources()
    official = _parse(primary) if primary is not None else None
    if official is None or _inline_values(official) != _inline_values(root):
        return
    required = {
        (INSTANCE + kind, identity)
        for fact in facts for kind in ("context", "unit")
        if (identity := fact.get(kind + "Ref"))
    }
    headers = []
    for sibling in siblings:
        parsed = _parse(sibling)
        if parsed is not None and (header := _header_with_resources(parsed, required)) is not None:
            headers.append(header)
            if len(headers) > 1:
                return
    if headers:
        wrapper = etree.SubElement(body, XHTML + "div", style="display:none")
        wrapper.append(headers[0])
