from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any


@lru_cache(maxsize=1)
def load_standard_openapi() -> dict[str, Any]:
    path = Path(__file__).with_name("langgraph-standard.json")
    configured = os.getenv("LANGGRAPH_STANDARD_OPENAPI")
    if configured and Path(configured).is_file():
        path = Path(configured)
    return json.loads(path.read_text(encoding="utf-8"))
