"""W16 S1 统一 CLI 命令行套件（explore / verify-spec / review-diff）单测。"""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
import subprocess
from typing import Any

from langchain_core.messages import AIMessage

from code_agent.cli import EXIT_ERROR, EXIT_FINDINGS, EXIT_OK, run_cli
from code_agent.spec.rule_parser import _ExtractedRuleBatch, _ExtractedRuleDraft

REPO_ROOT = Path(__file__).resolve().parent.parent
MINI_REPO = REPO_ROOT / "eval" / "fixtures" / "mini_repo"


class _FakeToolChatModel:
    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)

    def bind_tools(self, tools: Sequence[dict[str, Any]], **kwargs: Any) -> "_FakeToolChatModel":
        return self

    def invoke(self, messages: Any, **kwargs: Any) -> AIMessage:
        return self._responses.pop(0)


class _FakeStructuredParser:
    def __init__(self, draft: _ExtractedRuleBatch) -> None:
        self._draft = draft

    def with_structured_output(self, schema: Any) -> "_FakeStructuredParser":
        return self

    def invoke(self, messages: Any, **kwargs: Any) -> _ExtractedRuleBatch:
        return self._draft


def test_unified_cli_explore_and_out_file(tmp_path: Path) -> None:
    """验证 `code-agent explore` 正常执行、写出报告文件并返回退出码 0。"""
    model = _FakeToolChatModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "c1",
                        "name": "read_file_snippet",
                        "args": {"file_path": "minisite/config.py", "start_line": 1, "end_line": 30},
                    }
                ],
                usage_metadata={"input_tokens": 50, "output_tokens": 20, "total_tokens": 70},
            ),
            AIMessage(
                content=(
                    "【已确认代码事实】\n"
                    "- `SiteConfig` 定义位于 [E1] [minisite/config.py:1-30]。\n\n"
                    "【架构推论与说明】\n"
                    "- 配置模型负责站点基本参数。\n\n"
                    "【未核实缺口/盲区】\n"
                    "- 仅读取了配置定义，未核实下游调用。\n"
                ),
                usage_metadata={"input_tokens": 80, "output_tokens": 40, "total_tokens": 120},
            ),
        ]
    )
    out_file = tmp_path / "explore_out.md"
    printed: list[str] = []
    code = run_cli(
        [
            "explore",
            "SiteConfig 定义在哪里？",
            "--repo",
            str(MINI_REPO),
            "--log-level",
            "ERROR",
            "--out",
            str(out_file),
        ],
        explore_model=model,
        print_fn=printed.append,
    )
    assert code == EXIT_OK
    assert out_file.is_file()
    assert "minisite/config.py" in out_file.read_text(encoding="utf-8")


def test_unified_cli_verify_spec_and_fail_on_violation_exit_code(tmp_path: Path) -> None:
    """验证 `code-agent verify-spec --yes --fail-on-violation` 在检出违规时返回退出码 2。"""
    sample_repo = tmp_path / "sample_repo"
    sample_repo.mkdir()
    (sample_repo / "app.py").write_text(
        "import os\n\ndef run_cmd(cmd: str) -> int:\n    return os.system(cmd)\n",
        encoding="utf-8",
    )
    spec_file = tmp_path / "spec.md"
    spec_file.write_text("# 规则\n1. 严禁出现 os.system 调用。\n", encoding="utf-8")

    parser_model = _FakeStructuredParser(
        _ExtractedRuleBatch(
            rules=[
                _ExtractedRuleDraft(
                    title="禁止 os.system",
                    requirement="业务代码中严禁使用 os.system。",
                    target_scope="业务代码",
                    chunk_index=0,
                    start_line=1,
                    end_line=2,
                )
            ]
        )
    )
    audit_model = _FakeToolChatModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "a1",
                        "name": "read_file_snippet",
                        "args": {"file_path": "app.py", "start_line": 1, "end_line": 10},
                    }
                ],
                usage_metadata={"input_tokens": 40, "output_tokens": 15, "total_tokens": 55},
            ),
            AIMessage(
                content=(
                    "VERDICT: VIOLATED\n"
                    "【判决结论】\n- app.py 第 4 行直接调用了 os.system。\n"
                    "【代码证据与事实】\n- [E1] [app.py:1-4] 调用了 os.system。\n"
                ),
                usage_metadata={"input_tokens": 60, "output_tokens": 30, "total_tokens": 90},
            ),
        ]
    )

    printed: list[str] = []
    code = run_cli(
        [
            "verify-spec",
            str(spec_file),
            "--repo",
            str(sample_repo),
            "--retriever",
            "bm25",
            "--yes",
            "--fail-on-violation",
            "--log-level",
            "ERROR",
        ],
        parse_model=parser_model,
        audit_model=audit_model,
        print_fn=printed.append,
    )
    assert code == EXIT_FINDINGS


def test_unified_cli_review_diff_exit_codes_and_error_handling(tmp_path: Path) -> None:
    """验证 `code-agent review-diff` 正常(0)、确认破坏门禁(2)与错误路径/非Git(1)退出码。"""
    # 1. 不存在的目录 -> EXIT_ERROR (1)
    err_lines: list[str] = []
    assert (
        run_cli(["review-diff", "--repo", str(tmp_path / "does_not_exist")], print_fn=err_lines.append)
        == EXIT_ERROR
    )

    # 2. 非 Git 目录 -> EXIT_ERROR (1)
    plain = tmp_path / "plain"
    plain.mkdir()
    assert run_cli(["review-diff", "--repo", str(plain)], print_fn=err_lines.append) == EXIT_ERROR

    # 3. 含确认契约破坏的临时仓库 + --fail-on-breaking -> EXIT_FINDINGS (2)
    repo = tmp_path / "repo_diff"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True, capture_output=True)
    (repo / "api.py").write_text("def greet(name: str) -> str:\n    return name\n", encoding="utf-8")
    (repo / "app.py").write_text("from api import greet\n\ndef run() -> str:\n    return greet('a')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "c1"], check=True, capture_output=True)
    c1 = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    (repo / "api.py").write_text("def greet(name: str, lang: str) -> str:\n    return f'{lang}:{name}'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "c2"], check=True, capture_output=True)
    c2 = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()

    out_md = tmp_path / "diff_out.md"
    lines: list[str] = []
    assert (
        run_cli(
            [
                "review-diff",
                f"{c1}..{c2}",
                "--repo",
                str(repo),
                "--out",
                str(out_md),
                "--fail-on-breaking",
            ],
            print_fn=lines.append,
        )
        == EXIT_FINDINGS
    )
    assert out_md.is_file()
    assert (
        run_cli(["review-diff", f"{c1}..{c2}", "--repo", str(repo)], print_fn=lines.append)
        == EXIT_OK
    )
