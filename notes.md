# Code-Agent 实战避坑备忘录 (Notes)

> 记录真实开发与评测过程中踩过的坑、底层机制缺陷与解决后的知识体系梳理。

---

## 一、代码切块与 BM25 检索避坑

### 1. 固定行数滑动窗口切块的截断陷阱
* **遇到的问题**：
  评测用例 005（行号越界校验分支）与 017（目录扫描黑名单）失败。大模型能答出一半内容，但关键状态枚举和配置项丢失，被迫声明“无依据”。
* **坑在哪里**：
  `chunk_file` 采用固定行数（如 40 行）机械切分。
  - Case 005 中，第 180 行是核心状态枚举 `LINE_OUT_OF_BOUNDS`，第 181 行起是错误提示字符串。切片正好从 181 行一刀切断，导致模型看得见错误提示却看不见枚举名；
  - Case 017 中函数签名在 61 行，配置 `ignore_dirs` 在 71 行，40 行切块在 70 行截断，配置刚好被甩到下一块。
  - **本质缺陷**：纯物理行数切块破坏了代码的语法结构完整性，容易切断函数头尾。
* **解决与演进**：
  后续必须放弃固定行数切块，升级为使用 Python 标准库 `ast` 按类和函数的语法边界进行完整切块（W5 核心任务）。

---

### 2. BM25 TF-IDF 逆向偏好导致定义处被挤出
* **遇到的问题**：
  Case 013 询问 `CitationValidationResult` 的定义文件。检索阶段虽然命中目标文件 `citation.py`，但模型最终判定“无依据”。
* **坑在哪里**：
  BM25 算法依赖词频（TF-IDF）打分。
  - `class CitationValidationResult:` 在文件第 46 行定义，在定义处该类名仅出现 1 次；
  - 而在下游校验函数中（121~196 行），该类被反复实例化了 6 次；
  - 结果：高频调用的下游片段得分大幅领先定义处的切块，在 `top_k=3` 预算下，Top-3 全被调用处占领，真正的类定义切块被挤出。大模型在上下文里只看到调用没看到定义，只能诚实拒答。
* **解决与演进**：
  BM25 缺乏语法意识，无法区分“声明”与“调用”。后续需结合语法切块对符号定义行赋予额外检索加权，或引入向量语义混合检索。

---

### 3. BM25 分词器的中文语义蒸发
* **遇到的问题**：
  当用户使用纯中文提问（如“当引用结束行号超出物理文件的总行数时”），BM25 检索效果断崖式下跌。
* **坑在哪里**：
  `tokenize_code` 底层使用 `re.findall(r'[a-zA-Z0-9]+', ...)`，只提取 ASCII 英文字母和数字。所有的中文自然语言被全部过滤，Query 分词后只剩下少量英文符号甚至为空列表。
* **解决与演进**：
  纯代码分词器适合精准符号检索，但不具备自然语言理解能力；后续必须接入 Embedding 向量模型弥补语义鸿沟。

---

### 4. 检索得分与原分块的下标绑定与 (chunk, score) 元组契约
* **遇到的问题**：
  BM25 算法计算后只返回纯浮点数得分列表（如 `[0.0, 5.8, 1.2]`），得分与切块对象的关联丢失，无法直接获知哪个分数属于哪个代码块。
* **坑在哪里**：
  若直接对分数排序（`sorted(scores)`），元素在列表中的物理索引被打乱，无法反查对应的 `CodeChunk`。
* **解决与梳理**：
  - **下标与数值绑定**：通过 `enumerate(scores)` 生成 `(idx, score)` 元组，保留原始切块数组的物理索引；
  - **提取与定向比较**：使用 `sorted(..., key=lambda x: x[1], reverse=True)[:top_k]` 明确指定拿第 1 个位置（得分）比大小并降序截取前 K 名；
  - **实体与指标合一契约**：列表推导式返回 `[(self.chunks[idx], score) ... if score > 0]` 打包结构。下游产品展现（CLI 高亮显示 Top-K 得分）与阶段三多路排序融合（RRF 权重计算）必须同时依赖“代码内容实体”与“相关性评价指标”。

---

### 5. AST 语法切块中模块头全量扫描导致的行号穿透陷阱
* **遇到的问题**：
  在实现 `ast_chunker.py` 提取模块头部 Imports 与全局定义时，`citation.py` 的首个切块被异常扩大为“第 1 行到第 95 行”，将中间的 `Citation` 类与 `extract_citations` 函数全部吞入重复打包。
* **坑在哪里**：
  初始写法使用列表推导式遍历 `tree.body` 中所有的 `(ast.Import, ast.Assign)` 节点，并用 `max(end_lineno)` 确定头部终点。然而，Python 业务文件中常常在中间或函数之间定义全局变量（如第 92 行的 `_NO_EVIDENCE_PATTERN = re.compile(...)`）。全量扫描导致 `last_line` 直接穿透至全文件末尾的变量，破坏了语义切块的局部性。
* **解决与梳理**：
  - **对称性收敛原则**：类头是从“类起始行截取至首个方法之前”；同理，模块头是从“文件第 1 行截取至首个类定义（`ClassDef`）或独立函数定义（`FunctionDef`）出现之前”；
  - **即时截断守卫**：遍历 `tree.body` 时一旦遇到类或函数即刻 `break` 刹车，严禁跨越业务边界扫描全局赋值，确保头部块严格只包含顶层 Imports 与前置全局元数据。

---

### 6. 独立方法切块后的“类名上下文孤儿”与 Prefix 索引补偿机制
* **遇到的问题**：
  当一个大类（如 `BM25CodeIndex`）的方法被单独拆分成独立切块时，针对“BM25CodeIndex search”或“BM25CodeIndex 的检索实现”提问，该方法切块的 BM25 检索得分可能为 0。
* **坑在哪里**：
  切出的方法代码块仅包含 `def search(self, ...):` 自身源码，源码文本中从头到尾未出现过父类名 `BM25CodeIndex`。基于词频统计的倒排索引无法建立方法与类的语义联系，产生“上下文孤儿”现象。
* **解决与梳理**：
  - **保持代码原貌**：不要向源码正文中硬拼注释前缀，防止破坏物理行号对齐与单测校验；
  - **元数据与索引前缀补偿**：切分方法时向 `_chunk_function` 传入 `prefix=f"{node.name}."`，在生成分词索引时显式将 `f"{prefix}{func_name}"`（如 `BM25CodeIndex.search`）注入 `tokens`。使该块在物理代码上保持纯净，但在检索维度天然具备父类命名空间权重。

---

### 7. 词法 (BM25) 与语义 (Vector) 检索的物理鸿沟与互补机制
* **遇到的问题**：
  在实际问答中，当用户使用纯自然语言或中文概念提问（如“如何校验引用合法性与出处行号”、“大模型如何做结构化输出”）时，BM25 检索得分直接为 0，完全无法召回对应代码。
* **坑在哪里**：
  - **BM25 词法硬匹配的致命盲区**：代码分词器 `tokenize_code` 主要提取 ASCII 英文字母和数字符号，过滤了纯中文自然语言；即使不被过滤，BM25 仅基于字面 Token 频次（TF-IDF）统计，在面对“结构化输出（对应 `with_structured_output`）”、“引用合法性（对应 `CitationValidationResult`）”等概念语义转换时毫无泛化能力；
  - **向量语义表征的特长与边界**：通过轻量 ONNX 本地嵌入模型（`all-MiniLM-L6-v2`）生成的语义密集向量，即便字面无一字相同，也能准确将“大模型如何做结构化输出”关联召回到 `ReviewIssue` 与 `ReviewReport`。但在精准查找特定函数变量名（如 `validate_citations`）时，向量相似度不如 BM25 纯符号倒排直接命中来得锋利。
* **解决与梳理**：
  - **确认单一检索策略必有缺陷**：纯词法检索在自然语言/中文下哑火，纯向量检索在罕见符号/精准变量定位上存在泛化模糊；
  - **统一接口为混合检索铺路**：W5 S2 建立独立 `VectorCodeIndex`，与 `BM25CodeIndex` 形成统一契约（`search(query, top_k) -> list[tuple[CodeChunk, float]]`），为 W5 S3 的双路召回与融合排序（RRF / 加权融合）提供完整基石。

---

### 8. 技术文档层级切块中的“纯父级容器空切块”与“文档语义孤儿”避坑
* **遇到的问题**：
  在实现 Markdown 技术文档切块时，遇到两大致命缺陷：
  - **空切块与 Top-K 预算浪费**：当父标题（如 `## 最重要的三条`）下未写任何正文直接紧跟子标题（`### 1. 为什么不上向量库`）时，机械切片会为父标题单独生成一个只有 1 行文字的空切块，白白浪费检索槽位；
  - **文档语义孤儿**：深层子标题切块的正文中往往仅陈述具体决策细节，未重复提及其上级分类名或文件名（如 ADR-001），用户进行宏观限定提问时因字面缺失关键词而无法召回。
* **坑在哪里**：
  - Markdown 语法是天然嵌套的树形拓扑结构，简单的顺序线性切分破坏了上下文拓扑关系；
  - 检索词袋（BM25 `tokens`）若仅提取段落正文字面，深层小节无法继承祖先节点的语义权重。
* **解决与梳理**：
  - **纯容器标题即时识别与跳过**：当检测到当前标题与紧邻的下一个标题之间没有实质正文且下个标题级别更深（`next_level > current_level and not body_text`）时，判定其为纯结构容器——**跳过独立切块生成**；
  - **标题层级栈与面包屑生成**：使用栈（Stack）在遇到同级或更高级标题时动态出栈，拼接生成完整的 `title_path`（如 `ADR-001 · 技术选型 > 最重要的三条 · 初答 > 1. 为什么阶段 1-2 不上向量库`）；
  - **检索特征无污染注入（Tokens Enrichment）**：将 `title_path` 的关键词通过 `chunk_tokens.extend(tokenize_code(title_path))` 注入倒排检索词袋。使物理正文 `content` 保持真实纯净且行号完全闭合的同时，使检索层天然具备祖先全局命名空间的命中能力。

---

## 二、评测执行器与判卷逻辑避坑

### 1. 评测定位黑盒问题（看不清切片证据）
* **遇到的问题**：
  单题测试失败时，只看到 `❌ FAIL`，不知道是大模型推理错误还是检索没给对代码，排查无从下手。
* **坑在哪里**：
  评测执行器缺乏可观测性。只看端到端结果会导致盲目调试 System Prompt。
* **解决与梳理**：
  - 在 `CaseResult` 中补充 `snippets_text` 字段记录喂给模型的切块原文；
  - 在 `run_eval.py` 中增加 `--verbose` / `-v` 命令行参数（基于 `argparse` 的 `action="store_true"` 布尔开关）；
  - 解耦两段式指标：`retrieval_file_hit`（检索层是否命中期望文件）与 `file_hit`（推理层是否引用了期望文件）。

---

### 2. 评测中的“自指元语言与控制信令冲突”（Case 019 陷阱）
* **遇到的问题**：
  Case 019 考察 `has_no_evidence` 识别哪些词。模型给出了完整正确的答案（列出了“无依据”等词），但判卷器却把该题判为 FAIL。
