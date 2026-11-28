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
