"""W12 S3 分支控制流追查、上游守卫关联与防局部武断误报闸门单元测试。"""

from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from code_agent.analyzer.symbol_index import build_symbol_index
from code_agent.spec.branch_tracer import (
    format_branch_trace_for_prompt,
    is_branch_or_guard_rule,
    trace_branch_context,
)
from code_agent.spec.rule_auditor import AuditVerdict, audit_rule
from code_agent.spec.rule_matcher import (
    CandidateSource,
    CodeCandidate,
    RuleCandidateEntry,
)
from code_agent.spec.rule_parser import (
    RuleConfirmationStatus,
    RuleSourceLocation,
    SpecRule,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
VARIANTS_ROOT = REPO_ROOT / "eval" / "fixtures" / "spec_variants"
MINI_REPO = REPO_ROOT / "eval" / "fixtures" / "mini_repo"


class _FakeModel:
    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_FakeModel":
        return self

    def invoke(self, input: list[BaseMessage], **kwargs: Any) -> AIMessage:
        return self._responses.pop(0)


def _ai_tool(call_id: str, name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"id": call_id, "name": name, "args": args, "type": "tool_call"}],
        usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
    )


def _ai_text(text: str) -> AIMessage:
    return AIMessage(
        content=text,
        usage_metadata={"input_tokens": 120, "output_tokens": 50, "total_tokens": 170},
    )


def _make_entry(
    rule_id: str,
    *,
    title: str,
    requirement: str,
    target_scope: str,
    candidates: list[CodeCandidate],
) -> RuleCandidateEntry:
    rule = SpecRule(
        rule_id=rule_id,
        title=title,
        requirement=requirement,
        target_scope=target_scope,
        source_location=RuleSourceLocation(file_path="spec.md", start_line=1, end_line=1),
        status=RuleConfirmationStatus.CONFIRMED,
    )
    return RuleCandidateEntry(rule=rule, query_used=title, candidates=candidates)


def test_trace_upstream_guard_on_variant_d_execute_hook() -> None:
    """对照组 D：从 execute_hook 自动追查到上游 run_sync_job 第 26 行白名单守卫。"""
    variant_d = VARIANTS_ROOT / "variant_d_compliant"
    idx = build_symbol_index(variant_d)
    entry = _make_entry(
        "R-HOOK-GUARD",
        title="本地钩子白名单守卫",
        requirement="调用 execute_hook 前必须校验钩子在 ALLOWED_HOOKS 白名单内，否则抛 SyncError",
        target_scope="execute_hook 及上游调用入口",
        candidates=[
            CodeCandidate(
                candidate_id="C1",
                file_path="sync_worker/hooks.py",
                start_line=7,
                end_line=10,
                symbol_name="sync_worker.hooks.execute_hook",
                sources=[CandidateSource.SYMBOL_INDEX],
                score=0.9,
            )
        ],
    )

    assert is_branch_or_guard_rule(entry.rule) is True
    ctx = trace_branch_context(entry, project_root=variant_d, symbol_index=idx)

    assert len(ctx.target_functions) == 1
    assert ctx.target_functions[0].guards == ()
    assert len(ctx.upstream_callers) == 1

    caller = ctx.upstream_callers[0]
    assert caller.depth == 1
    assert caller.call_line_number == 30
    assert caller.caller_summary.symbol_fqn == "sync_worker.runner.run_sync_job"
    assert any(
        g.line_number == 26 and "ALLOWED_HOOKS" in g.condition_expr
        for g in caller.caller_summary.guards
    )

    prompt_text = format_branch_trace_for_prompt(ctx)
    assert "run_sync_job" in prompt_text
    assert "ALLOWED_HOOKS" in prompt_text


def test_trace_exception_hierarchy_on_variant_b_retry() -> None:
    """变体 B：fetch_with_retry 只写 except SyncError 时，静态追查应带出 AuthError(SyncError) 继承链。"""
    variant_b = VARIANTS_ROOT / "variant_b_branch"
    idx = build_symbol_index(variant_b)
    entry = _make_entry(
        "R-RETRY-AUTH",
        title="重试鉴权早退守卫",
        requirement="fetch_with_retry 遇到 AuthError 必须立即中止重试并抛出",
        target_scope="fetch_with_retry",
        candidates=[
            CodeCandidate(
                candidate_id="C1",
                file_path="sync_worker/client.py",
                start_line=35,
                end_line=49,
                symbol_name="sync_worker.client.fetch_with_retry",
                sources=[CandidateSource.SYMBOL_INDEX],
                score=0.9,
            )
        ],
    )

    ctx = trace_branch_context(entry, project_root=variant_b, symbol_index=idx)
    handlers = ctx.target_functions[0].exception_handlers
    assert len(handlers) == 1
    assert handlers[0].exception_type == "SyncError"
    assert handlers[0].immediate_reraise is False

    hint_map = {h.class_name: h.bases for h in ctx.exception_hints}
    assert hint_map.get("AuthError") == ("SyncError",)
    assert hint_map.get("TransientError") == ("SyncError",)


def test_trace_mini_repo_build_upstream_run_cli() -> None:
    """冻结外部工程 mini_repo：从 BuildEngine.build 向上追查到 run_cli 异常捕获分支。"""
    idx = build_symbol_index(MINI_REPO)
    entry = _make_entry(
        "R-ERR",
        title="build 异常分支告警",
        requirement="BuildEngine.build 捕获异常后须记录 warning（若上游 run_cli 已记录亦可）",
        target_scope="BuildEngine.build",
        candidates=[
            CodeCandidate(
                candidate_id="C1",
                file_path="minisite/engine.py",
                start_line=80,
                end_line=102,
                symbol_name="minisite.engine.BuildEngine.build",
                sources=[CandidateSource.SYMBOL_INDEX],
                score=0.9,
            )
        ],
    )
    ctx = trace_branch_context(entry, project_root=MINI_REPO, symbol_index=idx)
    caller_fqns = {c.caller_summary.symbol_fqn for c in ctx.upstream_callers}
    assert "minisite.cli.run_cli" in caller_fqns


