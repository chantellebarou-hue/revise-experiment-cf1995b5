"""Offline regression and differential checks. No network or official cases."""
from itertools import product
from pathlib import Path
from random import Random
import unittest

from plan import assess, search, book, verify, purchase, estimable, ceildiv
from contract import validate, load
from demo import run
from demo import adapter
from engine import solve
from audit import reconcile, batches, science, coverage, located
from copy import deepcopy
from evidence import check


def oracle(jobs, windows, horizon):
    """Independent tiny-grid oracle, using occupied tick sets rather than interval tests."""
    free = {r: set(range(a, b)) for r, ((a, b),) in windows.items()}
    best = None
    for times in product(range(horizon), repeat=len(jobs)):
        start = dict(zip(jobs, times))
        end = {k: start[k]+v["d"] for k, v in jobs.items()}
        used = {r: set() for r in free}
        for k, j in jobs.items():
            ticks = set(range(start[k], end[k]))
            if (end[k] > j.get("latest", horizon) or start[k] < j.get("earliest", 0) or
                    any(end[p] > start[k] for p in j["after"]) or
                    any(ticks - free[r] or ticks & used[r] for r in j["uses"])):
                break
            for r in j["uses"]:
                used[r].update(ticks)
        else:
            finish = max(end.values())
            if best is None or finish < best:
                best = finish
    return best


class Check(unittest.TestCase):
    def test_tiny_grids(self):
        rng = Random(418)
        for i in range(200):
            horizon = rng.randint(3, 6)
            windows = {"a": [[rng.randrange(2), horizon]], "b": [[0, horizon-rng.randrange(2)]]}
            jobs = {}
            for j in "xyz":
                jobs[j] = dict(d=rng.randint(1, 2), after=[p for p in jobs if rng.random() < .25],
                               uses=[r for r in windows if rng.random() < .55],
                               earliest=rng.randrange(2), latest=horizon-rng.randrange(2))
            verdict = book(jobs, windows, horizon)
            expected = oracle(jobs, windows, horizon)
            self.assertIs(verdict["ok"], expected is not None, (i, jobs, windows))
            self.assertEqual(verdict["finish"],expected)
            self.assertEqual(verdict["optimal"],verdict["ok"])
            if verdict["ok"]:
                self.assertFalse(verify(jobs, windows, horizon, verdict["slots"]))

    def test_backtrack(self):
        j = {"a": dict(d=2, uses=["M"]), "b": dict(d=1, uses=["M"], starts=[0])}
        w = {"M": [[0, 3]]}
        self.assertIsNone(book(j, w, 3, limit=1)["ok"])
        self.assertEqual(book(j, w, 3)["slots"], {"a": [1, 3], "b": [0, 1]})
        self.assertTrue(verify(j, w, 3, {"a": [0, 2], "b": [0, 1]}))
        self.assertIs(book(j, {"M": [[0, 1], [2, 3]]}, 3)["ok"], False)
        with self.assertRaises(ValueError):
            book({"a": dict(d=1, after=["a"])}, {}, 3)

    def test_packs(self):
        for n, s, p in product(range(18), range(6), range(1, 6)):
            x = purchase(n, s, p, 9)
            self.assertEqual(x["amount"], 9*min(k for k in range(19) if k*p+s >= n))
            self.assertEqual(x["left"], x["buys"]*p+s-n)
        with self.assertRaises(ValueError):
            ceildiv(1, 0)

    def test_confounding(self):
        x = [[1, 0, 0], [1, 1, 1]]
        self.assertFalse(estimable(x*3, [0, 1, 0]))
        self.assertTrue(estimable(x + [[1, 0, 1]], [0, 1, 0]))
        self.assertTrue(estimable(x, [0, 1, 1]))

    def test_unknown(self):
        d = {"x": [1, 3]}
        f = lambda p: ({}, {"time": None if p["x"] == 3 else False})
        key = lambda r: (0,)
        self.assertEqual(assess({}, d, f)["status"], "unknown")
        self.assertEqual(set(assess({"x": 2}, d, f)["failed"]), {"domain:x", "time"})
        self.assertEqual(search(d, f, key)["status"], "undetermined")
        self.assertFalse(search(d, f, key, limit=1)["exhaustive"])
        self.assertEqual(search(d, lambda p: ({}, {"a": True}), key)["best_ties_seen"], 2)
        with self.assertRaises(ValueError):
            search(d, lambda p: ({}, {"a": "maybe"}), key)

    def test_case_contract(self):
        c = {"case_id": "k", "output_contract": {"properties": {
            "case_id": {}, "items": {"type": "array", "minItems": 1, "items": {
                "type": "object", "required": ["cost"], "properties": {
                    "cost": {"type": "integer", "minimum": 0}}}}}}}
        self.assertFalse(validate(c, {"case_id": "k", "items": [{"cost": 0}]})[0])
        self.assertEqual(len(validate(c, {"case_id": "wrong", "items": [{}, {"cost": -1}]})[0]), 3)
        for fields in (["amount"], {"fields": [{"name": "amount"}]}, {"amount": "cost"}):
            self.assertTrue(validate(dict(c, output_contract=fields), {"case_id": "k"})[0])

    def test_replan(self):
        c = load(Path(__file__).resolve().parents[1] / "examples" / "optics.json")
        result = run(c)["scenarios"]
        base, new = result["initial"], result["revised"]
        self.assertEqual([v["status"] for v in base["versions"].values()], ["fail", "fail", "pass"])
        self.assertTrue(all(v["status"] == "fail" for v in new["versions"].values()))
        for data, n, count, cost, end in [(base, 4, 2, 107, 32), (new, 3, 1, 82, 28)]:
            s = data
            self.assertTrue(s["complete"])
            self.assertEqual((s["visited"], s["counts"]["pass"]), (6, count))
            chosen = s["top"][0]
            self.assertEqual(chosen["point"], {"n": n, "reads": 1})
            self.assertEqual(chosen["metrics"]["cost"], cost)
            self.assertEqual(chosen["metrics"]["booking"]["finish"], end)
        c["scenarios"]["revised"]["cap"] = 81
        self.assertEqual(run(c)["scenarios"]["revised"]["status"], "infeasible")


