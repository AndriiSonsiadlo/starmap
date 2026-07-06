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


def test_save_repos_creates_backup_of_previous_version(tmp_path):
    repos_file = tmp_path / "repos.yaml"
    with patch.object(storage, "DATA_DIR", tmp_path), patch.object(storage, "REPOS_FILE", repos_file):
        storage.save_repos(REPOS)
        assert not repos_file.with_name("repos.yaml.bak").exists()
        storage.save_repos(REPOS)
        assert repos_file.with_name("repos.yaml.bak").exists()


def test_save_repos_preserves_local_notes_and_category(tmp_path):
    repos_file = tmp_path / "repos.yaml"
    with patch.object(storage, "DATA_DIR", tmp_path), patch.object(storage, "REPOS_FILE", repos_file):
        storage.save_repos(REPOS)
        loaded = storage.load_repos()
        loaded[0].notes = "check this out later"
        loaded[0].category = "CLI Tools"
        storage.save_repos(loaded)

        # Re-syncing from GitHub (fresh objects, no notes/category) should not
        # wipe out the locally-set fields for repos that are still starred.
        refetched = [
            Repo(id=1, name="foo", full_name="user/foo", url="https://github.com/user/foo", stars=11, language="Python"),
        ]
        storage.save_repos(refetched)
        reloaded = storage.load_repos()

    assert reloaded[0].notes == "check this out later"
    assert reloaded[0].category == "CLI Tools"
    assert reloaded[0].stars == 11  # fresh star count is still applied


def test_save_categories_creates_backup_of_previous_version(tmp_path):
    cats_file = tmp_path / "categories.yaml"
    with patch.object(storage, "DATA_DIR", tmp_path), patch.object(storage, "CATEGORIES_FILE", cats_file):
        storage.save_categories(CATS)
        assert not cats_file.with_name("categories.yaml.bak").exists()
        storage.save_categories(CATS)
        assert cats_file.with_name("categories.yaml.bak").exists()


def test_save_and_load_suggested_categories_is_separate_from_approved(tmp_path):
    cats_file = tmp_path / "categories.yaml"
    suggested_file = tmp_path / "categories.suggested.yaml"
    with (
        patch.object(storage, "DATA_DIR", tmp_path),
        patch.object(storage, "CATEGORIES_FILE", cats_file),
        patch.object(storage, "SUGGESTED_CATEGORIES_FILE", suggested_file),
    ):
        storage.save_categories(CATS)
        suggested = [Category(name="New Idea", description="freshly suggested", repos=["user/bar"])]
        storage.save_suggested_categories(suggested)

        approved = storage.load_categories()
        pending = storage.load_suggested_categories()

    assert approved == CATS
    assert pending[0].name == "New Idea"
