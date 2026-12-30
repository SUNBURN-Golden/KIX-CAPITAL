# Capital fake-gate read cut — coherent local portfolio snapshots

> **PROVISIONAL PRODUCT DECISION** · **2026-12-04**
>
> **Delegated decision-maker attribution** — Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)
>
> **Supervisor-supplied bases** — KIX-CAPITAL main `031c5e8` · kix-protocol `17e9ceb`
>
> **Execution provenance** — Three Sonnet CLI attempts returned no decision text. The Fable fallback timed out. This revision records the seven product choices accepted in the supplied review under the supervisor-prescribed attribution.
>
> Simulation/product design only. No real money. Production `NOT_AUTHORIZED`. CAP-14 and the CAP-16 producer/SDK tuple remain `NOT_BOUND`.

**Node** `fake-gate-read-cut-decision`  
**Dependencies** `gate-http-producer-fake`, `portfolio-consistent-read`, `read-model-claims-conformance`, `lifecycle-claims-conformance`

## 1. 결정 요약

Capital may publish a portfolio from an owned loopback fake only when one atomic producer capture reconciles with one frozen Capital generation. Each `ADOPTED` entry below is a provisional local product choice.

| Item | Decision | CAP rows | Consumer |
|---|---|---|---|
| `snapshot_payload_scope` | Return canonical state, the full journal and immutable fixture inputs in one envelope. | CAP-14, CAP-16, CAP-20 | `ProducerPort` snapshot adapter |
| `atomic_capture_boundary` | Freeze the cut under the fake’s command lock. | CAP-11, CAP-16 | Owned loopback fake |
| `producer_incarnation_binding` | Bind each cut to an incarnation, fixture digest and revision. | CAP-16, CAP-20 | Launcher and adapter |
| `local_journal_receipt_alignment` | Match receipts one to one, replay state and validate mappings, overlays and policy. | CAP-11, CAP-16, CAP-20 | Portfolio coordinator |
| `response_validation_and_bounds` | Verify a complete envelope within fixed time, byte and count limits. | CAP-16, CAP-20 | Gate adapter |
| `failure_and_retry_semantics` | Make one capture attempt and preserve command UNKNOWN. | CAP-11, CAP-16, CAP-20 | Portfolio reader and command gateway |
| `completeness_claim_limits` | Report completeness and alignment within the local simulation. | CAP-14, CAP-16, CAP-20 | Portfolio response and evidence |

## 2. KIX 비전 연결

The portfolio coordinator should be able to ask an adapter for a reproducible cut without knowing how the producer stores its state. Keeping capture behind `ProducerPort` extends the pinned-producer-only portfolio design to an owned fake and gives future adapters a common factory test. [Local port seams](../SEAMS.md)

Capital tracks FSM delivery, observation identity and lifecycle citations separately. The cut digest supports local replay. Authenticated upstream evidence requires its own authority and receipt. The full internal capture also remains subject to existing disclosure rules when Capital projects a result for an agent. [Capital requirements](../CAPITAL_REQUIREMENTS_KO.md) · [Agent case disclosure](CAPITAL_AGENT_CASE_DISCLOSURE.md)

## 3. 항목별 결정

### `snapshot_payload_scope`

Adopt an optional read-only `ProducerPort` capability returning `CAPITAL_LOCAL_FAKE_READ_CUT_V1`. One envelope carries `schema`, `incarnation_id`, `revision`, `fixture_digest`, `cut_id`, `state`, `journal`, `fixtures` and `payload_digest`.

`state` contains the complete canonical producer state. `journal` contains every terminal command in order since the fixture baseline, with the inputs needed for replay. `fixtures` contains the actual named synthetic inputs and their individual SHA256 digests. Every value is detached. Reproduction must succeed without reopening a file, fetching another page or consulting a live getter. Credentials and DEV_ONLY keys are excluded.

Hash canonical JSON using SHA256. Use UTF-8, sorted object keys, compact separators, unescaped Unicode and preserved array order. Reject duplicate keys, invalid Unicode, floats and integers outside the signed 64-bit range. `fixture_digest` covers the named fixture bundle. `cut_id` covers a canonical object with fields `schema`, `incarnation_id`, `revision`, `fixture_digest`, `state_digest` and `journal_digest`. Compute `payload_digest` over the envelope with that field omitted.