* **坑在哪里**：
  评测器使用 `has_no_evidence(answer)` 检查模型是否拒答。当题目本身就是在讨论“无依据”这个词时，模型回答的内容包含了“无依据”，系统误以为模型在发送“拒答信号”，发生了**内容层文本与系统控制信令的混淆**。
* **解决与梳理**：
  - 临时对策：在判卷代码中加入 `case.id != "019"` 豁免特例；
  - 终极规范：控制信令与内容必须物理隔离。拒答应采用专用标签（如 `<status>NO_EVIDENCE</status>`）或通过 JSON 结构化协议传输状态字段。

---

### 3. 期望关键符号匹配中的“复读机假阳性”
* **遇到的问题**：
  如果模型回答说“在参考代码中我未找到该 symbol 的定义”，回答文本中其实包含了该符号名。
* **坑在哪里**：
  单纯用 `symbol in answer` 检查会因为模型复读题目符号而误判通过（假阳性）。
* **解决与梳理**：
  - 在判卷 `if-elif-else` 链条中，将 `no_evidence_declared` 的判定置于 `symbol_hit` 之前，一旦声明未找到依据直接判负；
  - 将符号匹配升级为 `missing_symbols` 全量匹配，要求多符号用例必须 100% 全部命中。

---

### 4. 文末附加说明中的“无依据”触发假阴性（Case 022 陷阱）
* **遇到的问题**：
  Case 022 考察 `ReviewReport` 字段校验。大模型给出了完整正确的解答，命中全部期望符号与合法引用。但因模型在结尾补充了“由于未展示内部实现细节，此部分无依据”以示严谨，导致该题被判卷器判定为 `未通关`。
* **坑在哪里**：
  `has_no_evidence` 采用全文无界扫描。大模型的主体回答完全正确，仅在末尾附加局部边界的免责声明，正则无法区分“整题拒绝回答”与“局部细枝末节的严谨免责”。
* **解决与梳理**：
  - 判定逻辑优化：若模型已经命中期望文件且命中所有期望关键符号，且有效引用数 $\ge 1$，则文末的局部免责说明不应直接整题扣杀；
  - 核心教训：控制信令检测应限定在回答起始区域（如前 100 字符内），或强制模型使用固定结构化标签输出状态。

---

### 5. 检索召回与推理命中的两段式解耦及基线防覆盖保护
* **遇到的问题**：
  端到端测试失败时无法快速定责是检索层没给对代码还是大模型没读懂；使用单题调试（如 `-c 005`）时，系统意外将历史全量 `baseline_bm25.json` 覆盖为单题数据。
* **坑在哪里**：
  - **归因模糊**：将 Stage 1（检索层 `retrieval_file_hit`，BM25 Top-K 是否召回目标文件）与 Stage 2（推理层 `file_hit`，模型回答是否有效标注目标文件）混为一谈，导致调优方向失焦；
  - **默认落盘地雷**：评测执行器在接收局部调试参数时若默认启用基线输出路径，单题的小样本结果会直接冲刷并破坏 25 题全量历史大盘。
* **解决与梳理**：
  - **两段式解耦度量**：在 `CaseResult` 中显式记录两阶段命中状态，明确“检索未召回”与“模型未引用”的责任边界；
  - **调试防覆盖保护契约**：在入口参数解析时强制断言：一旦检测到 `case_filter`（单题或多题调试模式）且未显式指定 `--output` / `--report`，一律强制将目标文件路径置为 `None`，不落盘、不污染历史基线。

---

## 三、大模型调用与长文本机制避坑

### 1. Windows 盘符冒号破坏引用提取正则
* **遇到的问题**：
  全链路首跑通关率仅 40%，大部分题目报错“未标注任何引用出处”。
* **坑在哪里**：
  引用提取正则假定冒号前全为文件路径。当文本出现 Windows 绝对路径 `[D:/Dev/...:20-30]` 时，遇到 `D` 后的冒号即判定路径结束，将后面的斜杠路径强行当作行号数字解析，导致正则崩溃。
* **解决与梳理**：
  不通过打补丁复杂化正则，而是在组装输入上下文时统一将绝对路径转为相对于工程根目录的相对路径（`src/...`）。既消除了盘符冒号，又抹平了跨平台差异，且单片段节省约 10~15 Token。

---

### 2. 长上下文压测下的 Token 成本与配额陷阱
* **遇到的问题**：
  当把几千行完整源码直接塞给大模型时，模型依然能较准确地定位单点行号，但成本和耗时急剧上升。
* **坑在哪里**：
  现代大模型长文本检索能力较强，单文件简单定位容易给人一种“不需要做 RAG”的假象；但上下文塞满后 Token 暴增数十倍，极易触发 API 云厂商的 TPM（Tokens Per Minute）429 速率限制，且推理费用不可持续。
* **解决与梳理**：
  大模型必须配合检索层（RAG / Agent 工具探查）使用，上下文只保留当前任务命中的核心片段。

---

## 四、工程化打包与白盒评测体系避坑

### 1. `pyproject.toml` 配置与 IDE 静态分析机制
* **遇到的问题**：
  `pip install -e .` 报错 `Cannot import 'setuptools.build.meta'`，且提示 `where` 类型错误；IDE 中动态路径导入持续爆红。
* **坑在哪里**：
  - `build-backend` 必须为下划线模块路径 `"setuptools.build_meta"`（写成点号会导致寻找不存在的子包）；
  - setuptools 严格校验 `where` 必须为数组类型 `["src"]`；
  - IDE 静态类型检查器（Pylance/Pyright）只分析静态 AST，不执行 `sys.path.insert()` 动态注入代码。
* **解决与演进**：
  在 `eval/` 增加 `__init__.py` 确立正规包结构，统一采用包路径导入，兼顾静态检查与跨平台动态调用。

---

### 2. 判卷信令误杀与“假阴性”终极治理
* **遇到的问题**：
  大模型在 Case 006、008、021 中给出了完美解答并标注了多达 15 处合法真实引用，但因末尾严谨补充“其它细节未在代码中找到”，被判卷器一票否决为 FAIL。
* **坑在哪里**：
  `has_no_evidence` 采用全文无界正则扫描，无法区分“全局拒答”与“文末局部免责说明”。
* **解决与演进**：
  重构判卷准则：引入复合守卫 `not (file_hit and symbol_hit and valid_citations_count >= 1)`。只有当关键符号未命中或合法引用数为 0 时，“无依据”才被采纳为全局拒答；多重命中状态下的局部免责不再误杀。

---

### 3. PowerShell 把裸逗号参数解析成数组
* **遇到的问题**：
  `python -m code_agent.eval --case 001,005` 报 `未找到匹配的用例: '1,5'`，两条用例全部匹配失败。
* **坑在哪里**：
  PowerShell 把 `,` 当作数组分隔符、`001`/`005` 当作数字字面量（前导零丢失），直到与原生 exe 交互时才拼回字符串，所以程序收到的是 `1,5`。数据在到达 argparse 之前就被外壳层改写过，与 Windows 盘符冒号被正则误判属同一类“入口数据失真”。
* **解决与梳理**：
  含逗号或前导零的参数一律加双引号（`--case "001,005"`）；单值参数可裸写。排查顺序应是“外壳层 → 程序层 → 业务层”，而不是一上来改业务代码。

---

### 4. 调用点判空埋下 UnboundLocalError
* **遇到的问题**：
  片段拼装改成 `if results: snippets_text = build_snippets_text(...)` 后，25 题全通；但该分支在召回为空时不会赋值，后续组装 Prompt 会抛 `UnboundLocalError`。
* **坑在哪里**：
  判空责任被放到了调用点，而空集合本是函数的合法输入；100% 的召回率恰好把 0% 召回的分支完全遮蔽，问题被“全绿”隐藏。
* **解决与梳理**：
  让 `build_snippets_text([])` 返回 `""`，调用点无条件赋值，并删除原先的 `snippets_text = ""` 预初始化。判空责任归属“处理集合的函数”，不归属每个调用点。

---

### 5. CWD 运行目录漂移与全工程相对路径标尺一致性
* **遇到的问题**：
  在工程根目录下执行脚本工作正常，一旦进入 `tests/` 或 `eval/` 子目录直接执行、或在 CI 测试框架中调用时，抛出 `FileNotFoundError`；或者 CLI 与评测组装出的上下文路径前缀不一致，导致用例误杀。
* **坑在哪里**：
  - **CWD 漂移**：硬编码的普通相对路径（如 `"eval/cases"`）依赖命令发起时的当前工作目录（CWD），启动位置一变路径立刻断裂；
  - **标尺失准**：若 CLI 传入的基准是仓库根（`src/code_agent/cli.py`），而评测传入的基准是 `src/`（`code_agent/cli.py`），大模型吐出的出处将无法命中黄金用例的 `expected_files`，产生致命假阴性。
* **解决与梳理**：
  - **物理针锚定位**：全工程关键路径一律使用 `Path(__file__).resolve().parents[N]`，以代码物理位置为锚定基准，彻底免疫终端命令启动目录；
  - **纯函数解耦与异常回退**：`to_repo_relative` 保持为纯函数并显式接收 `base_dir`，通过 `try...except ValueError` 优雅承接跨盘符或外部临时文件，防止 `relative_to` 抛异常炸毁主线程；
  - **全链路标尺对齐**：CLI 的 `handle_review` 与评测执行器的 `evaluate_single_case` 严格统一传入 `REPO_ROOT`，确保喂给大模型的所有参考片段路径与 YAML 预期出处 100% 同构。

---

## 五、类型检查与静态分析避坑

### 1. `dict[Any, Any]` 接不住 TypedDict
* **遇到的问题**：
  `usage = {}` 之后 `usage = chunk.usage_metadata` 先报 `var-annotated`，再报 `assignment`。
* **坑在哪里**：
  空 dict 被 mypy 冻结为 `dict[Any, Any]`；`UsageMetadata` 是 TypedDict，被当作只读结构，不作为 `dict` 子类参与赋值。改成 `dict[str, int]` 同样不行，因为 dict 的值类型不变。
* **解决与梳理**：
  显式声明 `usage: Mapping[str, Any] = {}`：只读协议负责承接结构，值类型用 `Any` 保留 `.get()` 的宽松推断。

---

### 2. 同一函数内变量类型按首次赋值贯穿
* **遇到的问题**：
  `cli.py` 中 `for rank, (chunk, score) in ...` 之后再用 `for chunk in stream_ask(...)`，报 `assignment` 与 `operator`（str 与 CodeChunk 相加）。
* **坑在哪里**：
  mypy 对函数级变量只推断一次，后续赋值必须兼容；报错落点在第二次赋值，而不是真正引入两义的第一处，容易误判成“循环写错了”。
* **解决与梳理**：
  换变量名（`piece`）。不要用 `# type: ignore` 或重新声明注解掩盖作用域污染，因为那掩盖的是“一个变量承载两种概念”的设计问题。

---

### 3. `sys.stdout` 的静态类型是 `TextIO`，没有 `reconfigure`
* **遇到的问题**：
  `sys.stdout.reconfigure(encoding="utf-8")` 报 `union-attr`，运行时却正常。
