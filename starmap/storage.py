import shutil
from pathlib import Path
from typing import Optional

import yaml

from .models import Category, Repo

DATA_DIR: Path = Path.home() / ".starmap"
REPOS_FILE: Path = DATA_DIR / "repos.yaml"
CATEGORIES_FILE: Path = DATA_DIR / "categories.yaml"
# Pending AI output, reviewed/approved via `starmap organize` before it ever
# touches CATEGORIES_FILE. Keeps a previous approved organization intact
# until the user explicitly accepts new suggestions.
SUGGESTED_CATEGORIES_FILE: Path = DATA_DIR / "categories.suggested.yaml"


def _ensure_dir() -> None:
    DATA_DIR.mkdir(exist_ok=True)


def _backup(path: Path) -> None:
    """Keep a single rolling backup (`<name>.bak`) of a file before it's overwritten."""
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))


def save_repos(repos: list[Repo]) -> None:
    """Save the freshly-fetched starred repos, preserving any local notes/category
    a repo already had so re-running `sync` never silently discards local edits."""
    _ensure_dir()
    existing = {r.full_name: r for r in load_repos()}
    for repo in repos:
        old = existing.get(repo.full_name)
        if old is not None:
            # Only backfill from the previous version when the caller hasn't
            # already set these fields themselves (e.g. a fresh GitHub fetch
            # never populates notes/category, but a caller re-saving
            # locally-edited repos should have their edits win).
            if repo.notes is None:
                repo.notes = old.notes
            if repo.category is None:
                repo.category = old.category
    _backup(REPOS_FILE)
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
    _backup(CATEGORIES_FILE)
    data = [c.__dict__ for c in categories]
    CATEGORIES_FILE.write_text(yaml.dump(data, default_flow_style=False))


def load_categories() -> list[Category]:
    if not CATEGORIES_FILE.exists():
        return []
    raw: Optional[list] = yaml.safe_load(CATEGORIES_FILE.read_text())
    if not raw:
        return []
    return [Category(**c) for c in raw]


def save_suggested_categories(categories: list[Category]) -> None:
    """Store freshly AI-suggested categories separately from the approved
    categories.yaml. They only become "real" once reviewed via `starmap organize`."""
    _ensure_dir()
    data = [c.__dict__ for c in categories]
    SUGGESTED_CATEGORIES_FILE.write_text(yaml.dump(data, default_flow_style=False))


def load_suggested_categories() -> list[Category]:
    if not SUGGESTED_CATEGORIES_FILE.exists():
        return []
    raw: Optional[list] = yaml.safe_load(SUGGESTED_CATEGORIES_FILE.read_text())
    if not raw:
        return []
    return [Category(**c) for c in raw]


def repo_map() -> dict[str, Repo]:
    return {r.full_name: r for r in load_repos()}
