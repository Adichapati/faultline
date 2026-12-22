"""Optional review by a language model. It may ask for searches, give opinions and nominate causes.

Any server with an OpenAI-style chat endpoint works: Ollama on this computer, or a free hosted tier.
Nothing the model says is used unless it quotes evidence word for word, and its influence is capped.
"""
import hashlib
import json
import math
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from .reasoning import W, Candidate, Test, judge, line_shape, nodes_of_change, tokens

PROMPT = (Path(__file__).parent / "prompts/review.txt").read_text("utf-8")
SCHEMA = {
    "type": "object", "required": ["searches", "opinions", "new_causes"], "properties": {
        "searches": {"type": "array", "items": {"type": "string"}},
        "opinions": {"type": "array", "items": {"type": "object", "required": ["hypothesis", "explains", "because", "evidence", "quote"],
                                                "properties": {"hypothesis": {"type": "string"}, "because": {"type": "string"},
                                                               "explains": {"type": "string", "enum": ["yes", "no", "unsure"]},
                                                               "evidence": {"type": "string"}, "quote": {"type": "string"}}}},
        "new_causes": {"type": "array", "items": {"type": "object", "required": ["statement", "evidence", "quote"],
                                                  "properties": {"statement": {"type": "string"}, "evidence": {"type": "string"},
                                                                 "quote": {"type": "string"}}}}}}


