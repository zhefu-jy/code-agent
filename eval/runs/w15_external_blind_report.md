# W15 S2 第二陌生工程（tenacity）独立盲测原始记录（冻结基线 e62b4b9）

## 环境与基线扫描事实
- **目标工程**: `eval/fixtures/external_target`（`tenacity`，12 个 `.py` 文件，2,155 行）
- **目录识别**: `layout=flat`，模块 12 个，符号 237 个，导入边 128 条，耗时 30.97 ms

## 任务 1：模块调用链路盲测（`/investigate` 真实模型）
- **终止状态**: `budget_exhausted` (explore_turns_exhausted(5/5)) | 轮次: 6 | 工具调用: 10 | Tokens: 45443 | 耗时: 19.64s
- **证据核验**: 正文覆盖=21 / 仅坐标=2 / 未验=0 / 告警=2
- **原始工具轨迹**:
  - step 1 (T1): `lookup_symbol({"name": "AsyncRetrying"})` -> ok=True, returned=1, summary=lookup_symbol(name='AsyncRetrying') -> 成功 (returned=1)
  - step 2 (T1): `lookup_symbol({"name": "BaseRetrying"})` -> ok=True, returned=1, summary=lookup_symbol(name='BaseRetrying') -> 成功 (returned=1)
  - step 3 (T2): `read_file_snippet({"file_path": "tenacity/asyncio/__init__.py", "start_line": 1, "end_line": 200, "max_lines": 200, "max_chars": 6000})` -> ok=True, returned=159, summary=read_file_snippet(file_path='tenacity/asyncio/__init__.py', start_line=1, end_line=200, max_lines=200, max_chars=6000) -> 成功 (returned=159, truncated=True, remaining=41)
  - step 4 (T2): `read_file_snippet({"file_path": "tenacity/__init__.py", "start_line": 215, "end_line": 454, "max_lines": 240, "max_chars": 8000})` -> ok=True, returned=191, summary=read_file_snippet(file_path='tenacity/__init__.py', start_line=215, end_line=454, max_lines=240, max_chars=8000) -> 成功 (returned=191, truncated=True, remaining=49)
  - step 5 (T3): `read_file_snippet({"end_line": 210, "file_path": "tenacity/asyncio/__init__.py", "start_line": 159})` -> ok=True, returned=34, summary=read_file_snippet(end_line=210, file_path='tenacity/asyncio/__init__.py', start_line=159) -> 成功 (returned=34, truncated=True, remaining=18)
  - step 6 (T3): `read_file_snippet({"end_line": 454, "file_path": "tenacity/__init__.py", "start_line": 403})` -> ok=True, returned=39, summary=read_file_snippet(end_line=454, file_path='tenacity/__init__.py', start_line=403) -> 成功 (returned=39, truncated=True, remaining=13)
  - step 7 (T4): `read_file_snippet({"end_line": 210, "file_path": "tenacity/asyncio/__init__.py", "start_line": 192})` -> ok=True, returned=19, summary=read_file_snippet(end_line=210, file_path='tenacity/asyncio/__init__.py', start_line=192) -> 成功 (returned=19)
  - step 8 (T4): `read_file_snippet({"end_line": 454, "file_path": "tenacity/__init__.py", "start_line": 441})` -> ok=True, returned=14, summary=read_file_snippet(end_line=454, file_path='tenacity/__init__.py', start_line=441) -> 成功 (returned=14)
  - step 9 (T5): `lookup_symbol({"name": "wrap_to_async_func"})` -> ok=True, returned=1, summary=lookup_symbol(name='wrap_to_async_func') -> 成功 (returned=1)
  - step 10 (T5): `lookup_symbol({"name": "is_coroutine_callable"})` -> ok=True, returned=1, summary=lookup_symbol(name='is_coroutine_callable') -> 成功 (returned=1)

================================================================
🕵️  [代码调查报告] ⚠️ 状态: budget_exhausted ｜ 退出原因: explore_turns_exhausted(5/5)
❓ 问题: AsyncRetrying 是如何继承 BaseRetrying 并实现异步等待与重试循环的？请指出关键类、方法和文件行号。
📊 预算消耗: 轮数 6 ｜ 工具 10 次 ｜ Tokens 45443 (in 41310 / out 4133) ｜ 耗时 19.59s
----------------------------------------------------------------
🛠️  [工具调用日志]（共 10 步）
   [✓] T1/S1 lookup_symbol(name='AsyncRetrying') -> 成功 (returned=1) (0.0 ms)
   [✓] T1/S2 lookup_symbol(name='BaseRetrying') -> 成功 (returned=1) (0.0 ms)
   [✓] T2/S3 read_file_snippet(file_path='tenacity/asyncio/__init__.py', start_line=1, end_line=200, max_lines=200, max_chars=6000) -> 成功 (returned=159, truncated=True, remaining=41) (0.0 ms)
   [✓] T2/S4 read_file_snippet(file_path='tenacity/__init__.py', start_line=215, end_line=454, max_lines=240, max_chars=8000) -> 成功 (returned=191, truncated=True, remaining=49) (0.0 ms)
   [✓] T3/S5 read_file_snippet(end_line=210, file_path='tenacity/asyncio/__init__.py', start_line=159) -> 成功 (returned=34, truncated=True, remaining=18) (0.0 ms)
   [✓] T3/S6 read_file_snippet(end_line=454, file_path='tenacity/__init__.py', start_line=403) -> 成功 (returned=39, truncated=True, remaining=13) (16.0 ms)
   [✓] T4/S7 read_file_snippet(end_line=210, file_path='tenacity/asyncio/__init__.py', start_line=192) -> 成功 (returned=19) (0.0 ms)
   [✓] T4/S8 read_file_snippet(end_line=454, file_path='tenacity/__init__.py', start_line=441) -> 成功 (returned=14) (0.0 ms)
   [✓] T5/S9 lookup_symbol(name='wrap_to_async_func') -> 成功 (returned=1) (0.0 ms)
   [✓] T5/S10 lookup_symbol(name='is_coroutine_callable') -> 成功 (returned=1) (0.0 ms)
----------------------------------------------------------------
📝 [调查结论]
【已确认代码事实】

