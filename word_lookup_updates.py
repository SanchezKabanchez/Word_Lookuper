"""Ask GitHub for the newest published release. Nothing is downloaded or installed."""
import re
from word_lookup_i18n import _ as tr_ui

RELEASES_API = "https://api.github.com/repos/SanchezKabanchez/Word_Lookuper/releases/latest"
RELEASES_PAGE = "https://github.com/SanchezKabanchez/Word_Lookuper/releases/latest"
HEADERS = {"User-Agent": "WordLookup", "Accept": "application/vnd.github+json"}


class UpdateCheckError(RuntimeError):
    """A message that is safe to show to the user."""


def parse_version(text) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})(?:\.(\d{1,6}))?", text.strip()) if isinstance(text, str) else None
    return (int(match[1]), int(match[2]), int(match[3] or 0)) if match else None


def is_newer(candidate: str, current: str) -> bool:
    new, old = parse_version(candidate), parse_version(current)
    return new is not None and old is not None and new > old


def latest_version(config, session, gate) -> str:
    """Return the newest release as "major.minor.patch", or "" if none is published."""
    from wordlookup.network.policy import remote_request
    if config().get("network", {}).get("offline", False):
        raise UpdateCheckError(tr_ui("Увімкнено офлайн-режим: перевірка оновлень недоступна."))
    import requests
    try:
        response = remote_request(config, session, gate, "get", RELEASES_API, timeout=10)
        if response.status_code == 404:
            return ""
        if response.status_code in (403, 429):
            raise UpdateCheckError(tr_ui("GitHub тимчасово обмежив запити. Спробуй пізніше."))
        response.raise_for_status()
        release = response.json()
    except (requests.RequestException, ValueError) as error:
        raise UpdateCheckError(tr_ui("Не вдалося зв'язатися з GitHub. Перевір інтернет.")) from error
    version = parse_version(release.get("tag_name")) if isinstance(release, dict) else None
    if version is None:
        raise UpdateCheckError(tr_ui("GitHub повернув незрозумілий номер версії."))
    return ".".join(map(str, version))
