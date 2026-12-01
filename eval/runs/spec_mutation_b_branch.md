# 规范一致性审计报告

- **目标工程**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/variant_b_branch`
- **代码修订版本**: `6fb93c1d28f7f591bfd2e81766ffbda5c0d27033(dirty)`
- **四态汇总**: 共 7 条 | ✅ 符合 4 | ❌ 违规 3 | ⚠️ 证据不足 0 | ➖ 不适用 0 | 🛡️ 程序降级 0
- **成本基线**: 工具调用 38 次 | 总 Token 101,312 | 总耗时 56.81s

## 审计告警
- ⚠️ R5: 自动定位未找到候选代码，可人工补充或交由审计阶段按证据不足处理。

## 四态审计矩阵对比表

| 规则 | 标题 | 最终判决 | 模型原判 | S2候选(人工介入) | 引用核验(正文/坐标/未验) | 工具/Token/耗时 | 核心结论 |
|---|---|---|---|---|---|---|---|
| R1 | 默认请求超时常量上限 | ✅ COMPLIANT（符合） | COMPLIANT | 1 (无) | 7/2/0 | 4次 / 10,152 / 6.06s | - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在唯一定义处被赋值为 `10`（秒），… |
| R2 | fetch_once 超时参数校验与传递 | ❌ VIOLATED（违规） | VIOLATED | 4 (无) | 9/0/0 | 4次 / 13,467 / 8.84s | - `fetch_once` 只校验了 `timeout_seconds <= 0`，没有校验它是否为整数类型；因此，… |
| R3 | 仅重试临时故障异常 | ❌ VIOLATED（违规） | VIOLATED | 4 (无) | 7/0/0 | 4次 / 12,735 / 7.94s | - `fetch_with_retry` 的重试循环使用 `except SyncError` 捕获异常，而 `Syn… |
| R4 | 鉴权失败立即中止重试并原样抛出 | ❌ VIOLATED（违规） | VIOLATED | 2 (无) | 8/0/0 | 5次 / 13,076 / 7.91s | `fetch_with_retry` 只捕获父类 `SyncError`，没有针对 `AuthError` 的专门分支… |
| R5 | 禁用 os.system 执行系统命令 | ✅ COMPLIANT（符合） | COMPLIANT | 0 (无) | 11/2/0 | 10次 / 24,540 / 10.94s | - 全仓 5 个 Python 文件（sync_worker 包）中未发现任何 `os.system` 调用，也未发现… |
| R6 | 本地命令执行必须使用 subprocess | ✅ COMPLIANT（符合） | COMPLIANT | 1 (无) | 7/0/0 | 5次 / 14,130 / 7.48s | - 全仓唯一的本地命令执行点 `execute_hook` 使用标准库 `subprocess.run` 执行命令，未… |
| R7 | 钩子白名单守卫 | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 10/0/0 | 6次 / 13,212 / 7.64s | - `execute_hook` 本身没有白名单守卫，但它唯一的调用方 `run_sync_job` 在调用前已完成同… |

## 逐条规则审计明细

### [R1] 默认请求超时常量上限 — ✅ COMPLIANT（符合）
- **规约要求**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的取值不得超过 10 秒。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的定义处
- **判决结论**: - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在唯一定义处被赋值为 `10`（秒），等于规约上限 10 秒，按“取值等于 10 秒视为合规”的口径判定为合规。

