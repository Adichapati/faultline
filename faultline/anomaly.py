"""Finds what was different around the time of the signal, by comparing with the evidence's own history."""
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from .evidence import STAMP, parse_time, pick, resolve
from .metric_model import is_anomaly as trained_metric_anomaly, reference_values

GRACE = timedelta(hours=1)  # monitors often fire a little before the last related line is written
FAILURE = re.compile(r"\b(?:fail\w*|error\w*|exception|denied|refused|time[ds]?[ -]?out|unavailable|reject\w*|rate.?limit\w*|"
                     r"throttl\w*|exceed\w*|kill\w*|oom\w*|abort\w*|invalid|cannot|could not|unable|not found|no such|"
                     r"unauthori[sz]ed|forbidden|skipp\w*|stale|corrupt\w*|mismatch|missing|HTTP [45]\d\d|dropp\w*|late|lag\w*|"
                     r"degraded|unhealthy|crash\w*|evict\w*|expired)\b", re.I)
SUCCESS = re.compile(r"\b(?:succe\w+|complet\w+|finished|done|processed|loaded|published|recovered|healthy|accepting|passed|"
                     r"wrote|built|ok|200|flushed|inserted|merged|created|committed|acked|exported|saved|stored|refreshed|rolled)\b", re.I)
ALERT_ECHO = re.compile(r"\balert (?:fired|triggered|raised|sent)\b", re.I)
RATE = re.compile(r"rate|ratio|share|pct|percent|fraction", re.I)


@dataclass
class Signal:
    time: datetime | None
    text: str
    entity: str | None = None
    metric: str | None = None
    observed: float | None = None
    threshold: float | None = None
    rule: str | None = None
    severity: str | None = None
    record: object = None


@dataclass
class Anomaly:
    kind: str  # error, warning, novel, metric, shape, burst, repeat, late, missing, alert
    time: datetime
    entity: str | None
    summary: str
    text: str
    strength: float
    cites: list = field(default_factory=list)  # (source, locator, words to keep in the quote)
    healthy_until: datetime | None = None
    exact_time: bool = True
    before: float | None = None
    after: float | None = None
    count: int = 1
    last: datetime | None = None


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        found = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
        return float(found[0]) if found else None


def read_signal(store):
    """The alert to investigate: the one the folder singles out, otherwise the latest."""
    alerts = store.of("alert")
    if not alerts:
        return page_signal(store) or failure_signal(store)

    def rank(r):
        name = r.source.rpartition("/")[2].lower()
        singled = (name.startswith("signal"), bool(re.search(r"^#/(signal|trigger|alert)$", r.locator)),
                   bool(re.match(r"(alert|trigger|alarm)\.\w+$", name)), r.locator in ("#", "L1") and r.source.count("/") == 0)
        return singled, r.time.timestamp() if r.time else 0

    r = max(alerts, key=rank)
    get = lambda *names: pick(r.fields, names)
    signal = Signal(
        time=r.time, text=r.text, record=r, rule=get("rule", "alert_name", "alertname", "alert", "policy_name", "name", "title"),
        entity=get("entity", "table", "service", "component", "resource", "resource_name", "job", "job_name", "pipeline",
                   "dag_id", "dataset", "target", "source"),
        metric=get("metric", "metric_name", "measure"), severity=get("severity", "priority", "level"),
        observed=number(get("observed", "value", "current", "actual", "current_value", "observed_value")),
        threshold=number(get("threshold", "limit", "expected", "threshold_value")))
    return signal


def page_signal(store):
    """With no alert record, a page that says when a problem was noticed can stand in for it."""
    found = []
    for r in store.of("doc", "ticket"):
        fields = {m[1].strip().lower().replace(" ", "_"): m[2].strip(" *`") for m in
                  re.finditer(r"^[\s*#>-]*([A-Za-z][A-Za-z _-]{2,24}?)\s*\**\s*:\s*\**\s*(\S.*)$", r.text, re.M)}
        times = [parse_time(v) for k, v in fields.items() if re.search(r"fired|detected|noticed|started|opened|reported|time|date|when", k)]
        times = [t for t in times if t]
        if times and not {"root_cause", "resolution", "resolved"} & set(fields):
            found.append((max(times), r, fields))
    if not found:
        return None
    when, r, fields = max(found, key=lambda f: f[0])
    title = next((l.strip("# ").strip() for l in r.text.splitlines() if l.strip("# ").strip()), "")
    story = re.sub(r"```.*?(?:```|\Z)", " ", r.text, flags=re.S)
    return Signal(time=when, text=re.sub(r"\s+", " ", story).strip(), rule=title[:120], record=r, severity=fields.get("severity") or fields.get("priority"),
                  entity=fields.get("service") or fields.get("table") or fields.get("component") or fields.get("job"))


