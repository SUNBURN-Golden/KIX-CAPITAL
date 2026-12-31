# Local port seams

`tests/test_observation_port.py` exposes `run_observation_vectors(factory)` for a
fresh no-argument ObservationPort factory. Local replay is a fixture gate only,
not SEMANTIC_CONFORMANCE. `LOCAL_SYNTHETIC_JSON_SHA256_V1` uses full SHA256 local
JSON diagnostic IDs, retains full scoped keys and rejects alias collisions. No
16-byte alias, KIX-BCS encoding, domain/schema allocation or provider key is adopted.
The contract document is pinned separately at `e2a029d8ac3af7575888dac22fc4bf173ebec232`
with SHA256 `e640151bbdff15b67584337e6cdb6e95b2cc9c060f48dcc9de45df84f8de5345`;
The observation citation has its own pin. The FSM delivery is `8ba7f6c`.

Registry of Capital facade ports. A later node adds its port as a new row here and a `typing.Protocol` in `capital/ports.py`. The test in `tests/test_seams.py` fails when a Protocol has no row, or when a row says `ADOPTED` without an upstream receipt reference.

`ADOPTED` means an upstream contract has actually replaced the local implementation and a receipt (commit, review URL, or profile digest) is cited in **Upstream receipt**. None of the rows below are `ADOPTED`. Local classes are stand-ins. They are not SEMANTIC_CONFORMANCE, and they do not bind the CAP-16 exact producer/SDK tuple. That tuple stays `NOT_BOUND`.

`tests/test_producer_port.py` runs positive and negative command vectors through any `ProducerPort` factory (`run_producer_vectors(factory)`). The pinned factory is `PinnedFsmProducer`. A future adapter must pass the same vectors. Passing them is a local gateway check. It is not a SEMANTIC_CONFORMANCE profile, and it does not qualify Commerce or Protocol.

The same module exports `run_value_isolation_vectors(factory)` for additional
local ownership checks. A no-argument factory must return a fresh producer.
Both `PinnedFsmProducer` and owned `GateHttpProducer()` instances on ephemeral
`127.0.0.1` ports run the harness. It mutates actual nested first and duplicate
command results, views with a partial repayment, exported journal entries and
offer faces, and disposable draw previews. It also changes caller-owned offer
and repayment argument dictionaries and restoration journals after acceptance.
Subsequent full views, journal values, canonical state, SHA256 state digest and
original command-time idempotent results must remain equal to detached baselines.
Restored books retain the same baselines and can advance independently. The
harness registers optional `close()` cleanup for every source and restored port
as soon as it is created, including when an assertion fails.

Run with `python3 -m unittest discover -s tests -p 'test_*producer*.py' -v`.
Deliberately aliasing test doubles must fail with a named scenario, mutated path
and invariant. These checks support existing first-result claim `inv.3`
(`tests/contract_invariants.json`), non-mutation check `read.readonly.state`
(`tests/read_model_claims.json`), and FSM checks `f04.restore_digest` /
`f04.restore_duplicate` (`tests/fsm_contract_claims.json`). The scope is
caller-owned values observed through public port methods after each call. The
checks use SIMULATED / READ_ONLY_FIXTURE data and LOCAL_FAKE_GATE. CAP-16 remains
NOT_BOUND.

`tests/test_protocol_delivery.py` replays the pinned Protocol fixtures for the
refund obligation, frozen claim snapshot and bound draw through `PinnedFsmProducer`.
It exercises the variance and shared-exposure vectors through `capital.protocol`.
The observations are read-only and require caller-supplied KRW thresholds. Refund
attribution and disposition remain `NOT_BOUND` with `repair: NONE`. The upstream
workbench is labelled **POINT_F4 pool simulator — NOT an accounting ledger** and
sits outside the settlement and credit seam. [Open contract shapes](KIX_CHANGE_REQUESTS.md)

`tests/storage_conformance.py` runs storage vectors through any `StoragePort` factory (`run_storage_vectors(factory)`). `InMemoryStorage` and `FileWorkspace` pass them. A future adapter must pass the same vectors. Passing them is a local gate. It is not SEMANTIC_CONFORMANCE, and it does not bind stage5 durable transactions. CAP-11 stays `NOT_BOUND`.

