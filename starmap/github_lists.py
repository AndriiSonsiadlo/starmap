"""Client for GitHub's Lists feature (github.com/stars) via GraphQL.

Unlike repo starring, Lists have no REST API (`/user/lists` returns 404), but
they ARE part of GitHub's official public GraphQL schema — `UserList`,
`createUserList`, `updateUserList`, `deleteUserList`, `updateUserListsForItem`
and `User.lists` were added to the documented schema in 2023:
https://docs.github.com/en/graphql/reference/users

Mutations require a classic Personal Access Token with the `user` scope
(broader than the read-only scope needed to just fetch starred repos).
"""

import httpx

from .errors import GitHubListsError
from .models import Category

_GRAPHQL_URL = "https://api.github.com/graphql"

_LISTS_QUERY = """
query($after: String) {
  viewer {
    lists(first: 50, after: $after) {
      nodes {
        id
        name
        description
        items(first: 100) {
          nodes { ... on Repository { nameWithOwner } }
          pageInfo { hasNextPage endCursor }
        }
      }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""

_LIST_ITEMS_PAGE_QUERY = """
query($id: ID!, $after: String) {
  node(id: $id) {
    ... on UserList {
      items(first: 100, after: $after) {
        nodes { ... on Repository { nameWithOwner } }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""

_REPO_ID_QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) { id }
}
"""

_CREATE_LIST_MUTATION = """
mutation($name: String!, $description: String) {
  createUserList(input: { name: $name, description: $description }) {
    list { id name }
  }
}
"""

_UPDATE_ITEM_LISTS_MUTATION = """
mutation($itemId: ID!, $listIds: [ID!]!) {
  updateUserListsForItem(input: { itemId: $itemId, listIds: $listIds }) {
    lists { id }
  }
}
"""


class GitHubListsClient:
    def __init__(self, token: str) -> None:
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        }

    def _query(self, query: str, variables: dict | None = None) -> dict:
        with httpx.Client(headers=self._headers, timeout=30) as client:
            r = client.post(_GRAPHQL_URL, json={"query": query, "variables": variables or {}})
        if r.status_code == 401:
            raise GitHubListsError(
                "GitHub rejected this token for Lists access — Lists mutations/queries need a "
                "classic Personal Access Token with the 'user' scope (not just a fine-grained "
                "or public-repo-only token)."
            )
        r.raise_for_status()
        data = r.json()
        if data.get("errors"):
            msg = "; ".join(e.get("message", str(e)) for e in data["errors"])
            raise GitHubListsError(f"GitHub GraphQL error: {msg}")
        return data["data"]

    def fetch_lists(self) -> tuple[list[Category], dict[str, str]]:
        """Fetch all of the viewer's GitHub Lists as Categories.

        Returns (categories, list_id_by_name) — the id map is needed by
        push_categories() to know which GitHub list a local category
        corresponds to.
        """
        categories: list[Category] = []
        list_ids: dict[str, str] = {}
        after = None
        while True:
            data = self._query(_LISTS_QUERY, {"after": after})
            conn = data["viewer"]["lists"]
            for node in conn["nodes"]:
                repos = [item["nameWithOwner"] for item in node["items"]["nodes"] if item]
                repos.extend(self._remaining_items(node))
                categories.append(Category(name=node["name"], description=node["description"] or "", repos=repos))
                list_ids[node["name"].lower()] = node["id"]
            if not conn["pageInfo"]["hasNextPage"]:
                break
            after = conn["pageInfo"]["endCursor"]
        return categories, list_ids

    def _remaining_items(self, list_node: dict) -> list[str]:
        """Page through items beyond the first 100 for a single list."""
        items: list[str] = []
        page = list_node["items"]["pageInfo"]
        after = page["endCursor"]
        while page["hasNextPage"]:
            data = self._query(_LIST_ITEMS_PAGE_QUERY, {"id": list_node["id"], "after": after})
            conn = data["node"]["items"]
            items.extend(item["nameWithOwner"] for item in conn["nodes"] if item)
            page = conn["pageInfo"]
            after = page["endCursor"]
        return items

    def _repo_id(self, full_name: str) -> str | None:
        owner, _, name = full_name.partition("/")
        try:
            data = self._query(_REPO_ID_QUERY, {"owner": owner, "name": name})
        except GitHubListsError:
            return None
        repo = data.get("repository")
        return repo["id"] if repo else None

    def _create_list(self, name: str, description: str) -> str:
        data = self._query(_CREATE_LIST_MUTATION, {"name": name, "description": description or None})
        return data["createUserList"]["list"]["id"]

    def push_categories(self, categories: list[Category], on_progress=None) -> "PushResult":
        """Push local categories to GitHub Lists: creates any list that
        doesn't exist yet, then sets each repo's list membership.

        A repo's membership in lists we don't know about (i.e. not returned
        by fetch_lists()) is left untouched — we only ever add it to its
        target list and remove it from *other lists we manage* that it no
        longer belongs to, never from lists outside our knowledge.
        """
        existing_categories, list_id_by_name = self.fetch_lists()
        managed_list_ids = set(list_id_by_name.values())
        current_ids_by_repo: dict[str, set[str]] = {}
        for cat in existing_categories:
            list_id = list_id_by_name[cat.name.lower()]
            for repo in cat.repos:
                current_ids_by_repo.setdefault(repo, set()).add(list_id)

        result = PushResult()
        repo_id_cache: dict[str, str | None] = {}

        for cat in categories:
            key = cat.name.lower()
            list_id = list_id_by_name.get(key)
            if list_id is None:
                try:
                    list_id = self._create_list(cat.name, cat.description)
                    list_id_by_name[key] = list_id
                    managed_list_ids.add(list_id)
                    result.lists_created += 1
                except GitHubListsError as e:
                    result.errors.append(f"could not create list '{cat.name}': {e}")
                    continue

            for repo in cat.repos:
                if on_progress:
                    on_progress(cat.name, repo)
                current_ids = current_ids_by_repo.get(repo, set())
                desired_ids = (current_ids - managed_list_ids) | {list_id}
                if desired_ids == current_ids:
                    result.unchanged += 1
                    continue
                if repo not in repo_id_cache:
                    repo_id_cache[repo] = self._repo_id(repo)
                repo_id = repo_id_cache[repo]
                if repo_id is None:
                    result.errors.append(f"could not resolve repository id for '{repo}' (renamed/deleted/inaccessible?)")
                    continue
                try:
                    self._query(_UPDATE_ITEM_LISTS_MUTATION, {"itemId": repo_id, "listIds": sorted(desired_ids)})
                    result.repos_updated += 1
                except GitHubListsError as e:
                    result.errors.append(f"could not update lists for '{repo}': {e}")

        return result


class PushResult:
    def __init__(self) -> None:
        self.lists_created = 0
        self.repos_updated = 0
        self.unchanged = 0
        self.errors: list[str] = []
