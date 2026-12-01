"""W12 S2 AST 确定性禁用接口预检器单元测试。"""

from pathlib import Path

from code_agent.spec.ast_rule_checker import (
    AstCallForm,
    AstPrecheckStatus,
    AstUnresolvedReason,
    check_forbidden_calls_in_project,
    extract_forbidden_api_targets,
    format_ast_precheck_for_prompt,
    precheck_spec_rule,
)
from code_agent.spec.rule_parser import RuleSourceLocation, SpecRule

REPO_ROOT = Path(__file__).resolve().parents[1]
VARIANTS_ROOT = REPO_ROOT / "eval" / "fixtures" / "spec_variants"


def _make_rule(rule_id: str, title: str, requirement: str) -> SpecRule:
    return SpecRule(
        rule_id=rule_id,
        title=title,
        requirement=requirement,
        target_scope="全仓源码",
        source_location=RuleSourceLocation(
            file_path="spec.md",
            start_line=1,
            end_line=1,
        ),
    )


def test_extract_forbidden_api_targets_excludes_replacements() -> None:
    """只抽取禁止目标，不把后半句的推荐替代接口误抽为禁用目标。"""
    rule = _make_rule(
        "R-FORBIDDEN-API",
        "接口禁用与替代",
        "工程源码中严禁直接使用 os.system 执行系统命令；执行本地命令必须使用标准库 subprocess.run 替代。",
    )
    assert extract_forbidden_api_targets(rule) == ("os.system",)

    bare_rule = _make_rule(
        "R-EVAL",
        "禁止动态求值",
        "生产代码中禁止使用 `eval` 与 `exec`，请改用安全解析器。",
    )
    assert extract_forbidden_api_targets(bare_rule) == ("eval", "exec")

    numeric_rule = _make_rule(
        "R-TIMEOUT",
        "超时上限",
        "客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 不得超过 10 秒。",
    )
    assert extract_forbidden_api_targets(numeric_rule) == ()


def test_detects_attribute_and_name_calls_while_ignoring_comments_and_strings(
    tmp_path: Path,
) -> None:
    """精准命中 Call(func=Attribute) 与 Call(func=Name)，且忽略注释、字符串与局部同名函数。"""
    pkg = tmp_path / "demo"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "bad_attr.py").write_text(
        "import os\n\n"
        "# os.system('commented out')\n"
        "MSG = 'os.system(\"in string\")'\n\n"
        "def run() -> int:\n"
        "    return os.system('echo hi')\n",
        encoding="utf-8",
    )
    (pkg / "bad_name.py").write_text(
        "from os import system\n\n"
        "def run() -> int:\n"
        "    return system('echo hi')\n",
        encoding="utf-8",
    )
    (pkg / "safe_local.py").write_text(
        "def system(cmd: str) -> int:\n"
        "    return len(cmd)\n\n"
        "def caller() -> int:\n"
        "    return system('safe')\n",
        encoding="utf-8",
    )

    report = check_forbidden_calls_in_project(tmp_path, ["os.system"])

    assert report.status == AstPrecheckStatus.FINDINGS_DETECTED
    assert report.unresolved == ()
    assert len(report.findings) == 2

    by_file = {f.file_path: f for f in report.findings}
    assert by_file["demo/bad_attr.py"].call_form == AstCallForm.ATTRIBUTE
    assert by_file["demo/bad_attr.py"].line_number == 7
    assert by_file["demo/bad_name.py"].call_form == AstCallForm.NAME
    assert by_file["demo/bad_name.py"].line_number == 4
    assert "demo/safe_local.py" not in by_file


def test_detects_bare_builtin_call_and_respects_local_shadowing(tmp_path: Path) -> None:
    """裸内置函数 eval 命中 Call(func=Name)，但同文件自定义 def eval() 不误报。"""
    pkg = tmp_path / "app"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "danger.py").write_text("x = eval('1 + 1')\n", encoding="utf-8")
    (pkg / "shadow.py").write_text(
        "def eval(expr: str) -> str:\n"
        "    return expr\n\n"
        "y = eval('ok')\n",
        encoding="utf-8",
    )

    report = check_forbidden_calls_in_project(tmp_path, ["eval"])
    assert report.status == AstPrecheckStatus.FINDINGS_DETECTED
    assert len(report.findings) == 1
    assert report.findings[0].file_path == "app/danger.py"
    assert report.findings[0].call_form == AstCallForm.NAME


