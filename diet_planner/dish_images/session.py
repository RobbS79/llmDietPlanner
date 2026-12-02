"""Per-dish session memory: <workdir>/<slug>/session_memory.json.

Holds the recipe snapshot, scene, every version (prompt, model, usage, the
owner's feedback on it) and the Slack thread, so a review can resume after a
restart and the refine step sees the whole history."""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

FILENAME = 'session_memory.json'


@dataclass
class DishSession:
    slug: str
    recipe: dict
    scene: dict
    ingredients: list
    thread_ts: str = ''
    status: str = 'open'          # open | approved
    approved_version: int = 0
    versions: list = field(default_factory=list)   # {n, path, prompt, model, usage, review_ts, feedback}

    def dir(self, workdir) -> Path:
        return Path(workdir) / self.slug

    def save(self, workdir) -> None:
        d = self.dir(workdir)
        d.mkdir(parents=True, exist_ok=True)
        (d / FILENAME).write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, workdir, slug: str) -> 'DishSession':
        return cls(**json.loads((Path(workdir) / slug / FILENAME).read_text()))

    @classmethod
    def all(cls, workdir) -> list:
        root = Path(workdir)
        if not root.is_dir():
            return []
        return [cls.load(root, p.parent.name) for p in sorted(root.glob(f'*/{FILENAME}'))]

    @property
    def latest(self) -> dict:
        return self.versions[-1]
