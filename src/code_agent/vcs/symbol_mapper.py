"""修改前/后双侧符号映射与行号版本对齐模块（W13 S2）。

设计原则：
1. 修改前（Old）与修改后（New）分别加载各自版本侧的源码并建立 AST 符号表：
   - 删除的函数只在 Old 侧定位；新增的函数只在 New 侧定位；修改/重命名的符号保留双侧坐标。
2. 所有符号引用强制附带版本侧标签（old_revision / new_revision），
   严禁把旧版本物理行号直接指向当前工作区文件。
3. 细粒度 Hunk 归属：方法体内改动归属到 method，不误伤整个 class；支持装饰器行感知。
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from code_agent.analyzer.project_scanner import scan_project
from code_agent.analyzer.symbol_extractor import (
    SymbolInfo,
    SymbolKind,
    UnresolvedItem,
    _module_name_from_path,
    extract_symbols_from_source,
)
from code_agent.vcs.diff_parser import (
    ChangeType,
    DiffSnapshot,
    FileDiff,
    REF_EMPTY_TREE,
    REF_INDEX,
    REF_WORKTREE,
    _run_git,
)

SymbolKey = tuple[SymbolKind, str]


class VersionSide(str, Enum):
    """符号坐标所属的版本侧标识。"""

    OLD = "old"
    NEW = "new"


class SymbolChangeKind(str, Enum):
    """符号级变更类型。"""

    ADDED = "added"
    DELETED = "deleted"
    MODIFIED = "modified"
    RENAMED = "renamed"


@dataclass(frozen=True)
class VersionedSymbolLocation:
    """绑定了明确版本侧（old/new）与版本标识的物理符号坐标。"""

    side: VersionSide
    revision: str
    ref: str
    file_path: str
    fqn: str
    name: str
    kind: SymbolKind
    module_name: str
    start_line: int
    end_line: int
    signature: str | None = None
    parent_fqn: str | None = None

    @property
    def short_revision(self) -> str:
        if self.revision in {REF_WORKTREE, REF_INDEX}:
            return self.revision
        return self.revision[:8]

    def format_citation(self) -> str:
        """输出带版本侧标签的不可混淆引用，避免旧行号误指当前物理文件。"""
        return (
            f"[{self.side.value}@{self.short_revision}:"
            f"{self.file_path}:{self.start_line}-{self.end_line}]"
        )


@dataclass(frozen=True)
class ChangedSymbol:
    """跨修改前/后双侧对齐的单个变更符号记录。"""

    change_kind: SymbolChangeKind
    symbol_kind: SymbolKind
    old_location: VersionedSymbolLocation | None
    new_location: VersionedSymbolLocation | None
    old_hunk_ranges: tuple[tuple[int, int], ...] = ()
    new_hunk_ranges: tuple[tuple[int, int], ...] = ()
    signature_changed: bool = False
    file_renamed: bool = False

    @property
    def primary_location(self) -> VersionedSymbolLocation:
        """主定位（优先新侧，纯删除时锚定在旧侧版本）。"""
        if self.new_location is not None:
            return self.new_location
        if self.old_location is not None:
            return self.old_location
        raise ValueError("ChangedSymbol 必须至少包含 old_location 或 new_location。")

    @property
    def primary_fqn(self) -> str:
        return self.primary_location.fqn

    @property
    def name(self) -> str:
        return self.primary_location.name


@dataclass(frozen=True)
class FileSymbolDiff:
    """单个文件级的双侧符号映射明细。"""

    file_diff: FileDiff
    old_module_name: str | None
    new_module_name: str | None
    changed_symbols: tuple[ChangedSymbol, ...] = ()
    skipped_reason: str | None = None
    unresolved: tuple[UnresolvedItem, ...] = ()


@dataclass(frozen=True)
class SymbolDiffMap:
    """一次 DiffSnapshot 映射产出的完整双侧变更符号图谱。"""

    snapshot: DiffSnapshot
    changed_symbols: tuple[ChangedSymbol, ...] = ()
    file_results: tuple[FileSymbolDiff, ...] = ()
    unresolved: tuple[UnresolvedItem, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def added_symbols(self) -> tuple[ChangedSymbol, ...]:
        return tuple(s for s in self.changed_symbols if s.change_kind == SymbolChangeKind.ADDED)

    @property
    def deleted_symbols(self) -> tuple[ChangedSymbol, ...]:
        return tuple(s for s in self.changed_symbols if s.change_kind == SymbolChangeKind.DELETED)

    @property
    def modified_symbols(self) -> tuple[ChangedSymbol, ...]:
        return tuple(s for s in self.changed_symbols if s.change_kind == SymbolChangeKind.MODIFIED)

    @property
    def renamed_symbols(self) -> tuple[ChangedSymbol, ...]:
        return tuple(s for s in self.changed_symbols if s.change_kind == SymbolChangeKind.RENAMED)

    @property
    def signature_changed_symbols(self) -> tuple[ChangedSymbol, ...]:
        return tuple(s for s in self.changed_symbols if s.signature_changed)


def load_file_at_revision(
    repo_root: Path,
    revision: str,
    rel_path: str | None,
) -> str | None:
    """按版本侧标识加载指定文件的源码文本（工作区读磁盘，暂存区/提交走 git show）。"""
    if rel_path is None or revision == REF_EMPTY_TREE:
        return None
    posix_path = rel_path.replace("\\", "/")

    if revision == REF_WORKTREE:
        full_path = repo_root / posix_path
        if not full_path.is_file():
            return None
        try:
            return full_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    object_spec = f":{posix_path}" if revision == REF_INDEX else f"{revision}:{posix_path}"
    proc = _run_git(repo_root, ["show", object_spec])
    if proc.returncode != 0:
        return None
    return proc.stdout


def _relative_symbol_key(symbol: SymbolInfo) -> SymbolKey:
    """生成文件内相对符号键，使重命名文件前后的同名类/方法/函数能够稳定对齐。"""
    if symbol.kind == "module":
        return ("module", "__module__")
    prefix = f"{symbol.module_name}."
    if symbol.module_name and symbol.fqn.startswith(prefix):
        qualname = symbol.fqn[len(prefix):]
    else:
        qualname = symbol.fqn
    return (symbol.kind, qualname)


def _to_versioned_location(
    symbol: SymbolInfo,
    side: VersionSide,
    revision: str,
    ref: str,
) -> VersionedSymbolLocation:
    return VersionedSymbolLocation(
        side=side,
        revision=revision,
        ref=ref,
        file_path=symbol.file_path.as_posix(),
        fqn=symbol.fqn,
        name=symbol.name,
        kind=symbol.kind,
        module_name=symbol.module_name,
        start_line=symbol.start_line,
        end_line=symbol.end_line,
        signature=symbol.signature,
        parent_fqn=symbol.parent_fqn,
    )


def _collect_decorator_starts(source_text: str) -> dict[SymbolKey, int]:
    """提取带装饰器的类/函数/方法的首个装饰器行号，防止仅改 @decorator 行时漏映射。"""
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        return {}

    starts: dict[SymbolKey, int] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if node.decorator_list:
                starts[("class", node.name)] = min(d.lineno for d in node.decorator_list)
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.decorator_list:
                    starts[("method", f"{node.name}.{item.name}")] = min(
                        d.lineno for d in item.decorator_list
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.decorator_list:
            starts[("function", node.name)] = min(d.lineno for d in node.decorator_list)
    return starts


def _ranges_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _is_range_covered_by(target: tuple[int, int], covers: list[tuple[int, int]]) -> bool:
    """判断闭合整数区间 target 是否完全被 covers 的并集覆盖。"""
    if not covers:
        return False
    merged = sorted(covers)
    cur_start, cur_end = merged[0]
    for s, e in merged[1:]:
        if s <= cur_end + 1:
            cur_end = max(cur_end, e)
        else:
            if cur_start <= target[0] and target[1] <= cur_end:
                return True
            cur_start, cur_end = s, e
    return cur_start <= target[0] and target[1] <= cur_end


def _match_hunks_to_symbols(
    symbols: list[SymbolInfo],
    hunk_ranges: list[tuple[int, int]],
    decorator_starts: dict[SymbolKey, int],
) -> dict[SymbolKey, list[tuple[int, int]]]:
    """将单侧 Hunk 物理行区间按细粒度规则映射到命中的符号键。"""
    if not symbols or not hunk_ranges:
        return {}

    module_sym: SymbolInfo | None = None
    leaf_syms: list[SymbolInfo] = []
    class_syms: list[SymbolInfo] = []
    methods_by_class: dict[str, list[SymbolInfo]] = {}

    for sym in symbols:
        if sym.kind == "module":
            module_sym = sym
        elif sym.kind == "class":
            class_syms.append(sym)
        else:
            leaf_syms.append(sym)
            if sym.kind == "method" and sym.parent_fqn is not None:
                methods_by_class.setdefault(sym.parent_fqn, []).append(sym)

    def _effective_span(sym: SymbolInfo) -> tuple[int, int]:
        key = _relative_symbol_key(sym)
        dec_start = decorator_starts.get(key, sym.start_line)
        return (min(sym.start_line, dec_start), sym.end_line)

    matched: dict[SymbolKey, list[tuple[int, int]]] = {}

    for h_range in hunk_ranges:
        hit_any_non_module = False

        # 1) 优先匹配最细粒度实体：function / method / constant
        for sym in leaf_syms:
            if _ranges_overlap(h_range, _effective_span(sym)):
                matched.setdefault(_relative_symbol_key(sym), []).append(h_range)
                hit_any_non_module = True

        # 2) 再检查 class：若该 Hunk 在类体中的重叠部分完全落在子方法内，则不误报整个 class
        for cls_sym in class_syms:
            cls_span = _effective_span(cls_sym)
            if not _ranges_overlap(h_range, cls_span):
                continue
            overlap_in_cls = (max(h_range[0], cls_span[0]), min(h_range[1], cls_span[1]))
            child_method_spans = [
                _effective_span(m)
                for m in methods_by_class.get(cls_sym.fqn, ())
                if _ranges_overlap(overlap_in_cls, _effective_span(m))
            ]
            if not _is_range_covered_by(overlap_in_cls, child_method_spans):
                matched.setdefault(_relative_symbol_key(cls_sym), []).append(h_range)
                hit_any_non_module = True

        # 3) 若未命中任何非模块符号（如顶层 import / 脚本语句），兜底归属到 module
        if not hit_any_non_module and module_sym is not None:
            matched.setdefault(_relative_symbol_key(module_sym), []).append(h_range)

    return matched


def _dedupe_ranges(ranges: list[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    return tuple(sorted(set(ranges)))


def _map_single_file_diff(
    snapshot: DiffSnapshot,
    file_diff: FileDiff,
    source_roots: tuple[Path, ...],
) -> FileSymbolDiff:
    """对单个 FileDiff 建立双侧符号表并输出对齐后的 ChangedSymbol。"""
    if file_diff.is_binary:
        return FileSymbolDiff(
            file_diff=file_diff,
            old_module_name=None,
            new_module_name=None,
            skipped_reason="binary_file",
        )

    if not file_diff.is_python_file:
        return FileSymbolDiff(
            file_diff=file_diff,
            old_module_name=None,
            new_module_name=None,
            skipped_reason="non_python_file",
        )

    old_module = (
        _module_name_from_path(Path(file_diff.old_path), source_roots)
        if file_diff.old_path and file_diff.old_path.endswith(".py")
        else None
    )
    new_module = (
        _module_name_from_path(Path(file_diff.new_path), source_roots)
        if file_diff.new_path and file_diff.new_path.endswith(".py")
        else None
    )

    old_source = (
        load_file_at_revision(snapshot.repo_path, snapshot.old_revision, file_diff.old_path)
        if old_module is not None
        else None
    )
    new_source = (
        load_file_at_revision(snapshot.repo_path, snapshot.new_revision, file_diff.new_path)
        if new_module is not None
        else None
    )

    old_syms: list[SymbolInfo] = []
    new_syms: list[SymbolInfo] = []
    unresolved: list[UnresolvedItem] = []

    if old_source is not None and file_diff.old_path is not None and old_module is not None:
        old_syms, old_unres = extract_symbols_from_source(
            old_source, Path(file_diff.old_path), old_module
        )
        unresolved.extend(old_unres)

    if new_source is not None and file_diff.new_path is not None and new_module is not None:
        new_syms, new_unres = extract_symbols_from_source(
            new_source, Path(file_diff.new_path), new_module
        )
        unresolved.extend(new_unres)

    old_hunk_ranges = [h.old_line_range for h in file_diff.hunks if h.old_line_range is not None]
    new_hunk_ranges = [h.new_line_range for h in file_diff.hunks if h.new_line_range is not None]

    changed: list[ChangedSymbol] = []

    # 情况 1：整文件新增（或仅新侧存在 Python 文件）
    if file_diff.change_type == ChangeType.ADDED or (old_source is None and new_source is not None):
        non_module = [s for s in new_syms if s.kind != "module"]
        targets = non_module if non_module else new_syms
        for sym in targets:
            loc = _to_versioned_location(
                sym, VersionSide.NEW, snapshot.new_revision, snapshot.new_ref
            )
            changed.append(
                ChangedSymbol(
                    change_kind=SymbolChangeKind.ADDED,
                    symbol_kind=sym.kind,
                    old_location=None,
                    new_location=loc,
                    new_hunk_ranges=_dedupe_ranges(new_hunk_ranges),
                )
            )
        return FileSymbolDiff(
            file_diff=file_diff,
            old_module_name=old_module,
            new_module_name=new_module,
            changed_symbols=tuple(changed),
            unresolved=tuple(unresolved),
        )

    # 情况 2：整文件删除（所有删除符号必须锚定在 Old 侧版本！）
    if file_diff.change_type == ChangeType.DELETED or (new_source is None and old_source is not None):
        non_module = [s for s in old_syms if s.kind != "module"]
        targets = non_module if non_module else old_syms
        for sym in targets:
            loc = _to_versioned_location(
                sym, VersionSide.OLD, snapshot.old_revision, snapshot.old_ref
            )
            changed.append(
                ChangedSymbol(
                    change_kind=SymbolChangeKind.DELETED,
                    symbol_kind=sym.kind,
                    old_location=loc,
                    new_location=None,
                    old_hunk_ranges=_dedupe_ranges(old_hunk_ranges),
                )
            )
        return FileSymbolDiff(
            file_diff=file_diff,
            old_module_name=old_module,
            new_module_name=new_module,
            changed_symbols=tuple(changed),
            unresolved=tuple(unresolved),
        )

    # 情况 3：文件修改 / 重命名 / 拷贝 —— 双侧分别映射再按相对符号键对齐
    old_by_key = {_relative_symbol_key(sym): sym for sym in old_syms}
    new_by_key = {_relative_symbol_key(sym): sym for sym in new_syms}

    old_dec = _collect_decorator_starts(old_source) if old_source is not None else {}
    new_dec = _collect_decorator_starts(new_source) if new_source is not None else {}

    old_matched = _match_hunks_to_symbols(old_syms, old_hunk_ranges, old_dec)
    new_matched = _match_hunks_to_symbols(new_syms, new_hunk_ranges, new_dec)

    candidate_keys: set[SymbolKey] = set(old_matched.keys()) | set(new_matched.keys())
    is_renamed = file_diff.change_type == ChangeType.RENAMED
    if is_renamed:
        # 文件重命名会改变全部符号的模块 FQN，将双侧所有非模块符号纳入对齐清单
        for key in set(old_by_key.keys()) | set(new_by_key.keys()):
            if key[0] != "module":
                candidate_keys.add(key)

    for key in sorted(candidate_keys):
        old_sym = old_by_key.get(key)
        new_sym = new_by_key.get(key)
        old_loc = (
            _to_versioned_location(
                old_sym, VersionSide.OLD, snapshot.old_revision, snapshot.old_ref
            )
            if old_sym is not None
            else None
        )
        new_loc = (
            _to_versioned_location(
                new_sym, VersionSide.NEW, snapshot.new_revision, snapshot.new_ref
            )
            if new_sym is not None
            else None
        )
        old_ranges = _dedupe_ranges(old_matched.get(key, []))
        new_ranges = _dedupe_ranges(new_matched.get(key, []))

        if old_loc is None and new_loc is not None:
            changed.append(
                ChangedSymbol(
                    change_kind=SymbolChangeKind.ADDED,
                    symbol_kind=new_loc.kind,
                    old_location=None,
                    new_location=new_loc,
                    new_hunk_ranges=new_ranges,
                    file_renamed=is_renamed,
                )
            )
        elif old_loc is not None and new_loc is None:
            changed.append(
                ChangedSymbol(
                    change_kind=SymbolChangeKind.DELETED,
                    symbol_kind=old_loc.kind,
                    old_location=old_loc,
                    new_location=None,
                    old_hunk_ranges=old_ranges,
                    file_renamed=is_renamed,
                )
            )
        elif old_loc is not None and new_loc is not None:
            has_edits = bool(old_ranges or new_ranges)
            sig_changed = old_loc.signature != new_loc.signature
            change_kind = (
                SymbolChangeKind.RENAMED
                if (is_renamed and not has_edits)
                else SymbolChangeKind.MODIFIED
            )
            changed.append(
                ChangedSymbol(
                    change_kind=change_kind,
                    symbol_kind=new_loc.kind,
                    old_location=old_loc,
                    new_location=new_loc,
                    old_hunk_ranges=old_ranges,
                    new_hunk_ranges=new_ranges,
                    signature_changed=sig_changed,
                    file_renamed=is_renamed,
                )
            )

    return FileSymbolDiff(
        file_diff=file_diff,
        old_module_name=old_module,
        new_module_name=new_module,
        changed_symbols=tuple(changed),
        unresolved=tuple(unresolved),
    )


def map_diff_to_symbols(
    snapshot: DiffSnapshot,
    *,
    source_roots: tuple[Path, ...] | None = None,
) -> SymbolDiffMap:
    """将 DiffSnapshot 映射为修改前/后双侧对齐的 SymbolDiffMap。"""
    resolved_roots = (
        source_roots
        if source_roots is not None
        else scan_project(snapshot.repo_path).source_roots
    )

    file_results: list[FileSymbolDiff] = []
    all_changed: list[ChangedSymbol] = []
    all_unresolved: list[UnresolvedItem] = []
    warnings = list(snapshot.warnings)

    for file_diff in snapshot.files:
        result = _map_single_file_diff(snapshot, file_diff, resolved_roots)
        file_results.append(result)
        all_changed.extend(result.changed_symbols)
        all_unresolved.extend(result.unresolved)

    syntax_errors = [item for item in all_unresolved if item.reason_code == "syntax_error"]
    if syntax_errors:
        bad_files = sorted({item.file_path.as_posix() for item in syntax_errors})
        warnings.append(f"存在 AST 语法解析失败文件（已记入 unresolved）: {', '.join(bad_files)}")

    sorted_changed = tuple(
        sorted(
            all_changed,
            key=lambda item: (
                item.primary_location.file_path,
                item.primary_location.start_line,
                item.primary_fqn,
                item.change_kind.value,
            ),
        )
    )

    return SymbolDiffMap(
        snapshot=snapshot,
        changed_symbols=sorted_changed,
        file_results=tuple(file_results),
        unresolved=tuple(all_unresolved),
        warnings=tuple(warnings),
    )


def format_symbol_diff_report(symbol_map: SymbolDiffMap) -> str:
    """渲染带双侧版本标签的变更符号摘要（供 CLI /review-diff 与排障使用）。"""
    snap = symbol_map.snapshot
    old_rev_label = (
        snap.old_revision
        if snap.old_revision in {REF_WORKTREE, REF_INDEX}
        else snap.old_revision[:8]
    )
    new_rev_label = (
        snap.new_revision
        if snap.new_revision in {REF_WORKTREE, REF_INDEX}
        else snap.new_revision[:8]
    )
    lines = [
        f"双侧版本: old={snap.old_ref}({old_rev_label}) -> new={snap.new_ref}({new_rev_label})",
        f"变更符号: 共 {len(symbol_map.changed_symbols)} 个 "
        f"(新增 {len(symbol_map.added_symbols)} / 修改 {len(symbol_map.modified_symbols)} / "
        f"删除 {len(symbol_map.deleted_symbols)} / 重命名 {len(symbol_map.renamed_symbols)} / "
        f"签名变化 {len(symbol_map.signature_changed_symbols)})",
    ]
    for item in symbol_map.changed_symbols:
        tags: list[str] = [item.change_kind.value, item.symbol_kind]
        if item.signature_changed:
            tags.append("sig_changed")
        if item.file_renamed:
            tags.append("file_renamed")

        loc_parts: list[str] = []
        if item.old_location is not None:
            loc_parts.append(f"old={item.old_location.format_citation()}")
        if item.new_location is not None:
            loc_parts.append(f"new={item.new_location.format_citation()}")
        lines.append(f"  - [{'/'.join(tags)}] {item.primary_fqn} | {' -> '.join(loc_parts)}")

    if symbol_map.unresolved:
        lines.append(f"未解析边界项: {len(symbol_map.unresolved)} 条")
    for warning in symbol_map.warnings:
        lines.append(f"提示: {warning}")
    return "\n".join(lines)
