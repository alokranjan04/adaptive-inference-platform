"""Arm registry and OpenAI-compatible arm client.

Phase 0 skeleton: arms are static config. The router (FR-RTR-*) replaces ``resolve_arm``
in phase 2; here a virtual model (``auto``, ``auto-fast``, ``auto-quality``) maps to the
configured default arm and a concrete arm name maps to itself.
"""

from __future__ import annotations

from dataclasses import dataclass

from sopi_core.config import Settings

VIRTUAL_MODELS = ("auto", "auto-fast", "auto-quality")


@dataclass(frozen=True)
class Arm:
    name: str
    kind: str  # slm | mid | frontier
    base_url: str  # OpenAI-compatible root, without /v1
    upstream_model: str
    max_context: int
    supports_tools: bool = False
    supports_json_schema: bool = True


def build_arms(settings: Settings) -> dict[str, Arm]:
    return {
        "frontier": Arm("frontier", "frontier", settings.mockarm_url, "mock-frontier", 128_000, supports_tools=True),
        "slm": Arm("slm", "slm", settings.vllm_url, "qwen2.5-1.5b-instruct", 8_192),
        # Ollama's OpenAI-compatible endpoint; CPU pinning (num_gpu=0) is applied by the M2.3 native client.
        "mid": Arm("mid", "mid", settings.ollama_url, settings.mid_model, 32_768),
    }


def resolve_arm(model: str | None, arms: dict[str, Arm], default_arm: str) -> Arm | None:
    if model in (None, "", *VIRTUAL_MODELS):
        return arms.get(default_arm)
    return arms.get(model)  # type: ignore[arg-type]