### `atomic_capture_boundary`

One fake lock covers command mutations, journal appends, revision advances and snapshot capture. Revision starts at zero. Each admitted terminal command publishes its state, journal entry and next revision together, including a deterministic rejection. Rejection before admission changes none of them.

Freeze all fields under the lock. Serialization may proceed after release because the values are detached. Any additional producer input affecting a result must participate in capture. A failed copy yields an error. A read never advances the revision.

### `producer_incarnation_binding`

Generate a fresh random 256-bit `incarnation_id` at startup. Fixture replacement requires a new incarnation. The owned launcher supplies the expected incarnation and fixture digest before enabling reads. Revisions increase monotonically without wrap.

Restart invalidates the previous alignment anchor even when the endpoint, fixture bytes, state and revision match. Explicit initialization must verify a clean producer baseline and establish its corresponding Capital generation. A query cannot initialize this baseline or attach old receipts and overlays to a new process.

### `local_journal_receipt_alignment`

Use one Capital coordination lock and a monotonic `capital_generation`. Commands, receipt handling, mapping and overlay changes, policy replacement and baseline initialization participate. A command holds the lock through its bounded remote attempt and local outcome recording. A read holds it while freezing Capital inputs, obtaining the producer cut and validating alignment. Acquire Capital coordination first. The fake never calls back into Capital while holding its lock.

Record the verified baseline incarnation, fixture digest, state and journal digests, and corresponding Capital generation. Publish only when all four checks pass.

1. The baseline matches. Journal positions and revisions are contiguous. Every post-baseline entry matches exactly one Capital terminal receipt, and every producer-affecting terminal receipt matches an entry.
2. The reconciliation record matches incarnation, journal position, revision, operation ID, actor, action, canonical request digest, terminal outcome and result digest. Reject duplicate operations, changed history and unexplained producer commands.
3. Deterministic replay from the verified fixtures reproduces each outcome and the final canonical state. A direct state change with an untouched journal fails this check even if the producer recomputed every envelope digest.
4. Mappings and overlay references are valid against the captured state. Applicable policy is available and frozen. The workspace has no unresolved command UNKNOWN. An overlay-only change may advance the Capital generation at the same producer revision.

Bind the portfolio read identifier to `cut_id`, `capital_generation` and the digests of frozen receipts, mappings, overlays and policy. It identifies the accepted historical cut. A later mutation requires a new read.

### `response_validation_and_bounds`

Send one read to the launcher-configured numeric loopback endpoint, `127.0.0.1` or `::1`. Disable DNS, environment proxies, redirects, compression and automatic retries. The 2,000 ms deadline starts before waiting for Capital coordination and includes capture, parsing, validation and replay. Each phase receives at most the remaining budget.

| Resource | Maximum |
|---|---:|
| Connect / fake capture-lock wait / total body read | 250 / 250 / 1,000 ms |
| Response headers / encoded body | 16 KiB / 8 MiB |
| Journal entries / fixture inputs | 10,000 / 256 |
| Encoded fixture bytes per input / aggregate | 1 MiB / 4 MiB |
| JSON nesting depth / total parsed values | 64 / 200,000 |

Enforce byte limits while reading, including responses without `Content-Length`. Require a complete success response, exact V1 fields and types, valid identifiers, and verified input, bundle, cut and payload hashes. Reject unknown fields. Exceeding any limit discards the entire capture.

### `failure_and_retry_semantics`

