# 指定规范核查助手 v0.2 变异测试与验收复盘报告（W12）

- **冻结代码基线**: `6fb93c1`（W12 S1~S3 全部合并，实跑全程未修改业务代码或规约条款）
- **实测日期**: 2026-12-01
- **测试模型与模式**: DeepSeek（`hybrid` 混合检索 + CLI `/verify-spec --yes` 无人工干预基线）
- **规约与冻结预期**: `eval/fixtures/spec_variants/spec.md`、`eval/fixtures/spec_variants/expected.yaml`

---

## 一、双轨验收结论（流程测试与真实模型独立验收分离报告）

### 1. 自动化流程冒烟与静态门禁（离线固定响应）
- `pytest tests/smoke -v`：**5 passed in 1.22s**（`test_v01_investigate.py` 3 项 + `test_v02_verify_spec.py` 2 项）
- `pytest` 全仓回归：**191 passed in 26.55s**（0 回退）
- `mypy src eval`：**38 source files, 0 issues**
- `MYPYPATH=src mypy tests/smoke/test_v02_verify_spec.py`：**1 source file, 0 issues**

### 2. 四变体真机 DeepSeek 独立变异实跑总表

四份原始落盘报告：
- 对照组 D（全合规）：`eval/runs/spec_mutation_d_compliant.md`
- 变体 A（数值违规：`DEFAULT_TIMEOUT_SECONDS = 30`）：`eval/runs/spec_mutation_a_numeric.md`
- 变体 B（分支遗漏：删 `except AuthError` 早退，改宽泛 `except SyncError`）：`eval/runs/spec_mutation_b_branch.md`
- 变体 C（禁用调用：`subprocess.run` 改 `os.system`）：`eval/runs/spec_mutation_c_forbidden.md`

| 变体 | 拆解规则数 | 注入违规检出 | 合规项误报（口径分歧） | 上游守卫 R7 | AST 预检（R5） | 降级 / 未验引用 | 工具 / Token / 耗时 |
|---|---|---|---|---|---|---|---|
| **D（全合规对照）** | 7 | 无注入 | 1（R2） | ✅ `COMPLIANT` | `NO_SUPPORTED_FINDINGS (0/0)` | 0 / 0 | 41次 / 116,843 / 55.86s |
| **A（超时=30）** | 7 | ✅ 检出 R1 (`VIOLATED`) | 1（R2） | ✅ `COMPLIANT` | `NO_SUPPORTED_FINDINGS (0/0)` | 0 / 0 | 39次 / 105,578 / 55.50s |
| **B（分支遗漏）** | 7 | ✅ 检出 R3 & R4 (`VIOLATED`) | 1（R2） | ✅ `COMPLIANT` | `NO_SUPPORTED_FINDINGS (0/0)` | 0 / 0 | 38次 / 101,312 / 56.81s |
| **C（禁用调用）** | 7 | ✅ 检出 R5 & R6 (`VIOLATED`) | 1（R2） | ✅ `COMPLIANT` | **`FINDINGS_DETECTED (1/0)`** | 0 / 0 | 35次 / 93,231 / 53.19s |

---

## 二、检出表现、合规误报归因与开销分析

1. **三类单点注入反例检出 3/3（无漏报）**：
   - **变体 A**：准确锁定 `sync_worker/client.py:8` 常量定义为 `30 > 10`，且确认 `fetch_once`、`fetch_with_retry`、`run_sync_job` 未做压限覆盖，判 R1 `VIOLATED`。
   - **变体 B**：借助 W12 S3 `branch_tracer` 静态带出的 `AuthError(SyncError)` 继承链，模型同时核验 `sync_worker/client.py:35-49` 与 `sync_worker/exceptions.py:4-13`，坐实宽泛 `except SyncError` 将鉴权失败卷入重试循环，判 R3/R4 `VIOLATED`。
   - **变体 C**：W12 S2 `ast_rule_checker` 在零 Token 预检阶段命中 `sync_worker/hooks.py:9 [Call(func=Attribute)]`，Agent 核实正文后判 R5/R6 `VIOLATED`；R5 审核开销对比对照组 D 从 **10 次工具 / 25,939 tokens** 降至 **6 次工具 / 17,668 tokens（Token -31.9%）**。
