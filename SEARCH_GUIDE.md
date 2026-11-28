# 搜索与论文助手指引

## 解压后启动

**1. 在项目根目录打开 PowerShell。** 解压后进入能看到 `setup.ps1` 和 `requirements-research.txt` 的目录。Windows 首次安装需要 64 位 Python 3.13。已有 `.venv` 时，从第 2 步继续。期末版依赖也已装好时，直接启动服务。

随包带齐 `.models/wheels` 时，复制下面的命令。离线安装细节见 [README](README.md#提交包解压后运行)。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
```

如果收到的是代码和模型文件，轮子不齐，可联网创建环境。下方先用随包 spaCy 模型轮子，缺少时从官方发布页下载。

```powershell
python -m venv .venv
$projectPython = '.\.venv\Scripts\python.exe'
& $projectPython -m pip install --index-url https://pypi.org/simple -r .\requirements-models.txt
& $projectPython -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.6.0+cpu'
$spacyWheel = '.\.models\wheels\en_core_web_sm-3.8.0-py3-none-any.whl'
if (-not (Test-Path -LiteralPath $spacyWheel)) {
    $spacyWheel = 'https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl'
}
& $projectPython -m pip install --index-url https://pypi.org/simple $spacyWheel
```

**2. 安装期末版依赖。** 当前这步需要联网。要使用大模型生成问答，按 [README 的期末版配置](README.md#期末版论文助手) 配置 DeepSeek。

```powershell
& .\.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r requirements-research.txt
```

**3. 启动服务。** 如果旧服务已占用 `8011`，在它的终端按 `Ctrl+C` 后再执行。

```powershell
& .\.venv\Scripts\python.exe -B -m pilot_search serve --port 8011
```

**4. [点这里打开论文助手](http://127.0.0.1:8011/)。** 左侧适合直接搜索，右侧可继续搜索、指定关系或询问当前论文。两处共用结果栏。多轮示例在同一浏览器对话中逐条输入。可以直接跳到[从这些用例开始](#从这些用例开始)。在线检索需要访问 Acemap、SemOpenAlex 或 arXiv。

如果项目已配置官方 DeepSeek，但网页仍走模型故障回退，请检查启动终端是否继承了旧密钥。`PILOT_SEARCH_API_KEY` 的优先级高于项目的私有配置文件。要使用项目内的配置，在启动服务前先从当前 PowerShell 移除该覆盖。

```powershell
Remove-Item Env:PILOT_SEARCH_API_KEY -ErrorAction SilentlyContinue
& .\.venv\Scripts\python.exe -B -m pilot_search serve --port 8011
```

## 项目支持的功能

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
| `.models/wheels/` | 需要先导版离线安装时，随包提供 `requirements-models.txt` 对应的 Windows CPython 3.13 轮子，以及 CPU PyTorch、spaCy 模型轮子。期末版的 `requirements-research.txt` 依赖在第 2 步联网安装。 |
| `.models/bart/`、`.models/encoder/` | 随包带本地 BART 和 BGE-small 权重，以复现原有功能。启用 BGE-M3 的提交包再带 `.models/bge-m3/`，其权重约 2.27 GB。 |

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
