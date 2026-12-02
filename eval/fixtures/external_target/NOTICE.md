# External Target Fixture (`tenacity`)

- **来源**: 知名纯 Python 开源重试库 `tenacity`（Apache License 2.0），从本地环境提取纯 `.py` 源码用于 W15 陌生工程跨域泛化检验。
- **规模**: 12 个 `.py` 文件，2,155 行纯 Python 代码（平铺包布局 + 嵌套子包 `tenacity/asyncio/` + 大量相对导入与 `__init__.py` 重导出）。
- **用途**: 独立盲测与泛化瓶颈暴露，严禁针对本目录编写任何工程特判或硬编码逻辑。
