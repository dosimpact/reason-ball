"""Locate graph runtime data in a wheel or an editable checkout."""

from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
SOURCE_DIR = SERVER_DIR.parent
_BUNDLE_DIR = SERVER_DIR / "_distribution"


def distribution_file(name: str) -> Path:
    directory = _BUNDLE_DIR if _BUNDLE_DIR.is_dir() else SOURCE_DIR.parent
    return directory / name
