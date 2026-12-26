# KG-HybridReasoner

面向知识图谱多跳推理的混合路径搜索框架。项目把 **语义解析、少样本对比检索、A\*/MCTS、遗传算法（GA）与大模型语义接口** 组合成一条可解释、可复现的推理流水线，并附带一个不需要任何第三方 Python 依赖的本地 Web Demo。

- 论文：[`paper/202425220720_吴佑权_面向知识图谱多跳推理的混合路径搜索框架.pdf`](paper/202425220720_吴佑权_面向知识图谱多跳推理的混合路径搜索框架.pdf)
- 代码仓库（目标地址）：<https://github.com/yansudd/KG-HybridReasoner>
- 作者：吴佑权 · 软件工程7班 · 202425220720
- 指导教师：王美华 副教授

> 说明：当前目录已经准备好可直接推送的 Git 工作区；在 GitHub 上创建同名仓库后执行 `git push -u origin main` 即可发布。论文封面与界面中的仓库地址均指向上述目标地址。

![KG-HybridReasoner 工作台](docs/demo_screenshot.png)

## 一眼看懂

| 模块 | 作用 |
|---|---|
| 语义解析 | 识别目标答案类型（电影/演员/导演/编剧/年份/类型/语言）与桥接角色 |
| 少样本对比检索 | 250 个路径原型（每条路径最多 5 个模板）做 TF-IDF 检索，正类匹配减去 0.2 倍最强竞争类 |
| A\* 搜索 | 在路径假设前缀树上按 `f = 语义先验` 优先展开，只验证高价值叶子 |
| MCTS | 用 UCT 在同一路径假设空间探索；与 A\* 组成双通道 |
| 遗传算法 | 在开发集上优化检索/目标/桥接/方向四个排序权重 |
| 证据门控 | 路径执行到 KG 后才输出答案；无法验证时明确拒答 |
| LLM 接口 | 可选 OpenAI 兼容接口或本地 llama.cpp，输出 BRIDGE/TARGET 语义计划 |

## 一键运行

Windows 下直接双击：

```text
run_demo.bat
```

脚本会用系统 Python（需要 Python 3.10+）启动本地服务并自动打开浏览器：

```text
http://127.0.0.1:8765/
```

没有 GPU、没有 `pip install`。核心代码只用 Python 标准库。

也可以在命令行运行：

```bash
python run_demo.py
# 或者不自动打开浏览器
python run_demo.py --no-browser
```

## 数据集

