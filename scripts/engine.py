"""Finite scenario solver. Author a small make(point, scenario) function from case evidence."""
from collections import Counter
from itertools import product
from math import isfinite, prod
import operator
from time import monotonic
from plan import _check_domains, assess, book, estimable, purchase

OPS = {"<=": operator.le, ">=": operator.ge, "<": operator.lt,
       ">": operator.gt, "==": operator.eq, "!=": operator.ne, "in": lambda a,b: a in b}


def _num(x):
    return type(x) in (float, int) and isfinite(x)


def measure(spec, *, nodes=30000):
    """Evaluate independent rules and keep operand-level witnesses. Unknown is not zero."""
    extra = set(spec) - {"metrics", "rules", "bill", "cap", "jobs", "windows", "horizon",
                         "contrasts", "sources"}
    if extra:
        raise ValueError(f"unrecognized model keys: {extra}")
    m = dict(spec.get("metrics", {}))
    reserved = {"ledger", "margin", "witness", "booking", "sources"}
    if reserved.intersection(m):
        raise ValueError("reserved metric name")
    checks, witness, margin = {}, {}, {}

    def rule(name, left, op, right, unit, ref):
        if name in checks or op not in OPS or not unit or not ref:
            raise ValueError("duplicate, invalid or undocumented rule: "+name)
        if any(type(v) is float and not isfinite(v) for v in (left, right)):
            raise ValueError("nonfinite input: "+name)
        ok = None if left is None or right is None else OPS[op](left, right)
        checks[name] = ok
        witness[name] = [left, op, right, unit, ref]
        if _num(left) and _num(right) and op in ("<=", ">=", "<", ">"):
            margin[name] = right-left if op.startswith("<") else left-right

    refs = spec.get("sources", {})
    if "bill" in spec:
        if "cost" in m or not spec["bill"]:
            raise ValueError("bill must be nonempty and owns cost")
        lines = {}
        for item, (need, stock, pack, price, ref) in spec["bill"].items():
            if not ref:
                raise ValueError("missing price source: "+item)
            if None in (need, stock, pack, price):
                lines[item] = dict(need=need, stock=stock, pack=pack, price=price, amount=None, ref=ref)
            else:
                lines[item] = dict(**purchase(need, stock, pack, price), ref=ref)
        known = all(v["amount"] is not None for v in lines.values())
        m["ledger"] = lines
        m["cost"] = sum(x["amount"] for x in lines.values()) if known else None
        checks["line_data"] = True if known else None
    if "cost" in m and m["cost"] is not None and (not _num(m["cost"]) or m["cost"] < 0):
        raise ValueError("expected a nonnegative total expense")
    if "cap" in spec:
        if "cost" not in m:
            raise ValueError("cap needs a bill or cost metric")
        rule("budget", m["cost"], "<=", spec["cap"], "money", refs.get("cap"))
    if "jobs" in spec:
        if "finish" in m:
            raise ValueError("jobs owns finish")
        j, w, h = spec["jobs"], spec["windows"], spec["horizon"]
        if not refs.get("calendar"):
            raise ValueError("missing calendar source")
        required = {r for task in j.values() for r in task.get("uses", [])}
        if h is None or w is None or any(w.get(r) is None for r in required):
            sched = dict(ok=None, finish=None, slots={}, optimal=False, gap="missing window/horizon")
        else:
            sched = book(j, {r: w[r] for r in sorted(required)}, h, limit=nodes)
        m.update(booking=sched, finish=sched["finish"])
        checks["calendar"] = sched["ok"]
        if sched["ok"]:
            margin["deadline"] = h - sched["finish"]
    elif "windows" in spec or "horizon" in spec:
        raise ValueError("calendar supplied without jobs")
    for name, (design, contrast, ref) in spec.get("contrasts", {}).items():
        rule("contrast:"+name, estimable(design, contrast), "==", True, "estimable", ref)
    for name, args in spec.get("rules", {}).items():
        rule(name, *args)
    if not checks:
        raise ValueError("no hard criteria given")
    m.update(witness=witness, margin=margin, sources=refs)
    return m, checks


def _dominates(a, b):
    return all(x <= y for x,y in zip(a,b)) and any(x < y for x,y in zip(a,b))


def _front(rows, max_pairs=150000):
    """Keep one representative for each distinct nondominated vector."""
    front = {}
    pairs = 0
    for row in rows:
        obj = tuple(row["objective"])
        if obj in front:
            continue
        pairs += len(front)
        if pairs > max_pairs:
            return [], False
        if any(_dominates(f, obj) for f in front):
            continue
        front = {f:r for f,r in front.items() if not _dominates(obj, f)}
        front[obj] = row
    return [dict(point=r["point"], objective=list(f)) for f,r in sorted(front.items())], True


def _objective(row, goals):
    values = dict(row["point"])
    for name, v in row["metrics"].items():
        if name in values and values[name] != v:
            raise ValueError("conflicting parameter and metric "+name)
        values[name] = v
    obj = []
    for g in goals:
        x = values[g[1:]]
        if x is None:
            return None
        if not _num(x):
            raise ValueError("objective must be numeric: "+g)
        obj.append(x if g[0]=="+" else -x)
    return obj


