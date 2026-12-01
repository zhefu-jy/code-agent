"""v0.2 指定规范核查助手端到端流程冒烟测试（固定模型响应 + 真实 spec_variants 工具链）。"""

from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

from code_agent.cli import handle_verify_spec
from code_agent.spec import AuditVerdict

REPO_ROOT = Path(__file__).resolve().parents[2]
VARIANTS_ROOT = REPO_ROOT / "eval" / "fixtures" / "spec_variants"
SPEC_FILE = VARIANTS_ROOT / "spec.md"
VARIANT_D = VARIANTS_ROOT / "variant_d_compliant"
VARIANT_C = VARIANTS_ROOT / "variant_c_forbidden"


class _FakeStructuredRunnable:
    def __init__(self, schema: type[BaseModel], drafts: list[dict[str, Any]]) -> None:
        self._schema = schema
        self._drafts = drafts

    def invoke(self, input: list[BaseMessage], **kwargs: Any) -> BaseModel:
        return self._schema.model_validate({"rules": self._drafts})


class _FakeParseModel:
    def __init__(self, drafts: list[dict[str, Any]]) -> None:
        self._drafts = drafts

    def with_structured_output(
        self, schema: type[BaseModel], **kwargs: Any
    ) -> _FakeStructuredRunnable:
        return _FakeStructuredRunnable(schema, self._drafts)


class _FakeAuditModel:
    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_FakeAuditModel":
        return self

    def invoke(self, input: list[BaseMessage], **kwargs: Any) -> AIMessage:
        if not self._responses:
            raise AssertionError("_FakeAuditModel 响应队列已耗尽")
        return self._responses.pop(0)


def _ai_tool(call_id: str, name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"id": call_id, "name": name, "args": args, "type": "tool_call"}],
        usage_metadata={"input_tokens": 110, "output_tokens": 25, "total_tokens": 135},
    )


def _ai_text(text: str) -> AIMessage:
    return AIMessage(
        content=text,
        usage_metadata={"input_tokens": 140, "output_tokens": 60, "total_tokens": 200},
    )


def test_smoke_v02_hitl_confirmation_and_four_verdicts_pipeline(tmp_path: Path) -> None:
    """端到端冒烟 ①：S1 人工确认/跳过 -> S2 候选定位 -> S3 四态全覆盖与证据绑定 -> 报告落盘。"""
    parse_model = _FakeParseModel(
        [
            {
                "title": "默认超时上限",
                "requirement": "DEFAULT_TIMEOUT_SECONDS 不得超过 10 秒",
                "target_scope": "sync_worker.client",
                "conditions": ["上限 10 秒"],
                "chunk_index": 1,
            },
            {
                "title": "禁止使用 os.system",
                "requirement": "工程源码中严禁直接使用 os.system，必须使用 subprocess.run 替代",
                "target_scope": "全仓源码",
                "conditions": [],
                "chunk_index": 3,
            },
            {
                "title": "部署配置缺失边界",
                "requirement": "若仓库提供 prod.json 则超时上限不得超过 5 秒",
                "target_scope": "prod.json",
                "conditions": ["缺失文件时判证据不足"],
                "chunk_index": 1,
            },
            {
                "title": "外部队列背压约束",
                "requirement": "Kafka 消费者必须启用手动提交偏移量",
                "target_scope": "Kafka 消费模块",
                "conditions": [],
                "chunk_index": 0,
            },
            {
                "title": "背景描述草稿（应被人工跳过）",
                "requirement": "SyncWorker 是轻量级本地任务同步执行器",
                "target_scope": "项目概述",
                "conditions": [],
                "chunk_index": 0,
            },
        ]
    )

    audit_model = _FakeAuditModel(
        [
            # R1 -> COMPLIANT
            _ai_tool(
                "r1_c1",
                "read_file_snippet",
                {"file_path": "sync_worker/client.py", "start_line": 1, "end_line": 32},
            ),
            _ai_text(
                "VERDICT: COMPLIANT\n"
                "【判决结论】\n- DEFAULT_TIMEOUT_SECONDS 为 10，满足 <= 10 秒上限。\n"
                "【代码证据与事实】\n- [E1] [sync_worker/client.py:8-8] 定义 DEFAULT_TIMEOUT_SECONDS: int = 10。"
            ),
            # R2 -> VIOLATED（在 variant_c_forbidden 上核实 os.system）
            _ai_tool(
                "r2_c1",
                "read_file_snippet",
                {"file_path": "sync_worker/hooks.py", "start_line": 1, "end_line": 9},
            ),
            _ai_text(
                "VERDICT: VIOLATED\n"
                "【判决结论】\n- execute_hook 直接调用了被禁用的 os.system。\n"
                "【代码证据与事实】\n- [E1] [sync_worker/hooks.py:3-9] 导入 os 并执行 os.system。"
            ),
            # R3 -> INSUFFICIENT_EVIDENCE
            _ai_tool("r3_c1", "search_text", {"pattern": "prod.json"}),
            _ai_text(
                "VERDICT: INSUFFICIENT_EVIDENCE\n"
                "【判决结论】\n- 仓库中未找到 prod.json 配置文件，无法核验。\n"
                "【代码证据与事实】\n- 未采集到直接源码正文证据。"
            ),
            # R4 -> NOT_APPLICABLE
            _ai_tool("r4_c1", "search_text", {"pattern": "kafka"}),
            _ai_text(
                "VERDICT: NOT_APPLICABLE\n"
                "【判决结论】\n- 工程不含任何 Kafka 消费组件，本条款不适用。\n"
                "【代码证据与事实】\n- 未采集到直接源码正文证据。"
            ),
        ]
    )

    # S1: R1~R4 回车确认，R5 输入 s 跳过，再 n 不补录；S2: all 放行全部候选
    scripted = iter(["", "", "", "", "s", "", "n", "all"])
    out_md = tmp_path / "v02_smoke_four_verdicts.md"
    logs: list[str] = []

    report = handle_verify_spec(
        f'"{SPEC_FILE}" --repo "{VARIANT_C}" --out "{out_md}"',
        repo_root=REPO_ROOT,
        retriever_type="bm25",
        parse_model=parse_model,
        audit_model=audit_model,
        input_fn=lambda _p: next(scripted),
        print_fn=logs.append,
    )

    assert report is not None
    summary = report.summary()
    assert summary.total_rules == 4
    assert summary.compliant_count == 1
    assert summary.violated_count == 1
    assert summary.insufficient_evidence_count == 1
    assert summary.not_applicable_count == 1
    assert summary.downgraded_count == 0

    verdicts = {r.rule.rule_id: r.verdict for r in report.results}
    assert verdicts == {
        "R1": AuditVerdict.COMPLIANT,
        "R2": AuditVerdict.VIOLATED,
        "R3": AuditVerdict.INSUFFICIENT_EVIDENCE,
        "R4": AuditVerdict.NOT_APPLICABLE,
    }
    assert "status=FINDINGS_DETECTED" in report.results[1].ast_precheck_summary
    assert out_md.is_file()
    md_text = out_md.read_text(encoding="utf-8")
    assert "## 四态审计矩阵对比表" in md_text
    assert "AST 确定性预检" in md_text


