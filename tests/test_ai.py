import json
from unittest.mock import MagicMock, patch
from starmap.ai import suggest_categories
from starmap.models import Repo

REPOS = [Repo(id=1, name="foo", full_name="u/foo", url="https://github.com/u/foo",
              stars=10, language="Python", description="CLI", topics=["cli"])]
RESPONSE = json.dumps({"categories": [{"name": "CLI Tools", "description": "CLI utils", "repos": ["u/foo"]}]})


def _mock(text):
    msg = MagicMock()
    msg.content = [MagicMock(text=text)]
    client = MagicMock()
    client.messages.create.return_value = msg
    return client


def test_parses_response():
    with patch("starmap.ai.anthropic.Anthropic", return_value=_mock(RESPONSE)):
        cats = suggest_categories(REPOS)
    assert cats[0].name == "CLI Tools" and "u/foo" in cats[0].repos


def test_strips_code_fences():
    with patch("starmap.ai.anthropic.Anthropic", return_value=_mock(f"```json\n{RESPONSE}\n```")):
        cats = suggest_categories(REPOS)
    assert cats[0].name == "CLI Tools"