class Revision(unittest.TestCase):
    def setUp(self):
        self.c = load(Path(__file__).resolve().parents[1]/"examples"/"optics.json")

    def test_release_and_bound(self):
        j = {"a":dict(d=2,uses=["M"]), "b":dict(d=1,uses=["M"]),
             "c":dict(d=5,uses=["S"],after=["b"])}
        w = {m:[[0,8]] for m in ("M","S")}
        verdict = book(j,w,8)
        self.assertEqual(verdict["finish"],6)
        self.assertTrue(verdict["optimal"])
        self.assertFalse(book(j,w,5)["ok"])
        cut = book(j,w,8,limit=5)
        self.assertTrue(cut["ok"])
        self.assertFalse(cut["optimal"])

    def test_wrong_result(self):
        case = dict(case_id="local",candidates={"a":{},"b":{},"c":{}},
                    output_contract=["version_review","cost_check","evidence"])
        valid = dict(case_id="local",version_review=[dict(id=k) for k in "abc"],
                     cost_check=dict(total=8),evidence=["source.pdf p.3"])
        self.assertFalse(validate(case,valid)[0])
        for change in (dict(version_review=valid["version_review"][:1]*3),
                       dict(cost_check=dict(total=-999)),dict(evidence=["no locator"])):
            self.assertTrue(validate(case,dict(valid,**change))[0])
        self.assertTrue(coverage(["a","a"],["a","a"]))
        self.assertTrue(located(dict(file="sheet.csv",row=3)))

    def test_source_anchors(self):
        folder=Path(__file__).resolve().parents[1]/"examples"
        inputs={"C":dict(file="optics.json",ptr="/scenarios/revised/cap",value=88,claim="new cap"),
                "T":dict(file="optics.json",lines=[2,2],quote="illustrative-optics",claim="case id")}
        self.assertEqual(check(folder,inputs)["matched"],["C","T"])
        self.assertTrue(all(located(item) for item in inputs.values()))
        inputs["C"]["value"]=99
        inputs["T"]["quote"]="not present"
        self.assertEqual(len(check(folder,inputs)["errors"]),2)

    def test_combined_failures(self):
        self.c["versions"]["bad"]=dict(n=5,reads=1)
        r = run(self.c)["scenarios"]["revised"]["versions"]["bad"]
        self.assertEqual(set(r["failed"]), {"budget","calendar","domain:n"})
        self.assertEqual(r["metrics"]["margin"]["budget"],-44)

    def test_bounds(self):
        model = run(self.c)
        self.assertEqual(model["common_points_seen"],1)
        self.assertEqual(model["best_fixed_seen"]["point"],dict(n=3,reads=1))
        self.assertEqual(len(model["scenarios"]["initial"]["nondominated"]),2)
        alt = run(self.c, only_candidates=True)
        self.assertEqual(alt["scenarios"]["revised"]["status"],"infeasible")
        self.assertIsNone(alt["best_fixed_seen"])
        for value in (81,82,83):
            self.c["scenarios"]["revised"]["cap"]=value
            s=run(self.c)["scenarios"]["revised"]
            self.assertEqual(s["least_cost_seen"]["cost"],82)
            self.assertEqual(bool(s["top"]),value>=82)
            if value==81:
                self.assertEqual(s["one_limit_repairs_seen"]["budget"]["gap"],1)
        self.c["scenarios"]["revised"]["meter"]=[[5,24]]
        self.assertEqual(run(self.c)["scenarios"]["revised"]["status"],"infeasible")

    def test_missing(self):
        for k in ("meter","cap"):
            c=deepcopy(self.c)
            c["scenarios"]["revised"][k]=None
            self.assertEqual(run(c)["scenarios"]["revised"]["status"],"undetermined")
        self.assertFalse(run(self.c,limit=1)["fully_ranked"])
        self.c["scenarios"]["initial"]["meter"]=[]
        self.assertEqual(run(self.c)["scenarios"]["initial"]["status"],"infeasible")

    def test_independent_reconciliation(self):
        r=run(self.c)["scenarios"]["initial"]["top"][0]
        model=adapter(self.c)(r["point"],self.c["scenarios"]["initial"])
        self.assertFalse(reconcile(r,model))
        for field in ("buys","left","price","amount"):
            bad=deepcopy(r)
            bad["metrics"]["ledger"]["panel"][field]+=1
            self.assertTrue(reconcile(bad,model))
        r["metrics"]["booking"]["slots"]["read"][0]=4
        self.assertTrue(reconcile(r,model))

    def test_experimental_units(self):
        args=dict(groups={"a":[1,2],"b":[1,2]},comparisons={"delta":("a","b",True,2)},
                  controls={"c":("drift","in tolerance","block")},requirements={"delta":["c"]},
                  holdout=[3],minimum_holdout=1)
        self.assertFalse(science(**args))
        for bad in (dict(controls={}),dict(holdout=[2]),dict(groups={"a":[1,2],"b":[2,3]}),
                    dict(design=[[1,0,0],[1,1,1]],contrasts={"delta":[0,1,0]})):
            self.assertTrue(science(**dict(args,**bad)))
        rows=[(1,"x",2),(1,"blank",1)]
        for items,ok in ((rows,True),(rows[:1],False),(rows+[(2,"x",1)],False)):
            self.assertEqual(not batches(items,{"x":2},capacity=3,per_batch={"blank":1}),ok)

    def test_scenario_oracle(self):
        rng=Random(812)
        for _ in range(80):
            # Two different cost and benefit surfaces on a small independent grid.
            scenarios={str(k):(rng.randrange(3,28),rng.randrange(1,6)) for k in range(2)}
            def make(p,s):
                x,y=p["x"],p["y"]
                return dict(metrics=dict(cost=s[1]*x+y*y,benefit=x*y),cap=s[0],
                            sources={"cap":"local#1"},rules={"bound":(x+y,"<=",7,"unit","local#2")})
            result=solve({"x":[1,2,3,4],"y":[1,2,3,4]}, {},scenarios,make,["-benefit","+cost"])
            feasible=[]
            for k,(cap,rate) in scenarios.items():
                valid={(i,j):(-i*j,rate*i+j*j) for i,j in product(range(1,5),repeat=2)
                       if rate*i+j*j<=cap and i+j<=7}
                feasible.append(valid)
                rep=result["scenarios"][k]
                self.assertEqual(rep["counts"]["pass"],len(valid))
                frontier={v for v in valid.values() if not any(
                    a<=v[0] and b<=v[1] and (a,b)!=v for a,b in valid.values())}
                self.assertEqual(frontier,{tuple(r["objective"]) for r in rep["nondominated"]})
                if valid:
                    self.assertEqual(rep["top"][0]["objective"],list(min(valid.values())))
            shared=set(feasible[0])&set(feasible[1])
            self.assertEqual(len(shared),result["common_points_seen"])
            if shared:
                self.assertEqual(result["best_fixed_seen"]["worst"],
                                 list(min(max(f[p] for f in feasible) for p in shared)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