* **坑在哪里**：
  `reconfigure` 是 `TextIOWrapper` 的方法，而标准流被标注为更宽的 `TextIO` 协议；`cast` 能让检查器闭嘴，但 stdout 被重定向到管道或文件时会真炸。
* **解决与梳理**：
  `getattr(stream, "reconfigure", None)` + `callable()` 守卫：静态与运行期同时安全，且重定向场景自动跳过。

---

### 4. `cast` 是静态撒谎，`isinstance` + `model_validate` 才是契约
* **遇到的问题**：
  `with_structured_output` 的静态返回类型是 `dict[str, Any] | BaseModel`，直接 return 报 `return-value`。
* **坑在哪里**：
  `cast(ReviewReport, x)` 只对检查器生效；模型真返回畸形 dict 时，错误会被推迟到下游 `report.score` 处的远程 AttributeError，栈里已经看不到根因。
* **解决与梳理**：
  `isinstance` 收窄 + `ReviewReport.model_validate(report)` 兜底，让类型断言同时承担运行期校验，静态证据与运行期契约合一。

---

### 5. 结构化审查的行号契约：必须是绝对行号
* **遇到的问题**：
  `ReviewReport.issues[].line_number` 若来自片段而非整文件，会整体偏移，报告指错行。
* **坑在哪里**：
  `review_code` 当前喂入整份文件，模型看到的行号天然等于物理行号，越界校验才有意义；一旦改为只喂切片，必须注入片段起始偏移才能对齐，否则校验器会把全部行号判为越界。
* **解决与梳理**：
  保持“整文件 + 绝对行号”不变式，并在 System Prompt 中显式声明；渲染前用 `1 <= line_number <= total_lines` 做越界标注，而不是静默过滤——静默过滤会让人误以为“代码很干净”。

---

### 6. `list.append()` vs `list.extend()` 在泛型容器 `List[T]` 中的容器嵌套陷阱
* **遇到的问题**：
  `chunks: List[CodeChunk] = []` 中执行 `chunks.append(self._chunk_function(...))` 时，mypy 报 `Argument 1 to "append" of "list" has incompatible type "list[CodeChunk]"; expected "CodeChunk"`。
* **坑在哪里**：
  - `_chunk_function` 与 `_chunk_class` 返回的是子列表 `List[CodeChunk]`；
  - `list.append(x)` 仅将对象整体作为单一元素压入尾部，导致生成了嵌套列表 `[CodeChunk, [CodeChunk, ...]]`；
  - 若无静态类型拦截，Python 解释器能正常执行不会报 SyntaxError，但在下游 `for c in chunks: c.tokens` 时会爆发远程 `AttributeError: 'list' object has no attribute 'tokens'`。
* **解决与梳理**：
  子列表合并至主列表时严格使用 `chunks.extend(...)` 展开迭代器；静态类型系统能在运行期执行前彻底掐死容器结构错位的隐患。

---

### 7. 结构化异构字典的类型推断降级与 TypedDict 约束
* **遇到的问题**：
  在收集 Markdown 标题信息时，将包含 `level: int`、`title: str`、`start_0: int` 的字典存入 `headings = []` 列表中。后续在提取行号或切片时（如 `lines[:first_h_start]`、`start_0 + 1`），`mypy` 集中抛出 10 条 `Unsupported operand types for + ("object" and "int")` 以及 `Invalid index type` 静态错误。
* **坑在哪里**：
  - 声明 `headings = []` 未赋予泛型类型参数，mypy 在分析 `headings.append({...})` 时，由于字典中同时存在 `int` 和 `str`，在 Python 单一继承树中自动将其向上收敛泛化为最近公共祖先 **`object`**（即 `list[dict[str, object]]`）；
  - 在静态类型系统中，基类 `object` 不保证具备数值运算（`+`、`<`）或切片索引（`slice`）能力，从而引发全面报错。
* **解决与梳理**：
  - 引入 Python 标准库 `typing.TypedDict` 定义结构化字典强类型：
    ```python
    class HeadingInfo(TypedDict):
        level: int
        title: str
        start_0: int
        h_end_0: int
    ```
  - 将声明显式标注为 `headings: List[HeadingInfo] = []`；
  - **收益**：既保留了字典轻量存取的语法灵活性，无需修改下游任何 `h["start_0"]` 业务代码，又让静态类型检查器清晰获知各个字段的具体数值类型，彻底消除 `object` 降级告警。

---

## 六、数据建模与契约设计避坑（普通 Class vs @dataclass vs BaseModel）

### 1. 普通 Class 的无参报错与调试黑盒
* **遇到的问题**：
  若仅声明 `class Citation:` 并在类体内定义 `file_path: str` 等类型注解，实例化时报 `TypeError: Citation() takes no arguments`；且打印对象时输出 `<Citation object at 0x...>` 内存地址。
* **坑在哪里**：
  Python 普通类体内的类型声明仅为元数据，不会自动生成构造函数 `__init__`、字符串输出 `__repr__` 与基于属性值的相等性比对 `__eq__`。
* **解决与梳理**：
  - 若仅为内部轻量数据包装，必须使用 `@dataclass` 装饰器，由 Python 标准库自动合成样板方法；
  - 避免手写大量重复的 `self.x = x` 模板代码，同时使两个属性相同的对象能够通过 `==` 正确比对。

---

### 2. @dataclass 与 Pydantic BaseModel 的本质边界与选型
* **遇到的问题**：
  为什么大模型结构化输出（`with_structured_output`）必须依赖 Pydantic `BaseModel`，而不能用标准库 `@dataclass` 或普通字典？
* **坑在哪里**：
  - `@dataclass` 是纯内部数据容器，运行期**不做强制类型校验与转换**（传入字符串 `"12"` 不会转成 `int`，非法类型照单全收）；
  - 大模型 API（如 DeepSeek / OpenAI Tools）底层基于标准 **JSON Schema** 协议交互。普通类和 `@dataclass` 缺乏自动化内省机制，无法将 Python 类属性与 `Field(description=..., ge=0, le=100)` 毫秒级转换为大模型能够理解的格式约束协议；
  - 大模型返回的原始 JSON 是扁平或嵌套字典，普通类无法自动进行递归反序列化与枚举映射（如将字符串 `"fatal"` 自动实例化为 `Severity.FATAL`）。
* **解决与梳理**：
  - **分层选型准则**：
    1. **`@dataclass`**：适用于**系统内部高速数据流转**（如 `CodeChunk`、`Citation`、`CaseResult`）。原生内置、零外部依赖、极低内存开销；
    2. **`BaseModel` (Pydantic)**：适用于**与不可控外部边界交互**（大模型结构化解析 `ReviewReport`、外部 API 请求、配置文件校验）。提供自动生成 JSON Schema、运行期强制校验/类型强转、递归解析嵌套对象的能力。

---

## 七、混合检索与打分融合避坑 (Hybrid Retrieval & Score Fusion)

### 1. BM25 与向量相似度的分值量纲不一致与 Min-Max 归一化除零防御
* **遇到的问题**：
  在尝试将 BM25 得分与向量检索得分直接加权相加时，发现系统退化为纯 BM25 检索，向量给出的高置信度语义答案完全无法逆转排序。
* **坑在哪里**：
  - **物理量纲冲突**：BM25 基于 TF-IDF 与文档长度惩罚计算，得分无固定上限（常见于 $0 \sim 35+$ 浮动）；而向量余弦相似度在数学上严格收敛于 $[0.0, 1.0]$ 区间。
  - 直接线性相加会导致 BM25 占据 95% 以上的分值权重，语义通道被彻底稀释蒸发。
* **解决与梳理**：
  - **动态 Min-Max 归一化**：在每个检索通道内部独立执行 $S_{\text{norm}} = \frac{S - S_{\min}}{S_{\max} - S_{\min}}$，将两边当前查询的最优解统一标定为 1.0，最差解标定为 0.0，使相对置信度具备可比性，同时严格保持通道内的单调保序性。
  - **关键防御边界**：
    1. 当 $S_{\max} == S_{\min}$（仅召回 1 个结果或全部得分相同）且分值大于 0 时，统一定义为 1.0 防御除零错误；
    2. 若全为 0.0，保持 0.0，杜绝将零分异常放大。

---

### 2. 双路召回的代码块实体对齐与语料底座统一（元组键）
* **遇到的问题**：
  双路检索虽然都找到了同一个函数，但在融合打分时无法识别为同一个实体，导致来源标签永远无法触发 `BOTH`。
* **坑在哪里**：
  - 切块策略割裂：W1 的 BM25 使用的是每 60 行一切的物理滑动窗口，而 W5 的向量库使用的是 AST 语法感知切块，两者的行号标尺完全错位（`1~60` vs `25~45`）；
  - 内存对象隔离：两路检索各自在内存中实例化 `CodeChunk`，Python 的对象身份 `id()` 互不相同。
* **解决与梳理**：
  - **语料底座对齐**：为 `BM25CodeIndex` 增加 `build_from_chunks` 接口，使两路索引统一消费 `ASTChunker` 产出的同一套切块列表；
  - **物理元组键对齐**：使用不可变的 `(chunk.file_path, chunk.start_line, chunk.end_line)` 作为字典查找键，天然支持哈希比对并免疫 Windows 盘符冒号解析干扰。

---

### 4. 纯向量检索的“符号稀释（Symbol Dilution）”与 Embedding 平均池化本质
* **遇到的问题**：
  在单独评测纯向量策略（`--retriever vector -c 001`）时，询问 `stream_ask` 函数定义位置的 Case 001 判定失败。向量检索未能在 Top-3 召回定义处的 `src/code_agent/core/model.py`，模型被迫声明“无依据”。
* **坑在哪里**：
  - **稠密向量的有损均值压缩（Mean Pooling）**：
    Embedding 嵌入模型（如本地 384 维的小模型）将整句中文提问（如“*项目中的 stream_ask 流式生成器函数是在哪个文件、哪几行定义的？*”）压缩为一个固定维度的单一密集向量。
    整句中包含了大量的通用元词汇（“项目”、“流式”、“生成器”、“函数”、“哪个文件”、“几行”、“定义”），这些通用词主导了 384 维向量的几何方向，而最具物理定位价值的唯一符号 `stream_ask` 在均值池化后权重被大幅摊薄稀释。
  - **几何空间的语义竞争**：
    代码库中其他讨论“流式调用”或包含较多注释说明的切块（如 CLI 交互逻辑），在宏观意图的余弦夹角上可能反超定义切块，将目标文件挤出 Top-3。
  - **认知辨析（Embedding 模型 vs 大语言模型 LLM）**：
    大语言模型（如 DeepSeek 671B、Claude 等）依靠全量注意力机制（Full Attention）和无损保留的 KV-Cache，绝不会漏掉几千字中的一个符号；但前置 Embedding 模型参数量极小（仅数千万至数亿），只负责按固定向量算空间夹角。
* **解决与梳理**：
  - **两阶段 RAG 架构的必然性**：由于全量代码直接喂给 LLM 存在极高的算力成本与延迟，必须采用“前置检索初筛 (Retriever) + 后置生成推理 (Reader)”两阶段漏斗；
  - **混合检索的最佳实践**：代码场景下纯向量检索存在天然符号盲区，必须结合 BM25（通过正则过滤保留纯英文标识符，依靠极高 IDF 一击毙命）与向量（跨语言意图软匹配），通过 Min-Max 归一化双路互补。

