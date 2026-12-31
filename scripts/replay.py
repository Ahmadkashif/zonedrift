"""Run the replay and save study/replay.json. It needs only what is in this repo."""
import json
from pathlib import Path

from zonedrift.replay import run

out = run()
(Path(__file__).resolve().parents[1] / "study/replay.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
print(json.dumps({k: v for k, v in out.items() if k != "warnings"}, indent=1))
notice = sorted(w["notice"] for w in out["warnings"])
print(len(notice), "changes; median notice", notice[len(notice) // 2], "days;", sum(n <= 0 for n in notice), "after the fact;", sum(0 < n <= 7 for n in notice), "within a week;", sum(7 < n <= 30 for n in notice), "within 30 days")
