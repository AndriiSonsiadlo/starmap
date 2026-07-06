from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Label, ListItem, ListView, Static

from . import storage
from .models import Category, Repo


class CategoryItem(ListItem):
    def __init__(self, category: Category, approved: bool = False) -> None:
        super().__init__()
        self.category = category
        self.approved = approved

    def compose(self) -> ComposeResult:
        badge = " [green]✓[/green]" if self.approved else ""
        yield Label(f"{self.category.name} ({len(self.category.repos)}){badge}")


class RepoItem(ListItem):
    def __init__(self, repo_name: str, repo: Repo | None = None) -> None:
        super().__init__()
        self.repo_name = repo_name
        self.repo = repo

    def compose(self) -> ComposeResult:
        lang = f" [{self.repo.language}]" if (self.repo and self.repo.language) else ""
        yield Label(f"{self.repo_name}{lang}")


class StarmapApp(App[list[Category]]):
    TITLE = "starmap — organize your stars"

    CSS = """
    Screen { layout: horizontal; }
    #left { width: 28%; border: solid $primary; padding: 0 1; }
    #middle { width: 40%; border: solid $secondary; padding: 0 1; }
    #right { width: 32%; border: solid $accent; padding: 1; }
    .panel-title { text-style: bold; color: $text-disabled; margin-bottom: 1; }
    """

    BINDINGS = [
        Binding("a", "approve", "Approve", show=True),
        Binding("u", "unapprove", "Unapprove", show=True),
        Binding("s", "save", "Save & exit", show=True),
        Binding("q", "quit", "Quit", show=True),
    ]

    def __init__(self, categories: list[Category], all_repos: dict[str, Repo]) -> None:
        super().__init__()
        self.categories = categories
        self.all_repos = all_repos
        self.approved: set[str] = set()
        self._selected_category: Category | None = None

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
                yield Label("Details", classes="panel-title")
                yield Static("Select a repo", id="detail")
        yield Footer()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, CategoryItem):
            self._selected_category = event.item.category
            self._refresh_repo_list(event.item.category)
        elif isinstance(event.item, RepoItem):
            self._show_detail(event.item.repo)

    def _refresh_repo_list(self, cat: Category) -> None:
        repo_list = self.query_one("#repo-list", ListView)
        repo_list.clear()
        for name in cat.repos:
            repo_list.append(RepoItem(name, self.all_repos.get(name)))

    def _show_detail(self, repo: Repo | None) -> None:
        detail = self.query_one("#detail", Static)
        if not repo:
            detail.update("No details available")
            return
        detail.update(
            f"[bold]{repo.full_name}[/bold]\n\n"
            f"{repo.description or 'No description'}\n\n"
            f"Language : {repo.language or 'N/A'}\n"
            f"Stars    : {repo.stars:,}\n"
            f"Topics   : {', '.join(repo.topics) or 'none'}\n"
            f"URL      : {repo.url}"
        )

    def action_approve(self) -> None:
        if self._selected_category:
            self.approved.add(self._selected_category.name)
            self._rebuild_cat_list()
            self.notify(f"Approved: {self._selected_category.name}")

    def action_unapprove(self) -> None:
        if self._selected_category:
            self.approved.discard(self._selected_category.name)
            self._rebuild_cat_list()
            self.notify(f"Unapproved: {self._selected_category.name}", severity="warning")

    def _rebuild_cat_list(self) -> None:
        cat_list = self.query_one("#cat-list", ListView)
        cat_list.clear()
        for c in self.categories:
            cat_list.append(CategoryItem(c, approved=c.name in self.approved))

    def action_save(self) -> None:
        approved = [c for c in self.categories if c.name in self.approved]
        storage.save_categories(approved)
        self.notify(f"Saved {len(approved)} categories", severity="information")
        self.exit(approved)

    def action_quit(self) -> None:
        self.exit(result=[])
