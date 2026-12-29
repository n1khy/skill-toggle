from __future__ import annotations

import json
from pathlib import Path

from skill_toggle.cli import (
    discover_roots,
    estimate_context_metrics,
    list_presets,
    load_preset,
    match_skills,
    parse_skill_md,
    plan_budget_parks,
    run_doctor,
    save_preset,
    toggle_targets,
    top_heaviest_skills,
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

    name, desc, has_md, p_bytes = parse_skill_md(skills_dir / "postgres-tuning")
    assert name == "postgres-tuning"
    assert "PostgreSQL" in desc
    assert has_md is True
    assert p_bytes > 0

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
    assert out["context_estimate"]["unique_live"] == 1


def test_context_metrics_and_doctor(tmp_path: Path) -> None:
    skills_a = tmp_path / "a"
    skills_b = tmp_path / "b"
    vault = tmp_path / "vault"
    make_skill(skills_a, "shared-dup", "Duplicate skill across roots.")
    make_skill(skills_b, "shared-dup", "Duplicate skill across roots.")
    make_skill(skills_a, "heavy-one", "A long description explaining how to work with heavy assets and pipelines.")
    (skills_a / "missing-md").mkdir(parents=True)

    dead_link = skills_a / "dead-link"
    dead_link.symlink_to(tmp_path / "does-not-exist")

    roots = discover_roots(vault=vault, explicit_roots=[skills_a, skills_b])

    before = estimate_context_metrics(roots)
    assert before["unique_live"] == 3
    assert before["est_live_tokens"] > 0

    toggle_targets(roots, vault, ["heavy-one"], "disable", {})
    after = estimate_context_metrics(roots)
    assert after["unique_parked"] == 1
    assert after["saved_percent"] > 0

    report = run_doctor(roots, fix=False)
    assert str(dead_link) in report["dangling_symlinks"]
    assert "shared-dup" in report["duplicate_real_copies"]
    assert "a:missing-md" in report["missing_skill_md"]

    fixed = run_doctor(roots, fix=True)
    assert str(dead_link) in fixed["removed_symlinks"]
    assert not dead_link.is_symlink()


def test_top_budget_and_presets(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    vault = tmp_path / "vault"
    presets = tmp_path / "presets"

    make_skill(skills_dir, "tiny", "Small.")
    make_skill(skills_dir, "huge", "H " * 200)
    make_skill(skills_dir, "medium", "M " * 80)
    make_skill(skills_dir, "skill-toggle", "Protected.")

    roots = discover_roots(vault=vault, explicit_roots=[skills_dir])

    top = top_heaviest_skills(roots, limit=2)
    assert top[0]["name"] == "huge"
    assert len(top) == 2

    # Save preset containing all 4 live skills
    saved = save_preset(roots, presets, "full")
    assert saved["count"] == 4
    assert list_presets(presets) == [{"name": "full", "count": 4}]

    # Enforce tight token budget while keeping 'huge' protected
    plan = plan_budget_parks(roots, max_tokens=150, keep=["huge"])
    parked_names = [item["name"] for item in plan["to_park"]]
    assert "huge" not in parked_names
    assert "skill-toggle" not in parked_names
    assert "medium" in parked_names

    # Apply disable and restore via preset
    toggle_targets(roots, vault, ["huge", "medium"], "disable", {})
    assert not (skills_dir / "huge").exists()
    res = load_preset(roots, vault, presets, "full", {})
    assert res["enabled_count"] == 2
    assert (skills_dir / "huge").exists()
    assert (skills_dir / "medium").exists()


def test_idf_ranking_filters_noise(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    vault = tmp_path / "vault"
    make_skill(skills_dir, "threejs-shaders", "Custom GLSL and WGSL shaders for WebGPU scenes.")
    make_skill(skills_dir, "noise-skill", "General rendering utilities and tools.")
    make_skill(skills_dir, "unrelated", "Database migrations and SQL schemas.")

    roots = discover_roots(vault=vault, explicit_roots=[skills_dir])
    matches = match_skills(roots, "custom glsl webgpu shader in threejs")
    names = [nm for _, nm in matches]
    assert names == ["threejs-shaders"]

    # Out-of-domain query matching only 1 incidental description word must return empty
    make_skill(skills_dir, "single-word-noise", "Helper for debugging unrelated 3D geometry.")
    assert match_skills(roots, "debug race condition in python asyncio server") == []
