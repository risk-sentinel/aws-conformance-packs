#!/usr/bin/env python3
"""Check the vendored AWS managed-rule index against upstream, or refresh it.

    python3 tools/sync_aws_pack.py --check     # 0 current, 1 stale, 2 not checked
    python3 tools/sync_aws_pack.py --update    # rebuild the index from upstream

The check rebuilds the index in memory from every upstream pack and compares it
rule by rule, so a rule changed inside an existing pack is drift even when the
pack count is unchanged.

An ADDED rule may mean a `not_in_aws_pack` declaration is now stale and the rule
can be verified properly. That direction of drift is worth acting on too.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import build_aws_index  # noqa: E402

INDEX = build_aws_index.OUT

CURRENT, STALE, NOT_CHECKED = 0, 1, 2


def diff(local: dict, remote: dict) -> dict[str, list[str]]:
    """Per-rule differences between two `rules` maps; empty lists mean identical."""
    both = set(local) & set(remote)
    return {
        "added": sorted(set(remote) - set(local)),
        "removed": sorted(set(local) - set(remote)),
        "identifier changed": sorted(
            k for k in both if local[k].get("identifier") != remote[k].get("identifier")),
        "parameters changed": sorted(
            k for k in both if local[k].get("parameters") != remote[k].get("parameters")),
        "packs or identifier conflicts changed": sorted(
            k for k in both
            if (local[k].get("packs"), local[k].get("conflicting_identifiers"))
            != (remote[k].get("packs"), remote[k].get("conflicting_identifiers"))),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--update", action="store_true")
    args = ap.parse_args(argv)

    if not INDEX.exists():
        print(f"::error::{INDEX} is missing", file=sys.stderr)
        return STALE
    local_doc = json.loads(INDEX.read_text())
    local, meta = local_doc["rules"], local_doc["_meta"]

    try:
        remote_doc = build_aws_index.build()
    except (Exception, SystemExit) as exc:          # noqa: BLE001 - builder exits on a partial read
        print(f"::error::could not read upstream ({exc}). Index NOT checked; "
              f"this is not a pass.")
        return NOT_CHECKED
    remote, rmeta = remote_doc["rules"], remote_doc["_meta"]
    if not remote:
        print("::error::upstream produced an empty index. Index NOT checked; "
              "this is not a pass.")
        return NOT_CHECKED

    changes = diff(local, remote)
    if not any(changes.values()) and meta["packs_read"] == rmeta["packs_read"]:
        print(f"up to date: {len(local)} rules from {meta['packs_read']} packs")
        return CURRENT

    print("UPSTREAM HAS MOVED")
    print(f"  vendored : {len(local)} rules from {meta['packs_read']} packs "
          f"({meta['derived_on']})")
    print(f"  upstream : {len(remote)} rules from {rmeta['packs_read']} packs")
    for label, items in changes.items():
        if items:
            print(f"  {label} ({len(items)}): {', '.join(items[:12])}"
                  + (" ..." if len(items) > 12 else ""))

    if args.check:
        print("::error::The vendored AWS index is stale. Run "
              "`python3 tools/sync_aws_pack.py --update`, then review the diff. ADDED "
              "rules may mean an existing `not_in_aws_pack` declaration is now stale.")
        return STALE

    INDEX.write_text(json.dumps(remote_doc, indent=1) + "\n")
    print(f"\nupdated {INDEX}. Update vendor/aws/PROVENANCE.md, then "
          "re-run the generator: a rule declared not_in_aws_pack that now appears "
          "upstream should have that declaration removed.")
    return CURRENT


if __name__ == "__main__":
    raise SystemExit(main())