- `AsyncRetrying` 是 `tenacity.asyncio` 模块中的类，定义于 `tenacity/asyncio/__init__.py:67-200`，其基类为 `BaseRetrying` [E1] [tenacity/asyncio/__init__.py:67-200]。
- `BaseRetrying` 是 `tenacity` 模块中的类，定义于 `tenacity/__init__.py:215-454`，其基类为 `ABC` [E2] [tenacity/__init__.py:215-454]。
- `AsyncRetrying.__init__` 定义于 `tenacity/asyncio/__init__.py:68-102`，其默认 `sleep` 参数为 `_portable_async_sleep`，并通过 `super().__init__(...)` 将全部参数转发给父类构造器 [E3] [tenacity/asyncio/__init__.py:68-102]。
- `_portable_async_sleep(seconds)` 定义于 `tenacity/asyncio/__init__.py:49-64`：若 `trio` 已在 `sys.modules` 中且 `sniffio.current_async_library() == "trio"`，则返回 `trio.sleep(seconds)`；否则惰性导入 `asyncio` 并返回 `asyncio.sleep(seconds)` [E3] [tenacity/asyncio/__init__.py:49-64]。
- `AsyncRetrying.__call__` 为 `async def`，定义于 `tenacity/asyncio/__init__.py:104-127`：先调用 `self.begin()`，构造 `RetryCallState`，用 `_utils.is_coroutine_callable(fn)` 判定被包装函数是否为协程；在 `while True` 循环中 `await self.iter(retry_state=retry_state)`，若返回 `DoAttempt` 则按 `is_async` 分支 `await fn(...)` 或直接调用 `fn(...)`，异常时 `retry_state.set_exception(sys.exc_info())`，正常时 `retry_state.set_result(result)`；若返回 `DoSleep` 则 `retry_state.prepare_for_next_attempt()` 后 `await self.sleep(do)`；否则直接 `return do` [E3] [tenacity/asyncio/__init__.py:104-127]。
- `AsyncRetrying._add_action_func` 覆写父类，将传入函数经 `_utils.wrap_to_async_func(fn)` 包装后追加到 `self.iter_state.actions` [E3] [tenacity/asyncio/__init__.py:129-130]。
- `AsyncRetrying._run_retry`、`_run_wait`、`_run_stop` 均为 `async def` 覆写，分别通过 `await _utils.wrap_to_async_func(self.retry)(retry_state)`、`await _utils.wrap_to_async_func(self.wait)(retry_state)`（`self.wait` 为假时取 `0.0`）、`await _utils.wrap_to_async_func(self.stop)(retry_state)` 实现异步化，并分别写入 `iter_state.retry_run_result`、`retry_state.upcoming_sleep`、`iter_state.stop_run_result` [E3] [tenacity/asyncio/__init__.py:132-149]。
- `AsyncRetrying.iter` 为 `async def`，定义于 `tenacity/asyncio/__init__.py:151-158`：调用 `self._begin_iter(retry_state)` 后，对 `self.iter_state.actions` 中每个 action 执行 `result = await action(retry_state)`，返回最后一个结果 [E3] [tenacity/asyncio/__init__.py:151-158]。
- `AsyncRetrying.__iter__` 直接 `raise TypeError("AsyncRetrying object is not iterable")`；`__aiter__` 调用 `self.begin()` 并构造 `RetryCallState` 后返回 `self`；`__anext__` 在 `while True` 中 `await self.iter(...)`，`DoAttempt` 时返回 `AttemptManager`，`DoSleep` 时 `prepare_for_next_attempt()` 后 `await self.sleep(do)`，其余情况 `raise StopAsyncIteration` [E5] [tenacity/asyncio/__init__.py:160-179]。
- `AsyncRetrying.wraps` 覆写父类：先 `super().wraps(fn)`，再定义 `async def async_wrapped(...)`，内部 `copy = self.copy()` 并 `return await copy(fn, *args, **kwargs)`，最后保留 `retry`/`retry_with`/`statistics` 属性并返回 `async_wrapped` [E5][E7] [tenacity/asyncio/__init__.py:181-200]。
- `BaseRetrying.__init__` 定义于 `tenacity/__init__.py:216-239`，将 `sleep`/`stop`/`wait`/`retry`/`before`/`after`/`before_sleep`/`reraise`/`retry_error_cls`/`retry_error_callback` 保存为实例属性，并创建 `self._local = threading.local()` [E4] [tenacity/__init__.py:216-239]。
- `BaseRetrying.copy` 定义于 `tenacity/__init__.py:241-272`，通过 `self.__class__(...)` 与 `_first_set(...)` 构造同类新实例 [E4] [tenacity/__init__.py:241-272]。
- `BaseRetrying.statistics` 与 `iter_state` 均为 property，惰性挂载在 `self._local`（`threading.local`）上 [E4] [tenacity/__init__.py:285-315]。
- `BaseRetrying.wraps` 定义于 `tenacity/__init__.py:317-341`，内部 `wrapped_f` 每次调用 `self.copy()` 后执行 `copy(f, *args, **kw)`，并挂载 `retry`/`retry_with`/`statistics` 属性 [E4] [tenacity/__init__.py:317-341]。
- `BaseRetrying.begin` 定义于 `tenacity/__init__.py:343-347`，清空 `statistics` 并设置 `start_time`、`attempt_number=1`、`idle_for=0` [E4] [tenacity/__init__.py:343-347]。
- `BaseRetrying._add_action_func`、`_run_retry`、`_run_wait`、`_run_stop`、`iter` 为同步版本，定义于 `tenacity/__init__.py:349-372`，其中 `iter` 对每个 action 直接 `result = action(retry_state)`（无 `await`）[E4] [tenacity/__init__.py:349-372]。
- `BaseRetrying._begin_iter` 定义于 `tenacity/__init__.py:374-389`：`iter_state.reset()`；若 `retry_state.outcome is None` 则加入 `before`（若非 None）与 `lambda rs: DoAttempt()` 并返回；否则计算 `is_explicit_retry`，非显式重试时加入 `_run_retry`，随后加入 `_post_retry_check_actions` [E4] [tenacity/__init__.py:374-389]。
- `BaseRetrying._post_retry_check_actions` 定义于 `tenacity/__init__.py:391-401`：非重试时加入 `lambda rs: rs.outcome.result()`；否则依次加入 `after`（若非 None）、`_run_wait`、`_run_stop`、`_post_stop_check_actions` [E4] [tenacity/__init__.py:391-401]。
- `BaseRetrying._post_stop_check_actions` 定义于 `tenacity/__init__.py:403-431`：停止时若有 `retry_error_callback` 则加入之，否则加入 `exc_check`（构造 `retry_error_cls(fut)`，`reraise` 时 `raise retry_exc.reraise()`，否则 `raise retry_exc from fut.exception()`）；未停止时加入 `next_action`（设置 `next_action`、累加 `idle_for` 与 `attempt_number`）、`before_sleep`（若非 None）以及 `lambda rs: DoSleep(rs.upcoming_sleep)` [E6] [tenacity/__init__.py:403-431]。
- `BaseRetrying.__iter__` 定义于 `tenacity/__init__.py:433-445`，同步循环中 `DoSleep` 分支直接调用 `self.sleep(do)`（无 `await`）[E6][E8] [tenacity/__init__.py:433-445]。
- `BaseRetrying.__call__` 为 `@abstractmethod`，定义于 `tenacity/__init__.py:447-454` [E8] [tenacity/__init__.py:447-454]。
- `tenacity._utils.wrap_to_async_func` 签名 `(call: Callable[..., Any]) -> Callable[..., Awaitable[Any]]`，位于 `tenacity/_utils.py:104-113` [E9] [tenacity/_utils.py:104-113]。
- `tenacity._utils.is_coroutine_callable` 签名 `(call: Callable[..., Any]) -> bool`，位于 `tenacity/_utils.py:94-101` [E10] [tenacity/_utils.py:94-101]。

