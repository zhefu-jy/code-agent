"""第三个端到端阶段流程冒烟测试（W14 W · v0.3 变更影响审查闭环）。

覆盖 3 组真实改动场景：
1. 参数契约破坏（位置参数改为仅限关键字 + 新增必填参数）：验证双侧版本对齐、外部调用点确凿破坏证据与同环境前后基线新增失败证据；
2. 返回字段破坏（静态返回字典移除 key）：验证调用点下标访问捕获与四板块严谨报告；
3. 兼容重构（仅内部实现等价重构 + 可选参数）：验证前后测试均通过，且输出严格有限免责结论，杜绝“向后兼容无破坏”绝对承诺。
"""
from __future__ import annotations

from pathlib import Path
import subprocess

from code_agent.cli import handle_review_diff
from code_agent.vcs import (
    FINITE_NO_BREAKING_CONCLUSION,
    TestComparisonVerdict,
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


def _init_billing_repo(repo: Path) -> str:
    """构建带业务调用方与测试套件的微型订单计费工程基线提交。"""
    (repo / "src" / "billing").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Smoke Bot")
    _git(repo, "config", "user.email", "smoke@example.com")

    (repo / "src" / "billing" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "src" / "billing" / "pricing.py").write_text(
        "\n".join(
            [
                "def calc_price(amount: int, discount: int = 0) -> int:",
                "    return max(0, amount - discount)",
                "",
                "def build_receipt(amount: int, discount: int = 0) -> dict[str, int]:",
                "    total = calc_price(amount, discount)",
                "    return {'total': total, 'discount': discount}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "src" / "billing" / "checkout.py").write_text(
        "\n".join(
            [
                "from billing.pricing import build_receipt, calc_price",
                "",
                "def checkout_total(amount: int, discount: int) -> int:",
                "    return calc_price(amount, discount)",
                "",
                "def checkout_discount(amount: int, discount: int) -> int:",
                "    receipt = build_receipt(amount, discount)",
                "    return receipt['discount']",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "tests" / "test_checkout.py").write_text(
        "\n".join(
            [
                "from billing.checkout import checkout_discount, checkout_total",
                "from billing.pricing import build_receipt, calc_price",
                "",
                "def test_pricing_and_checkout() -> None:",
                "    assert calc_price(100, 10) == 90",
                "    assert checkout_total(100, 10) == 90",
                "    assert build_receipt(100, 10)['discount'] == 10",
                "    assert checkout_discount(100, 10) == 10",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base: billing v1")
    return _git(repo, "rev-parse", "HEAD")


def test_v03_smoke_scenario1_param_breaking_with_before_after_probe(tmp_path: Path) -> None:
    """场景 1（参数契约破坏）：discount 改为仅限关键字 + 新增必填参数，捕获调用点与测试新增失败证据。"""
    repo = tmp_path / "billing_param"
    base_sha = _init_billing_repo(repo)

    (repo / "src" / "billing" / "pricing.py").write_text(
        "\n".join(
            [
                "def calc_price(amount: int, *, discount: int = 0, currency: str) -> int:",
                "    _ = currency",
                "    return max(0, amount - discount)",
                "",
                "def build_receipt(amount: int, discount: int = 0) -> dict[str, int]:",
                "    total = calc_price(amount, discount=discount, currency='CNY')",
                "    return {'total': total, 'discount': discount}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "break: calc_price signature")
    head_sha = _git(repo, "rev-parse", "HEAD")

    out_md = tmp_path / "scenario1_param.md"
    printed: list[str] = []
    report = handle_review_diff(
        f'{base_sha}..{head_sha} --repo "{repo}" --out "{out_md}" --run-tests',
        repo_root=tmp_path,
        print_fn=printed.append,
    )
    assert report is not None
    assert report.has_confirmed_breakings is True
    assert report.test_probe is not None
    assert report.test_probe.verdict == TestComparisonVerdict.NEW_FAILURE_EVIDENCE
    assert any(
        item.reference.file_path == "src/billing/checkout.py"
        and item.breaking_type in ("contract_param_changed_to_kwonly", "contract_required_param_added")
        for item in report.stage3_confirmed_breakings
    )

    md = out_md.read_text(encoding="utf-8")
    assert "## 【破坏性变更风险】" in md
    assert f"old=[old@{base_sha[:8]}:" in md
    assert f"new=[new@{head_sha[:8]}:" in md
    assert "NEW_FAILURE_EVIDENCE" in md


def test_v03_smoke_scenario2_return_dict_field_breaking(tmp_path: Path) -> None:
    """场景 2（返回字段破坏）：build_receipt 移除 'discount' 键，捕获业务与测试调用点破坏。"""
    repo = tmp_path / "billing_return"
    base_sha = _init_billing_repo(repo)

    (repo / "src" / "billing" / "pricing.py").write_text(
        "\n".join(
            [
                "def calc_price(amount: int, discount: int = 0) -> int:",
                "    return max(0, amount - discount)",
                "",
                "def build_receipt(amount: int, discount: int = 0) -> dict[str, int]:",
                "    total = calc_price(amount, discount)",
                "    return {'total': total, 'saved': discount}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "break: rename receipt discount key to saved")
    head_sha = _git(repo, "rev-parse", "HEAD")

    printed: list[str] = []
    report = handle_review_diff(
        f'{base_sha}..{head_sha} --repo "{repo}" --run-tests',
        repo_root=tmp_path,
        print_fn=printed.append,
    )
    assert report is not None
    assert report.has_confirmed_breakings is True
    assert report.test_probe is not None
    assert report.test_probe.verdict == TestComparisonVerdict.NEW_FAILURE_EVIDENCE
    assert any(
        item.breaking_type == "contract_return_dict_key_removed"
        and item.reference.file_path == "src/billing/checkout.py"
        for item in report.stage3_confirmed_breakings
    )


def test_v03_smoke_scenario3_compatible_refactor_outputs_finite_disclaimer(tmp_path: Path) -> None:
    """场景 3（兼容重构）：等价实现重构 + 可选参数，输出严谨有限免责结论而非绝对无破坏承诺。"""
    repo = tmp_path / "billing_compat"
    base_sha = _init_billing_repo(repo)

    (repo / "src" / "billing" / "pricing.py").write_text(
        "\n".join(
            [
                "def calc_price(amount: int, discount: int = 0, *, floor: int = 0) -> int:",
                "    net = amount - discount",
                "    return net if net > floor else floor",
                "",
                "def build_receipt(amount: int, discount: int = 0) -> dict[str, int]:",
                "    total = calc_price(amount, discount)",
                "    return {'total': total, 'discount': discount}",
                "",
            ]
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "refactor: add optional floor kwarg")
    head_sha = _git(repo, "rev-parse", "HEAD")

    out_md = tmp_path / "scenario3_compat.md"
    printed: list[str] = []
    report = handle_review_diff(
        f'{base_sha}..{head_sha} --repo "{repo}" --out "{out_md}" --run-tests',
        repo_root=tmp_path,
        print_fn=printed.append,
    )
    assert report is not None
    assert report.has_confirmed_breakings is False
    assert report.test_probe is not None
    assert report.test_probe.verdict == TestComparisonVerdict.NO_REGRESSION_IN_EXECUTED_TESTS

    md = out_md.read_text(encoding="utf-8")
    assert "## 【破坏性变更风险】" in md
    assert "## 【潜在隐患】" in md
    assert "## 【建议补充验证】" in md
    assert "## 【未确认部分】" in md
    assert FINITE_NO_BREAKING_CONCLUSION in md
    assert "向后兼容无破坏" not in md
