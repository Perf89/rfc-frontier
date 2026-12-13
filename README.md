# RFC Frontier

An engineering team replaces an old protocol reference in a specification. Which references are still missing? **RFC Frontier** records the complete chain of replacements for a single RFC and checks many proposed reading lists against the same snapshot.

[Single-file GenLayer contract](contracts/rfc_frontier.py) · [GenLayer Studio](https://studio.genlayer.com/) · [RFC Editor relationship definitions](https://www.rfc-editor.org/series/rfc/)

## The HTTP example

[RFC 7230](https://www.rfc-editor.org/info/rfc7230/) was superseded by both [RFC 9110](https://www.rfc-editor.org/info/rfc9110/) and [RFC 9112](https://www.rfc-editor.org/info/rfc9112/). [RFC 8615](https://www.rfc-editor.org/info/rfc8615/) updated RFC 7230. A team that cites 9110 and 8615 still needs 9112 under a policy requiring every terminal replacement.

~~~text
                 ┌── 9110   HTTP Semantics
7230 ────────────┤
                 └── 9112   HTTP/1.1

7230 ··· update ··· 8615   Well-Known Uniform Resource Identifiers
~~~

The contract answers one precise question about bibliography coverage. Protocol conformance, errata, current best practice and the relevance of individual sections require separate review.

## Verified Studionet deployment

[Open the contract in GenLayer Explorer](https://explorer-studio.genlayer.com/address/0xB8AeB5739cB0948621D33Be0387471D4b77d26B2) · [Deployment transaction](https://explorer-studio.genlayer.com/tx/0x9d831af4f49a2881491ab335626ecb465c7bc506c5bff2a19f2a9138c1dd60dc)

On **December 13, 2026**, the deployment and capture reached `FINALIZED` with `SUCCESS` in normal consensus mode on chain 61999. The deployed source matches [rfc_frontier.py](https://github.com/Perf89/rfc-frontier/blob/5631225ad74a8504feedef2c3b8a811a303f3138/contracts/rfc_frontier.py).

| Operation | Result | Snapshot ID |
| --- | --- | --- |
| [Capture RFC 7230](https://explorer-studio.genlayer.com/tx/0x9f8a122a6fc575ac4a06a28dc1233165b0fe05984acaa79b8931a627fe4afd51) | Three RFCs | `42dcf13cd4b49480434454dc9a4779d3c576e7c09b774450b4b4af1db265c6fb` |

The seven finalized reads included the lookup, the receipt and all five citation checks below. Try `audit` on the existing snapshot with `9110,8615`. The result identifies the missing path `7230 → 9112` and reports 8615 as an update.

~~~text
Address   0xB8AeB5739cB0948621D33Be0387471D4b77d26B2
SHA-256   1ee014f4661a52836e7c164755cf37124140906cdcab49c755180cf9927872fb
~~~

## Reproduce in Studio

Load [rfc_frontier.py](contracts/rfc_frontier.py) with the first-line runner comment intact. Deploy with **no constructor arguments**. All method inputs are strings. Enter the bare values without surrounding quotes.

1. In Write, call `capture` with `root` set to `7230`. Wait for finalization.
2. In Read, call `last_capture` with `root` set to `7230`. Copy the 64-character result into `snapshot_id` for the following calls. Prefer the ID from your own transaction if multiple writers are active.
3. Inspect `get_snapshot(snapshot_id)` to see all three nodes. Run `audit(snapshot_id, citations)` using each input below. Every audit reads only stored state.

| citations | Expected status | Evidence |
| --- | --- | --- |
| `9110,9112` | `FULL_SET` | Both terminal RFCs covered |
| `9110,8615` | `PARTIAL_SET` | Missing path `7230 → 9112`, update-only citation `8615` |
| `8615` | `NONE_CITED` | Both 9110 and 9112 missing |
| `7230,9112` | `PARTIAL_SET` | Superseded citation 7230, missing 9110 |
| `9110,9110` | `INVALID_CITATIONS` | Duplicate input |

In the local replay the snapshot ID was `42dcf13cd4b49480434454dc9a4779d3c576e7c09b774450b4b4af1db265c6fb`. Use the ID returned by your deployment. Published relationship metadata can change.

For a larger test, [RFC 2616](https://www.rfc-editor.org/info/rfc2616/) branches into six RFCs that converge on 9110, 9111 and 9112 in the fixture. Capture uses ten distinct records. A list containing only 9110 misses both the caching and HTTP/1.1 branches.

## What the validators verify

- Each validator starts at the requested root and independently downloads RFC Editor [JSON metadata](https://www.rfc-editor.org/rfc/rfc7230.json) with `gl.nondet.web.get`. Input cannot choose a host or supply a URL.
- The traversal follows every `obsoleted_by` edge once per destination and verifies reciprocal `obsoletes` links. Nodes shared by two branches are visited once. Cycle detection runs separately. Update edges are recorded but never expanded.
- The validator compares canonical graphs using [GenLayer's equivalence principle](https://docs.genlayer.com/developers/intelligent-contracts/equivalence-principle). Array order and prose changes have no effect. A different edge, missing record or changed update set cannot validate the same successful proposal.
- A successful capture stores a SHA-256 addressed receipt over schema, root and normalized graph. Repeated identical captures reuse the ID. `last_capture` is a mutable lookup for convenience. Pin a specific receipt when comparing reports over time.
- Deterministic breadth-first search provides one shortest path per missing terminal, using numeric order for ties. `FULL_SET` allows additional citations and reports them separately. `NO_SUCCESSOR` describes a root with no outgoing replacement edge. Missing IDs return `UNKNOWN_SNAPSHOT` from `audit` and an empty string from the lookup methods.

## Bounds and assumptions

Root and citation IDs are bare 4–5 digit numbers from 1000 through 99999. An audit accepts up to 32 distinct comma-separated references in 256 characters. A capture reads at most ten documents of up to 64 KiB each, with at most 64 entries per relationship list. Unsupported numbers, incomplete data and oversized graphs stop capture. The contract never labels a truncated branch complete. Availability, latency and accuracy of the RFC Editor feed remain dependencies. The graph records what validators observed at capture time.

## Local verification

Use Python 3.12 and a fresh virtual environment. The [GenLayer testing suite](https://docs.genlayer.com/developers/intelligent-contracts/testing) downloads the pinned runner on first use.

~~~sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
GENVM_VERSION=v0.2.16 genvm-lint check contracts/rfc_frontier.py
python -m pytest -q tests/test_frontier.py
RFC_LIVE=1 python -m pytest -q -s tests/test_live.py
~~~

The 26 offline cases replay [a relationship-only fixture](tests/http.json) extracted from ten RFC Editor records. GLSim runs the leader and five validator callbacks for agreement and disagreement. The optional live test fetches three actual records locally. It submits no transaction. GLSim 0.29.2 keeps its old Python proxy after a rejected proposal, so the rollback assertion reads the restored storage root directly. The test fixture also defers temporary file cleanup on Windows. Network finality must be checked on the deployed contract.
