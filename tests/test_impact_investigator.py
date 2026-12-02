from __future__ import annotations

from pathlib import Path
import subprocess

from code_agent.cli import handle_review_diff
from code_agent.vcs import (
    DiffScope,
    RiskPriority,
    analyze_git_diff_impact,
    format_diff_impact_report,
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


def test_three_stage_separation_for_deleted_and_modified_symbols(tmp_path: Path) -> None:
    """验证三阶段严格分层：删除符号的直接残留引用进阶段 ③，同名属性与普通逻辑修改仅留阶段 ②。"""
    repo = _init_repo(tmp_path / "repo_stages")
    tests_dir = repo / "tests"
    tests_dir.mkdir()

    (repo / "core.py").write_text(
        "\n".join(
            [
                "def legacy_api() -> int:",
                "    return 1",
                "",
                "def compute(x: int) -> int:",
                "    return x + 1",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        "\n".join(
            [
                "from core import compute, legacy_api",
                "",
                "def run() -> int:",
                "    return legacy_api() + compute(3)",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "other.py").write_text(
        "def invoke_any(obj):\n    return obj.legacy_api()\n",
        encoding="utf-8",
    )
    (tests_dir / "test_core.py").write_text(
        "from core import compute\n\ndef test_compute() -> None:\n    assert compute(1) == 2\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    # c2: 删除 legacy_api，修改 compute 函数体（签名不变）
    (repo / "core.py").write_text(
        "def compute(x: int) -> int:\n    return x + 10\n",
        encoding="utf-8",
    )
    c2 = _commit_all(repo, "c2")

    report = analyze_git_diff_impact(repo, revision_range=f"{c1}..{c2}")

    # 阶段 ①：业务引用与测试引用分离事实
    assert any(h.file_path == "app.py" for h in report.stage1_business_references)
    assert any(h.file_path == "other.py" for h in report.stage1_business_references)
    assert [h.file_path for h in report.stage1_test_references] == ["tests/test_core.py"]

    # 阶段 ③：仅收录已删除符号 legacy_api 在 app.py 的直接残留引用
    assert report.has_confirmed_breakings is True
    assert all(item.changed_symbol.name == "legacy_api" for item in report.stage3_confirmed_breakings)
    assert all(item.reference.file_path == "app.py" for item in report.stage3_confirmed_breakings)
    assert all(
        item.breaking_type == "deleted_symbol_dangling_reference"
        for item in report.stage3_confirmed_breakings
    )

    # 阶段 ②：other.py 的同名属性存疑引用（legacy_api）与 compute 的业务/测试调用方均保留为候选
    stage2_files = {item.reference.file_path for item in report.stage2_candidates}
    assert "other.py" in stage2_files
    assert "app.py" in stage2_files
    assert "tests/test_core.py" in stage2_files
    # compute 只是函数体修改，绝不可误升入阶段 ③
    assert all(item.changed_symbol.name != "compute" for item in report.stage3_confirmed_breakings)

    md = format_diff_impact_report(report)
    assert "## 阶段 ①：引用了变更符号的位置（事实清单）" in md
    assert "## 阶段 ②：候选受影响位置" in md
    assert "## 阶段 ③：经调查确认存在破坏的位置" in md
    assert "### 1.1 业务代码引用" in md
    assert "### 1.2 测试代码引用" in md


def test_renamed_module_dangling_import_promoted_to_stage3(tmp_path: Path) -> None:
    """验证文件重命名后仍指向旧模块路径的直接残留引用进入阶段 ③ 确凿破坏。"""
    repo = _init_repo(tmp_path / "repo_rename_stage3")
    (repo / "helper.py").write_text(
        "def calc(x: int) -> int:\n    return x + 1\n\ndef ok() -> int:\n    return 0\n",
        encoding="utf-8",
    )
    (repo / "consumer.py").write_text(
        "from helper import calc\n\ndef run() -> int:\n    return calc(5)\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "helper.py").rename(repo / "helpers_v2.py")
    c2 = _commit_all(repo, "c2")

    report = analyze_git_diff_impact(repo, revision_range=f"{c1}..{c2}")
    assert report.has_confirmed_breakings is True
    assert any(
        item.breaking_type == "renamed_module_dangling_reference"
        and item.reference.file_path == "consumer.py"
        for item in report.stage3_confirmed_breakings
    )


def test_signature_changed_symbol_prioritized_in_stage2_with_unconfirmed_note(
    tmp_path: Path,
) -> None:
    """验证签名变化符号的调用方在阶段 ② 标为 HIGH 优先级，且不草率在阶段 ③ 断言破坏。"""
    repo = _init_repo(tmp_path / "repo_sig")
    (repo / "core.py").write_text("def compute(x: int) -> int:\n    return x\n", encoding="utf-8")
    (repo / "app.py").write_text(
        "from core import compute\n\ndef run() -> int:\n    return compute(1)\n",
        encoding="utf-8",
    )
    _commit_all(repo, "c1")

    (repo / "core.py").write_text(
        "def compute(x: int, scale: int = 1) -> int:\n    return x * scale\n",
        encoding="utf-8",
    )
    _commit_all(repo, "c2")

    report = analyze_git_diff_impact(repo, scope=DiffScope.COMMIT)
    assert report.has_confirmed_breakings is False
    assert len(report.stage2_candidates) == 1
    assert report.stage2_candidates[0].priority == RiskPriority.HIGH
    assert "签名变化" in report.stage2_candidates[0].reason
    assert any("尚未确认" in note for note in report.unconfirmed_notes)


def test_cli_review_diff_command_args_execution_and_markdown_export(tmp_path: Path) -> None:
    """验证 CLI /review-diff 参数解析、跨 --repo 执行、--out 报告落盘及异常输入不崩。"""
    repo = _init_repo(tmp_path / "repo_cli")
    (repo / "core.py").write_text("def greet(name: str) -> str:\n    return name\n", encoding="utf-8")
    (repo / "app.py").write_text(
        "from core import greet\n\ndef main() -> str:\n    return greet('hi')\n",
        encoding="utf-8",
    )
    c1 = _commit_all(repo, "c1")

    (repo / "core.py").write_text(
        "def greet(name: str) -> str:\n    return f'hello {name}'\n",
        encoding="utf-8",
    )
    c2 = _commit_all(repo, "c2")

    out_md = tmp_path / "reports" / "diff_report.md"
    printed: list[str] = []
    report = handle_review_diff(
        f'{c1}..{c2} --repo "{repo}" --out "{out_md}"',
        repo_root=tmp_path,
        print_fn=printed.append,
    )
    assert report is not None
    assert out_md.is_file()
    content = out_md.read_text(encoding="utf-8")
    assert "# Git Diff 变更影响审查报告" in content
    assert "core.greet" in content
    assert "app.py" in content

    # 工作区修改 + --worktree 选项
    (repo / "core.py").write_text(
        "def greet(name: str) -> str:\n    return f'hey {name}'\n",
        encoding="utf-8",
    )
    wt_printed: list[str] = []
    wt_report = handle_review_diff(
        f'--worktree --repo "{repo}"',
        repo_root=tmp_path,
        print_fn=wt_printed.append,
    )
    assert wt_report is not None
    assert wt_report.fanout.symbol_map.snapshot.scope == DiffScope.WORKTREE

    # 冲突参数不抛 SystemExit，优雅提示并返回 None
    err_printed: list[str] = []
    bad_report = handle_review_diff(
        "--staged --worktree",
        repo_root=tmp_path,
        print_fn=err_printed.append,
    )
    assert bad_report is None
    assert any("不能同时指定" in msg for msg in err_printed)