| Condition | Expected outcome |
|---|---|
| Command or overlay update races a read | Return a complete before-or-after cut. Return `READ_UNAVAILABLE` if contention exhausts the deadline. |
| Mutation after capture | The frozen cut describes the earlier instant. Reconcile the mutation on the next read. |
| Unexplained producer state or journal change | `UNEXPLAINED_PRODUCER_CHANGE`. Withhold aligned reads pending diagnosis. |
| Restart or incarnation mismatch | `INCARNATION_MISMATCH`. Fence the old anchor and require explicit initialization. |
| Malformed, oversized, truncated or hash-inconsistent payload | `INVALID_SNAPSHOT`. Discard the envelope. |
| Timeout, disconnect or exhausted verification budget | `READ_UNAVAILABLE`. Publish no portfolio. |
| Unsupported producer | `SNAPSHOT_UNSUPPORTED`. No fallback to separate live getters or another producer. |
| Missing or inapplicable policy | `POLICY_UNAVAILABLE`. Withhold the financial projection. |
| Unresolved command | `COMMAND_UNKNOWN`. Preserve UNKNOWN and send zero command retransmissions. |

A command timeout can occur after remote execution. Even an exact journal match cannot resolve UNKNOWN during a read. Resolution requires a separately supported command-reconciliation procedure. A caller may initiate a new read with a new deadline. Reads leave business state, receipts, mappings, overlays, grants and logical clocks intact. Scoped callers receive a uniform unavailable response where disclosure policy requires it.

### `completeness_claim_limits`

A successful result may carry `SIMULATED`, `LOCAL_FAKE`, `snapshot_complete: true`, `capital_aligned: true`, `authenticated_source_cut: false` and `upstream_adopted: false`. The launcher supplies the local ownership assumption. Hashes verify content consistency. Distributed snapshots, new storage engines, real producer binding, SDK promotion, production authentication and upstream or vendor edits are outside this decision.

The reviewed `tests/read_model_claims.json` mappings include `rm-non-mutation` → `nonmutation.service` and `read-claim-snapshot-frozen` → `read.claim.snapshot_frozen`. The latter checks a mock claim flag. The registered read-model draft citation is `244595db1524cbb1a01148baa07d6d28cd1b8dc6`.

`tests/lifecycle_claims.json` maps `unknown-timeout`, `unknown-producer_loss`, `unknown-no_retry` and `fence-restart` to `unknown.timeout`, `unknown.producer_loss`, `unknown.no_retry` and `fence.restart` at `e2313ab473ea1b5a7b5b9246a564749188c1c2c8`. FSM delivery uses `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`. The separate observation-identity citation uses `e2a029d8ac3af7575888dac22fc4bf173ebec232`. This decision moves no executable pin and claims no authenticated LC-CUT receipt, upstream adoption or `SEMANTIC_CONFORMANCE`.

## 4. Machine-readable decision

