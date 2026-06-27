from textual.app import App, ComposeResult
from textual.widgets import Header, Footer, Label, ListItem, ListView, Static
from textual.containers import Horizontal, Vertical

from .models import Category, Repo


class CategoryItem(ListItem):
    def __init__(self, category: Category) -> None:
        super().__init__()
        self.category = category

    def compose(self) -> ComposeResult:
        yield Label(f"{self.category.name} ({len(self.category.repos)})")


class RepoItem(ListItem):
    def __init__(self, repo_name: str, repo: Repo | None = None) -> None:
        super().__init__()
        self.repo_name = repo_name
        self.repo = repo

    def compose(self) -> ComposeResult:
        yield Label(self.repo_name)


class StarmapApp(App[list[Category]]):
    TITLE = "starmap — organize your stars"

    CSS = """
    Screen { layout: horizontal; }
    #left { width: 30%; border: solid $primary; padding: 0 1; }
    #middle { width: 40%; border: solid $secondary; padding: 0 1; }
    #right { width: 30%; border: solid $accent; padding: 1; }
    .panel-title { text-style: bold; margin-bottom: 1; }
    """

    def __init__(self, categories: list[Category], all_repos: dict[str, Repo]) -> None:
        super().__init__()
        self.categories = categories
        self.all_repos = all_repos

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="left"):
                yield Label("Categories", classes="panel-title")
                yield ListView(*[CategoryItem(c) for c in self.categories], id="cat-list")
            with Vertical(id="middle"):
                yield Label("Repos", classes="panel-title")
                yield ListView(id="repo-list")
            with Vertical(id="right"):
                yield Static("Select a category", id="detail")
        yield Footer()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, CategoryItem):
            repo_list = self.query_one("#repo-list", ListView)
            repo_list.clear()
            for name in event.item.category.repos:
                repo_list.append(RepoItem(name, self.all_repos.get(name)))
