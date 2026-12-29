# skill-toggle

![skill-toggle — Lunar Paradox context-budget governor](assets/lunar-cover.jpg)

[![Lunar Paradox](https://img.shields.io/badge/Organization-Lunar_Paradox-0a0e1a?style=for-the-badge&logo=probot&logoColor=d7b886)](https://lunarparadox.com)

**`skills` / `gh skill` install agent skills. `skill-toggle` governs their context budget.**

Universal, zero-dependency, reversible context-budget governor & on-demand skill manager for AI coding agents (**Antigravity, Claude Code, Cursor, Codex, OpenCode**).

Too many installed skills silently burn thousands of tokens every turn and degrade agent focus. `skill-toggle` measures overhead, enforces hard token budgets, saves named presets, and parks unused skills reversibly — **never deleting files**.

## Launch Film (36s · 4K)

[![Watch the skill-toggle launch film on YouTube (Lunar Paradox)](assets/video-poster.jpg)](https://youtu.be/dx13X6d1eYw)

**[Watch on YouTube — Lunar Paradox ↗](https://youtu.be/dx13X6d1eYw)**

## Features

- **Context profiler (`top`):** Ranks the heaviest live skills by estimated tokens/turn.
- **Hard token budget (`budget`):** Parks the heaviest non-kept skills until prompt overhead fits under `--max-tokens`.
- **Context presets (`preset`):** Save and switch between named skill sets (`frontend`, `minimal`, `full`) in milliseconds.
- **Dynamic `SKILL.md` matching (`auto`):** Reads each skill's own frontmatter with zero hardcoded skill lists.
- **Health audit (`doctor --fix`):** Finds duplicate real copies, missing `SKILL.md`, and safely removes dangling symlinks.
- **Multi-harness & safe:** Auto-discovers `~/.gemini/config/skills`, `~/.agents/skills`, `~/.claude/skills`, `~/.cursor/skills`, `~/.codex/skills`, `~/.opencode/skills`; pure Python 3.10+ stdlib; `fcntl` locking with Windows fallback; `--dry-run` & `--json` on every command.

## Measured Results (142 Skills, 5 Harnesses)

![Real A/B benchmark proof from skill-toggle v0.5.0](assets/benchmark-proof.png)

Real A/B dogfood run — **no tool (`142` skills, `~12,024` est. tokens/turn)** vs. **`skill-toggle focus --apply`** (full methodology & failure notes in [BENCHMARKS.md](BENCHMARKS.md)):

| Scenario | Live Skills | Est. Tokens/Turn | Metadata Saved | 25-Turn Savings | Switch Time |
|---|---:|---:|---:|---:|---:|
| WebGPU / Three.js | 142 → 12 | 12,024 → 1,106 | **90.8%** | ~272,950 tok | 167.1 ms |
| Frontend / GSAP | 142 → 9 | 12,024 → 824 | **93.1%** | ~280,000 tok | 65.3 ms |
| Unreal + Blender | 142 → 10 | 12,024 → 877 | **92.7%** | ~278,675 tok | 68.4 ms |
| Out-of-domain Python | 142 → 1 | 12,024 → 54 | **99.6%** | ~299,250 tok | 56.1 ms |
| `preset load full` (restore) | 142 | 12,024 (`48,098 B`) | exact match | — | 152.8 ms |

## Install

```bash
pip install -e .
```

## Usage

```bash
# Overview: roots, live/parked counts, estimated tokens/turn, and plugins
skill-toggle status

# Find the heaviest skills eating your context window
skill-toggle top --limit 10

# Enforce a hard token budget (preview first, then --apply)
skill-toggle budget --max-tokens 3000
skill-toggle budget --max-tokens 3000 --keep my-core-skill --apply

# Save and switch context presets
skill-toggle preset save full
skill-toggle preset load full

# Dynamically match skills from any task description
skill-toggle auto "optimize postgres queries and indexes" --apply

# Audit and fix dangling symlinks / duplicates
skill-toggle doctor
skill-toggle doctor --fix

# Park or restore manually
skill-toggle disable all --dry-run
skill-toggle enable my-skill
```

## Optional Custom Packs

Create `~/.config/skill-toggle/packs.json`:

```json
{
  "game-dev": ["ue-*", "blender-*", "threejs-*"],
  "cloud": ["cloudflare", "wrangler", "workers-*"]
}
```

## Optional Pre-Session Shell Wrapper

```bash
ask-with() {
  local task="$1"; shift
  skill-toggle auto "$task" --apply
  "$@"
}
```

## Caveats

- Most agents scan skill directories at session start or reload. `skill-toggle` updates disk immediately; changes take full effect on the next session reload.
- `skill-toggle` does not modify built-in skills or plugins.

## Ecosystem Links

- **Launch Video (YouTube):** https://youtu.be/dx13X6d1eYw
- **PyPI:** https://pypi.org/project/skill-toggle/
- **News Write-up:** https://lunarparadox.com/news/skill-toggle-context-budget-governor
- **Labs Monograph (`LP-GRAV-11`):** https://labs.lunarparadox.com/skill-toggle-context-governor
- **Product Page:** https://products.lunarparadox.com/skill-toggle-context-governor
- **Organization:** [Lunar Paradox](https://github.com/Lunar-Paradox) · [lunarparadox.com](https://lunarparadox.com)

## License

Apache-2.0 — A component of the [Lunar Paradox](https://lunarparadox.com) applied systems & graphics laboratory. Engineered by [n1khy](https://github.com/n1khy).