```capital-decision-v1
{
  "schema": "capital-decision-v1",
  "decision_id": "fake-gate-read-cut-decision",
  "status": "PROVISIONAL_PRODUCT_DECISION",
  "decided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
  "date": "2026-12-04",
  "provisional": true,
  "entries": {
    "snapshot_payload_scope": {
      "status": "ADOPTED",
      "value": {
        "schema": "CAPITAL_LOCAL_FAKE_READ_CUT_V1",
        "contents": ["canonical_state", "complete_journal", "immutable_fixture_inputs"],
        "partial_snapshots": false,
        "encoding": "LOCAL_CANONICAL_JSON",
        "digests": "SHA256"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-14", "CAP-16", "CAP-20"],
      "rationale": "Supply every producer input needed to reproduce a portfolio without another live read.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "atomic_capture_boundary": {
      "status": "ADOPTED",
      "value": {
        "mechanism": "SHARED_FAKE_COMMAND_CAPTURE_LOCK",
        "freeze_before_serialization": true,
        "state_journal_revision_atomic": true,
        "capture_mutates_business_state": false
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-11", "CAP-16"],
      "rationale": "A reader must see a command's state, journal entry and revision together.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "producer_incarnation_binding": {
      "status": "ADOPTED",
      "value": {
        "incarnation_random_bits": 256,
        "revision": "MONOTONIC_PER_TERMINAL_JOURNAL_ENTRY",
        "fixture_digest_required": true,
        "restart_action": "INVALIDATE_AND_EXPLICITLY_INITIALIZE",
        "automatic_rebaseline": false
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-16", "CAP-20"],
      "rationale": "A restarted fake can reproduce identical bytes and reuse a revision.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "local_journal_receipt_alignment": {
      "status": "ADOPTED",
      "value": {
        "capital_boundary": "COORDINATION_LOCK_AND_GENERATION",
        "journal_receipts": "EXACT_ONE_TO_ONE_POST_BASELINE",
        "state_verification": "DETERMINISTIC_REPLAY",
        "freeze": ["receipts", "mappings", "overlays", "policy"],
        "unexplained_changes": "REJECT",
        "unresolved_command_unknown": "BLOCK"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-11", "CAP-16", "CAP-20"],
      "rationale": "Receipts explain producer commands and replay detects state changes without a journal entry.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "response_validation_and_bounds": {
      "status": "ADOPTED",
      "value": {
        "network": "OWNED_NUMERIC_LOOPBACK_ONLY",
        "total_deadline_ms": 2000,
        "connect_ms": 250,
        "capture_lock_ms": 250,
        "body_read_ms": 1000,
        "max_header_bytes": 16384,
        "max_body_bytes": 8388608,
        "max_journal_entries": 10000,
        "max_fixture_inputs": 256,
        "max_fixture_bytes_each": 1048576,
        "max_fixture_bytes_total": 4194304,
        "max_json_depth": 64,
        "max_json_values": 200000,
        "strict_schema_and_digest_validation": true
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-16", "CAP-20"],
      "rationale": "Bound waiting, bytes and verification work before a portfolio can be published.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "failure_and_retry_semantics": {
      "status": "ADOPTED",
      "value": {
        "capture_attempts_per_query": 1,
        "automatic_retries": 0,
        "failures": "UNAVAILABLE_WITH_NO_PORTFOLIO",
        "policy_unavailable": "BLOCK",
        "command_unknown": "PRESERVE",
        "command_retransmission": false,
        "snapshot_resolves_command_unknown": false
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-11", "CAP-16", "CAP-20"],
      "rationale": "A timed-out command may already have executed at the producer.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "completeness_claim_limits": {
      "status": "ADOPTED",
      "value": {
        "scope": "SIMULATED_LOCAL_FAKE",
        "authenticated_source_cut": false,
        "upstream_adopted": false,
        "semantic_conformance_claimed": false,
        "production": "NOT_AUTHORIZED",
        "cap16": "NOT_BOUND",
        "executable_pins": "UNCHANGED"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-14", "CAP-16", "CAP-20"],
      "rationale": "The evidence establishes one aligned cut of an owned simulation.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    }
  }
}
```

## 5. 수용 기준 매핑

Use deterministic barriers to race a read with a command and, separately, an overlay update. Each successful portfolio must reproduce a wholly before-or-after result. Restart with identical fixtures must fail against the old anchor. A state-only mutation with recomputed hashes and a valid producer command without a Capital receipt must both fail alignment. For malformed payload, timeout, unsupported capability, unavailable policy and UNKNOWN, assert the specified outcome, zero published portfolios and zero command retransmissions.

The supplied review at `31b4be7` reports seven matching bindings and a clean pack containing all 28 baseline rows plus this decision. The reported ledger pass applies to that version. This revision’s JSON was parsed in memory and checked for all seven entries and their provisional metadata. Acceptance of the written December 4 file requires `python3 scripts/decision_ledger.py` to exit 0 and its bindings and document-derived pack digests to verify.

**PR #152 remains blocked on `test-results`.** The supplied review reports deletion of the tracked symlink. Its restoration falls outside this revision’s permitted edit paths. To clear the finding, the integration tree must carry forward the PR merge base’s `test-results` entry with Git mode `120000` and the identical link-target blob. The acceptance check is an empty PR diff for that path.

## 6. Open risks

An uncoordinated Capital writer can invalidate alignment. Existing receipts may lack a fingerprint needed for replay. Both require verification before an adapter enables the capability. A valid journal can also exceed the replay deadline, in which case the read returns unavailable.

## 7. 후속 작업

Implement atomic capture behind `ProducerPort`, then the Capital reconciliation record and coordinator. Enable the capability on an owned fake only after its factory passes the capture, alignment and failure cases above.
