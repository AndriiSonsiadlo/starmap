from unittest.mock import patch

import pytest

from starmap.models import Category, Repo
from starmap.tui import StarmapApp

REPOS = {
    "u/foo": Repo(id=1, name="foo", full_name="u/foo", url="https://github.com/u/foo", stars=10, language="Python"),
    "u/bar": Repo(id=2, name="bar", full_name="u/bar", url="https://github.com/u/bar", stars=5, language="Go"),
    "u/baz": Repo(id=3, name="baz", full_name="u/baz", url="https://github.com/u/baz", stars=1, language="Go"),
}


def test_load_auto_approves_existing_and_flags_new_suggestions():
    existing = [Category(name="CLI Tools", description="cli", repos=["u/foo"])]
    suggested = [Category(name="Go Tools", description="go stuff", repos=["u/bar"])]
    app = StarmapApp(existing=existing, suggested=suggested, all_repos=REPOS)

    assert "CLI Tools" in app.approved
    assert "Go Tools" in app.pending
    assert "Go Tools" not in app.approved


def test_load_merges_suggestion_reusing_an_existing_category_name():
    existing = [Category(name="CLI Tools", description="cli", repos=["u/foo"])]
    suggested = [Category(name="cli tools", description="cli stuff", repos=["u/bar"])]
    app = StarmapApp(existing=existing, suggested=suggested, all_repos=REPOS)

    assert len(app.categories) == 1
    merged = app.categories[0]
    assert set(merged.repos) == {"u/foo", "u/bar"}
    assert "cli tools" not in app.pending  # it was merged, not left pending


@pytest.mark.asyncio
async def test_approve_moves_category_out_of_pending():
    existing: list[Category] = []
    suggested = [Category(name="Go Tools", description="go stuff", repos=["u/bar"])]
    app = StarmapApp(existing=existing, suggested=suggested, all_repos=REPOS)

    async with app.run_test() as pilot:
        app._selected_category = app.categories[0]
        app.action_approve()
        await pilot.pause()

    assert "Go Tools" in app.approved
    assert "Go Tools" not in app.pending


@pytest.mark.asyncio
async def test_rename_to_existing_name_merges_categories():
    existing = [Category(name="CLI Tools", description="cli", repos=["u/foo"])]
    suggested = [Category(name="Go Utilities", description="go stuff", repos=["u/bar"])]
    app = StarmapApp(existing=existing, suggested=suggested, all_repos=REPOS)

    go_utils = next(c for c in app.categories if c.name == "Go Utilities")

    async with app.run_test() as pilot:
        app._selected_category = go_utils
        with patch.object(app, "push_screen", side_effect=lambda screen, callback: callback("CLI Tools")):
            app.action_rename()
        await pilot.pause()

    assert len(app.categories) == 1
    assert set(app.categories[0].repos) == {"u/foo", "u/bar"}


@pytest.mark.asyncio
async def test_move_repo_to_new_category():
    existing = [Category(name="CLI Tools", description="cli", repos=["u/foo", "u/baz"])]
    app = StarmapApp(existing=existing, suggested=[], all_repos=REPOS)
    cli_tools = app.categories[0]

    async with app.run_test() as pilot:
        app._selected_category = cli_tools
        app._selected_repo = "u/baz"
        with patch.object(app, "push_screen", side_effect=lambda screen, callback: callback("Misc")):
            app.action_move()
        await pilot.pause()

    assert "u/baz" not in cli_tools.repos
    misc = next(c for c in app.categories if c.name == "Misc")
    assert "u/baz" in misc.repos
    assert "Misc" in app.approved


@pytest.mark.asyncio
async def test_save_only_persists_approved_categories(tmp_path):
    from starmap import storage

    existing: list[Category] = []
    suggested = [Category(name="Go Tools", description="go stuff", repos=["u/bar"])]
    app = StarmapApp(existing=existing, suggested=suggested, all_repos=REPOS)

    cats_file = tmp_path / "categories.yaml"
    with patch.object(storage, "DATA_DIR", tmp_path), patch.object(storage, "CATEGORIES_FILE", cats_file):
        async with app.run_test():
            app.action_save()
        saved = storage.load_categories()

    assert saved == []  # "Go Tools" was never approved, so nothing is persisted