---

### 5. AST 语法感知切块对上下文 Token 消耗的压缩实证（Report-004 vs Report-005）
* **实测对比现象**：
  在全量 25 题自动化回归中，W5 混合检索 + AST 切块（Report-005）与 W4 滑动窗口 BM25（Report-004）相比：
  - 综合通关率保持 100.0% (25/25)，引用有效率 100.0% (106/106)；
  - **评测总消耗 Token 由 44,077 tok 降至 29,710 tok，单题平均 Token 消耗由 1,763 tok 直降至 1,188 tok（降幅达 32.6%）**；
  - 单题平均耗时由 1.55s 增至 2.02s（+0.47s 向量计算开销）。
* **物理机制分析**：
  - W4 S2 的机械滑动窗口（60 行切块 + 20 行 overlap）不仅容易切断函数头尾，而且重叠行造成了约 28.5% 的重复文本膨胀；
  - AST 语法感知切块以独立的函数或类为最小语义闭环，切块天然紧凑、内聚，消除了冗余重叠行，以更小的 Token 预算喂给模型更高纯度的有效上下文；
  - 单题增加 0.47s 是本地 ONNX 模型推理与向量余弦计算的合理物理代价，依然处于秒级交互预算内。

---

## 八、技术文档接入与多源检索演进避坑

### 1. BM25 中英文混合分词（CJK 1-gram + 2-gram）与极小样本 IDF 边界
* **遇到的问题**：
  在接入 Markdown 技术文档后，针对“阶段1-2不上向量库的原因”、“存储选型”等自然语言提问，BM25 检索返回列表为空，得分恒为 0（中文“语义蒸发”）。
* **坑在哪里**：
  1. **纯代码分词器盲区**：`tokenize_code` 使用 `re.findall(r'[a-zA-Z0-9]+', ...)` 仅提取 ASCII 英文字母和数字，所有的中文字符被完全丢弃，导致文档语料和查询词元均为空；
  2. **极小样本语料库（$N \le 2$）的 IDF 停用词效应**：在单元测试中构造极小切块集（$N=2$）时，标准 BM25Okapi 公式 $\text{IDF} = \ln((N - n + 0.5) / (n + 0.5))$ 在 $n \ge 1$ 时得分 $\le 0$。下游 `score > 0` 守卫会误将命中的切块全部过滤。
* **解决与梳理**：
  - **零依赖 CJK 1-gram + 2-gram 联合分词**：
    - 英文及标识符保持驼峰拆分（`streamAsk` $\to$ `['stream', 'ask']`）；
    - 中文提取连续片段 `[\u4e00-\u9fff]+`，同时生成单字 1-gram（保证全量召回）与相邻双字 2-gram（保证短语紧邻权重）；
    - 在 136 块的真实语料下，搜索“阶段1-2不上向量库的原因”打出 24.35 的超高置信分，毫秒级穿透锁定 ADR-001 第 38~49 行。
  - **测试语料规模防御**：构造 BM25 检索单测时，切块语料规模应至少保持 $N \ge 3$ 或 $N \ge 4$，避开 Okapi 公式极小语料数学截断边界。

---

### 2. 单路向量检索在代码场景的脆弱性与单测职责边界（谨防伪造 Docstring 导致的“掩耳盗铃”）
* **遇到的问题与真实痛点**：
  在多源切块单测中，使用中文“校验 JWT token 合法性”检索包含 `def verify_jwt_token` 的纯代码块，结果余弦相似度最高项被中文技术文档（`docs/ADR-002.md`）截胡。为了让单测跑通而刻意给代码切块补充中文注释，会引发“修改测试以迎合结果”的自欺欺人感。
* **坑在哪里**：
  1. **小模型跨语言鸿沟**：本地轻量级模型（`all-MiniLM-L6-v2`，22MB）以英文语料训练为主，缺乏将“中文自然语言意图”跨语言映射到“纯英文代码符号”的几何对齐能力。在 2 个切块的极小玩具数据下，中文字符的共现引力直接主导了余弦空间；
  2. **单测职责越界**：单测的核心职责是验证确定性的**系统契约与接口行为**（如 `build_from_chunks` 是否正确写入 ChromaDB、`metadatas` 是否完整持久化并反序列化还原了 `source_type` 和 `title_path`），而不是把单测建立在小模型模糊语义概率的偶然命中上。
* **工业界真实防线与演进方向**：
  真实工业级代码助手（如 Cursor、GitHub Copilot）绝不依赖单路向量检索，而是采用四层防线：
  - **词法精准硬匹配（BM25 / Trigram）**：锁定核心变量与函数符号；
  - **编译器符号表（LSP / Tree-sitter）**：分析代码调用拓扑（Call Graph）；
  - **双路加权混合打分（Hybrid + RRF）**：抹平量纲，互补词法与语义；
  - **阶段四 ReAct 自主探查 Agent**：大模型主动调用 `grep`、`read_file` 查证，而非被动单次 RAG 猜代码。

---

### 3. 多源混合检索调度整合、小类切块内聚与 Python 元组语法陷阱
* **遇到的问题**：
  1. 在升级 `HybridRetriever.build_from_sources` 时，参数类型标注为 `Tuple[str, ...]` 但默认值书写为 `(".py")`，导致 `mypy` 报出类型不兼容报错 `Incompatible default for parameter "code_extensions" (default has type "str", parameter has type "tuple[str, ...]")`；
  2. 在编写双源检索单元测试时，断言 4 行的小类方法 `c_hit.chunk.symbol_name == "TokenAuthenticator.verify_jwt_token"` 失败，实际断言值为类名 `"TokenAuthenticator"`；
  3. 在 Windows 原生终端（CMD/PowerShell）运行 CLI 打印带 Emoji（`🚀`、`💻`、`📄`）的结果卡片时，极易因终端代码页触发 `UnicodeEncodeError: 'gbk' codec can't encode character`。
* **坑在哪里**：
  1. **Python 括号语法运算符歧义**：括号在 Python 中优先充当表达式求值优先级符号。`("abc")` 会直接求值为 `str`；必须加尾随逗号 `("abc",)` 才能触发元组构造器（`tuple`）；
  2. **AST 切块的小类抗碎片化机制**：`ASTChunker` 具有 `max_class_lines = 50` 策略。不足 50 行的内聚小类不会被强行拆解成类头与分散的方法，而是整体保留作为一个语义块，符号名保留为类名 `node.name`。测试断言必须忠实对齐切块器的物理契约，而非凭空臆想细粒度方法名；
  3. **Windows 历史终端代码页与 UTF-8 鸿沟**：Windows 中文环境终端默认使用 CP936 (GBK) 编码，原生无法打印 4 字节的 Unicode Emoji，导致脚本在 Linux 正常却在 Windows 偶发炸裂。
* **解决与梳理**：
  - **元组规范化**：单元素元组强制尾随逗号：`code_extensions: Tuple[str, ...] = (".py",)`；
  - **契约断言对齐**：对于小类测试块，断言 `symbol_name == "TokenAuthenticator"`，同时断言方法名存在于 `content` 中；
  - **跨平台控制台 UTF-8 守护**：在 CLI 入口处判断并执行 `sys.stdout.reconfigure(encoding="utf-8")` 与 `sys.stderr.reconfigure(encoding="utf-8")`，抹平终端字符集差异。

---

## 九、W6 W 检索系统与自动化评测体系科学重构 (P0–P2 闭环)

### 1. 过程性演进文档的“词法磁铁”效应与语料角色隔离
* **遇到的问题**：
  在 W6 评测中，针对代码实现的用例（如 Case 001 `stream_ask`、Case 008 `review_code`），检索 Top-3 居然全部被 `docs/安排.md` 垄断，模型回答只能引用“任务安排计划”，无法看到真实源码，被迫声明“无依据”。
* **根因分析**：
  `安排.md`（项目计划）、`progress.md`（学习日志）、`notes.md`（避坑备忘录）属于**过程性演进文档**。这类文档字面上密密麻麻充斥着所有 Python 模块名、函数名与需求描述，是天然的“最强词法磁铁”。若将其与架构规约（如 `ADR-001`）平权建库，会直接污染事实检索库。
* **解法**：
  在 `HybridRetriever.build_from_sources` 中引入 `doc_exclude_patterns=("*安排*", "*progress*", "*notes*")`，将过程文档与权威事实规约严格隔离，彻底清除词法磁铁干扰。

---

### 2. ASTChunker 顶层赋值丢弃盲区与全局常量检索断崖
* **遇到的问题**：
  Case 014 询问 `_CITATION_PATTERN` 正则定义，Case 017 询问 `DEFAULT_IGNORE_DIRS` 目录排除集合。检索直接漏检，大模型诚实拒答说明显缺少常量定义。
* **根因分析**：
  `ASTChunker` 原实现存在严重语法盲区：其仅扫描首个类/函数之前的节点作为模块头，并在遇到第一个类或函数后跳出，后续遍历只收集 `ast.FunctionDef` 与 `ast.ClassDef`。
  - 在 `citation.py` 中，`_CITATION_PATTERN` 恰恰定义在 `class Citation` 与 `class CitationStatus` 之间；
  - 在 `bm25_index.py` 中，`DEFAULT_IGNORE_DIRS` 恰恰定义在 `def chunk_file` 与 `class BM25CodeIndex` 之间；
  - 结果：**所有位于类与函数之后的模块级赋值语句被 100% 丢弃**，在物理上从未被切块建库！
* **解法**：
  重构 `ASTChunker.chunk_file`：使用缓冲区顺序聚合连续的非类/非函数节点，在遇到函数/类时自动刷新为独立的顶层代码块，并解析 AST 语法树提取被赋值的常量符号（如 `_CITATION_PATTERN`、`DEFAULT_IGNORE_DIRS`），将其赋给 `chunk.symbol_name`，彻底消除语法盲区。

---

### 3. 单语 Embedding 模型对跨语言查询的余弦噪声与自适应融合权重 (Adaptive Alpha)
* **遇到的问题**：
  Case 027 询问技术选型决策清单中 deepseek-flash 的选用理由。BM25 词法以 89.69 分第一名精准锁定 `ADR-001:13-29` 表格行；然而该块却在最终融合排名中被只有 12 行元数据标题的 `ADR-001:1-12` 反超，导致模型只能看见标题元数据而漏掉决策表格。
* **根因分析**：
  本地向量模型为纯英文单语模型（`all-MiniLM-L6-v2`）。当面对长篇中文自然语言查询与中文文档时，其向量余弦相似度信噪比极低，短小紧凑的标题块容易凭偶然的 ASCII/标点获得微弱偏高（0.55 vs 0.45）的余弦分；然而 **Min-Max 归一化**将这微弱的 0.1 差距极端放大为 1.0 vs 0.30。在 $\alpha=0.5$ 均衡配比下，英文向量模型的噪声直接“绑架”并压制了 CJK BM25 的超高置信度事实命中。
