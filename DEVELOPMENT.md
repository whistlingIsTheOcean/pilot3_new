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
