from collections.abc import Callable
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def make_app(tmp_path) -> Callable:
    """Build an app on a fresh temp-file sqlite DB; keyword args override Settings fields. The SPA dist points at an
    empty path so a local `web/dist` build doesn't change what the tests see."""

    def make(**overrides):
        return create_app(Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}", **overrides),
                          web_dist=tmp_path / "no-web-dist")

    return make


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


def _headers(email: str, name: str = "Test", admin: bool = False) -> dict[str, str]:
    """The four headers nginx forwards for a signed-in user, plus the same-origin Origin writes need."""
    return {
        "X-Auth-Request-Email": email,
        "X-Auth-Request-User": f"sub-{email}",
        "X-Auth-Request-Preferred-Username": quote(name),
        "X-Auth-Request-Admin": "1" if admin else "0",
        "Origin": "http://testserver",
    }


@pytest.fixture
def headers() -> Callable[..., dict[str, str]]:
    return _headers
