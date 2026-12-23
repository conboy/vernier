"""Slack of the synchronous logic, without the delay lines: critical.py report.json"""
import json, sys
r = json.load(open(sys.argv[1]))
print({k: round(v["achieved"], 1) for k, v in r["fmax"].items()})
for p in r["critical_paths"]:
    d = sum(s["delay"] for s in p["path"])
    print(p["from"], "->", p["to"], round(d, 2), "ns", len(p["path"]), "steps")
