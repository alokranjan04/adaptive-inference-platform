from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from sopi_core.config import Settings
from sopi_gateway.app import create_app as create_gateway
from sopi_mockarm.app import create_app as create_mockarm


@pytest.fixture
def mockarm_app():  # type: ignore[no-untyped-def]
    return create_mockarm()


@pytest.fixture
async def mockarm(mockarm_app) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=mockarm_app), base_url="http://mockarm") as c:
        yield c


@pytest.fixture
async def gateway(mockarm_app) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    """Gateway wired to an in-process MockArm (no network, no docker)."""
    settings = Settings(mockarm_url="http://mockarm", _env_file=None)  # type: ignore[call-arg]
    app = create_gateway(settings, transport=httpx.ASGITransport(app=mockarm_app))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gateway") as c:
            yield c
