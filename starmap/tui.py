from textual.app import App, ComposeResult
from textual.widgets import Header, Footer, Label, Static
from textual.containers import Horizontal, Vertical

from .models import Category, Repo


class StarmapApp(App[list[Category]]):
    TITLE = "starmap — organize your stars"

    CSS = """
    Screen { layout: horizontal; }
    #left { width: 30%; border: solid $primary; padding: 0 1; }
    #middle { width: 40%; border: solid $secondary; padding: 0 1; }
    #right { width: 30%; border: solid $accent; padding: 1; }
    """

    def __init__(self, categories: list[Category], all_repos: dict[str, Repo]) -> None:
        super().__init__()
        self.categories = categories
        self.all_repos = all_repos

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="left"):
                yield Label("Categories")
            with Vertical(id="middle"):
                yield Label("Repos")
            with Vertical(id="right"):
                yield Static("Select a category", id="detail")
        yield Footer()
