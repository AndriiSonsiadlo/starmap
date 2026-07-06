from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table

from . import __version__, storage
from .ai import Provider, suggest_categories
from .github import GitHubClient

app = typer.Typer(
    help="Organize your GitHub starred repos with AI-assisted categorization.",
    no_args_is_help=True,
    
)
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
    """Fetch starred repos from GitHub and save locally."""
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
def suggest(
    provider: Annotated[Provider, typer.Option("--provider", "-p", help="AI provider")] = Provider.anthropic,
    model: Annotated[Optional[str], typer.Option("--model", "-m", help="Override model name")] = None,
) -> None:
    """Ask AI to suggest categories. Run after sync.

    Providers:
      anthropic  needs ANTHROPIC_API_KEY  (default: claude-sonnet-4-6)
      groq       needs GROQ_API_KEY       (default: llama-3.3-70b-versatile)
      ollama     needs ollama running     (default: llama3.2)
    """
    repos = storage.load_repos()
    if not repos:
        console.print("[red]No repos found — run 'starmap sync' first[/red]")
        raise typer.Exit(1)
    from .ai import _CHUNK_SIZES
    batch = _CHUNK_SIZES[provider.value]
    n_batches = (len(repos) + batch - 1) // batch
    console.print(f"[bold]Analyzing {len(repos)} repos with {provider.value}[/bold] ({n_batches} batch{'es' if n_batches > 1 else ''}…)")
    try:
        categories = suggest_categories(repos, provider=provider, model=model)
    except Exception as e:
        console.print(f"[red]AI error:[/red] {e}")
        raise typer.Exit(1)
    storage.save_categories(categories)
    console.print(f"[green]Suggested {len(categories)} categories — run 'starmap organize' to review[/green]")

@app.command(name="list")
def list_repos(
    category: Annotated[Optional[str], typer.Argument(help="Filter by category name")] = None,
    uncategorized: Annotated[bool, typer.Option("--uncategorized", "-u", help="Show repos with no category")] = False,
) -> None:
    """List repos by category, sorted by star count."""
    categories = storage.load_categories()
    repos_map = storage.repo_map()

    if uncategorized:
        categorized = {r for c in categories for r in c.repos}
        unc = [r for r in repos_map.values() if r.full_name not in categorized]
        _print_table("Uncategorized", unc)
        return

    if not categories:
        console.print("[yellow]No categories yet — run 'starmap suggest' then 'starmap organize'[/yellow]")
        raise typer.Exit()

    for cat in categories:
        if category and cat.name.lower() != category.lower().strip():
            continue
        repos = [repos_map[n] for n in cat.repos if n in repos_map]
        _print_table(f"{cat.name}  —  {cat.description}", repos)

@app.command()
def export(
    output: Annotated[Path, typer.Option("--output", "-o", help="Output file path")] = Path("stars.md"),
) -> None:
    """Export categorized repos to Markdown."""
    categories = storage.load_categories()
    repos_map = storage.repo_map()
    if not categories:
        console.print("[red]No categories to export[/red]")
        raise typer.Exit(1)
    lines = ["# Starred Repos\n"]
    for cat in sorted(categories, key=lambda c: c.name.lower()):
        lines.append(f"## {cat.name}\n")
        lines.append(f"_{cat.description}_\n")
        for name in cat.repos:
            repo = repos_map.get(name)
            if repo:
                desc = f" — {repo.description}" if repo.description else ""
                lines.append(f"- [{repo.full_name}]({repo.url}){desc}")
        lines.append("")
    output.write_text("\n".join(lines))
    console.print(f"[green]Exported to {output}[/green]")


def _print_table(title: str, repos: list) -> None:
    if not repos:
        return
    table = Table(title=title, show_header=True, header_style="bold")
    table.add_column("Repo", style="cyan", no_wrap=True)
    table.add_column("Language", style="green")
    table.add_column("Stars", justify="right")
    table.add_column("Description")
    for repo in sorted(repos, key=lambda r: r.stars, reverse=True):
        table.add_row(
            repo.full_name,
            repo.language or "",
            f"{repo.stars:,}",
            (repo.description or "")[:60],
        )
    console.print(table)
    console.print()

@app.command()
def organize() -> None:
    """Interactively review and approve AI-suggested categories."""
    from .tui import StarmapApp
    categories = storage.load_categories()
    if not categories:
        console.print("[red]No categories — run 'starmap suggest' first[/red]")
        raise typer.Exit(1)
    tui = StarmapApp(categories=categories, all_repos=storage.repo_map())
    tui.run()
