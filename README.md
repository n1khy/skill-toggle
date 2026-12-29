# skill-toggle

Universal, zero-dependency, reversible on-demand skill manager for AI coding agents (**Antigravity, Claude Code, Cursor, Codex, OpenCode**).

Too many installed skills overflow your agent's context window and waste tokens every turn. `skill-toggle` parks unused skills in a local vault and enables only the ones a task needs — **never deleting files** and **working with any skill on any machine**.

## Features

- **Zero hardcoded skill lists:** Reads each skill's own `SKILL.md` frontmatter (`name` + `description`) dynamically to match tasks.
- **Multi-harness auto-discovery:** Automatically detects whichever roots exist (`~/.gemini/config/skills`, `~/.agents/skills`, `~/.claude/skills`, `~/.cursor/skills`, `~/.codex/skills`, `~/.opencode/skills`) — or pass `--root` / `SKILL_TOGGLE_ROOTS`.
- **Reversible & safe:** Moves between live roots and `~/.skill-toggle/parked/` with `fcntl` file locking, symlink-safe ordering, dangling-symlink checks, and `--dry-run`.
- **Agent-friendly:** Add `--json` to any command for structured output.
- **Optional custom packs:** Define your own pack globs in `~/.config/skill-toggle/packs.json`.
- **Pure Python 3.10+ stdlib** — zero runtime dependencies.

## Install

```bash
pip install -e .
```

## Usage

```bash
# Show discovered roots, live/parked counts, estimated tokens/turn, and plugins
skill-toggle status

# Audit dangling symlinks, duplicate real copies, and missing SKILL.md
skill-toggle doctor
skill-toggle doctor --fix    # safely removes dangling symlinks only

# List all discovered skills (live and parked)
skill-toggle list

# Dynamically match skills from any task description using SKILL.md metadata
skill-toggle auto "optimize postgres queries and indexes"
skill-toggle auto "optimize postgres queries and indexes" --apply

# Park or restore specific skills, custom packs, or all non-protected skills
skill-toggle disable all --dry-run
skill-toggle disable my-heavy-skill
skill-toggle enable my-heavy-skill

# Structured output for scripts / agents
skill-toggle --json status
```

## Optional Pre-Session Shell Wrapper

If you want automatic pack activation before launching a CLI agent:

```bash
# Example helper in ~/.bashrc or ~/.zshrc
ask-with() {
  local task="$1"; shift
  skill-toggle auto "$task" --apply
  "$@"
}
```

## Custom Packs (Optional)

Create `~/.config/skill-toggle/packs.json`:

```json
{
  "game-dev": ["ue-*", "blender-*", "threejs-*"],
  "cloud": ["cloudflare", "wrangler", "workers-*"]
}
```

Then run `skill-toggle disable game-dev` or `skill-toggle enable game-dev`.

## Caveats

- Most agents scan skill directories at session start or reload. `skill-toggle` updates disk immediately; newly enabled/parked skills take full effect on the next session reload.
- `skill-toggle` does not modify built-in skills or plugins.

## Development

```bash
pytest -v
```

## License

Apache-2.0