* **解法**：
  基于跨语种信息检索理论，实现**语言感知自适应融合**：当检索 Query 包含中文时，动态提高拥有 CJK 1/2-gram 倒排索引的 BM25 权重（`effective_alpha = max(self.alpha, 0.7)`），压制单语向量模型的跨语言随机漂移，恢复高置信度词法事实的绝对权威。

---

### 4. 检索排名的确定性 Tie-Break 与文件级多样性保障 (MMR 思想)
* **遇到的问题**：
  1. `HybridRetriever` 原逻辑使用 `all_keys = set(...)`，同分项排序依赖 `set` 遍历顺序，受 Python 哈希随机种子影响，导致评测不可复现；
  2. Case 021 等跨文件协作题中，`model.py` 的两个片段（`stream_ask` 与 `review_code`）同时霸占 Top-2，挤占了原本排在第三的 `cli.py`，造成跨文件信息缺失。
* **解法**：
  - **全流程确定性排序**：键名按元组 `(file_path, start_line, end_line)` 字典序迭代，排序使用确定性 Tie-Break 元组 `(定义块优先, -score, file_path, start_line)`；
  - **文件级多样性选取（MMR）**：显式提及文件保底入围；优先从不同文件挑选首要切块，避免单一文件的次优片段霸占所有有限预算，之后再补足多余配额；同时保障跨源（代码 + 文档）双向意图的各占一席。

---

### 5. 科学评测“三段论解耦”与假阳性/假阴性双向治理
* **遇到的问题**：
  - **假阴性**：Case 006 模型完整准确回答了下划线与驼峰正则逻辑，仅在末尾客观补充了一句“下划线是否有显式设计意图无依据”，被原 `_NO_EVIDENCE_PATTERN` 全文模糊扫描一票否决；
  - **假阳性**：Case 021 模型首句明确拒答“无依据”，却因答案引了无关行并提到了变量名，触发了漏洞守卫而误判为 PASS；
  - **报告自相矛盾**：失败原因字符串硬编码，导致表格显示“检索召回命中”却归因为“检索未召回”。
* **解法**：
  - **评测流程三段解耦**：
    - Stage 1: 检索召回阶段（检查 Top-K 是否覆盖期望文件与期望符号）；
    - Stage 2: 模型实质答题阶段（引入 `is_full_refusal`，严格区分全文实质拒答与局部严谨免责）；
    - Stage 3: 依据真实性校验阶段（严密核验物理行号有效性、跨文件边界及核心符号真实点名）；
  - **分维度报告透视**：同时输出“核心代码子集”、“架构规约子集”与“全量综合大盘”，彻底消除平均数掩盖单项回退的漏洞。

---

## 十、W7 S1 评测体系三权分立与静态类型边界

### 1. 评测三维度解耦设计（为什么必须废除单一布尔值 passed）
* **痛点**：以往单一的 `is_passed: bool` 容易把大模型 API 异常伪装成答案错误，或者把合规的“无依据”拒答当成满分通过，掩盖了真实的工程问题。
* **解耦原则**：
  - **SystemStatus**：区分 `SUCCESS`、`MODEL_ERROR`、`TOOL_ERROR`、`BUDGET_EXHAUSTED`，不把捕获降级掩盖为系统正常；
  - **EvidenceValidity**：物理存在 + 切片覆盖（`citations_in_context`），识别大模型凭空推测行号的幻觉；
  - **AnswerVerdict**：区分 `CORRECT`、`FACTUAL_ERROR`、`UNRESOLVED_REFUSAL`（合规但任务未解）、`EXPECTED_REFUSAL`（虚构边界正确防御）。

### 2. Mypy 模块交叉检查与 PEP 561 打包机制
* **现象**：执行 `mypy eval/run_eval.py` 报错 `[import-untyped]: module is installed, but missing library stubs`，而执行 `mypy src eval` 则全绿通过。
* **原因**：单独检查 `eval/run_eval.py` 时，mypy 尝试从 Python 环境中解析已安装的 `code_agent` 包，而该包缺乏 PEP 561 规定的 `py.typed` 标记文件。联合传入 `src` 后，mypy 直接分析本地源码，类型检查平稳对齐。

---

## 十一、W7 S2 统一问答内核抽取与工程根目录解耦

### 1. 业务流同构性破局：为什么 CLI 与 Eval 必须共用 query_engine
* **遇到的问题**：
  在 W7 S1 之前，`cli.py` 自行实现了一套交互式检索，普通问答直接调用无检索的 `stream_ask`；而 `run_eval.py` 则自行编写了片段拼装、系统 Prompt 注入、大模型调用与判卷打分。两套业务流割裂导致“评测测的是一套逻辑，终端跑的是另一套逻辑”，评测通关并不等价于真实交付可用。
* **坑在哪里**：
  业务流程如果存在两处实现，任何针对 Prompt 模板、引用铁律、切片格式或模型参数的优化，都必须在两个文件里手动同步；一旦漏同步，评测就变成了脱离现实的“玩具基线”。
* **解决与梳理**：
  - 抽取无状态统一问答内核 `src/code_agent/core/query_engine.py`；
  - 核心接口 `execute_query` 将“索引检索 $\to$ 上下文标尺拼装 $\to$ 大模型调用 $\to$ 判卷校验 $\to$ 三维度状态组装”完整闭环；
  - 评测执行器 `evaluate_single_case` 与终端 `cli.py` 彻底退化为调用 `execute_query` 的展示外壳，实现 100% 业务流程同构。

---

### 2. 工程根目录解耦与自适应项目布局探测
* **遇到的问题**：
  以往检索器与审查入口深度绑定了当前工程的全局路径 `REPO_ROOT / "src"` 与 `REPO_ROOT / "docs"`，导致系统无法分析外部工程或独立微型代码库。
* **坑在哪里**：
  外部开源 Python 项目可能采用标准 `src/` 布局，也可能采用直接将 `.py` 文件置于根目录的平铺布局（Flat Layout）。若写死 `src/`，平铺项目会因为目录不存在而导致切块数为 0。
* **解决与梳理**：
  - 在 `query_engine.py` 中抽象 `build_retriever_for_project(project_root, ...)`；
  - 优先尊重显式传入的 `code_dir` 与 `doc_dir`；若未显式指定，自适应探测：`root / "src"` 存在则切分 `src/`，否则回退为以 `root` 为源码根；文档目录检测到 `root / "docs"` 存在则建库，不存在则优雅置空；
  - CLI 通过新增 `--repo` 命令行参数支持用户指定任意项目目录。

---

### 3. 多态检索联合类型的静态类型收窄与解包（Union Type Narrowing）
* **遇到的问题**：
  在 `cli.py` 中遍历 `retriever.search(query)` 返回的结果时，mypy 报出 10 条 `error: "object" has no attribute "source"`，或者在尝试解包 `chunk, score = hit` 时报错 `error: "object" object is not iterable`。
* **坑在哪里**：
  `build_retriever_for_project` 返回的是联合类型 `HybridRetriever | BM25CodeIndex | VectorCodeIndex`。
  - `HybridRetriever.search` 返回的是 `List[HybridSearchResult]`；
  - `BM25CodeIndex.search` 返回的是 `List[Tuple[CodeChunk, float]]`。
  静态类型检查器将两种列表迭代出来的元素向上泛化为最近公共祖先 **`object`**。而基类 `object` 既不具备 `.chunk` 属性，也不是可迭代容器，导致后续解构与属性访问全面告警。
* **解决与梳理**：
  - 在 `cli.py` 遍历前显式标注泛型：`results: list[Any] = list(retriever.search(query, top_k=3))`；
  - 配合 `if isinstance(hit, HybridSearchResult):` 显式类型守卫。若是混合检索对象，提取细分多源打分（BM25 分与向量分）；若是非混合检索元组，解构为 `chunk, score = hit`；
  - **收益**：既消除了 mypy 的静态类型误报，又让终端在面对 `--retriever bm25` 等单路检索策略时具备极强的防御性兼容能力。

---

### 4. 切片覆盖度 context_covered 布尔信号与凭记忆作答的辨析
* **遇到的问题**：
  模型在回答中给出了有效的物理文件和真实行号，但这些行号并不在本次检索喂给它的切块片段中。
* **认知辨析**：
  - `citations_valid`：只证明该行号在磁盘物理文件上真实存在；
  - `citations_in_context`：证明该行号落在本次 RAG 切块的物理行号区间内；
  - `context_covered`：布尔指标。当所有有效引用均落在切片范围内时为 `True`；只要有 1 处引用落在了切片外部则为 `False`；无引用时为 `None`。
* **工程价值**：
  在大模型具有代码库部分训练记忆或长文本残存时，`context_covered` 能够精准识别模型是“根据本次检索证据严格回答”还是“凭先验记忆抢答”，为 RAG 忠实度（Faithfulness）评测提供确定性度量。

---

## 十二、W7 S3 全链路 Trace 审计与人工复核机制

### 1. 为什么 Git Commit Hash 不能代替输入切片快照（内容哈希的重要性）
* **痛点**：在实际开发与测试中，工程师常常在工作区有未提交的代码修改（Dirty 状态），或者在分析没有 Git 版本控制的外部工程目录。此时若仅记录 Commit Hash，回溯时会发现当时模型看到的上下文与 Git 历史代码根本对不上，导致偶发性幻觉无法复现。
* **解法**：
  - 通过 `git -C <path> status --porcelain` 显式感知并标记 `is_git_dirty: bool`；
  - 对检索出来的每个 `CodeChunk` 内容计算 SHA-256 哈希，并随切片文本一同记录为 `SnippetSnapshot`；
  - 即使整个工程文件被删改，依靠 Trace 文件中的切片文本快照与哈希，也能 100% 毫秒级还原当时的真实输入。

### 2. 人工复核标记机制（Human-in-the-loop）在评测体系中的定位
* **认知辨析**：
  - 机器自动化规则（`JudgeSource.AUTO_RULE`）：擅长确定性检查（期望文件是否召回、关键符号是否出现、引用格式是否合法、行号是否物理存在且被切片覆盖）。
  - 人工审查（`JudgeSource.HUMAN_REVIEW`）：负责语义真实性与逻辑合理性判决（模型的推论是否符合架构事实、是否存在微妙的偷换概念）。
* **工程闭环**：
  - 自动化评测大盘中，规则通过但缺乏专用语义断言的用例标记为 `NEEDS_HUMAN_REVIEW`；
  - 通过 `review_verdict.py` 交互式或命令行工具，由工程师确认并赋予 `CORRECT` 或 `FACTUAL_ERROR`，并录入 `human_note`；
  - 实现了“自动化高效防退化，人工把关核心质量”，彻底摒弃伪造的“100% 全自动满分神话”。

---

## 十三、W7 W 外部工程盲测实战与文本检索物理瓶颈

### 1. 外部独立微型工程（mini_repo）的盲测价值
* **认知痛点**：在已有自测集（`regression_self`）上调优，容易产生“针对题目微调 Prompt / 调整切块大小”的过拟合陷阱。即使自测集 100% 全绿，一旦面对未知代码库，真实准确率往往迅速崩塌。
* **工程解法**：
  - 引入全新的、结构闭环的外部纯标库工程 `eval/fixtures/mini_repo`（`minisite`，约 315 行）；
  - 评测器通过 `--repo` 接入目标工程，代码不作任何针对性特殊处理，执行真正的“黑盒盲测”；
  - 诚实记录外部工程上的首次基线数据（83.3% 通关率，27/27 物理引用全合法，边界拒答 100%）。

