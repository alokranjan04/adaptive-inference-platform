from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from sopi_core.config import Settings
from sopi_core.ids import new_id, ulid
from sopi_core.logging import _drop_denied


def test_ulid_shape_and_order() -> None:
    a, b = ulid(), ulid()
    assert len(a) == 26 and a[:10] <= b[:10]
    assert new_id("req").startswith("req_")


def test_defaults_avoid_foreign_ports_and_use_ipv4_ollama() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.bind_host == "127.0.0.1"
    assert s.ollama_url == "http://127.0.0.1:11434"
    used_by_others = {5001, 5432, 5678, 6333, 8080, 11434}
    assert not {s.gateway_port, s.admin_port, s.mockarm_port} & used_by_others
    assert all(18000 <= p <= 18999 for p in (s.gateway_port, s.admin_port, s.mockarm_port))


@given(st.sampled_from(["messages", "prompt", "content", "api_key", "authorization"]), st.text())
def test_log_denylist_drops_payload_fields(key: str, value: str) -> None:
    out = _drop_denied(None, "info", {"event": "x", key: value})
    assert out[key] == "[dropped]"
