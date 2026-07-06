import json
from enum import Enum
from typing import Any

import anthropic

from .errors import AIError
from .models import Category, Repo

# pip extra needed for each optional provider's SDK, surfaced in error
# messages so a missing dependency is a one-line fix instead of a raw
# ModuleNotFoundError.
_EXTRAS = {
    "groq": "groq",
    "ollama": "ollama",
    "gemini": "gemini",
    "openai": "openai",
}

_MIN_MAX_TOKENS = 4096
_SYSTEM = "You are a developer tool that organizes GitHub repositories into categories."


def _token_budget(n_repos: int) -> int:
    """Scale the output token cap with batch size so a large batch's JSON
    response (one entry per repo, plus category names/descriptions) can't
    get cut off mid-stream. ~40 tokens/repo is a generous estimate for a
    "owner/repo" string plus JSON punctuation overhead."""
    return max(_MIN_MAX_TOKENS, n_repos * 40 + 1024)

_MODELS = {
    "anthropic": "claude-sonnet-4-6",
    "groq": "llama-3.3-70b-versatile",
    "ollama": "llama3.2",
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
}


class Provider(str, Enum):
    anthropic = "anthropic"
    groq = "groq"
    ollama = "ollama"
    gemini = "gemini"
    openai = "openai"


_CHUNK_SIZES = {
    "anthropic": 200,
    "groq": 60,
    "ollama": 80,
    "gemini": 150,
    "openai": 150,
}

# Soft guidance for how many top-level categories a batch of repos should be
# split into. Keeps the AI from creating a new tiny category for every 3-5
# repos, while still leaving room for a genuinely large/diverse star list.
_MIN_REPOS_PER_CATEGORY = 5


def suggest_categories(
    repos: list[Repo],
    existing: list[Category] | None = None,
    provider: Provider = Provider.anthropic,
    model: str | None = None,
    chunk_size: int | None = None,
) -> list[Category]:
    resolved_model = model or _MODELS[provider]
    batch = chunk_size or _CHUNK_SIZES[provider]

    chunks = [repos[i : i + batch] for i in range(0, len(repos), batch)]
    all_categories: dict[str, Category] = {}
    existing_by_key = {c.name.lower(): c for c in (existing or [])}

    for i, chunk in enumerate(chunks, 1):
        # Batches are requested strictly one at a time (never in parallel):
        # each prompt is shown every category produced by earlier batches in
        # *this run* (plus anything already approved), so batch 2+ reuses a
        # matching category instead of inventing a near-duplicate for the
        # same theme. A new category is only created when nothing fits.
        context = list({**existing_by_key, **all_categories}.values())
        prompt = _build_prompt(chunk, existing=context, total=len(repos), batch=i, of=len(chunks))
        max_tokens = _token_budget(len(chunk))
        if provider == Provider.anthropic:
            text = _call_anthropic(prompt, resolved_model, max_tokens)
        elif provider == Provider.groq:
            text = _call_openai_compat(prompt, resolved_model, max_tokens, base_url=None, env_key="GROQ_API_KEY", pkg="groq", extra="groq")
        elif provider == Provider.ollama:
            text = _call_openai_compat(prompt, resolved_model, max_tokens, base_url="http://localhost:11434/v1", env_key=None, pkg="openai", extra="ollama")
        elif provider == Provider.openai:
            text = _call_openai_compat(prompt, resolved_model, max_tokens, base_url=None, env_key="OPENAI_API_KEY", pkg="openai", extra="openai")
        elif provider == Provider.gemini:
            text = _call_gemini(prompt, resolved_model, max_tokens)

        try:
            parsed = _parse(text)
        except json.JSONDecodeError as e:
            raise AIError(
                f"the AI response for batch {i}/{len(chunks)} wasn't valid/complete JSON "
                f"(it looks truncated — try a smaller --chunk-size or a different --model): {e}"
            ) from e

        for cat in parsed:
            key = cat.name.lower()
            if key in all_categories:
                seen = set(all_categories[key].repos)
                all_categories[key].repos.extend(r for r in cat.repos if r not in seen)
            else:
                all_categories[key] = cat

    return list(all_categories.values())