def failure_signal(store):
    """With no alert and no page either, start from the last failure that was logged."""
    failures = [r for r in store.of("log") if r.time and r.level == "ERROR"]
    if not failures:
        return None
    r = failures[-1]
    return Signal(time=r.time, text=clean_message(r), rule="last logged failure (no alert was handed over)", entity=r.component, record=r)


def template(text):
    line = STAMP.sub("", text.split("\n")[0])
    line = re.sub(r"\b[0-9a-f]{8,}(?:-[0-9a-f]{4,})*\b", "#", line)
    return re.sub(r"\d+(?:\.\d+)?", "#", line).strip()


class Finder:
    def __init__(self, store, signal):
        self.store, self.signal = store, signal
        self.logs = [r for r in store.of("log") if r.time]
        latest = max((r.time for r in self.logs), default=None)
        self.now = signal.time or latest
        self.until = self.now + GRACE if self.now else None
        self.everything = self.logs
        self.logs = [r for r in self.logs if self.until is None or r.time <= self.until]
        span = (self.logs[-1].time - self.logs[0].time) if self.logs else timedelta(0)
        self.unit = "%Y-%m-%d" if span > timedelta(days=2) else "%Y-%m-%dT%H" if span > timedelta(hours=6) else "%Y-%m-%dT%H:%M"
        self.daily = self.unit == "%Y-%m-%d"

    def bucket(self, when):
        return when.strftime(self.unit)

    # ---- logs

    def abnormal(self, r):
        if ALERT_ECHO.search(r.text):
            return False
        if r.level == "ERROR":
            return True
        head = r.text[:600]
        return (r.level == "WARN" or r.level is None) and bool(FAILURE.search(head)) or "Traceback (most recent" in r.text

    def log_events(self):
        buckets = sorted({self.bucket(r.time) for r in self.logs})
        seen = defaultdict(set)
        groups = defaultdict(list)
        for r in self.logs:
            key = (r.component, template(r.text))
            seen[key].add(self.bucket(r.time))
            groups[key].append(r)
        bad = {k: v for k, v in groups.items() if self.abnormal(v[0])}

        def routine(key):
            """Seen in at least three in ten earlier periods, and not only in the most recent ones."""
            earlier = buckets[: max(len(buckets) - 2, 0)]
            hits = [b for b in earlier if b in seen[key]]
            return len(hits) >= 2 and len(hits) >= 0.3 * len(earlier)

        bad = {k: v for k, v in bad.items() if not routine(k)}
        if not bad:
            return [], buckets, groups
        if self.daily:
            bad = self.current_episode(bad, buckets, seen)
        out = []
        for (component, _), records in bad.items():
            first = records[0]
            before = [r for r in self.logs if r.component == component and r.time < first.time and self.bucket(r.time) != self.bucket(first.time)]
            sick = {self.bucket(r.time) for r in before if self.abnormal(r) and (r.component, template(r.text)) in bad}
            calm = [r for r in before if self.bucket(r.time) not in sick]
            # A period with no complaint counts as healthy; a line that says it finished is the better mark.
            healthy = [r.time for r in calm if SUCCESS.search(r.text)] or [r.time for r in calm]
            level = "error" if first.level == "ERROR" or "Traceback" in first.text else "warning"
            plain = clean_message(first)
            times = "" if len(records) == 1 else f" ({len(records)} times)"
            out.append(Anomaly(level, first.time, component, f"{component or first.source} logged: {plain}{times}",
                               " ".join(r.text for r in records[:3]), 3.0 if level == "error" else 2.0,
                               [(first.source, first.locator, plain[:60])], healthy_until=max(healthy, default=None),
                               count=len(records), last=records[-1].time))
        return out, buckets, groups

    def unfamiliar_logs(self):
        """Surface a new, unexplained log pattern without assigning it a failure class."""
        if not self.now:
            return []
        by_component = defaultdict(list)
        for record in self.logs:
            if record.component:
                by_component[record.component].append(record)
        names = {str(self.signal.entity).strip()} if self.signal.entity else set()
        if not names:
            for component in by_component:
                if re.search(r"(?<![\w-])" + re.escape(component) + r"(?![\w-])", self.signal.text, re.I):
                    names.add(component)
        normalize = lambda value: re.sub(r"[-_\s]+", "", str(value).lower())
        wanted = {component for component in by_component if
                  any(normalize(component) == normalize(name) for name in names)}
        out = []
        floor = self.now - GRACE
        for component in sorted(wanted):
            rows = [r for r in by_component[component] if r.time <= self.until]
            future_success = [False] * len(rows)
            success_seen = False
            for i in range(len(rows) - 1, -1, -1):
                future_success[i] = success_seen
                if SUCCESS.search(rows[i].text) and not self.abnormal(rows[i]):
                    success_seen = True
            templates, last_good = set(), None
            for i, record in enumerate(rows):
                if record.time > self.now:
                    break
                message = clean_message(record)
                if record.time >= floor and record.level in (None, "INFO", "WARN") and not self.abnormal(record) and \
                        not FAILURE.search(message) and not SUCCESS.search(record.text) and last_good and \
                        template(record.text) not in templates and not future_success[i]:
                    out.append(Anomaly("novel", record.time, component,
                                       f"{component} emitted an unfamiliar log pattern before the signal", message, 0.5,
                                       [(record.source, record.locator, message[:80])], healthy_until=last_good.time))
                    break
                templates.add(template(record.text))
                if SUCCESS.search(record.text) and not self.abnormal(record):
                    last_good = record
        return out

    def current_episode(self, bad, buckets, seen):
        """Keep the failures that lead up to the signal; drop separate ones that were over days earlier."""
        by_bucket = defaultdict(set)
        for key, records in bad.items():
            for r in records:
                by_bucket[self.bucket(r.time)].add(key)
        last = max(by_bucket)
        if self.now and buckets.index(last) < len(buckets) - 2:
            return {}
        keep, start = {last}, buckets.index(last)
        while start > 0 and by_bucket.get(buckets[start - 1], set()) & by_bucket[buckets[start]]:
            start -= 1
            keep.add(buckets[start])
        kept = {k: [r for r in v if self.bucket(r.time) in keep] for k, v in bad.items()}
        return {k: v for k, v in kept.items() if v}

    def bursts(self, buckets, groups):
        out = []
        if len(buckets) < 4:
            return out
        current, earlier = buckets[-1], buckets[:-1]
        for (component, _), records in groups.items():
            per = Counter(self.bucket(r.time) for r in records)
            usual = [per.get(b, 0) for b in earlier]
            middle = statistics.median(usual)
            now = per.get(current, 0)
            if middle >= 1 and now >= 8 and now >= 3 * max(middle, max(usual[-7:]) * 0.7):
                here = [r for r in records if self.bucket(r.time) == current]
                past = [r for r in records if self.bucket(r.time) != current]
                plain = clean_message(here[-1])
                out.append(Anomaly("burst", here[0].time, component,
                                   f"{component or here[0].source} logged '{plain}' and similar {now} times in this period; "
                                   f"the usual count is {middle:g}", here[-1].text, 1.5,
                                   [(here[-1].source, here[-1].locator, plain[:60]),
                                    (past[-1].source, past[-1].locator, clean_message(past[-1])[:60])],
                                   healthy_until=past[-1].time, before=middle, after=now, count=now, last=here[-1].time))
            elif (self.daily and now == 0 and middle >= 1 and len(earlier) >= 4 and self.now and SUCCESS.search(records[-1].text)
                  and sum(1 for n in usual if n) >= 0.8 * len(usual) and records[-1].time.time() < self.now.time()):
                plain = clean_message(records[-1])
                out.append(Anomaly("missing", self.now, component,
                                   f"{component or records[-1].source} did not log its usual '{template(plain)}'", records[-1].text,
                                   1.0, [(records[-1].source, records[-1].locator, plain[:60])],
                                   healthy_until=records[-1].time, exact_time=False))
        return out

    def repeats(self, groups):
        """Work that normally finishes once a period and this time finished again."""
        out = {}
        if not self.daily:
            return []
        for (component, _), records in groups.items():
            per = Counter(self.bucket(r.time) for r in records)
            current = self.bucket(records[-1].time)
            usual = [n for b, n in per.items() if b != current]
            if component and component not in out and SUCCESS.search(records[0].text) and not self.abnormal(records[0]) and self.now and \
                    len(usual) >= 4 and set(usual) == {1} and per[current] > 1 and self.now - records[-1].time < timedelta(days=1):
                here = [r for r in records if self.bucket(r.time) == current]
                out[component] = Anomaly("repeat", here[1].time, component, f"{component} ran {len(here)} times in this period; it usually runs once",
                                         here[1].text, 1.0, [(r.source, r.locator, clean_message(r)[:60]) for r in here[:2]],
                                         healthy_until=here[0].time, before=1, after=len(here), count=len(here), last=here[-1].time)
        return list(out.values())

    def late(self, groups):
        """Daily work that came well after its usual time, or had not come when the signal fired."""
        if not self.daily or not self.now:
            return []
        today = self.bucket(self.now)
        rest = [r for r in self.everything if self.bucket(r.time) == today]
        if not rest:
            return []  # nothing at all was handed over for this day, so an absence says nothing
        out = {}
        for (component, shape), records in groups.items():
            first = {}
            for r in records:
                if self.bucket(r.time) != today and not self.abnormal(r):
                    first.setdefault(self.bucket(r.time), r)
            if not component or len(first) < 4 or self.now - records[0].time < 0.8 * timedelta(days=1) * len(first):
                continue
            clock = sorted(timedelta(hours=r.time.hour, minutes=r.time.minute) for r in first.values())
            spread = clock[-1] - clock[0]
            if spread > timedelta(minutes=90):
                continue
            midnight = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
            due, limit = midnight + clock[-1], midnight + clock[-1] + max(spread, timedelta(minutes=45))
            came = next((r for r in rest if r.component == component and template(r.text) == shape), None)
            if limit > self.now or came and came.time <= limit:
                continue
            usual, said = list(first.values())[-1], clean_message(came or records[-1])
            what = f"logged '{said}' at {came.time:%H:%M}Z on {today}" if came else f"had not logged its usual '{template(said)}' by {self.now:%H:%M}Z on {today}"
            event = Anomaly("late", due, component, f"{component} {what}; on earlier days that came by {due:%H:%M}Z", said, 1.5,
                            [(r.source, r.locator, clean_message(r)[:60]) for r in (came, usual) if r], healthy_until=usual.time,
                            last=came.time if came else None)
            if component not in out or event.time < out[component].time:
                out[component] = event
        return list(out.values())

    # ---- numbers

    def measure(self, series):
        """Compare the latest value with the series' own past. Returns a dict, or None without enough past."""
        points = [p if p.time <= self.until else replace(p, time=self.now) for p in series.points
                  if self.until is None or p.time <= self.until or self.arrived(p)]
        if len(points) < 4:
            return None
        current, past = points[-1], points[:-1]
        if self.now and len(points) > 2 and self.now - current.time > 3 * max(points[-1].time - points[-2].time, GRACE):
            return None  # the series stops long before the signal
        def odd(index):
            history = points[:index]
            base = [p.value for p in history]
            return self.differs(series.metric, points[index].value, base, history, points[index].time)

        first_bad = len(points) - 1
        # Walk back to the first bad point, always leaving three points of history to compare with.
        while first_bad > 3 and odd(first_bad - 1) and \
                (close(points[first_bad - 1].value, current.value) or climbing(points, first_bad)) and not usual_for_weekday(points, first_bad - 1):
            first_bad -= 1
        base = [p.value for p in points[:first_bad]]
        line = points[:first_bad] + [current]
        weekday, month = usual_for_weekday(line, first_bad), usual_for_month(line, first_bad)
        seasonal = weekday or month
        return {"series": series, "current": current, "first_bad": points[first_bad], "last_good": points[first_bad - 1],
                "usual": statistics.median(base), "low": min(base), "high": max(base), "odd": odd(len(points) - 1),
                "seasonal": seasonal, "season": "on the same weekday" if weekday else "at the same point of the month"}

    @staticmethod
    def differs(metric, value, base, history=None, current_time=None):
        if history is not None and current_time is not None:
            learned = trained_metric_anomaly(metric, value, reference_values(history, current_time))
            if learned is not None:
                return learned
        # Preserve the prior conservative behavior when the trained profile cannot decide.
        middle = statistics.median(base)
        spread = 1.4826 * statistics.median(abs(v - middle) for v in base)
        gap = abs(value - middle)
        if gap < 6 * max(spread, 0.02 * abs(middle)):
            return False
        if RATE.search(metric):
            return gap >= 0.05 if max(abs(value), abs(middle)) <= 1 else gap >= 5
        return gap >= 0.2 * abs(middle) if middle else gap >= 1

    def arrived(self, p):
        """A daily file named after today is already there, even though its day is not over."""
        return p.locator.startswith("stats:") and p.time - timedelta(days=1) <= self.now

    def number_events(self):
        out = {}
        for series in self.store.series:
            m = self.measure(series)
            if not m or not m["odd"] or m["seasonal"]:
                continue
            name = f"{series.entity} {series.metric}".strip()
            exact = m["first_bad"].locator[:4] not in ("sql:", "stat")
            since = "" if m["first_bad"] is m["current"] else f", moving since {m['first_bad'].time:%Y-%m-%d %H:%M}Z"
            event = Anomaly("metric", m["first_bad"].time, series.entity,
                            f"{name} changed from a usual {fmt(m['usual'])} to {fmt(m['current'].value)}{since}", name, 2.0,
                            [(m["current"].source, m["current"].locator, None), (m["last_good"].source, m["last_good"].locator, None)],
                            healthy_until=m["last_good"].time, exact_time=exact, before=m["usual"], after=m["current"].value,
                            last=m["current"].time)
            key = name.lower().replace("_", " ").replace(".", " ")
            if key not in out or exact and not out[key].exact_time:
                out[key] = event
        return list(out.values())

    def shape_events(self):
        out, groups = [], defaultdict(list)
        for d in self.store.datasets:
            if d.period:
                groups[d.group].append(d)
        for group, files in groups.items():
            files.sort(key=lambda d: d.period)
            files = [d for d in files if d.rows]
            for old, new in reversed(list(zip(files, files[1:]))):
                added = sorted(set(new.columns) - set(old.columns))
                gone = sorted(set(old.columns) - set(new.columns))
                retyped = sorted(c for c in set(old.columns) & set(new.columns)
                                 if old.columns[c].kinds and new.columns[c].kinds and old.columns[c].kinds != new.columns[c].kinds)
                if not (added or gone or retyped):
                    continue
                digits = re.sub(r"\D", "", new.period)
                when = datetime.strptime(digits, "%Y%m%d").replace(tzinfo=self.now.tzinfo) + timedelta(days=1)
                if when > self.until and when - timedelta(days=1) > self.now:
                    continue
                when = min(when, self.now)
                parts = ([f"field {', '.join(gone)} disappeared"] if gone else []) + \
                        ([f"field {', '.join(added)} appeared"] if added else []) + \
                        [f"field {c} changed type from {'/'.join(sorted(old.columns[c].kinds))} to "
                         f"{'/'.join(sorted(new.columns[c].kinds))}" for c in retyped]
                keep_new, keep_old = (added + retyped + [None])[0], (gone + retyped + [None])[0]
                line = lambda d, c: d.columns[c].first_line if c else next(iter(d.columns.values())).first_line
                out.append(Anomaly("shape", when, group, f"in {new.source}, {' and '.join(parts)}",
                                   " ".join(added + gone + retyped), 2.5,
                                   [(new.source, line(new, keep_new), keep_new), (old.source, line(old, keep_old), keep_old)],
                                   healthy_until=when - timedelta(days=1), exact_time=False))
                break
        return out

    def other_alerts(self, start):
        out = []
        for r in self.store.of("alert"):
            if r is self.signal.record or not r.time or not start or not start - GRACE <= r.time <= self.until:
                continue
            if self.signal.record is not None and pick(r.fields, ("alert_id", "id")) and \
                    pick(r.fields, ("alert_id", "id")) == pick(self.signal.record.fields, ("alert_id", "id")):
                continue
            out.append(Anomaly("alert", r.time, pick(r.fields, ("entity", "table", "service", "component")),
                               f"another alert fired: {r.text[:140]}", r.text, 1.0, [(r.source, r.locator, None)]))
        return out