【架构推论与说明】

- 继承关系与模板方法结构：`BaseRetrying` 作为抽象基类（`ABC`）持有全部配置状态与重试决策流程（`_begin_iter` → `_post_retry_check_actions` → `_post_stop_check_actions` 组成的 action 链），并把 `__call__` 声明为抽象方法；`AsyncRetrying` 通过继承复用这套决策流程，仅覆写执行层（`__call__`、`iter`、`_run_*`、`_add_action_func`、`wraps`、`__iter__`/`__aiter__`/`__anext__`）以引入 `await` [E1][E2][E4][E8]。
- 异步化的核心手法是“同步逻辑 + 协程包装”：`AsyncRetrying._add_action_func` 在把 action 放入 `iter_state.actions` 之前统一用 `_utils.wrap_to_async_func` 包装，因此父类 `_begin_iter` 等加入的同步 action（如 `lambda rs: DoAttempt()`、`next_action`、`exc_check`）在异步路径下也能被 `await`；`iter` 因此可以统一 `await action(retry_state)` [E3][E4][E9]。
- 三个 `_run_*` 覆写把用户提供的 `retry`/`wait`/`stop` 策略同样经 `wrap_to_async_func` 包装后 `await`，从而允许策略本身是同步或异步可调用对象；`_run_wait` 在 `self.wait` 为假时退化为 `0.0`，与父类同步版本语义一致 [E3][E4]。
- 异步等待发生在两处：`__call__` 的 `DoSleep` 分支 `await self.sleep(do)`，以及 `__anext__` 的 `DoSleep` 分支 `await self.sleep(do)`；默认 `sleep` 为 `_portable_async_sleep`，按运行时异步库（trio 或 asyncio）选择对应 sleep 实现，因此等待是真正让出事件循环的 [E3][E5]。
- 重试循环的驱动方式：`__call__` 用 `while True` 反复 `await self.iter(...)`，依据返回的 `DoAttempt`/`DoSleep`/其他值分派；`DoAttempt` 时执行被包装函数并按 `is_coroutine_callable` 决定是否 `await`，异常与结果分别写入 `retry_state`，下一轮 `iter` 据此重新构建 action 链 [E3][E4]。
- 状态隔离：`statistics` 与 `iter_state` 基于 `threading.local`，而 `wraps` 每次调用都 `self.copy()` 生成新实例，避免同一包装函数重入时互相覆盖上下文 [E4][E5][E7]。
- `AsyncRetrying` 显式禁用同步迭代（`__iter__` 抛 `TypeError`）并提供 `__aiter__`/`__anext__` 异步迭代协议，说明其设计上只支持 `async for` 与 `await` 两种使用形态 [E5]。

【未核实缺口/盲区】

- `tenacity/_utils.py:94-101` 的 `is_coroutine_callable` 与 `tenacity/_utils.py:104-113` 的 `wrap_to_async_func` 仅核实了签名与位置，函数体实现未读取，因此“如何判定协程可调用对象”“如何包装同步函数为协程”的具体机制未确认 [E9][E10]。
- `RetryCallState`（含 `set_exception`、`set_result`、`prepare_for_next_attempt`、`seconds_since_start`、`upcoming_sleep`、`next_action`、`idle_for`）与 `IterState`（含 `reset`、`actions`、`retry_run_result`、`stop_run_result`、`is_explicit_retry`）的类定义与实现未读取。
- `AttemptManager`、`DoAttempt`、`DoSleep`、`RetryAction`、`RetryError` 的定义与行为未核实。
- `_portable_async_sleep` 中 `trio`/`sniffio` 分支的实际运行行为未通过测试或调用链验证，仅依据源码文本。
- `AsyncRetrying` 在 `tenacity/__init__.py:694` 的 `__all__` 重导出关系仅由工具提示给出（unresolved hint），未读取该行确认。
- 未追踪 `AsyncRetrying` 的外部调用方（如 `tenacity.asyncio.retry` 装饰器或 `AsyncRetrying.wraps` 的使用点），也未核实 `tenacity/asyncio/retry.py` 中 `RetryBaseT` 的定义。
- `BaseRetrying` 中 `_first_set`、`_unset`、`sleep`、`stop_never`、`wait_none`、`before_nothing`、`after_nothing` 等模块级辅助符号的实现未读取。
----------------------------------------------------------------
🔎 [证据核验与底账]
   • 核验结论: ✅ 绑定引用全部通过账本核验
   • 引用统计: 绑定 ID [E1, E2, E3, E5, E7, E4, E6, E8, E9, E10] ｜ 正文覆盖 21 ｜ 仅坐标/单行 2 ｜ 未验证 0
   • 核验告警:
      - 引用 [tenacity/_utils.py:104-113] 仅命中 symbol_signature（E9），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
      - 引用 [tenacity/_utils.py:94-101] 仅命中 symbol_signature（E10），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
   • 证据底账（共 10 条，供人工复核）:
      - [E1] (symbol_signature) tenacity/asyncio/__init__.py:67-200 [sha256:585b381a] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E2] (symbol_signature) tenacity/__init__.py:215-454 [sha256:295a9311] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E3] (snippet_body) tenacity/asyncio/__init__.py:1-159 [截断] [sha256:b8f55c40] ｜ 截断片段，仅已返回区间可作正文依据。
      - [E4] (snippet_body) tenacity/__init__.py:215-405 [截断] [sha256:97973183] ｜ 截断片段，仅已返回区间可作正文依据。
      - [E5] (snippet_body) tenacity/asyncio/__init__.py:159-192 [截断] [sha256:6937d6bd] ｜ 截断片段，仅已返回区间可作正文依据。
      - [E6] (snippet_body) tenacity/__init__.py:403-441 [截断] [sha256:a2c46ba6] ｜ 截断片段，仅已返回区间可作正文依据。
      - [E7] (snippet_body) tenacity/asyncio/__init__.py:192-210 [sha256:b62d6d3e]
      - [E8] (snippet_body) tenacity/__init__.py:441-454 [sha256:e198bdf0]
      - [E9] (symbol_signature) tenacity/_utils.py:104-113 [sha256:b7099183] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E10] (symbol_signature) tenacity/_utils.py:94-101 [sha256:c254ef93] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
