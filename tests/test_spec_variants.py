"""W12 S1 独立变异工程隔离与人工预期真值表离线自检测试。"""

from pathlib import Path
import subprocess
import sys
from typing import Any

import yaml

from code_agent.analyzer.symbol_index import build_symbol_index
from code_agent.tools.reference_tools import ReferenceConfidence, find_references

REPO_ROOT = Path(__file__).resolve().parents[1]
VARIANTS_ROOT = REPO_ROOT / "eval" / "fixtures" / "spec_variants"
EXPECTED_PATH = VARIANTS_ROOT / "expected.yaml"
SPEC_PATH = VARIANTS_ROOT / "spec.md"

EXPECTED_VARIANTS = (
    "variant_d_compliant",
    "variant_a_numeric",
    "variant_b_branch",
    "variant_c_forbidden",
)
VALID_VERDICTS = {"COMPLIANT", "VIOLATED", "INSUFFICIENT_EVIDENCE", "NOT_APPLICABLE"}


def _load_expected() -> dict[str, Any]:
    raw = yaml.safe_load(EXPECTED_PATH.read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    return raw


def _collect_variant_files(variant_dir: Path) -> dict[str, str]:
    return {
        path.relative_to(variant_dir).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(variant_dir.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_expected_manifest_and_evidence_lines_are_valid() -> None:
    """校验 spec.md、expected.yaml 结构完整，且每条必要证据行号均落在物理文件范围内。"""
    assert SPEC_PATH.is_file()
    assert EXPECTED_PATH.is_file()

    manifest = _load_expected()
    rule_ids = [item["id"] for item in manifest["rules"]]
    assert rule_ids == ["R-TIMEOUT", "R-RETRY-AUTH", "R-FORBIDDEN-API", "R-HOOK-GUARD"]

    variants: dict[str, Any] = manifest["variants"]
    assert set(variants.keys()) == set(EXPECTED_VARIANTS)

    for variant_name, cfg in variants.items():
        variant_dir = VARIANTS_ROOT / variant_name
        assert variant_dir.is_dir(), f"缺少变体目录: {variant_dir}"

        expectations: dict[str, Any] = cfg["expectations"]
        assert set(expectations.keys()) == set(rule_ids)

        violated = [
            rid for rid, exp in expectations.items() if exp["verdict"] == "VIOLATED"
        ]
        assert violated == cfg["expected_violated_rules"]

        for rid, exp in expectations.items():
            assert exp["verdict"] in VALID_VERDICTS
            assert exp["must_verify_facts"], f"{variant_name}/{rid} 缺少必核事实"
            assert exp["unacceptable_errors"], f"{variant_name}/{rid} 缺少不可接受错误"
            assert exp["required_evidence"], f"{variant_name}/{rid} 缺少必要证据"

            for ev in exp["required_evidence"]:
                target = variant_dir / ev["file"]
                assert target.is_file(), f"证据文件不存在: {target}"
                total_lines = len(target.read_text(encoding="utf-8").splitlines())
                start_line, end_line = ev["lines"]
                assert 1 <= start_line <= end_line <= total_lines, (
                    f"{variant_name}/{rid} 证据行号越界: {ev['file']}:{start_line}-{end_line} "
                    f"(总行数 {total_lines})"
                )


def test_variants_strict_single_file_isolation() -> None:
    """校验 A/B/C 相对对照组 D 严格只修改声明的唯一目标文件，无跨变体污染。"""
    manifest = _load_expected()
    base_files = _collect_variant_files(VARIANTS_ROOT / "variant_d_compliant")
    assert base_files

    for variant_name in ("variant_a_numeric", "variant_b_branch", "variant_c_forbidden"):
        v_files = _collect_variant_files(VARIANTS_ROOT / variant_name)
        assert set(v_files.keys()) == set(base_files.keys()), f"{variant_name} 文件集合漂移"

        changed = sorted(k for k in base_files if v_files[k] != base_files[k])
        expected_changed = sorted(manifest["variants"][variant_name]["changed_files_from_d"])
        assert changed == expected_changed, (
            f"{variant_name} 实际改动文件 {changed} 与声明 {expected_changed} 不一致"
        )
        assert len(changed) == 1


def test_all_variants_index_cleanly_with_symbol_index() -> None:
    """校验 4 个变体均可被 W8 SymbolIndex 0 异常、0 unresolved 解析。"""
    required_symbols = {
        "DEFAULT_TIMEOUT_SECONDS",
        "fetch_once",
        "fetch_with_retry",
        "execute_hook",
        "ALLOWED_HOOKS",
        "run_sync_job",
    }

    for variant_name in EXPECTED_VARIANTS:
        variant_dir = VARIANTS_ROOT / variant_name
        index = build_symbol_index(variant_dir)
        assert index.structure.layout == "flat"
        assert index.symbol_table.unresolved == ()
        assert index.dependency_graph.unresolved == ()

        symbol_names = {sym.name for sym in index.symbol_table.symbols}
        missing = required_symbols - symbol_names
        assert not missing, f"{variant_name} 缺少预期符号: {missing}"


def test_upstream_hook_guard_reference_is_discoverable() -> None:
    """校验 W9 find_references 可从 execute_hook 跨文件追查到上游 runner.py。"""
    variant_d = VARIANTS_ROOT / "variant_d_compliant"
    index = build_symbol_index(variant_d)
    result = find_references("execute_hook", project_root=variant_d, symbol_index=index)

    assert result.ok is True
    assert result.data is not None
    explicit_calls = [
        ref
        for ref in result.data.references
        if ref.confidence == ReferenceConfidence.EXPLICIT_IMPORT_CALL
    ]
    assert any(
        ref.file_path == "sync_worker/runner.py" and ref.line_number == 30
        for ref in explicit_calls
    )


def test_variant_runtime_behaviors_match_mutations() -> None:
    """在隔离的子进程中验证对照组 D 与变体 A/B 的真实运行时差异。"""
    # 1. 验证 D(10s) vs A(30s) 默认超时常量
    for variant_name, expected_timeout in (
        ("variant_d_compliant", "10"),
        ("variant_a_numeric", "30"),
    ):
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "from sync_worker.client import DEFAULT_TIMEOUT_SECONDS; "
                "print(DEFAULT_TIMEOUT_SECONDS)",
            ],
            cwd=VARIANTS_ROOT / variant_name,
            capture_output=True,
            text=True,
            check=True,
        )
        assert proc.stdout.strip() == expected_timeout

    # 2. 验证 D 遇 AuthError 仅调用 1 次即中止，而 B 会重试 1 + max_retries = 4 次
    probe_code = (
        "from sync_worker.client import fetch_with_retry\n"
        "from sync_worker.exceptions import AuthError\n"
        "calls = 0\n"
        "def fake_transport(ep, timeout):\n"
        "    global calls\n"
        "    calls += 1\n"
        "    raise AuthError('bad token')\n"
        "try:\n"
        "    fetch_with_retry('https://example.local', fake_transport, max_retries=3)\n"
        "except AuthError:\n"
        "    pass\n"
        "print(calls)\n"
    )
    for variant_name, expected_calls in (
        ("variant_d_compliant", "1"),
        ("variant_b_branch", "4"),
    ):
        proc = subprocess.run(
            [sys.executable, "-c", probe_code],
            cwd=VARIANTS_ROOT / variant_name,
            capture_output=True,
            text=True,
            check=True,
        )
        assert proc.stdout.strip() == expected_calls