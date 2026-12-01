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
