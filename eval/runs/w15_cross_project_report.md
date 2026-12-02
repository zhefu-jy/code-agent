# W15 跨工程泛化复测与独立验收报告

## 一、三工程静态索引与结构泛化对照

| 工程 | 布局 | Python 源码文件 | 内部模块 | AST 符号 | Import 边 | 索引耗时 | AST 未解析 | Import 未解析 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `code-agent` (自举) | `src` | 43 | 43 | 637 | 644 | 284.0 ms | 180 | 0 |
| `mini_repo` (第一外部工程) | `flat` | 6 | 6 | 37 | 36 | 7.7 ms | 0 | 0 |
| `tenacity` (第二陌生开源工程) | `flat` | 12 | 12 | 237 | 128 | 32.8 ms | 46 | 0 |

## 二、W15 S2 盲测暴露缺陷与 S3 通用结构修复前后对比（开发集回归）

1. **通用缺陷 1（包 `__init__.py` 重导出跨模块引用盲区）**：
   - 现象：`tenacity/asyncio/__init__.py` 通过 `from tenacity import after_nothing`、`tenacity/asyncio/retry.py` 通过 `from tenacity import retry_base` 引用重导出符号，修复前 `reference_tools` 与 `impact_fanout` 仅比对原始定义模块，导致两文件完全漏检（修复前命中：`['tenacity/__init__.py', 'tenacity/retry.py']`）。
   - 通用修复：在 `reference_tools.py` 新增带环检测的静态 `build_reexport_map` 并在 `find_references` 与 `impact_fanout` 统一还原重导出别名（零工程特判）。
   - 复测结果：命中业务文件扩展至 `['tenacity/__init__.py', 'tenacity/asyncio/__init__.py', 'tenacity/asyncio/retry.py', 'tenacity/retry.py']`，`tenacity/asyncio/__init__.py` 与 `tenacity/asyncio/retry.py` 均被精准检出。

2. **通用缺陷 2（连续单行 `text_match` 区间合并核验）**：
   - 现象：W15 S2 规范核查 R1 中 `search_text` 返回了连续单行 18~22（E3~E7），模型汇总引用 `[tenacity/__init__.py:18-22]` 被 `EvidenceLedger` 判为 `UNVERIFIED` 触发误降级。
   - 通用修复：在 `evidence_ledger.py` 对非正文证据也按 `_merge_line_ranges` 合并真正连续的区间并限定归入 `COORDINATE_ONLY`，若中间存在断档仍严格判 `UNVERIFIED`。

## 三、修复后独立未调优任务验收（零调优接触）

- **独立任务**：修改 `tenacity/before.py` 中 `before_nothing` 签名（新增必填参数 `tag: str`），验证跨包重导出引用扇出。
- **事前预期**：`find_references('before_nothing')` 与 `/review-diff` 均须检出 `tenacity/__init__.py` 与 `tenacity/asyncio/__init__.py`。
- **实跑结果**：`find_references` 命中 3 处；Diff 扇出命中业务文件 `['tenacity/__init__.py', 'tenacity/asyncio/__init__.py']`，阶段 ③ 破坏 `[]`（has_confirmed_breakings=False）。完全符合预期。

## 四、原始盲测留痕索引
- W15 S2 冻结基线盲测原始记录（含真实 DeepSeek `/investigate` 10 步轨迹与 `/verify-spec` 四态报告）：`eval/runs/w15_external_blind_report.md`。
