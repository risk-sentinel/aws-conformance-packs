# CLAUDE.md

aws-conformance-packs generates AWS Config conformance packs for NIST SP 800-53 Rev 5 and FedRAMP 20x, by domain, from organization-neutral rule and ODP catalogs plus a per-tenant overlay. Changes that must reach every profile repository are filed once in sparc-validate, which manages the profile fleet.

## Architecture

### The portability boundary

The central design rule: **rule catalogs and the ODP catalog carry no
organization values and no organization control names.** Only
`overlays/<org>.yaml` does. The same catalogs serve any tenant; a new tenant is
a new overlay, never a catalog fork. Any change that puts an agency threshold or
an agency-specific control label into `rules/` or `odp/catalog.yaml` breaks the
premise of the repo.

Value precedence is `overlay → OSCAL set-parameter → catalog default`, and the
winning source must be recorded per value as `assigned_by` in the traceability
CSV.

### Domain split is a quota, not taste

These caps are hard and non-increasable — design against them, don't discover
them later:

- **130 Config rules per conformance pack** — forces 5–7 packs for a Rev 5 build
- **60 `ConformancePackInputParameter` per pack** — the ceiling on deploy-time
  ODP tuning; past it, values bake at generation time and a change means
  regenerate + redeploy
- **51,200 bytes** inline template body / **300 KB** from S3
- 1000 rules per Region per account; 50 packs per account and per org

Re-splitting packs later renames rules and breaks historical evidence
continuity, so the split is settled: IAM, NET, CRYPTO, LOG, VCM, RPL, GOV.

### Managed rules vs. Guard

An ODP binds to a managed rule parameter when one exists — those are hoisted to
template parameters and are tunable at deploy time. When no managed rule exposes
the knob, there are exactly two legitimate paths:

1. A Guard policy in `guard/` with `{{TokenName}}` placeholders substituted at
   generation time. `CUSTOM_POLICY` rules **do not accept `InputParameters`**, so
   Guard-bound ODPs always require regenerate + redeploy, and inline Guard text
   consumes the 51,200-byte inline budget fast (plan on S3-hosted templates).
2. Mark the ODP `evidence_only_odps` so it shows up in evidence tags and is
   visibly *not* enforced.

Never let an unenforceable ODP look like an enforced control. That choice is the
repo's core integrity property.

### Generation fails loudly

The generator is also the validator. These must exit non-zero rather than emit a
pack: out-of-range values, undeclared ODP references, enum violations, port
lists exceeding a rule's capacity, unsubstituted Guard tokens, >130 rules/pack,
>60 params/pack, template size overruns.

### Per-pack outputs

`<pack>.yaml`, `<pack>.traceability.csv`, `<pack>.evidence-tags.json`,
`<pack>.coverage.md`, and `<pack>.oscal-set-params.json` with `--emit-oscal`.
Evidence tags carry the control ids *and the ODP value each check measured
against* — that pairing is what makes the evidence defensible.

### GOV is not a Config pack

GOV emits **zero Config rules** by design. ~120 Moderate controls have no
resource-configuration signal. It is a separate evidence producer over policy
artifacts (review date, approver, SSP-version reconciliation, IaC-vs-recorded
inventory diff) that emits HDF against **the same normalized control ids** as
the Config packs, or the Heimdall rollup fragments. Control-id normalization
belongs in one shared place.

## Conventions that are easy to get wrong

- **Be honest in the `coverage` field.** The vocabulary in use across the issues
  is `full` / `partial` / `supporting`. The traceability report is only worth
  reading if that field is accurate — several issues call out rules that look
  like they cover a control and don't (e.g. `iam-policy-no-statements-with-admin-access`
  covers customer-managed policies only; MFA rules cannot see phishing
  resistance; a backup plan rule says nothing about what it protects).
- **`INSUFFICIENT_DATA` is not compliance.** A rule with no in-scope resources
  reports insufficient data, which dashboards render as "not failing." Every
  pack needs a recorder-prerequisite check asserting the expected resource types
  are actually being recorded.
- **Global resources record in one Region only.** IAM packs must be pinned to
  that Region or every other deployment reports `INSUFFICIENT_DATA`.
- **Coverage percentages have a misleading denominator by default.** A generated
  report counts controls the catalog already references, not baseline size. Diff
  the catalog against the full tailored profile before reporting anything
  outward.
- **Config is point-in-time detective evaluation.** Never describe pack output as
  continuous validation.
- **FedRAMP 20x KSI ids track the published Phase One Low set.** Re-sync against
  fedramp.gov before assessment use.

## Issue file format

Each `issues/NN-name.md` is YAML front matter plus a body:

```markdown
---
title: "Pack: Identity & Access (IAM)"
labels: pack, domain:iam
---

## Scope
...
```

`create-issues.sh` parses `title:` and `labels:` with `awk` and takes everything
after the **second** `---` as the body. Files without a `title:` are silently
skipped (that is how README/LICENSE are ignored in flat layout). Adding a new
domain means editing **both** `label_names` and `label_meta` in the script — a
label missing from `label_meta` gets the grey `ededed` fallback with no
description.

## Workflow rules

`docs/dev/issue_rules.md` is binding here even though it is written for the
sparc-validate repo. Highlights that change what you may do:

- Never push directly to `main`; branch as `feature/<n>_<slug>` or `bug/<n>_<slug>`
- Never merge PRs — only the repository owner merges
- Plan and get approval before implementing
- Never use `brew`
- **Never suppress a scanner finding** (or delete/narrow a test so it stops
  failing) without explicit owner approval, recorded in-code with its reason
- **No account-specific identifiers in commit / PR / issue text** — no account
  numbers, ARNs, registry URIs, resource ids (`sg-…`, `vol-…`), or regions in
  narrative prose. Reference abstractly or by variable name. Git history and
  GitHub text are lower-trust than the code.

These repositories produce FedRAMP evidence; a suppressed finding changes what
the evidence package asserts.

## Work tracking

Work is tracked on the beads board for this repository (`bd`; embedded Dolt, synced through this
repository's `refs/dolt/data`). In a new clone, run `bd bootstrap` once to fetch the board, and
`git config beads.role maintainer` (or `contributor`). Run `bd prime` at the start of a session:
it prints the workflow and the board's memories, which carry the working agreements. Pull before
and push after claiming or closing a card (`bd dolt pull`, `bd dolt push`). GitHub issues are
imported to cards; pull requests still close them with `Closes #<n>`. If the session-start
`bd prime` output was too large to show and was saved to a file, read that file in full before
starting work.

## No AI-assistant attribution

Commit messages, PR titles and bodies, issue, PR and card comments, code comments and
documentation are written in the project's own voice. Do not name Claude, Claude Code, Anthropic
or any assistant, and do not emit `Generated with …` or `Co-Authored-By: <assistant>` trailers.
A tool default is not an exception: override it, and remove any line that slips through.

Machine-local notes go in `CLAUDE.local.md`, which is not tracked.
