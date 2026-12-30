"""Compact standalone CP-SAT training targets for continuous material flow.

The generated program uses cumulative quantities, independently of the
reference solver's inventory recurrences. Its solution is checked externally
by ``validation.validate_flow_solution`` before dataset publication.
"""

from __future__ import annotations

import ast
import json
import math

from .texts import from_physical_ir, physical_ir


_AUTO_HORIZON = '''    if x["horizon_slots"] is None:
        # Expand only if the first search window fails. A time limit is not a proof.
        Q = round(10*x["lot"]["quantity_kg"])
        waits = sum(math.ceil(e["transfer_delay_minutes"]) for e in x["edges"])
        lag = math.ceil(x["iti"].get("min_start_lag_minutes",0))
        windows = list(x.get("shift_calendar",[])) + [w for seq in x.get("downtimes",{}).values() for w in seq]
        release = max([x.get("release_time_minutes",0),*x.get("machine_available_from",{}).values()])
        prep = sum(x.get("setup_times",{}).values())
        restart = sum(x.get("restart_times",{}).values())
        last = max([release,*(b for a,b in windows)])
        cap = last + prep + lag + Q*(14+waits+restart)
        if x.get("deadline_minutes") is not None:
            cap = min(cap,max(1,x["deadline_minutes"]))
        rates = [v["rate_kg_per_hour"] for v in x["stages"].values()]
        rates += [e["transport_rate_kg_per_hour"] for e in x["edges"] if e.get("transport_rate_kg_per_hour")]
        if shared := x.get("shared_resources",{}).get("transport_rate_kg_per_hour"):
            rates.append(shared/4)
        H = min(cap,release+prep+lag+waits+math.ceil(6*Q/min(rates))+10+sum(b-a+restart for a,b in windows))
        while True:
            r = solve_flow(dict(x,horizon_slots=H))
            if r["status"]!="INFEASIBLE" or H==cap or r.pop("permanent",False):
                r.pop("permanent",None)
                return r
            H = min(cap,H*2)
'''

_RESOURCES = '''    mode = "flexible" if x["assumptions"]["machines_can_pause_between_slots"] else x.get("pause_policy","calendar_only")
    workers = [[] for t in range(H)]
    resources = x.get("shared_resources",{})
    if shared := resources.get("transport_rate_kg_per_hour"):
        for t in range(H):
            m.add(sum(d[e][t] for e in E) <= rate(shared))
    resumes = []
'''

_CALENDAR = '''        # A calendar gap is not a discretionary idle period.
        windows = [*x.get("shift_calendar",[]),*x.get("downtimes",{}).get(s,[])]
        closed = {t for lo,hi in windows for t in range(lo,min(hi,H))}
        available_from = x.get("machine_available_from",{}).get(s,0)
        release = x.get("release_time_minutes",0)
        initial = x.get("setup_times",{}).get(s,0)
        restart = x.get("restart_times",{}).get(s,0)
        if s=="stage1":
            m.add(start[s]>=release)
        if mode=="non_interruptible" or (mode=="calendar_only" and not closed):
            m.add(sum(running[s]) == end[s]-start[s])
        shutdown = -1
        inside = 0
        for t in range(H):
            p = running[s][t]
            if t in closed:
                shutdown = t
                m.add(p==0)
                if not x.get("dispatch_during_downtime",True):
                    for e in E:
                        if e[0]==s:
                            m.add(d[e][t]==0)
            if mode=="calendar_only" and closed:
                between = m.new_bool_var(f"between_{s}_{t}")
                m.add(between==inside+first[s][t])
                inside = between-last[t]
                if t in closed and t+1 not in closed and any(t+1<u<=t+restart+1 for u in closed):
                    m.add(between==0)
                if t not in closed:
                    if shutdown>=0 and t<=shutdown+restart:
                        earlier = m.new_bool_var(f"prior_{s}_{t}")
                        m.add(start[s]<shutdown).only_enforce_if(earlier)
                        m.add(start[s]>=shutdown).only_enforce_if(earlier.Not())
                        m.add(p==0).only_enforce_if(earlier)
                        m.add(p==between).only_enforce_if(earlier.Not())
                    else:
                        m.add(p==between)
            events = [(first[s][t],initial)]
            if restart or x.get("secondary_objective")=="restarts":
                rise = m.new_bool_var(f"rise_{s}_{t}")
                m.add_max_equality(rise,[0,p-(running[s][t-1] if t else 0)])
                resume = m.new_bool_var(f"resume_{s}_{t}")
                m.add(resume == rise-first[s][t])
                events.append((resume,restart))
                resumes.append(resume)
            for flag,duration in events:
                begin = t-duration
                if begin<available_from or shutdown>=begin:
                    m.add(flag==0)
                    continue
                for u in range(begin,t):
                    m.add(running[s][u]+flag<=1)
                    workers[u].append(flag)
                if duration and flag is first[s][t] and not x.get("allow_anticipatory_setup",True):
                    if s=="stage1":
                        if begin<release:
                            m.add(flag==0)
                    elif s=="stage5":
                        feeds = {b:ready((f"branch_{b}_stage4",s),begin) for b in branches}
                        for b in branches:
                            m.add(feeds[b]>=minima[b]*flag)
                        m.add(sum(feeds.values())>=threshold*flag)
                    else:
                        m.add(ready(next(e for e in E if e[1]==s),begin)>=flag)
    if staff := resources.get("operators"):
        for row in workers:
            m.add(sum(row)<=staff)
'''