================================================================

## 任务 2：短规范对照盲测（`/verify-spec --yes` 真实模型）
- **规则拆解**: 4 条 | 耗时: 33.10s

# 规范一致性审计报告

- **目标工程**: `D:/Dev/code/agent/agent-project/eval/fixtures/external_target`
- **代码修订版本**: `e62b4b96515373d34f8dc6f629337dd8aad5e109(dirty)`
- **四态汇总**: 共 4 条 | ✅ 符合 3 | ❌ 违规 0 | ⚠️ 证据不足 1 | ➖ 不适用 0 | 🛡️ 程序降级 1
- **成本基线**: 工具调用 22 次 | 总 Token 72,580 | 总耗时 30.05s

## 审计告警
- ⚠️ R1: 自动定位未找到候选代码，可人工补充或交由审计阶段按证据不足处理。
- ⚠️ R1: 已触发程序降级 -> INSUFFICIENT_EVIDENCE（回答包含 4 处未在已读账本中核验通过的物理行号引用）

## 四态审计矩阵对比表

| 规则 | 标题 | 最终判决 | 模型原判 | S2候选(人工介入) | 引用核验(正文/坐标/未验) | 工具/Token/耗时 | 核心结论 |
|---|---|---|---|---|---|---|---|
| R1 | 禁止使用 os.system 执行外部命令 | ⚠️ INSUFFICIENT_EVIDENCE（证据不足） | COMPLIANT → 降级 | 0 (无) | 2/3/4 | 8次 / 22,668 / 8.92s | - 全仓 13 个 Python 文件经检索均无 `os.system` 调用，且无任何文件导入 `os` 模块，因此… |
| R2 | async_retry_base 必须继承 retry… | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 4/2/0 | 5次 / 17,643 / 6.98s | - `tenacity/asyncio/retry.py` 中的 `async_retry_base` 类定义直接以 … |
| R3 | async_retry_base 必须定义异步抽象方法… | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 5/0/0 | 4次 / 13,664 / 6.72s | `tenacity/asyncio/retry.py` 中的 `async_retry_base` 类在第 29-31… |
| R4 | wait_exponential 必须包含最大等待上限… | ✅ COMPLIANT（符合） | COMPLIANT | 5 (无) | 5/0/0 | 5次 / 18,605 / 7.42s | - `wait_exponential.__init__` 的参数列表明确包含名为 `max` 的最大等待上限参数，默… |

## 逐条规则审计明细

### [R1] 禁止使用 os.system 执行外部命令 — ⚠️ INSUFFICIENT_EVIDENCE（证据不足）
- **规约要求**: 工程业务代码中不得出现 os.system 调用（包括 os.system(...) 的任何形式），执行外部命令须改用其他方式。 （出处: `eval/fixtures/external_target_spec.md:3-5`）
- **适用范围**: 工程业务代码（全仓业务代码，不含测试/工具脚本以外的说明）
- **🛡️ 程序防幻觉降级**: 模型原判 `COMPLIANT` → 强制降级为 `INSUFFICIENT_EVIDENCE`（原因：回答包含 4 处未在已读账本中核验通过的物理行号引用）
- **判决结论**: - 全仓 13 个 Python 文件经检索均无 `os.system` 调用，且无任何文件导入 `os` 模块，因此不存在别名导入或变量重绑定绕过静态扫描的可能。
- 唯一命中 "system" 的文本位于 `tenacity/wait.py` 的类文档字符串中，属于自然语言描述而非代码调用，不构成违规。

**代码证据与事实**:
- [E1] [tenacity/wait.py:215-215] 全仓检索 "system" 仅命中 1 处，为文档字符串中的 "distributed systems" 一词，非函数调用。
- [E2] [tenacity/wait.py:205-225] 读取该区间正文确认：第 211 行 `class wait_random_exponential(wait_exponential):` 后为纯 docstring 文本，第 215 行 "uncoordinated processes for a shared resource in distributed systems" 属说明性文字，无任何 `os.system(...)` 调用。
- [E3] [tenacity/__init__.py:18-22] 导入为 `dataclasses`、`functools`、`sys`、`threading`、`time`，无 `os`。
- [E10] [tenacity/_utils.py:18-18] 导入为 `sys`，无 `os`。
- [E32] [tenacity/nap.py:18-19] 导入为 `time`、`typing`，无 `os`。
- [E44] [tenacity/tornadoweb.py:15-16] 导入为 `sys`、`typing`，无 `os`。
- [E49] [tenacity/wait.py:17-19] 导入为 `abc`、`random`、`typing`，无 `os`。
- [E53] [tenacity/__init__.py:152-152] `getattr(self, field)` 仅用于 `__repr__` 字段取值，非动态导入或命令执行。
- [E54] [tenacity/_utils.py:100-100] `getattr(call, "__call__", None)` 用于获取可调用对象，非动态导入或命令执行。
- 全仓检索 `os.system` 返回 0 处匹配（扫描 13 个文件）；检索 `import os` 返回 0 处匹配；检索 `subprocess|popen|Popen|check_output|check_call|run(` 返回 0 处匹配；检索 `__import__|importlib|exec(|eval(` 仅命中上述两处无害 `getattr`。

