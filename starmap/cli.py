from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.markup import escape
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
        console.print(f"[red]Error:[/red] {escape(str(e))}")
        raise typer.Exit(1)
    storage.save_repos(repos)
    console.print(f"[green]Synced {len(repos)} repos[/green]")

@app.command()
def suggest(
    provider: Annotated[Provider, typer.Option("--provider", "-p", help="AI provider")] = Provider.anthropic,
    model: Annotated[Optional[str], typer.Option("--model", "-m", help="Override model name")] = None,
    chunk_size: Annotated[
        Optional[int],
        typer.Option("--chunk-size", "-c", help="Repos per AI request (lower this if responses get truncated)"),
    ] = None,
) -> None:
    """Ask AI to suggest categories. Run after sync.

    Providers:
      anthropic  needs ANTHROPIC_API_KEY  (default: claude-sonnet-4-6)
      openai     needs OPENAI_API_KEY     (default: gpt-4o-mini)
      groq       needs GROQ_API_KEY       (default: llama-3.3-70b-versatile, free tier)
      gemini     needs GEMINI_API_KEY     (default: gemini-2.5-flash, free tier)
      ollama     needs ollama running     (default: llama3.2, fully local/free)
    """
    repos = storage.load_repos()
    if not repos:
        console.print("[red]No repos found — run 'starmap sync' first[/red]")
        raise typer.Exit(1)
    existing = storage.load_categories()
    from .ai import _CHUNK_SIZES
    batch = chunk_size or _CHUNK_SIZES[provider.value]
    n_batches = (len(repos) + batch - 1) // batch
    console.print(f"[bold]Analyzing {len(repos)} repos with {provider.value}[/bold] ({n_batches} batch{'es' if n_batches > 1 else ''}…)")
    try:
        categories = suggest_categories(repos, existing=existing, provider=provider, model=model, chunk_size=chunk_size)
    except Exception as e:
        console.print(f"[red]AI error:[/red] {escape(str(e))}")
        raise typer.Exit(1)
    # Never overwrite an already-approved organization directly — suggestions
    # are staged separately until reviewed in `starmap organize`.
    storage.save_suggested_categories(categories)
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
    """Interactively review AI suggestions: approve, reject, rename, merge or
    move repos between categories. Nothing is written to categories.yaml
    until you save."""
    from .tui import StarmapApp
    existing = storage.load_categories()
    suggested = storage.load_suggested_categories()
    if not existing and not suggested:
        console.print("[red]No categories — run 'starmap suggest' first[/red]")
        raise typer.Exit(1)
    tui = StarmapApp(existing=existing, suggested=suggested, all_repos=storage.repo_map())
    tui.run()

@app.command(name="fetch-lists")
def fetch_lists(token: TokenOpt) -> None:
    """Fetch your real GitHub Lists (github.com/stars) and use them as the
    approved categories, so 'suggest'/'organize' build on what you already
    organized there instead of a separate local structure.

    Uses GitHub's GraphQL API (Lists have no REST API). The token needs the
    broader classic-PAT 'user' scope, not just the read-only scope 'sync'
    needs. Overwrites categories.yaml (a .bak backup is kept).
    """
    from .github_lists import GitHubListsClient
    console.print("[bold]Fetching GitHub Lists…[/bold]")
    try:
        client = GitHubListsClient(token)
        categories, _ = client.fetch_lists()
    except Exception as e:
        console.print(f"[red]Error:[/red] {escape(str(e))}")
        raise typer.Exit(1)
    if not categories:
        console.print(
            "[yellow]No GitHub Lists found. Create one at https://github.com/stars, or run "
            "'starmap suggest' to build categories locally instead.[/yellow]"
        )
        raise typer.Exit()
    storage.save_categories(categories)
    console.print(f"[green]Fetched {len(categories)} GitHub Lists as approved categories[/green]")

@app.command(name="push-lists")
def push_lists(
    token: Annotated[
        Optional[str],
        typer.Option("--token", "-t", envvar="GITHUB_TOKEN", help="GitHub token (needs 'user' scope, only required with --experimental)"),
    ] = None,
    experimental: Annotated[
        bool,
        typer.Option("--experimental", help="Actually create/update GitHub Lists via GraphQL instead of writing a manual checklist"),
    ] = False,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="Checklist file path (used unless --experimental)"),
    ] = Path("stars-lists-checklist.md"),
) -> None:
    """Push your approved categories to GitHub Lists (github.com/stars).

    By default this makes no changes to your GitHub account: it writes a
    checklist you apply once by hand at https://github.com/stars. Pass
    --experimental to actually create/update lists via GitHub's GraphQL API
    (needs GITHUB_TOKEN with the 'user' scope) — this directly mutates your
    real GitHub account, so review the checklist first if you're unsure.
    """
    categories = storage.load_categories()
    if not categories:
        console.print("[red]No approved categories — run 'starmap organize' first[/red]")
        raise typer.Exit(1)

    if not experimental:
        lines = [
            "# GitHub Lists checklist\n",
            "For each category below, create a matching list at https://github.com/stars "
            "(if it doesn't already exist) and add the listed repos to it.\n",
        ]
        for cat in sorted(categories, key=lambda c: c.name.lower()):
            lines.append(f"## {cat.name}\n")
            if cat.description:
                lines.append(f"_{cat.description}_\n")
            for repo in cat.repos:
                lines.append(f"- [ ] {repo}")
            lines.append("")
        output.write_text("\n".join(lines))
        console.print(f"[green]Wrote checklist to {output}[/green] — apply it at https://github.com/stars")
        console.print("[dim]Run with --experimental to push automatically via GitHub's GraphQL API instead.[/dim]")
        return

    if not token:
        console.print("[red]--experimental requires --token or GITHUB_TOKEN (with the 'user' scope)[/red]")
        raise typer.Exit(1)

    console.print("[yellow]--experimental will modify your real GitHub Lists via GraphQL. Continuing…[/yellow]")
    from .github_lists import GitHubListsClient
    try:
        client = GitHubListsClient(token)
        result = client.push_categories(
            categories,
            on_progress=lambda cat, repo: console.print(f"  {escape(cat)} ← {escape(repo)}"),
        )
    except Exception as e:
        console.print(f"[red]Error:[/red] {escape(str(e))}")
        raise typer.Exit(1)

    console.print(
        f"[green]Done[/green] — lists created: {result.lists_created}, "
        f"repos updated: {result.repos_updated}, unchanged: {result.unchanged}"
    )
    if result.errors:
        console.print(f"[red]{len(result.errors)} error(s):[/red]")
        for err in result.errors:
            console.print(f"  - {escape(err)}")
