"""三阶段变更影响分层调查与报告生成模块（W13 W）。

严格区分三个阶段输出，禁止将“引用事实”直接等同于“存在破坏”：
- 阶段 ①：引用了变更符号的位置（事实清单，严格分离业务引用与测试引用、直接引用与同名属性存疑引用）；
- 阶段 ②：候选受影响位置（可能受逻辑或签名变化波及的位置，尚未定性破坏）；
- 阶段 ③：经调查确认存在破坏的位置（仅收录具确凿静态破坏证据或经核实确认的破坏项）。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from code_agent.analyzer.symbol_index import SymbolIndex
from code_agent.vcs.diff_parser import (
    DiffScope,
    REF_INDEX,
    REF_WORKTREE,
    parse_git_diff,
)
from code_agent.vcs.impact_fanout import (
    CallerScope,
    ImpactFanoutReport,
    ReferenceRelation,
    SymbolReferenceHit,
    fanout_symbol_impacts,
)
from code_agent.vcs.symbol_mapper import (
    ChangedSymbol,
    SymbolChangeKind,
    VersionSide,
    map_diff_to_symbols,
)


class ImpactStage(str, Enum):
    """变更影响分析的三阶段分层枚举。"""

    REFERENCED_FACT = "stage_1_referenced_fact"
    CANDIDATE_IMPACT = "stage_2_candidate_impact"
    CONFIRMED_BREAKING = "stage_3_confirmed_breaking"


class RiskPriority(str, Enum):
    """候选影响或确认破坏的优先级。"""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True)
class CandidateImpactItem:
    """阶段 ②：候选受影响位置（可能受波及，需进一步契约比对、人工审查或测试核实）。"""

    changed_symbol: ChangedSymbol
    reference: SymbolReferenceHit
    priority: RiskPriority
    reason: str
    verification_hint: str


@dataclass(frozen=True)
class ConfirmedBreakingItem:
    """阶段 ③：经确定性静态核实（或调查确认）存在确凿破坏的位置。"""

    changed_symbol: ChangedSymbol
    reference: SymbolReferenceHit
    breaking_type: str
    evidence: str


@dataclass(frozen=True)
class DiffImpactReport:
    """三阶段严格分层的 Diff 影响审查完整报告。"""

    fanout: ImpactFanoutReport
    # 阶段 ①：引用事实清单（业务 vs 测试分离）
    stage1_business_references: tuple[SymbolReferenceHit, ...] = ()
    stage1_test_references: tuple[SymbolReferenceHit, ...] = ()
    # 阶段 ②：候选受影响位置
    stage2_candidates: tuple[CandidateImpactItem, ...] = ()
    # 阶段 ③：确认存在破坏的位置
    stage3_confirmed_breakings: tuple[ConfirmedBreakingItem, ...] = ()
    # 未确认/边界说明（为 W14 免责边界预留结构化槽位）
    unconfirmed_notes: tuple[str, ...] = ()

    @property
    def has_confirmed_breakings(self) -> bool:
        return len(self.stage3_confirmed_breakings) > 0


def _classify_reference_impact(
    changed_symbol: ChangedSymbol,
    hit: SymbolReferenceHit,
) -> tuple[CandidateImpactItem | None, ConfirmedBreakingItem | None]:
    """根据变更类型与引用确定性，将单条引用精确归入阶段 ②（候选）或阶段 ③（确凿破坏）。"""
    # 1. 已删除符号的直接残留引用 -> 阶段 ③ 确凿破坏（运行或导入时必抛 NameError / ImportError）
    if (
        changed_symbol.change_kind == SymbolChangeKind.DELETED
        and hit.relation == ReferenceRelation.DIRECT
    ):
        old_cite = (
            changed_symbol.old_location.format_citation()
            if changed_symbol.old_location is not None
            else "(unknown-old)"
        )
        return None, ConfirmedBreakingItem(
            changed_symbol=changed_symbol,
            reference=hit,
            breaking_type="deleted_symbol_dangling_reference",
            evidence=(
                f"符号 {changed_symbol.primary_fqn} 已从旧版本 {old_cite} 删除，"
                f"但新版本 {hit.format_citation()} 仍存在直接引用/导入（{hit.detail}）。"
            ),
        )

    # 2. 文件重命名后仍指向旧模块路径的直接残留引用 -> 阶段 ③ 确凿破坏（ModuleNotFoundError / ImportError）
    if (
        changed_symbol.file_renamed
        and hit.matched_via_side == VersionSide.OLD
        and hit.relation == ReferenceRelation.DIRECT
        and changed_symbol.old_location is not None
        and changed_symbol.new_location is not None
        and changed_symbol.old_location.module_name != changed_symbol.new_location.module_name
    ):
        return None, ConfirmedBreakingItem(
            changed_symbol=changed_symbol,
            reference=hit,
            breaking_type="renamed_module_dangling_reference",
            evidence=(
                f"模块已由 {changed_symbol.old_location.module_name} "
                f"{changed_symbol.old_location.format_citation()} 重命名为 "
                f"{changed_symbol.new_location.module_name} "
                f"{changed_symbol.new_location.format_citation()}，"
                f"但 {hit.format_citation()} 仍直接引用旧路径。"
            ),
        )

    # 3. 其余情况一律不得越级进入阶段 ③，按证据强度归入阶段 ② 候选受影响位置
    if changed_symbol.change_kind == SymbolChangeKind.DELETED:
        return (
            CandidateImpactItem(
                changed_symbol=changed_symbol,
                reference=hit,
                priority=RiskPriority.HIGH,
                reason=f"已删除符号的{hit.relation.value}线索（需确认接收对象或动态引用是否指向被删目标）。",
                verification_hint="打开引用处上下文确认接收对象类型或动态属性名是否对应已删符号。",
            ),
            None,
        )

    if changed_symbol.signature_changed:
        priority = (
            RiskPriority.HIGH
            if hit.relation == ReferenceRelation.DIRECT
            else RiskPriority.MEDIUM
        )
        old_sig = changed_symbol.old_location.signature if changed_symbol.old_location else None
        new_sig = changed_symbol.new_location.signature if changed_symbol.new_location else None
        return (
            CandidateImpactItem(
                changed_symbol=changed_symbol,
                reference=hit,
                priority=priority,
                reason=f"目标符号签名变化（{old_sig} -> {new_sig}），调用参数或返回值可能不兼容。",
                verification_hint="核对调用点实参位置/关键字与预期返回值是否匹配新签名。",
            ),
            None,
        )

    if changed_symbol.change_kind in (SymbolChangeKind.MODIFIED, SymbolChangeKind.RENAMED):
        priority = (
            RiskPriority.MEDIUM
            if hit.relation == ReferenceRelation.DIRECT
            else RiskPriority.LOW
        )
        return (
            CandidateImpactItem(
                changed_symbol=changed_symbol,
                reference=hit,
                priority=priority,
                reason=(
                    f"目标符号发生 {changed_symbol.change_kind.value} 变更（{hit.relation.value}），"
                    "可能产生逻辑行为或返回值语义波及。"
                ),
                verification_hint="结合变更 diff 与相关测试验证该调用路径行为是否符合预期。",
            ),
            None,
        )

    return None, None


def investigate_diff_impact(
    fanout: ImpactFanoutReport,
) -> DiffImpactReport:
    """基于 S3 引用扇出结果执行严格三阶段分层归类，生成 DiffImpactReport。"""
    stage1_business: list[SymbolReferenceHit] = []
    stage1_test: list[SymbolReferenceHit] = []
    stage2_candidates: list[CandidateImpactItem] = []
    stage3_breakings: list[ConfirmedBreakingItem] = []

    for entry in fanout.entries:
        stage1_business.extend(entry.all_business_refs)
        stage1_test.extend(entry.all_test_refs)

        for hit in entry.all_business_refs + entry.all_test_refs:
            candidate, breaking = _classify_reference_impact(entry.changed_symbol, hit)
            if breaking is not None:
                stage3_breakings.append(breaking)
            elif candidate is not None:
                stage2_candidates.append(candidate)

    priority_rank = {
        RiskPriority.HIGH: 0,
        RiskPriority.MEDIUM: 1,
        RiskPriority.LOW: 2,
    }
    stage2_candidates.sort(
        key=lambda item: (
            priority_rank[item.priority],
            0 if item.reference.caller_scope == CallerScope.BUSINESS else 1,
            item.reference.file_path,
            item.reference.line_number,
            item.changed_symbol.primary_fqn,
        )
    )
    stage3_breakings.sort(
        key=lambda item: (
            0 if item.reference.caller_scope == CallerScope.BUSINESS else 1,
            item.reference.file_path,
            item.reference.line_number,
            item.changed_symbol.primary_fqn,
        )
    )

    unconfirmed_notes: list[str] = []
    snapshot = fanout.symbol_map.snapshot
    if snapshot.untracked_files:
        unconfirmed_notes.append(
            f"工作区存在 {len(snapshot.untracked_files)} 个未跟踪文件（未纳入 Git Diff 变更对比）: "
            + ", ".join(snapshot.untracked_files[:5])
            + (" ..." if len(snapshot.untracked_files) > 5 else "")
        )
    suspect_count = len(fanout.all_business_suspect) + len(fanout.all_test_suspect)
    if suspect_count > 0:
        unconfirmed_notes.append(
            f"存在 {suspect_count} 处同名属性存疑引用（ATTRIBUTE_ACCESS），静态无法确定接收对象类型，需人工或运行时确认。"
        )
    if fanout.symbol_map.unresolved:
        unconfirmed_notes.append(
            f"双侧 AST 解析记录 {len(fanout.symbol_map.unresolved)} 条 unresolved 边界项（如动态导出/语法错误/条件定义）。"
        )
    if not stage3_breakings:
        unconfirmed_notes.append(
            "在当前静态确定性检查范围内未发现确凿破坏；参数契约细粒度比对与动态运行时行为尚未确认。"
        )

    return DiffImpactReport(
        fanout=fanout,
        stage1_business_references=tuple(stage1_business),
        stage1_test_references=tuple(stage1_test),
        stage2_candidates=tuple(stage2_candidates),
        stage3_confirmed_breakings=tuple(stage3_breakings),
        unconfirmed_notes=tuple(unconfirmed_notes),
    )


def analyze_git_diff_impact(
    repo_path: Path | str,
    *,
    scope: DiffScope | None = None,
    revision_range: str | None = None,
    old_ref: str | None = None,
    new_ref: str | None = None,
    symbol_index: SymbolIndex | None = None,
    include_attribute_access: bool = True,
) -> DiffImpactReport:
    """一站式串联 S1(Diff) -> S2(双侧符号映射) -> S3(分离扇出) -> W(三阶段分层调查)。"""
    snapshot = parse_git_diff(
        repo_path,
        scope=scope,
        revision_range=revision_range,
        old_ref=old_ref,
        new_ref=new_ref,
    )
    symbol_map = map_diff_to_symbols(snapshot)
    fanout = fanout_symbol_impacts(
        symbol_map,
        symbol_index=symbol_index,
        include_attribute_access=include_attribute_access,
    )
    return investigate_diff_impact(fanout)


def _short_rev(rev: str) -> str:
    if rev in {REF_WORKTREE, REF_INDEX}:
        return rev
    return rev[:8]


def format_diff_impact_report(report: DiffImpactReport) -> str:
    """将 DiffImpactReport 渲染为带符号变更树与三阶段分层的可读 Markdown 报告。"""
    fanout = report.fanout
    sym_map = fanout.symbol_map
    snap = sym_map.snapshot

    lines: list[str] = [
        "# Git Diff 变更影响审查报告",
        "",
        "## 0. 比对范围与符号变更树",
        f"- **仓库路径**: `{snap.repo_path.as_posix()}`",
        (
            f"- **比对范围**: `{snap.scope.value}` | "
            f"`old={snap.old_ref} ({_short_rev(snap.old_revision)})` -> "
            f"`new={snap.new_ref} ({_short_rev(snap.new_revision)})`"
        ),
        (
            f"- **变更概况**: 文件 {len(snap.files)} 个（Python {len(snap.python_files)} 个，"
            f"+{snap.total_added_lines} / -{snap.total_deleted_lines}）| "
            f"变更符号 {len(sym_map.changed_symbols)} 个"
            f"（新增 {len(sym_map.added_symbols)} / 修改 {len(sym_map.modified_symbols)} / "
            f"删除 {len(sym_map.deleted_symbols)} / 重命名 {len(sym_map.renamed_symbols)}）"
        ),
        (
            f"- **扇出扫描范围**: 业务文件 {fanout.scanned_business_files} 个 / "
            f"测试文件 {fanout.scanned_test_files} 个"
        ),
    ]

    if snap.untracked_files:
        lines.append(
            f"- **未跟踪文件 ({len(snap.untracked_files)})**: "
            + ", ".join(f"`{p}`" for p in snap.untracked_files)
        )

    lines.append("")
    if not sym_map.changed_symbols:
        lines.append("（本次 Diff 未检测到 Python 符号变更。）")
    else:
        for file_res in sym_map.file_results:
            if not file_res.changed_symbols:
                continue
            fd = file_res.file_diff
            path_label = (
                f"{fd.old_path} -> {fd.new_path}"
                if fd.old_path and fd.new_path and fd.old_path != fd.new_path
                else fd.display_path
            )
            lines.append(f"- **`[{fd.change_type.value}] {path_label}`**")
            for sym in file_res.changed_symbols:
                tags = [sym.change_kind.value, sym.symbol_kind]
                if sym.signature_changed:
                    tags.append("sig_changed")
                loc_parts = []
                if sym.old_location is not None:
                    loc_parts.append(f"old={sym.old_location.format_citation()}")
                if sym.new_location is not None:
                    loc_parts.append(f"new={sym.new_location.format_citation()}")
                lines.append(
                    f"  - `[{'/'.join(tags)}]` `{sym.primary_fqn}` ({' -> '.join(loc_parts)})"
                )

    # 阶段 ①：引用事实清单（严格分离业务 vs 测试、直接 vs 存疑）
    lines.extend(["", "## 阶段 ①：引用了变更符号的位置（事实清单）", ""])
    lines.append(
        f"### 1.1 业务代码引用（共 {len(report.stage1_business_references)} 处："
        f"直接 {len(fanout.all_business_direct)} / "
        f"同名属性存疑 {len(fanout.all_business_suspect)}）"
    )
    if not report.stage1_business_references:
        lines.append("- （无业务代码引用命中）")
    else:
        for hit in report.stage1_business_references:
            lines.append(
                f"- `[{hit.relation.value}]` {hit.format_citation()} -> `{hit.target_fqn}` "
                f"| `{hit.line_text.strip()}`"
            )

    lines.append("")
    lines.append(
        f"### 1.2 测试代码引用（共 {len(report.stage1_test_references)} 处："
        f"直接 {len(fanout.all_test_direct)} / "
        f"同名属性存疑 {len(fanout.all_test_suspect)}）"
    )
    if not report.stage1_test_references:
        lines.append("- （无测试代码引用命中）")
    else:
        for hit in report.stage1_test_references:
            lines.append(
                f"- `[{hit.relation.value}]` {hit.format_citation()} -> `{hit.target_fqn}` "
                f"| `{hit.line_text.strip()}`"
            )
    if fanout.candidate_test_files:
        lines.append(
            "- **候选相关测试文件**: " + ", ".join(f"`{p}`" for p in fanout.candidate_test_files)
        )

    # 阶段 ②：候选受影响位置
    lines.extend(["", f"## 阶段 ②：候选受影响位置（共 {len(report.stage2_candidates)} 处，尚未定性破坏）", ""])
    if not report.stage2_candidates:
        lines.append("- （无待复核的候选受影响位置）")
    else:
        for candidate in report.stage2_candidates:
            scope_tag = "业务" if candidate.reference.caller_scope == CallerScope.BUSINESS else "测试"
            lines.append(
                f"- `[{candidate.priority.value.upper()}][{scope_tag}]` "
                f"{candidate.reference.format_citation()} -> `{candidate.changed_symbol.primary_fqn}`: "
                f"{candidate.reason}（建议：{candidate.verification_hint}）"
            )

    # 阶段 ③：经调查确认存在破坏的位置
    lines.extend(
        ["", f"## 阶段 ③：经调查确认存在破坏的位置（共 {len(report.stage3_confirmed_breakings)} 处）", ""]
    )
    if not report.stage3_confirmed_breakings:
        lines.append("- （未发现具备确凿静态破坏证据的调用点）")
    else:
        for breaking in report.stage3_confirmed_breakings:
            scope_tag = "业务" if breaking.reference.caller_scope == CallerScope.BUSINESS else "测试"
            lines.append(
                f"- **[CONFIRMED][{scope_tag}][{breaking.breaking_type}]** "
                f"{breaking.reference.format_citation()} -> `{breaking.changed_symbol.primary_fqn}`: "
                f"{breaking.evidence}"
            )

    # 边界与未确认说明
    if report.unconfirmed_notes or fanout.warnings:
        lines.extend(["", "## 边界与未确认说明", ""])
        for note in report.unconfirmed_notes:
            lines.append(f"- {note}")
        for warn in fanout.warnings:
            lines.append(f"- [告警] {warn}")

    return "\n".join(lines)
