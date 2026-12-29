# Empirical Benchmarks — `skill-toggle v0.3.0`

Reproducible measurement of real multi-harness skill metadata overhead on a Linux developer workstation running **5 discovered skill roots** (`antigravity`, `agents`, `claude`, `cursor`, `codex`) containing **142 unique live skills**.

## Methodology

- **Environment:** Linux x86_64, Python 3.14.10, local NVMe storage.
- **Measurement:** `skill-toggle --json` invoked via `subprocess.run` with wall-clock timing (`time.perf_counter`).
- **Token heuristic:** `est_tokens = round(prompt_bytes / 4)` over each unique skill's injected metadata line (`name (path): description\n`).
  - *Note:* This estimates **metadata-only per-turn prompt overhead** (it excludes full `SKILL.md` bodies when a skill is loaded on demand, and excludes plugin-bundled skills).
  - Exact byte counts vary slightly across machines because absolute directory paths are included in the metadata line.
- **Rollback safety:** Every transition was checked with `skill-toggle doctor` to confirm `0` dangling symlinks created.

## Results (142 Unique Skills, 5 Harnesses)

| Step / Command | Unique Live | Parked | Metadata Bytes | Est. Tokens/Turn | Saved | CLI Wall Time | Dangling Symlinks |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (`preset save full`) | 142 | 0 | 48,098 B | ~12,024 | 0.0% | 47.7 ms (`status`) / 49.6 ms (`save`) | 0 |
| `budget --max-tokens 6000 --apply` | 109 | 33 | 23,423 B | ~5,856 | **51.5%** | **92.7 ms** | 0 |
| `budget --max-tokens 3000 --apply` | 78 | 64 | 11,789 B | ~2,947 | **75.7%** | **82.3 ms** | 0 |
| `preset load full` (restore) | **142** | **0** | **48,098 B** | **~12,024** | 0.0% | **78.1 ms** (128 instances) | 0 |

## Key Findings

1. **Pareto bloat is real:** Parking just **33** of 142 skills (**23.2%**) cut **51.5%** of estimated per-turn metadata overhead (`~12,024` → `~5,856` tokens/turn).
2. **Hard budget enforcement works cleanly:** Setting `--max-tokens 3000` brought overhead down to `~2,947` tokens/turn (**75.7% reduction**) while keeping **78** lighter skills live.
3. **Byte-exact, lossless round-trip:** `preset load full` restored all **128** parked skill instances across 5 harnesses back to the exact baseline (`48,098 B`, `142` unique skills) in **78.1 ms**, with **0** dangling symlinks.
4. **Honest metric caveat:** `saved_percent` is computed from `parked_bytes / (live_bytes + parked_bytes)` using each unique skill's largest path entry, so a parked skill's vault path length can shift the percentage by ~0.1–0.2% compared to pure baseline delta (`(48,098 - 23,423) / 48,098 = 51.3%`).

## Reproduce on Your Machine

```bash
skill-toggle preset save full
skill-toggle status
skill-toggle top --limit 10
skill-toggle budget --max-tokens 6000 --apply
skill-toggle budget --max-tokens 3000 --apply
skill-toggle preset load full
skill-toggle doctor
```
