# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

"""Capture the RFC Editor replacement graph, then audit citation sets offline."""

import hashlib
import json
import re

from genlayer import TreeMap, gl


BASE = "https://www.rfc-editor.org/rfc/rfc"
LIMIT = 10
FIELDS = ("obsoletes", "obsoleted_by", "updated_by")


def pack(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def valid(number: str) -> bool:
    return isinstance(number, str) and re.fullmatch(r"[1-9][0-9]{3,4}", number) is not None


def unique_keys(pairs) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def fetch(number: str) -> dict:
    if not valid(number):
        raise ValueError("Unsupported RFC identifier")
    response = gl.nondet.web.get(BASE + number + ".json")
    if response.status != 200 or not 1 <= len(response.body) <= 65536:
        raise ValueError("Metadata unavailable")
    raw = json.loads(response.body.decode("utf-8"), object_pairs_hook=unique_keys)
    if not isinstance(raw, dict) or raw.get("doc_id") != "RFC" + number:
        raise ValueError("Wrong RFC document")
    node = {}
    for field in FIELDS:
        values = raw.get(field)
        if not isinstance(values, list) or len(values) > 64:
            raise ValueError("Invalid or missing relationship list")
        # Older references can be in the back-links of a modern document.
        # We keep the editor's zero padding but never expand them as URLs.
        ids = []
        for ref in values:
            if (not isinstance(ref, str) or not re.fullmatch(r"RFC(?:[0-9]{4}|[1-9][0-9]{4})", ref)
                    or ref[3:] in ("0000", number) or ref[3:] in ids):
                raise ValueError("Invalid RFC relationship")
            ids.append(ref[3:])
        node[field] = sorted(ids, key=int)
    return node


def paths_from(root: str, nodes: dict) -> dict:
    """Check reciprocal metadata and acyclicity. Keep one shortest path per node."""
    if root not in nodes or len(nodes) > LIMIT:
        raise ValueError("Missing root or graph too large")
    queue = [root]
    paths = {root: [root]}
    incoming = {key: 0 for key in nodes}
    for parent in queue:
        for child in nodes[parent]["obsoleted_by"]:
            if child not in nodes or parent not in nodes[child]["obsoletes"]:
                raise ValueError("Incomplete replacement edge")
            incoming[child] += 1
            if child not in paths:
                paths[child] = paths[parent] + [child]
                queue.append(child)
        for ancestor in nodes[parent]["obsoletes"]:
            if ancestor in nodes and parent not in nodes[ancestor]["obsoleted_by"]:
                raise ValueError("Unconfirmed reverse edge")
    if len(paths) != len(nodes):
        raise ValueError("Disconnected graph")
    # A split can merge again. A repeated visit alone does not prove a cycle.
    ready = [key for key in nodes if incoming[key] == 0]
    for key in ready:
        for child in nodes[key]["obsoleted_by"]:
            incoming[child] -= 1
            if incoming[child] == 0:
                ready.append(child)
    if len(ready) != len(nodes):
        raise ValueError("Circular replacement")
    return paths


def observe(root: str) -> str:
    queue = [root]
    nodes = {}
    for number in queue:
        node = fetch(number)
        nodes[number] = node
        for child in node["obsoleted_by"]:
            if child not in queue:
                if len(queue) >= LIMIT:
                    raise ValueError("Replacement tree exceeds capture budget")
                queue.append(child)
    paths_from(root, nodes)
    return pack(nodes)


def assess(snapshot: dict, citations: str) -> str:
    if len(citations) > 256:
        return pack({"status": "INVALID_CITATIONS"})
    given = [x.strip() for x in citations.split(",")] if citations.strip() else []
    if len(given) > 32 or any(not valid(x) for x in given) or len(given) != len(set(given)):
        return pack({"status": "INVALID_CITATIONS"})
    root, nodes = snapshot["root"], snapshot["nodes"]
    paths = paths_from(root, nodes)
    terminal = {k for k in nodes if not nodes[k]["obsoleted_by"]}
    required = terminal - {root}
    updates = {r for node in nodes.values() for r in node["updated_by"]} - set(nodes)
    cited = set(given)
    missing = required - cited
    if not required:
        status = "NO_SUCCESSOR"
    elif not missing:
        status = "FULL_SET"
    elif required & cited:
        status = "PARTIAL_SET"
    else:
        status = "NONE_CITED"
    return pack({
        "status": status,
        "root": root,
        "required": sorted(required, key=int),
        "covered": sorted(required & cited, key=int),
        "missing": sorted(missing, key=int),
        "missing_paths": [paths[k] for k in sorted(missing, key=int)],
        "superseded_citations": sorted(cited & (set(nodes) - terminal), key=int),
        "update_only_citations": sorted(cited & updates, key=int),
        "other_citations": sorted(cited - set(nodes) - updates, key=int),
    })


class RFCFrontier(gl.Contract):
    snapshots: TreeMap[str, str]
    recent: TreeMap[str, str]

    def __init__(self) -> None:
        self.snapshots = TreeMap()
        self.recent = TreeMap()

    @gl.public.write
    def capture(self, root: str) -> str:
        if not valid(root):
            raise gl.vm.UserError("Use a bare RFC number from 1000 to 99999")

        def leader() -> str:
            try:
                return observe(root)
            except Exception:
                return ""

        def validator(proposal) -> bool:
            if not isinstance(proposal, gl.vm.Return):
                return False
            # Start from the caller's root, never from a leader-supplied list.
            # Different response order or editorial prose is immaterial.
            return proposal.calldata == leader()

        raw = gl.vm.run_nondet_unsafe(leader, validator)
        if not raw:
            raise gl.vm.UserError("Cannot verify a complete RFC graph within 10 records")
        nodes = json.loads(raw)
        paths_from(root, nodes)
        receipt = pack({"schema": 1, "root": root, "nodes": nodes})
        snapshot_id = digest(receipt)
        self.snapshots[snapshot_id] = receipt
        self.recent[root] = snapshot_id
        return snapshot_id

    @gl.public.view
    def last_capture(self, root: str) -> str:
        return self.recent.get(root, "")

    @gl.public.view
    def get_snapshot(self, snapshot_id: str) -> str:
        return self.snapshots.get(snapshot_id, "")

    @gl.public.view
    def audit(self, snapshot_id: str, citations: str) -> str:
        receipt = self.snapshots.get(snapshot_id, "")
        if not receipt:
            return pack({"status": "UNKNOWN_SNAPSHOT"})
        return assess(json.loads(receipt), citations)
