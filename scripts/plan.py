"""Finite experimental design helpers. All rules, domains and priorities come from the caller."""
from collections import Counter
from fractions import Fraction
from itertools import product
from math import prod, isfinite
from numbers import Real


def ceildiv(n, size):
    if type(n) is not int or type(size) is not int or n < 0 or size < 1:
        raise ValueError("use nonnegative integer units and a positive pack/batch size")
    return (n + size - 1) // size


def purchase(need, stock, pack, price):
    """Integer counts and minor currency units, with existing stock consumed first."""
    if any(type(x) is not int or x < 0 for x in (need, stock, price)):
        raise ValueError("use integer counts and integer price per pack")
    count = ceildiv(max(0, need - stock), pack)
    return dict(need=need, stock=stock, pack=pack, buys=count, price=price,
                left=stock + pack * count - need, amount=price * count)


def rank(rows):
    """Exact rank for small design matrices, not a conditioning or power test."""
    a = [[Fraction(str(x)) for x in row] for row in rows]
    if not a or not a[0] or any(len(r) != len(a[0]) for r in a):
        raise ValueError("expected nonempty rectangular matrix")
    i = 0
    for j in range(len(a[0])):
        p = next((k for k in range(i, len(a)) if a[k][j]), None)
        if p is None:
            continue
        a[i], a[p] = a[p], a[i]
        for k in range(i + 1, len(a)):
            if a[k][j]:
                f = a[k][j] / a[i][j]
                a[k] = [x - f*y for x, y in zip(a[k], a[i])]
        i += 1
    return i


def estimable(X, contrast):
    """Is the coefficient contrast in the row space of X? Rows are independent units."""
    X = list(X)
    contrast = list(contrast)
    if not any(Fraction(str(x)) for x in contrast):
        raise ValueError("null contrast")
    return rank(X) == rank(X + [contrast])


def _check_domains(domains):
    vals = {}
    for k, v in domains.items():
        if not isinstance(k, str) or not isinstance(v, (list, tuple, range)) or not v:
            raise ValueError("nonempty ordered domain needed for " + str(k))
        if len(v) != len(set(v)) or any(x is None or isinstance(x, bool) != isinstance(v[0], bool)
                                       or isinstance(x, float) and not isfinite(x) for x in v):
            raise ValueError("duplicate or non-finite domain value for " + k)
        vals[k] = v
    return vals


def assess(point, domains, evaluate):
    """Never clip an original candidate. Return every failed and undecidable hard check."""
    missing = [k for k in domains if point.get(k) is None]
    bad = [k for k, vs in domains.items() if k not in missing and
           (point[k] not in vs or isinstance(point[k], bool) != isinstance(vs[0], bool))]
    try:
        metrics, checks = evaluate(dict(point))
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError) as e:
        if not bad and not missing:
            raise
        metrics, checks = {"evaluation_error": str(e)}, {"dependent_rules": None}
    if not isinstance(metrics, dict) or not isinstance(checks, dict) or not checks:
        raise ValueError("evaluate must return (metrics_dict, nonempty_hard_checks_dict)")
    if any(type(v) is not bool and v is not None for v in checks.values()):
        raise ValueError("hard checks must be True, False or None")
    checks = {**checks, **{"domain:"+k: False for k in bad}, **{"missing:"+k: None for k in missing}}
    failed = [k for k, v in checks.items() if v is False]
    unknown = [k for k, v in checks.items() if v is None]
    return dict(point=point, status="fail" if failed else "unknown" if unknown else "pass",
                failed=failed, unknown=unknown, metrics=metrics, checks=checks)


