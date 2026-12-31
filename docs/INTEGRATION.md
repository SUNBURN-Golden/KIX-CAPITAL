# Capital local API and future integration

## Offline policy capsules (SIMULATED)

The [provisional V1 decision](decisions/CAPITAL_POLICY_CAPSULE.md) defines a
local, unsigned, unpublished `CAPTURE_TIME_POLICY_EVIDENCE` sidecar. Use a
saved workspace and an existing export from the same cut. Put the sidecar
beside that export in an existing directory outside the workspace.

```sh
python3 scripts/policy_capsule.py capture --workspace book --manifest evidence/manifest.json --out evidence/book.policy-capsule.json
python3 scripts/policy_capsule.py verify --workspace book --manifest evidence/manifest.json --capsule evidence/book.policy-capsule.json
python3 scripts/policy_capsule.py --check
```

Capture creates a fresh private file and refuses to overwrite evidence.
Both commands accept a workspace directory or the envelope file itself.
The CLI hashes the exact envelope and manifest bytes. The sole V1 export
reference is the supplied manifest's basename relative to its directory.
The tool checks section hashes, content digest, the journal, receipts under
the manifest's volatile-key rule, reconciliation state digest and any overlay
cut. V2 requires an empty overlay and V3 requires a populated one.
Current envelopes have no workspace ID. The writer instance is never used
as a substitute. Omitting the manifest produces an `INCOMPLETE` diagnostic
capsule. Verification without the originals returns `WORKSPACE_UNBOUND`.

The fixed inventory in `capital/policy_capsule.py` covers workspace audit
dependencies, the format and bundling decisions and `docs/CAP_COVERAGE.md`.
It preserves raw UTF-8 bytes as base64 and validates decision IDs with the
installed ledger parser. Capture passes the same bytes to the offline audit
and rechecks the inventory, note bytes, evaluator, workspace and export once.
This detects observed changes (`CAPTURE_INCONSISTENT`) without claiming an
atomic filesystem snapshot. No retry occurs. The tool reads no workspace
keys, sessions, logs or sibling scripts. Keep the raw notes private.

The evaluator pin hashes the bundled release manifest or the identical
release builder's in-memory manifest for the actual checkout, including
local edits. No build file is written. Verification reads the supplied
originals and treats all archived text as data. It independently checks
the note lengths, hashes, canonical base64, capsule digest and recorded
terms locations. Version-only bindings remain byte-level `NOT_BOUND`.
Recorded versions must match and both statuses, where present, must be
`BOUND` or `PARTIAL`. A recorded financial-note hash must agree as well.
Disagreement yields `BINDING_DISAGREEMENT` and `REFUSE`.

Check the exit code and `verdict`. A matching `integrity` result can
coexist with `EVALUATOR_MISMATCH` and compatibility `NOT_EVALUATED`.
Only complete capture, `VERIFIED_CAPTURE_ONLY` verification and a clean
vector check exit zero. The synthetic vectors pin compact witnesses for
the existing V2 fixtures and refusal cases. Verification establishes no
authenticated history, original draw-time provenance or evaluator approval.
CAP-11 and CAP-16 stay `NOT_BOUND`. There is no import, service policy
change, signature verification, portfolio comparison change or historical
financial evaluation. Legal and tax assumptions remain provisional pending
professional review.

## One-time maturity extension (SIMULATED)

The [provisional decision](decisions/CAPITAL_MATURITY_EXTENSION.md) applies to
a drawn advance with positive outstanding principal. Read
`GET /api/overlay` for the current `sim_day` and per-advance
`extension_options` with eligibility, reason, inclusive day range and required
approval count. Only the organizer with `overlay:command` can submit
`POST /api/overlay/commands`. An agent receives `403 EXTENSION_AGENT_FORBIDDEN`.

```json
{
  "instance_id": "<current instance>",
  "operation_id": "sim-extend-1",
  "op": "extend_maturity",
  "advance_ref": "sim-a",
  "at_sim_day": 65,
  "extension_days": 20,
  "approvals": [{"approver_label": "operator-a"}]
}
```

Use synthetic human labels only. The server deduplicates and sorts labels in
UTF-8 order. One is required, or two distinct labels when current principal
exceeds the financial note's threshold. An optional `proposal_id` records
adoption of a proposal and contributes no approval. The exact extension
payload excludes `operator_reason`, fee inputs and new settlement estimates.
The server records the approved tier, raw financial note SHA-256, version and
ordered clause references. An unavailable decision yields `NOT_BOUND`.

The service compares `at_sim_day` under the mutation lock. A stale day returns
`409 SIM_CLOCK_STALE`. Acceleration, default eligibility, a non-live balance,
an unresolved call or a previous extension block a fresh request in that order.
The API reports repeat use as `409 EXTENSION_LIMIT` with the decision reason
`EXTENSION_ALREADY_USED`. Requests outside the range return
`409 EXTENSION_CAP_EXCEEDED` with `min_admissible_extension_days` and
`max_admissible_extension_days`. No clipping occurs. The current terms allow
up to 30 additional days, at most 180 days from the recorded draw, and a full
10-day grace after the new maturity. Approval through the last original grace
day requires the new maturity to reach at least the command day.

Success appends one `MATURITY_EXTENSION` decision record. It leaves the
clock, F04 journal, receipts, principal and original underwriting unchanged.
As a conservative capacity rule, this optional increase in duration uses the
admission budget and preserves servicing headroom. A matching ID and
normalized body recover the original result. Conflicting reuse returns
`409 IDEMPOTENCY_CONFLICT`. On response loss retain `UNKNOWN`, block writes
and look up `GET /api/overlay?operation_id=sim-extend-1`. Never resend.

For extended rows, terms, allocation, portfolio and forecast report
`maturity_extended=true`, `original_maturity_sim_day`, `extension_days` and
`maturity_day`. The recorded schedule overrides hypothetical draw and settlement
inputs. Posted interest through the command day stays accrued at the original
rates, including overdue days. The remaining days use the draw tier's ACT/365
contract rate, with no fee. `RECORDED_INTEREST_LESS_PAYMENTS` credits actual
payments once. The single projected principal and interest legs move together.
The annualized cap test retains its original basis. Allowance replay remeasures
at the extension's journal position, preserving earlier measurements. Legal
and tax treatment remains provisional pending professional review.

## Recovery order rehearsal

Run `python3 -m capital.recovery_compare --workspace DIR --spec orders.json`
from the checkout. Select a local synthetic snapshot with `--workspace`. The
command captures `DIR/workspace.json` and its sibling `DIR/recovery-context.json`
once and reports the SHA-256 of each file's raw bytes. For the published example
workspaces, the CLI also checks the context against its committed digest. The
offline auditor replays the captured workspace using historical fixture views.
Each scenario starts from the audited payload and overlay digests in separate
`InMemoryStorage` and reads its own copy of the comparison-time views. The CLI
can run while the original lock is held and leaves workspace files and both
recorded journals intact.

The sibling context supplies `label` (`READ_ONLY_FIXTURE`), `workspace_sha256`
(the raw workspace digest), `sim_day`, `historical`, `comparison` and `approvals`.
Both view sets supply `rows`, `profiles`, `beneficiaries` and `projection_ids`.
Include the full evidence for all eligible primary lines, holders and historical
consumers, including those outside the scenario. Both historical and
comparison-time settlement views must satisfy the pinned settlement invariant
(policy-split faces, line conservation, `confirmed_cash + non_cash_accounted ==
gross - receivable_open`, waterfall `distribution_order`, and refund/reclass
rules) and progress monotonically from the historical cut, audited F04 offer
faces, and recorded overlay observations. A mismatch returns
`UNSUPPORTED / SOURCE_CASH_MISMATCH`.
The captured workspace must establish each selected advance's complete
same-day approval history. The context records any existing synthetic action
approvals in `approvals`. Each row includes `workspace_sha256`, `sim_day`,
`op` (`post_recovery`), `advance_id`, `claim_id`, `payee_label`, `source_cut`,
`amount_krw`, `role` and `approvals`.

The strict JSON spec has exactly five fields.

| Field | Shape |
| --- | --- |
| `contract` | `CAPITAL-RECOVERY-COMPETITION-V1` |
| `sim_day` | Integer day matching the workspace and context |
| `sources` | 1–8 rows with `source_id`, `claim_id`, `payee_label` and `source_cut`. The cut hashes the full canonical claim. Each canonical claim/payee pair can appear once |
| `advances` | 2–4 rows with `advance_id` and a nonempty `attempts` list. Each attempt has `source_id` and positive integer `requested_ceiling_krw`. Each advance must be `DEFAULTED` with a positive recoverable claim |
| `scenarios` | 2–4 distinct `scenario_id` and `order` pairs, each `order` a different complete permutation of the selected advance IDs |

At least two advances must share an eligible requested line. Every scenario uses
the same attempts and ceilings, bounded at 32 attempts per scenario and 128
overall. The CLI preserves the relative order of attempts within the primary
and secondary steps. Any funded eligible primary, including an unlisted one,
blocks that advance's secondary recovery. The command refreshes the existing
quote for each step and tests the full capped amount against the same-day
historical and scenario approval bucket. Only fixture approvals matching the
exact workspace, verb, day, advance, claim, payee, cut and candidate amount
qualify. The terms threshold is strictly exceeded before two distinct synthetic
labels are required. Proposal references supply zero approvals.

The report contains raw and canonical input hashes, historical receipt references,
approval history, scenario receipts, and earlier-minus-later deltas. Each source
witness records raw distribution, recovery due, eligible cash `O`, historical
advance recovery and slice recourse `C`, active and retained holder service `H`,
and scenario recovery `R`. Its closing availability reconciles against
`max(0, O − C − H − R)` and the existing slice availability calculation. Every
successful attempt goes through the existing `post_recovery` overlay command.
The scenario receipt cites the disposable posting and has `persisted:false` and
`executionAuthorized:false`. Post-writeoff recovery reduces the residual claim
with `allocation:null`. F04 stays terminal throughout.

Exit 0 produces `COMPLETE`, including measured step refusals and no-effect
attempts. Exit 1 produces `REFUSED` for rejected input or `UNSUPPORTED` for
unavailable evidence, policy or semantics. Unsupported reports have null totals
and deltas. Exit 2 is CLI misuse. The audited schema supports standalone slice
buckets and has no accepted waiver or advance-linked slice record shape. An
attempt to introduce such history fails closed during audit. Set-off and holder
priority remain provisional working assumptions pending professional review.

## Offline draw order rehearsal contract

`python3 -m capital.draw_order --workspace DIR --advance sim-a --advance sim-b`
and `capital.draw_order.rehearse_workspace(directory, advance_ids) -> dict` audit
one exact capture, then restore independent `InMemoryStorage.from_envelope`
services. That supported storage factory deep-copies and verifies legacy/v2
envelopes without saving; service restoration still validates journal semantics.
Inputs must contain 2–4 distinct existing APPROVED advances without a successful
draw journal entry. Prior REJECTED attempts are eligible. An earlier UNKNOWN
without persisted evidence is unknowable; persisted inconsistency fails audit.
Selection, generated `dor-p00-s0`…`dor-p23-s3` ID collisions and per-clone operation
capacity are checked before any replay. No HTTP route or live batch is added.

Canonical ASCII JSON plus newline has format
`KIX_CAPITAL_DRAW_ORDER_REHEARSAL_V1`, `label: SIMULATED`, `status: COMPLETE|INCOMPLETE`,
`reasons`, `audit`, `readiness_checks`, `input_metadata`, `inputs`, `selection`,
`baseline`, `orderings`, and `comparison`. Exit 0 means every ordering completed
(ordinary business refusals included); unavailable policy/capture/selection or
incomplete replay exits 1; argparse misuse exits 2. Each sorted permutation
contains ordered `steps` with the preceding `underwriting` U1–U6 record,
`observed_state_digest`, deterministic operation ID, `command.kind: RECEIPT|API_ERROR`
(or NOT_ATTEMPTED on failure), and `movements.{before,after,delta}`. Command
receipts preserve ACCEPTED/REJECTED and errors; API errors preserve code/status/detail.
UNKNOWN or unexpected faults stop that ordering without retry. Advisory FAIL
does not automatically refuse a draw; existing F04 and slice guards decide.

Movement maps count claim reservations once per claim, advance outstanding once
per advance and derived slice exposure separately. Final `risk` calls the
existing service fold over the complete portfolio with per-advance reserve
flooring. `comparison.outcome_variants` lists result variants and permutation
indexes for each advance; `differing_financial_measures` compares financial
sections, excluding journal/risk digests and command identities. No ordering is
recommended. Risk requirements are not funded reserves.

`inputs.workspace_sha256` hashes exact captured bytes; payload, state and overlay
digests are also retained. `fixtures_digest` hashes full rows, profiles,
beneficiaries and projection IDs. A separate versioned `policy_inputs` object
captures ordered terms items (and `items_json` preserving nested map order), version/top/reason/status (including `notes_source`
and `note_sha256`), overlay/repayment bounds, slice/recovery policies and fixed
sim_day/organizer/existing draw-day assumptions. `policy_inputs_digest` is SHA256
of `store.canonical_bytes` of that whole object. This extends beyond the existing
portfolio `FrozenInputs` capture. Each clone checks fixture, policy, prefix,
mapping, recorded gate and terms-binding compatibility using the existing
portfolio comparison readiness helpers. Forecast readiness is unrelated.

These are **comparison-time provisional inputs**, loaded by existing helpers
from `CAPITAL_FINANCIAL_TERMS.md`, `CAPITAL_CLAIM_SLICE_REGISTRY.md` (and its
`CAPITAL_SETTLEMENT_POLICY.md` sizing inputs), `CAPITAL_DEFAULT_RECOVERY.md`,
`CAPITAL_OVERLAY_STATE.md`, `CAPITAL_OVERLAY_DIGEST_EXPORT.md` and
`CAPITAL_REPAYMENT_POSTING.md` under `docs/decisions/`. They do not authenticate
historical policy. `historical_policy_provenance`, `authentication`,
`reserve_funding` remain NOT_BOUND. The report normalizes the workspace path to
CAPTURED_WORKSPACE, removes embedded instance IDs, and retains captured save
metadata only in `input_metadata`. It embeds no generated envelope or telemetry.
Source bytes are read once without a lock; all command saves are memory-only.
No signing key, network, clock advancement, approval, reserve booking, lending
policy or settlement allocation priority is added. `funds_executed`,
`workspace_mutated`, `lock_taken` are false. Unlike the participation-window
bounded multi-claim replay and order-independent event-stress fold, this report
explores competing draws. Synthetic fixtures live in `tests/test_draw_order.py`;
there are no new vector files.
## Workspace relocation rehearsal

`python3 scripts/relocation_rehearsal.py` runs unsigned and DEV_ONLY-keyset cases
independently; `--case unsigned` and `--case dev-keyset` select one. There is no
live-workspace option. All writes, including archive construction and staged keysets,
are inside disposable temporary directories. Every zipapp child, including the keyset
permission probe, uses loopback port 0, a scrubbed `PYTHONPATH`, and `-I -S -B` to
isolate Python and disable site initialization. Every child is stopped and reaped.

The harness reuses release subprocess helpers and the offer/approve/bind/draw command
fixtures from `smoke_release.STEPS`. With immutable `FixtureViews`, it advances the
logical clock, posts the existing synthetic interest-plus-1000-principal repayment,
defaults after overlay creation, reads the write-off day from the recovery view and
explicitly posts write-off then. It registers/opens a slice on `demo-delta-small` with
the current quote and F04 journal index. Slice face is a synthetic one fifth of the
observed quote maximum, following the existing seed/test sizing pattern; this adds no
financial term. Existing synthetic approval labels are reused. Required nonempty
history kinds are `repayment`, `default_anchor`, `WRITEOFF`, `SLICE_PROPOSE`, `SLICE_OPEN`.

After live evidence capture the writer must exit before `workspace.json` is read once.
`audit_workspace_bytes` checks those exact bytes and reconciles them against the live
cut. A separate capture directory is never opened by writable storage. The harness
removes only its stopped disposable lock artifact, physically moves the populated
workspace to a different runtime root, and verifies the old path is absent. The
runtime stages exactly the zipapp, document and optional committed synthetic keyset
(copied to exact mode 0600 before loading). Presence and byte hashes are checked before
launch, avoiding empty-book or missing-key generation fallbacks. A third unrelated
working directory contains no runtime inputs. Bundled provenance and every release
manifest file hash are checked against the staged archive.

Stable internal evidence compares both complete journals, F04 receipt/fingerprint maps
including original writer identities, command lookup cores, all statement categories
and totals, fixture/source/policy provenance, slice views, reconciliation results and
the independently verified export manifest `content_digest`. Each manifest must be
unsigned in the unsigned case or verify with the staged DEV_ONLY keyset in the keyset
case. The stable comparison excludes the top-level session identities on policy
envelopes and retains nested fields.
F04 duplicates retain original receipt identity; overlay duplicate envelopes carry the
current session. Recovery POST uses the generic overlay memo label while lookup retains
its recorded SIMULATED label; both are checked. Old tokens get `403 LOCAL_TOKEN_REQUIRED`;
stale command instances and F04 receipt lookup get `409 SESSION_CHANGED`. Every submitted
body is replayed under the fresh instance, must return `transport_duplicate`, and must
preserve original lookup results. Changed bodies on both command routes must return
`409 IDEMPOTENCY_CONFLICT`. Business evidence, counts, totals and document bytes must
remain unchanged. Process counters are not treated as business evidence.

Truncation, unresealed payload checksum damage and a re-folded/resealed invalid
F04-default link are tested in separate disposable copies. Each must fail the offline
audit and restore, return `WORKSPACE_UNREADABLE` and 503 on both valid command routes,
and preserve the damaged bytes. The DEV_ONLY-keyset case also rejects mode 0644 without repair. The zipapp itself
remains unsigned; DEV_ONLY applies only to export integrity.
The final destination is audited again; preserved capture bytes and its complete tree
inventory must still match.

Stdout is one allowlisted `KIX_CAPITAL_RELOCATION_REHEARSAL_V1` JSON report: `label:
SIMULATED`, `workspace_kind: LOCAL_FILE_WORKSPACE`, `funds_executed: false`,
`authentication: NOT_BOUND`, `stage5_durable_transactions: NOT_BOUND`,
`stage7_authenticated_export: false`, per-case checks/evidence/session/corruption checks,
and limitations. Evidence contains hashes, counts, totals and check outcomes; tokens,
keysets, key bytes, session identities, local paths and raw diagnostics are excluded.
Hashes incorporating original writer identities may vary between independent rehearsals;
stability is asserted across each actual relocation. Exit 0 requires every selected
case to pass; failure is exit 1 with sanitized codes; CLI misuse is exit 2.

This is a stopped-writer, one-host LOCAL_FILE_WORKSPACE rehearsal. It implements no
backup service, live snapshot copying, automatic repair, disaster-recovery certification,
cross-host fencing or new storage format. Recovery coverage means default/write-off
history, not observed cash recovery. CAP-11/stage5 and stage7 remain NOT_BOUND.
Shared-HMAC DEV_ONLY integrity is not authentication. No provider calls or funds execute.

## Offline portfolio migration contract

`python3 -m capital.portfolio_migrations --before DIR_A --after DIR_B` requires two
explicit directories containing `workspace.json`. The stdlib entry point
`report_workspaces(before_dir, after_dir)` invokes `portfolio_compare.compare_workspaces`
exactly once as its sole compatibility gate. Pure `compose(comparison)` consumes
that report without mutation. The existing comparison output is unchanged.
All audit, policy, input, prefix, draw-gate and view checks below apply unchanged.
Neither snapshot is written or locked; held workspace locks do not prevent reporting.

Canonical JSON plus a newline uses format `KIX_CAPITAL_PORTFOLIO_MIGRATIONS_V1`.
It retains comparator `inputs`, ordered `comparability.checks` and provenance.
Success has `status: COMPARABLE`, `matrices.portfolio.{aging,watch_status}` and
`matrices.beneficiaries`, sorted by `beneficiary_role`, each with the same two
matrices. `reconciliation` contains `matched` and named `{id,scope,dimension,matched}`
checks. Comparator failures skip aggregation and retain `NON_COMPARABLE` with
`matrices: null`. Matrix reconciliation failures also suppress all matrices and
set `reason: MATRIX_RECONCILIATION_FAILED`, retaining the successful comparator
checks separately. Exit codes are 0 success, 1 non-comparable, 2 argument misuse.

Each matrix has `before_categories`, `after_categories`, dense row-major `cells`,
`row_totals`, `column_totals` and `grand_totals`. Aging uses `risk.AGING_IDS`
(`NOT_DUE`, `1-30`, `31-60`, `61-90`, `>90`, `DEFAULTED`); watch status uses
`portfolio_compare.WATCH_STATUSES` (`CLEAR`, `WATCH`, `BREACH`). The row axis appends
`ABSENT_BEFORE`; the column axis appends `ABSENT_AFTER`. Zero cells are included.
Cells identify `before_category` and `after_category`; marginals identify their
respective category. All cells, marginals and grand totals contain integer measures:

- `advance_count`: the union population of drawn IDs in that cell, including closed
  and zero-principal advances. Ordinary row/column counts match the respective
  endpoint population; the grand count includes entries and exits once each.
- `before_principal_krw`, `after_principal_krw`: separate outstanding principal
  sums read directly from audited endpoints, with zero for a missing endpoint.
- `before_open_advance_count`, `after_open_advance_count`: positive-principal
  endpoint counts, with zero for absence. These correspond to risk aging counts;
  covenant watch counts instead use the full drawn population.

Classifications and beneficiary roles come directly from comparator rows; no aging,
watch or financial terms are recomputed here. For every ordinary before row and
after column, counts, principal and open counts match endpoint rows. Aging principal
and watch counts additionally match comparator endpoint totals already reconciled to
risk/covenant views. Absence categories are excluded from endpoint populations.
Cells sum componentwise to both marginals and grand totals. Per-beneficiary cells,
marginals and grand totals sum componentwise to the portfolio; both dimensions have
identical grand totals. Empty snapshots have dense zero matrices and no beneficiaries.

Absence describes only a missing endpoint. It never establishes repayment. Closed
or fully reduced draws remain present, retain their existing aging/watch classification
and contribute zero principal. Prefix-compatible snapshots normally cannot lose old
draws; exit arithmetic is covered only by an explicitly synthetic helper test.
For example, four day-zero draws of 10,000 each at day 60, followed by a 4,000
principal reduction, one default, one full reduction and closure, a day-61 tick and
a new 10,000 draw produce `NOT_DUE -> 1-30` count 3, principal 30,000 -> 16,000;
`NOT_DUE -> DEFAULTED` count 1, 10,000 -> 10,000; and
`ABSENT_BEFORE -> NOT_DUE` count 1, 0 -> 10,000. Total principal is 40,000 -> 36,000.
These are observed transitions, not transition probabilities, scoring, forecasts,
causal explanations or evidence of actual payments.

The label remains `SIMULATED`; `historical_policy_provenance`, `authentication`,
`common_ownership` and `actual_payments` remain `NOT_BOUND`. `funds_executed` and
`workspace_mutated` are false. Local comparison-time policy hashes do not bind
historical policy or authenticate a snapshot. No storage/history collection, HTTP/UI,
forecast or portfolio-cashflow-desk behavior is added.

## Offline portfolio comparison contract

`python3 -m capital.portfolio_compare --before DIR_A --after DIR_B` reads each explicit
`workspace.json` once. `audit_workspace_bytes(raw, workspace=...)` audits those same
bytes with the existing audit stages; both audits are attempted. The comparator uses
`evidence.offline_service` with save-forbidden memory storage and detached
`portfolio_snapshot.FrozenInputs`, then recomputes `risk.build` and `covenants.build`.
It opens no FileWorkspace, lock or signing key and creates no directory. No HTTP/UI
surface, collection, import/resume, forecast, what-if model or history database is added.
Python callers can use `capital.portfolio_compare.compare_workspaces(before_dir,
after_dir)` to obtain the same report dict. Each argument is an explicit snapshot
directory; no live workspace service or signing material is required.

The canonical sorted-key JSON format is `KIX_CAPITAL_PORTFOLIO_COMPARISON_V1`, labeled
`SIMULATED`. `inputs.before` and `inputs.after` each carry `workspace_sha256`,
`payload_sha256`, the full `audit`, `state_digest`, `overlay_state_digest`, `sim_day`,
`fixtures_digest`, `policy_inputs_digest`, `inputs_digest`, `risk_digest` and
`covenant_digest`. Unavailable digests are null. Existing snapshot digest recipes are
reused: `fixtures_digest` hashes fixture rows; compatibility also compares profiles,
beneficiary mappings and projection IDs. `policy_inputs_digest` includes loaded terms,
overlay bounds and the frozen-input assumptions. These hashes identify comparison-time
local inputs; workspace envelopes do not archive complete historical fixtures/policy.
No timestamp/session ID is generated in the report; existing audit envelope metadata
is retained. Repeated comparisons of unchanged files/local inputs emit identical bytes.

`comparability.checks` is ordered and contains `{id, side, status, reason, entries}`.
Status is `MATCHED`, `MISMATCH` or `NOT_CHECKED` for dependent unavailable checks.
Both sides explicitly require these entries to exist and be usable `ADOPTED` values
after DecisionNoteTermsPolicy loading: `interest_rate`, `term`,
`default_loss_treatment`, `reserve`, `additional_margin`, `underwriting_depth`.
Missing names are `REQUIRED_POLICY_ENTRY_MISSING`; unusable names are
`REQUIRED_POLICY_ENTRY_UNUSABLE`. Neither top-level BOUND nor matching hashes nor
an empty book replaces this gate. Overlay bounds and risk terms must be usable.
Applicable drawn tiers must supply `margin_terms`, including cure/rate/payee inputs;
otherwise `APPLICABLE_MARGIN_TERMS_UNUSABLE`. No-matching-tier rows retain their
legitimate `NOT_APPLICABLE` semantics; uncovered nonzero reserve exposure fails.
Fees/forecast readiness is not a comparison requirement.
An audited draw receipt can still lack usable nested result/gate evidence; absent,
malformed, empty or non-string gates yield `DRAW_RECEIPT_GATE_MISSING` and leave
dependent views `NOT_CHECKED`.

Both recomputed views must be BOUND and reconciled, with complete risk reserve
calculation coverage. Covenant reserve-pool funding/coverage legitimately remains
`NOT_BOUND`. Pair checks require identical fixture inputs and policy-input digests,
nondecreasing sim_day, canonical F04/overlay prefixes (legacy v1 overlay is empty),
new overlay entries at `after_journal_index >= len(before F04 journal)`, stable existing
advance mappings and draw-receipt gates, and recorded terms bindings compatible with
loaded terms. Any failure gives `status: NON_COMPARABLE`, `changes: null`, and exit 1.
Argument misuse exits 2; comparable results exit 0.

`changes.advances` joins sorted drawn IDs, retaining presence, endpoint beneficiary,
phase, exposure, maturity/aging, reserve class/requirement, covenant status, original
reasons and margin facts. `watch_change` reports entry, exit and changed reasons.
`changes.beneficiaries` aggregates by synthetic beneficiary_role.
`changes.totals` and beneficiary rows contain `before`, `after` and `delta` for
outstanding/reserve, maturity/aging-bucket exposure and watch-status counts. Deltas
are after minus before, using zero for absent additive measures only; categorical
endpoints remain null if absent. Per-advance reserves use existing integer floor
arithmetic. `changes.reconciliation` checks endpoint views, beneficiary totals and all
additive deltas; ratios and categorical transitions are never summed.

The report describes observed differences only. `historical_policy_provenance`,
`authentication`, `common_ownership` and `actual_payments` are `NOT_BOUND`;
`funds_executed` and `workspace_mutated` are false. No payment, causal explanation,
authenticated ownership, reserve booking or new accounting policy is inferred.

## Offline evidence cross-cut contract

`python3 -m capital.evidence_crosscut --workspace FILE --manifest FILE --facts DIR`
detects individually valid artifacts that were captured from different cuts of a
workspace. Each explicit input is read once — no lock, no write, no repair — and
verified with the existing offline verifiers: `audit.audit_workspace_bytes` over
the captured workspace bytes, `verify.verify_manifest` over the strict-parsed
manifest, and `facts.verify_raw_pages` over the page bytes captured with the
same bounded reader as `facts.verify_dir`. Verification and comparison use
the same capture. Optional mutually
exclusive `--key-file`/`--keyset-file` arguments feed the manifest signature only,
through the same DEV_ONLY loaders as `capital.verify`; they are integrity
material, never credentials, and are never printed. Python callers can use
`capital.evidence_crosscut.crosscut(workspace_file, manifest_file, facts_dir)`
for the same report dict.

The canonical sorted-key JSON format is `KIX_CAPITAL_EVIDENCE_CROSSCUT_V1`,
`mode` `EVIDENCE_CROSSCUT_CHECK`, labeled `SIMULATED`/`LOCAL_ONLY`.
`inputs.{workspace,manifest,facts}` each carry `path`, `ok`, `reason`, the full
inner verifier `report`, and `sha256` of the captured bytes. For facts,
`sha256` is a composite over the ordered page files and is null when the
directory capture is empty or incomplete. `checks` is an ordered list of
`{id, status, reason, detail}` where status is `MATCHED`, `MISMATCH` or
`NOT_CHECKED`: `workspace_audit`, `manifest_verify`, `facts_verify`, then the
cross-artifact checks `journal_content`, `f04_commitment`, `overlay_presence`,
`overlay_content`, `overlay_commitment` and `fixtures_commitment`. A missing,
unreadable or failing input leaves every dependent cross check `NOT_CHECKED`
and the exit code is 1. `commitments` echoes the shared `state_digest`,
`journal_length`, `overlay_present`, `overlay_state_digest`,
`overlay_entry_count` and `fixtures_digest` only where the matching check
`MATCHED`; unmatched fields are null. No timestamp, instance id or random value
is generated, so identical inputs emit identical stdout bytes. Exit codes:
0 all matched, 1 any failed input or cross mismatch, 2 argument misuse.

The workspace payload journal, the manifest journal section entries and the
facts JOURNAL rows must be canonically identical for `journal_content`.
`f04_commitment` replays the manifest journal into a scratch `CreditMachine`
over `FixtureViews`. The facts cut must contain the current replayed
`state_digest` and matching `journal_length`. The workspace payload digest
must match the same replay under the workspace auditor's current or legacy
digest rule. `overlay_presence` compares the three presence indicators (a v2 workspace's
non-empty overlay journal, a V3 manifest `overlay` section, a facts cut's
`overlay_state_digest`), so overlay-only cuts fail before content is read;
`overlay_content` and `overlay_commitment` compare the overlay journals and the
`overlay_state_digest` values and are `MATCHED` vacuously on an all-empty set;
`fixtures_commitment` compares the manifest `fixtures_digest`, the recomputed
fixture-row hash and the facts cut digest. A named `CROSS_*` reason —
`CROSS_JOURNAL_CONTENT_MISMATCH`, `CROSS_STATE_DIGEST_MISMATCH`,
`CROSS_JOURNAL_LENGTH_MISMATCH`, `CROSS_JOURNAL_REPLAY_FAILED`,
`CROSS_OVERLAY_PRESENCE_MISMATCH`, `CROSS_OVERLAY_CONTENT_MISMATCH`,
`CROSS_OVERLAY_COUNT_MISMATCH`, `CROSS_OVERLAY_DIGEST_MISMATCH` or
`CROSS_FIXTURES_MISMATCH` — marks the first failing check, including when each
artifact's own section hashes, content digest and page chain are internally
valid. Matched empty-overlay V2 sets and matched non-empty-overlay V3 sets
both pass.

Only commitments represented by all relevant inputs are compared; manifest-only
sections (receipts, projection, reconciliation, statement, source_pin) and the
workspace's fixture mapping are out of scope by construction. Page collection,
SQL projection checks, new manifest formats, signing, source authentication and
detecting wholesale replacement by a fully consistent alternative book are out
of scope: `authentication`, `source_cut` and `common_ownership` stay
`NOT_BOUND`, `wholesale_replacement` is `NOT_DETECTABLE`, `lock_taken`,
`writes`, `workspace_mutated`, `funds_executed` and
`stage7_authenticated_export` are false, and `repair` is `NOT_IMPLEMENTED`.
Executed-command evidence is in `docs/VALIDATION.md`.

## Observation fixture seam

`ObservationPort` exposes `fold(facts, *, bindings) -> dict`; `LocalFakeObservation`
is an in-process read-only stand-in, not a service constructor argument or HTTP route.
Inputs require SYNTHETIC_FIXTURE provenance and explicit synthetic bindings. It does
not authenticate facts or infer orders. Every result is SIMULATED, applied=false,
funds_executed=false; no storage, recording, producer calls or network access occurs.
Transmission metadata is separate from normalized item content. Same scoped item
key/content dedups; changed content retains the original and flags CONFLICT.
UNMATCHED stays diagnostic with no effects. CAP-14/CAP-16 remain NOT_BOUND.

`ObservationHttpAdapter` (`capital/observation_http.py`) is a bounded loopback
exercise of the same port, not a service constructor argument or `/api` route.
It posts `{"facts": [...], "bindings": [...]}` once per `fold` to
`LOCAL_FAKE_OBSERVATION` (`scripts/fake_observation.py`, a `127.0.0.1`-only
stdlib server delegating to `LocalFakeObservation`). The client refuses
non-loopback destinations and redirects. Request and reply bodies are each
capped at 1 MiB. The adapter defaults to a five-second
transport deadline, configurable up to 30 seconds. Oversized requests fail
before connecting. Dropped, incomplete or timed-out replies raise
`OBSERVATION_UNAVAILABLE`. Malformed, duplicate-key, oversized or stamp-altered
replies raise protocol errors. `tests/test_observation_http.py` runs
`run_observation_vectors(factory)` over that transport plus the fault cases.
The label is SIMULATED and not SEMANTIC_CONFORMANCE.

The fixture profile `LOCAL_SYNTHETIC_JSON_SHA256_V1` derives `sim-event-<sha256>`
from canonical local JSON `{profile, key}`, where `key` contains provider, account
alias, environment, profile_version and the stable synthetic item_key. JSON uses
sorted keys, UTF-8, compact separators and no NaN. The full scoped key is retained;
an alias collision is rejected. This is a full 256-bit diagnostic, not a kernel ID.
Payment/order/operation references, kind, integer KRW amount, currency, method,
status, original occurred_at text, nullable offset, api_version and product remain
in each normalized fact with its scope; their local JSON SHA256 excludes transmission
ID, raw_evidence_ref and received_at. No timezone, provider status meaning or order
binding is inferred. A state transition or partial cancellation needs a distinct
synthetic item_key; reusing a key with changed content yields CONFLICT.

Items and delivery diagnostics retain input encounter order. A conflicted item keeps
its first normalized fact/digest, and replay of that original cannot clear CONFLICT.
Its separate `binding_status` retains UNMATCHED/MATCHED_FIXTURE/BINDING_CONFLICT.
Each conflict carries the incoming fact/digest and delivery_index; every delivery,
including duplicates, retains its transmission metadata. Missing bindings yield
UNMATCHED; a fact that disagrees with a scoped operation's explicit payment/order
binding yields BINDING_CONFLICT. Malformed facts/bindings and contradictory binding
configuration raise ValueError. Nothing in this profile chooses production identity,
16-byte aliases, durable binding storage or a wire layout.

