"""Writes the diagnosis for people. Everything here comes from the JSON diagnosis."""
import json

VERDICTS = {"real_incident": "Real incident", "false_alarm": "False alarm", "inconclusive": "Inconclusive"}


def one_line(text, limit=400):
    text = " ".join(str(text).split()).replace("|", "\\|").replace("<", "&lt;")
    return text if len(text) <= limit else text[:limit - 3] + "..."


def refs(ids):
    return " " + " ".join(f"[{i}]" for i in ids) if ids else ""


def markdown(d):
    v, rc, out = d["verdict"], d["root_cause"], []
    say = out.append
    say(f"# {d['incident']}: {VERDICTS[v['decision']]}\n")
    if d["signal"]:
        say(f"**Signal:** {one_line(d['signal']['text'], 220)}{refs(d['signal']['evidence'])}\n")
    if rc:
        say(f"**Root cause ({rc['level']} confidence, {rc['confidence']:.0%}):** {one_line(rc['statement'], 700)}{refs(rc['evidence'])}\n")
    elif v["decision"] != "false_alarm":
        say("**Root cause:** not established. The evidence is too weak to name one.\n")
        if d["best_lead"]:
            say(f"**Best lead, unproven:** {one_line(d['best_lead']['title'])}{refs(d['best_lead']['evidence'])}\n")
    say("| Question | Answer |\n|---|---|")
    say(f"| Real or false alarm | {VERDICTS[v['decision']]} ({v['confidence']:.0%}) |")
    say(f"| Failure domain | {d['failure_domain_label']} |")
    say(f"| Severity | {d['severity']['level']}: {one_line(' '.join(d['severity']['reasons']))} |")
    say(f"| Trouble starts at | {one_line(', '.join(d['dependencies']['trouble_starts_at']) or 'unknown')} |")
    say(f"| Also affected | {one_line(', '.join(d['dependencies']['affected']) or 'nothing found')} |\n")
    if d["causal_chain"]:
        say("## Causal chain\n")
        for s in d["causal_chain"]:
            when = f"{s['time']} " if s["time"] else ""
            say(f"{s['step']}. {when}{one_line(s['statement'])}{refs(s['evidence'])}" + (f"  \n   *{one_line(s['why_it_follows'])}*" if s["why_it_follows"] else ""))
        say("")
    say("## Why this verdict\n")
    for r in v["reasons"]:
        side = "for a real incident" if r["points"] > 0 else "for a false alarm" if r["points"] < 0 else "noted"
        say(f"- ({r['points']:+.1f}, {side}) {one_line(r['reason'])}{refs(r['evidence'])}")
    if d["missing_evidence"]:
        say("\n## What is missing\n")
        for g in d["missing_evidence"]:
            say(f"- {one_line(g)}")
    if d["untrusted_instructions"]:
        say("\n## Instructions found inside the evidence\n\nThese were treated as data and ignored.\n")
        for o in d["untrusted_instructions"]:
            say(f"- \"{one_line(o['text'], 120)}\"{refs(o['evidence'])}")
    if d["hypotheses"]:
        say("\n## Causes considered\n\n| | Cause | Share | For | Against |\n|---|---|---|---|---|")
        for h in d["hypotheses"]:
            good = "; ".join(t["finding"] for t in h["tests"] if t["outcome"] == "supports" and t["points"])
            bad = "; ".join(t["finding"] for t in h["tests"] if t["outcome"] == "refutes")
            say(f"| {h['id']} | {one_line(h['title'], 120)}{refs(h['evidence'])} | {h['probability']:.0%} | {one_line(good) or '-'} | {one_line(bad) or '-'} |")
    if d["prior_incidents"]:
        say("\n## Similar past incidents\n")
        for p in d["prior_incidents"]:
            say(f"- {p['source']}: past cause was \"{one_line(p['past_cause'], 160)}\". The same cause today is **{p['same_cause']}** by the evidence.{refs(p['evidence'])}")
    if d["timeline"]:
        say("\n## Timeline (UTC)\n\n| Time | What happened |\n|---|---|")
        for t in d["timeline"]:
            say(f"| {t['time']} | {one_line(t['event'], 200)}{refs(t['evidence'])} |")
    say("\n## Evidence\n")
    used = set(json.dumps({k: d[k] for k in d if k != "evidence"}).replace('"', " ").replace(",", " ").split())
    for eid, e in d["evidence"].items():
        if eid in used:
            say(f"- **[{eid}]** `{e['source']}` {one_line(e['locator'], 200)}: `{one_line(e['quote'], 260).replace('`', chr(39))}`")
    u = d["usage"]
    say(f"\n## Human decision\n\n**Pending.** No action has been taken and none will be. Options: approve, reject, or send back for more evidence.\n")
    say(f"---\n{u['mode']}. {u['tool_calls']} tool calls, {u['model_calls']} model calls, {u['tokens_in']} tokens in, {u['tokens_out']} out, {u['seconds']} s. "
        f"faultline {d['agent_version']}.")
    return "\n".join(out) + "\n"