def usual_for_weekday(points, i):
    """An earlier point from the same weekday with about the same value, if most of that weekday's points agree."""
    same = [p for p in points[:i] if p.time.weekday() == points[i].time.weekday()
            and points[i].time - p.time > timedelta(days=5)]
    alike = [p for p in same if close(p.value, points[i].value, 0.15)]
    return alike[-1] if alike and len(alike) >= len(same) / 2 else None


def usual_for_month(points, i):
    """An earlier point from the same date, or the same distance from the month's end, if nearly all of those agree."""
    now = points[i]
    left = lambda t: ((t.replace(day=28) + timedelta(days=4)).replace(day=1) - t).days
    for place in (lambda t: t.day, left):
        same = [p for p in points[:i] if place(p.time) == place(now.time) and now.time - p.time > timedelta(days=25)]
        alike = [p for p in same if close(p.value, now.value, 0.15)]
        if len(alike) >= 2 and len(alike) >= 0.75 * len(same):
            return alike[-1]
    return None


def climbing(points, i):
    """The point before i lies between its own past and the later values, so the move was already under way."""
    before, now, last = points[i - 1].value, points[i].value, points[-1].value
    past = statistics.median(p.value for p in points[: i - 1])
    return past < before <= now <= last or past > before >= now >= last


def close(a, b, tolerance=0.25):
    return abs(a - b) <= tolerance * max(abs(a), abs(b), 1e-9)


