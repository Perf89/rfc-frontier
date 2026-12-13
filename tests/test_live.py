"""Opt-in replay through GLSim with fresh RFC Editor responses and no deployment."""

import json
import os
from urllib.request import urlopen

import pytest


@pytest.mark.skipif(os.environ.get("RFC_LIVE") != "1", reason="set RFC_LIVE=1 to contact RFC Editor")
def test_live_http_split(chain):
    def fetch(request, _):
        with urlopen(request["url"], timeout=15) as response:
            return {"ok": {"response": {
                "status": response.status, "body": response.read(65537), "headers": {},
            }}}

    chain.respond = fetch
    key = chain.call("capture", "7230")
    print("Live snapshot", key)
    report = json.loads(chain.call("audit", key, "8615,9110"))
    print(report)
    assert report["missing"] == ["9112"]
    assert report["update_only_citations"] == ["8615"]
    assert json.loads(chain.call("audit", key, "9110,9112"))["status"] == "FULL_SET"
