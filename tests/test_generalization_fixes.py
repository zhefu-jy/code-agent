"""W15 S3 跨工程泛化通用性结构修复回归单测（严禁针对特定工程硬编码）。"""
from __future__ import annotations

from pathlib import Path
import subprocess

from code_agent.analyzer.symbol_index import build_symbol_index
from code_agent.orchestration.evidence_ledger import (
    CitationCheckStatus,
    EvidenceLedger,
)
from code_agent.tools.base import ToolResult
from code_agent.tools.reference_tools import ReferenceConfidence, find_references
from code_agent.tools.search_tools import SearchTextData, TextMatchItem
from code_agent.vcs import analyze_git_diff_impact

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_find_references_resolves_package_init_reexports(tmp_path: Path) -> None:
    """验证通过包 __init__.py 重导出的符号在跨模块导入调用与模块前缀调用时均可被精确识别。"""
    pkg = tmp_path / "mylib"
    sub = pkg / "sub"
    sub.mkdir(parents=True)
    (pkg / "__init__.py").write_text(
        "from .core import helper_fn\nfrom .core import WorkerBase\n",
        encoding="utf-8",
    )
    (pkg / "core.py").write_text(
        "def helper_fn(x: int) -> int:\n    return x + 1\n\nclass WorkerBase:\n    pass\n",
        encoding="utf-8",
    )
    (sub / "__init__.py").write_text("", encoding="utf-8")
    (sub / "consumer.py").write_text(
        "\n".join(
            [
                "import mylib",
                "from mylib import WorkerBase, helper_fn",
                "",
                "class SubWorker(WorkerBase):",
                "    def run(self) -> int:",
                "        return helper_fn(1) + mylib.helper_fn(2)",
                "",
            ]
        ),
        encoding="utf-8",
    )

    idx = build_symbol_index(tmp_path)
    fn_res = find_references("helper_fn", symbol_index=idx)
    assert fn_res.ok and fn_res.data is not None
    explicit_hits = [
        ref
        for ref in fn_res.data.references
        if ref.file_path == "mylib/sub/consumer.py"
        and ref.confidence == ReferenceConfidence.EXPLICIT_IMPORT_CALL
    ]
    assert len(explicit_hits) == 2

    cls_res = find_references("WorkerBase", symbol_index=idx)
    assert cls_res.ok and cls_res.data is not None
    assert any(
        ref.file_path == "mylib/sub/consumer.py"
        and ref.confidence == ReferenceConfidence.EXPLICIT_IMPORT_CALL
        for ref in cls_res.data.references
    )


def test_external_target_tenacity_reexport_and_index_generalization() -> None:
    """在第二开源工程 tenacity 上零硬编码验证包重导出引用（retry_base / after_nothing）检出。"""
    ext_root = REPO_ROOT / "eval" / "fixtures" / "external_target"
    idx = build_symbol_index(ext_root)
    assert idx.structure.layout == "flat"
    assert len(idx.dependency_graph.modules) == 12

    retry_res = find_references("retry_base", symbol_index=idx)
    assert retry_res.ok and retry_res.data is not None
    assert any(
        ref.file_path == "tenacity/asyncio/retry.py"
        and ref.confidence == ReferenceConfidence.EXPLICIT_IMPORT_CALL
        for ref in retry_res.data.references
    )

    after_res = find_references("after_nothing", symbol_index=idx)
    assert after_res.ok and after_res.data is not None
    assert any(
        ref.file_path == "tenacity/asyncio/__init__.py"
        and ref.confidence == ReferenceConfidence.EXPLICIT_IMPORT_CALL
        for ref in after_res.data.references
    )


def test_impact_fanout_tracks_reexported_symbol_diff_breaking(tmp_path: Path) -> None:
    """验证 Diff 扇出与契约检查能穿透包 __init__.py 重导出捕获调用方破坏。"""
    repo = tmp_path / "repo_reexport_diff"
    pkg = repo / "mylib"
    pkg.mkdir(parents=True)
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "T"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True, capture_output=True)

    (pkg / "__init__.py").write_text("from .ops import transform\n", encoding="utf-8")
    (pkg / "ops.py").write_text("def transform(val: int) -> int:\n    return val\n", encoding="utf-8")
    (repo / "app.py").write_text(
        "from mylib import transform\n\ndef main() -> int:\n    return transform(5)\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "c1"], check=True, capture_output=True)
    c1 = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    (pkg / "ops.py").write_text(
        "def transform(val: int, mode: str) -> int:\n    return val + len(mode)\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-m", "c2"], check=True, capture_output=True)
    c2 = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    report = analyze_git_diff_impact(repo, revision_range=f"{c1}..{c2}")
    assert report.has_confirmed_breakings is True
    assert any(
        item.reference.file_path == "app.py"
        and item.breaking_type == "contract_required_param_added"
        for item in report.stage3_confirmed_breakings
    )


def test_evidence_ledger_merges_contiguous_text_matches_but_rejects_gaps() -> None:
    """验证连续单行 text_match 合并为 COORDINATE_ONLY，但中间存在断档时仍严格拒判 UNVERIFIED。"""
    ledger = EvidenceLedger(revision="rev-1")
    search_data = SearchTextData(
        pattern="import",
        is_regex=False,
        case_sensitive=False,
        file_pattern=None,
        matches=(
            TextMatchItem(file_path="pkg/mod.py", line_number=18, line_text="import a"),
            TextMatchItem(file_path="pkg/mod.py", line_number=19, line_text="import b"),
            TextMatchItem(file_path="pkg/mod.py", line_number=20, line_text="import c"),
            TextMatchItem(file_path="pkg/mod.py", line_number=25, line_text="import z"),
        ),
        formatted_preview="",
        scanned_files=1,
        skipped_files=0,
        files_with_matches=1,
        per_file_capped_files=(),
    )
    ledger.record_tool_result(
        ToolResult(
            ok=True,
            tool_name="search_text",
            data=search_data,
            total_matches=4,
            returned_count=4,
            remaining_count=0,
        )
    )

    # 18-20 连续存在 -> 合并为 COORDINATE_ONLY（不再误判为 UNVERIFIED）
    contiguous_ver = ledger.verify_answer("导入行见 [E1] [pkg/mod.py:18-20]。")
    assert contiguous_ver.unverified_count == 0
    assert contiguous_ver.coordinate_only_count == 1
    assert contiguous_ver.citation_checks[0].status == CitationCheckStatus.COORDINATE_ONLY

    # 18-25 中间缺失 21-24 -> 必须仍判 UNVERIFIED 防幻觉
    gapped_ver = ledger.verify_answer("导入行见 [E1] [pkg/mod.py:18-25]。")
    assert gapped_ver.unverified_count == 1
    assert gapped_ver.citation_checks[0].status == CitationCheckStatus.UNVERIFIED
