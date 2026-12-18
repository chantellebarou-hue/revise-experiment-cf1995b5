"""Offline regression and differential checks. No network or official cases."""
from itertools import product
from pathlib import Path
from random import Random
import unittest

from plan import assess, search, book, verify, purchase, estimable, ceildiv
from contract import validate, load
from demo import run, inspect_saved, EXAMPLE
from audit import recheck
import json, tempfile
from itertools import permutations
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

    def test_candidate_survival(self):
        c=load(EXAMPLE)
        for ns,rs in product(permutations(c["domains"]["n"]),permutations(c["domains"]["reads"])):
            c["domains"]=dict(n=ns,reads=rs)
            for budget in range(7):
                s=run(c,limit=budget)["scenarios"]["initial"]
                self.assertEqual(s["point"],dict(n=4,reads=1))
                self.assertEqual(s["visited"],min(6,3+budget))
                self.assertEqual(s["resolved"],budget>=3)

    def test_infeasible_and_missing(self):
        c=load(EXAMPLE)
        c["versions"]["invalid"]=dict(n=5,reads=1)
        s=run(c)["scenarios"]["revised"]
        self.assertEqual(set(s["versions"]["invalid"]["failed"]),{"domain:n","budget","calendar"})
        self.assertEqual(s["versions"]["invalid"]["metrics"]["cost"]-88,44)
        for money,state in [(81,"infeasible"),(82,"feasible"),(None,"undetermined")]:
            c["scenarios"]["revised"]["cap"]=money
            self.assertEqual(run(c)["scenarios"]["revised"]["status"],state)
        c["scenarios"]["revised"].update(cap=88,meter=[[5,24]])
        self.assertEqual(run(c)["scenarios"]["revised"]["status"],"infeasible")

    def test_recheck_saved(self):
        c=load(EXAMPLE)
        r=run(c)
        required={k+"."+v for k in c["scenarios"] for v in
                 ("versions","controls","units","n.A","n.B","cost","packs","budget","schedule")}
        with tempfile.TemporaryDirectory() as tmp:
            source,target=Path(tmp)/"case.json",Path(tmp)/"result.json"
            def review(inputs,outputs,checks=required):
                source.write_text(json.dumps(inputs),encoding="utf8")
                target.write_text(json.dumps(outputs),encoding="utf8")
                before=target.read_bytes()
                a=recheck(source,target,inspect_saved,checks)
                self.assertEqual(target.read_bytes(),before)
                return a["verified"]
            self.assertTrue(review(c,r))
            self.assertFalse(review(c,r,required|{"missing"}))
            self.assertFalse(review(dict(c,min_per_group=5),r))
            for bad in ("controls","cost","packs","slot","n","version","replicate"):
                d=deepcopy(r)
                s=d["scenarios"]["revised"]
                if bad=="controls": s["order"].pop()
                if bad=="cost": s["cost"]=1000
                if bad=="packs": s["packs"]+=1
                if bad=="slot": s["slots"]["measure"][0]-=1
                if bad=="n": s["point"]["n"]=2
                if bad=="version": del s["versions"]["v1"]
                if bad=="replicate": s["order"][2]=s["order"][1]
                self.assertFalse(review(c,d),bad)

    def test_flags_do_not_prove_validity(self):
        row=dict(point={"n":4},metrics=dict(margin={"minimum":1}),checks={"minimum":True},status="pass")
        model=dict(point={"n":4},rules={"minimum":[4,">=",3]},domains={"n":[3,4]})
        self.assertFalse(reconcile(row,model))
        self.assertTrue(reconcile(row,dict(model,rules={"minimum":[4,">=",5]})))
        self.assertTrue(reconcile(row,dict(model,rules={"minimum":[4,">=",4]})))
        self.assertTrue(reconcile(dict(row,point={"n":2}),model))
        self.assertTrue(reconcile(dict(row,checks={"budget":True}),model))


if __name__=="__main__":
    unittest.main(verbosity=2)

