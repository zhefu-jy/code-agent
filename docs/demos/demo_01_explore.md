================================================================
🕵️  [代码调查报告] ⚠️ 状态: budget_exhausted ｜ 退出原因: explore_turns_exhausted(5/5)
❓ 问题: BuildEngine.build 是如何读取 Markdown 文件、过滤草稿并生成输出页面的？
📊 预算消耗: 轮数 6 ｜ 工具 10 次 ｜ Tokens 27248 (in 24830 / out 2418) ｜ 耗时 13.31s
----------------------------------------------------------------
🛠️  [工具调用日志]（共 10 步）
   [✓] T1/S1 lookup_symbol(name='BuildEngine.build') -> 成功 (returned=1) (0.0 ms)
   [✓] T1/S2 lookup_symbol(name='BuildEngine') -> 成功 (returned=1) (0.0 ms)
   [✓] T2/S3 read_file_snippet(file_path='minisite/engine.py', start_line=1, end_line=102, max_lines=120, max_chars=4000) -> 成功 (returned=102) (0.0 ms)
   [✓] T3/S4 lookup_symbol(name='is_published') -> 成功 (returned=1) (0.0 ms)
   [✓] T3/S5 lookup_symbol(name='render_html') -> 成功 (returned=3) (0.0 ms)
   [✓] T3/S6 lookup_symbol(name='include_drafts') -> 成功 (returned=0) (0.0 ms)
   [✓] T4/S7 read_file_snippet(end_line=80, file_path='minisite/models.py', max_chars=3500, max_lines=90, start_line=1) -> 成功 (returned=75) (0.0 ms)
   [✓] T4/S8 search_text(pattern='include_drafts|source_dir|output_dir', file_pattern='minisite/config.py') -> 成功 (returned=0) (0.0 ms)
   [✓] T5/S9 search_text(pattern='include_drafts', max_results=20) -> 成功 (returned=6) (16.0 ms)
   [✓] T5/S10 search_text(pattern='class SiteConfig', max_results=10) -> 成功 (returned=1) (0.0 ms)
----------------------------------------------------------------
📝 [调查结论]
【已确认代码事实】

- `BuildEngine` 类定义于 `minisite/engine.py`，行 11–102；`build` 方法签名 `(self) -> int`，行 80–102 [E1][E2] [minisite/engine.py:11-102]。
- `BuildEngine.__init__` 由 `config.source_dir`、`config.output_dir` 与 `base_dir` 组合出 `self.source_dir`、`self.output_dir` [E3] [minisite/engine.py:14-18]。
- `discover_documents` 在 `self.source_dir` 不是目录时抛出 `SourceNotFoundError` [E3] [minisite/engine.py:26-27]。
- 文件发现使用 `sorted(self.source_dir.rglob("*.txt"))`，即只匹配 `.txt` 扩展名，不匹配 `.md`/`.markdown` [E3] [minisite/engine.py:30-30]。
- 每个文件以 `file_path.stem` 作为 slug，以 `encoding="utf-8"` 读取全文，再交给 `_parse_file(raw_text, default_title=slug)` [E3] [minisite/engine.py:31-33]。
- 文档类型由 `metadata.get("type", "post").lower()` 决定：等于 `"page"` 时构造 `Page`，否则构造 `Post`；`Post` 的 `tags` 由 `metadata["tags"]` 按逗号切分并 strip 过滤空串 [E3] [minisite/engine.py:35-52]。
- 草稿过滤条件为 `if item.is_published or self.config.include_drafts:`，不满足则不入列表 [E3][E14] [minisite/engine.py:54-56]。
- `_parse_file` 为逐行解析：以 `@` 开头且含 `:` 的行按 `@key: value` 解析进 metadata，其余行进入 content_lines；标题取 `metadata["title"]`，缺省用 slug；content 以 `\n` 连接后 strip [E3] [minisite/engine.py:60-78]。
- `build` 流程：调用 `discover_documents()` → `output_dir.mkdir(parents=True, exist_ok=True)` → 对每个 doc 调用 `doc.render_html()`，写入 `output_dir/{slug}.html`（utf-8），成功则 `built_count += 1`；任何异常包装为 `RenderError(doc.slug, str(exc))` 抛出；返回 `built_count` [E3] [minisite/engine.py:89-102]。
- `BaseItem.is_published` 为 property：读取 `metadata.get("status", "published").lower()`，返回 `status != "draft"` [E4][E8] [minisite/models.py:20-24]。
- `BaseItem.render_html` 为抽象方法，抛 `NotImplementedError` [E5][E8] [minisite/models.py:26-29]。
- `Page.render_html` 输出 `<article class="page">` 包裹的 `<h1>{title}</h1>` 与 `<div class="content">{content_raw}</div>` [E6][E8] [minisite/models.py:38-45]。
- `Post.render_html` 输出 `<article class="post">`，含 `<h1>{title}</h1>`、`<time>{date_str}</time>`、`<div class="tags">` 内 `#tag` span 列表与 `<div class="body">{content_raw}</div>`；日期缺失时为 `"Unknown date"` [E7][E8] [minisite/models.py:62-75]。
- `Post.__post_init__` 在 `created_at` 为空且 metadata 含 `date` 时用 `datetime.fromisoformat` 解析，`ValueError` 时置 None [E8] [minisite/models.py:55-60]。
- `SiteConfig` 类定义于 `minisite/config.py:15`，其中 `include_drafts: bool = False` 位于行 23 [E11][E15] [minisite/config.py:15-23]。
- `include_drafts` 亦出现在 `minisite/config.py:35`（序列化字典）与 `minisite/config.py:93`（`bool(data.get("include_drafts", False))`）[E12][E13] [minisite/config.py:35-35] [minisite/config.py:93-93]。
- `minisite/cli.py:57-58` 存在 `if args.include_drafts: config.include_drafts = True` [E9][E10] [minisite/cli.py:57-58]。

