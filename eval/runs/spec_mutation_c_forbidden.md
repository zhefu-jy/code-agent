# 规范一致性审计报告

- **目标工程**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/variant_c_forbidden`
- **代码修订版本**: `6fb93c1d28f7f591bfd2e81766ffbda5c0d27033(dirty)`
- **四态汇总**: 共 7 条 | ✅ 符合 4 | ❌ 违规 3 | ⚠️ 证据不足 0 | ➖ 不适用 0 | 🛡️ 程序降级 0
- **成本基线**: 工具调用 35 次 | 总 Token 93,231 | 总耗时 53.19s

## 四态审计矩阵对比表

| 规则 | 标题 | 最终判决 | 模型原判 | S2候选(人工介入) | 引用核验(正文/坐标/未验) | 工具/Token/耗时 | 核心结论 |
|---|---|---|---|---|---|---|---|
| R1 | 默认请求超时常量上限 | ✅ COMPLIANT（符合） | COMPLIANT | 1 (无) | 6/0/0 | 3次 / 10,492 / 6.19s | - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在唯一定义处被赋值为 `10`（秒），… |
| R2 | fetch_once 超时参数校验与传递 | ❌ VIOLATED（违规） | VIOLATED | 4 (无) | 8/0/0 | 5次 / 13,677 / 8.27s | - `fetch_once` 只做了 `timeout_seconds <= 0` 的数值下界校验，未校验“整数类型”… |
| R3 | 仅对 TransientError 重试 | ✅ COMPLIANT（符合） | COMPLIANT | 4 (无) | 8/0/0 | 5次 / 13,563 / 7.09s | `fetch_with_retry` 的重试循环只捕获 `TransientError` 并据此决定是否继续重试；`A… |
| R4 | AuthError 立即中止重试并原样抛出 | ✅ COMPLIANT（符合） | COMPLIANT | 3 (无) | 10/0/0 | 5次 / 13,376 / 6.67s | - `fetch_with_retry` 在 `except AuthError:` 分支中仅执行裸 `raise`，… |
| R5 | 禁用 os.system 执行系统命令 | ❌ VIOLATED（违规） | VIOLATED | 1 (无) | 5/0/0 | 6次 / 17,668 / 9.56s | - 工程源码 `sync_worker/hooks.py` 的 `execute_hook` 函数直接调用 `os.s… |
| R6 | 本地命令执行必须使用 subprocess | ❌ VIOLATED（违规） | VIOLATED | 2 (无) | 10/0/0 | 5次 / 11,246 / 8.06s | - 工程中唯一执行本地命令的实现 `execute_hook` 直接调用 `os.system(" ".join(co… |
| R7 | 钩子白名单守卫 | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 7/0/0 | 6次 / 13,209 / 7.34s | - `execute_hook` 本身没有白名单守卫，但它唯一的调用方 `run_sync_job` 在执行钩子命令之… |

## 逐条规则审计明细

### [R1] 默认请求超时常量上限 — ✅ COMPLIANT（符合）
- **规约要求**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的取值必须小于或等于 10 秒。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的定义处
- **判决结论**: - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在唯一定义处被赋值为 `10`（秒），恰好等于规约允许的上限 10 秒，符合“不得超过 10 秒（允许等于）”的要求。
- 全仓检索确认该常量仅有一处定义，其余均为引用（作为默认参数），不存在其他覆盖或改写该默认值的定义。

**代码证据与事实**:
- [E1] [sync_worker/client.py:8-8] 常量定义 `DEFAULT_TIMEOUT_SECONDS: int = 10`，单位为秒（模块文档与参数名 `timeout_seconds` 一致），取值 10 ≤ 10，满足上限约束。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 以 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS` 作为默认超时，并仅校验 `timeout_seconds <= 0` 抛错，未对默认值做放大或换算（无 ms/秒混用）。
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 同样以 `DEFAULT_TIMEOUT_SECONDS` 为默认值并透传给 `fetch_once`，未修改默认值。
- [E2] [sync_worker/client.py:8-8] 全仓搜索 `DEFAULT_TIMEOUT_SECONDS` 命中定义行，确认这是唯一赋值点。
- [E5] [sync_worker/runner.py:5-5] `runner.py` 从 `sync_worker.client` 导入该常量，未重新定义。
- [E7] [sync_worker/runner.py:15-25] `run_sync_job` 以 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS` 为默认参数并原样传给 `fetch_with_retry`，未覆盖默认值。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-9；read:sync_worker/client.py:1-60；search:DEFAULT_TIMEOUT_SECONDS -> 5 hits；read:sync_worker/runner.py:1-40
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py` 全文（1-51 行）、`sync_worker/runner.py` 全文（1-30 行）。
- 已检索：关键字 `DEFAULT_TIMEOUT_SECONDS`（全仓，6 个文件被扫描，5 处命中，无截断）。
- 缺失线索：未检查是否存在通过环境变量/配置文件在运行时覆盖超时的逻辑（如 `os.environ` 读取），但规约适用范围明确限定为“常量定义处”，故不影响判定；无明显缺口。
- **整改建议/说明**: - 当前实现合规，无需整改。建议在常量旁补充注释说明“单位：秒，上限 10 秒”，以防后续被误改为毫秒口径或调高取值。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/client.py:8-8 [text_match]), E3(sync_worker/client.py:27-27 [text_match]), E4(sync_worker/client.py:39-39 [text_match]), E5(sync_worker/runner.py:5-5 [text_match]), E6(sync_worker/runner.py:18-18 [text_match]), E7(sync_worker/runner.py:1-30 [snippet_body])

### [R2] fetch_once 超时参数校验与传递 — ❌ VIOLATED（违规）
- **规约要求**: fetch_once 必须显式校验 timeout_seconds 为正整数（>0 的整数），并将校验通过的 timeout_seconds 传递给传输层。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: fetch_once 函数实现
- **判决结论**: - `fetch_once` 只做了 `timeout_seconds <= 0` 的数值下界校验，未校验“整数类型”，因此非整数类型（如 `1.5`、`True`、`"10"` 之外的浮点）不会被拒绝，不满足“必须为正整数（>0 的整数）”的约束。
- 校验通过后确实把 `timeout_seconds` 传给了传输层 `transport(endpoint, timeout_seconds)`，传递环节符合要求；但类型校验缺失构成实质违规。

**代码证据与事实**:
- [E1] [sync_worker/client.py:24-32] `fetch_once(endpoint, transport, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS)` 的完整实现为：L30 `if timeout_seconds <= 0:` → L31 `raise ValueError("timeout_seconds must be positive")`，L32 `return transport(endpoint, timeout_seconds)`。可见仅有 `<= 0` 下界判断，无 `isinstance(timeout_seconds, int)` 或等价整数类型检查。
- [E1] [sync_worker/client.py:32-32] 校验通过后 `timeout_seconds` 被实际传入传输层调用 `transport(endpoint, timeout_seconds)`，传递要求已满足。
- [E1] [sync_worker/client.py:21-21] `TransportFn = Callable[[str, int], SyncPayload]` 仅为类型注解，运行时不产生任何校验效果。
- [E1] [sync_worker/client.py:35-51] 上游 `fetch_with_retry` 在 L46 直接 `fetch_once(endpoint, transport, timeout_seconds=timeout_seconds)`，未对 `timeout_seconds` 做任何类型或正数守卫，因此上游不存在可弥补的校验。
- [E2] [sync_worker/runner.py:15-30] 更上游 `run_sync_job` 仅做 hook 白名单校验（L26-27），并把 `timeout_seconds` 原样透传给 `fetch_with_retry`（L21-25），同样无类型校验。
- [E3] [sync_worker/exceptions.py:4-13] `SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)` 继承关系确认；`ValueError` 不属于该体系，故 `fetch_once` 抛出的 `ValueError` 不会被 `fetch_with_retry` 的 `except AuthError/TransientError` 吞掉，异常可正常上抛——但这不改变类型校验缺失的事实。
- [E4] [sync_worker/client.py:24-24] 与 [E5] [sync_worker/client.py:46-46] 全仓 `fetch_once` 仅两处命中：定义处与 `fetch_with_retry` 内部调用处，无其他包装层可能补充校验。
- 全仓 `sync_worker/*.py` 中检索 `isinstance|type(|bool|int(` 无任何命中，佐证工程内不存在整数类型校验逻辑。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:24-32；candidate:sync_worker/client.py:35-51；candidate:sync_worker/client.py:8-8；candidate:sync_worker/runner.py:15-30；read:sync_worker/client.py:1-60；read:sync_worker/runner.py:1-40；read:sync_worker/exceptions.py:1-20；search:fetch_once -> 2 hits；search:isinstance|type\(|bool|int\( (sync_worker/*.py) -> 0 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_once (sync_worker/client.py:24-32) | 条件守卫: L30 if (timeout_seconds <= 0) -> raise ValueError('timeout_seconds must be positive')
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 上游(1跳@sync_worker/client.py:46): sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py:1-51`（含 `fetch_once`、`fetch_with_retry`、`DEFAULT_TIMEOUT_SECONDS`、`TransportFn`）、`sync_worker/runner.py:1-30`（`run_sync_job`）、`sync_worker/exceptions.py:1-13`（异常继承链）。
- 已检索：全仓字面量 `fetch_once`（2 处命中，均在 client.py）；`sync_worker/*.py` 正则 `isinstance|type\(|bool|int\(`（0 命中）。
- 缺失线索：未读取 `sync_worker/hooks.py` 与测试文件；但 `execute_hook` 位于 `fetch_once` 下游，不影响本条款判定，故无实质缺口。
- **整改建议/说明**: - 在 `fetch_once` 中补充整数类型校验，例如在 L30 前加入 `if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool): raise TypeError("timeout_seconds must be an integer")`（`bool` 是 `int` 子类，需显式排除），再保留 `timeout_seconds <= 0` 的正数校验，从而完整覆盖“正整数”语义。
- 建议同时为 `fetch_with_retry`、`run_sync_job` 的 `timeout_seconds` 参数补充一致的校验或文档说明，避免上游透传非法值时才在下游报错。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/exceptions.py:1-13 [snippet_body]), E4(sync_worker/client.py:24-24 [text_match]), E5(sync_worker/client.py:46-46 [text_match])

### [R3] 仅对 TransientError 重试 — ✅ COMPLIANT（符合）
- **规约要求**: fetch_with_retry 的循环重试逻辑中，仅允许对 TransientError 进行重试；其他异常不得触发重试。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 的循环重试逻辑
- **判决结论**: `fetch_with_retry` 的重试循环只捕获 `TransientError` 并据此决定是否继续重试；`AuthError` 被单独捕获后立即原样重抛，其他异常（如 `ValueError`、`SyncError` 基类等）未被捕获，会直接向上传播，不会触发重试。因此实现与 [R3] 一致。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 使用 `while True` 循环，`attempts += 1` 后调用 `fetch_once`；`except AuthError: raise`（L47-48）立即原样重抛，不重试；`except TransientError:`（L49）仅在 `attempts > max_retries` 时 `raise`（L50-51），否则循环继续，即仅对 `TransientError` 重试。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 在 `timeout_seconds <= 0` 时抛 `ValueError`，该异常不在 `fetch_with_retry` 的 except 分支内，故不会被重试，符合“其他异常不得触发重试”。
- [E2] [sync_worker/exceptions.py:4-13] 异常层级为 `SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；`AuthError` 与 `TransientError` 是兄弟类，不存在 `AuthError` 被 `except TransientError` 宽泛捕获的继承风险。
- [E3] [sync_worker/runner.py:15-30] 唯一上游调用方 `run_sync_job` 在 L21 调用 `fetch_with_retry`，未包裹 try/except，也未吞掉或转换异常；L26-27 的 hook 白名单校验发生在 fetch 之后，不影响重试语义。
- [E4] [sync_worker/client.py:6-6] 仅导入 `AuthError, TransientError`，无其他异常类型参与捕获。
- [E5] [sync_worker/client.py:47-47] 与 [E6] [sync_worker/client.py:49-49] 全仓 `except` 检索确认 `sync_worker` 包内仅这两处异常捕获分支，无隐藏的宽泛 `except Exception` 重试路径。
- [E8] [sync_worker/runner.py:21-21] 引用检索显示 `fetch_with_retry` 仅有一处显式导入调用，无其他调用点绕过该实现。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:12-13；candidate:sync_worker/client.py:1-9；candidate:sync_worker/runner.py:1-12；read:sync_worker/client.py:1-70；read:sync_worker/exceptions.py:1-30；read:sync_worker/runner.py:1-40；search:except (sync_worker/*.py) -> 4 hits；refs:fetch_with_retry -> 1 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 读取文件：`sync_worker/client.py`（全文 1-51）、`sync_worker/exceptions.py`（全文 1-13）、`sync_worker/runner.py`（全文 1-30）。
- 检索：`sync_worker/*.py` 内 `except` 字面量（4 处命中，均已核实）；`fetch_with_retry` 符号引用（1 处 EXPLICIT_IMPORT_CALL）。
- 未核实项：`sync_worker/hooks.py` 的 `execute_hook` 实现未读取，但其位于 fetch 之后，与重试逻辑无关；`transport` 为注入的可调用对象，其内部异常类型由调用方决定，但无论抛出何种异常，本函数仅对 `TransientError` 重试，故不构成缺口。无明显缺口。
- **整改建议/说明**: - 实现符合条款，无需整改。可选加固：若希望显式表达“其他异常不重试”的意图，可在 `except TransientError` 之后不添加任何兜底分支（当前即如此），避免未来误加 `except Exception` 破坏该约束；建议补充单元测试覆盖 `AuthError` 与 `ValueError` 不重试、`TransientError` 重试至 `max_retries` 的行为。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:6-6 [text_match]), E5(sync_worker/client.py:47-47 [text_match]), E6(sync_worker/client.py:49-49 [text_match]), E7(sync_worker/runner.py:6-6 [text_match]), E8(sync_worker/runner.py:21-21 [reference_match])

### [R4] AuthError 立即中止重试并原样抛出 — ✅ COMPLIANT（符合）
- **规约要求**: 一旦捕获 AuthError，必须立即中止重试循环并原样向上抛出该异常，严禁继续重试或包装替换异常。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 中捕获 AuthError 的分支
- **判决结论**: - `fetch_with_retry` 在 `except AuthError:` 分支中仅执行裸 `raise`，立即退出重试循环并原样向上抛出该异常，未包装、未吞掉、未继续重试，完全符合 [R4] 要求。
- 上游调用方 `run_sync_job` 未捕获 `AuthError`/`SyncError`，因此异常会原样穿透到调用者，不存在上游包装替换。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 完整实现：`while True` 循环内 `attempts += 1` 后 `try: return fetch_once(...)`；`except AuthError: raise`（L47-48）为裸重抛，位于 `except TransientError`（L49-51）之前，故 AuthError 不会被重试分支捕获。
- [E1] [sync_worker/client.py:47-48] 捕获 AuthError 后无任何日志包装、无 `raise XxxError(...) from e`、无 `continue`/`break` 后继续循环，直接 `raise` 终止。
- [E1] [sync_worker/client.py:49-51] 仅 `TransientError` 分支参与重试计数与 `attempts > max_retries` 判定，AuthError 不进入该逻辑。
- [E2] [sync_worker/exceptions.py:4-13] 异常继承关系：`SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；AuthError 与 TransientError 为兄弟类，不存在 AuthError 被 TransientError 分支宽泛捕获的风险。
- [E3] [sync_worker/runner.py:15-30] 唯一上游调用方 `run_sync_job` 在 L21 调用 `fetch_with_retry`，函数体内无 try/except，L26-27 的 `SyncError` 抛出与 hook 白名单校验发生在 fetch 成功之后，不会拦截或包装 AuthError。
- [E4] [sync_worker/client.py:6-6] 仅导入 `AuthError, TransientError`，无别名或替换类。
- [E5] [sync_worker/client.py:47-47] 全仓 `AuthError` 引用仅 3 处（导入、except 分支、类定义），无其他捕获点。
- [E7] [sync_worker/client.py:35-35] `fetch_with_retry` 定义位置确认。
- [E8] [sync_worker/runner.py:5-5] 上游显式导入 `fetch_with_retry`。
- [E9] [sync_worker/runner.py:21-21] 上游唯一调用点确认。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:8-9；candidate:sync_worker/client.py:1-9；read:sync_worker/client.py:1-60；read:sync_worker/exceptions.py:1-20；read:sync_worker/runner.py:1-40；search:AuthError -> 3 hits；search:fetch_with_retry -> 3 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py`（全文 1-51）、`sync_worker/exceptions.py`（全文 1-13）、`sync_worker/runner.py`（全文 1-30）。
- 已检索关键词：`AuthError`（全仓 3 处命中）、`fetch_with_retry`（全仓 3 处命中，仅 client 定义 + runner 导入/调用）。
- 未核实项：`sync_worker/hooks.py` 的 `execute_hook` 未读取，但其位于 fetch 成功之后执行，与 AuthError 传播路径无关；工程共 6 个文本文件，未发现测试文件对 AuthError 传播行为做额外包装。
- 无明显缺口。
- **整改建议/说明**: - 无需整改。当前实现即为规范期望形态：AuthError 分支裸 `raise` 立即中止重试并原样上抛；建议后续若新增日志或指标上报，保持 `raise` 原样重抛（避免 `raise NewError(...) from e` 式包装），并注意新增异常类型时不要放在 `except AuthError` 之前。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:6-6 [text_match]), E5(sync_worker/client.py:47-47 [text_match]), E6(sync_worker/exceptions.py:8-8 [text_match]), E7(sync_worker/client.py:35-35 [text_match]), E8(sync_worker/runner.py:5-5 [text_match]), E9(sync_worker/runner.py:21-21 [text_match])

### [R5] 禁用 os.system 执行系统命令 — ❌ VIOLATED（违规）
- **规约要求**: 工程源码中严禁直接使用 os.system 执行系统命令。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码
- **判决结论**: - 工程源码 `sync_worker/hooks.py` 的 `execute_hook` 函数直接调用 `os.system(" ".join(command))` 执行系统命令，明确违反“严禁直接使用 os.system”的条款。
- 上游 `sync_worker/runner.py` 虽有 hook 白名单守卫（`ALLOWED_HOOKS`），但条款规定“任何调用 os.system 的代码均视为违规”，无例外条款，故守卫不构成豁免。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:1-9] 文件仅 9 行，第 3 行 `import os`，第 7-9 行定义 `def execute_hook(command: Sequence[str]) -> int:`，函数体唯一语句为 `return os.system(" ".join(command))`，即直接以 `os.system` 执行拼接后的命令字符串。
- [E2] [sync_worker/hooks.py:9-9] 全仓关键字 `system` 搜索仅命中该行，说明 `os.system` 调用点唯一且为真实代码（非注释/字符串）。
- [E3] [sync_worker/hooks.py:3-3] 全仓 `import os` 仅出现在该文件，`os` 为真实模块导入，非别名或星号导入，排除解析歧义。
- [E4] [sync_worker/runner.py:30-30] `execute_hook` 被 `sync_worker/runner.py` 通过显式导入调用（`return execute_hook(command)`），说明该违规实现处于实际业务调用链上，非死代码。
- [E5] [sync_worker/runner.py:1-30] `run_sync_job` 在第 26-27 行校验 `payload.hook_name` 是否在 `ALLOWED_HOOKS` 白名单内，第 29-30 行构造命令列表并调用 `execute_hook`；白名单仅限制命令内容，未改变 `os.system` 被使用的事实。

- **已调查范围（程序实录）**: candidate:sync_worker/hooks.py:7-9；read:sync_worker/hooks.py:1-40；search:os\.system -> 0 hits；search:system -> 1 hits；search:import os -> 1 hits；refs:execute_hook -> 1 hits；read:sync_worker/runner.py:1-40；ast_precheck:status=FINDINGS_DETECTED, targets=os.system, findings=1, unresolved=0
- **AST 确定性预检**: `status=FINDINGS_DETECTED, targets=os.system, findings=1, unresolved=0`
- **缺失线索/盲区**: - 已读取：`sync_worker/hooks.py`（全文 1-9 行）、`sync_worker/runner.py`（全文 1-30 行）。
- 已检索：全仓字面量 `os.system`（0 命中，因正则转义按字面量处理）、`system`（1 命中）、`import os`（1 命中）；符号引用 `execute_hook`（1 处 EXPLICIT_IMPORT_CALL）。
- 已核实 AST 预检线索：`sync_worker/hooks.py:9` 的 `Call(func=Attribute)` 命中与源码正文一致。
- 缺失线索：AST 预检声明存在别名导入、变量重绑定、星号导入、动态反射等 unresolved 类别；本次通过 `import os` 全仓搜索仅 1 处且为直接导入，未发现别名/星号导入痕迹，但未逐一读取其余 4 个 .py 文件全文（如 `client.py`、`exceptions.py` 等），理论上仍存在通过 `getattr(os, "sys"+"tem")` 等动态形式调用的极小盲区；非 Python 脚本（如 shell/Makefile）不在本条款“工程源码”Python 语义范围内，未纳入。
- **整改建议/说明**: - 将 `sync_worker/hooks.py` 中 `os.system(" ".join(command))` 替换为参数化、不经 shell 解析的调用方式，例如 `subprocess.run(command, check=False).returncode`（`command` 已是 `Sequence[str]`，可直接传列表，避免 shell 注入与字符串拼接）。
- 若需保留退出码语义，使用 `subprocess.run(...).returncode` 返回；同时建议在 CI 中加入针对 `os.system` / `os.popen` / `shell=True` 的静态检查（如 ruff `S605`/`S607` 或 bandit `B605`）以防回归。
- **账本证据索引**: E1(sync_worker/hooks.py:1-9 [snippet_body]), E2(sync_worker/hooks.py:9-9 [text_match]), E3(sync_worker/hooks.py:3-3 [text_match]), E4(sync_worker/runner.py:30-30 [reference_match]), E5(sync_worker/runner.py:1-30 [snippet_body])

### [R6] 本地命令执行必须使用 subprocess — ❌ VIOLATED（违规）
- **规约要求**: 执行本地命令必须使用标准库 subprocess 模块（如 subprocess.run）替代 os.system。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码中执行本地命令的代码
- **判决结论**: - 工程中唯一执行本地命令的实现 `execute_hook` 直接调用 `os.system(" ".join(command))`，未使用标准库 `subprocess`（如 `subprocess.run`），明确违反 [R6]。
- 该函数是 `run_sync_job` 执行 hook 的唯一委托实现，且全仓搜索未发现任何 `subprocess` 使用，故不存在替代实现或上游守卫可豁免。

**代码证据与事实**:
- [E2] [sync_worker/hooks.py:1-9] 文件仅导入 `os` 与 `typing.Sequence`，未导入 `subprocess`；`execute_hook(command: Sequence[str]) -> int` 的函数体为 `return os.system(" ".join(command))`，即用 `os.system` 执行本地命令。
- [E3] [sync_worker/hooks.py:9-9] 全仓正则搜索 `os\.system|os\.popen|subprocess` 仅命中该行，说明工程内无任何 `subprocess` 调用点。
- [E1] [sync_worker/runner.py:1-30] `run_sync_job` 通过 `ALLOWED_HOOKS` 白名单构造 `command: List[str]`，并在第 30 行 `return execute_hook(command)` 委托执行；白名单仅限制命令内容，不改变执行方式，不构成对 `os.system` 的替代。
- [E4] [sync_worker/runner.py:30-30] `execute_hook` 的引用仅此一处（EXPLICIT_IMPORT_CALL），确认 `hooks.py:9` 的 `os.system` 是实际生效路径，而非死代码。
- [E5] [sync_worker/hooks.py:1-1] 与 [E8] [sync_worker/runner.py:1-1] 模块文档字符串分别声明“Local post-sync hook executor”“hook execution”，确认该代码属于“执行本地命令”的适用场景。
- [E6] [sync_worker/hooks.py:7-7]、[E7] [sync_worker/hooks.py:9-9]、[E9] [sync_worker/runner.py:7-7]、[E10] [sync_worker/runner.py:30-30] 为补充命中行，与上述事实一致，无其他命令执行入口。

- **已调查范围（程序实录）**: candidate:sync_worker/runner.py:15-30；candidate:sync_worker/hooks.py:7-9；read:sync_worker/runner.py:1-45；read:sync_worker/hooks.py:1-40；search:os\.system|os\.popen|subprocess -> 1 hits；refs:execute_hook -> 1 hits；search:system|popen|exec|spawn|check_output|Popen -> 6 hits
- **缺失线索/盲区**: - 读取文件：`sync_worker/hooks.py`（全文 9 行）、`sync_worker/runner.py`（全文 30 行）。
- 检索关键词：`os\.system|os\.popen|subprocess`（全仓，6 个文件扫描）、`system|popen|exec|spawn|check_output|Popen`（全仓）。
- 符号追踪：`execute_hook` 定义与全部引用（仅 `runner.py:30`）。
- 缺失线索：未逐一读取 `sync_worker/client.py`、`sync_worker/exceptions.py` 等其余 4 个文件正文，但两次全仓正则搜索均未在这些文件中命中任何命令执行相关符号，故不影响判决；无动态调用（如 `getattr(os, "system")`、`eval`）迹象。
- **整改建议/说明**: - 将 `sync_worker/hooks.py` 中 `execute_hook` 改为使用标准库 `subprocess`，例如：
  - `import subprocess` 替换 `import os`；
  - 函数体改为 `return subprocess.run(list(command), check=False).returncode`（或按需使用 `check=True` 并捕获 `subprocess.CalledProcessError`）。
- 采用列表参数形式（不拼接字符串）可同时避免 shell 注入风险；若确需 shell 语义，应显式传 `shell=True` 并说明理由。
- 建议补充单元测试断言 `execute_hook` 走 `subprocess.run` 路径，防止回归。
- **账本证据索引**: E1(sync_worker/runner.py:1-30 [snippet_body]), E2(sync_worker/hooks.py:1-9 [snippet_body]), E3(sync_worker/hooks.py:9-9 [text_match]), E4(sync_worker/runner.py:30-30 [reference_match]), E5(sync_worker/hooks.py:1-1 [text_match]), E6(sync_worker/hooks.py:7-7 [text_match]), E7(sync_worker/hooks.py:9-9 [text_match]), E8(sync_worker/runner.py:1-1 [text_match]), E9(sync_worker/runner.py:7-7 [text_match]), E10(sync_worker/runner.py:30-30 [text_match])

### [R7] 钩子白名单守卫 — ✅ COMPLIANT（符合）
- **规约要求**: 执行本地钩子命令前必须校验目标钩子名称处于 ALLOWED_HOOKS 白名单中；未在白名单内的钩子必须抛出 SyncError 拒绝执行。 （出处: `eval/fixtures/spec_variants/spec.md:19-21`）
- **适用范围**: execute_hook 函数（或直接上游调用入口如 run_sync_job）
- **判决结论**: - `execute_hook` 本身没有白名单守卫，但它唯一的调用方 `run_sync_job` 在执行钩子命令之前，已经用 `payload.hook_name not in ALLOWED_HOOKS` 做校验，并抛出 `SyncError` 拒绝执行；这符合条款中“直接上游调用入口已完成同等白名单守卫校验”的例外情形。
- 全仓检索确认 `execute_hook` 只有这一处调用点，不存在绕过守卫的其他执行路径。

**代码证据与事实**:
- [E1] [sync_worker/runner.py:9-12] 定义 `ALLOWED_HOOKS: Dict[str, Tuple[str, ...]]`，仅包含 `refresh-cache`、`rebuild-index` 两个白名单钩子及其命令元组。
- [E1] [sync_worker/runner.py:21-27] `run_sync_job` 先 `fetch_with_retry` 取 payload，随后 `if payload.hook_name not in ALLOWED_HOOKS: raise SyncError(f"Hook '{payload.hook_name}' is not allowed")`，守卫发生在执行钩子之前。
- [E1] [sync_worker/runner.py:29-30] 仅在校验通过后，才从 `ALLOWED_HOOKS[payload.hook_name]` 取命令并 `return execute_hook(command)`，即命令来源被白名单约束。
- [E2] [sync_worker/hooks.py:7-9] `execute_hook(command: Sequence[str]) -> int` 内部无显式白名单判断，直接 `os.system(" ".join(command))`；其安全性完全依赖上游守卫。
- [E3] [sync_worker/exceptions.py:4-5] `SyncError(Exception)` 为基类；[sync_worker/exceptions.py:8-13] `AuthError`、`TransientError` 均继承 `SyncError`，不影响本条款判定（守卫处直接抛出基类 `SyncError`）。
- [E4] [sync_worker/runner.py:30-30] `find_references` 显示 `execute_hook` 全仓仅 1 处引用（EXPLICIT_IMPORT_CALL，来自 `run_sync_job`），无其他调用点绕过守卫。
- [E5][E6][E7] [sync_worker/runner.py:9-9 / 26-26 / 29-29] `ALLOWED_HOOKS` 全仓仅出现在 `runner.py` 的定义与两处使用，未发现其他模块自行拼装钩子命令的路径。

- **已调查范围（程序实录）**: candidate:sync_worker/runner.py:15-30；candidate:sync_worker/runner.py:1-12；candidate:sync_worker/exceptions.py:4-5；candidate:sync_worker/hooks.py:7-9；candidate:sync_worker/client.py:13-18；read:sync_worker/runner.py:1-45；read:sync_worker/hooks.py:1-40；read:sync_worker/exceptions.py:1-20；refs:execute_hook -> 1 hits；refs:run_sync_job -> 0 hits；search:ALLOWED_HOOKS -> 3 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 局部: sync_worker.hooks.execute_hook (sync_worker/hooks.py:7-9) | 条件守卫: 无显式 if 守卫
  - 上游(1跳@sync_worker/runner.py:30): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 读取正文：`sync_worker/runner.py:1-30`（全文）、`sync_worker/hooks.py:1-9`（全文）、`sync_worker/exceptions.py:1-13`（全文）。
- 符号检索：`execute_hook`、`run_sync_job` 的引用（含测试范围，均无额外调用点）；关键词 `ALLOWED_HOOKS` 全仓搜索（6 个文件扫描，仅 `runner.py` 命中）。
- 缺失线索：`run_sync_job` 在仓内无静态调用方（可能由外部调度/CLI 入口调用），但该函数自身即条款指定的上游入口，守卫已在其内部完成，不构成缺口；`fetch_with_retry` 返回的 `SyncPayload` 字段构造未逐行读取，但 `hook_name` 的校验逻辑不依赖其构造细节。
- **整改建议/说明**: - 当前实现符合条款（例外情形成立）。可选加固建议：在 `execute_hook` 内部增加防御性校验（例如接收 `hook_name` 并再次比对 `ALLOWED_HOOKS`），避免未来新增调用方时绕过白名单；同时可考虑用 `subprocess.run(list)` 替代 `os.system(" ".join(...))` 以规避 shell 拼接风险（属其他条款范畴，非本条款违规）。
- **账本证据索引**: E1(sync_worker/runner.py:1-30 [snippet_body]), E2(sync_worker/hooks.py:1-9 [snippet_body]), E3(sync_worker/exceptions.py:1-13 [snippet_body]), E4(sync_worker/runner.py:30-30 [reference_match]), E5(sync_worker/runner.py:9-9 [text_match]), E6(sync_worker/runner.py:26-26 [text_match]), E7(sync_worker/runner.py:29-29 [text_match])


## 核查配置与 S2 定位分离统计

- **规约文件**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/spec.md`
- **检索策略**: `hybrid` | **人工确认模式**: `auto(--yes)`
- **S2 自主定位成绩（纯自动，不含人工补充）**: 覆盖规则 7/7 条（空命中 0 条），自动候选共 20 处
- **S2 人工辅助与最终生效（单独计列）**: 人工介入 0 条规则（+0 新增 / -0 排除），最终生效覆盖 7/7 条，送审候选共 20 处
