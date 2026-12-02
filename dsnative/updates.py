"""Read-only update notices from the official GitHub repository."""

from http.client import HTTPException
import json
import re
from urllib.request import Request, urlopen

from . import __version__

RELEASES = "https://api.github.com/repos/roger1176/dsnative/releases?per_page=20"
RELEASE_PAGE = "https://github.com/roger1176/dsnative/releases/tag/"
INSTALLER = "DSNative-Setup-Windows-x64.exe"
VERSION_TAG = re.compile(r"v?(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})")
MAX_RESPONSE = 1024 * 1024


def version_parts(value):
    match = VERSION_TAG.fullmatch(value) if isinstance(value, str) else None
    return tuple(map(int, match.groups())) if match else None


def release_page(version):
    parts = version_parts(version)
    return RELEASE_PAGE + "v" + ".".join(map(str, parts)) if parts is not None else None


def newer_release(releases, installed=__version__):
    current = version_parts(installed)
    if current is None or not isinstance(releases, list):
        return None
    newest = current
    for release in releases:
        if not isinstance(release, dict) or release.get("draft") is not False:
            continue
        tag = release.get("tag_name")
        version = version_parts(tag) if isinstance(tag, str) and tag.startswith("v") else None
        assets = release.get("assets")
        if version is None or version <= newest or not isinstance(assets, list):
            continue
        if any(isinstance(asset, dict) and asset.get("name") == INSTALLER
               and asset.get("state") == "uploaded" for asset in assets):
            newest = version
    return ".".join(map(str, newest)) if newest > current else None


def check_for_update():
    request = Request(RELEASES, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "DSNative-Update-Notice",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urlopen(request, timeout=5) as response:
            payload = response.read(MAX_RESPONSE + 1)
        if len(payload) <= MAX_RESPONSE:
            return newer_release(json.loads(payload))
    except (OSError, HTTPException, ValueError):
        pass
    return None