---

### 2. 静态碎片检索的“拼图缺失”陷阱（Case 035 归因与技术跃迁动因）
* **遇到的问题**：
  Case 035 询问 `BuildEngine` 如何根据 `include_drafts` 过滤草稿。大模型明确声明“**无依据拒答**”，并在回答中精准指出：“参考资料中仅包含 BuildEngine 类声明与文档字符串，未包含 discover_documents 方法体，无法推断过滤逻辑”。
* **坑在哪里**：
  - 在 `top_k=3` 预算下，召回的 3 个切块被 `SiteConfig`（config.py）、`run_cli`（cli.py）以及 `BuildEngine` 类头部声明（engine.py:11-13）抢占；
  - 真正实现过滤逻辑的 `BuildEngine.discover_documents` 方法切块因综合打分未挤进前三，未被送入上下文；
  - 大模型由于严格遵守“无依据必须拒答”的铁律，诚实输出拒答。
* **本质缺陷与架构跃迁**：
  - **静态碎片检索的局限**：纯依靠 BM25 + 向量相似度的“一次性打分召回”，本质上是在做“盲目抽卡”。面对跨文件、跨方法的交互调用，碎片检索无法自动沿着调用链补齐依赖；
  - **向 W8~W10 演进的根本动因**：
    - **W8 静态符号底座**：必须建立结构化符号表与 Import 依赖图，把代码从无序的“文本切片”变成具备父子、导入与调用关系的“实体图”；
    - **W9 探查动作工具化**：提供代码读取、符号查找与候选引用追踪工具，让系统具备“发现信息不够时按图索骥主动查下一页”的交互能力；
    - **W10 调查循环 Agent**：由 Agent 在 ReAct 循环中自主沿着调用链路追溯补齐上下文，彻底突破单次 Top-K 静态检索的物理瓶颈。

---

## 十四、W8 S1 工程目录结构与文件拓扑识别

### 1. `source_roots` 与 `source_files` 必须分开
* **问题**：普通 flat 布局没有统一的 `src/` 目录，只能把工程根目录作为扫描起点。若下游直接递归 `source_roots`，就会再次把 `tests/`、`docs/` 和脚本目录混入源码。
* **契约**：`source_roots` 只表示扫描起点；`source_files` 才是经过测试目录、文档目录和忽略目录过滤后的最终源码清单。后续 AST 符号抽取器应直接消费 `source_files`。

### 2. `flat` 与 `unknown` 是确定性降级信号
* `src` 表示 `src/` 下发现 Python 源码；`flat` 表示没有有效 `src/` 源码，但在测试和文档目录外发现了 Python 文件；`unknown` 表示扫描成功却没有发现当前规则支持的源码布局。
* 空 `src/`、`src` 与根目录混合源码等情况不静默猜测，而是返回布局结果并附带 warning，让调用方知道分类存在边界。

### 3. 扫描阶段的物理防御与确定性
* 在 `os.walk` 阶段直接剪枝 `.git`、`.venv`、`__pycache__`、构建目录等，避免无用遍历和污染索引。
* 不跟随符号链接目录或文件，避免扫描范围逸出工程根目录；不可访问目录通过 warning 留痕，区分“没有源码”和“扫描遗漏”。
* 所有路径和 warning 排序、去重，保证同一工程重复扫描得到稳定结果，为后续符号表、依赖图和性能基线提供确定性输入。

### 4. 测试环境必须与工程假设对齐
* 项目使用 `code-agent` Conda 环境运行 pytest；系统 base 环境不代表项目依赖环境。
* `test_trace.py` 的非 Git 目录测试要求 pytest 临时目录位于仓库外。若临时目录放在当前 Git 仓库内，`git -C` 会正确继承上级仓库信息，测试结果就会偏离用例意图。

---

## 十五、W8 S2 AST 符号抽取与 `unresolved` 边界

### 1. 为什么已有 `ast_chunker.py` 还要做 `symbol_extractor.py`？
* **定位完全不同**：`index/ast_chunker.py` 的目标是“按语法边界切分文本卡片”喂给检索与大模型，遇到解析异常允许静默回退到滑动窗口切块；`analyzer/symbol_extractor.py` 的目标是构建确定性代码实体户口本，供后续依赖图（W8 S3）、符号读取工具（W9）与调查 Agent（W10）做精确跳转和事实核验。
* **核心差异**：`symbol_extractor.py` 必须结合 S1 `source_roots` 计算全局唯一 FQN，区分模块/类/方法/函数/常量父子层级，并且遇到超出能力的动态/复杂语法时**严禁静默丢弃**，必须记入 `UnresolvedItem`。

### 2. 三层数据契约与 `unresolved` 标记原则
* `SymbolInfo`：单实体档案卡片，记录 `fqn`、`kind`、`module_name`、`file_path`、起止行号、`signature`、`bases` 与 `parent_fqn`。
* `UnresolvedItem`：显式异常便签，使用结构化 `reason_code`（`namespace_package`、`complex_inheritance`、`all_reexport`、`dynamic_all_export`、`dynamic_setattr`、`nested_class`、`conditional_definition`、`syntax_error`、`read_error`）记录超出静态边界的位置与原因。
* **保留实体 + 附加警示**：对于多重继承（含 `(str, Enum)`）或泛型/动态基类，类本身及其方法照常收录进 `SymbolTable`，同时额外追加 `complex_inheritance` 警示，避免既丢失类实体又掩盖 MRO 未展开的风险。
* **减少噪音守卫**：顶层 `if __name__ == "__main__":` 入口守卫在扫描控制流时主动豁免，避免常规 CLI 文件被误报为 `conditional_definition`。

### 3. `ast.unparse` 细节与目录结构解耦反思
* **实跑踩坑**：利用 `ast.unparse(node.args)` 还原函数签名时，带默认值的参数会被渲染为 `suffix: str='ok'`（等号两侧无空格），编写签名断言时需以 `ast.unparse` 标准输出为准。
* **非标准工程结构的解耦边界**：若外部项目采用 `backend/app/main.py` 等非标准目录，S1 自动猜测布局会把 `source_roots` 设为 `.`，导致模块名误算为 `backend.app.main`。但 S2 本身通过 `source_roots: tuple[Path, ...]` 参数化剥离前缀，未写死目录结构；后续只需让 S1 支持读取 `pyproject.toml` 配置或外部显式指定 `source_roots`，S2 即可无缝适配任意非标准布局。

---

## 十六、W8 S3 & W8 W 踩坑和顺手记住的点

### 1. 算相对导入时，`__init__.py` 和普通文件不能用同一套规则截路径
* **遇到的问题**：`from . import x` 里的一个点 `.`，在普通文件里和在 `__init__.py` 里代表的包层级其实不一样。
* **坑在哪里**：
  - 在 `pkg/sub/a.py` 里，模块名是 `pkg.sub.a`，`.` 表示去掉最后的文件名 `a`，回到它所在的包 `pkg.sub`。
  - 但在 `pkg/sub/__init__.py` 里，模块名本身就已经是 `pkg.sub` 了；这时候 `.` 指的还是 `pkg.sub` 自己，不是再往上退一层变成 `pkg`。如果全按模块名砍掉最后一段，就会平白少掉一层包名。
  - 另外如果点号数量超过了当前包的深度，必须老老实实记成 `relative_import_overflow`，不能硬裁。
* **怎么解决**：算模块名时顺手带出一个 `is_package` 布尔值，决定是从 `module_parts` 还是 `module_parts[:-1]` 开始往回退。

### 2. 长函数缩进太深，人看着晕、手敲必错
* **遇到的问题**：第一版把解析 `import`、`from ... import ...` 和抓动态导入全塞进了一个 160 行的大函数里，缩进到四五层，结果自己敲的时候直接把代码缩进了错误的 `else:` 和 `for` 循环里面，而且读起来很费劲。
* **怎么解决**：把 `from ... import ...` 拆成 `_extract_from_import`，把抓动态导入拆成 `_check_dynamic_import_call`，每个函数控制在二三十行、最多两层缩进，结构马上清楚了，缩进 bug 也没再出现。

### 3. 模糊查符号时，别随手去匹配包含类名的全路径
* **遇到的问题**：写 `test_lookup_symbol_levels` 时查 `"runner"`，本来只想找 `TaskRunner` 这个类，结果把类里面的 `app.b.TaskRunner.run` 方法也一并返回了，导致单测失败。
* **坑在哪里**：子串兜底写成了 `needle in sym.name.lower() or needle in sym.fqn.lower()`。因为方法全限定名里带着类名，搜类名关键词就会把一个类下面十几二十个方法全刷出来。
* **怎么解决**：看查询词里有没有 `.`——没带 `.` 时只匹配短名 `sym.name`，用户明确敲了带 `.` 的片段（比如 `engine.build`）再去匹配完整的 `sym.fqn`。

### 4. 数据类的字段和传参注释真的不能省
* **体会**：像 `Layout` 里的 `src`/`flat`/`unknown`，或者 `ImportEdge` 里的 `is_relative`/`is_internal`，刚写完那会儿自己脑子里还热乎，过两天再看或者放到别的模块里调用，很容易忘掉每个字段到底是啥意思、传什么进去。把字段说明和 `Args:` / `Returns:` 写清楚，代码读起来会轻松很多。

---

## 十七、W9 探查工具箱与调用契约避坑

### 1. `ClassName.method` 查询被 `lookup_symbol` 当成宽泛子串误拦
* **遇到的问题**：跑 `test_find_references_attribute_access_and_scope_filters` 时，调用 `find_references("Service.execute")` 返回 0 条命中，提示“相似符号候选：`demo.service.Service.execute`”。
* **坑在哪里**：`SymbolIndex.lookup_symbol` 只有三档：`exact_fqn`（完整 `demo.service.Service.execute`）、`exact_name`（短名 `execute`）、`substring`（带点片段模糊包含）。外部调用方和模型最常用的 `ClassName.method` 既不是完整 FQN 也不是纯短名，直接落进了 `substring` 档，被防误扫守卫误拦。
* **怎么解决**：在 `reference_tools.py` 中增加 `_resolve_target_symbols`：除 `exact_fqn`/`exact_name` 外，对含 `.` 的查询做**点分后缀精确匹配**（`sym.fqn.endswith(f".{cleaned}")`），既精准命中 `Service.execute`，又不放过 `Serv.exec` 这类半截拼写。

### 2. 工具入参校验与 Python 类型系统的三个小暗礁
* **`dict` 不变性导致游标类型不兼容**：`code_reader.py` 的 `next_cursor` 是 `dict[str, int] | None`，若 `ToolResult.next_cursor` 写成 `dict[str, str | int] | None`，`mypy` 会报错（`dict` 值类型不变）。改用协变的只读抽象 `Mapping[str, str | int] | None` 即可无损兼容。
* **`isinstance(True, int)` 是 `True`**：Python 中 `bool` 继承自 `int`。在 `ToolBox` 校验 JSON Schema 的 `integer` 参数时，若不写 `not isinstance(value, bool)`，模型传 `start_line=True` 就会蒙混过关并被当成 `1`。
* **`PurePosixPath.match("src/**/*.py")` 的版本差异**：不同 Python 版本对 `**/` 匹配零层目录（`src/a.py`）存在差异。在 `search_tools.py` 中显式转成正则 `_glob_to_regex` 处理 `**/` 为 `(?:.*/)?`，确保在 Python 3.12 主力机与 3.14 开发机行为完全一致。