【架构推论与说明】

- 关于“读取 Markdown 文件”：已核实代码并不读取 Markdown。`discover_documents` 的 glob 模式是 `*.txt`，且 `_parse_file` 的元数据语法是自定义的 `@key: value` 行前缀，而非 YAML front matter（`---` 分隔）。因此该引擎实际处理的是“带 `@key: value` 头的纯文本文件”，Markdown 扩展名文件会被静默忽略（不报错、不产出页面）。
- 草稿过滤是“白名单式”的：默认 `status` 缺省为 `published`，只有显式 `status: draft` 才被判为未发布；`include_drafts` 为真时绕过该判断，草稿也会被渲染。CLI 的 `--include-drafts` 通过直接改写 `config.include_drafts` 生效。
- 输出页面生成是“一文档一文件”的扁平结构：`{slug}.html` 直接落在 `output_dir` 根下，无目录层级、无索引页/列表页生成逻辑，`build` 的返回值仅用于统计成功写入数量。
- 错误处理粒度是“整体失败”：任一文档渲染或写入异常都会立即抛出 `RenderError` 中断整个构建，已写入的文件不会回滚，`built_count` 也不会返回。
- 内容渲染是纯字符串拼接，`content_raw` 被原样嵌入 HTML，未见转义或 Markdown→HTML 转换步骤。

【未核实缺口/盲区】

- 未读取 `minisite/config.py` 的完整正文（仅通过文本搜索命中行 15、23、35、93），`source_dir`/`output_dir` 的默认值、`SiteConfig` 是否为 dataclass、以及 `from_dict`/`to_dict` 的完整逻辑均未核实；对 `config.py` 的定向搜索 `source_dir|output_dir` 返回 0 命中，与 `engine.py:17-18` 使用这两个属性存在表面矛盾，需读原文确认（可能是属性名动态生成或搜索范围/模式问题）。
- 未读取 `minisite/cli.py` 正文，`--include-drafts` 参数定义、`build` 的调用点与异常处理未核实。
- 未追踪 `BuildEngine` / `build` 的调用方（未执行 `find_references`），入口链路未确认。
- 未核实 `minisite/exceptions.py` 中 `RenderError`、`SourceNotFoundError` 的构造签名与消息格式。
- 未核实 `Page.show_in_nav`、`Post.created_at` 等字段在渲染之外是否被其他模块消费（如导航生成），也未确认是否存在未被 `engine.py` 引用的其他构建/索引模块。
- 未确认项目中是否存在 `.md` 文件样例或文档说明“支持 Markdown”，因此“不支持 Markdown”仅就 `engine.py` 当前实现成立，不能排除其他模块另行处理 Markdown。
----------------------------------------------------------------
🔎 [证据核验与底账]
   • 核验结论: ⚠️ 存在未验证项/告警
   • 引用统计: 绑定 ID [E1, E2, E3, E14, E4, E8, E5, E6, E7, E11, E15, E12, E13, E9, E10] ｜ 正文覆盖 14 ｜ 仅坐标/单行 3 ｜ 未验证 1
   • 核验告警:
      - 引用 [minisite/config.py:15-23] 超出账本实际返回行号区间，已标为未验证。
      - 引用 [minisite/config.py:35-35] 仅命中 text_match（E12），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
      - 引用 [minisite/config.py:93-93] 仅命中 text_match（E13），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
      - 引用 [minisite/cli.py:57-58] 仅命中 text_match（E9, E10），尚未通过 read_file_snippet 读取完整源码正文，不可直接充当实现逻辑依据。
   • 证据底账（共 15 条，供人工复核）:
      - [E1] (symbol_signature) minisite/engine.py:80-102 [sha256:7fd40eae] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E2] (symbol_signature) minisite/engine.py:11-102 [sha256:749f913a] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E3] (snippet_body) minisite/engine.py:1-102 [sha256:4e37d0e5]
      - [E4] (symbol_signature) minisite/models.py:21-24 [sha256:adad78d5] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E5] (symbol_signature) minisite/models.py:27-29 [sha256:2f9fc17c] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E6] (symbol_signature) minisite/models.py:38-45 [sha256:a3f64ea1] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E7] (symbol_signature) minisite/models.py:62-75 [sha256:1145fbbf] ｜ 仅包含符号定义位置与签名，未读取函数体实现。
      - [E8] (snippet_body) minisite/models.py:1-75 [sha256:94d0f1d5]
      - [E9] (text_match) minisite/cli.py:57-57 [sha256:cda24818] ｜ 仅命中单行文本预览，不代表已核实所在函数完整逻辑。
      - [E10] (text_match) minisite/cli.py:58-58 [sha256:02e101ec] ｜ 仅命中单行文本预览，不代表已核实所在函数完整逻辑。
      - [E11] (text_match) minisite/config.py:23-23 [sha256:a38a0632] ｜ 仅命中单行文本预览，不代表已核实所在函数完整逻辑。
      - [E12] (text_match) minisite/config.py:35-35 [sha256:3b4ee063] ｜ 仅命中单行文本预览，不代表已核实所在函数完整逻辑。
      - [E13] (text_match) minisite/config.py:93-93 [sha256:347c2e71] ｜ 仅命中单行文本预览，不代表已核实所在函数完整逻辑。
      - [E14] (text_match) minisite/engine.py:55-55 [sha256:6604d699] ｜ 仅命中单行文本预览，不代表已核实所在函数完整逻辑。
      - [E15] (text_match) minisite/config.py:15-15 [sha256:b139afd5] ｜ 仅命中单行文本预览，不代表已核实所在函数完整逻辑。
================================================================