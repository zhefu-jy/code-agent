"""基于标准库 AST 的确定性禁用接口规则预检器（W12 S2）。

设计原则：
1. 明确支持范围：覆盖显式无别名导入的 Call(func=Name) 与 Call(func=Attribute) 调用，
   以及无点号裸内置函数调用（如 eval / exec）；自动屏蔽注释与字符串字面量噪音。
2. 诚实边界收紧：遇到别名导入、变量重绑定、星号导入、动态反射/动态导入或语法错误时，
   一律标记为 unresolved 并移交后续 Agent 调查，绝不宣称“AST 100% 精准”。
"""
from __future__ import annotations

import ast
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import re

from code_agent.analyzer.project_scanner import ProjectStructure, scan_project
from code_agent.spec.rule_parser import SpecRule

_SUPPORTED_SCOPE_NOTE = (
    "仅覆盖支持范围内的 Python 静态 AST 调用形式（显式无别名导入的 Call(func=Name) 与 "
    "Call(func=Attribute)，以及顶层/未遮蔽裸函数调用）；别名导入、变量重绑定、星号导入、"
    "动态反射/导入及解析失败项已标为 unresolved 移交 Agent 核查；不覆盖非 Python 脚本与运行时元编程。"
)

_FORBIDDEN_CLAUSE_PATTERN = re.compile(
    r"(严禁|禁止|禁用|不得使用|不可使用|不允许使用|禁止使用|forbid|prohibit|ban|must\s+not\s+use|do\s+not\s+use)",
    re.IGNORECASE,
)
_REPLACEMENT_SPLIT_PATTERN = re.compile(
    r"(必须使用|改用|替换为|替代方案|请使用|应使用|instead\s+of|use\s+.+?\s+instead)",
    re.IGNORECASE,
)
_DOTTED_API_PATTERN = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+)\b")
_BACKTICK_BARE_FUNC_PATTERN = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)`")
_KNOWN_BARE_APIS = frozenset({"eval", "exec", "compile", "__import__", "input"})
_DYNAMIC_ATTR_FUNCS = frozenset({"getattr", "setattr", "hasattr", "delattr"})


class AstCallForm(str, Enum):
    """AST 确定性命中的函数调用语法形态。"""

    NAME = "Call(func=Name)"
    ATTRIBUTE = "Call(func=Attribute)"


class AstUnresolvedReason(str, Enum):
    """超出静态确定性检查范围、需移交 Agent 调查的未解析原因。"""

    ALIASED_IMPORT = "aliased_import"
    VARIABLE_REBINDING = "variable_rebinding"
    DYNAMIC_CALL = "dynamic_call"
    STAR_IMPORT = "star_import"
    SYNTAX_OR_IO_ERROR = "syntax_or_io_error"


class AstPrecheckStatus(str, Enum):
    """工程级 AST 规则预检状态。"""

    FINDINGS_DETECTED = "FINDINGS_DETECTED"          # 支持范围内发现确定性调用命中
    NO_SUPPORTED_FINDINGS = "NO_SUPPORTED_FINDINGS"  # 支持范围内 0 命中且 0 未解析项
    NEEDS_AGENT_HANDOFF = "NEEDS_AGENT_HANDOFF"      # 存在 unresolved 项，必须移交 Agent 核查
    NOT_APPLICABLE = "NOT_APPLICABLE"                # 该条款不属于 AST 禁用接口预检范围


@dataclass(frozen=True)
class AstCallFinding:
    """支持范围内确定性命中的 AST 调用记录。"""

    file_path: str
    line_number: int
    col_offset: int
    target_api: str
    call_form: AstCallForm
    expression: str
    line_text: str


@dataclass(frozen=True)
class AstUnresolvedItem:
    """超出确定性边界、需移交后续 Agent 核查的未解析记录。"""

    file_path: str
    line_number: int
    reason: AstUnresolvedReason
    target_api: str
    expression: str
    detail: str


@dataclass(frozen=True)
class AstPrecheckReport:
    """单条规则或一组禁用目标接口的 AST 预检总报告。"""

    project_root: str
    target_apis: tuple[str, ...]
    scanned_files: int
    status: AstPrecheckStatus
    findings: tuple[AstCallFinding, ...]
    unresolved: tuple[AstUnresolvedItem, ...]
    supported_scope_note: str = _SUPPORTED_SCOPE_NOTE
    requires_agent_investigation: bool = False


@dataclass(frozen=True)
class _ParsedTargetApi:
    """归一化后的目标接口（支持 'os.system' 与裸名 'eval'）。"""

    raw: str
    module_path: str | None  # 'os.system' -> 'os'; 'eval' -> None
    symbol_name: str         # 'os.system' -> 'system'; 'eval' -> 'eval'


@dataclass
class _ModuleImportContext:
    """单文件导入绑定与可疑重绑定上下文。"""

    # 无别名显式导入的模块集合（如 import os -> 'os'）
    direct_modules: set[str]
    # 无别名显式导入的符号映射：local_name -> 'module.symbol'（如 from os import system）
    direct_symbols: dict[str, str]
    # 模块别名映射：alias -> 原始模块路径（如 import os as o -> {'o': 'os'}）
    aliased_modules: dict[str, str]
    # 符号别名映射：alias -> ('module.symbol', 导入行号)（如 from os import system as run）
    aliased_symbols: dict[str, tuple[str, int]]
    # 星号导入记录：(行号, 模块名)
    star_imports: list[tuple[int, str]]
    # 局部重绑定变量：var_name -> (关联的 target_api 或模块路径, 赋值行号)
    rebound_names: dict[str, tuple[str, int]]
    # 模块内局部定义或参数遮蔽的裸函数名（用于避免把自定义 def eval() 误判为内置 eval）
    locally_defined_names: set[str]


def _parse_target_apis(target_apis: Sequence[str]) -> tuple[_ParsedTargetApi, ...]:
    """去重并解析目标 API 列表。"""
    parsed: list[_ParsedTargetApi] = []
    seen: set[str] = set()
    for raw in target_apis:
        cleaned = raw.strip().strip("`").rstrip("()")
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        if "." in cleaned:
            mod, sym = cleaned.rsplit(".", 1)
            parsed.append(_ParsedTargetApi(raw=cleaned, module_path=mod, symbol_name=sym))
        else:
            parsed.append(_ParsedTargetApi(raw=cleaned, module_path=None, symbol_name=cleaned))
    return tuple(parsed)