`GateHttpProducer` is an opt-in stand-in (`--producer gate-fake`) for that future adapter. It speaks `{operationId, actor, action, body}` to `scripts/fake_gate.py` on `127.0.0.1`. The label is `LOCAL_FAKE_GATE`. `actor` is not authentication. A lost response is `UNKNOWN` and is not retried. `scripts/gate_faults.py --check` replays the pinned fault corpus `tests/vectors/gate_faults.json` (accept, gate 5xx, malformed JSON, dropped connection, delayed-then-lost, and a conflicting same-`operationId` replay answered `409 IDEMPOTENCY_CONFLICT`) through the real loopback facade. Passing the vectors through it is still not a SEMANTIC_CONFORMANCE profile. ProducerPort stays `NOT_BOUND`.

The optional `ProducerPort` refinement `capital.read_cut.ReadCutProducer` adds
`read_cut(*, deadline=None)` for an immutable pinned book or an owned fake.
The mandatory interface and the existing pinned `snapshot_inputs()` stay compatible.
`tests/test_read_cut.py` exports `run_read_cut_vectors(factory)` for fresh factories.
It checks full terminal histories, including deterministic refusals, separately
from the accepted F04 journal and compares fixture content across transports.
The [provisional read-cut decision](decisions/CAPITAL_FAKE_GATE_READ_CUT.md)
leaves the Capital alignment and generation checks to the portfolio consumer.
Fake-gate portfolios still report `GATE_FAKE_UNSUPPORTED`. CAP-16 stays `NOT_BOUND`.

`make_preflighted_fake_producer(root, manifest_path, expected_path)` is a second, stricter opt-in entry point: it runs the offline `capital/compat_preflight.py` check of a synthetic `kix-compat-manifest/1` bundle against a caller-pinned expected tuple before constructing the same owned `LOCAL_FAKE_GATE`. A `MISMATCH` or a bundle that declares `SEMANTIC_CONFORMANCE` raises `PreflightRejected` before any gate starts and before the first command POST. Byte `MATCHED` changes nothing semantically: `semantic_consumption` stays `HOLD` and CAP-16 stays `NOT_BOUND`. The rehearsal accepts `BOOTSTRAP` fixtures only; see `docs/COMPAT_PREFLIGHT.md` and `tests/vectors/compat/` (`READ_ONLY_FIXTURE`, `SIMULATED`).

`FakeIdpAuthorizer` is an opt-in stand-in (`--authorizer fake-idp`) for a future identity provider. `POST /api/session` then requires `Authorization: Bearer <token>` from `scripts/fake_idp.py` (HS256, strict `iss`, `aud`, `sub` placeholder, `role`, `exp`, `nbf`, `kid`, committed test-vector key that is not a credential). The bound role is the verified `role` claim; a different body role is `403 ROLE_MISMATCH`; a bad token is `401 IDP_TOKEN_REQUIRED` or `IDP_TOKEN_INVALID` and writes nothing. Later requests keep the role-scoped loopback `X-Capital-Token`, and the bootstrap organizer token is still handed out by `GET /api/state`, so this is not a security upgrade. The label is `LOCAL_FAKE_IDP`. `LocalRoleAuthorizer` and `FakeIdpAuthorizer` both pass `run_authorizer_vectors(factory)` from `capital/ports.py`. No subject, name or email reaches the workspace, event log or metrics. AuthorizerPort stays `NOT_BOUND`; identity and authentication stay `NOT_BOUND`.

`ObservationHttpAdapter` is an opt-in stand-in for a future observation adapter. It POSTs one `{"facts": [...], "bindings": [...]}` batch per `fold` call to `scripts/fake_observation.py` on `127.0.0.1`, a loopback-only stdlib server that delegates to `LocalFakeObservation`. The label is `LOCAL_FAKE_OBSERVATION`; the reply envelope must keep `mode=SIMULATED`, `binding=NOT_BOUND`, `semantic_conformance=false` and `funds_executed=false`. One fold is at most one transport attempt; a dropped, timed-out, redirected, oversized, malformed or stamp-altered reply raises an explicit error and is never retried or reported as an empty fold. Passing `run_observation_vectors(factory)` through it is still not a SEMANTIC_CONFORMANCE profile. ObservationPort stays `NOT_BOUND`.