def search(domains, evaluate, key, *, seeds=(), keep=3, limit=50000):
    """Review the known designs first, then at most limit additional combinations."""
    domains = _check_domains(domains)
    if keep < 1 or limit < 0:
        raise ValueError("positive keep and nonnegative limit required")
    size = prod(map(len, domains.values()))
    counts, failures, unknowns = Counter(), Counter(), Counter()
    examples, winners = {}, []
    best, ties, visited = None, 0, 0
    known = set()
    def points():
        for p in seeds:
            if set(p)-domains.keys():
                raise ValueError("map fixed fields before seeding")
            if any(p.get(k) not in vs or isinstance(p[k],bool)!=isinstance(vs[0],bool)
                   for k,vs in domains.items()):
                continue
            values = tuple(p[k] for k in domains)
            if values not in known:
                known.add(values)
                yield values
        for values in product(*domains.values()):
            if visited-len(known) >= limit:
                return
            if values not in known:
                yield values
    for values in points():
        row = assess(dict(zip(domains, values)), domains, evaluate)
        visited += 1
        counts[row["status"]] += 1
        failures.update(row["failed"])
        unknowns.update(row["unknown"])
        if row["status"] != "pass":
            for k in row["failed"] + row["unknown"]:
                examples.setdefault(k, row["point"])
            continue
        score = tuple(key(row))
        if not score or any(isinstance(x, Real) and not isfinite(x) for x in score):
            raise ValueError("give an explicit, finite lexicographic objective")
        row["objective"] = list(score)
        if best is None or score < best:
            best, ties = score, 1
        elif score == best:
            ties += 1
        if len(winners) < keep or score < tuple(winners[-1]["objective"]):
            winners.append(row)
            winners.sort(key=lambda r: r["objective"])
            del winners[keep:]
    complete = visited == size and counts["unknown"] == 0
    return dict(total=size, visited=visited, seeded=len(known), exhaustive=visited == size, resolved=complete,
                counts={s: counts[s] for s in ("pass", "fail", "unknown")},
                failed_checks=dict(failures), unknown_checks=dict(unknowns), witnesses=examples,
                best_ties_seen=ties, top=winners,
                status="feasible" if winners else "infeasible" if complete else "undetermined")


def _validate_jobs(jobs, windows, horizon):
    def tick(t):
        return type(t) is int and t >= 0
    if not jobs or not tick(horizon) or horizon == 0:
        raise ValueError("positive horizon and nonempty jobs required")
    for res, intervals in windows.items():
        for a, b in intervals:
            if not tick(a) or not tick(b) or b <= a:
                raise ValueError("invalid calendar for " + res)
    for k, job in jobs.items():
        extra = set(job) - {"d", "uses", "after", "earliest", "latest", "starts"}
        if extra:
            raise ValueError(f"unsupported constraints for {k}: {extra}")
        if not tick(job["d"]) or job["d"] == 0:
            raise ValueError("duration must be positive")
        if any(not tick(t) for t in [job.get("earliest", 0), job.get("latest", horizon),
                                      *job.get("starts", [])]):
            raise ValueError("invalid time for " + k)
        for field, source in [("after", jobs), ("uses", windows)]:
            v = job.get(field, [])
            if not isinstance(v, (tuple, list)) or len(v) != len(set(v)) or set(v)-source.keys():
                raise ValueError(f"check {field} for {k}: {v}")
    order = []
    while len(order) < len(jobs):
        ready = [k for k, j in jobs.items() if k not in order and
                 set(j.get("after", ())).issubset(order)]
        if not ready:
            raise ValueError("dependency cycle")
        order.append(min(ready, key=lambda k: (jobs[k].get("latest", horizon),
                                               -len(jobs[k].get("uses", [])), k)))
    return order


