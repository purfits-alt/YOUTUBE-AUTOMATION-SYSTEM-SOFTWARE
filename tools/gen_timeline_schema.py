"""Write packages/shared/schemas/timeline.json from the timeline v1 model (a unit test checks it)."""

from __future__ import annotations

import json
from pathlib import Path

from tubeforge.content.timeline import json_schema

OUT = Path(__file__).resolve().parents[1] / "packages" / "shared" / "schemas" / "timeline.json"

if __name__ == "__main__":
    OUT.write_text(json.dumps(json_schema(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