class Model:
    ROUNDS = 3

    def __init__(self, url=None, name=None, key=None, seed=7, timeout=180):
        self.url = (url or os.environ.get("FAULTLINE_MODEL_URL") or "http://127.0.0.1:11434/v1").rstrip("/")
        self.model = name or os.environ.get("FAULTLINE_MODEL") or "qwen3:4b"
        self.key = key or os.environ.get("FAULTLINE_API_KEY") or ""
        self.seed, self.timeout = seed, timeout
        self.options = {"reasoning_effort": "none"}  # a model that thinks out loud can use up its whole answer on it
        self.calls = self.tokens_in = self.tokens_out = self.good = 0

    @property
    def host(self):
        parts = urlparse(self.url)
        return parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)

    @property
    def name(self):
        if not self.good:
            return f"rules only ({self.model} gave no usable answer)"
        return f"rules reviewed by {self.model}"

    def usage(self):
        return {"model_calls": self.calls, "tokens_in": self.tokens_in, "tokens_out": self.tokens_out}

    def declaration(self):
        return {"model": self.model, "endpoint": self.url, "temperature": 0, "seed": self.seed, "options": self.options, "max_rounds": self.ROUNDS,
                "prompt_file": "faultline/prompts/review.txt", "prompt_sha256": hashlib.sha256(PROMPT.encode()).hexdigest()}

    def ask(self, messages):
        body = {"model": self.model, "messages": messages, "temperature": 0, "seed": self.seed, "max_tokens": 1200,
                "response_format": {"type": "json_schema", "json_schema": {"name": "review", "schema": SCHEMA}}, **self.options}
        headers = {"Content-Type": "application/json", "User-Agent": "faultline"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = urllib.request.Request(f"{self.url}/chat/completions", json.dumps(body).encode(), headers)
        self.calls += 1
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=self.timeout) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in (400, 422) or not self.options:
                raise
            self.options = {}  # this server does not know the setting
            return self.ask(messages)
        used = data.get("usage") or {}
        self.tokens_in += used.get("prompt_tokens", 0)
        self.tokens_out += used.get("completion_tokens", 0)
        text = re.sub(r"<think>.*?</think>", "", data["choices"][0]["message"]["content"] or "", flags=re.S)
        found = re.search(r"\{.*\}", text, re.S)
        answer = json.loads(found[0]) if found else None
        if not isinstance(answer, dict):
            raise ValueError("the answer was not JSON")
        return answer

    def review(self, case, ranked, book):
        """Up to three rounds of question, search and checked opinion."""
        shown, asked, spoke = [], set(), set()
        for number in range(1, self.ROUNDS + 1):
            step = book.call("ask_model", "Get a second view on the mechanism, and on what to look for next.",
                             model=self.model, round=number)
            for c in ranked[:4]:
                shown += [e for e in book.cite(c.cites, step) if e not in shown]
            shown += [e for e in book.evidence if e not in shown]
            try:
                answer = self.ask([{"role": "system", "content": PROMPT},
                                   {"role": "user", "content": self.describe(case, ranked, book, shown[-26:] if number > 1 else shown[:26])}])
            except (OSError, ValueError, KeyError, IndexError, TypeError, urllib.error.URLError) as exc:
                step["result"] = f"no usable answer ({type(exc).__name__}); continuing with the rules alone"
                return
            self.good += 1
            notes = self.apply(answer, case, ranked, book, spoke)
            searches = [s for s in answer.get("searches") or [] if isinstance(s, str) and 2 < len(s) < 80 and s.lower() not in asked][:3]
            step["result"] = "; ".join(notes + [f"asked to search for '{s}'" for s in searches]) or "nothing to add"
            new = False
            for text in searches:
                asked.add(text.lower())
                new |= bool(search_text(case, book, text, "The model asked for this to tell the causes apart."))
            if not new:
                return

    def describe(self, case, ranked, book, shown):
        listed = [{"id": c.hid, "cause": c.title[:200], "when": str(c.time)[:19], "tests": [f"{t.name}: {t.outcome}. {t.finding}" for t in c.tests
                                                                                       if t.outcome != "unknown"]} for c in ranked[:4]]
        evidence = "\n".join(f'<evidence id="{e}" from="{book.evidence[e]["source"]}">{clean(book.evidence[e]["quote"])}</evidence>' for e in shown)
        return (f"Signal: {clean(case.signal.text[:300])}\nFailure began: {str(case.onset)[:19]}. Last healthy: {str(case.healthy_until)[:19]}.\n"
                f"Trouble starts at: {', '.join(sorted(case.origins))}\n\nCandidates:\n{json.dumps(listed, indent=1)}\n\nEvidence:\n{evidence}")

    def apply(self, answer, case, ranked, book, spoke):
        notes = []
        by_id = {c.hid: c for c in ranked}

        def checked(item):
            source = book.evidence.get(str(item.get("evidence", "")).strip("<>[] "))
            words = str(item.get("quote", "")).strip()
            return source if source and len(words) >= 8 and words in source["quote"] else None

        for item in [i for i in answer.get("opinions") or [] if isinstance(i, dict)]:
            c, view = by_id.get(item.get("hypothesis")), item.get("explains")
            if not c or view not in ("yes", "no") or c.hid in spoke:
                continue
            source = checked(item)
            if not source:
                notes.append(f"opinion on {c.hid} rejected: its quote is not in the evidence it names")
                continue
            spoke.add(c.hid)
            points = W["model_opinion_max"] * (1 if view == "yes" else -1)
            c.tests.append(Test("model opinion", "supports" if view == "yes" else "refutes", points, str(item.get("because", ""))[:240],
                                [(source["source"], source["locator"], None)]))
            notes.append(f"opinion on {c.hid} accepted: {view}")
        for item in [i for i in answer.get("new_causes") or [] if isinstance(i, dict)][:2]:
            source = checked(item)
            place = source and (source["source"], source["locator"])
            if not source or any(place == cite[:2] for c in ranked for cite in c.cites):
                notes.append("suggested cause rejected: not backed by a new piece of evidence")
                continue
            record = next((r for r in case.store.records if (r.source, r.locator) == place and r.kind in ("change", "log", "config", "doc")), None)
            if record is None:
                notes.append("suggested cause rejected: that evidence does not describe an event")
                continue
            if record.kind == "log" and (record.level in ("WARN", "ERROR") or case.finder.abnormal(record)):
                notes.append("suggested cause rejected: that is a message about the failure itself")
                continue
            if record.kind == "log" and sum(line_shape(r) == line_shape(record) for r in case.store.of("log")) > 2:
                notes.append("suggested cause rejected: that line is ordinary, because it happens regularly")
                continue
            c = Candidate("change", record.fields.get("ref", f"{record.source}:{record.locator}"), record.text.split("\n")[0][:140], record.time,
                          record.text, nodes_of_change(case, record), [(*place, None)], record=record, files=record.fields.get("files", []))
            judge(case, [c])  # a suggested cause faces exactly the same tests
            c.hid = f"H{len(ranked) + 1}"
            ranked.append(c)
            notes.append(f"suggested cause added as {c.hid} and tested")
        return notes


def clean(text):
    """Keep evidence from closing its own tag."""
    return re.sub(r"</?\s*evidence", "(evidence", text, flags=re.I)


def search_text(case, book, query, why):
    """Rank records by how many specific query words they hold."""
    step = book.call("search_text", why, query=query)
    wanted = tokens(query) | {w for w in re.findall(r"[\w.-]{3,}", query.lower())}
    scored = []
    for r in case.store.records:
        low = r.text.lower()
        score = math.fsum(max(case.weight(w), 0.1) for w in wanted if w in low)
        if score:
            when = abs((r.time - case.onset).total_seconds()) if r.time and case.onset else 1e12
            scored.append((-score, when, r.source, r.locator))
    ids = book.cite([(source, locator, query.split()[0]) for _, _, source, locator in sorted(scored)[:4]], step)
    step["result"] = f"{len(scored)} match(es), showing {len(ids)}" if ids else "no match"
    return ids
