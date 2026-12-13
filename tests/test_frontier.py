import hashlib
import json
from pathlib import Path

import pytest
from glsim.state import TxStatus


BASE = "https://www.rfc-editor.org/rfc/rfc"


def dataset():
    return json.loads(Path(__file__).with_name("http.json").read_text(encoding="utf-8"))


def response(body, status=200):
    if not isinstance(body, bytes):
        body = json.dumps(body).encode("utf-8")
    return {"ok": {"response": {"status": status, "headers": {}, "body": body}}}


def use(chain, data):
    def respond(request, _):
        key = request["url"].removeprefix(BASE).removesuffix(".json")
        return response(data[key])

    chain.respond = respond


def audit(chain, key, citations):
    return json.loads(chain.call("audit", key, citations))


def test_split_and_audit(chain):
    use(chain, dataset())
    result = chain.vote("7230")
    assert result.status == TxStatus.FINALIZED and result.error is None
    assert result.votes == ["agree"] * 5
    key = result.result
    saved = chain.call("get_snapshot", key)
    assert hashlib.sha256(saved.encode()).hexdigest() == key
    assert key == chain.call("last_capture", "7230")
    assert len(chain.calls) == 18
    assert audit(chain, key, "9110,9112")["status"] == "FULL_SET"
    part = audit(chain, key, "9110,8615,7230,9999")
    assert part == {
        "status": "PARTIAL_SET", "root": "7230", "required": ["9110", "9112"],
        "covered": ["9110"], "missing": ["9112"], "missing_paths": [["7230", "9112"]],
        "superseded_citations": ["7230"], "other_citations": ["9999"],
        "update_only_citations": ["8615"],
    }
    assert audit(chain, key, "8615")["status"] == "NONE_CITED"
    assert audit(chain, key, "")["missing"] == ["9110", "9112"]
    assert len(chain.calls) == 18


def test_converging_paths_are_fetched_once(chain):
    use(chain, dataset())
    key = chain.call("capture", "2616")
    assert len(chain.calls) == 10
    report = audit(chain, key, "9110")
    assert report["missing_paths"] == [["2616", "7234", "9111"], ["2616", "7230", "9112"]]
    assert audit(chain, key, "9112, 9110, 9111")["status"] == "FULL_SET"


def test_unsuperseded_root(chain):
    use(chain, dataset())
    key = chain.call("capture", "9110")
    assert audit(chain, key, "9110")["status"] == "NO_SUCCESSOR"


def test_same_dag_with_reordered_fields_and_changed_prose(chain):
    data = dataset()

    def respond(req, count):
        key = req["url"].removeprefix(BASE).removesuffix(".json")
        entry = dict(data[key], title=f"Editorial version {count}")
        if count % 2:
            entry["obsoleted_by"] = entry["obsoleted_by"][::-1]
        return response(entry)

    chain.respond = respond
    voted = chain.vote("7230")
    assert voted.votes == ["agree"] * 5 and voted.error is None
    assert voted.result == chain.call("capture", "7230")


def test_different_graph_is_rejected_and_history_is_preserved(chain):
    data = dataset()
    use(chain, data)
    old = chain.call("capture", "7230")
    before = chain.call("get_snapshot", old)
    chain.calls.clear()

    def differ(req, count):
        key = req["url"].removeprefix(BASE).removesuffix(".json")
        doc = dict(data[key])
        if count == 1:
            doc["obsoleted_by"] = ["RFC9110"]
        return response(doc)

    chain.respond = differ
    vote = chain.vote("7230")
    assert vote.status == TxStatus.UNDETERMINED and vote.votes == ["disagree"] * 5
    assert vote.result and vote.result != old
    assert chain.read_restored("last_capture", "7230") == old
    assert chain.read_restored("get_snapshot", old) == before
    assert chain.read_restored("get_snapshot", vote.result) == ""


@pytest.mark.parametrize("bad", ["RFC7230", "07230", "https://example.org", "1", "１２３４", "../7230"])
def test_invalid_root_has_no_io(chain, bad):
    with pytest.raises(Exception, match="bare RFC"):
        chain.call("capture", bad)
    assert not chain.calls


@pytest.mark.parametrize("bad", ["9110,9110", "9110,", "RFC9112", "0", "a" * 257])
def test_invalid_citations_and_unknown_id(chain, bad):
    use(chain, dataset())
    key = chain.call("capture", "7230")
    assert audit(chain, key, bad)["status"] == "INVALID_CITATIONS"
    assert audit(chain, "unknown", bad)["status"] == "UNKNOWN_SNAPSHOT"


@pytest.mark.parametrize("fault", [
    "identity", "forward", "back", "cycle", "duplicate", "oversize", "absent", "bad_key", "http", "budget",
])
def test_incomplete_or_untrusted_graph_cannot_be_saved(chain, fault):
    data = dataset()
    if fault == "identity":
        data["7230"]["doc_id"] = "RFC9999"
    if fault == "forward":
        data["9112"]["obsoletes"] = []
    if fault == "back":
        data["9110"]["obsoletes"].append("RFC9112")
    if fault == "cycle":
        data["9110"]["obsoleted_by"] = ["RFC7230"]
        data["7230"]["obsoletes"].append("RFC9110")
    if fault == "duplicate":
        data["7230"]["obsoleted_by"].append("RFC9110")
    if fault == "absent":
        del data["9112"]["obsoleted_by"]
    if fault == "budget":
        data["7230"]["obsoleted_by"] = [f"RFC{i}" for i in range(8000, 8010)]
    use(chain, data)
    if fault == "http":
        chain.respond = lambda *_: response(data["7230"], 503)
    if fault == "oversize":
        chain.respond = lambda *_: response(b" " * 65537)
    if fault == "bad_key":
        chain.respond = lambda *_: response(b'{"doc_id":"RFC7230","doc_id":"RFC7230",'
                                           b'"obsoletes":[],"obsoleted_by":[],"updated_by":[]}')
    with pytest.raises(Exception, match="Cannot verify"):
        chain.call("capture", "7230")
    assert not chain.call("last_capture", "7230")
    assert 1 <= len(chain.calls) <= 10
