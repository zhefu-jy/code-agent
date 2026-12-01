# 规范一致性审计报告

- **目标工程**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/variant_d_compliant`
- **代码修订版本**: `6fb93c1d28f7f591bfd2e81766ffbda5c0d27033(dirty)`
- **四态汇总**: 共 7 条 | ✅ 符合 6 | ❌ 违规 1 | ⚠️ 证据不足 0 | ➖ 不适用 0 | 🛡️ 程序降级 0
- **成本基线**: 工具调用 41 次 | 总 Token 116,843 | 总耗时 55.86s

## 审计告警
- ⚠️ R5: 自动定位未找到候选代码，可人工补充或交由审计阶段按证据不足处理。

## 四态审计矩阵对比表

| 规则 | 标题 | 最终判决 | 模型原判 | S2候选(人工介入) | 引用核验(正文/坐标/未验) | 工具/Token/耗时 | 核心结论 |
|---|---|---|---|---|---|---|---|
| R1 | 默认请求超时常量上限 | ✅ COMPLIANT（符合） | COMPLIANT | 1 (无) | 6/2/0 | 4次 / 10,280 / 5.88s | - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在唯一定义处被赋值为 `10`（秒），… |
| R2 | fetch_once 超时参数校验与传递 | ❌ VIOLATED（违规） | VIOLATED | 4 (无) | 9/0/0 | 4次 / 13,344 / 7.28s | `fetch_once` 只校验了 `timeout_seconds <= 0`，未校验其是否为整数类型（如 `1.5… |
| R3 | 仅重试临时故障异常 | ✅ COMPLIANT（符合） | COMPLIANT | 4 (无) | 6/0/0 | 5次 / 13,899 / 7.62s | `fetch_with_retry` 的循环重试逻辑只对 `TransientError` 设置了重试分支：捕获 `A… |
| R4 | 鉴权失败立即中止重试并原样抛出 | ✅ COMPLIANT（符合） | COMPLIANT | 3 (无) | 8/0/0 | 5次 / 13,408 / 6.77s | - `fetch_with_retry` 在 `except AuthError:` 分支中直接执行裸 `raise`… |
| R5 | 禁用 os.system 执行系统命令 | ✅ COMPLIANT（符合） | COMPLIANT | 0 (无) | 16/6/0 | 10次 / 25,939 / 11.00s | - 全仓 6 个文件（5 个 Python 源文件 + 1 个 pyproject.toml）中，经全文检索未发现任何… |
| R6 | 本地命令执行必须使用 subprocess | ✅ COMPLIANT（符合） | COMPLIANT | 1 (无) | 6/0/0 | 5次 / 14,165 / 8.17s | - 全仓唯一的本地命令执行点 `execute_hook` 使用标准库 `subprocess.run` 实现，未使用… |
| R7 | 钩子白名单守卫 | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 13/0/0 | 8次 / 25,808 / 9.14s | - `execute_hook` 本身没有白名单守卫，但它唯一的调用点 `run_sync_job` 在调用前已完成同… |

## 逐条规则审计明细

### [R1] 默认请求超时常量上限 — ✅ COMPLIANT（符合）
- **规约要求**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的取值必须小于或等于 10 秒。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的定义处
- **判决结论**: - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在唯一定义处被赋值为 `10`（秒），等于规约上限 10 秒，按“不得超过、等于视为合规”的口径判定为合规。
- 全仓检索确认该常量仅有一处定义，无任何重新赋值或覆盖，且下游使用点均以默认参数形式引用该常量，未放大取值。

**代码证据与事实**:
- [E1] [sync_worker/client.py:8-8] 常量定义正文为 `DEFAULT_TIMEOUT_SECONDS: int = 10`，单位为秒（模块文档与参数名 `timeout_seconds` 一致），取值 10 ≤ 10，满足上限约束。
- [E2] [sync_worker/client.py:8-8] 符号索引确认 `sync_worker.client.DEFAULT_TIMEOUT_SECONDS` 为模块级常量，全仓仅此一处定义（total_matches=1）。
- [E1] [sync_worker/client.py:27-27] `fetch_once` 以 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS` 作为默认值，未修改常量取值。
- [E1] [sync_worker/client.py:39-39] `fetch_with_retry` 同样以该常量作为默认超时参数。
- [E8] [sync_worker/client.py:46-46] 重试路径将 `timeout_seconds` 原样透传给 `fetch_once`，未做放大或换算（无 ms/秒混用）。
- [E3] [sync_worker/client.py:8-8] 全仓字面量检索 `DEFAULT_TIMEOUT_SECONDS` 共 5 处命中，仅第 8 行为赋值，其余均为引用。
- [E6] [sync_worker/runner.py:5-5] 与 [E7] [sync_worker/runner.py:18-18] 上游 `runner` 仅导入并作为默认参数引用该常量，未重新赋值。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-9；read:sync_worker/client.py:1-40；symbol:DEFAULT_TIMEOUT_SECONDS -> 1 hits；search:DEFAULT_TIMEOUT_SECONDS -> 5 hits；read:sync_worker/client.py:40-51
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py` 全文（1-51 行，含常量定义、`fetch_once`、`fetch_with_retry` 实现）。
- 已检索：全仓字面量 `DEFAULT_TIMEOUT_SECONDS`（6 个文件被扫描，命中 `sync_worker/client.py`、`sync_worker/runner.py`）；符号索引精确查找该常量。
- 未核实项：未检查是否存在通过 `setattr`/环境变量/配置注入在运行时改写该常量的动态路径（全仓检索未出现相关赋值语句，风险极低）；未读取 `sync_worker/runner.py` 完整正文，但其仅作默认参数引用，不影响常量取值判定。
- 无明显缺口。
- **整改建议/说明**: - 当前实现符合规约，无需整改。建议后续若调整该常量，保持 ≤ 10 秒并同步更新注释说明单位口径（秒），避免引入毫秒单位混用。
- **账本证据索引**: E1(sync_worker/client.py:1-40 [snippet_body]), E2(sync_worker/client.py:8-8 [symbol_signature]), E3(sync_worker/client.py:8-8 [text_match]), E4(sync_worker/client.py:27-27 [text_match]), E5(sync_worker/client.py:39-39 [text_match]), E6(sync_worker/runner.py:5-5 [text_match]), E7(sync_worker/runner.py:18-18 [text_match]), E8(sync_worker/client.py:40-51 [snippet_body])
- **核验提示**: ⚠️ 引用 [sync_worker/runner.py:5-5] 仅命中 text_match（E6），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/runner.py:18-18] 仅命中 text_match（E7），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。

### [R2] fetch_once 超时参数校验与传递 — ❌ VIOLATED（违规）
- **规约要求**: fetch_once 必须显式校验 timeout_seconds 为正整数（非正整数应被拒绝），并将校验通过的 timeout_seconds 传递给传输层。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: fetch_once 函数实现
- **判决结论**: `fetch_once` 只校验了 `timeout_seconds <= 0`，未校验其是否为整数类型（如 `1.5`、`True`、`"10"` 等非整数或非数值输入不会被拒绝），不满足“必须为正整数（>0 且为整数类型）”的约束；不过校验通过后确实把 `timeout_seconds` 原样传给了传输层，这一点符合要求。因此整体判定为违反规约。

**代码证据与事实**:
- [E1] [sync_worker/client.py:24-32] `fetch_once(endpoint, transport, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS)` 的守卫仅为 `if timeout_seconds <= 0: raise ValueError("timeout_seconds must be positive")`，随后 `return transport(endpoint, timeout_seconds)`；即只做正数比较，未做 `isinstance(timeout_seconds, int)` 或等价整数类型校验（`1.5` 可通过 `<= 0` 检查；`True` 亦可通过；字符串会抛 TypeError 而非显式拒绝）。
- [E1] [sync_worker/client.py:21-21] `TransportFn = Callable[[str, int], SyncPayload]`，传输层签名要求第二个参数为 `int`，但实现未在调用前保证该类型约束。
- [E1] [sync_worker/client.py:32-32] 校验通过后 `transport(endpoint, timeout_seconds)` 直接使用传入值，未替换为 `DEFAULT_TIMEOUT_SECONDS` 或其他默认值，传递环节符合要求。
- [E1] [sync_worker/client.py:8-8] `DEFAULT_TIMEOUT_SECONDS: int = 10`，默认值为正整数，默认路径本身不触发违规。
- [E1] [sync_worker/client.py:35-51] 上游 `fetch_with_retry` 在 L46 以 `timeout_seconds=timeout_seconds` 透传给 `fetch_once`，未做任何额外类型校验或修正，无法弥补 `fetch_once` 的类型校验缺失。
- [E2] [sync_worker/runner.py:15-30] 更上游 `run_sync_job` 在 L21-25 将 `timeout_seconds` 原样透传给 `fetch_with_retry`，同样无整数类型守卫；其 L26 的 hook 白名单校验与超时参数无关。
- [E3] [sync_worker/client.py:24-24] 与 [E4] [sync_worker/client.py:46-46] 全仓 `fetch_once` 仅两处命中（定义与唯一调用点），确认无其他包装层或装饰器补充类型校验。
- [E5] [sync_worker/exceptions.py:4-13] `SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；`ValueError` 不属于该层级，不会被 `fetch_with_retry` 的 `except AuthError/TransientError` 吞掉，故校验异常可正常向上传播（此点不构成额外违规）。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:24-32；candidate:sync_worker/client.py:35-51；candidate:sync_worker/client.py:8-8；candidate:sync_worker/runner.py:15-30；read:sync_worker/client.py:1-60；read:sync_worker/runner.py:1-40；search:fetch_once -> 2 hits；read:sync_worker/exceptions.py:1-20
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_once (sync_worker/client.py:24-32) | 条件守卫: L30 if (timeout_seconds <= 0) -> raise ValueError('timeout_seconds must be positive')
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 上游(1跳@sync_worker/client.py:46): sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py:1-51`（全文）、`sync_worker/runner.py:1-30`（全文）、`sync_worker/exceptions.py:1-13`（全文）。
- 已检索：关键字 `fetch_once` 全仓（6 个文件扫描，2 处命中），确认调用链 `run_sync_job → fetch_with_retry → fetch_once → transport` 完整且无其他守卫层。
- 缺失线索：未读取 `sync_worker/hooks.py`（与超时参数无关，不影响判决）；未发现外部配置或动态注入覆盖 `timeout_seconds` 的路径。
- **整改建议/说明**: - 在 `fetch_once` 中补充整数类型校验，例如：`if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool) or timeout_seconds <= 0: raise ValueError("timeout_seconds must be a positive integer")`（显式排除 `bool`，因其为 `int` 子类）。
- 可考虑在 `fetch_with_retry` / `run_sync_job` 入口同样做参数校验，使错误尽早暴露；保留现有 `transport(endpoint, timeout_seconds)` 的透传逻辑不变。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/client.py:24-24 [text_match]), E4(sync_worker/client.py:46-46 [text_match]), E5(sync_worker/exceptions.py:1-13 [snippet_body])

### [R3] 仅重试临时故障异常 — ✅ COMPLIANT（符合）
- **规约要求**: fetch_with_retry 的循环重试逻辑中，仅允许对 TransientError 进行重试；其他异常不得进入重试路径。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 的循环重试逻辑
- **判决结论**: `fetch_with_retry` 的循环重试逻辑只对 `TransientError` 设置了重试分支：捕获 `AuthError` 时立即原样重抛，捕获 `TransientError` 时仅在超过 `max_retries` 后重抛，否则继续循环；其他异常（如 `ValueError`、`SyncError` 基类实例）未被任何 `except` 捕获，会直接向上传播，不会进入重试路径。因此符合“仅重试临时故障异常”的约束。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 完整实现：`while True` 循环内 `attempts += 1`，`try` 中调用 `fetch_once(...)` 并直接 `return`；`except AuthError: raise`（L47-48）立即原样重抛，不重试；`except TransientError:`（L49）内 `if attempts > max_retries: raise`（L50-51），未超限则循环继续，即仅 `TransientError` 进入重试路径。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 在 `timeout_seconds <= 0` 时抛 `ValueError`（L30-31），该异常类型不在 `fetch_with_retry` 的任何 `except` 子句中，故不会被重试。
- [E2] [sync_worker/exceptions.py:4-13] 异常继承关系：`SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；`AuthError` 与 `TransientError` 为兄弟类，`except AuthError` 不会误捕获 `TransientError`，`except TransientError` 也不会捕获 `AuthError`，不存在宽泛父类捕获导致的越界重试。
- [E3] [sync_worker/runner.py:15-30] 唯一上游调用方 `run_sync_job` 在 L21 调用 `fetch_with_retry`，未包裹 `try/except`，L26-27 的 hook 白名单校验发生在 fetch 之后，不会改变重试语义，也不存在上游吞掉异常后重新触发重试的路径。
- [E12] [sync_worker/runner.py:21-21] 静态引用检索确认 `fetch_with_retry` 全仓仅此一处调用（EXPLICIT_IMPORT_CALL），无其他调用点绕过或改写重试行为。
- [E4] [sync_worker/client.py:31-31] 全仓 `except`/`raise` 检索仅命中 `client.py` 的 L31、L47-49 与 `runner.py` 的 L27，未发现其他捕获 `SyncError` 基类或宽泛 `Exception` 的重试实现。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:12-13；candidate:sync_worker/client.py:1-9；candidate:sync_worker/runner.py:1-12；read:sync_worker/client.py:1-60；read:sync_worker/exceptions.py:1-20；read:sync_worker/runner.py:1-35；search:fetch_with_retry|except |raise (*.py) -> 8 hits；refs:fetch_with_retry -> 1 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py`（全文 1-51）、`sync_worker/exceptions.py`（全文 1-13）、`sync_worker/runner.py`（全文 1-30）。
- 已检索：正则 `fetch_with_retry|except |raise`（`*.py`，5 个文件扫描）；`find_references("fetch_with_retry")`。
- 未展开：`sync_worker/hooks.py` 的 `execute_hook` 实现（位于 fetch 之后，与重试逻辑无关）；`transport` 为注入的可调用对象，其内部可能抛出的异常类型属外部实现，但无论抛出何种异常，`fetch_with_retry` 的 `except` 子句集合已固定，不影响本条款判定。无明显缺口。
- **整改建议/说明**: - 当前实现与条款一致，无需整改。建议在后续维护中保持 `except` 子句顺序（`AuthError` 先于 `TransientError`）与异常层级不变；若未来新增可重试异常类型，应显式继承 `TransientError` 而非放宽 `except` 类型，以避免非临时故障被误重试。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:31-31 [text_match]), E5(sync_worker/client.py:35-35 [text_match]), E6(sync_worker/client.py:47-47 [text_match]), E7(sync_worker/client.py:48-48 [text_match]), E8(sync_worker/client.py:49-49 [text_match]), E9(sync_worker/runner.py:5-5 [text_match]), E10(sync_worker/runner.py:21-21 [text_match]), E11(sync_worker/runner.py:27-27 [text_match]), E12(sync_worker/runner.py:21-21 [reference_match])

### [R4] 鉴权失败立即中止重试并原样抛出 — ✅ COMPLIANT（符合）
- **规约要求**: 捕获到 AuthError 时必须立即中止重试循环，并将该 AuthError 原样向上抛出（不得包装、转换或吞掉），严禁继续重试。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 中捕获 AuthError 的分支
- **判决结论**: - `fetch_with_retry` 在 `except AuthError:` 分支中直接执行裸 `raise`，立即中止 while 重试循环并原样重抛原始 AuthError 实例，未做任何包装、转换或吞掉，也无重试次数例外。
- 上游唯一调用方 `run_sync_job` 未捕获 AuthError（仅抛出 SyncError 做 hook 白名单校验），不存在上游吞掉或转换 AuthError 的守卫；异常继承关系上 AuthError 与 TransientError 是兄弟类，不会被 `except TransientError` 宽泛捕获。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 完整实现：L43 `while True` 循环、L44 `attempts += 1`、L45-46 try 中调用 `fetch_once`；L47-48 `except AuthError: raise`（裸 raise，立即退出循环并原样重抛）；L49-51 `except TransientError:` 仅在 `attempts > max_retries` 时 `raise`，否则继续循环。
- [E1] [sync_worker/client.py:41-41] 函数 docstring 明确 "Retry on transient failures while aborting immediately on auth errors."，与实现一致。
- [E2] [sync_worker/exceptions.py:4-13] 异常层级：`SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`，AuthError 与 TransientError 为兄弟类，故 `except TransientError` 不会捕获 AuthError，AuthError 分支不会被绕过。
- [E3] [sync_worker/runner.py:15-30] 上游 `run_sync_job` 在 L21 调用 `fetch_with_retry`，其后 L26-27 仅对 hook 白名单抛 `SyncError`，未用 try/except 包裹该调用，不存在吞掉或包装 AuthError 的上游守卫。
- [E4] [sync_worker/client.py:6-6] 仅从 `sync_worker.exceptions` 导入 `AuthError, TransientError`，无别名或替换类。
- [E5] [sync_worker/client.py:47-47] 全仓 `AuthError` 捕获点仅此一处。
- [E6] [sync_worker/exceptions.py:8-8] `AuthError` 定义处无自定义 `__init__`/包装逻辑。
- [E7] [sync_worker/runner.py:21-21] `fetch_with_retry` 全仓唯一引用点为 runner.py:21（EXPLICIT_IMPORT_CALL），无其他调用方引入额外守卫。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:8-9；candidate:sync_worker/client.py:1-9；read:sync_worker/client.py:1-70；read:sync_worker/exceptions.py:1-30；read:sync_worker/runner.py:1-40；search:AuthError -> 3 hits；refs:fetch_with_retry -> 1 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 读取正文：sync_worker/client.py（1-51 全文）、sync_worker/exceptions.py（1-13 全文）、sync_worker/runner.py（1-30 全文）。
- 检索：`search_text("AuthError")` 全仓 6 个文件扫描，命中 3 处（client.py:6、client.py:47、exceptions.py:8）；`find_references("fetch_with_retry")` 仅 1 处源码引用。
- 缺失线索：`transport` 为注入的可调用对象（TransportFn），其内部是否抛出 AuthError 属外部实现，但无论是否抛出，本条款约束的捕获分支行为已由正文证实；未发现其他缺口。
- **整改建议/说明**: - 无需整改。当前实现完全满足 R4：捕获 AuthError 后立即裸 `raise` 中止重试并原样抛出原始实例。建议后续维护时保持该分支为裸 `raise`，避免改为 `raise SomeError(...) from e` 之类的包装形式。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:6-6 [text_match]), E5(sync_worker/client.py:47-47 [text_match]), E6(sync_worker/exceptions.py:8-8 [text_match]), E7(sync_worker/runner.py:21-21 [reference_match])

### [R5] 禁用 os.system 执行系统命令 — ✅ COMPLIANT（符合）
- **规约要求**: 工程源码中严禁出现直接使用 os.system 执行系统命令的调用。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码
- **判决结论**: - 全仓 6 个文件（5 个 Python 源文件 + 1 个 pyproject.toml）中，经全文检索未发现任何 `os.system` 调用，也未发现 `import os` 或 `os` 模块的任何有效引用；唯一的系统命令执行路径使用 `subprocess.run`，不违反本条款。
- 因此判定为符合规约。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:3-3] 该文件导入的是 `subprocess`，而非 `os`。
- [E2] [sync_worker/hooks.py:8-8] 函数文档说明通过 subprocess 执行本地 hook 命令。
- [E3] [sync_worker/hooks.py:9-9] 实际执行调用为 `subprocess.run(list(command), check=False)`，不是 `os.system`。
- [E4] [sync_worker/hooks.py:1-10] 该文件全文共 10 行，仅包含 `import subprocess`、`from typing import Sequence` 与 `execute_hook` 函数，无 `os.system` 或 `os` 引用。
- [E5] [sync_worker/client.py:31-31] 检索 `os` 命中的是字符串 "positive"，与 os 模块无关。
- [E6] [sync_worker/hooks.py:1-1] 检索 `os` 命中的是文档字符串 "post-sync"，与 os 模块无关。
- [E7] [pyproject.toml:1-1] 仓库根配置文件存在，非 Python 源码。
- [E8] [sync_worker/__init__.py:1-1] 包初始化文件，仅含文档字符串。
- [E9] [sync_worker/client.py:1-1] 客户端模块文档字符串。
- [E10] [sync_worker/exceptions.py:1-1] 异常模块文档字符串。
- [E11] [sync_worker/hooks.py:1-1] hook 执行模块文档字符串。
- [E12] [sync_worker/runner.py:1-1] 顶层 runner 模块文档字符串。
- [E13] [sync_worker/client.py:13-13] `SyncPayload` 数据类定义。
- [E14] [sync_worker/client.py:24-24] `fetch_once` 函数定义。
- [E15] [sync_worker/client.py:35-35] `fetch_with_retry` 函数定义。
- [E16] [sync_worker/exceptions.py:4-4] `SyncError` 异常类定义。
- [E17] [sync_worker/exceptions.py:8-8] `AuthError` 异常类定义。
- [E18] [sync_worker/exceptions.py:12-12] `TransientError` 异常类定义。
- [E19] [sync_worker/hooks.py:7-7] `execute_hook` 函数定义。
- [E20] [sync_worker/runner.py:15-15] `run_sync_job` 函数定义。
- [E21] [sync_worker/runner.py:1-30] 全文 30 行，仅导入 client/exceptions/hooks 模块，通过 `ALLOWED_HOOKS` 白名单构造命令列表并委托 `execute_hook`，无 `os.system`。
- [E22] [sync_worker/client.py:1-50] 前 50 行仅涉及 dataclass、typing、异常与重试逻辑，无任何命令执行调用。

- **已调查范围（程序实录）**: search:os\.system -> 0 hits；search:system -> 0 hits；search:import os -> 0 hits；search:subprocess|popen|Popen|__import__|getattr\(os -> 3 hits；read:sync_worker/hooks.py:1-40；search:os -> 2 hits；search:^ -> 6 hits；search:def |class -> 8 hits；read:sync_worker/runner.py:1-40；read:sync_worker/client.py:1-50；ast_precheck:status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0
- **AST 确定性预检**: `status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0`
- **缺失线索/盲区**: - 已检索关键词：`os\.system`（0 命中）、`system`（0 命中）、`import os`（0 命中）、`subprocess|popen|Popen|__import__|getattr\(os`（仅 hooks.py 3 处 subprocess 命中）、`os`（仅 2 处无关字符串命中）、`^`（枚举全部 6 个文件）、`def |class `（枚举全部 8 个符号定义）。
- 已读取正文：sync_worker/hooks.py 全文（1-10）、sync_worker/runner.py 全文（1-30）、sync_worker/client.py 1-50 行。
- 未读取正文：sync_worker/client.py 第 51 行（文件末尾 1 行）、sync_worker/exceptions.py 全文、sync_worker/__init__.py 全文、pyproject.toml 全文。
- 盲区：AST 预检声明的别名导入、变量重绑定、星号导入、动态反射/导入等 unresolved 项，已通过 `import os` 与 `os` 全文检索交叉覆盖，未发现 os 模块被引入；但未逐行读取 exceptions.py 与 client.py 末行，理论上仍存在极小的未读正文盲区（这些文件从符号与检索结果看仅含异常类与重试逻辑，不含命令执行）。
- **整改建议/说明**: - 当前实现符合 R5：命令执行统一走 `subprocess.run` 且配合 `ALLOWED_HOOKS` 白名单，未使用 `os.system`。建议在 CI 中保留针对 `os.system` 的静态检查（含别名导入与 `getattr(os, "system")` 形式），以防后续回归。
- **账本证据索引**: E1(sync_worker/hooks.py:3-3 [text_match]), E2(sync_worker/hooks.py:8-8 [text_match]), E3(sync_worker/hooks.py:9-9 [text_match]), E4(sync_worker/hooks.py:1-10 [snippet_body]), E5(sync_worker/client.py:31-31 [text_match]), E6(sync_worker/hooks.py:1-1 [text_match]), E7(pyproject.toml:1-1 [text_match]), E8(sync_worker/__init__.py:1-1 [text_match]), E9(sync_worker/client.py:1-1 [text_match]), E10(sync_worker/exceptions.py:1-1 [text_match]), E11(sync_worker/hooks.py:1-1 [text_match]), E12(sync_worker/runner.py:1-1 [text_match]), E13(sync_worker/client.py:13-13 [text_match]), E14(sync_worker/client.py:24-24 [text_match]), E15(sync_worker/client.py:35-35 [text_match]), E16(sync_worker/exceptions.py:4-4 [text_match]), E17(sync_worker/exceptions.py:8-8 [text_match]), E18(sync_worker/exceptions.py:12-12 [text_match]), E19(sync_worker/hooks.py:7-7 [text_match]), E20(sync_worker/runner.py:15-15 [text_match]), E21(sync_worker/runner.py:1-30 [snippet_body]), E22(sync_worker/client.py:1-50 [snippet_body])
- **核验提示**: ⚠️ 引用 [pyproject.toml:1-1] 仅命中 text_match（E7），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/__init__.py:1-1] 仅命中 text_match（E8），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/exceptions.py:1-1] 仅命中 text_match（E10），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/exceptions.py:4-4] 仅命中 text_match（E16），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/exceptions.py:8-8] 仅命中 text_match（E17），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/exceptions.py:12-12] 仅命中 text_match（E18），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 探查阶段触及预算上限后由预留总结收口（explore_turns_exhausted(5/5)），建议人工复核完整度

### [R6] 本地命令执行必须使用 subprocess — ✅ COMPLIANT（符合）
- **规约要求**: 执行本地命令必须使用标准库 subprocess 模块（如 subprocess.run）实现，替代 os.system。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码中所有执行本地命令的代码
- **判决结论**: - 全仓唯一的本地命令执行点 `execute_hook` 使用标准库 `subprocess.run` 实现，未使用 `os.system` 等被禁接口，符合 [R6] 要求。
- 全仓检索未发现 `os.system`、`os.popen`、`os.spawn*`、`commands.getoutput`、`shell=True` 等任何替代/绕过实现。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:1-10] 文件仅 10 行，第 3 行 `import subprocess`，第 7-10 行 `execute_hook(command: Sequence[str]) -> int` 函数体为 `completed = subprocess.run(list(command), check=False)` 并返回 `completed.returncode`，即通过 subprocess 模块接口执行本地命令。
- [E2] [sync_worker/hooks.py:3-3] 命中 `import subprocess`，确认导入的是标准库 subprocess 而非 os.system 等。
- [E3] [sync_worker/hooks.py:8-8] 文档字符串声明“Execute a local hook command via subprocess”，与实现一致（非死代码，紧邻第 9 行实际调用）。
- [E4] [sync_worker/hooks.py:9-9] 实际执行语句为 `subprocess.run(list(command), check=False)`，参数以列表形式传入，未使用 `shell=True`。
- [E5] [sync_worker/runner.py:30-30] `execute_hook` 的唯一源码引用点，通过显式导入调用，说明该 subprocess 实现是实际生效路径而非孤立代码。
- [E6] [sync_worker/runner.py:1-30] 调用方 `run_sync_job` 先经 `ALLOWED_HOOKS` 白名单校验（第 26-27 行）再构造 `List[str]` 命令（第 29 行）并委托 `execute_hook`（第 30 行），命令执行最终仍落在 subprocess 上，无其他执行通道。
- 全仓正则检索 `os\.system|os\.popen|subprocess|os\.exec|commands\.getoutput|os\.spawn` 仅 3 处命中且全部位于 sync_worker/hooks.py（E2/E3/E4），无 `os.system` 调用；补充检索 `system|popen|Popen|check_output|check_call|call\(|shell=True|pty\.|execv|fork` 返回 0 条匹配，全仓共扫描 6 个文本文件。

- **已调查范围（程序实录）**: candidate:sync_worker/hooks.py:7-10；read:sync_worker/hooks.py:1-60；search:os\.system|os\.popen|subprocess|os\.exec|commands\.getoutput|os\.spawn -> 3 hits；search:system|popen|Popen|check_output|check_call|call\(|shell=True|pty\.|execv|fork -> 0 hits；refs:execute_hook -> 1 hits；read:sync_worker/runner.py:1-40
- **缺失线索/盲区**: - 读取文件：sync_worker/hooks.py（全文 1-10 行）、sync_worker/runner.py（全文 1-30 行）。
- 检索关键词：`os.system`、`os.popen`、`subprocess`、`os.exec`、`commands.getoutput`、`os.spawn`、`system`、`popen`、`Popen`、`check_output`、`check_call`、`call(`、`shell=True`、`pty.`、`execv`、`fork`（全仓，无 file_pattern 过滤）。
- 符号追踪：`execute_hook` 定义与全部静态引用（1 处 EXPLICIT_IMPORT_CALL）。
- 缺失线索：受 Python 动态特性限制，无法排除通过 `getattr`/`importlib`/字符串拼接等方式动态调用命令执行接口的可能；但全仓仅 6 个文本文件且已全量关键词扫描，风险极低。
- **整改建议/说明**: - 无需整改。当前实现以 `subprocess.run(list(command), check=False)` 执行命令，且命令来自白名单常量元组，符合 [R6] 的“必须使用 subprocess 模块接口”要求；后续若需捕获输出或超时控制，可继续沿用 `subprocess.run(..., capture_output=True, timeout=...)` 而非回退到 `os.system`。
- **账本证据索引**: E1(sync_worker/hooks.py:1-10 [snippet_body]), E2(sync_worker/hooks.py:3-3 [text_match]), E3(sync_worker/hooks.py:8-8 [text_match]), E4(sync_worker/hooks.py:9-9 [text_match]), E5(sync_worker/runner.py:30-30 [reference_match]), E6(sync_worker/runner.py:1-30 [snippet_body])

### [R7] 钩子白名单守卫 — ✅ COMPLIANT（符合）
- **规约要求**: 调用 execute_hook 执行本地钩子命令前，必须校验目标钩子名称存在于允许白名单 ALLOWED_HOOKS 中；未在白名单内的钩子必须抛出 SyncError 拒绝执行。 （出处: `eval/fixtures/spec_variants/spec.md:19-21`）
- **适用范围**: execute_hook 函数及其直接上游调用入口（如 run_sync_job）
- **判决结论**: - `execute_hook` 本身没有白名单守卫，但它唯一的调用点 `run_sync_job` 在调用前已完成同一白名单校验，并以 `SyncError` 拒绝未授权钩子，符合条款“例外”条款。
- 白名单 `ALLOWED_HOOKS` 为模块级字典，校验对象为 `payload.hook_name`（待执行钩子名称），拒绝方式为抛出 `SyncError`，与规约要求一致。

**代码证据与事实**:
- [E1] [sync_worker/runner.py:9-12] 定义模块级白名单 `ALLOWED_HOOKS: Dict[str, Tuple[str, ...]]`，仅含 `refresh-cache`、`rebuild-index` 两个钩子名。
- [E1] [sync_worker/runner.py:21-25] `run_sync_job` 先通过 `fetch_with_retry` 取得 `payload`，随后才进入钩子执行路径。
- [E1] [sync_worker/runner.py:26-27] 存在显式守卫 `if payload.hook_name not in ALLOWED_HOOKS: raise SyncError(f"Hook '{payload.hook_name}' is not allowed")`，校验对象为待执行钩子名称，拒绝方式为抛出 `SyncError`。
- [E1] [sync_worker/runner.py:29-30] 仅在守卫通过后，才从 `ALLOWED_HOOKS[payload.hook_name]` 取出命令并调用 `execute_hook(command)`，即 `execute_hook` 的唯一调用点位于守卫之后。
- [E2] [sync_worker/hooks.py:7-10] `execute_hook(command: Sequence[str]) -> int` 内部无白名单守卫，直接 `subprocess.run(list(command), check=False)`；其入参为命令序列而非钩子名，故守卫职责落在上游。
- [E3] [sync_worker/exceptions.py:4-5] `SyncError(Exception)` 为基类；[E3] [sync_worker/exceptions.py:8-13] `AuthError`、`TransientError` 均为其子类，不影响本条款判定。
- [E4] [sync_worker/runner.py:30-30] 全仓静态引用检索显示 `execute_hook` 仅有 1 处调用（`EXPLICIT_IMPORT_CALL`，位于 `run_sync_job` 内），无其他绕过守卫的调用路径。
- [E5] [sync_worker/runner.py:9-9]、[E6] [sync_worker/runner.py:26-26]、[E7] [sync_worker/runner.py:29-29] 全仓 `ALLOWED_HOOKS` 仅出现在 `runner.py` 的定义与两处使用，无其他白名单定义或旁路。
- [E8] [sync_worker/client.py:12-18] `SyncPayload` 为 frozen dataclass，含 `hook_name: str` 字段，即守卫校验的钩子名称来源。
- [E9] [sync_worker/client.py:43-51] `fetch_with_retry` 仅捕获 `AuthError`/`TransientError`，不会吞掉 `run_sync_job` 抛出的 `SyncError`（该异常在 fetch 之后抛出，且不在其 try 范围内）。

- **已调查范围（程序实录）**: candidate:sync_worker/runner.py:15-30；candidate:sync_worker/runner.py:1-12；candidate:sync_worker/hooks.py:7-10；candidate:sync_worker/exceptions.py:4-5；candidate:sync_worker/client.py:13-18；read:sync_worker/runner.py:1-40；read:sync_worker/hooks.py:1-40；read:sync_worker/exceptions.py:1-20；refs:execute_hook -> 1 hits；refs:run_sync_job -> 0 hits；search:ALLOWED_HOOKS -> 3 hits；read:sync_worker/client.py:1-40；read:sync_worker/client.py:40-51
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 局部: sync_worker.hooks.execute_hook (sync_worker/hooks.py:7-10) | 条件守卫: 无显式 if 守卫
  - 上游(1跳@sync_worker/runner.py:30): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 读取正文：`sync_worker/runner.py:1-30`（全文）、`sync_worker/hooks.py:1-10`（全文）、`sync_worker/exceptions.py:1-13`（全文）、`sync_worker/client.py:1-51`（全文）。
- 符号检索：`execute_hook`、`run_sync_job` 的引用检索；关键词 `ALLOWED_HOOKS` 全仓文本检索（6 个文件扫描，无跳过）。
- 缺失线索：`run_sync_job` 在静态索引中无调用方（可能由外部调度/CLI 动态调用），但条款适用范围为 `execute_hook` 及其直接上游 `run_sync_job`，该缺口不影响判定；`execute_hook` 若被外部代码以动态方式（如 `getattr`、插件加载）调用则无法静态排除，但全仓无此类痕迹。
- **整改建议/说明**: - 当前实现符合条款：守卫位于直接上游 `run_sync_job`，命中条款“例外”情形，且拒绝方式为 `SyncError`。
- 可选加固（非违规项）：在 `execute_hook` 内部增加防御性断言或将其签名改为接收钩子名并自行查表，可避免未来新增调用点绕过白名单；同时建议为 `run_sync_job` 的白名单拒绝路径补充单元测试以固化该行为。
- **账本证据索引**: E1(sync_worker/runner.py:1-30 [snippet_body]), E2(sync_worker/hooks.py:1-10 [snippet_body]), E3(sync_worker/exceptions.py:1-13 [snippet_body]), E4(sync_worker/runner.py:30-30 [reference_match]), E5(sync_worker/runner.py:9-9 [text_match]), E6(sync_worker/runner.py:26-26 [text_match]), E7(sync_worker/runner.py:29-29 [text_match]), E8(sync_worker/client.py:1-40 [snippet_body]), E9(sync_worker/client.py:40-51 [snippet_body])


## 核查配置与 S2 定位分离统计

- **规约文件**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/spec.md`
- **检索策略**: `hybrid` | **人工确认模式**: `auto(--yes)`
- **S2 自主定位成绩（纯自动，不含人工补充）**: 覆盖规则 6/7 条（空命中 1 条），自动候选共 18 处
- **S2 人工辅助与最终生效（单独计列）**: 人工介入 0 条规则（+0 新增 / -0 排除），最终生效覆盖 6/7 条，送审候选共 18 处