def verify(jobs, windows, horizon, slots):
    """Independently check proposed half-open slots {job: [start, end]}."""
    _validate_jobs(jobs, windows, horizon)
    errors, used = [], {r: [] for r in windows}
    if set(slots) != set(jobs):
        return ["job set differs: " + str(sorted(set(slots) ^ set(jobs)))]
    for k, j in jobs.items():
        s, e = slots[k]
        if (type(s) is not int or type(e) is not int or e-s != j["d"] or
                s < j.get("earliest", 0) or e > min(j.get("latest", horizon), horizon) or
                ("starts" in j and s not in j["starts"])):
            errors.append(k + ": time/duration")
        for p in j.get("after", []):
            if slots[p][1] > s:
                errors.append(f"{k}: precedes end of {p}")
        for r in j.get("uses", []):
            if not any(a <= s and e <= b for a, b in windows[r]):
                errors.append(f"{k}: outside {r}")
            used[r].append((s, e, k))
    for r, spans in used.items():
        spans.sort()
        for (_, end, k), (start, _, other) in zip(spans, spans[1:]):
            if end > start:
                errors.append(f"{r}: overlap {k}/{other}")
    return errors


def _feasible(jobs, windows, horizon, limit):
    """Assign all legal integer starts in a fixed topological order, with backtracking."""
    order = _validate_jobs(jobs, windows, horizon)
    if limit < 1:
        raise ValueError("limit must be positive")
    busy = {r: [] for r in windows}
    nodes, slots = 0, {}
    latest = {k: min(horizon, j.get("latest", horizon)) - j["d"] for k, j in jobs.items()}
    for k in reversed(order):
        j = jobs[k]
        for r in j.get("uses", []):
            latest[k] = min(latest[k], max((b-j["d"] for a,b in windows[r]
                                              if b-a >= j["d"]), default=-1))
        if latest[k] < j.get("earliest", 0):
            return dict(ok=False, nodes=0, slots={}, finish=None)
        for p in j.get("after", []):
            latest[p] = min(latest[p], latest[k]-jobs[p]["d"])

    def visit(i):
        nonlocal nodes
        if i == len(order):
            return True
        k = order[i]
        j = jobs[k]
        uses = j.get("uses", [])
        lo = max([j.get("earliest", 0)] + [slots[p][1] for p in j.get("after", [])])
        hi = latest[k]
        for r in uses:
            lo = max(lo, min(a for a,b in windows[r] if b-a >= j["d"]))
        starts = sorted(set(j["starts"])) if "starts" in j else range(lo, hi + 1)
        for s in starts:
            if nodes >= limit:
                return None
            nodes += 1
            if not lo <= s <= hi:
                continue
            e = s + j["d"]
            if any(not any(a <= s and e <= b for a, b in windows[r]) or
                   any(a < e and s < b for a, b in busy[r]) for r in uses):
                continue
            slots[k] = [s, e]
            for r in uses:
                busy[r].append((s, e))
            found = visit(i+1)
            if found:
                return True
            del slots[k]
            for r in uses:
                busy[r].pop()
            if found is None:
                return None
        return False

    found = visit(0)
    if found and verify(jobs, windows, horizon, slots):
        raise RuntimeError("inconsistent schedule")
    return dict(ok=found, nodes=nodes, slots=slots,
                finish=max((e for s, e in slots.values()), default=None))


def book(jobs, windows, horizon, *, limit=30000, minimize=True):
    """Minimize makespan by monotone horizon search. Preserve a witness on cutoff."""
    best = _feasible(jobs, windows, horizon, limit)
    nodes = best["nodes"]
    lb = max([max(j["d"] + j.get("earliest", 0) for j in jobs.values())] +
             [sum(j["d"] for j in jobs.values() if r in j.get("uses", ())) for r in windows])
    while minimize and best["ok"] and lb < best["finish"] and nodes < limit:
        mid = (lb + best["finish"] - 1) // 2
        trial = _feasible(jobs, windows, mid, limit-nodes)
        nodes += trial["nodes"]
        if trial["ok"] is None:
            break
        if trial["ok"]:
            best = trial
        else:
            lb = mid + 1
    best.update(nodes=nodes, lower_bound=lb, optimal=bool(best["ok"] and best["finish"] == lb))
    return best