def _point_key(p, D):
    return tuple(p.get(k) for k in D)


def _delta(old, new):
    if old is None or new is None:
        return None
    a,b = old["point"],new["point"]
    x,y = old["metrics"],new["metrics"]
    return dict(edits={k:[a.get(k),b.get(k)] for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)},
                numeric={k:y[k]-x[k] for k in sorted(x.keys() & y.keys()) if _num(x[k]) and _num(y[k])})


def solve(domains, versions, scenarios, make, goals, *, only_candidates=False, limit=25000,
          nodes=30000, seconds=60, keep=3, frontier_limit=30):
    """goals: list of +metric (min) and -metric (max). First scenario is the baseline."""
    D = _check_domains(domains)
    if not D or not scenarios or not goals or any(len(g)<2 or g[0] not in "+-" for g in goals):
        raise ValueError("supply domains, scenarios and signed objectives")
    if any(x<=0 for x in [limit, nodes, seconds, keep, frontier_limit]):
        raise ValueError("positive search bounds required")
    for vid,p in versions.items():
        if not vid or set(p)-D.keys():
            raise ValueError("encode every fixed candidate field in domains: "+str(vid))
    if only_candidates and not versions:
        raise ValueError("no candidates")
    deadline = monotonic()+seconds
    common = {}
    reports = {}
    base = None
    total = len(versions) if only_candidates else prod(map(len,D.values()))
    for idx,(sid,s) in enumerate(scenarios.items()):
        def grade(p):
            def calc(q):
                return measure(make(q, s), nodes=nodes)
            r = assess(p, D, calc)
            if r["status"] == "pass":
                r["objective"] = _objective(r, goals)
                if r["objective"] is None:
                    r["status"]="unknown"
                    r["unknown"].append("objective")
            return r

        candidates = {k:grade(p) for k,p in versions.items()}
        carry = grade(base["point"]) if base else None
        rows, fail, unknown, counts, repair, examples = [], Counter(), Counter(), Counter(), {}, {}
        unproved = 0
        points = (candidates.values() if only_candidates else
                  (grade(dict(zip(D, vals))) for vals in product(*D.values())))
        iter_points = iter(points)
        visited, possible = 0, {}
        min_budget = None
        while visited < min(total, limit) and monotonic() < deadline:
            row = next(iter_points)
            visited += 1
            counts[row["status"]] += 1
            fail.update(row["failed"])
            unknown.update(row["unknown"])
            m = row["metrics"]
            for k in row["failed"]+row["unknown"]:
                examples.setdefault(k, row["point"])
            if not row["unknown"] and set(row["failed"]) <= {"budget"} and _num(m.get("cost")):
                if min_budget is None or m["cost"] < min_budget["cost"]:
                    min_budget = dict(cost=m["cost"], point=row["point"])
            if len(row["failed"])==1 and not row["unknown"]:
                name = row["failed"][0]
                if name in m.get("margin",{}) and m["witness"][name][1] in ("<=",">="):
                    gap = -m["margin"][name]
                    if name not in repair or gap < repair[name]["gap"]:
                        repair[name] = dict(gap=gap,point=row["point"],rule=m["witness"][name])
            if row["status"]!="pass":
                continue
            if "booking" in m and not m["booking"]["optimal"]:
                unproved += 1
            rows.append(row)
            pk = _point_key(row["point"],D)
            if not idx or pk in common:
                previous = common.get(pk,{})
                possible[pk] = dict(point=row["point"], worst=max(previous.get("worst",row["objective"]),
                                                                row["objective"]))
        common = possible
        rows.sort(key=lambda r:r["objective"])
        best = rows[0] if rows else None
        complete = visited==total and counts["unknown"]==0
        justified = complete and not unproved
        front, front_ok = _front(rows)
        reports[sid] = dict(versions=candidates, original_in_scenario=carry, total=total, visited=visited,
            counts={k:counts[k] for k in ("pass","fail","unknown")}, failed_checks=dict(fail),
            unknown_checks=dict(unknown), witnesses=examples, complete=complete, unproved_schedules=unproved,
            status=("optimal" if justified else "best_seen") if best else
                   ("infeasible" if complete else "undetermined"),
            top=rows[:keep], ties=sum(r["objective"]==best["objective"] for r in rows),
            nondominated=front[:frontier_limit], frontier_complete=bool(justified and front_ok and
                                                                   len(front)<=frontier_limit),
            least_cost_seen=min_budget, one_limit_repairs_seen=repair, change=_delta(base,best))
        if idx==0:
            base=best
    robust = min(common.values(),key=lambda r:r["worst"],default=None)
    return dict(goals=goals, scope="versions" if only_candidates else "product",
                scenarios=reports, common_points_seen=len(common), best_fixed_seen=robust,
                fully_ranked=all(r["status"] in ("optimal","infeasible") for r in reports.values()))
