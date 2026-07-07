from unittest.mock import MagicMock, patch

import pytest

from starmap.errors import GitHubListsError
from starmap.github_lists import GitHubListsClient
from starmap.models import Category


def _resp(status_code=200, data=None, errors=None):
    body = {}
    if data is not None:
        body["data"] = data
    if errors is not None:
        body["errors"] = errors
    return MagicMock(status_code=status_code, json=lambda: body)


def _http_client(post_side_effect):
    http = MagicMock()
    http.post.side_effect = post_side_effect
    http.__enter__ = lambda s: http
    http.__exit__ = MagicMock(return_value=False)
    return http


def test_fetch_lists_returns_categories():
    page = {
        "viewer": {
            "lists": {
                "nodes": [
                    {
                        "id": "UL_1",
                        "name": "CLI Tools",
                        "description": "cli stuff",
                        "items": {
                            "nodes": [{"nameWithOwner": "u/foo"}],
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                        },
                    }
                ],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }
    http = _http_client([_resp(data=page)])
    with patch("starmap.github_lists.httpx.Client", return_value=http):
        categories, ids = GitHubListsClient("tok").fetch_lists()

    assert len(categories) == 1
    assert categories[0].name == "CLI Tools"
    assert categories[0].repos == ["u/foo"]
    assert ids == {"cli tools": "UL_1"}


def test_fetch_lists_paginates_items_beyond_first_page():
    first_page = {
        "viewer": {
            "lists": {
                "nodes": [
                    {
                        "id": "UL_1",
                        "name": "Big List",
                        "description": "",
                        "items": {
                            "nodes": [{"nameWithOwner": "u/a"}],
                            "pageInfo": {"hasNextPage": True, "endCursor": "cursor1"},
                        },
                    }
                ],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }
    items_page = {
        "node": {
            "items": {
                "nodes": [{"nameWithOwner": "u/b"}],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }
    http = _http_client([_resp(data=first_page), _resp(data=items_page)])
    with patch("starmap.github_lists.httpx.Client", return_value=http):
        categories, _ = GitHubListsClient("tok").fetch_lists()

    assert set(categories[0].repos) == {"u/a", "u/b"}


def test_fetch_lists_raises_on_401():
    http = _http_client([_resp(status_code=401)])
    with patch("starmap.github_lists.httpx.Client", return_value=http):
        with pytest.raises(GitHubListsError, match="'user' scope"):
            GitHubListsClient("bad").fetch_lists()


def test_fetch_lists_raises_on_graphql_errors():
    http = _http_client([_resp(errors=[{"message": "boom"}])])
    with patch("starmap.github_lists.httpx.Client", return_value=http):
        with pytest.raises(GitHubListsError, match="boom"):
            GitHubListsClient("tok").fetch_lists()


def _empty_lists_response():
    return _resp(data={"viewer": {"lists": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}})


def test_push_creates_new_list_and_adds_repo():
    responses = iter([
        _empty_lists_response(),  # fetch_lists() call inside push_categories
        _resp(data={"createUserList": {"list": {"id": "UL_new", "name": "CLI Tools"}}}),
        _resp(data={"repository": {"id": "REPO_1"}}),
        _resp(data={"updateUserListsForItem": {"lists": [{"id": "UL_new"}]}}),
    ])
    http = _http_client(lambda *a, **k: next(responses))
    client = GitHubListsClient("tok")

    with patch("starmap.github_lists.httpx.Client", return_value=http):
        result = client.push_categories([Category(name="CLI Tools", description="cli", repos=["u/foo"])])

    assert result.lists_created == 1
    assert result.repos_updated == 1
    assert result.errors == []


def test_push_skips_repo_already_in_target_list():
    existing = {
        "viewer": {
            "lists": {
                "nodes": [
                    {
                        "id": "UL_1",
                        "name": "CLI Tools",
                        "description": "cli",
                        "items": {
                            "nodes": [{"nameWithOwner": "u/foo"}],
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                        },
                    }
                ],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
        }
    }
    http = _http_client([_resp(data=existing)])
    client = GitHubListsClient("tok")

    with patch("starmap.github_lists.httpx.Client", return_value=http):
        result = client.push_categories([Category(name="CLI Tools", description="cli", repos=["u/foo"])])

    assert result.unchanged == 1
    assert result.repos_updated == 0
    assert http.post.call_count == 1  # only the initial fetch — no mutation needed


def test_push_reports_error_when_repository_unresolvable():
    responses = iter([
        _empty_lists_response(),
        _resp(data={"createUserList": {"list": {"id": "UL_new", "name": "CLI Tools"}}}),
        _resp(status_code=401),  # repository id lookup fails
    ])
    http = _http_client(lambda *a, **k: next(responses))
    client = GitHubListsClient("tok")

    with patch("starmap.github_lists.httpx.Client", return_value=http):
        result = client.push_categories([Category(name="CLI Tools", description="cli", repos=["u/gone"])])

    assert result.repos_updated == 0
    assert len(result.errors) == 1
    assert "u/gone" in result.errors[0]
