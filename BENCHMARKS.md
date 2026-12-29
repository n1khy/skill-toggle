# Empirical Benchmarks — `skill-toggle v0.5.0`

Reproducible A/B measurements comparing **no tool (all 142 skills live every turn)** vs. **`skill-toggle`** across **5 discovered skill roots** (`antigravity`, `agents`, `claude`, `cursor`, `codex`).

## Methodology & Scope (Honest Caveats)

- **Environment:** Linux x86_64, Python 3.14.10, local NVMe storage.
- **Measurement:** `skill-toggle --json` invoked via `subprocess.run` with wall-clock timing (`time.perf_counter`).
- **What IS measured:**
  - Reduction of the **skill metadata index** (`name (path): description\n` per unique live skill).
  - Retrieval precision across 3 in-domain queries + 1 out-of-domain query.
  - Filesystem safety (`0` dangling symlinks) and byte-exact round-trip restore.
- **What is NOT measured (do not overclaim):**
  - This is **not** a 90% total API-bill reduction — prompts also carry system rules, tool schemas, conversation history, prompt caching, and harness truncation caps.
  - Tokens use the `round(bytes / 4)` heuristic (not a model-specific BPE tokenizer; `tiktoken` is not bundled to keep zero runtime dependencies).
  - This does **not** measure LLM task-completion `pass@1` improvement yet.
  - Most harnesses re-scan skill folders on session start/reload, not mid-turn.

---

## 1. A/B Workflow Scenarios (`Without tool` vs. `skill-toggle focus --apply`)

**Baseline (without `skill-toggle`):** `142` unique live skills · `48,098 B` · **`~12,024` est. tokens/turn** · **`~300,600` est. metadata tokens / 25 turns (uncached estimate)**.

| Scenario | Query | Live Skills | Est. Tokens/Turn | Metadata Saved | Est. Saved (25 Turns) | Switch Time | Dangling Links |
|---|---|---:|---:|---:|---:|---:|---:|
| **Single-domain (WebGPU/3D)** | `custom glsl webgpu shader in threejs` | 142 → **12** | 12,024 → **1,106** | **90.8%** | **~272,950 tok** | 167.1 ms | 0 |
| **Multi-domain (Frontend/GSAP)** | `react landing page with gsap scrolltrigger animations` | 142 → **9** | 12,024 → **824** | **93.1%** | **~280,000 tok** | 65.3 ms | 0 |
| **Game-dev (Unreal + Blender)** | `fix unreal niagara particles and blender rigging export` | 142 → **10** | 12,024 → **877** | **92.7%** | **~278,675 tok** | 68.4 ms | 0 |
| **Out-of-domain (Pure Python)** | `debug race condition in python asyncio server` | 142 → **1** | 12,024 → **54** | **99.6%** | **~299,250 tok** | 56.1 ms | 0 |

### Precision Improvement (`v0.4.0` → `v0.5.0`)
- Adding **multi-token corroboration** (requiring a name-token match OR `>= 2` distinct description-token hits) eliminated both out-of-domain false positives (`blender-geometry-nodes`, `ue-networking-replication`): out-of-domain Python query went from `2` false positives → **`0` false positives** (only protected `skill-toggle` remains live).

---

## 2. Lossless Round-Trip & Tests

- `preset load full` restored all **142 unique skills / `48,098 B`** (**`match=True`**) in **152.8 ms** with **0** dangling symlinks after all 4 scenario transitions.
- Automated unit suite (`pytest -v`): **8 passed in 0.04s**.

## Reproduce on Your Machine

```bash
skill-toggle preset save full
skill-toggle focus "custom glsl webgpu shader in threejs" --apply
skill-toggle status
skill-toggle preset load full
skill-toggle doctor
```
