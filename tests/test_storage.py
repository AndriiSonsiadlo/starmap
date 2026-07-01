import pytest
from unittest.mock import patch
from starmap.models import Repo, Category
from starmap import storage

REPOS = [
    Repo(id=1, name="foo", full_name="user/foo", url="https://github.com/user/foo", stars=10, language="Python"),
    Repo(id=2, name="bar", full_name="user/bar", url="https://github.com/user/bar", stars=5, language="Go"),
]
CATS = [Category(name="Python Tools", description="Python utilities", repos=["user/foo"])]


def test_save_and_load_repos(tmp_path):
    with patch.object(storage, "DATA_DIR", tmp_path), patch.object(storage, "REPOS_FILE", tmp_path / "repos.yaml"):
        storage.save_repos(REPOS)
        loaded = storage.load_repos()
    assert len(loaded) == 2
    assert loaded[0].full_name == "user/foo"


def test_load_repos_missing_file(tmp_path):
    with patch.object(storage, "REPOS_FILE", tmp_path / "nope.yaml"):
        assert storage.load_repos() == []


def test_save_and_load_categories(tmp_path):
    with patch.object(storage, "DATA_DIR", tmp_path), patch.object(storage, "CATEGORIES_FILE", tmp_path / "cats.yaml"):
        storage.save_categories(CATS)
        loaded = storage.load_categories()
    assert loaded[0].name == "Python Tools"
    assert "user/foo" in loaded[0].repos


def test_repo_map(tmp_path):
    with patch.object(storage, "DATA_DIR", tmp_path), patch.object(storage, "REPOS_FILE", tmp_path / "repos.yaml"):
        storage.save_repos(REPOS)
        rmap = storage.repo_map()
    assert "user/foo" in rmap and rmap["user/bar"].stars == 5
