import json
import sys
from unittest.mock import MagicMock, patch

import pytest

from starmap.ai import Provider, _build_prompt, _token_budget, suggest_categories
from starmap.errors import AIError
from starmap.models import Category, Repo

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


def test_prompt_includes_existing_categories_for_reuse():
    existing = [Category(name="CLI Tools", description="Command line utilities", repos=["u/other"])]
    prompt = _build_prompt(REPOS, existing=existing)
    assert "CLI Tools" in prompt
    assert "already exist" in prompt


def test_prompt_discourages_tiny_categories():
    prompt = _build_prompt(REPOS)
    assert "fewer than" in prompt


def test_gemini_provider_calls_genai_client():
    resp = MagicMock(text=RESPONSE)
    client = MagicMock()
    client.models.generate_content.return_value = resp
    with patch("google.genai.Client", return_value=client):
        cats = suggest_categories(REPOS, provider=Provider.gemini)
    assert cats[0].name == "CLI Tools"


def test_missing_gemini_dependency_raises_actionable_error():
    # Simulate `google-genai` not being installed (it's an optional extra).
    with patch.dict(sys.modules, {"google": None, "google.genai": None}):
        with pytest.raises(AIError, match=r"pip install 'starmap\[gemini\]'"):
            suggest_categories(REPOS, provider=Provider.gemini)


def test_missing_groq_dependency_raises_actionable_error():
    with patch.dict(sys.modules, {"groq": None}):
        with pytest.raises(AIError, match=r"pip install 'starmap\[groq\]'"):
            suggest_categories(REPOS, provider=Provider.groq)


def _openai_style_client(text):
    choice = MagicMock()
    choice.message.content = text
    resp = MagicMock(choices=[choice])
    client = MagicMock()
    client.chat.completions.create.return_value = resp
    return client


def test_openai_provider_calls_openai_client():
    client = _openai_style_client(RESPONSE)
    with patch("openai.OpenAI", return_value=client):
        cats = suggest_categories(REPOS, provider=Provider.openai)
    assert cats[0].name == "CLI Tools"


def test_openai_provider_uses_openai_api_key_env_var(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    client = _openai_style_client(RESPONSE)
    with patch("openai.OpenAI", return_value=client) as mock_openai:
        suggest_categories(REPOS, provider=Provider.openai)
    _, kwargs = mock_openai.call_args
    assert kwargs["api_key"] == "sk-test-123"
    assert "base_url" not in kwargs  # real OpenAI, not a custom/local endpoint


def test_openai_provider_never_sends_placeholder_key_when_unset(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = _openai_style_client(RESPONSE)
    with patch("openai.OpenAI", return_value=client) as mock_openai:
        suggest_categories(REPOS, provider=Provider.openai)
    _, kwargs = mock_openai.call_args
    assert kwargs.get("api_key") != "ollama"


def test_missing_openai_dependency_raises_actionable_error():
    with patch.dict(sys.modules, {"openai": None}):
        with pytest.raises(AIError, match=r"pip install 'starmap\[openai\]'"):
            suggest_categories(REPOS, provider=Provider.openai)


def test_token_budget_scales_with_batch_size():
    small = _token_budget(1)
    large = _token_budget(150)
    assert large > small
    assert small >= 4096  # never below the previous hardcoded floor


def test_gemini_disables_thinking_to_avoid_truncated_output():
    resp = MagicMock(text=RESPONSE)
    client = MagicMock()
    client.models.generate_content.return_value = resp
    with patch("google.genai.Client", return_value=client):
        suggest_categories(REPOS, provider=Provider.gemini)

    _, kwargs = client.models.generate_content.call_args
    assert kwargs["config"].thinking_config.thinking_budget == 0


def test_gemini_truncated_response_raises_clear_error():
    # Simulate the real-world failure: the "thinking" budget consumed the
    # entire token cap, so finish_reason is MAX_TOKENS and text is empty.
    candidate = MagicMock(finish_reason="FinishReason.MAX_TOKENS")
    resp = MagicMock(text="", candidates=[candidate])
    client = MagicMock()
    client.models.generate_content.return_value = resp
    with patch("google.genai.Client", return_value=client):
        with pytest.raises(AIError, match="cut off"):
            suggest_categories(REPOS, provider=Provider.gemini)


def test_truncated_json_raises_actionable_ai_error():
    truncated = '{"categories": [{"name": "CLI Tools", "description": "CLI utils", "repos": ["u/f'
    with patch("starmap.ai.anthropic.Anthropic", return_value=_mock(truncated)):
        with pytest.raises(AIError, match="truncated"):
            suggest_categories(REPOS)


def test_batches_are_requested_sequentially_with_prior_categories_as_context():
    """Batch 2's prompt must see the categories batch 1 already produced, so
    the model reuses them instead of inventing a near-duplicate."""
    repo_a = Repo(id=1, name="a", full_name="u/a", url="https://github.com/u/a", stars=1)
    repo_b = Repo(id=2, name="b", full_name="u/b", url="https://github.com/u/b", stars=1)

    batch1_response = json.dumps({"categories": [{"name": "Networking Gadgets", "description": "net stuff", "repos": ["u/a"]}]})
    batch2_response = json.dumps({"categories": [{"name": "Networking Gadgets", "description": "net stuff", "repos": ["u/b"]}]})

    call_prompts = []

    def fake_create(model, max_tokens, system, messages):
        prompt = messages[0]["content"]
        call_prompts.append(prompt)
        text = batch1_response if len(call_prompts) == 1 else batch2_response
        msg = MagicMock()
        msg.content = [MagicMock(text=text)]
        return msg

    client = MagicMock()
    client.messages.create.side_effect = fake_create

    with patch("starmap.ai.anthropic.Anthropic", return_value=client):
        cats = suggest_categories([repo_a, repo_b], provider=Provider.anthropic, chunk_size=1)

    # Two separate, sequential requests were made (not one combined batch).
    assert len(call_prompts) == 2
    # The second request's prompt must already mention the category the
    # first request produced, so the model can reuse it instead of
    # duplicating it.
    assert "Networking Gadgets" not in call_prompts[0]
    assert "Networking Gadgets" in call_prompts[1]
    # Because the model reused the same name, results are merged into one
    # category rather than ending up as two near-duplicate categories.
    assert len(cats) == 1
    assert set(cats[0].repos) == {"u/a", "u/b"}
