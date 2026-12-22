"""Parses JSON, YAML, TOML, INI, .env and Terraform-style files, remembering where each value sits.

parse(text, suffix) returns (value, lines). lines maps a JSON pointer such as "/tasks/load/retries" to a
line number, or is None for JSON, where the pointer itself is the location.
"""
import json
import re
import tomllib

BARE = re.compile(r"^[A-Za-z0-9_.\-/$]+$")


def scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    low = text.lower()
    if low in ("", "~", "null"):
        return None
    if low in ("true", "false"):
        return low == "true"
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text


def _strip_comment(line):
    quote = None
    for i, c in enumerate(line):
        if quote:
            quote = None if c == quote else quote
        elif c in "\"'" and (i == 0 or line[i - 1] in " :[{,=-"):
            quote = c
        elif c == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def _split_flow(text):
    parts, depth, quote, start = [], 0, None, 0
    for i, c in enumerate(text):
        if quote:
            quote = None if c == quote else quote
        elif c in "\"'":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    return [p for p in parts + [text[start:]] if p.strip()]


def flow(text):
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        return [flow(p) for p in _split_flow(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        pairs = (re.split(r"\s*[:=]\s*", p.strip(), maxsplit=1) for p in _split_flow(text[1:-1]))
        return {str(scalar(p[0])): flow(p[1]) if len(p) > 1 else None for p in pairs}
    return scalar(text)


class _Yaml:
    KEY = re.compile(r"""^("[^"]*"|'[^']*'|[^\s#\[\]{}"'&*!|>%@`][^#]*?)\s*:(?:\s+(.*))?$""")

    def __init__(self, text):
        self.lines, self.where = [], {}
        for number, raw in enumerate(text.splitlines(), 1):
            body = _strip_comment(raw.replace("\t", "  "))
            if body.strip() and body.strip() not in ("---", "..."):
                self.lines.append([number, len(body) - len(body.lstrip()), body.strip(), raw])
        self.i = 0

    def block(self, indent, pointer):
        if self.i >= len(self.lines) or self.lines[self.i][1] < indent:
            return None
        indent = self.lines[self.i][1]
        return (self.sequence if self.lines[self.i][2].startswith(("- ", "-\n")) or self.lines[self.i][2] == "-"
                else self.mapping)(indent, pointer)

    def sequence(self, indent, pointer):
        out = []
        while self.i < len(self.lines) and self.lines[self.i][1] == indent and re.match(r"-(\s|$)", self.lines[self.i][2]):
            number, _, body, _ = self.lines[self.i]
            here = f"{pointer}/{len(out)}"
            self.where[here] = number
            rest = body[1:].strip()
            if not rest:
                self.i += 1
                out.append(self.block(indent + 1, here))
            elif self.KEY.match(rest) and rest[0] not in "[{":
                self.lines[self.i][1] = indent + (len(body) - len(rest))
                self.lines[self.i][2] = rest
                out.append(self.mapping(self.lines[self.i][1], here))
            else:
                self.i += 1
                out.append(flow(rest))
        return out

    def mapping(self, indent, pointer):
        out = {}
        while self.i < len(self.lines) and self.lines[self.i][1] == indent:
            number, _, body, _ = self.lines[self.i]
            match = self.KEY.match(body)
            if not match:
                if body.startswith("- "):
                    break
                raise ValueError(f"line {number}: not a mapping entry")
            key, rest = str(scalar(match[1])), (match[2] or "").strip()
            here = f"{pointer}/{key}"
            self.where[here] = number
            self.i += 1
            if re.fullmatch(r"[|>][+-]?\d*", rest):
                parts = []
                while self.i < len(self.lines) and self.lines[self.i][1] > indent:
                    parts.append(self.lines[self.i][3].strip())
                    self.i += 1
                out[key] = "\n".join(parts)
            elif rest:
                out[key] = flow(re.sub(r"^[&!]\S+\s*", "", rest))
            elif self.i < len(self.lines) and self.lines[self.i][1] == indent and self.lines[self.i][2].startswith("- "):
                out[key] = self.sequence(indent, here)
            else:
                out[key] = self.block(indent + 1, here)
        return out


def _yaml(text):
    reader = _Yaml(text)
    value = reader.block(0, "")
    if reader.i < len(reader.lines):
        raise ValueError(f"line {reader.lines[reader.i][0]}: unexpected indentation")
    return value, reader.where


def _toml(text):
    value, where, prefix, counts = tomllib.loads(text), {}, "", {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        head = re.match(r"^(\[\[?)\s*([^\]]+?)\s*\]\]?", line)
        if head and "=" not in line.split("]")[0]:
            path = "/" + "/".join(p.strip().strip("\"'") for p in head[2].split("."))
            if head[1] == "[[":
                counts[path] = counts.get(path, -1) + 1
                path = f"{path}/{counts[path]}"
            prefix = path
            where[prefix] = number
        elif (pair := re.match(r"^([\w.\"'-]+)\s*=", line)):
            where[prefix + "/" + pair[1].strip("\"'").replace(".", "/")] = number
    return value, where


def _keyed_lines(text):
    """INI, .env, .properties and brace-style configuration such as Terraform."""
    value, where, stack = {}, {}, [("", None)]
    node = value
    for number, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r"^\s*(#|;|//).*", "", raw).strip().removeprefix("export ")
        if not line:
            continue
        section = re.fullmatch(r"\[([^\]]+)\]", line)
        if section:
            stack = [("", None)]
            node = value.setdefault(section[1], {})
            stack.append((f"/{section[1]}", value))
            where[f"/{section[1]}"] = number
        elif line.endswith("{"):
            name = ".".join(re.findall(r"[\w.-]+", line[:-1])) or "block"
            if name in node:
                name = f"{name}#{number}"
            path = f"{stack[-1][0]}/{name}"
            stack.append((path, node))
            node[name] = {}
            node = node[name]
            where[path] = number
        elif line in ("}", "},"):
            if len(stack) > 1:
                node = stack.pop()[1]
        elif (pair := re.match(r"^([\w.\-\"]+)\s*[=:]\s*(.*)$", line)):
            key = pair[1].strip('"')
            node[key] = flow(_strip_comment(pair[2]).rstrip(","))
            where[f"{stack[-1][0]}/{key}"] = number
        else:
            raise ValueError(f"line {number}: not a key and value")
    if not value:
        raise ValueError("no keys found")
    return value, where


PARSERS = {".json": lambda t: (json.loads(t), None), ".yaml": _yaml, ".yml": _yaml, ".toml": _toml}
KEYED = {".ini", ".cfg", ".conf", ".env", ".properties", ".tf", ".tfvars", ".hcl"}


def parse(text, suffix):
    if suffix in PARSERS:
        return PARSERS[suffix](text)
    if suffix in KEYED:
        return _keyed_lines(text)
    if text.lstrip()[:1] in ("{", "["):
        return json.loads(text), None
    raise ValueError("not a structured file")


def leaves(value, pointer=""):
    """Every scalar with its pointer."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from leaves(item, f"{pointer}/{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from leaves(item, f"{pointer}/{i}")
    else:
        yield pointer, value


def dotted(pointer):
    return re.sub(r"\.(\d+)(?=\.|$)", r"[\1]", pointer.strip("/").replace("/", "."))


def at(value, pointer):
    for part in [p for p in pointer.split("/") if p]:
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value
