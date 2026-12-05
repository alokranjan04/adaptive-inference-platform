"""Build and check the requirements traceability matrix from the docs.

Usage:
    python tools/traceability.py            # rewrite docs/01-product/traceability-matrix.md
    python tools/traceability.py --check    # exit 1 if any requirement lacks a test/eval, or a test cites an unknown requirement

Sources (normative):
    docs/01-product/PRD.md           requirement IDs (FR-*, NFR-*) and their phase/priority
    docs/06-testing/test-cases.md    TC rows with a "Req" column
    docs/07-evals/eval-spec.md       eval gates (EG-*) - mapped to requirements below
    docs/05-components/*.md          component spec that covers each area
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PRD = DOCS / "01-product" / "PRD.md"
TESTS = DOCS / "06-testing" / "test-cases.md"
OUT = DOCS / "01-product" / "traceability-matrix.md"

REQ_RE = re.compile(r"\b((?:FR|NFR)-[A-Z]+-\d{3})\b")

# Requirements satisfied (at least partly) by eval gates rather than deterministic tests.
EVAL_MAP: dict[str, list[str]] = {
    "FR-EVL-001": ["EG-1", "EG-2"],
    "FR-EVL-002": ["EG-1", "EG-3", "EG-4", "EG-6"],
    "FR-EVL-003": ["EG-1", "EG-7"],
    "FR-EVL-004": ["EG-4"],
    "FR-SRV-004": ["EG-1", "EG-6", "EG-8"],
    "FR-LRN-004": ["EG-9"],
    "FR-RTR-007": ["EG-10"],
    "FR-GRD-001": ["EG-5"],
    "FR-GRD-003": ["EG-5"],
    "FR-GRD-004": ["EG-4", "EG-5"],
    "FR-LRN-005": ["EG-1"],
    "FR-LRN-008": ["EG-1", "EG-3"],
}

# Requirements verified by performance tests / benchmarks (performance-benchmark-plan.md).
PERF_MAP: dict[str, list[str]] = {
    "NFR-PERF-001": ["TC-PERF-004"],
    "NFR-PERF-002": ["TC-PERF-005"],
    "NFR-PERF-003": ["TC-BAT-001", "TC-BAT-008"],
    "NFR-PERF-004": ["TC-PERF-001"],
    "NFR-PERF-005": ["TC-PERF-002"],
    "NFR-SCAL-001": ["TC-PERF-006", "TC-PERF-007"],
    "NFR-SCAL-002": ["TC-PERF-003", "TC-SRV-002"],
    "NFR-REL-001": ["TC-DR-001"],
    "NFR-REL-002": ["TC-DR-002", "TC-DR-003"],
    "NFR-SEC-001": ["TC-SEC-003", "TC-SEC-004"],
    "NFR-SEC-002": ["TC-SEC-004"],
    "NFR-SEC-003": ["TC-SEC-005"],
    "NFR-PRIV-001": ["TC-GRD-001", "TC-OBS-006"],
    "NFR-PRIV-002": ["TC-DAT-005"],
    "NFR-OBS-001": ["TC-OBS-001", "TC-OBS-002"],
    "NFR-OBS-002": ["TC-OBS-005"],
    "NFR-MNT-001": ["CI coverage gate"],
    "NFR-MNT-002": ["CI policy: no manual prod changes (Flux drift detection)"],
    "NFR-CMP-001": ["TC-API-001", "TC-API-002", "TC-API-003", "TC-API-004"],
    "NFR-COST-001": ["FinOps monthly review vs cost model"],
    "NFR-AUD-001": ["TC-ADM-002", "TC-ADM-003"],
    "NFR-PORT-001": ["CI integration suite on docker compose / kind"],
    "FR-CST-003": ["TC-CST-003"],
}

# Verification status in the current local-only build (ADR-0016). Default: "local".
LOCAL_STATUS: dict[str, str] = {
    "NFR-PERF-001": "deferred (local proxy: BM-1L)",
    "NFR-PERF-002": "deferred (local proxy: BM-1L)",
    "NFR-SCAL-001": "local (scaled targets)",
    "NFR-SCAL-002": "config-only",
    "NFR-REL-001": "simulated",
    "NFR-REL-002": "local (pg drill)",
    "NFR-SEC-001": "config-only",
    "NFR-SEC-002": "config-only",
    "NFR-SEC-003": "config-only",
    "FR-SRV-003": "config-only",
    "FR-SRV-004": "local (AWQ/FP8 on Ada); H100 FP8 config-only",
    "FR-SCL-002": "simulated",
    "FR-SCL-004": "config-only",
    "NFR-COST-001": "modelled",
}

AREA_SPEC = {
    "GW": "05-components/gateway.md",
    "RTR": "05-components/router.md",
    "CCH": "05-components/cache.md",
    "SRV": "05-components/serving.md",
    "BAT": "05-components/batch.md",
    "SCL": "05-components/autoscaling.md",
    "GRD": "05-components/guardrails.md",
    "LRN": "05-components/learning-loop.md",
    "EVL": "07-evals/eval-spec.md",
    "REL": "05-components/release-controller.md",
    "TEN": "03-data/data-model.md",
    "CST": "01-product/cost-model.md",
    "ADM": "09-security/security-privacy.md",
}


def prd_requirements() -> list[tuple[str, str, str]]:
    """Return (id, short text, phase) for each requirement row in the PRD, in order."""
    rows = []
    for line in PRD.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| FR-") and not line.startswith("| NFR-"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        ids = REQ_RE.findall(cells[0])
        text = cells[1] if len(cells) > 1 else ""
        phase = cells[3] if cells[0].startswith("FR-") and len(cells) > 3 else "-"
        for rid in ids:
            rows.append((rid, text, phase))
    return rows


def test_links() -> tuple[dict[str, list[str]], list[tuple[str, str]]]:
    by_req: dict[str, list[str]] = defaultdict(list)
    cited: list[tuple[str, str]] = []
    for line in TESTS.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*(TC-[A-Z-]+-\d{3})\s*\|", line)
        if not m:
            continue
        tc = m.group(1)
        cells = [c.strip() for c in line.strip("|").split("|")]
        req_cell = cells[2] if len(cells) > 2 else ""
        for rid in REQ_RE.findall(req_cell):
            by_req[rid].append(tc)
            cited.append((tc, rid))
    return by_req, cited


def short(text: str, n: int = 90) -> str:
    text = re.sub(r"\s+", " ", text)
    return text if len(text) <= n else text[: n - 1] + "…"


def main() -> int:
    reqs = prd_requirements()
    known = {r[0] for r in reqs}
    tests, cited = test_links()

    missing, unknown = [], sorted({(tc, rid) for tc, rid in cited if rid not in known})
    lines = [
        "# Requirements Traceability Matrix",
        "",
        "Generated by `python tools/traceability.py` from the PRD, test catalog and eval spec. Do not edit by hand; CI runs `--check`. The *Local build* column shows how each requirement is verified in the laptop-only build (ADR-0016): `local`, `simulated`, `config-only` (IaC/Helm validation), `deferred` or `modelled`.",
        "",
        "| Requirement | Summary | Phase | Spec | Tests | Eval gates / other verification | Local build |",
        "|-------------|---------|-------|------|-------|---------------------------------|-------------|",
    ]
    for rid, text, phase in reqs:
        area = rid.split("-")[1]
        spec = AREA_SPEC.get(area)
        spec_link = f"[{Path(spec).stem}](../{spec})" if spec else "PRD §8"
        tcs = sorted(set(tests.get(rid, [])) | {t for t in PERF_MAP.get(rid, []) if t.startswith("TC-")})
        other = EVAL_MAP.get(rid, []) + [t for t in PERF_MAP.get(rid, []) if not t.startswith("TC-")]
        if not tcs and not other:
            missing.append(rid)
        lines.append(
            f"| {rid} | {short(text)} | {phase} | {spec_link} | {', '.join(tcs) or '**GAP**'} | {', '.join(other) or '-'} | {LOCAL_STATUS.get(rid, 'local')} |"
        )
    lines += [
        "",
        f"Requirements: {len(reqs)} · without verification: {len(missing)} · unknown requirement references in tests: {len(unknown)}",
        "",
    ]
    if missing:
        lines += ["## Gaps", ""] + [f"- {m}" for m in missing] + [""]

    if "--check" in sys.argv:
        for m in missing:
            print(f"GAP: {m} has no test or eval")
        for tc, rid in unknown:
            print(f"UNKNOWN: {tc} cites {rid}, which is not in the PRD")
        return 1 if (missing or unknown) else 0

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(reqs)} requirements, {len(missing)} gaps, {len(unknown)} unknown refs")
    for m in missing:
        print("  GAP", m)
    for tc, rid in unknown:
        print("  UNKNOWN", tc, rid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
