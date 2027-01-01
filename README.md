<!-- mcp-name: io.github.HirthikBalaji/masstamilan-mcp -->

# MassTamilan MCP Server

[![CI](https://github.com/HirthikBalaji/masstamilan-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/HirthikBalaji/masstamilan-mcp/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/masstamilan-mcp.svg)](https://pypi.org/project/masstamilan-mcp/)
[![Glama MCP Server](https://glama.ai/mcp/servers/HirthikBalaji/masstamilan-mcp/badges/score.svg)](https://glama.ai/mcp/servers/HirthikBalaji/masstamilan-mcp)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-Model%20Context%20Protocol-purple.svg)](https://modelcontextprotocol.io/)

An async [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server for searching, browsing, and downloading Tamil movie songs and albums from [masstamilan.dev](https://www.masstamilan.dev/).

## Features

- **Search**: Search movies/albums, songs, music directors, actors, and lyricists (supports both full filtered search and fast `/search/ac` JSON autocomplete).
- **Browse**: Explore `/latest-updates`, curated playlists (Top 100, artist Top 50s), and paginated artist/director/year listings.
- **Inspect**: Retrieve album metadata, tracklists, durations, download counts, and available bitrates (`320kbps` / `128kbps` / album `ZIP`).
- **Reliable Downloads**:
  - Resolves fresh signed `/d/...` download tokens right before streaming.
  - Streams into temporary `.part` files with atomic rename on completion.
  - Automatic bitrate fallback (`320kbps` -> `128kbps`) and `overwrite=False` protection.
  - Fuzzy track matching when selecting a song from an album by `track_name`.
  - Host allowlist (`masstamilan.dev` / `www.masstamilan.dev`) and filename/path sanitization.

## Requirements

- Python 3.12+
- [`uv`](https://docs.astral.sh/uv/)

## Try It Online (Glama)

You can inspect this server on [Glama](https://glama.ai/mcp/servers/HirthikBalaji/masstamilan-mcp) before installing it:

- Browse the server's tools, schemas, and quality score on the [Glama MCP Server listing](https://glama.ai/mcp/servers/HirthikBalaji/masstamilan-mcp).
- Test the server online using [MCP Inspector](https://glama.ai/mcp/inspector).

<a href="https://glama.ai/mcp/servers/HirthikBalaji/masstamilan-mcp">
  <img width="380" height="200" src="https://glama.ai/mcp/servers/HirthikBalaji/masstamilan-mcp/badge" alt="masstamilan-mcp MCP server" />
</a>

[![MassTamilan MCP server](https://mcprush.com/badge/masstamilan-mcp/card.svg)](https://mcprush.com/to/masstamilan-mcp?ref=badge)

## Installation

Install globally as a CLI tool with [`uv`](https://docs.astral.sh/uv/):

```bash
uv tool install masstamilan-mcp
```

Or run directly without installing:

```bash
uvx masstamilan-mcp
```

For local development from source:

```bash
git clone https://github.com/HirthikBalaji/masstamilan-mcp.git
cd masstamilan-mcp
uv sync --all-groups
```

## Usage

Run the MCP server over `stdio` (default):

```bash
uv run masstamilan-mcp
```

### CLI Options & Environment Variables

| Option | Env Variable | Default | Description |
| --- | --- | --- | --- |
| `--transport` | `MASSTAMILAN_TRANSPORT` | `stdio` | Transport: `stdio`, `sse`, or `streamable-http` |
| `--download-dir` | `MASSTAMILAN_DOWNLOAD_DIR` | `./downloads` | Default directory for saved MP3/ZIP files |
| `--log-level` | `MASSTAMILAN_LOG_LEVEL` | `WARNING` | Stderr logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `--version` | — | — | Print server version and exit |

## MCP Client Configuration

### Using `uvx` (recommended)

```json
{
  "mcpServers": {
    "masstamilan": {
      "command": "uvx",
      "args": ["masstamilan-mcp"],
      "env": {
        "MASSTAMILAN_DOWNLOAD_DIR": "/path/to/your/Music"
      }
    }
  }
}
```

### Using a local clone with `uv`

```json
{
  "mcpServers": {
    "masstamilan": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/masstamilan-mcp",
        "run",
        "masstamilan-mcp"
      ],
      "env": {
        "MASSTAMILAN_DOWNLOAD_DIR": "/path/to/masstamilan-mcp/downloads"
      }
    }
  }
}
```

## Exposed Tools

| Tool | Read-Only | Description |
| --- | --- | --- |
| `search_songs` | Yes | Search by keyword across `all`, `movie`, `track`, `music`, `artist`, or `lyricist` (`quick=True` for autocomplete) |
| `get_latest_albums` | Yes | List newest releases from `/latest-updates` |
| `browse_artist_or_category` | Yes | Paginate through `/music/...`, `/artist/...`, `/lyricist/...`, or `/browse-by-year/...` |
| `get_playlists` | Yes | List curated playlists |
| `get_playlist_tracks` | Yes | Get ordered tracks inside a playlist |
| `get_album_details` | Yes | Get album metadata, ZIP options, and track list |
| `get_song_details` | Yes | Get song metadata, parent album link, and available bitrates |
| `download_song` | No | Download a single MP3 from a song URL or album URL + `track_number` / `track_name` |
| `download_album` | No | Download an entire album as a ZIP archive or individual MP3 tracks |

## Development

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) for guidelines.

## Disclaimer

- **Non-Affiliation**: This project is an independent, community-built MCP server and is not affiliated with, endorsed by, or officially connected to `masstamilan.dev`.
- **Personal & Educational Use**: Intended solely for personal, archival, or educational automation of publicly accessible web pages. This project does not host, mirror, or redistribute any audio files.
- **Copyright & Terms**: Users are solely responsible for complying with applicable copyright laws, licensing rules, and the terms of service of any website accessed using this tool.
- **Anti-Bot Respect**: The client does not attempt to bypass Cloudflare or anti-bot protections and raises a clear error if a request is challenged.

## License

[MIT](LICENSE)
