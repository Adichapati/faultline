"""Compares diagnoses with the answer keys. The agent never sees the keys: they sit outside the incident folders."""
import json
from pathlib import Path


def grade(diagnosis, truth):
    root = diagnosis["root_cause"] or {}
    said = f"{root.get('ref', '')} {root.get('statement', '')}"
    wanted = truth["root"]
    return {
        "verdict": diagnosis["verdict"]["decision"] == truth["verdict"],
        "domain": diagnosis["failure_domain"] in ([truth["domain"]] if isinstance(truth["domain"], str) else truth["domain"]),
        # An empty list means the honest answer is that no cause can be named.
        # "a|b" means that either wording is right.
        "root_cause": all(any(x in said for x in w.split("|")) for w in wanted) if wanted else not root,
    }


def score(names, incidents="incidents", runs="runs"):
    rows = []
    for name in names:
        truth = json.loads((Path(incidents) / ".private" / f"{name}.truth.json").read_text("utf-8"))
        d = json.loads((Path(runs) / name / "diagnosis.json").read_text("utf-8"))
        rc = d["root_cause"]
        rows.append({"incident": name, **grade(d, truth), "said_verdict": d["verdict"]["decision"], "said_domain": d["failure_domain"],
                     "confidence": rc["confidence"] if rc else None, "seconds": d["usage"]["seconds"],
                     "said_cause": rc["statement"] if rc else "none named", "truth": truth})
    return rows


def table(rows):
    mark = lambda ok: "yes" if ok else "NO"
    lines = ["| Incident | Verdict right | Domain right | Root cause right | Confidence |", "|---|---|---|---|---|"]
    lines += [f"| {r['incident']} | {mark(r['verdict'])} | {mark(r['domain'])} | {mark(r['root_cause'])} | "
              f"{'-' if r['confidence'] is None else format(r['confidence'], '.0%')} |" for r in rows]
    total = {k: sum(r[k] for r in rows) for k in ("verdict", "domain", "root_cause")}
    lines.append(f"| **Total** | {total['verdict']}/{len(rows)} | {total['domain']}/{len(rows)} | {total['root_cause']}/{len(rows)} | |")
    return "\n".join(lines)
