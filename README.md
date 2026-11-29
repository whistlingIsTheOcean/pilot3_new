# Pilot 3 · 阅读推荐整合版

## 一键安装并启动

在项目根目录运行对应入口。需要 **64 位 CPython 3.11、3.12 或 3.13**，推荐 3.12。Linux 需使用 glibc 发行版，并提供 Python 的 `venv` 模块。

| 平台 | 命令 |
|---|---|
| Windows x64 | `powershell -NoProfile -ExecutionPolicy Bypass -File .\Start.ps1` |
| macOS Apple Silicon | 双击 `Start.command`，或运行 `bash ./Start.command` |
| Linux x64 / ARM64 | `bash ./start.sh` |

三个入口共用同一个 Python 启动器。已经选好解释器时，也可直接运行 `python -B -m scripts.start`。首次启动会创建 `.venv`，安装依赖和 spaCy 英文模型，并在本地缺少 BGE-small 时下载其权重。首次安装需要联网，后续可以直接复用。服务就绪后打开 [论文助手](http://127.0.0.1:8011/)。用 `Ctrl+C` 停止。

- `--setup-only` 只配置环境与模型。`--with-bart` 另外准备先导版 BART 意图分类实验。`--no-browser` 适用于服务器。`--port 8012` 可换端口。
- 可用 `PILOT3_PYTHON` 指定解释器，或用 `PILOT3_ENV` 指向已安装依赖的虚拟环境。`PILOT_SEARCH_MODELS` 可指向已有的 `.models`，例如从原离线包解压出的模型目录。目录中已有的 BGE-M3 和配套图快照会被启动流程识别。
- Git 仓库提供 [空白 API 配置示例](campus-api.example.json)。需要 DeepSeek 问答和 Graphiti 长期兴趣时，复制为 `campus-api.local.json`，填入自己的密钥再启动。搜索时需要联网访问论文数据源。
- 原 Windows 离线包继续使用 [离线安装步骤](#提交包解压后运行)，要求 Windows x64 和 64 位 Python 3.13。

## 体验阅读推荐

### 针对论文检索原文并问答

右侧可问“读原论文，第二篇训练时的优化器和学习率是什么？”或先选文再点“只问入选论文”。系统限定当前论文范围，优先依据已有 arXiv ID 获取 HTML；正式发表版本没有 ID 时，通过 arXiv 标题与作者共同匹配，无法唯一核验就提示补充链接。HTML 不可用时读取 PDF 文本层。中文问题由模型生成英文段落检索词，BGE 与词项匹配检索正文，模型最多三轮调用“章节目录/段落检索”工具，再生成和核验逐条引用。

回答中可展开“正文检索过程”以及带章节/来源的引用。正文与段落向量缓存在运行数据目录的 `paper-text/`，后续问题复用缓存。无 API 时显示检索到的原文摘录；无法取得正文时明确标注并使用现有摘要。需要新增依赖 `pypdf==6.4.0`，通过 `Start.ps1` 会自动检查安装。扫描 PDF、图表及公式抽取可能不完整，不声称已完成视觉理解。

开发者可用 `python -B -m scripts.check_fulltext` 对真实《Attention Is All You Need》进行中文原文问答验证，记录保存在 `paper-text/validation-attention-*.json`（会调用配置的模型 API）。

1. 在左侧搜索论文。在任一结果上展开“查看概念原句”，可以看到匹配的概念、来自标题或摘要的原句以及高亮位置。
2. 点“标记已读”，再点“选下一篇”或“选一组 4 篇”。已读记录按浏览器用户保存在本机 SQLite，支持刷新、新对话和撤销。收藏独立保存。
3. 在入选列表下方输入问题，点“只问入选论文”。右侧回答沿用 Pilot 3 的证据和引用检查；未配置模型服务时，显示可核对的原文摘录。

## 整合方式

概念抽取沿用 Acemap 的 60 个概念和中英文别名，增加了 7 个与 Pilot 示例相关的概念，保留匹配词和原句在原始字段里的字符起止位置。概念命中仅表示原文提及；方法判断仍需阅读证据。词表位于 `pilot_search/evidence/reading_concepts.json`。

搜索完成后，“论文社群图”根据本轮满足条件、去重后的论文，用标题和摘要、作者、主题和可核验的引用路径现场构建关系图。沿用循引的六类关系、逐层近邻稀疏化、度归一化和多层 Louvain 划分。图上可以按社群或关系筛选，点节点查看邻域。颜色表示社群，勾号表示已读，双圈表示本次推荐。当前图只覆盖这次查到的论文和可用关系。

选文仍以 Pilot 相关性打底，采用 72% 相关性和 28% 归一化边际覆盖增益。每篇有边的论文把 0.75 的社群权重给自身所属社群，另有 0.25 按相邻论文的边权分配；概念和主题的覆盖权重为 0.7。每加入一篇就重新计算各维度剩余覆盖。社群号仅在本轮有效，过往已读通过论文身份映射到本轮社群，未出现在本轮的历史论文继续贡献持久化概念与主题。表格展示已读和加入推荐后的模型覆盖度，选文卡显示总增益及社群贡献。权重尚未在整合系统重新调参。

## 原版 Pilot 3 文档

# Pilot 3 · 深度学习论文搜索

使用 Acemap 做论文检索，再用 SemOpenAlex 的署名和主题关系，从首轮结果出发寻找同作者、同主题的论文。项目也支持英文日期和作者约束、同名作者消歧，以及基于 CS-KG 2.0 的方法发现。

## 期末版论文助手

浏览器操作、经过验证的查询和复现步骤见[搜索与论文助手指引](SEARCH_GUIDE.md)。

按 [一键安装并启动](#一键安装并启动) 完成配置后打开 [论文助手](http://127.0.0.1:8011/)。默认首页左侧是搜索，右侧是论文助手。两处都可以发起检索。右侧可扩展参考文献、对当前列表追加约束，或单独问某篇论文的内容。`/pilot` 是先导版入口。

后端默认使用 DeepSeek 官方 API（`deepseek-flash`）。复制 [配置示例](campus-api.example.json) 为项目根目录的 `campus-api.local.json`，填入自己的 API 密钥，启动时自动读取。Git 忽略这份本地配置。后端也支持用 `PILOT_SEARCH_API_KEY` 覆盖。配置文件由后端读取，排除在 Git 和网页静态资源之外。网页默认关闭思考，打开「深度思考（High）」后以 `reasoning_effort=high` 处理当前搜索和聊天请求。Graphiti 独立执行记忆写入。

右侧可输入「我想要 VLA，24 年以后的成果」，从 2024-01-01 起筛选主结果和多跳结果。输入「OpenVLA 的后续工作的 VLA 有哪些」会查找论文并沿 SemOpenAlex 的入向引用扩展。要求解释论文内容或比较结果时会另做证据问答。

长期兴趣和本地语义索引默认保存在用户目录的 `.pilot-search/` 下，Mac 一键入口沿用 `~/Library/Application Support/Pilot3/`。聊天和结果快照保存在当前服务进程。可以通过 `PILOT_SEARCH_GRAPH_SNAPSHOT` 导入工作图快照，通过 `PILOT_SEARCH_GRAPH_VECTORS` 指定实验室导出的 MetaPath2Vec JSON，或通过 `PILOT_SEARCH_RERANKER` 指定本地单输出交叉编码器权重目录。无模型密钥时，搜索仍可用先导规则和本地图排序，聊天只提供当前结果的可引用摘录。更多接口见 [开发约定](DEVELOPMENT.md)。

如果 `.models/bge-m3/` 包含本地权重和分词器文件，期末版自动用 BGE-M3 的稠密向量召回缓存中的论文。BGE-M3 使用独立 SQLite 索引，缓存随检索增量更新，页面会显示实际参与召回的模型。需要切回原有 BGE-small 索引时，在启动前设置 `$env:PILOT_SEARCH_RECALL_MODEL = 'bge-small'`。BGE-small 仍用于候选文本相似度，交叉编码器由 `PILOT_SEARCH_RERANKER` 单独配置。 [模型和版本清单](scripts/retrieval_benchmark/models.json)

要加载离线包中的可选 MetaPath2Vec 图向量和配套图快照，从项目根目录启动前设置以下变量。

~~~powershell
$env:PILOT_SEARCH_GRAPH_VECTORS = (Resolve-Path .\.models\graph\pilot-2080\topic\embeddings.json).Path
$env:PILOT_SEARCH_GRAPH_SNAPSHOT = (Resolve-Path .\.models\graph\pilot-2080\graph.json).Path
~~~

期末版把搜索和聊天的原始输入、路由、执行计划及结果摘要写到运行数据目录下的 `query-log.jsonl`。设置 `PILOT_SEARCH_DATA` 时，日志与索引一起写到指定目录。给出明确年份范围的 VLA 检索先查 Acemap，缺少符合主题和日期的记录时补查 arXiv 预印本，页面会注明来源。

推荐演示顺序是搜索 `Transformer for time series prediction`，在右侧问「第一篇用了什么方法？」查看引用，再问「只保留 2024 年以后的结果并重排」。收藏一篇论文后可打开「使用我的兴趣」，观察同一候选池中的排名变化。

## 提交包解压后运行

完整示例使用 Windows x64 和 Python 3.13。在解压出来的项目目录运行：

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
& .\.venv\Scripts\python.exe -m pilot_search serve --port 8001
~~~

安装脚本用本机 Python 新建 `.venv`，从 `.models/wheels` 离线安装固定版本的依赖，并从包内加载模型。结束前会验证 spaCy 日期抽取、BART 意图分类与 BGE 任务锚定。安装期末版时给 `setup.ps1` 加 `-Research`，安装 `requirements-research-offline.txt` 中的附加依赖，启动端口用 `8011`。具体命令见 [搜索指引](SEARCH_GUIDE.md#解压后启动)。若有多个 Python，可用 `-Python "C:\path\to\python.exe"` 指定 3.13 解释器。

保持终端运行，在浏览器打开 [先导版](http://127.0.0.1:8001/pilot)。页面需要联网访问 Acemap 和 SemOpenAlex。用 `Ctrl+C` 停止服务，也可用 `--port` 改端口。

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

提交包中的 `.models/bart` 和 `.models/encoder` 分别保存 [BART-MNLI](https://huggingface.co/facebook/bart-large-mnli) 和 [BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) 的权重、配置及分词器，约 1.76 GB。离线安装所用的 `.models/wheels` 包含锁定依赖、CPU 版 PyTorch 和 spaCy 英文模型的 `.whl`。具体打包目录见 [搜索指引](SEARCH_GUIDE.md#打包时带哪些文件)。

从代码包联网准备上述两套模型时，在安装依赖后运行：

~~~powershell
& .\.venv\Scripts\python.exe -m pilot_search models all
~~~

仅运行核心搜索时，解析模型缺失会提示并回退到规则。BGE 缺失时，方法发现会提示并回退到关键词任务锚定。

方法发现使用 Danilo Dessì 等人发布的 CS-KG 2.0 v1.0。扩展后的本地 CSV 从原发布包的第 14、15、28、29 号成员提取 **279 个任务、1,393 条去重的任务—方法关系**，覆盖视觉、语言、语音与音频、时序、图学习与推荐、学习与优化、医学应用及机器人与控制八组。与先导版手工核对的关系合并后，实际索引为 **279 个任务、1,437 条关系**。每行保留原始任务标识、谓词、声明 ID、CSV 成员、图谱支持数和一个来源论文 ID。`usesMethod` 表示图谱抽取到论文中使用该方法的关系。首轮论文检索由 Acemap 提供，书目图扩展使用 SemOpenAlex 的在线 SPARQL。 [数据发布](https://zenodo.org/records/14167682) · [扩展 CSV](pilot_search/planning/cskg_methods.csv) · [先导证据](pilot_search/planning/cskg_tasks.json)

使用任务目录和深度学习方法标识筛选可追溯记录，按任务和方法去重，每任务最多保留 12 条新增关系。包含来源论文仅表明原发布包有此记录，实际方法发现还需结合在线论文核对。任务名或唯一别名可直接锚定，其他表达由本地 BGE 英文模型匹配。候选过于接近时继续用原任务描述在线搜索。例如「预测传感器的下一次读数」在扩展后的候选中，同时接近一般时序预测和风速预测，补充「根据按时间排序的历史观测预测未来值」可明确指向一般时序预测。

持有原始发布包时，可在仓库根目录重建扩展 CSV。

~~~powershell
python -B -m scripts.build_cskg_subset --archive <csv_release_v1.zip路径> --shards 14 15 28 29
~~~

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

检索使用随代码提供的 CS-KG 子集，旧 ConceptNet 和 CSO 压缩包无需准备。提交包省略开发计划时，测试会跳过对应的三项仓库检查。已安装模型后，可用 `& .\.venv\Scripts\python.exe -B -m scripts.verify_models` 单独检查随包模型。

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
