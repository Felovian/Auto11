"""Fetch the latest official Windows 11 ISO download link from Microsoft.

This is a Python reimplementation of the flow used by Fido/Rufus: it talks to
Microsoft's own "software-download-connector" API and does the session handshake
(vlscppe tag + ov-df reply) that their servers require before serving links.
"""

from __future__ import annotations

import os
import re
import time
import uuid
from dataclasses import dataclass

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

DOWNLOAD_PAGE = "https://www.microsoft.com/en-us/software-download/windows11"
ORG_ID = "y6jn8c31"
# The ov-df instance id is served by the page's sdsbase clientlib and rotates;
# resolve_instance_id() scrapes the current one and this constant is the fallback.
INSTANCE_ID = "560dc9f3-1aa5-4a2f-b63c-9e18f8d0e175"
PROFILE_ID = "606624d44113"
QUERY_LOCALE = "en-US"
PREFERRED_LANGUAGES = ("English International", "English")

SKU_API = "https://www.microsoft.com/software-download-connector/api/getskuinformationbyproductedition"
LINKS_API = "https://www.microsoft.com/software-download-connector/api/GetProductDownloadLinksBySku"

W_MD5 = re.compile(r"[?&]w=([A-F0-9]+)")
RTICKS = re.compile(r"rticks=[^0-9]*(\d+)")
SDSBASE_URL = re.compile(r"(/foxtrot/[^\s\"']*sdsbase[^\s\"']*\.min\.js)")
INSTANCE_ID_REF = re.compile(
    r"instanceId=([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)

# Product edition IDs for the Windows 11 Home/Pro/Edu multi-edition ISO,
# newest release first (kept in sync with Fido's list; older IDs are tried
# as fallback while Microsoft rotates releases).
WIN11_EDITION_IDS = [3813, 3113, 2935]


class IsoError(RuntimeError):
    """Raised when Microsoft's servers refuse or return unusable data."""


@dataclass
class Sku:
    sku_id: int
    language: str
    localized_language: str


@dataclass
class DownloadOption:
    arch: str
    url: str


def extract_w_rticks(mdt_js: str) -> tuple[str, str]:
    """Pull the `w` token and `rticks` value out of ov-df mdt.js."""
    w_match = W_MD5.search(mdt_js)
    rticks_pos = mdt_js.find("rticks=")
    r_match = RTICKS.search(mdt_js[rticks_pos:]) if rticks_pos != -1 else None
    if not w_match or not r_match:
        raise IsoError("Could not extract ov-df data from mdt.js")
    return w_match.group(1), r_match.group(1)


def parse_skus(payload: dict) -> list[Sku]:
    skus = []
    for sku in payload.get("Skus", []):
        skus.append(
            Sku(
                sku_id=int(sku["Id"]),
                language=sku["Language"],
                localized_language=sku.get("LocalizedLanguage", sku["Language"]),
            )
        )
    return skus


# Microsoft's connector API returns a numeric arch type code; older responses
# used the arch name directly, so unknown values are passed through.
ARCH_TYPE_NAMES = {0: "x86", 1: "x64", 2: "arm64"}


def parse_links(payload: dict) -> list[DownloadOption]:
    links = []
    for option in payload.get("ProductDownloadOptions", []):
        raw = option.get("DownloadType", "")
        try:
            arch = ARCH_TYPE_NAMES.get(int(raw), str(raw))
        except (TypeError, ValueError):
            arch = str(raw)
        links.append(
            DownloadOption(
                arch=arch,
                url=str(option.get("Uri", "")),
            )
        )
    return links


def resolve_instance_id(session, page_html: str) -> str:
    """Scrape the current ov-df instance id from the page's sdsbase clientlib."""
    match = SDSBASE_URL.search(page_html)
    if not match:
        return INSTANCE_ID
    try:
        js = session.get("https://www.microsoft.com" + match.group(1), timeout=60).text
    except requests.RequestException:
        return INSTANCE_ID
    id_match = INSTANCE_ID_REF.search(js)
    return id_match.group(1) if id_match else INSTANCE_ID


def pick_language(skus: list[Sku], preferred=PREFERRED_LANGUAGES) -> Sku:
    names = (preferred,) if isinstance(preferred, str) else tuple(preferred)
    for name in names:
        for sku in skus:
            if sku.language == name:
                return sku
    if not skus:
        raise IsoError("No languages available for this edition")
    return skus[0]


def _check_errors(payload: dict, url: str) -> None:
    errors = payload.get("Errors")
    if errors:
        first = errors[0]
        raise IsoError(f"Microsoft API error for {url}: {first.get('Value', first)}")


class IsoClient:
    def __init__(self, session: requests.Session | None = None) -> None:
        self._session = session or requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT

    def _get(self, url: str, **kwargs) -> requests.Response:
        response = self._session.get(url, timeout=60, **kwargs)
        response.raise_for_status()
        return response

    def fetch_languages(self, edition_id: int | None = None) -> tuple[uuid.UUID, list[Sku]]:
        """Do the handshake and return the session id plus available languages."""
        page = self._get(DOWNLOAD_PAGE).text

        session_id = uuid.uuid4()
        self._get(f"https://vlscppe.microsoft.com/tags?org_id={ORG_ID}&session_id={session_id}")

        instance_id = resolve_instance_id(self._session, page)
        mdt_url = (
            f"https://ov-df.microsoft.com/mdt.js"
            f"?instanceId={instance_id}&pageId=si&session_id={session_id}"
        )
        w, rticks = extract_w_rticks(self._get(mdt_url).text)

        reply_url = (
            f"https://ov-df.microsoft.com/"
            f"?session_id={session_id}&CustomerId={instance_id}&pageId=si"
            f"&w={w}&mdt={int(time.time() * 1000)}&rticks={rticks}"
        )
        self._get(reply_url)

        errors = []
        ids = [edition_id] if edition_id else WIN11_EDITION_IDS
        for candidate in ids:
            url = (
                f"{SKU_API}?profile={PROFILE_ID}"
                f"&productEditionId={candidate}&SKU=undefined"
                f"&friendlyFileName=undefined&Locale={QUERY_LOCALE}"
                f"&sessionID={session_id}"
            )
            try:
                payload = self._get(url).json()
                _check_errors(payload, url)
                skus = parse_skus(payload)
            except (requests.RequestException, IsoError, ValueError, KeyError) as exc:
                errors.append(f"Edition {candidate}: {exc}")
                continue
            if skus:
                return session_id, skus
        raise IsoError("Could not retrieve languages from Microsoft: " + "; ".join(errors))

    def fetch_download_links(self, session_id: uuid.UUID, sku: Sku) -> list[DownloadOption]:
        url = (
            f"{LINKS_API}?profile={PROFILE_ID}"
            f"&productEditionId=undefined&SKU={sku.sku_id}"
            f"&friendlyFileName=undefined&Locale={QUERY_LOCALE}"
            f"&sessionID={session_id}"
        )
        response = self._get(url, headers={"Referer": DOWNLOAD_PAGE})
        payload = response.json()
        _check_errors(payload, url)
        links = parse_links(payload)
        if not links:
            raise IsoError("Could not retrieve ISO download links")
        return links

    def get_latest_iso_url(self, arch: str = "x64") -> str:
        """Resolve the direct download URL for the latest Windows 11 ISO."""
        session_id, skus = self.fetch_languages()
        language = pick_language(skus)
        links = self.fetch_download_links(session_id, language)
        for link in links:
            if link.arch == arch:
                return link.url
        raise IsoError(f"No {arch} download offered (found: {', '.join(l.arch for l in links)})")

    def download(self, url: str, destination: str, progress=None) -> str:
        """Stream the ISO to disk, reporting (done, total) through `progress`."""
        with self._session.get(url, stream=True, timeout=120) as response:
            response.raise_for_status()
            total = int(response.headers.get("Content-Length", 0))
            done = 0
            os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
            with open(destination, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    handle.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
        return destination