| Port | Local implementation | Upstream contract | Readiness | Status | Upstream receipt |
| --- | --- | --- | --- | --- | --- |
| ObservationPort | `LocalFakeObservation` in `capital/observation.py`; pure synthetic fold, no recording. Opt-in `ObservationHttpAdapter` in `capital/observation_http.py` is labeled `LOCAL_FAKE_OBSERVATION` and POSTs one synthetic batch per fold to `scripts/fake_observation.py` on 127.0.0.1; that label is not an adoption. | `docs/contracts/ADAPTER_EVENT_IDENTITY.md` draft 0.1; local diagnostic profile only, not production identity or wire encoding | CAP-14 | NOT_BOUND | NONE |
| StoragePort | `InMemoryStorage` and opt-in `FileWorkspace` in `capital/store.py` | `k-stage5-durable-tx` adopted backend. The local JSON file is not that contract. | CAP-11 | NOT_BOUND | NONE |
| ProjectionPort | `SimulationProjection` in `capital/projection.py`; additive `CoaCandidateProjection` in `capital/coa.py` (`SIMULATION_FIXED_V2`, `mode=coa-candidate` only, `SYNTHETIC_UNADOPTED`) | `fin-ledger-contract` and an adopted finance chart. `SIMULATION_FIXED_V1` is `SYNTHETIC_UNADOPTED`. | CAP-13 | NOT_BOUND | NONE |
| AuthorizerPort | `LocalRoleAuthorizer` in `capital/auth.py`. Opt-in `FakeIdpAuthorizer` in `capital/idp_fake.py` is labeled `LOCAL_FAKE_IDP` and binds the session role from a fake HS256 token (`scripts/fake_idp.py`, committed test-vector key). | Identity provider plus AgentGrant/ActionPermit. Synthetic loopback roles are not authentication. | CAP-19 | NOT_BOUND | NONE |
| SignaturePort | `UnsignedSigner` default and opt-in `DevHmacSigner` in `capital/export.py` | stage7 authenticated export. Dev HMAC is `DEV_ONLY` integrity, not an external key. | CAP-15 | NOT_BOUND | NONE |
| ProducerPort | `PinnedFsmProducer` passes the raw settlement claim to the pinned credit FSM. The first accepted draw note freezes it. A bound draw requires the matching mock `COMMITTED` settlement. `capital.protocol` exposes the two read-only observers. `GateHttpProducer` is the loopback `LOCAL_FAKE_GATE`. | F04 §§2–3, 7.2, 7.5, 7.11–7.12 on delivery `8ba7f6c` supply local fixture behavior for `capital-local-facade/1` (`capital/contract/facade-v1.json`). CAP-16 still requires an adopted Protocol producer tuple and a SEMANTIC_CONFORMANCE profile. Commerce inputs come through Protocol. | CAP-16 | NOT_BOUND | NONE |
| TermsPolicyPort | `DecisionNoteTermsPolicy` in `capital/terms.py` | `f04-mock-deepening` decided revision of CREDIT_ADVANCE_F04 section 5. The local note `docs/decisions/CAPITAL_FINANCIAL_TERMS.md` is a provisional input, not an upstream adoption. | CAP-01, CAP-04 | NOT_BOUND | NONE |
| SettlementPolicyPort | `DecisionNoteSettlementPolicy` in `capital/policy.py` reads a provisional local input. The pinned settlement FSM uses B5 `REQUESTER` for partial refunds, preserving payee faces and caller-ordered distribution. The local reason-class split is `SHADOW_NOT_APPLIED`. | F01–F03 §§3–5, 7.6, 9.2 on delivery `8ba7f6c` supply mock behavior. Requester setoff, legal refund-debtor binding and refund-versus-note priority are open. [Settlement policy note](decisions/CAPITAL_SETTLEMENT_POLICY.md) | CAP-02, CAP-05, CAP-06 | NOT_BOUND | NONE |
| UnderwritingPort | `DecisionNoteUnderwriting` in `capital/underwriting.py` | `cr-04-underwriting-consent` plus `ai-delegation-contract-mock`. The local note's `underwriting_depth` is a provisional input; the record is a proposal, not a consent artifact. | CAP-01 | NOT_BOUND | NONE |
| SetoffQuotePort | `DecisionNoteSetoff` in `capital/setoff.py` | `cr-05` payout observation plus `cr-07-delinquency-recovery` and `settlement-policy-deepening`. The local notes' `collateral_execution.primary` and class table are provisional inputs; the quote is a proposal, never an execution. The SIMULATED overlay recovery ledger in `capital/recovery.py` reuses its arithmetic under `CAPITAL_DEFAULT_RECOVERY.md`; operator postings remain local memos, and loss-reserve and real collection bindings remain NOT_BOUND. | CAP-04 | NOT_BOUND | NONE |
| ShadowPolicyPort | `DecisionNoteShadow` in `capital/shadow.py` | `fin-multi-payee-refund-proof` and `ps-03-resale-contract` plus `settlement-policy-deepening`. The local notes' reason-class table and resale triggers are provisional inputs; single-claim participation posting, claim-slice size and price and the UC1-UC4 partition read their ratio, cap, advance and tier rates from the settlement and terms notes at runtime and an optional read-only `registry_check` consumes the provisional overlay claim-slice registry (shared caps/base and holder-first impairment/recourse under `CAPITAL_CLAIM_SLICE_REGISTRY.md`). The additive `participation_replay` composes the disposable multi-claim/window calculator in `capital/participation.py` (read by `python3 -m capital.participation`): it loads the eight `CAPITAL_PARTICIPATION_WINDOW.md` entries and the settlement `revenue_participation` terms at runtime and returns one bounded `capital-participation-book-v1` replay with an event trace, statement revisions and window/term status — a separate disposable result, not an HTTP route and not a predecessor response change. The predecessor single-claim vectors keep their `SHADOW_DEFERRED` rows; the remaining deferrals (third-party slice semantics beyond the read-only registry check, the 180-day late-cash timer, the D+1 payout batch and provider return) stay `SHADOW_DEFERRED`. Every result is `SHADOW_NOT_APPLIED` with constant false flags, never an applied distribution or a funds movement. | CAP-02, CAP-03, CAP-05, CAP-06 | NOT_BOUND | NONE |

