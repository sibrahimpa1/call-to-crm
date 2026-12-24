"""The published page: self-contained, locked down, and every address it ever had still opens."""
import base64
import hashlib
import json
import re

import pytest

from debrief import sitebuild


@pytest.fixture(scope="module")
def html(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "index.html"
    sitebuild.build(out)
    return out.read_text()


def test_only_the_pages_own_script_may_run(html):
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', html).group(1)
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert len(scripts) == 1 and "default-src 'none'" in policy and "unsafe-eval" not in policy
    assert f"script-src 'sha256-{base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()}'" in policy
    assert not re.search(r"\son\w+=\"", html)


def test_the_data_cannot_close_its_own_tag(html):
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1)
    d = json.loads(data)
    assert len(d["past"]) == 5 and set(d["states"]) == set(d["crm"])


def test_old_addresses_still_open(html):
    for old in ("rules", "evals", "sources", "crm", "admin"):
        assert re.search(rf'\b{old}: "settings/\w+"', html), old
    for view in ("calls", "call", "deals", "forecast", "approvals", "ask", "settings"):
        assert f"A.views.{view} = " in html, view


def test_no_tour_and_the_demo_is_marked(html):
    assert "coach" not in html and "Take the tour" not in html
    assert '<a href="https://github.com/sibrahimpa1/call-to-crm">Demo data</a>' in html


def test_the_page_holds_no_unredacted_number(html):
    assert "555-0142" not in html
