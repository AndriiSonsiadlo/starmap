from pathlib import Path
from typing import Optional

import yaml

from .models import Category, Repo

DATA_DIR: Path = Path.home() / ".starmap"
REPOS_FILE: Path = DATA_DIR / "repos.yaml"
CATEGORIES_FILE: Path = DATA_DIR / "categories.yaml"


def _ensure_dir() -> None:
    DATA_DIR.mkdir(exist_ok=True)


def save_repos(repos: list[Repo]) -> None:
    _ensure_dir()
    data = [r.__dict__ for r in repos]
    REPOS_FILE.write_text(yaml.dump(data, default_flow_style=False))


def load_repos() -> list[Repo]:
    if not REPOS_FILE.exists():
        return []
    try:
        raw: Optional[list] = yaml.safe_load(REPOS_FILE.read_text())
    except yaml.YAMLError as e:
        raise RuntimeError(f"Corrupt repos file: {e}") from e
    if not raw:  # yaml.safe_load returns None on empty file
        return []
    return [Repo(**r) for r in raw]


def save_categories(categories: list[Category]) -> None:
    _ensure_dir()
    data = [c.__dict__ for c in categories]
    CATEGORIES_FILE.write_text(yaml.dump(data, default_flow_style=False))


def load_categories() -> list[Category]:
    if not CATEGORIES_FILE.exists():
        return []
    raw: Optional[list] = yaml.safe_load(CATEGORIES_FILE.read_text())
    if not raw:
        return []
    return [Category(**c) for c in raw]


def repo_map() -> dict[str, Repo]:
    return {r.full_name: r for r in load_repos()}
