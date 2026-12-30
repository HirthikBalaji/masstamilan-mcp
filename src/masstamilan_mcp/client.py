"""Async HTTP client and HTML/JSON parsers for MassTamilan (masstamilan.dev)."""

from __future__ import annotations

import asyncio
import difflib
import logging
import math
import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from .models import (
    AlbumDetails,
    AlbumDownloadResult,
    AlbumSummary,
    DownloadOption,
    DownloadResult,
    ListingPage,
    PlaylistDetails,
    PlaylistSummary,
    PlaylistTrack,
    Quality,
    SearchItem,
    SearchResults,
    SearchType,
    SongDetails,
    TrackInfo,
)

BASE_URL = "https://www.masstamilan.dev"
ALLOWED_SITE_HOSTS = {"www.masstamilan.dev", "masstamilan.dev"}
TRANSIENT_STATUS_CODES = {502, 503, 504}

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": f"{BASE_URL}/",
}

INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class MassTamilanError(Exception):
    """Base error for MassTamilan client operations."""


class CloudflareChallengeError(MassTamilanError):
    """Raised when the site returns an anti-bot/Cloudflare challenge."""


class InvalidURLError(MassTamilanError):
    """Raised when a URL is outside masstamilan.dev or malformed."""


class NotFoundError(MassTamilanError):
    """Raised when the requested album, song, playlist, or option is not found."""


def normalize_site_url(url_or_path: str) -> str:
    """Validate and normalize a relative path or full URL on masstamilan.dev."""
    raw = url_or_path.strip()
    if not raw:
        raise InvalidURLError("URL or path cannot be empty.")

    if raw.startswith("/"):
        return f"{BASE_URL}{raw}"

    parsed = urlparse(raw)
    if not parsed.scheme:
        return f"{BASE_URL}/{raw.lstrip('/')}"

    if parsed.scheme not in {"http", "https"}:
        raise InvalidURLError(f"Unsupported URL scheme: {parsed.scheme}")

    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_SITE_HOSTS:
        raise InvalidURLError(
            f"Host '{host}' is not masstamilan.dev. Only masstamilan.dev URLs are supported."
        )

    # Upgrade http -> https and canonicalize host
    path_and_query = parsed.path or "/"
    if parsed.query:
        path_and_query += f"?{parsed.query}"
    return f"{BASE_URL}{path_and_query}"


def strip_ref_query(url_or_path: str) -> str:
    """Remove tracking ?ref=... query parameters from canonical page URLs."""
    parsed = urlparse(normalize_site_url(url_or_path))
    qs = parse_qs(parsed.query, keep_blank_values=False)
    qs.pop("ref", None)
    if not qs:
        return f"{BASE_URL}{parsed.path}"
    pairs = [f"{quote(k)}={quote(v)}" for k, vals in qs.items() for v in vals]
    return f"{BASE_URL}{parsed.path}?{'&'.join(pairs)}"


def sanitize_filename(name: str, fallback: str = "download") -> str:
    """Sanitize a filename safely across Windows and POSIX filesystems."""
    base = Path(unquote(name)).name
    cleaned = INVALID_FILENAME_CHARS.sub("_", base).strip(" .")
    return cleaned or fallback


