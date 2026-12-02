"""变更符号的业务引用与测试引用分离扇出模块（W13 S3）。

设计原则：
1. 复用 W9 AST 引用扫描器，并兼容已删除/重命名符号（允许以 Old 侧定义构造查询目标，
   专门捕获新版本中仍残留的旧符号/旧模块调用点与悬空导入）。
2. 严格分离“业务代码引用（business）”与“测试代码引用（test）”，为 W14 候选测试定位提供输入。
3. 严格分离“直接引用（direct）”、“同名属性存疑引用（suspect_attribute）”与“未解析线索（unresolved）”，
   不将弱匹配混同为确定性调用关系。
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Literal

from code_agent.analyzer.project_scanner import (
    IGNORED_DIRS,
    TEST_DIR_NAMES,
    scan_project,
)
from code_agent.analyzer.symbol_extractor import SymbolInfo
from code_agent.analyzer.symbol_index import SymbolIndex
from code_agent.tools.reference_tools import (
    DEFAULT_MAX_LINE_CHARS,
    ReferenceConfidence,
    ReferenceItem,
    _ReferenceVisitor,
    _TargetSpec,
    _extract_local_bindings,
    _resolve_module_identity,
    _resolve_relative_module,
    build_reexport_map,
)
from code_agent.vcs.diff_parser import (
    REF_EMPTY_TREE,
    REF_INDEX,
    REF_WORKTREE,
    _normalize_git_path,
    _run_git,
)
from code_agent.vcs.symbol_mapper import (
    ChangedSymbol,
    SymbolChangeKind,
    SymbolDiffMap,
    VersionSide,
    VersionedSymbolLocation,
    load_file_at_revision,
)


class CallerScope(str, Enum):
    """引用方代码归属域：业务源码 vs 测试代码。"""

    BUSINESS = "business"
    TEST = "test"


class ReferenceRelation(str, Enum):
    """静态引用关系确定性分层。"""

    DIRECT = "direct"                        # 同文件直接引用 / 跨文件显式导入调用或绑定
    SUSPECT_ATTRIBUTE = "suspect_attribute"  # 同名属性存疑引用（无法静态确定接收者类型）
    UNRESOLVED = "unresolved"                # 动态属性反射（getattr 等）或星号导入


_RELATION_RANK: dict[ReferenceRelation, int] = {
    ReferenceRelation.DIRECT: 0,
    ReferenceRelation.SUSPECT_ATTRIBUTE: 1,
    ReferenceRelation.UNRESOLVED: 2,
}


@dataclass(frozen=True)
class SymbolReferenceHit:
    """单条变更符号的引用命中记录（附带扫描版本侧与业务/测试、直接/存疑标签）。"""

    file_path: str
    line_number: int
    col_offset: int
    revision: str
    caller_scope: CallerScope
    relation: ReferenceRelation
    confidence: ReferenceConfidence
    target_fqn: str
    matched_via_side: VersionSide
    line_text: str
    detail: str
    line_truncated: bool = False

    @property
    def short_revision(self) -> str:
        if self.revision in {REF_WORKTREE, REF_INDEX}:
            return self.revision
        return self.revision[:8]

    def format_citation(self) -> str:
        return f"[new@{self.short_revision}:{self.file_path}:{self.line_number}]"


@dataclass(frozen=True)
class SymbolFanoutEntry:
    """单个变更符号的业务/测试、直接/存疑分离引用扇出结果。"""

    changed_symbol: ChangedSymbol
    business_direct: tuple[SymbolReferenceHit, ...] = ()
    business_suspect: tuple[SymbolReferenceHit, ...] = ()
    business_unresolved: tuple[SymbolReferenceHit, ...] = ()
    test_direct: tuple[SymbolReferenceHit, ...] = ()
    test_suspect: tuple[SymbolReferenceHit, ...] = ()
    test_unresolved: tuple[SymbolReferenceHit, ...] = ()

    @property
    def all_business_refs(self) -> tuple[SymbolReferenceHit, ...]:
        return self.business_direct + self.business_suspect + self.business_unresolved

    @property
    def all_test_refs(self) -> tuple[SymbolReferenceHit, ...]:
        return self.test_direct + self.test_suspect + self.test_unresolved

    @property
    def all_direct_refs(self) -> tuple[SymbolReferenceHit, ...]:
        return self.business_direct + self.test_direct

    @property
    def all_suspect_refs(self) -> tuple[SymbolReferenceHit, ...]:
        return self.business_suspect + self.test_suspect

    @property
    def total_refs(self) -> int:
        return len(self.all_business_refs) + len(self.all_test_refs)

    @property
    def candidate_test_files(self) -> tuple[str, ...]:
        return tuple(sorted({hit.file_path for hit in self.all_test_refs}))


@dataclass(frozen=True)
class ImpactFanoutReport:
    """整次 Diff 变更符号的引用扇出汇总报告。"""

    symbol_map: SymbolDiffMap
    scanned_revision: str
    entries: tuple[SymbolFanoutEntry, ...] = ()
    scanned_business_files: int = 0
    scanned_test_files: int = 0
    skipped_files: int = 0
    warnings: tuple[str, ...] = ()

    @property
    def all_business_direct(self) -> tuple[SymbolReferenceHit, ...]:
        return tuple(hit for entry in self.entries for hit in entry.business_direct)

    @property
    def all_business_suspect(self) -> tuple[SymbolReferenceHit, ...]:
        return tuple(hit for entry in self.entries for hit in entry.business_suspect)

    @property
    def all_test_direct(self) -> tuple[SymbolReferenceHit, ...]:
        return tuple(hit for entry in self.entries for hit in entry.test_direct)

    @property
    def all_test_suspect(self) -> tuple[SymbolReferenceHit, ...]:
        return tuple(hit for entry in self.entries for hit in entry.test_suspect)

    @property
    def candidate_test_files(self) -> tuple[str, ...]:
        return tuple(sorted({path for entry in self.entries for path in entry.candidate_test_files}))


@dataclass(frozen=True)
class _ParsedFileUnit:
    """单次扇出过程中已解析缓存的目标文件单元，避免跨多符号重复解析 AST。"""

    rel_path: Path
    file_posix: str
    caller_scope: CallerScope
    source_module: str
    is_package: bool
    source_lines: list[str]
    tree: ast.AST


def _is_test_path(rel_path: Path) -> bool:
    """按目录名与常见 pytest 文件命名规则判定测试代码路径。"""
    if any(part.lower() in TEST_DIR_NAMES for part in rel_path.parts[:-1]):
        return True
    name = rel_path.name.lower()
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def _is_ignored_path(rel_path: Path) -> bool:
    return any(part in IGNORED_DIRS for part in rel_path.parts[:-1])


def _list_python_files_at_revision(
    repo_root: Path,
    revision: str,
    symbol_index: SymbolIndex | None,
) -> tuple[list[tuple[Path, CallerScope]], tuple[Path, ...]]:
    """按目标版本侧列出全部待扫描的 Python 文件及业务/测试分类。"""
    structure = (
        symbol_index.structure
        if symbol_index is not None and symbol_index.structure.project_root.resolve() == repo_root.resolve()
        else scan_project(repo_root)
    )
    source_roots = structure.source_roots or (Path("."),)

    if revision == REF_WORKTREE:
        jobs: list[tuple[Path, CallerScope]] = []
        seen: set[str] = set()
        for rel in structure.source_files:
            posix = rel.as_posix()
            if posix in seen:
                continue
            seen.add(posix)
            scope = CallerScope.TEST if _is_test_path(rel) else CallerScope.BUSINESS
            jobs.append((rel, scope))
        for rel in structure.test_files:
            posix = rel.as_posix()
            if posix in seen:
                continue
            seen.add(posix)
            jobs.append((rel, CallerScope.TEST))
        jobs.sort(key=lambda item: item[0].as_posix())
        return jobs, source_roots

    if revision == REF_EMPTY_TREE:
        return [], source_roots

    if revision == REF_INDEX:
        proc = _run_git(repo_root, ["ls-files"])
    else:
        proc = _run_git(repo_root, ["ls-tree", "-r", "--name-only", revision])

    if proc.returncode != 0:
        return [], source_roots

    jobs_rev: list[tuple[Path, CallerScope]] = []
    for raw_line in proc.stdout.splitlines():
        cleaned = _normalize_git_path(raw_line)
        if not cleaned.endswith(".py"):
            continue
        rel = Path(cleaned)
        if _is_ignored_path(rel):
            continue
        scope = CallerScope.TEST if _is_test_path(rel) else CallerScope.BUSINESS
        jobs_rev.append((rel, scope))
    jobs_rev.sort(key=lambda item: item[0].as_posix())
    return jobs_rev, source_roots


def _location_to_symbol_info(loc: VersionedSymbolLocation) -> SymbolInfo:
    return SymbolInfo(
        fqn=loc.fqn,
        name=loc.name,
        kind=loc.kind,
        module_name=loc.module_name,
        file_path=Path(loc.file_path),
        start_line=loc.start_line,
        end_line=loc.end_line,
        signature=loc.signature,
        parent_fqn=loc.parent_fqn,
    )


def _confidence_to_relation(confidence: ReferenceConfidence) -> ReferenceRelation:
    if confidence in (
        ReferenceConfidence.SAME_FILE_CALL,
        ReferenceConfidence.EXPLICIT_IMPORT_CALL,
    ):
        return ReferenceRelation.DIRECT
    if confidence == ReferenceConfidence.ATTRIBUTE_ACCESS:
        return ReferenceRelation.SUSPECT_ATTRIBUTE
    return ReferenceRelation.UNRESOLVED


def _make_line_preview(source_lines: list[str], lineno: int, max_line_chars: int) -> tuple[str, bool]:
    raw_line = source_lines[lineno - 1] if 1 <= lineno <= len(source_lines) else ""
    truncated = len(raw_line) > max_line_chars
    preview = raw_line[:max_line_chars] if truncated else raw_line
    return preview, truncated


def _scan_explicit_import_bindings(
    unit: _ParsedFileUnit,
    *,
    target_symbol: SymbolInfo,
    matched_via_side: VersionSide,
    scanned_revision: str,
    max_line_chars: int,
) -> list[SymbolReferenceHit]:
    """扫描针对已删除/重命名符号或模块级变更的显式 import / from-import 语句。"""
    hits: list[SymbolReferenceHit] = []
    target_mod = target_symbol.module_name
    if not target_mod:
        return hits

    for node in ast.walk(unit.tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                is_match = (
                    alias.name == target_mod
                    or (target_symbol.kind == "module" and alias.name.startswith(f"{target_mod}."))
                )
                if is_match:
                    preview, truncated = _make_line_preview(
                        unit.source_lines, node.lineno, max_line_chars
                    )
                    hits.append(
                        SymbolReferenceHit(
                            file_path=unit.file_posix,
                            line_number=node.lineno,
                            col_offset=node.col_offset,
                            revision=scanned_revision,
                            caller_scope=unit.caller_scope,
                            relation=ReferenceRelation.DIRECT,
                            confidence=ReferenceConfidence.EXPLICIT_IMPORT_CALL,
                            target_fqn=target_symbol.fqn,
                            matched_via_side=matched_via_side,
                            line_text=preview,
                            detail=f"显式导入目标模块 import {alias.name}。",
                            line_truncated=truncated,
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                base_mod = _resolve_relative_module(
                    unit.source_module, unit.is_package, node.level, node.module
                )
            else:
                base_mod = node.module or ""
            if not base_mod:
                continue

            for alias in node.names:
                if alias.name == "*":
                    continue
                if target_symbol.kind == "module":
                    imported_fqn = f"{base_mod}.{alias.name}"
                    is_mod_match = base_mod == target_mod or imported_fqn == target_mod
                    if is_mod_match:
                        preview, truncated = _make_line_preview(
                            unit.source_lines, node.lineno, max_line_chars
                        )
                        hits.append(
                            SymbolReferenceHit(
                                file_path=unit.file_posix,
                                line_number=node.lineno,
                                col_offset=node.col_offset,
                                revision=scanned_revision,
                                caller_scope=unit.caller_scope,
                                relation=ReferenceRelation.DIRECT,
                                confidence=ReferenceConfidence.EXPLICIT_IMPORT_CALL,
                                target_fqn=target_symbol.fqn,
                                matched_via_side=matched_via_side,
                                line_text=preview,
                                detail=f"显式导入目标模块成员 from {base_mod} import {alias.name}。",
                                line_truncated=truncated,
                            )
                        )
                else:
                    if base_mod == target_mod and alias.name == target_symbol.name:
                        preview, truncated = _make_line_preview(
                            unit.source_lines, node.lineno, max_line_chars
                        )
                        hits.append(
                            SymbolReferenceHit(
                                file_path=unit.file_posix,
                                line_number=node.lineno,
                                col_offset=node.col_offset,
                                revision=scanned_revision,
                                caller_scope=unit.caller_scope,
                                relation=ReferenceRelation.DIRECT,
                                confidence=ReferenceConfidence.EXPLICIT_IMPORT_CALL,
                                target_fqn=target_symbol.fqn,
                                matched_via_side=matched_via_side,
                                line_text=preview,
                                detail=f"显式导入目标符号 from {base_mod} import {alias.name}。",
                                line_truncated=truncated,
                            )
                        )
    return hits


def _scan_unit_for_target(
    unit: _ParsedFileUnit,
    *,
    target_symbol: SymbolInfo,
    matched_via_side: VersionSide,
    scanned_revision: str,
    known_modules: set[str],
    include_attribute_access: bool,
    include_import_statements: bool,
    max_line_chars: int,
    reexport_map: dict[tuple[str, str], tuple[str, str]] | None = None,
) -> list[SymbolReferenceHit]:
    """在已解析文件单元中扫描单个目标符号的全部引用。"""
    hits: list[SymbolReferenceHit] = []
    if include_import_statements:
        hits.extend(
            _scan_explicit_import_bindings(
                unit,
                target_symbol=target_symbol,
                matched_via_side=matched_via_side,
                scanned_revision=scanned_revision,
                max_line_chars=max_line_chars,
            )
        )

    if target_symbol.kind == "module":
        return hits

    bindings = _extract_local_bindings(
        unit.tree, unit.source_module, unit.is_package, known_modules
    )
    owner_class_name = (
        target_symbol.parent_fqn.rsplit(".", 1)[-1]
        if target_symbol.kind == "method" and target_symbol.parent_fqn
        else None
    )
    spec = _TargetSpec(
        symbol=target_symbol,
        short_name=target_symbol.name,
        owner_class_name=owner_class_name,
    )
    ref_scope: Literal["source", "test"] = (
        "test" if unit.caller_scope == CallerScope.TEST else "source"
    )
    visitor = _ReferenceVisitor(
        file_posix=unit.file_posix,
        scope=ref_scope,
        source_lines=unit.source_lines,
        bindings=bindings,
        targets=(spec,),
        include_attribute_access=include_attribute_access,
        max_line_chars=max_line_chars,
        reexport_map=reexport_map,
    )
    visitor.visit(unit.tree)

    for star_line, star_mod in bindings.star_imports:
        if star_mod == target_symbol.module_name:
            preview, truncated = _make_line_preview(unit.source_lines, star_line, max_line_chars)
            visitor.items.append(
                ReferenceItem(
                    file_path=unit.file_posix,
                    line_number=star_line,
                    col_offset=0,
                    confidence=ReferenceConfidence.UNRESOLVED,
                    scope=ref_scope,
                    target_fqn=target_symbol.fqn,
                    line_text=preview,
                    detail=f"存在星号导入 from {star_mod} import *，无法静态跟踪潜在引用。",
                    line_truncated=truncated,
                )
            )

    for item in visitor.items:
        hits.append(
            SymbolReferenceHit(
                file_path=item.file_path,
                line_number=item.line_number,
                col_offset=item.col_offset,
                revision=scanned_revision,
                caller_scope=unit.caller_scope,
                relation=_confidence_to_relation(item.confidence),
                confidence=item.confidence,
                target_fqn=item.target_fqn,
                matched_via_side=matched_via_side,
                line_text=item.line_text,
                detail=item.detail,
                line_truncated=item.line_truncated,
            )
        )
    return hits


def _dedupe_and_sort_hits(hits: list[SymbolReferenceHit]) -> list[SymbolReferenceHit]:
    """按位置、目标 FQN、关系与版本侧去重并确定性排序。"""
    seen: set[tuple[str, int, int, str, ReferenceRelation, VersionSide]] = set()
    unique: list[SymbolReferenceHit] = []
    for hit in hits:
        key = (
            hit.file_path,
            hit.line_number,
            hit.col_offset,
            hit.target_fqn,
            hit.relation,
            hit.matched_via_side,
        )
        if key not in seen:
            seen.add(key)
            unique.append(hit)

    unique.sort(
        key=lambda item: (
            _RELATION_RANK[item.relation],
            0 if item.caller_scope == CallerScope.BUSINESS else 1,
            item.file_path,
            item.line_number,
            item.col_offset,
            item.target_fqn,
        )
    )
    return unique


def _build_query_targets(changed_symbol: ChangedSymbol) -> list[tuple[SymbolInfo, VersionSide, bool]]:
    """为变更符号构造扫描目标清单：(SymbolInfo, matched_via_side, include_import_statements)。"""
    targets: list[tuple[SymbolInfo, VersionSide, bool]] = []
    old_loc = changed_symbol.old_location
    new_loc = changed_symbol.new_location

    if changed_symbol.change_kind == SymbolChangeKind.DELETED and old_loc is not None:
        # 删除符号必须以旧侧定义查残留调用与悬空导入
        targets.append((_location_to_symbol_info(old_loc), VersionSide.OLD, True))
        return targets

    if changed_symbol.change_kind == SymbolChangeKind.ADDED and new_loc is not None:
        targets.append(
            (_location_to_symbol_info(new_loc), VersionSide.NEW, new_loc.kind == "module")
        )
        return targets

    if new_loc is not None:
        include_imports = new_loc.kind == "module"
        targets.append((_location_to_symbol_info(new_loc), VersionSide.NEW, include_imports))

    # 文件重命名或 FQN 变化时，额外以旧侧 FQN 查是否残留指向旧模块路径的悬空导入/调用
    if old_loc is not None and (new_loc is None or old_loc.fqn != new_loc.fqn):
        targets.append((_location_to_symbol_info(old_loc), VersionSide.OLD, True))

    return targets


def fanout_symbol_impacts(
    symbol_map: SymbolDiffMap,
    *,
    symbol_index: SymbolIndex | None = None,
    include_attribute_access: bool = True,
    max_line_chars: int = DEFAULT_MAX_LINE_CHARS,
) -> ImpactFanoutReport:
    """对 SymbolDiffMap 中的全部变更符号执行业务/测试、直接/存疑分离引用扇出。"""
    snapshot = symbol_map.snapshot
    repo_root = snapshot.repo_path
    scanned_revision = snapshot.new_revision

    file_jobs, source_roots = _list_python_files_at_revision(
        repo_root, scanned_revision, symbol_index
    )

    parsed_units: list[_ParsedFileUnit] = []
    known_modules: set[str] = set()
    scanned_business_files = 0
    scanned_test_files = 0
    skipped_files = 0

    for rel_path, caller_scope in file_jobs:
        source_text = load_file_at_revision(repo_root, scanned_revision, rel_path.as_posix())
        if source_text is None:
            skipped_files += 1
            continue
        try:
            tree = ast.parse(source_text, filename=rel_path.as_posix())
        except SyntaxError:
            skipped_files += 1
            continue

        source_module, is_package = _resolve_module_identity(rel_path, source_roots)
        if source_module:
            known_modules.add(source_module)
        parsed_units.append(
            _ParsedFileUnit(
                rel_path=rel_path,
                file_posix=rel_path.as_posix(),
                caller_scope=caller_scope,
                source_module=source_module,
                is_package=is_package,
                source_lines=source_text.splitlines(),
                tree=tree,
            )
        )
        if caller_scope == CallerScope.TEST:
            scanned_test_files += 1
        else:
            scanned_business_files += 1

    # 将已删除/重命名符号的旧模块名也并入 known_modules，确保 import old_mod; old_mod.fn() 可被精确识别
    for item in symbol_map.changed_symbols:
        if item.old_location is not None and item.old_location.module_name:
            known_modules.add(item.old_location.module_name)
        if item.new_location is not None and item.new_location.module_name:
            known_modules.add(item.new_location.module_name)

    # 构建静态包重导出映射，确保经 __init__.py 重导出的符号调用点不会被漏检
    trees_by_module = {
        unit.source_module: (unit.tree, unit.is_package)
        for unit in parsed_units
        if unit.source_module and unit.caller_scope == CallerScope.BUSINESS
    }
    reexport_map = build_reexport_map(trees_by_module, known_modules)

    entries: list[SymbolFanoutEntry] = []
    for changed_symbol in symbol_map.changed_symbols:
        query_targets = _build_query_targets(changed_symbol)
        raw_hits: list[SymbolReferenceHit] = []
        for unit in parsed_units:
            for target_sym, via_side, include_imports in query_targets:
                raw_hits.extend(
                    _scan_unit_for_target(
                        unit,
                        target_symbol=target_sym,
                        matched_via_side=via_side,
                        scanned_revision=scanned_revision,
                        known_modules=known_modules,
                        include_attribute_access=include_attribute_access,
                        include_import_statements=include_imports,
                        max_line_chars=max_line_chars,
                        reexport_map=reexport_map,
                    )
                )

        deduped = _dedupe_and_sort_hits(raw_hits)
        b_direct: list[SymbolReferenceHit] = []
        b_suspect: list[SymbolReferenceHit] = []
        b_unres: list[SymbolReferenceHit] = []
        t_direct: list[SymbolReferenceHit] = []
        t_suspect: list[SymbolReferenceHit] = []
        t_unres: list[SymbolReferenceHit] = []

        for hit in deduped:
            if hit.caller_scope == CallerScope.BUSINESS:
                if hit.relation == ReferenceRelation.DIRECT:
                    b_direct.append(hit)
                elif hit.relation == ReferenceRelation.SUSPECT_ATTRIBUTE:
                    b_suspect.append(hit)
                else:
                    b_unres.append(hit)
            else:
                if hit.relation == ReferenceRelation.DIRECT:
                    t_direct.append(hit)
                elif hit.relation == ReferenceRelation.SUSPECT_ATTRIBUTE:
                    t_suspect.append(hit)
                else:
                    t_unres.append(hit)

        entries.append(
            SymbolFanoutEntry(
                changed_symbol=changed_symbol,
                business_direct=tuple(b_direct),
                business_suspect=tuple(b_suspect),
                business_unresolved=tuple(b_unres),
                test_direct=tuple(t_direct),
                test_suspect=tuple(t_suspect),
                test_unresolved=tuple(t_unres),
            )
        )

    warnings = list(symbol_map.warnings)
    if skipped_files > 0:
        warnings.append(f"引用扇出扫描中跳过 {skipped_files} 个读取或语法解析失败的 Python 文件。")

    return ImpactFanoutReport(
        symbol_map=symbol_map,
        scanned_revision=scanned_revision,
        entries=tuple(entries),
        scanned_business_files=scanned_business_files,
        scanned_test_files=scanned_test_files,
        skipped_files=skipped_files,
        warnings=tuple(warnings),
    )


def format_fanout_report(report: ImpactFanoutReport) -> str:
    """渲染业务引用与测试引用分离、直接引用与存疑引用分离的文本视图。"""
    lines = [
        f"引用扇出统计: 扫描业务文件 {report.scanned_business_files} 个 / 测试文件 {report.scanned_test_files} 个",
        f"  - 业务代码引用: 直接 {len(report.all_business_direct)} 处 | 同名属性存疑 {len(report.all_business_suspect)} 处",
        f"  - 测试代码引用: 直接 {len(report.all_test_direct)} 处 | 同名属性存疑 {len(report.all_test_suspect)} 处",
    ]
    for entry in report.entries:
        sym = entry.changed_symbol
        lines.append(
            f"  * [{sym.change_kind.value}] {sym.primary_fqn}: "
            f"业务(直接 {len(entry.business_direct)} / 存疑 {len(entry.business_suspect)} / 未解析 {len(entry.business_unresolved)}) | "
            f"测试(直接 {len(entry.test_direct)} / 存疑 {len(entry.test_suspect)} / 未解析 {len(entry.test_unresolved)})"
        )
    if report.candidate_test_files:
        lines.append(f"候选相关测试文件: {', '.join(report.candidate_test_files)}")
    return "\n".join(lines)
