import json

import anthropic

from .models import Category, Repo

_MODEL = "claude-sonnet-4-6"
_MAX_TOKENS = 4096
_SYSTEM = "You are a developer tool that organizes GitHub repositories into categories."


def suggest_categories(repos: list[Repo]) -> list[Category]:
    client = anthropic.Anthropic()
    repo_list = [
        {
            "name": r.full_name,
            "description": (r.description or "").strip(),
            "language": r.language or "",
            "topics": r.topics,
        }
        for r in repos
    ]
    prompt = (
        "Analyze these GitHub starred repositories and suggest 5-10 categories.\n"
        "Assign each repo to exactly one category based on its purpose.\n\n"
        f"Repositories:\n{json.dumps(repo_list, indent=2)}\n\n"
        "Return only valid JSON:\n"
        '{"categories": [{"name": "...", "description": "...", "repos": ["owner/repo"]}]}'
    )
    msg = client.messages.create(
        model=_MODEL,
        max_tokens=_MAX_TOKENS,
        system=_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    text = msg.content[0].text
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    result = json.loads(text.strip())
    return [
        Category(name=c["name"], description=c["description"], repos=c["repos"])
        for c in result["categories"]
    ]
