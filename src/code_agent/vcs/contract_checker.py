"""接口契约破坏确定性比对器（W14 S1）。

明确支持范围（确定性静态 AST 比对）：
1. 函数/方法位置参数减少（考虑 *args 吸收与方法 self/cls、@staticmethod 差异）；
2. 新增必填参数（无默认值的位置参数或仅限关键字参数）；
3. 位置参数与仅限关键字参数（* 之后）或仅限位置参数（/ 之前）边界变动；
4. 简单静态字面量返回字典 key 删除（return {"a": ..., "b": ...}）。

诚实边界：
- 复杂类型推断、多态分发与动态构造的返回值字典一律记为 unconfirmed，不做猜测性断言。
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from enum import Enum

from code_agent.vcs.diff_parser import DiffSnapshot
from code_agent.vcs.impact_fanout import ReferenceRelation, SymbolReferenceHit
from code_agent.vcs.symbol_mapper import (
    ChangedSymbol,
    SymbolChangeKind,
    SymbolDiffMap,
    load_file_at_revision,
)


class ContractBreakingKind(str, Enum):
    """确定性接口契约破坏类别。"""

    POSITIONAL_PARAM_REMOVED = "positional_param_removed"
    REQUIRED_PARAM_ADDED = "required_param_added"
    PARAM_CHANGED_TO_KWONLY = "param_changed_to_kwonly"
    PARAM_CHANGED_TO_POSONLY = "param_changed_to_posonly"
    KEYWORD_PARAM_REMOVED = "keyword_param_removed"
    RETURN_DICT_KEY_REMOVED = "return_dict_key_removed"


@dataclass(frozen=True)
class FunctionContractSpec:
    """从单个函数/方法 AST 节点抽取的确定性参数与静态返回字典契约。"""

    fqn: str
    posonly_params: tuple[str, ...]
    pos_or_kw_params: tuple[str, ...]
    kwonly_params: tuple[str, ...]
    required_pos_params: tuple[str, ...]
    required_kwonly_params: tuple[str, ...]
    has_vararg: bool
    has_kwarg: bool
    static_return_dict_keys: frozenset[str] | None  # None 表示非纯字面量字典返回或含动态返回
    return_contract_note: str | None = None

    @property
    def all_positional_params(self) -> tuple[str, ...]:
        return self.posonly_params + self.pos_or_kw_params

    @property
    def all_keyword_params(self) -> frozenset[str]:
        return frozenset(self.pos_or_kw_params) | frozenset(self.kwonly_params)

    @property
    def max_positional_args(self) -> int | None:
        if self.has_vararg:
            return None
        return len(self.all_positional_params)


@dataclass(frozen=True)
class ContractChangeItem:
    """单个检测到的确定性接口契约破坏项（函数定义侧）。"""

    changed_symbol: ChangedSymbol
    kind: ContractBreakingKind
    detail: str
    affected_name: str  # 变更的参数名或返回字典 key 名


@dataclass(frozen=True)
class CallSiteContractViolation:
    """结合具体外部调用点 AST 核实后的确凿契约破坏证据。"""

    changed_symbol: ChangedSymbol
    reference: SymbolReferenceHit
    kind: ContractBreakingKind
    evidence: str


@dataclass(frozen=True)
class SymbolContractCheck:
    """单个变更符号的双侧契约比对结果。"""

    changed_symbol: ChangedSymbol
    old_spec: FunctionContractSpec | None
    new_spec: FunctionContractSpec | None
    breakings: tuple[ContractChangeItem, ...] = ()
    unconfirmed_notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ContractCheckReport:
    """整次 Diff 的确定性契约比对汇总。"""

    checks: tuple[SymbolContractCheck, ...] = ()
    unconfirmed_notes: tuple[str, ...] = ()

    @property
    def all_breakings(self) -> tuple[ContractChangeItem, ...]:
        return tuple(item for check in self.checks for item in check.breakings)

    def by_primary_fqn(self) -> dict[str, SymbolContractCheck]:
        return {check.changed_symbol.primary_fqn: check for check in self.checks}


def _find_function_node(
    tree: ast.AST,
    *,
    symbol_kind: str,
    symbol_name: str,
    parent_class_name: str | None,
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """按顶层函数名或类名+方法名精确定位 AST 函数定义节点。"""
    if not isinstance(tree, ast.Module):
        return None
    if symbol_kind == "function":
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol_name:
                return node
        return None
    if symbol_kind == "method" and parent_class_name is not None:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == parent_class_name:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == symbol_name:
                        return item
    return None


def _is_staticmethod(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for dec in node.decorator_list:
        if isinstance(dec, ast.Name) and dec.id == "staticmethod":
            return True
        if isinstance(dec, ast.Attribute) and dec.attr == "staticmethod":
            return True
    return False


def _extract_static_return_dict_keys(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[frozenset[str] | None, str | None]:
    """仅当函数内所有非 None return 语句均为纯字符串键字面量字典时，返回其公共 key 集合。"""
    return_nodes: list[ast.Return] = []

    class _ReturnCollector(ast.NodeVisitor):
        def visit_FunctionDef(self, sub: ast.FunctionDef) -> None:
            return

        def visit_AsyncFunctionDef(self, sub: ast.AsyncFunctionDef) -> None:
            return

        def visit_ClassDef(self, sub: ast.ClassDef) -> None:
            return

        def visit_Return(self, ret: ast.Return) -> None:
            return_nodes.append(ret)

    for stmt in node.body:
        _ReturnCollector().visit(stmt)

    value_returns = [
        ret.value
        for ret in return_nodes
        if ret.value is not None
        and not (isinstance(ret.value, ast.Constant) and ret.value.value is None)
    ]
    if not value_returns:
        return None, None

    dict_key_sets: list[frozenset[str]] = []
    saw_any_dict = False
    for expr in value_returns:
        if not isinstance(expr, ast.Dict):
            if saw_any_dict:
                return None, "返回值混合了字典字面量与动态表达式，未做完整返回字典推断。"
            return None, None
        saw_any_dict = True
        keys: set[str] = set()
        for key_node in expr.keys:
            if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                keys.add(key_node.value)
            else:
                return None, "返回字典包含解包(**d)或动态键，未做静态返回键推断。"
        dict_key_sets.append(frozenset(keys))

    if not dict_key_sets:
        return None, None
    # 多分支返回字面量字典时取所有分支的并集作为对外声明键集（若单分支则即精确键集）
    union_keys = frozenset().union(*dict_key_sets)
    return union_keys, None


def extract_function_contract(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    fqn: str,
    is_method: bool,
) -> FunctionContractSpec:
    """从函数/方法 AST 节点提取参数位置/关键字边界与简单返回字典契约。"""
    args = node.args
    posonly = [arg.arg for arg in args.posonlyargs]
    pos_or_kw = [arg.arg for arg in args.args]
    all_pos = posonly + pos_or_kw

    # 绑定实例/类方法剔除首个隐式参数（self / cls），staticmethod 不剔除
    strip_first = is_method and not _is_staticmethod(node) and len(all_pos) > 0
    num_pos_defaults = len(args.defaults)
    first_default_idx = len(all_pos) - num_pos_defaults
    pos_has_default = [idx >= first_default_idx for idx in range(len(all_pos))]

    if strip_first:
        if posonly:
            posonly = posonly[1:]
        elif pos_or_kw:
            pos_or_kw = pos_or_kw[1:]
        all_pos = all_pos[1:]
        pos_has_default = pos_has_default[1:]

    required_pos = tuple(
        name for name, has_def in zip(all_pos, pos_has_default) if not has_def
    )

    kwonly_names = tuple(arg.arg for arg in args.kwonlyargs)
    required_kwonly = tuple(
        arg.arg
        for arg, default_val in zip(args.kwonlyargs, args.kw_defaults)
        if default_val is None
    )

    ret_keys, ret_note = _extract_static_return_dict_keys(node)
    return FunctionContractSpec(
        fqn=fqn,
        posonly_params=tuple(posonly),
        pos_or_kw_params=tuple(pos_or_kw),
        kwonly_params=kwonly_names,
        required_pos_params=required_pos,
        required_kwonly_params=required_kwonly,
        has_vararg=args.vararg is not None,
        has_kwarg=args.kwarg is not None,
        static_return_dict_keys=ret_keys,
        return_contract_note=ret_note,
    )


def compare_function_contracts(
    changed_symbol: ChangedSymbol,
    old_spec: FunctionContractSpec,
    new_spec: FunctionContractSpec,
) -> tuple[tuple[ContractChangeItem, ...], tuple[str, ...]]:
    """按 W14 S1 确定性边界比对旧/新两个函数契约。"""
    breakings: list[ContractChangeItem] = []
    notes: list[str] = []

    old_pos = old_spec.all_positional_params
    new_pos = new_spec.all_positional_params
    old_pos_set = set(old_pos)
    new_pos_set = set(new_pos)
    new_kwonly_set = set(new_spec.kwonly_params)
    new_posonly_set = set(new_spec.posonly_params)
    old_kw_accept = old_spec.all_keyword_params
    new_kw_accept = new_spec.all_keyword_params

    # 1. 原位置参数被改为仅限关键字参数（* 之后）
    moved_to_kwonly: set[str] = set()
    for name in old_pos:
        if name not in new_pos_set and name in new_kwonly_set:
            moved_to_kwonly.add(name)
            breakings.append(
                ContractChangeItem(
                    changed_symbol=changed_symbol,
                    kind=ContractBreakingKind.PARAM_CHANGED_TO_KWONLY,
                    affected_name=name,
                    detail=f"参数 '{name}' 由位置可传参数改为仅限关键字参数（* 之后），按位置传参的调用方将触发 TypeError。",
                )
            )

    # 2. 位置参数总数减少（且新签名没有 *args 兜底）
    if not new_spec.has_vararg and len(new_pos) < len(old_pos):
        removed_pos_names = [
            name for name in old_pos if name not in new_pos_set and name not in moved_to_kwonly
        ]
        if removed_pos_names or not moved_to_kwonly:
            target_label = ", ".join(removed_pos_names) if removed_pos_names else f"{len(old_pos)}->{len(new_pos)}"
            breakings.append(
                ContractChangeItem(
                    changed_symbol=changed_symbol,
                    kind=ContractBreakingKind.POSITIONAL_PARAM_REMOVED,
                    affected_name=removed_pos_names[0] if removed_pos_names else target_label,
                    detail=(
                        f"可接受位置参数数量由 {len(old_pos)} 减少为 {len(new_pos)}"
                        f"（移除: {target_label}），传入旧位置实参数量的调用方将触发 TypeError。"
                    ),
                )
            )

    # 3. 原可按关键字传入的参数改为仅限位置参数（/ 之前）或被移除（且无 **kwargs 兜底）
    if not new_spec.has_kwarg:
        for name in sorted(old_kw_accept):
            if name in new_posonly_set:
                breakings.append(
                    ContractChangeItem(
                        changed_symbol=changed_symbol,
                        kind=ContractBreakingKind.PARAM_CHANGED_TO_POSONLY,
                        affected_name=name,
                        detail=f"参数 '{name}' 改为仅限位置参数（/ 之前），按关键字 {name}=... 传参的调用方将触发 TypeError。",
                    )
                )
            elif name not in new_kw_accept and name not in old_pos_set:
                breakings.append(
                    ContractChangeItem(
                        changed_symbol=changed_symbol,
                        kind=ContractBreakingKind.KEYWORD_PARAM_REMOVED,
                        affected_name=name,
                        detail=f"仅限关键字参数 '{name}' 已被移除，按关键字 {name}=... 传参的调用方将触发 TypeError。",
                    )
                )

    # 4. 新增必填参数（无默认值：含位置必填与仅限关键字必填；也覆盖原可选参数删掉默认值变必填）
    old_required_all = set(old_spec.required_pos_params) | set(old_spec.required_kwonly_params)
    for name in new_spec.required_pos_params:
        if name not in old_required_all:
            breakings.append(
                ContractChangeItem(
                    changed_symbol=changed_symbol,
                    kind=ContractBreakingKind.REQUIRED_PARAM_ADDED,
                    affected_name=name,
                    detail=f"新增必填位置参数 '{name}'（无默认值），未传该参数的既有调用方将触发 TypeError。",
                )
            )
    for name in new_spec.required_kwonly_params:
        if name not in old_required_all:
            breakings.append(
                ContractChangeItem(
                    changed_symbol=changed_symbol,
                    kind=ContractBreakingKind.REQUIRED_PARAM_ADDED,
                    affected_name=name,
                    detail=f"新增必填仅限关键字参数 '{name}'（无默认值），未显式传 {name}=... 的既有调用方将触发 TypeError。",
                )
            )

    # 5. 简单字面量返回字典 key 删除
    if old_spec.static_return_dict_keys is not None and new_spec.static_return_dict_keys is not None:
        removed_keys = sorted(old_spec.static_return_dict_keys - new_spec.static_return_dict_keys)
        for key in removed_keys:
            breakings.append(
                ContractChangeItem(
                    changed_symbol=changed_symbol,
                    kind=ContractBreakingKind.RETURN_DICT_KEY_REMOVED,
                    affected_name=key,
                    detail=f"静态字面量返回字典移除了键 '{key}'（旧键集: {sorted(old_spec.static_return_dict_keys)} -> 新键集: {sorted(new_spec.static_return_dict_keys)}）。",
                )
            )
    else:
        for note in (old_spec.return_contract_note, new_spec.return_contract_note):
            if note:
                notes.append(f"{changed_symbol.primary_fqn}: {note}")

    return tuple(breakings), tuple(notes)


def check_symbol_contracts(symbol_map: SymbolDiffMap) -> ContractCheckReport:
    """对 SymbolDiffMap 中全部发生修改/重命名的函数与方法执行双侧契约比对。"""
    snapshot = symbol_map.snapshot
    checks: list[SymbolContractCheck] = []
    all_notes: list[str] = []

    source_cache: dict[tuple[str, str], ast.AST | None] = {}

    def _get_tree(revision: str, file_path: str) -> ast.AST | None:
        cache_key = (revision, file_path)
        if cache_key in source_cache:
            return source_cache[cache_key]
        src = load_file_at_revision(snapshot.repo_path, revision, file_path)
        if src is None:
            source_cache[cache_key] = None
            return None
        try:
            parsed: ast.AST | None = ast.parse(src, filename=file_path)
        except SyntaxError:
            parsed = None
        source_cache[cache_key] = parsed
        return parsed

    for item in symbol_map.changed_symbols:
        if item.symbol_kind not in ("function", "method"):
            continue
        if item.change_kind not in (SymbolChangeKind.MODIFIED, SymbolChangeKind.RENAMED):
            continue
        if item.old_location is None or item.new_location is None:
            continue

        old_tree = _get_tree(item.old_location.revision, item.old_location.file_path)
        new_tree = _get_tree(item.new_location.revision, item.new_location.file_path)
        if old_tree is None or new_tree is None:
            continue

        old_parent = (
            item.old_location.parent_fqn.rsplit(".", 1)[-1]
            if item.symbol_kind == "method" and item.old_location.parent_fqn
            else None
        )
        new_parent = (
            item.new_location.parent_fqn.rsplit(".", 1)[-1]
            if item.symbol_kind == "method" and item.new_location.parent_fqn
            else None
        )
        old_node = _find_function_node(
            old_tree,
            symbol_kind=item.symbol_kind,
            symbol_name=item.old_location.name,
            parent_class_name=old_parent,
        )
        new_node = _find_function_node(
            new_tree,
            symbol_kind=item.symbol_kind,
            symbol_name=item.new_location.name,
            parent_class_name=new_parent,
        )
        if old_node is None or new_node is None:
            continue

        is_method = item.symbol_kind == "method"
        old_spec = extract_function_contract(old_node, fqn=item.old_location.fqn, is_method=is_method)
        new_spec = extract_function_contract(new_node, fqn=item.new_location.fqn, is_method=is_method)
        breakings, notes = compare_function_contracts(item, old_spec, new_spec)
        checks.append(
            SymbolContractCheck(
                changed_symbol=item,
                old_spec=old_spec,
                new_spec=new_spec,
                breakings=breakings,
                unconfirmed_notes=notes,
            )
        )
        all_notes.extend(notes)

    return ContractCheckReport(checks=tuple(checks), unconfirmed_notes=tuple(all_notes))


def _find_call_node_at_line(tree: ast.AST, line_number: int, target_name: str) -> ast.Call | None:
    """在指定行号精确查找调用目标符号的 ast.Call 节点。"""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if node.lineno != line_number:
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == target_name:
            return node
        if isinstance(func, ast.Attribute) and func.attr == target_name:
            return node
    return None


def _find_removed_key_subscript_in_scope(
    tree: ast.AST,
    call_node: ast.Call,
    removed_keys: set[str],
) -> tuple[str, int] | None:
    """检查调用结果是否直接或经局部变量下标访问了被移除的返回字典键（如 res['old_key']）。"""
    if not removed_keys:
        return None

    # 1. 链式直接下标访问：func(...)["old_key"]
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Subscript)
            and node.value is call_node
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
            and node.slice.value in removed_keys
        ):
            return node.slice.value, node.lineno

    # 2. 简单赋值后同一作用域内下标访问：res = func(...); ... res["old_key"]
    assigned_var: str | None = None
    enclosing_body: list[ast.stmt] | None = None

    def _scan_stmts(stmts: list[ast.stmt]) -> None:
        nonlocal assigned_var, enclosing_body
        for stmt in stmts:
            if (
                isinstance(stmt, ast.Assign)
                and stmt.value is call_node
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                assigned_var = stmt.targets[0].id
                enclosing_body = stmts
                return
            if (
                isinstance(stmt, ast.AnnAssign)
                and stmt.value is call_node
                and isinstance(stmt.target, ast.Name)
            ):
                assigned_var = stmt.target.id
                enclosing_body = stmts
                return
            for child_attr in ("body", "orelse", "finalbody"):
                child = getattr(stmt, child_attr, None)
                if isinstance(child, list):
                    _scan_stmts(child)
                    if assigned_var is not None:
                        return

    if isinstance(tree, ast.Module):
        _scan_stmts(tree.body)

    if assigned_var is None or enclosing_body is None:
        return None

    for stmt in enclosing_body:
        if getattr(stmt, "lineno", 0) < call_node.lineno:
            continue
        for sub in ast.walk(stmt):
            if (
                isinstance(sub, ast.Subscript)
                and isinstance(sub.value, ast.Name)
                and sub.value.id == assigned_var
                and isinstance(sub.slice, ast.Constant)
                and isinstance(sub.slice.value, str)
                and sub.slice.value in removed_keys
            ):
                return sub.slice.value, sub.lineno
    return None


def verify_call_site_against_contract(
    snapshot: DiffSnapshot,
    contract_check: SymbolContractCheck,
    hit: SymbolReferenceHit,
) -> tuple[CallSiteContractViolation, ...]:
    """结合具体直接调用点 AST 验证该调用是否确定违反新契约（含 *args/**kwargs 展开时保守不误报）。"""
    if hit.relation != ReferenceRelation.DIRECT:
        return ()
    if not contract_check.breakings or contract_check.new_spec is None:
        return ()

    caller_src = load_file_at_revision(snapshot.repo_path, hit.revision, hit.file_path)
    if caller_src is None:
        return ()
    try:
        caller_tree = ast.parse(caller_src, filename=hit.file_path)
    except SyntaxError:
        return ()

    changed_symbol = contract_check.changed_symbol
    new_spec = contract_check.new_spec
    call_node = _find_call_node_at_line(caller_tree, hit.line_number, changed_symbol.name)
    if call_node is None:
        return ()

    violations: list[CallSiteContractViolation] = []
    has_starred = any(isinstance(arg, ast.Starred) for arg in call_node.args)
    has_double_star = any(kw.arg is None for kw in call_node.keywords)

    # 参数调用点静态实参校验（存在 *args / **kwargs 动态解包时保守跳过，避免误报）
    if not has_starred and not has_double_star:
        pos_count = len(call_node.args)
        passed_kw_names = {kw.arg for kw in call_node.keywords if kw.arg is not None}

        # A. 实参位置个数超过新签名上限（覆盖“位置参数减少”与“参数改 kwonly”）
        max_pos = new_spec.max_positional_args
        if max_pos is not None and pos_count > max_pos:
            has_kwonly_shift = any(
                b.kind == ContractBreakingKind.PARAM_CHANGED_TO_KWONLY
                for b in contract_check.breakings
            )
            kind = (
                ContractBreakingKind.PARAM_CHANGED_TO_KWONLY
                if has_kwonly_shift
                else ContractBreakingKind.POSITIONAL_PARAM_REMOVED
            )
            violations.append(
                CallSiteContractViolation(
                    changed_symbol=changed_symbol,
                    reference=hit,
                    kind=kind,
                    evidence=(
                        f"调用点 {hit.format_citation()} 传入了 {pos_count} 个位置参数，"
                        f"但新签名 `{changed_symbol.new_location.signature if changed_symbol.new_location else ''}` "
                        f"最多仅接受 {max_pos} 个位置参数。"
                    ),
                )
            )

        # B. 缺少新签名的必填参数（位置必填或仅限关键字必填）
        bound_pos_names = set(new_spec.all_positional_params[:pos_count])
        for req_pos in new_spec.required_pos_params:
            if req_pos in new_spec.posonly_params:
                if req_pos not in bound_pos_names:
                    violations.append(
                        CallSiteContractViolation(
                            changed_symbol=changed_symbol,
                            reference=hit,
                            kind=ContractBreakingKind.REQUIRED_PARAM_ADDED,
                            evidence=(
                                f"调用点 {hit.format_citation()} 缺少必填位置参数 '{req_pos}'。"
                            ),
                        )
                    )
            else:
                if req_pos not in bound_pos_names and req_pos not in passed_kw_names:
                    violations.append(
                        CallSiteContractViolation(
                            changed_symbol=changed_symbol,
                            reference=hit,
                            kind=ContractBreakingKind.REQUIRED_PARAM_ADDED,
                            evidence=(
                                f"调用点 {hit.format_citation()} 未提供新增必填参数 '{req_pos}'。"
                            ),
                        )
                    )
        for req_kw in new_spec.required_kwonly_params:
            if req_kw not in passed_kw_names:
                violations.append(
                    CallSiteContractViolation(
                        changed_symbol=changed_symbol,
                        reference=hit,
                        kind=ContractBreakingKind.REQUIRED_PARAM_ADDED,
                        evidence=(
                            f"调用点 {hit.format_citation()} 未传入必填仅限关键字参数 '{req_kw}=...'。"
                        ),
                    )
                )

        # C. 传入了新签名不再接受的关键字参数
        if not new_spec.has_kwarg:
            for kw_name in sorted(passed_kw_names):
                if kw_name not in new_spec.all_keyword_params:
                    kind = (
                        ContractBreakingKind.PARAM_CHANGED_TO_POSONLY
                        if kw_name in new_spec.posonly_params
                        else ContractBreakingKind.KEYWORD_PARAM_REMOVED
                    )
                    violations.append(
                        CallSiteContractViolation(
                            changed_symbol=changed_symbol,
                            reference=hit,
                            kind=kind,
                            evidence=(
                                f"调用点 {hit.format_citation()} 传入了关键字参数 '{kw_name}='，"
                                f"但新签名不再接受该关键字参数。"
                            ),
                        )
                    )

    # D. 返回字典移除键的直接下标消费检查（func()['old_key'] 或 res = func(); res['old_key']）
    removed_keys = {
        b.affected_name
        for b in contract_check.breakings
        if b.kind == ContractBreakingKind.RETURN_DICT_KEY_REMOVED
    }
    key_hit = _find_removed_key_subscript_in_scope(caller_tree, call_node, removed_keys)
    if key_hit is not None:
        removed_key, access_line = key_hit
        violations.append(
            CallSiteContractViolation(
                changed_symbol=changed_symbol,
                reference=hit,
                kind=ContractBreakingKind.RETURN_DICT_KEY_REMOVED,
                evidence=(
                    f"调用点 {hit.format_citation()}（消费位置 {hit.file_path}:{access_line}）"
                    f"通过下标访问了已被移除的返回字典键 '{removed_key}'，运行时将触发 KeyError。"
                ),
            )
        )

    return tuple(violations)
