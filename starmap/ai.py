import json

import anthropic

from .models import Category, Repo


def suggest_categories(repos: list[Repo]) -> list[Category]:
    client = anthropic.Anthropic()
    repo_list = [
        {"name": r.full_name, "description": r.description or "", "language": r.language or ""}
        for r in repos
    ]
    prompt = (
        f"Suggest 5-10 categories for these GitHub repos:\n{json.dumps(repo_list)}\n"
        'Return JSON: {"categories": [{"name": "...", "description": "...", "repos": [...]}]}'
    )
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    result = json.loads(msg.content[0].text)
    return [
        Category(name=c["name"], description=c["description"], repos=c["repos"])
        for c in result["categories"]
    ]