어댑터 정체성의 로컬 CLAIM_CONFORMANCE: `tests/adapter_identity_claims.json`과 `python3 scripts/adapter_identity_claims_check.py --execute` (SIMULATED, facade analogue, method divergence 명시). 운영 절차는 [adapter-identity-claims](OPERATOR_HANDBOOK_KO.md#adapter-identity-claims)를 참조한다. 체크아웃 없는 drift는 SKIPPED다.

### ShadowPolicyPort multi-payee allocation

`DecisionNoteShadow.multipayee_allocation(payload: bytes) -> dict` accepts one
UTF-8 JSON snapshot. The raw bytes preserve duplicate keys and the size
boundary. `capital/multipayee_shadow.py` loads the six
[provisional input decisions](decisions/CAPITAL_MULTIPAYEE_SHADOW.md).
The adapter supplies the frozen settlement and shadow notes, the shadow
envelope, canonical JSON and `capped_pro_rata`. It reads class IDs in
`allocation_order.value.class_table_ordered` order and uses each original
remaining obligation as both weight and cap. The class budget is the smaller
of cash left and total class obligations. Zero-obligation classes keep zero
rows. Equal remainders go to ascending ASCII payee labels.

Constructor overrides `path`, `shadow_path` and `multipayee_path` are exclusive.
A service with a selected `DecisionNoteSettlementPolicy` supplies its already
read note to the default allocation adapter. Explicit shadow port injection
takes precedence. Missing terms alone have no effect on this calculation.
The port neither imports the FSM nor carries state from one cut to another.
Upstream binding remains `NOT_BOUND` and production remains `NOT_AUTHORIZED`.

### ShadowPolicyPort replacement gate

`tests/shadow_conformance.py` provides `run_shadow_vectors(factory)` for `ShadowPolicyPort` replacements. `factory(profile)` returns a fresh port for each case. Use the adopted provisional notes for `bound`. Use `settlement_missing`, `terms_missing`, `shadow_missing` and `multipayee_missing` for an absent named note. The corresponding `settlement_malformed`, `terms_malformed`, `shadow_malformed` and `multipayee_malformed` profiles use the runner’s `MALFORMED` bytes. Keep all other notes available. For `multipayee_override`, use `reduced_capacity_note()` as an exclusive override. Its two-row limit defers the three-row fixture and changes the source hash. The runner calls the same port twice per case and checks exact values and types, digests, input preservation, and detached results. It checks that each mutable container in the first result stays at its original path after the second call. It returns the passing case IDs and reports the case, method, and field path on failure.

Run `python3 -m unittest discover -s tests -p 'test_shadow_conformance.py' -v` to exercise `DecisionNoteShadow`, a port-only forwarding adapter, and faulty adapters against `tests/vectors/shadow_conformance.json`. The `SIMULATED` and `READ_ONLY_FIXTURE` corpus covers all nine methods across all ten profiles, including status, largest-remainder division and single-cut allocation. For `participation_replay`, only empty-book rejection and unavailable settlement policy are exercised. Window calculations remain outside this gate. Passing establishes local port conformance only. Upstream `SEMANTIC_CONFORMANCE` remains unclaimed, with binding `NOT_BOUND` and receipt `NONE`.

Computation cases reference a named input and a hand-calculated expected body. The runner adds the fixed envelope fields and checks the digests independently. [Shadow decision §§3.3–3.7](decisions/CAPITAL_SHADOW_POLICY.md), [Claim-slice registry decision](decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md)

### ProjectionPort replacement gate

From a test with the repository root and `tests/` on the Python import path,
call `run_projection_vectors(factory, *, profile, corpus_path=DEFAULT_CORPUS)`
from `tests/projection_conformance.py`. Each `factory()` must return a fresh
object. The runner calls only `port.project(journal, evidence)` with two
positional arguments. Structural adapters need no base class. Select a profile
explicitly to match the result shape.

- `SIMULATION_FIXED_V1` exercises `SimulationProjection`. Every journal row
  has an entry, including lifecycle steps with no lines. The runner checks
  the full claim and advance read model and the synthetic accounts by ID.
- `SIMULATION_FIXED_V2` exercises `CoaCandidateProjection` with default KRW,
  day zero and an empty overlay. Only entries with lines appear. The runner
  checks all chart statuses, dimensions, subledger, asset/day groups and memo
  balances. Account 1000 can be negative. Account 1100 tracks outstanding
  principal. Allowance and reserve pool remain `NOT_BOUND`.

Return a detached JSON-shaped result on every call, preserving the original
inputs even on errors. The runner reuses instances across different books and
changes caller-owned inputs and results after return. Both profiles must match
their own literal outputs, including types and order of rows. The runner
recalculates debit and credit totals and checks each advance and the book
against independent drawn, repaid and outstanding amounts. A partial refund
preserves claim and payee faces and adds no payment entry.

The rejection cases require exactly `capital.projection.ProjectionError` with
`code == 'PROJECTION_INVARIANT'` and successful reuse afterwards. They cover
non-list arguments, malformed journal rows or operations, missing or duplicate
offers, duplicate transaction IDs or draws, invalid amounts, premature or excess
repayment, duplicate claims or payees, inconsistent gross, faces or refunds,
and real-effect flags on evidence. The port consumes an accepted journal.
These examples do not define additional FSM transitions.

The runner returns deterministic profile counts and labels. Adapter failures
raise `AssertionError` with the case and check. Invalid corpora raise
`ValueError`. Alternate fixtures can be passed directly. The test bounds are
256 KiB, 40 cases, 32 journal rows and four evidence views per successful case.
The read-only command `python3 scripts/projection_vectors.py --check [--file PATH]`
also requires the raw SHA256 of `tests/vectors/projection_vectors.json`, even
for a copy. It runs both profiles without a Protocol checkout.

`LOCAL_PORT_CONFORMANCE` applies only to this `SIMULATED` / `READ_ONLY_FIXTURE`
corpus. The candidate calls V1 internally. Agreement cannot qualify a service
adapter, overlay postings, accounting policy or upstream semantics. Both charts
remain `SYNTHETIC_UNADOPTED`. CAP-13 stays `NOT_BOUND` with receipt `NONE`.