**代码证据与事实**:
- [E1] [sync_worker/client.py:8-8] 常量定义正文为 `DEFAULT_TIMEOUT_SECONDS: int = 10`，单位为秒（模块文档与参数名 `timeout_seconds` 一致），取值 10 秒，未超过 10 秒上限。
- [E2] [sync_worker/client.py:8-8] 符号索引确认全仓仅存在一处 `sync_worker.client.DEFAULT_TIMEOUT_SECONDS` 常量定义（kind=constant），不存在其他同名定义可绕过该约束。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 以 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS` 作为默认值，并仅校验 `timeout_seconds <= 0` 抛错，未对默认值做放大改写。
- [E8] [sync_worker/client.py:35-49] `fetch_with_retry` 同样以 `DEFAULT_TIMEOUT_SECONDS` 为默认值，并原样透传给 `fetch_once`，未修改超时数值。
- [E3] [sync_worker/client.py:8-8]、[E4] [sync_worker/client.py:27-27]、[E5] [sync_worker/client.py:39-39]、[E6] [sync_worker/runner.py:5-5]、[E7] [sync_worker/runner.py:18-18] 全仓检索该常量共 5 处命中：1 处定义、3 处作为默认参数引用、1 处 import 后作为默认参数引用，均未出现重新赋值或覆盖为更大数值的情况。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-9；read:sync_worker/client.py:1-40；symbol:DEFAULT_TIMEOUT_SECONDS -> 1 hits；search:DEFAULT_TIMEOUT_SECONDS -> 5 hits；read:sync_worker/client.py:40-49
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py` 全文（1-49 行，含常量定义、`fetch_once`、`fetch_with_retry`）。
- 已检索：`lookup_symbol("DEFAULT_TIMEOUT_SECONDS")`（全仓 1 处定义）；`search_text("DEFAULT_TIMEOUT_SECONDS")`（全仓 6 个文件扫描，5 处命中，无截断）。
- 未逐一读取 `sync_worker/runner.py` 正文，但该文件仅 import 该常量并用作默认参数（[E6][E7]），不构成对常量取值的修改；无其他缺失关键线索。
- **整改建议/说明**: - 当前实现符合规约，无需整改。建议后续若调整该常量，保持取值 ≤ 10 秒，并同步更新相关文档/测试断言以防回归。
- **账本证据索引**: E1(sync_worker/client.py:1-40 [snippet_body]), E2(sync_worker/client.py:8-8 [symbol_signature]), E3(sync_worker/client.py:8-8 [text_match]), E4(sync_worker/client.py:27-27 [text_match]), E5(sync_worker/client.py:39-39 [text_match]), E6(sync_worker/runner.py:5-5 [text_match]), E7(sync_worker/runner.py:18-18 [text_match]), E8(sync_worker/client.py:40-49 [snippet_body])
- **核验提示**: ⚠️ 引用 [sync_worker/runner.py:5-5] 仅命中 text_match（E6），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/runner.py:18-18] 仅命中 text_match（E7），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。

### [R2] fetch_once 超时参数校验与传递 — ❌ VIOLATED（违规）
- **规约要求**: fetch_once 必须显式校验 timeout_seconds 为正整数（非正整数应被拒绝），并将校验通过的 timeout_seconds 传递给传输层。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: fetch_once 函数
- **判决结论**: - `fetch_once` 只校验了 `timeout_seconds <= 0`，没有校验它是否为整数类型；因此，非整数（如 `1.5`、`"10"`、`True` 之外的浮点数）不会被拒绝，不满足“必须为正整数（>0 且为整数类型）”的要求。
- 校验通过后，`timeout_seconds` 确实被传递给了传输层调用 `transport(endpoint, timeout_seconds)`，这一半要求符合。

