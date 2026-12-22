"""Works out what depends on what, from configuration, SQL and code. No platform names are built in."""
import re
from collections import deque

from .evidence import place_of

UP = {"depends_on", "dependson", "upstream", "upstreams", "inputs", "input", "reads", "reads_from", "read_from", "source",
      "sources", "requires", "needs", "parents", "consumes", "source_table", "source_tables", "source_topic", "sql", "query_file",
      "contract", "schema_file", "script", "model", "file", "dependencies", "depends", "after", "subscription", "topic", "topics"}
DOWN = {"outputs", "output", "writes", "writes_to", "write_to", "target", "targets", "destination", "destinations", "sink",
        "downstream", "downstreams", "output_table", "sink_table", "consumers", "produces", "publishes", "publishes_to", "triggers", "children",
        "target_table", "destination_table", "consumed_by", "used_by", "shared_by", "feeds"}
MAPS = {"dependencies": "up", "depends_on": "up", "upstream": "up", "lineage": "up", "downstream": "down", "consumers": "down"}
NAMES = ("id", "name", "task_id", "job", "job_name", "service", "table", "component", "node", "dag_id", "dag", "pipeline", "workflow",
         "entity", "target", "rule")
WHOLE = ("name", "dag", "dag_id", "pipeline", "workflow", "job", "job_name")
PARTS = {"tasks", "steps", "jobs", "stages", "models", "nodes", "activities"}
SQL_WRITE = re.compile(r"\b(?:INSERT\s+(?:OVERWRITE\s+)?(?:INTO\s+)?(?:TABLE\s+)?|MERGE\s+INTO\s+|"
                       r"CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?(?:TABLE|VIEW|MATERIALIZED\s+VIEW)\s+"
                       r"(?:IF\s+NOT\s+EXISTS\s+)?)[`\"]?([\w.$-]+)", re.I)
SQL_READ = re.compile(r"\b(?:FROM|JOIN|USING)\s+[`\"]?([A-Za-z_][\w.$-]*)", re.I)
SQL_CTE = re.compile(r"(?:\bWITH\s+(?:RECURSIVE\s+)?|\)\s*,\s*)([A-Za-z_]\w*)\s+AS\s*\(", re.I)
DBT = re.compile(r"\{\{\s*(?:ref|source)\s*\(([^)]*)\)\s*\}\}")
NODE = re.compile(r"^[A-Za-z_][\w./<>:-]{2,}$")


class Graph:
    def __init__(self):
        self.parents, self.children, self.why, self.sections = {}, {}, {}, {}

    def edge(self, upstream, downstream, record):
        upstream, downstream = str(upstream).strip(), str(downstream).strip()
        if upstream == downstream or not NODE.match(upstream) or not NODE.match(downstream):
            return
        self.parents.setdefault(downstream, set()).add(upstream)
        self.children.setdefault(upstream, set()).add(downstream)
        self.why.setdefault((upstream, downstream), record)

    @property
    def nodes(self):
        return set(self.parents) | set(self.children)

    def owner(self, source, parent, places):
        """The component a configuration section belongs to: itself, or the nearest enclosing section that is one."""
        probe = parent
        while probe:
            for name in (self.sections.get((source, probe)), re.sub(r"\[\d+\]", "", probe.rpartition(".")[2])):
                if name in places:
                    return name
            probe = probe.rpartition(".")[0]
        # A flat settings file belongs to the job it is named after.
        plain = lambda n: re.sub(r"[-_\s]", "", str(n).lower())
        own = {plain(p): p for p in places}.get(plain(place_of(source) or ""))
        return own or self.sections.get((source, parent))

    def declared_in(self, source, places):
        """The components that one configuration file sets up."""
        return {name for (where, _), name in self.sections.items() if where == source and name in places}

    def _walk(self, start, step):
        seen, queue = {}, deque([(start, 0)])
        while queue:
            node, distance = queue.popleft()
            for nxt in sorted(step.get(node, ())):
                if nxt not in seen and nxt != start:
                    seen[nxt] = distance + 1
                    queue.append((nxt, distance + 1))
        return seen

    def upstream(self, node):
        """Everything this node depends on, with its distance."""
        return self._walk(node, self.parents)

    def downstream(self, node):
        return self._walk(node, self.children)

    def path(self, upstream, downstream):
        """One shortest dependency path as a list of (upstream, downstream) edges."""
        back, queue = {downstream: None}, deque([downstream])
        while queue:
            node = queue.popleft()
            if node == upstream:
                out = []
                while back[node] is not None:
                    out.append((node, back[node]))
                    node = back[node]
                return out
            for parent in sorted(self.parents.get(node, ())):
                if parent not in back:
                    back[parent] = node
                    queue.append(parent)
        return []

    def named_in(self, text):
        """Nodes that the text mentions as whole words."""
        found = set()
        for node in self.nodes | set(self.sections.values()):
            # "orders" is not "orders-old", but a dotted name such as "a.b.c" is still itself in "a.b.c-value".
            end = r"(?!\w)" if re.search(r"\w[./]\w", node or "") else r"(?![\w-])"
            if node and node.lower() in text.lower() and re.search(r"(?<![\w-])" + re.escape(node) + end, text, re.I):
                found.add(node)
        return found


def section_of(key):
    """'tasks.load.retries' -> 'tasks.load'; list indexes on the last part are dropped first."""
    key = re.sub(r"(\[\d+\])+$", "", key)
    return key.rpartition(".")[0], key.rpartition(".")[2]


