# 规范一致性审计报告

- **目标工程**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/variant_a_numeric`
- **代码修订版本**: `6fb93c1d28f7f591bfd2e81766ffbda5c0d27033(dirty)`
- **四态汇总**: 共 7 条 | ✅ 符合 5 | ❌ 违规 2 | ⚠️ 证据不足 0 | ➖ 不适用 0 | 🛡️ 程序降级 0
- **成本基线**: 工具调用 39 次 | 总 Token 105,578 | 总耗时 55.50s

## 审计告警
- ⚠️ R5: 自动定位未找到候选代码，可人工补充或交由审计阶段按证据不足处理。

## 四态审计矩阵对比表

| 规则 | 标题 | 最终判决 | 模型原判 | S2候选(人工介入) | 引用核验(正文/坐标/未验) | 工具/Token/耗时 | 核心结论 |
|---|---|---|---|---|---|---|---|
| R1 | 默认请求超时常量上限 | ❌ VIOLATED（违规） | VIOLATED | 2 (无) | 10/0/0 | 4次 / 11,588 / 7.50s | - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在 `sync_worker/clie… |
| R2 | fetch_once 超时参数校验与传递 | ❌ VIOLATED（违规） | VIOLATED | 4 (无) | 13/0/0 | 6次 / 19,643 / 9.84s | - `fetch_once` 只做了 `timeout_seconds <= 0` 的数值下界校验，未校验“整数类型”… |
| R3 | 仅对 TransientError 重试 | ✅ COMPLIANT（符合） | COMPLIANT | 4 (无) | 8/0/0 | 5次 / 13,481 / 7.22s | - `fetch_with_retry` 的重试循环只捕获 `TransientError` 并继续循环重试；`Aut… |
| R4 | AuthError 立即中止重试并原样抛出 | ✅ COMPLIANT（符合） | COMPLIANT | 3 (无) | 9/0/0 | 5次 / 13,519 / 7.61s | - `fetch_with_retry` 在 `except AuthError:` 分支中直接执行裸 `raise`… |
| R5 | 禁用 os.system 执行系统命令 | ✅ COMPLIANT（符合） | COMPLIANT | 0 (无) | 7/0/0 | 8次 / 20,302 / 9.38s | 全仓检索未发现任何 `os.system` 调用，也未发现 `import os` 或 `os` 模块的任何引用；工程… |
| R6 | 本地命令执行须使用 subprocess | ✅ COMPLIANT（符合） | COMPLIANT | 1 (无) | 6/0/0 | 5次 / 13,818 / 6.75s | - 全仓唯一的本地命令执行点 `execute_hook` 使用标准库 `subprocess.run` 执行命令，未… |
| R7 | 钩子白名单守卫 | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 11/0/0 | 6次 / 13,227 / 7.20s | - `execute_hook` 本身没有白名单守卫，但它唯一的调用方 `run_sync_job` 在调用前已用 `… |

## 逐条规则审计明细

### [R1] 默认请求超时常量上限 — ❌ VIOLATED（违规）
- **规约要求**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的取值必须小于或等于 10 秒。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的定义处
- **判决结论**: - 客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 在 `sync_worker/client.py` 中被定义为 `30`（秒），超过规约上限 10 秒，明确违反 [R1]。
- 该常量是唯一默认超时来源，被 `fetch_once`、`fetch_with_retry` 与 `run_sync_job` 直接用作默认参数，无任何上游守卫或换算逻辑将其压到 10 秒以内。

