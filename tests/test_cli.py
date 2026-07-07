from unittest.mock import MagicMock, patch

from typer.testing import CliRunner

from starmap.cli import app
from starmap.models import Category, Repo

runner = CliRunner()

REPOS = [Repo(id=1, name="foo", full_name="user/foo", url="https://github.com/user/foo", stars=10)]
CATS = [Category(name="CLI Tools", description="cli stuff", repos=["user/foo"])]


def test_suggest_error_with_brackets_is_not_swallowed_by_rich_markup():
    # Regression test: error messages containing "[...]" (e.g. an install
    # hint like "pip install 'starmap[gemini]'") must render verbatim
    # instead of being interpreted/stripped as Rich markup.
    with patch("starmap.cli.storage.load_repos", return_value=REPOS):
        with patch("starmap.cli.suggest_categories", side_effect=RuntimeError("pip install 'starmap[gemini]'")):
            result = runner.invoke(app, ["suggest", "--provider", "gemini"])

    assert result.exit_code == 1
    assert "starmap[gemini]" in result.output


def test_sync_error_with_brackets_is_not_swallowed_by_rich_markup():
    with patch("starmap.cli.GitHubClient") as mock_client_cls:
        mock_client_cls.return_value.fetch_starred.side_effect = ValueError("bad token [ghp_xxx]")
        result = runner.invoke(app, ["sync", "--token", "ghp_xxx"])

    assert result.exit_code == 1
    assert "[ghp_xxx]" in result.output


def test_fetch_lists_saves_github_lists_as_approved_categories():
    with patch("starmap.github_lists.GitHubListsClient") as mock_client_cls:
        mock_client_cls.return_value.fetch_lists.return_value = (CATS, {"cli tools": "UL_1"})
        with patch("starmap.cli.storage.save_categories") as mock_save:
            result = runner.invoke(app, ["fetch-lists", "--token", "ghp_xxx"])

    assert result.exit_code == 0
    mock_save.assert_called_once_with(CATS)
    assert "Fetched 1 GitHub Lists" in result.output


def test_fetch_lists_error_with_brackets_is_not_swallowed():
    with patch("starmap.github_lists.GitHubListsClient") as mock_client_cls:
        mock_client_cls.return_value.fetch_lists.side_effect = RuntimeError("needs 'user' scope [see docs]")
        result = runner.invoke(app, ["fetch-lists", "--token", "ghp_xxx"])

    assert result.exit_code == 1
    assert "[see docs]" in result.output


def test_push_lists_default_writes_manual_checklist_without_network_calls(tmp_path):
    output = tmp_path / "checklist.md"
    with patch("starmap.cli.storage.load_categories", return_value=CATS):
        with patch("starmap.github_lists.GitHubListsClient") as mock_client_cls:
            result = runner.invoke(app, ["push-lists", "--output", str(output)])

    assert result.exit_code == 0
    mock_client_cls.assert_not_called()  # default mode must never touch the network
    content = output.read_text()
    assert "CLI Tools" in content
    assert "user/foo" in content


def test_push_lists_experimental_requires_token():
    with patch("starmap.cli.storage.load_categories", return_value=CATS):
        result = runner.invoke(app, ["push-lists", "--experimental"])

    assert result.exit_code == 1
    assert "requires --token" in result.output


def test_push_lists_experimental_calls_graphql_client():
    push_result = MagicMock(lists_created=1, repos_updated=1, unchanged=0, errors=[])
    with patch("starmap.cli.storage.load_categories", return_value=CATS):
        with patch("starmap.github_lists.GitHubListsClient") as mock_client_cls:
            mock_client_cls.return_value.push_categories.return_value = push_result
            result = runner.invoke(app, ["push-lists", "--experimental", "--token", "ghp_xxx"])

    assert result.exit_code == 0
    mock_client_cls.return_value.push_categories.assert_called_once()
    assert "lists created: 1" in result.output