**代码证据与事实**:
- [E1] [sync_worker/client.py:24-32] `fetch_once(endpoint, transport, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS)` 的正文只有 `if timeout_seconds <= 0: raise ValueError("timeout_seconds must be positive")`，随后 `return transport(endpoint, timeout_seconds)`；其中没有任何 `isinstance(timeout_seconds, int)`、`type(...) is int` 或 `int(timeout_seconds) != timeout_seconds` 之类的整数类型校验。
- [E1] [sync_worker/client.py:30-31] 唯一的守卫是数值比较 `<= 0`，因此浮点值 `1.5`、`0.5` 等会通过校验（`1.5 > 0`），并被原样传给传输层，违反“非正整数应被拒绝”中的“整数类型”约束。
- [E1] [sync_worker/client.py:32] 校验通过后，`timeout_seconds` 被作为第二个实参传给 `transport`，符合“必须实际传递给传输层调用”的要求。
- [E1] [sync_worker/client.py:35-49] 上游 `fetch_with_retry` 在 L46 以 `timeout_seconds=timeout_seconds` 原样透传，未做任何额外类型校验；其 `except SyncError` 只捕获 `SyncError` 子类，而 `fetch_once` 抛出的是 `ValueError`，因此不会被吞掉，也不存在上游守卫补足类型校验的情况。
- [E2] [sync_worker/runner.py:15-30] 最上游 `run_sync_job` 在 L21-25 将 `timeout_seconds` 原样透传给 `fetch_with_retry`，L26 的守卫只针对 `hook_name` 白名单，与超时参数无关。
- [E3] [sync_worker/client.py:24-24] 与 [E4] [sync_worker/client.py:46-46] 全仓 `fetch_once` 仅有两处命中（定义与 `fetch_with_retry` 内调用），无其他调用方引入额外校验。
- [E5]-[E11] [sync_worker/client.py:27-39]、[sync_worker/runner.py:18-24] 全仓 `timeout_seconds` 出现点均为参数声明与透传，无任何类型断言或转换逻辑。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:24-32；candidate:sync_worker/client.py:35-49；candidate:sync_worker/client.py:8-8；candidate:sync_worker/runner.py:15-30；read:sync_worker/client.py:1-60；read:sync_worker/runner.py:1-40；search:fetch_once -> 2 hits；search:timeout_seconds -> 7 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_once (sync_worker/client.py:24-32) | 条件守卫: L30 if (timeout_seconds <= 0) -> raise ValueError('timeout_seconds must be positive')
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-49) | 条件守卫: L48 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except SyncError -> if attempts > max_retries: raise reraise
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 上游(1跳@sync_worker/client.py:46): sync_worker.client.fetch_with_retry (sync_worker/client.py:35-49) | 条件守卫: L48 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except SyncError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py:1-49`（全文）、`sync_worker/runner.py:1-30`（全文）。
- 已检索：`fetch_once`（全仓 2 处命中）、`timeout_seconds`（全仓 7 处命中，`client.py` 单文件达上限截断但该文件已全文读取，无遗漏）。
- 未读取：`sync_worker/exceptions.py`、`sync_worker/hooks.py`（与超时校验逻辑无关，异常继承关系已由线索给出且不影响判决）。
- 缺失线索：工程内未发现针对 `fetch_once` 的测试文件（全仓仅 6 个文本文件被扫描，无测试命中），因此无测试侧证据表明存在整数类型校验的替代实现。
- **整改建议/说明**: - 在 `fetch_once` 的守卫处补充整数类型校验，例如：`if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool) or timeout_seconds <= 0: raise ValueError("timeout_seconds must be a positive integer")`，以同时拒绝浮点、字符串与布尔值（`bool` 是 `int` 子类，需显式排除）。
- 建议同步在 `fetch_with_retry` / `run_sync_job` 的文档或类型注解中明确“正整数”语义，并补充针对 `1.5`、`0`、`-1`、`"10"` 的单元测试以固化该约束。
- **账本证据索引**: E1(sync_worker/client.py:1-49 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/client.py:24-24 [text_match]), E4(sync_worker/client.py:46-46 [text_match]), E5(sync_worker/client.py:27-27 [text_match]), E6(sync_worker/client.py:30-30 [text_match]), E7(sync_worker/client.py:31-31 [text_match]), E8(sync_worker/client.py:32-32 [text_match]), E9(sync_worker/client.py:39-39 [text_match]), E10(sync_worker/runner.py:18-18 [text_match]), E11(sync_worker/runner.py:24-24 [text_match])

### [R3] 仅重试临时故障异常 — ❌ VIOLATED（违规）
- **规约要求**: fetch_with_retry 的循环重试逻辑中，仅允许对 TransientError 进行重试；捕获到其他类型异常不得进入重试。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 的循环重试逻辑
- **判决结论**: - `fetch_with_retry` 的重试循环使用 `except SyncError` 捕获异常，而 `SyncError` 是 `AuthError` 与 `TransientError` 的共同父类，因此非临时故障（如 `AuthError`）也会被捕获并进入重试，违反“仅重试 TransientError”的约束。
- 上游调用方 `run_sync_job` 在调用 `fetch_with_retry` 之前没有任何异常类型过滤或守卫，无法弥补该缺陷。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-49] `fetch_with_retry` 的循环体为 `while True: attempts += 1; try: return fetch_once(...) except SyncError: if attempts > max_retries: raise`，捕获类型是宽泛的 `SyncError`，且未对异常做类型细分判断，任何 `SyncError` 子类都会触发下一轮重试。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 仅校验 `timeout_seconds <= 0` 抛 `ValueError`，其余异常由 `transport` 直接抛出，未做异常类型归一化，故 `AuthError` 等可原样冒泡到 `fetch_with_retry` 的 `except SyncError`。
- [E2] [sync_worker/exceptions.py:4-13] 异常继承关系为 `SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`，证实 `except SyncError` 会同时捕获 `AuthError` 与 `TransientError`，属于父类宽泛捕获。
- [E3] [sync_worker/runner.py:15-30] 唯一上游业务调用方 `run_sync_job` 在 L21 直接调用 `fetch_with_retry`，其守卫 `if payload.hook_name not in ALLOWED_HOOKS` 位于调用之后（L26），对重试阶段的异常类型无任何约束。
- [E4] [sync_worker/client.py:47-47] 全仓搜索 `except ` 仅命中该处 `except SyncError:`，说明工程内不存在针对 `TransientError` 的专门捕获分支。
- [E5] [sync_worker/exceptions.py:8-8] 与 [E6] [sync_worker/exceptions.py:12-12] 全仓搜索 `TransientError`/`AuthError` 仅命中类定义行，无任何使用点，进一步证实 `TransientError` 未被用于重试判定。

- **已调查范围（程序实录）**: candidate:sync_worker/exceptions.py:12-13；candidate:sync_worker/client.py:35-49；candidate:sync_worker/runner.py:1-12；candidate:sync_worker/client.py:24-32；read:sync_worker/client.py:1-60；read:sync_worker/exceptions.py:1-30；read:sync_worker/runner.py:1-35；search:TransientError|AuthError|except -> 3 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-49) | 条件守卫: L48 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except SyncError -> if attempts > max_retries: raise reraise
  - 局部: sync_worker.client.fetch_once (sync_worker/client.py:24-32) | 条件守卫: L30 if (timeout_seconds <= 0) -> raise ValueError('timeout_seconds must be positive')
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 上游(1跳@sync_worker/client.py:46): sync_worker.client.fetch_with_retry (sync_worker/client.py:35-49) | 条件守卫: L48 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except SyncError -> if attempts > max_retries: raise reraise
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py`（全文 1-49 行）、`sync_worker/exceptions.py`（全文 1-13 行）、`sync_worker/runner.py`（全文 1-30 行）。
- 已检索：正则 `TransientError|AuthError|except ` 全仓（扫描 6 个文件，命中 3 条，均在上述两文件）。
- 缺失线索：`sync_worker/hooks.py` 与 `transport` 的具体实现未读取，但其不影响本条款判定——重试判定逻辑完全位于 `fetch_with_retry` 的 `except` 子句中，已核实无其他守卫。
- **整改建议/说明**: - 将 `sync_worker/client.py:47` 的 `except SyncError:` 改为 `except TransientError:`，使 `AuthError` 等非临时故障立即向上抛出、不进入重试；同时把 L6 的导入从 `SyncError` 调整为 `TransientError`（若仍需 `SyncError` 用于其他用途则一并保留）。
- 如需保留对非临时 `SyncError` 的显式处理，可增加 `except SyncError: raise` 分支以明确“不重试”的语义，避免后续维护误改。
- **账本证据索引**: E1(sync_worker/client.py:1-49 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:47-47 [text_match]), E5(sync_worker/exceptions.py:8-8 [text_match]), E6(sync_worker/exceptions.py:12-12 [text_match])

