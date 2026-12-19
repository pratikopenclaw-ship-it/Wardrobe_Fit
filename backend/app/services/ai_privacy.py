"""FORK: which AI endpoints may see what (CLAUDE.md hard rule 1, spec §2).

Every AI call names a privacy class. `personal` covers body and face photos and anything derived
from measurements, and only ever reaches local endpoints. `garment` prefers local ones.
"""

import enum
import ipaddress
from collections.abc import Iterable
from typing import Protocol, TypeVar
from urllib.parse import urlsplit

import httpx

from app.config import get_settings
from app.utils.errors import Coded

PROBE_TIMEOUT_S = 3
_TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
_LOCAL_HOSTS = frozenset({"localhost", "host.docker.internal"})


class PrivacyClass(enum.StrEnum):
    personal = "personal"
    garment = "garment"


class PrivacyError(Coded, RuntimeError):
    """A personal request has no local endpoint to go to. It is never sent anywhere else."""

    code = "AI_LOCAL_ONLY"


class _Endpoint(Protocol):
    url: str
    vision_model: str
    text_model: str


E = TypeVar("E", bound=_Endpoint)


def is_local_url(url: str) -> bool:
    """True only for hosts known to be at home; an unknown hostname counts as cloud."""
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    if not host:
        return False
    configured = {h.strip().lower() for h in get_settings().ai_local_hosts.split(",") if h.strip()}
    if host in _LOCAL_HOSTS or host in configured or host.endswith(".ts.net"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.version == 6 and address.ipv4_mapped:
        address = address.ipv4_mapped
    # Before the reserved check, because Python also calls ::1 reserved.
    if address.is_loopback:
        return True
    if address.is_unspecified or address.is_multicast or address.is_reserved:
        return False
    return address.is_private or (address.version == 4 and address in _TAILSCALE)


def is_cloud_model(model: str) -> bool:
    """Ollama forwards models such as `qwen3-vl:235b-cloud` to its own servers."""
    return any(name.strip().lower().endswith("cloud") for name in model.split(","))


def runs_locally(endpoint: _Endpoint, *, vision: bool) -> bool:
    model = endpoint.vision_model if vision else endpoint.text_model
    return is_local_url(endpoint.url) and not is_cloud_model(model)


def api_key_for(url: str) -> str | None:
    """The key for this address, and only this one. A key never goes to another provider."""
    settings = get_settings()
    target = _origin(url)
    if target is None:
        return None
    if target == _origin(settings.ai_cloud_base_url):
        is_main = target == _origin(settings.ai_base_url)
        key = settings.ollama_api_key or (settings.ai_api_key if is_main else None)
        return key if target[0] == "https" else None
    if target == _origin(settings.ai_base_url) or is_local_url(url):
        return settings.ai_api_key
    return None


def _origin(url: str) -> tuple[str, str, int | None] | None:
    try:
        parts = urlsplit(url)
        port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    except ValueError:
        return None
    return (parts.scheme, parts.hostname, port) if parts.hostname else None


async def answers(url: str) -> bool:
    """Whether an AI address is there at all. A sleeping Mac would otherwise block for minutes."""
    try:
        async with httpx.AsyncClient(
            timeout=PROBE_TIMEOUT_S, **client_options(PrivacyClass.personal)
        ) as client:
            return (await client.get(f"{url}/models")).status_code < 500
    except httpx.HTTPError:
        return False


def endpoints_for(privacy_class: PrivacyClass, endpoints: Iterable[E], *, vision: bool) -> list[E]:
    """The endpoints this request may use, in order. Raises PrivacyError rather than leak."""

    def is_local(endpoint: E) -> bool:
        return runs_locally(endpoint, vision=vision)

    # Anything but an explicit `garment` is treated as personal.
    if privacy_class == PrivacyClass.garment:
        return sorted(endpoints, key=lambda endpoint: not is_local(endpoint))
    allowed = [endpoint for endpoint in endpoints if is_local(endpoint)]
    if not allowed:
        raise PrivacyError("This request is personal and no local AI endpoint is configured")
    return allowed


def client_options(privacy_class: PrivacyClass) -> dict[str, bool]:
    """httpx options: a personal request follows no redirect and uses no system proxy."""
    if privacy_class == PrivacyClass.garment:
        return {"follow_redirects": True}
    return {"follow_redirects": False, "trust_env": False}


def loggable(error: object, privacy_class: PrivacyClass) -> str:
    """A provider may quote the request in its error, so personal ones are logged by type only."""
    if privacy_class == PrivacyClass.garment:
        return str(error)
    return f"{type(error).__name__} (details withheld)"
