from __future__ import annotations

from pathlib import Path
import subprocess

from code_agent.vcs import (
    DiffScope,
    TestComparisonVerdict,
    fanout_symbol_impacts,
    locate_candidate_tests,
    map_diff_to_symbols,
    parse_git_diff,
    run_before_after_test_probe,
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


def test_probe_requires_explicit_authorization_and_never_touches_worktree(tmp_path: Path) -> None:
    """验证未授权时探针拒绝执行并记为 UNCONFIRMED，且授权后不改动原工作区。"""
    repo = _init_repo(tmp_path / "repo_auth")
    (repo / "tests").mkdir()
    (repo / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add() -> None:\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    c2 = _commit_all(repo, "c2")
    # 在工作区放一个未提交哨兵文件，验证探针绝不切换/清理工作区
    sentinel = repo / "sentinel.txt"
    sentinel.write_text("keep-me", encoding="utf-8")

    fanout = fanout_symbol_impacts(
        map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c1}..{c2}"))
    )
    plan = locate_candidate_tests(fanout)
    assert plan.direct_test_files == ("tests/test_calc.py",)
    assert "候选" in plan.note

    # 未授权 -> 不执行，返回 UNCONFIRMED
    unauth = run_before_after_test_probe(fanout, authorized=False)
    assert unauth.verdict == TestComparisonVerdict.UNCONFIRMED
    assert unauth.old_run is None and unauth.new_run is None

    # 显式授权 -> 在独立副本中执行前后对比，捕获 NEW_FAILURE_EVIDENCE，且原工作区完好
    probe = run_before_after_test_probe(fanout, authorized=True, repeat_on_new_failure=True)
    assert probe.verdict == TestComparisonVerdict.NEW_FAILURE_EVIDENCE
    assert probe.old_run is not None and probe.old_run.passed is True
    assert probe.new_run is not None and probe.new_run.passed is False
    assert probe.repeat_new_run is not None and probe.repeat_new_run.passed is False
    assert sentinel.read_text(encoding="utf-8") == "keep-me"
    assert _git(repo, "rev-parse", "HEAD") == c2


def test_preexisting_failure_is_not_blamed_on_current_change(tmp_path: Path) -> None:
    """验证修改前基线已失败时记为 PREEXISTING_FAILURE，不误归因为本次改动破坏。"""
    repo = _init_repo(tmp_path / "repo_preexisting")
    (repo / "tests").mkdir()
    (repo / "calc.py").write_text("def double(x: int) -> int:\n    return x * 3\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import double\n\ndef test_double() -> None:\n    assert double(2) == 4\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1: broken baseline")

    (repo / "calc.py").write_text("def double(x: int) -> int:\n    return x * 5\n", encoding="utf-8")
    c2 = _commit_all(repo, "c2: still failing")

    fanout = fanout_symbol_impacts(
        map_diff_to_symbols(parse_git_diff(repo, revision_range=f"{c1}..{c2}"))
    )
    probe = run_before_after_test_probe(fanout, authorized=True)
    assert probe.verdict == TestComparisonVerdict.PREEXISTING_FAILURE
    assert probe.old_run is not None and probe.old_run.passed is False
    assert probe.new_run is not None and probe.new_run.passed is False


def test_modified_test_file_triggers_separate_reporting_instead_of_naive_red_green(
    tmp_path: Path,
) -> None:
    """验证候选测试文件本身在 Diff 中被修改时，禁止直接比较不同断言红绿。"""
    repo = _init_repo(tmp_path / "repo_mod_test")
    (repo / "tests").mkdir()
    (repo / "calc.py").write_text("def inc(x: int) -> int:\n    return x + 1\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import inc\n\ndef test_inc() -> None:\n    assert inc(1) == 2\n",
        encoding="utf-8",
    )
    _commit_all(repo, "c1")

    (repo / "calc.py").write_text("def inc(x: int) -> int:\n    return x + 2\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from calc import inc\n\ndef test_inc() -> None:\n    assert inc(1) == 3\n",
        encoding="utf-8",
    )
    _commit_all(repo, "c2")

    fanout = fanout_symbol_impacts(map_diff_to_symbols(parse_git_diff(repo, scope=DiffScope.COMMIT)))
    probe = run_before_after_test_probe(fanout, authorized=True)
    assert probe.verdict == TestComparisonVerdict.TEST_FILE_MODIFIED_SEPARATE_REPORT
    assert "tests/test_calc.py" in probe.plan.modified_test_files