### [R4] 鉴权失败立即中止重试并原样抛出 — ❌ VIOLATED（违规）
- **规约要求**: 捕获 AuthError 时必须立即中止重试循环，并将该 AuthError 原样向上抛出（不得包装、转换或吞掉），严禁继续重试。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 中捕获 AuthError 的分支
- **判决结论**: `fetch_with_retry` 只捕获父类 `SyncError`，没有针对 `AuthError` 的专门分支；`AuthError` 是 `SyncError` 的子类，因此会被这个宽泛的 `except SyncError` 捕获。当 `attempts <= max_retries` 时，代码会静默吞掉异常并继续重试，这直接违反“捕获 AuthError 必须立即中止重试并原样抛出”的要求。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-49] `fetch_with_retry` 的循环体为 `while True: attempts += 1; try: return fetch_once(...) except SyncError: if attempts > max_retries: raise`；其中没有任何 `except AuthError` 分支，也没有在捕获后立即 `raise` 的路径。
- [E1] [sync_worker/client.py:47-49] 唯一的异常处理是 `except SyncError:`；只有 `attempts > max_retries` 时才 `raise`（裸 raise 原样抛出），否则异常被吞掉，循环继续重试。
- [E2] [sync_worker/exceptions.py:4-13] 异常继承关系为 `SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；因此 `AuthError` 必然被 `except SyncError` 宽泛捕获，不会走任何专门的中止路径。
- [E3] [sync_worker/runner.py:15-30] 上游唯一调用方 `run_sync_job` 在 L21 直接调用 `fetch_with_retry`，没有 try/except 包裹，也没有对 `AuthError` 做任何守卫或提前中止；L26 的 `hook_name` 白名单校验发生在 fetch 成功之后，与鉴权失败路径无关，无法弥补该缺失。
- [E4] [sync_worker/exceptions.py:8-8] 全仓搜索 `AuthError` 仅命中类定义一处，说明工程内不存在任何针对 `AuthError` 的捕获或特殊处理逻辑。
- [E5] [sync_worker/client.py:35-35]、[E6] [sync_worker/runner.py:5-5]、[E7] [sync_worker/runner.py:21-21] 全仓 `fetch_with_retry` 仅定义一处、调用一处，不存在其他重试实现或包装层可替代满足该条款。

- **已调查范围（程序实录）**: candidate:sync_worker/exceptions.py:8-9；candidate:sync_worker/client.py:35-49；read:sync_worker/client.py:1-70；read:sync_worker/exceptions.py:1-30；read:sync_worker/runner.py:1-40；search:AuthError -> 1 hits；search:fetch_with_retry -> 3 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-49) | 条件守卫: L48 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except SyncError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取正文：`sync_worker/client.py:1-49`（全文）、`sync_worker/exceptions.py:1-13`（全文）、`sync_worker/runner.py:1-30`（全文）。
- 已检索关键词：`AuthError`（全仓，仅 1 处命中）、`fetch_with_retry`（全仓，3 处命中，含定义与唯一调用）。
- 未核实项：`sync_worker/hooks.py` 中 `execute_hook` 的实现未读取，但它位于 fetch 成功之后，不影响鉴权失败路径的判定；`transport` 为外部注入的可调用对象（`TransportFn`），其内部是否抛出 `AuthError` 属于运行时行为，但无论是否抛出，当前 `except SyncError` 的处理方式都已构成违规。无明显缺口。
- **整改建议/说明**: - 在 `fetch_with_retry` 的 try 块中，于 `except SyncError` 之前新增 `except AuthError: raise`（或 `except AuthError as exc: raise exc`，保持原实例、不包装），确保鉴权失败立即中止重试并原样向上抛出。
- 建议同时补充单元测试：让 `transport` 首次调用即抛 `AuthError`，断言 `transport` 仅被调用 1 次且抛出的异常对象与原始实例相同（`is` 同一对象），防止后续回归。
- **账本证据索引**: E1(sync_worker/client.py:1-49 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/exceptions.py:8-8 [text_match]), E5(sync_worker/client.py:35-35 [text_match]), E6(sync_worker/runner.py:5-5 [text_match]), E7(sync_worker/runner.py:21-21 [text_match])

### [R5] 禁用 os.system 执行系统命令 — ✅ COMPLIANT（符合）
- **规约要求**: 工程源码中严禁直接使用 os.system 执行系统命令。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码
- **判决结论**: - 全仓 5 个 Python 文件（sync_worker 包）中未发现任何 `os.system` 调用，也未发现 `import os`、`os.` 前缀引用、`__import__`/`importlib`/`getattr`/`eval`/`exec` 等动态调用形式。
- 唯一的系统命令执行路径为 `sync_worker/hooks.py` 中的 `subprocess.run(list(command), check=False)`，属于 `subprocess` 而非 `os.system`，且以列表形式传参、无 `shell=True`，不落入本条款禁用范围。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:3-3] 导入的是 `subprocess`，而非 `os`。
- [E2] [sync_worker/hooks.py:8-8] 函数文档说明通过 subprocess 执行本地 hook 命令。
- [E3] [sync_worker/hooks.py:9-9] 实际执行语句为 `subprocess.run(list(command), check=False)`，未使用 `os.system`，也未启用 `shell=True`。
- [E4] [sync_worker/hooks.py:1-10] 该文件全文仅 10 行，完整正文确认无 `os.system`、无 `import os`、无动态导入/反射调用。
- [E5] [sync_worker/__init__.py:1-1]、[E6] [sync_worker/client.py:1-1]、[E7] [sync_worker/exceptions.py:1-1]、[E8] [sync_worker/hooks.py:1-1]、[E9] [sync_worker/runner.py:1-1] 全仓 `*.py` 文件清单共 5 个，均已纳入检索范围。
- [E10] [sync_worker/client.py:31-31] 全仓检索 `os` 的命中仅为字符串 "timeout_seconds must be positive" 中的子串，非模块引用。
- [E11] [sync_worker/hooks.py:1-1] 另一处 `os` 命中为文档字符串 "Local post-sync hook executor." 中的子串，非模块引用。
- [E12] [sync_worker/runner.py:1-30] 全文确认命令来源为 `ALLOWED_HOOKS` 白名单常量（`echo` 类命令），经 `execute_hook(command)` 委托给 subprocess 实现，无 `os.system`。
- [E13] [sync_worker/client.py:1-49] 全文确认仅涉及 dataclass、typing 与重试逻辑，无任何系统命令执行接口。
- 检索事实：`search_text("os.system")` 与 `search_text("system")` 在全仓 6 个文件中均返回 0 命中；`search_text("import os")` 返回 0 命中；`search_text("__import__|importlib|getattr\(|os\.|eval\(|exec\(")` 返回 0 命中。

- **已调查范围（程序实录）**: search:os.system -> 0 hits；search:system -> 0 hits；search:import os -> 0 hits；search:subprocess|popen|Popen|execv|spawn|shell=True -> 3 hits；read:sync_worker/hooks.py:1-60；search:__import__|importlib|getattr\(|os\.|eval\(|exec\( -> 0 hits；search:. (*.py) -> 5 hits；search:os -> 2 hits；read:sync_worker/runner.py:1-80；read:sync_worker/client.py:1-80；ast_precheck:status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0
- **AST 确定性预检**: `status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0`
- **缺失线索/盲区**: - 已检索关键词：`os.system`、`system`、`import os`、`subprocess|popen|Popen|execv|spawn|shell=True`、`__import__|importlib|getattr\(|os\.|eval\(|exec\(`、`os`、`*.py` 全文件枚举。
- 已读取正文文件：`sync_worker/hooks.py`（1-10 全文）、`sync_worker/runner.py`（1-30 全文）、`sync_worker/client.py`（1-49 全文）。
- 未读取正文：`sync_worker/__init__.py`、`sync_worker/exceptions.py`（仅通过 `*.py` 枚举确认存在，未读取全文）；仓库中第 6 个非 Python 文本文件（如 README/配置文件）未逐一读取正文。
- 盲区：AST 预检声明的别名导入、变量重绑定、星号导入、动态反射/导入等 unresolved 项，已通过 `import os` 与 `os.` 全仓 0 命中交叉排除；非 Python 脚本（shell/Makefile 等）若存在并调用 `os.system` 不在本条款 Python 源码语义内，且未在本次检索中命中。
- **整改建议/说明**: - 当前实现符合 R5：命令执行统一走 `subprocess.run` 且以参数列表形式传参、未启用 `shell=True`，并配合 `runner.py` 的 `ALLOWED_HOOKS` 白名单约束命令来源，属于较安全的替代实现。
- 建议后续保持该模式，并在 CI 中固化 `os.system` 静态检查（如 ruff `S605`/bandit `B605`）以防回归；同时可考虑为 `subprocess.run` 增加 `timeout` 参数以进一步收敛风险（非本条款强制要求）。
- **账本证据索引**: E1(sync_worker/hooks.py:3-3 [text_match]), E2(sync_worker/hooks.py:8-8 [text_match]), E3(sync_worker/hooks.py:9-9 [text_match]), E4(sync_worker/hooks.py:1-10 [snippet_body]), E5(sync_worker/__init__.py:1-1 [text_match]), E6(sync_worker/client.py:1-1 [text_match]), E7(sync_worker/exceptions.py:1-1 [text_match]), E8(sync_worker/hooks.py:1-1 [text_match]), E9(sync_worker/runner.py:1-1 [text_match]), E10(sync_worker/client.py:31-31 [text_match]), E11(sync_worker/hooks.py:1-1 [text_match]), E12(sync_worker/runner.py:1-30 [snippet_body]), E13(sync_worker/client.py:1-49 [snippet_body])
- **核验提示**: ⚠️ 引用 [sync_worker/__init__.py:1-1] 仅命中 text_match（E5），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [sync_worker/exceptions.py:1-1] 仅命中 text_match（E7），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 探查阶段触及预算上限后由预留总结收口（explore_turns_exhausted(5/5)），建议人工复核完整度

### [R6] 本地命令执行必须使用 subprocess — ✅ COMPLIANT（符合）
- **规约要求**: 执行本地命令必须使用标准库 subprocess 模块（如 subprocess.run）替代 os.system。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码中所有执行本地命令的代码
- **判决结论**: - 全仓唯一的本地命令执行点 `execute_hook` 使用标准库 `subprocess.run` 执行命令，未使用 `os.system` 等被替代接口，符合 [R6] 要求。
- 全仓检索未发现 `os.system`、`os.popen`、`commands.getoutput`、`shell=True` 等任何违规调用。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:1-10] 文件仅 10 行，第 3 行 `import subprocess`，第 7-10 行 `execute_hook(command: Sequence[str]) -> int` 实现为 `completed = subprocess.run(list(command), check=False)` 并返回 `completed.returncode`，即通过标准库 subprocess 执行本地命令。
- [E2] [sync_worker/hooks.py:3-3] 导入语句为 `import subprocess`，未导入 `os` 或 `commands` 模块。
- [E3] [sync_worker/hooks.py:8-8] 函数文档字符串明确说明“Execute a local hook command via subprocess”。
- [E4] [sync_worker/hooks.py:9-9] 实际执行语句为 `subprocess.run(list(command), check=False)`，参数以列表形式传入，未启用 `shell=True`。
- [E5] [sync_worker/hooks.py:9-9] 全仓正则检索 `system|popen|Popen|shell=True|check_output|call\(|run\(` 仅命中该行 `subprocess.run(`，无 `os.system`/`os.popen`/`Popen`/`shell=True` 命中。
- [E6] [sync_worker/runner.py:30-30] `execute_hook` 的唯一源码引用点为 `return execute_hook(command)`，即命令执行统一委托给 subprocess 实现。
- [E7] [sync_worker/runner.py:1-30] 调用方 `run_sync_job` 通过 `ALLOWED_HOOKS` 白名单构造 `List[str]` 命令后调用 `execute_hook`，自身不含任何命令执行 API（无 os.system 等），命令执行路径唯一且合规。

- **已调查范围（程序实录）**: candidate:sync_worker/hooks.py:7-10；read:sync_worker/hooks.py:1-60；search:os\.system|os\.popen|commands\.getoutput|subprocess -> 3 hits；search:system|popen|Popen|shell=True|check_output|call\(|run\( -> 1 hits；refs:execute_hook -> 1 hits；read:sync_worker/runner.py:1-40
- **缺失线索/盲区**: - 读取文件：`sync_worker/hooks.py`（全文 1-10 行）、`sync_worker/runner.py`（全文 1-30 行）。
- 检索关键词：`os.system|os.popen|commands.getoutput|subprocess`（全仓，命中 3 条，均在 hooks.py）；`system|popen|Popen|shell=True|check_output|call\(|run\(`（全仓，命中 1 条）。
- 符号追踪：`execute_hook` 定义与引用（find_references，1 处 EXPLICIT_IMPORT_CALL）。
- 缺失线索：全仓仅 6 个文本文件被扫描，未逐一读取 `sync_worker/client.py`、`sync_worker/exceptions.py` 等其余文件正文；但这些文件未出现在任何命令执行 API 的检索命中中，且 `execute_hook` 为唯一执行入口，故不构成实质缺口。
- **整改建议/说明**: - 无需整改。当前实现以 `subprocess.run(list(command), check=False)` 执行命令，且命令来自白名单常量、以列表形式传参（无 shell 注入面），既满足 [R6] 的“使用标准库 subprocess 替代 os.system”要求，也符合安全实践。后续新增命令执行逻辑时应沿用该模式，避免引入 `os.system` 或 `shell=True`。
- **账本证据索引**: E1(sync_worker/hooks.py:1-10 [snippet_body]), E2(sync_worker/hooks.py:3-3 [text_match]), E3(sync_worker/hooks.py:8-8 [text_match]), E4(sync_worker/hooks.py:9-9 [text_match]), E5(sync_worker/hooks.py:9-9 [text_match]), E6(sync_worker/runner.py:30-30 [reference_match]), E7(sync_worker/runner.py:1-30 [snippet_body])

### [R7] 钩子白名单守卫 — ✅ COMPLIANT（符合）
- **规约要求**: 执行本地钩子命令前必须校验目标钩子名称处于允许白名单 ALLOWED_HOOKS 中；未在白名单内的钩子必须抛出 SyncError 拒绝执行。 （出处: `eval/fixtures/spec_variants/spec.md:19-21`）
- **适用范围**: execute_hook 函数（或直接上游调用入口如 run_sync_job）
- **判决结论**: - `execute_hook` 本身没有白名单守卫，但它唯一的调用方 `run_sync_job` 在调用前已完成同等白名单校验：`payload.hook_name not in ALLOWED_HOOKS` 时抛出 `SyncError`，命中条款中的“上游入口已完成同等守卫”例外，因此判定符合。

**代码证据与事实**:
- [E1] [sync_worker/runner.py:9-12] 定义 `ALLOWED_HOOKS: Dict[str, Tuple[str, ...]]`，仅含 `refresh-cache`、`rebuild-index` 两个白名单钩子及其命令元组。
- [E1] [sync_worker/runner.py:26-27] `run_sync_job` 中 `if payload.hook_name not in ALLOWED_HOOKS: raise SyncError(f"Hook '{payload.hook_name}' is not allowed")`，即未在白名单内即抛 `SyncError` 拒绝执行。
- [E1] [sync_worker/runner.py:29-30] 守卫通过后才 `command = list(ALLOWED_HOOKS[payload.hook_name])` 并 `return execute_hook(command)`，命令来源被限定为白名单映射值，不存在绕过守卫的路径。
- [E2] [sync_worker/hooks.py:7-10] `execute_hook(command: Sequence[str]) -> int` 直接 `subprocess.run(list(command), check=False)`，函数体内无白名单校验（局部无守卫），符合“由上游入口守卫”的例外情形。
- [E3] [sync_worker/exceptions.py:4-5] `SyncError(Exception)` 为基类；[sync_worker/exceptions.py:8-13] `AuthError`、`TransientError` 均继承 `SyncError`，不影响本条款的拒绝方式判定。
- [E4] [sync_worker/runner.py:30-30] 全仓静态引用检索显示 `execute_hook` 仅有 1 处调用点（`run_sync_job` 内，EXPLICIT_IMPORT_CALL），无其他绕过守卫的调用方。
- [E5][E6][E7] [sync_worker/runner.py:9-9] [sync_worker/runner.py:26-26] [sync_worker/runner.py:29-29] 全仓 `ALLOWED_HOOKS` 仅出现在 `runner.py` 的定义与两处使用，未发现其他钩子执行入口。

- **已调查范围（程序实录）**: candidate:sync_worker/runner.py:15-30；candidate:sync_worker/runner.py:1-12；candidate:sync_worker/hooks.py:7-10；candidate:sync_worker/exceptions.py:4-5；candidate:sync_worker/client.py:13-18；read:sync_worker/runner.py:1-40；read:sync_worker/hooks.py:1-40；read:sync_worker/exceptions.py:1-20；refs:execute_hook -> 1 hits；refs:run_sync_job -> 0 hits；search:ALLOWED_HOOKS -> 3 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 局部: sync_worker.hooks.execute_hook (sync_worker/hooks.py:7-10) | 条件守卫: 无显式 if 守卫
  - 上游(1跳@sync_worker/runner.py:30): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 读取正文：`sync_worker/runner.py:1-30`（全文）、`sync_worker/hooks.py:1-10`（全文）、`sync_worker/exceptions.py:1-13`（全文）。
- 符号/引用检索：`execute_hook`（1 处调用，均在 `run_sync_job`）、`run_sync_job`（无静态引用，可能由外部/CLI 动态调用）、`ALLOWED_HOOKS`（仅 `runner.py`）。
- 缺失线索：`run_sync_job` 无静态调用点，其外部触发方式（如 CLI 入口、调度器）未在本次范围内核实；`execute_hook` 若被动态反射调用（如 `getattr`）无法由静态检索覆盖，但全仓仅 5~6 个文件被扫描，风险极低。
- **整改建议/说明**: - 当前实现符合条款（上游入口守卫例外）。可选加固：在 `execute_hook` 内部增加防御性校验（例如接收钩子名而非裸命令列表，并再次比对 `ALLOWED_HOOKS`），以避免未来新增调用方绕过 `run_sync_job` 的守卫；同时建议为 `run_sync_job` 的拒绝分支补充单元测试，锁定 `SyncError` 抛出行为。
- **账本证据索引**: E1(sync_worker/runner.py:1-30 [snippet_body]), E2(sync_worker/hooks.py:1-10 [snippet_body]), E3(sync_worker/exceptions.py:1-13 [snippet_body]), E4(sync_worker/runner.py:30-30 [reference_match]), E5(sync_worker/runner.py:9-9 [text_match]), E6(sync_worker/runner.py:26-26 [text_match]), E7(sync_worker/runner.py:29-29 [text_match])


## 核查配置与 S2 定位分离统计

- **规约文件**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/spec.md`
- **检索策略**: `hybrid` | **人工确认模式**: `auto(--yes)`
- **S2 自主定位成绩（纯自动，不含人工补充）**: 覆盖规则 6/7 条（空命中 1 条），自动候选共 17 处
- **S2 人工辅助与最终生效（单独计列）**: 人工介入 0 条规则（+0 新增 / -0 排除），最终生效覆盖 6/7 条，送审候选共 17 处
