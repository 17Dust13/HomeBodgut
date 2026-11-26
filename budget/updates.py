"""GitHub Releases update checks and installer downloads."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import __version__

UPDATE_REPOSITORY = "17Dust13/HomeBodgut"
RELEASES_API_URL = f"https://api.github.com/repos/{UPDATE_REPOSITORY}/releases/latest"
INSTALLER_NAME = "HomeBudget-Setup.exe"
MAX_INSTALLER_SIZE = 250 * 1024 * 1024
_VERSION_PATTERN = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_SHA256_PATTERN = re.compile(r"^sha256:([0-9a-fA-F]{64})$")


class UpdateError(Exception):
    """Raised when an update cannot be checked, verified, or downloaded."""


class NoPublishedRelease(UpdateError):
    """Raised when the repository has no release yet."""


@dataclass(frozen=True)
class UpdateRelease:
    version: str
    url: str
    size: int
    sha256: str | None


def _version_tuple(version: str) -> tuple[int, int, int]:
    match = _VERSION_PATTERN.fullmatch(version)
    if not match:
        raise UpdateError(f"Непідтримуваний формат версії: {version}")
    return tuple(int(part) for part in match.groups())


def parse_latest_release(payload: dict, current_version: str) -> UpdateRelease | None:
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        raise UpdateError("GitHub повернув некоректний реліз.")
    tag = payload.get("tag_name")
    if not isinstance(tag, str):
        raise UpdateError("У релізі не вказана версія.")
    if _version_tuple(tag) <= _version_tuple(current_version):
        return None

    assets = payload.get("assets")
    asset = next(
        (item for item in assets if isinstance(item, dict)
         and item.get("name") == INSTALLER_NAME),
        None,
    ) if isinstance(assets, list) else None
    if asset is None:
        raise UpdateError(f"У релізі немає файлу {INSTALLER_NAME}.")

    url = asset.get("browser_download_url")
    expected_url = (
        f"https://github.com/{UPDATE_REPOSITORY}/releases/download/{tag}/{INSTALLER_NAME}")
    if url != expected_url:
        raise UpdateError("Посилання на установник не відповідає цьому релізу.")
    size = asset.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_INSTALLER_SIZE:
        raise UpdateError("Розмір установника в релізі некоректний.")

    digest = asset.get("digest")
    match = _SHA256_PATTERN.fullmatch(digest) if isinstance(digest, str) else None
    if not match:
        raise UpdateError("GitHub не повернув коректну SHA-256 суму установника.")
    sha256 = match.group(1).lower()
    return UpdateRelease(tag.lstrip("v"), url, size, sha256)


def get_latest_release(current_version: str = __version__) -> UpdateRelease | None:
    request = Request(
        RELEASES_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"HomeBudgetUpdater/{current_version}",
        },
    )
    try:
        with urlopen(request, timeout=10) as response:
            raw = response.read(1024 * 1024 + 1)
    except HTTPError as exc:
        if exc.code == 404:
            raise NoPublishedRelease(
                "У репозиторії ще немає опублікованих релізів.") from exc
        raise UpdateError(f"GitHub повернув помилку HTTP {exc.code}.") from exc
    except (TimeoutError, URLError, OSError) as exc:
        raise UpdateError(f"Не вдалося з’єднатися з GitHub: {exc}") from exc

    if len(raw) > 1024 * 1024:
        raise UpdateError("Відповідь GitHub завелика.")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("GitHub повернув некоректні дані релізу.") from exc
    return parse_latest_release(payload, current_version)


def download_installer(release: UpdateRelease) -> Path:
    request = Request(release.url, headers={"User-Agent": f"HomeBudgetUpdater/{__version__}"})
    file_descriptor, filename = tempfile.mkstemp(prefix="HomeBudget-Setup-", suffix=".exe")
    installer_path = Path(filename)
    digest = hashlib.sha256()
    downloaded = 0
    try:
        with os.fdopen(file_descriptor, "wb") as target:
            with urlopen(request, timeout=30) as response:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > release.size or downloaded > MAX_INSTALLER_SIZE:
                        raise UpdateError("Завантажений установник перевищує очікуваний розмір.")
                    target.write(chunk)
                    digest.update(chunk)
        if downloaded != release.size:
            raise UpdateError("Завантажений установник має неочікуваний розмір.")
        if release.sha256 and digest.hexdigest() != release.sha256:
            raise UpdateError("Контрольна сума установника не збігається.")
        return installer_path
    except HTTPError as exc:
        installer_path.unlink(missing_ok=True)
        raise UpdateError(f"Не вдалося завантажити установник (HTTP {exc.code}).") from exc
    except (TimeoutError, URLError, OSError) as exc:
        installer_path.unlink(missing_ok=True)
        raise UpdateError(f"Помилка завантаження установника: {exc}") from exc
    except UpdateError:
        installer_path.unlink(missing_ok=True)
        raise