_OBJECTIVE = '''    if x.get("deadline_minutes") is not None:
        m.add(end["stage5"]<=x["deadline_minutes"])
    extra = x.get("secondary_objective","none")
    if extra=="inventory":
        tie = sum(P["stage1"][t]-P["stage5"][t] for t in range(1,H+1))
        m.minimize((Q*H+1)*end["stage5"]+tie)
    elif extra=="restarts":
        tie = sum(resumes)
        m.minimize((7*H+1)*end["stage5"]+tie)
    else:
        m.minimize(end["stage5"])
'''

_EXTRA_RESULT = '''            **({"secondary_value":solver.value(tie)} if extra!="none" else {}),
            **({"tardiness_minutes":max(0,finish-x["due_date_minutes"])} if x.get("due_date_minutes") is not None else {}),
'''

_CHECKS = '''    caps = {b:exact(merge["input_buffer_capacity_kg"][f"branch_{b}"]) for b in branches}
    policy = x.get("pause_policy","calendar_only")
    holds = [*x.get("shift_calendar",[]),*x.get("downtimes",{}).get("stage1",[])]
    slack = sum(b-a+x.get("restart_times",{}).get("stage1",0) for a,b in holds) if policy=="calendar_only" else 0
    if (any(max(lo,minima[b])>hi or minima[b]>caps[b] for b,lo,hi in zip(branches,lower_share,upper_share))
            or threshold>min(Q,sum(caps.values()))
            or (x["assumptions"]["require_pipeline_overlap"] and max(iti,1+L[e12])>=Q+slack and policy!="flexible")):
        return {"status":"INFEASIBLE","objective":None,"permanent":True}
'''


