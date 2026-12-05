# C4 Diagrams

| Field | Value |
|-------|-------|
| Status | Draft v0.1 |
| Owner | Platform Eng Lead (interim: Alok Ranjan) |
| Source of truth | [Architecture](../architecture.md) and the [component specs](../../05-components/README.md). The diagrams illustrate them; they do not override them. |
| Last updated | 2026-12-06 |

Interactive, standalone HTML diagrams generated with [Archify](https://github.com/tt-a1i/archify). Open them in a browser to get pan/zoom, dark/light themes and SVG/PNG export.

| Level | Diagram | Scope | Derived from |
|-------|---------|-------|--------------|
| C1 Context | [c1-context.html](c1-context.html) | sopi as one system, with its users and the external systems it calls | [Architecture §3](../architecture.md#3-system-context-c4-level-1), [PRD §3–4](../../01-product/PRD.md) |
| C2 Containers | [c2-containers.html](c2-containers.html) | Deployable services, managed state, the training plane and external APIs | [Architecture §4](../architecture.md#4-containers-c4-level-2) |
| C3 Components | [c3-gateway-components.html](c3-gateway-components.html) | Inside the gateway: the 16-stage request pipeline, grouped into components | [Gateway spec §2](../../05-components/gateway.md), [Cache](../../05-components/cache.md), [Guardrails](../../05-components/guardrails.md) |
| C4 Code | [c4-code.html](c4-code.html) | **Proposed** types for stages, router, policies and arm clients (no code exists yet) | [Gateway spec §3](../../05-components/gateway.md#3-interfaces), [Router spec §2, §6](../../05-components/router.md) |

## Regenerating

The JSON in [src/](src/) is the editable source of each diagram. After editing one, rebuild it from the repository root with the Archify CLI (installed as a Claude Code skill). Write to a scratch folder and copy the HTML back, so build receipts stay out of `docs/`:

```bash
node <archify>/bin/archify.mjs finalize architecture docs/02-architecture/c4/src/c2-containers.architecture.json .archify/c2/c2-containers.html --quality showcase
cp .archify/c2/c2-containers.html docs/02-architecture/c4/
# class diagram: finalize class docs/02-architecture/c4/src/c4-code.class.json .archify/c4/c4-code.html --quality showcase
```

Change a diagram in the same PR as the spec change it reflects. Once `services/gateway` and `packages/sopi-router` exist, regenerate the C4 code diagram from the code instead of the spec.