def default_download_dir() -> Path:
    """Return the configured default download directory."""
    env_dir = os.environ.get("MASSTAMILAN_DOWNLOAD_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path.cwd() / "downloads").resolve()


def _clean_text(node: Tag | None) -> str:
    if node is None:
        return ""
    return " ".join(node.get_text(" ", strip=True).split())


def _abs_url(href: str | None) -> str | None:
    if not href:
        return None
    href = href.strip()
    if href.startswith("http://") or href.startswith("https://"):
        return href
    return urljoin(BASE_URL, href)


def _extract_bold_fields(container: Tag | None) -> dict[str, str]:
    """Extract '<b>Label:</b> value' pairs from an album card or fieldset."""
    fields: dict[str, str] = {}
    if container is None:
        return fields
    for bold in container.find_all("b"):
        label = _clean_text(bold).rstrip(":").strip().lower()
        if not label:
            continue
        parts: list[str] = []
        sib = bold.next_sibling
        while sib is not None:
            if isinstance(sib, Tag):
                if sib.name in {"b", "br", "legend"}:
                    break
                txt = _clean_text(sib)
                if txt:
                    parts.append(txt)
            else:
                txt = " ".join(str(sib).split())
                if txt:
                    parts.append(txt)
            sib = sib.next_sibling
        value = " ".join(parts).strip(" ,")
        value = re.sub(r"\s+,", ",", value)
        if value:
            fields[label] = value
    return fields


def _attr_str(tag: Tag, name: str) -> str | None:
    val = tag.get(name)
    return val if isinstance(val, str) else None


def _parse_album_card(card: Tag) -> AlbumSummary | None:
    link = card.find("a", href=True)
    if not link:
        return None
    href = _abs_url(_attr_str(link, "href"))
    if not href:
        return None

    h2 = link.find("h2")
    title = _clean_text(h2) or (_attr_str(link, "title") or "").strip()
    img = link.find("img", src=True)
    poster_url = _abs_url(_attr_str(img, "src")) if img else None
    fields = _extract_bold_fields(link.find("p"))

    return AlbumSummary(
        title=title,
        url=href,
        poster_url=poster_url,
        starring=fields.get("starring"),
        music=fields.get("music"),
        director=fields.get("director"),
        lyricists=fields.get("lyricists"),
    )


def _parse_dlink_option(anchor: Tag) -> DownloadOption | None:
    href = _attr_str(anchor, "href")
    if not href or "/d/" not in href:
        return None
    text = _clean_text(anchor)
    quality_match = re.search(r"(320kbps|128kbps)", text, re.I)
    if quality_match:
        quality = quality_match.group(1).lower()
    elif "320" in href:
        quality = "320kbps"
    elif "128" in href:
        quality = "128kbps"
    else:
        quality = text or "unknown"

    size_match = re.search(r"\(([^)]+)\)", text)
    size = size_match.group(1).replace("\xa0", " ").strip() if size_match else None
    return DownloadOption(quality=quality, size=size, download_path=href)


def _parse_track_row(row: Tag, fallback_num: int | None = None) -> TrackInfo | None:
    cells = row.find_all("td")
    if not cells:
        return None

    info_cell = cells[0]
    title_el = info_cell.find("h2")
    if not title_el:
        return None

    title_link = title_el.find("a", href=True)
    title = _clean_text(title_link or title_el)
    song_url = _abs_url(_attr_str(title_link, "href")) if title_link else None

    # Track number appears as first <span>1</span>. on album pages
    track_number = fallback_num
    first_span = info_cell.find("span", recursive=False)
    if first_span and first_span.get_text(strip=True).isdigit():
        track_number = int(first_span.get_text(strip=True))

    fields = _extract_bold_fields(info_cell)
    play_btn = row.find("button", attrs={"data-play": True})
    track_id = _attr_str(play_btn, "data-play") if play_btn else None

    options: list[DownloadOption] = []
    for anchor in row.find_all("a", class_="dlink", href=True):
        opt = _parse_dlink_option(anchor)
        if opt:
            options.append(opt)

    return TrackInfo(
        track_number=track_number,
        title=title,
        song_url=song_url,
        track_id=track_id,
        artists=fields.get("artists"),
        length=fields.get("length"),
        downloads=fields.get("downloads"),
        options=options,
    )


def _parse_pagination(soup: BeautifulSoup) -> tuple[str | None, int | None]:
    info_el = soup.select_one("span.pagy.info")
    info_text = _clean_text(info_el) if info_el else None
    total_pages: int | None = None

    if info_text:
        m = re.search(r"Displaying items\s+(\d+)-(\d+)\s+of\s+(\d+)", info_text)
        if m:
            start, end, total = int(m.group(1)), int(m.group(2)), int(m.group(3))
            per_page = max(1, end - start + 1)
            # If on last page, per_page might be smaller than page 1's 10 items,
            # so also check nav links below.
            if start == 1:
                total_pages = math.ceil(total / per_page)

    nav = soup.select_one("nav.pagy")
    if nav:
        page_nums: list[int] = []
        for a in nav.find_all("a"):
            txt = _clean_text(a)
            if txt.isdigit():
                page_nums.append(int(txt))
        if page_nums:
            max_nav = max(page_nums)
            total_pages = max(total_pages or 0, max_nav)

    return info_text, total_pages


def _check_response(resp: httpx.Response) -> None:
    if resp.headers.get("cf-mitigated") == "challenge":
        raise CloudflareChallengeError("Request was challenged by Cloudflare anti-bot protection.")
    if resp.status_code in {403, 503} and "Just a moment..." in resp.text[:500]:
        raise CloudflareChallengeError(
            f"HTTP {resp.status_code} Cloudflare anti-bot challenge returned for {resp.url}."
        )
    if resp.status_code == 404:
        raise NotFoundError(f"Page not found: {resp.url}")
    resp.raise_for_status()


def parse_album_html(html: str, url: str) -> AlbumDetails:
    """Parse an album/movie page HTML into AlbumDetails."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = _clean_text(h1) if h1 else ""
    title = re.sub(r"\s+Tamil Mp3 Songs Download$", "", title, flags=re.I).strip()

    header = soup.find("header")
    desc_el = header.find("p") if header else None
    description = _clean_text(desc_el) or None

    poster_img = soup.select_one("figure.ib img[src]")
    poster_url = _abs_url(_attr_str(poster_img, "src")) if poster_img else None

    fieldset = soup.select_one("div.ih fieldset")
    fields = _extract_bold_fields(fieldset)

    zip_options: list[DownloadOption] = []
    for anchor in soup.select("h2.za a.dlink[href]"):
        opt = _parse_dlink_option(anchor)
        if opt:
            zip_options.append(opt)

    tracks: list[TrackInfo] = []
    table = soup.find("table", id="tl")
    if table:
        for row in table.find_all("tr"):
            if row.find("th"):
                continue
            track = _parse_track_row(row, fallback_num=len(tracks) + 1)
            if track:
                tracks.append(track)

    return AlbumDetails(
        title=title or "Unknown Album",
        url=strip_ref_query(url),
        description=description,
        poster_url=poster_url,
        starring=fields.get("starring"),
        music=fields.get("music"),
        director=fields.get("director"),
        lyricists=fields.get("lyricists"),
        year=fields.get("year"),
        language=fields.get("language"),
        zip_options=zip_options,
        tracks=tracks,
    )


def parse_song_html(html: str, url: str) -> SongDetails:
    """Parse a single song page HTML into SongDetails."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    raw_title = _clean_text(h1) if h1 else ""

    header = soup.find("header")
    album_link = header.select_one("p a[href]") if header else None
    album_title = _clean_text(album_link) if album_link else None
    album_url = _abs_url(_attr_str(album_link, "href")) if album_link else None

    poster_img = soup.select_one("figure.ib img[src]")
    poster_url = _abs_url(_attr_str(poster_img, "src")) if poster_img else None

    fieldset = soup.select_one("div.ih fieldset")
    metadata = _extract_bold_fields(fieldset)

    table = soup.find("table", id="tl")
    main_track: TrackInfo | None = None
    if table:
        for row in table.find_all("tr"):
            if row.find("th"):
                continue
            main_track = _parse_track_row(row)
            if main_track:
                break

    zip_options: list[DownloadOption] = []
    for anchor in soup.select("h2.za a.dlink[href]"):
        opt = _parse_dlink_option(anchor)
        if opt:
            zip_options.append(opt)

    title = (
        main_track.title
        if main_track
        else re.sub(r"\s+Song Download.*$", "", raw_title, flags=re.I).strip()
    )

    return SongDetails(
        title=title or raw_title or "Unknown Song",
        url=strip_ref_query(url),
        album_title=album_title,
        album_url=album_url,
        poster_url=poster_url,
        metadata=metadata,
        track=main_track,
        album_zip_options=zip_options,
    )


def _parse_search_list_items(ul_el: Tag) -> list[SearchItem]:
    items: list[SearchItem] = []
    for li in ul_el.select("li"):
        anchor = li.find("a", href=True)
        if not anchor:
            continue
        href = _abs_url(_attr_str(anchor, "href"))
        if not href:
            continue
        lang_el = li.select_one("span.lgp")
        sub_el = li.select_one("span.srm")
        items.append(
            SearchItem(
                name=_clean_text(anchor),
                url=href,
                subtitle=_clean_text(sub_el) or None,
                language=_clean_text(lang_el) or "Tamil",
            )
        )
    return items


def parse_search_html(html: str, query: str, search_type: str, page: int) -> SearchResults:
    """Parse /search HTML results into SearchResults."""
    soup = BeautifulSoup(html, "html.parser")
    results = SearchResults(query=query, search_type=search_type, page=page)
    results.pagination_info, results.total_pages = _parse_pagination(soup)

    if not results.pagination_info:
        py_el = soup.select_one("div.break > p.p-y")
        if py_el:
            py_text = _clean_text(py_el)
            results.pagination_info = py_text
            m = re.search(r"Showing page\s+\d+/(\d+)", py_text, re.I)
            if m:
                results.total_pages = int(m.group(1))

    def _route_items(bucket: str, items: list[SearchItem]) -> None:
        if bucket == "track":
            results.songs.extend(items)
        elif bucket == "music":
            results.music_directors.extend(items)
        elif bucket == "artist":
            results.actors.extend(items)
        elif bucket == "lyricist":
            results.lyricists.extend(items)
        else:
            results.other_languages.extend(items)

    # Direct results when filtered by search_type != 'all' sit in div.break outside section.srg
    break_div = soup.select_one("div.break")
    if break_div and search_type != "all":
        for child in break_div.find_all(["div", "ul"], recursive=False):
            raw_classes = child.get("class")
            classes: list[str] = raw_classes if isinstance(raw_classes, list) else []
            if "gw" in classes:
                for card in child.select("div.a-i"):
                    summary = _parse_album_card(card)
                    if summary:
                        results.movies.append(summary)
            elif "srl" in classes:
                _route_items(search_type, _parse_search_list_items(child))

    for section in soup.select("section.srg"):
        heading = _clean_text(section.find(["h2", "h3"])).lower()
        is_other_lang = "other language" in heading
        cards = section.select("div.a-i")
        if cards:
            for card in cards:
                summary = _parse_album_card(card)
                if not summary:
                    continue
                if is_other_lang:
                    rbn = card.select_one("div.rbn")
                    lang = _clean_text(rbn).title() if rbn else "Other"
                    results.other_languages.append(
                        SearchItem(
                            name=summary.title,
                            url=summary.url,
                            subtitle=summary.music,
                            language=lang,
                        )
                    )
                else:
                    results.movies.append(summary)
            continue

        items: list[SearchItem] = []
        for ul in section.select("ul.srl"):
            items.extend(_parse_search_list_items(ul))

        if "song" in heading:
            results.songs.extend(items)
        elif "music" in heading:
            results.music_directors.extend(items)
        elif "actor" in heading:
            results.actors.extend(items)
        elif "lyricist" in heading:
            results.lyricists.extend(items)
        elif is_other_lang:
            results.other_languages.extend(items)

    return results


def parse_autocomplete_json(data: list[dict[str, Any]], query: str) -> SearchResults:
    """Parse /search/ac JSON autocomplete response into SearchResults."""
    results = SearchResults(query=query, search_type="autocomplete", page=1)
    for group in data:
        kind = group.get("t")
        for item in group.get("i", []):
            name = str(item.get("n", ""))
            sub = item.get("s")
            link = _abs_url(item.get("l")) or ""
            lang = str(item.get("g") or "Tamil")
            if kind == "movie":
                results.movies.append(AlbumSummary(title=name, url=link, music=sub))
            elif kind == "track":
                results.songs.append(SearchItem(name=name, url=link, subtitle=sub, language=lang))
            elif kind == "music":
                results.music_directors.append(
                    SearchItem(name=name, url=link, subtitle=sub, language=lang)
                )
            elif kind == "artist":
                results.actors.append(SearchItem(name=name, url=link, subtitle=sub, language=lang))
            elif kind == "lyricist":
                results.lyricists.append(
                    SearchItem(name=name, url=link, subtitle=sub, language=lang)
                )
    return results


def parse_listing_html(html: str, url: str, page: int) -> ListingPage:
    """Parse an album grid listing page (/latest-updates, /music/..., /browse-by-year/...)."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title_el = soup.find("title")
    title = _clean_text(h1) if h1 else (_clean_text(title_el) if title_el else None)
    info, total_pages = _parse_pagination(soup)
    albums: list[AlbumSummary] = []
    for card in soup.select("div.gw div.a-i"):
        summary = _parse_album_card(card)
        if summary:
            albums.append(summary)
    return ListingPage(
        title=title,
        url=strip_ref_query(url),
        page=page,
        pagination_info=info,
        total_pages=total_pages,
        albums=albums,
    )


def parse_playlists_html(html: str) -> list[PlaylistSummary]:
    """Parse /playlists HTML into a list of PlaylistSummary."""
    soup = BeautifulSoup(html, "html.parser")
    playlists: list[PlaylistSummary] = []
    for box in soup.select("a.pl-box[href]"):
        name_el = box.select_one(".pl-name")
        desc_el = box.select_one(".pl-desc")
        meta_el = box.select_one(".pl-meta")
        img = box.find("img", src=True)
        url = _abs_url(_attr_str(box, "href"))
        if not url:
            continue
        playlists.append(
            PlaylistSummary(
                name=_clean_text(name_el) or (_attr_str(box, "title") or "").strip(),
                url=url,
                description=_clean_text(desc_el) or None,
                meta=_clean_text(meta_el) or None,
                poster_url=_abs_url(_attr_str(img, "src")) if img else None,
            )
        )
    return playlists


def parse_playlist_detail_html(html: str, url: str) -> PlaylistDetails:
    """Parse /playlists/<slug> HTML into PlaylistDetails."""
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    about = soup.select_one(".pl-about")
    desc = None
    meta = None
    if about:
        for p in about.find_all("p"):
            if "pl-meta" in (p.get("class") or []):
                meta = _clean_text(p)
            elif desc is None:
                desc = _clean_text(p)
    img = soup.select_one("picture.pl-cover img[src]")

    tracks: list[PlaylistTrack] = []
    for idx, li in enumerate(soup.select("ol.pl-queue > li"), start=1):
        name_el = li.select_one(".pl-name")
        sub_el = li.select_one(".pl-sub")
        album_a = sub_el.find("a", href=True) if sub_el else None
        album_title = _clean_text(album_a) if album_a else None
        album_url = _abs_url(_attr_str(album_a, "href")) if album_a else None

        artists = None
        if sub_el:
            sub_text = _clean_text(sub_el)
            if "·" in sub_text:
                artists = sub_text.split("·", 1)[1].strip()
            elif album_title and sub_text.startswith(album_title):
                artists = sub_text[len(album_title) :].strip(" ·-") or None

        btn = li.find("button", attrs={"data-play": True})
        tracks.append(
            PlaylistTrack(
                position=idx,
                title=_clean_text(name_el),
                album_title=album_title,
                album_url=album_url,
                artists=artists,
                track_id=_attr_str(btn, "data-play") if btn else None,
            )
        )

    return PlaylistDetails(
        name=_clean_text(h1) if h1 else "Playlist",
        url=strip_ref_query(url),
        description=desc,
        meta=meta,
        poster_url=_abs_url(_attr_str(img, "src")) if img else None,
        tracks=tracks,
    )


def _select_option(options: list[DownloadOption], preferred: Quality) -> DownloadOption:
    if not options:
        raise NotFoundError("No download links were found on this page.")
    for opt in options:
        if opt.quality.lower() == preferred.lower():
            return opt
    return options[0]


def _extract_filename_from_headers(headers: httpx.Headers, final_url: str, fallback: str) -> str:
    cd = headers.get("content-disposition", "")
    # RFC 5987 filename*=UTF-8''...
    m_star = re.search(r"filename\*\s*=\s*UTF-8''([^;\r\n]+)", cd, re.I)
    if m_star:
        return sanitize_filename(m_star.group(1), fallback=fallback)
    m_plain = re.search(r'filename\s*=\s*"?([^";\r\n]+)"?', cd, re.I)
    if m_plain:
        return sanitize_filename(m_plain.group(1), fallback=fallback)

    path_name = Path(urlparse(final_url).path).name
    if path_name and "." in path_name:
        return sanitize_filename(path_name, fallback=fallback)
    return sanitize_filename(fallback, fallback="download")


class MassTamilanClient:
    """Async client for searching, browsing, and downloading from masstamilan.dev."""

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        max_retries: int = 2,
    ) -> None:
        self._owns_client = http_client is None
        self._max_retries = max(0, max_retries)
        self._client = http_client or httpx.AsyncClient(
            headers=DEFAULT_HEADERS,
            timeout=httpx.Timeout(30.0, read=120.0),
            follow_redirects=True,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> MassTamilanClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def _get_with_retry(
        self,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = await self._client.get(url, headers=headers or {})
                if (
                    resp.status_code in TRANSIENT_STATUS_CODES
                    and resp.headers.get("cf-mitigated") != "challenge"
                    and "Just a moment..." not in resp.text[:500]
                    and attempt < self._max_retries
                ):
                    delay = 0.5 * (2**attempt)
                    logger.warning(
                        "Transient HTTP %s for %s; retrying in %.1fs",
                        resp.status_code,
                        url,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                _check_response(resp)
                return resp
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt >= self._max_retries:
                    raise
                delay = 0.5 * (2**attempt)
                logger.warning("Transport error for %s (%s); retrying in %.1fs", url, exc, delay)
                await asyncio.sleep(delay)
        raise MassTamilanError(f"Request failed for {url}: {last_exc}")

    async def _get_html(self, url: str, referer: str | None = None) -> str:
        headers = {"Referer": referer} if referer else {}
        resp = await self._get_with_retry(url, headers=headers)
        return resp.text

    async def search(
        self,
        query: str,
        search_type: SearchType = "all",
        page: int = 1,
        quick: bool = False,
    ) -> SearchResults:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise MassTamilanError("Search query cannot be empty.")

        if quick:
            url = f"{BASE_URL}/search/ac?keyword={quote(cleaned_query)}"
            resp = await self._get_with_retry(
                url,
                headers={"Accept": "application/json, */*", "Referer": f"{BASE_URL}/"},
            )
            payload: list[dict[str, Any]] = resp.json()
            return parse_autocomplete_json(payload, cleaned_query)

        params = f"keyword={quote(cleaned_query)}"
        if search_type != "all":
            params += f"&type={quote(search_type)}"
        if page > 1:
            params += f"&page={page}"
        url = f"{BASE_URL}/search?{params}"
        html = await self._get_html(url, referer=f"{BASE_URL}/")
        return parse_search_html(html, cleaned_query, search_type, page)

    async def get_latest_albums(self, page: int = 1) -> ListingPage:
        url = f"{BASE_URL}/latest-updates" + (f"?page={page}" if page > 1 else "")
        html = await self._get_html(url)
        return parse_listing_html(html, url, page)

    async def browse_listing(self, url_or_path: str, page: int = 1) -> ListingPage:
        base = strip_ref_query(url_or_path)
        parsed = urlparse(base)
        qs = parse_qs(parsed.query)
        if page > 1:
            qs["page"] = [str(page)]
        query_str = "&".join(f"{quote(k)}={quote(v)}" for k, vals in qs.items() for v in vals)
        url = f"{BASE_URL}{parsed.path}" + (f"?{query_str}" if query_str else "")
        html = await self._get_html(url)
        return parse_listing_html(html, url, page)

    async def get_playlists(self) -> list[PlaylistSummary]:
        html = await self._get_html(f"{BASE_URL}/playlists")
        return parse_playlists_html(html)

    async def get_playlist_details(self, url_or_path: str) -> PlaylistDetails:
        url = normalize_site_url(url_or_path)
        html = await self._get_html(url)
        return parse_playlist_detail_html(html, url)

    async def get_album_details(self, url_or_path: str) -> AlbumDetails:
        url = normalize_site_url(url_or_path)
        html = await self._get_html(url)
        return parse_album_html(html, url)

    async def get_song_details(self, url_or_path: str) -> SongDetails:
        url = normalize_site_url(url_or_path)
        html = await self._get_html(url)
        return parse_song_html(html, url)

    async def _download_option_to_dir(
        self,
        option: DownloadOption,
        title: str,
        referer_url: str,
        output_dir: Path,
        filename: str | None = None,
        overwrite: bool = False,
        default_ext: str = ".mp3",
        progress_cb: Callable[[int, int | None], Awaitable[None]] | None = None,
    ) -> DownloadResult:
        output_dir.mkdir(parents=True, exist_ok=True)
        dl_url = normalize_site_url(option.download_path)
        fallback_name = sanitize_filename(f"{title}-{option.quality}{default_ext}")

        async with self._client.stream(
            "GET",
            dl_url,
            headers={"Referer": referer_url, "Accept": "*/*"},
        ) as resp:
            _check_response(resp)
            final_url = str(resp.url)
            resolved_name = (
                sanitize_filename(filename, fallback=fallback_name)
                if filename
                else _extract_filename_from_headers(resp.headers, final_url, fallback_name)
            )
            # Ensure extension matches if user supplied filename without extension
            if filename and not Path(resolved_name).suffix:
                resolved_name += Path(fallback_name).suffix or default_ext

            target_path = (output_dir / resolved_name).resolve()
            if target_path.parent != output_dir.resolve():
                raise InvalidURLError("Resolved file path escaped target output directory.")

            if target_path.exists() and not overwrite:
                return DownloadResult(
                    title=title,
                    quality=option.quality,
                    file_path=str(target_path),
                    file_name=target_path.name,
                    bytes_written=target_path.stat().st_size,
                    skipped=True,
                    source_url=referer_url,
                    resolved_cdn_url=final_url,
                    message="File already exists (skipped because overwrite=False).",
                )

            total_header = resp.headers.get("content-length")
            total_bytes = int(total_header) if total_header and total_header.isdigit() else None
            part_path = target_path.with_name(f".{target_path.name}.part")
            written = 0
            try:
                with part_path.open("wb") as f:
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        f.write(chunk)
                        written += len(chunk)
                        if progress_cb:
                            await progress_cb(written, total_bytes)
                os.replace(part_path, target_path)
            except Exception:
                part_path.unlink(missing_ok=True)
                raise

        return DownloadResult(
            title=title,
            quality=option.quality,
            file_path=str(target_path),
            file_name=target_path.name,
            bytes_written=written,
            skipped=False,
            source_url=referer_url,
            resolved_cdn_url=final_url,
            message=f"Downloaded {resolved_name} ({written} bytes).",
        )

    async def download_song(
        self,
        url_or_path: str,
        quality: Quality = "320kbps",
        output_dir: str | Path | None = None,
        track_number: int | None = None,
        track_name: str | None = None,
        filename: str | None = None,
        overwrite: bool = False,
        progress_cb: Callable[[int, int | None], Awaitable[None]] | None = None,
    ) -> DownloadResult:
        """Download a single song from a song page or an album page + track selector."""
        page_url = normalize_site_url(url_or_path)
        html = await self._get_html(page_url)
        dest_dir = Path(output_dir).expanduser().resolve() if output_dir else default_download_dir()

        # Check if this is an album page (multiple tracks or track selector supplied)
        album = parse_album_html(html, page_url)
        song = parse_song_html(html, page_url)

        is_album_page = bool(album.tracks) and (
            track_number is not None
            or track_name is not None
            or (len(album.tracks) > 1 and album.tracks[0].song_url is not None)
        )

        selected_track: TrackInfo | None = None
        title = song.title
        if is_album_page:
            if track_number is not None:
                for t in album.tracks:
                    if t.track_number == track_number:
                        selected_track = t
                        break
                if selected_track is None:
                    raise NotFoundError(
                        f"Track #{track_number} not found in '{album.title}' "
                        f"(album has {len(album.tracks)} tracks)."
                    )
            elif track_name is not None:
                needle = track_name.strip().lower()
                exact = [t for t in album.tracks if t.title.lower() == needle]
                partial = [t for t in album.tracks if needle in t.title.lower()]
                matches = exact or partial
                if not matches:
                    titles_lower = [t.title.lower() for t in album.tracks]
                    close = difflib.get_close_matches(needle, titles_lower, n=1, cutoff=0.55)
                    if close:
                        matches = [t for t in album.tracks if t.title.lower() == close[0]]
                if not matches:
                    available = ", ".join(f"{t.track_number}. {t.title}" for t in album.tracks)
                    raise NotFoundError(
                        f"No track matching '{track_name}' in '{album.title}'. "
                        f"Available tracks: {available}"
                    )
                selected_track = matches[0]
            elif len(album.tracks) == 1:
                selected_track = album.tracks[0]
            else:
                available = ", ".join(f"{t.track_number}. {t.title}" for t in album.tracks)
                raise MassTamilanError(
                    f"'{page_url}' is an album with {len(album.tracks)} tracks. "
                    f"Specify track_number or track_name, or use download_album. "
                    f"Tracks: {available}"
                )
            title = selected_track.title
        else:
            selected_track = song.track or (album.tracks[0] if album.tracks else None)
            if selected_track:
                title = selected_track.title

        if selected_track is None or not selected_track.options:
            raise NotFoundError(f"No downloadable MP3 links found at '{page_url}'.")

        option = _select_option(selected_track.options, quality)
        return await self._download_option_to_dir(
            option=option,
            title=title,
            referer_url=page_url,
            output_dir=dest_dir,
            filename=filename,
            overwrite=overwrite,
            default_ext=".mp3",
            progress_cb=progress_cb,
        )

    async def download_album(
        self,
        url_or_path: str,
        quality: Quality = "320kbps",
        output_dir: str | Path | None = None,
        as_zip: bool = True,
        overwrite: bool = False,
        progress_cb: Callable[[int, int | None], Awaitable[None]] | None = None,
    ) -> AlbumDownloadResult:
        """Download an entire album either as a ZIP archive or as individual MP3 tracks."""
        page_url = normalize_site_url(url_or_path)
        album = await self.get_album_details(page_url)
        base_dir = Path(output_dir).expanduser().resolve() if output_dir else default_download_dir()

        if as_zip and album.zip_options:
            option = _select_option(album.zip_options, quality)
            result = await self._download_option_to_dir(
                option=option,
                title=album.title,
                referer_url=page_url,
                output_dir=base_dir,
                overwrite=overwrite,
                default_ext=".zip",
                progress_cb=progress_cb,
            )
            return AlbumDownloadResult(
                album_title=album.title,
                album_url=album.url,
                mode="zip",
                quality=option.quality,
                output_dir=str(base_dir),
                files=[result],
            )

        if not album.tracks:
            raise NotFoundError(f"No tracks or ZIP links found on album '{page_url}'.")

        album_dir = base_dir / sanitize_filename(album.title, fallback="album")
        files: list[DownloadResult] = []
        failed: list[str] = []
        chosen_quality: str = quality

        for idx, track in enumerate(album.tracks, start=1):
            if not track.options:
                failed.append(f"{track.title}: no download links")
                continue
            option = _select_option(track.options, quality)
            chosen_quality = option.quality
            try:
                res = await self._download_option_to_dir(
                    option=option,
                    title=track.title,
                    referer_url=page_url,
                    output_dir=album_dir,
                    overwrite=overwrite,
                    default_ext=".mp3",
                )
                files.append(res)
                if progress_cb:
                    await progress_cb(idx, len(album.tracks))
            except Exception as exc:
                failed.append(f"{track.title}: {exc}")

        return AlbumDownloadResult(
            album_title=album.title,
            album_url=album.url,
            mode="tracks",
            quality=chosen_quality,
            output_dir=str(album_dir),
            files=files,
            failed_tracks=failed,
        )
