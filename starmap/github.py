import httpx

from .models import Repo

_BASE = "https://api.github.com"


class GitHubClient:
    def __init__(self, token: str) -> None:
        self._token = token

    def fetch_starred(self) -> list[Repo]:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
        }
        with httpx.Client(headers=headers, timeout=30) as client:
            r = client.get(f"{_BASE}/user/starred", params={"per_page": 100})
            r.raise_for_status()
            data = r.json()
        return [
            Repo(
                id=item["id"],
                name=item["name"],
                full_name=item["full_name"],
                description=item.get("description"),
                url=item["html_url"],
                language=item.get("language"),
                topics=item.get("topics", []),
                stars=item["stargazers_count"],
            )
            for item in data
        ]
