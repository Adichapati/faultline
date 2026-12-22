"""Masks secrets and personal data. Runs on every string before anything else sees it."""
import math
import re

SECRET_KEY = (r"(?:[\w.-]*(?:password|passwd|pwd|passphrase|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|"
              r"client[_-]?secret|credentials?|auth[_-]?key|signature))")
PERSON_KEY = (r"(?:[\w.-]*(?:customer|first|last|full|contact|recipient|sender|employee|driver|user)[_-]?name|"
              r"[\w.-]*(?:phone|mobile|aadhaar|passport|ssn|date_of_birth|dob|street|home_address|postal_address)"
              r"(?:_?(?:number|no))?)")
SERVICE_MAIL = re.compile(r"gserviceaccount\.com$|^(?:no-?reply|git)@", re.I)

RULES = [
    ("SECRET", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), 0),
    ("SECRET", re.compile(r"\b(?:Bearer|Basic)\s+([A-Za-z0-9._~+/=-]{8,})", re.I), 1),
    ("SECRET", re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]*"), 0),
    ("SECRET", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), 0),
    ("SECRET", re.compile(r"\bAIza[\w-]{30,}"), 0),
    ("SECRET", re.compile(r"\b(?:gh[pousr]_|github_pat_|xox[abprs]-|sk-|ya29\.)[\w.-]{10,}"), 0),
    ("SECRET", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:([^\s@/]+)@", re.I), 1),
    ("SECRET?", re.compile(r"\b(" + SECRET_KEY + r")\b[\"']?\s*[:=]\s*[\"']?([^\s\"',;&}\]]+)", re.I), 2),
    ("PERSON", re.compile(r"\b" + PERSON_KEY + r"\b[\"']?\s*[:=]\s*(?:\"([^\"]+)\"|'([^']+)'|([^\s,;}\]]+))", re.I), -1),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), 0),
    ("CARD?", re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), 0),
    ("PHONE", re.compile(r"\+\d{1,3}[ -]?\d{3,5}[ -]?\d{3,5}(?:[ -]?\d{2,4})?\b"), 0),
    ("SECRET~", re.compile(r"(?<![\w/.-])[A-Za-z0-9_+=-]{28,}(?![\w/.-])"), 0),
]


def _looks_secret(key, value):
    if re.search(r"password|passwd|pwd|passphrase", key, re.I):
        return True
    if value.startswith("[") or value.lower() in ("none", "null", "true", "false"):
        return False
    return len(value) >= 6 and bool(re.search(r"\d", value) and re.search(r"[A-Za-z]", value)) and not re.fullmatch(
        r"[a-z]+(?:[_/.-][a-z0-9]+)+", value)


def _random_looking(value):
    if re.fullmatch(r"[0-9a-f-]+", value, re.I):  # commit hashes, UUIDs
        return False
    switches = len(re.findall(r"(?<=[A-Za-z])\d|(?<=\d)[A-Za-z]", value))
    entropy = -sum(p * math.log2(p) for p in (value.count(c) / len(value) for c in set(value)))
    return switches >= 5 and entropy > 3.8


def _luhn(value):
    digits = [int(c) for c in value if c.isdigit()]
    total = sum(d if i % 2 == 0 else sum(divmod(d * 2, 10)) for i, d in enumerate(reversed(digits)))
    return total % 10 == 0 and len(set(digits)) > 1


class Redactor:
    """Gives each distinct secret one stable label, so a changed secret is visible but never readable."""

    def __init__(self):
        self.labels = {}
        self.counts = {}

    def _label(self, kind, value):
        if value not in self.labels:
            self.counts[kind] = self.counts.get(kind, 0) + 1
            self.labels[value] = f"[{kind}_{self.counts[kind]}]"
        return self.labels[value]

    def mask(self, text):
        for kind, pattern, group in RULES:
            text = pattern.sub(lambda m, k=kind, g=group: self._replace(m, k, g), text)
        return text

    def person(self, name):
        return self._label("PERSON", name)

    def _replace(self, match, kind, group):
        if group == -1:
            group = next(i for i in range(1, match.re.groups + 1) if match.group(i) is not None)
        whole, value = match.group(0), match.group(group)
        if re.fullmatch(r"\[[A-Z]+_\d+\]?", value):
            return whole
        if kind == "SECRET?" and not _looks_secret(match.group(1), value):
            return whole
        if kind == "SECRET~" and not _random_looking(value):
            return whole
        if kind == "CARD?" and not _luhn(value):
            return whole
        if kind == "EMAIL" and SERVICE_MAIL.search(value):
            return whole
        start = match.start(group) - match.start()
        return whole[:start] + self._label(kind.rstrip("?~"), value) + whole[start + len(value):]
