# starmap

Organize your GitHub starred repos with AI-assisted categorization.

## Install

```bash
pip install starmap
```

Or from source:

```bash
git clone https://github.com/yourusername/starmap
cd starmap
pip install -e .
```

## Usage

```bash
# Fetch your starred repos (requires GitHub token)
starmap sync --token ghp_yourtoken
# or set env var:
export GITHUB_TOKEN=ghp_yourtoken
starmap sync

# Let AI suggest categories
starmap suggest

# Interactively review and approve categories
starmap organize

# List repos by category
starmap list
starmap list "Machine Learning"

# Export to markdown
starmap export

# Show uncategorized repos
starmap list --uncategorized
```

## Config

starmap stores data in `~/.starmap/`:
- `repos.yaml` — synced starred repos
- `categories.yaml` — approved categories

Set `GITHUB_TOKEN` env var to avoid passing `--token` each time.
Set `ANTHROPIC_API_KEY` for AI categorization.

## License

MIT — see [LICENSE](LICENSE)
