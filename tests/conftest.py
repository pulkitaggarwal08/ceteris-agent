"""Shared test set-up."""

import pytest


@pytest.fixture(autouse=True)
def _allow_the_test_client_host(monkeypatch):
    """The web app answers only on 127.0.0.1 and localhost. FastAPI's test client sends the host
    "testserver", so tests (and only tests) allow it (security review P5.1)."""
    import ceteris.web.app as web

    monkeypatch.setattr(web, "ALLOWED_HOSTS", [*web.LOCAL_HOSTS, "testserver"])
