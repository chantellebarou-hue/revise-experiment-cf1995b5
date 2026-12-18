"""Independent reconciliation and scientific checks for the final editable plan."""
from collections import Counter, defaultdict
import re
from plan import verify, estimable


def identifier(x):
    if isinstance(x, dict):
        return next((x[k] for k in ("id","candidate_id","version_id","plan_id","version") if k in x), None)
    return x if type(x) in (str,int) else None


def coverage(original, reviews):
    """Exactly once per version. Adapt composite IDs before calling."""
    def ids(data):
        return list(data) if isinstance(data,dict) else [identifier(x) for x in data]
    expected, got = ids(original), ids(reviews)
    if not expected or any(type(x) not in (int,str) or x=="" for x in expected+got):
        return ["unrecognized version ID; supply normalized version IDs"]
    errors = []
    if len(set(expected))!=len(expected):
        errors.append("input version IDs collide: use compound IDs")
    if Counter(expected)!=Counter(got):
        errors.append(f"version coverage: expected {expected}, got {got}")
    return errors


def located(item):
    """Syntactic locator only. Confirm identity and relevance against the original."""
    if isinstance(item,dict):
        if any(item.get(k) for k in ("locator","location","page","line","section","pointer","json_path","ptr","lines",
                                     "table","row","path")) and any(item.get(k) for k in
                                     ("source","file","document","source_id","url","path","filename")):
            return True
        item = " ".join(str(item.get(k,"")) for k in ("source","reference","ref","citation","url"))
    return isinstance(item,str) and bool(re.search(
        r"\$[.\[]|(?:^|\s)[#/][\w/]+|`\s*\w|第.{1,12}[页行节章条表]|(?:表|图|页|行)\s*\d|"
        r"(?:\bpp?\.?|\bpage|\bsec(?:tion)?|\bfig(?:ure)?|\btable|\bline|\brow|:L?)\s*[\dIVX]+|"
        r"\.(?:json|csv|pdf|md|txt)[#:/\[]\w",item,re.I))


def review_result(case, result):
    """Conservative checks on recognized fields only. Don't impose a new output format."""
    errors, notes = [], []
    original = next((case[k] for k in ("candidates","candidate_plans","versions")
                     if isinstance(case.get(k),(dict,list))), None)
    for field in ("version_review","candidate_reviews","candidate_audit","version_audit"):
        reviews = result.get(field)
        if original and isinstance(reviews,(list,dict)):
            for msg in coverage(original,reviews):
                dest = notes if "unrecognized" in msg or "collide" in msg else errors
                dest.append(field+": "+msg)
    ev = result.get("evidence")
    if isinstance(ev,list):
        for i,x in enumerate(ev):
            if not located(x):
                msg = f"evidence[{i}]: unresolved locator; check source index"
                (errors if isinstance(x,str) and len(x.split())>1 and
                 not any(k in result for k in ("sources","references","source_map")) else notes).append(msg)
    def walk(x, path):
        if isinstance(x,dict):
            for k,v in x.items():
                if type(v) in (float,int) and v<0 and (k in
                        ("total_cost","gross_cost","cost_yuan","pack_price","unit_price","amount_due") or
                        (path in ("$.cost_check","$.budget","$.costs") and k in ("total","cost","amount"))):
                    errors.append(path+"."+k+": negative gross cost; check accounting semantics")
                walk(v, path+"."+k)
        elif isinstance(x,list):
            for i,v in enumerate(x):
                walk(v,path+f"[{i}]")
    walk(result,"$")
    return errors, notes


