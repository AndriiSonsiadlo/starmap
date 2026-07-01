import pytest
from unittest.mock import MagicMock, patch
from starmap.github import GitHubClient

MOCK = [{"id": 1, "name": "r1", "full_name": "u/r1", "html_url": "https://github.com/u/r1",
         "description": "test", "language": "Python", "topics": [], "stargazers_count": 42}]


def test_fetch_returns_repos():
    client = GitHubClient("tok")
    http = MagicMock()
    http.get.side_effect = [MagicMock(status_code=200, json=lambda: MOCK), MagicMock(status_code=200, json=lambda: [])]
    http.__enter__ = lambda s: http
    http.__exit__ = MagicMock(return_value=False)
    with patch("starmap.github.httpx.Client", return_value=http):
        repos = client.fetch_starred()
    assert len(repos) == 1 and repos[0].stars == 42


def test_raises_on_bad_token():
    client = GitHubClient("bad")
    http = MagicMock()
    http.get.return_value = MagicMock(status_code=401)
    http.__enter__ = lambda s: http
    http.__exit__ = MagicMock(return_value=False)
    with patch("starmap.github.httpx.Client", return_value=http):
        with pytest.raises(ValueError, match="Invalid GitHub token"):
            client.fetch_starred()