_PROGRAM = '''import json
import math
from ortools.sat.python import cp_model


def solve_flow(x):
__AUTO__    # P[s,t] and D[e,t] denote mass processed/dispatched before boundary t.
    dt, unit, H = x["slot_minutes"], x["mass_quantum_kg"], x["horizon_slots"]
    if not (math.isfinite(unit) and unit > 0 and dt > 0 and H > 0
            and int(dt) == dt and int(H) == H):
        raise ValueError("time/mass grid and horizon must be finite and positive")
    def exact(value):
        scaled = float(value) / unit
        if not math.isfinite(scaled) or abs(scaled - round(scaled)) > 1e-8:
            raise ValueError("quantity is not exactly representable on the mass grid")
        return int(round(scaled))
    def rate(value):
        result = exact(float(value) * dt / 60)
        if result < 1:
            raise ValueError("per-slot throughput must be positive")
        return result
    S = ("stage1", "stage2", "branch_a_stage3", "branch_a_stage4",
         "branch_b_stage3", "branch_b_stage4", "stage5")
    E = {(e["source"], e["target"]): e for e in x["edges"]}
    Q = exact(x["lot"]["quantity_kg"])
    R = {s: rate(x["stages"][s]["rate_kg_per_hour"]) for s in S}
    L = {e: math.ceil(data["transfer_delay_minutes"] / dt) for e, data in E.items()}
    T = {e: Q if data.get("transport_rate_kg_per_hour") is None
         else min(Q, rate(data["transport_rate_kg_per_hour"])) for e, data in E.items()}
    B = {e: min(Q, exact(data["transit_capacity_kg"])) for e, data in E.items()}
    iti = math.ceil(x["iti"].get("min_start_lag_minutes", 0) / dt)
    merge, split = x["merge"], x["split"]
    branches = ("a", "b")
    def at(values, t):
        return values[t] if t >= 0 else 0
    def envelope(values, cap, delay=0, start=0):
        made = []
        for t in range(H):
            made.append(min(Q, at(made, t-1) + (cap if t >= start else 0), at(values, t-delay)))
        return made
    def send_envelope(values, e):
        sent = []
        for t in range(H):
            maximum = min(Q, at(sent, t-1)+T[e], at(values, t-1))
            if L[e]:
                maximum = min(maximum, at(sent, t-L[e])+B[e])
            sent.append(maximum)
        return sent
    # These are upper envelopes from a relaxation, never proposed answers.
    # They may overestimate available mass, giving valid CP variable bounds.
    upP, upD = {}, {}
    upP["stage1"] = [min(Q, (t+1)*R["stage1"]) for t in range(H)]
    e12 = ("stage1", "stage2")
    upD[e12] = send_envelope(upP["stage1"], e12)
    upP["stage2"] = envelope([at(upD[e12],t-L[e12]) for t in range(H)], R["stage2"], start=iti)
    shares = ((split["branch_a_fixed_percent"], 100-split["branch_a_fixed_percent"])
              if split["mode"] == "fixed" else (split["branch_a_max_percent"],100-split["branch_a_min_percent"]))
    blend = merge.get("blend_ratio")
    lower_share = [(Q*split["branch_a_min_percent"]+99)//100,
                   (Q*(100-split["branch_a_max_percent"])+99)//100]
    upper_share = [Q*percent//100 for percent in shares]
    if split["mode"] == "fixed":
        lower_share = upper_share[:]
    if blend:
        denominator = blend["branch_a_parts"] + blend["branch_b_parts"]
        for i,b in enumerate(branches):
            numerator = Q*blend[f"branch_{b}_parts"]
            lower_share[i] = max(lower_share[i], (numerator+denominator-1)//denominator)
            upper_share[i] = min(upper_share[i], numerator//denominator)
    ready_bound, tails = {}, []
    for i,b in enumerate(branches):
        previous = "stage2"
        for s in (f"branch_{b}_stage3", f"branch_{b}_stage4"):
            e = (previous,s)
            upD[e] = send_envelope(upP[previous],e)
            upP[s] = [min(upper_share[i],v) for v in
                      envelope([at(upD[e],t-L[e]) for t in range(H)],R[s])]
            previous = s
        e = (previous,"stage5")
        upD[e] = send_envelope(upP[previous],e)
        ready_bound[b] = [at(upD[e],t-L[e]) for t in range(H)]
        tails.append(3+sum(L[e] for e in (("stage2",f"branch_{b}_stage3"),
                                         (f"branch_{b}_stage3",previous),(previous,"stage5"))))
    combined = [min(Q, ready_bound["a"][t]+ready_bound["b"][t],
                    at(upP["stage2"],t-min(tails))) for t in range(H)]
    minima = {b: exact(merge.get("minimum_branch_startup_kg",{}).get(f"branch_{b}",0)) for b in branches}
    threshold = max(1, exact(merge.get("startup_threshold_kg",0)), sum(minima.values()))
__CHECKS__    first_possible = next((t for t in range(H) if combined[t]>=threshold
                           and all(ready_bound[b][t]>=minima[b] for b in branches)),H)
    upP["stage5"] = envelope(combined,R["stage5"],start=first_possible)
    lower = next((t+1 for t,v in enumerate(upP["stage5"]) if v>=Q),H+1)
    lower = max(lower, math.ceil(Q/R["stage1"])+1+L[e12]+min(tails),
                math.ceil(Q/T[e12])+1+L[e12]+min(tails))
    if lower > H or any(low>high for low,high in zip(lower_share,upper_share)):
        return {"status":"INFEASIBLE", "objective":None}

    # Accumulate production and dispatch separately so stock is their difference.
    m = cp_model.CpModel()
    def cumulative(name, cap, bounds):
        increments = [m.new_int_var(0,min(Q,cap),f"{name}_{t}") for t in range(H)]
        totals = [m.new_constant(0)] + [m.new_int_var(0,bounds[t],f"total_{name}_{t+1}") for t in range(H)]
        for t in range(H):
            m.add(totals[t+1] == totals[t]+increments[t])
        return increments,totals
    q, P, d, D = {}, {}, {}, {}
    for s in S:
        q[s],P[s] = cumulative(f"process_{s}",R[s],upP[s])
    for e in E:
        d[e],D[e] = cumulative(f"dispatch_{e[0]}_{e[1]}",T[e],upD[e])
        if L[e]:
            for t in range(H+1):
                m.add(D[e][t]-D[e][max(0,t-L[e])] <= B[e])
        m.add(D[e][H] == D[e][max(0,H-L[e])])
    # Only output completed before the current slot may depart.
    for s in S[:-1]:
        out = [e for e in E if e[0]==s]
        cap = exact(x["stages"][s]["output_buffer_capacity_kg"])
        for t in range(H):
            dispatched = sum(D[e][t+1] for e in out)
            m.add(dispatched <= P[s][t])
            m.add(P[s][t+1]-dispatched <= cap)
        m.add(P[s][H] == sum(D[e][H] for e in out))
    def ready(e,t):
        return D[e][max(0,t+1-L[e])]
    for s in S[1:-1]:
        e = next(e for e in E if e[1]==s)
        cap = exact(x["stages"][s]["input_buffer_capacity_kg"])
        for t in range(H):
            m.add(P[s][t+1] <= ready(e,t))
            m.add(ready(e,t)-P[s][t] <= cap)
        m.add(P[s][H] == D[e][max(0,H-L[e])])
    a = m.new_int_var(lower_share[0],upper_share[0],"route_a_mass")
    b = m.new_int_var(lower_share[1],upper_share[1],"route_b_mass")
    m.add(a+b == Q)
    if blend:
        m.add(blend["branch_a_parts"]*b == blend["branch_b_parts"]*a)
    amounts = {s: a if s.startswith("branch_a") else b if s.startswith("branch_b") else Q for s in S}
    for s in S:
        m.add(P[s][H] == amounts[s])
    m.add(a == D[("stage2","branch_a_stage3")][H])
    m.add(b == D[("stage2","branch_b_stage3")][H])

__RESOURCES__    # First and last positive slots bound each machine's run.
    start, end, first, running = {}, {}, {}, {}
    for s in S:
        earliest = next((t for t,v in enumerate(upP[s]) if v>0),H)
        if earliest>=H:
            return {"status":"INFEASIBLE","objective":None}
        start[s] = m.new_int_var(earliest,H-1,f"start_{s}")
        end[s] = m.new_int_var(earliest+1,H,f"end_{s}")
        first[s] = [m.new_bool_var(f"first_{s}_{t}") for t in range(H)]
        last = [m.new_bool_var(f"last_{s}_{t}") for t in range(H)]
        running[s] = [m.new_bool_var(f"positive_{s}_{t}") for t in range(H)]
        m.add_exactly_one(first[s]); m.add_exactly_one(last)
        m.add(start[s] == sum(t*flag for t,flag in enumerate(first[s])))
        m.add(end[s] == sum((t+1)*flag for t,flag in enumerate(last)))
        for t in range(H):
            f,p,last_here = first[s][t],running[s][t],last[t]
            m.add(P[s][t] == 0).only_enforce_if(f)
            m.add(q[s][t] >= f)
            m.add(P[s][t+1] == amounts[s]).only_enforce_if(last_here)
            m.add(q[s][t] >= last_here)
            m.add(q[s][t] >= p)
            m.add(q[s][t] <= R[s]*p)
        m.add(end[s] > start[s])
        m.add(R[s]*(end[s]-start[s]) >= amounts[s])
__CALENDAR__    m.add(start["stage2"] >= start["stage1"]+iti)
    for e in E:
        if e[1] != "stage5" or minima["a" if e[0].startswith("branch_a") else "b"]:
            m.add(start[e[1]] >= start[e[0]]+1+L[e])
    if x["assumptions"]["require_pipeline_overlap"]:
        for t in range(H):
            m.add(q["stage1"][t] >= first["stage2"][t])
    if x["assumptions"]["require_parallel_branches"]:
        for k in (3,4):
            left,right = f"branch_a_stage{k}",f"branch_b_stage{k}"
            witness = [m.new_bool_var(f"overlap_{k}_{t}") for t in range(H)]
            m.add_exactly_one(witness)
            for t in range(H):
                m.add(q[left][t]>=witness[t]); m.add(q[right][t]>=witness[t])

    # The two feeder stocks are checked before stage 5 consumes either input.
    consume,C,available = {},{},{}
    for branch in branches:
        key,feeder = f"branch_{branch}",f"branch_{branch}_stage4"
        e = (feeder,"stage5")
        consume[branch],C[branch] = cumulative(f"consume_{branch}",R["stage5"],ready_bound[branch])
        available[branch] = [ready(e,t)-C[branch][t] for t in range(H)]
        for t in range(H):
            m.add(consume[branch][t] <= available[branch][t])
            m.add(available[branch][t] <= exact(merge["input_buffer_capacity_kg"][key]))
            m.add(available[branch][t] >= minima[branch]*first["stage5"][t])
        m.add(C[branch][H] == D[e][max(0,H-L[e])])
    for t in range(H):
        m.add(q["stage5"][t] == consume["a"][t]+consume["b"][t])
        m.add(available["a"][t]+available["b"][t] >= threshold*first["stage5"][t])
    # Minimize the boundary immediately after the last positive processing slot.
    m.add(end["stage5"] >= lower)
__OBJECTIVE__    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = __TIME_LIMIT__
    solver.parameters.num_search_workers = 8
    solver.parameters.random_seed = 0
    solver.parameters.cp_model_probing_level = 0
    solver.parameters.max_presolve_iterations = 1
    status = solver.solve(m)
    if status != cp_model.OPTIMAL:
        return {"status":solver.status_name(status),"objective":None,
                "best_bound":solver.best_objective_bound}
    def sparse(values):
        return [{"slot":t,"kg":round(solver.value(value)*unit,10)}
                for t,value in enumerate(values) if solver.value(value)]
    finish = solver.value(end["stage5"])
    return {"status":"OPTIMAL","objective":finish,"completion_time_minutes":finish*dt,
__EXTRA_RESULT__            "first_processing_slot":{s:solver.value(start[s]) for s in S},
            "processing_kg_per_slot":{s:sparse(q[s]) for s in S},
            "departures_kg_per_slot":{f"{e[0]}->{e[1]}":sparse(d[e]) for e in E},
            "stage5_consumption_by_branch_kg_per_slot":{
                "branch_a_stage4":sparse(consume["a"]),"branch_b_stage4":sparse(consume["b"])},
            "branch_a_total_kg":round(solver.value(a)*unit,10),
            "branch_b_total_kg":round(solver.value(b)*unit,10),
            "solver_wall_time_seconds":solver.wall_time}


INSTANCE = json.loads(__INSTANCE__)
RESULT = solve_flow(INSTANCE)
print(json.dumps(RESULT, ensure_ascii=False))
'''