### 3. 静态引用扫描的真实覆盖边界（不吹牛的理由）
* **现象**：在本仓库对 `execute_query` 运行 `find_references` 时，准确找出了 `src/code_agent/cli.py:295` 与 `tests/` 下的 3 处调用，但同样调用了 `execute_query` 的 `eval/run_eval.py` 没有出现。
* **原因**：W8 S1 的 `scan_project` 仅把 `src/` 归为 `source_files`、`tests/` 归为 `test_files`，评测与脚本目录 `eval/`、`scripts/` 不在其扫描集合内。
* **认知沉淀**：任何静态工具都有声明好的覆盖范围与解析边界，在工具 `note` 中明示“不承诺已找出全部调用点”，比虚假承诺“全仓 100% 找全”可靠得多。

---

## 十八、W10 S1 调查循环与预算守卫避坑

### 1. 批处理多 `tool_calls` 中途触顶不能直接 `break` 丢弃 `call_id`
* **遇到的问题**：模型单轮并行吐出多个 `tool_calls` 时，若执行到中途耗尽 `max_tool_calls`，直接跳出循环会导致部分 `tool_call_id` 没有对应的 `ToolMessage`。
* **坑在哪里**：OpenAI / DeepSeek Chat Completions 协议强制要求 `AIMessage` 中的每一个 `tool_call_id` 后都必须紧跟对应的 `ToolMessage`；一旦缺漏，后续调用预留总结模型时会直接报 400 协议错误。
* **怎么解决**：在 `Investigator.run()` 的工具循环内，对预算耗尽后剩余的 `call_id` 不实际调度 `ToolBox`，而是补发一条 `error_code="budget_exhausted"` 的合成 `ToolMessage`，兼顾硬拦截与消息协议完整。

### 2. 探查预算与总结预留必须双水位线分离，且总结时须摘掉工具绑定
* **坑在哪里**：
  - 若把 `max_turns` 或 Token 全用于探查，撞限退出时已无余量让模型做阶段性归纳；
  - 若总结阶段仍用 `bound_model`（带工具 Schema），模型仍可能再次发起 `tool_calls`，导致预算收口失控。
* **怎么解决**：在 `InvestigationBudget` / `BudgetTracker` 中划分两道水位线：先用 `explore_*` 水位线停止探查，再用裸 `self.model.invoke`（不调用 `bind_tools`）完成收口总结；若总上限已被击穿或模型抛出异常，则由 `_build_programmatic_fallback()` 确定性汇总已有观测与缺口，绝不再发起模型请求。

### 3. `ChatModelLike(Protocol)` 兼顾离线 Mock 与 `mypy` 严格校验
* **坑在哪里**：`stream_ask` 写死 `BaseChatModel` 会迫使测试替身继承 Pydantic 重基类；`execute_query` 退回 `Optional[Any]` 又完全失去了静态检查。
* **怎么解决**：在 `investigator.py` 中声明最小结构协议 `ChatModelLike(Protocol)`（仅约定 `invoke` 与 `bind_tools`），运行期依然直调 `get_chat_model()` 返回的真实 `ChatDeepSeek`；同时 `bind_tools` 的 `tools` 参数需对齐 `BaseChatModel` 源码标注为 `Sequence[dict[str, Any]]`（而非更宽的 `Mapping`），防止参数逆变导致真实模型反而通不过 `mypy` 校验。

---

## 十九、W10 S2 & S3 证据账本、防死锁与实机调优避坑

### 1. “工具入账 vs 回答审账”机制与裸文本误放行漏洞
* **机制边界**：`EvidenceItem` 绝不是由模型最终回答生成的，而是由宿主机在每次 `ToolBox.dispatch()` 返回后从 `ToolResult.data` 采集并加注哈希的；模型最终 `AIMessage` 仍是一段可读自然语言，只需按约定在句末附带 `[E#]` 和 `[文件路径:起始行-结束行]`，最后由 Python 端的 `ledger.verify_answer()` 做正则抽取与底账对照。
* **踩到的盲区**：初版 `EvidenceVerification.has_unverified_claims` 仅检查 `unknown_evidence_ids` 或 `unverified_count > 0`。当模型完全不标出处、只吐一段裸文本时，两个值都为空/0，导致 `has_unverified_claims` 错误返回 `False`。
* **解决与梳理**：
  - 增加 `missing_evidence_binding: bool`（账本已采证但回答未绑定任何 `E#` 或物理引用时置 `True`）并并入 `has_unverified_claims`，彻底堵住裸文本放行漏洞；
  - 将 `lookup_symbol`（坐标与签名）和 `search_text` / `find_references`（单行预览）隔离为 `COORDINATE_ONLY`，严禁充当函数体实现依据；
  - 实测还观察到模型会把两行相邻 `text_match`（`57-57` 与 `58-58`）合并写成 `[minisite/cli.py:57-58]`，因账本目前只对 `SNIPPET_BODY` 做区间合并，该引用被严格判为 `UNVERIFIED` 提醒。

### 2. 代码合并残留导致双倍工具调用与重复告警
* **遇到的问题**：手动往 `investigator.py` 贴入新版防死锁与账本逻辑时未删掉旧版分发块，导致每次合法工具调用在同一次循环里执行了两遍（`tool_calls_used` 翻倍、重复插入同 `call_id` 的 `ToolMessage`）；`evidence_ledger.py` 也因残留旧 `if` 语句把同一条未绑定告警追加了两次。
* **避坑要点**：长函数做局部替换后，务必对照单测与 diff 确认旧分支已完整移除，避免出现“新旧代码并排运行”的隐蔽双倍执行。

### 3. 真机实跑暴露的三大预算放大器与协同治理
* **遇到的问题**：初次在 `eval/fixtures/mini_repo` 上通过 CLI 实跑 Case 035 时，3 轮 6 次工具就吃掉了 `19,090` tokens（触发 `total_tokens_exhausted` 回退兜底，未能读取 `minisite/models.py`）。
* **根因拆解**：
  1. `search_text` 仅沿用 `IGNORED_DIRS`，未屏蔽 `traces/` 等运行产物目录，一次搜 `include_drafts` 拖入 10 条历史 `traces/*.json` 命中；
  2. `ToolMessage` 中同一份文本发了两份：`CodeSnippetResult` 同时含 `content` 与 `numbered_content`，`SearchTextData` 同时含 `matches` 与 `formatted_preview`，再叠加上 `indent=2` 缩进，每轮对话历史重复放大；
  3. 默认 `max_turns=4`（仅 3 轮探查）与 `max_total_tokens=16000` 对跨 3 个文件的调用链追踪偏紧。
* **解决与效果**：
  - `search_tools.py` 默认通过 `DEFAULT_EXCLUDE_PATTERNS` 屏蔽 `**/traces/**`、`**/logs/**`、`**/eval/runs/**`、`**/.pytest_tmp/**`、`**/.pytmp/**`（支持显式传 `exclude_patterns=()` 放行）；
  - `investigator.py` 的 `_format_tool_message_payload` 在账本完成原始 `content` 留存后，剥离发给模型的重复载荷并改用紧凑 JSON；
  - 默认预算调整为 `max_turns=6`、`max_tool_calls=12`、`max_total_tokens=100_000`、`reserve_summary_tokens=4_000`（用轮数/次数控节奏，用 10w Token 做安全兜底）。重跑 Case 035 后，6 轮 9 次工具总计 `28,789` tokens（11.14s）即读齐 3 个文件并完整输出三板块结构化报告。

---

## 二十、W10 W 独立验收盲测与冒烟测试避坑

### 1. 工具 0 命中不入账引发的模型 `[E#]` 顺延幻觉
* **遇到的问题**：在 `mini_repo` 独立验收任务 1 中，前 8 条工具命中登记为 `E1~E8`，随后 T4/S8（`find_references`）与 T5/S9（`search_text`）均返回 0 条结果；最终模型回答里出现了 `[E9]`、`[E10]`，被 `EvidenceLedger.verify_answer()` 报错：`回答引用了账本中不存在的证据 ID：E9, E10`。
* **坑在哪里**：`EvidenceLedger.record_tool_result()` 为保证“空结果不产生虚假证据”，只在命中条目非空时分配 `E#`；但模型在长对话里容易按工具调用次数直觉顺延编号，把未入账的空查询也当成 `E9`、`E10`。
* **认知沉淀**：这恰恰验证了“程序级审账不可替代 Prompt 自律”的设计价值——`unknown_evidence_ids` 能够精准暴露并拦截空查询顺延编号，防止模型把“0 命中”伪装成带编号的实证。

### 2. `tests/smoke/` 目录层级与 `parents[N]` 相对基准
* **遇到的问题**：初次手写 `test_v01_investigate.py` 时放到了 `tests/` 根目录而非 `tests/smoke/`，导致 `Path(__file__).resolve().parents[2] / "eval" / "fixtures" / "mini_repo"` 向上多跳了一级，全部 3 个用例报 `NotADirectoryError`。
* **避坑要点**：阶段性端到端冒烟测试统一沉淀在 `tests/smoke/` 下（供 W16 S2 直接执行 `pytest tests/smoke` 聚合回归），对应仓库根目录深度固定为 `parents[2]`；移入 `tests/smoke/test_v01_investigate.py` 后一次跑通 3 项。

---

## 二十一、W11 S1 规范拆解和人工确认环避坑

### 1. 跟平时“AI 弹问题让我选”有啥不一样？
* **以前用工具的感觉**：AI 问你选 A 还是选 B，你回一句，它接着靠聊天记录自由发挥，没落成死规矩。
* **今天做的东西**：模型先干粗活，把一篇长文档拆成带字段的“检查清单草稿”（`DRAFT`），人拿着清单打勾（`CONFIRMED`）、改字段（`EDITED`）、划掉废话（`SKIPPED`）。后面 S2 搜代码、S3 查对错只认 `active_rules()` 里放行的条目——没确认的草稿和跳过的条款直接被代码拦在门外，不靠模型“自觉记住”。

### 2. 别让模型自己猜 Markdown 行号
* **坑在哪里**：直接把整篇 `.md` 喂给模型让它输出起止行号，它经常把正文里的数字（比如“10 秒”）看串，或者自己脑补一个行号。
* **怎么解决**：先用现成的 `MarkdownDocChunker` 切块，给每块标上 `[Chunk 0]`、`[Chunk 1]` 和真实起止行号；模型只要说清楚出自哪个 `Chunk`，程序再用 `_ground_source_location` 把行号卡死在那个切片的真实物理范围内，超了就兜底拉回来并记一条 warning。