def extract_forbidden_api_targets(rule: SpecRule) -> tuple[str, ...]:
    """从规范条款文本中提取“禁用接口”类目标 API，自动排除替代推荐接口。"""
    combined = "\n".join([rule.title, rule.requirement, *rule.conditions])
    clauses = re.split(r"[；;。\n]+", combined)

    targets: list[str] = []
    seen: set[str] = set()

    for clause in clauses:
        if not _FORBIDDEN_CLAUSE_PATTERN.search(clause):
            continue
        # 截断“必须使用 subprocess 替代”等后半句，避免把替代接口当成禁用目标
        forbidden_part = _REPLACEMENT_SPLIT_PATTERN.split(clause, maxsplit=1)[0]

        for match in _DOTTED_API_PATTERN.finditer(forbidden_part):
            candidate = match.group(1)
            if candidate not in seen:
                seen.add(candidate)
                targets.append(candidate)

        for match in _BACKTICK_BARE_FUNC_PATTERN.finditer(forbidden_part):
            bare = match.group(1)
            if bare in _KNOWN_BARE_APIS and bare not in seen:
                seen.add(bare)
                targets.append(bare)

    return tuple(targets)


def _extract_attr_chain(node: ast.AST) -> str | None:
    """将 Name 或嵌套 Attribute 还原为点分链路（如 os.system），动态表达式返回 None。"""
    parts: list[str] = []
    curr: ast.AST = node
    while isinstance(curr, ast.Attribute):
        parts.append(curr.attr)
        curr = curr.value
    if isinstance(curr, ast.Name):
        parts.append(curr.id)
        parts.reverse()
        return ".".join(parts)
    return None


def _get_source_line(lines: list[str], line_number: int) -> str:
    """安全获取 1-based 源码行预览。"""
    if 1 <= line_number <= len(lines):
        return lines[line_number - 1].strip()
    return ""


