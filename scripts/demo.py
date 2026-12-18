"""Runnable adapter for synthetic optics, including independent verification."""
from pathlib import Path
import json
import sys
from engine import solve
from audit import reconcile, science, batches
from contract import load


def adapter(c):
    def make(p, s):
        n, r = p["n"], p["reads"]
        panels = len(c["groups"])*n
        count = panels*r+len(c["controls"])
        minutes = c["setup_min"]+c["min_per_read"]*count
        H = c["shift_min"]
        return dict(
            metrics=dict(units=panels, observations=count, minutes=minutes),
            rules={"minimum":[n,">=",c["min_per_group"],"panels/arm","$.min_per_group"]},
            contrasts={"AB":[[[1,i] for i in (0,1) for _ in range(n)], [0,1], "$.groups"]},
            bill={"panel":[panels,0,c["per_pack"],c["pack_cost"],"$.pack_cost"],
                  "fixed":[1,0,1,c["setup_cost"],"$.setup_cost"],
                  "meter":[minutes,0,1,c["cost_per_meter_min"],"$.cost_per_meter_min"]},
            cap=s["cap"], horizon=H,
            jobs={"prep":dict(d=c["prep_min"],uses=["staff"]),
                  "read":dict(d=minutes,uses=["staff","meter"],after=["prep"]),
                  "close":dict(d=c["close_min"],uses=["staff"],after=["read"])},
            windows={"meter":s["meter"], "staff":[[0,H]]},
            sources={"cap":"$.scenarios.*.cap","calendar":"$.scenarios.*.meter + $.shift_min"})
    return make


def run(c, **options):
    make = adapter(c)
    report = solve(c["domains"],c["versions"],c["scenarios"],make,
                   ["-n","-reads","+cost"], **options)
    report.update(case_id=c["case_id"], example_only=True)
    for sid, trial in report["scenarios"].items():
        if not trial["top"]:
            continue
        winner = trial["top"][0]
        p = winner["point"]
        arms = {a:[a+str(i+1) for i in range(p["n"])] for a in c["groups"]}
        qc = {k:1 for k in c["controls"]}
        expected = {u:p["reads"] for group in arms.values() for u in group}
        rows = [(1,k,v) for k,v in {**expected,**qc}.items()]
        count = sum(q for _,_,q in rows)
        packs = -(-len(expected)//c["per_pack"])
        minutes = count*c["min_per_read"]+c["setup_min"]
        price = packs*c["pack_cost"]+c["setup_cost"]+minutes*c["cost_per_meter_min"]
        errors = reconcile(winner,make(p,c["scenarios"][sid]),
                           totals=dict(observations=count, units=len(expected), cost=price))
        errors += batches(rows, expected, capacity=count, per_batch=qc)
        errors += science(arms,{"AB":("A","B",False,c["min_per_group"])},
                          {k:(k,"pending certified tolerance","quarantine run") for k in qc},
                          {"AB":list(qc)})
        trial["check"] = dict(errors=errors, independent_cost=price, observations=count,
                              readiness="pending calibration, tolerances and actual booking")
        if errors:
            raise ValueError(errors)
    return report


if __name__=="__main__":
    default = Path(__file__).resolve().parents[1]/"examples"/"optics.json"
    print(json.dumps(run(load(sys.argv[1] if len(sys.argv)>1 else default)),indent=2))