### 3. 拿真模型一跑就露馅的两个毛病（刚好靠人确认兜住）
* **现象**：拿 `deepseek-flash` 实跑样本规范（3.44s）时，行号全对、背景介绍也跳过没乱拆，但有俩明显习惯：
  1. **拆得太碎**：把“平时 10s，`/export` 放宽到 60s”拆成两条独立规则，把“禁止 `os.system`，改用 `subprocess.run`”也拆成两条。如果项目里根本没有 `/export`，不跳过的话后面代理就会白白去全仓瞎找一通。
  2. **适用范围写太大**：比如写了一条“`get_chat_model` 默认关闭 `thinking`”，模型填出来的范围是“**`get_chat_model` 函数及其所有调用点**”。实际上只用看定义本身，写上“所有调用点”就会让后面的代理去翻几十个调用处，白烧 Token。
* **体会**：在 S1 花 30 秒把范围改窄、把用不上的条款按 `s` 跳过，比后面跑 S2/S3 误报一堆、白花几万 Token 划算得多。

### 4. 带 `input()` 的交互函数怎么写才能测？
* **做法**：`interactive_confirm_rules` 里不写死内建的 `input` 和 `print`，而是留两个默认参数 `input_fn=input` 和 `print_fn=print`。平时终端用啥也不用传，写单测时传个列表迭代器和空列表进去，就能把回车确认、改字段、跳过、`all`、`q`、补录全测一遍，不会卡死终端。

---

## 二十二、W11 S2 & S3 & W 候选绑定、四态审计与 CLI 实跑避坑

### 1. 自动定位与人工辅助必须“软删除 + 双口径”分离，严禁混报成绩
* **坑在哪里**：如果人工排除噪音候选时直接从列表中 `pop()` 删除，或者把人工新增的候选和自动定位结果混在同一个计数里，后续复盘时就再也分不清“到底是检索系统自己找准了，还是全靠人手动补进去的”。
* **怎么解决**：
  - 在 `rule_matcher.py` 中，人工排除采用 `excluded_by_human = True` 软删除（从 `effective_candidates` 移出，但仍保留在 `auto_candidates` 中）；人工新增单独标记 `CandidateSource.HUMAN_ADDED` 并记入 `interventions`；
  - `summary_metrics()` 与报告输出严格分列 **S2 自主定位成绩**（纯自动）和 **人工辅助与最终生效**；
  - 同时路线 B（混合检索）强制过滤 `chunk.source_type != "code"` 且截断 `norm_score < 0.35`，避免把规约 Markdown 自己或低分尾噪召回进候选集。

### 2. 四态审计闸门的两条红线：“零命中不乱判违规”与“确认缺失允许判违规”
* **坑在哪里**：
  - 搜索不到实现时，模型容易直接下 `VIOLATED`（实际可能是没搜对词、外部配置不在仓内或工程无该场景）；
  - 反过来，如果一刀切规定“没找到某行代码就只能判证据不足”，那么像 R3 这种“异常分支里漏写 `logging.warning`”的真实违规又会被全部洗成 `INSUFFICIENT_EVIDENCE`。
* **怎么解决**：
  - `_apply_verdict_guard` 强制要求 `VIOLATED` 至少包含 1 处账本核验通过的正文证据（`VERIFIED_BODY`）：搜索 0 命中时模型即便硬判 `VIOLATED`，也会被程序直接降级为 `INSUFFICIENT_EVIDENCE` 并保留程序实录的 `investigated_scope`；
  - 当模型确实读取了 `BuildEngine.build`（`minisite/engine.py:80-102`）与上游调用方 `run_cli`（`minisite/cli.py:55-85`）正文、证实在适用范围内必需行为缺失时，账本存在充分 `VERIFIED_BODY`，正常放行 `VIOLATED`；
  - 对“全仓禁用 `os.system`”这类否定式条款，仅在 `has_zero_hit_search and not inv_result.evidence_items` 时放行无正文 `COMPLIANT`，不强迫模型编造行号。

### 3. 真机实跑挖出的典型幻觉：把离散 `search_text` 单行私自拼成连续区间
* **遇到的问题**：在纯自动基线 `eval/runs/spec_verify_001.md` 中，R6/R7 业务判断为 `NOT_APPLICABLE` 本身合理，但都被程序防幻觉闸门强制降级成了 `INSUFFICIENT_EVIDENCE`。
* **坑在哪里**：模型调用 `search_text("import ...")` 拿到了 `minisite/config.py` 的第 3、4、5、6、8 行单行命中（第 7 行是空行未返回）以及 `minisite/models.py` 的第 3~7 行单行命中，写总结时顺手把这些离散单行拼成了连续区间 `[minisite/config.py:3-8]`、`[minisite/models.py:3-7]`。而 `EvidenceLedger` 故意**只对 `SNIPPET_BODY` 做区间合并，不对 `TEXT_MATCH` 合并**（单行搜索无法证明中间跳过行的内容），于是判定为 `UNVERIFIED` 并触发降级。
* **后续处理**：基线阶段保持诚实记录、不魔改迎合样本；留待 W12 加固时在审计 Prompt 中明确约束“离散 `search_text` 单行命中不得合并为 `a-b` 区间，需引用区间必须先调 `read_file_snippet`”。

### 4. CLI `/verify-spec` 的 Windows 路径、REPL 防崩与 PyCharm 工作目录暗坑
* **Windows 反斜杠与 REPL 容错**：在 Windows 下对命令行参数切词必须使用 `shlex.split(raw_arg, posix=False)` 并手动剥离外层引号，否则 `posix=True` 会直接吞掉 `eval\fixtures\...` 的反斜杠；在交互循环里不能直接让 `argparse.parse_args()` 抛 `SystemExit`，否则输错一个参数整个 CLI 会直接退出。
* **PyCharm 工作目录坑**：在 PyCharm 中直接右键运行 `src/code_agent/cli.py`，默认 Working directory 是 `src/code_agent` 而非仓库根目录，导致 `--repo .` 扫错目录且找不到 `eval/fixtures/sample_spec.md`。将 Run Configuration 的 Working directory 设为仓库根目录，或在根目录以 `python -m code_agent.cli --repo ...` 启动即可彻底解决。
* **实测人工确认环收益**：同一份 `sample_spec.md` 在 `mini_repo` 上对照，走人工确认环（S1 修正 R5 缺失配置口径 + 跳过 R6/R7，S2 排除 R5 噪音 `C3`）对比 `--yes` 纯自动：工具调用 `56 → 36`（-35.7%）、Token `157,980 → 106,821`（-32.4%）、耗时 `58.19s → 36.25s`（-37.7%）、程序降级 `2 → 0`。

---

## 二十三、W12 S1~W 变异测试、AST 预检与上游分支追查避坑

### 1. Python 实例方法跨文件调用属于 `ATTRIBUTE_ACCESS`，不能一刀切当噪音丢弃
* **遇到的问题**：在 `mini_repo` 上测试 `branch_tracer` 从 `BuildEngine.build` 向上追查上游调用方 `run_cli` 时，只追到了 `minisite.cli.main`，反而漏掉了 `minisite/cli.py:67` 处的 `engine.build()`。
* **坑在哪里**：
  - Python 是动态类型语言，静态分析无法凭 `engine.build()` 断言局部变量 `engine` 的运行时类型，因此 W9 `find_references` 诚实将其标记为 `ReferenceConfidence.ATTRIBUTE_ACCESS` 而非 `EXPLICIT_IMPORT_CALL`；
  - 初版 `branch_tracer` 把所有 `ATTRIBUTE_ACCESS` 直接丢进 `unresolved_callers`，导致面向对象的类方法调用链全部断掉。
* **解决与梳理**：对 `kind == "method"` 的目标符号，结合 `SymbolIndex.inspect_module_deps()` 核验调用方模块是否显式导入了该类所属模块（或同文件）；满足依赖关系时将其纳入上游候选追查，同时**保留原始 `ATTRIBUTE_ACCESS` 可信度标签**，既不盲目猜类型也不截断主干调用链。

### 2. 防局部武断误报闸门的“薄壳入口”误拦陷阱
* **遇到的问题**：初版 `_find_unread_upstream_guard_callers` 只要规则文本含“上游”字样就要求把所有上游调用方都读一遍才能判 `VIOLATED`，结果导致已有单测 `test_verify_spec_cli.py` 中 `BuildEngine.build` 的真实违规被误降级——因为测试读了 `engine.py` 和 `run_cli`，却没去读只写了一行 `sys.exit(run_cli())` 的 `main()`。
* **坑在哪里**：
  - 规则文本里出现“上游”不代表所有更外层的薄壳包装函数都可能承担守卫职责；
  - 同理在 `variant_b_branch` 中，`run_sync_job` 在调用 `fetch_with_retry`（第 21 行）**之后**的第 26 行才有 `if` 守卫，该守卫不可能兜底保护更早发生的 `fetch_with_retry` 内部重试逻辑。
* **解决与梳理**：
  - 利用 AST 行号与控制流拓扑精确界定“潜在上游守卫”：仅当上游调用方在**调用行之前存在 `if` 守卫（`guard.line_number < call_line_number`）**，或**函数内存在 `try/except` 捕获分支**，且账本中未读取其源码正文时，才拦截局部 `VIOLATED` 并强制降级；
  - 这样既能 100% 拦下只读 `hooks.py` 未读 `runner.py` 前置白名单守卫的误报，又不会误伤 `mini_repo`（`main()` 无守卫无 `try/except`）和变体 B（`fetch_with_retry` 局部内部违规）。

### 3. 静态预检“认得清就加速，认不清就退让”的分工边界
* **避坑核心**：AST 预检（`ast_rule_checker`）只对语法结构明确的禁用接口（无别名 `Call(func=Attribute)` / `Call(func=Name)` / 裸内置函数）做确定性扫描，遇到别名导入、重绑定、星号导入、`getattr`/`importlib` 必须标 `unresolved` 移交 Agent；遇到“禁用异步操作”这类无明确 API 名的语义规则，直接返回 `NOT_APPLICABLE` 退让给大模型，绝不输出虚假的“0 命中”误导下游。
* **真机实测收益**：在 `variant_c_forbidden` 上，AST 预检毫秒级命中 `sync_worker/hooks.py:9`，使 R5 审计 Token 从对照组 D 的 `25,939` 降至 `17,668`（-31.9%）。

### 4. 真机变异测试暴露的“规约字面口径 vs 运行时校验”分歧（R2 案例）
* **遇到的问题**：冻结基线真机实跑 4 个变体（`--yes` 无人工干预）时，3 类注入反例 3/3 精准抓出、R7 上游守卫 4/4 全判 `COMPLIANT`，但对照组 D 及 A/B/C 的 `R2` 全部报 `VIOLATED`。
* **坑在哪里**：`spec.md:9` 写了“显式校验 `timeout_seconds` 为**正整数**”，而代码只写了 `if timeout_seconds <= 0:`（整数靠静态类型标注 `int`，未写运行时 `isinstance(timeout_seconds, int) and not isinstance(timeout_seconds, bool)`）。模型严格按字面核对后抓出 `1.5` / `True` 穿透漏洞，属于“规约口径严苛度分歧”而非幻觉。
* **工程认知**：严格遵循“不改规约迎合实跑结果”铁律如实记录该误报与归因；同时再次验证了 W11 S1 人工确认环在源头澄清“仅校验数值正负 vs 运行时强类型检查”的不可替代性。