- **已调查范围（程序实录）**: search:os.system -> 0 hits；search:import os -> 0 hits；search:system -> 1 hits；search:subprocess|popen|Popen|check_output|check_call|run\( -> 0 hits；read:tenacity/wait.py:205-225；search:^\s*(import|from)\s+\S+ -> 50 hits；search:__import__|importlib|getattr\(|exec\(|eval\( -> 2 hits；search:^\s*(import|from)\s+\S+ -> 1 hits；ast_precheck:status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0
- **AST 确定性预检**: `status=NO_SUPPORTED_FINDINGS, targets=os.system, findings=0, unresolved=0`
- **缺失线索/盲区**: - 已检索关键词：`os.system`、`import os`、`system`、`subprocess|popen|Popen|check_output|check_call|run(`、`__import__|importlib|getattr(|exec(|eval(`、`^\s*(import|from)\s+\S+`（含 next_cursor 续读）。
- 已读取正文：`tenacity/wait.py:205-225`。
- 已覆盖导入清单：`tenacity/__init__.py`、`_utils.py`、`after.py`、`asyncio/__init__.py`、`asyncio/retry.py`、`before.py`、`before_sleep.py`、`nap.py`、`retry.py`、`stop.py`、`tornadoweb.py`、`wait.py` 共 12 个文件的导入行（第 13 个文件为规约/说明类文件，未含 Python 导入）。
- 缺失线索：`tenacity/__init__.py`、`tenacity/asyncio/__init__.py`、`tenacity/tornadoweb.py` 三文件的导入检索因单文件 5 条上限被截断，但已通过 `import os` 全仓零命中与 `os.system` 全仓零命中交叉覆盖，未构成实质盲区；未逐一读取全部 12 个文件全文正文，但禁用接口的判定依赖"是否存在调用"，已由全仓文本检索与 AST 预检双重确认。
- **整改建议/说明**: - 无需整改。工程为 tenacity 重试库，业务代码不涉及外部命令执行，符合 R1 条款要求。
- 说明：AST 预检标注的别名导入、星号导入、动态反射等 unresolved 项，已通过 `import os` 全仓零命中与 `__import__|importlib` 零命中予以排除，故判定为 COMPLIANT 而非证据不足。
- **账本证据索引**: E1(tenacity/wait.py:215-215 [text_match]), E2(tenacity/wait.py:205-225 [snippet_body]), E3(tenacity/__init__.py:18-18 [text_match]), E4(tenacity/__init__.py:19-19 [text_match]), E5(tenacity/__init__.py:20-20 [text_match]), E6(tenacity/__init__.py:21-21 [text_match]), E7(tenacity/__init__.py:22-22 [text_match]), E8(tenacity/_utils.py:16-16 [text_match]), E9(tenacity/_utils.py:17-17 [text_match]), E10(tenacity/_utils.py:18-18 [text_match]), E11(tenacity/_utils.py:19-19 [text_match]), E12(tenacity/_utils.py:20-20 [text_match]), E13(tenacity/after.py:17-17 [text_match]), E14(tenacity/after.py:19-19 [text_match]), E15(tenacity/after.py:22-22 [text_match]), E16(tenacity/asyncio/__init__.py:18-18 [text_match]), E17(tenacity/asyncio/__init__.py:19-19 [text_match]), E18(tenacity/asyncio/__init__.py:20-20 [text_match]), E19(tenacity/asyncio/__init__.py:22-22 [text_match]), E20(tenacity/asyncio/__init__.py:23-23 [text_match]), E21(tenacity/asyncio/retry.py:16-16 [text_match]), E22(tenacity/asyncio/retry.py:17-17 [text_match]), E23(tenacity/asyncio/retry.py:19-19 [text_match]), E24(tenacity/asyncio/retry.py:20-20 [text_match]), E25(tenacity/asyncio/retry.py:23-23 [text_match]), E26(tenacity/before.py:17-17 [text_match]), E27(tenacity/before.py:19-19 [text_match]), E28(tenacity/before.py:22-22 [text_match]), E29(tenacity/before_sleep.py:17-17 [text_match]), E30(tenacity/before_sleep.py:19-19 [text_match]), E31(tenacity/before_sleep.py:22-22 [text_match]), E32(tenacity/nap.py:18-18 [text_match]), E33(tenacity/nap.py:19-19 [text_match]), E34(tenacity/nap.py:22-22 [text_match]), E35(tenacity/retry.py:17-17 [text_match]), E36(tenacity/retry.py:18-18 [text_match]), E37(tenacity/retry.py:19-19 [text_match]), E38(tenacity/retry.py:22-22 [text_match]), E39(tenacity/stop.py:16-16 [text_match]), E40(tenacity/stop.py:17-17 [text_match]), E41(tenacity/stop.py:19-19 [text_match]), E42(tenacity/stop.py:22-22 [text_match]), E43(tenacity/stop.py:24-24 [text_match]), E44(tenacity/tornadoweb.py:15-15 [text_match]), E45(tenacity/tornadoweb.py:16-16 [text_match]), E46(tenacity/tornadoweb.py:18-18 [text_match]), E47(tenacity/tornadoweb.py:19-19 [text_match]), E48(tenacity/tornadoweb.py:20-20 [text_match]), E49(tenacity/wait.py:17-17 [text_match]), E50(tenacity/wait.py:18-18 [text_match]), E51(tenacity/wait.py:19-19 [text_match]), E52(tenacity/wait.py:21-21 [text_match]), E53(tenacity/__init__.py:152-152 [text_match]), E54(tenacity/_utils.py:100-100 [text_match]), E55(tenacity/wait.py:24-24 [text_match])
- **核验提示**: ⚠️ 引用 [tenacity/__init__.py:18-22] 超出账本实际返回行号区间，已标为未验证。
- **核验提示**: ⚠️ 引用 [tenacity/_utils.py:18-18] 仅命中 text_match（E10），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [tenacity/nap.py:18-19] 超出账本实际返回行号区间，已标为未验证。
- **核验提示**: ⚠️ 引用 [tenacity/tornadoweb.py:15-16] 超出账本实际返回行号区间，已标为未验证。
- **核验提示**: ⚠️ 引用 [tenacity/wait.py:17-19] 超出账本实际返回行号区间，已标为未验证。
- **核验提示**: ⚠️ 引用 [tenacity/__init__.py:152-152] 仅命中 text_match（E53），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [tenacity/_utils.py:100-100] 仅命中 text_match（E54），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 探查阶段触及预算上限后由预留总结收口（explore_turns_exhausted(4/4)），建议人工复核完整度

### [R2] async_retry_base 必须继承 retry_base — ✅ COMPLIANT（符合）
- **规约要求**: tenacity/asyncio/retry.py 中定义的 async_retry_base 类必须直接或间接继承自同步基类 retry_base。 （出处: `eval/fixtures/external_target_spec.md:6-8`）
- **适用范围**: tenacity/asyncio/retry.py 中的 async_retry_base 类定义
- **判决结论**: - `tenacity/asyncio/retry.py` 中的 `async_retry_base` 类定义直接以 `retry_base` 为基类，满足“必须直接或间接继承自同步基类 retry_base”的要求。
- 导入链已核实：`tenacity/asyncio/retry.py` 从 `tenacity` 导入 `retry_base`，而 `tenacity/__init__.py` 又从 `.retry` 重导出同一个 `retry_base`，因此继承关系指向 `tenacity/retry.py` 中定义的同步基类，不存在同名但不同类的歧义。

**代码证据与事实**:
- [E1] [tenacity/asyncio/retry.py:26-51] 符号索引显示 `tenacity.asyncio.retry.async_retry_base` 为 class，基类列表为 `["retry_base"]`。
- [E3] [tenacity/asyncio/retry.py:19-26] 正文显示 `from tenacity import retry_base`，随后 `class async_retry_base(retry_base):`，即直接继承。
- [E3] [tenacity/asyncio/retry.py:29-31] 该类以 `@abc.abstractmethod` 覆写 `async def __call__(self, retry_state) -> bool`，属于对同步基类抽象方法的异步化覆写，未改变继承关系。
- [E4] [tenacity/retry.py:25-30] 正文显示 `class retry_base(abc.ABC):` 及其抽象方法 `__call__`，即同步基类的真实定义位置。
- [E5] [tenacity/__init__.py:32-32] 正文显示 `from .retry import retry_base  # noqa`，证实 `tenacity.retry_base` 是 `tenacity/retry.py` 中同名类的重导出，导入解析无歧义。
- [E2] [tenacity/retry.py:25-42] 符号索引确认 `tenacity.retry.retry_base` 定义于 `tenacity/retry.py:25-42`，基类为 `abc.ABC`。

- **已调查范围（程序实录）**: candidate:tenacity/asyncio/__init__.py:41-100；candidate:tenacity/__init__.py:605-605；candidate:tenacity/__init__.py:609-625；candidate:tenacity/__init__.py:629-648；candidate:tenacity/__init__.py:651-685；symbol:async_retry_base -> 1 hits；symbol:retry_base -> 1 hits；read:tenacity/asyncio/retry.py:1-60；read:tenacity/retry.py:1-45；search:retry_base (tenacity/__init__.py) -> 5 hits
- **分支与上游调用链静态上下文**:
  - 局部: tenacity.retry (tenacity/__init__.py:605-605) | 条件守卫: 无显式 if 守卫
- **缺失线索/盲区**: - 已读取：`tenacity/asyncio/retry.py:1-45`（含类定义与导入）、`tenacity/retry.py:1-45`（同步基类定义）。
- 已检索：`lookup_symbol` 查询 `async_retry_base`、`retry_base`；`search_text` 在 `tenacity/__init__.py` 中检索 `retry_base`（命中 5 处，含重导出与 `isinstance` 使用）。
- 候选 C1（`tenacity/asyncio/__init__.py:41-100`）与 C2–C5（`tenacity/__init__.py` 中 `retry` 装饰器相关区间）属于 S2 粗筛的旁支线索，与本条款“类继承关系”判定无直接关联，未逐一展开读取；不影响本判决结论。
- 无明显缺口：继承关系为静态类定义事实，不涉及动态派发或外部配置。
- **整改建议/说明**: - 无需整改。当前实现与 [R2] 完全一致；建议保留 `tenacity/asyncio/retry.py` 中 `from tenacity import retry_base` 的显式导入方式，避免后续重构时改为本地重复定义同名基类而破坏该继承约束。
- **账本证据索引**: E1(tenacity/asyncio/retry.py:26-51 [symbol_signature]), E2(tenacity/retry.py:25-42 [symbol_signature]), E3(tenacity/asyncio/retry.py:1-45 [snippet_body]), E4(tenacity/retry.py:1-45 [snippet_body]), E5(tenacity/__init__.py:32-32 [text_match]), E6(tenacity/__init__.py:246-246 [text_match]), E7(tenacity/__init__.py:663-663 [text_match]), E8(tenacity/__init__.py:665-665 [text_match]), E9(tenacity/__init__.py:695-695 [text_match])
- **核验提示**: ⚠️ 引用 [tenacity/asyncio/retry.py:26-51] 仅命中 symbol_signature（E1），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
- **核验提示**: ⚠️ 引用 [tenacity/__init__.py:32-32] 仅命中 text_match（E5），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。

### [R3] async_retry_base 必须定义异步抽象方法 __call__ — ✅ COMPLIANT（符合）
- **规约要求**: async_retry_base 类中必须定义名为 __call__ 的异步抽象方法（async def __call__，并带抽象方法装饰）。 （出处: `eval/fixtures/external_target_spec.md:6-8`）
- **适用范围**: tenacity/asyncio/retry.py 中的 async_retry_base 类
- **判决结论**: `tenacity/asyncio/retry.py` 中的 `async_retry_base` 类在第 29-31 行明确定义了 `@abc.abstractmethod` 装饰的 `async def __call__(self, retry_state) -> bool`，完全满足 [R3] 关于“异步 + 抽象方法 + 方法名为 `__call__`”的全部要求。

**代码证据与事实**:
- [E1] [tenacity/asyncio/retry.py:26-31] `class async_retry_base(retry_base):` 类定义存在，其类体内第 29 行 `@abc.abstractmethod` 装饰器紧接第 30 行 `async def __call__(self, retry_state: "RetryCallState") -> bool:`，第 31 行函数体为 `pass`——同时满足“方法名为 `__call__`”“异步（async def）”“抽象方法（abc.abstractmethod）”三项约束。
- [E1] [tenacity/asyncio/retry.py:16-20] 文件顶部 `import abc` 与 `from tenacity import retry_base`，证实 `abc.abstractmethod` 与基类 `retry_base` 均为真实导入，非注释或字符串。
- [E3] [tenacity/asyncio/retry.py:33-51] 类内其余方法为 `__and__`、`__rand__`、`__or__`、`__ror__`，均为同步运算符重载，未出现第二个 `__call__` 定义，不存在覆盖或冲突。
- [E2] [tenacity/asyncio/retry.py:59-95] 子类 `retry_if_exception`（第 67 行）与 `retry_if_result`（第 88 行）均以 `async def __call__` 覆写该抽象方法，佐证基类抽象契约被正确继承与实现。
- [E4] [tenacity/asyncio/retry.py:30-30] 全文件 `__call__` 搜索命中首条即第 30 行的 `async def __call__`，与正文读取结果一致。

- **已调查范围（程序实录）**: candidate:tenacity/asyncio/__init__.py:41-100；candidate:tenacity/asyncio/retry.py:1-60；candidate:tenacity/asyncio/retry.py:81-125；candidate:tenacity/asyncio/retry.py:41-100；candidate:tenacity/__init__.py:641-700；read:tenacity/asyncio/retry.py:1-60；read:tenacity/asyncio/retry.py:60-130；read:tenacity/asyncio/retry.py:45-60；search:__call__ (tenacity/asyncio/retry.py) -> 5 hits
- **分支与上游调用链静态上下文**:
  - 局部: tenacity.asyncio.retry.async_retry_base.__rand__ (tenacity/asyncio/retry.py:38-41) | 条件守卫: 无显式 if 守卫
  - 局部: tenacity.retry (tenacity/__init__.py:629-648) | 条件守卫: 无显式 if 守卫
- **缺失线索/盲区**: - 已读取：`tenacity/asyncio/retry.py` 第 1-45 行、45-60 行、60-100 行（覆盖 `async_retry_base` 完整类体 26-51 行及两个子类实现）。
- 已检索：`tenacity/asyncio/retry.py` 内 `__call__` 全部命中（5 条，含 2 条 RuntimeError 字符串，非定义）。
- 未逐一读取：候选 [C1] `tenacity/asyncio/__init__.py:41-100`、[C5] `tenacity/__init__.py:641-700` 及 W12 列出的 `.__rand__`/`.retry` 属性访问点。这些属于调用方/导出侧线索，与本条款“类内是否定义异步抽象 `__call__`”的判定无因果关系，不影响结论；条款适用范围明确限定为 `async_retry_base` 类本身，已完整核实。
- 无明显缺口。
- **整改建议/说明**: - 无需整改。当前实现与 [R3] 一致；建议保留 `# type: ignore[override]` 注释以说明与同步基类 `retry_base.__call__` 的签名差异，避免后续被误“修正”为同步方法而破坏该规约。
- **账本证据索引**: E1(tenacity/asyncio/retry.py:1-45 [snippet_body]), E2(tenacity/asyncio/retry.py:60-100 [snippet_body]), E3(tenacity/asyncio/retry.py:45-60 [snippet_body]), E4(tenacity/asyncio/retry.py:30-30 [text_match]), E5(tenacity/asyncio/retry.py:67-67 [text_match]), E6(tenacity/asyncio/retry.py:69-69 [text_match]), E7(tenacity/asyncio/retry.py:88-88 [text_match]), E8(tenacity/asyncio/retry.py:90-90 [text_match])

### [R4] wait_exponential 必须包含最大等待上限参数 max — ✅ COMPLIANT（符合）
- **规约要求**: wait_exponential 的初始化参数列表必须包含最大等待上限参数 max，且不得为无默认上限的实现（即必须存在上限约束）。 （出处: `eval/fixtures/external_target_spec.md:9-10`）
- **适用范围**: wait_exponential 的初始化参数定义
- **判决结论**: - `wait_exponential.__init__` 的参数列表明确包含名为 `max` 的最大等待上限参数，默认值为 `_utils.MAX_WAIT`，且该常量是有限数值（`sys.maxsize / 2`），并非无上限实现，符合 R4 条款要求。

**代码证据与事实**:
- [E2] [tenacity/wait.py:177-208] `wait_exponential` 类定义于 tenacity/wait.py，基类为 `wait_base`。
- [E3] [tenacity/wait.py:190-200] `__init__` 参数列表为 `multiplier=1, max=_utils.time_unit_type=_utils.MAX_WAIT, exp_base=2, min=0`，存在名为 `max` 的上限参数，且 `self.max = _utils.to_seconds(max)` 被保存。
- [E3] [tenacity/wait.py:202-208] `__call__` 中 `return max(max(0, self.min), min(result, self.max))`，并在 `OverflowError` 时 `return self.max`，上限约束在运行时实际生效。
- [E4] [tenacity/_utils.py:25-25] `MAX_WAIT = sys.maxsize / 2`，为有限数值上限，非无界哨兵。
- [E5] [tenacity/_utils.py:18-32] 确认 `MAX_WAIT` 定义上下文（`import sys` 后定义），语义为有限最大值。

- **已调查范围（程序实录）**: candidate:tenacity/wait.py:161-220；candidate:tenacity/wait.py:201-260；candidate:tenacity/wait.py:241-273；candidate:tenacity/wait.py:177-208；candidate:tenacity/wait.py:121-180；read:tenacity/wait.py:150-230；symbol:wait_exponential -> 1 hits；read:tenacity/wait.py:186-230；search:MAX_WAIT (tenacity/_utils.py) -> 1 hits；read:tenacity/_utils.py:18-32
- **缺失线索/盲区**: - 已读取：tenacity/wait.py:150-186、186-222（`wait_exponential` 及 `wait_incrementing` 正文）、tenacity/_utils.py:18-32。
- 已检索：`wait_exponential` 符号定义（唯一匹配 tenacity/wait.py:177-208）、`MAX_WAIT` 于 _utils.py。
- 缺失/未核实：`wait_random_exponential`（tenacity/wait.py:211 起）的 `__init__` 正文未读取，但其继承自 `wait_exponential`，不影响本条款对 `wait_exponential` 本身的判定；`tenacity/__init__.py:694` 的跨模块重导出未展开核实（仅为导出，不改变参数定义）。
- **整改建议/说明**: - 实现与 R4 一致，无需整改。`max` 参数存在且默认值为有限上限 `MAX_WAIT`，运行时通过 `min(result, self.max)` 强制约束，满足“必须存在上限约束”的要求。
- **账本证据索引**: E1(tenacity/wait.py:150-186 [snippet_body]), E2(tenacity/wait.py:177-208 [symbol_signature]), E3(tenacity/wait.py:186-222 [snippet_body]), E4(tenacity/_utils.py:25-25 [text_match]), E5(tenacity/_utils.py:18-32 [snippet_body])
- **核验提示**: ⚠️ 探查阶段触及预算上限后由预留总结收口（explore_turns_exhausted(4/4)），建议人工复核完整度


## 任务 3：历史 PR Diff 影响盲测（修改 `after_nothing` 签名与 `retry_base` 类体）
- **扇出命中业务文件**: `['tenacity/__init__.py', 'tenacity/retry.py']`
- **关键盲测暴露缺陷**:
  - `tenacity/asyncio/__init__.py` 通过 `from tenacity import after_nothing`（经 `tenacity/__init__.py` 重导出）引用 `tenacity.after.after_nothing`；
  - `tenacity/asyncio/retry.py` 通过 `from tenacity import retry_base`（经 `tenacity/__init__.py` 重导出）继承 `tenacity.retry.retry_base`；
  - 修复前 `tenacity/asyncio/__init__.py` 是否被检出: `False`
  - 修复前 `tenacity/asyncio/retry.py` 是否被检出: `False`

# Git Diff 变更影响审查报告

## 0. 比对范围与符号变更树
- **仓库路径**: `C:/Users/Administrator/AppData/Local/Temp/w15_tenacity_diff_4ilxorr7/tenacity_repo`
- **比对范围**: `range` | `old=e1bfcb3f3bacc3150e17ebecc8e37848215ec827 (e1bfcb3f)` -> `new=885236f1f527b5ec1ba9db9fe8577b53190a3eea (885236f1)`
- **变更概况**: 文件 2 个（Python 2 个，+2 / -1）| 变更符号 2 个（新增 0 / 修改 2 / 删除 0 / 重命名 0）
- **扇出扫描范围**: 业务文件 12 个 / 测试文件 0 个

- **`[M] tenacity/after.py`**
  - `[modified/function/sig_changed]` `tenacity.after.after_nothing` (old=[old@e1bfcb3f:tenacity/after.py:25-26] -> new=[new@885236f1:tenacity/after.py:25-26])
- **`[M] tenacity/retry.py`**
  - `[modified/class]` `tenacity.retry.retry_base` (old=[old@e1bfcb3f:tenacity/retry.py:25-42] -> new=[new@885236f1:tenacity/retry.py:25-43])

## 【破坏性变更风险】

- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认

## 【潜在隐患】

- `[CONTRACT_DEF][required_param_added]` `tenacity.after.after_nothing`: 新增必填位置参数 'strict'（无默认值），未传该参数的既有调用方将触发 TypeError。（当前仓库静态扇出未检出对应破坏调用点，但对外部调用方仍具破坏风险）
- `[HIGH][业务]` [new@885236f1:tenacity/__init__.py:223] -> `tenacity.after.after_nothing`: 目标符号存在确定性契约变动（required_param_added），当前调用点含动态解包或需人工确认消费方式。
- `[HIGH][业务]` [new@885236f1:tenacity/__init__.py:639] -> `tenacity.after.after_nothing`: 目标符号存在确定性契约变动（required_param_added），当前调用点含动态解包或需人工确认消费方式。
- `[MEDIUM][业务]` [new@885236f1:tenacity/__init__.py:246] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/__init__.py:663] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:46] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:49] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:59] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:69] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:143] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:173] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:189] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:266] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:269] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:276] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:279] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。