`/api/*` is **Capital's local simulation facade**, not a promoted KIX Protocol catalogue, generated SDK, lending endpoint, or live provider adapter. No fallback to `offer_gift`, `settle_capture`, bank, PG or chain exists.

## Cited command receipts

A validated `proposal_id` citation adds `effects_executed: false` to the organizer
command receipt. This means the agent proposal executed no effects; the organizer's
simulated F04 command still applies normally. `funds_executed: false` remains true
of every receipt. Uncited receipt shapes are unchanged. Citation does not approve,
execute or persist the in-memory proposal: its phase stays HUMAN_PENDING. Receipts
retain the citation through lookup, workspace restore and manifest export. Offline
integrity verification is not identity authentication (NOT_BOUND).

## DEV_ONLY keyset

`--dev-keyset` requires `--workspace` and excludes `--dev-hmac`. On first startup it
exclusively creates `WORKSPACE/export-dev-keyset.json` with one random local `kid-1`.
Existing files are never repaired or chmodded. Files must be regular, non-symlink,
mode 0600, strict UTF-8 JSON, at most 65536 bytes. No key material is logged or
included in signatures. This is local shared-HMAC integrity, not identity authentication.

The exact object is `{format: "KIX_CAPITAL_DEV_KEYSET_V1", label: "DEV_ONLY",
active_kid: "kid-1", keys: [{kid: "kid-1", alg: "DEV_KEYSET_HMAC_SHA256",
status: "ACTIVE", key_hex: "<64 lowercase hex characters>"}]}` (JSON keys must be quoted).
Kids are unique, 1–128 ASCII letters/digits/`-._`; at most 100 entries.
`active_kid` selects an ACTIVE signing entry; other ACTIVE entries remain verifiable.
Signatures bind canonical JSON `{alg, kid, content_digest}` using HMAC-SHA256.

For explicit local rotation, stop the server, add a fresh synthetic local 32-byte
key under `kid-2`, select it with `active_kid`, preserve mode 0600, then restart.
To retire the old key, retain its entry but set `status` to `RETIRED`.
Offline `--keyset-file FILE` pins that local snapshot: both active kids verify,
unknown kids report `UNKNOWN_KID`, retired kids report `KEY_RETIRED` (exit 1).
Deleting an entry instead reports unknown kid. There is no hot reload, network
key discovery, publication, expiry, historical-time policy, or fallback to another key.
Missing/invalid/insecure keysets report `SIGNATURE_KEYSET_*` errors.
`--key-file` and `--keyset-file` exclude each other and neither applies to workspace audit.
Synthetic committed keyset fixtures may check out mode 0644: copy and chmod 0600
before verification. Never use fixture keys outside tests.
`authentication` and `external_key` remain NOT_BOUND; `stage7_authenticated_export` is false.

## Signature inventory

`capital.signature_inventory.inventory_manifests(paths, *, keyset_file)` accepts
a list/tuple of 1–100 explicit paths and returns `KIX_CAPITAL_SIGNATURE_INVENTORY_V1`.
The CLI is `python3 -m capital.signature_inventory --keyset-file SNAPSHOT.json A.json B.json`.
It loads the strict DEV_ONLY keyset once with `create=False`, retaining either that
private snapshot or its closed `SIGNATURE_KEYSET_*` error for the entire batch.
Replacing, retiring or deleting the on-disk snapshot cannot change later rows;
a subsequent invocation observes the new file. No signer is constructed.

Snapshot and manifest reads walk every component using directory descriptors
with no-follow flags, then require a regular file and read bounded bytes from
that descriptor. A refused snapshot symlink returns `SIGNATURE_KEYSET_UNREADABLE`.
Secure-open support is mandatory. Limits are 8 MiB per manifest, 64 MiB aggregate
manifest bytes and 128 JSON container levels; strict JSON rejects duplicate keys,
invalid UTF-8 and non-JSON constants. Size checks include a one-byte growth probe.
Bytes read from invalid documents and failed reads also consume aggregate budget.
An advertised size beyond a limit is rejected without reading its body. At an
aggregate failure the current row fails and every remaining row is explicitly
skipped. Other independent errors permit subsequent files to be checked.

The report contains `label: DEV_ONLY`, `authentication: NOT_BOUND`,
`stage7_authenticated_export: false`, `funds_executed: false`, `keyset_error`,
`limits` (`max_inputs`, `max_manifest_bytes`, `max_total_bytes`, `max_json_depth`),
ordered `files`, and `summary`. Each file row has a one-based `index`, supplied
`path`, declared `content_digest` (64 lowercase hex or null), `kid` (1–128 ASCII
letters/digits/`-._` or null), `input_error`, and `verification`. Declared metadata
does not establish successful verification. `verification` embeds the existing
`verify_manifest` report unchanged, preserving section → digest → signature
precedence; it is null if reading, parsing or safe processing fails. Legacy HMAC
manifests still report `SIGNATURE_KEY_REQUIRED`: this CLI supplies only a keyset.
Unknown kids report `UNKNOWN_KID`; retired entries report `KEY_RETIRED` solely
under this snapshot. No historical validity or collection completeness is inferred.

Input errors are closed codes: `INVENTORY_INPUT_UNREADABLE` (including refused
links), `INVENTORY_INPUT_NOT_REGULAR`, `INVENTORY_SECURE_OPEN_UNSUPPORTED`,
`INVENTORY_DOCUMENT_INVALID`, `INVENTORY_MANIFEST_BYTES_LIMIT`,
`INVENTORY_TOTAL_BYTES_LIMIT`, and `INVENTORY_SKIPPED_TOTAL_BYTES_LIMIT`.
No exception text, key material, signature values or document bodies are emitted.
`path`, `content_digest` and `kid` are null if the snapshot failed to load, or if
the field contains a loaded snapshot key in hex (regardless of case) or as
filesystem text. The `index` still identifies the original input, and verification
uses the original document and the snapshot or its error.

`summary.requested` includes duplicates, `verified` counts completed verifier
calls including negative outcomes, `failed` counts all unsuccessful non-skipped
rows, and `skipped` counts unprocessed rows after aggregate exhaustion.
`complete` means every requested row reached the verifier. `all_valid` additionally
requires a loaded snapshot and every verifier `ok` true; a partial batch cannot
pass. `all_dev_signatures_verified` additionally requires every signature outcome
to be `VERIFIED_DEV_ONLY_INTEGRITY`. Unsigned manifests can pass content checks
while that last flag remains false. No flag describes authentication.

The CLI assembles one compact, sorted-key JSON line before emission: identical
inputs, paths and snapshot produce identical stdout. Exit codes are 0 for
`all_valid`, 1 for input/verification/keyset failure or incomplete processing,
and 2 for argument misuse. The API rejects invalid counts with `ValueError` before
loading anything. There is no discovery, stdin, implicit key lookup, generation,
rotation, repair, network access or input mutation.

## Local facade v1

### SIMULATED workspace capacity

The [provisional servicing policy](decisions/CAPITAL_SERVICING_HEADROOM.md)
applies to fresh commands. `GET /api/state` reports `capacity` and
`GET /api/overlay` reports the same counts under `capacity.headroom`.
The original `operation_count`, `operation_capacity` and overlay buckets keep
their meanings. Each dimension reports `current`, `admission_max`, `hard_max`,
`admission_remaining`, `hard_remaining` and `status`. Status is `AVAILABLE`,
`ADMISSION_CUTOFF` or `HARD_EXHAUSTED`. Remaining counts describe room for
growth in that dimension. Other constraints can still prevent a write.

| Projected occupancy | Admission maximum | Hard maximum | Admission refusal bound | Hard refusal bound |
|---|---:|---:|---|---|
| `receipts` | 400 | 500 | `RECEIPT_ADMISSION_MAX` | `MAX_OPERATIONS` |
| `overlay_entries` | 1,800 | 2,000 | `OVERLAY_ADMISSION_MAX` | `OVERLAY_MAX_ENTRIES` |

- Admission includes `offer`, `approve`, `bind_settlement`, `draw`, `register_slice`,
  `open_slice`, `record_external_fact` and `extend_maturity`. Both projected counts must fit,
  including a dimension with zero growth. At exactly 400 receipts an admission
  that adds only an overlay entry can still fit. At 401 it cannot.
- Existing-case servicing and explicit `advance_day` share the remaining space.
  Stored business rejections count. Servicing attempts against unknown cases
  use the admission budget if they store a rejection. A new fact also needs
  room for receipts plus all recorded facts, including superseded ones, within
  500. That combined check applies only to new facts.
- The locked preflight counts actual generated records. A principal payment
  adds a receipt and one overlay entry. Interest only adds one overlay entry.
  A default can add an anchor. A tick counts its binding, clock, postings,
  margin events and any explicitly requested write-off. An operation that
  exceeds a bound leaves no partial record. No write-off or repayment runs
  automatically.
- After access and identity checks, exact replay and conflicts precede planning.
  Domain errors retain their codes. Per-case, slice, byte, clock, decision-record
  and fact limits remain in force. Count refusals return `409 SIMULATION_CAPACITY`
  with the limiting `bound` from the table, checking hard limits first and
  receipts before entries. No refusal evicts history. At a hard maximum only
  zero growth in that dimension can fit.
- Valid files above either admission cutoff reopen unchanged. For example,
  450 receipts and 1,850 entries leave at most 50 and 150 slots respectively.
  No counters are persisted. Reads, session changes and in-memory agent
  proposals consume no workspace slots.

### Routes

- `GET /api/permissions`: read-only `KIX_CAPITAL_PERMISSION_CATALOG_V1` catalog with ordered `routes` (`method`, `route`, `children`, `permission`) and `role_permissions` sets. Includes all GET, POST and static registrations; static permissions are null because assets precede authentication. Requires `reference:read`: organizer, auditor and observer allowed; agent receives `403 ROLE_FORBIDDEN`. No token defaults to organizer. Labels are `SIMULATED`, `SYNTHETIC_LOCAL_ROLE`, identity and authentication `NOT_BOUND`; no tokens or operational state are exposed or changed. `python3 scripts/auth_matrix.py --check` fetches this served catalog on an ephemeral memory-only loopback server and reconciles it with the pinned matrix and both generated documentation blocks; `--write` remains offline.