def test_guard_blocks_local_only_violated_when_upstream_guard_unread() -> None:
    """硬防线：模型只读 hooks.py 未读上游 runner.py 就判 VIOLATED，程序闸门必须拦截降级。"""
    variant_d = VARIANTS_ROOT / "variant_d_compliant"
    idx = build_symbol_index(variant_d)
    entry = _make_entry(
        "R-HOOK-GUARD",
        title="本地钩子白名单守卫",
        requirement="调用 execute_hook 前必须校验钩子在 ALLOWED_HOOKS 白名单内（上游完成亦可）",
        target_scope="execute_hook",
        candidates=[
            CodeCandidate(
                candidate_id="C1",
                file_path="sync_worker/hooks.py",
                start_line=7,
                end_line=10,
                symbol_name="sync_worker.hooks.execute_hook",
                sources=[CandidateSource.SYMBOL_INDEX],
                score=0.9,
            )
        ],
    )

    # 场景 1：只读局部 hooks.py 就武断判 VIOLATED -> 必须被闸门降级拦截
    lazy_model = _FakeModel(
        [
            _ai_tool(
                "c1",
                "read_file_snippet",
                {"file_path": "sync_worker/hooks.py", "start_line": 1, "end_line": 10},
            ),
            _ai_text(
                "VERDICT: VIOLATED\n"
                "【判决结论】\n- execute_hook 内部未校验 ALLOWED_HOOKS，判定违规。\n"
                "【代码证据与事实】\n- [E1] [sync_worker/hooks.py:7-10] 直接调用 subprocess.run。"
            ),
        ]
    )
    res_blocked = audit_rule(entry, project_root=variant_d, model=lazy_model, symbol_index=idx)
    assert res_blocked.verdict == AuditVerdict.INSUFFICIENT_EVIDENCE
    assert res_blocked.raw_model_verdict == AuditVerdict.VIOLATED
    assert res_blocked.was_downgraded is True
    assert "run_sync_job" in res_blocked.downgrade_reason
    assert res_blocked.call_chain_evidence

    # 场景 2：读齐局部 hooks.py 与上游 runner.py 后判 COMPLIANT -> 正常放行
    thorough_model = _FakeModel(
        [
            _ai_tool(
                "c1",
                "read_file_snippet",
                {"file_path": "sync_worker/hooks.py", "start_line": 1, "end_line": 10},
            ),
            _ai_tool(
                "c2",
                "read_file_snippet",
                {"file_path": "sync_worker/runner.py", "start_line": 1, "end_line": 30},
            ),
            _ai_text(
                "VERDICT: COMPLIANT\n"
                "【判决结论】\n- 上游 run_sync_job 在调用 execute_hook 前已完成 ALLOWED_HOOKS 白名单守卫。\n"
                "【代码证据与事实】\n"
                "- [E1] [sync_worker/hooks.py:7-10] execute_hook 执行传入命令。\n"
                "- [E2] [sync_worker/runner.py:26-30] run_sync_job 先检查 payload.hook_name not in ALLOWED_HOOKS 再调用 execute_hook。"
            ),
        ]
    )
    res_ok = audit_rule(entry, project_root=variant_d, model=thorough_model, symbol_index=idx)
    assert res_ok.verdict == AuditVerdict.COMPLIANT
    assert res_ok.was_downgraded is False


def test_guard_does_not_block_real_local_violation_on_variant_b() -> None:
    """精确性校验：变体 B 局部重试吞掉 AuthError（上游无前置/异常守卫）时，允许直接判 VIOLATED。"""
    variant_b = VARIANTS_ROOT / "variant_b_branch"
    idx = build_symbol_index(variant_b)
    entry = _make_entry(
        "R-RETRY-AUTH",
        title="重试鉴权早退守卫",
        requirement="fetch_with_retry 遇到 AuthError 必须立即中止重试并抛出",
        target_scope="fetch_with_retry",
        candidates=[
            CodeCandidate(
                candidate_id="C1",
                file_path="sync_worker/client.py",
                start_line=35,
                end_line=49,
                symbol_name="sync_worker.client.fetch_with_retry",
                sources=[CandidateSource.SYMBOL_INDEX],
                score=0.9,
            )
        ],
    )
    model = _FakeModel(
        [
            _ai_tool(
                "c1",
                "read_file_snippet",
                {"file_path": "sync_worker/client.py", "start_line": 35, "end_line": 49},
            ),
            _ai_tool(
                "c2",
                "read_file_snippet",
                {"file_path": "sync_worker/exceptions.py", "start_line": 1, "end_line": 13},
            ),
            _ai_text(
                "VERDICT: VIOLATED\n"
                "【判决结论】\n- fetch_with_retry 使用宽泛 except SyncError 重试，且 AuthError 继承自 SyncError，导致鉴权失败被重试。\n"
                "【代码证据与事实】\n"
                "- [E1] [sync_worker/client.py:47-49] 仅捕获 SyncError 并在 attempts <= max_retries 时继续循环。\n"
                "- [E2] [sync_worker/exceptions.py:8-9] AuthError 继承自 SyncError。"
            ),
        ]
    )
    res = audit_rule(entry, project_root=variant_b, model=model, symbol_index=idx)
    assert res.verdict == AuditVerdict.VIOLATED
    assert res.was_downgraded is False