def reconcile(row, model, *, totals=None):
    """Check an exported winner against independently reconstructed demand and calendar."""
    errors = []
    m = row["metrics"]
    if row.get("status") != "pass" or not row.get("checks") or any(
            v is not True for v in row["checks"].values()):
        errors.append("winner has unchecked constraints")
    if "bill" in model:
        ledger = m.get("ledger",{})
        if set(ledger)!=set(model["bill"]):
            errors.append("bill coverage")
        total = 0
        for k,(q,s,p,u,ref) in model["bill"].items():
            x = ledger.get(k,{})
            if any(type(v) is not int or v<0 for v in (q,s,p,u)) or p==0:
                errors.append(k+": invalid or unknown quantity/price")
                continue
            n = x.get("buys")
            if type(n) is not int or n<0 or s+n*p<q or (n and s+(n-1)*p>=q):
                errors.append(k+": nonminimal or insufficient order")
                continue
            expected = dict(need=q,stock=s,pack=p,price=u,left=s+n*p-q,amount=n*u,ref=ref)
            if any(x.get(a)!=b for a,b in expected.items()):
                errors.append(k+": ledger discrepancy")
            total += n*u
        if total!=m.get("cost"):
            errors.append("ledger sum differs from total")
    if "cap" in model:
        if model["cap"] is None or m.get("cost") is None or not 0<=m["cost"]<=model["cap"]:
            errors.append("outside budget or missing cap")
        elif model["cap"]-m["cost"]!=m.get("margin",{}).get("budget"):
            errors.append("budget slack mismatch")
    if "jobs" in model:
        slots = m.get("booking",{}).get("slots",{})
        errors.extend(verify(model["jobs"],model["windows"],model["horizon"],slots))
        if not slots or max(t[1] for t in slots.values())!=m.get("finish"):
            errors.append("finish differs from calendar")
    for name,value in (totals or {}).items():
        if name not in m or m[name]!=value:
            errors.append(f"independent {name}: expected {value}, found {m.get(name)}")
    return errors


def science(groups, comparisons, controls, requirements, *, holdout=(), minimum_holdout=0,
            required_controls=(), design=None, contrasts=None):
    """groups: {arm: independent IDs}. comparisons: {id: (A, B, paired, min_n)}.
    controls: {id: (risk, criterion, on_fail)}. requirements: {comparison: required IDs}.
    """
    errors = []
    used = set()
    for name,ids in groups.items():
        if not ids or len(ids)!=len(set(ids)) or any(x is None or x=="" for x in ids):
            errors.append(name+": empty or repeated independent IDs")
        used.update(ids)
    if set(holdout)&used or len(holdout)!=len(set(holdout)) or len(holdout)<minimum_holdout:
        errors.append("holdout leakage, duplication or shortage")
    if not comparisons:
        errors.append("no primary comparison")
    needed = set(required_controls)
    for name,(a,b,paired,n) in comparisons.items():
        x,y = set(groups.get(a,[])),set(groups.get(b,[]))
        if type(n) is not int or n<=0 or a==b or min(len(x),len(y))<n:
            errors.append(name+": missing arm or insufficient independent n")
        if (paired and x!=y) or (not paired and x&y):
            errors.append(name+": incorrect pairing/independence")
        if name not in requirements:
            errors.append(name+": missing control assessment")
        needed.update(requirements.get(name,[]))
        if design is not None and (not contrasts or name not in contrasts or
                                   not estimable(design,contrasts[name])):
            errors.append(name+": unresolved or confounded contrast")
    for k in sorted(needed):
        spec = controls.get(k)
        if not isinstance(spec,(tuple,list)) or len(spec)!=3 or any(
                v is None or not str(v).strip() for v in spec):
            errors.append(k+": missing control, risk, acceptance or failure branch")
    return errors


def batches(rows, expected, *, capacity, per_batch, keep_together=True):
    """rows: (batch, unit ID or control tag, count). expected excludes per-batch controls."""
    errors, quantities, blocks, positions = [], Counter(), defaultdict(Counter), defaultdict(set)
    if set(expected)&set(per_batch):
        raise ValueError("control tags collide with samples")
    for b,u,q in rows:
        if type(q) is not int or q<1:
            raise ValueError("expected positive integer occupancy")
        blocks[b][u] += q
        if u not in per_batch:
            quantities[u] += q
            positions[u].add(b)
    if quantities!=Counter(expected):
        errors.append("unit/reading coverage")
    for b,line in blocks.items():
        if sum(line.values())>capacity:
            errors.append(str(b)+": capacity exceeded")
        for k,n in per_batch.items():
            if line[k]!=n:
                errors.append(str(b)+": wrong count for "+str(k))
    if keep_together and any(len(v)>1 for v in positions.values()):
        errors.append("split indivisible unit")
    return errors
