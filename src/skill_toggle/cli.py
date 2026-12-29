"""
Universal, reversible on-demand skill manager & context-budget governor for AI coding agents.

Auto-discovers installed skill roots across harnesses, parses each skill's
SKILL.md frontmatter dynamically, measures per-turn token overhead, enforces
hard token budgets, saves/loads context presets, and diagnoses broken links.
Zero external dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

try:
    import fcntl  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None

PROTECTED_SKILLS = frozenset({"skill-toggle"})
MAX_SKILL_MD_BYTES = 65_536

DEFAULT_ROOT_CANDIDATES: Tuple[Tuple[str, str], ...] = (
    ("antigravity", ".gemini/config/skills"),
    ("agents", ".agents/skills"),
    ("claude", ".claude/skills"),
    ("cursor", ".cursor/skills"),
    ("codex", ".codex/skills"),
    ("opencode", ".opencode/skills"),
)

DEFAULT_PLUGIN_DIRS: Tuple[str, ...] = (
    ".gemini/config/plugins",
)

STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for",
    "from", "get", "has", "have", "how", "i", "in", "into", "is", "it",
    "its", "me", "my", "need", "new", "not", "of", "on", "or", "our",
    "out", "run", "set", "skill", "skills", "some", "that", "the", "their",
    "this", "to", "use", "used", "using", "want", "when", "with", "you",
    "your", "all", "any", "but", "only", "also", "more", "than", "then",
})

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._+-]*")
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
SAFE_PRESET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


@dataclass(frozen=True)
class SkillRoot:
    label: str
    live_dir: Path
    parked_dir: Path


@dataclass(frozen=True)
class SkillMeta:
    name: str
    description: str
    root_label: str
    state: str  # "live" or "parked"
    path: Path
    is_symlink: bool
    has_skill_md: bool
    prompt_bytes: int


def default_vault_dir(home: Path) -> Path:
    env = os.environ.get("SKILL_TOGGLE_VAULT")
    if env:
        return Path(env).expanduser()
    return home / ".skill-toggle" / "parked"


def default_presets_dir(vault: Path) -> Path:
    return vault.parent / "presets"


def discover_roots(
    home: Optional[Path] = None,
    vault: Optional[Path] = None,
    explicit_roots: Optional[Sequence[Path]] = None,
) -> List[SkillRoot]:
    base_home = home or Path.home()
    vault_root = vault or default_vault_dir(base_home)

    if explicit_roots:
        return [
            SkillRoot(
                label=p.name or f"root-{idx}",
                live_dir=p,
                parked_dir=vault_root / (p.name or f"root-{idx}"),
            )
            for idx, p in enumerate(explicit_roots)
        ]

    env_roots = os.environ.get("SKILL_TOGGLE_ROOTS")
    if env_roots:
        paths = [Path(item).expanduser() for item in env_roots.split(os.pathsep) if item.strip()]
        return [
            SkillRoot(
                label=f"custom-{idx}-{p.name}",
                live_dir=p,
                parked_dir=vault_root / f"custom-{idx}-{p.name}",
            )
            for idx, p in enumerate(paths)
        ]

    roots: List[SkillRoot] = []
    for label, rel in DEFAULT_ROOT_CANDIDATES:
        live = base_home / rel
        parked = vault_root / label
        if live.exists() or parked.exists():
            roots.append(SkillRoot(label=label, live_dir=live, parked_dir=parked))
    return roots


def load_custom_packs(home: Optional[Path] = None) -> Dict[str, List[str]]:
    base_home = home or Path.home()
    env_cfg = os.environ.get("SKILL_TOGGLE_PACKS")
    cfg = Path(env_cfg).expanduser() if env_cfg else (
        base_home / ".config" / "skill-toggle" / "packs.json"
    )
    if not cfg.is_file():
        return {}
    try:
        raw = json.loads(cfg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    packs: Dict[str, List[str]] = {}
    for key, val in raw.items():
        if isinstance(key, str) and isinstance(val, list):
            packs[key] = [str(item) for item in val if isinstance(item, str)]
    return packs


def parse_skill_md(skill_dir: Path) -> Tuple[str, str, bool, int]:
    """Return (name, description, has_skill_md, estimated_prompt_bytes)."""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return skill_dir.name, "", False, len(skill_dir.name.encode("utf-8"))
    try:
        with skill_md.open("r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read(MAX_SKILL_MD_BYTES)
    except OSError:
        return skill_dir.name, "", False, len(skill_dir.name.encode("utf-8"))

    name = skill_dir.name
    description = ""
    match = FRONTMATTER_RE.match(text)
    if match:
        for line in match.group(1).splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k = k.strip().lower()
            v = v.strip().strip('"').strip("'")
            if k == "name" and v:
                name = v
            elif k == "description" and v:
                description = v

    prompt_line = f"{name} ({skill_dir}): {description}\n"
    return name, description, True, len(prompt_line.encode("utf-8"))


def list_entries(directory: Path) -> List[Path]:
    if not directory.exists():
        return []
    return sorted(e for e in directory.iterdir() if e.is_symlink() or e.is_dir())


def scan_skills(roots: Sequence[SkillRoot]) -> List[SkillMeta]:
    skills: List[SkillMeta] = []
    for root in roots:
        for state, directory in (("live", root.live_dir), ("parked", root.parked_dir)):
            for entry in list_entries(directory):
                if entry.is_symlink() and not entry.exists():
                    name, desc, has_md, p_bytes = entry.name, "", False, 0
                else:
                    name, desc, has_md, p_bytes = parse_skill_md(entry)
                skills.append(
                    SkillMeta(
                        name=entry.name or name,
                        description=desc,
                        root_label=root.label,
                        state=state,
                        path=entry,
                        is_symlink=entry.is_symlink(),
                        has_skill_md=has_md,
                        prompt_bytes=p_bytes,
                    )
                )
    return skills


def unique_live_weights(roots: Sequence[SkillRoot]) -> Dict[str, int]:
    """Map each unique live skill name to its largest estimated prompt_bytes."""
    live_by_name: Dict[str, int] = {}
    for s in scan_skills(roots):
        if s.state != "live":
            continue
        if s.is_symlink and not s.path.exists():
            continue
        live_by_name[s.name] = max(live_by_name.get(s.name, 0), s.prompt_bytes)
    return live_by_name


def estimate_context_metrics(roots: Sequence[SkillRoot]) -> Dict[str, object]:
    """Estimate per-turn system-prompt overhead across unique live vs. parked skills."""
    live_by_name: Dict[str, int] = {}
    parked_by_name: Dict[str, int] = {}

    for s in scan_skills(roots):
        if s.is_symlink and not s.path.exists():
            continue
        if s.state == "live":
            live_by_name[s.name] = max(live_by_name.get(s.name, 0), s.prompt_bytes)
        else:
            parked_by_name[s.name] = max(parked_by_name.get(s.name, 0), s.prompt_bytes)

    live_bytes = sum(live_by_name.values())
    parked_bytes = sum(
        b for name, b in parked_by_name.items() if name not in live_by_name
    )
    total_bytes = live_bytes + parked_bytes
    saved_pct = round((parked_bytes / total_bytes) * 100.0, 1) if total_bytes > 0 else 0.0

    return {
        "unique_live": len(live_by_name),
        "unique_parked": len([n for n in parked_by_name if n not in live_by_name]),
        "live_bytes": live_bytes,
        "parked_bytes": parked_bytes,
        "est_live_tokens": round(live_bytes / 4),
        "est_parked_tokens": round(parked_bytes / 4),
        "saved_percent": saved_pct,
    }


def top_heaviest_skills(roots: Sequence[SkillRoot], limit: int = 15) -> List[Dict[str, object]]:
    live = unique_live_weights(roots)
    ranked = sorted(live.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [
        {"name": name, "bytes": b, "est_tokens": round(b / 4)}
        for name, b in ranked
    ]


def plan_budget_parks(
    roots: Sequence[SkillRoot],
    max_tokens: int,
    keep: Sequence[str] = (),
) -> Dict[str, object]:
    """Select heaviest non-protected, non-kept live skills to park until under max_tokens."""
    if max_tokens < 0:
        raise ValueError("max_tokens must be >= 0")

    keep_set = set(PROTECTED_SKILLS) | set(keep)
    live = unique_live_weights(roots)
    current_bytes = sum(live.values())
    target_bytes = max_tokens * 4

    to_park: List[Dict[str, object]] = []
    if current_bytes > target_bytes:
        candidates = [
            (name, b) for name, b in live.items() if name not in keep_set
        ]
        # Park heaviest first to reach budget with the fewest disabled skills
        candidates.sort(key=lambda kv: (-kv[1], kv[0]))
        for name, b in candidates:
            if current_bytes <= target_bytes:
                break
            to_park.append({"name": name, "bytes": b, "est_tokens": round(b / 4)})
            current_bytes -= b

    return {
        "max_tokens": max_tokens,
        "est_tokens_before": round(sum(live.values()) / 4),
        "est_tokens_after": round(current_bytes / 4),
        "fits_budget": current_bytes <= target_bytes,
        "to_park": to_park,
    }


def tokenize(text: str) -> List[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if len(t) >= 2 and t not in STOP_WORDS]


def score_skill_match(query_tokens: Sequence[str], skill_name: str, description: str) -> int:
    if not query_tokens:
        return 0
    name_tokens = set(tokenize(skill_name.replace("-", " ").replace("_", " ")))
    desc_tokens = set(tokenize(description))
    score = 0
    seen = set()
    for qt in query_tokens:
        if qt in seen:
            continue
        seen.add(qt)
        if qt in name_tokens:
            score += 4
        elif qt in desc_tokens:
            score += 1
    return score


def match_skills(
    roots: Sequence[SkillRoot],
    query: str,
    min_score: float = 4.5,
    limit: int = 12,
    relative_cutoff: float = 0.35,
) -> List[Tuple[int, str]]:
    """Rank skills dynamically using name boost + IDF-weighted description overlap."""
    import math

    query_tokens = tokenize(query)
    if not query_tokens:
        return []

    skills = [
        s for s in scan_skills(roots)
        if s.name not in PROTECTED_SKILLS and not (s.is_symlink and not s.path.exists())
    ]
    if not skills:
        return []

    # Deduplicate by skill name (prefer richer description)
    by_name: Dict[str, str] = {}
    for s in skills:
        prev = by_name.get(s.name, "")
        if len(s.description) >= len(prev):
            by_name[s.name] = s.description

    # Document frequency for simple IDF weighting (rare tokens matter more)
    doc_count = len(by_name)
    df: Dict[str, int] = defaultdict(int)
    name_tok_map: Dict[str, set] = {}
    desc_tok_map: Dict[str, set] = {}
    for name, desc in by_name.items():
        nt = set(tokenize(name.replace("-", " ").replace("_", " ")))
        dt = set(tokenize(desc))
        name_tok_map[name] = nt
        desc_tok_map[name] = dt
        for tok in nt | dt:
            df[tok] += 1

    unique_qt = list(dict.fromkeys(query_tokens))
    scored: List[Tuple[float, str]] = []
    for name in by_name:
        nt = name_tok_map[name]
        dt = desc_tok_map[name]
        name_hits = 0
        desc_hits = 0
        raw = 0.0
        for qt in unique_qt:
            idf = math.log((doc_count + 1.0) / (df.get(qt, 0) + 1.0)) + 1.0
            if qt in nt:
                name_hits += 1
                raw += 3.0 * idf
            elif qt in dt:
                desc_hits += 1
                raw += 1.0 * idf
        # Multi-token corroboration: require a name match OR >=2 distinct description hits
        if name_hits == 0 and desc_hits < 2:
            continue
        if raw >= min_score:
            scored.append((raw, name))

    if not scored:
        return []

    scored.sort(key=lambda kv: (-kv[0], kv[1]))
    top_score = scored[0][0]
    floor = max(min_score, top_score * relative_cutoff)
    filtered = [(round(sc, 1), name) for sc, name in scored if sc >= floor][:limit]
    return filtered  # type: ignore[return-value]


def matches_pattern(name: str, patterns: Sequence[str]) -> bool:
    for pat in patterns:
        if pat.endswith("*"):
            if name.startswith(pat[:-1]):
                return True
        elif pat.endswith("-"):
            if name.startswith(pat):
                return True
        elif name == pat:
            return True
    return False


def resolve_target_entries(
    target: str,
    directory: Path,
    custom_packs: Dict[str, List[str]],
) -> List[Path]:
    entries = list_entries(directory)
    if target == "all":
        return [e for e in entries if e.name not in PROTECTED_SKILLS]
    if target in custom_packs:
        pats = custom_packs[target]
        return [e for e in entries if matches_pattern(e.name, pats) and e.name not in PROTECTED_SKILLS]
    return [e for e in entries if e.name == target and e.name not in PROTECTED_SKILLS]


def move_entry(src: Path, dst: Path, dry_run: bool) -> bool:
    if dst.exists() or dst.is_symlink():
        return False
    if dry_run:
        return True
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return True


def count_dangling(directory: Path) -> int:
    if not directory.exists():
        return 0
    return sum(1 for e in directory.iterdir() if e.is_symlink() and not e.exists())


def run_doctor(roots: Sequence[SkillRoot], fix: bool = False) -> Dict[str, object]:
    dangling_links: List[str] = []
    removed_links: List[str] = []
    missing_md: List[str] = []
    real_copies: Dict[str, List[str]] = defaultdict(list)

    for root in roots:
        if not root.live_dir.exists():
            continue
        for entry in list_entries(root.live_dir):
            if entry.is_symlink() and not entry.exists():
                dangling_links.append(str(entry))
                if fix:
                    try:
                        entry.unlink()
                        removed_links.append(str(entry))
                    except OSError:
                        pass
                continue
            if not entry.is_symlink():
                real_copies[entry.name].append(root.label)
            if not (entry / "SKILL.md").is_file():
                missing_md.append(f"{root.label}:{entry.name}")

    duplicate_real = {
        name: labels for name, labels in sorted(real_copies.items()) if len(labels) > 1
    }
    return {
        "dangling_symlinks": dangling_links,
        "removed_symlinks": removed_links,
        "missing_skill_md": missing_md,
        "duplicate_real_copies": duplicate_real,
        "fixed": fix,
    }


def plugin_summary(home: Path) -> Tuple[int, List[Tuple[str, int]]]:
    items: List[Tuple[str, int]] = []
    total = 0
    for rel in DEFAULT_PLUGIN_DIRS:
        p_root = home / rel
        if not p_root.exists():
            continue
        for p in sorted(p_root.iterdir()):
            if not p.is_dir():
                continue
            sdir = p / "skills"
            cnt = len(list_entries(sdir)) if sdir.exists() else 0
            if cnt:
                total += cnt
                items.append((p.name, cnt))
    items.sort(key=lambda x: -x[1])
    return total, items


@contextmanager
def vault_lock(vault: Path) -> Iterator[None]:
    vault.mkdir(parents=True, exist_ok=True)
    lock_path = vault / ".lock"
    with lock_path.open("w", encoding="utf-8") as fh:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def toggle_targets(
    roots: Sequence[SkillRoot],
    vault: Path,
    targets: Sequence[str],
    direction: str,
    custom_packs: Dict[str, List[str]],
    dry_run: bool = False,
) -> Dict[str, object]:
    moved: List[Dict[str, str]] = []
    ordered = list(roots) if direction == "disable" else list(reversed(roots))

    with vault_lock(vault):
        for target in targets:
            for root in ordered:
                src_dir = root.live_dir if direction == "disable" else root.parked_dir
                dst_dir = root.parked_dir if direction == "disable" else root.live_dir
                for entry in resolve_target_entries(target, src_dir, custom_packs):
                    if move_entry(entry, dst_dir / entry.name, dry_run=dry_run):
                        moved.append({"root": root.label, "skill": entry.name})

    dangling = {
        root.label: count_dangling(root.live_dir)
        for root in roots
        if count_dangling(root.live_dir) > 0
    } if not dry_run else {}

    return {
        "action": direction,
        "targets": list(targets),
        "dry_run": dry_run,
        "count": len(moved),
        "moved": moved,
        "dangling_symlinks": dangling,
    }


def _preset_path(presets_dir: Path, name: str) -> Path:
    if not SAFE_PRESET_RE.match(name):
        raise ValueError(f"Invalid preset name: {name!r}")
    return presets_dir / f"{name}.json"


def save_preset(roots: Sequence[SkillRoot], presets_dir: Path, name: str) -> Dict[str, object]:
    path = _preset_path(presets_dir, name)
    presets_dir.mkdir(parents=True, exist_ok=True)
    live_names = sorted(unique_live_weights(roots).keys())
    data = {"name": name, "live_skills": live_names}
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return {"saved": name, "path": str(path), "count": len(live_names)}


def list_presets(presets_dir: Path) -> List[Dict[str, object]]:
    if not presets_dir.exists():
        return []
    out: List[Dict[str, object]] = []
    for p in sorted(presets_dir.glob("*.json")):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            skills = raw.get("live_skills", [])
            if isinstance(skills, list):
                out.append({"name": p.stem, "count": len(skills)})
        except (OSError, json.JSONDecodeError):
            continue
    return out


def load_preset(
    roots: Sequence[SkillRoot],
    vault: Path,
    presets_dir: Path,
    name: str,
    custom_packs: Dict[str, List[str]],
    dry_run: bool = False,
) -> Dict[str, object]:
    path = _preset_path(presets_dir, name)
    if not path.is_file():
        raise FileNotFoundError(f"Preset not found: {name!r}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    desired = set(raw.get("live_skills", [])) | set(PROTECTED_SKILLS)

    current_live = set(unique_live_weights(roots).keys())
    to_disable = sorted(current_live - desired)
    to_enable = sorted(desired - current_live)

    dis_res = toggle_targets(roots, vault, to_disable, "disable", custom_packs, dry_run=dry_run)
    en_res = toggle_targets(roots, vault, to_enable, "enable", custom_packs, dry_run=dry_run)
    return {
        "preset": name,
        "dry_run": dry_run,
        "parked_count": dis_res["count"],
        "enabled_count": en_res["count"],
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skill-toggle",
        description="Universal context-budget governor & on-demand skill manager for AI coding agents.",
    )
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    parser.add_argument("--vault", type=Path, help="Override parked vault directory")
    parser.add_argument(
        "--root",
        action="append",
        dest="roots",
        type=Path,
        help="Explicit skill root directory (repeatable)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_status = sub.add_parser("status", help="Show roots, live/parked counts, estimated tokens, and plugins")
    p_status.set_defaults(cmd="status")

    p_top = sub.add_parser("top", help="Rank the heaviest live skills by estimated tokens/turn")
    p_top.add_argument("--limit", type=int, default=15)
    p_top.set_defaults(cmd="top")

    p_budget = sub.add_parser("budget", help="Park heaviest skills to fit under a token budget")
    p_budget.add_argument("--max-tokens", type=int, required=True)
    p_budget.add_argument("--keep", action="append", default=[], help="Skill name to always keep live")
    p_budget.add_argument("--apply", action="store_true", help="Park selected skills to meet budget")
    p_budget.add_argument("--dry-run", action="store_true")
    p_budget.set_defaults(cmd="budget")

    p_preset = sub.add_parser("preset", help="Save, list, or load named context presets")
    p_preset.add_argument("action", choices=["save", "list", "load"])
    p_preset.add_argument("name", nargs="?")
    p_preset.add_argument("--dry-run", action="store_true")
    p_preset.set_defaults(cmd="preset")

    p_list = sub.add_parser("list", help="List discovered skills (live and parked)")
    p_list.add_argument("--state", choices=["live", "parked", "all"], default="all")
    p_list.set_defaults(cmd="list")

    p_en = sub.add_parser("enable", help="Enable one or more skills, custom packs, or 'all'")
    p_en.add_argument("targets", nargs="+")
    p_en.add_argument("--dry-run", action="store_true")
    p_en.set_defaults(cmd="enable")

    p_dis = sub.add_parser("disable", help="Park one or more skills, custom packs, or 'all'")
    p_dis.add_argument("targets", nargs="+")
    p_dis.add_argument("--dry-run", action="store_true")
    p_dis.set_defaults(cmd="disable")

    p_auto = sub.add_parser("auto", help="Match skills dynamically via SKILL.md frontmatter")
    p_auto.add_argument("text", nargs="+")
    p_auto.add_argument("--apply", action="store_true", help="Enable matched skills")
    p_auto.add_argument("--min-score", type=float, default=4.5)
    p_auto.add_argument("--limit", type=int, default=12)
    p_auto.add_argument("--dry-run", action="store_true")
    p_auto.set_defaults(cmd="auto")

    p_focus = sub.add_parser("focus", help="Keep ONLY skills matching a task live and park the rest")
    p_focus.add_argument("text", nargs="+")
    p_focus.add_argument("--keep", action="append", default=[], help="Extra skill name to keep live")
    p_focus.add_argument("--min-score", type=float, default=4.5)
    p_focus.add_argument("--limit", type=int, default=12)
    p_focus.add_argument("--apply", action="store_true", help="Apply focus mode (otherwise preview)")
    p_focus.add_argument("--dry-run", action="store_true")
    p_focus.set_defaults(cmd="focus")

    p_doc = sub.add_parser("doctor", help="Audit dangling symlinks, duplicate real copies, and missing SKILL.md")
    p_doc.add_argument("--fix", action="store_true", help="Safely remove dangling symlinks")
    p_doc.set_defaults(cmd="doctor")

    args = parser.parse_args(argv)
    home = Path.home()
    vault = args.vault.expanduser() if args.vault else default_vault_dir(home)
    presets_dir = default_presets_dir(vault)
    roots = discover_roots(home=home, vault=vault, explicit_roots=args.roots)
    custom_packs = load_custom_packs(home=home)

    if args.cmd == "status":
        rows = []
        for root in roots:
            rows.append({
                "root": root.label,
                "path": str(root.live_dir),
                "live": len(list_entries(root.live_dir)),
                "parked": len(list_entries(root.parked_dir)),
                "dangling": count_dangling(root.live_dir),
            })
        ctx = estimate_context_metrics(roots)
        p_total, p_items = plugin_summary(home)
        payload = {
            "vault": str(vault),
            "roots": rows,
            "context_estimate": ctx,
            "custom_packs": sorted(custom_packs.keys()),
            "plugins": {"total_skills": p_total, "count": len(p_items), "top": p_items[:6]},
        }
        if args.json:
            print(json.dumps(payload, indent=2))
            return 0
        print(f"Vault: {vault}")
        print("\nRoots:")
        for r in rows:
            warn = f" | dangling: {r['dangling']}" if r["dangling"] else ""
            print(f"  {r['root']:12s} | live: {r['live']:3d} | parked: {r['parked']:3d}{warn}")
        print(
            f"\nEstimated prompt overhead (unique live): "
            f"~{ctx['est_live_tokens']:,} tokens/turn ({ctx['unique_live']} skills, {ctx['live_bytes']:,} B)"
        )
        if ctx["unique_parked"]:
            print(
                f"  Parked savings: ~{ctx['est_parked_tokens']:,} tokens/turn "
                f"({ctx['saved_percent']}% of tracked skill metadata)"
            )
        if custom_packs:
            print(f"\nCustom packs: {', '.join(sorted(custom_packs))}")
        if p_total:
            top = ", ".join(f"{n}:{c}" for n, c in p_items[:6])
            print(f"\nPlugins (read-only): {p_total} skills across {len(p_items)} plugins")
            print(f"  Heaviest: {top}")
        return 0

    if args.cmd == "top":
        rows = top_heaviest_skills(roots, limit=args.limit)
        if args.json:
            print(json.dumps(rows, indent=2))
            return 0
        print(f"Top {len(rows)} heaviest live skills (estimated tokens/turn):")
        for item in rows:
            print(f"  ~{item['est_tokens']:4d} tok  ({item['bytes']:5d} B)  {item['name']}")
        return 0

    if args.cmd == "budget":
        plan = plan_budget_parks(roots, max_tokens=args.max_tokens, keep=args.keep)
        if args.apply and plan["to_park"]:
            names = [item["name"] for item in plan["to_park"]]  # type: ignore[index]
            plan["applied"] = toggle_targets(
                roots, vault, names, "disable", custom_packs, dry_run=args.dry_run
            )
        if args.json:
            print(json.dumps(plan, indent=2))
            return 0
        print(
            f"Budget: ~{plan['max_tokens']:,} tokens | "
            f"Before: ~{plan['est_tokens_before']:,} | "
            f"After: ~{plan['est_tokens_after']:,} | "
            f"Fits: {'YES' if plan['fits_budget'] else 'NO'}"
        )
        to_park = plan["to_park"]  # type: ignore[assignment]
        if not to_park:
            print("Already within budget.")
            return 0
        print(f"Skills to park ({len(to_park)}):")
        for item in to_park[:20]:
            print(f"  ~{item['est_tokens']:4d} tok  {item['name']}")
        if len(to_park) > 20:
            print(f"  ... ({len(to_park) - 20} more)")
        if args.apply:
            prefix = "[dry-run] " if args.dry_run else ""
            applied = plan["applied"]  # type: ignore[index]
            print(f"{prefix}Parked {applied['count']} skill instance(s).")  # type: ignore[index]
        return 0

    if args.cmd == "preset":
        if args.action == "list":
            items = list_presets(presets_dir)
            if args.json:
                print(json.dumps(items, indent=2))
                return 0
            if not items:
                print("No presets saved yet.")
                return 0
            for item in items:
                print(f"  {item['name']:24s} ({item['count']} live skills)")
            return 0
        if not args.name:
            parser.error("preset name is required for save/load")
        if args.action == "save":
            res = save_preset(roots, presets_dir, args.name)
            print(json.dumps(res, indent=2) if args.json else f"Saved preset '{res['saved']}' ({res['count']} live skills).")
            return 0
        res = load_preset(roots, vault, presets_dir, args.name, custom_packs, dry_run=args.dry_run)
        if args.json:
            print(json.dumps(res, indent=2))
            return 0
        prefix = "[dry-run] " if args.dry_run else ""
        print(f"{prefix}Loaded preset '{res['preset']}': enabled {res['enabled_count']}, parked {res['parked_count']}.")
        return 0

    if args.cmd == "list":
        skills = [s for s in scan_skills(roots) if args.state == "all" or s.state == args.state]
        if args.json:
            print(json.dumps([
                {"name": s.name, "state": s.state, "root": s.root_label, "symlink": s.is_symlink, "prompt_bytes": s.prompt_bytes}
                for s in skills
            ], indent=2))
            return 0
        for s in skills:
            sym = " (symlink)" if s.is_symlink else ""
            print(f"  [{s.state:6s}] {s.root_label:12s} {s.name}{sym}")
        return 0

    if args.cmd in ("enable", "disable"):
        result = toggle_targets(roots, vault, args.targets, args.cmd, custom_packs, dry_run=args.dry_run)
        if args.json:
            print(json.dumps(result, indent=2))
            return 0
        verb = ("Would enable" if args.cmd == "enable" else "Would park") if args.dry_run else (
            "Enabled" if args.cmd == "enable" else "Parked"
        )
        prefix = "[dry-run] " if args.dry_run else ""
        print(f"{prefix}{verb} {result['count']} skill instance(s).")
        if result["dangling_symlinks"]:
            print(f"Warning: dangling symlinks detected: {result['dangling_symlinks']}")
        return 0

    if args.cmd == "auto":
        query = " ".join(args.text)
        matches = match_skills(roots, query, min_score=args.min_score, limit=args.limit)
        payload = {
            "query": query,
            "matches": [{"score": sc, "name": nm} for sc, nm in matches],
        }
        if args.apply and matches:
            names = [nm for _, nm in matches]
            payload["applied"] = toggle_targets(
                roots, vault, names, "enable", custom_packs, dry_run=args.dry_run
            )
        if args.json:
            print(json.dumps(payload, indent=2))
            return 0
        if not matches:
            print("No matching skills found.")
            return 0
        print("Matched skills:")
        for sc, nm in matches:
            print(f"  {nm:36s} (score {sc})")
        if args.apply:
            applied = payload["applied"]  # type: ignore[index]
            prefix = "[dry-run] " if args.dry_run else ""
            print(f"{prefix}Enabled {applied['count']} matched skill instance(s).")  # type: ignore[index]
        return 0

    if args.cmd == "focus":
        query = " ".join(args.text)
        matches = match_skills(roots, query, min_score=args.min_score, limit=args.limit)
        desired = {nm for _, nm in matches} | set(args.keep) | set(PROTECTED_SKILLS)
        current_live = set(unique_live_weights(roots).keys())
        to_park = sorted(current_live - desired)
        to_enable = sorted(desired - current_live)
        payload = {
            "query": query,
            "matched": [{"score": sc, "name": nm} for sc, nm in matches],
            "keep": sorted(desired),
            "park_count": len(to_park),
            "enable_count": len(to_enable),
        }
        if args.apply:
            dis_res = toggle_targets(roots, vault, to_park, "disable", custom_packs, dry_run=args.dry_run)
            en_res = toggle_targets(roots, vault, to_enable, "enable", custom_packs, dry_run=args.dry_run)
            payload["applied"] = {
                "dry_run": args.dry_run,
                "parked_instances": dis_res["count"],
                "enabled_instances": en_res["count"],
            }
        if args.json:
            print(json.dumps(payload, indent=2))
            return 0
        print(f"Focus query: {query}")
        print(f"Keeping live ({len(desired)}): {', '.join(sorted(desired))}")
        print(f"Would park {len(to_park)} unique skill(s), enable {len(to_enable)} unique skill(s).")
        if args.apply:
            ap = payload["applied"]  # type: ignore[index]
            prefix = "[dry-run] " if args.dry_run else ""
            print(f"{prefix}Parked {ap['parked_instances']} instance(s), enabled {ap['enabled_instances']} instance(s).")  # type: ignore[index]
        return 0

    if args.cmd == "doctor":
        report = run_doctor(roots, fix=args.fix)
        if args.json:
            print(json.dumps(report, indent=2))
            return 0
        dangling = report["dangling_symlinks"]  # type: ignore[assignment]
        removed = report["removed_symlinks"]  # type: ignore[assignment]
        missing = report["missing_skill_md"]  # type: ignore[assignment]
        dups = report["duplicate_real_copies"]  # type: ignore[assignment]
        print(f"Dangling symlinks : {len(dangling)}" + (f" (removed {len(removed)})" if args.fix else ""))
        for item in dangling[:10]:
            print(f"  - {item}")
        print(f"Duplicate copies  : {len(dups)}")
        for name, labels in list(dups.items())[:10]:
            print(f"  - {name}: {', '.join(labels)}")
        print(f"Missing SKILL.md  : {len(missing)}")
        for item in missing[:10]:
            print(f"  - {item}")
        if not dangling and not dups and not missing:
            print("\nAll skill roots look healthy.")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
