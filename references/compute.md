# 按任务选工具

Python 3.9+，标准库。可把本目录同级 scripts 加入 sys.path。简单有限域直接用 itertools.product 加独立复算即可。下列函数互相独立，不要求改变案例结构。工作区程序从原文件取常数；金额用最小货币单位，时间用同一原点的整数刻度，按合同位置取整。

## 候选与枚举

```python
from plan import assess, search
# D 为参数名到互异非空值列表，V 为版本 ID 到原参数字典
# calc(p) 根据原始合同返回 (指标字典, 硬约束字典)
original = {k: assess(p,D,calc) for k,p in V.items()}
# 示例优先级。实际按本案改，负数表示优先增大
def order(row):
    return (-row["point"]["n"],row["metrics"]["cost"])
report = search(D,calc,order,seeds=V.values(),limit=50000)
```

- 硬约束值仅用 True、False、None。漏项只阻断它所依赖的计算。版本 ID、说明和来源单存，固定条件在 calc 中显式查表。保留原候选的异常参数，seeds 只传域内决策字段。只限原案时在 original 内筛选，勿调用全积。不可独立组合的套餐用 ID 查表。约束中保留原始成本、单位、证据和差额，域外项不插值。
- search 先核算所有合法且互异的种子，再访问至多 limit 个其余点，保留最小元组的前 keep 项（默认 3），同分按访问顺序。未搜完时 top 仍含已知最优见证。resolved 只表示枚举结束且无未决可行性，仍须检查模型与目标完整。没有给出实际效应时不可按猜测值优化。随情景改变合同后重新调用，先检查原首选。
- `plan.purchase(需求,库存,整包量,每包价)` 给 buys、amount、left。`ceildiv(n,size)` 用于整批。`estimable(X,c)` 用有理数检查线性对比 c 是否在 X 行空间内，不能保证功效或因果识别。
- `plan.book(jobs,windows,horizon)` 要求每个作业有正整数 d，可选 uses 资源列表、after 前置列表、earliest 最早开始、latest 最晚结束、starts 允许开始点。每个资源同时只供一个作业且须全段落在自身一个左闭右开窗口内。如 `jobs={"A":{"d":2,"uses":["M"]},"B":{"d":1,"after":["A"]}}`，`windows={"M":[[1,5]]}`。空窗口表示不可用，未知先单列。ok 为 True、False、None 分别对应有排程、穷尽无解和触及 limit 节点上限；optimal 为真才证明 finish 最短。verify(jobs,windows,horizon,slots) 复查区间。最大等待、不可间断作业链、多机共享、计费窗口等另建约束。

## 从成品反算

```python
from audit import recheck
# inspect(case,result) 以原输入、已落盘的最终值为唯一依据
# 以下只示范接口，按实际字段替换并加入所有案例硬约束
def inspect(c, r):
    units = {x["unit_id"] for x in r["runs"] if x["role"]=="primary"}
    price = sum(x["qty"]*x["price"] for x in r["orders"])
    return {"n": (len(units),">=",c["min_n"],"case /min_n"),
            "cost": (r["total"],"==",price,"orders sum"),
            "budget": (price,"<=",c["cap"],"case /cap")}
out = recheck(case_path,result_path,inspect,["n","cost","budget"])
```

逐项返回 (实际值, 运算符, 独立期望值, 源位置或推导)。支持 ==、<、<=、>、>=、in。等号严格比较序列化值，先统一单位与数值类型。另核对单价、需求量及分组，不可只加成品自报金额。检查 errors、unknown、review。verified 仅针对已写规则。contract.py 验常见顶层字段、类型、重复版本和定位，不能解释任意 JSON Schema 分支或自然语言，原文优先。

- audit.coverage(原版本ID列表,实际ID列表) 检查每版恰一次。audit.batches(行,期望,capacity=容量,per_batch=对照表) 接收 (批,单位ID,读数) 行、单位ID→总读数及对照标签→每批固定数，默认单位不可拆批。
- audit.science(组,比较,对照,需要,holdout=留出ID列表,minimum_holdout=最小留出数)。组为组名→独立ID列表，比较为比较名→(组A,组B,是否配对,最少n)，对照为对照名→(风险,验收,失败动作)，需要为比较名→必需对照名列表。只检查形式与独立性，证据适用性另判。
- evidence.check(输入目录,索引) 核验原件。证据ID→字典，含 file、claim，另给 ptr 和 value（JSON Pointer 与原值），或 lines 和 quote（行号闭区间及原文短片段），或 locator（图表、PDF 页码，需人工复看）。返回 matched、sha256、manual、errors。没有定位或证据不适用时不得标为已核实。