def build_graph(store):
    g = Graph()
    sections = {}
    for r in store.of("config"):
        parent, leaf = section_of(r.fields["key"])
        sections.setdefault((r.source, parent), {}).setdefault(leaf.lower(), []).append(r)
    files = {r.source for r in store.records if r.kind in ("code", "config", "doc")}
    by_tail = {}
    for name in files:
        parts = name.split("/")
        for i in range(len(parts)):
            by_tail.setdefault("/".join(parts[i:]), name)

    def as_node(value):
        """File references are normalised so that a config mention and the file itself are one node."""
        value = str(value).strip().strip("./")
        full = by_tail.get(value)
        return short(store, full) if full and re.search(r"\.\w{1,5}$", value) else str(value).strip()

    for (source, parent), leaves in sections.items():
        owner = next((leaves[n][0].fields["value"] for n in NAMES if n in leaves and NODE.match(str(leaves[n][0].fields["value"]))),
                     None) or re.sub(r"\[\d+\]", "", parent.rpartition(".")[2])
        g.sections[(source, parent)] = owner
        if leaves.keys() & {"topic", "topics", "subscription", "source"} and "table" in leaves and owner != str(leaves["table"][0].fields["value"]):
            g.edge(owner, as_node(leaves["table"][0].fields["value"]), leaves["table"][0])
        froms = [r for k in ("from", "upstream", "source", "parent") for r in leaves.get(k, [])]
        tos = [r for k in ("to", "downstream", "target", "child", "destination") for r in leaves.get(k, [])]
        named = any(n in leaves for n in NAMES if n != "target")
        if froms and tos and not named:
            for a in froms:
                for b in tos:
                    g.edge(as_node(a.fields["value"]), as_node(b.fields["value"]), a)
            continue
        container = re.sub(r"\[\d+\]", "", parent.rpartition(".")[2]).lower()
        for leaf, records in leaves.items():
            for r in records:
                for value in re.split(r",\s*", str(r.fields["value"])):
                    if container in MAPS and leaf not in UP | DOWN:
                        pair = (as_node(value), leaf) if MAPS[container] == "up" else (leaf, as_node(value))
                        g.edge(*pair, r)
                    elif leaf in UP:
                        g.edge(as_node(value), owner, r)
                    elif leaf in DOWN:
                        g.edge(owner, as_node(value), r)
    for (source, parent), owner in list(g.sections.items()):
        # A file that names one pipeline and lists its tasks: changing the pipeline changes the tasks.
        above, _, _ = re.sub(r"\[\d+\]", "", parent).rpartition(".")
        top = sections.get((source, ""), {})
        whole = next((top[n][0] for n in WHOLE if n in top), None)
        if above in PARTS and whole is not None:
            g.edge(whole.fields["value"], owner, whole)
    for r in store.of("code"):
        _code_edges(g, store, r, {short(store, f): f for f in files})
    for d in store.datasets:
        # Daily files sit between the task that writes their folder and the tasks that read it.
        for folder in [n for n in g.nodes if d.group.startswith(n.rstrip("/") + "/")]:
            why = next(iter(g.why[e] for e in g.why if folder in e))
            for reader in sorted(g.children.get(folder, ())):
                g.edge(d.group, reader, why)
            g.edge(folder, d.group, why)
    return g


def short(store, source):
    """Path inside its repository, which is how commits and configuration refer to it."""
    for repo in store.repos:
        if source and repo != "." and source.startswith(repo + "/"):
            return source[len(repo) + 1:]
    return source


def _code_edges(g, store, record, files):
    name, text = short(store, record.source), record.text
    stem = re.sub(r"\.\w+$", "", name.rpartition("/")[2])
    if name.endswith((".sql", ".sqlx")) or DBT.search(text):
        body = re.sub(r"--[^\n]*|/\*.*?\*/", " ", text, flags=re.S)
        local = {c.lower() for c in SQL_CTE.findall(body)}
        writes = set(SQL_WRITE.findall(body)) or {stem}
        reads = {t for t in SQL_READ.findall(body) if t.lower() not in local and t.lower() not in ("select", "unnest")}
        for args in DBT.findall(body):
            reads.add(re.findall(r"['\"]([^'\"]+)['\"]", args)[-1])
        for target in writes:
            g.edge(name, target, record)
            for table in reads:
                g.edge(table, target, record)
        return
    for line in text.splitlines():
        if ">>" in line and not line.strip().startswith(("#", "//")):
            stages = [re.findall(r"[A-Za-z_]\w+", part) for part in line.split(">>")]
            if all(stages) and re.fullmatch(r"[\w\s\[\],>()]+", line.strip()):
                for left, right in zip(stages, stages[1:]):
                    for a in left:
                        for b in right:
                            g.edge(a, b, record)
    for node in re.findall(r"\b(?:def|class|function|task_id\s*=|dag_id\s*=)\s*['\"]?([A-Za-z_]\w+)", text):
        if node in g.nodes:
            g.edge(name, node, record)
    for module in re.findall(r"^\s*(?:from|import)\s+([\w.]+)", text, re.M):
        tail = module.strip(".").replace(".", "/") + ".py"
        for other in files:
            if other != name and other.endswith("/" + tail) or other == tail:
                g.edge(other, name, record)
