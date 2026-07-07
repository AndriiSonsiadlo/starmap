from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Input, Label, ListItem, ListView, Static

from . import storage
from .models import Category, Repo


class CategoryItem(ListItem):
    def __init__(self, category: Category, approved: bool = False, pending: bool = False) -> None:
        super().__init__()
        self.category = category
        self.approved = approved
        self.pending = pending

    def compose(self) -> ComposeResult:
        if self.approved:
            badge = " [green]✓[/green]"
        elif self.pending:
            badge = " [yellow]NEW — needs approval[/yellow]"
        else:
            badge = ""
        yield Label(f"{self.category.name} ({len(self.category.repos)}){badge}")


class RepoItem(ListItem):
    def __init__(self, repo_name: str, repo: Repo | None = None) -> None:
        super().__init__()
        self.repo_name = repo_name
        self.repo = repo

    def compose(self) -> ComposeResult:
        lang = f" [{self.repo.language}]" if (self.repo and self.repo.language) else ""
        yield Label(f"{self.repo_name}{lang}")


class TextPromptScreen(ModalScreen[str]):
    """A minimal modal that collects a single line of text."""

    CSS = """
    TextPromptScreen { align: center middle; }
    #dialog { width: 60%; height: auto; border: thick $accent; padding: 1 2; background: $surface; }
    """

    def __init__(self, title: str, initial: str = "") -> None:
        super().__init__()
        self._title = title
        self._initial = initial

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(self._title)
            yield Input(value=self._initial, id="prompt-input")

    def on_mount(self) -> None:
        self.query_one("#prompt-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())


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
        Binding("r", "rename", "Rename/merge category", show=True),
        Binding("m", "move", "Move repo", show=True),
        Binding("s", "save", "Save & exit", show=True),
        Binding("q", "quit", "Quit", show=True),
    ]

    def __init__(
        self,
        existing: list[Category],
        suggested: list[Category],
        all_repos: dict[str, Repo],
    ) -> None:
        super().__init__()
        self.all_repos = all_repos
        self.categories: list[Category] = []
        self.approved: set[str] = set()
        # Categories that exist only because the AI suggested them (not
        # already approved) — these require an explicit "approve" before
        # they'll be saved, satisfying a review-before-merge workflow.
        self.pending: set[str] = set()
        self._selected_category: Category | None = None
        self._selected_repo: str | None = None
        self._load(existing, suggested)

    def _load(self, existing: list[Category], suggested: list[Category]) -> None:
        by_key: dict[str, Category] = {}
        for cat in existing:
            by_key[cat.name.lower()] = cat
            self.approved.add(cat.name)
        for cat in suggested:
            key = cat.name.lower()
            if key in by_key:
                # The AI reused an existing category name — merge repos in
                # directly rather than treating it as a new pending category.
                target = by_key[key]
                seen = set(target.repos)
                target.repos.extend(r for r in cat.repos if r not in seen)
            else:
                by_key[key] = cat
                self.pending.add(cat.name)
        self.categories = list(by_key.values())

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="left"):
                yield Label("Categories", classes="panel-title")
                yield ListView(id="cat-list")
            with Vertical(id="middle"):
                yield Label("Repos", classes="panel-title")
                yield ListView(id="repo-list")
            with Vertical(id="right"):
                yield Label("Details", classes="panel-title")
                yield Static("Select a repo", id="detail")
        yield Footer()

    def on_mount(self) -> None:
        self._rebuild_cat_list()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, CategoryItem):
            self._selected_category = event.item.category
            self._selected_repo = None
            self._refresh_repo_list(event.item.category)
        elif isinstance(event.item, RepoItem):
            self._selected_repo = event.item.repo_name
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
            self.pending.discard(self._selected_category.name)
            self._rebuild_cat_list()
            self.notify(f"Approved: {self._selected_category.name}")

    def action_unapprove(self) -> None:
        if self._selected_category:
            self.approved.discard(self._selected_category.name)
            self._rebuild_cat_list()
            self.notify(f"Unapproved: {self._selected_category.name}", severity="warning")

    def action_rename(self) -> None:
        if not self._selected_category:
            self.notify("Select a category first", severity="warning")
            return
        cat = self._selected_category

        def _apply(new_name: str) -> None:
            new_name = new_name.strip()
            if not new_name or new_name == cat.name:
                return
            target = next(
                (c for c in self.categories if c is not cat and c.name.lower() == new_name.lower()),
                None,
            )
            if target is not None:
                # Renaming to an existing category's name merges the two.
                seen = set(target.repos)
                target.repos.extend(r for r in cat.repos if r not in seen)
                self.categories.remove(cat)
                if cat.name in self.approved:
                    self.approved.add(target.name)
                self.approved.discard(cat.name)
                self.pending.discard(cat.name)
                self._selected_category = target
                self.notify(f"Merged '{cat.name}' into '{target.name}'")
            else:
                was_approved = cat.name in self.approved
                self.approved.discard(cat.name)
                self.pending.discard(cat.name)
                cat.name = new_name
                if was_approved:
                    self.approved.add(new_name)
                else:
                    self.pending.add(new_name)
                self.notify(f"Renamed to '{new_name}'")
            self._rebuild_cat_list()

        self.push_screen(TextPromptScreen("Rename category to (matching an existing name merges them):", cat.name), _apply)

    def action_move(self) -> None:
        if not self._selected_category or not self._selected_repo:
            self.notify("Select a repo first", severity="warning")
            return
        source = self._selected_category
        repo_name = self._selected_repo

        def _apply(target_name: str) -> None:
            target_name = target_name.strip()
            if not target_name or target_name == source.name:
                return
            if repo_name not in source.repos:
                return
            target = next((c for c in self.categories if c.name.lower() == target_name.lower()), None)
            if target is None:
                target = Category(name=target_name, description="Manually created category", repos=[])
                self.categories.append(target)
                self.approved.add(target_name)
            source.repos.remove(repo_name)
            if repo_name not in target.repos:
                target.repos.append(repo_name)
            self._selected_repo = None
            self._rebuild_cat_list()
            self._refresh_repo_list(source)
            self.notify(f"Moved {repo_name} → {target.name}")

        self.push_screen(TextPromptScreen(f"Move {repo_name} to category:"), _apply)

    def _rebuild_cat_list(self) -> None:
        cat_list = self.query_one("#cat-list", ListView)
        cat_list.clear()
        for c in self.categories:
            cat_list.append(CategoryItem(c, approved=c.name in self.approved, pending=c.name in self.pending))

    def action_save(self) -> None:
        approved = [c for c in self.categories if c.name in self.approved]
        storage.save_categories(approved)
        self.notify(f"Saved {len(approved)} categories", severity="information")
        self.exit(approved)

    def action_quit(self) -> None:
        self.exit(result=[])
