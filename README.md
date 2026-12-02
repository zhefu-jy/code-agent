# Code-Agent v1.0 · 本地工程代码调查、规范核查与变更审查助手

> 一个面向中小型纯 Python 工程的本地代码工程助手：从 **AST 符号索引**、**混合检索** 与 **原生 ReAct 证据底账循环** 搭建底座，完整闭环三大高频工程任务——**模块多步调查（`explore`）**、**规范一致性四态审计（`verify-spec`）** 与 **Git Diff 变更影响审查（`review-diff`）**。

---

## 核心能力（v1.0）

1. **多步代码调查（`code-agent explore` / `/investigate`）**
   - 组合 W8 静态符号/依赖索引与 W9 只读代码工具箱（`read_file_snippet`、`lookup_symbol`、`search_text`、`find_references`、`inspect_module_deps`），运行带多维预算守卫（轮数/工具数/Token/超时）与防死锁检测的原生调查循环。
   - 内置 `EvidenceLedger` 证据底账，逐条核验模型回答绑定的 `[E#]` 与 `[file:start-end]` 物理行号，严格区分正文覆盖、仅坐标命中与未验证引用。
2. **规范一致性核查（`code-agent verify-spec` / `/verify-spec`）**
   - 支持 Markdown 短规范自动拆解 + 终端人工确认环（确认/修改/跳过/补漏）+ 静态/混合双路候选定位 + 逐条多步取证与四态判决（`COMPLIANT` / `VIOLATED` / `INSUFFICIENT_EVIDENCE` / `NOT_APPLICABLE`）。
   - 集成 AST 确定性禁用接口预检器与 2 跳上游分支守卫追查，具备程序级防幻觉与防局部武断降级闸门。
3. **Git Diff 变更影响审查（`code-agent review-diff` / `/review-diff`）**
   - 支持 5 类比对范围（工作区 / 暂存区 / 未提交 / 单提交 / 双点与三点区间），Old/New 双侧隔离加载源码并强制输出带版本侧标签的坐标（`[old@rev:path:lines]` / `[new@rev:path:lines]`）。
   - 业务引用与测试引用分离扇出（支持包 `__init__.py` 静态重导出穿透），结合确定性参数/静态返回字典契约比对与显式授权的隔离副本前后测试探针（`--run-tests`），输出【破坏性变更风险】、【潜在隐患】、【建议补充验证】、【未确认部分】四板块严谨报告。

---

## 快速安装与启动

### 1. 环境准备与可编辑安装

```bash
conda activate code-agent
pip install -e . --no-deps --no-build-isolation
```

如需运行涉及大模型的命令（`explore` / `verify-spec`），请在仓库根目录配置 `.env`：

```env
DEEPSEEK_API_KEY=your_deepseek_api_key_here
```

> 注：`review-diff` 静态变更影响审查、静态结构查询与离线冒烟测试均无需联网与 API Key。

### 2. 统一命令行套件（推荐）

所有子命令均支持统一 `--repo <工程路径>`、`--log-level {DEBUG,INFO,WARNING,ERROR}` 与标准退出码（`0` 正常、`1` 参数或运行异常、`2` 命中门禁违规/破坏）：

```bash
# 1) 多步代码调查
code-agent explore "BuildEngine.build 是如何读取 Markdown 文件并过滤草稿的？" \
  --repo eval/fixtures/mini_repo --out report_explore.md

# 2) 规范一致性核查（加 --yes 跳过交互确认，加 --fail-on-violation 启用 CI 退出码 2）
code-agent verify-spec eval/fixtures/spec_variants/spec.md \
  --repo eval/fixtures/spec_variants/variant_c_forbidden --yes --fail-on-violation

# 3) Git Diff 变更影响审查（加 --run-tests 显式授权在独立副本执行前后基线测试对比）
code-agent review-diff HEAD~1..HEAD --repo . --out report_diff.md
code-agent review-diff --staged --repo /path/to/repo --run-tests --fail-on-breaking

# 4) 不带子命令启动交互式 REPL（兼容全部斜杠命令：/search /review /structure /symbols /deps /investigate /verify-spec /review-diff）
code-agent --repo eval/fixtures/mini_repo
```

---

## 自动化验证与门禁

```bash
# 一键运行三大里程碑端到端流程冒烟套件（W10 v0.1 + W12 v0.2 + W14 v0.3）
pytest tests/smoke -v

# 运行全仓单元测试与回归套件
pytest

# 核心代码与评测脚本静态类型检查
mypy src/code_agent
mypy src eval
```

---

## 项目目录概览

```text
agent-project/
├── src/code_agent/
│   ├── analyzer/       # W8 目录扫描、AST 符号抽取、Import 依赖图与统一符号索引
│   ├── core/           # 模型抽象、引用校验、三维度判卷、Trace 记账与统一查询内核
│   ├── index/          # BM25、AST 切块、Markdown 切块、向量索引与混合检索
│   ├── orchestration/  # W10 原生 ReAct 调查循环、预算/防死锁守卫、证据底账与三板块报告
│   ├── spec/           # W11~W12 规范拆解、人工确认环、双路候选定位、AST 预检、上游分支追查与四态审计
│   ├── tools/          # W9 只读代码工具箱（带统一契约、字符预算分页与包重导出引用解析）
│   ├── vcs/            # W13~W14 Git Diff 解析、双侧符号映射、业务/测试分离扇出、契约比对与受控测试探针
│   └── cli.py          # W16 统一 CLI 命令行套件与交互 REPL 入口
├── tests/
│   ├── smoke/          # 三大核心阶段端到端冒烟套件（v0.1 / v0.2 / v0.3）
│   └── test_*.py       # 模块级离线单元测试与泛化回归测试
├── eval/
│   ├── fixtures/       # mini_repo、spec_variants（4 单变量变体）与 external_target（tenacity）
│   └── runs/           # 历次基线跑分、变异验证、场景对比与跨工程盲测报告
└── docs/
    ├── 能力边界与支持矩阵.md   # W15 权威支持范围与已知盲区声明
    ├── 16周实战复盘报告.md     # W16 项目演进与工程收获复盘
    └── demos/                 # 3 组可复现端到端 Demo 与命令输出
```

---

## 能力边界与延伸文档

- 权威支持范围与已知盲区：[docs/能力边界与支持矩阵.md](docs/能力边界与支持矩阵.md)
- 3 组可复现端到端 Demo：[docs/demos/README.md](docs/demos/README.md)
- 16 周技术演进复盘：[docs/16周实战复盘报告.md](docs/16周实战复盘报告.md)
- 原始路线与设计记录：[docs/安排.md](docs/安排.md)、[docs/方案.md](docs/方案.md)
