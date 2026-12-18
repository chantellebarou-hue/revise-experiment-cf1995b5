# 实验方案生成与优化 · 3.0

Agentic Science Playground · `challenge-cf1995b5` · **revise-experiment**

[加载 SKILL.md](SKILL.md)　·　[使用和复核说明](SUBMISSION.md)　·　[科研设计检查表](references/review.md)　·　[计算接口](references/compute.md)

给定一个研究问题、候选设计和可用资源，判断每版方案能回答什么，按原始证据核对实验参数、预算和预约，并解释修订对科学结论的影响。

## 在本地运行

在仓库根目录使用 Python 3.9 或更新版本，仅需标准库。

```sh
python3 -B scripts/demo.py
python3 -B scripts/selftest.py
```

[示例输入](examples/optics.json) 是合成教学条件。真实任务应由 Agent 加载 Skill，读取实际案例及附件。

- [离散搜索与排程](scripts/plan.py) 优先保留已核验的可行候选。
- [成品复核](scripts/audit.py) 读回最终文件，按原材料逐条重算。
- [来源定位](scripts/evidence.py) 核对输入版本、原文行号和数值。
- [交付字段检查](scripts/contract.py) 对照原始输出约定。

本仓库仅包含本题作品与说明。规划结果仍须经现场确认。
