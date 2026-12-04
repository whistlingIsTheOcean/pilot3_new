# Pilot 3 · 个性化论文检索与阅读推荐

输入研究问题，发现相关论文；结合收藏和已读记录，选择下一篇值得读的论文；针对选中的论文检索正文并提问。首次体验可按[提交导览](提交导览.md)完成启动和 A–H 场景验收。

## 1. 安装与启动

### 使用随附环境启动

交付项目附带 `.venv`。在项目根目录打开 PowerShell，优先使用随附的 Python 启动：

```powershell
.\.venv\Scripts\python.exe -B -m scripts.start
```

启动器复用已有环境和模型，检查并补齐缺失依赖后打开网页，默认地址为 **http://127.0.0.1:8011/**。保持终端打开，停止服务按 `Ctrl+C`。如端口被占用，在命令末尾加 `--port 8012`。

随附 `.venv` 可用时，无需重新创建环境。虚拟环境与操作系统及基础 Python 有关联；若迁移后提示找不到 Python、解释器无法启动，或使用其他操作系统，请按下节配置备用环境。Git 源码副本也可能没有随附环境。

### 环境配置（备用）

仅在随附 `.venv` 不可用、依赖缺失或从源码安装时使用以下步骤：

1. **安装 Python**：需要 64 位 CPython 3.11–3.13，推荐 3.12。Windows 可从 [Python 官网](https://www.python.org/downloads/)下载安装器，安装时勾选 **Add python.exe to PATH**；macOS 安装对应 Apple Silicon 的 Python；Linux 安装发行版提供的 Python 和 `venv` 组件，例如 Ubuntu/Debian 的 `python3-venv`（确保 Python 版本符合要求）。
2. **确认解释器**：重新打开终端，Windows 执行 `py -3.12 --version`，macOS/Linux 执行 `python3 --version`。应显示受支持的 Python 版本。电脑上同时安装多个 Python 时，可用下方的显式解释器命令。
3. **解压或克隆完整项目**：在含 `Start.ps1`、`scripts/` 和 `pilot_search/` 的项目根目录打开终端。不要只复制单个启动脚本。
4. **联网准备备用环境**：使用下方命令在 `.venv-rebuilt` 中创建环境，安装依赖、spaCy 英文模型及缺失的 BGE-small 权重。无需提前创建或激活虚拟环境，也无需删除随附 `.venv` 或手动安装系统 CUDA。默认本地编码模型使用 CPU，生成回答调用配置的在线 API。

Windows 指定 Python 3.12，且只准备备用环境、暂不启动网页：

```powershell
$env:PILOT3_ENV = Join-Path (Get-Location) ".venv-rebuilt"
py -3.12 -B -m scripts.start --setup-only
```

macOS/Linux 对应命令：

```bash
export PILOT3_ENV="$PWD/.venv-rebuilt"
python3 -B -m scripts.start --setup-only
```

看到 `Pilot 3 environment ready` 表示准备完成。在同一终端按下一节启动；以后使用备用环境时也需先设置上述 `PILOT3_ENV`。也可以省略 `--setup-only`，一次完成准备与启动。首次可能下载依赖和模型，后续复用已有文件。搜索和在线问答仍需要网络。

### 通用启动入口

在解压或克隆后的项目根目录（能看到 `Start.ps1` 的目录）打开终端：

| 系统 | 启动命令 |
| --- | --- |
| Windows x64 / PowerShell | `powershell -NoProfile -ExecutionPolicy Bypass -File .\Start.ps1` |
| macOS Apple Silicon | `bash ./Start.command` |
| Linux x64 / ARM64（glibc，已安装 Python venv） | `bash ./start.sh` |
| 已明确选好 Python 解释器 | `python -B -m scripts.start` |

启动器会创建/复用 `.venv`、检查依赖、安装缺失项和 spaCy 英文模型、下载缺失的 BGE-small。首次请等待准备结束；不是每次都重新下载。网页默认为 **http://127.0.0.1:8011/**，以启动终端实际输出为准。保持终端打开，停止按 `Ctrl+C`。

常用选项（加在上述命令末尾）：`--setup-only` 只准备环境；`--port 8012` 换端口；`--no-browser` 不自动打开浏览器。`--with-bart` 是可选解析实验，日常演示不需要。

### 配置生成问答和收藏记忆

在项目根目录新建 **`campus-api.local.json`**，内容如下，填入你自己的服务凭据和实际可用模型名。不要将密钥写入 example 文件、提交 Git 或打进共享包。

```json
{
  "api_key": "填写自己的 API Key",
  "base_url": "https://api.deepseek.com",
  "model": "deepseek-flash"
}
```

保存后重启服务。`PILOT_SEARCH_API_KEY` 环境变量优先于该文件；若文件正确却仍不生效，检查启动终端是否继承了旧覆盖。没有 API 时仍可规则搜索、记录已读和做覆盖推荐；生成问答退回原文摘录，Graphiti 收藏/长期兴趣不可用。**完整个性化演示需要可用 API，且没有通过 `PILOT_SEARCH_MEMORY=0` 禁用记忆。** API 调用可能产生服务费用。

### 模型与图谱数据

启动器准备 BGE-small。当前分支在 `data/semopenalex/` 提供图快照和主题路径向量，启动器在模型目录没有对应文件时会加载仓库内版本。有现成模型时，可设置 `PILOT_SEARCH_MODELS` 指向包含 `encoder/` 的目录。BGE-M3 和交叉编码器是可选通道，配置方法见[提交导览](提交导览.md#模型图谱与运行数据)。

## 2. 一次完整的使用流程

从[提交导览 H](提交导览.md#h-选下一篇读什么)开始，依次搜索、标记已读、选择一组四篇，再只针对入选论文提问。左侧每栏的论文序号以当前页面为准。

## 3. 其他使用场景

[提交导览 A–H](提交导览.md#2-按场景验收)维护完整输入、预期行为和跨机复测结果，包括查询改写、方法与日期约束、关联论文、收藏重排、跨轮正文问答和作者消歧。

## 4. 亮点与优势

| 亮点 | 解决什么问题 | 页面中的体现 |
| --- | --- | --- |
| 在线检索与可追溯图谱扩展 | 发现关键词结果以外、存在作者/主题/引用关系的论文 | 多跳论文卡片中的关系与来源 |
| 兴趣 PPR 个性化重排 | 相同问题面向不同阅读兴趣提供不同排序 | 收藏前后、兴趣开关和分数对照 |
| 面向阅读进度的覆盖推荐 | 避免反复推荐已读和内容重复的论文 | 标记已读后重新选四篇，查看覆盖变化 |
| 可交互社群图 | 帮助理解本轮论文的分组与邻近关系 | 节点颜色、连线类型、邻域视图 |
| 有范围约束的正文 RAG | 回答摘要无法支持的方法和实验细节 | arXiv HTML/PDF 段落检索、章节引用和工具记录 |
| 缓存、状态与跨平台启动 | 降低重复准备成本，保留阅读历史和兴趣 | 缺失依赖自动准备；已读与收藏可跨对话保留 |

系统不是“把问题直接交给大模型”：搜索与图谱提供候选，排名算法计算顺序，正文工具提供证据，模型负责解析、规划和组织回答。社群图使用引用、共被引、文献耦合、文本相似、共享作者、共享主题六类关系，在本轮结果中做 Louvain 划分。MetaPath2Vec 图向量可提供额外结构信号，但不是社群图的二维坐标，也不等于引用事实。

以上是已实现机制的优势，不是整体性能显著优于其他系统的实验结论。72%/28% 权重尚未在整合系统重新调参；历史小规模实验不能外推为全领域效果。

## 5. 常见问题与边界

- **提示未配置模型 API**：确认文件名是 `campus-api.local.json`，位于当前项目根目录，扩展名不是 `.json.txt`；保存后重启服务并发起新查询。不要贴出密钥排错。
- **`No module named scripts.start`**：在完整的本分支项目根目录使用 `Start.ps1`；本仓库已有 `scripts/__init__.py`，避免与外部同名包冲突。
- **作者候选为什么附一篇论文**：那是帮助辨认同名作者的代表作，确认的是作者身份，不是要求该论文置顶。机构消歧尚未实现，不能保证自动定位某大学的同名作者。页面作者可能只显示前四位，姓名未显示不等于未参与署名。
- **找不到某篇论文或不足 40 条**：Acemap 是主检索源，SemOpenAlex 用于关系扩展，arXiv 只在特定条件补查；不会自动搜索所有会议官网或 Google Scholar。返回范围有限，不代表不存在该论文，也不保证完整作者作品清单。
- **正文未获取或回答退回摘录**：有些论文没有可匹配的 arXiv 版本，HTML/PDF 可能不可访问或缺少文本层。公式、图表和扫描件仍需人工核对；模型验证通过不等于事实绝对正确。
- **改了选项却看不出区别**：先核对当前查询、是否完成星标保存、是否真的启用兴趣和是否有未读候选；数据源返回、个人历史及分数差都会影响效果。
- **运行数据在哪里**：默认 `~/.pilot-search/`，macOS 启动器默认 `~/Library/Application Support/Pilot3/`；可用 `PILOT_SEARCH_DATA` 覆盖。已读记录、语义索引、Graphiti 数据和正文缓存持久化，聊天及结果快照主要保存在服务进程内。

## 6. 开发验证与高级用法

在已准备的项目虚拟环境内运行（Windows 用 `.venv/Scripts/python.exe`，其他平台用 `.venv/bin/python`）：

```bash
python -B -m unittest discover -s tests -v
node --test tests/web_favorites.test.cjs
python -B -m scripts.check_fulltext
```

前两项是本地回归检查；第三项会实际访问 arXiv 和配置的模型 API，把正文问答记录保存在数据目录 `paper-text/validation-attention-*.json`。不要将线上调用结果当作固定离线测试。

传统 Windows 离线安装只适用于**备齐 `.models/wheels`、BART、BGE 及配套资源**的完整离线包，要求 Windows x64 / Python 3.13：先 `powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Research`，再 `.\.venv\Scripts\python.exe -B -m pilot_search serve --port 8011`。普通 Git 克隆请使用第 1 节的一键联网入口。

更多参数、算法实验与历史决策归档在下方折叠附录，不是日常启动步骤。历史机器路径只记录当时实验环境，不能照抄成你的运行路径。

<!-- CONSOLIDATED_REFERENCE_ARCHIVE -->

<details>
<summary>README.md (historical reference)</summary>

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

</details>

<details>
<summary>SEARCH_GUIDE.md (historical reference)</summary>

# 搜索与论文助手指引

## 现场展示脚本

先展示收藏前后，再演示正文追问和图谱多跳。建议用隐私窗口从空收藏开始，主结果先保留默认的 10 篇。准备服务见[解压后启动](#解压后启动)。以下名次是实测记录，现场候选会随数据源、检索计划和本地缓存变化。

### 1. 收藏前后对照

在左侧搜索 `diffusion models for image generation`。先关闭「使用我的兴趣」，找出主结果的 *Cascaded Diffusion Models for High Fidelity Image Generation* 和多跳栏的 *Exemplar VAEs for Exemplar based Generation and Data Augmentation*。

1. 只收藏 *Cascaded Diffusion*。等星标保存后，打开「使用我的兴趣」。保持当前搜索结果，直接看重排。
2. 实测被收藏的论文从主结果第 **2 → 1**，未收藏的 *Exemplar VAEs* 从多跳第 **5 → 4**。展开「检索词、约束与来源」确认收藏依据，在候选卡片上找「兴趣 PPR 提升」。
3. 取消收藏，再关闭、打开「使用我的兴趣」。实测两栏都恢复了初始顺序。

Graphiti 保存和读取收藏。后端用收藏论文作为兴趣 PPR 的重启种子，在本轮论文图上计算加分。未收藏论文也可能得到加分。原排名分差较大时，加分可能不足以换位。

#### 三条备用收藏演示

沿用上面的操作，每轮只收藏表中指定的一篇。下面三组用在线候选做对照，关闭了 LLM 规划和本地缓存召回以固定比较条件。第一组实测了 Graphiti 的写入、读取和取消；后两组在各自固定的候选池里切换收藏种子。

| 搜索框输入 | 收藏哪篇 | 实测变化 |
|---|---|---|
| `transformer for time series prediction` | *Adversarial Sparse Transformer for Time Series Forecasting* | **主结果第 10 → 第 1**。Graphiti 收藏写入、读取和重排均已验证。取消收藏后，主结果顺序恢复。 |
| `robot manipulation vision language action` | *A Survey on Vision-Language-Action Models for Embodied AI* | **主结果第 3 → 第 1**，原第 1 名 *RT-2* 退到第 2。此轮多跳栏为空，主列表仍能重排。 |
| `graph neural network recommendation` | *Hybrid-Order Gated Graph Neural Network for Session-Based Recommendation* | **主结果第 10 → 第 2**，原第 1 名 *DGRec* 保持第 1。 |

### 2. 多轮追问同一篇论文的正文

左侧搜索 `Attention Is All You Need`，确认同名论文的实际序号。下面按第 1 篇写。把两句分别输进右侧聊天框。

```text
读原论文，主结果第1篇训练时用了什么优化器？warmup 是多少步？
```

```text
继续查主结果第1篇的正文：学习率在 warmup 期间怎么变化，之后又怎么衰减？请给出依据。
```

第一轮看 **Adam、4000 步**，第二轮看**线性升高，之后按训练步数平方根的倒数衰减**。展开「正文检索过程」与引用，核对 **§5.3 Optimizer**。这些答案已由正文问答实测取得。 [arXiv 正文](https://arxiv.org/html/1706.03762)

### 3. 找到指定论文和同作者工作，再跨两栏提问

在同一对话的右侧逐句输入。

```text
给我Octo以及同作者的论文
```

```text
Octo和多跳搜索第一篇各解决了什么问题？
```

第一轮看左侧的 Octo 锚点和多跳卡片里的「共享作者」路径。第二轮看右侧是否分别解读 Octo 和当前多跳栏第 1 篇，并附上对应证据。此前实测多跳第 1 篇是 *DROID*，提问时以当前列表为准。

### 短演示备选

| 功能 | 输入和操作 | 看哪里 |
|---|---|---|
| 作者消歧与追加约束 | 先搜 `Hongjie Fang 2022年以后的论文`。选代表作为 *Learning Dexterous Manipulation with Quantized Hand State* 的身份。再在同一对话问 `vla领域，Hongjie Fang 2022年以后的论文`。 | 检索计划沿用确认的作者和日期，再加 VLA 主题。此前第二轮返回零条。 |
| CS-KG 方法发现 | 左侧搜 `How can neural networks model temporal sequences?`。 | 展开「CS-KG 方法与来源论文」，查看任务、方法和论文来源。 |
| 数量切换与阅读推荐 | 左侧搜 `transformer`，把主结果从 10 切到 40。标记一篇已读，点「选一组 4 篇」。 | 展示同一轮结果的数量切换、论文社群图与覆盖增益。还可问 `这些入选论文各自解决了什么问题？`，点「只问入选论文」。 |

## 原文段落问答

先搜索并确认目标论文，再在右侧问“读原论文，第一篇训练时使用什么优化器？”；也可选入论文后用“只问入选论文”。问答会尝试定位该论文的 arXiv 版本、读取 HTML 或 PDF 文本层，并检索相关正文段落。看回答下方“正文检索过程”和引用的“正文/章节”标记，可判断是否真正取得全文证据。没有核验到 arXiv 版本或正文不可读时会说明原因，不把摘要当作已读取全文。

首次读取需要网络和建索引，可能比摘要问答慢；缓存位于运行数据目录 `paper-text/`，后续同论文问答可以复用。引用偏移针对提取后的文本，PDF 以页码定位。公式和图表仍需结合论文原版核对。

## 解压后启动

从 Git 拉取整合版时，按 [README 的三平台启动步骤](README.md#一键安装并启动) 安装。下面第 1 至 2 步适用于带模型和轮子的 Windows 离线包。使用一键入口启动后，直接到第 3 步。

**1. 解压后，在能看到 `setup.ps1` 的目录打开 PowerShell。** 首次安装需要 Windows x64 和 64 位 Python 3.13。收到离线包后，复制下面的命令创建环境并验证本地模型和期末版依赖。此步无需联网。已装好期末版的 `.venv` 可以直接进入第 2 步。安装细节见 [README](README.md#提交包解压后运行)。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Research
```

**2. 启动服务。** 如果旧服务已占用 `8011`，在它的终端按 `Ctrl+C` 后再执行。

```powershell
& .\.venv\Scripts\python.exe -B -m pilot_search serve --port 8011
```

**3. [点这里打开论文助手](http://127.0.0.1:8011/)。** 左侧适合直接搜索，右侧可继续搜索、指定关系或询问当前论文。两处共用结果栏。多轮示例在同一浏览器对话中逐条输入。可以直接跳到[从这些用例开始](#从这些用例开始)。在线检索需要访问 Acemap、SemOpenAlex 或 arXiv。生成式问答请按 [README](README.md#期末版论文助手) 配置自己的 DeepSeek 密钥。

如果项目已配置官方 DeepSeek，但网页仍走模型故障回退，请检查启动终端是否继承了旧密钥。`PILOT_SEARCH_API_KEY` 的优先级高于项目的私有配置文件。要使用项目内的配置，在启动服务前先从当前 PowerShell 移除该覆盖。

```powershell
Remove-Item Env:PILOT_SEARCH_API_KEY -ErrorAction SilentlyContinue
& .\.venv\Scripts\python.exe -B -m pilot_search serve --port 8011
```

## 项目支持的功能

「深度思考」旁的数量菜单可显示主结果的前 10、20、30 或 40 篇，默认 10 篇。切换时复用当前检索结果；实际数量取决于候选和筛选条件。按序号追问时，请以当前列表为准。

这是一个面向深度学习论文的检索和阅读助手。主结果来自论文检索，图谱多跳栏展示可核验的论文关系，右侧问答对选定论文提供带来源的解读。

| 想做什么 | 支持的搜索或操作 |
|---|---|
| 按主题找论文 | 输入关键词或自然语言，例如 `Transformer for time series prediction`。给出主题和明确年份时可组合筛选，例如 `给我2026年的VLA领域论文`。主检索使用 Acemap。限定年份的 VLA 检索在 Acemap 缺少匹配时可补查 arXiv 预印本。 |
| 按作者、主题和日期筛选 | 支持指定或排除作者、按日期限制、按发表时间排序。作者名歧义时先展示候选及代表作，再用所选作者 ID 过滤。比如 `Hongjie Fang 2022年以后的论文`，或在同一对话继续加上 VLA 主题。 |
| 围绕一篇论文找关联工作 | 用标题、DOI 或当前论文序号指定锚点，再明确要共享作者、参考文献、引用这篇论文的作品，还是只在标题或摘要中提及它的作品。证据栏显示关系和来源。 |
| 从研究问题找方法 | 可以用问题描述任务，例如在左侧问 `How can neural networks model temporal sequences?`。匹配到 CS-KG 2.0 任务时，页面展示对应方法和来源论文，再搜索相关文献。任务术语以英文为主，能否锚定取决于图谱覆盖。 |
| 用原文核对条件或对读 | 搜索时可以明确要求候选必须报告某种实验。右侧可问 `第一篇讲了什么？`，也可以指定两篇论文比较。生成的关键陈述带可点击引用，正文或摘要不足时会指出缺口。 |
| 按兴趣查看排序 | 点论文旁的星标可收藏，再用「使用我的兴趣」比较同一批论文的排序。「记住」可以保存显式偏好。长期兴趣基于 Graphiti，文本向量和图谱排序也会参与候选排序，页面显示实际启用的信号。 |

## 从这些用例开始

以下示例于 2026 年 11 月 28 日用在线数据验证。页面顺序和结果数会随数据源与排序配置变化，验收时检查论文身份、约束和证据。

| 用例 | 操作 | 怎样确认成功 |
|---|---|---|
| 按作者和年份检索 | 任一入口输入 `Hongjie Fang 2022年以后的论文`。左侧出现作者候选后，选择代表作为 *Learning Dexterous Manipulation with Quantized Hand State* 的档案，点「确认作者并搜索」。 | 返回所选作者 ID `SEM3QkNCQ0Y3QTc` 的作品。实测主结果包含 *TransCG* 与 *AnyGrasp*，日期均从 `2022-01-01` 起。 |
| 在上一轮作者检索上加主题 | 完成上一例后，在同一对话中输入 `vla领域，Hongjie Fang 2022年以后的论文`。 | 沿用已确认的作者 ID，同时检查 VLA 主题及年份。本次实测三个条件的交集为空，页面报告零条。开启新对话后需要重新确认作者。 |
| 姓氏消歧 | 输入 `作者包含hinton ，2020年以后的论文`，也可写 `hinton 2020年以后的论文`。选择代表作为 *International AI Safety Report: First Key Update…* 的 Geoffrey E. Hinton 档案。 | 两种写法都先给候选身份。选择 `SEM4N0Y3R0FHREE` 后，实测有 *A Simple Framework for Contrastive Learning of Visual Representations* 等论文，日期从 `2020-01-01` 起。若同姓候选过多，可直接写全名。 |
| 锚点与共享作者 | 输入 `给我Octo以及同作者的论文`。 | 主结果是 *Octo: An Open-Source Generalist Robot Policy*。本次实测多跳栏有 8 篇共享作者论文。查看路径可核对锚点、关系类型和作者证据。 |
| 跨两个结果栏读论文 | 紧接上一例，在右侧问 `Octo和多跳搜索第一篇各解决了什么问题`。 | 在线模型复测引用了 Octo 与当时多跳栏第 1 篇 *DROID*，左侧保持原顺序。模型不可用时，同一范围只显示可核验摘录，个别论文可能缺少可引用材料。 |
| 锚点存在、关系为空 | 输入 `帮我找Octo和后续的vla论文`。这里「后续」按发表时间和可核验的入向引用查询。 | 主结果仍有 Octo。此次 SemOpenAlex 查询没有找到符合条件的引用作品，多跳栏为空。需要阅读只在标题或摘要提及锚点的论文时，可以单独明确请求「提及」。 |
| 纠正主题并限制自然年 | 先输入 `给我2026年的vla领域论文`，再追问 `是vision language action这个vla领域，2026`。 | 两轮都发起检索，日期范围为 `2026-01-01` 至 `2026-12-31`。本次 Acemap 没有匹配记录，主结果补查 arXiv，示例包括 *Inference-Time Attention Steering for Vision-Language-Action Driving Models*。 |

日期约定采用闭区间。「2022 年以后」从 `2022-01-01` 起，「2026 年」覆盖整个自然年。「参考文献」是锚点论文引用过的论文，「引用该论文」是反方向。「同作者」「标题或摘要提及」各有独立证据类型。仅主题接近或发表较晚的论文不会用来补齐引用列表。

问 `主结果第二篇用了什么方法` 时，如果摘要证据不足，助手会尝试读取该论文可访问的 arXiv HTML 正文，并优先使用方法段落。也可以明确说 `读原论文，解释第二篇的方法`。引用展开后会标出「正文」和章节。只有 PDF 或受限全文的论文可能仍只有摘要可用。

## 打包时带哪些文件

| 文件 | 打包方式 |
|---|---|
| 代码、文档、安装脚本、要求的结果及配套数据 | 随 ZIP 提交。 |
| `.venv` | 解压后用接收方的 Python 创建。 |
| `.models/wheels/` | 离线包同时带 `requirements-models.txt`、`requirements-research-offline.txt` 对应的全部 Windows CPython 3.13 轮子，以及 CPU PyTorch 和 spaCy 模型轮子。`setup.ps1 -Research` 会一并安装。 |
| `.models/bart/`、`.models/encoder/`、`.models/bge-m3/` | 本地 BART、BGE-small 和 BGE-M3 权重。 |
| `.models/graph/pilot-2080/` | 可选的 SemOpenAlex 子图和 MetaPath2Vec 向量。使用方式见 [README](README.md#期末版论文助手)。 |

在联网环境中也可按 [README 的模型准备步骤](README.md#模型与图谱数据) 备齐模型。DeepSeek 是在线接口，整包不包含它的模型权重。

## 检查日志和复现

在页面打开「检索词、约束与来源」查看本轮范围。日志默认在用户目录下的 `.pilot-search/query-log.jsonl`，设置 `PILOT_SEARCH_DATA` 后日志在该目录中。它记录输入、会话和输入快照 ID、识别出的作者或锚点、模型建议路由、实际路由、执行计划、候选来源和结果摘要。定位某一轮时可以按原始查询或 `run_id` 搜索。

```powershell
Get-Content -LiteralPath "$env:USERPROFILE\.pilot-search\query-log.jsonl" -Encoding utf8 -Tail 10 |
    ForEach-Object { $_ | ConvertFrom-Json } |
    Select-Object query, route, router_error, author_hint, anchor_request, plan, candidates
```

在仓库根目录执行以下命令即可复现固定数据用例。这里的作者、论文和异常响应使用测试数据，适合验证模型超时、错误路由、同名作者、空图谱、坏序号和过期候选。在线示例用于验证当前数据源实际覆盖的内容。

```powershell
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_research_workflow.py' -v
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_paper_relations.py' -v
& .\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_final_evidence.py' -v
node --test tests/web_favorites.test.cjs
```

</details>

<details>
<summary>DEVELOPMENT.md (historical reference)</summary>

# 开发约定

本文适用于 [PLAN.md](PLAN.md) 中的期末项目。开发和测试从 D 盘的 `pilot3_new` 开始，沿用 [AGENT.md](AGENT.md) 的测试与提交要求。计划里的接口是预定边界。实现后同步更新示例和字段说明。

## 变量和函数命名

- Python 的模块、函数和变量用英文 `snake_case`，数据类型用 `PascalCase`。名称应让读者看出对象和它在流程中的作用，例如 `original_query`、`refinement_terms`、`linked_anchor_papers`、`query_ppr_scores`、`interest_ppr_scores`、`evidence_by_id`。局部作用域短且含义清楚时，可用 `paper`、`edge` 等简短名称。
- 涉及多个数据源时，把来源或用途写进标识符，例如 `acemap_work_id`、`semopenalex_work_id`、`candidate_id`、`source_run_id`。日期字段标明界限或时点。阶段 2 的候选锚点和阶段 5 的最终候选分别叫 `anchor_candidates` 和 `candidate_pool`。
- 函数名用动作描述行为，例如 `find_online_anchors`、`fetch_reference_paths`、`validate_search_plan`、`rank_candidates`。对外字段沿用接口约定，界面上的中文名称由前端呈现。代码注释说明分支理由、数据约束或第三方行为。参数和返回值优先用类型标注说明。

## 模块边界

| 模块 | 负责 | 与其他模块交换 |
| --- | --- | --- |
| `web` 和会话存储 | 处理请求、呈现两栏、存储快照和回传证据 | 搜索或聊天输入、`SearchRun`、收藏事件 |
| `workflow` | 编排阶段、路由工具、控制回跳与预算、恢复用户消歧 | 各阶段的数据对象和执行状态 |
| `query`、`planning` | 提取草案、在线找锚点、对齐实体、校验计划 | `IntentDraft` → `AnchorCandidates` 与 `ExpansionEvidence` → `SearchPlan` |
| `retrieval` 和数据源客户端 | 请求 Acemap、读取索引、汇总候选并核验硬约束 | `SearchPlan` → `CandidatePool` |
| `graph` | 查询 SemOpenAlex 或缓存、验证边、构造工作图、查询图向量 | 论文和主题种子 → `GraphPath`、`WorkingGraph`、结构排名 |
| `ranking` | 文本打分、用共同工作图计算两路 PPR、融合排名 | `CandidatePool`、当前焦点、`WorkingGraph`、兴趣种子 → `RankedPool` |
| `evidence`、`answer` | 加载原文、核对细条件、生成并验证引用 | 带来源的片段、`ConditionAssessment`、`Answer` |
| `memory` | Graphiti 事件写入、用户隔离、历史查询 | 行为事件 → 生效的兴趣种子和出处 |

工作流调用各阶段，阶段服务也可由 CLI 或测试直接调用。阶段之间传递数据对象。第三方返回值由对应客户端转成内部字段，数据源和模型可用测试替身验证。复用已有 DOI 对齐、日期核验和图谱客户端。仅在实际有第二种实现或明确的隔离需求时提取公共接口，避免为单次调用增加转发层。

## 接口约定

- **标识和来源。** 区分 Acemap ID、SemOpenAlex Work URI、规范 DOI 及内部候选 ID。候选去重后保留各路来源。图关系保留端点、谓词、方向与采集来源。原文证据绑定论文 ID、证据 ID 和来源位置。搜索快照保存 `run_id`、父快照、展示顺序与引用。已发布快照按原 ID 可回查。
- **数据和状态。** 明确必填、可缺、单位和取值范围。用 `None` 表示未取得的字段，用空列表表示成功查询后无记录。数据源超时、身份歧义和证据不足有可区分的状态，由工作流显示或恢复。日期边界由后端按计划执行，无法核验的结果保留原因。
- **模型接口。** LLM 的提示词、输出 schema 和工具参数记录版本。后端校验检索计划、论文和作者 ID、可用关系、调用次数。文本模型可单独计算候选分数，图向量通过 `GraphEmbeddingIndex.neighbors` 或 `score` 读取。两路 PPR 共用 `WorkingGraph`，各自传入重启种子。凭据从运行环境读取。
- **多轮与写入。** 通过 `run_id` 解析“第二篇”等指代。新检索、扩展和重排发布新快照，纯问答直接读取已有快照。阶段 2–3 的锚点回跳和阶段 8 的证据补查分别计数。记忆写入用事件 ID 保证重试幂等，记录所属用户和生效时间。
- **变更。** 修改跨模块字段时同时核对生产端、消费端、快照序列化和测试样本。若会影响已有快照或索引，写清版本识别及读取方式，并用旧数据验证。

## 验证与提交

优先对新增或改变的接口行为更新测试。离线测试使用固定 Acemap、SemOpenAlex 和模型响应，核对约束执行、异常、补查上限、快照稳定性和证据出处。涉及 Graphiti 的持久化、真实在线服务或 GPU 的实验另做集成验证。模型对照固定数据版本、候选池和指标定义，保存配置与观测结果。

在仓库根目录运行 `python -B -m unittest discover -s tests -v`。验证通过后，按可追踪的功能改动提交代码、测试和必要的说明。实验室代码、模型和图数据的存放位置见 [期末项目计划](PLAN.md#实验室目录与-gpu-实验)。

</details>

<details>
<summary>PLAN.md (historical reference)</summary>

# Pilot 3 重建计划

## 项目目标

在 `pilot3_new` 独立实现「基于知识图谱的 Acemap 搜索增强」。以本目录的[作业要求](pilot_project.md)为依据，从头编写代码和测试。研究范围为**深度学习模型与架构**，验收案例可以涉及时序预测、VLA、世界模型和其他架构。

第一版完成 **Acemap 首轮检索 + SemOpenAlex 同作者多跳增强**，同时提供 Python 命令行入口和本地 HTML 演示。默认展示 **Acemap 前 10 条**，从中选择**最多 4 篇**能按 DOI 确定链接的锚点，展示**最多 8 条**多跳结果。

数据按需从 Acemap 和 SemOpenAlex 查询。将复现和回归测试所需的少量论文记录、图查询结果和关系证据保存为样本，记录来源、查询和采集时间。第一版的模型下载、训练和 GPU 需求均为零。

## 第一版数据流

阶段编号沿用完整设计。阶段 2 随预检索扩展功能加入。

| 阶段 | 输入 → 输出 | 第一版处理 |
| --- | --- | --- |
| **1. 接受查询** | 原始文本 → 查询字符串 | 去掉首尾空白，校验非空。其余输入文本原样传给 Acemap。 |
| **3. Acemap 首轮检索** | 查询字符串 → 有序论文列表 | 请求 Acemap 论文搜索，取前 10 条并保留上游顺序。整理标题、链接、DOI、日期和作者等字段。 |
| **4. 图谱链接与多跳搜索** | 有序论文列表 → 带路径证据的候选列表 | 按首轮顺序规范化 DOI 并链接到 SemOpenAlex，选最多 4 篇锚点。执行固定的「锚点论文 → 共享作者 → 候选论文」查询，要求候选与锚点共享至少一个图谱主题，限制每个锚点的查询规模。证据记录锚点、作者和共享主题的标识。 |
| **5. 整理与返回** | 查询字符串、首轮列表、图谱候选 → 两组结果和增强状态 | 保留 Acemap 原始排序，从多跳列表移除首轮已出现的论文及可确定的重复版本，合并同一候选的多条证据。按查询与候选标题的匹配程度排序，最多展示 8 条。 |

用 Python 的结构化记录约定模块输入和输出。命令行和网页调用同一个 Python 搜索入口，共用检索、去重和排序。JSON 用于命令行输出、HTTP 响应和可复现测试样本。

## 搜索入口和结果展示

- **命令行**接受一条搜索词，输出含 `acemap_results`、`multi_hop_results` 和增强状态的 JSON。
- **本地 HTML 演示页**提供自然语言输入框，通过 `POST /api/search` 提交查询。上半块显示「Acemap 搜索结果」，下半块显示「多跳搜索结果」。每条多跳结果显示它与哪篇首轮论文共享哪位作者，并提供可核验的图谱链接。
- 图谱成功响应但缺少合适候选时，下半块显示「未找到符合条件的相关论文」。图谱服务不可用时保留 Acemap 结果，下半块说明「多跳搜索暂不可用」。

## 实施与验收

1. **建立固定样本和测试。** 对于 `transformer for time series prediction`，用 Informer 验证首轮检索，用 *Expanding the prediction capacity in long sequence time-series forecasting* 验证多跳增强。固定样本应能复查两篇论文共享的作者和主题，且后者没有出现在对应的首轮结果中。再准备常见查询和查询改写。
2. **实现并验证检索管线。** 测试首轮顺序、10/4/8 的默认上限、缺少或无法链接的 DOI、无合适候选、明显偏题的邻居、重复版本、同一候选的多条证据，以及服务失败时的行为。
3. **接入 CLI 与网页并验证。** 两个入口以相同输入和固定样本返回同一批论文。使用实时接口复核常见领域查询、两组结果和路径证据，记录实测结果。只有明确要求 `survey` 或 `review` 的查询才验收综述召回，作为后续迭代的测试场景。
4. **保留对照和复现材料。** 原始 Acemap 用于判断多跳新增了什么。第一版完整管线作为后续基线。召回消融比较新增相关候选，重排序消融固定候选集再比较前排质量。
5. **按课程要求交付。** 准备可复现代码、配套样本或增强结果，以及一页 PDF，简述数据来源、方法和评估。改动编写后用户认为有效可行时更新 PDF。遵循 [AGENT.md](AGENT.md)，每次改动编写或更新对应测试，运行全部测试和相关验证，完成改动后创建对应 Git 提交。

## 后续迭代

- **阶段 1 提取语义槽。** 输出主题、日期、作者包含或排除、排序意图等结构化字段，按需要提供 JSON 表示。日期、排序和作者排除可以先用规则加实体链接。NER、SRL 和意图分类按需求选用。已确认的项目约定为 **`after 2024` 从 2024-01-01 起，包含当天**,**`before 2024` 到 2024-12-31 截止，包含当天**。实现时同步写入使用说明、报告和边界测试。
- **阶段 2 生成检索计划。** 约束型查询输出检索词和硬约束，再构建模板化查询或搜索请求，由支持约束的数据源或本地过滤执行。探索型查询可以用预训练文本编码器在 CS-KG 2.0 中锚定 Task 或 Method，再沿有证据的预定义关系扩展，输出可检索的概念和路径。
- **阶段 4 扩展图路径。** 可加入 SemOpenAlex 的共享机构或合作者路径，以及 CS-KG 2.0 中有证据的任务或方法关系。需要时可用图嵌入对阶段 4 的邻居排序。
- **阶段 5 比较重排序信号。** 可测试 PPR、图嵌入相似度和文本嵌入相似度，图和文本向量各自在自身空间计算。多路排名可用 RRF 融合，分数经校准后可比较加权融合。日期和作者排除作为硬约束执行。图嵌入的使用范围为阶段 4 的邻居排序和阶段 5 的重排序。

## 第二版计划

### 范围与验收顺序

继续面向深度学习模型与架构领域，分两次验收。先完成**英文约束检索**，再完成英文**方法发现**。两项功能都从阶段 1 的查询解析走到阶段 2 的检索规划，再接入首轮检索、图谱增强和结果展示。CLI 和网页共用解析、规划和检索逻辑。

### 阶段 1 解析查询

输入原始查询，输出结构化的 `QueryIntent`。记录原始文本、意图类型、主题或任务描述、日期起止、包含和排除的作者原文、排序方式。方法发现可以额外保留用户给出的方法范围，例如 `neural networks`。意图分为 `paper_search`（论文搜索）、`author_works`（作者作品）和 `method_discovery`（为任务找方法）。带作者约束的主题查询属于论文搜索。

先实现规则基线，识别 `after`、`before`、`latest`、作者包含和作者排除等显式表达。阶段 1 保留人名原文供后续链接。项目约定为 **`after 2024` 从 2024-01-01 起，包含当天**，**`before 2024` 到 2024-12-31 截止，包含当天**。`latest` 表示按发表日期降序，有明确日期条件时同时过滤。

### 阶段 2 生成检索计划

输入 `QueryIntent`，输出 `SearchPlan`，记录检索词、数据源、日期和作者约束、排序方式及可用的图谱证据。约束检索将领域别名展开为检索词，将作者原文链接至 Acemap 作者 ID，并将过滤条件转成数据源支持的查询参数或结果侧检查。

若多个作者 ID 都可能对应输入，且现有证据不足以消歧，返回待选择状态。为每个候选展示**姓名和一篇关联作品**，用户选定后再执行检索。若候选缺少可展示的作品，明示这一点。CLI 和网页使用同一套候选与确认逻辑。

方法发现先核对 CS-KG 2.0 中的任务、方法和来源论文确实构成可追溯路径。用预训练文本编码器把任务描述软匹配到 Task 节点，沿有证据的预定义关系找到 Method 节点及来源论文。检索计划携带扩展词和路径证据，再由 Acemap 执行论文检索。关键词锚定作为同一批任务上的对照。

### 阶段 3 至 5 执行检索与展示

Acemap 主结果先应用约束，再从通过过滤的论文中选择 SemOpenAlex 锚点。多跳仍沿同作者、同主题关系扩展。日期条件在两个结果块上均以实际发表日期复核。若 Acemap 采用服务端年份过滤，同时提交起止年份，再检查实际日期。主结果执行作者排除时检查所有署名，包含合著者。

| 用户要求 | Acemap 主结果 | 多跳结果 |
| --- | --- | --- |
| 日期区间 | 执行 | 执行 |
| 包含指定作者 | 只保留该作者署名的论文 | 不应用作者包含条件 |
| 排除指定作者 | 排除该作者署名的论文 | 不应用作者排除条件 |
| `latest` | 按发表日期降序 | 按发表日期降序 |

**项目展示约定**为「作者条件仅用于 Acemap 主结果，多跳论文可能不包含指定作者，也可能包含被排除的作者」。存在作者条件时在网页注明，并在 CLI 结果中提供同一说明。普通关键词查询沿用第一版排序。某篇论文无法核验适用于所在结果块的硬约束时，从该结果块省略并说明原因。例如日期字段缺失，或需要排除作者时完整署名无法核验。

### 分阶段比较模型

网页搜索框下增加一个可展开的临时「解析实验」区域。槽位抽取和意图分类可以独立切换，默认组合为**规则＋spaCy／规则**。

| 设置 | 默认 | 实验选项 |
| --- | --- | --- |
| 槽位抽取 | 规则＋spaCy `en_core_web_sm` 辅助识别人名和日期片段 | 只用规则 |
| 意图分类 | 规则 | `facebook/bart-large-mnli` 零样本分类 |

每次搜索显示实际使用的组合、解析出的意图和槽位、解析耗时。模型未就绪时说明原因。先固定规则分类，比较加入 spaCy 前后的槽位抽取。再固定规则抽取，比较规则和 BART 的意图分类。最后测两者组合。用同一批留出改写比较意图判定、槽位匹配、硬约束执行和延迟，记录模型修正的错误和新错误，据此决定是否接入默认流程。网页选项用于逐条复查。

### 验收用例

1. **日期和排序。** `VLA models after 2024` 在两块结果中保留 2024-01-01 当天及之后的相关论文。另测 `before 2024` 的 2024-12-31 边界、边界外结果及论文日期缺失。`latest` 在两块结果中各自按发表日期降序。
2. **作者消歧和约束。** `latest works of andreu karparthy` 能进入同名消歧，展示每个候选的姓名和一篇关联作品，选择后按对应 ID 查询。`world model not from Lecun` 排除 Acemap 主结果中含该合著者的论文。另测作者包含、署名未核实和多跳候选缺少包含作者或出现排除作者的情况，并检查界面说明。
3. **模型实验。** 对比纯规则、仅启用 spaCy（默认）、仅启用 BART、两者同时启用。测试实际模型状态、解析结果和耗时的展示，并用固定查询样本记录阶段性对照结果。
4. **方法发现。** 以时序建模和另一个经核实有图谱路径的深度学习任务验收。每个任务至少使用原问法和一条未用于调规则的改写，分别检查任务节点锚定、方法关系、来源论文和扩展检索结果。用相同输入比较关键词锚定和文本向量锚定。
5. **回归与报告。** 保留第一版关键词搜索、同作者多跳和路径证据的固定样本。每项改动更新对应测试，测试和验证通过后提交。用户确认功能改动有效可行后再更新报告。

## 期末项目计划 · 个性化对话式论文检索

从 D 盘的 `pilot3_new` 继续开发。左侧是自然语言搜索和共用结果栏，右侧是论文助手。正式接入校内 DeepSeek V4 Flash（`deepseek-chat`）、Acemap、SemOpenAlex、分路文本召回和重排序、查询 PPR、兴趣 PPR、Graphiti 时序记忆及带引用的回答。MetaPath2Vec 在这条管线上独立训练和接入。线上入口接受一般学术查询，图谱采集和有标注评估聚焦深度学习，展示覆盖时序、视觉与 VLA。以 11 月 29 日完成端到端功能为目标，11 月 30 日做验收、回放和展示材料，12 月 1 日课堂展示。

### 双入口与八阶段数据流图

```mermaid
flowchart TB
    LEFT["左侧自然语言搜索"]
    CHAT["右侧论文助手对话"]
    ROUTE{"LangGraph 路由与会话状态"}
    LEFT --> S1
    CHAT --> ROUTE
    BEFORE["当前或被引用的结果快照"] --> ROUTE
    ROUTE -->|"新搜索 search_papers"| S1
    ROUTE -->|"扩展 expand_papers"| EXPAND["按快照论文 ID 和允许的关系扩展"]
    ROUTE -->|"重新聚焦 rerank_results"| S6
    ROUTE -->|"仅问已有论文 get_paper_evidence"| S8

    S1["1 LLM 提取意图草案"] --> S2["2 优先在线查 Acemap 并链接锚点"]
    S2 --> S3["3 图谱扩展并取得路径证据"]
    S3 --> REVIEW{"LLM 判断锚点和证据是否足够"}
    REVIEW -->|"有明确缺口且仍有预算"| REQUERY["补充检索词和目标，最多一次"]
    REQUERY --> S2
    REVIEW -->|"可定稿或预算用完"| S4["4 LLM 定稿与后端校验"]
    S4 --> S5["5 按约束召回并汇集候选"]
    EXPAND --> S5
    S5 --> S6["6 文本精排、查询 PPR 与兴趣 PPR"]
    S6 --> S7["7 核对细条件并保存原文依据"]
    S7 --> PUBLISH["发布新结果快照"]
    PUBLISH --> RESULTS["左侧共用主结果与多跳结果栏"]
    PUBLISH -->|"需要生成回答"| S8["8 取证据、生成回答与核验引用"]
    S8 -->|"明确缺口时补检索一次"| FETCH["补查已选论文或所缺主题"]
    FETCH --> S8
    S8 --> ANSWER["右侧回答绑定具体快照和证据 ID"]
    ANSWER -.-> NEXT["可选论文发起新一轮多跳扩展"]

    RESULTS -->|"收藏或取消收藏"| EVENTS["带时间、来源与幂等键的事件"]
    ROUTE -->|"明确偏好或确认推断偏好"| EVENTS
    PUBLISH -->|"记录搜索行为"| EVENTS
    EVENTS --> MEMORY["Graphiti 时序记忆"]
    MEMORY -->|"有效收藏与相关偏好"| S6
    INDEX["共享领域图快照与本地文本索引"] --> S2
    INDEX --> S3
    INDEX --> S5
    EMBED["训练后导入的图向量及 ID 映射"] -.-> S3
    EMBED -.-> S6
```

### 八阶段的输入、处理和输出

| 阶段 | 输入 | 处理 | 输出 |
| --- | --- | --- | --- |
| **1 · 提取意图草案** | 本轮文本、语言、已引用快照、必要的前文 | LLM 提取目标、主题、任务、用户指定的方法、日期、人名、排序和需查原文的细条件。记录字段的原话依据、继承来源、待澄清项。无明确子任务时允许保留多种假设。 | `IntentDraft` |
| **2 · 在线找锚点与概念链接** | 原始问题、任务片段、主题、用户给定的方法及可选的补查目标 | LLM 生成保留原意的检索词，可用自己的知识补充同义词、标准名称或缩写全称。优先在线查询 Acemap，从相关论文中按 DOI 或其他可核验标识选择能链接到 SemOpenAlex 的种子。需要识别任务术语时，并行匹配本地 CS-KG 任务描述。本地论文索引补充种子或在接口异常时提供回退。 | `AnchorCandidates`，含论文或概念 ID、检索词、来源、选择依据、链接状态及可用分数 |
| **3 · 收集图谱扩展证据** | 可唯一链接的论文、主题和任务种子 | 查询同主题、同作者（默认附共享主题约束）、参考文献等关系。CS-KG 补带来源的任务—方法关系。用有界路径查询和查询 PPR 选择证据。图向量可提议结构近邻，再核验边或文本。LLM 根据这一轮证据决定进入阶段 4，或带明确缺口回到阶段 2 补查。 | `ExpansionEvidence`，含候选、锚点、谓词、方向、证据 ID 和获取状态，并给工作流提供补查目标或定稿依据 |
| **4 · 定稿并校验计划** | 草案、概念候选和图路径 | LLM 决定实际搜索词和已注册的扩展关系，保留原始或忠实改写的查询通道。后端校验结构及语义，解析日期、链接作者 ID、限定工具和预算。歧义作者展示姓名和代表作，用户选择后恢复本轮。 | `SearchPlan`，含原词、扩展词及来源、硬约束、细条件、排序焦点、候选范围及执行预算 |
| **5 · 带约束召回候选** | 经校验的计划及本轮锚点 | 执行 Acemap 文本召回、本地文本向量召回和 SemOpenAlex 受控图召回。对阶段 3 已取到的证据按需复用。用 DOI 和可靠源 ID 对齐、去重及合并来源，逐条核验日期和作者。 | `CandidatePool`，保留候选唯一 ID、元数据、摘要可用性、路径和各路原始排名 |
| **6 · 排序** | 候选池、最新查询焦点、共享工作图、有效兴趣 | BGE-small 等编码器可建立查询与标题／摘要的相似度基线。用交叉编码器精排前排候选。查询 PPR 和兴趣 PPR 改用各自的重启种子，在同一张工作图上运行。排名经 RRF 等方法融合，兴趣只对当前问题相关候选提供有上限的增益。 | `RankedPool`，含查询相关排名、图排名、个性化分项、最终顺序和可核验的排名理由 |
| **7 · 核对细条件** | 排名前列的候选及原始细条件 | 问题要求「必须有缺失值鲁棒性实验」之类细条件时，取摘要或可访问的正文片段，让 DeepSeek 返回 `满足`、`不满足` 或 `证据不足`，并引用原文。明确要求满足的条件只把已核实论文放入符合区。 | `ConditionAssessment`，含每项条件的判定、证据编号和无法核验原因 |
| **8 · 取证据、补检索并回答** | 搜索快照、选中的论文 ID、问题和判定记录 | 对论文内摘要／正文检索，打包论文 ID、定位信息和原文片段。证据缺口明确时最多补检索一次，再生成回答和检查引用。如果补查会改变左侧论文列表，以一次可见的新搜索发布新快照。 | `Answer` 与引用映射。只回答当前论文时保留左侧快照 |

阶段 2 的 Acemap 查询用于找锚点，阶段 5 按最终计划和已验证约束召回论文。可复用查询词和约束一致的在线响应，并对结果逐条核验硬约束。检索词分别标记原始表达、LLM 改写、CS-KG 术语或有出处的图谱扩展。LLM 补充的术语作为检索假设，取得实际路径后才可作为图谱证据。保留用户明确指定的方法和原始检索通道。

首次完成阶段 3 后，只有在缺少可靠锚点、术语有歧义或缺少与当前目标直接相关的路径，并且能提出新的补查词时，才允许回跳阶段 2。工作流累计已查检索词和锚点，去重后合并两轮证据，阶段 2–3 最多补查一轮。预算耗尽后用已有证据定稿，必要时发起澄清。这一轮用于完善检索计划。阶段 8 的补查独立计数，用于填补回答的原文证据缺口。

Acemap 在线关键词 API 和 SemOpenAlex SPARQL 查询真实记录与边，本地文本向量索引为论文召回和概念匹配提供独立通道。索引至少记录来源、文档文本、规范 ID、编码模型和索引版本。阶段 3 和 5 使用同一组可复用的图模板，分别为规划和结果提供证据。

规划提示词、输出 schema、工具定义与引用协议独立版本化。草案允许未知，定稿中的明确日期、作者和已指定方法保留出处。测试覆盖将 `web` 错填成论文方法、把日期写回主题词和扩词改掉原任务。日期与作者由程序执行，沿用先导作业中的含边界约定。期末主结果和回答引用严格执行明确约束。图扩展结果应用同一约束。若另展示超出约束的延伸阅读，标明范围且不可作为约束内比较或回答的证据。标题和摘要都不足以核实的细条件保持 `证据不足`。

Acemap 或 SemOpenAlex 暂时不可用时，分别保留仍可用的在线源、缓存快照及本地向量检索，展示降级原因与数据日期。CS-KG 用于补充带出处的任务—方法关系，也可在相应在线路径不足时提供现有覆盖下的证据。历史证据按可追溯的来源和采集日期呈现。

### 双入口、工具权限和快照

- **左侧直接搜索。** 自然语言输入后完整执行阶段 1–7，发布主结果和多跳结果。记录搜索事件。纯搜索提交不默认生成聊天回答。
- **右侧新搜索。** `search_papers` 进入同一管线，成功后发布新快照，并按用户的问法进入阶段 8。
- **右侧图谱扩展。** `expand_papers(run_id, paper_ids, relations)` 只接受该用户可见的锚点 ID 和白名单谓词，继承适用约束。将更新的多跳结果发布成新快照，保存锚点、方向和路径。未受该操作影响的原结果及顺序按快照继承。
- **右侧重新聚焦。** `rerank_results(run_id, focus, constraints)` 固定该轮候选，应用新增约束，重算适用的文本与查询图分数，然后发布新快照。需要超出原候选补足时，显式调用搜索或扩展工具。LLM 选择动作、关系和关注点，服务配置选择编码器、精排模型、融合参数和执行预算。
- **右侧纯问答。** `get_paper_evidence(run_id, paper_ids, question)` 在原快照所指论文中找证据，保留左侧的结果和顺序。“第二篇”先解析成当时显示的论文 ID。比较中的每条引用标明论文和来源片段。
- **保留先导作业的多跳搜索。** 将同作者且同主题的路径保留为阶段 3 和 5 的默认策略之一，并用于左侧多跳栏和历史基线回放。阶段 8 完成后，用户可选中论文继续调用同一 `expand_papers`，新增路径按新快照发布。纯问答完成时结束本轮。
- **结果引用。** 每轮 `SearchRun` 保存 `run_id`、`parent_run_id`、执行计划、候选池身份、两栏显示顺序、候选来源、证据 ID 与模型／图版本。聊天消息保存所引用的 `run_id` 和证据 ID。搜索、图扩展和重排发布新快照，旧链接仍指向旧快照。同时发生的旧请求不能覆盖用户后来打开的结果。
- **澄清与回跳。** 「只看 2024 年以后，比较前两篇」在当前快照先过滤，再按本轮焦点排序并取前两篇。「比较刚才排在前两位的那两篇」先锁定当时的两个 ID，再检查新增过滤。合格论文不足时展示实际数量并提供重新召回选项。LangGraph 保存线程、结构化状态、用户等待与工具回传，工具执行器限制每轮调用和阶段 8 的补检索次数。

### 共享工作图、覆盖和两套 PPR

1. **领域图目录。** 以几十个深度学习方向组织，每方向目标为几十个能核验的 Topic URI。目录同时保留实际 OpenAlex 分类路径、别名、采集时间、版本与重叠方向。展示计划量和实际覆盖量，按唯一 URI 计数。每方向记录 Topic 数、论文数、可链接率、摘要覆盖率及关系类型。标签含义和可用 Topic 由上游数据验证。
2. **本地缓存与在线补齐。** 对目录中 Topic 分批抽取实际论文与邻接边，保存版本化的共享领域子图和文本索引。线上按查询种子、必要的兴趣种子以及允许的边补入受控邻域，再合成该轮的 `WorkingGraph`。查询阶段避免按每个领域扫描上游全量。比较算法时冻结图或保存工作图快照，记录边方向、来源、时间、权重和过滤规则。原始边表单独保留，派生图可重建。
3. **同图计算，重启分布不同。** 查询 PPR 使用当前查询链接的主题／论文作种子，兴趣 PPR 使用与当前任务相关的有效收藏和偏好主题。对同一轮，用同一张图、同一邻接归一化、边权和重启率分别求分。无有效命中种子时跳过该通道。开关个性化时固定候选池与工作图。可展示的路径和收藏理由单独查原始记录核验。
4. **噪声控制。** 保留真实类型与方向，同名作者消歧，DOI 和可验证的等价标识去重。压低泛主题和高出度节点对扩展的支配，限制单种子邻居数，对主题相差大的图候选做文本复核。把 CS-KG 的 `usesMethod` 按实际谓词和来源展示。推断、模型分数、数据缺失和真实图边分别保留。

### Graphiti 事件与个性化

Graphiti 是长期记忆的实现底座。以独立验证过的 Relate 存储、校内 `deepseek-chat` 和 BGE-small 嵌入适配器为集成起点。应用根据用户身份设置作用域，每个事件保存稳定 ID、用户、时间、会话、论文或主题来源。聊天会话和搜索快照由应用状态管理。

- 收藏和取消分别产生 `favorite_added`、`favorite_removed`。取消使当前收藏边失效，取消前的状态仍可历史查询。取消收藏不添加负面偏好。处理重复提交、应用重开、重新收藏与用户隔离，最后核验兴趣 PPR 种子是否随之更新。
- 明确偏好按主题范围和槽位写入，单值更正保留「替换旧值」语义，使用相同用户、槽位与关系类型。先验证已通过的「轻量模型 → 预测精度」历史更正，再覆盖不同主题的独立偏好与失效边过滤。
- 多轮对话可总结候选偏好，保留原始用户消息 ID 和理由，用户确认后进入长期偏好。搜索和点击事件可作为带衰减的行为信号，分别记录和评估。当前查询的约束、文献内容和图谱事实按各自的证据处理。
- UI 提供「使用我的兴趣」开关、收藏状态、显式偏好保存和更正，以及可核验的个性化理由。固定候选池检查启用、关闭、取消和更正前后的排序。

### MetaPath2Vec 训练和接入

先贯通阶段 3 的路径查询／PPR、阶段 5 的在线和本地文本召回、阶段 6 的文本精排／双 PPR。图向量接口从开始就存在，加载不到可靠向量时按现有信号继续。完整实现包含实际训练、导出、桌面导入和结构通道对照。

1. **训练快照。** 按领域目录覆盖更大范围的真实 Work，分批抽取 Work–Topic、Work–Author，按需补充引用。训练图保存紧凑节点 ID、源 ID 映射、边端点、类型和方向，另存少量需要的属性，例如 DOI、年份或主题名。文本召回语料可单独保存标题和摘要，MetaPath2Vec 训练只读结构数据。先用几千到几万真实 Work 测采样、吞吐和空间，再按目标领域覆盖扩容。按类型统计节点数、边数、采样偏差、原始和处理中间文件的实际用量及预计峰值。
2. **实验室训练。** 在已授权且空闲的实验室 GPU 上试跑 `Work → Topic → Work`，用 PyG MetaPath2Vec 做元路径随机游走与负采样。另训 `Work → Author → Work` 可测作者结构贡献。先用一张空闲卡量 CPU 采样、单轮训练、I/O 和峰值资源，留日志、配置、随机种子和可恢复检查点。安排资源时尊重现有训练作业。SSH 接入和可用时段在实际训练前确认。
3. **桌面导入。** 导出节点类型、节点 ID、向量、方式、维度、元路径、校验和及训练快照 ID。启动时核验映射和签名。同一训练空间内比较相似度，用 `GraphEmbeddingIndex.neighbors(seed_ids, limit)` 提议结构候选，在阶段 3 或 5 查实际图边和内容。用 `score(seed_ids, candidate_ids)` 在阶段 6 提供独立结构排序。未覆盖的新论文继续正常参加文本和实时图排序，单独计覆盖率。

### 实验室目录与 GPU 实验

| 路径 | 内容 |
| --- | --- |
| `/home/yuxuan/数据挖掘/MetaPath2Vec/` | 图数据抽取与训练代码、配置、训练检查点、模型、导出向量和实验日志 |
| `/home/yuxuan/数据挖掘/召回-重排/` | 文本与结构召回、候选重排的评估代码、配置、语料与索引版本记录、模型及实验结果 |
| `/data/yuxuan/MetaPath2Vec/` | 大体量训练图的原始分片、处理后的节点与边表、ID 映射及数据清单 |

MetaPath2Vec 训练和召回／重排的批量实验使用实验室 GPU，数据整理、采样和评估按需使用 CPU。两套实验使用自己的目录、环境和模型缓存。在线搜索应用在 D 盘开发，导入向量和 ID 映射即可接入结构通道。先查目标路径权限、可用配额和 GPU 占用，再用小批次测量资源。十几到二十多 GB 作为待核验的空间量级，按真实边数、存储格式和提取临时空间决定扩容规模。

### 模块与接口

代码命名、模块依赖、数据契约和测试约定见 [开发文档](DEVELOPMENT.md)。

| 模块 | 接口边界 |
| --- | --- |
| `web`、会话与快照 | 接收搜索、聊天、收藏事件。通过 `SearchRun`、会话 ID 和证据 ID 渲染结果。线程引用和运行版本由后端分配 |
| `workflow` | LangGraph 调用阶段服务，维护工具权限、澄清、中断恢复、回跳和发布。阶段服务也可从测试或 CLI 独立调用 |
| `query` | `parse(text, context) -> IntentDraft`。管理版本化提示词、输出校验和先导规则基线 |
| `planning` | `link(draft, refinement=None) -> AnchorCandidates` 优先查 Acemap。`compile(draft, anchors, expansion) -> SearchPlan` 接收合并后的证据。工作流控制回跳。作者消歧和日期规则由确定性校验器执行 |
| `retrieval` | 通过数据源客户端执行计划，返回 `CandidatePool`。统一保留来源、检索表达、原始排名与源 ID |
| `graph` | 读取缓存或在线图，输出类型化的 `GraphPath` 和 `WorkingGraph`。提供图向量只读接口，管理工作图版本与来源 |
| `ranking` | `rank(pool, focus, graph, interests) -> RankedPool`。接入文本编码器、交叉编码器、查询 PPR、兴趣 PPR、图嵌入与融合 |
| `evidence` | 依据稳定论文 ID 拉取摘要／可访问全文，检索带原文定位的片段。提供 `check_conditions`、`get_paper_evidence` 和引用校验 |
| `answer` | `generate(question, evidence) -> Answer`。按证据 ID 绑定生成内容，报告证据缺失，向工作流返回可执行的补检索请求 |
| `memory` | `write_event(event)`、`read_interests(user_id, topic, as_of)`，包装 Graphiti 和用户隔离。论文检索接收兴趣种子和依据 |

外部调用集中在对应客户端，配置统一记录模型、图谱来源、超时和候选预算。阶段接口以稳定的数据对象传值，无需从网页解析内部字段。快照、事件和证据可单独序列化。先导版原有 CLI 行为保留作基线。

### 评测、实现顺序与交付

- **检索模型对照。** 在同一语料、分段和标签上比较现有英文 `BAAI/bge-small-en-v1.5` 基线、`BAAI/bge-m3` dense 和 `Qwen/Qwen3-Embedding-0.6B`。固定候选池比较无精排、`BAAI/bge-reranker-base` 和 `Qwen/Qwen3-Reranker-0.6B`。如测多语种 BGE 精排，将 `BAAI/bge-reranker-v2-m3` 单独列为对照。记录模型版本、任务指令、有效截断长度、候选数、延迟和覆盖。基于实际指标选默认模型。
- **检索与图消融。** 分别比较原 Acemap、LLM 改写、本地向量召回、真实图扩展与结构向量召回。召回用有标注候选池上的 Recall@K、首次发现的相关论文数及任务 Hit@K。重排固定候选池，比文本、查询 PPR、兴趣 PPR、MetaPath2Vec 及融合的 nDCG@10 和困难负样本。分开报告中英／跨语言查询和图向量覆盖子集。
- **端到端验收。** 覆盖月份、含边界年份、作者消歧、指定／排除作者、指定 Transformer、每像素分类、缺失值鲁棒性实验、同作者旧回归、在线引用、多路去重和接口失败。另验收 Acemap 优先找种子、LLM 扩词的来源标记、阶段 2–3 回跳上限、右侧搜索同步更新左栏、图扩展切换谓词、重新排序不扩大候选、快照中的“前两篇”、纯问答不动左栏、陈述与证据一致、阶段 8 的独立补查上限及收藏历史。
- **实现依赖。** 先定模块接口与快照对象，并行准备领域图和索引、Graphiti 集成、模型适配。连通八阶段和双入口后运行固定样本与实时验收。实验室异步训练，产物通过已定义的邻居和评分接口导入。最后冻结消融结果、可复现配置和展示回放。
- **交付。** 展示一条完整的「搜索 → 追问 → 有证据回答 → 收藏或更正偏好 → 同候选池排序变化」和一条反例。保存在线来源及可回放的样本，按课程要求归档展示材料、代码和 AI 使用说明。每个实现改动更新相关测试，通过验证后独立提交。记录实际运行和测得的范围。

参考实现与研究 [PaSa](https://github.com/bytedance/pasa) · [PaperQA2](https://github.com/Future-House/paper-qa) · [OpenScholar](https://github.com/AkariAsai/OpenScholar) · [HippoRAG 2](https://proceedings.mlr.press/v267/gutierrez25a.html) · [LangGraph](https://docs.langchain.com/oss/python/langgraph/persistence) · [Graphiti](https://github.com/getzep/graphiti) · [PyG MetaPath2Vec](https://pytorch-geometric.readthedocs.io/en/latest/generated/torch_geometric.nn.models.MetaPath2Vec.html)
# 正文工具问答实施（2026-11-29，用户已确认）

- 在既有问答前增加受控正文检索：确认 arXiv 身份，HTML 优先、PDF 回退，按章节缓存和语义检索。
- 提供章节目录与段落检索 JSON 工具协议，模型最多三轮选择工具；工具只能查询本轮论文，结果绑定来源与偏移。无模型时直接检索原问题并展示原文。
- 沿用逐条引用和支持性检查；保留正文不可用提示。新增离线契约测试与真实 arXiv 获取/问答验证，原搜索排序不变。
- 已实现并验证：136 项 Python 测试完成（2 项跳过），前端收藏测试与 JavaScript 语法检查通过。真实 arXiv 1706.03762 HTML 段落检索和 PDF 15 页文本读取成功；经项目模型 API 对中文优化器/学习率/warmup 问题生成正文引用回答，命中 5.3 Optimizer，结果保存于运行数据目录 paper-text/validation-attention-20261129T135544Z.json。这是功能验证样例，不是整体问答质量评测。

</details>

<details>
<summary>scripts/retrieval_benchmark/README.md (historical reference)</summary>

# Acemap retrieval and reranking smoke benchmark

The collector freezes actual Acemap results, query provenance and the title and available abstract for each record. Three topics each have an English and a Chinese query. Positive labels refer to known DOI records and include the source and a relevance rationale. Other records are unjudged and count as zero for this smoke benchmark. The collection includes searches specifically intended to find the known DOI papers. Results measure pipeline execution and recovery of the labeled records on this small corpus.

Dense recall ranks the same full corpus for BGE-small (matching the app's unprompted encoding), BGE-M3 dense and Qwen3 Embedding. Reranking uses exactly the same ordered candidate list per query for both rerankers and the original Acemap-order baseline. Scores include Recall@10, Hit@10, nDCG@10 and MRR@10 with separate English and Chinese means. The report preserves all scored IDs and records the snapshot digest, model revisions and checkpoint digests, token budgets, precision, runtime and peak allocated GPU memory. Timing covers the first scoring batch and checkpoint loading includes verification.

## Run on the lab

Within the project directory, set `python_bin` to the absolute path of a Python installation with CUDA PyTorch. The lab's existing `sam3` environment provided Python 3.12 and CUDA PyTorch. Install the remaining dependencies into the project with `--target`.

```bash
set -euo pipefail
python_bin=/home/yuxuan/miniconda3/envs/sam3/bin/python
mkdir -p deps tmp logs
export TMPDIR="$PWD/tmp" PYTHONPATH="$PWD/deps" HF_HOME="$PWD/models/.runtime"
export PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
"$python_bin" -m pip install --target "$PWD/deps" transformers==4.57.1 huggingface-hub==0.36.0 sentencepiece==0.2.1
"$python_bin" -m pip freeze --path "$PWD/deps" > logs/requirements-resolved.txt
"$python_bin" -B collect.py --output data/acemap_smoke.json
"$python_bin" -B download.py --endpoint https://hf-mirror.com --output models
```

Preserve the downloaded snapshot and reuse it for every comparison. The lab launcher checks that the designated GPU is idle immediately before running. The UUID pins the physical device while presenting one GPU to CUDA. Set `PILOT_BENCHMARK_DEPS` to the project dependency directory if needed.

```bash
nvidia-smi --query-gpu=index,uuid,memory.used,utilization.gpu --format=csv
bash run_lab.sh
```

The checkpoint manifest records the publisher's model ID and immutable Hub revision. The benchmark verifies the checkpoint bytes before inference. The download endpoint can be replaced with the official Hub where reachable. Each model writes its pending, running and terminal states as the report progresses. Run `evaluate.py` with `--prepare-only` and a separate output path to capture download bytes and pending model states without using a GPU. Use `--models bge-small` for a single-model run and `--models` for a baseline-only run.

## First A100 run

The frozen snapshot contains 87 works, 72 with abstracts. The six English and Chinese queries use the same three topics across both languages. The first completed results are below.

| Run | Pool | Recall@10 | nDCG@10 |
| --- | --- | ---: | ---: |
| Acemap order | Fixed pool of 30 per query | 0.7222 | 0.7802 |
| BGE reranker-base | Same fixed pool of 30 per query | 0.8611 | 0.5857 |
| BGE-small dense | All 87 works | 0.5972 | 0.5414 |

The BGE reranker recovered more of the known positives within ten results, with a lower nDCG on this sample. Compare the dense result with the other dense models after they have searched the same full corpus. The lab's `results/` directory holds the completed reports and current preparation status.

- [BGE-small model card](https://huggingface.co/BAAI/bge-small-en-v1.5)
- [BGE-M3 model card](https://huggingface.co/BAAI/bge-m3)
- [Qwen3 Embedding 0.6B model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
- [BGE reranker-base model card](https://huggingface.co/BAAI/bge-reranker-base)
- [Qwen3 Reranker 0.6B model card](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B)

</details>

<details>
<summary>scripts/metapath2vec/README.md (historical reference)</summary>

# MetaPath2Vec 图谱采集与训练

`collect.py` 以在线验证的 SemOpenAlex Topic URI 组织时序、视觉、多模态与机器人、深度学习方法四个方向。每个主题按 Work URI 升序取日期区间内的论文，默认上限 160 篇。它把带查询文本和采集时间的 SPARQL 响应保存到 `raw/`，并生成紧凑 ID 映射与带方向的主题、作者和引用边。`manifest.json` 记录采集配置、查询、覆盖率和导出文件的 SHA-256。引用边的两端均属于当前切片。`papers.json` 保存在线返回的标题、日期和可用的 DOI、摘要。采样受主题映射及抽取顺序影响。

在实验室项目目录运行采集。

```bash
cd /home/yuxuan/数据挖掘/MetaPath2Vec
/usr/bin/python3 -B collect.py --out /data/yuxuan/MetaPath2Vec/snapshot-name
```

可用 `--replay-raw` 从已有 SPARQL 缓存离线构造切片。使用 `--max-works` 时，按 Work URI 取前缀。设定与原采集相同的 `--batch-size`，并把前缀长度设为批大小的整数倍，可以复用原邻接查询批次。

```bash
/usr/bin/python3 -B collect.py \
  --out /data/yuxuan/MetaPath2Vec/replayed-240 \
  --replay-raw /data/yuxuan/MetaPath2Vec/snapshot-name/raw \
  --max-works 240
```

`train.py` 校验快照哈希，默认按 Work → Topic → Work 采样，过滤只有一篇论文的中间主题。`--via author` 使用 Work → Author → Work。训练用 PyG MetaPath2Vec 和 SparseAdam，保存每轮损失、采样耗时、正样本窗口吞吐量和可恢复检查点。`--epochs` 指定最终训练轮数，`--resume` 使用同一配置和快照从现有检查点继续。

在已确认空闲的一张 A100 上运行时，将命令中的 `GPU-...` 替换为该卡的 UUID。实验室运行使用项目专用虚拟环境里的 `torch-geometric==2.7.0`，复用现有 CUDA PyTorch。

```bash
CUDA_VISIBLE_DEVICES=GPU-... PYTHONDONTWRITEBYTECODE=1 \
  .venv/bin/python -B train.py \
  --snapshot /data/yuxuan/MetaPath2Vec/snapshot-name \
  --out runs/snapshot-topic --device cuda --epochs 10
```

`embeddings.json` 用 SemOpenAlex URI 映射浮点向量，并保留节点类型、元路径、维度及快照版本。用 `results.json` 的 `artifact_sha256` 校验后，可通过 `GraphEmbeddingIndex.from_json` 读取。`citation_probe` 对同一来源论文比较已记录的引用和随机未观测配对，报告结构向量余弦与主题 Jaccard 的配对准确率。引用边用于这个探针，训练读入所选的主题边或作者边。

## 已验证的 240 篇论文切片

`semopenalex-cf3a9744de0fbd1e` 含 240 篇论文、155 个主题、550 位作者，保留 670 条主题边、577 条作者边与 5 条切片内引用。215 篇有 DOI，173 篇有摘要。A100 上用 596 条主题边和度数至少为 2 的 81 个主题训练 64 维向量，10 轮损失由 6.624 降到 4.083，CUDA 峰值保留内存约 172 MiB。

引用探针只有 3 条可评引用与 30 组配对。主题 Jaccard 得分 0.950，向量得分 0.567。桌面用校验和加载导出文件，测试了全部 240 篇的向量评分。

## 2,080 篇论文的训练与对照

`semopenalex-119ef393fd2f0241` 含 2,080 篇论文、432 个关联主题和 6,328 位作者，共 5,986 条主题边、7,113 条作者边与 246 条切片内引用。15 个核验过的主主题中，有 13 个查询返回论文。1,585 篇有 DOI，1,549 篇有摘要。按 URI 升序截取会造成时间偏差，其中 1,829 篇发表于 2018 年。86 份原始查询响应共 16,081,867 字节，快照总磁盘占用约 19 MiB。

两组 64 维模型各在同一张 A100 上训练 10 轮。每组只保留度数至少为 2 的中间节点。

| 元路径 | 覆盖论文 | 中间节点 | 边 | 第 1 → 10 轮损失 | 峰值 CUDA 保留内存 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Work → Topic → Work | 2,080 | 262 | 5,816 | 5.770 → 1.432 | 176 MiB |
| Work → Author → Work | 715 | 593 | 1,378 | 5.917 → 2.594 | 176 MiB |

在两组向量共同覆盖的 715 篇论文上，110 条已记录引用各与 10 个同来源、未观测到引用的配对比较。主题向量、作者向量和主题 Jaccard 的配对准确率分别为 0.644、0.608 和 0.929。这个探针衡量对所抽取引用关系的识别能力。由检查点重载主题模型后，导出文件与原导出逐字节一致。

- 实验室数据和原始响应位于 `/data/yuxuan/MetaPath2Vec/pilot-20261128-full/`。
- 实验室模型位于 `/home/yuxuan/数据挖掘/MetaPath2Vec/runs/topic-2080/` 和 `/home/yuxuan/数据挖掘/MetaPath2Vec/runs/author-2080/`。共同覆盖对照保存在 `runs/paired-probe-2080.json`。
- 本机 `.models/graph/pilot-2080/` 保存模型与快照文件副本。导入时已校验向量和图数据的 SHA-256，并在全部 2,080 篇论文上通过查询 PPR 与主题向量的融合排序。

</details>
