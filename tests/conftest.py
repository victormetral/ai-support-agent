"""Shared fixtures. Every test runs offline with the simulated model (FakeLLM)."""

import socket

import pytest
from fastapi.testclient import TestClient

from brain.api import create_app
from brain.config import ROOT, Settings
from brain.llm import FakeLLM
from brain.retrieval import KnowledgeBase

TOKEN = "test-token"


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if any test tries to open a network connection."""

    def blocked(*args: object, **kwargs: object) -> None:
        raise RuntimeError("network access is not allowed in tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)


@pytest.fixture(scope="session")
def kb() -> KnowledgeBase:
    return KnowledgeBase.from_dir(ROOT / "kb")


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings(brain_token=TOKEN), FakeLLM()))
