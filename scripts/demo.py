"""Synthetic two-arm teaching exercise. Run this file or import run() and inspect_saved()."""
import json
from pathlib import Path
from plan import assess, purchase, book, search
from contract import load
from collections import Counter
from audit import coverage

EXAMPLE = Path(__file__).resolve().parents[1]/"examples"/"optics.json"


def run(c, limit=50000):
    reports = {}
    for sid,s in c["scenarios"].items():
        def calc(p):
            units=len(c["groups"])*p["n"]
            reads=units*p["reads"]+len(c["controls"])
            minutes=c["setup_min"]+c["min_per_read"]*reads
            bill=purchase(units,0,c["per_pack"],c["pack_cost"])
            cost=c["setup_cost"]+bill["amount"]+minutes*c["cost_per_meter_min"]
            jobs={"prep":dict(d=c["prep_min"],uses=["P"]),
                  "measure":dict(d=minutes,uses=["M","P"],after=["prep"]),
                  "close":dict(d=c["close_min"],uses=["P"],after=["measure"])}
            H=c["shift_min"]
            booking=book(jobs,{"P":[[0,H]],"M":s["meter"]},H) if s["meter"] is not None else {"ok":None}
            return (dict(cost=cost,booking=booking,minutes=minutes,reads=reads,packs=bill["buys"]),
                    dict(minimum=p["n"]>=c["min_per_group"],calendar=booking["ok"],
                         budget=None if s["cap"] is None else cost<=s["cap"]))

        def priority(r):
            return (-r["point"]["n"],-r["point"]["reads"],r["metrics"]["cost"])
        versions={k:assess(p,c["domains"],calc) for k,p in c["versions"].items()}
        result=search(c["domains"],calc,priority,seeds=c["versions"].values(),limit=limit)
        row=dict(status=result["status"],resolved=result["resolved"],visited=result["visited"],
                 feasible_seen=result["counts"]["pass"],versions=versions)
        if result["top"]:
            best=result["top"][0]
            p=best["point"]
            sequence=[g+str(i+1) for i in range(p["n"]) for g in
                      (c["groups"] if i%2==0 else c["groups"][::-1]) for _ in range(p["reads"])]
            row.update(point=p,cost=best["metrics"]["cost"],packs=best["metrics"]["packs"],
                       slots=best["metrics"]["booking"]["slots"],
                       order=[c["controls"][0],*sequence,c["controls"][1]])
        reports[sid]=row
    return dict(case_id=c["case_id"],example_only=True,scenarios=reports)


def inspect_saved(c,r):
    """No call to search, calc, purchase or book. Derive demand from exported read IDs."""
    tests={"scenario_ids":(sorted(r["scenarios"]),"==",sorted(c["scenarios"]),"/scenarios")}
    for sid,s in c["scenarios"].items():
        d=r["scenarios"][sid]
        def check(k,v,op,expected,ref):
            tests[sid+"."+k]=(v,op,expected,ref)
        check("versions",coverage(c["versions"],d["versions"]),"==",[],"/versions")
        if "point" not in d:
            check("adjudicate",None,"==",True,"manual infeasibility review needed")
            continue
        p=d["point"]
        for k,vs in c["domains"].items():
            check("domain."+k,p[k],"in",vs,"/domains/"+k)
        raw=d["order"]
        check("controls",[raw[0],raw[-1]],"==",c["controls"],"/controls")
        counts=Counter(raw[1:-1])
        expected={g+str(i+1):p["reads"] for g in c["groups"] for i in range(p["n"])}
        check("units",dict(counts),"==",expected,"unit list by arm")
        for g in c["groups"]:
            check("n."+g,sum(k.startswith(g) for k in counts),">=",c["min_per_group"],"/min_per_group")
        packs=0
        while packs*c["per_pack"]<len(counts):
            packs+=1
        check("packs",d["packs"],"==",packs,"unique panels vs pack size")
        minutes=c["setup_min"]+sum(c["min_per_read"] for _ in raw)
        total=packs*c["pack_cost"]+c["cost_per_meter_min"]*minutes+c["setup_cost"]
        check("cost",d["cost"],"==",total,"independent total")
        check("budget",total,"<=",s["cap"],sid+"/cap")
        prep,measure,close=[d["slots"][j] for j in ("prep","measure","close")]
        timing=(0<=prep[0]<prep[1]<=measure[0]<measure[1]<=close[0]<close[1]<=c["shift_min"]
                and prep[1]-prep[0]==c["prep_min"] and close[1]-close[0]==c["close_min"]
                and measure[1]-measure[0]==minutes and
                any(a<=measure[0] and measure[1]<=b for a,b in s["meter"]))
        check("schedule",timing,"==",True,"durations, precedence and windows")
    return tests


if __name__=="__main__":
    print(json.dumps(run(load(EXAMPLE)),indent=2,ensure_ascii=False))