def test_smoke_v02_upstream_guard_blocks_local_only_false_positive(tmp_path: Path) -> None:
    """端到端冒烟 ②：对照组 D 上模型仅读 hooks.py 未读上游 runner.py 就判 VIOLATED 时被程序拦截降级。"""
    parse_model = _FakeParseModel(
        [
            {
                "title": "本地钩子白名单守卫",
                "requirement": "调用 execute_hook 前必须校验钩子在 ALLOWED_HOOKS 白名单内（上游完成亦可）",
                "target_scope": "execute_hook",
                "conditions": ["若直接上游 run_sync_job 已完成校验视为合规"],
                "chunk_index": 4,
            }
        ]
    )
    audit_model = _FakeAuditModel(
        [
            _ai_tool(
                "c1",
                "read_file_snippet",
                {"file_path": "sync_worker/hooks.py", "start_line": 1, "end_line": 10},
            ),
            _ai_text(
                "VERDICT: VIOLATED\n"
                "【判决结论】\n- execute_hook 内部未做白名单校验，武断判违规。\n"
                "【代码证据与事实】\n- [E1] [sync_worker/hooks.py:7-10] 未发现 ALLOWED_HOOKS 检查。"
            ),
        ]
    )

    out_md = tmp_path / "v02_smoke_guard_block.md"
    logs: list[str] = []
    report = handle_verify_spec(
        f'"{SPEC_FILE}" --repo "{VARIANT_D}" --out "{out_md}" --yes',
        repo_root=REPO_ROOT,
        retriever_type="bm25",
        parse_model=parse_model,
        audit_model=audit_model,
        print_fn=logs.append,
    )

    assert report is not None
    assert len(report.results) == 1
    res = report.results[0]
    assert res.raw_model_verdict == AuditVerdict.VIOLATED
    assert res.verdict == AuditVerdict.INSUFFICIENT_EVIDENCE
    assert res.was_downgraded is True
    assert "run_sync_job" in res.downgrade_reason
    assert res.call_chain_evidence

    md_text = out_md.read_text(encoding="utf-8")
    assert "程序防幻觉降级" in md_text
    assert "分支与上游调用链静态上下文" in md_text