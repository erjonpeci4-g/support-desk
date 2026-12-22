"""Remembers every answer the models gave, so the whole gateway can be measured again without a graphics card (also in GitHub Actions)."""
import gzip
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Missing(Exception):
    pass


class Recorded:
    """Same shape as desk.models.Models. With live models it asks and records; without, it only replays."""

    def __init__(self, name, live=None):
        self.path, self.live, self.d = HERE / "recorded" / f"{name}.jsonl.gz", live, {}
        self.asked = 0
        if self.path.exists():
            with gzip.open(self.path, "rt", encoding="utf-8") as f:
                self.d = {k: (r, c) for k, r, c in map(json.loads, f)}

    def key(self, model, messages, schema):
        return hashlib.sha256(json.dumps([model, messages, schema], ensure_ascii=False).encode()).hexdigest()[:20]

    async def ask(self, model, messages, schema, limit=220):
        k = self.key(model, messages, schema)
        if k not in self.d:
            if not self.live:
                raise Missing(f"No recorded answer of the {model} model for this prompt. The prompt, policies or search changed: record again on a graphics card (python -m evals.record).")
            self.d[k] = await self.live.ask(model, messages, schema, limit)
            self.asked += 1
        r, c = self.d[k]
        return r, dict(c)

    def save(self):
        self.path.parent.mkdir(exist_ok=True)
        with gzip.open(self.path, "wt", encoding="utf-8") as f:
            for k, (r, c) in self.d.items():
                f.write(json.dumps([k, r, c], ensure_ascii=False) + "\n")
