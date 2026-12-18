# V2.0 核算接口

在工作区设 `export PYTHONPATH="/skills/weekly-skill/scripts:$PYTHONPATH"`，运行 `python3 -B adapt.py`。只需标准库。先读真实案例。把输入转成 D、V、S 和一个纯函数 make。可直接参考 [可运行适配示例](../scripts/demo.py)。下例变量由案例提供，不要沿用演示数字。

```python
from engine import solve
from audit import coverage, reconcile, science, batches
# D = {参数名: [允许值,...]}，V = {原版本ID: {参数名:实际值,...}}
# S = {情景ID: 原始合同或经确认的组合合同}，第一项是基准
def make(p, s):
    # 在此按本案的原始条款计算需求、独立样本和各作业，省略不适用项
    return dict(metrics={"units":units, "precision":precision},
        rules={"R1":[units,">=",minimum,"independent units",reference]},
        bill={"material":[need,stock,pack,price,price_ref]},
        cap=s["cap"], jobs=jobs, windows=s["windows"], horizon=s["end"],
        sources={"cap":cap_ref,"calendar":window_ref})

report = solve(D,V,S,make,["-units","+cost","+finish"])
for sid, part in report["scenarios"].items():
    if part["top"]:
        row = part["top"][0]
        # totals 应从最终批表独立构建，不能复制 row 内的数
        errors = reconcile(row,make(row["point"],S[sid]),totals=totals[sid])
```

## 1. 建模时防止错用接口

- D 取**合法可变**点，数值保留精确单位。每列为非空有序互异标量数组或 range，禁止 None。分类套餐可用 ID 关联字典，条件联动须用 rules 排除。情景域不同用并集加各情景的成员规则。候选 ID、来源、版本号另存，V 中只放映射到 D 的参数。用 coverage 对照原文件检查重复、缺漏，构造字典前防止同名覆盖。某版有独特工艺时把它作为明确因素。若只允许在三份中选，加 `only_candidates=True`，否则枚举 D 全积。候选仍按原值独立审计，超范围也计算有定义的项目。
- make 仅用输入值及其明确推导，返回 Python 字典。metrics 可存决策外的效益、误差上界、独立数等。若参数同名必须同值。rules 每行五项为左值、运算符（<= >= < > == != in）、右值、单位、来源 ID。未知操作数用 None，布尔规则用 `[condition,"==",True,"bool",source]`。先判断输入是否合法，越界参数不准拿来非法索引或除零。缺失项只阻断依赖它的分支。无关项继续核算。涉及不可外推科学效果，只判覆盖和验证能力。
- bill 用最小整数单位，值依次为需求、库存、包规格、每包价、出处。只计增量采购。固定费用可用 [1,0,1,金额,出处]，机费按合同对每次占用分别取整。若分段计费或共用库存复杂，先建明细表，再录入可核对的行。或省去 bill 自算 metrics.cost，此时另做逐行复核。cap 与 cost 同单位。未知价格/上限用 None。margin 取正表示有余量，严格不等式零余量不通过。供应上限、交期、沉没成本另列规则。
- jobs、windows、horizon 同时提供或一并省去。使用同一时间原点和非负整数刻度，区间左闭右开。示例 `jobs={"prep":{"d":2,"uses":["P"]},"read":{"d":3,"uses":["P","M"],"after":["prep"],"earliest":2,"latest":7}}`，`windows={"P":[[0,8]],"M":[[2,5],[6,8]]}`。d 正整数，latest 最晚结束，starts 可选合法起点，after 全部完成后才能开始。uses 中资源全段独占且各自须落在一个窗口内。空窗口表示不可用，漏项/None 表示未知。无人值守段和换线单列。连续不可拆任务可合并占用后展开复核。多机择一须枚举分配，最大间隔、可抢占或复杂容量另建模型，不能因一个见证失效就判全域无解。
- 可传 `contrasts={"C1":[X,c,source]}`。以有理数消元检验 rank(X)=rank([X;c])，判断线性模型系数对比可估性。例如截距、处理、批次三列，后两列相同，则 [0,1,0] 不可估。按实际独立单元和模型构造 X。秩不能替代效能、因果识别或测量有效性判断。
- goals 是按优先级排列的数值列。**减号最大化，加号最小化**。同分按域输入顺序稳定保留，案例另有破同分规则时显式编码。无权重就不虚构权重。跨情景比较的目标和量纲须相同。若合同要求分阶段冻结前版，用前段结果更新下一段的条件再求解，不能把互斥情景擅自叠加。

