# 实验方案生成与优化 · revise-experiment 2.0

Agentic Science Playground 作品 `challenge-cf1995b5`。本仓库只包含这一份作品，直接从根目录加载 [SKILL.md](SKILL.md)。[SUBMISSION.md](SUBMISSION.md) 包含使用步骤、最小示例、版本对照、适用范围与局限。

## 研究问题

三份候选实验受到预算、设备窗口和独立样本数的共同限制。资源变化后，哪些比较仍可判读？本 Skill 审计每一版原始条件，枚举允许的替代方案，给出费用和排程依据，并核验关键对照、独立留出及可追溯来源。

## 本地验证

Python 3.9 或更新版本，仅需标准库。在仓库根目录运行以下两条命令。

```sh
python3 -B scripts/selftest.py
python3 -B scripts/demo.py examples/optics.json
```

[示例输入](examples/optics.json) 使用合成条件。正式案例以运行时提供的原件为准。

- [科学设计与独立复核清单](references/review.md)
- [统一求解、敏感性分析与脚本接口](references/compute.md)
- [多情景求解器](scripts/engine.py) 与 [审查器](scripts/audit.py)

本工具用于研究规划。实施前仍需确认设备、材料、校准与安全审批。