def _build_import_context(
    tree: ast.Module,
    targets: tuple[_ParsedTargetApi, ...],
) -> _ModuleImportContext:
    """第一遍扫描：收集文件内的显式导入、别名导入、星号导入、重绑定与局部定义。"""
    ctx = _ModuleImportContext(
        direct_modules=set(),
        direct_symbols={},
        aliased_modules={},
        aliased_symbols={},
        star_imports=[],
        rebound_names={},
        locally_defined_names=set(),
    )
    target_modules = {t.module_path for t in targets if t.module_path is not None}
    target_full_map = {t.raw: t for t in targets}

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            ctx.locally_defined_names.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname is None:
                    ctx.direct_modules.add(alias.name)
                    # import a.b 时顶层名 a 也绑定到包前缀
                    ctx.direct_modules.add(alias.name.split(".", 1)[0])
                else:
                    ctx.aliased_modules[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom):
            # 相对导入（level > 0）或空模块名不与标准库/顶层目标做盲目绑定
            if node.level > 0 or not node.module:
                continue
            mod = node.module
            for alias in node.names:
                if alias.name == "*":
                    ctx.star_imports.append((node.lineno, mod))
                elif alias.asname is None:
                    ctx.direct_symbols[alias.name] = f"{mod}.{alias.name}"
                else:
                    ctx.aliased_symbols[alias.asname] = (f"{mod}.{alias.name}", node.lineno)

    # 扫描简单赋值重绑定（如 fn = os.system 或 mod = os）
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        rhs_chain = _extract_attr_chain(node.value)
        if rhs_chain is None:
            continue

        matched_target: str | None = None
        if rhs_chain in target_full_map:
            matched_target = rhs_chain
        elif rhs_chain in target_modules and rhs_chain in ctx.direct_modules:
            matched_target = rhs_chain
        elif rhs_chain in ctx.direct_symbols and ctx.direct_symbols[rhs_chain] in target_full_map:
            matched_target = ctx.direct_symbols[rhs_chain]
        elif rhs_chain in ctx.aliased_modules and ctx.aliased_modules[rhs_chain] in target_modules:
            matched_target = ctx.aliased_modules[rhs_chain]

        if matched_target is None:
            continue
        for assign_target in node.targets:
            if isinstance(assign_target, ast.Name):
                ctx.rebound_names[assign_target.id] = (matched_target, node.lineno)

    return ctx


def _resolve_aliased_attr_chain(
    chain: str,
    aliased_modules: dict[str, str],
) -> str | None:
    """若属性链前缀是别名模块（如 o.system -> os.system），返回还原后的完整路径。"""
    head, sep, tail = chain.partition(".")
    if not sep or head not in aliased_modules:
        return None
    return f"{aliased_modules[head]}.{tail}"


