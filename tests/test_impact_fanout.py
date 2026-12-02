from __future__ import annotations

from pathlib import Path
import subprocess

from code_agent.vcs import (
    CallerScope,
    DiffScope,
    ReferenceRelation,
    VersionSide,
    fanout_symbol_impacts,
    format_fanout_report,
    map_diff_to_symbols,
    parse_git_diff,
)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert proc.returncode == 0, f"git {' '.join(args)} failed: {proc.stderr}"
    return proc.stdout.strip()


def _init_repo(repo: Path) -> Path:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    return repo


def _commit_all(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def test_separates_business_and_test_references_as_well_as_direct_and_suspect(
    tmp_path: Path,
) -> None:
    """验证业务引用与测试引用分离，且直接引用、同名属性存疑引用、动态未解析线索分离。"""
    repo = _init_repo(tmp_path / "repo_fanout")
    pkg = repo / "src" / "demo"
    tests_dir = repo / "tests"
    pkg.mkdir(parents=True)
    tests_dir.mkdir(parents=True)

    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "core.py").write_text("def compute(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
    (pkg / "caller.py").write_text(
        "from demo.core import compute\n\ndef run() -> int:\n    return compute(10)\n",
        encoding="utf-8",
    )
    (pkg / "other.py").write_text(
        "def proxy(obj):\n    a = obj.compute(1)\n    b = getattr(obj, 'compute')\n    return a, b\n",
        encoding="utf-8",
    )
    (tests_dir / "test_core.py").write_text(
        "\n".join(
            [
                "from demo.core import compute",
                "",
                "def test_compute(fake_obj):",
                "    assert compute(2) == 3",
                "    fake_obj.compute(2)",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _commit_all(repo, "c1")

    (pkg / "core.py").write_text("def compute(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
    _commit_all(repo, "c2")

    snap = parse_git_diff(repo, scope=DiffScope.COMMIT)
    sym_map = map_diff_to_symbols(snap)
    report = fanout_symbol_impacts(sym_map)

    assert len(report.entries) == 1
    entry = report.entries[0]
    assert entry.changed_symbol.primary_fqn == "demo.core.compute"

    # 业务侧：直接调用 / 同名属性存疑 / 动态未解析三类彻底分离
    assert [h.file_path for h in entry.business_direct] == ["src/demo/caller.py"]
    assert all(h.caller_scope == CallerScope.BUSINESS for h in entry.business_direct)
    assert all(h.relation == ReferenceRelation.DIRECT for h in entry.business_direct)

    assert [h.file_path for h in entry.business_suspect] == ["src/demo/other.py"]
    assert all(h.relation == ReferenceRelation.SUSPECT_ATTRIBUTE for h in entry.business_suspect)

    assert [h.file_path for h in entry.business_unresolved] == ["src/demo/other.py"]
    assert all(h.relation == ReferenceRelation.UNRESOLVED for h in entry.business_unresolved)

    # 测试侧：独立于业务侧输出，并自动汇总候选测试文件
    assert [h.file_path for h in entry.test_direct] == ["tests/test_core.py"]
    assert all(h.caller_scope == CallerScope.TEST for h in entry.test_direct)
    assert [h.file_path for h in entry.test_suspect] == ["tests/test_core.py"]
    assert report.candidate_test_files == ("tests/test_core.py",)
    assert "tests/test_core.py" in format_fanout_report(report)


def test_deleted_symbol_fanout_finds_dangling_callers_and_imports(tmp_path: Path) -> None:
    """验证删除函数后，扇出仍能用 Old 侧定义抓出新版本中残留的业务与测试调用/悬空导入。"""
    repo = _init_repo(tmp_path / "repo_deleted")
    tests_dir = repo / "tests"
    tests_dir.mkdir()
    (repo / "core.py").write_text(
        "def keep() -> int:\n    return 1\n\ndef legacy_fn() -> int:\n    return 2\n",
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        "from core import legacy_fn\n\ndef main() -> int:\n    return legacy_fn()\n",
        encoding="utf-8",
    )
    (tests_dir / "test_app.py").write_text(
        "from core import legacy_fn\n\ndef test_legacy() -> None:\n    assert legacy_fn() == 2\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    # 删除 legacy_fn 但遗漏清理 app.py 与 test_app.py
    (repo / "core.py").write_text("def keep() -> int:\n    return 1\n", encoding="utf-8")
    c2 = _commit_all(repo, "c2")

    report = fanout_symbol_impacts(
        map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c1}..{c2}"))
    )
    assert len(report.entries) == 1
    entry = report.entries[0]
    assert entry.changed_symbol.name == "legacy_fn"
    assert any(h.file_path == "app.py" and h.matched_via_side == VersionSide.OLD for h in entry.business_direct)
    assert any(
        h.file_path == "tests/test_app.py" and h.matched_via_side == VersionSide.OLD
        for h in entry.test_direct
    )


def test_renamed_file_fanout_tracks_old_and_new_module_references(tmp_path: Path) -> None:
    """验证文件重命名后，同时识别指向旧模块路径的悬空引用与指向新模块路径的新引用。"""
    repo = _init_repo(tmp_path / "repo_rename_fanout")
    (repo / "helper.py").write_text(
        "def calc(x: int) -> int:\n    return x + 1\n\ndef stay() -> int:\n    return 0\n",
        encoding="utf-8",
    )
    (repo / "biz_old.py").write_text(
        "from helper import calc\n\ndef run_old() -> int:\n    return calc(1)\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "helper.py").rename(repo / "helpers_v2.py")
    (repo / "biz_new.py").write_text(
        "from helpers_v2 import calc\n\ndef run_new() -> int:\n    return calc(2)\n",
        encoding="utf-8",
    )
    c2 = _commit_all(repo, "c2")

    report = fanout_symbol_impacts(
        map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c1}..{c2}"))
    )
    by_name = {entry.changed_symbol.name: entry for entry in report.entries}
    calc_entry = by_name["calc"]

    assert any(h.file_path == "biz_old.py" and h.matched_via_side == VersionSide.OLD for h in calc_entry.business_direct)
    assert any(h.file_path == "biz_new.py" and h.matched_via_side == VersionSide.NEW for h in calc_entry.business_direct)


def test_historical_commit_range_scans_new_revision_snapshot_not_worktree(tmp_path: Path) -> None:
    """验证历史区间 c1..c2 按 c2 快照扫描引用，不会串入当前工作区后来新增的文件。"""
    repo = _init_repo(tmp_path / "repo_hist")
    (repo / "core.py").write_text("def ping() -> str:\n    return 'v1'\n", encoding="utf-8")
    (repo / "early_caller.py").write_text(
        "from core import ping\n\ndef f() -> str:\n    return ping()\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "core.py").write_text("def ping() -> str:\n    return 'v2'\n", encoding="utf-8")
    c2 = _commit_all(repo, "c2")

    # 工作区新增 later_caller.py（不属于 c2 快照）
    (repo / "later_caller.py").write_text(
        "from core import ping\n\ndef g() -> str:\n    return ping()\n",
        encoding="utf-8",
    )

    report = fanout_symbol_impacts(
        map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c1}..{c2}"))
    )
    assert report.scanned_revision == c2
    biz_files = {h.file_path for h in report.all_business_direct}
    assert "early_caller.py" in biz_files
    assert "later_caller.py" not in biz_files


def test_module_level_change_fans_out_to_explicit_importers(tmp_path: Path) -> None:
    """验证模块顶层改动（如 import 变更）能扇出到显式导入该模块的业务与测试文件。"""
    repo = _init_repo(tmp_path / "repo_mod_fanout")
    tests_dir = repo / "tests"
    tests_dir.mkdir()
    (repo / "config.py").write_text("import os\n", encoding="utf-8")
    (repo / "app.py").write_text("import config\n", encoding="utf-8")
    (tests_dir / "test_config.py").write_text("import config\n", encoding="utf-8")
    _commit_all(repo, "c1")

    (repo / "config.py").write_text("import json\nimport os\n", encoding="utf-8")
    _commit_all(repo, "c2")

    report = fanout_symbol_impacts(map_diff_to_symbols(parse_git_diff(repo, scope=DiffScope.COMMIT)))
    assert len(report.entries) == 1
    assert [h.file_path for h in report.entries[0].business_direct] == ["app.py"]
    assert [h.file_path for h in report.entries[0].test_direct] == ["tests/test_config.py"]