## 【建议补充验证】

- 未定位到直接关联的候选测试文件，建议针对变更符号补充单测或集成回归测试（缺少测试不否定已有静态破坏证据）。
- 优先人工复核阶段 ② 中标记为 HIGH 的候选调用点与签名/返回值消费逻辑。

## 【未确认部分】

- 尚未执行修改前/后同环境测试对比探针（需用户明确授权 `--run-tests` 并在隔离副本中运行）。
- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认

## 阶段 ①：引用了变更符号的位置（事实清单）

### 1.1 业务代码引用（共 15 处：直接 15 / 同名属性存疑 0）
- `[direct]` [new@885236f1:tenacity/__init__.py:223] -> `tenacity.after.after_nothing` | `after: t.Callable[["RetryCallState"], None] = after_nothing,`
- `[direct]` [new@885236f1:tenacity/__init__.py:639] -> `tenacity.after.after_nothing` | `] = after_nothing,`
- `[direct]` [new@885236f1:tenacity/__init__.py:246] -> `tenacity.retry.retry_base` | `retry: t.Union[retry_base, object] = _unset,`
- `[direct]` [new@885236f1:tenacity/__init__.py:663] -> `tenacity.retry.retry_base` | `if isinstance(f, retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:46] -> `tenacity.retry.retry_base` | `RetryBaseT = typing.Union[retry_base, typing.Callable[["RetryCallState"], bool]]`
- `[direct]` [new@885236f1:tenacity/retry.py:49] -> `tenacity.retry.retry_base` | `class _retry_never(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:59] -> `tenacity.retry.retry_base` | `class _retry_always(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:69] -> `tenacity.retry.retry_base` | `class retry_if_exception(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:143] -> `tenacity.retry.retry_base` | `class retry_if_exception_cause_type(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:173] -> `tenacity.retry.retry_base` | `class retry_if_result(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:189] -> `tenacity.retry.retry_base` | `class retry_if_not_result(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:266] -> `tenacity.retry.retry_base` | `class retry_any(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:269] -> `tenacity.retry.retry_base` | `def __init__(self, *retries: retry_base) -> None:`
- `[direct]` [new@885236f1:tenacity/retry.py:276] -> `tenacity.retry.retry_base` | `class retry_all(retry_base):`
- `[direct]` [new@885236f1:tenacity/retry.py:279] -> `tenacity.retry.retry_base` | `def __init__(self, *retries: retry_base) -> None:`

