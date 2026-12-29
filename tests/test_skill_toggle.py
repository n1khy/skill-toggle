from __future__ import annotations

import json
from pathlib import Path

from skill_toggle.cli import (
    discover_roots,
    match_skills,
    parse_skill_md,
    toggle_targets,
)


def make_skill(root: Path, name: str, description: str) -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\nBody.\n",
        encoding="utf-8",
    )
    return d


def test_parse_and_dynamic_auto_match(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    vault_dir = tmp_path / "vault"
    make_skill(skills_dir, "postgres-tuning", "Optimize PostgreSQL queries, indexes, and vacuum.")
    make_skill(skills_dir, "threejs-shaders", "Custom GLSL and WGSL shaders for WebGPU scenes.")
    make_skill(skills_dir, "skill-toggle", "Manage skills on demand.")

    name, desc = parse_skill_md(skills_dir / "postgres-tuning")
    assert name == "postgres-tuning"
    assert "PostgreSQL" in desc

    roots = discover_roots(vault=vault_dir, explicit_roots=[skills_dir])
    matches = match_skills(roots, "help me optimize postgres indexes")
    assert matches and matches[0][1] == "postgres-tuning"

    # Protected skill must never be matched or disabled
    assert match_skills(roots, "skill-toggle") == []

    # Stop words and unrelated tokens must not false-positive
    assert match_skills(roots, "the order2 task2 md1") == []


def test_toggle_round_trip_and_dry_run(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    vault_dir = tmp_path / "vault"
    make_skill(skills_dir, "blender-rigging", "Armatures and IK rigs.")
    make_skill(skills_dir, "skill-toggle", "Protected.")

    roots = discover_roots(vault=vault_dir, explicit_roots=[skills_dir])

    dry = toggle_targets(roots, vault_dir, ["all"], "disable", {}, dry_run=True)
    assert dry["count"] == 1
    assert (skills_dir / "blender-rigging").exists()

    dis = toggle_targets(roots, vault_dir, ["all"], "disable", {}, dry_run=False)
    assert dis["count"] == 1
    assert not (skills_dir / "blender-rigging").exists()
    assert (vault_dir / skills_dir.name / "blender-rigging").exists()
    assert (skills_dir / "skill-toggle").exists()  # protected

    en = toggle_targets(roots, vault_dir, ["blender-rigging"], "enable", {}, dry_run=False)
    assert en["count"] == 1
    assert (skills_dir / "blender-rigging").exists()


def test_custom_pack_matching(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    vault_dir = tmp_path / "vault"
    make_skill(skills_dir, "ue-niagara", "Particle effects.")
    make_skill(skills_dir, "ue-slate", "UI framework.")
    make_skill(skills_dir, "other-tool", "Unrelated.")

    roots = discover_roots(vault=vault_dir, explicit_roots=[skills_dir])
    packs = {"unreal": ["ue-*"]}

    res = toggle_targets(roots, vault_dir, ["unreal"], "disable", packs)
    assert res["count"] == 2
    assert (skills_dir / "other-tool").exists()


def test_symlink_safe_ordering(tmp_path: Path) -> None:
    agents = tmp_path / "agents"
    config = tmp_path / "config"
    vault = tmp_path / "vault"
    make_skill(agents, "sample-skill", "Sample.")
    config.mkdir(parents=True)
    link = config / "sample-skill"
    link.symlink_to(agents / "sample-skill")

    roots = discover_roots(vault=vault, explicit_roots=[config, agents])

    dis = toggle_targets(roots, vault, ["sample-skill"], "disable", {})
    assert dis["count"] == 2
    assert dis["dangling_symlinks"] == {}

    en = toggle_targets(roots, vault, ["sample-skill"], "enable", {})
    assert en["count"] == 2
    assert (config / "sample-skill").exists()
    assert (agents / "sample-skill").exists()


def test_json_cli_status(tmp_path: Path, capsys) -> None:
    from skill_toggle.cli import main

    skills_dir = tmp_path / "skills"
    vault_dir = tmp_path / "vault"
    make_skill(skills_dir, "alpha", "Alpha skill.")

    rc = main(["--json", "--vault", str(vault_dir), "--root", str(skills_dir), "status"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["roots"][0]["live"] == 1
    assert out["roots"][0]["parked"] == 0
