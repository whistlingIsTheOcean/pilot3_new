# Pilot 3 · 深度学习论文搜索

使用 Acemap 做论文检索，再用 SemOpenAlex 的署名和主题关系，从首轮结果出发寻找同作者、同主题的论文。第一版的范围和后续迭代见 [PLAN.md](PLAN.md)。

## 打开网页

在仓库根目录用 PowerShell 运行：

~~~powershell
python -m pilot_search serve
~~~

保持终端运行，在浏览器打开 [http://127.0.0.1:8000/](http://127.0.0.1:8000/)。点击「Transformer 时序预测」或输入 `transformer for time series prediction`。上方列表保留 Acemap 的顺序，下方展示新增论文和每条结果的共享作者证据。页面通过本地 Python 服务实时查询两个公开接口，需要联网。用 `Ctrl+C` 停止服务。端口被占用时可用 `python -m pilot_search serve --port 8001`，再访问对应端口。

## 命令行

~~~powershell
python -m pilot_search search "transformer for time series prediction"
~~~

命令行和网页共用同一个搜索入口。JSON 包含查询、`acemap_results`、`multi_hop_results` 和 `enhancement_status`。多跳结果的 `evidence` 给出锚点论文、候选论文、共享作者和共享主题的图谱标识，其中论文的 `authors` 列出本次路径找到的共享作者。

第一版整理首尾空白后将查询词交给 Acemap，时间、作者排除、综述意图和探索式查询属于后续功能。运行只需要 Python 3.10+ 的标准库。

## 模块

| 目录 | 职责 |
| --- | --- |
| [pilot_search/query](pilot_search/query) | 查询输入校验 |
| [pilot_search/acemap](pilot_search/acemap) | 首轮检索，保留上游顺序 |
| [pilot_search/graph](pilot_search/graph) | DOI 链接，查询同作者、同主题的候选及证据 |
| [pilot_search/results](pilot_search/results) | 跨结果与版本去重，合并证据，按标题匹配排序 |
| [pilot_search/web](pilot_search/web) | 本地 HTTP 接口与演示页面 |

默认请求 Acemap 前 10 条，取最多 4 个可链接的图谱锚点，展示最多 8 篇新增论文。图谱查询对每个锚点最多选择 30 篇候选，优先按共享主题和作者的数量选取。最终排序比较查询词与候选标题，支持如 prediction 和 forecasting 的常见变体。

## 测试和数据

~~~powershell
python -B -m unittest discover -s tests -v
~~~

[时序预测测试样本](tests/fixtures/time_series.json)保存了 Acemap 首轮前 10 条的必要字段、DOI 链接和 SemOpenAlex 的部分候选及路径。文件头部记录了端点、查询和采集时间。测试可离线使用该样本。实时结果受公开接口的数据覆盖和可用性影响。