**代码证据与事实**:
- [E1] [sync_worker/client.py:8-8] 常量定义处为 `DEFAULT_TIMEOUT_SECONDS: int = 30`，单位为秒（同文件 `timeout_seconds` 参数直接透传给 transport），30 > 10，违反“不得超过 10 秒”。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 以 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS` 作为默认值，仅校验 `timeout_seconds <= 0` 抛错，未对上限做任何裁剪或校验。
- [E1] [sync_worker/client.py:35-40] `fetch_with_retry` 同样以 `DEFAULT_TIMEOUT_SECONDS` 作为默认超时参数。
- [E8] [sync_worker/client.py:40-51] 重试循环将 `timeout_seconds` 原样传给 `fetch_once`，未做任何上限收敛。
- [E2] [sync_worker/runner.py:15-25] `run_sync_job` 默认参数为 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS`，并原样传入 `fetch_with_retry`，说明默认 30 秒会实际生效于业务调用链。
- [E3] [sync_worker/client.py:8-8]、[E4] [sync_worker/client.py:27-27]、[E5] [sync_worker/client.py:39-39]、[E6] [sync_worker/runner.py:5-5]、[E7] [sync_worker/runner.py:18-18] 全仓检索 `DEFAULT_TIMEOUT_SECONDS` 仅 5 处命中，均指向同一常量定义与其默认参数引用，不存在其他覆盖定义或更小的替代常量。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-9；candidate:sync_worker/runner.py:15-30；read:sync_worker/client.py:1-40；read:sync_worker/runner.py:1-40；search:DEFAULT_TIMEOUT_SECONDS -> 5 hits；read:sync_worker/client.py:40-51
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py` 全文（1-51 行）、`sync_worker/runner.py` 全文（1-30 行）。
- 已检索关键词：`DEFAULT_TIMEOUT_SECONDS`（全仓，6 个文件扫描，5 处命中，无截断）。
- 未核实：`sync_worker/hooks.py`、`sync_worker/exceptions.py` 未读取，但二者与超时常量定义无关；未发现外部配置（如环境变量、配置文件）覆盖该常量的线索，故不影响判决。
- **整改建议/说明**: - 将 `sync_worker/client.py:8` 的 `DEFAULT_TIMEOUT_SECONDS` 由 `30` 调整为不超过 `10` 的值（例如 `10`，规约允许等于 10）。
- 建议在 `fetch_once` 中补充上限校验（如 `timeout_seconds > MAX_TIMEOUT_SECONDS` 时抛 `ValueError` 或裁剪），避免调用方显式传入超限值绕过默认值约束；同时可补充单元测试断言默认超时 ≤ 10 秒，防止回归。
- **账本证据索引**: E1(sync_worker/client.py:1-40 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/client.py:8-8 [text_match]), E4(sync_worker/client.py:27-27 [text_match]), E5(sync_worker/client.py:39-39 [text_match]), E6(sync_worker/runner.py:5-5 [text_match]), E7(sync_worker/runner.py:18-18 [text_match]), E8(sync_worker/client.py:40-51 [snippet_body])

### [R2] fetch_once 超时参数校验与传递 — ❌ VIOLATED（违规）
- **规约要求**: fetch_once 必须显式校验 timeout_seconds 为正整数（非正整数应被拒绝），并将校验通过的 timeout_seconds 传递给传输层。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: fetch_once 函数
- **判决结论**: - `fetch_once` 只做了 `timeout_seconds <= 0` 的数值下界校验，未校验“整数类型”，因此非整数（如 `1.5`、`True`、`"30"` 中可比较者）不会被拒绝，不满足“必须为正整数（>0 且为整数类型）”的约束。
- 校验通过后确实把 `timeout_seconds` 传给了传输层 `transport(endpoint, timeout_seconds)`，这一半要求符合；但类型校验缺失构成实质违规。

**代码证据与事实**:
- [E1] [sync_worker/client.py:24-32] `fetch_once(endpoint, transport, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS)` 的完整实现：L30 `if timeout_seconds <= 0:` → L31 `raise ValueError("timeout_seconds must be positive")`，L32 `return transport(endpoint, timeout_seconds)`。可见仅有 `<= 0` 的数值守卫，无 `isinstance(timeout_seconds, int)` 或等价整数类型检查。
- [E1] [sync_worker/client.py:8-8] `DEFAULT_TIMEOUT_SECONDS: int = 30`，默认值为正整数，默认路径合规。
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 在 L46 以 `timeout_seconds=timeout_seconds` 原样透传给 `fetch_once`，未做任何额外类型校验或转换，因此上游不会补上类型守卫。
- [E2] [sync_worker/runner.py:15-30] `run_sync_job` 在 L21-25 以 `timeout_seconds=timeout_seconds` 透传给 `fetch_with_retry`；L26 的守卫只针对 `payload.hook_name not in ALLOWED_HOOKS`，与 timeout 校验无关，不构成上游类型守卫。
- [E3] [sync_worker/client.py:24-24] 与 [E4] [sync_worker/client.py:46-46] 全仓 `fetch_once` 仅两处命中（定义与唯一调用点），说明不存在其他包装层替其做类型校验。
- [E5] [sync_worker/client.py:27-27]、[E6] [sync_worker/client.py:30-30]、[E7] [sync_worker/client.py:31-31]、[E8] [sync_worker/client.py:32-32]、[E9] [sync_worker/client.py:39-39]、[E10] [sync_worker/runner.py:18-18]、[E11] [sync_worker/runner.py:24-24] 全仓 `timeout_seconds` 出现点均为参数声明、`<= 0` 比较、异常消息、透传实参，无任何类型断言。
- 全仓检索 `isinstance|int\(|bool` 无任何命中，佐证工程内不存在整数类型校验代码。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:24-32；candidate:sync_worker/client.py:35-51；candidate:sync_worker/client.py:8-8；candidate:sync_worker/runner.py:15-30；read:sync_worker/client.py:1-60；read:sync_worker/runner.py:1-40；search:fetch_once -> 2 hits；search:timeout_seconds -> 7 hits；search:isinstance|int\(|bool -> 0 hits；search:fetch_once|timeout (tests/*) -> 0 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_once (sync_worker/client.py:24-32) | 条件守卫: L30 if (timeout_seconds <= 0) -> raise ValueError('timeout_seconds must be positive')
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 上游(1跳@sync_worker/client.py:46): sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取正文：`sync_worker/client.py:1-51`（含 `fetch_once`、`fetch_with_retry`、`DEFAULT_TIMEOUT_SECONDS`、`TransportFn`）、`sync_worker/runner.py:1-30`（含 `run_sync_job`、`ALLOWED_HOOKS`）。
- 已检索关键词：`fetch_once`（全仓 2 处）、`timeout_seconds`（全仓 7 处，`client.py` 单文件命中达上限但已通过整文件正文读取覆盖）、`isinstance|int\(|bool`（0 处）、`tests/*` 下 `fetch_once|timeout`（0 处，工程内无测试目录命中）。
- 缺失线索：未读取 `sync_worker/exceptions.py` 与 `sync_worker/hooks.py` 正文；但异常继承关系（`AuthError`/`TransientError` 继承 `SyncError`）与 timeout 类型校验无关，且 `fetch_once` 抛出的 `ValueError` 不被 `fetch_with_retry` 的 `except AuthError/TransientError` 捕获，会直接向上传播，不影响本判决。工程内未发现测试用例，无法确认是否存在外部调用方以非整数实参调用（动态调用盲区），但即便存在，也只会加重违规而非豁免。
- **整改建议/说明**: - 在 `fetch_once` 的守卫处补充整数类型校验，例如：`if not isinstance(timeout_seconds, int) or isinstance(timeout_seconds, bool) or timeout_seconds <= 0: raise ValueError("timeout_seconds must be a positive integer")`（显式排除 `bool`，因 `bool` 是 `int` 子类且 `True <= 0` 为假会被误放行）。
- 建议同时为 `fetch_once` 增加单元测试，覆盖 `0`、`-1`、`1.5`、`True`、`"30"` 等非正整数输入应被拒绝，以及合法正整数被原样传入 `transport` 的断言。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/client.py:24-24 [text_match]), E4(sync_worker/client.py:46-46 [text_match]), E5(sync_worker/client.py:27-27 [text_match]), E6(sync_worker/client.py:30-30 [text_match]), E7(sync_worker/client.py:31-31 [text_match]), E8(sync_worker/client.py:32-32 [text_match]), E9(sync_worker/client.py:39-39 [text_match]), E10(sync_worker/runner.py:18-18 [text_match]), E11(sync_worker/runner.py:24-24 [text_match])

### [R3] 仅对 TransientError 重试 — ✅ COMPLIANT（符合）
- **规约要求**: fetch_with_retry 的循环重试逻辑中，仅允许对 TransientError 进行重试；其他异常不得触发重试。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 的循环重试逻辑
- **判决结论**: - `fetch_with_retry` 的重试循环只捕获 `TransientError` 并继续循环重试；`AuthError` 被单独捕获后立即原样重抛，不触发重试；其他异常（如 `ValueError`、`SyncError` 基类异常）未被捕获，会直接向上传播，同样不触发重试。因此符合“仅对 TransientError 重试”的约束。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 使用 `while True` 循环，`attempts += 1` 后调用 `fetch_once`；`except AuthError: raise`（L47-48）立即重抛不重试；`except TransientError:`（L49）仅在 `attempts > max_retries` 时 `raise`（L50-51），否则继续下一轮循环，即仅对 TransientError 重试。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 在 `timeout_seconds <= 0` 时抛 `ValueError`，该异常不在 `fetch_with_retry` 的 except 分支中，故不会被重试。
- [E2] [sync_worker/exceptions.py:4-13] 异常层级为 `SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；`AuthError` 与 `TransientError` 是兄弟类，`except TransientError` 不会宽泛捕获 `AuthError`，且 `AuthError` 分支位于其前，捕获顺序无遮蔽问题。
- [E4] [sync_worker/client.py:6-6] 仅导入 `AuthError, TransientError`，未引入更宽泛的 `SyncError` 捕获。
- [E5] [sync_worker/client.py:47-47] 与 [E6] [sync_worker/client.py:49-49] 全仓 `except` 检索确认 `client.py` 中仅存在这两个 except 分支，无 `except Exception` 或裸 `except` 兜底重试。
- [E3] [sync_worker/runner.py:15-30] 唯一上游调用方 `run_sync_job` 在 L21 调用 `fetch_with_retry`，其 L26 的 hook 白名单校验发生在 fetch 之后，不构成对重试逻辑的额外守卫或异常吞并，不影响本条款判定。
- [E8] [sync_worker/runner.py:21-21] 静态引用检索显示 `fetch_with_retry` 仅此一处显式导入调用，无其他调用点改变重试语义。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:12-13；candidate:sync_worker/client.py:1-9；candidate:sync_worker/runner.py:1-12；read:sync_worker/client.py:1-60；read:sync_worker/exceptions.py:1-20；read:sync_worker/runner.py:1-35；search:except (sync_worker/*.py) -> 4 hits；refs:fetch_with_retry -> 1 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py`（全文 1-51）、`sync_worker/exceptions.py`（全文 1-13）、`sync_worker/runner.py`（全文 1-30）。
- 已检索：`sync_worker/*.py` 中 `except` 关键字（4 处命中，均已核实）；`fetch_with_retry` 的引用（1 处 EXPLICIT_IMPORT_CALL）。
- 缺失线索：`transport` 为外部注入的可调用对象（`TransportFn`），其内部可能抛出任意异常，但无论抛出何种异常，只要不是 `TransientError` 都不会被重试，故不影响结论；未读取 `sync_worker/hooks.py`，与本条款无关。
- **整改建议/说明**: - 当前实现已满足条款要求，无需整改。建议后续维护时保持 `AuthError` 分支位于 `TransientError` 之前（或确保二者不构成继承关系），避免新增异常类型时误将非临时故障纳入重试路径。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:6-6 [text_match]), E5(sync_worker/client.py:47-47 [text_match]), E6(sync_worker/client.py:49-49 [text_match]), E7(sync_worker/runner.py:6-6 [text_match]), E8(sync_worker/runner.py:21-21 [reference_match])

### [R4] AuthError 立即中止重试并原样抛出 — ✅ COMPLIANT（符合）
- **规约要求**: 捕获到 AuthError 时必须立即中止重试循环，并将该 AuthError 原样向上抛出（不得包装、转换或吞掉），严禁继续重试。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 中捕获 AuthError 的分支
- **判决结论**: - `fetch_with_retry` 在 `except AuthError:` 分支中直接执行裸 `raise`，未做任何包装、转换或吞掉，且该分支位于重试循环内、先于 `except TransientError` 匹配，因此捕获到 AuthError 时立即中止循环并原样向上抛出，完全符合 [R4] 要求。
- 上游调用方 `run_sync_job` 未捕获 AuthError（仅抛出 SyncError 用于 hook 白名单校验），不会拦截或改写该异常，异常可原样继续向上传播。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 完整实现：`while True` 循环内 `try: return fetch_once(...)`，`except AuthError: raise`（第 47-48 行）为裸 raise，原样重抛当前异常对象，且该分支在循环体内、无 `continue`/重试逻辑，故立即中止重试。
- [E1] [sync_worker/client.py:49-51] `except TransientError:` 分支才做 `if attempts > max_retries: raise` 的重试控制，说明重试仅针对瞬时错误，AuthError 分支不参与重试。
- [E1] [sync_worker/client.py:41-46] 函数 docstring 明确 "aborting immediately on auth errors"，与实现一致；`fetch_once` 仅做 timeout 校验后调用 transport，未捕获/包装异常。
- [E2] [sync_worker/exceptions.py:4-13] 异常继承关系：`SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；AuthError 与 TransientError 为兄弟类，不存在 AuthError 被 `except TransientError` 宽泛捕获的可能，也不存在 `except SyncError` 之类的父类宽捕获分支。
- [E3] [sync_worker/runner.py:15-30] 上游 `run_sync_job` 在 L21 调用 `fetch_with_retry`，其后仅有 L26-27 的 hook 白名单校验 `raise SyncError(...)`，未用 try/except 包裹该调用，不会吞掉或转换 AuthError。
- [E4] [sync_worker/client.py:6-6] 仅导入 `AuthError, TransientError`，无别名或替换定义。
- [E5] [sync_worker/client.py:47-47] 全仓 `AuthError` 文本命中仅 3 处（导入、except 分支、类定义），无其他捕获点。
- [E6] [sync_worker/exceptions.py:8-8] `AuthError` 类定义位置确认，无自定义 `__init__`/包装逻辑。
- [E7] [sync_worker/runner.py:21-21] `fetch_with_retry` 全仓唯一显式调用点，位于 `run_sync_job` 内。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:8-9；candidate:sync_worker/client.py:1-9；read:sync_worker/client.py:1-60；read:sync_worker/exceptions.py:1-20；read:sync_worker/runner.py:1-40；search:AuthError -> 3 hits；refs:fetch_with_retry -> 1 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py`（全文 1-51）、`sync_worker/exceptions.py`（全文 1-13）、`sync_worker/runner.py`（全文 1-30）。
- 已检索：关键字 `AuthError`（全仓 6 个文件，3 处命中）；符号引用 `fetch_with_retry`（1 处 EXPLICIT_IMPORT_CALL，无 SAME_FILE/ATTRIBUTE_ACCESS/UNRESOLVED 候选）。
- 未核实项：`sync_worker/hooks.py` 中 `execute_hook` 的实现未读取，但其位于 `fetch_with_retry` 之后执行，与 AuthError 传播路径无关；transport 为注入的可调用对象，其内部是否抛出 AuthError 属外部实现，不影响本条款对捕获分支的判定。
- 无明显缺口。
- **整改建议/说明**: - 当前实现已满足条款：AuthError 分支使用裸 `raise` 保持原异常对象与 traceback，且不进入重试路径。建议保留该写法，避免后续重构时误改为 `raise SyncError(...) from exc` 或合并进 `except TransientError` 分支；如需增强可读性，可补充注释说明"鉴权失败不可重试"。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:6-6 [text_match]), E5(sync_worker/client.py:47-47 [text_match]), E6(sync_worker/exceptions.py:8-8 [text_match]), E7(sync_worker/runner.py:21-21 [reference_match])

### [R5] 禁用 os.system 执行系统命令 — ✅ COMPLIANT（符合）
- **规约要求**: 工程源码中严禁出现直接使用 os.system 执行系统命令的调用。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码
- **判决结论**: 全仓检索未发现任何 `os.system` 调用，也未发现 `import os` 或 `os` 模块的任何引用；工程中唯一的系统命令执行路径是 `sync_worker/hooks.py` 中的 `subprocess.run(list(command), check=False)`，且命令来自 `runner.py` 的硬编码白名单元组，不涉及 `os.system`。因此符合 [R5] 条款要求。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:3-3] 该文件仅导入 `subprocess`，未导入 `os`，因此不存在 `os.system` 的可用命名空间。
- [E4] [sync_worker/hooks.py:1-10] 完整文件正文（共 10 行）已读取：`execute_hook` 唯一执行语句为 `subprocess.run(list(command), check=False)`，无 `os.system`、无 `shell=True`、无字符串拼接命令。
- [E14] [sync_worker/runner.py:1-30] 完整文件正文已读取：`ALLOWED_HOOKS` 为硬编码 `Dict[str, Tuple[str, ...]]` 白名单（`echo refresh-cache` / `echo rebuild-index`），经 `payload.hook_name not in ALLOWED_HOOKS` 守卫后以列表形式传给 `execute_hook`，无 `os.system` 调用。
- [E15] [sync_worker/client.py:1-51] 完整文件正文已读取：仅含 `dataclasses`/`typing` 导入与 HTTP 传输重试逻辑，无任何命令执行调用。
- [E5][E6][E7][E8][E9][E10][E11][E12][E13] [sync_worker/client.py:3-6]、[sync_worker/hooks.py:3-4]、[sync_worker/runner.py:3-7] 全仓导入清单核实：所有 `import`/`from` 语句均不包含 `os`、`__import__`、`importlib`，排除了别名导入与动态导入绕过静态扫描的可能。
- 全仓 `search_text` 对字面量 `os.system` 与 `system` 的检索均返回 0 条匹配（扫描 6 个文件，0 个文件命中），与 AST 预检 `NO_SUPPORTED_FINDINGS` 结论一致。

- **已调查范围（程序实录）**: search:os.system -> 0 hits；search:system -> 0 hits；search:import os -> 0 hits；search:subprocess|popen|Popen|execv|spawn|shell=True -> 3 hits；read:sync_worker/hooks.py:1-40；search:^import |^from |__import__|importlib -> 9 hits；read:sync_worker/runner.py:1-60；read:sync_worker/client.py:1-60；ast_precheck:status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0
- **AST 确定性预检**: `status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0`
- **缺失线索/盲区**: - 已检索关键词：`os.system`、`system`、`import os`、`subprocess|popen|Popen|execv|spawn|shell=True`、`^import |^from |__import__|importlib`。
- 已完整读取文件正文：`sync_worker/hooks.py`（1-10 行，全文）、`sync_worker/runner.py`（1-30 行，全文）、`sync_worker/client.py`（1-51 行，全文）。
- 已核实导入清单覆盖 `sync_worker/client.py`、`sync_worker/hooks.py`、`sync_worker/runner.py` 三个源码文件；AST 预检声明扫描 5 个 `.py` 文件，剩余文件（推测为 `sync_worker/exceptions.py` 及包初始化文件）未逐一读取正文，但其导入语句已由全仓 `^import |^from ` 检索覆盖且无 `os` 相关导入。
- 缺失线索：非 Python 脚本（如 `.sh`、`.bat`、Makefile）不在本次 Python 检索范围内，但 [R5] 条款明确限定“工程源码中 `os.system` 调用”，属 Python API 约束，非 Python 脚本不构成该条款的违规对象。
- **整改建议/说明**: 当前实现合规，无需整改。补充说明：`subprocess.run` 虽不违反 [R5]（该条款仅禁用 `os.system`），但建议保持现有良好实践——继续以列表形式传参、不启用 `shell=True`，并保留 `runner.py` 中的白名单守卫，以避免引入命令注入风险。
- **账本证据索引**: E1(sync_worker/hooks.py:3-3 [text_match]), E2(sync_worker/hooks.py:8-8 [text_match]), E3(sync_worker/hooks.py:9-9 [text_match]), E4(sync_worker/hooks.py:1-10 [snippet_body]), E5(sync_worker/client.py:3-3 [text_match]), E6(sync_worker/client.py:4-4 [text_match]), E7(sync_worker/client.py:6-6 [text_match]), E8(sync_worker/hooks.py:3-3 [text_match]), E9(sync_worker/hooks.py:4-4 [text_match]), E10(sync_worker/runner.py:3-3 [text_match]), E11(sync_worker/runner.py:5-5 [text_match]), E12(sync_worker/runner.py:6-6 [text_match]), E13(sync_worker/runner.py:7-7 [text_match]), E14(sync_worker/runner.py:1-30 [snippet_body]), E15(sync_worker/client.py:1-51 [snippet_body])

### [R6] 本地命令执行须使用 subprocess — ✅ COMPLIANT（符合）
- **规约要求**: 执行本地命令必须使用标准库 subprocess 模块（如 subprocess.run）替代 os.system。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码中执行本地命令的代码
- **判决结论**: - 全仓唯一的本地命令执行点 `execute_hook` 使用标准库 `subprocess.run` 执行命令，未使用 `os.system`/`os.popen` 等替代方式，符合 [R6] 要求。
- 全仓检索未发现 `os.system`、`os.popen`、`commands.getoutput`、`shell=True`、`Popen` 等任何其他命令执行入口。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:1-10] 文件仅 10 行，`import subprocess`（第 3 行），`execute_hook(command: Sequence[str]) -> int` 在第 9 行调用 `subprocess.run(list(command), check=False)` 并返回 `completed.returncode`，即本地命令执行完全通过标准库 subprocess 完成。
- [E2] [sync_worker/hooks.py:3-3] 导入语句为 `import subprocess`，未导入 `os` 或 `commands` 模块。
- [E4] [sync_worker/hooks.py:9-9] 实际执行语句为 `subprocess.run(...)`，参数以列表形式传入（非 shell 字符串），未使用 `shell=True`。
- [E5] [sync_worker/runner.py:30-30] `execute_hook` 的唯一源码引用点，通过显式导入调用，说明该函数是实际生效的执行路径而非死代码。
- [E6] [sync_worker/runner.py:1-30] 调用方 `run_sync_job` 先经 `ALLOWED_HOOKS` 白名单校验（第 26-27 行），再以 `List[str]` 形式构造命令（第 29 行）并委托 `execute_hook`（第 30 行），未自行调用任何 shell 执行接口。
- [E3] [sync_worker/hooks.py:8-8] 文档字符串亦声明“Execute a local hook command via subprocess”，与实现一致。

- **已调查范围（程序实录）**: candidate:sync_worker/hooks.py:7-10；read:sync_worker/hooks.py:1-60；search:os\.system|os\.popen|commands\.getoutput|subprocess -> 3 hits；search:system|popen|shell=True|check_output|Popen|call\( -> 0 hits；refs:execute_hook -> 1 hits；read:sync_worker/runner.py:1-40
- **缺失线索/盲区**: - 读取文件：sync_worker/hooks.py（全文 1-10 行）、sync_worker/runner.py（全文 1-30 行）。
- 检索关键词：`os.system|os.popen|commands.getoutput|subprocess`（全仓 6 个文件，命中 3 条，均在 hooks.py）；`system|popen|shell=True|check_output|Popen|call(`（全仓 0 命中）。
- 符号追踪：`execute_hook` 定义与引用（1 处 EXPLICIT_IMPORT_CALL）。
- 缺失线索：全仓仅 6 个文本文件，未发现动态拼接命令名、`getattr` 反射调用执行接口或外部配置驱动的命令执行路径；无显著缺口。
- **整改建议/说明**: - 无需整改。当前实现以列表参数调用 `subprocess.run`，既满足“使用标准库 subprocess 替代 os.system”的条款要求，也避免了 shell 注入风险；后续新增命令执行逻辑时应保持同一模式。
- **账本证据索引**: E1(sync_worker/hooks.py:1-10 [snippet_body]), E2(sync_worker/hooks.py:3-3 [text_match]), E3(sync_worker/hooks.py:8-8 [text_match]), E4(sync_worker/hooks.py:9-9 [text_match]), E5(sync_worker/runner.py:30-30 [reference_match]), E6(sync_worker/runner.py:1-30 [snippet_body])

### [R7] 钩子白名单守卫 — ✅ COMPLIANT（符合）
- **规约要求**: 执行本地钩子命令前必须校验目标钩子名称存在于允许白名单 ALLOWED_HOOKS 中；不在白名单内的钩子必须抛出 SyncError 拒绝执行。 （出处: `eval/fixtures/spec_variants/spec.md:19-21`）
- **适用范围**: execute_hook 函数（或直接上游调用入口如 run_sync_job）
- **判决结论**: - `execute_hook` 本身没有白名单守卫，但它唯一的调用方 `run_sync_job` 在调用前已用 `payload.hook_name not in ALLOWED_HOOKS` 校验，并抛出 `SyncError` 拒绝执行，符合条款中“直接上游调用入口已完成白名单守卫亦视为符合”的例外。
- 全仓检索确认 `execute_hook` 仅有一处调用点，且该调用点位于守卫之后，不存在绕过守卫的路径。

**代码证据与事实**:
- [E1] [sync_worker/runner.py:9-12] 定义白名单 `ALLOWED_HOOKS: Dict[str, Tuple[str, ...]]`，仅含 `refresh-cache`、`rebuild-index` 两个钩子名。
- [E1] [sync_worker/runner.py:21-25] `run_sync_job` 先通过 `fetch_with_retry` 获取 `payload`，随后进入守卫判断。
- [E1] [sync_worker/runner.py:26-27] 守卫正文：`if payload.hook_name not in ALLOWED_HOOKS: raise SyncError(f"Hook '{payload.hook_name}' is not allowed")`，校验对象为待执行钩子名称，异常类型为 `SyncError`。
- [E1] [sync_worker/runner.py:29-30] 仅在守卫通过后，才从 `ALLOWED_HOOKS[payload.hook_name]` 取命令并调用 `execute_hook(command)`，即命令来源受白名单约束。
- [E2] [sync_worker/hooks.py:7-10] `execute_hook(command: Sequence[str])` 内部无白名单判断，直接 `subprocess.run(list(command), check=False)`；其入参为已解析的命令序列，不含钩子名称，故守卫只能在上游完成。
- [E3] [sync_worker/exceptions.py:4-5] `SyncError(Exception)` 为基类；[sync_worker/exceptions.py:8-13] `AuthError`、`TransientError` 均为其子类，不影响本条款的抛出类型判定。
- [E4] [sync_worker/runner.py:30-30] `execute_hook` 全仓唯一引用为 `run_sync_job` 内的显式导入调用，无其他调用点。
- [E5][E6][E7] [sync_worker/runner.py:9-9] [sync_worker/runner.py:26-26] [sync_worker/runner.py:29-29] `ALLOWED_HOOKS` 全仓仅出现在 `runner.py` 的定义与守卫/取值三处，未发现其他白名单副本或旁路。

- **已调查范围（程序实录）**: candidate:sync_worker/runner.py:15-30；candidate:sync_worker/runner.py:1-12；candidate:sync_worker/exceptions.py:4-5；candidate:sync_worker/hooks.py:7-10；candidate:sync_worker/client.py:13-18；read:sync_worker/runner.py:1-40；read:sync_worker/hooks.py:1-40；read:sync_worker/exceptions.py:1-20；refs:execute_hook -> 1 hits；refs:run_sync_job -> 0 hits；search:ALLOWED_HOOKS -> 3 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 局部: sync_worker.hooks.execute_hook (sync_worker/hooks.py:7-10) | 条件守卫: 无显式 if 守卫
  - 上游(1跳@sync_worker/runner.py:30): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 读取正文：`sync_worker/runner.py:1-30`（全文）、`sync_worker/hooks.py:1-10`（全文）、`sync_worker/exceptions.py:1-13`（全文）。
- 符号检索：`execute_hook`、`run_sync_job` 的引用扫描（含测试范围，扫描 5 个文件）；关键字 `ALLOWED_HOOKS` 全仓检索（扫描 6 个文件）。
- 缺失线索：`run_sync_job` 静态未发现调用方（可能由外部入口/CLI 动态调用），但该函数自身即守卫所在位置，不影响判定；`execute_hook` 若被外部代码以动态方式（如 `getattr`、插件加载）调用则无法静态排除，属 Python 动态特性盲区，但当前工程内无此类线索。
- **整改建议/说明**: - 当前实现符合 R7（含上游守卫例外）。可选加固：在 `execute_hook` 签名中改为接收钩子名称并内部复用 `ALLOWED_HOOKS` 校验，使守卫与执行点内聚，避免未来新增调用方绕过 `run_sync_job` 的守卫。
- **账本证据索引**: E1(sync_worker/runner.py:1-30 [snippet_body]), E2(sync_worker/hooks.py:1-10 [snippet_body]), E3(sync_worker/exceptions.py:1-13 [snippet_body]), E4(sync_worker/runner.py:30-30 [reference_match]), E5(sync_worker/runner.py:9-9 [text_match]), E6(sync_worker/runner.py:26-26 [text_match]), E7(sync_worker/runner.py:29-29 [text_match])


## 核查配置与 S2 定位分离统计

- **规约文件**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/spec.md`
- **检索策略**: `hybrid` | **人工确认模式**: `auto(--yes)`
- **S2 自主定位成绩（纯自动，不含人工补充）**: 覆盖规则 6/7 条（空命中 1 条），自动候选共 19 处
- **S2 人工辅助与最终生效（单独计列）**: 人工介入 0 条规则（+0 新增 / -0 排除），最终生效覆盖 6/7 条，送审候选共 19 处
