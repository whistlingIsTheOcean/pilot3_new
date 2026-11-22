# Pilot 3 · 深度学习论文搜索

使用 Acemap 做论文检索，再用 SemOpenAlex 的署名和主题关系，从首轮结果出发寻找同作者、同主题的论文。项目也支持英文日期和作者约束、同名作者消歧，以及基于 CS-KG 2.0 的方法发现。

## 提交包解压后运行

完整示例使用 Windows x64 和 Python 3.13。在解压出来的项目目录运行：

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
& .\.venv\Scripts\python.exe -m pilot_search serve --port 8001
~~~

安装脚本新建 `.venv`，从官方源安装固定版本的 Python 依赖，并使用提交包自带的模型。结束前会验证 spaCy 日期抽取、BART 意图分类与 BGE 任务锚定。若有多个 Python，可用 `-Python "C:\path\to\python.exe"` 指定 3.13 解释器。`-PyPIIndexUrl https://pypi.tuna.tsinghua.edu.cn/simple` 可切换普通依赖的镜像。CPU 版 PyTorch 使用官方源。

保持终端运行，在浏览器打开 [http://127.0.0.1:8001/](http://127.0.0.1:8001/)。页面需要联网访问 Acemap 和 SemOpenAlex。用 `Ctrl+C` 停止服务，也可用 `--port` 改端口。

## 快速验证核心搜索

用 Python 标准库即可验证共同作者多跳检索。在线检索需要 Acemap 和 SemOpenAlex 可访问：

~~~powershell
python -m pilot_search search "transformer for time series prediction" --slots rules
~~~

## 使用网页

展开搜索框下方的「解析实验」，独立选择槽位抽取和意图分类。网页和 CLI 默认使用规则＋spaCy 抽取槽位，使用规则判定意图。查询后的「查询解析」显示实际组合、解析耗时、语义槽、可用的实体片段和发往 Acemap 的检索词。启用 BART 时，同时显示原始最高分标签与各标签相对分数。实际执行的意图见 `kind`。方法发现匹配到图谱任务时，页面还显示方法及来源论文。

日期区间作用于两块结果。`after 2024` 从 2024-01-01 起，`before 2024` 到 2024-12-31 止，均含当天。`latest` 使两块分别按发表日期降序。作者包含和排除只作用于 Acemap 主结果，多跳从通过过滤的主结果选锚点。遇到同名记录时，网页展示作者姓名和代表作品，选择后继续。

## 命令行

~~~powershell
& .\.venv\Scripts\python.exe -m pilot_search search "transformer for time series prediction"
~~~

命令行和网页共用同一个搜索入口。JSON 包含查询、`acemap_results`、`multi_hop_results` 和 `enhancement_status`。多跳结果的 `evidence` 给出锚点论文、候选论文、共享作者和共享主题的图谱标识，其中论文的 `authors` 列出本次路径找到的共享作者。

只检查阶段 1 而不请求搜索接口，可运行以下命令。`--slots rules` 和 `--router bart` 也适用于 `search`。若搜索返回 `plan.author_selections`，用 `--choose INDEX=AUTHOR_ID` 指定候选。

~~~powershell
& .\.venv\Scripts\python.exe -m pilot_search analyze "transformer papers published March 2024"
& .\.venv\Scripts\python.exe -m pilot_search search "latest works of andreu karparthy" --choose 0=SEM4OEJEOUZCQjk
~~~

## 模型与图谱数据

提交包中的 `.models/bart` 和 `.models/encoder` 分别保存 [BART-MNLI](https://huggingface.co/facebook/bart-large-mnli) 和 [BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) 的权重、配置及分词器，约 1.76 GB。`.models/wheels/en_core_web_sm-3.8.0-py3-none-any.whl` 是 spaCy 英文模型安装包。必须保留这三项，`setup.ps1` 从本地读取模型。打包时排除已有的 `.venv` 和 Git 历史。

仅运行核心搜索时，解析模型缺失会提示并回退到规则。BGE 缺失时，方法发现会提示并回退到关键词任务锚定。

方法发现使用 Danilo Dessì 等人发布的 [CS-KG 2.0 v1.0](https://zenodo.org/records/14167682) 的本地 CSV 子集，收录 **23 个深度学习任务及 46 条方法关系**，覆盖计算机视觉、自然语言处理、语音、时序、图学习和推荐系统。每条关系保留 CSV 成员文件名、原声明 ID、关系和原图所列的一个来源论文 ID。任务描述、别名和显示名用于本地检索。首轮论文检索由 Acemap 提供，按作者扩展访问 SemOpenAlex 的在线 SPARQL 接口。[查看任务与证据清单](pilot_search/planning/cskg_tasks.json)

## 模块

| 目录 | 职责 |
| --- | --- |
| [pilot_search/query](pilot_search/query) | 查询校验、槽位抽取、意图分类和解析实验 |
| [pilot_search/planning](pilot_search/planning) | 检索计划、作者消歧、方法和证据路径 |
| [pilot_search/acemap](pilot_search/acemap) | 首轮检索，保留上游顺序 |
| [pilot_search/graph](pilot_search/graph) | DOI 链接，查询同作者、同主题的候选及证据 |
| [pilot_search/results](pilot_search/results) | 跨结果与版本去重，合并证据，按标题匹配排序 |
| [pilot_search/web](pilot_search/web) | 本地 HTTP 接口与演示页面 |

默认请求 Acemap 前 10 条，取最多 4 个可链接的图谱锚点，展示最多 8 篇新增论文。图谱查询对每个锚点最多选择 30 篇候选，优先按共享主题和作者的数量选取。最终排序比较查询词与候选标题，支持如 prediction 和 forecasting 的常见变体。

## 测试和数据

~~~powershell
python -B -m unittest discover -s tests -v
~~~

提交包省略开发计划和旧 ConceptNet、CSO 压缩包时，测试会跳过对应的四项仓库检查。已安装模型后，可用 `& .\.venv\Scripts\python.exe -B -m scripts.verify_models` 单独检查随包模型。

[时序预测测试样本](tests/fixtures/time_series.json)保存了 Acemap 首轮前 10 条的必要字段、DOI 链接和 SemOpenAlex 的部分候选及路径。文件头部记录了端点、查询和采集时间。测试可离线使用该样本。实时结果受公开接口的数据覆盖和可用性影响。

模型实验使用[固定查询样本](tests/fixtures/v2_queries.json)。以下命令在本地比较四种解析组合、意图命中、槽位匹配和热态解析耗时，并比较关键词和 BGE 的任务锚定结果。

~~~powershell
& .\.venv\Scripts\python.exe -m scripts.compare_parsers
~~~

在本机 CPU 上用固定样本实测了 9 条查询。耗时是模型加载后的解析中位数，搜索接口耗时另计。

| 槽位抽取 | 意图分类 | 执行意图命中 | 原始 BART 标签命中 | 已标注槽位全部匹配 | 解析中位耗时 |
| --- | --- | ---: | ---: | ---: | ---: |
| 规则 | 规则 | 7/9 | — | 7/9 | 低于 0.1 ms |
| 规则＋spaCy | 规则 | 7/9 | — | 9/9 | 6.6 ms |
| 规则 | BART | 9/9 | 6/9 | 7/9 | 347.5 ms |
| 规则＋spaCy | BART | 9/9 | 6/9 | 9/9 | 358.3 ms |

spaCy 在这批样本中补出了具体月份和带上下文的人名。BART 找对了两条探索式改写的意图，也把 VLA 日期查询和两条作者约束查询建议为方法发现。执行时，只有查询含明确的方法请求线索才采纳这种切换。可以用 `VLA models after 2024` 对照 `bart_intent` 和 `kind`。

BGE 锚定同时检查最高相似度和前两名差距，阈值分别为 0.62 和 0.035。相似度低或前两名难以区分时，以任务描述检索并省略图谱方法证据。固定样本包含一个领域外输入，以及容易与整图分类混淆的像素级分割描述，可用于观察扩展索引后的任务锚定表现。
