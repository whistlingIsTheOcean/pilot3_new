**注意事项**

用户使用、展示流程、功能亮点及开发/实验说明统一维护在根目录 `README.md`。旧说明入口只保留跳转；历史技术材料置于 README 的折叠附录，不能将历史计划或示例名次当作当前保证。`AGENT.md` 保留工程规则，`pilot_project.md` 保留课程原始要求。

1. 每次完成改动后，创建对应的 Git 提交，便于追踪和回滚。
2. 每次改动后，编写或更新对应的测试。交付给用户前，运行所有测试和相关验证，确认全部通过。

在仓库根目录运行 `python -B -m unittest discover -s tests -v` 执行当前测试。

正文问答约定：`pilot_search/evidence/paper_tools.py` 负责 arXiv 身份核验、正文缓存和受控段落工具。缓存置于 `PILOT_SEARCH_DATA/paper-text/`（JSON 与向量文件），不更改数据库结构。只访问已确认 arXiv 标识，工具限于本轮选定论文；记录章节及文本偏移，不能将模型生成内容作为原文。PDF 文本抽取不保证公式、图表或扫描件识别。
