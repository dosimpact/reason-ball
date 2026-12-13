"""Refresh bounded public SEC topics, or inspect stored metadata without network."""

import argparse
import asyncio
import json

from domains.research_canvas.sec_alternative import filing_alternative, LexicalStore


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "topic",
        nargs="+",
        help="Registered topic or combination, without company or account information",
    )
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    failed = False
    for text in args.topic:
        result = await filing_alternative(
            text, store=LexicalStore(), refresh=not args.offline, offline=args.offline
        )
        modes = result.get("indexModes", [])
        failed |= not result["rows"] or modes != (
            ["stored"] if args.offline else ["refreshed"]
        )
        print(
            json.dumps(
                dict(
                    modes=modes,
                    asOf=result.get("asOf"),
                    passages=len(result["rows"]),
                    edges=len(result.get("edges", [])),
                )
            )
        )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