### 1.2 测试代码引用（共 0 处：直接 0 / 同名属性存疑 0）
- （无测试代码引用命中）

## 阶段 ②：候选受影响位置（共 15 处，尚未定性破坏）

- `[HIGH][业务]` [new@885236f1:tenacity/__init__.py:223] -> `tenacity.after.after_nothing`: 目标符号存在确定性契约变动（required_param_added），当前调用点含动态解包或需人工确认消费方式。（建议：核对实参传递与返回值字段消费是否兼容新契约。）
- `[HIGH][业务]` [new@885236f1:tenacity/__init__.py:639] -> `tenacity.after.after_nothing`: 目标符号存在确定性契约变动（required_param_added），当前调用点含动态解包或需人工确认消费方式。（建议：核对实参传递与返回值字段消费是否兼容新契约。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/__init__.py:246] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/__init__.py:663] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:46] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:49] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:59] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:69] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:143] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:173] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:189] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:266] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:269] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:276] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）
- `[MEDIUM][业务]` [new@885236f1:tenacity/retry.py:279] -> `tenacity.retry.retry_base`: 目标符号发生 modified 变更（direct），可能产生逻辑行为或返回值语义波及。（建议：结合变更 diff 与相关测试验证该调用路径行为是否符合预期。）

## 阶段 ③：经调查确认存在破坏的位置（共 0 处）

- 在已检查调用位置与已执行测试范围内，未发现破坏；其他运行时行为尚未确认
