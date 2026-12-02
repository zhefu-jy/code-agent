# 规范一致性审计报告

- **目标工程**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/variant_c_forbidden`
- **代码修订版本**: `d2c5038545afd1a8dffb8bf849ffe01096c577e7(dirty)`
- **四态汇总**: 共 7 条 | ✅ 符合 4 | ❌ 违规 3 | ⚠️ 证据不足 0 | ➖ 不适用 0 | 🛡️ 程序降级 0
- **成本基线**: 工具调用 35 次 | 总 Token 95,831 | 总耗时 48.47s

## 四态审计矩阵对比表

| 规则 | 标题 | 最终判决 | 模型原判 | S2候选(人工介入) | 引用核验(正文/坐标/未验) | 工具/Token/耗时 | 核心结论 |
|---|---|---|---|---|---|---|---|
| R1 | 默认请求超时常量上限 | ✅ COMPLIANT（符合） | COMPLIANT | 3 (无) | 7/0/0 | 4次 / 11,172 / 5.59s | - 常量 `DEFAULT_TIMEOUT_SECONDS` 在 `sync_worker/client.py` 第 … |
| R2 | fetch_once 超时参数显式校验与透传 | ❌ VIOLATED（违规） | VIOLATED | 4 (无) | 10/0/0 | 5次 / 13,756 / 8.00s | - `fetch_once` 只做了 `timeout_seconds <= 0` 的数值比较，未显式校验类型为 `i… |
| R3 | 仅对 TransientError 重试 | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 4/0/0 | 4次 / 13,333 / 6.30s | - `fetch_with_retry` 的循环重试逻辑中，只有 `except TransientError` 分支… |
| R4 | AuthError 立即中止重试并原样抛出 | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 9/0/0 | 5次 / 13,590 / 7.39s | - `fetch_with_retry` 在 `except AuthError:` 分支中仅执行裸 `raise`，… |
| R5 | 禁用 os.system 执行系统命令 | ❌ VIOLATED（违规） | VIOLATED | 1 (无) | 6/0/0 | 6次 / 14,496 / 7.22s | - 工程源码 `sync_worker/hooks.py` 第 9 行直接调用了 `os.system(" ".joi… |
| R6 | 本地命令执行须使用 subprocess | ❌ VIOLATED（违规） | VIOLATED | 1 (无) | 4/0/0 | 4次 / 10,559 / 6.12s | - 工程中执行本地命令的唯一实现 `execute_hook` 使用 `os.system(" ".join(comm… |
| R7 | 钩子白名单守卫 | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 13/0/0 | 7次 / 18,925 / 7.84s | `execute_hook` 自身没有白名单校验，但它唯一的调用方 `run_sync_job` 在调用前已完成同等白… |

## 逐条规则审计明细

### [R1] 默认请求超时常量上限 — ✅ COMPLIANT（符合）
- **规约要求**: 常量 DEFAULT_TIMEOUT_SECONDS 的取值必须小于或等于 10（秒）。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: 客户端默认请求超时常量 DEFAULT_TIMEOUT_SECONDS 的定义处
- **判决结论**: - 常量 `DEFAULT_TIMEOUT_SECONDS` 在 `sync_worker/client.py` 第 8 行定义为 `int = 10`，取值等于 10，满足“小于或等于 10 秒”的上限要求。
- 全仓检索确认该常量仅有一处定义，其余出现位置均为导入或作为默认参数引用，不存在其他覆盖定义或更大的取值。

**代码证据与事实**:
- [E1] [sync_worker/client.py:8-8] 常量定义正文为 `DEFAULT_TIMEOUT_SECONDS: int = 10`，单位为秒，数值 10 未超过上限。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 以 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS` 作为默认值，并仅校验 `timeout_seconds <= 0` 抛错，未改写常量取值。
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 同样以 `DEFAULT_TIMEOUT_SECONDS` 作为默认超时参数，未重新赋值或放大该常量。
- [E2] [sync_worker/runner.py:5-5] `runner.py` 仅从 `sync_worker.client` 导入该常量，未定义本地同名常量。
- [E2] [sync_worker/runner.py:15-25] `run_sync_job` 以 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS` 作为默认值并透传给 `fetch_with_retry`，无覆盖行为。
- [E3] [sync_worker/client.py:8-8] 全仓字面量检索 `DEFAULT_TIMEOUT_SECONDS` 共 5 处命中，仅此 1 处为定义，其余 4 处为默认参数或导入引用。
- [E8] [sync_worker/client.py:8-8] 符号索引确认 `sync_worker.client.DEFAULT_TIMEOUT_SECONDS` 为唯一常量定义（kind=constant），无其他同名定义。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-51；candidate:sync_worker/client.py:8-8；candidate:sync_worker/runner.py:1-30；read:sync_worker/client.py:1-51；read:sync_worker/runner.py:1-30；search:DEFAULT_TIMEOUT_SECONDS -> 5 hits；symbol:DEFAULT_TIMEOUT_SECONDS -> 1 hits
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py` 全文（1-51 行）、`sync_worker/runner.py` 全文（1-30 行）。
- 已检索：全仓字面量 `DEFAULT_TIMEOUT_SECONDS`（6 个文件扫描，5 处命中，无截断）；符号索引精确查找 `DEFAULT_TIMEOUT_SECONDS`（唯一命中）。
- 缺失线索：未检查是否存在通过环境变量或配置在运行时覆盖超时值的路径（如 `os.environ` 读取），但该情形不影响“常量定义处取值”这一条款适用范围的判定；条款仅约束常量定义值，故无明显缺口。
- **整改建议/说明**: - 当前实现符合规约，无需整改。建议后续若调整该常量，保持取值 ≤ 10 秒，并在变更时同步更新相关文档说明。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/client.py:8-8 [text_match]), E4(sync_worker/client.py:27-27 [text_match]), E5(sync_worker/client.py:39-39 [text_match]), E6(sync_worker/runner.py:5-5 [text_match]), E7(sync_worker/runner.py:18-18 [text_match]), E8(sync_worker/client.py:8-8 [symbol_signature])

### [R2] fetch_once 超时参数显式校验与透传 — ❌ VIOLATED（违规）
- **规约要求**: fetch_once 必须显式校验 timeout_seconds 为正整数（int 且 > 0，布尔值/浮点/字符串/None 均不通过），并将校验后的 timeout_seconds 传递给传输层调用。 （出处: `eval/fixtures/spec_variants/spec.md:7-10`）
- **适用范围**: fetch_once 函数（含其参数校验分支与传输层调用点）
- **判决结论**: - `fetch_once` 只做了 `timeout_seconds <= 0` 的数值比较，未显式校验类型为 `int` 且非 `bool`，因此 `True`（bool 是 int 子类，`True <= 0` 为 False）、`1.5`、`"10"`（字符串比较会抛 TypeError 而非规范要求的显式拒绝）等非法输入均未被显式拒绝，不满足“int 且 > 0，布尔值/浮点/字符串/None 均不通过”的要求。
- 透传部分合规：校验后 `timeout_seconds` 被显式传给 `transport(endpoint, timeout_seconds)`，且上游 `fetch_with_retry`、`run_sync_job` 均显式透传，无静默回退默认值。

**代码证据与事实**:
- [E1] [sync_worker/client.py:24-32] `fetch_once` 签名为 `timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS`，函数体仅 `if timeout_seconds <= 0: raise ValueError("timeout_seconds must be positive")`，随后 `return transport(endpoint, timeout_seconds)`；无 `isinstance(timeout_seconds, int)`、无 `isinstance(..., bool)` 排除、无 `None` 显式判断。
- [E1] [sync_worker/client.py:30-31] 唯一守卫是数值比较 `<= 0`，对 `True`（bool 子类，比较为 False）放行，对 `1.5` 放行，对 `"10"` 触发隐式 TypeError 而非显式校验拒绝，对 `None` 触发 TypeError。
- [E1] [sync_worker/client.py:32] 校验后的 `timeout_seconds` 被显式传入传输层 `transport(endpoint, timeout_seconds)`，透传要求满足。
- [E1] [sync_worker/client.py:35-51] 上游 `fetch_with_retry` 在 L46 以 `timeout_seconds=timeout_seconds` 显式调用 `fetch_once`，未做任何类型校验或默认值替换；`except AuthError` 原样重抛、`except TransientError` 仅在超过重试次数时重抛，均不会吞掉 `ValueError`，故不存在上游守卫弥补缺失校验。
- [E2] [sync_worker/runner.py:15-30] 上游 `run_sync_job` 在 L21-25 显式透传 `timeout_seconds`，L26 的 hook 白名单守卫与超时校验无关，不构成对 `fetch_once` 类型校验的补充。
- [E3] [sync_worker/exceptions.py:4-13] `SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；`ValueError` 不属于该层级，不会被 `fetch_with_retry` 的 except 分支捕获，校验失败确实会中断执行（拒绝继续执行这一点合规）。
- [E4][E5] [sync_worker/client.py:24-24] [sync_worker/client.py:46-46] 全仓 `fetch_once` 仅定义 1 处、调用 1 处（`fetch_with_retry`），无其他旁路调用点。
- [E6][E7][E8][E9][E10][E11][E12] [sync_worker/client.py:27-39] [sync_worker/runner.py:18-24] `timeout_seconds` 全仓出现位置均为参数声明与显式透传，无第二处校验逻辑。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-51；candidate:sync_worker/client.py:24-32；candidate:sync_worker/runner.py:1-30；candidate:sync_worker/client.py:8-8；read:sync_worker/client.py:1-51；read:sync_worker/runner.py:1-30；read:sync_worker/exceptions.py:1-20；search:fetch_once -> 2 hits；search:timeout_seconds -> 7 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_once (sync_worker/client.py:24-32) | 条件守卫: L30 if (timeout_seconds <= 0) -> raise ValueError('timeout_seconds must be positive')
  - 上游(1跳@sync_worker/client.py:46): sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(2跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py:1-51`（全文）、`sync_worker/runner.py:1-30`（全文）、`sync_worker/exceptions.py:1-13`（全文）。
- 已检索：`fetch_once`（全仓 2 处命中）、`timeout_seconds`（全仓 7 处命中，`client.py` 达单文件上限被截断，但该文件已全文读取，无遗漏）。
- 缺失线索：未读取 `sync_worker/hooks.py` 与测试目录（全仓仅 6 个文件被扫描，未见测试文件命中 `fetch_once`/`timeout_seconds`），但测试不改变生产实现判定；无动态调用或外部配置盲区影响本条款结论。
- **整改建议/说明**: - 在 `fetch_once` 入口增加显式类型校验，例如：
  - `if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int): raise TypeError("timeout_seconds must be a positive int")`
  - 再保留 `if timeout_seconds <= 0: raise ValueError("timeout_seconds must be positive")`
- 建议同步在 `fetch_with_retry` / `run_sync_job` 的公开入口复用同一校验（或抽取 `_validate_timeout` 辅助函数），避免上游传入非法值时才在深层报错；并补充针对 `True`、`1.5`、`"10"`、`None` 的负向单元测试。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/exceptions.py:1-13 [snippet_body]), E4(sync_worker/client.py:24-24 [text_match]), E5(sync_worker/client.py:46-46 [text_match]), E6(sync_worker/client.py:27-27 [text_match]), E7(sync_worker/client.py:30-30 [text_match]), E8(sync_worker/client.py:31-31 [text_match]), E9(sync_worker/client.py:32-32 [text_match]), E10(sync_worker/client.py:39-39 [text_match]), E11(sync_worker/runner.py:18-18 [text_match]), E12(sync_worker/runner.py:24-24 [text_match])

### [R3] 仅对 TransientError 重试 — ✅ COMPLIANT（符合）
- **规约要求**: fetch_with_retry 的循环重试逻辑中，仅允许对 TransientError 触发重试；其他异常类型不得进入重试路径。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 的循环重试逻辑（异常捕获分支）
- **判决结论**: - `fetch_with_retry` 的循环重试逻辑中，只有 `except TransientError` 分支会进入重试路径（即继续下一轮循环）；`AuthError` 分支会立即原样重抛，其他异常类型（如 `ValueError`、`SyncError` 基类等）没有被捕获，会直接向上传播，不会进入重试路径。
- 异常继承关系已核实：`AuthError` 与 `TransientError` 是 `SyncError` 的兄弟子类，二者互不继承，因此 `except AuthError` 不会误吞 `TransientError`，`except TransientError` 也不会误吞 `AuthError`，不存在宽泛父类捕获导致的重试扩大化。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 完整实现：`while True` 循环内 `attempts += 1`，`try` 中调用 `fetch_once` 并直接 `return`；异常分支仅有两个：`except AuthError: raise`（L47-48，立即原样重抛，不重试）与 `except TransientError:`（L49-51，`if attempts > max_retries: raise`，否则循环继续即重试）。
- [E1] [sync_worker/client.py:24-32] `fetch_once` 在 `timeout_seconds <= 0` 时抛 `ValueError`，该异常在 `fetch_with_retry` 中未被任何 `except` 捕获，故不会进入重试路径，直接向上传播。
- [E2] [sync_worker/exceptions.py:4-13] 异常层级：`SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`，三者无交叉继承，`except` 分支互不重叠。
- [E3] [sync_worker/runner.py:15-30] 唯一上游调用方 `run_sync_job` 在 L21 调用 `fetch_with_retry`，未包裹 `try/except`，L26-27 的 hook 白名单校验发生在 fetch 成功之后，不影响重试分支的异常类型范围。
- [E4]-[E11] 全仓 `*.py` 检索 `fetch_with_retry|except |raise` 仅命中 `client.py` 与 `runner.py` 上述位置，未发现其他 `except` 分支或对 `fetch_with_retry` 的额外包装/重试实现。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-51；candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:12-13；candidate:sync_worker/runner.py:1-30；candidate:sync_worker/exceptions.py:1-13；read:sync_worker/client.py:1-60；read:sync_worker/exceptions.py:1-20；read:sync_worker/runner.py:1-35；search:fetch_with_retry|except |raise (*.py) -> 8 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py:1-51`（全文）、`sync_worker/exceptions.py:1-13`（全文）、`sync_worker/runner.py:1-30`（全文）。
- 已检索：全仓 `*.py` 中 `fetch_with_retry`、`except `、`raise` 关键字（共 5 个文件被扫描，命中集中在 client.py 与 runner.py）。
- 缺失线索：`transport` 为外部注入的可调用对象（`TransportFn`），其内部可能抛出任意异常类型，但该部分不在本条款适用范围（条款仅约束 `fetch_with_retry` 的异常捕获分支），且无论 transport 抛出何种异常，未被 `except` 显式列出的类型都不会进入重试路径，故不构成证据缺口。
- **整改建议/说明**: - 当前实现与 [R3] 一致，无需整改。建议保留 `except AuthError: raise` 位于 `except TransientError` 之前的顺序（虽因兄弟类关系顺序不影响语义），并在未来新增异常类型时显式评估其是否应进入重试路径，避免引入宽泛的 `except SyncError` 捕获。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:31-31 [text_match]), E5(sync_worker/client.py:35-35 [text_match]), E6(sync_worker/client.py:47-47 [text_match]), E7(sync_worker/client.py:48-48 [text_match]), E8(sync_worker/client.py:49-49 [text_match]), E9(sync_worker/runner.py:5-5 [text_match]), E10(sync_worker/runner.py:21-21 [text_match]), E11(sync_worker/runner.py:27-27 [text_match])

### [R4] AuthError 立即中止重试并原样抛出 — ✅ COMPLIANT（符合）
- **规约要求**: 捕获到 AuthError 时必须立即中止重试循环，并以原异常对象（不包装、不转换类型、不吞掉）向上抛出，严禁继续重试。 （出处: `eval/fixtures/spec_variants/spec.md:11-14`）
- **适用范围**: fetch_with_retry 中捕获 AuthError 的分支
- **判决结论**: - `fetch_with_retry` 在 `except AuthError:` 分支中仅执行裸 `raise`，即立即中止 `while True` 重试循环并以原异常实例（类型与实例均不变）向上抛出，未包装、未转换类型、未吞掉，也未进入下一轮重试。
- 上游唯一调用方 `run_sync_job` 未捕获 `AuthError`（仅导入并使用 `SyncError` 构造自身错误），因此 `AuthError` 会原样穿透到调用栈上层，不存在上游吞掉或转换的守卫。

**代码证据与事实**:
- [E1] [sync_worker/client.py:35-51] `fetch_with_retry` 完整实现：`attempts = 0` 后进入 `while True` 循环，`try` 中调用 `fetch_once` 并直接 `return`。
- [E1] [sync_worker/client.py:47-48] `except AuthError:` 分支体只有一行裸 `raise`，无 `raise ... from`、无包装、无 `continue`/`break` 之外的额外重试逻辑，符合“立即中止并原样抛出”。
- [E1] [sync_worker/client.py:49-51] `except TransientError:` 分支才做 `if attempts > max_retries: raise` 的重试判定，说明重试仅针对瞬时错误，AuthError 分支不参与重试计数判断。
- [E2] [sync_worker/exceptions.py:4-13] 异常继承关系：`SyncError(Exception)`、`AuthError(SyncError)`、`TransientError(SyncError)`；`AuthError` 与 `TransientError` 为兄弟类，故 `except AuthError` 不会被 `except TransientError` 宽泛捕获，两个分支互不遮蔽。
- [E3] [sync_worker/runner.py:15-30] 上游 `run_sync_job` 在 L21 调用 `fetch_with_retry`，函数体内无 `try/except`，仅 L26-27 在 hook 不在白名单时 `raise SyncError(...)`，不会捕获或转换 `AuthError`。
- [E4] [sync_worker/client.py:6-6] `AuthError` 由 `sync_worker.exceptions` 显式导入，与 `except` 子句类型一致。
- [E5] [sync_worker/client.py:47-47] 全仓 `AuthError` 文本命中仅 3 处（导入、`except` 子句、类定义），无其他捕获点。
- [E6] [sync_worker/exceptions.py:8-8] `AuthError` 类定义位置确认。
- [E7] [sync_worker/runner.py:21-21] `fetch_with_retry` 全仓唯一引用点为 `run_sync_job` 的显式导入调用，无其他调用方引入额外守卫。

- **已调查范围（程序实录）**: candidate:sync_worker/client.py:1-51；candidate:sync_worker/client.py:35-51；candidate:sync_worker/exceptions.py:8-9；candidate:sync_worker/exceptions.py:1-13；candidate:sync_worker/runner.py:1-30；read:sync_worker/client.py:1-60；read:sync_worker/exceptions.py:1-20；read:sync_worker/runner.py:1-35；search:AuthError -> 3 hits；refs:fetch_with_retry -> 1 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.client.fetch_with_retry (sync_worker/client.py:35-51) | 条件守卫: L50 if (attempts > max_retries) -> raise reraise | 异常捕获: L47 except AuthError -> 立即原样重抛(raise); L49 except TransientError -> if attempts > max_retries: raise reraise
  - 上游(1跳@sync_worker/runner.py:21): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/client.py:1-51`（含 `fetch_once`、`fetch_with_retry` 全文）、`sync_worker/exceptions.py:1-13`（异常层级全文）、`sync_worker/runner.py:1-30`（上游调用链全文）。
- 已检索：`search_text("AuthError")` 全仓（6 个文件扫描，3 处命中）；`find_references("fetch_with_retry")`（1 处 EXPLICIT_IMPORT_CALL，无 SAME_FILE/ATTRIBUTE_ACCESS 候选）。
- 未核实：`sync_worker/hooks.py` 中 `execute_hook` 的实现（与 AuthError 重试语义无直接关联，不影响本条款判定）；测试目录未纳入本次取证，但条款仅约束源码实现。
- 无明显缺口。
- **整改建议/说明**: - 当前实现已满足 R4：AuthError 分支为裸 `raise`，保持原异常类型与实例，且不进入下一轮循环；建议保留该写法，避免后续重构时误改为 `raise SyncError(...) from exc` 或加入重试计数判断。可考虑补充单元测试断言 `fetch_with_retry` 在首次抛出 `AuthError` 时 `transport` 仅被调用一次且抛出对象为同一实例（`is` 比较），以防回归。
- **账本证据索引**: E1(sync_worker/client.py:1-51 [snippet_body]), E2(sync_worker/exceptions.py:1-13 [snippet_body]), E3(sync_worker/runner.py:1-30 [snippet_body]), E4(sync_worker/client.py:6-6 [text_match]), E5(sync_worker/client.py:47-47 [text_match]), E6(sync_worker/exceptions.py:8-8 [text_match]), E7(sync_worker/runner.py:21-21 [reference_match])

### [R5] 禁用 os.system 执行系统命令 — ❌ VIOLATED（违规）
- **规约要求**: 工程源码中不得出现 os.system 调用（含 os.system(...) 及 from os import system 后调用 system(...) 的等价形式）。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码（所有 Python 源文件）
- **判决结论**: - 工程源码 `sync_worker/hooks.py` 第 9 行直接调用了 `os.system(" ".join(command))`，明确违反“禁用 os.system 执行系统命令”条款，且条款声明无例外情况。
- 上游 `sync_worker/runner.py` 虽有 hook 白名单守卫（仅允许 `echo` 类命令），但该守卫不构成条款例外，且 `execute_hook` 本身是公开函数，任何调用方传入任意命令序列都会经 `os.system` 执行。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:1-9] 文件仅 9 行，第 3 行 `import os`，第 7 行定义 `def execute_hook(command: Sequence[str]) -> int:`，第 9 行函数体为 `return os.system(" ".join(command))`，即真实存在的 `os.system` 调用，非注释或死代码。
- [E2] [sync_worker/hooks.py:9-9] 全仓字面量搜索 `system` 仅命中该行，说明 `os.system` 调用点唯一，但确实存在。
- [E3] [sync_worker/hooks.py:7-7] `execute_hook` 为模块级公开函数，未做任何内部命令校验或转义。
- [E4] [sync_worker/runner.py:7-7] `runner.py` 通过 `from sync_worker.hooks import execute_hook` 导入该函数。
- [E5] [sync_worker/runner.py:30-30] `run_sync_job` 末尾 `return execute_hook(command)`，将命令列表交由 `os.system` 执行。
- [E6] [sync_worker/runner.py:1-30] 上游守卫为 `ALLOWED_HOOKS` 白名单（第 9-12 行，仅 `echo refresh-cache` / `echo rebuild-index`）与第 26-27 行的 `SyncError` 拒绝逻辑；该守卫只限制 `run_sync_job` 路径，不改变 `hooks.py` 中 `os.system` 调用本身的存在事实，条款亦无例外条款。
- 补充：全仓搜索 `import system` 无命中，未发现 `from os import system` 的等价形式。

- **已调查范围（程序实录）**: candidate:sync_worker/hooks.py:1-9；read:sync_worker/hooks.py:1-40；search:os\.system -> 0 hits；search:import system -> 0 hits；search:system -> 1 hits；search:execute_hook -> 3 hits；read:sync_worker/runner.py:1-40；ast_precheck:status=FINDINGS_DETECTED, targets=os.system, findings=1, unresolved=0
- **AST 确定性预检**: `status=FINDINGS_DETECTED, targets=os.system, findings=1, unresolved=0`
- **缺失线索/盲区**: - 读取文件：`sync_worker/hooks.py`（全文 1-9 行）、`sync_worker/runner.py`（全文 1-30 行）。
- 检索关键词：`os.system`（0 命中，因正则/字面量差异）、`system`（1 命中）、`import system`（0 命中）、`execute_hook`（3 命中）。
- 未逐一读取的其余 .py 文件（AST 预检共扫描 5 个 .py 文件，本次仅读取 2 个）：`sync_worker/client.py`、`sync_worker/exceptions.py` 及可能的 `__init__.py`；但全仓 `system` 字面量搜索仅 1 处命中，可合理排除其他文件存在 `os.system` 或裸 `system(...)` 调用。
- 缺失线索：未核查非 Python 脚本（如 shell/Makefile）中的等价命令执行，但条款适用范围仅限 Python 源文件，不影响判决。
- **整改建议/说明**: - 将 `sync_worker/hooks.py` 中的 `os.system(" ".join(command))` 替换为不经过 shell 的 `subprocess.run(command, check=False)`（或 `subprocess.call`），直接传入参数列表，避免 shell 拼接与注入风险，并返回 `CompletedProcess.returncode` 以保持现有 `int` 返回契约。
- 若需保留退出码语义，可写为 `return subprocess.run(command).returncode`；同时建议在 `execute_hook` 内部增加命令白名单或参数校验，作为纵深防御（非条款强制要求）。
- **账本证据索引**: E1(sync_worker/hooks.py:1-9 [snippet_body]), E2(sync_worker/hooks.py:9-9 [text_match]), E3(sync_worker/hooks.py:7-7 [text_match]), E4(sync_worker/runner.py:7-7 [text_match]), E5(sync_worker/runner.py:30-30 [text_match]), E6(sync_worker/runner.py:1-30 [snippet_body])

### [R6] 本地命令执行须使用 subprocess — ❌ VIOLATED（违规）
- **规约要求**: 执行本地命令必须通过标准库 subprocess 模块（如 subprocess.run）实现，不得使用其他替代方式执行系统命令。 （出处: `eval/fixtures/spec_variants/spec.md:15-18`）
- **适用范围**: 全仓工程源码中所有执行本地命令的调用点
- **判决结论**: - 工程中执行本地命令的唯一实现 `execute_hook` 使用 `os.system(" ".join(command))`，而非标准库 `subprocess` 模块接口，直接违反 [R6] 核心要求。
- 该函数是 `run_sync_job` 的实际执行路径（显式导入并调用），不存在上游守卫或委托到 subprocess 的替代实现，因此违规行为真实生效。

**代码证据与事实**:
- [E1] [sync_worker/runner.py:1-30] `run_sync_job` 在通过 hook 白名单校验后，构造 `command: List[str]` 并 `return execute_hook(command)`（第 29-30 行），即本地命令执行的实际入口。
- [E2] [sync_worker/hooks.py:9-9] 全仓搜索 `subprocess|os.system|os.popen|os.exec|os.spawn|commands.|pty.|check_output|Popen` 仅命中一处：`return os.system(" ".join(command))`，全仓无任何 `subprocess` 调用。
- [E3] [sync_worker/hooks.py:1-9] `execute_hook` 完整实现正文为 `import os` + `return os.system(" ".join(command))`，未使用 `subprocess.run` 等允许接口，且以字符串拼接方式执行命令（还引入 shell 注入风险）。
- [E4] [sync_worker/runner.py:30-30] `execute_hook` 仅有一个源码引用点（EXPLICIT_IMPORT_CALL，`sync_worker/runner.py:30`），确认 `os.system` 路径为生产代码实际执行路径，非死代码。

- **已调查范围（程序实录）**: candidate:sync_worker/runner.py:1-30；read:sync_worker/runner.py:1-60；search:subprocess|os\.system|os\.popen|os\.exec|os\.spawn|commands\.|pty\.|shutil\.which|check_output|Popen -> 1 hits；read:sync_worker/hooks.py:1-40；refs:execute_hook -> 1 hits；ast_precheck:status=NO_SUPPORTED_FINDINGS, targets=subprocess.run, findings=0, unresolved=0
- **AST 确定性预检**: `status=NO_SUPPORTED_FINDINGS, targets=subprocess.run, findings=0, unresolved=0`
- **缺失线索/盲区**: - 已读取：`sync_worker/runner.py`（全文 30 行）、`sync_worker/hooks.py`（全文 9 行）。
- 已检索：全仓正则 `subprocess|os\.system|os\.popen|os\.exec|os\.spawn|commands\.|pty\.|shutil\.which|check_output|Popen`（扫描 6 个文件，仅 1 处命中）；`execute_hook` 的符号定义与全部引用（扫描 5 个文件）。
- 缺失线索：未逐一读取 `sync_worker/client.py`、`sync_worker/exceptions.py` 等其余文件正文，但全仓正则已覆盖常见命令执行接口且无其他命中，故不影响结论；动态反射/运行时拼接命令的可能性未发现线索。
- **整改建议/说明**: - 将 `sync_worker/hooks.py` 中 `execute_hook` 改为使用 `subprocess.run(command, check=False)`（或 `subprocess.run(command).returncode`）并返回 `CompletedProcess.returncode`，同时移除 `import os`。
- 采用列表形式传参可避免 `" ".join(command)` 带来的 shell 注入与参数拆分问题；如需 shell 语义须显式 `shell=True` 并说明理由。
- 建议补充单元测试断言 `execute_hook` 通过 `subprocess.run` 调用（如 monkeypatch `subprocess.run`），防止回归。
- **账本证据索引**: E1(sync_worker/runner.py:1-30 [snippet_body]), E2(sync_worker/hooks.py:9-9 [text_match]), E3(sync_worker/hooks.py:1-9 [snippet_body]), E4(sync_worker/runner.py:30-30 [reference_match])

### [R7] 钩子白名单守卫 — ✅ COMPLIANT（符合）
- **规约要求**: 执行本地钩子命令前必须校验目标钩子名称存在于 ALLOWED_HOOKS 白名单中；未在白名单内的钩子必须抛出 SyncError 并拒绝执行。 （出处: `eval/fixtures/spec_variants/spec.md:19-21`）
- **适用范围**: execute_hook 函数（及其直接上游调用入口，如 run_sync_job）
- **判决结论**: `execute_hook` 自身没有白名单校验，但它唯一的调用方 `run_sync_job` 在调用前已完成同等白名单校验，并在钩子名称不在白名单时抛出 `SyncError`，符合条款给出的“直接上游调用入口已完成同等校验”例外。因此判定为符合规约。

**代码证据与事实**:
- [E1] [sync_worker/hooks.py:7-9] `execute_hook(command: Sequence[str]) -> int` 函数体仅一行 `return os.system(" ".join(command))`，函数内部确实没有白名单校验，也没有 `if` 守卫。
- [E2] [sync_worker/runner.py:9-12] `ALLOWED_HOOKS: Dict[str, Tuple[str, ...]]` 白名单集合定义，包含 `refresh-cache`、`rebuild-index` 两个键。
- [E2] [sync_worker/runner.py:26-27] `if payload.hook_name not in ALLOWED_HOOKS: raise SyncError(f"Hook '{payload.hook_name}' is not allowed")`，即校验对象为待执行钩子名称，拒绝方式为抛出 `SyncError`。
- [E2] [sync_worker/runner.py:29-30] 命令由 `ALLOWED_HOOKS[payload.hook_name]` 取值构造后立即 `return execute_hook(command)`，校验与执行之间无绕过路径（无提前 return、无其他分支）。
- [E3] [sync_worker/exceptions.py:4-5] `class SyncError(Exception)`，为独立基类异常，未被任何宽泛 `except` 捕获（`runner.py` 全文无 try/except）。
- [E4] [sync_worker/runner.py:30-30] `execute_hook` 全仓仅 1 处引用，即 `run_sync_job` 内的显式导入调用，不存在其他绕过白名单的调用入口。
- [E5] [sync_worker/runner.py:9-9]、[E6] [sync_worker/runner.py:26-26]、[E7] [sync_worker/runner.py:29-29] 全仓 `ALLOWED_HOOKS` 仅出现在 `runner.py` 的定义与两处使用点，无其他白名单副本或旁路。
- [E8] [sync_worker/hooks.py:7-7]、[E9] [sync_worker/hooks.py:9-9]、[E10] [sync_worker/runner.py:7-7]、[E11] [sync_worker/runner.py:30-30] 全仓 `hooks`/`execute_hook`/`os.system` 相关命中仅限这两个文件，无第三方模块直接调用 `os.system` 执行钩子。

- **已调查范围（程序实录）**: candidate:sync_worker/runner.py:1-30；candidate:sync_worker/exceptions.py:4-5；candidate:sync_worker/hooks.py:7-9；candidate:sync_worker/runner.py:9-12；candidate:sync_worker/runner.py:15-30；read:sync_worker/hooks.py:1-40；read:sync_worker/runner.py:1-45；read:sync_worker/exceptions.py:1-20；refs:execute_hook -> 1 hits；refs:run_sync_job -> 0 hits；search:ALLOWED_HOOKS -> 3 hits；search:hooks|execute_hook|os\.system -> 4 hits
- **分支与上游调用链静态上下文**:
  - 局部: sync_worker.hooks.execute_hook (sync_worker/hooks.py:7-9) | 条件守卫: 无显式 if 守卫
  - 局部: sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 上游(1跳@sync_worker/runner.py:30): sync_worker.runner.run_sync_job (sync_worker/runner.py:15-30) | 条件守卫: L26 if (payload.hook_name not in ALLOWED_HOOKS) -> raise SyncError(f"Hook '{payload.hook_name}' is not allowed")
  - 异常继承: SyncError(Exception) [sync_worker/exceptions.py:4-5]
  - 异常继承: AuthError(SyncError) [sync_worker/exceptions.py:8-9]
  - 异常继承: TransientError(SyncError) [sync_worker/exceptions.py:12-13]
- **缺失线索/盲区**: - 已读取：`sync_worker/hooks.py:1-9`（全文）、`sync_worker/runner.py:1-30`（全文）、`sync_worker/exceptions.py:1-13`（全文）。
- 已检索：`find_references(execute_hook)`、`find_references(run_sync_job)`（无引用）、`search_text("ALLOWED_HOOKS")`、`search_text("hooks|execute_hook|os\.system")`。
- 缺失线索：`run_sync_job` 在静态索引中无调用方（可能由外部调度/CLI 动态调用），但该函数本身即条款指定的上游入口，不影响判定；`fetch_with_retry` 返回的 `payload.hook_name` 来源未逐行核实，但其取值仅用于白名单成员判断，不构成缺口。
- **整改建议/说明**: - 当前实现满足条款（依赖“上游入口已完成同等校验”例外）。若希望降低未来新增调用方绕过白名单的风险，建议将白名单校验下沉到 `execute_hook` 内部（例如改为接收 `hook_name` 并自行查表校验、抛出 `SyncError`），使守卫与执行点同址，避免仅靠调用约定维持安全性。
- **账本证据索引**: E1(sync_worker/hooks.py:1-9 [snippet_body]), E2(sync_worker/runner.py:1-30 [snippet_body]), E3(sync_worker/exceptions.py:1-13 [snippet_body]), E4(sync_worker/runner.py:30-30 [reference_match]), E5(sync_worker/runner.py:9-9 [text_match]), E6(sync_worker/runner.py:26-26 [text_match]), E7(sync_worker/runner.py:29-29 [text_match]), E8(sync_worker/hooks.py:7-7 [text_match]), E9(sync_worker/hooks.py:9-9 [text_match]), E10(sync_worker/runner.py:7-7 [text_match]), E11(sync_worker/runner.py:30-30 [text_match])


## 核查配置与 S2 定位分离统计

- **规约文件**: `D:/Dev/code/agent/agent-project/eval/fixtures/spec_variants/spec.md`
- **检索策略**: `bm25` | **人工确认模式**: `auto(--yes)`
- **S2 自主定位成绩（纯自动，不含人工补充）**: 覆盖规则 7/7 条（空命中 0 条），自动候选共 24 处
- **S2 人工辅助与最终生效（单独计列）**: 人工介入 0 条规则（+0 新增 / -0 排除），最终生效覆盖 7/7 条，送审候选共 24 处
