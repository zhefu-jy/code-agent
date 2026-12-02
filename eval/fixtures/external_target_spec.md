# Tenacity 核心实现核查规范（W15 盲测短规约）

## 1. 禁用危险执行接口
1. 工程业务代码中严禁使用 `os.system` 执行外部命令。

## 2. 异步重试策略基类约束
2. `tenacity/asyncio/retry.py` 中的 `async_retry_base` 必须继承自同步基类 `retry_base`，且定义异步抽象方法 `__call__`。

## 3. 退避等待上限保护
3. `wait_exponential` 初始化参数必须包含最大等待上限参数 `max`（不得无默认上限）。
