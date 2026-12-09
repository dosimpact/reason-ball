"""Encode Item body properties for Neo4j and restore the public Item record."""

import zlib

BODY_FIELDS = ("displayHtml", "text")


def compress_item_body(properties):
    for field in BODY_FIELDS:
        raw = properties[field].encode("utf-8")
        packed = zlib.compress(raw)
        if len(packed) < len(raw):
            properties[f"{field}Zlib"] = packed
            del properties[field]


def item_record(properties):
    record = {**properties, "type": "Item"}
    for field in BODY_FIELDS:
        packed = record.pop(f"{field}Zlib", None)
        if packed is not None:
            record[field] = zlib.decompress(packed).decode("utf-8")
    return record
