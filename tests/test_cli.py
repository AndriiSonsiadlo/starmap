from unittest.mock import patch

from typer.testing import CliRunner

from starmap.cli import app
from starmap.models import Repo

runner = CliRunner()

REPOS = [Repo(id=1, name="foo", full_name="user/foo", url="https://github.com/user/foo", stars=10)]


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
