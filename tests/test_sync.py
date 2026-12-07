"""Freshness checks: current, stale, and "not checked" must each be distinguishable.

A drift check that cannot reach upstream, or compares nothing, must never report
the same result as one that compared everything and found it current.

    python3 -m pytest tests/test_sync.py -q
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import sync_aws_pack, sync_fedramp  # noqa: E402

# --- AWS managed-rule index --------------------------------------------------

RULES = {
    "access-keys-rotated": {"identifier": "ACCESS_KEYS_ROTATED",
                            "parameters": ["maxAccessKeyAge"], "packs": ["a.yaml"]},
    "root-account-mfa-enabled": {"identifier": "ROOT_ACCOUNT_MFA_ENABLED",
                                 "parameters": [], "packs": ["a.yaml", "b.yaml"]},
}


def _doc(rules, packs=2):
    return {"_meta": {"packs_read": packs, "rules": len(rules), "derived_on": "2026-01-01"},
            "rules": rules}


@pytest.fixture
def aws(tmp_path, monkeypatch):
    index = tmp_path / "index.json"
    index.write_text(json.dumps(_doc(RULES)))
    monkeypatch.setattr(sync_aws_pack, "INDEX", index)

    def upstream(doc=None, exc=None):
        def build():
            if exc is not None:
                raise exc
            return doc
        monkeypatch.setattr(sync_aws_pack.build_aws_index, "build", build)
    return index, upstream


def test_aws_current(aws):
    _, upstream = aws
    upstream(_doc(copy.deepcopy(RULES)))
    assert sync_aws_pack.main(["--check"]) == sync_aws_pack.CURRENT


def test_aws_rule_changed_inside_unchanged_pack_count_is_stale(aws):
    _, upstream = aws
    rules = copy.deepcopy(RULES)
    rules["access-keys-rotated"]["parameters"] = ["maxAccessKeyAge", "extra"]
    upstream(_doc(rules, packs=2))
    assert sync_aws_pack.main(["--check"]) == sync_aws_pack.STALE


def test_aws_identifier_change_is_stale(aws):
    _, upstream = aws
    rules = copy.deepcopy(RULES)
    rules["root-account-mfa-enabled"]["identifier"] = "ROOT_MFA"
    upstream(_doc(rules))
    assert sync_aws_pack.main(["--check"]) == sync_aws_pack.STALE


def test_aws_added_rule_is_stale(aws):
    _, upstream = aws
    rules = copy.deepcopy(RULES)
    rules["new-rule"] = {"identifier": "NEW_RULE", "parameters": [], "packs": ["c.yaml"]}
    upstream(_doc(rules, packs=3))
    assert sync_aws_pack.main(["--check"]) == sync_aws_pack.STALE


def test_aws_unreachable_is_not_checked(aws):
    _, upstream = aws
    upstream(exc=OSError("network down"))
    assert sync_aws_pack.main(["--check"]) == sync_aws_pack.NOT_CHECKED


def test_aws_partial_read_is_not_checked(aws):
    _, upstream = aws
    upstream(exc=SystemExit("1 pack(s) could not be read"))
    assert sync_aws_pack.main(["--check"]) == sync_aws_pack.NOT_CHECKED


def test_aws_empty_upstream_is_not_checked(aws):
    _, upstream = aws
    upstream(_doc({}))
    assert sync_aws_pack.main(["--check"]) == sync_aws_pack.NOT_CHECKED


def test_aws_update_writes_upstream_index(aws):
    index, upstream = aws
    rules = copy.deepcopy(RULES)
    rules["new-rule"] = {"identifier": "NEW_RULE", "parameters": [], "packs": ["c.yaml"]}
    upstream(_doc(rules, packs=3))
    assert sync_aws_pack.main(["--update"]) == sync_aws_pack.CURRENT
    assert set(json.loads(index.read_text())["rules"]) == set(rules)


# --- FedRAMP snapshot --------------------------------------------------------

SNAP = {"info": {"version": "1", "last_updated": "2026-01-01"},
        "KSI": {"IAM": {"indicators": {"KSI-IAM-MFA": {"name": "MFA", "controls": ["ia-2"]}}}}}


@pytest.fixture
def fedramp(tmp_path, monkeypatch):
    snap = tmp_path / "snapshot.json"
    snap.write_bytes(json.dumps(SNAP).encode())
    monkeypatch.setattr(sync_fedramp, "SNAPSHOT", snap)

    def upstream(raw=None, exc=None):
        def fetch(url):
            if exc is not None:
                raise exc
            return raw
        monkeypatch.setattr(sync_fedramp, "_fetch", fetch)
    return snap, upstream


def test_fedramp_current(fedramp):
    snap, upstream = fedramp
    upstream(snap.read_bytes())
    assert sync_fedramp.main(["--check"]) == 0


def test_fedramp_moved_is_stale(fedramp):
    _, upstream = fedramp
    moved = copy.deepcopy(SNAP)
    moved["info"]["version"] = "2"
    moved["KSI"]["IAM"]["indicators"]["KSI-IAM-NEW"] = {"name": "new", "controls": []}
    upstream(json.dumps(moved).encode())
    assert sync_fedramp.main(["--check"]) == 1


def test_fedramp_unreachable_is_not_checked(fedramp):
    _, upstream = fedramp
    upstream(exc=OSError("network down"))
    assert sync_fedramp.main(["--check"]) == 2
