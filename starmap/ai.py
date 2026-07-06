import json
from enum import Enum
from typing import Any

from .models import Category, Repo

_MAX_TOKENS = 4096
_SYSTEM = "You are a developer tool that organizes GitHub repositories into categories."

_MODELS = {
    "anthropic": "claude-sonnet-4-6",
    "groq": "llama-3.3-70b-versatile",
    "ollama": "llama3.2",
}


class Provider(str, Enum):
    anthropic = "anthropic"
    groq = "groq"
    ollama = "ollama"


_CHUNK_SIZES = {
    "anthropic": 200,
    "groq": 60,
    "ollama": 80,
}


def suggest_categories(
    repos: list[Repo],
    provider: Provider = Provider.anthropic,
    model: str | None = None,
    chunk_size: int | None = None,
) -> list[Category]:
    resolved_model = model or _MODELS[provider]
    batch = chunk_size or _CHUNK_SIZES[provider]

    chunks = [repos[i : i + batch] for i in range(0, len(repos), batch)]
    all_categories: dict[str, Category] = {}

    for i, chunk in enumerate(chunks, 1):
        prompt = _build_prompt(chunk, total=len(repos), batch=i, of=len(chunks))
        if provider == Provider.anthropic:
            text = _call_anthropic(prompt, resolved_model)
        elif provider == Provider.groq:
            text = _call_openai_compat(prompt, resolved_model, base_url=None, env_key="GROQ_API_KEY", pkg="groq")
        elif provider == Provider.ollama:
            text = _call_openai_compat(prompt, resolved_model, base_url="http://localhost:11434/v1", env_key=None, pkg="openai")

        for cat in _parse(text):
            key = cat.name.lower()
            if key in all_categories:
                all_categories[key].repos.extend(cat.repos)
            else:
                all_categories[key] = cat

    return list(all_categories.values())


def _build_prompt(repos: list[Repo], total: int = 0, batch: int = 1, of: int = 1) -> str:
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
    return (
        f"Suggest categories for these GitHub starred repos{context}. Each repo goes in exactly one category.\n\n"
        f"Repos:\n{json.dumps(repo_list, indent=2, sort_keys=False)}\n\n"
        "Return only valid JSON:\n"
        '{"categories": [{"name": "...", "description": "...", "repos": ["owner/repo"]}]}'
    )


def _call_anthropic(prompt: str, model: str) -> str:
    import anthropic

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=model,
        max_tokens=_MAX_TOKENS,
        system=_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text


def _call_openai_compat(
    prompt: str,
    model: str,
    base_url: str | None,
    env_key: str | None,
    pkg: str,
) -> str:
    import os

    if pkg == "groq":
        from groq import Groq
        client: Any = Groq(api_key=os.environ.get("GROQ_API_KEY"))
    else:
        from openai import OpenAI
        kwargs: dict = {"base_url": base_url} if base_url else {}
        if env_key:
            kwargs["api_key"] = os.environ.get(env_key, "ollama")
        client = OpenAI(**kwargs)

    resp = client.chat.completions.create(
        model=model,
        max_tokens=_MAX_TOKENS,
        messages=[
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": prompt},
        ],
    )
    return resp.choices[0].message.content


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
