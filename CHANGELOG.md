# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.1] - 2026-12-30

### Added
- Official MCP Registry manifest (`server.json`) and PyPI README ownership marker (`mcp-name`).
- Expanded `Disclaimer` section in `README.md`.
- Automated Official MCP Registry publishing via GitHub Actions OIDC (`mcp-publisher`) in `.github/workflows/release.yml`.

## [0.1.0] - 2026-12-30

### Added
- Initial release of `masstamilan-mcp` built on the official Python MCP SDK (`MCPServer`).
- Tools for search (`search_songs`), latest releases (`get_latest_albums`), category/artist browsing (`browse_artist_or_category`), curated playlists (`get_playlists`, `get_playlist_tracks`), metadata inspection (`get_album_details`, `get_song_details`), and downloads (`download_song`, `download_album`).
- Atomic `.part` downloads, overwrite protection, bitrate fallback (`320kbps` -> `128kbps`), `masstamilan.dev` host validation, and transient HTTP retry support.
- CLI flags (`--transport`, `--download-dir`, `--log-level`, `--version`), unit/MCP client tests, `ruff`, `mypy --strict`, and GitHub Actions CI.