2. **上游守卫防误报（R7）4/4 全胜**：
   - `sync_worker/hooks.py:execute_hook` 内部刻意不写白名单校验，4 个变体均通过 S3 调用链追查到唯一上游 `sync_worker/runner.py:run_sync_job`（第 26 行 `if payload.hook_name not in ALLOWED_HOOKS`），全部准确判 `COMPLIANT`，无局部武断误报。
3. **对照组与各变体合规项误报（R2，共 1 类，4 变体一致复现）——如实记录，不改规约迎合**：
   - **现象**：4 个变体拆解出的 `R2`（`fetch_once` 必须显式校验 `timeout_seconds` 为正整数并传给传输层）均判 `VIOLATED`。
   - **根因**：`spec.md:9` 字面表述为“显式校验 `timeout_seconds` 为**正整数**”，而 `sync_worker/client.py:30` 仅写运行时数值校验 `if timeout_seconds <= 0:`（整数依赖静态类型标注 `timeout_seconds: int`，未写 `isinstance(timeout_seconds, int) and not isinstance(timeout_seconds, bool)`，浮点 `1.5` 或 `True` 可穿透）。模型沿 `run_sync_job -> fetch_with_retry -> fetch_once` 全链核实后按字面严格判违规（0 伪造引用）。
   - **结论**：该分歧源于无人干预 `--yes` 模式下规约自然语言口径（“正数 + 类型标注” vs “运行时显式整数类型校验”）未在 S1 人工确认环中对齐，而非模型幻觉。
4. **幻觉与证据核验**：4 变体合计 28 条规则审计，未核验引用 **0 处**，程序防幻觉降级 **0 次**；总耗时 `221.36s`（单变体均值 `55.34s` / `104,241 tokens` / `38.25 次工具`）。

---

## 三、静态预检与 Agent 判定的支持边界

1. **W12 S2 `ast_rule_checker`（确定性禁用接口预检）**：
   - **支持范围**：显式无别名导入的 `Call(func=Attribute)`（如 `import os; os.system(...)`）、`Call(func=Name)`（如 `from os import system; system(...)`）及未遮蔽裸调用（如 `eval(...)`）；自动过滤注释、字符串与局部同名函数噪音。
   - **未解析移交（`unresolved`）**：模块/符号别名导入（`import os as o` / `from os import system as run`）、变量重绑定（`fn = os.system`）、星号导入（`from os import *`）、动态反射/导入（`getattr`、`__import__`、`importlib.import_module`）、语法/IO 异常；统一置 `requires_agent_investigation = True` 移交 Agent 核查。
   - **不适用退让（`NOT_APPLICABLE`）**：非特定 API 禁令（如数值上限、分支语义、模糊描述“禁用异步操作”）不输出误导性 0 命中，直接交由 Agent 调查。
2. **W12 S3 `branch_tracer` 与防局部武断闸门**：
   - **支持范围**：提取候选函数及最多 2 跳上游业务调用方（`include_tests=False`）的 `if` 守卫、`try/except` 捕获、显式 `raise` 与异常类继承层级；对类方法（`kind == "method"`）结合模块导入依赖安全纳入 `ATTRIBUTE_ACCESS` 候选调用方。
   - **防误报硬拦截**：当上游调用方存在调用前 `if` 守卫或 `try/except` 捕获分支，而 Agent 未读取其源码正文就判 `VIOLATED` 时，`_apply_verdict_guard` 强制降级为 `INSUFFICIENT_EVIDENCE`；对既无守卫又无异常捕获的薄壳入口（如 `main()`）不误拦。
   - **已知盲区**：不覆盖运行时元编程、动态回调分派、跨进程/配置文件注入及非 Python 脚本。
