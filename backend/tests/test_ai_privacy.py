"""CLAUDE.md hard rule 1: personal data only ever reaches the local AI."""

import logging
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from app.config import get_settings
from app.services.ai_privacy import PrivacyClass, PrivacyError, is_cloud_model, is_local_url
from app.services.ai_service import AIService

LOCAL = "http://192.168.2.111:11434/v1"
CLOUD = "https://ollama.com/v1"
SECRET = "waist 84 cm"
OK = {"choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]}


def _endpoint(url: str, model: str = "m") -> dict:
    return {"url": url, "vision_model": model, "text_model": model, "name": url, "enabled": True}


@pytest.fixture
def network(monkeypatch):
    """Records every request. `answers` maps a host to the response it gives."""
    seen: list[httpx.Request] = []
    answers: dict[str, httpx.Response] = {}
    options: list[dict] = []
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answers.get(request.url.host) or httpx.Response(200, json=OK)

    def client(**kwargs):
        options.append(kwargs)
        return real(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr("app.services.ai_service.httpx.AsyncClient", client)
    monkeypatch.setattr("app.services.ai_service.AI_RETRY_MAX_BACKOFF_S", 0)
    return SimpleNamespace(
        hosts=lambda: [request.url.host for request in seen], answers=answers, options=options
    )


def _service(monkeypatch, *endpoints: dict, default: str = LOCAL, model: str = "m") -> AIService:
    settings = get_settings()
    monkeypatch.setattr(settings, "ai_base_url", default)
    monkeypatch.setattr(settings, "ai_vision_model", model)
    monkeypatch.setattr(settings, "ai_text_model", model)
    return AIService(endpoints=list(endpoints))


async def _send(service: AIService, kind: str, privacy_class: PrivacyClass):
    if kind == "text":
        return await service.generate_text(SECRET, privacy_class=privacy_class)
    with patch.object(AIService, "_preprocess_image", return_value="aW1n"):
        if kind == "split":
            return await service.detect_garments("x.jpg", privacy_class=privacy_class)
        return await service.analyze_image("x.jpg", locale="en", privacy_class=privacy_class)


KINDS = pytest.mark.parametrize("kind", ["text", "split", "image"])


@KINDS
async def test_personal_skips_a_cloud_endpoint_that_comes_first(monkeypatch, network, kind):
    await _send(_service(monkeypatch, _endpoint(CLOUD)), kind, PrivacyClass.personal)
    assert set(network.hosts()) == {"192.168.2.111"}


@KINDS
async def test_personal_never_falls_back_to_the_cloud(monkeypatch, network, kind):
    network.answers["192.168.2.111"] = httpx.Response(500)
    with pytest.raises(httpx.HTTPStatusError):
        await _send(_service(monkeypatch, _endpoint(CLOUD)), kind, PrivacyClass.personal)
    assert set(network.hosts()) == {"192.168.2.111"}


@KINDS
async def test_personal_without_a_local_endpoint_fails_unsent(monkeypatch, network, kind):
    service = _service(monkeypatch, _endpoint(CLOUD), default=CLOUD)
    with pytest.raises(PrivacyError):
        await _send(service, kind, PrivacyClass.personal)
    assert network.hosts() == []


@KINDS
async def test_personal_does_not_follow_a_redirect(monkeypatch, network, kind):
    network.answers["192.168.2.111"] = httpx.Response(
        307, headers={"location": f"{CLOUD}/chat/completions"}
    )
    with pytest.raises(httpx.HTTPStatusError):
        await _send(_service(monkeypatch), kind, PrivacyClass.personal)
    assert set(network.hosts()) == {"192.168.2.111"}
    assert all(o["trust_env"] is False for o in network.options)


@KINDS
async def test_personal_refuses_a_cloud_model_behind_local_ollama(monkeypatch, network, kind):
    service = _service(monkeypatch, model="qwen3-vl:235b-cloud")
    with pytest.raises(PrivacyError):
        await _send(service, kind, PrivacyClass.personal)
    assert network.hosts() == []


async def test_an_unknown_class_is_treated_as_personal(monkeypatch, network):
    with pytest.raises(PrivacyError):
        await _send(_service(monkeypatch, default=CLOUD), "text", None)
    assert network.hosts() == []


async def test_garment_tries_local_first_then_the_cloud(monkeypatch, network):
    network.answers["192.168.2.111"] = httpx.Response(500)
    service = _service(monkeypatch, _endpoint(CLOUD))
    assert await _send(service, "text", PrivacyClass.garment) == "done"
    hosts = network.hosts()
    assert hosts[0] == "192.168.2.111"
    assert hosts[-1] == "ollama.com"


async def test_the_class_cannot_be_forgotten(monkeypatch):
    with pytest.raises(TypeError):
        await _service(monkeypatch).generate_text(SECRET)


async def test_personal_content_is_not_logged(monkeypatch, network, caplog):
    network.answers["192.168.2.111"] = httpx.Response(
        200, json={"error": {"message": f"bad prompt: {SECRET}"}}
    )
    with caplog.at_level(logging.DEBUG), pytest.raises(RuntimeError):
        await _send(_service(monkeypatch), "text", PrivacyClass.personal)
    assert "details withheld" in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.parametrize(
    ("url", "local"),
    [
        ("http://localhost:11434/v1", True),
        ("http://127.0.0.1:11434", True),
        ("http://[::1]:11434", True),
        ("http://10.0.0.5", True),
        ("http://192.168.2.111:11434/v1", True),
        ("http://100.101.102.103:11434", True),
        ("http://mac.tailffeb2f.ts.net:11434", True),
        ("http://host.docker.internal:11434", True),
        ("https://ollama.com/v1", False),
        ("http://8.8.8.8", False),
        ("http://100.128.0.1", False),
        ("http://0.0.0.0", False),
        ("http://ollama:11434", False),
        ("http://192.168.2.111.evil.com", False),
        ("http://192.168.2.111@evil.com/v1", False),
        ("http://ts.net.evil.com", False),
        ("http://localhost.evil.com", False),
        ("", False),
        ("http://[bad", False),
    ],
)
def test_which_hosts_are_local(url, local):
    assert is_local_url(url) is local


def test_a_configured_host_counts_as_local(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_local_hosts", "ollama, mac.lan")
    assert is_local_url("http://ollama:11434/v1")
    assert is_local_url("http://MAC.lan")
    assert not is_local_url("http://other")


@pytest.mark.parametrize(
    ("model", "cloud"),
    [
        ("qwen3-vl:8b-instruct", False),
        ("qwen3-vl:235b-cloud", True),
        ("gpt-oss:cloud", True),
        ("qwen2.5:14b,qwen3:cloud", True),
    ],
)
def test_cloud_models_are_recognised(model, cloud):
    assert is_cloud_model(model) is cloud
