# Empirical Benchmarks — `skill-toggle v0.4.0`

Reproducible A/B measurements comparing **no tool (all 142 skills live every turn)** vs. **`skill-toggle`** across **5 discovered skill roots** (`antigravity`, `agents`, `claude`, `cursor`, `codex`).

## Methodology

- **Environment:** Linux x86_64, Python 3.14.10, local NVMe storage.
- **Measurement:** `skill-toggle --json` invoked via `subprocess.run` with wall-clock timing (`time.perf_counter`).
- **Token heuristic:** `est_tokens = round(prompt_bytes / 4)` over each unique skill's injected metadata line (`name (path): description\n`).
  - *Scope:* Measures **metadata-only per-turn prompt overhead** (excludes full `SKILL.md` bodies when invoked and excludes plugin-bundled skills).
- **Safety check:** `skill-toggle doctor` executed after every transition to verify `0` dangling symlinks.

---

## 1. A/B Workflow Scenarios (`Without tool` vs. `skill-toggle focus --apply`)

**Baseline (without `skill-toggle`):** `142` unique live skills · `48,098 B` · **`~12,024` est. tokens/turn** · **`~300,600` est. tokens over a 25-turn session**.

| Scenario | Query | Live Skills | Est. Tokens/Turn | Reduction | Est. Saved (25 Turns) | Switch Time | Dangling Links |
|---|---|---:|---:|---:|---:|---:|---:|
| **Single-domain (WebGPU/3D)** | `custom glsl webgpu shader in threejs` | 142 → **12** | 12,024 → **1,106** | **90.8%** | **~272,950 tok** | 164.8 ms | 0 |
| **Multi-domain (Frontend/GSAP)** | `react landing page with gsap scrolltrigger animations` | 142 → **9** | 12,024 → **824** | **93.1%** | **~280,000 tok** | 64.7 ms | 0 |
| **Game-dev (Unreal + Blender)** | `fix unreal niagara particles and blender rigging export` | 142 → **10** | 12,024 → **877** | **92.7%** | **~278,675 tok** | 63.5 ms | 0 |
| **Out-of-domain (Pure Python)** | `debug race condition in python asyncio server` | 142 → **3** | 12,024 → **313** | **97.4%** | **~292,775 tok** | 53.8 ms | 0 |

### Precision Note (Honest Failure Mode)
- On the 3 in-domain scenarios, IDF-weighted matching surfaced the exact right skill families (`threejs-*`, `gsap-*`, `unreal-export`/`ue-niagara-effects`/`blender-export-pipelines`/`blender-character-rigging`).
- On the out-of-domain Python query (with zero Python skills installed), 2 unrelated skills (`blender-geometry-nodes`, `ue-networking-replication`) still matched on rare single description words (`debug`/`server`/`race`) clearing `min_score=4.5`. This is a known target for multi-token corroboration in `v0.5.0`.

---

## 2. Hard Token Budget Mode (`skill-toggle budget`)

| Step / Command | Unique Live | Parked | Metadata Bytes | Est. Tokens/Turn | Saved | Wall Time | Dangling Symlinks |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (`preset save full`) | 142 | 0 | 48,098 B | ~12,024 | 0.0% | 47.7 ms (`status`) / 49.6 ms (`save`) | 0 |
| `budget --max-tokens 6000 --apply` | 109 | 33 | 23,423 B | ~5,856 | **51.5%** | **92.7 ms** | 0 |
| `budget --max-tokens 3000 --apply` | 78 | 64 | 11,789 B | ~2,947 | **75.7%** | **82.3 ms** | 0 |

---

## 3. Lossless Round-Trip Verification

- `preset load full` restored all **142 unique skills / `48,098 B`** (**`match=True`**) in **148.1 ms** with **0** dangling symlinks after all 4 scenario transitions.
- Automated unit suite (`pytest -v`): **8 passed in 0.03s**.

## Reproduce on Your Machine

```bash
skill-toggle preset save full
skill-toggle focus "custom glsl webgpu shader in threejs" --apply
skill-toggle status
skill-toggle preset load full
skill-toggle doctor
```