def _extract_string_literal(node: ast.AST) -> str | None:
    """提取字符串常量字面量，非字符串返回 None。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _scan_single_file(
    abs_path: Path,
    rel_posix: str,
    targets: tuple[_ParsedTargetApi, ...],
) -> tuple[list[AstCallFinding], list[AstUnresolvedItem]]:
    """对单个 Python 源码文件执行 AST 确定性检查与 unresolved 边界采集。"""
    findings: list[AstCallFinding] = []
    unresolved: list[AstUnresolvedItem] = []

    try:
        source = abs_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        unresolved.append(
            AstUnresolvedItem(
                file_path=rel_posix,
                line_number=1,
                reason=AstUnresolvedReason.SYNTAX_OR_IO_ERROR,
                target_api=",".join(t.raw for t in targets),
                expression=rel_posix,
                detail=f"文件读取失败，需移交 Agent 核查: {exc}",
            )
        )
        return findings, unresolved

    try:
        tree = ast.parse(source, filename=rel_posix)
    except SyntaxError as exc:
        unresolved.append(
            AstUnresolvedItem(
                file_path=rel_posix,
                line_number=exc.lineno or 1,
                reason=AstUnresolvedReason.SYNTAX_OR_IO_ERROR,
                target_api=",".join(t.raw for t in targets),
                expression=rel_posix,
                detail=f"AST 语法解析失败，需移交 Agent 核查: {exc.msg}",
            )
        )
        return findings, unresolved

    lines = source.splitlines()
    ctx = _build_import_context(tree, targets)

    target_full_set = {t.raw for t in targets}
    target_modules = {t.module_path for t in targets if t.module_path is not None}
    bare_target_names = {t.symbol_name for t in targets if t.module_path is None}

    # 1. 记录涉及目标模块的星号导入与目标符号的别名导入
    for line_no, mod in ctx.star_imports:
        if mod in target_modules:
            unresolved.append(
                AstUnresolvedItem(
                    file_path=rel_posix,
                    line_number=line_no,
                    reason=AstUnresolvedReason.STAR_IMPORT,
                    target_api=mod,
                    expression=f"from {mod} import *",
                    detail="检测到目标模块的星号导入，静态检查无法可靠追踪隐式名称，移交 Agent 调查。",
                )
            )

    for alias_name, (full_name, line_no) in ctx.aliased_symbols.items():
        if full_name in target_full_set:
            unresolved.append(
                AstUnresolvedItem(
                    file_path=rel_posix,
                    line_number=line_no,
                    reason=AstUnresolvedReason.ALIASED_IMPORT,
                    target_api=full_name,
                    expression=f"{full_name} as {alias_name}",
                    detail="检测到目标符号的别名导入，请 Agent 核实该别名在当前文件或导出后的真实调用。",
                )
            )

    # 2. 记录涉及目标模块或目标 API 的变量重绑定
    for var_name, (bound_target, line_no) in ctx.rebound_names.items():
        unresolved.append(
            AstUnresolvedItem(
                file_path=rel_posix,
                line_number=line_no,
                reason=AstUnresolvedReason.VARIABLE_REBINDING,
                target_api=bound_target,
                expression=f"{var_name} = {bound_target}",
                detail="检测到将目标接口或模块重绑定至变量，静态检查不追踪数据流，移交 Agent 调查。",
            )
        )

    # 3. 遍历全部 Call 节点，分流确定性命中与动态/别名未解析项
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        line_no = node.lineno
        col_no = node.col_offset
        line_text = _get_source_line(lines, line_no)
        func = node.func

        # 3a. Call(func=Name) 路径
        if isinstance(func, ast.Name):
            name = func.id

            # 动态导入：__import__("os")
            if name == "__import__" and node.args:
                mod_arg = _extract_string_literal(node.args[0])
                if mod_arg is None or mod_arg in target_modules:
                    unresolved.append(
                        AstUnresolvedItem(
                            file_path=rel_posix,
                            line_number=line_no,
                            reason=AstUnresolvedReason.DYNAMIC_CALL,
                            target_api=mod_arg or ",".join(t.raw for t in targets),
                            expression=line_text,
                            detail="检测到 __import__ 动态导入，无法静态确定后续调用，移交 Agent 调查。",
                        )
                    )
                    continue

            # 动态属性反射：getattr(os, "system")
            if name in _DYNAMIC_ATTR_FUNCS and len(node.args) >= 2:
                obj_chain = _extract_attr_chain(node.args[0])
                attr_lit = _extract_string_literal(node.args[1])
                resolved_obj = (
                    ctx.aliased_modules.get(obj_chain, obj_chain)
                    if obj_chain is not None
                    else None
                )
                if resolved_obj in target_modules or (
                    resolved_obj is not None
                    and attr_lit is not None
                    and f"{resolved_obj}.{attr_lit}" in target_full_set
                ):
                    unresolved.append(
                        AstUnresolvedItem(
                            file_path=rel_posix,
                            line_number=line_no,
                            reason=AstUnresolvedReason.DYNAMIC_CALL,
                            target_api=(
                                f"{resolved_obj}.{attr_lit}"
                                if resolved_obj and attr_lit
                                else (resolved_obj or name)
                            ),
                            expression=line_text,
                            detail=f"检测到 {name} 动态反射访问目标模块，移交 Agent 调查。",
                        )
                    )
                    continue

            # 别名符号调用：from os import system as run_cmd; run_cmd(...)
            if name in ctx.aliased_symbols:
                full_name, _ = ctx.aliased_symbols[name]
                if full_name in target_full_set:
                    unresolved.append(
                        AstUnresolvedItem(
                            file_path=rel_posix,
                            line_number=line_no,
                            reason=AstUnresolvedReason.ALIASED_IMPORT,
                            target_api=full_name,
                            expression=name,
                            detail=f"通过别名 '{name}' 调用疑似目标 '{full_name}'，移交 Agent 核实。",
                        )
                    )
                continue

            # 变量重绑定调用：fn = os.system; fn(...)
            if name in ctx.rebound_names:
                bound_target, _ = ctx.rebound_names[name]
                unresolved.append(
                    AstUnresolvedItem(
                        file_path=rel_posix,
                        line_number=line_no,
                        reason=AstUnresolvedReason.VARIABLE_REBINDING,
                        target_api=bound_target,
                        expression=name,
                        detail=f"通过重绑定变量 '{name}' 发起调用，移交 Agent 核实。",
                    )
                )
                continue

            # 确定性命中 ①：from os import system -> system(...)
            if name in ctx.direct_symbols and ctx.direct_symbols[name] in target_full_set:
                findings.append(
                    AstCallFinding(
                        file_path=rel_posix,
                        line_number=line_no,
                        col_offset=col_no,
                        target_api=ctx.direct_symbols[name],
                        call_form=AstCallForm.NAME,
                        expression=name,
                        line_text=line_text,
                    )
                )
                continue

            # 确定性命中 ②：裸内置函数调用（如 eval(...)），且未被同文件局部定义遮蔽
            if name in bare_target_names and name not in ctx.locally_defined_names:
                findings.append(
                    AstCallFinding(
                        file_path=rel_posix,
                        line_number=line_no,
                        col_offset=col_no,
                        target_api=name,
                        call_form=AstCallForm.NAME,
                        expression=name,
                        line_text=line_text,
                    )
                )
                continue

        # 3b. Call(func=Attribute) 路径
        elif isinstance(func, ast.Attribute):
            chain = _extract_attr_chain(func)
            if chain is None:
                continue

            # 动态导入：importlib.import_module("os")
            if chain.endswith("import_module") and node.args:
                mod_arg = _extract_string_literal(node.args[0])
                if mod_arg is None or mod_arg in target_modules:
                    unresolved.append(
                        AstUnresolvedItem(
                            file_path=rel_posix,
                            line_number=line_no,
                            reason=AstUnresolvedReason.DYNAMIC_CALL,
                            target_api=mod_arg or ",".join(t.raw for t in targets),
                            expression=line_text,
                            detail="检测到 importlib.import_module 动态导入，移交 Agent 调查。",
                        )
                    )
                    continue

            head = chain.split(".", 1)[0]

            # 别名模块属性调用：import os as o; o.system(...)
            aliased_full = _resolve_aliased_attr_chain(chain, ctx.aliased_modules)
            if aliased_full is not None and aliased_full in target_full_set:
                unresolved.append(
                    AstUnresolvedItem(
                        file_path=rel_posix,
                        line_number=line_no,
                        reason=AstUnresolvedReason.ALIASED_IMPORT,
                        target_api=aliased_full,
                        expression=chain,
                        detail=f"通过模块别名调用 '{chain}'（映射自 '{aliased_full}'），移交 Agent 核实。",
                    )
                )
                continue

            # 重绑定模块属性调用：m = os; m.system(...)
            if head in ctx.rebound_names:
                bound_target, _ = ctx.rebound_names[head]
                if f"{bound_target}.{chain.split('.', 1)[1]}" in target_full_set:
                    unresolved.append(
                        AstUnresolvedItem(
                            file_path=rel_posix,
                            line_number=line_no,
                            reason=AstUnresolvedReason.VARIABLE_REBINDING,
                            target_api=f"{bound_target}.{chain.split('.', 1)[1]}",
                            expression=chain,
                            detail=f"通过重绑定变量调用 '{chain}'，移交 Agent 核实。",
                        )
                    )
                continue

            # 确定性命中 ③：显式无别名 import 后的 Call(func=Attribute)（如 os.system(...)）
            if chain in target_full_set:
                mod_part = chain.rsplit(".", 1)[0]
                if mod_part in ctx.direct_modules or head in ctx.direct_modules:
                    findings.append(
                        AstCallFinding(
                            file_path=rel_posix,
                            line_number=line_no,
                            col_offset=col_no,
                            target_api=chain,
                            call_form=AstCallForm.ATTRIBUTE,
                            expression=chain,
                            line_text=line_text,
                        )
                    )
                else:
                    # 存在同名属性链但未在文件内看到显式 import（可能是参数对象或动态注入），保守标 unresolved
                    unresolved.append(
                        AstUnresolvedItem(
                            file_path=rel_posix,
                            line_number=line_no,
                            reason=AstUnresolvedReason.DYNAMIC_CALL,
                            target_api=chain,
                            expression=chain,
                            detail=f"检测到同名属性调用 '{chain}' 但未见显式 import 绑定，移交 Agent 核实接收者类型。",
                        )
                    )

    return findings, unresolved


def check_forbidden_calls_in_project(
    project_root: str | Path,
    target_apis: Sequence[str],
    *,
    structure: ProjectStructure | None = None,
) -> AstPrecheckReport:
    """对工程源码文件执行确定性 AST 禁用接口预检，并保留全部 unresolved 边界项。"""
    root_path = Path(project_root).resolve()
    parsed_targets = _parse_target_apis(target_apis)
    target_raws = tuple(t.raw for t in parsed_targets)

    if not parsed_targets:
        return AstPrecheckReport(
            project_root=root_path.as_posix(),
            target_apis=(),
            scanned_files=0,
            status=AstPrecheckStatus.NOT_APPLICABLE,
            findings=(),
            unresolved=(),
            requires_agent_investigation=True,
        )

    proj_structure = structure if structure is not None else scan_project(root_path)
    py_files = [p for p in proj_structure.source_files if p.suffix == ".py"]

    all_findings: list[AstCallFinding] = []
    all_unresolved: list[AstUnresolvedItem] = []

    for rel_path in py_files:
        abs_path = root_path / rel_path
        rel_posix = rel_path.as_posix()
        file_findings, file_unresolved = _scan_single_file(
            abs_path=abs_path,
            rel_posix=rel_posix,
            targets=parsed_targets,
        )
        all_findings.extend(file_findings)
        all_unresolved.extend(file_unresolved)

    all_findings.sort(key=lambda f: (f.file_path, f.line_number, f.col_offset, f.target_api))
    all_unresolved.sort(key=lambda u: (u.file_path, u.line_number, u.reason.value, u.expression))

    if all_findings:
        status = AstPrecheckStatus.FINDINGS_DETECTED
    elif all_unresolved:
        status = AstPrecheckStatus.NEEDS_AGENT_HANDOFF
    else:
        status = AstPrecheckStatus.NO_SUPPORTED_FINDINGS

    # 只要存在 unresolved 就必须移交 Agent；发现确定命中也交由 Agent 结合正文和例外条款完成最终四态判决
    requires_handoff = bool(all_unresolved) or bool(all_findings)

    return AstPrecheckReport(
        project_root=root_path.as_posix(),
        target_apis=target_raws,
        scanned_files=len(py_files),
        status=status,
        findings=tuple(all_findings),
        unresolved=tuple(all_unresolved),
        requires_agent_investigation=requires_handoff,
    )


def precheck_spec_rule(
    project_root: str | Path,
    rule: SpecRule,
    *,
    structure: ProjectStructure | None = None,
) -> AstPrecheckReport:
    """尝试对单条 SpecRule 执行 AST 禁用接口预检；不适用时返回 NOT_APPLICABLE。"""
    targets = extract_forbidden_api_targets(rule)
    return check_forbidden_calls_in_project(
        project_root=project_root,
        target_apis=targets,
        structure=structure,
    )


def format_ast_precheck_for_prompt(report: AstPrecheckReport) -> str:
    """将 AST 预检报告格式化为供后续 Agent 消费的紧凑提示块。"""
    if report.status == AstPrecheckStatus.NOT_APPLICABLE:
        return ""

    lines: list[str] = [
        f"【AST 确定性预检线索（扫描 {report.scanned_files} 个 .py 文件 | 目标: {', '.join(report.target_apis)} | 状态: {report.status.value}）】",
        f"- 边界声明: {report.supported_scope_note}",
    ]
    if report.findings:
        lines.append(f"- 支持范围内命中（共 {len(report.findings)} 处，仍请 read_file_snippet 核实上下文与例外条款）：")
        for finding in report.findings:
            lines.append(
                f"  * {finding.file_path}:{finding.line_number} [{finding.call_form.value}] "
                f"target={finding.target_api} | `{finding.line_text}`"
            )
    else:
        lines.append("- 支持范围内命中: 0 处")

    if report.unresolved:
        lines.append(
            f"- 未解析移交项 unresolved（共 {len(report.unresolved)} 处，必须由 Agent 进一步核查）："
        )
        for unresolved_item in report.unresolved:
            lines.append(
                f"  * {unresolved_item.file_path}:{unresolved_item.line_number} "
                f"[{unresolved_item.reason.value}] "
                f"expr=`{unresolved_item.expression}` | {unresolved_item.detail}"
            )
    return "\n".join(lines)