- `GET /api/state`: process identity, `version`, synthetic fixtures, current F04 views, `terms` (a `{status, reason, terms_version, notes_source, note_sha256}` snapshot of the decision-note overlay, where `status` is `BOUND`, `PARTIAL` or `NOT_BOUND`, `reason` is null unless `NOT_BOUND`, and `terms_version` is the note's version or null), pinned source, `assets`, local CSRF token, capacity, workspace status and undecided capabilities. `assets` is an array of exactly one entry, the declared KRW AssetSpec `{namespace: "fiat", reference: "KRW", decimals: 0, max_atoms: 1000000000000}` (declared once in `capital/assets.py`; PROVISIONAL per `docs/decisions/CAPITAL_UPSTREAM_BINDING.md` section 3.6). `max_atoms` is the pinned FSM `MONEY_MAX` fixture bound, not a registry limit. There is no asset registry (DEFERRED), no FX (NOT_ADOPTED) and no second asset; amounts stay integers in that one asset. `version` is `__version__` from `capital/__init__.py`, the same value `--version` prints as `kix-capital <version>`. `durable` is `false` for the default memory process and `LOCAL_FILE_WORKSPACE` when `--workspace` is selected. That string is a development file label, not stage5 durable transaction recovery. The claim table `tests/read_model_claims.json` maps this route's case views to the pinned upstream draft `docs/contracts/READ_MODEL_QUERIES.md` `get_credit_advance` (checked by `scripts/read_model_claims_check.py`, label CLAIM_CONFORMANCE); the route itself is unchanged.
- `POST /api/commands`: `{instance_id, operation_id, op, advance_id, args}` is required.
  Optional top-level fields are `proposal_id`, `asset` and `operator_reason`.
  Only `default` also accepts top-level `approvals`. It can carry both `approvals`
  and `operator_reason`. The reason never satisfies an approval requirement.
  The server rejects unknown keys. Use a `sim-` prefix for `advance_id` and
  keep operation identity immutable. Send `Content-Type: application/json` and
  the same process's `X-Capital-Token` for the role bound by `POST /api/session`
  (initially organizer). The demo allows 8192 bytes per request and retains
  up to 500 operations.

  If supplied, `asset` must match the declared KRW AssetSpec in every key,
  value and type. A bare `"KRW"`, a float or boolean in place of an integer,
  or an extra or missing key returns `400 ASSET_MISMATCH` after the role and
  `SESSION_CHANGED` checks and before the idempotency lookup. A mismatch writes
  no journal entry or receipt and leaves `state_digest` unchanged. A new ID
  still returns `UNKNOWN` from `GET /api/operations/{id}`. A matching asset
  has no effect on execution and the receipt omits it.

  `operator_reason` accepts 1–200 printable ASCII characters (0x20–0x7E).
  Invalid values return `400 INVALID_REASON` before idempotency or apply.
  This is free-form operator context with no personal data. It is not authentication or approval evidence.
  The receipt stores it outside the journal fingerprint. Changing, adding or
  omitting it on replay returns `409 IDEMPOTENCY_CONFLICT`. Both desks show
  reasons for rejected commands and successful `reconcile` as workspace context
  without assigning a journal position or case. Capacity includes the full
  serialized workspace with receipts, journal, case mappings, folded overlay
  cache and envelope metadata on every write. Missing headroom, overlay
  capacity or clock bounds return `400 NOT_BOUND` before a fresh F04 command
  can apply. A matching retry can still read the stored receipt. Restore
  checks the original canonical envelope, including when notes are unavailable.
  The 4 MiB limit includes JSON escapes and excludes formatting whitespace.
  Even with fresh checksums, an oversized envelope returns
  `WORKSPACE_UNREADABLE`, fails offline audit at `service_restore` and yields
  an `INCOMPLETE` evidence pack.
- `POST /api/session`: (opt-in `--authorizer fake-idp` also requires `Authorization: Bearer` from `scripts/fake_idp.py`; label `LOCAL_FAKE_IDP`, identity stays `NOT_BOUND`) strict `{role}` where `role` is `organizer`, `auditor`, `observer`, or `agent`. Requires a token already bound to some synthetic role, plus `Content-Type: application/json`. Returns the process-local loopback token for that role. The same role returns the same token. The `agent` role returns the agent token for the simulated QUERY/PROPOSE lane (`SIMULATED_AGENT_GRANT`); the response still reports `agent_grant: NOT_BOUND`, and that token is denied every GET and every command (`403 ROLE_FORBIDDEN`). It holds only the five `agent:*` lane permissions (`agent:query_grant`, `agent:query_subject`, `agent:propose_action`, `agent:withdraw_proposal`, `agent:propose_grant_change`), so it cannot call `POST /api/session` itself. This does not change `operation_count` or `state_digest`. It is self-selection on loopback, not authentication.
- `GET /api/operations/{operation_id}?instance_id=…`: original ACCEPTED/REJECTED receipt, UNKNOWN if absent. An absent receipt never authorizes a retry. Session mismatch is 409. The claim table `tests/readiness_claims.json` binds this route's stored-first-result and UNKNOWN semantics plus the loopback bind, lock and torn-file behaviors to the pinned `docs/contracts/READINESS_RUNTIME.md` boundary prose (`scripts/readiness_claims_check.py`, label CLAIM_CONFORMANCE, SIMULATED analogue — the upstream `readiness/` journal format is not vendored or implemented); the routes themselves are unchanged.
- `GET /api/evidence`: read-only immutable settlement fixture values, per-view digest, source pin, missing live financial measures; no source cut or completeness invented. Permission `projection:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`.
- `GET /api/projection`: read-only local candidate. Permission `projection:read` (organizer and auditor; observer is forbidden). Omitted `mode` and `mode=simulation` project the accepted F04 journal plus the three immutable settlement views into `SIMULATION_FIXED_V1`. The envelope is `mode=LOCAL_PROJECTION_CANDIDATE`, `accounting_policy=SYNTHETIC_UNADOPTED`, `tax=NOT_BOUND`, `legal=NOT_BOUND`, `operating_ledger=NOT_BOUND`, `funds_executed=false`, `policy_adopted=false`, `workspace_mutated=false`. `cut` is the current `state_digest`. `mode=coa-candidate` returns the additive `CAPITAL-COA-V1` candidate (`mode=LOCAL_PROJECTION_COA_CANDIDATE`, chart `SIMULATION_FIXED_V2`, from `capital/coa.py`): 4-digit codes, dimensions (`asset`, `advance_id`, `claim_id`, `sim_day`, `chart_version`, `terms_version`) on each entry, KRW as the one declared AssetSpec, debit = credit per asset and `sim_day` in `balance_groups`, interest postings read from the overlay ledger (`1110` Dr / `4100` or `4110` Cr; after the accepted `default` the accrual goes to the `9700` memo with a candidate-only `9790` counter-memo and not to income), settlement claim face only in the `9100`/`9110` memo accounts, and `9150`/`9160` derived. Payment interest posts Dr 1000 / Cr 1110; suspended interest received posts Cr 4110 with Dr 9790 / Cr 9700 release. Repayment principal remains solely in the F04 mapping. Post-default recovery additionally credits 1100 for principal; write-off posts Dr 5200 / Cr 1100, reverses recognized interest (Dr 4100/4110 / Cr 1110), and releases suspended interest without income. Late recovery posts Dr 1000 / Cr 4300. Unapplied cash uses candidate-only memo accounts 9810 (held, debit-normal) / 9890 (contra, credit-normal); 9790 is also candidate-only. A non-KRW asset is `ASSET_MISMATCH`. The labels stay `SYNTHETIC_UNADOPTED`, `tax=NOT_BOUND`, `legal=NOT_BOUND`, `operating_ledger=NOT_BOUND`, `policy_adopted=false`; it is not revenue-recognition adoption. The V1 response and the export manifest do not change. Any other mode, including `operating`, `ledger`, and `operating-ledger`, returns 400 `NOT_BOUND` and does not project. There is no POST. The handler reads copies only: receipts, reservations, `state_digest`, and `operation_count` stay unchanged. This is not `fin-ledger-contract`, not revenue recognition, and not an operating ledger.
- `GET /api/scenarios` and `/api/scenarios/{id}`: nine fixed F01–F03 fixtures, 35 replay steps with per-payee values, expected refusal and public conservation checks. Disposable books are separate from workspace state; GET does not append commands, receipts or reservations. No caller-provided policy or write endpoint. The two allocation orders and 500bps policy are explicit test fixtures, never a selected operating policy.
- `GET /api/preview/{advance_id}?instance_id=…`: restore the current accepted journal into a disposable F04 machine and test draw there. Response binds instance, advance and observed state digest; `write_authorized=false`. No active reservation, receipt or journal mutation. It is a point-in-time diagnostic; an actual later command rechecks all gates. Permission `projection:read`.
- `GET /api/read/credit_advance/{id}`, `GET /api/read/credit_claim/{id}` and `GET /api/read/settlement/{id}`: read-only point queries shaped like `get_credit_advance`, `get_credit_claim` and `get_settlement` of `docs/contracts/READ_MODEL_QUERIES.md` (kix-protocol draft 0.1, pinned `244595db1524cbb1a01148baa07d6d28cd1b8dc6`). A local consumer rehearsal, SIMULATED, not a read model. The path is exactly `<kind>/<id>`; a bare kind, an unknown kind or an extra segment is `404 NOT_FOUND`, and there are no `list_*` routes because the draft leaves paging, sort key and cursor lifetime UNDETERMINED. The query string is ignored. The response is the draft §3 envelope around the unmodified pinned view dict: `read_schema_version` `0.1`, `query` (the draft query name), `query_digest`, `fixture_mode` `REFERENCE_IN_MEMORY`, `accepted_through`, `visibility_enforced` `false`, `visibility_matrix` `UNDETERMINED`, `mode` `READ_MODEL_REHEARSAL`, a `label`, and `body`. `query_digest` is the sha256 of the canonical JSON `{id, query}`; the draft names no algorithm, so that is a Capital choice. `accepted_through` is the length of the credit machine journal for the two credit queries, and the fixture settlement book's own journal length (its `accepted_entries`) for `settlement`. There is no `logical_time_ms` (neither machine has a clock) and none of the `ReadObservationV1` names the draft reserves. The body keys are exactly those of draft §2.11 (25), §2.12 (51) and §2.13 (24), including the always-false flags; the claim body has no `lifecycle_authority`. Errors: `400 INVALID_ID` for a malformed id (empty, over 100 characters, or padded with whitespace; the HTTP path is not percent-decoded), `404 UNKNOWN_ADVANCE`, `404 UNKNOWN_CLAIM` and `404 UNKNOWN_SETTLEMENT`. A mock credit claim exists only after a `draw` has noted it, so a valid fixture id is `UNKNOWN_CLAIM` before then. With `--producer gate-fake` the remote book has no claim view and `credit_claim` answers `400 NOT_BOUND`. Permission `projection:read` (organizer and auditor); observer and agent receive `403 ROLE_FORBIDDEN`. Visibility classes are not enforced: the response says so, and any fixture id is readable by an allowed role. Draft §8 holds for every query: `state_digest`, `canonical_state`, the journal, the receipts and `operation_count` are identical before and after, and a mismatch is `500 READ_ONLY_INVARIANT`. The pinned ownership source clause of §8 is trivially satisfied here because Capital builds the credit machine with no ownership source.
- `GET /api/underwrite/{advance_id}?instance_id=&sim_day=&amount=`: read-only simulated underwriting decision record for the six ordered `underwriting_depth` checks (U1–U6) in `docs/decisions/CAPITAL_FINANCIAL_TERMS.md`. The label is `simulated underwriting record — rule checks only, not an approval`; `mode` is `SIMULATED_UNDERWRITING_RECORD`. The response carries `rules_version`, `inputs_digest`, `tier`, `borrowing_base`, `caps_remaining`, `decided_by_role`, `sim_day`, the ordered `checks`, `failed_check`, and `proposal` (`APPROVE`/`DECLINE` — a proposal only; `approve` stays a caller decision and the record never blocks it). An existing advance id evaluates the recorded offer amount (`?amount=` must match it when given); a fixture id evaluates a candidate offer and requires `?amount=`. Caps, the two-person threshold, and tier advance rates come from the note and are never copied into code. A missing or unusable note returns `status` `NOT_BOUND` / `terms not bound` with no numeric fields. Permission `projection:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. Receipts, reservations, `state_digest`, and `operation_count` stay unchanged; `underwriting_executed` and `kyc_executed` stay false.
- `GET /api/overlay`: read-only SIMULATED overlay ledger (`mode` `SIMULATED_OVERLAY`, label `SIMULATED memo ledger — not a payment, not a receivable, not an F04 journal entry`). It reports `sim_day` (`clock_source` `SIM_LOGICAL_CLOCK`; never wall-clock), the recorded `terms_binding`, `overlay_state_digest`, `entry_count`, a `capacity` block (the ADOPTED demo bounds from `docs/decisions/CAPITAL_OVERLAY_STATE.md`, `DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY`) and one `advances[]` row per drawn advance: `tier` (from the accepted draw receipt `credit.settlement_gate`, fixed for the life of the advance), `draw_day`, `maturity_day`, `principal_outstanding_krw`, posted `interest_due_krw` and `default_interest_due_krw`, the carried exact remainders, `accrued_through_sim_day`, an `allocation` proposal in the note's `repayment_allocation_order` (`DEFAULT_INTEREST`, `INTEREST`, `PRINCIPAL`) for a full payoff, `fsm_repay` (`{amount, sequence, proposal_only}` for the principal portion, or `null`), and a read-only `close_ready` that is true only when the phase is `DRAWN` and principal, interest and default interest are all 0. `?operation_id=` adds an `operation` object for a lost-response lookup: the recorded receipt, or `{outcome: UNKNOWN, retry_authorized: false}`. When the terms note is `NOT_BOUND` (missing note, or `interest_rate`, `term` or `default_loss_treatment` not ADOPTED and usable) the read is HTTP 200 with `terms not bound` and no accrual numbers. Permission `projection:read` (organizer and auditor); observer receives `403 ROLE_FORBIDDEN`. `funds_executed`, `f04_journal_written`, `workspace_mutated` and `write_authorized` are false. `interest_payments` is an object (`status` `RECORDED`, `NONE_YET` or `NOT_BOUND`, `payments_recorded`, `paid_default_interest_krw`, `paid_interest_krw`, the remaining `default_interest_due_krw` and `interest_due_krw`, `unapplied_cash_krw`, `basis` `SIM_REPAY_MEMO`, `amounts` `UNVERIFIED_ASSERTED`); rows add `interest_paid_krw`, `default_interest_paid_krw`, `unapplied_cash_krw`, so `interest_due_krw` is now posted minus paid. For a non-empty overlay a top-level `close_gate` and a per-row `close_gate` (`status` `CLEAR`, `INTEREST_DUE` or `UNAPPLIED_HELD`, plus the three amounts) are advisory only and never reject an F04 `close`; the same `close_gate` is added to `GET /api/state` only then. `warnings[]` lists `UNPOSTED_F04_REPAY` for a direct F04 repay with no repayment entry; it is computed at read time from the F04 journal and is not part of the overlay digest (the fold has no F04 access). `export` is `INCLUDED_IN_MANIFEST_V3` when the overlay journal is non-empty and `ABSENT_WHEN_EMPTY` otherwise (see `GET /api/export/manifest`). A top-level `margin` block and a per-row `margin` report the `additional_margin` rules (SIMULATED): `checked`, `triggered`, `limit`, the integer base (`eligible_face_krw`, `advance_rate_bps`, `base_krw`, `headroom_krw`, possibly negative), `cure_deadline`, the effective maturity and `default_eligible_day`. Every `advance_day` evaluates the rules; a call fires on the first tick with `outstanding_exposure > floor(eligible_face × advance_rate_bps / 10000)` and sets `cure_deadline = day + cure_window_days` (5); a partial repay back within the base by the deadline (inclusive) records a `margin_cure`; an uncured call becomes `ACCELERATED` (`maturity := min(maturity, cure_deadline)`, `default_eligible_day = maturity + grace + 1`) and later emits one `DEFAULT_ELIGIBLE` proposal for a human operator — the F04 `default` command is never called and the F04 journal is not written (`f04_default_called` false, `proposal_only` true). Workspace settlement views are immutable, so there the block reports `checked` true, `triggered` false, `limit` `FIXTURE_VIEWS_IMMUTABLE` (source `READ_ONLY_FIXTURE`) and journals nothing; only a disposable `ScenarioReplaySource` book (`SIMULATED_DISPOSABLE_BOOK`) can raise a call. Cure options 2 and 3 are `NOT_BOUND`. Accelerated advances are re-based per the PROVISIONAL PRODUCT DECISION in `docs/decisions/CAPITAL_DEFAULT_RECOVERY.md` (`acceleration_interest_rebase`), implemented by `overlay-recovery-writeoff`: the row carries `interest_rebased` true and an `interest_rebase` block (`status` `REBASED`, `accelerated_maturity_sim_day`, `default_interest_from_sim_day`, `default_eligible_sim_day`, `earliest_writeoff_sim_day`, `default_sim_day`, `writeoff_sim_day`, `flags` such as `DEFAULT_COMMAND_OVERDUE`); an unaccelerated row reports `status` `NOT_ACCELERATED`. The same read adds a `recovery` block (`label` `SIMULATED`, `proposal_only` true, `f04_default_called` false) with the recorded `RECOVERY`/`WRITEOFF` entries, per-advance outstanding loss and residual claim, waterfall quotes, and `reserve_binding` `NOT_BOUND` / `reserve_step_version` `UNBUILT_V1`.
- `GET /api/overlay/slices`: `projection:read` (organizer/auditor). Read-only provisional `SIMULATED` / `SHADOW_NOT_APPLIED` registry, derived served/outstanding/encumbered face, structural recourse shortfall, holder-first arithmetic, capacity and same-beneficiary other-claim recourse quotes. Optional `quote_claim_id`, `quote_payee_label`, `expected_days` together return the existing claim-purchase size/price result with a state-bound `registry_check` and `result_digest`; nothing is registered by a GET. All non-execution flags remain false.

- `GET /api/risk/covenants`: read-only SIMULATED covenant watch (`SIMULATED_COVENANT_WATCH`; permission `projection:read`). It folds only the F04 journal, overlay clock and bound terms note into per-advance `CLEAR`, `WATCH` or `BREACH` status and server-provided reason strings. It reconciles outstanding totals to `GET /api/risk`; all `applied` and `enforced` flags are false. A missing note returns `NOT_BOUND` without watch-list numeric sections. This route never enforces a covenant or blocks a command.
- `GET /api/risk/scenarios` and `GET /api/risk/scenarios/{id}`: read-only named what-if scenarios over the same risk and covenant folds (`mode` `SIMULATED_WHATIF`; permission `projection:read`, so observer and agent get `403 ROLE_FORBIDDEN`; no query string, no POST). The index names the fixed catalog — `largest-advance-default`, `refund-shock`, `all-watch-breach`, `concentration-cap-hit` — and each id deep-copies the integer inputs `GET /api/risk` and `GET /api/risk/covenants` consume, applies one stated assumption, and re-folds `risk.build` plus `covenants.build`: mark the largest open advance `DEFAULTED` at the recorded `sim_day` (max outstanding, smallest id on ties), raise `refund_face` by the largest spec-pinned shock of eligible face on every margin-assessed `DRAWN` advance (a hypothetical `CALLED` row is reported for newly breaching subjects, never recorded), project `sim_day` one day past the last recorded maturity, or inject one hypothetical draw `sim-whatif-cap` just over the tightest bound U4 cap. `reconciliation` carries `baseline_outstanding_krw`, `assumption_delta_krw`, `scenario_outstanding_krw` and `matched`, plus the baseline digests; `applied`, `enforced`, `policy_adopted` are always false and `accounting_policy` is `SYNTHETIC_UNADOPTED`. A scenario that finds no target folds unchanged inputs and reports `evaluated` false with `unevaluated_reason`. An unknown id answers `400 SCENARIO_UNKNOWN` before the terms check; a missing or unusable terms note returns `NOT_BOUND` with no numeric sections while the index still names the fixed set. No journal, overlay entry, receipt or reservation is written. Probability models, floats and external data are out of scope. The seeded demo fold is byte-pinned in `tests/vectors/risk_scenarios.json`.
- `GET /api/portfolio/snapshot`: requires `projection:read` and exactly one current `instance_id`. Unknown/duplicate query parameters return `INVALID_ARGUMENTS`; missing, blank or stale identity returns `SESSION_CHANGED`. Authorization runs first. The SIMULATED `KIX_CAPITAL_PORTFOLIO_SNAPSHOT_V1` response composes terms rollup, risk, covenants and forecast from detached inputs while holding the command lock. `LOCAL_DIAGNOSTIC` binds `state_digest`, `overlay_state_digest`, `sim_day`, `fixtures_digest`, `policy_inputs_digest` and `inputs_digest`; `snapshot_digest` binds the cut, assumptions, completeness and component bodies, excluding session ids, paths, timestamps and telemetry. Canonical JSON uses sorted keys, compact separators and ASCII escapes, with version tags. Complete means complete only in this local diagnostic scope. Only the in-process pinned producer, immutable built-in `FixtureViews`, loaded decision-note terms and healthy reconciled storage qualify. Gate-fake is explicitly `GATE_FAKE_UNSUPPORTED`; other unsupported producers, mutable fixtures, unbound/partial terms, damaged or mismatched storage and missing draw receipts return HTTP 200 `INCOMPLETE`, with reasons, explicit section markers and null unavailable sections/cut fields. No zero totals are fabricated. Terms rollup keeps default draw day 0 and captured sim day; risk, covenants and forecast keep recorded draw days. Forecast retains `EXPECTED_DAY_NOT_PROVIDED`. `NOT_APPLICABLE` rows and reserve/stress nonclaims remain visible. Identical calculation inputs have identical digests. Reads never save, accrue, reserve, journal, or execute funds. `authenticated_source_cut` stays `NOT_BOUND`; cross-process consistency, historical storage, UI changes and export-manifest changes are out of scope.
- `GET /api/risk`: read-only SIMULATED portfolio risk analytics (`mode` `SIMULATED_RISK_ANALYTICS`, label `SIMULATED portfolio risk analytics — read-only, not a credit decision, not an accounting policy`; permission `projection:read`, so the observer and agent roles get `403 ROLE_FORBIDDEN`). It folds the accepted journal, the overlay clock (`sim_day`) and the `CAPITAL-TERMS-V1` note into integers only: `by_tier` and `maturity_buckets` (days to the standard maturity, `0-30`, `31-60`, `61-90`, `>90`; due-today and overdue exposure counts in `0-30`) and `overdue_aging` (`NOT_DUE`, `1-30`, `31-60`, `61-90`, `>90` days past maturity, `DEFAULTED`) each sum to the total outstanding, which `reconciliation` matches to the projection's advance outstanding; `concentration` gives `hhi_permille` (`sum(outstanding_b^2) * 1000 // total^2` over `beneficiary_role`) and utilization in permille against the U4 caps of `underwriting_depth`; `reserve.requirement_krw` is the sum over advances of `floor(outstanding * bps / 10000)` using the note's `reserve.provision_bps_of_outstanding` table (labeled not an accounting policy; `applied` false, nothing is booked); `stress` re-measures every `DRAWN` advance that has margin terms against the fixed integer shocks `[500, 1000, 2500, 5000]` bps of `eligible_face` and reports a non-decreasing `margin_call_count`, `called_outstanding_krw` and `shortfall_krw` per shock (hypothetical: no overlay entry, no receipt, `applied` false). `risk_digest` is a sha256 of the body without the envelope. Without a usable note the body is `NOT_BOUND` and carries no numbers. The bucket edges and the shocks are fixed by the node spec; every rate, cap and reserve weight is read from the note. Probability models, floats and external data are out of scope.

  The optional query `?refund_frontier=1&instance_id=<current session>` adds a
  SIMULATED/provisional `refund_frontier` block under the same `projection:read`
  authorization (organizer/auditor). With opt-in, accept exactly one `1` and one
  identity, no other parameters. Malformed/duplicate options return 400
  `INVALID_ARGUMENTS`; missing, blank or stale identity returns 409
  `SESSION_CHANGED`, after authorization. Unsupported adapters return 400
  `NOT_BOUND` / `COHERENT_SNAPSHOT_UNSUPPORTED` before adapter access.
  A degraded workspace returns 503 with its workspace error code before capture.
  The opt-in preserves the ordinary risk response, including the fixed-shock
  digest and its coverage of unassessed draws. The added block reports missing
  frontier inputs. Known zero-exposure cases report `NO_BREACH_IN_DOMAIN`
  with a null frontier, even when their claim mapping, gate or margin terms are missing.
  Supported numerical evaluation requires the built-in disposable ScenarioReplaySource.
  Canonical detached inputs scope consistency to service-lock-serialized mutations;
  direct external mutations of a disposable source are outside this local-cut claim.
  Witnesses shock distinct physical lines once and freeze debt and rates. At both
  boundary points they reevaluate cases linked to shocked lines through
  `margin.measure`, including linked zero-exposure cases under other beneficiaries.
  Portfolio minima are `ASSESSED_CASES_ONLY`.
  Registry lookup evidence includes journal count/digest, successful fold and full
  per-claim lookup rows as canonical JSON with row digests. A successful exhaustive
  empty lookup proves absence even when the lazy registry section is absent.
  `PROPOSED` occupies zero; OPEN/IMPAIRED/RESOLVED/VOID use residual face after
  served and recourse, with terminal service frozen by existing slice semantics.
  Any positive residual excludes the claim, including zero-eligible collateral.
  No margin/recovery/clock event or impairment recommendation is created.
- `POST /api/overlay/commands`: include optional top-level `operator_reason` in
  addition to the strict fields for these organizer commands (clock, repayment,
  recovery, claim slices and external facts). The same printable ASCII and
  context rules apply as for F04. Keep it separate from the required clock
  `reason` and any enumerated slice `reason`. The entry payload and reconstructed
  receipt retain it. Changing, adding or omitting it on replay returns
  `409 IDEMPOTENCY_CONFLICT` (`FACT_IDEMPOTENCY_CONFLICT` for external facts).

  The 64-byte string limits in `CAPITAL_OBSERVATION_RECORD.md` and
  `CAPITAL_CLAIM_SLICE_REGISTRY.md` apply to the unescaped reason. For a new
  command that otherwise qualifies, 65–200 printable ASCII characters return
  `409 SIMULATION_CAPACITY` with scope `external_facts` or `claim_slice_registry`,
  respectively. The serialized workspace and entry limits, including the
  1,024-byte repayment limit, count the JSON-escaped reason. Exceeding a limit
  stops the write before the live producer or workspace changes. Recovery
  commands also return `400 NOT_BOUND` if the overlay bounds are unavailable.

  Restore enforces the 4,096-byte limit on every overlay entry
  and the 1,024-byte limit on every repayment, including
  interest-only entries. Both limits use canonical JSON. For all six slice
  commands, admission and restore also check the unescaped reason against the
  independently loaded registry limit. Raising `max_string_bytes` in a stored
  proposal cannot raise the limit for that proposal or later commands on the
  slice, even after rebuilding the folded state and checksum. Restore marks
  the workspace `WORKSPACE_UNREADABLE` if an entry exceeds its limit, a
  repayment lacks a repayment bound, or a slice with `operator_reason` lacks
  an independent string limit. Offline audit fails at `service_restore` and
  the evidence pack is `INCOMPLETE`.

  Only `advance_day` writes `sim_day`. Its required fields are `{instance_id, operation_id, op: "advance_day", from_sim_day, to_sim_day, reason}` (the wire name of the decision's `advance_sim_day`); integers are plain non-negative ints of at most 6 digits and `reason` is a nonblank string of at most 120 Unicode code points encodable as UTF-8. An escaped lone surrogate returns `400 INVALID_ARGUMENTS` before directive validation or receipt lookup. Valid text is stored unchanged. Only the organizer has `overlay:command`. The route gate denies other roles before reading the body, with the denial codes described under Local authorization boundary v1. Checks run in this order: role, `workspace.status == ACTIVE` (else 503 with the status code), `instance_id` (`409 SESSION_CHANGED`), body shape and `operation_id`, idempotent replay (same body returns the stored receipt with `transport_duplicate: true`; a different body is `409 IDEMPOTENCY_CONFLICT`), terms gate (`400 NOT_BOUND` with `reason` `terms not bound`, or `terms version mismatch` when the recorded binding differs; nothing is written and nothing is accrued), `409 SIM_CLOCK_STALE` when `from_sim_day` is not the folded `sim_day`, `400 SIM_CLOCK_NOT_ADVANCING` (no rewind), `400 SIM_CLOCK_STEP` above the ADOPTED `max_step_days`, and `409 SIMULATION_CAPACITY` past `SIM_DAY_MAX`, the entry-count or entry-byte bounds, or `ENVELOPE_MAX_BYTES`. A volatile key (`created_at`, `saved_at`, `timestamp`, `timestamps`, or a nested `instance_id`) is `400 OVERLAY_VOLATILE_KEY` with nothing written. One atomic workspace save appends a `terms_binding` entry on first use, one `clock` entry, and one `interest_posting` entry per accruing advance. Interest is simple ACT/365 on the F04 `outstanding_exposure` (constant over the segment, because every command since the last tick happened at the folded `sim_day`) at the tier's `all_in_bps_annual` up to `draw_day + term_days` and at that plus `default_interest_add_bps_annual` after it, until the note's write-off day; rates are read from the note at runtime and stamped into each entry. Each posting is `floor(cumulative exact) - already posted` per bucket, so the sub-KRW remainder carries and the total always equals `floor(sum(outstanding * days) * bps / (10000 * 365))`. The draw day is the `sim_day` in force when the draw was journaled (`after_journal_index` of the draw). The F04 journal, `state_digest`, `operation_count` and receipts are never changed, and the FSM is never gated by the overlay. No agent can advance the clock; wall-clock, startup ticks and rewind do not exist. `actor` is `LOCAL_OPERATOR_SESSION_NOT_AUTHENTICATED`.

  The same route also takes `op: "post_repayment"` (CAPITAL_REPAYMENT_POSTING.md): strict `{instance_id, operation_id, op, advance_ref, at_sim_day, amount_krw, evidence_ref?, proposal_id?}`; unknown keys are `400 INVALID_COMMAND` and there is no client split, timestamp or payer identity. Checks run in this order: role, workspace ACTIVE, shape and ids, `operation_id` dedup (same body returns the stored receipt with `transport_duplicate: true`, any other body or a clock `operation_id` is `409 IDEMPOTENCY_CONFLICT`), proposal citation, terms gate (`400 NOT_BOUND`, or `409 REPAYMENT_TERMS_NOT_BOUND` before the first `advance_day` binding), `409 SIM_CLOCK_STALE` unless `at_sim_day` equals the folded `sim_day`, `404 UNKNOWN_ADVANCE`, `409 REPAYMENT_ADVANCE_STATE` (not drawn, or F04 refuses the repay), `400 REPAYMENT_AMOUNT` (zero with nothing held), then capacity (`409 SIMULATION_CAPACITY` for the amount, entries per advance and entry bytes read from the note plus the shared overlay bounds, `409 REPAYMENT_UNAPPLIED_CAP`). The split is `terms.allocate` over the posted dues in the note's order (the cash is `amount_krw` plus any held cash), interest is accumulated as an exact integer numerator over the denominator and each due is the floor minus what is paid, so no sub-KRW carry is lost. Only the principal portion reaches F04, as one pinned `repay` under the id `rp-` + the first 32 hex of `sha256("KIX_CAPITAL_REPAY_F04_V1|" + operation_id)`, in the same single workspace save and under the lock; a scratch copy of the machine takes the repay first, so a rejection leaves the overlay journal, receipts and `state_digest` untouched, and a failed save rolls the machine and receipts back. An interest-only posting never calls F04. A principal portion needs the in-process `PinnedFsmProducer` (else `409 REPAYMENT_PRODUCER_UNSUPPORTED`). Terminal F04 cases (`DEFAULTED` or `CLOSED`) cannot take principal repayment. Historical defaults without a day anchor and closed cases can still take interest-only postings subject to normal checks. A dated default permanently routes cash through recovery. New `post_repayment` attempts return `409 REPAYMENT_ADVANCE_STATE` (reason `RECOVERY_LEDGER_ONLY`) even for interest only, with absent or exhausted sources, or after write-off. Cash beyond the dues is held per advance as `SIM_UNAPPLIED_MEMO` and added to the next posting. The receipt carries `entry_no` (the 1-based overlay journal position, derived), the `allocation`, `f04` (`operation_id`, `receipt_ref`, or `null`), `unapplied_after_krw`, `close_gate`, `payment_basis` `UNVERIFIED_ASSERTED`; `f04_journal_written` is true only when a principal repay was issued. Replay and reload read the recorded entry and never call the producer. Amounts are operator-asserted, not bank observations; this is not a real payment, refund, waiver or write-off.

  Workspace restore, reconciliation, V3 manifest verification and paginated
  facts verification recompute the principal repayment ID from the posting's
  `overlay_id`. A link to a different F04 operation fails even when its case,
  journal position, amount and receipt reference match. Fact pages carry
  only the journals. Readers with receipts also check that the accepted
  operation's `result.effect.repay_id` and the matching credit repayment
  agree with the journal's `body.repay_id` and the posting's `f04_receipt_ref`.
  The amount and sequence must match as integers. A mismatch makes the
  manifest `INCOMPLETE` and fails V3 verification with `OVERLAY_FOLD_MISMATCH`.
  Offline workspace audit stops at `service_restore` with `WORKSPACE_UNREADABLE`.
  Direct F04 repayments remain valid without an overlay posting. For a
  direct repayment, the manifest verifier compares the receipt reference
  when both records are present. The independent SQL audit still checks
  journal identity, sequence and cumulative principal.

  The same route also takes the `overlay-recovery-writeoff` commands (`docs/decisions/CAPITAL_DEFAULT_RECOVERY.md`, human operator only — an agent role gets `403 RECOVERY_AGENT_FORBIDDEN` before any receipt lookup): `post_recovery` `{instance_id, operation_id, op, advance_ref, at_sim_day, amount_krw, source_ref{claim_id,payee_label,source_cut}, quote_ref, approvals?, proposal_id?}` applies observed set-off cash through the decided waterfall (default interest then interest then principal) only under a live quote. Secondary-source recovery is refused with `409 RECOVERY_WATERFALL_ORDER` while any bound-claim source has unconsumed cash; the operator must exhaust primary sources first. This applies before and after write-off. Entries stamp the observed source quotes so replay enforces the same order. `post_writeoff` `{instance_id, operation_id, op, advance_ref, at_sim_day, approvals?, proposal_id?, setoff_declined_reason?}` records the platform write-off (`409 WRITEOFF_NOT_ELIGIBLE` before `default_sim_day + writeoff_days_after_default`, `409 WRITEOFF_SETOFF_AVAILABLE` when observed unconsumed set-off sources remain without `setoff_declined_reason`, `409 DEFAULT_DAY_UNKNOWN` for an unanchored historical default), and `record_acceleration` `{instance_id, operation_id, op, advance_ref, at_sim_day, event, approvals?, proposal_id?}` records a non-margin acceleration event (`BENEFICIARY_INSOLVENCY_NOTICE` or `EVIDENCE_FRAUD_FINDING`). `advance_day` additionally accepts an atomic `writeoff` directive (its own `operation_id`, `advance_ref`, `at_sim_day == to_sim_day`) folded inside the same save. Above `underwriting_depth.two_person_threshold_krw` (default amount basis: FSM outstanding principal; recovery: `amount_krw`; write-off: `writeoff_principal_krw`; recoveries on the same advance and `sim_day` are summed) two distinct `approver_label` values are required, else `409 TWO_PERSON_REQUIRED`. Other refusal codes: `409 RECOVERY_NOT_DEFAULTED`, `RECOVERY_EXCEEDS_CLAIM`, `RECOVERY_SOURCE_EXCEEDED`, `RECOVERY_QUOTE_STALE`. All entries are `SIMULATED` overlay-journal memos; the F04 journal and `state_digest` are untouched and a DEFAULTED case is never revived.

  The same route also takes `op: "record_external_fact"` (`docs/decisions/CAPITAL_OBSERVATION_RECORD.md`, provider-capture-recon): strict `{instance_id, operation_id, op, at_sim_day, payload}` where the payload is `{fact_class: "PROVIDER_PAYMENT_CAPTURE", claim_id, order_ref, amount_krw, claimed_provider_ref, sim_day, effective_sim_day, captured_sim_day, authority{role, approvals[], proposal_id?}, label: "SIMULATED", verification: "UNVERIFIED_ASSERTED", funds_executed: false, provider_call_made: false, legal_effect: "NOT_ASSESSED", supersedes_fact_id?}`. Organizer only: an agent gets `403 FACT_AGENT_FORBIDDEN` and auditor/observer `403 FACT_ROLE_FORBIDDEN` before the body is validated; the server stamps `recorded_by_role: "organizer"` into the stored payload. Checks run in this order: role, workspace ACTIVE, volatile/personal keys (`400 OVERLAY_VOLATILE_KEY`, recursive, top-level `instance_id` exempt), strict shape, `instance_id` (`409 SESSION_CHANGED`), `operation_id` token, day shape, payload shape and constants, payload `sim_day == at_sim_day`, `operation_id` dedup (identical retry returns the stored receipt with `transport_duplicate: true`; any different reuse, including cross-kind, is `409 FACT_IDEMPOTENCY_CONFLICT`), `409 SIM_CLOCK_STALE` unless `at_sim_day` equals the folded `sim_day`, policy loaded (`409 NOT_BOUND`), then reference and capacity validation: `409 FACT_CLAIM_UNKNOWN`, supersession must name an earlier ACTIVE fact of the same claim and class (`409 FACT_SUPERSEDE_INVALID`, chain depth over four is `409 FACT_SUPERSEDE_DEPTH`), 128 entries/16 per claim (`409 SIMULATION_CAPACITY` with `scope: external_facts`). `verification` values `PROVIDER_CONFIRMED`/`BANK_MATCHED`/`CHAIN_CONFIRMED` are `409 FACT_VERIFICATION_NOT_BOUND`; `SETTLEMENT_CASH_ARRIVAL`/`REFUND_EVENT_OBSERVED` are adopted but unrecorded here (`409 NOT_BOUND`); any other class is `400 FACT_CLASS_NOT_ADOPTED`; `effective_sim_day`/`captured_sim_day` above `sim_day` is `409 FACT_FUTURE_DAY` and they must equal each other. One atomic save appends an `EXTERNAL_FACT` entry; the fold keys `state.observations` by fact id with a derived `ACTIVE`/`SUPERSEDED` status and the key is absent when empty. Facts never touch the F04 journal, `state_digest`, receipts, the FSM, shadow slices or set-off sources; they are unverified operator assertions, not provider confirmation.
- `GET /api/terms` and `GET /api/terms/{advance_id}?instance_id=&draw_day=&as_of_day=&expected_settlement_cash_day=`: read-only simulated overlay of ADOPTED entries in `docs/decisions/CAPITAL_FINANCIAL_TERMS.md`. The label is `simulated overlay — not vendor FSM arithmetic, not an offer`. `mode` is `SIMULATED_OVERLAY`. Days are hypothetical query parameters and are not stored. The top-level `status` is one of `BOUND`, `PARTIAL`, `NOT_BOUND`. `BOUND` means every entry is ADOPTED and usable. `PARTIAL` means some entries are ADOPTED and usable while others are UNDETERMINED or NOT_BOUND, and the sections that depend on those entries report `NOT_BOUND`. `NOT_BOUND` means a missing note, a bad block, or no usable ADOPTED entry; it returns HTTP 200 with `terms not bound` and no numeric term fields. Permission `projection:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. Receipts, reservations, `state_digest`, and `operation_count` stay unchanged. This is not an offer, not underwriting, and not vendor FSM arithmetic. The zipapp bundles the note and uses the same usability checks with `notes_source=BUNDLED_IN_ARTIFACT`.
- `GET /api/terms/{advance_id}/allocation?instance_id=&as_of_day=&cash=&draw_day=&expected_settlement_cash_day=`: read-only repayment allocation quote on the same overlay. `instance_id`, `as_of_day`, and `cash` are required; `draw_day` defaults to `0` and `expected_settlement_cash_day` is optional. All of them are hypothetical query parameters and are not stored. The `interest` section carries the accrued contract interest as an exact rational (`ACT_365_FIXED` simple interest on current `outstanding_exposure`, tier from the draw receipt `settlement_gate`) and the default-interest bucket for days past `maturity_day`. Each bucket is floored to 1 KRW from its own exact rational; the unposted remainder stays accrued. The `allocation` section splits the hypothetical `cash` in the note's `repayment_allocation_order` (`DEFAULT_INTEREST` then `INTEREST` then `PRINCIPAL`) and reports per-bucket amounts, `unapplied_cash`, and the post-application `remaining` dues. `fsm_repay` is `{amount, sequence}` for the principal portion only, or `null` whenever that portion is 0 or the phase is not `DRAWN`; the pinned FSM is never invoked and its journal is untouched. `close_ready` is true only when the phase is `DRAWN` and the hypothetical payment would leave `principal_outstanding`, `interest_due`, and `default_interest_due` all at 0. A missing, empty, or unknown-token `repayment_allocation_order` fails closed: the `allocation` section is `NOT_BOUND` and no order is invented. PARTIAL and NOT_BOUND behavior mirrors the case overlay, including `terms not bound` with no numeric fields. Permission `projection:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. Receipts, reservations, `state_digest`, and `operation_count` stay unchanged. This is a quote preview, not a repayment, not an offer, and not vendor FSM arithmetic.
- `GET /api/terms/{advance_id}/setoff?instance_id=&as_of_day=&draw_day=&expected_settlement_cash_day=`: read-only set-off and recovery proposal quote on the same overlay. `instance_id` and `as_of_day` are required; `draw_day` defaults to `0` and `expected_settlement_cash_day` is optional. All of them are hypothetical query parameters and are not stored. The quote applies the ADOPTED `collateral_execution` primary step (`SETOFF_AGAINST_BENEFICIARY_SETTLEMENT_DISTRIBUTION`) of the financial-terms note to the advance's bound immutable settlement view: `settlement_view` classifies each payee line by the settlement note's CAPITAL-ALLOC-V1 class table and counts only the lines that sit in the counterparty-proceeds class and are beneficiary-mapped through `additional_margin.beneficiary_payee_map`. `setoff_amount` is `min(outstanding_exposure, base_krw)` where `base_krw` is `max(0, distributed − recovery_due)` summed over those counted lines — cash under `recovery_due` is never counted and no cash is invented. `base_reason` is `ALLOCATION_OBSERVED`, `ALLOCATED_CASH_UNDER_RECOVERY`, or `ALLOCATION_NOT_OBSERVED` (a bound view with no distribution quotes 0, never an invented number). `capped_by` reports which side of the minimum bound. The `allocation` section splits the proposed amount in the note's `repayment_allocation_order` (`DEFAULT_INTEREST` then `INTEREST` then `PRINCIPAL`) through the same arithmetic as the repayment allocation quote; `fsm_repay` carries the principal portion only, or `null`. `execution_authority` echoes the note (`HUMAN_OPERATOR_TWO_PERSON; AI proposes only`) — the quote refuses to price when the adopted step is not set-off or the authority is not human. `route` is `FSM_REPAY` for `DRAWN`, `OVERLAY_RECOVERY_LEDGER` for `DEFAULTED`, `NOT_APPLICABLE` otherwise, and `post_default` is `OVERLAY_RECOVERY_LEDGER_NOT_IN_SCOPE`. PARTIAL and NOT_BOUND behavior mirrors the case overlay, including `terms not bound` with no numeric fields. Permission `projection:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. Receipts, reservations, `state_digest`, and `operation_count` stay unchanged; `proposal_only` is true, `applied`, `funds_executed`, `workspace_mutated` and `write_authorized` stay false, and the pinned FSM is never invoked. This is a proposal quote only — not an offer, not an execution, and not vendor FSM arithmetic.
- `GET /api/terms/portfolio?instance_id=&as_of_day=&draw_day=&expected_settlement_cash_day=`: read-only portfolio rollup on the same overlay. `instance_id` and `as_of_day` are required; `draw_day` defaults to `0` and `expected_settlement_cash_day` is optional. All of them are hypothetical query parameters and are not stored — the rollup deliberately uses these hypothetical query days, so every evaluated row shares the query `draw_day` and `draw_day_source` says `QUERY_PARAMETER` or `DEFAULT`. The recorded clock is `GET /api/overlay`: its `sim_day` and per-advance `draw_day` (`advances[]`) come from the overlay ledger, and the rollup does not read them. The literal `/api/terms/portfolio` is matched before the `{advance_id}` fallthrough, so an unknown id such as `/api/terms/sim-missing` still answers `404 UNKNOWN_ADVANCE`. Each evaluated row carries `status: BOUND`, `advance_id`, `phase`, `tier` (`T1`/`T2`), `principal`, `draw_day`, `draw_day_source`, `term_days`, `term_source` (`standard`/`settlement_linked`), `maturity_day`, `days_past_maturity`, `contractual_days`, `default_days`, `contract_exact`/`contract_interest_krw`, `default_exact`/`default_interest_krw`, `exact`/`interest_krw` (exact rational strings, floored to 1 KRW per row), `annualized_all_in_bps` (exact rational string), and `cap_check` (`PASS`/`FAIL`) against `interest_rate.all_in_cost_cap_bps_annual` read from the note at runtime — the cap value is never copied into code, and the `cap` section cites it with `fees.policy` and `fee_schedule_version`. Non-evaluable rows (tier or principal not resolvable, or `interest_rate`/`fees`/`term` not ADOPTED) return only `status` (`NOT_APPLICABLE` or `NOT_BOUND`), `reason`, `advance_id` and `phase` with no numeric fields. The `totals` row sums the exact rationals first and floors once; `totals.cap_check` is `FAIL` when any evaluated row fails, `PASS` when all pass, and `NOT_APPLICABLE` when none are evaluated. A missing or unusable note returns `NOT_BOUND` / `terms not bound` with no `rows` or numbers (also when a bundled input is absent or unusable). Permission `projection:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. Receipts, reservations, `state_digest`, and `operation_count` stay unchanged. This rollup does not compute exposure buckets, concentration caps, reserve or refund-shock stress; read those from `GET /api/risk` (recorded `sim_day`, optional refund-frontier query). This is not an offer, not underwriting, and not vendor FSM arithmetic.
- `GET /api/terms/portfolio/forecast?instance_id=&expected_settlement_cash_day=`: read-only projected settlement and repayment cash ladder on the recorded overlay `sim_day` (`capital/forecast.py`; label `SIMULATED cash forecast — read-only ladder, not a payment schedule, not funds movement`, `mode` `SIMULATED_CASH_FORECAST`). `instance_id` is required; `expected_settlement_cash_day` is optional, and unlike sibling routes this endpoint rejects any other query key with `400 INVALID_ARGUMENTS`. Per drawn advance (overlay `draw_day`, tier from the accepted draw receipt gate) the ladder lists three legs: `SETTLEMENT_CASH_IN` on the expected settlement day (amount = outstanding principal under the `SETTLEMENT_ARRIVES_IN_FULL_ON_EXPECTED_DAY` assumption; `day`/`bucket` are `null` with status `EXPECTED_DAY_NOT_PROVIDED` when the parameter is absent), `CONTRACT_INTEREST` at `maturity_day` (exact rational `outstanding * term_days * all_in_bps_annual / (10000 * ACT_365_FIXED)` — `NO_DEFAULT_CONTRACTUAL_SCHEDULE`), and `PRINCIPAL` at `maturity_day` (`NO_PREPAYMENT_BEYOND_RECORDED_ENTRIES`). With a settlement day given, `term_days` follows the note's settlement-linked clamp and `term_source` is `settlement_linked`; otherwise the standard term (`standard`). Legs are bucketed `0-7`, `8-30`, `31-60`, `61-90`, `91+` sim days ahead of `sim_day` (a day at or before `sim_day` counts as 0). Each bucket sums its legs' exact rationals per component (`settlement_exact`, `repayment_exact`, `expected_exact`) and floors `expected_cash_krw` once — legs are never floored individually, so the sum of bucket KRW can differ from the floor of the grand total by less than the number of non-empty buckets. The settlement leg is the funding event for the principal leg — the same KRW dated at settlement arrival — so `expected_exact` counts both events; `reconciliation.matched` is true when the repayment legs (`repayment_exact`) equal `outstanding_principal_krw` + `contract_interest_exact` exactly and the settlement legs equal outstanding principal when a day is given (`posted_accrued_interest_krw` is the overlay-posted memo, reported informationally). Advances with zero outstanding or no tier match return `status` `NOT_APPLICABLE` with a reason and no numeric fields; DEFAULTED advances are included on the contractual schedule under the `NO_DEFAULT` assumption. A missing or unusable note returns `NOT_BOUND` / `terms not bound` with no `advances`, `buckets` or `reconciliation` sections. Permission `projection:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. The endpoint writes nothing: receipts, `state_digest`, overlay entries and the workspace bytes stay unchanged. Probability weighting, discounting/NPV, FX and funds movement are out of scope. The seeded demo book forecast is byte-pinned in `tests/vectors/forecast_vectors.json`.
- `GET /api/policy` and `GET /api/policy/simulation`: read-only simulated application of the allocation order in `docs/decisions/CAPITAL_SETTLEMENT_POLICY.md`. The label is `simulated policy application — not executed distribution, not bank movement`. `mode` is `SIMULATED_POLICY_APPLICATION`. There is no query string and no POST. The handler runs the pinned `SettlementMachine` on disposable books only. Receipts, reservations, `state_digest`, and `operation_count` stay unchanged. When `allocation_order` is `ADOPTED` and expressible, the response compares that derived order with the two fixture orders. When it is `UNDETERMINED`, `DEFERRED`, or `NOT_ADOPTED`, `outcome` is `POLICY_UNDECIDED`, `decided` is null, and only the fixture rows remain. A missing note is `NOT_BOUND` / `policy not bound`. Items with `fsm_expressible: false` (refund bearer, resale unwind, revenue participation, claim purchase, residual and late cash) are `UNSUPPORTED_BY_PINNED_FSM` with `computed: false` and no amounts. The settlement decision note asks for `SHADOW_NOT_APPLIED` shadow math on those items; this node does not compute them, because the pinned FSM cannot express them. Per `docs/decisions/CAPITAL_SHADOW_POLICY.md` (`shadow_math_stance.section_7_instruction`: `REASSIGNED_NOT_REVOKED`), that shadow arithmetic is reassigned to a separate Capital module (`shadow_module_ownership`: `capital/shadow.py` behind `ShadowPolicyPort`, served by `GET /api/policy/shadow`, described at the end of this bullet), which computes it under mode `SHADOW_NOT_APPLIED`, never applied to the pinned FSM. `policy_adopted` stays false. The two fixture orders and the 500 bps fixture policy stay comparison fixtures and are never an operating policy. Permission `projection:read`. The zipapp loads its bundled provisional notes and reports `BUNDLED_IN_ARTIFACT` provenance. `--policy-note PATH` points the port at another file. `GET /api/policy/shadow` on the same dispatch is the separate read-only shadow computation for the five unsupported items: it evaluates the refund-bearer classes RC1–RC4 (RC5 routes to resale) on a frozen snapshot of the pinned `partial-after` view, the resale unwind cases RU1–RU3 on the settlement note's synthetic worked-example literals, single-claim revenue participation posting and claim-slice size and price on the shadow note's vectors (ratio, cap, advance rate and tier rate are read from the settlement and financial-terms notes at runtime), and the ordered UC1–UC4 partition of `undistributed_cash` on pinned `split-statement` and `late-cash` views, a disposable late-cash-after-acceptance replay and one synthetic overpayment literal. The label is `shadow arithmetic — not applied to the pinned FSM, not an executed distribution, not a bank movement`; `mode` is `SHADOW_NOT_APPLIED` and every result carries `applied_to_fsm`, `funds_executed`, `policy_adopted` and the other six flags constant false. Each item carries its pinned `UNSUPPORTED_BY_PINNED_FSM` verdict beside its shadow verdict; `revenue_participation`, `claim_purchase` and `residual_and_late_cash` carry `vectors` plus `deferred` rows; the multi-claim base, 90-day window, upward late cash, term end, slice registry, holder priority, impairment, aggregate caps, 180-day timer, D+1 batch and provider return stay `SHADOW_DEFERRED` with the note's unblock seam, and a vector missing an input is `SHADOW_INPUT_UNKNOWN`. Those predecessor slice deferral rows remain on the fixed vectors for reproducibility; the separate provisional claim-slice registry below implements local registry, holder priority, impairment and shared caps. A missing or unusable note (settlement, terms or shadow) reports `SHADOW_NOT_BOUND` without numbers with the same 200 read. Permission `projection:read`; observer receives `403 ROLE_FORBIDDEN`.

- `GET /api/policy/shadow` also returns a closed `multipayee_allocation`
  catalog alongside the five `items`. Organizer and auditor have
  `projection:read`. Observer and agent receive 403. Only the packaged
  `fx-shortfall`, `fx-tie` and `fx-surplus` snapshots are available.
  There is no POST, uploaded book or query-driven calculation.
  `--policy-note` also selects the catalog’s settlement decision.
  Each fixture reports its own `adapter_outcome` and `shadow_status`.
  Check these independently of the predecessor envelope’s `outcome`.

  The [port](SEAMS.md#shadowpolicyport-multi-payee-allocation) accepts
  `CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1`, with `fixture_id`, `snapshot_id`,
  `shadow_cash_krw` and `payees`. Each row supplies only `payee_label`,
  `class_id` and `shadow_remaining_obligation_krw`. The normalized
  `snapshot` and allocation `rows` are sorted by label. Totals report
  allocated and unallocated synthetic KRW. Input errors and capacity
  failures reject the whole cut. Individual amount overflow is
  `SHADOW_INCONSISTENT`. Aggregate-only and structural overflow are
  `SHADOW_DEFERRED`. Missing or unusable required policy is
  `NOT_BOUND` / `SHADOW_NOT_BOUND`. Failures have null snapshot and totals
  and an empty row array. All results stay `SIMULATED`,
  `SYNTHETIC_FIXTURE_PROFILE`, `PROVISIONAL_PRODUCT_DECISION` and
  `SHADOW_NOT_APPLIED`, with all nine authority flags and `effects_applied` false.

  Digests use SHA-256 and compact sorted-key JSON with ASCII escaping.
  `input_digest` covers the normalized snapshot on success and the original
  bytes for any failure. `rule_digest` covers `algorithm_id`, `policy_version`,
  `shadow_rules_version`, `currency`, `unit` and a `policies` object mapping
  each decision ID to the raw note SHA-256. It is null on binding failure.
  `policy_refs` preserves source location and hashes even for readable
  malformed notes. `result_digest` covers the entire fixture result except
  itself, including that provenance.

  Offline, `capital.multipayee_shadow.compare_allocations(baseline, candidate)`
  requires two computed results with explicit policy references. The IDs,
  cash, currency, unit, payee labels, classes and original obligations must
  match. Policy differences are allowed. Row and total deltas are candidate
  minus baseline. Incompatible inputs give `NOT_COMPARABLE`, a reason and null
  deltas. FSM reconciliation always stays `NOT_COMPARABLE`. No distribution,
  late-cash carry, participation, slice ownership or refund/resale event follows.

- `DecisionNoteShadow.participation_replay(book)` runs the bounded, disposable `capital-participation-book-v1` replay through `capital/participation.py` offline. It reads the eight `CAPITAL_PARTICIPATION_WINDOW.md` entries and the settlement `revenue_participation` terms at runtime. It allocates eligible cash to the holder first, applies the advance set-off, then calculates participation on the remainder. The inclusive adjustment window runs through `anchor_day + 90`. Positive allocations can occur through term day `T`, subject to the cumulative-positive cap latch. After `T`, in-window increases are calculated without allocating additional participation, and in-window decreases can claw back existing statement entitlement. Outside-window events preserve settled amounts and report signed differences from the settled base, holder allocation and advance set-off. Each trace row reports the change from the prior observed cash decomposition, along with before/after participation arithmetic, carry, clawback and remaining cap. Statement revision digests cover the event history and finalized statement content, including the closing day and window status at the end of the explicit `as_of_day`. Replay reports `FINAL_SIMULATED` once all statements close and `OPEN` while any statement remains open. Missing or unusable decisions return number-free `SHADOW_NOT_BOUND`; invalid books reject atomically as `SHADOW_INCONSISTENT`. The same calculator runs offline as `python3 -m capital.participation --input BOOK.json` (exit 0 computed, 1 rejected or not bound, 2 argument misuse) with exclusive `--window-note`/`--settlement-note` overrides. It stores nothing, issues no commands, and every result stays `SIMULATED` / `SHADOW_NOT_APPLIED` / `UNSUPPORTED_BY_PINNED_FSM` with all execution flags false. Independent expectations pin at `tests/vectors/participation_window.json` via `python3 scripts/participation_vectors.py --check`.
- `GET /api/readiness`: source-byte integrity and behavior-level mapping of all 20 requirements, local capabilities, missing decisions, upstream prerequisites and release authorization. No upstream node is marked complete. Source equality does not qualify an SDK or service. The `financial-contracts` blocker that cites `docs/decisions/CAPITAL_FINANCIAL_TERMS.md` is built from the live note row of `GET /api/decisions` (`<status> per <note> (<version>)`), not from a fixed string. When the notes are not bound it reads `NOT_BOUND per docs/decisions/CAPITAL_FINANCIAL_TERMS.md`. The group status stays `DECISION_REQUIRED` and `policy_adopted` stays false.
- `GET /api/decisions`: read-only machine-readable index of the `capital-decision-v1` blocks in `docs/decisions/`. The label is `simulated decision index — local note summary, not an adoption`; `mode` is `READ_ONLY_DECISION_INDEX`. `rows` has one entry per note in `scripts/decision_ledger.py` order (notes cited by `docs/CAP_COVERAGE.md` first, then any other `docs/decisions/*.md`), each with `note`, `decision_id`, `status` (the block status, or `INVALID` / `PENDING` as the ledger reports them), `provisional` (the block's own flag, null when absent or not a boolean), `version` (the block's `version` or `*_version` string, null when it has none) and `entries`, the per-entry status map (`ADOPTED`, `UNDETERMINED`, `DEFERRED`, `NOT_ADOPTED`). No entry value, rate or amount is copied into the response. Parsing is the same code as `python3 scripts/decision_ledger.py`, which keeps its CLI output unchanged. `status` is `BOUND` with a valid financial-terms anchor and available index, or `NOT_BOUND` with `reason` `decision notes not bound`. Available rows survive a missing or invalid anchor; missing expected rows stay `PENDING` with `NONE`/null provenance, and readable invalid notes stay `INVALID` with their actual source/hash. Unavailable index inputs produce empty `rows`; the body has no numeric fields. Permission `reference:read` (organizer, auditor and observer). The `agent` role receives `403 ROLE_FORBIDDEN`. There is no query string and no POST. The read does not change `state_digest` or `operation_count`. It reports what the notes say and adopts nothing.
- `GET /api/export`: accepted journal, source pin, fixture digest, state digest and replay match. `durable` follows the same memory / `LOCAL_FILE_WORKSPACE` label as state. No import or resume endpoint. Not authenticated financial export, bank reconciliation, accounting evidence, or stage5 durable recovery. Permission `export:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. This v1 document is unchanged by the v2 manifest.
- `GET /api/export/manifest`: read-only manifest. With an empty overlay journal it is format `KIX_CAPITAL_EXPORT_MANIFEST_V2`, byte-identical to before the overlay (`tests/golden/demo.json`). With a non-empty overlay it is `KIX_CAPITAL_EXPORT_MANIFEST_V3`: the seven sections plus `overlay` (part tag `overlaypart`; body `label` SIMULATED, `overlay_schema`, `sim_day`, `clock_source`, `terms_binding`, `entry_count`, `journal`, `state`, `overlay_state_digest`), and `reconciliation` gains the check `overlay_fold_digest_equals_persisted` and `scope.overlay_state_digest` (a mismatch makes the manifest `INCOMPLETE` with `RECONCILIATION_NOT_CLEAN`). `capital.verify` accepts both formats and rejects V3 without `overlay` and V2 with `overlay` as `SECTION_SET` (CAPITAL_OVERLAY_DIGEST_EXPORT.md 3.2); `tests/golden/overlay_demo.json` pins the V3 `content_digest`. Signing is unchanged (the one `content_digest`; stage7 stays out of scope). Sections are `journal`, `receipts`, `projection`, `reconciliation`, `statement`, `fixtures`, and `source_pin`. The `source_pin` body carries the pinned `commit`, `repository`, `files`, `integrity` and the same one-entry `assets` array as `GET /api/state`. Each section object is `{sha256, body}` and `sha256` is SHA-256 of that body's canonical JSON (`sort_keys`, compact separators). `content_digest` is SHA-256 of canonical JSON of `content_material()` in `capital/export.py`, computed in three steps: (a) remove the top-level `content_digest` and `signature` fields; (b) strip `instance_id`, `created_at`, `saved_at`, `timestamp`, and `timestamps` at every depth; (c) recompute each section's `sha256` over its stripped `body` and substitute it for the stored value. The stored section `sha256` still covers the body as saved, so it can differ from the recomputed value. The verifier checks the stored value first (`SECTION_HASH_MISMATCH`), then the digest. `cursor`, `watermark`, and `source_cut` are JSON null and listed in `not_bound` with status `NOT_BOUND`. The same is true of an external key and authentication. `retention_policy` is an object of five named slots — `legal_dispute_hold`, `business_reconciliation`, `retry_support`, `memory_residency`, and `tax_accounting_records` — each `{owner, status}` with `status` `UNDETERMINED` or `DECISION_REQUIRED` per upstream R1 (kix-protocol PR #139) and `CAPITAL-RETENTION-PRIVACY-V1` in `docs/decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md`. No slot carries a duration, bound, or timer; those values stay `NOT_BOUND` in the `not_bound` `retention_policy` row, and nothing deletes anything. `status` is `INCOMPLETE` when reconciliation is not `MATCHED` or the workspace is not `ACTIVE`. It is never reported `COMPLETE` in those cases. `COMPLETE` means only that the local sections were hashed on a matched, readable book. `stage7_authenticated_export` stays false. There is no import or resume route. Permission `export:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`.
- `SignaturePort` (`capital/export.py`) is the adoption seam for a later stage7 authenticator. The default `UnsignedSigner` sets the signature to `NOT_BOUND`. `--dev-hmac` with `--workspace` opts into `DevHmacSigner`: one key file `WORKSPACE/export-dev.key`, created mode `0600`, labeled `DEV_ONLY`. The file starts with the ASCII label `DEV_ONLY` and is never returned in a response or log. A shared HMAC key is integrity only, not authentication. It is not an external key and not a credential. `python3 -m capital.verify FILE --key-file K` recomputes every section hash, the content digest, and the signature. The first mismatch is the reason (`SECTION_HASH_MISMATCH:<section>`, `CONTENT_DIGEST_MISMATCH`, or `SIGNATURE_MISMATCH`). An unsigned file verifies as signature `NOT_BOUND` without a key file.
- `GET /api/reconciliation`: read-only local exception report. The report body is the same for every role that may read it; the role only decides access, which is gated by permission `reconciliation:read`. Six checks (`receipts_vs_journal_keys`, `rejected_receipts_absent_from_journal`, `replay_digest_equals_state_digest`, `case_fixture_map_vs_journal_offers`, `projection_totals_vs_case_views`, `fixtures_digest`) are `MATCHED` or `RECON_MISMATCH`. Journal keys and ACCEPTED receipts match, except the pinned F04 `reconcile` command, which stores an ACCEPTED receipt and does not append a journal row. A clean book is all `MATCHED`. `not_bound` lists bank/PG/provider observations, source cut, and completeness. An absent receipt, including `?operation_id=` when that id was never stored, is `UNKNOWN_UNRESOLVED` with `retry_authorized=false` and is not resolved or retried. Writes no receipt. `?mode=coa-candidate` (or `simulation`) is the only query beside `operation_id`: `coa-candidate` appends six checks, `coa_candidate_totals_vs_v1` (the renamed 1100/9100/9110 totals equal V1 after independently verified recovery/write-off principal adjustments) and `interest_ledger_vs_projection` (the folded overlay interest equals gross debits to `1110` plus `9700`, with suspended cash income excluded from the income tie), `payment_ledger_vs_projection`, `recovery_ledger_vs_projection`, `writeoff_ledger_vs_projection`, and `allowance_vs_risk_reserve`, plus a `coa_candidate` label block. The three new checks compare the union of overlay and posting advance IDs, rejecting both missing and unexpected postings; they tie interest paid by kind, held cash, principal recovery, late recovery and write-off/release totals to the overlay fold. The default report and the manifest keep the six base checks. Reconciliation compares the saved overlay journal and its full typed cache with the local fold even for an empty journal. A valid empty overlay adds no fields. A non-empty overlay or a mismatch adds `overlay_fold_digest_equals_persisted` and `scope.overlay_state_digest`. A cache mismatch returns `RECON_MISMATCH`. `bank_reconciliation` stays `NOT_BOUND`. `durable` on this response stays `false` because the report is not the workspace file. Scope carries the examined `state_digest` cut, fixtures digest, and operation capacity bound. This is not the POST `reconcile` command, which stores a receipt and is refused to auditor and observer. Permission `reconciliation:read`.
- `GET /api/statement`: read-only five-category statement. `approved`, drawn/repaid/outstanding, and reserved come from F04 case views (`SIMULATED`). Settlement confirmed/distributed and refund come from the immutable fixture views (`READ_ONLY_FIXTURE`) and are not added to the case figures. `primary_sales`, `resale_sales`, and `actual_paid` are `NOT_BOUND`. `sales_combined` is false and `primary_and_resale` is `NOT_SUMMED`. Scope carries the installed `state_digest` cut, fixtures digest, and operation capacity bound. No import. Permission `statement:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`.
- `GET /api/metrics`: process-local counters, fixed millisecond latency buckets, uptime, and workspace status. The workspace path is omitted. `mode` is `LOCAL_OBSERVABILITY` and `label` is `SIMULATED`. `external_exporters`, `tracing`, `alerting`, and `network_sinks` are `NOT_BOUND`. `funds_executed` is false. Permission `metrics:read` (organizer and auditor). Observer receives `403 ROLE_FORBIDDEN`. The read does not change `state_digest` or `operation_count`, is not an export section, and does not count itself. Counters reset when the process exits. They are not audit evidence, financial evidence, or an SLO. Unknown operation and route labels collapse to `other`.
  - `counters.overlay_commands[operation][outcome]` counts one outcome per call to the overlay service. The rows are `advance_day`, `post_repayment`, `post_recovery`, `post_writeoff`, `record_acceleration`, `register_slice`, `open_slice`, `impair_slice`, `post_slice_recourse`, `resolve_slice`, `void_slice`, `record_external_fact`, `extend_maturity`, and `other`. Missing, non-string, and unknown operations use `other`. Requests that fail HTTP parsing or authorization before dispatch count only in HTTP observability.
  - A new receipt after a successful save counts as `NEW_SUCCESS`. Returning a stored receipt counts as `REPLAY`. `IDEMPOTENCY_CONFLICT` and `FACT_IDEMPOTENCY_CONFLICT` count as `CONFLICT`. A generated overlay entry ID that is already in use returns `409 IDEMPOTENCY_CONFLICT`. `SIMULATION_CAPACITY` counts as `CAPACITY`. A save that raises `WorkspaceError` counts as `PERSISTENCE_FAILURE`, even if temporary-file cleanup also fails. Other exceptions count as `REFUSAL`, including a request to an already degraded workspace or a business limit such as `REPAYMENT_UNAPPLIED_CAP`.
  - A tick carrying a write-off counts under `advance_day`. A principal-bearing repayment counts under `post_repayment`. Its derived F04 receipt contributes zero to `counters.commands`, which counts receipts returned by direct F04 commands, including repeats. The `other.REJECTED` counter also includes `400 UNSUPPORTED_OPERATION` responses without a receipt. The overlay counters use fixed labels and include no amounts, case IDs, tokens, approval labels, or request bodies. They stay outside workspace data, fingerprints, and digests.
  - For example, post a valid new tick and retry it identically. That row shows one `NEW_SUCCESS` and one `REPLAY`. Restart with the same file workspace and all rows begin at zero. Reissue the tick with the new instance ID and current local token to increment only `REPLAY`.
- `GET /api/health`: minimal `status` (`ok` when the workspace is `ACTIVE`, otherwise `degraded`), `uptime_seconds`, `workspace_status`, and `mode` `LOCAL_OBSERVABILITY`. Permission `health:read` (organizer, auditor, and observer). The `agent` role is not granted `health:read` or `metrics:read`. The read does not change the book.
- `--event-log FILE`: opt-in append-only JSONL. Each line has exactly `time`, `route`, `status`, `code`, and `operation_id`. No body, argument, or token. `time` is UTC ISO-8601. The file stops accepting a line that would pass 1048576 bytes and increments `event_log.dropped`. An unwritable path does not fail the command; `event_log.errors` increments. This is not an exporter, a trace, or a network sink. `python3 -m capital.events FILE --summary` reads that one file offline with no server: it validates each line's exact five-field shape, prints per-route, per-status, and per-code counts, `without_code`, and the first/last UTC timestamps as one JSON line, and exits non-zero naming the 1-based line number of the first malformed line (an empty file summarizes as zero events). It reads bytes only and writes nothing. `dropped` and `errors` are process counters the file does not carry; the report prints them as null under `NOT_OBSERVABLE_OFFLINE` and points at `GET /api/metrics` `counters.event_log`. The event-log format, cap, and server behavior are unchanged, and the summary is not an exporter, a trace, or audit or financial evidence.

| op | args |
|---|---|
| offer | fixture_id (`sim-committed`, `sim-pending`, `sim-refund`, plus the ten `CAPITAL-DEMO-BOOK-V1` claims `demo-alpha-arena`, `demo-alpha-hall`, `demo-beta-festival`, `demo-beta-club`, `demo-gamma-tour`, `demo-gamma-annex`, `demo-delta-small`, `demo-delta-mid`, `demo-epsilon-refund`, `demo-epsilon-clean`), amount (integer 1..10^12) |
| approve / reject / cancel / bind_settlement / draw / close / default / reconcile | empty object |
| repay | amount, sequence (next positive integer) |

An organizer submits `default` with `args: {}`. Optional `approvals` contains at most 16 entries before deduplication. Each has exactly one field, `approver_label`, a synthetic string matching `[A-Za-z0-9][A-Za-z0-9._:-]{0,63}` in full. The server removes duplicates and sorts by label. Omission and `[]` are equivalent. Changing the canonical set under the same operation ID yields `409 IDEMPOTENCY_CONFLICT`. Outstanding principal strictly above the policy threshold requires two distinct labels (`409 TWO_PERSON_REQUIRED`). The browser case action supplies none.

On POST and original-result lookup, an accepted `default` has phase `DEFAULTED`. If the server records a default day or receives nonempty approvals, the receipt also includes both canonical `approvals` (possibly `[]`) and `recovery_authority` with `principal_krw` equal to outstanding exposure, `two_person_threshold_krw` and `policy_digest`. A pre-overlay default without approvals has neither field. Rejected receipts and other operations omit both. Check the overlay recovery view for the day and quotes. Approval evidence alone cannot establish a day anchor.

The API delegates to the pinned FSM. `reject`, `cancel` and `default` use fixed synthetic reason labels regardless of `operator_reason`. Offer beneficiary role comes from the fixture map (`fixture-organizer` for fixture-v1 and the `demo-org-*` synthetic role for each demo-book claim). The API takes a fixture ID and amount for an offer. `sim-refund` has a 10,000 KRW synthetic refund face with bearer `REQUESTER` and is declined with `REFUND_OBLIGATION_OPEN`. The ten demo claims are `SYNTHETIC_FIXTURE_PROFILE` views replayed through the pinned `SettlementMachine` (T1 `COMMITTED`, T2 `CAPTURED`, and `demo-epsilon-refund` with a 60,000,000 KRW open refund face). The underwriting desk evaluates U4 single, beneficiary and portfolio caps on those simulated proposals using the terms note.

Every bound draw reads the immutable settlement view and does not call settlement mutations. F04 also explicitly permits an unbound draw; it reports UNBOUND and does not claim a COMMITTED observation. UI's guided flow binds first. A process-wide lock serializes commands, snapshot and export in this single-process demo. First transport receipt is returned after later transitions too; GET state is current. Domain errors are stored as REJECTED. Schema/boundary errors reject before applying. Reconcile is read/replay and does not clear UNKNOWN.

Command, recovery and session acknowledgment share the same Web Lock; pending deletion compares the current operation and instance identity so late callbacks cannot erase a newer request. Accepted receipts also validate the inner F04 case, prohibited-effect flags and replay match.

Browser writes persist the pending request **before** one POST and use a Web Lock to avoid same-origin overlapping tabs. An identity-bound receipt resolves UNKNOWN. Invalid responses and network loss keep the command pending across reloads. Unavailable or corrupt storage and unavailable Web Locks each disable new writes. F04 receipt lookup requires `receipt:read`; overlay lookup requires `projection:read`. A server restart creates a new instance. F04 lookup with the previous instance returns `SESSION_CHANGED` and keeps UNKNOWN. For legacy F04, clock, recovery and write-off commands, explicit new-session acknowledgment releases the browser write block and leaves the old outcome UNKNOWN. When the restarted process loaded `LOCAL_FILE_WORKSPACE`, the acknowledgment identifies the restored workspace. For `post_repayment`, the write block stays in place until explicit lookup finds a matching receipt, including after restart. The browser never polls or resends pending commands.

The idempotency fingerprint covers `operation_id`, `op`, `advance_id`, and `args`, plus canonical `approvals` for a default with a nonempty set. It excludes `instance_id`, `role`, `role_provenance`, `asset`, `operator_reason` and observability counters. Replay compares `operator_reason` separately against the stored receipt. `asset` can carry only the one accepted value, so leaving it out of the fingerprint cannot hide a conflict, and replaying a stored operation with or without it returns the stored receipt. Repeating that command on the new instance returns the stored receipt with `transport_duplicate=true`, the original inner `instance_id`, and the original role label. A different payload for the same `operation_id` is `IDEMPOTENCY_CONFLICT`. Authorization still requires the current `instance_id`.

## Local unsigned zipapp

Version 0.2.0 adds exactly nonrecursive, sorted `docs/decisions/*.md`, `docs/CAP_COVERAGE.md` and `scripts/decision_ledger.py` at their archive-root paths. Original bytes enter the manifest per-file SHA256 map. Tests, keysets, workspace files and other docs/scripts are excluded (the manifest-pinned vendor `test_mock_credit.py` remains). All inputs use `importlib.resources.files('capital').parent` Traversables and the same ledger parser as checkout.

`notes_source` / `note_sha256` accompany terms status/detail/allocation, state terms, policy status/simulation, underwriting, and decision body/rows. Sources are `CHECKOUT`, `BUNDLED_IN_ARTIFACT`, `OVERRIDE_FILE`, `NONE`. Hashes cover actual loaded note bytes: terms/underwriting/state terms and the decision body anchor use `CAPITAL_FINANCIAL_TERMS.md`; policy uses `CAPITAL_SETTLEMENT_POLICY.md`; each decision row uses its named note. Existing policy/block digests are separate. Readable malformed inputs retain their source/hash; missing/unreadable inputs use `NONE`/null. Explicit `--terms-note` and `--policy-note` filesystem overrides are exclusive, including failure: they never fall back to bundled inputs. Consumer usability checks and provisional labels remain.

A `.pyz` serves build-time note bytes and does not follow later checkout edits. Rebuild to use changed notes and compare their hashes with `RELEASE-MANIFEST.json`. The stdlib loopback smoke draws a synthetic advance, advances `sim_day`, checks note-derived nonzero accrual and rational remainder, restarts its temporary workspace, then checks the same overlay digest, receipt and policy provenance before finishing the repayment lifecycle.

`scripts/build_release.py` writes `dist/capital-<version>.pyz` for a checkout-free local run. `<version>` is only `capital/__init__.py`. The archive mode is `LOCAL_SIMULATION_ARTIFACT` with `signed: false` and `published: false`. It is not a PyPI publish, not an external signature, and not a deployment. The export `SignaturePort` seam does not sign this zipapp. Publishing and deployment are not done here. Release notes live in `docs/RELEASES.md`.

## Opt-in local file workspace

Default storage is in-memory (`workspace.kind=MEMORY`, `durable=false`). `python3 -m capital.server --workspace DIR` selects one development file. It is not a database, not inbox/outbox, and not cross-host fencing. `k-stage5-durable-tx` stays NOT_BOUND. The word manifest here is the workspace envelope below, not the byte-locked `capital/vendor/manifest.json`.

`DIR/workspace.json` is canonical JSON (`sort_keys`). `DIR/workspace.json.lock` is an exclusive non-blocking `fcntl.flock` held until process shutdown. The write is a temp file in the same directory, `fsync`, `os.replace`, then a directory `fsync`. `payload_sha256` is SHA-256 of the canonical payload bytes.

Envelope v2 (overlay): every save writes `envelope_version: 2` (`format` stays the document-type tag `KIX_CAPITAL_LOCAL_WORKSPACE_V1`) and an `overlay` section `{overlay_schema: 1, journal, overlay_state: {digest, state}, section_sha256}`. `payload` and `payload_sha256` are unchanged, so F04 `state_digest` and `tests/golden/demo.json` do not move; an empty overlay is the same section with an empty journal. A record with no `envelope_version` key is a legacy v1 file: it loads with an empty overlay and is promoted by the next save (payload untouched). A present `envelope_version` that is not the integer 2 (`1`, `true`, `"2"`, `null`), a v2 record without `overlay`, a `section_sha256` mismatch, a journal whose fold disagrees with `overlay_state` (or whose `after_journal_index` points past the F04 journal), or an edited entry is `WORKSPACE_UNREADABLE`: reads stay up, `POST /api/overlay/commands` and `POST /api/commands` are 503, and the file is never replaced by an empty overlay. `overlay_state.digest` is `sha256(canonical_bytes({domain: KIX_CAPITAL_OVERLAY_STATE_DIGEST_V1, overlay_schema: 1, state}))`, separate from the F04 `state_digest`. This is a local development envelope, not stage5 durable transactions (CAP-11 stays `NOT_BOUND`).

```json
{"format":"KIX_CAPITAL_LOCAL_WORKSPACE_V1","payload":{"case_fixtures":{},"journal":[],"receipts":{},"state_digest":""},"payload_sha256":"","saved_at":"","saved_by_instance":""}
```

`payload.receipts` maps operation id to `{fingerprint, receipt}`. `payload.journal` is `CreditMachine.export_journal()`. `payload.case_fixtures` maps advance id to the synthetic fixture id. `payload.state_digest` must equal the digest of the machine restored from that journal. A new `instance_id` is always generated after restore. Stored receipts keep the instance that wrote them.

Two simultaneous loopback services in one interpreter can reuse case, operation
and proposal IDs. Each service keeps its own `SIMULATED` history and in-memory
proposal registry. This also applies to file-backed services using separate
directories. `READ_ONLY_FIXTURE` inputs can be shared.

With the default local authorizer, tokenless reads use the synthetic organizer
role, and `GET /api/state` supplies that service's organizer token. A command or
receipt lookup that presents another service's token returns `403 LOCAL_TOKEN_REQUIRED`.
With a valid local token and a foreign or stale `instance_id`, it returns
`409 SESSION_CHANGED`. These refusals leave cases, receipts and the journal
unchanged. After restarting a file-backed service, fetch the new session from
`GET /api/state` and look up the operation with
`GET /api/operations/{id}?instance_id={current}`. A known operation returns its
original receipt, including the old writer's `instance_id`. Another running
service keeps its own session and receipts.

Each file workspace can use a distinct mode-0600 `DEV_ONLY` keyset. Even when
the key IDs collide, each manifest verifies with its matching key material.
The scope is shared-HMAC integrity for local test data. Authentication remains
`NOT_BOUND` and `stage7_authenticated_export` stays `false`.

| code | when | server behavior |
|---|---|---|
| `WORKSPACE_UNREADABLE` | truncated, tampered, bad checksum, duplicate JSON key, journal/receipt/fixture/digest mismatch | reads stay up, including an explicit workspace status; POST `/api/commands` is 503; the file is not replaced with an empty book |
| `WORKSPACE_LOCKED` | another process holds the lock | this process does not read through the lock and does not accept writes |
| `WORKSPACE_WRITE_FAILED` | the temp file or replace failed after a command was applied in this process | that receipt stays queryable here; further commands are 503; a later process loads the last complete file and does not see the unpersisted command |

`workspace.status=ACTIVE` is the only writable file state. Degraded mode is fail-closed. It is not a silent empty start.

`tests/storage_conformance.py` exports `run_storage_vectors(factory)`. The factory returns a fresh `StoragePort`. The same vectors are the gate a future storage adapter must pass. That pass is not SEMANTIC_CONFORMANCE. CAP-11 stays `NOT_BOUND`. `LOCAL_FILE_WORKSPACE` stays a development-file label, not stage5 durable transaction recovery.

`scripts/fold_fuzz.py --check` verifies sequence-order determinism beside the crash matrix. The `SIMULATED` corpus `tests/vectors/fold_fuzz.json` pins LCG32 version `LCG32-LIFECYCLE-1`, seeds 74810048–74810063, at most 64 commands and six advances per seed. It randomly interleaves legal lifecycle heads covering all ten F04 operations, bound/unbound draws, partial/full repayment, close/default/reject/cancel and logical-day ticks. Every prefix is replayed through two fresh file workspaces with independent services/producers, compared as raw envelope bytes, and checked against state/overlay/receipt/envelope hash pins. Copied F04 journals and overlay entries are refolded independently. Each completed sequence is reopened with a new session: F04 receipt/fingerprint mappings retain the original writer identity; overlay receipt cores are reconstructed from entries and checked through read-only lookup. Reconcile persists a receipt without appending an F04 journal entry. Accepted defaults also pin main's automatic recovery anchors and recovery-authority receipt fields; decision-record capacity includes those anchors. Actual file sizes and service-defined sizes are checked against adopted bounds, as are receipt/entry/day/step/decision/proposal counts. Byte equality is conditional on fixed synthetic writer identities and a clock replacement scoped to `capital.store`, on the same interpreter and tree; saved files are never normalized afterward. Check mode writes temporary workspaces only and exits 1 on drift without rewriting its input. Explicit `--write` authors only this corpus (`--file PATH` selects an isolated target). This adds no route, command semantics, rejection code, financial policy or storage format and claims no durability or performance property; CAP-11 remains `NOT_BOUND`.

`python3 -m capital.verify --workspace DIR` audits `DIR/workspace.json` with no server. It reads the bytes directly: it never opens `workspace.json.lock`, never takes the flock, and writes nothing, so it also runs while a live server holds the lock. The report is one JSON line (`mode` `OFFLINE_WORKSPACE_AUDIT`, `label` `SIMULATED`, `diagnostic` `LOCAL_ONLY`) with per-check `MATCHED`/`MISMATCH`/`NOT_CHECKED` marks: `workspace_file`, `strict_json` (truncation, BOM/NUL, `NaN`, and duplicate keys), `envelope_shape`, `payload_sha256`, `payload_shape`, `journal_replay` into a scratch machine, `state_digest`, `service_restore` through the same `verify_document`/`_validated_restore` path the server uses, `receipt_journal_fingerprints` (recomputed for every journal entry; REJECTED and reconcile receipts keep shape and uniqueness checks because their args are not persisted), and `recon` — the same `build_reconciliation` checks as `GET /api/reconciliation` (six, plus `overlay_fold_digest_equals_persisted` and `scope.overlay_state_digest` when the overlay is non-empty), embedded verbatim. The first failing check supplies the reason: `WORKSPACE_UNREADABLE`, or `RECON_MISMATCH` when the envelope is intact but the reconciliation checks disagree. The exit code is 0 on `ok`, 1 on the first mismatch, and 2 on CLI misuse. The auditor never repairs or replaces the file, and there is no import or resume route. A pinned tamper corpus lives in `tests/vectors/workspace/`; `python3 scripts/workspace_vectors.py --write` regenerates it and `--check` exits 1 on drift, a missing file, or an unexpected file. This is a local diagnostic, not stage5 durable transaction evidence; CAP-11 stays `NOT_BOUND`.

## Local contract `capital-local-facade/1`

`capital/contract/facade-v1.json` describes this loopback facade: every route, the command request, response shapes, and error codes. The namespace is `capital-local-facade/1`. A stdlib checker validates a scripted journey and rejects an unknown field. Those names are not the promoted 40-command catalogue (`kix:fixture:lifecycle:0.3`).

`capital/ports.py` gathers `StoragePort`, `ProjectionPort` (V1 `SimulationProjection`; the additive `CAPITAL-COA-V1` candidate `CoaCandidateProjection` is the `coa_projection` service keyword, selected only by `GET /api/projection?mode=coa-candidate`), `AuthorizerPort`, `SignaturePort`, `ProducerPort`, `TermsPolicyPort` (defined in `capital/terms.py` and re-exported), `SettlementPolicyPort` (defined in `capital/policy.py` and re-exported), `UnderwritingPort` (defined in `capital/underwriting.py` and re-exported; the local implementation is `DecisionNoteUnderwriting`), `SetoffQuotePort` (defined in `capital/setoff.py` and re-exported; the local implementation is `DecisionNoteSetoff`), and `ShadowPolicyPort` (defined in `capital/shadow.py` and re-exported; the local implementation is `DecisionNoteShadow`). `CapitalService` takes `storage`, `authorizer`, `signer`, and keyword-only `projection`, `coa_projection`, `producer`, `terms`, `policy`, `underwriting`, `setoff`, `observability`, `decisions`, `shadow`, `overlay_bounds`, `repayment_bounds`, `recovery_policy`, `slice_policy`, and `extension_policy`.

The `recovery_policy` and `slice_policy` keywords accept resolved decision values
for disposable restores and otherwise load their decisions through the injected
terms port. By default, `extension_policy` binds the seven adopted decisions in
`CAPITAL_MATURITY_EXTENSION.md` to the financial clauses loaded by
`DecisionNoteTermsPolicy`. Passing `extension_policy=None` disables new
`extend_maturity` commands with `NOT_BOUND`. Existing extension records still
fold on restore and remain available for lookup by operation ID.

`coa_projection` defaults to `CoaCandidateProjection()` and is consulted only for `mode=coa-candidate`. The default terms port is `DecisionNoteTermsPolicy`. The default settlement port is `DecisionNoteSettlementPolicy`. The default underwriting port is `DecisionNoteUnderwriting`, built over the terms port. The default setoff port is `DecisionNoteSetoff`, built over the terms and settlement ports. `observability` defaults to `Observability` and `decisions` to `DecisionIndex`. The default shadow port is `DecisionNoteShadow`; every result is `SHADOW_NOT_APPLIED` and moves no funds. `overlay_bounds` defaults to `overlay.load_bounds()`, which reads `overlay_capacity_bounds` from `CAPITAL_OVERLAY_STATE.md` and `clock_command_authority` from `CAPITAL_OVERLAY_DIGEST_EXPORT.md` under `docs/decisions/`; it returns `None` (`NOT_BOUND`) when either is absent or invalid, and then the overlay ledger refuses to run. `repayment_bounds` defaults to `overlay.load_repayment_bounds()`, which reads `capacity_and_envelope_effect` and `unapplied_cash_handling` from `CAPITAL_REPAYMENT_POSTING.md`; `None` makes `post_repayment` refuse as `NOT_BOUND`. Those bounds are provisional local inputs, not an upstream adoption. `--terms-note PATH` and `--policy-note PATH` point those ports at other files. The default producer is `PinnedFsmProducer`, which forwards commands to the pinned credit FSM and reads the immutable settlement fixtures. `docs/SEAMS.md` lists each port, the local class, the upstream contract expected to replace it, the readiness row, and the status. No row is `ADOPTED`.

The [ProjectionPort factory contract](SEAMS.md#projectionport-replacement-gate)
checks `project(journal, evidence)` directly with `python3 scripts/projection_vectors.py --check`.
The service supplies the HTTP response envelope, access checks, cut and optional
COA context separately. Passing the direct checks alone leaves those integration
requirements unverified. CAP-13 remains `NOT_BOUND`.

`tests/test_producer_port.py` exports `run_producer_vectors(factory)`. The factory returns a fresh `ProducerPort`. Positive and negative command vectors run through it, so a later adapter must pass the same function. That pass is not SEMANTIC_CONFORMANCE. CAP-16 stays `NOT_BOUND` for the exact Protocol/Commerce producer, SDK, and profile tuple. The local schema does not replace that tuple.

`run_value_isolation_vectors(factory)` in the same module checks caller ownership
of nested command results, views, journals, previews, arguments and restored
books against detached expected values. It exercises `PinnedFsmProducer`
in-process and `GateHttpProducer` through the loopback `LOCAL_FAKE_GATE`. The
`SIMULATED` checks support existing first-result and non-mutation claims.
CAP-16 remains `NOT_BOUND`.
[Port registry and claim mappings](SEAMS.md)

`python3 scripts/seed_demo.py --producer gate-fake` and `python3 -m capital.server --producer gate-fake` opt in to `GateHttpProducer`. The default remains `PinnedFsmProducer`. The fake gate is `scripts/fake_gate.py`, a stdlib server that binds a loopback address only and wraps the same pinned FSM. Its label is `LOCAL_FAKE_GATE`. It checks the pinned OpenAPI and SDK delivery bytes locally. The rehearsal is not SEMANTIC_CONFORMANCE. CAP-16 stays `NOT_BOUND`. Command bodies reject unknown fields. `operationId` must equal `operation_id`. `actor` is not authentication. If the gate applies a command and drops the response, the client reports `UNKNOWN`, does not POST again, and a later GET of that receipt returns the original receipt. The gate also accepts armed fault hooks `drop-before`, `drop-after`, `timeout`, `error-5xx`, and `malformed-json`, and answers `409 IDEMPOTENCY_CONFLICT` when a replayed `operationId` carries a different action or body (the first receipt is never replaced). The facade maps a lost or dropped command response to an `UNKNOWN` outcome with `retry_authorized` false and never resends; a gate 5xx becomes a `502 GATE_FAILED` and an unparseable gate body `502 INVALID_JSON`, neither a business rejection. `tests/vectors/gate_faults.json` (format `KIX_CAPITAL_GATE_FAULTS_V1`) pins accept, 5xx, malformed JSON, dropped-connection, delayed-then-lost, and conflicting same-`operationId` replay cases; `python3 scripts/gate_faults.py --check` replays the corpus on `127.0.0.1` through the real facade and exits nonzero on drift. It rewrites nothing and is not SEMANTIC_CONFORMANCE.

`make_preflighted_fake_producer` in `capital/gate_producer.py` rehearses the exact producer-tuple check before constructing that same fake. The offline stdlib checker `capital/compat_preflight.py` validates a synthetic `kix-compat-manifest/1` bundle (`tests/vectors/compat/bundle/`, `READ_ONLY_FIXTURE`) against a caller-pinned expected tuple (`tests/vectors/compat/expected.json`, format `capital-compat-expected/1`): producer identity, profile kind/revision/digest, both contract files (path, Git blob, sha256), generator and `node-24` toolchain metadata, SDK output, ordered vector hashes, and the manifest sidecar digest. Duplicate JSON keys, forbidden self-digest/finality fields, missing files, and paths escaping the fixture root are rejected. A `MISMATCH` raises `PreflightRejected` before any gate starts, so no command POST is ever attempted; a bundle whose bytes declare `SEMANTIC_CONFORMANCE` cannot open the rehearsal (`BOOTSTRAP_REHEARSAL_ONLY`) — the factory accepts `BOOTSTRAP` only. `python3 scripts/compat_preflight.py --check` verifies the pinned corpus and exits nonzero on drift. Even a `MATCHED` report keeps `semantic_consumption` `HOLD`, `semantic_conformance` `false`, and `adoption` `NOT_BOUND`: byte agreement is not semantic qualification, and CAP-16 stays `NOT_BOUND`. The manifest shape and its `kix-canonical-json/1` encoding cite the Protocol contract `docs/contracts/sdk/COMPATIBILITY_MANIFEST_V1.md` at research commit `9b462fd2cd6890cd0d8fbc2930f2cc54255e2915` (read-only; the executable vendor pin stays `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`); `docs/COMPAT_PREFLIGHT.md` has the fixture contract.

### SIMULATED producer read cuts

`PinnedFsmProducer` and `GateHttpProducer` implement the optional
`ReadCutProducer` refinement of `ProducerPort`. Call `read_cut(deadline=...)`
with an optional absolute monotonic deadline. The owned launcher supplies the
numeric loopback address, random incarnation and expected fixture digest at
startup. A URL alone cannot enable snapshots. The gate uses a single internal
`GET /v1/read-cut` with no redirect, proxy, DNS, compression or retry.
The [provisional decision](decisions/CAPITAL_FAKE_GATE_READ_CUT.md) supplies
the transport limits, including the two-second overall budget. The caller can
shorten this budget to include earlier coordination time.

The fake freezes the inputs under its command lock, then encodes the detached
`CAPITAL_LOCAL_FAKE_READ_CUT_V1` envelope. `state` is the complete canonical
F04 book with its accepted journal. The separate `journal` records each first
terminal operation, including a deterministic rejection or reconciliation.
Exact retries and pre-admission failures add no revision. Each record binds
the actor label, action, operation ID and body in `request_digest`. The
`result_digest` covers the result and error. `fixtures` maps each synthetic
settlement name to an input (row, profile, beneficiary and projection membership)
and its SHA256. The adapter verifies those hashes, the bundle, `cut_id` and
`payload_digest`, then replays the commands using only the supplied fixtures.
All hashes use sorted compact UTF-8 JSON with array order preserved.

A `ReadCutError` discards the entire response. Malformed or oversized inputs
give `INVALID_SNAPSHOT`, and exhausted budgets give `READ_UNAVAILABLE`.
Restart or fixture replacement fences the old anchor with `INCARNATION_MISMATCH`.
An unexplained revision or replay divergence gives `UNEXPLAINED_PRODUCER_CHANGE`.
Use a fresh producer for a clean baseline. Legacy accepted-only restores lack
the terminal history needed to initialize a cut. No read reconciles an
`UNKNOWN` command or retransmits it.

These are local simulation inputs. Capital generation, receipt and overlay
alignment remain pending. The facade portfolio stays `INCOMPLETE` with
`GATE_FAKE_UNSUPPORTED`. No authenticated upstream snapshot or production
binding is claimed. Run `python3 -m unittest discover -s tests -p test_read_cut.py -v`
for the shared factories, command races and `tests/vectors/gate_read_cut.json`.

## Upstream adapter replacement prerequisites (NOT_BOUND)

Before consuming promoted commands or finance queries, require exact producer repository/commit/tree, domain/schema, OpenAPI source+generated hashes, generated SDK/toolchain/output hashes, immutable manifest and SEMANTIC_CONFORMANCE profile kind/revision/digest and positive/negative vectors. BOOTSTRAP or a prior profile pass is insufficient. Map command bytes/receipt meanings explicitly; never reuse similar catalogue names.

A future read must carry source mode/profile, operation/order/claim/advance identity, asset/registry and policy revision, source cut, watermark, gap/staleness and completeness. Keep read identity and command outcome separate. Mixed cuts, partial exports, missing pages, stale views and cross-session callbacks remain incomplete. Protocol's stage5/6/7 and Finance design dependencies must actually be adopted and verified before real projection or authenticated export implementation.

Rights/repeated resale/gift/refund/admission remain Protocol/Commerce authority. Financial claim ownership is not ticket ownership. No credit operation grants admission, moves rights or provides a lien. Large-scale RS sharding and optional TL collateral/reward contracts are external future dependencies, not a performance/chain claim by this process.

## Local authorization boundary v1

This is a **local authorization boundary**, not authentication and not an entitlement policy.

For both command routes, the server checks the loopback boundary (including the token and content type), resolves the principal and route, then decides route permission before reading the body. An authorized request must supply all declared `Content-Length` bytes. Premature EOF returns `400 INVALID_JSON` even if the bytes received form complete JSON.

A denied request returns `403 ROLE_FORBIDDEN` with role, permission and reason even if framing or JSON parsing fails. Only when a more specific denial is possible does the server inspect the already-denied body, using the same 8192-byte limit and three-second socket timeout. It never validates domain arguments, looks up receipts or executes commands during this inspection. The first matching rule selects the code.

1. On the overlay route, `record_external_fact` gives agents `FACT_AGENT_FORBIDDEN` and auditors or observers `FACT_ROLE_FORBIDDEN`.
2. On either route, a slice operation gives agents `SLICE_AGENT_FORBIDDEN`.
3. On either route, `default`, `post_recovery`, `post_writeoff`, `record_acceleration` or a top-level `writeoff` key gives agents `RECOVERY_AGENT_FORBIDDEN`.

- Synthetic roles are `organizer`, `auditor`, `observer`, and `agent`, defined in `capital/auth.py` behind `AuthorizerPort`. `LocalRoleAuthorizer` is the default implementation. Opt-in `FakeIdpAuthorizer` (`--authorizer fake-idp`, `capital/idp_fake.py`, label `LOCAL_FAKE_IDP`) only changes session binding: `POST /api/session` then needs `Authorization: Bearer <token>` minted by `scripts/fake_idp.py` with a committed test-vector key (not a credential), and the bound role is the verified `role` claim (a different body role is `403 ROLE_MISMATCH`; a missing or rejected token is `401 IDP_TOKEN_REQUIRED` / `IDP_TOKEN_INVALID` with a closed `reason`). Later requests keep the loopback `X-Capital-Token`; the bootstrap organizer token is unchanged, so this adds no security. Tokens have no `jti` and can be replayed until `exp`. No subject, name or email is stored. A real identity provider would replace the port later. The `agent` role is a simulated QUERY/PROPOSE fixture (`SIMULATED_AGENT_GRANT`). It is not an upstream AgentGrant and not an ActionPermit.
- A role is self-selected with `POST /api/session` and bound to a role-scoped loopback token. Each service starts with one organizer token, returned by `GET /api/state` when no token is sent, so existing same-origin callers keep working. Choosing `auditor` or `observer` returns a different token. That token is the role: `X-Capital-Role` cannot switch it. A header that names another role is `403 ROLE_MISMATCH`. A header that names `auditor` or `observer` without a bound token is `403 SESSION_REQUIRED`. An unknown or duplicated role header is `403 ROLE_UNKNOWN`. There are no accounts, passwords, or personal data. Each service has its own in-memory token table with one token per bound synthetic role. It is not an IdP session, not a credential store, and not authentication (`identity: NOT_BOUND`, `authentication: NOT_BOUND`).
- Every `/api/commands` operation maps to `command:{op}`. `POST /api/session` maps to `session:bind` (mint a synthetic token; not a financial write). `POST /api/overlay/commands` maps to `overlay:command` (organizer only; `advance_day` never touches the F04 journal, and `post_repayment` issues only the principal repay), and `GET /api/overlay` is `projection:read`. Sensitive and ordinary GETs map to `state:read`, `reference:read`, `projection:read`, `receipt:read`, `export:read`, `reconciliation:read`, `statement:read`, `metrics:read`, or `health:read`. `GET /api/evidence`, `GET /api/projection`, and `GET /api/preview/…` are `projection:read`. `GET /api/statement` is `statement:read`. `GET /api/metrics` is `metrics:read`. `GET /api/health` is `health:read`. `GET /api/decisions` is `reference:read`, like `GET /api/readiness`. `GET /api/export` and `GET /api/export/manifest` are both `export:read`. `POST /api/agent/query_grant` maps to `agent:query_grant`. `POST /api/agent/query_subject` maps to `agent:query_subject`. `POST /api/agent/query_case` requires `agent:query_case` and a [dedicated subject grant](#scoped-agent-case-brief). `POST /api/agent/propose_action` and `POST /api/agent/execute` map to `agent:propose_action`. `POST /api/agent/withdraw_proposal` maps to `agent:withdraw_proposal`. `POST /api/agent/propose_grant_change` maps to `agent:propose_grant_change`. The execute route always returns `403 EXECUTE_AUTHORITY_DISABLED` and writes nothing. `command:submit` is the coarse gate checked before a command body is read. An unmapped permission is denied. An unmapped GET or POST path is `404`. The dispatcher table and `ROUTE_PERMISSIONS` are the same list; a test fails if they diverge.
- `organizer` holds the human placeholder matrix and does not hold the agent lane. `auditor` may read state, reference, projection, receipts, export, reconciliation, the statement, metrics, and health, and cannot write commands or call the agent lane. `observer` may read state, reference, receipts, and health only. Observer cannot read export, reconciliation, statement, projection (including evidence and preview), or metrics. `agent` may only use the simulated lane: query a fixture grant, check surface/subject membership, read an explicitly granted bounded case brief, propose an action, withdraw a pending proposal, and store a grant-change memo. The server enforces this. A denied command returns `403 ROLE_FORBIDDEN` or a more specific denial listed above and does not change `operation_count`, the journal, or an existing receipt. Receipts that do get written carry `role` and `role_provenance=SYNTHETIC_LOCAL_ROLE`. A duplicate returns the original role. The idempotency fingerprint covers `operation_id`, `op`, `advance_id`, and `args`, plus canonical `approvals` for a default with a nonempty set. It excludes `instance_id`, `role`, `role_provenance`, an optional `proposal_id` citation, `asset`, `operator_reason`, and observability counters. Replay compares `operator_reason` separately.
- Those two receipt fields are stored in the workspace payload and come back on save/restore. A file written before the label, with neither field, loads each such receipt as `role=UNLABELED` and `role_provenance=UNLABELED`. `UNLABELED` is not a session role: `POST /api/session` with `UNLABELED`, or `X-Capital-Role: UNLABELED`, is `403 ROLE_UNKNOWN`. Loading does not rewrite the file. The next accepted command persists the labeled copy.
- `GET /api/state` returns the loopback token bound to the caller. A request with no token is organizer and receives the organizer token. An auditor request receives the auditor token, not the organizer write token. The `auth` block reports `identity: NOT_BOUND` and `authentication: NOT_BOUND`. The machine `state_digest` does not include that block. This seam is access control for synthetic roles. It does not establish who a person is.
- Real IdP, KYC, and credential flows stay **NOT_BOUND**. AgentGrant and ActionPermit (CAP-19) stay **NOT_BOUND**. The simulated lane stores proposals as `HUMAN_PENDING` with `effects_executed` false in process memory only. Citing `proposal_id` on an organizer command stamps that id on the receipt and does not execute the proposal. Proposals are not part of the workspace payload. Which real person may approve, draw, or default a real advance is not decided here. The matrix is a synthetic placeholder. Vendor files under `capital/vendor/` are not part of this boundary and stay byte-identical. `AuthorizerPort` stays `NOT_BOUND` with upstream receipt `NONE`.

### Route-by-role matrix

<!-- generated:auth-matrix begin -->
Generated from `tests/auth_matrix.json` (`KIX_CAPITAL_AUTH_MATRIX_V1`, label `SIMULATED`, role provenance `SYNTHETIC_LOCAL_ROLE`, identity and authentication `NOT_BOUND`). Do not edit this block by hand: `python3 scripts/auth_matrix.py --write` rewrites it, and `python3 -m unittest tests.test_auth_matrix` sends every cell below to a real loopback server and fails when the table, this block, the dispatcher or `ROUTE_PERMISSIONS` drift apart.

Each cell is the HTTP result for that caller and route. A bare `200` means the gate passed. `no-token` sends no `X-Capital-Token`: a GET is the default organizer, and ordinary POSTs are `403 LOCAL_TOKEN_REQUIRED` because the loopback boundary checks the token first. A static asset (`permission` `none`) is served before authentication. Ordinary denied cells carry the permission and role in the body. `query_case` always returns uniform `200 CASE_BRIEF_UNAVAILABLE` for failures; ALLOW means route eligibility only and does not confer a dedicated fixture grant.

| Method | Route | Permission | organizer | auditor | observer | agent | no-token |
|---|---|---|---|---|---|---|---|
| GET | `/api/state` | `state:read` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/permissions` | `reference:read` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/scenarios[/…]` | `reference:read` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/readiness` | `reference:read` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/decisions` | `reference:read` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/evidence` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/projection` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/terms[/…]` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/overlay` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/overlay/slices` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/portfolio/snapshot` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/risk` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/risk/shared-caps` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/risk/covenants` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/risk/scenarios[/…]` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/policy[/…]` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/preview/…` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/underwrite/…` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/cases/…` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/operations/…` | `receipt:read` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/read/…` | `projection:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/export` | `export:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/export/manifest` | `export:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/export/facts` | `export:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/export/facts/schema` | `export:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/reconciliation` | `reconciliation:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/statement` | `statement:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/metrics` | `metrics:read` | 200 | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 |
| GET | `/api/health` | `health:read` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 200 |
| POST | `/api/commands` | `command:submit` | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/session` | `session:bind` | 200 | 200 | 200 | 403 ROLE_FORBIDDEN | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/overlay/commands` | `overlay:command` | 200 | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/agent/query_grant` | `agent:query_grant` | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/agent/query_subject` | `agent:query_subject` | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/agent/query_case` | `agent:query_case` | 200 CASE_BRIEF_UNAVAILABLE | 200 CASE_BRIEF_UNAVAILABLE | 200 CASE_BRIEF_UNAVAILABLE | 200 CASE_BRIEF_UNAVAILABLE | 200 CASE_BRIEF_UNAVAILABLE |
| POST | `/api/agent/propose_action` | `agent:propose_action` | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/agent/withdraw_proposal` | `agent:withdraw_proposal` | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/agent/propose_grant_change` | `agent:propose_grant_change` | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 200 | 403 LOCAL_TOKEN_REQUIRED |
| POST | `/api/agent/execute` | `agent:propose_action` | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 ROLE_FORBIDDEN | 403 EXECUTE_AUTHORITY_DISABLED | 403 LOCAL_TOKEN_REQUIRED |
| GET | `/` | none | 200 | 200 | 200 | 200 | 200 |
| GET | `/app.js` | none | 200 | 200 | 200 | 200 | 200 |
| GET | `/style.css` | none | 200 | 200 | 200 | 200 | 200 |

`POST /api/commands` passes the route gate with `command:submit`. The service then requires `command:{op}` for the named operation. An `op` outside this list needs only `command:submit` and is then `UNSUPPORTED_OPERATION`.

| op | Permission | Roles that hold it |
|---|---|---|
| `offer` | `command:offer` | organizer |
| `approve` | `command:approve` | organizer |
| `reject` | `command:reject` | organizer |
| `cancel` | `command:cancel` | organizer |
| `bind_settlement` | `command:bind_settlement` | organizer |
| `draw` | `command:draw` | organizer |
| `repay` | `command:repay` | organizer |
| `close` | `command:close` | organizer |
| `default` | `command:default` | organizer |
| `reconcile` | `command:reconcile` | organizer |

Outside the route-by-role cells the table also pins these cases. Each lists what a real server returned.

| Case | Request | Result |
|---|---|---|
| unregistered GET path | `GET /api/no-such-route` | every caller: 404 NOT_FOUND |
| unregistered POST path | `POST /api/no-such-route` | organizer, auditor, observer, agent: 404 NOT_FOUND; no-token: 403 LOCAL_TOKEN_REQUIRED |
| near-miss GET path | `GET /api/projection/extra`, `GET /api/state/`, `GET /api/preview` | organizer: 404 NOT_FOUND |
| near-miss interest trace path | `GET /api/cases/sim-mtx/interest-trace/`, `GET /api/cases/sim-mtx/nested/interest-trace` | organizer: 404 NOT_FOUND |
| interest trace rejects extra or repeated arguments | `GET /api/cases/sim-mtx/interest-trace?instance_id=@instance&cash=1`, `GET /api/cases/sim-mtx/interest-trace?instance_id=@instance&instance_id=@instance` | organizer: 400 INVALID_ARGUMENTS |
| near-miss POST path | `POST /api/session/` | organizer: 404 NOT_FOUND |
| GET on a POST-only route | `GET /api/commands`, `GET /api/session`, `GET /api/overlay/commands`, `GET /api/agent/query_grant`, `GET /api/agent/query_subject`, `GET /api/agent/query_case`, `GET /api/agent/propose_action`, `GET /api/agent/withdraw_proposal`, `GET /api/agent/propose_grant_change`, `GET /api/agent/execute` | every caller: 404 NOT_FOUND |
| POST on a GET-only route | `POST /api/state` | organizer, auditor, observer, agent: 404 NOT_FOUND; no-token: 403 LOCAL_TOKEN_REQUIRED |
| token role differs from the claimed role | `GET /api/state`, `POST /api/session` (X-Capital-Role: auditor) | organizer: 403 ROLE_MISMATCH |
| token role differs from the claimed role | `GET /api/state` (X-Capital-Role: organizer) | auditor, agent: 403 ROLE_MISMATCH |
| a mismatch is reported before a permission denial | `GET /api/metrics` (X-Capital-Role: organizer) | observer: 403 ROLE_MISMATCH |
| token role differs from the claimed role | `POST /api/agent/propose_action` (X-Capital-Role: organizer) | agent: 403 ROLE_MISMATCH |
| non-organizer role claimed without a token | `GET /api/state` (X-Capital-Role: auditor) | no-token: 403 SESSION_REQUIRED |
| non-organizer role claimed without a token | `GET /api/state` (X-Capital-Role: observer) | no-token: 403 SESSION_REQUIRED |
| non-organizer role claimed without a token | `GET /api/state` (X-Capital-Role: agent) | no-token: 403 SESSION_REQUIRED |
| organizer claimed without a token is the default | `GET /api/state` (X-Capital-Role: organizer) | no-token: 200 |
| authentication runs before the unregistered-path 404 | `GET /api/no-such-route` (X-Capital-Role: auditor) | no-token: 403 SESSION_REQUIRED |
| unknown role header | `GET /api/state` (X-Capital-Role: clerk) | no-token, organizer: 403 ROLE_UNKNOWN |
| unknown role header | `GET /api/state` (X-Capital-Role: UNLABELED) | no-token: 403 ROLE_UNKNOWN |
| unknown role header | `POST /api/session` (X-Capital-Role: clerk) | organizer: 403 ROLE_UNKNOWN |
| unknown token | `GET /api/state`, `GET /api/no-such-route`, `POST /api/session`, `POST /api/commands` | bogus-token: 403 LOCAL_TOKEN_REQUIRED |
| agent cannot approve a maturity extension | `POST /api/overlay/commands` | agent: 403 EXTENSION_AGENT_FORBIDDEN |
| agent cannot post a claim slice | `POST /api/overlay/commands` | agent: 403 SLICE_AGENT_FORBIDDEN |
| static asset ignores token and role headers | `GET /`, `GET /app.js`, `GET /style.css` | bogus-token: 200 |
| static asset ignores token and role headers | `GET /`, `GET /app.js`, `GET /style.css` (X-Capital-Role: clerk) | no-token: 200 |
<!-- generated:auth-matrix end -->

### Interest accrual trace

`GET /api/cases/{advance_id}/interest-trace?instance_id=` shares the dossier's
`projection:read` permission, session/case checks, one lock and frozen-state guard.
It accepts only one `instance_id` parameter. Missing/stale sessions return
`409 SESSION_CHANGED`, unknown cases `404 CASE_NOT_FOUND`, unknown/repeated
parameters `400 INVALID_ARGUMENTS`, and malformed child paths `404 NOT_FOUND`.
The permission-catalog prefix `/api/cases/` covers both case routes under the
existing `projection:read` permission.

The detached `SIMULATED / READ_ONLY_INTEREST_TRACE` response contains `cut`,
`segments`, `payments`, `events`, `totals`, `diagnostics` and `trace_digest`, with
`funds_executed`, `workspace_mutated` and `write_authorized` false. `cut` binds the
F04 state digest and journal length, overlay fold digest and raw journal length,
and recorded terms binding. The full overlay folds with the F04 length bound
before case selection; identical IDs count once, conflicting IDs fail closed.
Raw overlay indices always identify the first effective occurrence.

For each interest posting, `recorded_payload` preserves the writer's principal,
rate, tier, terms version, draw/maturity days, `from_day`, `to_day`, day counts and
optional recovery witness. The interval endpoints are elapsed-time boundaries,
not a new calendar inclusion rule: ordinary draw day 0 to day 3 records three
contractual days; across maturity 60, day 59 to 61 records one contractual and
one default day. Recovery acceleration to day 25 followed by a day-40 tick
retains the writer's split (25 contractual and 15 default elapsed days in total).
A default anchor at day 10 can lower effective maturity to 10. Its stored
write-off eligibility day is the accrual stop, even if the clock jumps past it
and the write-off command is posted later. The trace keeps posting day, segment
end, anchor day, effective stop day and write-off posting day distinct.
Historical day splits (including any writer minimum-day convention) are copied;
no day is silently added or removed. Same-day commands add no accrual segment.

For each contractual/default component, `exact_increment = cumulative_after -
cumulative_before`, `remainder = cumulative_exact - floor(cumulative_exact)`,
and `posted_krw = floor(cumulative_after) - floor(cumulative_before)`. All exact
values are reduced fractions, including `0/1`. Rounding is independent by bucket,
with cumulative carry across zero-KRW segments and payments. This reader never
multiplies current principal, rates or day counts to reprice history or calls an
accrual writer. Due values are copied from existing overlay/recovery readers.

Repayment rows preserve `allocation`, `witness`, `terms_binding`, F04 operation
and receipt references, optional evidence/proposal citations, and linked stored
F04 receipt/journal row (null for interest-only payments). Recovery rows preserve
stored quote/policy witnesses. All payments are `UNVERIFIED_ASSERTED`.
`totals.repayment`, `recovery_paid`, `writeoff_adjustments` and
`residual_recovery_krw` have distinct scopes: recovery before write-off allocates
to interest/principal; recovery afterward reduces residual claim without an
interest allocation. `recovery_fold` and `due_reader.recovery_position` expose
the existing readers, whose residual-claim scope differs from displayed due
interest after write-off. Reversed/released interest is never reported as paid.
Direct F04 repayments are not inferred as interest payments and receive a diagnostic.

Missing terms, a drawn advance without a recorded overlay terms binding,
incompatible current/recorded terms versions, an absent draw gate, or a
DEFAULTED case without a dated default anchor yield `NOT_BOUND` computed blocks
containing only status/reason, with an explicit diagnostic. A legacy v1 workspace
restores with an empty overlay and has no recorded binding. Each trace resolves
only the requested advance's draw gate. Raw recorded payloads remain visible as
evidence. Undrawn cases with usable terms are `NOT_APPLICABLE / NOT_DRAWN`; a
bound case with no postings has zero posted totals and `NO_POSTINGS_YET`.
Unexpected errors propagate. Derived report objects and accrual/repayment payloads have
closed schemas; raw recovery/context payloads follow the dossier's opaque-evidence
convention and are validated by the existing semantic fold.

`trace_digest` excludes itself and recursively strips the established export
volatile keys, matching dossier canonical SHA256 conventions. It is local
integrity, not authentication or remote attestation. Reads preserve receipts,
journals, digests, operation count, workspace bytes, dossier and export formats.
There is no UI, command, COA posting, repricing, waiver or maturity-extension change.

### Interest trace desk (browser read-only panel)

- `/#desk` includes `#desk-interest-trace` (`SIMULATED`, read-only) for
  `organizer` and `auditor` (`projection:read`), issuing only
  `GET /api/cases/{advance_id}/interest-trace?instance_id=` against the active
  desk session. `observer` and unauthorized states issue zero trace requests.
- Fail-closed client validation verifies the envelope (`KIX_CAPITAL_INTEREST_TRACE_V1`,
  `SIMULATED`, `READ_ONLY_INTEREST_TRACE`, `SIM_LOGICAL_CLOCK`, all non-execution
  flags false), `cut` digests against active state/overlay/snapshot/manifest cuts,
  strict `NOT_BOUND`/`NOT_APPLICABLE` status blocks (zero numeric fields), and
  nested segment/payment/event/diagnostic/total shapes before rendering.
- Exact fractions, rates, days, digests and identifiers render as literal text
  without client arithmetic; KRW integers format via `Number.isSafeInteger` only.
- Overlay (`overlay_id`, `overlay_index`) and linked F04 receipt/journal
  (`f04_operation_id`, `journal_index`) references highlight and focus matching
  rows in visible `#desk-audit-chain` (auditor) or `#desk-timeline-rows`
  (organizer, or auditor fallback when `#desk-audit-content` is hidden/empty),
  always populating `#desk-trace-drilldown` verbatim and falling back to it when
  manifest evidence is unavailable or `f04_receipt` is `null`.
- No server route, permission, contract schema, export, dossier, overlay fold,
  COA, repayment form, waiver, or approval workflow is changed. Tests:
  `tests/test_interest_trace_desk.py`, `tests/browser/interest-trace-desk.spec.cjs`.

### Advance case dossier

- `GET /api/cases/{advance_id}/dossier?instance_id=`: `projection:read` for
  organizer and auditor; observer and agent receive `403 ROLE_FORBIDDEN`.
  Only one `instance_id` query parameter is accepted. Missing or stale instance
  yields `409 SESSION_CHANGED`, unknown case yields `404 CASE_NOT_FOUND`,
  other child paths yield `404 NOT_FOUND`, extra/duplicate query parameters
  yield `400 INVALID_ARGUMENTS`. No caller-supplied amount or hypothetical day.

The `KIX_CAPITAL_CASE_DOSSIER_V1` / `SIMULATED` / `READ_ONLY_CASE_DOSSIER`
response holds one service lock across sibling reads. `sim_day` is copied from
the recorded overlay fold. The case, indexed F04 journal with original receipts,
indexed case/global clock and terms-binding overlay rows, underwriting record,
terms line, ledger row, allocation quote, margin and covenant rows and matching
READ_ONLY_FIXTURE settlement rows are copied from existing readers.
`allocation_quote` copies the overlay's full-payoff proposal (`allocation`,
`fsm_repay`, `close_ready`); it introduces no cash assumption or arithmetic.
Underwriting is the complete enveloped rule evaluation at that day with
`decided_by_role: DOSSIER_READ_ONLY`, not a decision by the reader;
`proposal` and any `approve_authority` values remain rule outputs.
Receipts without journal rows retain WORKSPACE_WIDE scope and
`case_association: NOT_INFERRED`; no case association is guessed.

`cut` includes state, overlay and fixture digests and the terms version.
`dossier_digest` hashes canonical bytes after removing itself and recursively
stripping the existing export volatile key set. The read-only envelope is
covered except for volatile fields. Repeated reads of the same workspace are
byte-identical; session identity may change after restart but content digest
stays stable. This is local content integrity, not authentication or remote
attestation. `funds_executed`, `workspace_mutated`, `write_authorized` are false.
The canonical state, journal length, overlay and operation count are guarded.

Missing terms produce number-free `NOT_BOUND` blocks for underwriting and the
five terms-dependent blocks. Bound terms with no accepted F04 draw give the
five blocks `NOT_APPLICABLE / NOT_DRAWN`. Sibling `NOT_BOUND` exceptions become
labelled blocks; other errors propagate. The dossier download uses text nodes
and the existing CSP, independent of auditor manifest compatibility. JSON only;
no PDF, multi-case bundle, evidence-pack inclusion or real identity.

Lifecycle claim mappings (`tests/lifecycle_claims.json`,
`scripts/lifecycle_claims_check.py --execute`) exercise the unchanged
`POST /api/commands`, `GET /api/operations/{operation_id}?instance_id=...`,
`GET /api/state` and `GET /api/scenarios/late-cash` routes over loopback.
The SIMULATED stdlib client suppresses an actual HTTP reply after application,
keeps UNKNOWN unresolved across a synthetic elapsed-time advance and state reads,
and resolves only by receipt lookup; it emits no automatic retry. This documents
client-owned fencing, not a server-wide prohibition on submitting an arbitrary
new command. The existing browser UNKNOWN regressions remain the UI evidence.
An injected producer TransportLost separately exercises absent receipts. Restart
checks use disposable LOCAL_FILE_WORKSPACE directories, retain original writer
receipts, and count producer applications during restore. Local instance IDs do
not implement lease generations or C_g/H_g. The late-cash READ_ONLY_FIXTURE keeps
synthetic cash unallocated after cancellation without changing the active book;
it does not implement provider evidence custody, ingestion, or ACK durability.
Results are CLAIM_CONFORMANCE / SIMULATED with funds_executed false, not full
lifecycle compliance. Lifecycle source pin e2313ab473ea1b5a7b5b9246a564749188c1c2c8
is separate from the unchanged FSM vendor pin. Missing Protocol means citation
SKIPPED; supplied checkouts must match the pinned document blob and each cited
section-local needle. No route or lifecycle behavior changes.

어댑터 정체성의 로컬 CLAIM_CONFORMANCE: `tests/adapter_identity_claims.json`과 `python3 scripts/adapter_identity_claims_check.py --execute` (SIMULATED, facade analogue, method divergence 명시). 운영 절차는 [adapter-identity-claims](OPERATOR_HANDBOOK_KO.md#adapter-identity-claims)를 참조한다. 체크아웃 없는 drift는 SKIPPED다.

### Provisional claim-slice registry commands

`POST /api/overlay/commands` accepts six organizer-only commands under
`docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md`. Every command carries
`instance_id`, `operation_id`, `op`, `at_sim_day`, optional `approvals`
(`[{"approver_label":"sim-human-a"}]`), optional synthetic `proposal_id` and
optional `operator_reason` within the registry’s 64-byte string limit.
Approver labels are simulation controls, not authentication.

| op | Additional fields | Effect in the overlay only |
|---|---|---|
| `register_slice` | `claim_id`, `payee_label`, `slice_face_krw`, `holder_role`, `expected_days`, `quote_ref` | PROPOSED; id equals operation_id. `quote_ref` must equal the current registry-aware claim_purchase `result_digest`; face cannot exceed its shadow sizing maximum. |
| `open_slice` | `slice_id`, `expected_after_journal_index` | OPEN after CAS, G1/G2, shared caps and U1/U2; baseline distribution is stamped. |
| `impair_slice` | `slice_id`, `reason` | OPEN → IMPAIRED only for positive computed shortfall. Reasons: `REFUND_REDUCED_LINE`, `CLAIM_VOIDED_OR_REVERSED`, `COVERAGE_SHORTFALL_OTHER`. |
| `post_slice_recourse` | `slice_id`, `amount_krw`, `source_ref`, `quote_ref` | IMPAIRED only; use a listing quote on another claim of the same beneficiary. `source_ref` contains `claim_id`, `payee_label`, `source_cut`. |
| `resolve_slice` | `slice_id`, `resolution` | Zero outstanding only; `SERVED_IN_FULL` or impaired `RECOURSE_SATISFIED`. |
| `void_slice` | `slice_id`, `reason` | PROPOSED or unserved OPEN only. Reasons: `OPERATOR_WITHDRAWN`, `SUPERSEDED_BY_NEW_PROPOSAL`, `OPERATOR_CORRECTION`. |

`holder_role` is `KIX_CAPITAL_LENDER` only. Third-party holders and tokens stay
NOT_ADOPTED; `token`, `holder_ref`, `transfer_to` give 400
`SLICE_FIELD_NOT_ADOPTED`. Unknown fields give `INVALID_COMMAND`. Agent posts
return 403 `SLICE_AGENT_FORBIDDEN` before receipt lookup and never write.
A second non-terminal slice on a line gives 409 `SLICE_OPEN_EXISTS`.
An identical operation returns its original receipt even after the journal moves;
a changed command gives `IDEMPOTENCY_CONFLICT`. A moved F04 index gives
`REGISTRY_STALE_CAS`. G1/G2 refusals are `BASE_ALREADY_ENCUMBERED` and
`SLICE_WOULD_BREACH_ADVANCE_BASE`; caps give `SLICE_CAP_EXCEEDED` with `cap_ref`.
Draw re-evaluation gives `SLICE_DRAW_REFUSED` with `failed_check` and `reason`,
without receipt or journal write. Same-key/day proposals and recourse aggregate
for `TWO_PERSON_REQUIRED`; propose/void/re-propose cannot split authority.
Capacity refusal is `SIMULATION_CAPACITY` with scope `claim_slice_registry`;
the lower global overlay bounds also apply, without eviction.

U3 subtracts slice encumbrance and U4 shares face exposure with advances.
Set-off, recovery and slice recourse all subtract the served holder amount and
both journals' source consumption in posting order. Resolved holder service
stays held. Derived values are never journaled except explicit lifecycle
snapshots. Six slice kinds persist in `overlay.state.claim_slices`, absent when
empty; schema stays 1. V3 export and offline verification cover the fold and its
F04-prefix links. No title, money, COA posting or pinned-FSM application occurs.
Time impairment and slice write-off remain NOT_BOUND / NOT_POSTABLE_V1.

### portfolio-cashflow-desk consumer

The earlier portfolio-consistent-read node excluded UI work from its own scope. This node consumes its existing `GET /api/portfolio/snapshot?instance_id=…` in `#desk` without changing the response schema or authorization. Forecast buckets, unscheduled legs, covenant reasons, risk tiles and linked advance details share that SIMULATED local cut. Embedded components are validated as components, without standalone endpoint envelopes. The current clock command, refresh controls, case URL and UNKNOWN recovery are reused. Separate overlay reads require matching sim_day and overlay_state_digest. Incomplete or incompatible data clears numeric content; delayed refresh/session responses cannot publish. Reserve coverage and authenticated source cut remain NOT_BOUND. Settlement, principal and contract interest are separate exact server streams; no spendable balance or repayment posting is introduced. CAP-01/CAP-20 evidence: `tests/test_portfolio_cashflow_desk.py` and `tests/browser/portfolio-cashflow-desk.spec.cjs`.

### Typed facts candidate

- `GET /api/export/facts`: `export:read`; exactly one `instance_id` matching the
  active session is required, with optional `after` and `limit` (default 100,
  range 1..500). Unknown or repeated query keys and bad limits return 400
  `INVALID_ARGUMENTS`; malformed/zero/out-of-range cursors return 400
  `INVALID_CURSOR`. A well-formed cursor from another cut returns 409 `CUT_MOVED`.
  A stale or missing instance returns 409 `SESSION_CHANGED`. The response is
  canonical ASCII JSON bytes without a newline, under `KIX_CAPITAL_FACTS_PAGE_V1`.
  Persist the bytes in ordered `page-*.json` files for `python3 -m capital.verify
  --facts DIR`. The page embeds the schema, typed rows, separate F04/overlay cut
  digests, row hashes, chain endpoints, page digest and `next_cursor`.
- `GET /api/export/facts/schema`: `export:read`; canonical schema document
  `KIX_CAPITAL_FACTS_SCHEMA_V1`, pinned as `tests/vectors/facts/schema.json`.

Both routes are read-only. Observer and agent roles lack `export:read`. Facts
refuse inactive/unreadable workspaces or mismatched on-disk state with 503
`WORKSPACE_UNREADABLE`, `STORAGE_STATE_MISMATCH` or the workspace failure code.
Unsupported producers return 503 `COHERENT_SNAPSHOT_UNSUPPORTED`.
Rows preserve each source journal's raw order. Before each overlay entry, emit
unemitted F04 entries below the running maximum overlay `after_journal_index`;
emit the remaining F04 entries last. Identical repeated overlay IDs remain rows
with `duplicate: 1`, even when their raw anchor is older. Extracting journal rows
matches `/api/export` canonical journal bytes; overlay rows match the V3 manifest
section journal. The legacy export has no overlay field and is unchanged.
Empty overlays omit both overlay cut keys under the adopted
[overlay decision](decisions/CAPITAL_OVERLAY_DIGEST_EXPORT.md) §3.1/§3.4.

The offline verifier (`python3 -m capital.verify --facts DIR`,
`capital.facts.verify_dir`) and the cross-cut check's facts input use the same
local demo input budgets from `capital.facts.INPUT_LIMITS`.

| Bound | Default | Refusal |
|---|---|---|
| Directory entries (matched or not) | 4096 | `INPUT_DIR_ENTRIES` |
| Matched `page-*.json` files | 2500 | `INPUT_PAGES` |
| Bytes per page file (via lstat, before open) | 8 MiB | `INPUT_PAGE_TOO_LARGE:<file>` |
| Aggregate page bytes | 64 MiB | `INPUT_TOTAL_TOO_LARGE:<file>` |
| JSON nesting depth (before decoding) | 32 | `INPUT_JSON_DEPTH:<file>` |

The verifier refuses symlinks, FIFOs and directories with `INPUT_NOT_REGULAR:<file>`
at `lstat`. It requires no-follow and nonblocking open flags to guard against
substitutions between `lstat` and `open`. The descriptor must match the pre-open
`lstat` and the post-read pathname in device, inode, size, mtime and ctime.
Observed changes return `INPUT_CHANGED:<file>`. Detection of in-place changes
depends on filesystem timestamp resolution. The depth scan counts JSON arrays
and objects before decoding and ignores delimiters inside quoted strings.
`INPUT_*` reasons identify input refusals, distinct from semantic
mismatches (`PAGE_SHAPE`, `*_MISMATCH`, `UNREADABLE`, `NONCANONICAL_ENCODING`);
the CLI still exits 0 on success, 1 on any refusal and 2 on misuse, prints only
file names and reason codes — never page contents — and writes nothing. The
bounds sit above the adopted producer caps (`MAX_OPERATIONS=500`,
`OVERLAY_MAX_ENTRIES=2000`, `OVERLAY_ENTRY_MAX_BYTES=4096`,
`ENVELOPE_MAX_BYTES=4MiB`, facts page limit 1..500), so a maximum-generated
export fits the defaults with headroom at every supported pagination: five
pages (~12 MiB) at limit=500, and 2500 pages (~21 MiB) at limit=1.

This candidate is `SIMULATED`, `source_cut: NOT_BOUND`, `authentication: NOT_BOUND`,
and not `k-stage7-authenticated-export`. Hashes do not authenticate a source or
prevent replacement of a whole consistent book. No import or resume path exists.

### Offline statement provenance (local diagnostic)

`python3 scripts/statement_trace.py --workspace DIR` captures `workspace.json`
exactly once, calls `audit.audit_workspace_bytes` on that capture, strict-parses
and restores it through `evidence.offline_service`, and captures
`CapitalService.statement()` and detached evidence under the service lock.
It does not compose an evidence pack, open a file
workspace, acquire a workspace lock, read event logs/keysets, or save anything.
Restoration must be ACTIVE; producer/storage resources are closed in `finally`.
Existing statement/export bytes and category definitions are unchanged.

The stdout envelope is `KIX_CAPITAL_STATEMENT_TRACE_V1` with `label: SIMULATED`,
`ok`, `reason`, `failed_check`, the existing `audit`, `statement`, and `provenance`.
Failures have null statement/provenance and a non-success diagnostic. Historical
receipt contradictions use `RECEIPT_RESULT_MISMATCH` with operation ID, zero-based
journal index and persisted receipt pointer. The journal index is null for an
unlinked receipt's simulation flag failure. Current F04 credit views require
boolean `false` for every mock disclaimer, including collateral, priority,
licensing, legal debtor and assignment claims. Legacy partial views without
credit provenance are checked for each flag present. Wherever the receipt,
result or credit view supplies simulation labels, `lifecycle_authority` must be
`IN_MEMORY_FSM`, `exposure_ledger` must be `MOCK_EXPOSURE` and `external_credit`
must be `UNSUPPORTED`. Restore preserves historical omissions. Contradictory
labels or flags fail the audit at `service_restore` and V2 or V3 manifest verification with
`RECEIPT_MISMATCH`. The trace retains the field pointer from
the captured payload and returns no statement or provenance. The strict JSON audit rejects
non-finite values, including exponent overflow inside receipt extensions. Exit
codes are 0 success, 1 capture, audit or consistency failure, 2 argument misuse.
Serialization is sorted canonical ASCII JSON plus newline. The offline identity
and audit workspace label are fixed. Identical workspace bytes and built-in
fixtures produce identical output without generated timestamps or absolute paths.

The separate provenance format is `KIX_CAPITAL_STATEMENT_PROVENANCE_V1`:

- `hashes` binds raw workspace bytes, canonical payload, F04 state, full fixture
  inputs and the unchanged statement. `fixture_inputs` includes all rows,
  profiles, synthetic beneficiaries and the projection ID subset.
- `roots` contains detached `cases` and `fixtures` (raw `view` inside a provenance
  wrapper), `case_fixtures`, zero-indexed original `journal`, original persisted
  `receipts`, independently generated `historical_replay` and `configuration`.
  Replayed values are explicitly replay expectations, never persisted evidence.
- `fields` maps each numeric statement JSON Pointer to sources, witness IDs,
  relevant journal and original receipt references, and present validated receipt
  fields. References are `{root, pointer}`; pointers escape `~` as `~0` and `/`
  as `~1`. Booleans are excluded from numeric enumeration. Capacity references
  `capital.service.MAX_OPERATIONS`, a local capacity rather than a financial limit.
- `witnesses` gives a target, counting rule, ordered source terms with sign +1/-1,
  computed value, statement value and match status. Empty sums describe no local
  contributions. Approved terms include phase eligibility. Exposure uses accepted
  draws minus repayments. Reservations group siblings by claim and require equal
  final views; draws reserve, closes release the offer amount, repayments do not
  release, and defaults retain. Totals count each claim once. Case confirmed-face
  cash is traced separately and never added to fixture settlement totals.
- Settlement and refund witnesses use every `FixtureViews.rows` entry once,
  rather than the projection's original three IDs. Fixture generation is local
  `READ_ONLY_FIXTURE` evidence, not a workspace settlement receipt or external
  observation. F04 case wrappers identify `F04_CASE_EVIDENCE`. Their views and
  journal-backed witnesses use `source_classification: SIMULATED`. Fixture
  views and witnesses use `source_classification: READ_ONLY_FIXTURE`, including
  the fixture cash referenced by a case's confirmed-face cash witness.
  Demo-derived wrappers and contribution terms carry `SYNTHETIC_FIXTURE_PROFILE`,
  profile version `CAPITAL-DEMO-BOOK-V1`, `policy_adopted: false`,
  `funds_executed: false`, synthetic KRW integer units and synthetic
  beneficiary/payee roles. Raw evidence is intact.
- `receipt_checks` replays the full F04 journal into a fresh machine using the
  restored immutable fixture inputs, retains each immediate result, and verifies
  the replayed journal and final digest. Each persisted journal-linked receipt
  must have valid linkage/outcome. Every present known pinned result field is
  compared type-strictly against its historical result, recursively, including
  phase, identity, flags, amounts, reservations, confirmed-face cash, repayment
  order, draw ID, note status, settlement gate and operation effects. The outer
  `receipt.funds_executed` flag, when present, must match the replayed boolean
  `false`. Missing optional pointers are `NOT_BOUND`. Unknown extensions and
  other facade metadata are listed as unvalidated and cannot support a witness.
  The existing audit still requires the offer amount and repayment list.
  Rejected and reconcile-only receipts must also have boolean `false` when their
  outer flag is present. They contribute no amounts and have no inferred case.

`not_bound` preserves separate primary sales, resale sales and actual-paid gaps
without zero substitutes; it also names historical fixture authentication,
workspace authenticity, external receipts, provider observations, source cut,
completeness and Capital revenue. `funds_executed` and `workspace_mutated` are
false. A wholly replaced internally consistent workspace cannot be detected by
hash/replay checks. This diagnostic adds no SQL cross-check, provider reconciliation,
policy capsule, financial terms, signing, HTTP route or UI.
### Repayment desk UI · SIMULATED / UNVERIFIED_ASSERTED

The `#desk` panel reuses `GET /api/terms/{advance_id}/allocation` with recorded
overlay draw_day, current sim_day and entered cash. It validates the instance,
advance, F04 digest, terms version, simulation flags and numeric section values.
The preview snapshot also includes the overlay digest, draft amount and optional
synthetic evidence_ref. Input, case, role or refresh changes invalidate it; late
responses cannot authorize posting. The quote is hypothetical (constant current
principal), not posting-equivalent after payment history or held cash. Recorded
dues appear beside it; JavaScript performs no financial allocation arithmetic.

An organizer explicitly submits `post_repayment` to the existing
`POST /api/overlay/commands`, using advance_ref, at_sim_day, amount_krw and
optional evidence_ref (`[A-Za-z0-9._:-]{1,64}`). No allocation, timestamp, sequence
or proposal_id is sent. Matching bound terms, ACTIVE workspace, a fresh preview
and overlay:command permission are required. Before the first explicit clock
advance, `REPAYMENT_TERMS_NOT_BOUND` is explained without advancing automatically.
The existing `kix-capital-writer` lock and `kix-capital-pending-v1` record protect
all commands. The complete command is saved before POST. Only explicit
`GET /api/overlay?operation_id=...` lookup of a matching receipt clears UNKNOWN.
After a file-workspace restart, reload the page to bind the current session. The
lookup envelope carries the current instance ID, while the restored receipt core
must match the saved operation ID, advance, amount, sim_day and optional refs.
A missing or malformed receipt keeps the original command pending and blocks
writes even after restart. Once a receipt is recovered, a subsequent refresh
failure is reported separately and a new preview requires a successful refresh.
Known stale-session/clock rejection also requires a successful refresh and
another explicit preview. The browser never retries the command automatically.

The panel displays server-recorded allocation, held cash before/after, entry_no,
synthetic evidence, F04 references and advisory close_gate. `UNVERIFIED_ASSERTED`
is not verified payment. `SIM_UNAPPLIED_MEMO` cannot be released or refunded by
this panel. close_gate is advisory and does not alter close policy or cause
automatic close. Auditors see read-only server records; observers receive no
repayment reads or controls, and agent tokens cannot submit payments. No new
endpoints, money movement, payment verification or financial formulas are added.

## Offline SQL projection cross-check

`python3 -m capital.sql_audit FILE` reads an evidence pack once and prints one deterministic `KIX_CAPITAL_SQL_AUDIT_V1` JSON report. Public Python entry points are `audit_bytes(raw: bytes) -> dict`, `audit_path(path) -> dict`, and `main(argv=None) -> int`. Exit codes: 0 all required checks matched; 1 unreadable, malformed, unsupported or semantically mismatched input; 2 CLI argument misuse. There are no database, key or output-file arguments. Inputs and their directories remain unchanged; the connection is always closed.

The pipeline is strict JSON parsing → `evidence.verify_pack` (including embedded manifest verification) → eligibility and fixture-row digest validation → shape validation → arithmetic-budget admission → one atomic batch of parameterized inserts into fixed SQLite `:memory:` schemas → SQL semantic comparisons. No `SimulationProjection`, `build_reconciliation`, credit-machine replay or service restore is called. Existing verifier signature behavior applies: packs requiring unavailable signing keys fail verification; this CLI never loads a key. Complete `KIX_CAPITAL_EXPORT_MANIFEST_V2` and V3 sections must have correct part tags, the pinned Protocol repository/commit/file map, the exact `assets.KRW` declaration, and `SIMULATION_FIXED_V1` / `SYNTHETIC_UNADOPTED` non-execution labels, the V1 projection mode, and the SIMULATED / LOCAL_ONLY statement mode. The declared fixture digest must match the embedded rows, beyond the shared verifier's section-hash checks. Unsupported or unavailable inputs fail without a successful total.

Source relations retain every journal position and fixture/payee fact. Separate exported relations retain all read-model advances/claims/payees, headers, lines, account totals and checked statement rows/totals. Duplicates are never collapsed through dictionaries, `DISTINCT` or conflict-ignore inserts. SQL validates positive offers/repayments, one offer and at most one draw per advance, earlier offer/draw references, unique event and repayment identities, ordered repayment sequences and principal remaining at each repayment. Claim checks cover fixture/claim/settlement identity, positive equal gross, nonempty unique positive payee faces summing to gross, nonnegative cash/refund/payee facts, `refund_face = refund_accepted + refund_outstanding`, and `refund_face <= gross`. V1 prohibited real-effect flags must remain false.

Expected transaction headers are derived separately from lines: three evidence headers ordered by claim ID, then every source journal row in original order, with contiguous steps, exact source/transaction/advance identity and advance-field presence. Empty offer/approval/binding/terminal entries therefore remain checked. SQL `UNION ALL` derives ordered V1 lines, exact account identity and kind, debit/credit totals, balances and per-header balance (a left join retains empty entries). Payee evidence lines join only evidence headers, so a journal transaction named `evidence:<non-posted-fixture>` cannot expand the posting scope. Posting/read-model claim scope is exactly `sim-committed`, `sim-pending`, `sim-refund`. Statement exposure rows/totals cover all advances; settlement/refund rows/totals cover **all embedded fixtures**. Approved/reserved statement categories, receipt replay/authorization, fixture provenance, overlay accounting, COA payment/write-off postings and tax treatment are outside this audit. V3 overlay bytes are hash-verified with the manifest and reported as accounting `NOT_CHECKED`.

Exactness: JSON parser callbacks reject decimal/exponent and non-finite tokens before any float conversion, alongside duplicate keys, invalid UTF-8, BOM/NUL and invalid scalar strings. Every consumed number requires `type(value) is int`. Individual monetary facts are in 0..1,000,000,000,000; exported account/statement aggregate fields may use signed int64. Before opening SQLite, compute `B = 4 * (sum of all loaded nonnegative integer cells + journal_count * maximum_offer_amount)` with Python integers and require `B <= 9,223,372,036,854,775,807`. This deliberately conservative admission budget also covers positions/sequences, repeated draw postings and intermediate/window/cumulative sums; it can reject a representable book near the ceiling. Source relational failures stop dependent comparisons before joins can multiply duplicate identities. SQL uses integer `SUM`/`COALESCE`; no `TOTAL`, floating casts or implicit numeric conversion is used. Inserts have explicit integer/text constraints, use bound parameters, and temporary SQL storage stays in memory.

Reports carry input-byte SHA256, pack/manifest content digests, every verified section digest, fixture digest, scope/bounds and ordered `{id,status,detail}` results (`MATCHED`, `MISMATCH`, `NOT_CHECKED`). Totals appear only when all required checks pass. They are `SIMULATED`, `LOCAL_ONLY`, `SYNTHETIC_UNADOPTED`, with `funds_executed:false`; stage7 and external assurance stay `NOT_BOUND`. A rehashed balanced but incorrect projection, duplicate source event or broken claim total can pass hash verification and fail these SQL checks. Hash-consistent fabricated facts can also pass: this is a second local arithmetic expression, without source authentication, authenticated completeness, independent external assurance or production accounting adoption.

## repayment-recovery-journeys (SIMULATED)

`python3 scripts/sim_journeys.py --check` runs ten Capital-local journeys in the
existing `integrated-journeys` stage covering T03-sim–T06-sim, N1-sim–N5-sim and C1-sim.

C1-sim reads the minimum cure quote locally and forks the same disposable
`ScenarioReplaySource` and deadline workspace three ways. Each organizer
`post_repayment` links to one F04 principal movement. The next `advance_day`
records the cure at the inclusive deadline or accelerates a one-KRW breach
on the following day. A payment after acceleration leaves it in force.
Only a separate organizer `default` command makes the late case terminal.
`tests/golden/journey_c1_sim.json` pins the receipts and event order.

N3-sim adds day-15 interest-only payment, day-30 remaining interest plus principal,
advisory CLEAR and a separate explicit close. N4-sim records human default at the
adopted eligibility day, bounded recovery, write-off at default day plus the adopted
90-day delay (one-day-early refusal), and late recovery. Independent integer/Fraction
oracles check allocations, carry, residual claim and the interest stop day. Reserve
absorption is zero with `NOT_BOUND`; F04 stays DEFAULTED/NOTED after default.

Pins: `tests/golden/journey_n3_sim.json`, `tests/golden/journey_n4_sim.json`.
Both file-workspace restarts preserve recorded posting receipts, N3's linked F04
receipt, original journals and both digests. Explicit bounded duplicate and conflicting
identity probes produce no second economic effect; older no-retry assertions remain.
Both verify V3 manifests, read-only workspace audits and complete facts chains with
page limit 3, plus truncation/tamper refusal using existing offline verifiers.
N4's `SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT` uses ScenarioReplaySource and the
existing recovery distribution helper. The disposable settlement book is closed before
the ordinary server reopens immutable `READ_ONLY_FIXTURE` inputs for audit/export.
That cut describes the reopened fixture context; it does not attest persistence of the
disposable settlement book or authenticated recovery cash. `funds_executed`,
`integrated` and `qualification_claimed` remain false. COA payment postings and
allowance mechanics are outside these journeys. Human acceptance boxes remain pending.

### Recovery posting desk (SIMULATED)

`#desk-recovery` consumes the existing `/api/overlay` recovery block for the
selected DEFAULTED case, including disposable books that cannot produce a
portfolio snapshot. The overlay must match the current F04 state and any
validated portfolio cut. It displays server source references, quote references,
available and quoted amounts, waterfall steps, default and write-off eligibility
days, loss and residual claim values, and recorded allocations / waterfall traces.
`writeoff_sim_day` is the eligibility day; completed write-offs are identified by
recorded WRITEOFF entries. Before a trace exists only server quote steps are
shown. Null values stay unavailable. A case marked `DEFAULT_DAY_UNKNOWN` must
have an empty quote list. Missing, malformed, stale-cut or NOT_BOUND recovery
data clears drafts and disables posting. Reserve accounting remains
`NOT_BOUND`, `reserve_step_version: UNBUILT_V1`.

The organizer sends existing `post_recovery` and `post_writeoff` command shapes
through `/api/overlay/commands`; no route or permission changes. Recovery copies
`source_ref` and `quote_ref` unchanged; write-off has no quote field. Both carry
explicit `approvals`, including `[]`. The initially unselected `sim-approver-a`
and `sim-approver-b` checkboxes are SIMULATED controls, identity/authentication
NOT_BOUND, not authenticated second-person approval. A set-off decline reason
is sent only when explicitly entered. The browser checks integer/label syntax;
allocation, limits, waterfall order, approval thresholds and policy refusals
remain server-owned. There is no repayment entry, acceleration control, automatic
posting, policy change, real collection, reserve or COA posting in this panel.

Drafts are scoped to instance, case, overlay digest and quote identity. Posting
persists the entire original command under the existing writer lock before one
POST. Lost or invalid responses preserve UNKNOWN and block all writes across
reload. The existing result button looks up `/api/overlay?operation_id=...` and
validates its smaller receipt core independently of the POST envelope, including
operation, advance, logical day, entry kind and normalized command (approvals,
source, quote, decline reason). Once a matching receipt clears the pending
operation, the confirmed posting stays visible even if the follow-up state
refresh fails. Refresh alone cannot clear pending operations. Absent, malformed,
mismatched and old-instance receipts remain UNKNOWN without automatic
resubmission. Existing explicit restart acknowledgement remains available.
Auditor access is read-only; observer access, including a pending reload and
result lookup, sends no protected requests.

`tests/browser/support/recovery_server.py` uses stdlib `make_server`,
`PinnedFsmProducer` and `ScenarioReplaySource` to seed isolated disposable
SIMULATED books without adding routes. Browser coverage and actual builder
commands/results are recorded in [VALIDATION.md](VALIDATION.md).

### Bounded facts collector CLI

`scripts/collect_facts.py` is a Python-stdlib GET client for an already-running
loopback server. Example (the parent `/tmp` already exists):

```sh
python3 scripts/collect_facts.py --endpoint http://127.0.0.1:8765 \
  --out /tmp/capital-facts-run-001 --limit 100 --max-pages 1000 \
  --max-response-bytes 4194304 --max-total-bytes 67108864 --timeout 10
python3 -m capital.verify --facts /tmp/capital-facts-run-001
```

| Argument | Requirement / default |
|---|---|
| `--endpoint` | Required exact `http://127.0.0.1:PORT`, port 1..65535, optional trailing `/`; no credentials, query, fragment, alternate address spelling or path. |
| `--out` | Required new artifact directory, existing parent, outside the checkout and detectable workspace ancestry (`workspace.json` / `workspace.json.lock`). Existing files, directories and symlinks are refused. |
| `--limit` | Page rows, integer 1..500; default 100. Fixed for the entire collection. |
| `--max-pages` | Positive page count bound; default 1000. Checked before another facts request. |
| `--max-response-bytes` | Positive response body byte bound; default 4194304, including bootstrap/error bodies. |
| `--max-total-bytes` | Positive aggregate response body byte bound; default 67108864, including bootstrap/error bodies. |
| `--timeout` | Finite positive seconds per request; default 10. Monotonic deadline covers connecting, headers and body, including slow delivery. |

These are technical resource controls. Direct `http.client` connections ignore
proxy environment variables. The client sends the exact loopback Host and
`Connection: close`; every redirect is refused, including same-origin redirects.
Responses require one unsigned Content-Length, no Transfer-Encoding or
Content-Encoding, and a closed connection after exactly the declared bytes.
Only HTTP 200 with JSON content type is accepted. Header parsing also retains
stdlib line/count bounds. Non-200 diagnostics expose only the status (for example
`HTTP_409` or `HTTP_503`), never the bootstrap or server error body.

One `GET /api/state` supplies a fixed instance and synthetic token held in memory;
subsequent `GET /api/export/facts` requests carry that session, limit and exactly
the preceding `next_cursor` as `after`. The client checks strict JSON, canonical
bytes, labels, schema, cut identity, hashes, chaining and contiguous progress
before saving each page or following a cursor. Token-bearing pages are refused.
`next_cursor: null` ends fetching; `capital.facts.verify_dir(out)` then gates
completion, including replay/link checks and built-in-only fixture validation
(`FIXTURES_MISMATCH` remains a refusal).

Artifacts use a private directory (0700) and exclusive private files (0600):

```text
capital-facts-run-001/
  page-00000000.json    # exact response bytes, no added newline
  page-00000001.json
  COMPLETE.json        # only after offline verification succeeds
```

`COMPLETE.json` has format `KIX_CAPITAL_FACTS_COLLECTION_V1`, status
`VERIFIED_COMPLETE`, ordered `pages: [{name, bytes, sha256}]`, `page_bytes_total`,
and the existing `verification` report. It also carries `label: SIMULATED`,
`source_cut: NOT_BOUND`, `authentication: NOT_BOUND`,
`stage7_authenticated_export: false`, and `funds_executed: false`.
A flushed/fsynced `.COMPLETE.tmp` is atomically linked to the completion name
without replacement. Successful publication is the commit point; a cleanup
failure may leave the temporary link. This is local bookkeeping, without a
stage-5 crash durability guarantee. Later use requires offline re-verification;
the marker alone cannot detect subsequent corruption or consistent replacement.

Exit codes: **0** verified completion published; **1** collection, transport,
storage or verification failure; **2** invalid arguments. A failure before
publication leaves no completion marker, though accepted or partially written
pages and a temporary marker may remain. Never interpret that directory as a
completed collector export, even if its pages happen to pass a separate verifier.
There is no resume, retry, session refresh, cursor reset, background polling,
command submission, snapshot retention, signing change or authentication claim.
On `CUT_MOVED`, `SESSION_CHANGED`, storage-health refusal, timeout, malformed
response or any other failure, investigate and explicitly invoke collection with
a different new directory. The source service, journals and workspace files are
read-only inputs. No workspace import is provided.
## N5-sim disposable shared-source journey

`python3 scripts/sim_journeys.py --journey N5-sim --check` checks the deterministic
`tests/golden/journey_n5_sim.json` pin; the full `--check` includes it in the existing
nine-stage ladder's `integrated-journeys` stage (ten Capital-local journeys).
Two separate `ScenarioReplaySource` / `PinnedFsmProducer` / loopback server books
exercise slice recourse before advance recovery and the reverse. Existing HTTP
commands open slices, record refund-driven impairment, default the synthetic
advance and post against same-beneficiary settlement cash. A holder is served and
resolved first; its deduction remains in both lanes. Conservation is calculated
from settlement observations, opening baselines and accepted journal entries,
independently of production availability helpers. GET original receipts and
manifest overlay entries correlate every accepted command. Stale quotes, active
slice reuse, source overruns and seven agent command refusals preserve both
journals, receipt collections, reservations, fixture digest and state digests.

Only settlement events run out of band, explicitly labelled
`SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT` / `DISPOSABLE_BOOK_ONLY`. This changing
source is discarded after each ordering; workspace fixtures remain immutable
`READ_ONLY_FIXTURE`. There is no persistence claim for changing sources. Slice
entries are `SIMULATED` / `SHADOW_NOT_APPLIED`; recovery entries are simulated
recorded postings with `funds_executed: false`. Synthetic approver labels provide
no authentication. `integrated: false`, `qualification_claimed: false`, reserve
`NOT_BOUND`, and all applicable false execution flags remain in the evidence.
No provider, new allocation policy, multi-payee model or upstream change is added.

### slice-registry-desk

The read-only panel at `/#desk` consumes the existing listing/optional quote
contract; it adds no route, permission, persistence, calculation or command.
`projection:read` permits organizer/auditor inspection; denied roles make no
registry requests. Selection reads the returned row, since there is no per-slice
detail endpoint. Exact case `claim_id`/`settlement_id` equality supplies evidence
links only, never authenticated ownership.

For quote inspection send `quote_claim_id`, `quote_payee_label`, `expected_days`
together, with an explicitly entered non-negative integer day assumption.
`URLSearchParams` encodes them. This endpoint rejects `instance_id`; the normal
local session token header is used. Render ordered `registry_check.codes`,
`free_face_krw`, `admissible_face_max_krw` and `capacity` exactly as returned.
The panel exposes missing-input/NOT_BOUND/inconsistent responses, false execution
flags and `SIMULATION_ONLY_NOT_OFFERED_V1`; it does not compute a financial total.

The listing does not contain an instance ID or aggregate digest. The panel
brackets it with `/api/overlay` GETs, requiring the captured session's instance
and F04 digest, equal overlay digests and logical days, and a matching listing
day when BOUND. Superseded requests are discarded. This can detect observed local
changes, but it is not an atomic cross-endpoint snapshot; changes after the last
read remain possible. Input edits, refresh start (before state GET), role changes
and desk exit invalidate quotes synchronously. Errors never restore prior
results as current. A stale session requires an explicit page reload (the panel exposes a reload
button) and reinspection; the existing refresh retains its token and can still
be rejected after a restart;
no panel command, silent role downgrade or command retry is performed.
### risk-scenario-desk · SIMULATED_WHATIF

The read-only `#risk-comparison` UI lists the four existing named risk scenarios and
shows server-calculated risk and covenant results beside an explicitly captured
portfolio snapshot. Organizer and auditor require `projection:read`; observer and
agent issue no restricted comparison reads. All comparison requests are GETs.
Selection retains the captured baseline. Both `baseline_risk_digest` and
`baseline_covenant_digest` must match non-null snapshot component digests, with a
complete snapshot and matching captured cut. Stale results disappear and require
explicit Capture / refresh comparison; there is no polling or automatic refresh.
NOT_BOUND / unevaluated reasons survive without numeric result tables or apply
controls. Results remain SYNTHETIC_UNADOPTED; source authentication and reserve
funding are NOT_BOUND. No scenarios, financial terms, policy editing, execution,
cashflow desk or slice servicing are added.
See the risk-scenario-desk keyboard walkthrough in docs/OPERATOR_HANDBOOK_KO.md,
`tests/test_risk_scenario_desk.py` and `tests/browser/risk-scenario-desk.spec.cjs`.
- `GET /api/risk/shared-caps`: exact route, no query parameters (unexpected
  parameters: `400 INVALID_ARGUMENTS`). `projection:read` permits organizer,
  auditor and the existing default-organizer GET behavior; observer / agent
  receive `403 ROLE_FORBIDDEN` before query validation. Response format is
  `KIX_CAPITAL_SHARED_CAPS_V1`, with strict `BOUND` / `NOT_BOUND` alternatives
  in `capital/contract/facade-v1.json`. No session query is required.

Shared-cap rows are sorted by `beneficiary_role` across advances and all registry
states, including terminal slices. Portfolio totals reconcile with those rows.
`advance_principal_krw` sums F04 `outstanding_exposure`, including defaults;
`counted_slice_face_krw` uses `slices.observation()` and `slices.exposures()`:
OPEN and IMPAIRED count outstanding face after service and recourse, floored at
zero; PROPOSED, RESOLVED and VOID count zero. Borrowing-base encumbrance is a
separate measure and does not replace slice exposure. The sum is
`combined_policy_exposure_krw`, explicitly labeled
`CONSERVATIVE_SLICE_FACE_POLICY_MEASURE`: a conservative policy measure, distinct
from purchase price, accounting exposure and cash. `/api/risk` stays advance-only.
Recorded `SIMULATED` / `UNVERIFIED_ASSERTED` provider captures participate in the
overlay and input digests but do not reduce advance principal or counted slice
face. Candidate loss allowances do not net against this policy exposure.
Reading either projection preserves the workspace, receipts and both journals.
`cap_ref` names the existing `beneficiary_aggregate_cap_krw` or
`portfolio_cap_krw`; `remaining_capacity_krw = cap_krw - combined_policy_exposure_krw`
is signed, `utilization_permille = combined_policy_exposure_krw * 1000 // cap_krw`,
and `cap_check` passes at equality and fails above the cap. A bound empty book has
no beneficiary rows and a zero-exposure portfolio row. Headroom grants no draw
authority; admission, U4 and other enforcement remain unchanged.

Every response and aggregate row retains `slices.labels()`, including `SIMULATED`,
`SHADOW_NOT_APPLIED` mode/application, `SIMULATION_ONLY_NOT_OFFERED_V1`,
`title_transferred:false`, `legal_effect:NOT_ASSESSED`, `policy_adopted:false` and
`funds_executed:false`. The envelope has `read_only:true`, `workspace_mutated`,
`write_authorized`, `applied`, `enforced` all false and
`authenticated_source_cut:NOT_BOUND`. This is an in-process diagnostic cut.
Only the pinned producer, immutable FixtureViews and captured decision-note terms
are supported. Storage damage, unavailable or inconsistent policy, or unsupported
adapters produce `NOT_BOUND`, ordered reason codes and null `beneficiaries` /
`portfolio`; available cut digests remain diagnostic. No capacity is fabricated.

The `cut` includes `sim_day`, producer `state_digest`, existing
`overlay_state_digest`, `fixtures_digest` (fixture rows), `policy_inputs_digest`
and `inputs_digest`. SHA256 recipes use canonical JSON (sorted keys, compact
separators, ASCII). Policy inputs hash `{format:KIX_CAPITAL_SHARED_CAPS_V1,
version:1, underwriting:<FrozenInputs.policy>, slice_policy:<effective cached policy>}`;
underwriting includes adopted terms, version, status, bounds and frozen assumptions.
Inputs hash `{format, version:1, cut:<all cut fields except inputs_digest>,
fixtures:<captured rows/profiles/beneficiaries/projection_ids>, case_fixtures,
overlay_entries}`. Captured policy includes the registry policy digest and effective
caps/mappings. Paths, tokens, session identity, receipt telemetry and timestamps
are excluded. Changing any effective input changes the cut digests. Repeated
reads write no workspace file, receipt or journal. No historical migration, new
limit, reserve posting or lifecycle UI is provided.
## Fake port composition

`tests/test_port_composition.py` runs with Python stdlib and repository-local
fixtures only; neither Protocol nor Commerce checkouts are required. Each
scenario constructs an owned `LOCAL_FAKE_GATE` with
`make_preflighted_fake_producer`, injects it and a fixed-clock
`FakeIdpAuthorizer` into the real Capital facade, binds only `127.0.0.1` on
ephemeral ports, and shuts down both servers. Memory storage is used.

The preflight checks the committed compatibility bundle before constructing the
producer or starting the gate. A tuple or referenced-byte mismatch raises
`PreflightRejected`. A match reports byte agreement `MATCHED`, profile
`BOOTSTRAP`, semantic consumption `HOLD` and adoption `NOT_BOUND`.

`GET /api/state` supplies the bootstrap local token. `POST /api/session` sends
that token, a synthetic bearer token, and its matching role in the JSON body.
Only session binding validates the fake bearer: expired and wrong-audience
tokens return `401 IDP_TOKEN_INVALID`, and a claim/body role mismatch returns
`403 ROLE_MISMATCH`, without issuing a role token or submitting a producer
command. Later requests use the issued loopback token. Role-header mismatches
and read-only-role commands are denied before producer submission. Bootstrap
organizer access remains available; no command-time bearer validation, expiry
revocation or production authentication is claimed.

The suite executes the existing F04 lifecycle vector over HTTP and checks
organizer receipt provenance, operation lookup, one gate submission per command,
and `{operationId, actor, action, body}` mapping with matching nested operation
IDs. `actor` remains unauthenticated. Bound auditor and observer reads and agent
denials follow the permission catalog; allowed catalog responses agree and
contain no tokens. Reads leave canonical state, journal, receipts, case mappings,
overlay entries and saved business state unchanged.

The existing hostile-reply corpus is replayed through this composition, including
its pinned timeout/delay values and intentional direct-gate conflict POST.
Gate 5xx returns `502 GATE_FAILED`; malformed JSON returns `502 INVALID_JSON`.
Drop-before, drop-after and timeout return HTTP 200 `UNKNOWN` with
`retry_authorized: false`. Each command is submitted once. Malformed, drop-after
and timeout cases can leave an accepted gate receipt while facade lookup stays
`UNKNOWN`; repeated reads neither reconcile that result nor resend the command.
Accepted and domain-rejected replays keep their first result after later state
changes and return `transport_duplicate: true` without another submission.
Conflicting bodies preserve the original receipts and journal.

With valid draw and existing decision-note terms setup, principal-bearing overlay
`post_repayment` retains `409 REPAYMENT_PRODUCER_UNSUPPORTED`. Facts export
retains `503 COHERENT_SNAPSHOT_UNSUPPORTED`; portfolio snapshot returns
`INCOMPLETE` with `GATE_FAKE_UNSUPPORTED`. These paths neither replace the HTTP
producer nor construct an in-process fallback, and do not mutate business state.

This suite provides local `CLAIM_CONFORMANCE` evidence only. `LOCAL_FAKE_IDP`
and `LOCAL_FAKE_GATE` are SIMULATED adapters over READ_ONLY_FIXTURE inputs.
Identity, authentication and producer adoption remain `NOT_BOUND`;
`semantic_conformance` and `funds_executed` stay false on their existing surfaces.
It does not qualify upstream semantics, remote identity, SDK adoption, distributed
durability or HTTP-producer overlay repayment support.
## Offline observation triage (SIMULATED)

`python3 scripts/observation_triage.py --input tests/vectors/observation_triage/input.json`
accepts exactly one explicit local regular file. It never reads an implicit workspace,
fetches a URL, accepts an output path, posts captures, resolves conflicts, authenticates
providers, records financial facts or retains new state. CAP-14/CAP-16 remain NOT_BOUND.

Input has exactly `format: KIX_CAPITAL_OBSERVATION_TRIAGE_INPUT_V1`,
`label: SIMULATED`, `facts: [...]`, `bindings: [...]`. Both lists are required and
may be empty. Facts use the exact `capital.observation.normalize` schema including
`provenance: SYNTHETIC_FIXTURE`; bindings have the four scope fields (`provider`,
`account`, `environment`, `profile_version`) plus `operation`, `payment_key`, `order_id`.
Contradictory bindings for a scoped operation are rejected. Equal repeated bindings
are allowed. No timezone is inferred; null offsets remain null.

Limits are 262,144 input bytes (also applied to canonical API input), 256 facts,
256 bindings, 4,096 characters per string and nesting depth eight, root at depth one.
These are diagnostic resource bounds, not recorded-financial-fact limits. The reader
consumes at most the byte limit plus one; non-regular files, duplicate JSON keys at
any depth, invalid UTF-8, BOM/NUL, nonstandard constants, floats, lone surrogates,
excess nesting, numeric-parser failures and invalid shapes fail before calling fold.
Errors on stderr are JSON with stable `error_code`, `label: SIMULATED`, `applied: false`
and `funds_executed: false`. Exits: 0 report completed (including conflict/unmatched),
1 `INVALID_INPUT` (including read failures), 2 `ARGUMENT_ERROR`,
3 `ADAPTER_CONTRACT_ERROR` or `INTERNAL_ERROR`. Serialization completes before stdout
is written. Output has sorted object keys, compact separators, UTF-8 and one newline.

`capital.observation_triage.triage(facts, *, bindings, observation_port=None)` defaults
to `LocalFakeObservation`, validates and detaches inputs, calls fold exactly once and
rejects output inconsistent with the pinned local fold contract, including safety
labels, event identity, digests, binding statuses, duplicate/conflict indices and order.
The report format is `KIX_CAPITAL_OBSERVATION_TRIAGE_V1` with `label: SIMULATED`,
`applied: false`, `funds_executed: false`, `applied_effects: []`,
`binding_status: NOT_BOUND`, `semantic_conformance: false` and the existing
`LOCAL_SYNTHETIC_JSON_SHA256_V1` identity profile.

Groups follow first encounter and carry event identity, scoped key, fold status,
separate first-variant fold binding status, delivery indices, comparison-only
`reference_delivery_index`, stable reason codes/text, variants and conflicts.
Every distinct normalized variant retains its digest and delivery indices, in
first-encounter order. Each has a scoped-operation lookup, supplied binding (or null),
status, explanation and payment/order mismatches. Every fold conflict, including a
repeated conflicting variant, retains the delivery index and ordered
`{field, reference_value, incoming_value}` differences in normalization field order.
The first content is solely a comparison reference; no authoritative winner is chosen.
A group stays CONFLICT even after an identical redelivery of the reference content.

Top-level `deliveries` retains exact input order and all supplied transmission
references. Each entry identifies its group and variant and preserves fold classification
FIRST/DUPLICATE/CONFLICT. Reasons distinguish first observation, identical redelivery,
changed transmission metadata and content conflict. `redelivery_reason_code` and
`redelivery_explanation` additionally describe repeated conflicting variants without
changing their CONFLICT fold classification. A reference-equal delivery may be classified
DUPLICATE while its group remains CONFLICT. No transmission array is sorted.

Investigation workflow: run the pinned example; follow delivery indices into groups;
compare conflict fields against the comparison reference; inspect each variant's
binding explanation; retain all unresolved variants. A MATCHED_FIXTURE label only
means equality with an explicitly supplied synthetic binding. The diagnostic does
not authorize or apply any financial operation. Named vectors in
`tests/vectors/observation_triage/` are checked read-only with
`python3 scripts/observation_triage_vectors.py --check`.

## Offline event stress CLI

`python3 scripts/event_stress.py --workspace DIR --spec events.json` is an offline
stdlib entry point, without a new HTTP route. The `CAPITAL_EVENT_STRESS_V1` request
contains `events` (`event_id`, nonempty `claim_refs` with exact `claim_id`,
`trade_id`, `currency`) and independent `scenarios` (`scenario_id`, `event_id`,
`kind=ADDITIONAL_OPEN_REFUND_KRW`, nonnegative integer
`additional_open_refund_krw`). See README for a runnable request shape.

One workspace byte capture is audited, hashed and restored through the existing
read-only in-memory helper; a lock-protected `FrozenInputs` cut detaches all
calculations. No filesystem locks, source mutations, postings or commands are
issued. Event definitions, scenarios and member identities are canonically sorted.
Duplicate/unknown/ambiguous memberships (including unselected events), malformed
requests, and capacity overflow reject atomically. Invalid JSON encodings and
non-integer shock amounts reject before calculation.

`capital.event_stress.report_workspace(directory, request_bytes)` emits
`KIX_CAPITAL_EVENT_STRESS_REPORT_V1`; `evaluate_detached(frozen, request_bytes)`
is a pure local test/evaluation seam and does not assert an audit. Baseline and
scenario rows include claim/refund/payee/rate/rounding witnesses, allocated drawn
advance base/headroom/breach metrics, unique-claim eligible face, unique-advance
exposure, event/portfolio deltas, and coverage. Unfinanced fixture claims stay in
eligibility coverage without an invented rate. Shared collateral gets no guessed
allocation. Unsupported dependent values and deltas are null. Baseline non-margin
risk folds are retained unchanged; their existing relative-shock table is excluded.

Exit 0: COMPLETE, including computed hypothetical breaches. Exit 1: REJECTED,
UNAVAILABLE or PARTIAL; exit 2: argument misuse. Rejections contain diagnostics
without financial results or scenario digests. All reports label SIMULATED,
provisional=true, applied=false, funds_executed=false, workspace_mutated=false,
production NOT_AUTHORIZED. Digests identify captured inputs and current loaded
policies; historical policy authentication remains NOT_BOUND. No scenario search,
optimization, financial execution, or rights verification is introduced.

## Local upstream re-pin evidence

`scripts/upstream_repin_check.py` is a stdlib, read-only local checker. All
reports are SIMULATED / provisional and set `repin_performed:false`. Standalone
`--check --root ROOT` consumes that root's adopted re-pin policy and checks its
HOLD inventory. Comparison requires explicit `--baseline`, `--candidate` and
`--evidence`; baseline policy is authoritative. The checkout running the checker
supplies trusted parsers, AST inspection and the technical registry. Candidate
code and evidence commands are never executed, nor is anything fetched.

Candidate policy may retain the historical inventory or change only declared
inventory SHAs to match movement records. Other edits to the eight entries
(including status, scope, classes, cardinality and evidence obligations) fail.
Separate governance review is needed for unsupported inventory/policy changes.
No hash equality expands binding to unrelated tables. Contract-invariants
registration remains the separate `upstream-repin-inventory-contract-invariants`
follow-up, `PENDING_NOTE_REGISTRATION`.

Inputs are directories, not Git refs. Caller-selected `baseline_id` and
`candidate_id` identify snapshots; neither is authenticated. Content digests
bind those labels to bytes: SHA256 of UTF-8 compact, sorted-key JSON mapping
normalized relative paths to file SHA256, with JSON ASCII escaping (`ensure_ascii=True`). The inventory includes every regular
file recursively under `capital/`, `scripts/`, `tests/`, `docs/`, and optional
`source_material/`, plus existing root `README.md`, `AGENTS.md`, `package.json`,
`package-lock.json`, `pyproject.toml`, `playwright.config.cjs`. Excluded components
are `__pycache__`, `.pytest_cache`, `node_modules`, `test-results`,
`playwright-report`, and `.pyc`/`.pyo` files. Build outputs, Git metadata and
external evidence/logs are outside the inventory. Symlinks, escaping paths,
duplicate JSON keys and non-normalized paths are rejected. Evidence and logs
must be outside both source snapshots to avoid self-referential hashes.

Evidence schema (`capital-upstream-repin-evidence-v1`):

```json
{
  "schema": "capital-upstream-repin-evidence-v1",
  "baseline_id": "SIMULATED caller-selected baseline",
  "candidate_id": "SIMULATED caller-selected candidate",
  "baseline_digest": "<content SHA256>",
  "candidate_digest": "<content SHA256>",
  "policy_digests": {"baseline": "<note SHA256>", "candidate": "<note SHA256>"},
  "changes": [{
    "surface": "vendor_pin or ai_draft_pin",
    "old_sha": "<full baseline SHA>", "new_sha": "<full proposed SHA>",
    "trigger": "<one of baseline policy triggers>",
    "acceptance_basis": "<specific review basis>", "decision_maker": "<attribution>",
    "consumer_impact": "<affected consumers>",
    "compatibility_authority_analysis": "<compatibility and authority effects>",
    "rollback": "<atomic verified rollback procedure>",
    "artifacts": [{
      "path": "<candidate-relative file>", "role": "<required_evidence role>",
      "digest": "<file SHA256>", "method": "generator",
      "procedure": "<regeneration procedure>", "result": "UNCHANGED_REGENERATED"
    }],
    "validation": [{
      "check_id": "<registered command ID>", "argv": ["python3", "<script>", "<args>"],
      "candidate_id": "SIMULATED caller-selected candidate",
      "candidate_digest": "<content SHA256>", "exit_code": 0, "result": "PASS",
      "logs": [{"path": "<relative to evidence directory>", "digest": "<log SHA256>"}]
    }]
  }],
  "research_corrections": []
}
```

This template uses placeholders and is not valid completed evidence. Use the
Python API `load_policy`, `inspect_snapshot`, `required_evidence`,
`compare_snapshots` to enumerate the required paths/roles and exact argv. Only
`python3` is accepted as the normalized Python executable in records. Packaged
smoke argv uses `build/acceptance-dist/capital-<candidate version>.pyz`, derived
statically from candidate `capital/__init__.py`. Logs are UTF-8 and hash checked.
Failed/skipped or contradictory records do not satisfy validation. Citation logs
must show `CLAIM_DRIFT verified=N total=N` for the affected table, and local
source headings/needles are inspected without running the candidate checker.

Artifacts use `REGENERATED`, `UNCHANGED_REGENERATED`, or `SOURCE_INSPECTED`.
Unchanged outputs still require procedure/result evidence. `method:manual`
requires `claim_evidence` rows (`claim_id`, `source_path`, `source_digest`,
`explanation`) and `independent_expectations` rows (`claim_id`, `expected`,
`rationale`); for hand-maintained tables, producer checks and their test vectors, both lists must cover every claim of the corresponding table, without duplicate IDs. Source paths must match that claim and independent expectations must agree with the table. These surfaces require manual reconstruction evidence because they have no registered generator. Evidence claims
are review material; their execution, independence and authority cannot be
authenticated by this checker.

| Movement | Required artifact closure |
|---|---|
| Either | Each policy-bound table with embedded check vectors (including CE1 input/expected), its implementation/checker and focused tests; all existing manifest/pack vectors and goldens; receipt/export/pack producers; README, handbook, integration, validation, requirements, seams/releases, decision bindings and docs-surface registry |
| Vendor | All four vendor-bound tables, manifest and 69 vendor files, original source copies, finance vectors |
| Citation | Agent table/implementation/test vectors, agent-bearing demo/journey goldens, receipt/export/pack evidence |

The conservative shared golden set covers all existing goldens. Minimum
artifact membership is the union of baseline and candidate paths, so deleting
a required output cannot remove an obligation. Evidence may add artifacts but
cannot remove the registered minimum. Original source files are copied to
`source_material/<surface>/<source_doc>`; vendor sources also use manifest
`source_prefix` and file paths. These are read-only inputs, honestly labelled if
synthetic. Source/vendor bytes must match. No upstream checkout is modified.

| Movement | Required command results (cumulative) |
|---|---|
| Either | Decision ledger/bindings, focused binding tests, full unittest discovery, docs-surface, focused re-pin tests, manifest/pack vectors; affected citation checks against explicit local sources |
| Vendor | upstream/FSM/read-model/CE1 scripts with `--execute`, their focused tests, finance vectors; all nine acceptance stages |
| Citation | agent script with `--execute`, focused tests; acceptance unit, upstream-claims, browser, packaged-smoke, seeded-demo, integrated-journeys; storage/vendor/node stages when those inputs change |

Every command in each required acceptance stage is required, including seven
upstream-claims commands, two unit commands, two storage commands when required,
and both build and smoke results. Stage summaries alone do not satisfy this
contract. Registry agreement is tested against trusted `scripts/acceptance.py`.
These are completeness obligations, not commands run by the checker.

Research provenance is reported separately with original note path/digest and
`bases`/`기준:` source lines and SHA-bearing 기준 table rows. A correction requires a `research_corrections` row
with `path`, ISO `date`, `reason`, `replacement_basis`, `original_digest`,
`original_provenance`; deletion of historical notes is not accepted as a
correction. The original provenance is retained in the comparison report.
Ordinary note validation and the whole candidate binding fence still apply.

Reports contain sorted findings, classifications, inspected hashes, separate
research changes, missing artifact paths and missing validation IDs. Exit 0
means `HOLD` or `EVIDENCE_COMPLETE` (completeness for review only); exit 1 means
findings/invalid input; exit 2 means argument misuse. Approval, adoption and
receipt authentication stay `NOT_BOUND`: the checker does not authenticate an
adoption receipt or prove same-PR membership, regeneration execution, actual
upstream source identity, or professional legal/tax review. Historical results
are never substituted for candidate-bound evidence. Failed validation never
causes an automatic pin switch; current pins remain unchanged by this node.

## servicing-deadline-agenda

`python3 -m capital.servicing_calendar --workspace DIR` prints a canonical
`KIX_CAPITAL_SERVICING_CALENDAR_V1` JSON object. Add `--html` for a standalone
Korean page grouped by logical day. Both formats go to stdout. Save any files
outside the input directory. There is no live route, scheduler, notification,
monetary projection, ranking or command interface.

The [provisional servicing calendar](decisions/CAPITAL_SERVICING_CALENDAR.md)
defines the six boundaries and their order. `report_workspace(directory)`
captures `workspace.json` once. `report_bytes(raw, horizon_days=...)` audits
those bytes, restores the same capture in memory and folds the overlay in
journal order. The two reads of policy use the same installed note bytes.
`source` identifies the workspace, payload, F04 state, overlay fold, journal
positions, clock, terms binding and current local policy hashes. Historical
policy authentication remains `NOT_BOUND`. The source is never locked or
written. `render_report(report)` reads only the resulting object.

Each row in `events` carries `kind`, `advance_id`, `phase`, `sim_day`, `anchor`,
`window`, `date_basis`, `meaning`, `condition`, `exclusive` and `reason`.
Journal and overlay indexes are zero-based. An overlay's
`after_journal_index` counts preceding F04 entries. A date can be `RECORDED`
or `POLICY_FROM_RECORDS`. A `RECORDED_BOUNDARY` reports an assigned day,
a `CONDITIONAL_BOUNDARY` names the remaining predicate and an
`EFFECTIVE_BOUNDARY` reflects the replayed cut. The report and rows carry
`SIMULATED`, `provisional=true` and `execution_authorized=false`.

| Kind | Evidence and interpretation |
| --- | --- |
| `CURE_DEADLINE` | Last qualifying day of the open call, inclusive. Use the recorded deadline or the call day plus the adopted cure window. A recorded cure retires it. |
| `MATURITY` | Use the recorded schedule, including any recorded extension. Otherwise use the accepted draw's clock position and standard tenor. In a complete history a draw before the first clock advance starts on day zero. Established acceleration takes the earlier of maturity and the missed cure deadline or operator-recorded event day. |
| `DEFAULT_INTEREST_FROM` | First possible late-interest day, maturity plus one, while principal remains and accrual is open. |
| `DEFAULT_ELIGIBLE` | First day after maturity and the full grace period. A paid-off or defaulted advance has no open default opportunity. |
| `INTEREST_STOP` | First excluded day. Use the earliest applicable endpoint. F04 close and default are mutually exclusive. A payoff awaits a separately dated close. On the default path the cutoff is the writeoff eligibility day, even if posting is later. |
| `WRITEOFF_ELIGIBLE` | The validated `default_anchor` links the accepted default to its day and writeoff wait. The recorded eligibility day must agree with those inputs. Positive effective principal, waterfall evidence and authority are separate requirements. Posting retires the opportunity. |

For example, an unresolved call due on day 25 can rebase maturity to 25
when acceleration is recorded on day 26. Eligibility on day 36 supplies
no default date. A default recorded on day 42 with a 90-day wait establishes
day 132 for both the exclusive cutoff and inclusive writeoff gate. A later
recovery creates no new date. No rollup estimate enters this calculation.

`--horizon-days H` (alias `--horizon`) takes one integer from 0 through 366,
default 30. Include both `sim_day` and `end_sim_day`. An earlier outstanding
maturity or still-open eligibility gate appears once as `OPEN_AT_START`.
Past interest stops never carry forward. Sort by original day, catalog order,
advance ID and source identity. The cutoff precedes the writeoff gate on a
shared day. Unavailable rows sort last by the same remaining keys. The first
128 qualifying rows across the entire book are returned. Always inspect
`truncated` and the exact `omitted_count`, even on a zero-day query.

Missing dates have `sim_day=null`, `UNAVAILABLE` on both axes and an explicit
reason. Expected `DEFAULT_NOT_RECORDED` and `CLOSE_NOT_RECORDED` rows can occur
in a `COMPLETE` report. `DEFAULT_DAY_UNKNOWN`, `CLOSE_DAY_UNKNOWN`,
`DRAW_DAY_UNKNOWN`, `ANCHOR_CONFLICT` or `TERMS_UNAVAILABLE` give
`INCOMPLETE` and preserve independent rows. A close needs a clock record in
force at its own journal position. Neither payoff nor a later clock dates it.
A legacy envelope without an overlay has no recorded horizon and returns
`UNAVAILABLE` with `CLOCK_DAY_UNKNOWN`. That result, `AUDIT_FAILED`,
`NOT_BOUND` for an unusable calendar decision and `INVALID_QUERY` all have
`events=null`. An empty list means no qualifying rows. Exit 0 means
`COMPLETE`, exit 1 reports other statuses and exit 2 signals argument misuse.

## vintage-servicing-report

`python3 -m capital.vintage --workspace DIR` implements the provisional
[draw-cohort decision](decisions/CAPITAL_VINTAGE_METRICS.md).
`capital.vintage.report_workspace(directory)` captures `workspace.json` once,
passes the bytes to `audit.audit_workspace_bytes`, restores those same bytes in
memory and folds the overlay. The CLI prints one canonical
`CAPITAL-VINTAGE-METRICS-V1` JSON object. It takes no lock, issues no commands
and writes no source files. There is no live route.

The workspace SHA-256 identifies the single `snapshot_ref`. The optional
`--cohort-start-sim-day` defaults to 0 and accepts nonnegative multiples of
30. The optional `--cohort-count` defaults to the decision maximum of 12
and accepts 1 through 12. All requested half-open intervals appear, including
empty ones. An interval is `OPEN_COHORT` until its exclusive end.
The report checks the entire cut before range selection. More than 10,000
accepted draws or 100,000 records across both journals triggers
`REPORT_LIMIT_EXCEEDED` without truncation. Existing workspace limits still
apply during audit.

`source` carries the audit checks, workspace, payload, F04 state, overlay
section and fold hashes, simulation day and both end positions as prefix
lengths. Evidence indexes are zero-based. `current_local_policy_sha256`
identifies the installed decision inputs used for this read. These local
hashes do not authenticate past policies or external observations.

* `inventory` counts each accepted draw operation once. F04 permits one draw
  per advance. A commitment alone contributes nothing. A linked interest
  posting's `draw_day` or extension's `draw_sim_day` supplies timing. The
  journal prefix and clock check the stamp but cannot supply an absent day.
  `unassigned` discloses `UNASSIGNED_DRAW_DAY` counts, principal and servicing
  outside all dated denominators. `outside_range` lists dated draws omitted by
  the query. A future draw invalidates the cut.
* Each cohort retains original principal and draw count through closure,
  default and write-off. F04 repayments reduce principal once. Overlay payment
  rows preserve their split and F04 links. The unapplied amount is the final
  held balance. Pre-write-off recovery uses the recorded split. Only its
  principal component adds to serviced principal. Later receipts reduce the
  residual claim, with allocation null and `UNALLOCATED_BY_POLICY`.
* Subtract accepted F04 repayments, allocated recovery principal and principal
  written off per draw. Classify the remaining principal by days past recorded
  effective maturity, including extensions and accelerations. The disjoint
  bands are current, 1–29, 30–59, 60–89 and 90+. An accepted default command
  alone establishes default incidence. Full repayment alone cannot prove close.
* Each metric has eligible, complete and incomplete draw counts, known
  subtotals and reason codes. The seven monetary shares use original principal.
  Default incidence uses all originating draws. Ratios keep exact integer
  components and a half-up two-decimal percent string. With
  `INCOMPLETE_EVIDENCE` or `ZERO_DENOMINATOR`, the value is null and any known
  side remains visible. An unavailable terms binding leaves dependent amounts
  `NOT_BOUND`. A complete empty stream contributes zero.

Exit 0 means `COMPLETE`. Exit 1 covers incomplete evidence, unavailable
policy, invalid ranges and failed audit or reconciliation. A failed audit
emits no cohorts. CLI syntax errors exit 2. The report is `SIMULATED`,
`DESCRIPTIVE_ONLY`, `PROVISIONAL_PRODUCT_DECISION` and production
`NOT_AUTHORIZED`. It establishes no returns, collection, forecast or accounting
recognition. Legal and tax assumptions remain subject to professional review.
Run `python3 scripts/vintage_vectors.py --check` to reproduce the compact pins
in `tests/vectors/vintage.json`. Only an explicit `--write` refreshes them.

## residual-obligations-report

Offline stdlib API: `capital.residuals.report_workspace(directory) -> dict`;
CLI: `python3 -m capital.residuals --workspace DIR`;
`main(argv=None) -> int`. Read `workspace.json` once, pass those bytes to
`audit.audit_workspace_bytes(raw, workspace=str(directory))`, strict-parse the
same capture with `capital.verify.loads`, restore via `evidence.offline_service`,
require ACTIVE, and close its observability in `finally`. Compose detached
journals via `overlay.fold(entries, len(journal))`; never open `FileWorkspace`,
lock, sign, save or connect. Emit `store.canonical_bytes(report) + b'\n'`.

The exact envelope fields are `format` = `KIX_CAPITAL_RESIDUAL_OBLIGATIONS_V1`,
`label` = `SIMULATED`, `mode` = `READ_ONLY_RESIDUAL_REGISTER`, `status` =
`COMPLETE|INCOMPLETE|AUDIT_FAILED`, `reasons` (strings), `source`, `sections`,
`interpretation` (fixed explanatory string), `authentication`, `actual_payments`,
`legal_collectability` (each `NOT_BOUND`), `funds_executed`, `workspace_mutated`
(both false). `source` has `workspace_sha256`, `payload_sha256`, `state_digest`,
`overlay_state_digest`, `sim_day`, `audit`; unavailable values are null. The
existing audit object is copied verbatim, including path and saved metadata.
Determinism requires identical bytes, supplied path and local audit inputs;
no new clock/session identifier enters output. `sections` is null on audit or
restore failure. Exit 0 for COMPLETE, 1 otherwise, 2 for CLI argument misuse.

| Section / declared population | Independent integer metrics (KRW) / reader |
| --- | --- |
| `closed_unpaid_interest`: all CLOSED advances | `interest_due_krw`, `default_interest_due_krw` / `overlay.advance_gate` |
| `unapplied_cash`: all recorded F04 draws | `unapplied_cash_krw` / repayment fold |
| `defaulted_unwritten`: DEFAULTED without folded write-off | `principal_krw`, `interest_krw`, `default_interest_krw`, `claim_krw` / `recovery.position` |
| `post_writeoff_residual_claims`: folded write-offs | `residual_claim_krw` / `recovery.recovered` |
| `impaired_slice_residuals`: IMPAIRED registry rows | `slice_face_krw`, `recourse_received_krw`, `served_krw`, `outstanding_krw`, `eligible_line_krw`, `shortfall_krw` / registry + `slices.derived` |

Each section has exactly `rows`, `coverage` (`population`, `candidates`, `bound`,
`not_bound`), `totals`, `reconciliation`. Each metric total has exactly
`known_subtotal_krw`, `total_krw` (null if any unknown), `unknown_rows`.
Reconciliation has `matched` (true/false/null) and `checks`, each with `id`,
`status` (`MATCHED|MISMATCH|NOT_CHECKED`), `reason` (string/null). It checks known
rows even in an incomplete section. Independent arithmetic checks entry cash
conservation, posted interest minus payments, default anchor components minus
recoveries, write-off residual minus unique late recoveries, and slice baseline,
recourse, served, eligibility and shortfall formulas. A mismatch makes the
report INCOMPLETE with `RECONCILIATION_FAILED`. No cross-category total is defined.

Each row has exactly `advance_id`, `slice_id`, `claim_id`, `beneficiary_role`,
`payee_label`, `holder_role` (string/null), `lifecycle_status`, `evidence_status`
(`BOUND|NOT_BOUND`), `reasons`, `basis` (`RECORDED_FOLD|LAST_RECORDED_OBSERVATION`),
`amounts` (the section's metrics, integer/null), `fold_values`, `remainders`,
`references`. Rows sort by identity, references by journal/index. Each reference
has exactly `journal` (`F04|OVERLAY`), zero-based `index`, `entry_id`, `kind`,
`after_journal_index`, `sim_day` (last two integer/null). F04 logical dates are
never invented. References resolve into the captured original journals, retaining
all original evidence/quote/source references. Identical overlay IDs use their
first occurrence, matching fold deduplication.

`fold_values` contains detached existing objects or null, with exactly:
`accrual` (overlay advance record: cumulative exact interest, posted integer
interest, accrual days and existing recognition fields), `repayment` (per-advance
paid default/contract interest, principal, unapplied cash and posting count),
`recovery` (`recovery.recovered`: recovered principal, paid interest, written-off
amount, residual claim and write-off day), `position` (`recovery.position`'s four
components), `slice` (registry identity, policy, baseline, status and recourse),
`derived` (`slices.derived`'s served, outstanding, eligibility, encumbrance,
exposure, shortfall and advisory flags), `observation` (recorded bounded slice
witness: `claim_view_sha`, refund face, fixture reclassification flag and mapped
lines with face/outstanding/distributed/recovery_due). These retain their
existing fold schemas; the report does not define substitute financial fields.
`remainders` has `contract_subwon`, `default_subwon` as fraction strings/null,
excluded from integer totals.

Interest requires an actual accrual record. Cash requires a valid folded terms
binding and per-advance accrual or repayment evidence; absence of repayment is
zero recorded cash only within that coverage. Default claims also require their
anchor. Missing evidence yields NOT_BOUND/null, including legacy workspaces;
validated zero rows remain visible. An impaired slice uses the latest
first-occurrence audited slice witness containing its claim; that witness must
contain its payee line and the registry must have its recorded baseline.
Never fall back to an older cut/current fixture or call `derived` with a missing
line. The observation hash and supporting witness reference survive; later
settlement evidence stays NOT_BOUND.

COMPLETE means only the declared recorded population was audited and reconciled.
Terminal FSM status does not establish extinguishment of every obligation.
F04 outstanding exposure is never added to a residual claim for the same
obligation; cash is never netted against other cases; slice shortfall is never
added to outstanding. This reader decides no waiver, cash release, collection,
slice write-off, legal collectability or accounting recognition. It changes no
workspace, persistence format, statement classification or upstream readiness claim.
There is no HTTP route, application navigation, desk, or served-UI change; a
separate read-only offline HTML renderer consumes the existing report.

## exposure-basis-bridge

`python3 -m capital.exposure_bridge --workspace DIR` and
`capital.exposure_bridge.report_workspace(directory)` use Python stdlib to read
one `workspace.json` capture. They audit those bytes with
`audit.audit_workspace_bytes`, parse and restore the same bytes in memory,
require `ACTIVE`, and fold the detached overlay at the captured F04 journal
length. The CLI writes `store.canonical_bytes(report)` followed by a newline.
The `KIX_CAPITAL_EXPOSURE_BRIDGE_V1` envelope is labeled `SIMULATED` and
`READ_ONLY_EXPOSURE_BRIDGE`. `source` contains `workspace_sha256`, the audited
`payload_sha256` and F04 `state_digest`, the folded `overlay_state_digest`,
`terms_note_sha256` for the loaded terms, `sim_day`, and the original `audit`
result. The audit retains its supplied path and saved metadata. Repeated runs
on the same capture, path and local audit inputs produce identical output. The
reader performs no saves or locks.

Rows sort by `advance_id` and carry the F04 `phase`. `fold_values` retains
`f04_exposure_krw`, the recovery `anchor`, `recovered` and `position`, and the
`closed_interest_gate` when applicable. `amounts` contains verified integer KRW
or null. Each check gives its `id`, `expected_krw`, `observed_krw`, `status`
(`MATCHED`, `MISMATCH`, `NOT_CHECKED`), `reason` and supporting `references`.
The row's references collect the case's F04 entries, pertinent overlay entries,
accrual clock ticks and terms binding. Each reference gives `journal`, zero-based original `index`,
`entry_id`, `kind`, and the overlay's `sim_day` and `after_journal_index` (null
for F04). Identical overlay IDs are counted at their first occurrence.

| Basis | Independent entry arithmetic |
| --- | --- |
| `f04_exposure_krw` | The offer amount enters on the accepted draw. Subtract each accepted F04 repay once, including any principal part linked from an overlay repayment. An undrawn offer has zero F04 exposure. |
| `default_anchor_principal_krw` | Reconstruct F04 exposure through the linked default at `after_journal_index - 1`, checking its operation ID and advance. |
| `principal_recovered_krw`, `written_off_principal_krw`, `recovery_principal_krw` | Sum the principal allocations on `POST_DEFAULT` receipts, read principal from the writeoff entry (zero before writeoff), and subtract both from the anchor. Separately compare the sum of the three folded principal components to F04 exposure. |
| `recovery_interest_krw`, `recovery_default_interest_krw`, `recovery_claim_krw` before writeoff | For each interest bucket, subtract repayment and `POST_DEFAULT` recovery allocations from posted deltas. The claim equals remaining principal plus both buckets. |
| `writeoff_opening_claim_krw`, `post_writeoff_residual_claim_krw`, `recovery_claim_krw` after writeoff | Use the strict prefix before the original writeoff index to check the principal written off and the opening claim (that principal plus unpaid posted interest). Subtract every unique later `POST_WRITEOFF` receipt from the undivided claim. Check every stamped running residual and both final folded claim values. The folded interest components describe the recorded cutoff amounts and do not allocate any part of the later residual. |
| `closed_unpaid_interest_krw`, `closed_unpaid_default_interest_krw` | Compare the two `advance_gate` buckets independently with posted deltas less repayment allocations. F04 exposure may be zero with positive unpaid interest. |

For example, 90,000 KRW of default-day F04 principal and 172 KRW of posted
interest give an opening recovery claim of 90,172 KRW. A 1,000 KRW simulated
receipt reduces principal by 828 KRW and the claim to 89,172 KRW. In the
writeoff fixture, 2,198 KRW of default interest posts and a further 100 KRW
receipt pays default interest before writeoff on the same day. The principal
bridge is `90,000 = 89,172 written off + 828 recovered + 0 remaining`. The
opening residual is `89,172 + 2,098 = 91,270`; later receipts of 300 and 700
reduce it to 90,270 KRW. F04 retains the default-day 90,000 KRW throughout.

Recovery is `NOT_APPLICABLE` for advances that never defaulted. A legacy
default with no anchor is `NOT_BOUND` with `DEFAULT_ANCHOR_NOT_BOUND`. Interest
checks compare each posting's draw day to the clock at draw and reconcile its
span and principal to the applicable tick. A tick at F04 journal length `N`
uses accepted F04 entries with indexes below `N`, less principal allocated by
earlier `POST_DEFAULT` recovery entries in overlay order. Interest stops
accruing when the final F04 repayment clears principal. The advance remains
`DRAWN` at zero principal until an explicit close. A manual acceleration
recorded during that interval preserves the interest already accrued. The
bridge checks each manual acceleration against the F04 phase at its journal
position.

An empty posting sequence can verify zero interest when terms and the clock
were bound before draw and no tick required a posting. For defaulted advances
the recorded writeoff eligibility day caps accrual, and the final principal recovery or
actual writeoff can end the required clock sequence. A tick that crosses the
eligibility day must have a posting ending on that day. Missing terms yield
`TERMS_BINDING_NOT_BOUND`.
Missing postings, gaps in the required spans, or a principal mismatch yield
`ACCRUAL_NOT_BOUND`.
The bridge verifies the draw receipt gate against the replayed F04 advance. The
adopted terms matching the recorded version supply the tier, rates, standard
maturity, day-count denominator and minimum days. The bridge applies margin
acceleration to its triggering tick, and manual acceleration and the default
anchor to subsequent ticks. The anchor day and adopted delay determine the
writeoff cutoff. The recovery witness must agree with these terms and events.
The bridge then recalculates the day split and each bucket's cumulative exact
accrual. Each posted delta must equal the difference of successive cumulative
floors. Unavailable terms or draw pricing evidence yield
`TERMS_BINDING_NOT_BOUND`. Inconsistent maturity, rates, witnesses, day splits,
fractions or deltas yield `ACCRUAL_ARITHMETIC_DIFFERS` and leave dependent
checks `NOT_CHECKED`.
Only checks with supporting evidence publish amounts, so
an unsupported interest bucket or writeoff opening cannot publish a claim
based on raw fold defaults. Independently verified principal and other rows
remain available. Portfolio `coverage` reports only `advances`, `complete`
and `incomplete` counts. Use the [residual register](#residual-obligations-report)
for the separate obligation inventory. Authentication, actual payments and
financial recognition are `NOT_BOUND`. Risk measures, COA posting, reserve
funding, statement classification and historical attribution are outside this
report's scope.

| Exit | Result |
| --- | --- |
| 0 | `COMPLETE`. All applicable checks matched on the captured evidence. |
| 1 | `INCOMPLETE` for a mismatch or missing applicable evidence, with per-check results. `AUDIT_FAILED` for failed audit or in-memory restore, with null `rows` and `coverage`. |
| 2 | Argument misuse. |
### Scoped agent case brief

- `POST /api/agent/query_case`: provisional `SIMULATED`, `CAPITAL_LOCAL_EXTENSION`;
  outside upstream five-tool coverage and semantic conformance. Requires
  `agent:query_case` plus an explicit host fixture grant with permission
  `CAPITAL_LOCAL_QUERY_CASE_V1`. Closed request:
  `{"grant_id":"<32 lowercase hex>","subject":{"case_id":"sim-case","beneficiary_id":"fixture-organizer"}}`.
  IDs match `[A-Za-z0-9_-]{1,64}`; query parameters, duplicate JSON members,
  expansions, caller identity and currentness arguments are rejected.
  The closed fourteen-leaf `CAPITAL_CASE_BRIEF_V1` response is specified in
  `docs/decisions/CAPITAL_AGENT_CASE_DISCLOSURE.md` and the local facade schema.
  Claim outstanding copies one uniquely mapped obligation's gross outstanding;
  refund exposure requires explicit bearer attribution (the built-in buyer
  refund is unknown for the organizer). Principal comes from the recovery
  position for an anchored default and from F04 outstanding exposure for an
  advance without an anchored default. An anchor that contradicts the granted
  binding makes the brief unavailable. Successful saves and verified restores
  populate an in-memory index of anchor bindings and principal amounts.
  A query reads one advance from that index without replaying the overlay journal.
  Unknown individual facts are null, known absence is zero. No totals are computed.
  All failures, including boundary/token/parser/permission and projection errors,
  return HTTP 200 with exactly
  `{"status":"UNAVAILABLE","code":"CASE_BRIEF_UNAVAILABLE"}`.
  This exception to shared HTTP errors reveals no failure diagnostics.
  Host-only `issue_agent_case_grant`, `revoke_agent_case_grant` and
  `set_agent_logical_period` helpers are fixture setup, with no HTTP endpoints.
  A grant pins one claim and advance for host identity `sim-agent`;
  this fixture requires case ID = advance ID. Each logical period is distinct
  from sim_day; issuance expires at period + 1. Replacement/revocation advances
  generation. A slot with retained grants cannot restart at generation one
  after counter loss. The current handle must also match. Restart discards
  all grants. HTTP parsing precedes the service
  lock. Grant checks, bounded reads and complete response writing share it with
  host authority changes. The brief uses local decision-note terms and the
  pinned producer backed by immutable FixtureViews with no ownership source.
  SHA256 covers sorted compact UTF-8 JSON excluding only its digest member;
  workspace revisions, handles and clocks are excluded. The route writes no
  metrics, events, receipts, proposals, grants or workspace bytes.

### Operator command reasons in evidence

`operator_reason` context is included verbatim in manifest sections, offline audit `operator_reasons` count/digest, and evidence-pack section hashes. Raw edits fail checksums; invalid resealed context fails restore. A valid unkeyed reseal requires comparison with a previously trusted digest or DEV_ONLY shared-HMAC manifest; it is not remote attestation. The overlay envelope version and folds are unchanged.
### Offline origination review inventory

`capital.origination.report_workspace(directory) -> dict` and
`python3 -m capital.origination --workspace DIR` compose the existing offline
auditor, `evidence.offline_service`, `preview_draw` and `underwrite` readers.
The CLI uses only Python stdlib and emits `store.canonical_bytes(report)` plus
one newline. It opens `workspace.json` once in nonblocking mode, checks that
the opened descriptor is a regular file, and passes the captured bytes to
`audit_workspace_bytes`. A non-regular file yields `AUDIT_FAILED` with
`cases: null` and exit 1. The CLI takes no workspace lock and never repairs or
writes. After a successful audit, strict parsing and in-memory restoration
must yield `workspace_status == ACTIVE`. Observability closes in `finally`.

The report format is `KIX_CAPITAL_ORIGINATION_READINESS_V1`, labelled `SIMULATED`,
with mode `READ_ONLY_ORIGINATION_REVIEW`. `cases` includes exactly the restored
cases where `drawn_exposure == 0` and `terminal is False`, ordered by
`advance_id`. A fully repaid but unclosed case is still drawn and is excluded;
terminal cases are excluded. `OFFERED` is the existing proposed F04 phase.
Each row carries `advance_id`, `fixture_id`, `claim_id`, recorded `phase` and
`amount`, the `fsm_preview`, the `underwriting` record, and `source_references`.
No combined approval score is produced. Underwriting uses the recorded overlay
`sim_day` and synthetic `auditor` evaluation context,
which supplies no authenticated authority. No candidate offers are invented.

`source` binds the supplied workspace path, file name, captured-byte SHA256,
payload SHA256, captured F04 `state_digest`, folded overlay digest, recorded sim
day, fixture digest, vendor manifest pin, audit report and loaded policy
provenance. `restored_state_digest` is the F04 digest that both readers observe.
It can differ from the captured `state_digest` when the audit accepts a capture
from before the Protocol pin update.
`loaded_policy` contains the terms status (including note SHA256), slice policy
and a digest over the loaded parsed terms and slice policy. These describe
current local evidence, not the policy historically in effect when the
workspace was saved: `historical_policy_provenance` and `authentication` remain
`NOT_BOUND`.

`source.references` indexes the complete captured portfolio, including drawn
and terminal cases excluded from inventory. `f04` and `overlay` entries give
zero-based indexes, workspace JSON pointers, operation/overlay IDs and entry
hashes. `fixtures` indexes the loaded built-in fixture views with claim/view
hashes, profile and beneficiary identity. `portfolio` lists every restored
advance with a view hash and its F04 indexes. Row `source_references` names
its supporting `f04_indexes` and `fixture_index`; `portfolio_indexes` and
`overlay_indexes` deliberately cite the entire portfolio and overlay, since
aggregate exposure, shared reservations and slice constraints can depend on
other cases and claims. `policy_note_sha256` links the underwriting source to
`loaded_policy.terms`. Hash encoding follows existing `service.digest` rules;
`captured_sha256` hashes the exact file bytes. References are local evidence
locators, not authenticated external attestations.

Every preview replays a disposable FSM from the same restored cut. State,
journal, receipts, case mappings, overlay, fixtures and loaded policy inputs
are checked for equality around each reader; each reader's observed state
digest must match the original. Reordering enumeration leaves each result
unchanged and creates no reservations or receipts. Determinism requires the
same captured bytes, supplied path and loaded policy/fixture inputs. The tool
adds no timestamps or random identifiers to the report.

`COMPLETE` describes coverage. FSM refusals and policy declines are complete
results. The report validates the loaded underwriting policy before examining
any case. It requires adopted underwriting inputs, usable caps and decision
threshold, exactly one of each U1–U6 check in the note, and a borrowing-base
advance rate for every tier defined in the interest policy. A captured slice
registry also requires its slice policy. Each case needs a payee mapping for its
beneficiary. Active slices need a payee mapping for their beneficiaries because
they contribute to every case's portfolio concentration check. Missing required
evidence makes the report `INCOMPLETE` with `POLICY_EVIDENCE_NOT_BOUND` and
produces the existing number-free `NOT_BOUND` underwriting record for each
affected case. The separate F04 previews remain available. An audit
failure produces `AUDIT_FAILED`. A restoration, reader or invariant failure
produces `INCOMPLETE`. Both suppress conclusions
with `cases: null`, with stable reasons and the underlying audit result;
there are no partial case conclusions after such failures. CLI exit codes:
0 complete, 1 incomplete/failed report, 2 argument misuse. An empty inventory
is complete when its evidence is bound. `funds_executed`, `workspace_mutated`
and `write_authorized` are always false.

Individually acceptable previews do not establish simultaneous fundability.
Underwriting remains advisory. F04 previews do not evaluate every live command
guard, including the separate slice draw guard. No draw-order permutations,
shared-cap optimization, admission enforcement, new offers, maturity extensions
or changes to the live facade/UI are included.

When a restored slice registry has missing slice-policy evidence, the existing
`underwrite` reader can raise `NOT_BOUND` before constructing its record. The
offline adapter converts only that explicit exception through the existing
underwriting `_unbound` constructor and terms envelope. It preserves the
number-free `NOT_BOUND` shape, marks the inventory `INCOMPLETE`, and evaluates
no subject with slice constraints removed. Other reader errors suppress all
case conclusions. The live reader and facade retain their existing behavior.


## residual-obligation-review-page

Stdlib API: `capital.residual_review.render_report(report: dict) -> str` and
`main(argv=None) -> int`. The pure renderer performs no I/O or monetary arithmetic.
`python3 -m capital.residual_review --workspace DIR` calls
`capital.residuals.report_workspace` exactly once and emits UTF-8 HTML plus a
newline to stdout. There is no output-path option; save explicitly outside the
source workspace. Exit codes remain COMPLETE 0, INCOMPLETE/AUDIT_FAILED 1,
argument misuse 2. A failed report still emits its status, reasons, audit evidence
and five unavailable tables, without invented counts or totals. Audited empty
populations instead retain the report's zero totals.

Five native tables follow `residuals.METRICS` order, each with its own caption,
scoped headers, independent metric columns, known_subtotal_krw, unknown_rows and
total_krw. Monetary null is displayed as “NOT_BOUND — unknown”; zero remains 0.
Fractional remainder strings are copied separately and excluded from integer
totals. There is no grand total, F04 exposure addition, cash netting or sum of
slice shortfall and outstanding. CLOSED, DEFAULTED and written-off cases retain
their obligations, lifecycle and original journal references.

Native details preserve identity, reasons, basis, all seven fold_values blocks,
remainders, source hashes, audit metadata/checks, coverage and reconciliation
(including NOT_CHECKED). Reference index is zero-based; after_journal_index is
the anchor; sim_day is the recorded logical day. A null F04 date means “not
recorded.” Every dynamic key/value is escaped; IDs use only fixed category names
and positions; links are fragments. Fixed inline CSS is the only embedded
resource. No scripts, events, forms, external resources, HTTP routes, application
navigation, served-UI or pending repayment/recovery desk changes are added.
No collection, waiver, cash-release control, PDF dependency or live financial
calculation is introduced. Hashes identify integrity, not authentication.
SIMULATED / READ_ONLY_RESIDUAL_REGISTER, authentication/actual_payments/
legal_collectability NOT_BOUND, funds_executed false and workspace_mutated false
are visible outside disclosures. COMPLETE means only the declared recorded
population was audited and reconciled. Determinism depends on identical supplied
report data, including the report's existing path and audit metadata.

## minimum-cure-quote

Offline stdlib API: `capital.cure_quote.quote(service, advance_id) -> dict`;
capture/classify/evaluate are separate pure stages; `is_stale(service, quoted)`
revalidates. CLI: `python3 -m capital.cure_quote [--scenario ID | --list]`;
`main(argv=None) -> int`. The CLI runs only the bounded `SCENARIOS` registry of
built-in disposable books (no workspace input) and emits
`store.canonical_bytes(report) + b'\n'` on stdout.

The envelope fields are `format` = `KIX_CAPITAL_CURE_QUOTE_V1`, `label` =
`SIMULATED`, `mode` = `READ_ONLY_CAPTURED_INPUT_ADVISORY`, `provisional`,
`advisory` (true), `executionAuthorized`, `funds_executed` (false),
`decision_id` = `cure-quote-scope-decision`, `advance_id`, `outcome`,
`reasons`, `sim_day`, `cure_deadline`, `tier`, `terms_version`,
`margin_record`, `recorded_cure`, `amounts`, `interest_witness`, `arithmetic_sufficient`,
`allocation_projection`, `command_admissibility`, `monotonicity`,
`witnesses`, `notes` (per-note sha256), `producer`, `input_digest`,
`quote_digest`, `stale_check`, `version`. `amounts` is null whenever the
outcome has no quote; otherwise it carries the eleven KRW integers
(`required_principal_reduction_krw`, `posted_interest_due_krw`,
`interest_due_krw`, `default_interest_due_krw`,
`gross_repayment_resources_krw`, `eligible_held_cash_krw`,
`held_cash_applied_krw`, `minimum_new_cash_krw`,
`outstanding_principal_krw`, `base_krw`, `eligible_face_krw`).
When amounts are available, `interest_witness` carries the exact contractual
and default accrual numerators, their common denominator, and the paid amounts.

| `outcome` | amounts | meaning |
| --- | --- | --- |
| `QUOTED` | integers | active CALLED call, `t < D`; coverage amounts available and command admissibility reported separately |
| `AT_DEADLINE` | integers | `t == D`; arithmetic eligible, existing command ordering still controls |
| `NO_REDUCTION_REQUIRED` | integers | predicate already satisfied; G = A = N = 0, interest disclosed |
| `WINDOW_EXPIRED` | null | CALLED record past `D` without an acceleration marker |
| `ALREADY_ACCELERATED` | null | acceleration recorded at any day; irreversible |
| `TERMINAL_CASE` | null | case not DRAWN or recovery anchor present |
| `NO_ACTIVE_MARGIN_CALL` | null | no recorded call or the call is recorded CURED |
| `NO_FEASIBLE_CURE` | null | reserved for a supported coverage predicate that stays breached for every principal reduction in `[0, outstanding]` |
| `NOT_BOUND` | null | missing evidence or unsupported decision bindings, named in `reasons` |
| `INVALID_INPUT` | null | malformed or inconsistent inputs, named in `reasons` |
| `UNSUPPORTED_PRODUCER` | null | producer cannot restore a disposable copy |
| `UNSUPPORTED_CALCULATION` | null | repayment moves the borrowing base or the waterfall diverges |
| `STALE_QUOTE` | n/a | `is_stale` result, not a quote-time outcome |

The current coverage predicate is satisfied at zero outstanding principal.
When a posting limit, such as the maximum command amount, blocks a calculated
cure, the quote retains the amounts and reports `REFUSED` with the original
command code. The amount-cap vector shows this as `QUOTED` with
`SIMULATION_CAPACITY`.

`command_admissibility` is `ADMISSIBLE_AT_SNAPSHOT`, `REFUSED`, or `UNKNOWN`.
The quote captures the synthetic organizer's `overlay:command` decision from
the built-in local role adapters. `witnesses` runs both `post_repayment` probes
with that fixed decision and a shared fresh operation ID on separate copies of
the same captured state. When the
decision cannot be captured, the quote retains verified allocation arithmetic,
reports `UNKNOWN` with `AUTHORIZATION_NOT_CAPTURED`, and skips command replay.
`sufficiency` checks coverage after posting N and
`minimality` checks whether a breach remains after posting N - 1 when N is
positive. A refusal leaves `minimum_confirmed` null unless coverage was
checked independently. `cure_would_record` reports whether the planner proposes
a cure entry. Tick capacity guards still apply, and `recorded_cure` echoes the
folded margin status. `input_digest` includes the overlay and repayment bounds,
the captured authorization decision and the built-in allocator's loaded policy
state. A custom allocator makes an active call `NOT_BOUND` with reason `allocator`.
Both digests are versioned local canonical
SHA256 identifiers. Identical captured inputs reproduce the results. The vectors in
`tests/vectors/cure_quote.json` pin the bounded scenario reports. Exit 0
when evaluated, 1 on internal failure, 2 on argument misuse.
## repayment-schedule-comparison

The stdlib entry point is
`python3 -m capital.repayment_compare --workspace DIR --schedule FILE`;
Python callers use `compare_workspace(directory, specification) -> dict`.
The input tag is `KIX_CAPITAL_REPAYMENT_SCHEDULES_V1`; its closed object contains
`format`, handler-compatible `advance_id` (`sim-[A-Za-z0-9-]{1,60}`),
`horizon_sim_day` and exactly two `schedules`. Each schedule has only `id`
(unique ASCII `[A-Za-z0-9-]{1,32}`) and `payments` (0–32 objects containing only
`at_sim_day` and `amount_krw`). Dates are integer logical days, not calendar dates;
capture ≤ payment ≤ horizon ≤ loaded `SIM_DAY_MAX`. Payments are ordered by
nondecreasing day, retaining equal-day order. Amounts are integers within the
loaded repayment maximum (currently 1,000,000,000,000 KRW). Zero remains subject
to the existing held-cash rule. Duplicate JSON keys, nonfinite numbers, floats,
booleans, unknown keys and invalid bounds fail explicitly.

One read captures workspace bytes; the offline auditor and strict parser consume
those same bytes. The restored target must be `DRAWN`, without a default anchor,
with accepted draw evidence and usable tier/ledger terms. Every drawn advance's
receipt gate must be readable, since the handlers and final reader traverse the
whole book. Missing/incompatible loaded interest, term, default-loss, allocation
or bounds inputs fail; unrelated policy entries are not readiness gates.
Captured terms bindings must match the loaded version and have BOUND/PARTIAL
status. Without a binding, a capture-day first payment fails with
`REPAYMENT_TERMS_NOT_BOUND`; a later positive tick may bind normally.

A module-local `StoragePort` adapter deep-copies the verified envelope, verifies
and copies on load, constructs normal envelopes on save exclusively in RAM, and
has an inert close. Each branch restores the original capture with detached
policy, bounds and immutable fixture values. Service and storage writer IDs are
fixed before commands. Positive `advance_day` chunks use the loaded
`max_step_days`; `post_repayment` uses the existing allocation and F04 handler.
Equal-day ticks are omitted. Only these two handlers are invoked, as organizer,
without write-off directives. Deterministic command IDs use branch/command
indices, independent of schedule names; preflight reserves command, terms,
interest (for every drawn advance), and derived repayment IDs against restored
overlay IDs, receipt keys, F04 journal keys and other planned IDs.

The output tag is `KIX_CAPITAL_REPAYMENT_COMPARISON_V1`:

- `label: SIMULATED`, `mode: SIMULATED_REPAYMENT_COMPARISON`, `applied: false`,
  `workspace_mutated: false`, `funds_executed: false`.
- `source`: captured workspace/payload/F04/overlay/fixture hashes, vendor pin,
  captured sim-day/state digests and full offline audit. `specification` retains
  the accepted schedules and `specification_sha256` covers their canonical form.
- `policy`: local note provenance, validated loaded items, bounds and digest.
  `target`: draw gate/day, tier, rates, denominator/minimum days, term source,
  original/effective maturity, captured binding and allocation order. These
  describe local comparison-time inputs, not authenticated historical policy.
- `branches`: supplied order, deterministic commands, selected receipt outcome
  fields, final day/phase/digests, posted principal/interest/unapplied cash,
  exact cumulative fractions/remainders, close advisory, and selected residuals.
  Rejected steps retain code/HTTP status/detail; following work is
  `NOT_ATTEMPTED`. Unexpected transport duplicates also fail the branch.
- `comparability.checks`: ordered `{id, side, status, reason, entries}` records,
  with `MATCHED`, `MISMATCH` or `NOT_CHECKED`. `COMPARABLE` requires every command,
  both horizons, final monetary evidence and selected residual reconciliation
  to succeed. Otherwise `comparison` is null. `comparison.delta` contains the
  six integer servicing metrics in `final.values`, computed B minus A with null
  propagation. Exact fractions remain unchanged in branch evidence.

Final values use the overlay reader and residual fold composition, with no new
finance formula. Residual selection happens before reconciliation; it covers
advance residual categories only and explicitly marks claim slices
`OUTSIDE_SCOPE`. The default residual-register schema remains unchanged.
Independent categories are never totaled or netted. Missing monetary evidence
stays null/`NOT_BOUND`. At a draw-day horizon with a folded terms binding, the
audited draw day establishes exact `0/1` accrual and carry when there are no
interest postings. Held cash comes from the payment fold, including zero for an
empty schedule without captured repayment entries. The selected residual row
reconciles held cash against the repayment entries. A draw-day payoff confirmed
by the F04 journal and covered by the payment fold carries zero accrual through
later ticks. An absent close gate is
`NOT_APPLICABLE/EMPTY_OVERLAY`.
Close readiness and gates never establish actual closure. Reader failure makes
the comparison `NON_COMPARABLE`, and the other branch is still attempted.

Output is canonical JSON plus newline. Regenerated envelopes, timestamps,
telemetry and volatile receipt fields are excluded. Determinism requires the
same captured bytes, accepted specification, supplied workspace path and local
policy/fixture/audit inputs. Exit codes are 0 for comparable, 1 for invalid JSON,
validation/audit/policy/execution/report failure, 2 for CLI misuse.
Authentication, actual payments and historical policy provenance stay
`NOT_BOUND`. There is no optimizer, forecast, external cash assumption, live
posting, new terms, maturity extension, waiver, policy capsule, automatic
close/default/recovery/write-off, network, HTTP or UI addition. Existing ticks
still traverse all draws and may accrue unrelated cases; no case is removed to
make a schedule succeed. Source bytes, modes and directory entries are preserved.
## Disposable UC3 hold replay CLI

`capital.uc3_replay` provides `load_policy(*, hold_path=None,
settlement_path=None, shadow_path=None)`, `evaluate_snapshot(snapshot, *,
policy)`, `replay(snapshots, *, policy)` and `main(argv=None)`. The small
`scripts/uc3_replay.py` entry point works from any directory. It offers mutually
exclusive `--snapshot PATH|-`, `--replay PATH|-` (NDJSON complete snapshots),
and `--check` (read-only comparison with `tests/vectors/uc3_replay.json`).
Input is limited to 1 MiB per invocation. Exit codes: 0 computed/matching,
1 refusal, unavailable policy or vector drift, 2 argument misuse. Output is
sorted-key, compact ASCII JSON, one result per evaluated step. Parsing rejects
duplicate JSON keys, NaN/Infinity, malformed JSON, invalid UTF-8 and excess bytes;
the invocation is parsed before any financial result is emitted.

A complete synthetic snapshot is:

```json
{
  "scenario_id": "synthetic_uc3",
  "claim_id": "claim_1",
  "as_of_sim_day": 190,
  "classification": {
    "confirmed_cash": 140,
    "undistributed_cash": 140,
    "refund_outstanding": 0,
    "pg_adjustment_outstanding": 0,
    "reclassified": true,
    "obligations": [
      {"face": 140, "distributed": 0, "cancelled_unpaid": 140, "outstanding": 0}
    ]
  },
  "arrivals": [
    {"tranche_id": "A", "source_fact_id": "fact_A", "arrival_sim_day": 10, "amount_krw": 100, "currency": "KRW"},
    {"tranche_id": "B", "source_fact_id": "fact_B", "arrival_sim_day": 189, "amount_krw": 40, "currency": "KRW"}
  ],
  "proposal_requests": [
    {"proposal_id": "P1", "operator_label": "synthetic_operator", "action": "REVIEW_ELIGIBLE_HELD_CASH", "tranche_ids": ["A"]}
  ]
}
```

All object shapes are closed. Identifiers are case-sensitive
`[A-Za-z0-9_-]{1,64}`; currency is exactly KRW. Monetary fields are nonnegative
integers, arrivals strictly positive, and booleans are never integers. The
obligations list is nonempty and each row reconciles face against distributed,
cancelled and outstanding amounts. The unchanged `capital.shadow.uc_partition`
also checks confirmed/distributed/undistributed reconciliation. Admission requires
reclassification, zero outstanding obligations/refunds/PG adjustments, confirmed
cash no greater than total faces, only UC3 cash, and unique arrivals summing to
that cash. Positive PG adjustments and overpayment are refused; no predecessor
classification is broadened. The replay's representation ceiling is
9,007,199,254,740,991; every input to the unchanged partition must also fit its
1,000,000,000,000 domain. Exceeding either bound is `SHADOW_INCONSISTENT`, with
no calculated amounts or proposals.

Policy loads through `capital.resources.read_note`, with exclusive overrides
and raw-byte SHA256/source plus canonical-block SHA256 provenance. The six
ADOPTED UC3 entries, settlement `residual_and_late_cash`, and five shadow
entries (`shadow_math_stance`, `shadow_module_ownership`,
`shadow_label_vocabulary`, `rounding_and_tiebreak_rules`,
`revshare_claim_purchase_deferral`) must be usable and supported. The hold
duration comes from settlement `suspense_period_days` and must agree with
UC3 `hold_days`; the admission limits come from `replay_capacity_bounds`.
Unavailable, malformed, non-adopted or contradictory entries yield
`SHADOW_NOT_BOUND` without amounts or proposals. The UC3 note implements only
temporal projection; existing shadow deferral vectors remain unchanged.

Each arrival owns its immutable anchor. Eligibility is inclusive at arrival
plus the loaded duration. Exact duplicate arrivals collapse; contradictory
tranche/source identities reject the whole snapshot, with lexical diagnostics.
Arrivals sort by day then tranche; obligations sort by their four monetary
fields. Each replay preserves one scenario and claim, nondecreasing days and
all accepted cash facts. A removed or corrected arrival rejects the step and
stops the replay. Earlier historical comparisons or corrections use a separate
disposable evaluation. Late delivery retains the original synthetic arrival day.

Every successful event trace includes tranche/source identities, reason,
`shadow_amount_krw`, `shadow_held_krw`, `eligible_sim_day`, temporal state and
proposal references. On day 190 in the example, A is eligible and B remains
ineligible until day 369; all 140 synthetic KRW remain held. An explicit
`CONTINUE_HOLD` or `REVIEW_ELIGIBLE_HELD_CASH` request selects nonempty, distinct,
known whole tranches. Review requires every selection to be eligible; continued
hold never resets anchors. Exact repeated requests collapse, conflicting
proposal IDs reject the snapshot, and proposals sort by ID with sorted
selections. Proposal fields include selected full amounts, eligibility days,
policy references, as-of day and the full snapshot SHA256, `PROPOSED_ONLY`,
`SIMULATED`, and `executionAuthorized=false`. The digest covers normalized
classification, identity, arrivals, day and actual policy provenance; it excludes
requests. Any changed fact/day/policy produces a different applicability digest.
There is no approval or proposal-submission endpoint.

Conservation reports unique input = held + executed disposition (always zero),
and held = eligible held + ineligible held. Proposals are independent alternatives;
their individual `shadow_proposed_disposition_krw` amounts are never summed as
payments or reservations and never reduce holds. Successful and refused results
retain the closed SHADOW status vocabulary, `SHADOW_NOT_APPLIED`, provisional
SIMULATED disclosure and all nine false shadow authority flags, including
`funds_executed=false` and `workspace_mutated=false`.

This is a disposable in-memory evaluator: no wall clock, timer, automatic
proposal/disposition, workspace/FSM command, persistent overlay, external-fact
ingestion, D+1 batch, provider return, participation accounting or cash release.
Operator labels are synthetic attribution, not authentication. Legal/tax terms
remain working assumptions pending professional review; no upstream binding or
production authority is claimed.

### loss-allowance-postings

The separate `ALLOWANCE_CANDIDATE_V2` posting profile reads all seven ADOPTED
entries of `CAPITAL_LOSS_ALLOWANCE.md` and its raw note SHA256. Versions are
read from that note; provision bps and the verified `pool_target` formula come
from CAPITAL-TERMS-V1. There are no rate defaults. Missing policy, terms, tier
or source evidence yields `NOT_BOUND` with null amounts; malformed ordering,
negative principal or contradictory terminal balances fail the projection.

Candidate projection adds `allowance` and `reserve_pool`. Both name the full
KRW AssetSpec population (including unfunded/closed/written-off zero rows),
`source_cut={f04_state_digest,overlay_digest,overlay_sim_day}`, and
`policy_context={terms_version,chart_version,allowance_policy_version,posting_profile,decision_note_digest}`.
Every allowance entry has `source=ALLOWANCE`, policy/operation/advance identity,
required dimensions `asset,advance_id,claim_id,tier,sim_day,chart_version,terms_version`,
and stable line `leg` identities. `evidence` preserves bucket_from/bucket_to,
source cut, policy context, journal/overlay replay anchor, effective date and
original `UNBUILT_V1` reserve marker where present.

Replay applies opening-day M*+1 transitions before same-day economic events,
then follows journal anchors and overlay sequence. Acceleration applies when
recorded; default applies on the command day, never merely on eligibility.
Effective principal deducts only unreflected overlay recovery principal and
write-offs from FSM outstanding; F04 repayment principal is never deducted
twice, and interest/post-writeoff recovery does not reduce it. Per-advance
floored levels produce only deltas: Dr5100/Cr1190 increases, Dr1190/Cr5100
decreases. Each completed event preserves 0 <= allowance <= principal and the
lifetime net5100 equals closing1190 conservation. A write-off releases once,
immediately before the existing gross Dr5200/Cr1100. Existing 4300/5200
postings remain compatible with the adopted V2 decision; the older blanket
NOT_RECORDED wording applies to no new recovery/write-off source in this node.
Source UNBUILT_V1 markers are retained separately from V2 derivation policy.

The memo is `RESERVE_POOL_MEMO_V1`, `MEMO_NOT_POSTED`: A=sum1190,
F=floor(sum effective principal * parsed floor_bps /10000), target=max(A,F),
funded=0, shortfall=target. Ties select ALLOWANCE. No 3100/3200 or funded reserve
entry is produced; LOSS_RESERVE remains NOT_BOUND with absorbed_krw=0. The
candidate's zero funding makes no assertion about external resources.

Only candidate reconciliation adds `allowance_vs_risk_reserve`, with structured
`allowance` details: A, F, target, requirement, binding component, delta_krw,
source and risk cuts/populations/policy contexts. Outcomes are MATCH, MISMATCH,
CUT_MISMATCH, NOT_BOUND; only MATCH maps to MATCHED. Comparison also validates
actual 1190 postings/aggregates against the memo and the independent risk
provision total. Equal amounts with different cuts/populations/policies fail.
The seeded demo matches 30,750 KRW. Two performing T1 advances of 66 KRW give
A=0,F=1,target=1, floorless risk=0, delta=1 and MISMATCH. Risk's existing
acceleration/refund coverage and omission of overlay reductions are preserved;
incomplete risk evidence is NOT_BOUND and valid differing requirements are
MISMATCH. They are not hidden by changing risk semantics or the V1 golden.

`python3 -m capital.verify --workspace DIR --mode coa-candidate` passes the
same detached context into the offline reconciliation. Omitted mode preserves
the default audit/pack behavior. Mode is rejected outside workspace auditing.
Exit codes remain 0 for all checks matched, 1 for audit/reconciliation failure,
2 for argument misuse. Audits take no lock and write no files. Candidate blocks,
check and memo carry SIMULATED, SYNTHETIC_UNADOPTED, policy_adopted=false and
NOT_IN_EXPORT_V1. No tax, operational accounting, upstream adoption or real
money action is implied.

## Protocol delivery 8ba7f6c

The vendor manifest, copies in `docs/contracts/openapi`, BOOTSTRAP catalogue inputs, and
`sdk/compat/delivery.json` bind delivery `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`.
The SDK's `bootstrap-2` manifest keeps its older catalogue-input commit as provenance.
The fake gate requires the delivery tuple from `GET /v1/delivery` before each local POST
and checks the `X-Kix-Protocol-Commit` request header. Byte agreement grants BOOTSTRAP
catalogue binding. CAP-16, upstream query and source-map adoption stay `NOT_BOUND`.

| Seam | SIMULATED binding | Contract at `8ba7f6c` |
| --- | --- | --- |
| ProducerPort | `PinnedFsmProducer` passes the raw inner settlement claim to `offer`. The first accepted draw note freezes the entire face. Open face is the sum of obligation `outstanding`. Cash and recovery are companion fields. A later valid changed face fails at note creation with `FACE_SNAPSHOT_FROZEN`. A bound draw requires a matching mock `COMMITTED` view with false execution flags. | `CREDIT_ADVANCE_F04.md` §§2–3, 7.2, 7.5 |
| SettlementPolicyPort | The pinned settlement FSM binds refund obligations and keeps payee faces and prior distributions intact for partial refunds (`REQUESTER`). Distribution can continue in the frozen caller order. Mock cancel acceptance reduces refund outstanding and increases the open PG adjustment. A first one-shot gross refund uses `FIXTURE_FULL_GROSS_RECLASS`. Partial refunds summing to gross stay `REQUESTER`. F04 rejects an offer with positive non-reclassified refund face as `REFUND_OBLIGATION_OPEN`. Capital's provisional reason-class split is `SHADOW_NOT_APPLIED`. | `SETTLEMENT_DISTRIBUTION_F01_F03.md` §§3–5, 7.6, 9.2 and `CREDIT_ADVANCE_F04.md` §§2–3, 5 |
| Settlement variance | `observe_settlement_variance` subtracts frozen credit open face from the settlement obligations' outstanding total for the same KRW claim and trade. The absolute variance is compared with the caller's tolerance. | `CREDIT_ADVANCE_F04.md` §7.11 |
| Shared exposure | `observe_shared_exposure` reads frozen KRW views in `DRAWN`, `CLOSED` or `DEFAULTED`. It counts exposure once per advance and capacity once per claim in the caller's group. The group's outstanding exposure is compared with the caller's limit. | `CREDIT_ADVANCE_F04.md` §7.12 |

The observer thresholds are required nonnegative integers, including zero, with
no defaults. Both observers return `fail_closed: true`, `authorizes_exposure: false`
and `mutates_state: false`. Refund attribution and disposition remain `NOT_BOUND`
with `repair: NONE`. The observers supply no admission or shared-cap policy inputs.
[Open contract shapes](KIX_CHANGE_REQUESTS.md)

The provisional settlement policy note describes the B0 settlement behavior at
its original `7481b0e` pin. The B5 behavior in the table applies to the current
delivery. [Settlement policy note](decisions/CAPITAL_SETTLEMENT_POLICY.md)

`tests/test_protocol_delivery.py` compares the producer's refund and frozen-face
flows with the vendored settlement-credit boundary vectors and exercises every
vendored variance and shared-exposure case. The staged Protocol suite also runs
the economics-credit vectors and database-free Stage-5 checks. Stage-5 runtime
adoption is `NOT_BOUND` and `runtime_enabled` is false. Commerce inputs come
through Protocol.

**POINT_F4 pool simulator — NOT an accounting ledger**. The upstream workbench
sits outside settlement and credit calculations. This seam has no ledger
aggregation or accounting export.

## Offline funding gap report

Run `python3 scripts/funding_gap.py --workspace DIR --schedule FILE`. The CLI reads `DIR/workspace.json` once, audits those bytes, restores the same capture offline, and calculates from detached inputs and its complete portfolio snapshot. It emits sorted, compact JSON followed by a newline. `workspace_id` is `sha256:` plus the lowercase SHA-256 of the exact envelope bytes, including any trailing newline. `snapshot_digest` is the portfolio snapshot's digest over its format, cut, assumptions, completeness, terms rollup, risk, covenants and forecast. Pin both independently in the schedule. The report includes the schedule file hash, snapshot cut digests, and provisional policy versions, entry statuses and note hashes.

| Schedule field | Contract |
| --- | --- |
| `scenario_id`, `workspace_id`, `snapshot_digest`, `beneficiary_id` | Required. The only beneficiary in V1 is `demo-org-alpha`. |
| `advance_ids` | 1–32 unique existing drawn advances. Duplicate references count against the raw event cap and produce only one principal and one contract-interest candidate each after deduplication. |
| `sources` | Required, with 0–64 unique entitlements after resolution. Each entry requires `reference` with `kind` (`FIXTURE`, `CLAIM`, or `ADVANCE`) and `id`, `basis` (`PROSPECTIVE_PRE_SETOFF_ALLOCATION`), `budget_krw`, `delay_days`, and `releases`. |
| `releases` | Each has `release_id`, `base_available_sim_day`, and `amount_krw`. The effective day is base day plus delay and must be strictly after the cut. All aliases of an entitlement must agree on budget, basis, and delay. Identical release IDs and values on that entitlement count once. When an entitlement has multiple positive releases after deduplication, each needs `release_offset_krw`, the zero-based start of its half-open span within `budget_krw`. Missing or overlapping portions make the source `NOT_BOUND` and the report `UNEVALUATED`, including beyond the horizon. Conflicting IDs or spans that exceed the budget are `INVALID_INPUT`. The unscheduled balance stays out of daily cash. |
| `opening_cash` | Optional and zero by default. Supply `origin: EXPLICIT_SYNTHETIC_ASSUMPTION`, `as_of_sim_day`, `total_krw`, and `lots`. Each lot has `lot_id`, `kind`, and `amount_krw`. The individual amount ceiling applies to each lot. `total_krw` is the exact sum of the lots and may exceed that ceiling. Use at most one `INDEPENDENT_SYNTHETIC_ENDOWMENT` without claim ancestry. For a `SETTLEMENT_RECEIPT`, provide a source-style `reference` and `received_offset_krw`. The zero-based half-open span starting there must lie inside the payee line's recorded distribution at the cut. The lot is an explicit synthetic receipt assumption. Spans must be disjoint after alias resolution and only as-yet undistributed entitlement can fund future releases. |
| `horizon_days` | Optional, default 30, allowed 1–365. The inclusive daily range runs from cut + 1 through cut + horizon. |

The schedule must be a local regular file of at most 1 MiB before decoding. The CLI rejects unknown keys, duplicate JSON keys, non-integer amounts or days, and non-finite constants. Identifiers use 1–128 ASCII characters, starting with a letter or digit, with letters, digits, periods, underscores, hyphens, and colons thereafter. Individual amounts are 0–1,000,000,000,000 KRW and logical days, including effective dates, are 0–2,147,483,647. The raw event limit is 1,024 rows, counting every submitted release and two candidates per submitted draw reference before deduplication or horizon filtering.

Each source key uses workspace, beneficiary, claim, the claim-local payee label, and KRW. Release conflicts and budget overruns for the same submitted reference are `INVALID_INPUT` even if that reference cannot be resolved. A clean, conserved settlement can supply a prospective allocation against the adopted payee order. Refund or dispute exposure, held residual cash, prior source use, restricted slices, unidentified entitlements, proceeds supplied after set-off, or an unisolated unselected advance commitment keep the relevant row `NOT_BOUND`. The allocation evidence is `SHADOW_NOT_APPLIED`.

The outstanding principal and maturity agree with the composed forecast. For selected advances and unselected draws whose claim proceeds would fund the report, the report verifies accrual through the cut or full principal repayment, whichever is earlier. It checks each span with the shared accrual preview and the F04 principal in force. It checks each recorded payment with the shared allocator in journal order using the F04 principal, verified interest due, and held cash before the payment. Missing accrual or a mismatched split leaves the affected source or obligation `NOT_BOUND`. An F04 repayment without a linked overlay posting reduces principal on the logical day in force at its journal position, regardless of the operation ID format. Interest is credited only from verified overlay allocations. An advisory close preserves unpaid interest, so the source remains committed until verified repayment clears the balance. The report uses the verified position and existing whole-KRW preview to determine contractual interest due at maturity. Overdue or cut-day unpaid dues, default, recovery, write-off, acceleration, held unapplied repayment cash, and unavailable required evidence also keep the report unevaluated.

The report records `opening_cash_origin` as `DEFAULT_ZERO` or `EXPLICIT_SYNTHETIC_ASSUMPTION`. For each day, unique releases arrive before aggregating new obligations. `covered_krw` is the lesser of available resources and opening shortage plus new dues. The signed net retains the backlog, so a later release can reduce terminal shortage while the first shortage date and peak remain visible. `outside_horizon` reports unique releases and positive obligations after the horizon by count, amount and earliest logical day. This analysis is scoped to the selected advances and scenario assumptions. Labels are `SIMULATED`, `READ_ONLY_FIXTURE`, and `HYPOTHETICAL_FUNDING_GAP`, with `provisional: true`, `non_posting: true`, `funds_executed: false` and `production: NOT_AUTHORIZED`.

Exit 0 means `EVALUATED_HYPOTHETICAL`, including scenarios with shortages. Exit 1 returns `INVALID_INPUT` or `UNEVALUATED` with null daily rows, shortage metrics and outside-horizon totals. Exit 2 indicates CLI usage errors. The pinned inputs and expected reports are in [funding_gap vectors](../tests/vectors/funding_gap/).
