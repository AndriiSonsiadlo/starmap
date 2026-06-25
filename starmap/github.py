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
            "X-GitHub-Api-Version": "2022-11-28",
        }
        repos: list[Repo] = []
        page = 1
        with httpx.Client(headers=headers, timeout=30) as client:
            while True:
                r = client.get(
                    f"{_BASE}/user/starred",
                    params={"page": page, "per_page": 100},
                )
                if r.status_code == 401:
                    raise ValueError("Invalid GitHub token")
                r.raise_for_status()
                data = r.json()
                if not data:
                    break
                for item in data:
                    repos.append(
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
                    )
                page += 1
        return repos
