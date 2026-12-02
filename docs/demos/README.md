# Code-Agent 端到端可复现 Demo 清单（v1.0）

以下 3 组 Demo 均通过统一命令行套件 `code-agent` 在真实工程上执行并落盘，任何用户在配置 `DEEPSEEK_API_KEY`（Demo 3 无需 API Key）后均可直接复现。

---

## Demo 1：模块调用链多步调查（`code-agent explore`）

- **目标工程**: `eval/fixtures/mini_repo`（外部独立平铺 Python 工程）
- **复现命令**:
  ```bash
  code-agent explore "BuildEngine.build 是如何读取 Markdown 文件、过滤草稿并生成输出页面的？" \
    --repo eval/fixtures/mini_repo \
    --out docs/demos/demo_01_explore.md
  ```
- **产物报告**: [demo_01_explore.md](demo_01_explore.md)
- **展示重点**: 多维预算守卫、原生 ReAct 自主调工具链（`lookup_symbol` / `read_file_snippet`）、三互斥板块输出与 `EvidenceLedger` 正文覆盖核验。

---

## Demo 2：规范一致性四态审计（`code-agent verify-spec`）

- **目标工程**: `eval/fixtures/spec_variants/variant_c_forbidden`（含单点 `os.system` 反例变体）
- **复现命令**:
  ```bash
  code-agent verify-spec eval/fixtures/spec_variants/spec.md \
    --repo eval/fixtures/spec_variants/variant_c_forbidden \
    --retriever bm25 --yes \
    --out docs/demos/demo_02_verify_spec.md
  ```
- **产物报告**: [demo_02_verify_spec.md](demo_02_verify_spec.md)
- **展示重点**: Markdown 条款拆解、AST 禁用接口确定性预检、上游 2 跳分支守卫防局部武断误报、四态审计矩阵与程序防幻觉降级闸门。

---

## Demo 3：Git Diff 变更影响审查（`code-agent review-diff`）

- **目标工程**: 本仓库（`.`）最近一笔真实提交 `HEAD~1..HEAD`（纯离线静态分析，无需 LLM Key）
- **复现命令**:
  ```bash
  code-agent review-diff HEAD~1..HEAD --repo . --out docs/demos/demo_03_review_diff.md
  ```
- **产物报告**: [demo_03_review_diff.md](demo_03_review_diff.md)
- **展示重点**: Old/New 双侧符号版本对齐、业务引用与测试引用分离扇出、确定性参数/返回字典契约比对、四板块严谨审查结论与有限免责边界。
