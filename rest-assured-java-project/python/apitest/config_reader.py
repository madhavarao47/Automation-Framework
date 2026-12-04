from pathlib import Path

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "resources" / "config.properties"


def _load(path: Path) -> dict[str, str]:
    props: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith(("#", "!")) or "=" not in line:
                continue
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()
    except OSError:
        pass
    return props


_props = _load(_CONFIG_PATH)


def get(key: str) -> str | None:
    return _props.get(key)