_ZH_COMMENTS = {
    "Expand only if the first search window fails. A time limit is not a proof.":
        "初次搜索范围无解才扩大搜索，超时不能作为无解证据。",
    "A calendar gap is not a discretionary idle period.":
        "因日历停产不代表可在工作时段任意暂停。",
    "P[s,t] and D[e,t] denote mass processed/dispatched before boundary t.":
        "P[s,t] 和 D[e,t] 分别表示边界 t 之前的累计加工量和累计发料量。",
    "These are upper envelopes from a relaxation, never proposed answers.":
        "通过放松约束计算累计流量上界，该上界不是实际排程。",
    "They may overestimate available mass, giving valid CP variable bounds.":
        "可用物料量允许高估，借此安全地缩小变量取值范围。",
    "Accumulate production and dispatch separately so stock is their difference.":
        "分别累计加工量和发料量，两者之差即为输出库存。",
    "Only output completed before the current slot may depart.":
        "本槽只能发出本槽开始前就已加工完成的物料。",
    "First and last positive slots bound each machine's run.":
        "用首次和末次正加工槽界定设备运行区间，并按要求限制中途暂停。",
    "Calendar-free single-lot schedules may always be translated to start at zero.":
        "单批次且没有日历限制，整个排程可平移至时刻零启动。",
    "The two feeder stocks are checked before stage 5 consumes either input.":
        "设备5消费物料之前，分别核对两路输入库存和启动门槛。",
    "Minimize the boundary immediately after the last positive processing slot.":
        "最小化设备5最后一个正加工槽的结束时间。",
}