def _build_prompt(
    repos: list[Repo],
    existing: list[Category] | None = None,
    total: int = 0,
    batch: int = 1,
    of: int = 1,
) -> str:
    repo_list = [
        {
            "name": r.full_name,
            "description": (r.description or "").strip(),
            "language": r.language or "",
            "topics": r.topics,
        }
        for r in repos
    ]
    context = f" (batch {batch}/{of}, {len(repos)} of {total} total)" if of > 1 else ""

    existing_block = ""
    if existing:
        existing_list = [{"name": c.name, "description": c.description} for c in existing]
        existing_block = (
            "\nThese categories already exist — either approved by the user in a previous run, "
            "or already assigned to other repos earlier in this same run. "
            "Reuse an existing name (copy it exactly, character for character) whenever a repo "
            "clearly belongs there, instead of inventing a near-duplicate category. Only propose "
            "a new category when none of these are a reasonable fit:\n"
            f"{json.dumps(existing_list, indent=2)}\n"
        )

    return (
        f"Suggest categories for these GitHub starred repos{context}. Each repo goes in exactly one category.\n\n"
        "Goal: produce a small number of broad, meaningful categories that make it easy to *find* a repo later - "
        "not an exhaustive taxonomy. Follow these rules:\n"
        f"- Do not create a category for fewer than {_MIN_REPOS_PER_CATEGORY} repos unless the repos are so "
        "distinct/important that grouping them elsewhere would be misleading (e.g. the user's own projects, "
        "or a single major framework they clearly care about).\n"
        "- Prefer broad, durable themes over narrow or trendy ones, e.g. 'Web Frameworks', 'DevOps & Infra', "
        "'Data & Machine Learning', 'CLI Tools & Utilities', 'Databases & Storage', 'Testing & QA', 'Security', "
        "'Mobile Development', 'Learning Resources & Awesome Lists', 'Editors, IDEs & Dev Tools' - adapt these to "
        "what's actually starred, don't force repos into a bad fit.\n"
        "- Don't create a category for a single tool/project (e.g. 'NeoVim Configuration & Plugins') - fold it "
        "into a broader category (e.g. 'Editors, IDEs & Dev Tools').\n"
        "- Merge closely related small clusters into one broader category rather than splitting them.\n"
        "- A repo with no clear fit belongs in a single 'Uncategorized' or 'Miscellaneous' catch-all rather than "
        "spawning a one-off category.\n"
        f"{existing_block}\n"
        f"Repos:\n{json.dumps(repo_list, indent=2, sort_keys=False)}\n\n"
        "Return only valid JSON:\n"
        '{"categories": [{"name": "...", "description": "...", "repos": ["owner/repo"]}]}'
    )


def _call_anthropic(prompt: str, model: str, max_tokens: int) -> str:
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text


def _call_openai_compat(
    prompt: str,
    model: str,
    max_tokens: int,
    base_url: str | None,
    env_key: str | None,
    pkg: str,
    extra: str,
) -> str:
    import os

    try:
        if pkg == "groq":
            from groq import Groq
            client: Any = Groq(api_key=os.environ.get("GROQ_API_KEY"))
        else:
            from openai import OpenAI
            kwargs: dict = {"base_url": base_url} if base_url else {}
            if env_key:
                # A real API key is required (groq/openai); leave it unset if
                # missing so the SDK raises its own clear "api_key must be
                # set" error instead of silently sending a bogus value.
                api_key = os.environ.get(env_key)
                if api_key:
                    kwargs["api_key"] = api_key
            else:
                # Ollama's local server doesn't check the key, but the SDK
                # still requires a non-empty placeholder to be passed.
                kwargs["api_key"] = "ollama"
            client = OpenAI(**kwargs)
    except ImportError as e:
        raise AIError(
            f"missing dependency for this provider — install it with: pip install 'starmap[{_EXTRAS[extra]}]'"
        ) from e

    resp = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": prompt},
        ],
    )
    return resp.choices[0].message.content


def _call_gemini(prompt: str, model: str, max_tokens: int) -> str:
    import os

    try:
        from google import genai
        from google.genai import types
    except ImportError as e:
        raise AIError(
            f"missing dependency for gemini — install it with: pip install 'starmap[{_EXTRAS['gemini']}]'"
        ) from e

    client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM,
            max_output_tokens=max_tokens,
            # Gemini 2.5+ "thinking" models spend part of max_output_tokens on
            # invisible internal reasoning before writing the visible answer,
            # and default to a non-zero "auto" thinking budget. For a
            # straightforward classification task that reasoning isn't
            # needed, and leaving it on risks the JSON answer being cut off
            # mid-string once the reasoning eats the whole token cap.
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    candidate = resp.candidates[0] if resp.candidates else None
    finish_reason = getattr(candidate, "finish_reason", None) if candidate else None
    if not resp.text and finish_reason is not None and "MAX_TOKENS" in str(finish_reason):
        raise AIError(
            "gemini response was cut off before producing any output (hit the max output "
            "token limit) — try a smaller --chunk-size"
        )
    return resp.text


def _parse(text: str) -> list[Category]:
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    result = json.loads(text.strip())
    return [
        Category(name=c["name"], description=c["description"], repos=c["repos"])
        for c in result["categories"]
    ]
