# 实验协议

## 数据

- 知识图谱：MetaQA 电影 KB，43,234 实体、134,741 三元组、9 种关系。
- 官方测试集：1/2/3-hop 分别 9,947 / 14,872 / 14,274 条。
- 路径模式库：54 条，其中 1-hop 18 条、2-hop 21 条、3-hop 15 条。
- 少样本构造：每条路径最多 5 个模板，每个模板最多 20 条示例；去重后 250 个模板原型、4,934 条示例。由 `scripts/prepare_data.py` 构建。

## 实验设置

- 主实验：每跳从官方 test 随机抽 500 条，种子 2026。
- 模板留出：从官方 test 中筛选未进入 few-shot 模板集合的问题，每跳再抽 500 条。
- GA 开发集：每跳 300 条，共 900 条。
- 指标：集合级 Exact Match、微平均 F1、平均 KG 路径验证次数、平均时延。
- 搜索：BFS、A*、MCTS（40 次模拟）、Hybrid、Full（Hybrid + 证据门控）。

## 主要超参数

| 参数 | 值 |
|---|---|
| A* 收集的有效候选数 | 3 |
| MCTS 模拟次数 | 40 |
| MCTS 探索系数 | 0.7 |
| MCTS 空路径惩罚 | -0.35 |
| 置信度门控 | 0.15 |
| GA 种群 | 24 |
| GA 迭代代数 | 18 |
| GA 交叉 / 变异 | 0.85 / 0.18 |
| GA 精英 | 2 |
| GA 最终权重 | 1.6096 / 1.0287 / 0.9838 / 1.7747 |

## 复现

```bash
python scripts/prepare_data.py --train-dir .work/MetaQA-zip
python scripts/tune_ga.py --per-hop 300 --generations 18 --seed 2026
python scripts/run_experiments.py --per-hop 500 --seed 2026
```

LLM 评估需要先启动本地 llama.cpp 服务：

```powershell
llama-server.exe -m qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 8788 -c 1536 -t 10
$env:KG_LLM_LOCAL_URL="http://127.0.0.1:8788"
python scripts/evaluate_llm.py --per-hop 100 --seed 2026
```

## 结果文件

- `artifacts/metrics.json`
- `artifacts/ga_trace.json`
- `artifacts/weights.json`
- `artifacts/llm_eval.json`
- `artifacts/llm_cache.json`

## 注意事项

1. 主实验使用数据集给定跳数；Demo 可选择自动跳数。
2. 1-hop 的 EM 与 F1 差距来自同名翻拍作品；这不是路径错误。
3. MetaQA 是模板生成数据，2/3-hop 的高分不能代表开放域泛化。
4. LLM 评估只使用答案集合唯一对应一条路径的 2/3-hop 题，以避免标签歧义。