def fmt(value):
    return f"{value:,.0f}" if abs(value) >= 100 else f"{value:.3g}"


def clean_message(record):
    """The message without its timestamp, level and component; the last line of a traceback if there is one."""
    lines = record.text.split("\n")
    tail = lines[-1].strip() if "Traceback" in record.text and len(lines) > 1 else None
    if not tail:  # Java style: the exception follows the message, and "Caused by" is nearer the cause
        thrown = [l.strip() for l in lines[1:] if re.match(r"\s*(?:Caused by: )?[\w.$]*(?:Exception|Error|Failure|Throwable)\b", l)]
        tail = thrown[-1] if thrown else None
    head = re.sub(r"\{[\w.]+:\d+\}", "", STAMP.sub("", lines[0]))
    head = re.sub(r"^[\s\[\](){}|:,-]+", "", head)
    if record.component:
        head = re.sub(r"^[\W_]*(?:[A-Z]+\s+)?(?:\[[\w.-]+-\d+\]\s*)?[\[({]?(?:\w+\.)*" + re.escape(record.component) + r"[\])}]?", "", head.strip(), count=1)
    head = re.sub(r"^\W*(?:\[?\b(?:DEBUG|INFO|WARN(?:ING)?|ERROR|CRITICAL|FATAL|(?<=\[)(?:info|warn|error)\s*(?=\]))\b\s*\]?)?\W*(?:\[?run=[^\]\s]*\]?)?\s*", "", head)
    head = re.split(r" (?:timestamp|severity|time|at|ts|level|service|component|resource\.type)=", head)[0].strip(" -:|")
    return (f"{head[:120]}: {tail}" if tail else head)[:220]


def quote(store, source, locator, keep=None, width=320):
    """The exact cited text, cut to a readable length around the words that matter."""
    text = resolve(store, source, locator)
    if len(text) <= width:
        return text
    at = max(text.find(keep) - width // 3, 0) if keep and keep in text else 0
    return text[at: at + width]


def find_anomalies(store, signal):
    finder = Finder(store, signal)
    if finder.now is None:
        return []
    logs, buckets, groups = finder.log_events()
    found = logs + finder.bursts(buckets, groups) + finder.repeats(groups) + finder.number_events() + finder.shape_events()
    if not logs:  # after a failure, everything behind it is late too, which adds nothing
        found += finder.late(groups)
    start = min((a.time for a in found), default=signal.time)
    found += finder.other_alerts(start)
    return sorted(found, key=lambda a: (a.time, -a.strength, a.summary))