def build_standalone_flow_code(
    instance: dict, language: str = "en", *, time_limit_seconds: float | None = None
) -> str:
    """Render a self-contained solver with no repository imports.

    Callers must validate the complete instance schema before rendering and
    validate the returned schedule independently after execution. The emitted
    code additionally rejects throughput or mass values off the stated grid.
    """
    if language not in ("zh", "en"):
        raise ValueError(f"unknown language {language!r}")
    if time_limit_seconds is None:
        time_limit_seconds = 120.0
    if (type(time_limit_seconds) not in (float, int) or not math.isfinite(time_limit_seconds)
            or time_limit_seconds <= 0):
        raise ValueError("time_limit_seconds must be finite and positive")
    ir = physical_ir(instance)
    payload = json.dumps(ir, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    automatic = ir.get("horizon_slots") is None
    extended = (any(ir.get(k) for k in ("shift_calendar", "downtimes", "release_time_minutes",
                                        "machine_available_from", "setup_times", "restart_times"))
                or any(ir.get("shared_resources", {}).values()) or ir.get("secondary_objective", "none") != "none"
                or ir.get("pause_policy") == "flexible"
                or any(ir.get(k) is not None for k in ("deadline_minutes", "due_date_minutes")))
    simple = ('        if not x["assumptions"]["machines_can_pause_between_slots"]:\n'
              '            m.add(sum(running[s]) == end[s]-start[s])\n'
              '    # Calendar-free single-lot schedules may always be translated to start at zero.\n'
              '    m.add(start["stage1"] == 0)\n')
    template = (_PROGRAM.replace("__AUTO__", _AUTO_HORIZON if automatic else "")
                .replace("__CHECKS__", _CHECKS if automatic else "")
                .replace("__RESOURCES__", _RESOURCES if extended else "")
                .replace("__CALENDAR__", _CALENDAR if extended else simple)
                .replace("__OBJECTIVE__", _OBJECTIVE if extended else '    m.minimize(end["stage5"])\n')
                .replace("__EXTRA_RESULT__", _EXTRA_RESULT if extended else ""))
    if language == "zh":
        for source, translated in _ZH_COMMENTS.items():
            template = template.replace("# " + source, "# " + translated)
    return template.replace("__TIME_LIMIT__", repr(float(time_limit_seconds))).replace(
        "__INSTANCE__", repr(payload)
    )


def parse_instance_from_code(code: str, *, verify_template: bool = True) -> dict:
    """Extract and validate one literal JSON input; never run the submitted program."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, TypeError) as exc:
        raise ValueError("invalid yarn-flow Python program") from exc
    candidates = [node.value for node in tree.body if isinstance(node, ast.Assign)
                  and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                  and node.targets[0].id == "INSTANCE"]
    if len(candidates) != 1:
        raise ValueError("expected one top-level INSTANCE assignment")
    call = candidates[0]
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and isinstance(call.func.value, ast.Name) and call.func.value.id == "json"
            and call.func.attr == "loads" and len(call.args) == 1 and not call.keywords
            and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)):
        raise ValueError("expected INSTANCE = json.loads(<literal>)")
    instance = from_physical_ir(json.loads(call.args[0].value))
    if verify_template:
        # Permit renderer-configured positive limits, but no executable changes.
        limits = [node.value.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
                  and isinstance(node.value, ast.Constant) and len(node.targets) == 1
                  and isinstance(node.targets[0], ast.Attribute) and node.targets[0].attr == "max_time_in_seconds"]
        if len(limits) != 1:
            raise ValueError("expected one solver time limit")
        canonical = build_standalone_flow_code(instance, time_limit_seconds=limits[0])
        if ast.dump(tree) != ast.dump(ast.parse(canonical)):
            raise ValueError("program differs from the canonical yarn-flow solver")
    return instance