def test_aliased_imports_are_marked_unresolved_for_agent_handoff(tmp_path: Path) -> None:
    """模块别名与符号别名均标为 unresolved 并移交 Agent，不静默放行。"""
    pkg = tmp_path / "aliased"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod_alias.py").write_text(
        "import os as operating_system\n\n"
        "def run() -> int:\n"
        "    return operating_system.system('id')\n",
        encoding="utf-8",
    )
    (pkg / "sym_alias.py").write_text(
        "from os import system as run_cmd\n\n"
        "def run() -> int:\n"
        "    return run_cmd('id')\n",
        encoding="utf-8",
    )

    report = check_forbidden_calls_in_project(tmp_path, ["os.system"])

    assert report.status == AstPrecheckStatus.NEEDS_AGENT_HANDOFF
    assert report.findings == ()
    assert report.requires_agent_investigation is True
    reasons = {item.reason for item in report.unresolved}
    assert reasons == {AstUnresolvedReason.ALIASED_IMPORT}
    files = {item.file_path for item in report.unresolved}
    assert files == {"aliased/mod_alias.py", "aliased/sym_alias.py"}


def test_dynamic_calls_rebinding_and_star_import_marked_unresolved(tmp_path: Path) -> None:
    """变量重绑定、getattr、__import__、importlib 与星号导入全部记为 unresolved。"""
    pkg = tmp_path / "dyn"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "tricky.py").write_text(
        "import importlib\n"
        "import os\n"
        "from os import *\n\n"
        "fn = os.system\n"
        "fn('ls')\n"
        "getattr(os, 'system')('ls')\n"
        "mod1 = __import__('os')\n"
        "mod2 = importlib.import_module('os')\n",
        encoding="utf-8",
    )

    report = check_forbidden_calls_in_project(tmp_path, ["os.system"])

    assert report.status == AstPrecheckStatus.NEEDS_AGENT_HANDOFF
    assert report.requires_agent_investigation is True
    reasons = {item.reason for item in report.unresolved}
    assert AstUnresolvedReason.STAR_IMPORT in reasons
    assert AstUnresolvedReason.VARIABLE_REBINDING in reasons
    assert AstUnresolvedReason.DYNAMIC_CALL in reasons


def test_syntax_error_is_recorded_as_unresolved(tmp_path: Path) -> None:
    """存在语法错误的源码文件记为 unresolved，不抛出未捕获异常。"""
    pkg = tmp_path / "broken"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "bad_syntax.py").write_text("def broken(:\n    pass\n", encoding="utf-8")

    report = check_forbidden_calls_in_project(tmp_path, ["os.system"])
    assert report.status == AstPrecheckStatus.NEEDS_AGENT_HANDOFF
    assert len(report.unresolved) == 1
    assert report.unresolved[0].reason == AstUnresolvedReason.SYNTAX_OR_IO_ERROR


def test_real_spec_variants_d_vs_c() -> None:
    """在 W12 S1 构建的真实变体工程 D（合规）与 C（禁用调用）上实测预检效果。"""
    rule = _make_rule(
        "R-FORBIDDEN-API",
        "禁止使用 os.system",
        "工程源码中严禁直接使用 os.system 执行系统命令；必须使用 subprocess.run 替代。",
    )

    report_d = precheck_spec_rule(VARIANTS_ROOT / "variant_d_compliant", rule)
    assert report_d.status == AstPrecheckStatus.NO_SUPPORTED_FINDINGS
    assert report_d.findings == ()
    assert report_d.unresolved == ()
    assert report_d.requires_agent_investigation is False
    assert "100%" not in report_d.supported_scope_note

    report_c = precheck_spec_rule(VARIANTS_ROOT / "variant_c_forbidden", rule)
    assert report_c.status == AstPrecheckStatus.FINDINGS_DETECTED
    assert len(report_c.findings) == 1
    assert report_c.findings[0].file_path == "sync_worker/hooks.py"
    assert report_c.findings[0].line_number == 9
    assert report_c.findings[0].call_form == AstCallForm.ATTRIBUTE
    assert report_c.unresolved == ()

    prompt_block = format_ast_precheck_for_prompt(report_c)
    assert "sync_worker/hooks.py:9" in prompt_block
    assert "Call(func=Attribute)" in prompt_block
    assert "100%" not in prompt_block