import json
from functools import lru_cache

from config.settings import PROMPTS_DIR


@lru_cache
def _read(name: str) -> str:
    path = PROMPTS_DIR / f"{name}.md"
    return path.read_text()


def render(name: str, **values) -> str:
    """Loads prompts/<name>.md and fills in {{placeholders}}. Dict/list
    values are JSON-formatted so the model sees structured data, not a raw
    Python repr."""
    template = _read(name)
    for key, value in values.items():
        text = value if isinstance(value, str) else json.dumps(value, indent=2, default=str)
        template = template.replace(f"{{{{{key}}}}}", text or "(none)")
    return template


def system_boundary() -> str:
    return _read("system_boundary")
