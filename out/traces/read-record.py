"""Read one trace record (.jsonl) into the numbers task T034 reports.

    python3 read-record.py <record.jsonl> [--steps]

It prints the ending, the steps in total and per phase, the total time against the limit, the
estimated cost, what was committed and what was refused with the reasons, and each toolbox
tool's calls and failures. With --steps it also prints every step: its phase, duration,
outcome, tokens, cost so far and the actions of its answer.
"""

import json
import sys
from collections import Counter, defaultdict

path = sys.argv[1]
lines = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
trace = lines[0]
summary = lines[-1]
calls = [line for line in lines if line["type"] == "model_call"]
tools = [line for line in lines if line["type"] == "toolbox_call"]
commits = [line for line in lines if line["type"] == "commit"]
settings = trace["settings"]
phases = settings.get("phases") or settings.get("phase_names") or []

print(f"record: {path}")
print(f"model: {trace['model']}")
print(f"map: {trace['map']}  grid: {trace['grid']}")
print(
    f"ending: {summary['ending']}"
    + (f" ({summary.get('reason_kind', summary.get('cause', ''))}: {summary.get('reason')})"
       if summary.get("reason") else "")
)
print(f"phases reached: {summary['phases_reached']} of {summary['phases_total']}")
limit = settings.get("max_trace_seconds")
print(f"total time: {summary['elapsed_seconds']:.1f} s of {limit} s allowed")
print(f"cost: {summary['cost']['amount']} {summary['cost']['currency']}")
print(f"counts: {summary['counts']}")

steps = sorted({call["step"] for call in calls})
per_phase: dict[int, list[int]] = defaultdict(list)
phase_of: dict[int, int] = {}
duration_of: dict[int, int] = defaultdict(int)
for call in calls:
    phase_of[call["step"]] = call["phase"]
    duration_of[call["step"]] += call["duration_ms"]
for step in steps:
    per_phase[phase_of[step]].append(step)
print(f"steps: {len(steps)} (summary says {summary['steps']}); model calls: {len(calls)}; "
      f"outcomes: {dict(Counter(call['outcome'] for call in calls))}")
for phase in sorted(per_phase):
    name = phases[phase - 1] if 0 < phase <= len(phases) else phases[phase] if phase < len(phases) else "?"
    own = per_phase[phase]
    seconds = sum(duration_of[s] for s in own) / 1000
    print(f"  phase {phase} ({name}): {len(own)} steps, {seconds:.1f} s in model calls")
durations = [duration_of[s] / 1000 for s in steps]
if durations:
    print(f"step durations (model call), s: min {min(durations):.1f}, median "
          f"{sorted(durations)[len(durations) // 2]:.1f}, max {max(durations):.1f}, "
          f"sum {sum(durations):.1f}")
    print("  each: " + " ".join(f"{d:.1f}" for d in durations))
print(f"toolbox time: {sum(t['duration_ms'] for t in tools) / 1000:.1f} s in {len(tools)} calls")
tokens = Counter()
for call in calls:
    tokens["input"] += call.get("gen_ai.usage.input_tokens", 0)
    tokens["cached"] += call.get("cached_input_tokens", 0)
    tokens["cache_write"] += call.get("cache_write_tokens", 0)
    tokens["output"] += call.get("gen_ai.usage.output_tokens", 0)
print(f"tokens: {dict(tokens)}")

print("toolbox tools (calls / failed):")
by_tool: dict[str, Counter] = defaultdict(Counter)
for call in tools:
    by_tool[call["tool"]][call["outcome"]] += 1
for tool, outcomes in sorted(by_tool.items()):
    total = sum(outcomes.values())
    failed = total - outcomes["succeeded"]
    print(f"  {tool}: {total} / {failed}" + (f"  {dict(outcomes)}" if failed else ""))
codes = Counter((c["tool"], c.get("error_code"), c.get("outcome_summary", "")[:110])
                for c in tools if c["outcome"] != "succeeded")
for (tool, code, said), count in codes.most_common():
    print(f"    failed x{count}: {tool} [{code}] {said}")

accepted = [c for c in commits if c["accepted"]]
refused = [c for c in commits if not c["accepted"]]
print(f"commits: {len(accepted)} accepted, {len(refused)} refused")
for kind in ("walls", "portals", "lights"):
    print(f"  {kind}: {sum(len(c['item_ids']) for c in accepted if c['kind'] == kind)} items in "
          f"{sum(1 for c in accepted if c['kind'] == kind)} commits")
for commit in refused:
    print(f"  refused at step {commit['step']} ({commit['kind']}): {commit.get('refusal')}")

if "--steps" in sys.argv:
    print("steps:")
    for step in steps:
        own = [c for c in calls if c["step"] == step]
        acts = [f"{t['tool']}{'' if t['outcome'] == 'succeeded' else '!' + t['outcome']}"
                for t in tools if t["step"] == step]
        acts += [f"commit_{c['kind']}{'(' + str(len(c['item_ids'])) + ')' if c['accepted'] else '!refused'}"
                 for c in commits if c["step"] == step]
        last = own[-1]
        print(f"  {step:3d} ph{last['phase']} {duration_of[step] / 1000:6.1f}s "
              f"{'/'.join(c['outcome'] for c in own):9s} in {last.get('gen_ai.usage.input_tokens', 0):6d} "
              f"cached {last.get('cached_input_tokens', 0):7d} write {last.get('cache_write_tokens', 0):6d} "
              f"out {last.get('gen_ai.usage.output_tokens', 0):5d} cost {last['cost']['amount']:>9s}  "
              + ", ".join(acts))