[MetaQA](https://github.com/yuyuz/MetaQA) 电影知识图谱：

| 项目 | 数量 |
|---|---:|
| 实体 | 43,234 |
| 三元组 | 134,741 |
| 关系 | 9 |
| 1-hop / 2-hop / 3-hop 测试题 | 9,947 / 14,872 / 14,274 |

仓库包含 KB、官方 test/dev 文件、由训练集构建的 4,934 条 few-shot 示例，以及 54 条路径模式。测试集和开发集来自 MetaQA 官方发行版，路径标签由训练集答案集合反推并与目标类型对齐。

## 结果（每跳 500 条随机测试题，seed=2026）

| 方法 | 1-hop EM / F1 | 2-hop EM / F1 | 3-hop EM / F1 |
|---|---:|---:|---:|
| BFS | 94.4 / 98.1 | 100.0 / 100.0 | 100.0 / 100.0 |
| A\* | 94.4 / 98.1 | 100.0 / 100.0 | 100.0 / 100.0 |
| MCTS | 93.2 / 96.9 | 100.0 / 100.0 | 100.0 / 100.0 |
| **完整方法** | **94.4 / 98.1** | **100.0 / 100.0** | **100.0 / 100.0** |

平均每题的 KG 路径验证次数（越低越好）：

| 方法 | 1-hop | 2-hop | 3-hop |
|---|---:|---:|---:|
| BFS | 18.0 | 21.0 | 15.0 |
| A\* | 8.1 | 6.7 | 3.8 |
| MCTS | 18.0 | 11.7 | 8.9 |
| 完整方法 | 26.1 | 18.4 | 12.7 |

A\* 在准确率不下降的情况下，把 KG 路径验证次数平均减少了约 66%。完整方法额外运行 MCTS 与校准，成本更高，但保留双通道搜索能力。

更多结果：

- 未见模板子集（模板留出）：1-hop 94.0%，2-hop 99.8%，3-hop 100.0%。
- 消融：只做对比检索为 89.8 / 88.8 / 83.6；只做语义解析为 93.4 / 99.6 / 96.6；GA 权重把开发集 EM 从 96.9% 提升到 97.9%。
- 拒答：100 条未知实体问题与 100 条“已知演员 + 电影属性”问题均 100% 拒答。
- LLM 计划评估（Qwen2.5-1.5B-Instruct，200 条唯一路径的 2/3-hop 题）：目标类型 88.5%，桥接角色 94.0%，联合 86.5%；同一样本上确定性解析器的联合指标为 93.5%。因此主实验使用确定性解析器，LLM 作为可选语义接口与后备研究。

> 2/3-hop 的高分不能直接外推到开放域。MetaQA 的问法由模板生成，少样本路径原型覆盖了类似问法；第 5 节讨论了这一局限。

## 发布到 GitHub

当前工作区已经初始化 Git、提交了代码，并设置了目标 remote。若 GitHub 账户下尚无同名仓库，先在 GitHub 网页新建一个**空仓库** `KG-HybridReasoner`（不要勾选 README、License 或 .gitignore），然后在本目录执行：

```bash
git push -u origin main
```

如果改用了其他仓库名或账户名，先更新 remote：

```bash
git remote set-url origin https://github.com/<your-id>/<your-repo>.git
git push -u origin main
```

推送前请确认仓库为 Public（课程要求“代码上传至 GitHub 仓库，确保完整准确”）。论文封面、页面顶部链接和本 README 中的目标地址均为：
<https://github.com/yansudd/KG-HybridReasoner>。

## 复现实验

```bash
# 1) 生成 few-shot 数据与路径库（仓库里已经提交生成结果）
python scripts/prepare_data.py --train-dir .work/MetaQA-zip

# 2) 遗传算法调参
python scripts/tune_ga.py --per-hop 300 --generations 18 --seed 2026

# 3) 全量评测 + 消融 + 拒答
python scripts/run_experiments.py --per-hop 500 --seed 2026

# 4) 可选：评估 LLM 语义计划
# 需要先启动本地 llama.cpp server 或设置 OpenAI 兼容端点
set KG_LLM_LOCAL_URL=http://127.0.0.1:8788
python scripts/evaluate_llm.py --per-hop 100 --seed 2026
```

`artifacts/` 中保存了论文与前端使用的全部原始指标：

- `metrics.json`：主实验、模板留出、消融、拒答
- `ga_trace.json`：GA 收敛轨迹与权重
- `llm_eval.json`：LLM 计划评估
- `llm_cache.json`：Demo 中 8 条示例的 LLM 语义计划缓存
- `weights.json`：最终排序权重

## Demo 视频脚本（≤ 1 分钟）

1. 0–5s：双击 `run_demo.bat`，浏览器打开工作台。
2. 5–15s：点击 3-hop 示例“编剧—电影—导演”，输入框自动填入问题。
3. 15–35s：点击“开始推理”，展示答案、路径 `电影 → 编剧 → 电影 → 导演` 和证据链三元组。
4. 35–45s：点击“对比全部方法”，指出 A\* 的 KG 验证次数明显少于 BFS。
5. 45–55s：切到“实验看板”，展示准确率、消融、GA 收敛和模板留出结果。
6. 55–60s：切到“系统说明”，说明 LLM 语义接口与一键复现方式。

建议只演示一条问题，不要把所有示例都点一遍。

## 目录结构

```text
KG-HybridReasoner/
├─ run_demo.bat / run_demo.py        # 一键演示
├─ kgreason/
│  ├─ graph.py                        # KG 加载、带符号的关系遍历、证据链回溯
│  ├─ paths.py                        # 54 条路径模式
│  ├─ semantic.py                     # 语义解析与目标/桥接特征
│  ├─ retrieval.py                    # 少样本对比 TF-IDF 检索
│  ├─ ranker.py                       # 排序权重与置信度
│  ├─ search.py                       # BFS / A* / MCTS / hybrid
│  ├─ llm.py                          # 可选 LLM 语义计划适配器
│  ├─ server.py                       # 标准库 Web 服务
│  └─ ui/                             # 无外部依赖的前端
├─ data/metaqa/                       # MetaQA KB、test/dev、few-shot、示例
├─ artifacts/                         # 指标、权重、GA 轨迹、LLM 缓存
├─ scripts/                           # 数据构建、GA、评测、LLM 评估
├─ paper/                             # 课程论文与图
└─ docs/                              # 实验协议、演示说明
```

## 可选的本地 LLM

核心 Demo 不依赖 LLM。若要启用实时 LLM 语义计划：

1. 下载 Qwen2.5-1.5B-Instruct Q4_K_M GGUF（约 1.1GB）和 llama.cpp Windows CPU 二进制。
2. 启动服务：

```powershell
llama-server.exe -m qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8788 -c 1536 -t 10
```

3. 设置环境变量并启动 Demo：

```powershell
$env:KG_LLM_LOCAL_URL="http://127.0.0.1:8788"
python run_demo.py
```

也支持 OpenAI 兼容接口：`KG_LLM_API_KEY`、`KG_LLM_BASE_URL`、`KG_LLM_MODEL`。

Demo 默认读取 `artifacts/llm_cache.json` 展示 8 条示例的语义计划；缓存中的计划由 Qwen2.5-1.5B-Instruct 生成，用于离线复现和视频录制。

## 局限

- MetaQA 是模板生成数据集；高分反映了“模板问法 + 少量原型”的覆盖，不代表开放域泛化。
- 1-hop 的同名翻拍片问题会让答案集合变宽：EM 低、F1 高；系统返回的是图谱中真实可达的全部同名作品。
- 多跳仍依赖 `[实体]` 标记；自由文本实体识别只做了最长词匹配，不是 NER。
- 已知实体但目标关系不存在的问题，在 2/3-hop 上可能返回另一条语义相近路径；当前只在 1-hop 设置严格目标类型门控。
- 主实验使用确定性语义解析；LLM 接口已实现并做了 200 条对照评估，但尚未把 LLM 计划接入主搜索排序。

## 开发依赖

核心 Demo 不需要第三方包。只有重新生成论文图片与 Word 文件时需要：

```bash
pip install -r requirements-dev.txt
python scripts/make_figures.py
python scripts/build_paper.py
```

论文 PDF 已随仓库提交；重新导出 PDF 需要 LibreOffice / WPS 等 Office 环境。

## 许可

代码采用 MIT License。MetaQA 数据遵循其原始 Creative Commons 许可，详见数据发行方说明。

## 引用

如果使用本项目的代码，请引用：

```text
吴佑权. 面向知识图谱多跳推理的混合路径搜索框架. 人工智能课程论文, 2026.
```

以及 MetaQA 原始论文：

```text
Yuyu Zhang, Hanjun Dai, Zornitsa Kozareva, Alexander J. Smola, and Le Song.
Variational Reasoning for Question Answering with Knowledge Graph.
AAAI 2018.
```
