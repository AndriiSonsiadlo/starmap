from typing import Annotated

import typer
from rich.console import Console

from . import __version__, storage
from .ai import suggest_categories
from .github import GitHubClient

app = typer.Typer(help="Organize your GitHub starred repos", no_args_is_help=True)
console = Console()

TokenOpt = Annotated[
    str,
    typer.Option("--token", "-t", envvar="GITHUB_TOKEN", help="GitHub personal access token"),
]


@app.command()
def version() -> None:
    """Show version."""
    console.print(f"starmap {__version__}")


@app.command()
def sync(token: TokenOpt) -> None:
    """Fetch starred repos from GitHub."""
    console.print("[bold]Fetching starred repos…[/bold]")
    try:
        client = GitHubClient(token)
        repos = client.fetch_starred()
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1)
    storage.save_repos(repos)
    console.print(f"[green]Synced {len(repos)} repos[/green]")


@app.command()
def suggest() -> None:
    """Ask AI to suggest categories for your starred repos."""
    repos = storage.load_repos()
    if not repos:
        console.print("[red]No repos found — run 'starmap sync' first[/red]")
        raise typer.Exit(1)
    console.print(f"[bold]Analyzing {len(repos)} repos…[/bold]")
    try:
        categories = suggest_categories(repos)
    except Exception as e:
        console.print(f"[red]AI error:[/red] {e}")
        raise typer.Exit(1)
    storage.save_categories(categories)
    console.print(f"[green]Suggested {len(categories)} categories — run 'starmap organize' to review[/green]")
