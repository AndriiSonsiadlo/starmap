import typer
from rich.console import Console

from . import storage
from .github import GitHubClient

app = typer.Typer(help="Organize your GitHub starred repos", no_args_is_help=True)
console = Console()


@app.command()
def sync(
    token: str = typer.Option(..., "--token", "-t", envvar="GITHUB_TOKEN", help="GitHub personal access token"),
) -> None:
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
