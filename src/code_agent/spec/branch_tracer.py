"""分支控制流、上游调用链守卫与异常继承层级静态追查模块（W12 S3）。

设计目标：
1. 针对分支、异常捕获、前置校验与守卫类条款，不仅分析目标函数自身，
   还基于 W9 find_references 与 W8 SymbolIndex 向上追查业务调用链（最多 2 跳）；
2. 提取具体条件判断（if 守卫）、异常捕获处理动作与自定义异常继承关系，
   为后续 Agent 调查与程序级“防局部武断判违规”闸门提供确定性线索。
"""
from __future__ import annotations

import ast
from collections import deque
from dataclasses import dataclass
from pathlib import Path
import re

from code_agent.analyzer.symbol_extractor import SymbolInfo
from code_agent.analyzer.symbol_index import SymbolIndex, build_symbol_index
from code_agent.spec.rule_matcher import RuleCandidateEntry, extract_rule_identifiers
from code_agent.spec.rule_parser import SpecRule
from code_agent.tools.reference_tools import ReferenceConfidence, find_references

_BRANCH_GUARD_RULE_PATTERN = re.compile(
    r"(异常|捕获|重试|守卫|白名单|黑名单|前置|校验|检查|上游|调用入口|分支|中止|拒绝|抛出|日志|告警|"
    r"except|raise|guard|retry|allowlist|whitelist|validate|caller|upstream|branch|abort)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GuardConditionInfo:
    """函数内部单条条件判断守卫摘要。"""

    line_number: int
    condition_expr: str
    action_hint: str


@dataclass(frozen=True)
class ExceptionHandlerInfo:
    """函数内部单个 except 分支摘要。"""

    line_number: int
    exception_type: str
    immediate_reraise: bool
    action_summary: str


@dataclass(frozen=True)
class FunctionBranchSummary:
    """单个函数/方法的局部控制流（条件守卫 + 异常捕获 + 抛出）静态摘要。"""

    symbol_fqn: str
    symbol_name: str
    file_path: str
    start_line: int
    end_line: int
    guards: tuple[GuardConditionInfo, ...]
    exception_handlers: tuple[ExceptionHandlerInfo, ...]
    raises: tuple[str, ...]


@dataclass(frozen=True)
class UpstreamCallerSite:
    """向上追查到的业务调用链节点（含调用点行号与上游函数自身控制流摘要）。"""

    depth: int
    callee_fqn: str
    call_file_path: str
    call_line_number: int
    confidence: str
    caller_summary: FunctionBranchSummary


@dataclass(frozen=True)
class ExceptionHierarchyHint:
    """与规则或局部代码相关的自定义异常继承关系提示。"""

    class_fqn: str
    class_name: str
    bases: tuple[str, ...]
    file_path: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class BranchTraceContext:
    """单条规范条款的分支控制流、上游调用链与异常继承静态上下文。"""

    is_branch_rule: bool
    target_functions: tuple[FunctionBranchSummary, ...]
    upstream_callers: tuple[UpstreamCallerSite, ...]
    exception_hints: tuple[ExceptionHierarchyHint, ...]
    unresolved_callers: tuple[str, ...]

    @property
    def has_clues(self) -> bool:
        """是否存在可供 Prompt 注入或报告展示的实质线索。"""
        return bool(
            self.target_functions
            or self.upstream_callers
            or self.exception_hints
            or self.unresolved_callers
        )


def is_branch_or_guard_rule(rule: SpecRule) -> bool:
    """判断规范条款是否涉及条件分支、异常捕获、重试守卫或上游前置校验。"""
    text = "\n".join([rule.title, rule.requirement, rule.target_scope, *rule.conditions])
    return _BRANCH_GUARD_RULE_PATTERN.search(text) is not None


def _summarize_stmt_action(stmts: list[ast.stmt]) -> str:
    """提炼 if / except 分支体内的关键控制流动作摘要。"""
    actions: list[str] = []
    for stmt in stmts:
        if isinstance(stmt, ast.Raise):
            expr = ast.unparse(stmt.exc) if stmt.exc is not None else "reraise"
            actions.append(f"raise {expr}")
        elif isinstance(stmt, ast.Return):
            expr = ast.unparse(stmt.value) if stmt.value is not None else "None"
            actions.append(f"return {expr}")
        elif isinstance(stmt, ast.Break):
            actions.append("break")
        elif isinstance(stmt, ast.Continue):
            actions.append("continue")
        elif isinstance(stmt, ast.If):
            nested = _summarize_stmt_action(stmt.body)
            cond = ast.unparse(stmt.test)
            actions.append(f"if {cond}: {nested or 'branch'}")
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            actions.append(f"call {ast.unparse(stmt.value.func)}(...)")
    if not actions:
        return "other_logic"
    return "; ".join(actions[:3])


def _find_function_node(
    tree: ast.Module,
    symbol: SymbolInfo,
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """在模块 AST 中精确定位与 SymbolInfo 对应的函数或方法定义节点。"""
    candidates: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != symbol.name:
            continue
        if symbol.start_line <= node.lineno <= symbol.end_line:
            candidates.append(node)
    if not candidates:
        return None
    # 若存在同名嵌套函数，优先选起始行号最贴近符号起点的外层定义
    candidates.sort(key=lambda n: abs(n.lineno - symbol.start_line))
    return candidates[0]


def _analyze_function_ast(
    project_root: Path,
    symbol: SymbolInfo,
) -> FunctionBranchSummary:
    """对单个函数/方法节点提取条件守卫、except 处理分支与显式 raise。"""
    rel_posix = symbol.file_path.as_posix()
    abs_path = project_root / symbol.file_path

    try:
        source = abs_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_posix)
    except (OSError, UnicodeDecodeError, SyntaxError):
        return FunctionBranchSummary(
            symbol_fqn=symbol.fqn,
            symbol_name=symbol.name,
            file_path=rel_posix,
            start_line=symbol.start_line,
            end_line=symbol.end_line,
            guards=(),
            exception_handlers=(),
            raises=(),
        )

    func_node = _find_function_node(tree, symbol)
    if func_node is None:
        return FunctionBranchSummary(
            symbol_fqn=symbol.fqn,
            symbol_name=symbol.name,
            file_path=rel_posix,
            start_line=symbol.start_line,
            end_line=symbol.end_line,
            guards=(),
            exception_handlers=(),
            raises=(),
        )

    guards: list[GuardConditionInfo] = []
    handlers: list[ExceptionHandlerInfo] = []
    raises: list[str] = []

    for node in ast.walk(func_node):
        if isinstance(node, ast.If):
            guards.append(
                GuardConditionInfo(
                    line_number=node.lineno,
                    condition_expr=ast.unparse(node.test),
                    action_hint=_summarize_stmt_action(node.body),
                )
            )
        elif isinstance(node, ast.ExceptHandler):
            exc_type = ast.unparse(node.type) if node.type is not None else "BaseException(bare)"
            immediate_reraise = (
                len(node.body) == 1
                and isinstance(node.body[0], ast.Raise)
                and node.body[0].exc is None
            )
            handlers.append(
                ExceptionHandlerInfo(
                    line_number=node.lineno,
                    exception_type=exc_type,
                    immediate_reraise=immediate_reraise,
                    action_summary=_summarize_stmt_action(node.body),
                )
            )
        elif isinstance(node, ast.Raise):
            exc_expr = ast.unparse(node.exc) if node.exc is not None else "reraise"
            raises.append(f"L{node.lineno}: raise {exc_expr}")

    guards.sort(key=lambda g: g.line_number)
    handlers.sort(key=lambda h: h.line_number)

    return FunctionBranchSummary(
        symbol_fqn=symbol.fqn,
        symbol_name=symbol.name,
        file_path=rel_posix,
        start_line=symbol.start_line,
        end_line=symbol.end_line,
        guards=tuple(guards),
        exception_handlers=tuple(handlers),
        raises=tuple(raises),
    )


def _locate_enclosing_function(
    symbol_index: SymbolIndex,
    file_path: str,
    line_number: int,
) -> SymbolInfo | None:
    """查找包含指定物理行号的最内层函数或方法符号。"""
    enclosing: list[SymbolInfo] = [
        sym
        for sym in symbol_index.symbol_table.symbols
        if sym.kind in ("function", "method")
        and sym.file_path.as_posix() == file_path
        and sym.start_line <= line_number <= sym.end_line
    ]
    if not enclosing:
        return None
    # 区间跨度最小者为最内层函数/方法
    enclosing.sort(key=lambda s: (s.end_line - s.start_line, s.start_line))
    return enclosing[0]


def _resolve_candidate_functions(
    entry: RuleCandidateEntry,
    symbol_index: SymbolIndex,
) -> list[SymbolInfo]:
    """将 S2 生效候选与规则中提及的函数名映射为 SymbolInfo 列表（去重保序）。"""
    resolved: list[SymbolInfo] = []
    seen_fqns: set[str] = set()

    def _add(sym: SymbolInfo) -> None:
        if sym.kind in ("function", "method") and sym.fqn not in seen_fqns:
            seen_fqns.add(sym.fqn)
            resolved.append(sym)

    for cand in entry.effective_candidates:
        if cand.symbol_name:
            lookup = symbol_index.lookup_symbol(cand.symbol_name)
            if lookup.match_mode in ("exact_fqn", "exact_name"):
                for sym in lookup.matches:
                    if sym.file_path.as_posix() == cand.file_path:
                        _add(sym)
        # 兜底按候选区间定位包裹函数
        enclosing = _locate_enclosing_function(symbol_index, cand.file_path, cand.start_line)
        if enclosing is not None:
            _add(enclosing)

    # 仅在 S2 候选未解析出任何函数/方法时，回退从规则文本提取精确点名的函数/方法符号
    if not resolved:
        for ident in extract_rule_identifiers(entry.rule):
            lookup = symbol_index.lookup_symbol(ident)
            if lookup.match_mode in ("exact_fqn", "exact_name"):
                for sym in lookup.matches:
                    _add(sym)

    return resolved


def _extract_exception_hints(
    rule: SpecRule,
    summaries: list[FunctionBranchSummary],
    symbol_index: SymbolIndex,
) -> tuple[ExceptionHierarchyHint, ...]:
    """双向收集规则与局部/上游函数异常捕获相关的自定义异常继承关系。"""
    seed_names: set[str] = set(extract_rule_identifiers(rule))
    for summary in summaries:
        for handler in summary.exception_handlers:
            for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", handler.exception_type):
                seed_names.add(token)
        for raise_text in summary.raises:
            for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", raise_text):
                seed_names.add(token)

    class_symbols = [sym for sym in symbol_index.symbol_table.symbols if sym.kind == "class"]
    hints: list[ExceptionHierarchyHint] = []
    seen_fqns: set[str] = set()

    for sym in class_symbols:
        base_short_names = {b.rsplit(".", 1)[-1] for b in sym.bases}
        is_exception_like = (
            sym.name.endswith("Error")
            or sym.name.endswith("Exception")
            or any(b.endswith(("Error", "Exception")) for b in base_short_names)
        )
        if not is_exception_like:
            continue
        if sym.name in seed_names or bool(base_short_names & seed_names):
            if sym.fqn in seen_fqns:
                continue
            seen_fqns.add(sym.fqn)
            hints.append(
                ExceptionHierarchyHint(
                    class_fqn=sym.fqn,
                    class_name=sym.name,
                    bases=sym.bases,
                    file_path=sym.file_path.as_posix(),
                    start_line=sym.start_line,
                    end_line=sym.end_line,
                )
            )

    hints.sort(key=lambda h: (h.file_path, h.start_line, h.class_fqn))
    return tuple(hints)


def trace_branch_context(
    entry: RuleCandidateEntry,
    *,
    project_root: str | Path,
    symbol_index: SymbolIndex | None = None,
    max_depth: int = 2,
    max_upstream_callers: int = 8,
) -> BranchTraceContext:
    """为单条规则静态追查目标函数控制流、上游业务调用链（最多 max_depth 跳）与异常继承层级。"""
    is_branch = is_branch_or_guard_rule(entry.rule)
    if not is_branch:
        return BranchTraceContext(
            is_branch_rule=False,
            target_functions=(),
            upstream_callers=(),
            exception_hints=(),
            unresolved_callers=(),
        )

    root = Path(project_root).resolve()
    idx = symbol_index if symbol_index is not None else build_symbol_index(root)

    target_syms = _resolve_candidate_functions(entry, idx)
    target_summaries: list[FunctionBranchSummary] = [
        _analyze_function_ast(root, sym) for sym in target_syms
    ]

    upstream_callers: list[UpstreamCallerSite] = []
    unresolved_callers: list[str] = []
    seen_caller_edges: set[tuple[str, str, int]] = set()
    visited_fqns: set[str] = {sym.fqn for sym in target_syms}

    queue: deque[tuple[SymbolInfo, int]] = deque((sym, 0) for sym in target_syms)

    while queue and len(upstream_callers) < max_upstream_callers:
        current_sym, depth = queue.popleft()
        if depth >= max_depth:
            continue

        ref_res = find_references(
            current_sym.fqn,
            project_root=root,
            symbol_index=idx,
            include_tests=False,
        )
        if not ref_res.ok or ref_res.data is None:
            continue

        for ref in ref_res.data.references:
            if ref.confidence == ReferenceConfidence.UNRESOLVED:
                unresolved_callers.append(
                    f"{ref.file_path}:{ref.line_number} [{ref.confidence.value}] "
                    f"target={current_sym.fqn} | {ref.detail}"
                )
                continue

            if ref.confidence == ReferenceConfidence.ATTRIBUTE_ACCESS:
                # 对于类方法（如 BuildEngine.build），若调用所在模块显式依赖该类所属模块（或同文件），
                # 允许作为实例方法上游候选纳入追查（保留 ATTRIBUTE_ACCESS 可信度标签）；否则记为未解析
                allow_method_attr = False
                if current_sym.kind == "method":
                    caller_mod = _locate_enclosing_function(idx, ref.file_path, ref.line_number)
                    if caller_mod is not None:
                        if caller_mod.module_name == current_sym.module_name:
                            allow_method_attr = True
                        else:
                            dep_summary = idx.inspect_module_deps(caller_mod.module_name)
                            if current_sym.module_name in dep_summary.internal_dependencies:
                                allow_method_attr = True
                if not allow_method_attr:
                    unresolved_callers.append(
                        f"{ref.file_path}:{ref.line_number} [{ref.confidence.value}] "
                        f"target={current_sym.fqn} | {ref.detail}"
                    )
                    continue

            caller_sym = _locate_enclosing_function(idx, ref.file_path, ref.line_number)
            if caller_sym is None or caller_sym.fqn == current_sym.fqn:
                continue

            edge_key = (current_sym.fqn, caller_sym.fqn, ref.line_number)
            if edge_key in seen_caller_edges:
                continue
            seen_caller_edges.add(edge_key)

            caller_summary = _analyze_function_ast(root, caller_sym)
            upstream_callers.append(
                UpstreamCallerSite(
                    depth=depth + 1,
                    callee_fqn=current_sym.fqn,
                    call_file_path=ref.file_path,
                    call_line_number=ref.line_number,
                    confidence=ref.confidence.value,
                    caller_summary=caller_summary,
                )
            )
            if len(upstream_callers) >= max_upstream_callers:
                break

            if caller_sym.fqn not in visited_fqns:
                visited_fqns.add(caller_sym.fqn)
                queue.append((caller_sym, depth + 1))

    all_summaries = [*target_summaries, *(c.caller_summary for c in upstream_callers)]
    exception_hints = _extract_exception_hints(entry.rule, all_summaries, idx)

    return BranchTraceContext(
        is_branch_rule=True,
        target_functions=tuple(target_summaries),
        upstream_callers=tuple(upstream_callers),
        exception_hints=exception_hints,
        unresolved_callers=tuple(dict.fromkeys(unresolved_callers)),
    )


def _format_function_summary_line(summary: FunctionBranchSummary) -> str:
    """将单个函数的守卫与异常捕获摘要压成单行高信噪比提示。"""
    parts: list[str] = []
    if summary.guards:
        guard_text = "; ".join(
            f"L{g.line_number} if ({g.condition_expr}) -> {g.action_hint}"
            for g in summary.guards[:4]
        )
        parts.append(f"条件守卫: {guard_text}")
    else:
        parts.append("条件守卫: 无显式 if 守卫")

    if summary.exception_handlers:
        exc_text = "; ".join(
            f"L{h.line_number} except {h.exception_type} -> "
            f"{'立即原样重抛(raise)' if h.immediate_reraise else h.action_summary}"
            for h in summary.exception_handlers[:4]
        )
        parts.append(f"异常捕获: {exc_text}")

    return (
        f"{summary.symbol_fqn} ({summary.file_path}:{summary.start_line}-{summary.end_line}) | "
        + " | ".join(parts)
    )


def format_branch_trace_for_prompt(ctx: BranchTraceContext) -> str:
    """将分支与上游调用链静态追查结果格式化为交给 Investigator 的结构化提示块。"""
    if not ctx.is_branch_rule or not ctx.has_clues:
        return ""

    lines: list[str] = [
        "【分支与上游调用链静态追查线索（W12 S3 · 仍需调用 read_file_snippet 读取完整正文核实）】",
        "- 审计硬纪律：严禁仅凭局部函数未做守卫就武断判 VIOLATED；存在上游调用方时，必须读取上游调用链源码正文并核验条件判断与异常继承关系。",
    ]

    if ctx.target_functions:
        lines.append("- 目标函数局部控制流摘要：")
        for fn in ctx.target_functions:
            lines.append(f"  * {_format_function_summary_line(fn)}")

    if ctx.upstream_callers:
        lines.append(f"- 上游业务调用方（共发现 {len(ctx.upstream_callers)} 处，下 VIOLATED 前必读正文核实）：")
        for site in ctx.upstream_callers:
            lines.append(
                f"  * [向上 {site.depth} 跳 | {site.confidence}] "
                f"{site.call_file_path}:{site.call_line_number} 调用 {site.callee_fqn} ← "
                f"{_format_function_summary_line(site.caller_summary)}"
            )

    if ctx.exception_hints:
        lines.append("- 相关异常类继承关系（请结合 except 类型核实子类是否被父类宽泛捕获）：")
        for hint in ctx.exception_hints:
            base_text = ", ".join(hint.bases) if hint.bases else "object"
            lines.append(
                f"  * {hint.class_name}({base_text}) "
                f"[{hint.file_path}:{hint.start_line}-{hint.end_line}]"
            )

    if ctx.unresolved_callers:
        lines.append("- 未解析动态/属性调用方线索（需 Agent 自行排查）：")
        for raw_item in ctx.unresolved_callers[:5]:
            lines.append(f"  * {raw_item}")

    return "\n".join(lines)


def build_call_chain_evidence_lines(ctx: BranchTraceContext) -> list[str]:
    """生成用于审计报告展示的紧凑调用链与分支上下文摘要列表。"""
    if not ctx.is_branch_rule or not ctx.has_clues:
        return []
    evidence: list[str] = []
    for fn in ctx.target_functions:
        evidence.append(f"局部: {_format_function_summary_line(fn)}")
    for site in ctx.upstream_callers:
        evidence.append(
            f"上游({site.depth}跳@{site.call_file_path}:{site.call_line_number}): "
            f"{_format_function_summary_line(site.caller_summary)}"
        )
    for hint in ctx.exception_hints:
        bases = ", ".join(hint.bases) if hint.bases else "object"
        evidence.append(
            f"异常继承: {hint.class_name}({bases}) [{hint.file_path}:{hint.start_line}-{hint.end_line}]"
        )
    return evidence