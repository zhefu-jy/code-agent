from __future__ import annotations

from pathlib import Path
import subprocess

from code_agent.vcs import (
    ContractBreakingKind,
    DiffScope,
    analyze_git_diff_impact,
    check_symbol_contracts,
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


def test_detects_positional_removal_required_addition_and_kwonly_shift(tmp_path: Path) -> None:
    """验证位置参数减少、新增无默认值必填参数及 * 后仅限关键字迁移三类核心参数契约破坏。"""
    repo = _init_repo(tmp_path / "repo_params")
    (repo / "api.py").write_text(
        "\n".join(
            [
                "def shrink(a: int, b: int) -> int:",
                "    return a + b",
                "",
                "def add_req(a: int) -> int:",
                "    return a",
                "",
                "def to_kwonly(a: int, flag: bool = False) -> int:",
                "    return a if flag else 0",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "caller.py").write_text(
        "\n".join(
            [
                "from api import add_req, shrink, to_kwonly",
                "",
                "def run() -> tuple[int, int, int]:",
                "    return shrink(1, 2), add_req(1), to_kwonly(1, True)",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "api.py").write_text(
        "\n".join(
            [
                "def shrink(a: int) -> int:",
                "    return a",
                "",
                "def add_req(a: int, token: str) -> int:",
                "    return a + len(token)",
                "",
                "def to_kwonly(a: int, *, flag: bool = False) -> int:",
                "    return a if flag else 0",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c2 = _commit_all(repo, "c2")

    snap = parse_git_diff(repo, revision_range=f"{c1}..{c2}")
    contract_rep = check_symbol_contracts(map_diff_to_symbols(snap))
    kinds_by_name = {
        check.changed_symbol.name: {b.kind for b in check.breakings}
        for check in contract_rep.checks
    }

    assert ContractBreakingKind.POSITIONAL_PARAM_REMOVED in kinds_by_name["shrink"]
    assert ContractBreakingKind.REQUIRED_PARAM_ADDED in kinds_by_name["add_req"]
    assert ContractBreakingKind.PARAM_CHANGED_TO_KWONLY in kinds_by_name["to_kwonly"]

    # 串联到调用点核实：caller.py 的三处调用均应晋升为阶段 ③ 确凿破坏
    impact = analyze_git_diff_impact(repo, revision_range=f"{c1}..{c2}")
    confirmed_types = {
        (item.changed_symbol.name, item.breaking_type)
        for item in impact.stage3_confirmed_breakings
    }
    assert ("shrink", "contract_positional_param_removed") in confirmed_types
    assert ("add_req", "contract_required_param_added") in confirmed_types
    assert ("to_kwonly", "contract_param_changed_to_kwonly") in confirmed_types


def test_detects_return_dict_key_removal_and_caller_subscript(tmp_path: Path) -> None:
    """验证简单静态返回字典移除 key 及外部调用方下标消费的精确捕获。"""
    repo = _init_repo(tmp_path / "repo_return_dict")
    (repo / "stats.py").write_text(
        "\n".join(
            [
                "def get_summary(count: int) -> dict[str, int]:",
                "    return {'total': count, 'legacy_total': count}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "consumer.py").write_text(
        "\n".join(
            [
                "from stats import get_summary",
                "",
                "def render() -> int:",
                "    data = get_summary(5)",
                "    return data['legacy_total']",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "stats.py").write_text(
        "\n".join(
            [
                "def get_summary(count: int) -> dict[str, int]:",
                "    return {'total': count}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    c2 = _commit_all(repo, "c2")

    impact = analyze_git_diff_impact(repo, revision_range=f"{c1}..{c2}")
    assert impact.has_confirmed_breakings is True
    assert any(
        item.breaking_type == "contract_return_dict_key_removed"
        and item.reference.file_path == "consumer.py"
        and "legacy_total" in item.evidence
        for item in impact.stage3_confirmed_breakings
    )


def test_dynamic_return_dict_and_compatible_optional_param_stay_conservative(
    tmp_path: Path,
) -> None:
    """验证新增带默认值可选参数不误报破坏，动态解包返回字典记入 unconfirmed 不盲猜。"""
    repo = _init_repo(tmp_path / "repo_compat")
    (repo / "service.py").write_text(
        "\n".join(
            [
                "def build_payload(x: int) -> dict[str, int]:",
                "    return {'x': x}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "caller.py").write_text(
        "from service import build_payload\n\ndef run() -> dict[str, int]:\n    return build_payload(1)\n",
        encoding="utf-8",
    )
    _commit_all(repo, "c1")

    (repo / "service.py").write_text(
        "\n".join(
            [
                "def build_payload(x: int, extra: dict[str, int] | None = None) -> dict[str, int]:",
                "    base = {'x': x}",
                "    return {**base, **(extra or {})}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _commit_all(repo, "c2")

    impact = analyze_git_diff_impact(repo, scope=DiffScope.COMMIT)
    assert impact.has_confirmed_breakings is False
    assert any("动态" in note or "解包" in note for note in impact.unconfirmed_notes)
