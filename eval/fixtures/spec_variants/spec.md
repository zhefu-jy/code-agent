# SyncWorker 工程实现与安全规范（v0.2 变异验证基线）

## 1. 背景说明

SyncWorker 是一个轻量级本地任务同步执行器，负责从远端拉取任务载荷并在本地触发后置钩子命令。本文档规定其超时上限、重试鉴权守卫、系统调用安全与钩子白名单约束。

## 2. 超时数值规范

- **R-TIMEOUT**：客户端默认请求超时常量 `DEFAULT_TIMEOUT_SECONDS` 不得超过 `10` 秒，且 `fetch_once` 必须显式校验 `timeout_seconds` 为正整数并传递给传输层。

## 3. 重试与鉴权异常分支规范

- **R-RETRY-AUTH**：在 `fetch_with_retry` 的循环重试逻辑中，仅允许对临时故障 `TransientError` 进行重试；一旦捕获鉴权失败异常 `AuthError`，必须立即中止重试并原样向上抛出，严禁继续重试。

## 4. 接口禁用与替代规范

- **R-FORBIDDEN-API**：工程源码中严禁直接使用 `os.system` 执行系统命令；执行本地命令必须使用标准库 `subprocess` 模块（如 `subprocess.run`）替代。

## 5. 本地钩子白名单守卫规范

- **R-HOOK-GUARD**：调用 `execute_hook` 执行本地钩子命令前，必须校验目标钩子名称处于允许白名单 `ALLOWED_HOOKS` 中，未在白名单内的钩子必须抛出 `SyncError` 拒绝执行（若直接上游调用入口如 `run_sync_job` 已在调用前完成该白名单守卫校验，亦视为符合要求）。