## 2. 用结果回答实际问题

| 输出 | 解读与必须复核之处 |
|---|---|
| versions、original_in_scenario | 原候选逐份判定；基准首选在后续情景中原样沿用的效果。对比失败原因、余量和未知项。 |
| top、ties、change | 首选与邻近备选，目标并列数，相对基准首选的参数替换和数值差。检查 change 对应的旧版是否确为任务指定版本。 |
| metrics | ledger、cost、booking.slots、finish、witness、margin、sources 和自定指标。原始单位、计算式、合理性与结论需在结果中解释。 |
| failed_checks、unknown_checks、witnesses | 失败/未决次数与首个反例，可重叠。counts 的 pass+fail+unknown 应等于 visited。 |
| nondominated | 目标向量均转为最小化后，每个非支配向量保留一个代表。只在 frontier_complete 为真时宣称完整。 |
| best_fixed_seen | 所有情景都可行的相同参数中，取各自最差的字典序目标，再择优。允许各自重排时段。若连时段也要固定，须将其编码为决策项。分别报告固定策略与可调整策略的代价。 |
| least_cost_seen、one_limit_repairs_seen | 忽略 budget 一条限制后的最低费用，以及只有一条非严格数值限制失败的最小观测缺口。它们是复算线索。只有该限制独立、无未决项、搜索完整时才可作边界。更改上限后在临界点和外侧各重新运行，不能据此放宽安全、伦理或科学要求。 |

`solve` 默认每情景至多 25000 个枚举点、每排程 30000 个搜索节点，所有情景枚举共享 60 秒软限，已开始的单点计算和原版审计可能另耗时间。默认 keep=3、frontier_limit=30，非支配比较超过 150000 对停止该项。估时超限先证明容量/预算下界，按重复的作业参数缓存，再分块保留证据。必要时用 `plan.search(D,evaluate,key)` 流式处理，evaluate(p) 返回 (指标字典,硬约束布尔或 None 字典)，key(row) 返回求最小的元组。

`plan.book` 在固定拓扑顺序下回溯可用开始点，按依赖后推最晚起点，再二分截止刻度求最短工期。ok=True 给可行时段，optimal=True 表示已取得最短证明。ok=False 为穷尽无解，None 为截断。`minimize=False` 只找首个见证。不可将 best_seen 或 undetermined 写成全局最优或无解。fully_ranked 只针对已编码模型。超时先保留方案与尚未解决的比较。

## 3. 独立复核工具

- `audit.coverage(原ID列表,实际ID列表)` 必须逐一相等，可乱序。复合 ID 先无损组合。
- `audit.reconcile(row,model,totals={"cost":独立合计,"units":独立数})` 复核每笔采购是否足量且少一包即不足、总额、预算、余量、时窗、依赖和互斥。totals 从最终执行表分组回算，传入对应指标名。另查实际成文数字等于已审计值。
- `audit.batches(rows,expected,capacity=C,per_batch=qc)` 的 rows 是 (批号,单位ID或质控标签,占位数) 列表，expected 为非质控 ID→总读数，qc 为每批各标签的固定次数。成对必须共批时用同一对 ID 合并占位。允许拆分才加 keep_together=False。
- `audit.science(groups,comparisons,controls,requirements,holdout=...,minimum_holdout=...)`。groups 为组→独立单位 ID 列表；comparisons 为比较→(组A,组B,是否配对,各组最少独立数)；controls 为对照→(风险,合格标准,失败处置)；requirements 为比较→必需对照列表。可选 design=X、contrasts={比较:c}。独立留出才用 holdout。多层嵌套或部分配对须另写针对性验证。
- 以上返回错误列表，非空则修复上游并重算。脚本核对不了对照合理性、引用语义或真实批准状态。`contract.py` 为常见字段和 JSON Schema 子集，顶层按平台完整交付约定检查全部 properties，嵌套只强制 required。另查常见版本、成本、定位字段。对于 $ref、互斥分支、特殊 ID、允许负值的净额和自定义格式，回到原合同判断。保留合法例外及依据，禁止为使检查通过虚构字段。
