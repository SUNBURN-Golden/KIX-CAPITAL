# KIX Capital

## Recovery order rehearsal

Compare two to four caller-supplied recovery orders on copies of a local synthetic
workspace you select. The example inputs and independently worked balances are in
`tests/vectors/recovery_compare/`.

```sh
python3 -m capital.recovery_compare --workspace tests/vectors/recovery_compare/reversal --spec tests/vectors/recovery_compare/reversal/orders.json
python3 -m unittest discover -s tests -p test_recovery_compare.py -v
```

The CLI audits `workspace.json` using evidence from its sibling
`recovery-context.json` and prints canonical `SIMULATED_DISPOSABLE_COMPARISON`
JSON. The reversal fixture recovers 100,000 KRW in either order, with 80,000 KRW
going to the first advance and 20,000 KRW to the second. See the
[integration contract](docs/INTEGRATION.md#recovery-order-rehearsal) for input and evidence fields.

### Offline recovery order review (SIMULATED)

Save the rehearsal JSON, then render it as a standalone Korean page. Use new
paths outside the source workspace because shell redirection opens files
before validation.

```sh
python3 -m capital.recovery_compare --workspace tests/vectors/recovery_compare/exhaustion --spec tests/vectors/recovery_compare/exhaustion/orders.json > /tmp/recovery-comparison.json
python3 -m capital.recovery_review --report /tmp/recovery-comparison.json > /tmp/recovery-review.html
```

Open the UTF-8 HTML locally. The renderer reads only the supplied JSON
(`--report -` for stdin). It copies integer KRW values and signed differences
in caller order. Compare each attempt's before and after balances, allocations,
refusals and exhausted sources. Recorded workspace references and disposable
`SIMULATED_SCENARIO_RECEIPT` entries appear separately. The page has no
posting controls or network dependencies and assigns no priority.

`COMPLETE` exits 0 even when individual attempts were refused. A report-level
`REFUSED` or `UNSUPPORTED` produces a diagnostic page and exits 1. Invalid
input exits 1 without HTML. Argument errors exit 2.
See the [operator handbook](docs/OPERATOR_HANDBOOK_KO.md#recovery-order-review-page).
Run `python3 -m unittest discover -s tests -p test_recovery_review.py -v`
and `python3 scripts/docs_surface.py --check`.

## Offline draw order rehearsal

```sh
python3 -m capital.draw_order --workspace SNAPSHOT_DIR --advance sim-a --advance sim-b
```

Select two to four distinct, already-approved advances. The stdlib CLI audits one
capture of `workspace.json`, then evaluates every sorted permutation (2, 6 or 24)
in separate memory services through existing underwriting and draw commands.
`KIX_CAPITAL_DRAW_ORDER_REHEARSAL_V1` canonical JSON is labeled `SIMULATED`.
Each step includes the preceding U1–U6 record, actual receipt or API refusal,
claim reservation and advance/slice exposure movements. Advisory failures can
coexist with accepted draws. Final risk includes the whole portfolio and the
existing per-advance reserve flooring; requirements do not mean funded reserves.

The report hashes exact workspace bytes, full fixture inputs and comparison-time
policy inputs, including provisional terms, bounds, slice and recovery policies.
It neither recommends an ordering nor establishes allocation priority. No source
write/lock, signing key, network, clock advance or live batch is used. Exit 0
means all rehearsals completed, including business refusals; exit 1 means invalid
inputs or incomplete replay; argparse misuse exits 2. Historical policy provenance,
authentication and reserve funding remain `NOT_BOUND`. An earlier UNKNOWN without
persisted evidence is unknowable. See [integration contract](docs/INTEGRATION.md),
[operator handbook](docs/OPERATOR_HANDBOOK_KO.md) and `tests/test_draw_order.py`.
Fixtures are embedded in tests; this node adds no `tests/vectors/` files.
## Disposable workspace relocation rehearsal

```sh
python3 scripts/relocation_rehearsal.py
python3 scripts/relocation_rehearsal.py --case unsigned
python3 scripts/relocation_rehearsal.py --case dev-keyset
```

The stdlib harness builds a temporary zipapp and creates bounded synthetic repayment,
default/write-off and claim-slice history. After stopping and reaping its writer, it
audits a captured document, preserves a separate untouched capture, physically moves
the workspace into a different runtime directory, and starts the staged zipapp from
an unrelated directory with `PYTHONPATH` removed and Python flags `-I -S -B`.
Isolated mode and disabled site initialization keep startup hooks out of the child.
All rehearsal writes are disposable.
It accepts no live workspace argument and stages only the archive, `workspace.json`
and, in the separate DEV_ONLY-keyset case, a synthetic keyset at exact mode 0600.
The harness requires verified DEV_ONLY export integrity in the keyset case and
an unsigned export manifest in the unsigned case. The zipapp itself is unsigned.

`KIX_CAPITAL_RELOCATION_REHEARSAL_V1` JSON reports matching F04/overlay digests,
receipt and journal hashes, statement totals, reconciliation, bundled policy provenance,
session fencing, first-result replay and three corrupt-copy refusals. Exit codes:
0 all cases pass, 1 rehearsal failure, 2 argument misuse. Reports omit tokens, keysets,
key bytes, paths and raw subprocess diagnostics. The keyset is never bundled.
Results are `SIMULATED`, `LOCAL_FILE_WORKSPACE`, `funds_executed: false`.
No backup service, live snapshot copying, automatic repair, disaster-recovery
certification or cross-host fencing is provided. CAP-11/stage5 and stage7 remain
`NOT_BOUND`; shared-HMAC integrity is not authentication. See
[the integration contract](docs/INTEGRATION.md#workspace-relocation-rehearsal) and
[measured validation](docs/VALIDATION.md#workspace-relocation-rehearsal).

## Offline portfolio aging and watch migrations

```sh
python3 -m capital.portfolio_migrations --before SNAPSHOT_A --after SNAPSHOT_B
```

Both directories explicitly supply `workspace.json`. This stdlib CLI calls the
existing portfolio comparison checks once and emits additive, deterministic
`KIX_CAPITAL_PORTFOLIO_MIGRATIONS_V1` JSON. It leaves the comparison report and both
snapshot trees unchanged, taking no workspace locks. Exit codes: 0 comparable,
1 non-comparable/input or reconciliation failure, 2 argument misuse. Failures
retain diagnostics and return `NON_COMPARABLE` with `matrices: null`.

Portfolio and sorted synthetic-beneficiary matrices show observed aging and
watch-status endpoint transitions. Every cell carries advance count, separate
before/after principal KRW and positive-principal endpoint counts. Row/column
totals reconcile to endpoint views; beneficiary matrices sum to the portfolio.
The population includes all draws, even closed or zero-principal advances.
`ABSENT_BEFORE` / `ABSENT_AFTER` mean missing endpoints, never repayment; closure
remains present. Compatible journal prefixes normally retain all historical draws.

All results are `SIMULATED`. Clock aging, principal reductions, defaults and new
draws are observations, with no actual-payment, causal or transition-probability
inference. Historical policy provenance, authentication, common ownership and
actual payments remain `NOT_BOUND`; no funds execute. No scoring, history database,
forecast, HTTP/UI or portfolio-cashflow-desk changes are included. See
`tests/test_portfolio_migrations.py`, `docs/INTEGRATION.md` and `docs/VALIDATION.md`.

## Offline portfolio history comparison

```sh
python3 -m capital.portfolio_compare --before SNAPSHOT_A --after SNAPSHOT_B
```

Both explicitly supplied directories must contain `workspace.json`. The stdlib CLI
audits captured bytes, restores read-only memory services, and recomputes existing risk
and covenant views. Deterministic `KIX_CAPITAL_PORTFOLIO_COMPARISON_V1` JSON includes
input hashes, comparability reasons, per-advance and synthetic-beneficiary exposure,
maturity/aging, reserve-requirement and watch-list changes, and additive reconciliation.
Deltas are after minus before. Exit codes: 0 comparable, 1 non-comparable/input failure,
2 argument misuse. Incompatible inputs return `NON_COMPARABLE` with `changes: null`.

Comparison requires matching local fixture and policy-input digests, usable required
terms and applicable margin terms, nondecreasing `sim_day`, compatible F04/overlay
journal prefixes, stable mappings/draw gates and compatible terms bindings. Fixture
profiles and beneficiary mappings must match too. The required terms are
`interest_rate`, `term`, `default_loss_treatment`, `reserve`, `additional_margin`
and `underwriting_depth`; they must pass the decision-note validators even on an
empty book. Matching digests alone do not establish policy completeness.
Neither input tree is written or locked. Results are `SIMULATED` observed differences;
they infer neither actual payments
nor causation. Historical policy provenance, authentication, common ownership and actual
payments remain `NOT_BOUND`. No reserve is booked; reserve funding/coverage remains
`NOT_BOUND`. Collection, import, forecasting, what-if scenarios and a history database
are out of scope. See `tests/test_portfolio_compare.py`, `docs/INTEGRATION.md` and
`docs/VALIDATION.md` for the contract and actual verification evidence.

## Offline evidence cross-cut check

```sh
python3 -m capital.evidence_crosscut --workspace WS.json --manifest MANIFEST.json --facts FACTS_DIR
```

The stdlib CLI reads each explicit input once — no lock, no write, no repair —
and verifies it with `audit_workspace_bytes`, `verify_manifest`, and the
`facts.verify_raw_pages` replay core over the captured page bytes. The cross-cut
check shares its bounded page reader with `capital.verify --facts`. It compares
the F04 journal content, replayed `state_digest` and `journal_length`, overlay
presence, content and digest, and the fixture digest across all three artifacts.
Deterministic `KIX_CAPITAL_EVIDENCE_CROSSCUT_V1` JSON reports one
`MATCHED`/`MISMATCH`/`NOT_CHECKED` status per check. Exit codes: 0 matched,
1 any failed input or cross mismatch, 2 argument misuse.

Individually valid artifacts captured from different cuts fail with named
`CROSS_*` reasons — `CROSS_JOURNAL_CONTENT_MISMATCH`,
`CROSS_STATE_DIGEST_MISMATCH`, `CROSS_OVERLAY_PRESENCE_MISMATCH`,
`CROSS_OVERLAY_CONTENT_MISMATCH`, `CROSS_OVERLAY_DIGEST_MISMATCH`,
`CROSS_FIXTURES_MISMATCH`, `CROSS_JOURNAL_REPLAY_FAILED` —
even when every artifact's internal hashes verify. A missing or failed input
leaves the dependent checks `NOT_CHECKED`. Optional `--key-file`/`--keyset-file`
use the existing DEV_ONLY loaders for the manifest signature only. This is
local SIMULATED consistency evidence: page collection, SQL projection checks,
new manifest formats, signing, source authentication and detecting wholesale
replacement by a fully consistent alternative book are out of scope;
`wholesale_replacement` stays `NOT_DETECTABLE`. See
`tests/test_evidence_crosscut.py`, `docs/INTEGRATION.md` and
`docs/VALIDATION.md`.
## Offline synthetic observation investigation

Run `python3 scripts/observation_triage.py --input tests/vectors/observation_triage/input.json`.
The stdlib CLI reads one explicit local regular file, calls `ObservationPort` once,
and prints deterministic diagnostic JSON. Follow the top-level delivery indices in
supplied order, find their groups and variants, then inspect normalized conflict
fields and each variant's explicit scoped-operation binding. Identical redelivery
and changed transmission metadata have separate reasons. Keep every conflicting
variant unresolved: the first content is a comparison reference only.

The pinned example and named cases live under `tests/vectors/observation_triage/`;
run `python3 scripts/observation_triage_vectors.py --check` to check them read-only.
Reports remain SIMULATED, applied=false, funds_executed=false and NOT_BOUND;
conflicts and unmatched observations exit 0. Invalid input exits 1, argument
misuse 2, adapter/internal failure 3. There is no posting, resolution command,
authentication, financial recording or workspace mutation. See
`docs/INTEGRATION.md` for input limits and the report contract.

## Synthetic provider observation fold

`tests/vectors/provider_facts.json` pins synthetic identity cases. Run
`python3 scripts/observation_vectors.py --check` (read-only; exit 1 on drift).
`LocalFakeObservation` implements `ObservationPort.fold(facts, *, bindings)` in process.
All outputs are SIMULATED, applied=false, funds_executed=false. There are no network
calls, recording commands, or state effects. CAP-14 and CAP-16 remain NOT_BOUND;
this is not authenticated provider evidence or SEMANTIC_CONFORMANCE.

`ObservationHttpAdapter` (`capital/observation_http.py`, label
`LOCAL_FAKE_OBSERVATION`) is an opt-in test/development entry point that
exercises the same fold over a bounded loopback fake
(`scripts/fake_observation.py`, `127.0.0.1` only, delegating to
`LocalFakeObservation`). One fold is at most one POST; lost, redirected,
oversized, malformed or dishonestly stamped replies raise explicit errors and
are never retried. `tests/test_observation_http.py` runs the pinned vectors
over that transport plus the fault cases. The adapter stays NOT_BOUND and is
not SEMANTIC_CONFORMANCE.

로컬 합성 데이터로 Capital의 정산 근거 → 제안 → 모의 승인 → 노출 기록 → 상환 메모 → 종결·재생 검증을 연결하는 개발용 제품입니다. **전체 Capital 청사진 완료·실대출·신용심사·운영 출시가 아닙니다.**

## Capital-local named journeys (SIMULATED)

`python3 scripts/sim_journeys.py --check` runs ten named synthetic journeys in
the `integrated-journeys` acceptance stage, covering T03-sim through T06-sim,
N1-sim through N5-sim and C1-sim. The N and C identifiers are Capital-local. All retain `funds_executed: false`,
`integrated: false`, and `qualification_claimed: false`.

- N1-sim: disposable ScenarioReplaySource margin call, inclusive uncured deadline,
  acceleration and a human-facing DEFAULT_ELIGIBLE proposal; no F04 default call.
  Pin: `tests/golden/journey_n1_sim.json`.
- N2-sim: agent HUMAN_PENDING proposal, organizer repayment citing proposal_id,
  citation-bearing receipt (`effects_executed: false` for the agent), and auditor
  receipt/journal correlation plus offline manifest/workspace verification and tamper refusal.
  Pin: `tests/golden/journey_n2_sim.json`.
- N3-sim: interest-only payment on day 15, final principal-bearing payment on day 30,
  advisory CLEAR, then explicit close. Expected allocations and fractional carry are
  calculated independently from adopted terms. Pin: `tests/golden/journey_n3_sim.json`.
- N4-sim: human default on the adopted eligibility day, bounded recovery, refusal one
  day before write-off eligibility, explicit write-off at the boundary, then late
  recovery. No F04 revival or interest beyond the stop day; loss-reserve absorption
  is zero and `NOT_BOUND`. Pin: `tests/golden/journey_n4_sim.json`.
- N5-sim: holder-first shared-source conservation with slice recourse before advance
  recovery and the reverse, each on its own disposable loopback book. Synthetic
  refund impairment, stale quotes, duplicate slice admission, source overruns and
  all seven agent write refusals are checked against HTTP receipts and journals.
  Pin: `tests/golden/journey_n5_sim.json`. Run only this journey with
  `python3 scripts/sim_journeys.py --journey N5-sim --check`.
- C1-sim compares three copies of the same disposable margin call. The quoted
  minimum paid on the inclusive deadline records `CURED` on the next clock tick.
  One KRW less leaves a breach. A late payment reduces principal while the
  acceleration stands. Only an explicit organizer command records default.
  Run `python3 scripts/sim_journeys.py --journey C1-sim --check` to compare
  receipts and journal transitions with `tests/golden/journey_c1_sim.json`.

N3-sim and N4-sim restart file workspaces, preserve original posting receipt cores
and both digests, and probe duplicates/conflicting identities without a second economic
effect. Each verifies a V3 manifest, read-only workspace audit and every facts page
(limit 3, through the terminal cursor), including truncated/tampered evidence refusal.
N4 uses a `SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT` on a disposable settlement book.
After closing it, the ordinary workspace server reopens immutable `READ_ONLY_FIXTURE`
inputs; the exported cut describes that reopened context, not a persisted settlement
book. Existing principal-only journeys and their six goldens remain unchanged.
No COA payment postings, allowance mechanics or upstream qualification are added.

N5's changing `ScenarioReplaySource` exists only for the disposable in-process
journey. Settlement events are `SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT` /
`DISPOSABLE_BOOK_ONLY`; this makes no persistence claim for changing sources.
Workspace fixtures remain immutable `READ_ONLY_FIXTURE`. Slice entries remain
`SIMULATED` / `SHADOW_NOT_APPLIED`, recovery is a simulated recorded posting,
`funds_executed: false`, `integrated: false`, `qualification_claimed: false`;
reserve binding is `NOT_BOUND`. Synthetic approver labels are unauthenticated
simulation controls. No provider, bank, KYC or real funds are involved.

No real funds, providers or authentication; proposals remain process-memory memos.

## DEV_ONLY keyset integrity

Opt in with `python3 -m capital.server --workspace ./var/capital-workspace --dev-keyset`.
This creates `export-dev-keyset.json` mode 0600. Verify a saved manifest offline with
`python3 -m capital.verify manifest.json --keyset-file ./var/capital-workspace/export-dev-keyset.json`.
This is shared-HMAC integrity only, not authentication; stage7 remains NOT_BOUND.
See [integration](docs/INTEGRATION.md#dev-only-keyset) for explicit local rotation.
Synthetic fixtures `tests/vectors/dev-keyset-active.json` and
`tests/vectors/dev-keyset-retired.json` are pinned by `scripts/manifest_vectors.py --check`.

Audit an explicit saved collection under one snapshot with the stdlib-only CLI:

```sh
python3 -m capital.signature_inventory --keyset-file SNAPSHOT.json A.json B.json
```

The keyset is loaded once, requires exact mode 0600 and is never created or repaired.
Copy committed synthetic fixtures to temporary files and `chmod 0600` the copies
before loading. Retirement reflects only the supplied snapshot, not historical
validity or a production revocation policy. This is DEV_ONLY local integrity;
`authentication: NOT_BOUND`, `stage7_authenticated_export: false`, and
`funds_executed: false` apply to every report.
Limits are 1–100 explicit paths, 8 MiB per manifest, 64 MiB aggregate manifest bytes,
128 JSON container levels and the existing 65,536-byte keyset limit. Both the
snapshot and manifests must be regular files reached without symlinks in any
path component.
One deterministic JSON line preserves input order and contains declared digest,
kid, input errors and existing verifier outcomes. Report fields containing
loaded key material are set to null while verification uses the original inputs.
When the snapshot fails to load, `path`, `content_digest`, and `kid` are null
and the input order identifies each row.
The audit is read-only. Exit 0 means every content check passed with a loaded
snapshot. Unsigned results still have signature `NOT_BOUND`. Exit 1 means a
failed or incomplete audit. Exit 2 means argument misuse. See the
[report contract](docs/INTEGRATION.md#signature-inventory) for summary semantics.

## 실행

Python 3.10 이상, runtime 패키지 설치나 DB 없이 실행합니다.

```sh
python3 -m capital.server
# http://127.0.0.1:8765
# 기본값은 프로세스 메모리입니다. 재시작하면 제안과 receipt가 사라집니다.

python3 -m capital.server --workspace ./var/capital-workspace
# 옵트인 로컬 JSON 작업공간. 재시작 시 receipt·저널을 복원하고 instance_id는 새로 발급합니다.
# state/export의 durable 값은 LOCAL_FILE_WORKSPACE 입니다. stage5 내구 거래가 아닙니다.
```

Two loopback services in one Python process keep their `SIMULATED` histories,
receipts and proposals independent, even when identifiers match. Use distinct
`--workspace` directories for file-backed services. Reopening one workspace
restores its journal and receipts and issues a fresh local session. A separate
mode-0600 `DEV_ONLY` keyset per workspace provides shared-HMAC integrity.
Identity and authentication remain `NOT_BOUND`. [Local workspace contract](docs/INTEGRATION.md#opt-in-local-file-workspace)

## 로컬 아티팩트

0.2.0은 [번들링 결정](docs/decisions/CAPITAL_ARTIFACT_BUNDLING.md)에 따라 최상위 `docs/decisions/*.md` 전부, `docs/CAP_COVERAGE.md`, `scripts/decision_ledger.py`만 런타임 입력으로 추가합니다. 각 파일의 원본 바이트 SHA256은 `RELEASE-MANIFEST.json`에 있습니다. 테스트·keyset·workspace는 포함하지 않습니다. `.pyz`는 빌드 시점 노트 바이트를 서빙하며 이후 체크아웃 편집을 추적하지 않습니다.

조건·심사·state terms 스냅샷과 결정 인덱스 본문의 `note_sha256`은 `CAPITAL_FINANCIAL_TERMS.md`, 정책은 `CAPITAL_SETTLEMENT_POLICY.md`, 결정 행은 각자 이름의 노트 해시입니다. `notes_source`는 `CHECKOUT`, `BUNDLED_IN_ARTIFACT`, `OVERRIDE_FILE`, `NONE` 중 하나입니다. `--terms-note PATH` / `--policy-note PATH`가 우선하며, 없거나 잘못된 override는 번들로 돌아가지 않고 기존 `NOT_BOUND` 경로를 따릅니다. 읽을 수 있는 무효 노트는 출처와 실제 바이트 해시를 보존하고, 읽지 못하면 `NONE`/null입니다. 누락된 expected 결정 행은 `PENDING`입니다. 번들 실행도 SIMULATED/provisional이며 운영 승인·상위 채택이 아닙니다.

`python3 scripts/build_release.py --out dist`가 체크아웃 없이 실행하는 stdlib zipapp `dist/capital-<version>.pyz`를 만듭니다. 버전은 `capital/__init__.py`의 `__version__` 하나만 사용합니다. `--version`이 `kix-capital <version>`을 출력하고, `GET /api/state`의 `version`도 그 값입니다.

이 파일은 서명되지 않은 로컬 시뮬레이션 아티팩트입니다 (`LOCAL_SIMULATION_ARTIFACT`, `signed: false`, `published: false`). PyPI 게시, 외부 서명, 배포가 아닙니다. 같은 인터프리터에서 두 번 빌드하면 SHA256이 같습니다. 플랫폼 간 재현을 주장하지 않습니다.

```sh
python3 scripts/build_release.py --out dist
python3 dist/capital-0.2.0.pyz --version
python3 dist/capital-0.2.0.pyz
python3 dist/capital-0.2.0.pyz --workspace ./var/capital-workspace
python3 scripts/smoke_release.py dist/capital-0.2.0.pyz
```

최신 Chromium/Chrome/Edge에서 열어 주세요. 주소는 `127.0.0.1`이며 외부 host/Origin 요청을 거절합니다. 기본 메모리 상태는 서버 재시작 시 사라집니다. `--workspace`는 개발용 단일 파일이며 DB·inbox/outbox·다른 호스트 fencing이 아닙니다. 손상되거나 잠긴 파일은 빈 장부로 시작하지 않고 쓰기를 거절합니다. 금액·역할·공연은 합성 fixture만 사용하며 실명·계좌·신용정보 입력란이 없습니다.

## 구현과 경계

- Capital 전용 loopback API와 웹 화면, 포트폴리오, fixture-v1 세 건과 `CAPITAL-DEMO-BOOK-V1` 합성 북 10건(`SYNTHETIC_FIXTURE_PROFILE`, pinned `SettlementMachine` replay만으로 만든 대형 액면)의 정산/환불 fixture.
- Protocol의 F04 상태기계를 정확한 소스 SHA 및 파일 hash에 고정한 로컬 참조 adapter. 산술·원본 FSM은 수정하지 않습니다.
- 같은 operation의 최초 결과/충돌 검사, 공유 액면 경합, 부분 상환·미이행·종결, 재생 일치.
- 응답 유실 시 UNKNOWN, 브라우저 새로고침 뒤 원 receipt 조회, 새 쓰기 차단. 자동 재시도 없음.
- API는 별도의 `UNBOUND` 목 draw를 허용하는 F04 의미를 유지합니다. 화면의 기본 여정은 정산 결합을 먼저 요구합니다.
- F01–F03 고정 시나리오 9개·35단계: 부족 현금의 배정 순서 비교, 부분/전액 환불, 회수 의무, 중복/상충 관측, 늦은 현금. 별도 메모리에서 재생하며 작업 중 제안을 변경하지 않습니다.
- 선택 제안의 읽기 전용 인출 사전점검과 20개 청사진 요구사항의 구현/결정/연동 선행 필터.
- 잠정 금융 조건 오버레이(`GET /api/terms`). `docs/decisions/CAPITAL_FINANCIAL_TERMS.md`의 ADOPTED 값만 읽고, 라벨은 simulated overlay이며 청약·벤더 FSM 산술·실자금이 아닙니다. 노트가 없으면 `terms not bound`입니다. zipapp도 번들된 잠정 노트에서 같은 값을 읽고 `notes_source=BUNDLED_IN_ARTIFACT`를 보고합니다.
- 읽기 전용 상환 배정 견적(`GET /api/terms/{advance_id}/allocation`). 가상의 `cash`·`as_of_day`만 받아 노트의 결정 순서(DEFAULT_INTEREST → INTEREST → PRINCIPAL)로 나누고, 계약이자·만기 후 연체이자를 정확한 유리수에서 1원 내림으로 보여 줍니다. `fsm_repay`는 원금 몫이 있을 때만 들고, `close_ready`는 가상 지급 뒤 잔액·이자가 모두 0일 때만 true입니다. FSM 저널·수령·예약은 그대로이고 아무것도 저장하지 않습니다.
- 읽기 전용 상계·회수 제안 견적(`GET /api/terms/{advance_id}/setoff`). 결합된 불변 정산 조회에서 수익자 매핑 수취인 줄(CAPITAL-ALLOC-V1 상대방 수익 클래스)에 이미 배정된 현금만 세어 `min(미상환 노출, 그 현금)`을 제안하고 노트의 상환 순서로 나눕니다. 회수 의무 아래의 현금은 세지 않고 배정이 없으면 `ALLOCATION_NOT_OBSERVED`로 0을 보고합니다. `fsm_repay`는 원금 몫뿐이고 집행 권한은 노트의 사람 2인에 머뭅니다. `proposal_only`는 true이고 `applied`는 false이며 receipt·예약·`state_digest`·`operation_count`는 바뀌지 않습니다. 청약도 집행도 아닙니다.
- 읽기 전용 포트폴리오 조건 롤업(`GET /api/terms/portfolio`). 모든 모의 노출을 한 줄씩 보여 주고, 각 줄은 등급·가정 인출일 출처·만기일·만기 경과일·계약/연체 이자(정확한 유리수, 1원 내림)·연환산 총비용 bps와 노트의 `all_in_cost_cap_bps_annual`에 대한 `cap_check` PASS/FAIL을 담습니다. 합계 줄은 유리수를 먼저 더한 뒤 한 번만 내림합니다. 롤업은 의도적으로 질의의 가정 일수(`draw_day`, `as_of_day`)를 쓰며 `draw_day_source`(`QUERY_PARAMETER` 또는 `DEFAULT`)가 그 사실을 표시합니다. 기록된 시계는 오버레이 원장(`GET /api/overlay`)의 `sim_day`와 노출별 `draw_day`에 있고 롤업은 그것을 읽지 않습니다. 노트가 없으면 숫자 없이 `terms not bound`입니다. 이 롤업은 노출 버킷·집중도 한도·준비금·환불 충격 스트레스를 계산하지 않으며, 그것들은 `GET /api/risk`(기록된 `sim_day`, 질의 문자열 없음)에서 읽기 전용으로 봅니다.
- 시뮬레이션 오버레이 원장(`GET /api/overlay`, `POST /api/overlay/commands`). 조직자만 명시적 `advance_day`(`from_sim_day`→`to_sim_day`, CAS·단조 증가·1회 최대 366일)로 논리 시계 `sim_day`를 전진시키고, 같은 저장 한 번에 `CAPITAL-TERMS-V1`의 ACT/365 단리 이자 메모(등급은 인출 영수증의 `settlement_gate`, 만기 후 연체이자, 정확한 유리수의 누적 내림과 이월 잔액)를 게시합니다. 상환 배정 제안·읽기 전용 `close_ready`·유실 응답 조회(`?operation_id=`)를 제공하고, F04 저널·`state_digest`·`tests/golden/demo.json`은 바꾸지 않으며 FSM을 막지도 않습니다. 오버레이는 워크스페이스 envelope v2의 `overlay` 섹션에 저장되고 재시작 때 fold로 복원하며, 손상되면 fail-closed(`WORKSPACE_UNREADABLE`)이고 빈 오버레이로 대체하지 않습니다. 노트가 `NOT_BOUND`이면 `terms not bound`로 거절하고 아무것도 계산하지 않습니다. `capital/margin.py`가 모든 `advance_day`마다 `additional_margin` 규칙을 평가합니다(`GET /api/overlay`의 `margin` 블록, 행별 `margin`). 마진콜은 `outstanding > floor(eligible_face × advance_rate_bps / 10000)`인 첫 틱에 발화해 `cure_deadline = day + 5`를 기록하고, 부분 상환으로 한도 안에 들어오면 치유(`margin_cure`)가 오버레이 저널에 남으며, 미치유 시 `ACCELERATED`(`maturity := cure_deadline`, `default_eligible_day = maturity + 10 + 1`)가 되어 사람 운영자용 `DEFAULT_ELIGIBLE` 제안만 만듭니다. F04 `default`는 호출하지 않습니다. 워크스페이스 정산 조회는 불변이므로 거기서는 `checked: true`, `triggered: false`, `limit: FIXTURE_VIEWS_IMMUTABLE`로 표시하고 저널에 쓰지 않으며, 규칙은 일회용 `ScenarioReplaySource`(SIMULATED, F01–F03 시나리오 단계 재생)에서만 실제로 시험합니다. 연체이자·상각일을 가속 만기로 다시 잡는 재기준(rebase)과 부도 뒤 회수·상각 장부는 `docs/decisions/CAPITAL_DEFAULT_RECOVERY.md`의 잠정 제품 결정(PROVISIONAL)대로 구현되어 있습니다(`overlay-recovery-writeoff`). 가속된 건은 `interest_rebased` true와 `interest_rebase` 상세(가속 만기·연체이자 시작일·부도 적격일·상각 적격일)를 보이고, 승인된 F04 `default`는 오버레이에 `default_anchor`를 남깁니다. 조직자 전용 `post_recovery`·`post_writeoff`(`advance_day`의 `writeoff` 지시로도)·`record_acceleration`이 부도 후 수명을 기록하고, 회수는 상계 견적(`quote_ref`) 아래에서만 연체이자→이자→원금 순으로 배정되며, 상각 적격일(부도 명령일+상각 대기일)에 이자 발생이 멈추고 상각 뒤 회수는 잔여 청구액 한도로만 기록됩니다. 모두 `SIMULATED` 메모이고 F04 저널·`state_digest`는 바뀌지 않으며 케이스는 되살아나지 않습니다. 오버레이가 비어 있지 않으면 `GET /api/export/manifest`가 `KIX_CAPITAL_EXPORT_MANIFEST_V3`(일곱 섹션 + `overlay`/`overlaypart`)를 내고 `GET /api/reconciliation`에 `overlay_fold_digest_equals_persisted` 검사와 `scope.overlay_state_digest`가 조건부로 붙으며, 비어 있으면 V2 그대로입니다(`demo.json` 바이트 동일). 같은 경로의 조직자 전용 `op: post_repayment`(`advance_ref`, `at_sim_day`, `amount_krw`, 선택 `evidence_ref`·`proposal_id`)는 operator가 주장한 납부액(`UNVERIFIED_ASSERTED`, 은행 관측 아님)을 `repayment` 항목으로 기장합니다. 분할은 서버가 `GET /api/terms/{id}/allocation`과 같은 함수로 계산하며(연체이자 → 이자 → 원금), 이자는 정확한 분자(분모 3,650,000)로 누적해 1원 미만 이월을 잃지 않고, 원금 몫이 있을 때만 같은 저장 안에서 핀 F04 `repay`를 발행하며(이자만 있으면 F04 불호출, F04가 거절하면 409 `REPAYMENT_ADVANCE_STATE`와 쓰기 0), 초과분은 광고별 한도(1억 원)까지 `SIM_UNAPPLIED_MEMO`로 보류합니다. `GET /api/overlay`의 `interest_payments`는 기장된 납부와 납입·잔여 금액을 보이고 `close_gate`(`CLEAR | INTEREST_DUE | UNAPPLIED_HELD`)는 경고일 뿐 F04 `close`를 거절하지 않습니다. `GET /api/overlay`의 `recovery` 블록은 부도 후 회수·상각 기장과 건별 재기준 상세·상계 회수 견적을 보입니다. 환급은 아직 없습니다.
- 읽기 전용 포트폴리오 위험 분석(`GET /api/risk`, 라벨 SIMULATED, `projection:read`). 저널·오버레이 시계·결정 노트를 정수로만 접어 등급별 노출, 만기 버킷(0-30/31-60/61-90/>90일), 연체 경과, 수익자 집중도(HHI ‰와 U4 한도 사용률), 손실 준비금 요구액(노트 표 150/500/2500/10000 bps의 건별 내림 합, 회계 정책 아님), 고정 환불 충격 `[500, 1000, 2500, 5000]` bps 스트레스를 보여 줍니다. 아무것도 기록하지 않으며 마진콜은 가정입니다. 노트가 없으면 NOT_BOUND이고 숫자가 없습니다.
- 운영 데스크의 진단 구역(`#desk-diag`, 라벨 LOCAL_OBSERVABILITY · SIMULATED, 브라우저 전용이라 서버·계약·인가·골든 변경이 없습니다). `GET /api/health`의 상태·가동 초·workspace_status, `GET /api/state`의 명령 용량 `operation_count/operation_capacity`, `GET /api/overlay`의 `capacity`(`DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY`), `GET /api/metrics`의 op별 ACCEPTED/REJECTED·rejections·operation_lookups·http_requests·`event_log`의 enabled/written/errors/dropped/max_bytes를 서버 응답 그대로 보여 줍니다. 카운터는 프로세스 메모리라 서버 재시작 시 0부터 다시 세고, 수락된 요청의 transport duplicate도 반환할 때마다 ACCEPTED에 더합니다. `other.REJECTED`에는 receipt 없이 HTTP 400을 반환하는 `UNSUPPORTED_OPERATION`도 포함됩니다. metrics 응답은 그 조회 요청 자신을 세지 않습니다. organizer·auditor는 허용된 진단을 전부 보고, observer는 `health:read`가 허용한 건강 정보만 보고 metrics·overlay 요청을 보내지 않으며, agent는 화면 역할이 없어 제한 진단 요청이 403입니다. 데스크를 열거나 역할을 바꾸거나 데스크를 새로고침하면 진단 값도 갱신됩니다. `진단 새로고침`으로 직접 다시 조회할 수 있습니다. 자동 폴링·재시도·복구 조작은 없으며, 조회 실패는 unavailable로 표시하고 instance_id 변경이나 현재 요청의 세션 오류가 확인되면 이전 진단 값을 모두 지웁니다. health의 ok는 대사 일치·내구성·출시 준비를 뜻하지 않습니다.
- 시뮬레이션 운영 데스크(`#desk`, 라벨 SIMULATED, 브라우저 전용이라 서버·계약·인가·골든 변경이 없습니다). 위험 요약 타일(`GET /api/portfolio/snapshot`의 `risk`), `sim_day` 제어, 사례 타임라인, 서버가 사유를 붙인 다음 작업, 오버레이 원장 표를 한 화면에 보여 줍니다. `sim_day` 제어는 `POST /api/overlay/commands`의 `advance_day`를 한 번 보내며, 응답을 잃으면 `UNKNOWN`이고 자동 재시도 없이 `GET /api/overlay?operation_id=` 조회만 합니다. 사례 타임라인은 내보내기 매니페스트의 F04 저널과 오버레이 저널을 `after_journal_index`로 합치고 F04 행에 `sim_day`를 만들어 붙이지 않습니다. 다음 작업의 활성·비활성과 사유는 서버 값이며, 비활성은 `aria-disabled`이고 눌러도 명령을 보내지 않습니다. 심사 `DECLINE`은 자문일 뿐 승인을 막지 않습니다. 화면은 금액을 계산하지 않고 서버 숫자와 사유 문장만 보여 주며, 유일한 산술은 요청 형식이 요구하는 논리 시계 `to_sim_day = from_sim_day + 진행 일수`입니다. 역할별로 organizer는 전부 보고, auditor는 타일·원장·타임라인·현금 사다리·코버넌트 사유를 읽고 명령 조작은 숨겨지며(`overlay:command` 사유 한 줄), observer는 `projection:read` 금지 안내와 `GET /api/health`로 조회한 건강 정보를 봅니다. observer 화면은 metrics·overlay·포트폴리오 snapshot을 요청하지 않습니다. 실자금·승인 화면이 아니며 사람 수용이 아닙니다.
- 회수·상각 데스크(`recovery-posting-desk`, `#desk-recovery`): DEFAULTED 사례의 서버 회수 재원·가용 금액·견적·waterfall 단계, 상각 적격일·기록 여부, 잔여 청구액을 표시합니다. organizer는 기존 `post_recovery`/`post_writeoff`만 명시적으로 전송합니다. 견적과 source 참조는 그대로 복사하며 승인 라벨은 직접 선택한 `sim-approver-a`/`sim-approver-b`(처음에는 미선택, 빈 배열도 명시)입니다. 이 라벨은 SIMULATED controls이며 identity/authentication은 NOT_BOUND이고 인증된 2인 승인이 아닙니다. 금액 배분·waterfall·한도·승인 요건은 서버가 계산·판단합니다. `writeoff_eligible`은 날짜 기준이며 기록 완료나 무조건 허용을 뜻하지 않습니다. null은 unavailable로 표시합니다. 응답 손실·불일치는 원 operation 전체를 저장한 UNKNOWN 쓰기 차단으로 남고, 재조회도 원 `operation_id`의 overlay receipt만 확인합니다. 거절·receipt 부재는 자동 재전송하지 않습니다. auditor는 읽기 전용이고 observer는 결과 조회를 포함한 보호 요청을 보내지 않습니다. 상환 입력·가속 제어·새 경로·정책 변경·실제 추심은 없습니다. 검증: `tests/browser/recovery-posting-desk.spec.cjs`와 `tests/browser/support/recovery_server.py`의 일회용 SIMULATED 장부.
- 잠정 배정 순서 시뮬레이터(`GET /api/policy`, `GET /api/policy/simulation`). `docs/decisions/CAPITAL_SETTLEMENT_POLICY.md`의 배정 순서만 일회용 장부의 고정 FSM에 적용합니다. 라벨은 simulated policy application이며 실행된 배분·은행 이동이 아닙니다. 이 FSM에서 환불 부담·수익 참여·채권 매입 등은 `UNSUPPORTED_BY_PINNED_FSM`으로 남습니다. 노트 §7의 그림자 계산은 별도 읽기 전용 경로 `GET /api/policy/shadow`(`capital/shadow.py`)에서 합니다. `SHADOW_NOT_APPLIED` 모드의 환불 부담 RC1–RC4(RC5는 리셀 해제로 라우팅)와 리셀 해제 RU1–RU3, 단일 청구 수익 참여 게시, 채권 슬라이스 크기·가격, 잔여 현금의 UC1–UC4 분할을 고정 벡터 위에서 계산하고(비율·상한·선지급률·티어 금리는 실행 때 정산·금융 조건 노트에서 읽음), 고정 FSM에는 적용하지 않습니다. 선행 HTTP 벡터의 다중 청구 기준·90일 창·슬라이스 등록부 `SHADOW_DEFERRED` 행과 digest는 재현용으로 유지합니다. 별도 일회용 다중 청구 참여 재생(보정은 `anchor_day + 90` 당일 포함)과 잠정 슬라이스 등록부(`GET /api/overlay/slices`)는 SIMULATED 계산으로 제공하며 CAP-02·CAP-03은 DECISION_REQUIRED입니다. 180일 미결 현금 타이머·D+1 영업일 지급 배치·제공자 반환 명령은 여전히 보류입니다. 모든 비집행 플래그는 거짓입니다. 노트가 없으면 `SHADOW_NOT_BOUND`입니다. `policy_adopted`는 false입니다. 노트가 없으면 `policy not bound`입니다. zipapp도 번들된 잠정 노트에서 같은 값을 읽고 `notes_source=BUNDLED_IN_ARTIFACT`를 보고합니다.
- 읽기 전용 심사 기록(`GET /api/underwrite/{advance_id}`). `docs/decisions/CAPITAL_FINANCIAL_TERMS.md`의 `underwriting_depth`(EVIDENCE_RULES_V1)가 정한 여섯 검사 U1–U6을 노트 순서대로 평가한 `SIMULATED_UNDERWRITING_RECORD`입니다. 라벨은 `simulated underwriting record — rule checks only, not an approval`이고, `proposal`(`APPROVE`/`DECLINE`)은 제안일 뿐 승인이 아니며 `approve`는 호출자 결정으로 남습니다. `kyc_executed`와 `underwriting_executed`는 false이고 receipt·예약·`state_digest`·`operation_count`는 바뀌지 않습니다. 권한은 `projection:read`입니다. 노트가 없거나 필요한 항목이 ADOPTED가 아니면 숫자 없이 `NOT_BOUND`(`terms not bound`)입니다. zipapp도 번들된 잠정 노트에서 같은 값을 읽고 `notes_source=BUNDLED_IN_ARTIFACT`를 보고합니다. 웹 화면은 조건 오버레이, 정책 비교표, 이 U1–U6 심사 기록을 읽기 전용 패널로 보여 줍니다.
- 수락된 저널과 불변 정산 fixture를 고정 합성 계정표로 읽는 로컬 복식 투영 후보. `accounting_policy`는 `SYNTHETIC_UNADOPTED`이고, 세무·법무·운영 원장은 `NOT_BOUND`이며 `fin-ledger-contract`를 채택하지 않습니다.
- 읽기 전용 대사 예외와 다섯 구분 명세서. 둘 다 로컬 진단입니다. 은행·PG·제공자 관측, source cut, 제공자 인증 완전성은 `NOT_BOUND`입니다. 최초 판매와 리셀 매출은 합산하지 않고 `actual_paid`는 `NOT_BOUND`입니다.
- export manifest(`GET /api/export/manifest`)는 오버레이가 비어 있으면 `KIX_CAPITAL_EXPORT_MANIFEST_V2`, 비어 있지 않으면 `overlay` 섹션을 더한 `KIX_CAPITAL_EXPORT_MANIFEST_V3`이며, 섹션별 SHA-256과 content digest를 담습니다. 기본 서명은 `NOT_BOUND`입니다. `--dev-hmac`은 작업공간 디렉터리에 mode 0600인 `DEV_ONLY` HMAC 키를 만들며, 그 키는 무결성만이고 인증이 아니며 응답이나 로그에 나오지 않습니다. `python3 -m capital.verify FILE --key-file K`가 오프라인에서 섹션 해시, digest, 서명을 다시 계산합니다. cursor·watermark·source cut·외부 키·보존 기간 값은 없고(retention_policy는 주인만 있는 다섯 빈 칸), stage7 인증 export가 아닙니다. v1 `GET /api/export`는 그대로입니다. 가져오기·재개 경로는 없습니다.
- 원본 목 정산 조회·노출·현금·회수 의무는 서로 다른 의미입니다. 합계를 실제 은행 잔액으로 표시하지 않습니다.
- 로컬 인가 경계: 합성 역할 organizer/auditor/observer는 `POST /api/session`으로 자기선택되고 역할별 루프백 토큰에 묶입니다. 이것은 인증이 아닙니다. 계정·비밀번호·실명 신원은 없습니다. observer는 export와 projection을 읽지 못하고 auditor는 읽을 수 있습니다. `agent`는 화면 밖 SIMULATED QUERY/PROPOSE 레인입니다. 고정된 초안 허용 목록의 도구 다섯(`query_grant`, `query_subject`, `propose_action`, `withdraw_proposal`, `propose_grant_change`)이 열리고 `execute`는 항상 `403 EXECUTE_AUTHORITY_DISABLED`입니다. 제안은 HUMAN_PENDING이고 effects_executed는 false입니다. 실제 IdP·KYC·자격증명·AgentGrant/ActionPermit은 NOT_BOUND입니다.
- Read-only permission catalog: `GET /api/permissions` exposes registered GET/POST/static routes and synthetic role permission sets under `reference:read` (agent denied). `python3 scripts/auth_matrix.py --check` now compares the served loopback JSON with the pinned matrix and generated integration/handbook blocks. The catalog reflects local route permissions; identity/authentication remain `NOT_BOUND`.
- 경로별·역할별 인가 표(`tests/auth_matrix.json`). 등록된 모든 경로를 organizer·auditor·observer·agent·토큰 없는 호출자로 나눠 기대 상태 코드와 권한을 고정했고, 루프백 서버로 모든 칸을 확인합니다. `python3 scripts/auth_matrix.py --write`가 표와 `docs/INTEGRATION.md`·운영 핸드북의 생성 블록을 다시 쓰고 `--check`가 어긋남을 잡습니다. 이 합성 표에는 `POST /api/agent/query_case`와 `agent:query_case` 권한이 포함됩니다. 신원과 인증은 `NOT_BOUND`입니다.
- export manifest 변조 코퍼스(`tests/vectors/manifest/`). 고정된 manifest 12개입니다. 정상본은 서명 없는 `unsigned.json`과 `DEV_HMAC_SHA256`으로 서명한 `dev-hmac.json`이고, 나머지는 섹션 일곱 곳의 한 바이트 변조 `section-<id>.json`, `content-digest.json`, `signature.json`, 중간에서 잘린 `malformed.json`입니다. 각 파일은 `python3 -m capital.verify FILE --key-file K`의 기대 결과를 고정합니다. 변조본은 `SECTION_HASH_MISMATCH:<id>`, `CONTENT_DIGEST_MISMATCH`, `SIGNATURE_MISMATCH`, `MANIFEST_UNREADABLE`로 거절되고 `dev-hmac.json`의 서명 상태는 `VERIFIED_DEV_ONLY_INTEGRITY`입니다. `tests/vectors/export-dev.key`는 `dev-hmac.json`용 고정 합성 `DEV_ONLY` 키로, 자격증명이 아니라 테스트 벡터 자료입니다. git에는 0644로 저장되고 검증기는 0600인 키 파일만 읽으므로 복사해 `chmod 0600`한 뒤 `--key-file`에 넘깁니다. 공유 HMAC 키는 무결성만이고 인증이 아니며 stage7 인증 export가 아닙니다. 코퍼스는 `seed_demo` 이야기와 고정 instance id에서 만든 `SIMULATED` 데이터이고 `python3 scripts/manifest_vectors.py --write`가 같은 바이트로 다시 씁니다. `python3 scripts/manifest_vectors.py --check`는 바이트를 비교해 어긋남·누락·예상 밖 파일이 있으면 1로 끝납니다.
- 오프라인 작업공간 감사(`python3 -m capital.verify --workspace DIR`). 서버 없이 `DIR/workspace.json` 바이트를 직접 읽어 봉투 모양·중복 키·`payload_sha256`·저널 재생 `state_digest`·receipt↔저널 지문과 대사 여섯 검사(`GET /api/reconciliation`과 같은 함수)를 다시 계산하고 검사마다 `MATCHED`/`MISMATCH`를 찍습니다. 첫 어긋남에서 1로 끝나고 이유는 `WORKSPACE_UNREADABLE` 또는 `RECON_MISMATCH`입니다. 잠금을 잡지 않고 아무것도 쓰지 않아 살아 있는 서버가 잡고 있는 파일도 읽기만 하며, 복구·가져오기·재개 경로는 없습니다. `tests/vectors/workspace/`의 고정 변조 코퍼스는 `python3 scripts/workspace_vectors.py --write`가 같은 바이트로 다시 쓰고 `--check`가 어긋남·누락·예상 밖 파일에 1로 끝납니다. 라벨은 `SIMULATED`/`LOCAL_ONLY`이고 CAP-11은 `NOT_BOUND`입니다.
- 적대적 원시 HTTP 요청 코퍼스(`tests/vectors/http/`). loopback 서버에 보내는 비정상 요청 76건을 바이트로 고정한다: Host·Origin·Sec-Fetch-Site 위장, 8192 바이트를 넘는 본문·어긋난/중복 Content-Length·청크 전송, 비UTF-8·BOM·NUL·중복 키·NaN·최대 깊이 중첩 본문, 잘못된 Content-Type, 경로 순회·인코딩 점·absolute-form, 헤더 CRLF·헤더 폭주, TRACE/OPTIONS/CONNECT, 요청행 초과·잘못된 버전. `tests/test_http_hostile.py`가 in-process `make_server(0)`에 각 요청을 그대로 replay하고 고정된 상태·오류 코드를 확인한 뒤 매번 `state_digest`/`operation_count` 불변과 `/api/health` 200을 다시 본다. 어느 응답에도 traceback·토큰·저장소 경로가 없어야 한다. `python3 scripts/http_hostile.py --write`가 같은 바이트로 다시 쓰고 `--check`가 어긋남·누락·예상 밖 파일에 1로 끝난다. 라벨은 `SIMULATED`이고 TLS·공개 endpoint·속도 제한·새 라우트는 범위 밖이다.
- 크래시 경계 재생 행렬(`tests/crash_matrix.py`, 고정 표 `tests/vectors/workspace_crash.json`). 고정 명령열(F04 저널 추가·overlay entry·temp-file rename 경계)을 재생하면서 각 쓰기 경계의 앞·뒤에 crash를 주입하고, torn payload·stale temp·`--workspace` 서브프로세스 SIGKILL 칸을 돌립니다. 매 칸 재시작 뒤 `state_digest`와 `overlay_state_digest`가 핀과 바이트 동일하거나 `WORKSPACE_UNREADABLE`로 닫혀야 하고, 조용한 빈 장부는 실패입니다. `python3 tests/crash_matrix.py --check`가 표 드리프트에 1로 끝나고 `python3 -m unittest tests.test_crash_replay`가 칸을 실행합니다. 라벨은 `SIMULATED`, stage5 durable transaction·cross-host fencing 주장은 없고 CAP-11은 `NOT_BOUND`입니다.
- 시드 고정 fold 결정성 코퍼스(`tests/vectors/fold_fuzz.json`). `python3 scripts/fold_fuzz.py --check`가 핀된 LCG32 시드 16개의 명령열을 서로 독립인 파일 작업공간 두 개에서 재생하며, 매 접두사의 F04/overlay digest·receipt 해시·봉투 전체 바이트를 비교합니다. 복사한 저널을 다시 fold하고 완료된 각 열을 새 세션으로 다시 열어 receipt와 파일 바이트 불변을 검사합니다. 봉투 바이트 동일성은 같은 인터프리터·트리에서 고정 합성 writer와 시계 입력을 쓸 때만 성립하고 평범한 wall-clock 저장은 이 주장 밖입니다. 코퍼스는 합성 ID와 논리 일수만 담고 채택된 용량 한계 안에 있습니다. 드리프트·누락·잘못된 입력·서식 변경은 아무것도 다시 쓰지 않고 1로 끝나고, `--write`는 이 코퍼스만 명시적으로 만들며 `--file PATH`로 격리 검사를 지원합니다. 크래시 행렬을 보완해 순서 결정성만 검증하므로 라벨은 `SIMULATED`, 내구성·성능 주장과 명령 의미 변경은 없고 CAP-11은 `NOT_BOUND`입니다. CI 공유 디스크 동기화 지연을 줄이기 위해 사용 가능한 `/dev/shm`에 임시 작업공간을 만들고, 만들 수 없으면 기본 임시 디렉터리로 돌아갑니다. 양쪽 모두 실제 파일·잠금·원자 저장·fsync·재열기 검사를 그대로 수행합니다.
- 금융 산술 속성 검사(`capital/finance_properties.py`, `tests/test_finance_properties.py`). `python3 scripts/finance_properties.py --seeds 200 --check`는 stdlib `random.Random` 고정 시드(74820000부터)로 여섯 속성을 각각 200회 검사합니다: 분할 시계의 이자·carry 가산성, 상환 배분 보존·비음수, 정확 유리수 비용과 advance별 cap 판정, risk bucket 합, 예정 forecast leg·bucket 합, shock bps에 대한 손실 단조성. 매 속성의 1 KRW 변이를 검출하며 실패 시 seed·유효 입력으로 축소한 반례와 축소 예산 상태를 출력하고 1로 끝납니다. 채택된 노트는 실행 시 읽고 cap 경계의 메모리 복사본만 `SYNTHETIC_PROBE`로 표시합니다. 서버·파일 쓰기 없는 `SIMULATED` 검사이며 금융조건 채택·실자금 주장은 없습니다.
- 오프라인 감사 증거 팩(`scripts/evidence_pack.py`, 형식 `KIX_CAPITAL_EVIDENCE_PACK_V1`, 라벨 `SIMULATED`/`LOCAL_ONLY`). `python3 scripts/evidence_pack.py --workspace DIR --out OUT`은 출력 경로의 심볼릭 링크와 `..`을 먼저 해석하고, 작업공간 밖으로 확인된 경로에서만 디렉터리를 생성하고 출력 파일을 원자적으로 교체합니다. 심볼릭 링크가 아닌 일반 파일 `DIR/workspace.json`을 한 번만 읽어(잠금·쓰기·복구 없음) export manifest, 오프라인 작업공간 감사, 대사 보고, 결정 노트 요약, 인가 표 다섯 표면을 `part_tag`/`document`로 감싼 섹션별 SHA-256 아래 `evidence-pack.json` 하나로 모읍니다. instance id·시각·저장 시각 같은 휘발 필드는 `content_digest` 계산에서 빠지고 `volatile` 블록으로 따로 해시되며, 이벤트 로그는 묶지 않아 같은 작업공간에 두 번 쓰면 바이트가 같습니다. `python3 scripts/evidence_pack.py --verify FILE`이 오프라인으로 섹션 해시·`volatile` 해시·`content_digest`·내장 manifest를 다시 계산해 한 바이트라도 어긋나면 1로 끝납니다. 감사가 어긋난 작업공간은 `INCOMPLETE` 팩으로 남고(실패의 증거) 종료 코드는 1입니다. `DEV_ONLY` 키·토큰은 읽거나 복사하지 않고 내장 manifest 서명은 `NOT_BOUND`입니다. 원격 attestation·stage7 인증 export·보존 집행은 범위 밖이고 가져오기·재개 경로는 없습니다. `tests/vectors/pack/`의 고정 변조 코퍼스(정상본·섹션 다섯 곳의 한 바이트 변조·`volatile`·`content-digest`·절단)는 `python3 scripts/pack_vectors.py --write`가 같은 바이트로 다시 쓰고 `--check`가 어긋남·누락·예상 밖 파일에 1로 끝납니다.
- 오프라인 증거 교차 검사(`python3 -m capital.evidence_crosscut --workspace FILE --manifest FILE --facts DIR`, 형식 `KIX_CAPITAL_EVIDENCE_CROSSCUT_V1`, 라벨 `SIMULATED`/`LOCAL_ONLY`). 명시한 세 입력을 각각 한 번 읽어(잠금·쓰기·복구 없음) 기존 오프라인 검증기(`audit_workspace_bytes`, `verify_manifest`, `facts.verify_dir`)로 확인한 뒤 셋이 공유하는 약속을 비교합니다: F04 저널 내용, 재생 `state_digest`·`journal_length`, 오버레이 존재·내용·`overlay_state_digest`, fixture digest. 검사마다 `MATCHED`/`MISMATCH`/`NOT_CHECKED`를 찍고, 서로 다른 컷에서 온 개별적으로 정상인 아티팩트는 각자의 내부 해시가 맞아도 `CROSS_JOURNAL_CONTENT_MISMATCH`·`CROSS_STATE_DIGEST_MISMATCH`·`CROSS_OVERLAY_PRESENCE_MISMATCH`·`CROSS_OVERLAY_CONTENT_MISMATCH`·`CROSS_OVERLAY_DIGEST_MISMATCH`·`CROSS_FIXTURES_MISMATCH`·`CROSS_JOURNAL_REPLAY_FAILED` 같은 이름 있는 이유로 1로 끝납니다. 빈 오버레이 V2 조합과 비어 있지 않은 V3 조합은 통과하고, 누락·실패 입력은 의존 검사를 `NOT_CHECKED`로 둡니다. `--key-file`/`--keyset-file`은 기존 DEV_ONLY 로더로 manifest 서명만 검사합니다. 페이지 수집·SQL 투영 점검·새 manifest 형식·서명·출처 인증·완전히 일관된 대체 장부로의 통째 교체 탐지는 범위 밖이고 `wholesale_replacement`는 `NOT_DETECTABLE`입니다. 종료 코드는 일치 0, 입력 실패·교차 불일치 1, 인수 오류 2입니다.
- 금융 벡터 팩(`tests/vectors/finance_vectors.json`, 형식 `KIX_CAPITAL_FINANCE_VECTORS_V1`, 라벨 `SIMULATED`). 여덟 그룹이 각각 `FINANCE_PENDING_NODES` 후보 하나(`fin-ledger-contract`, `fin-double-entry-projection`, `fin-observation-reconciliation`, `fin-multi-payee-refund-proof`, `fin-credit-exposure-reconciliation`, `fin-consistent-accounting-export`, `fin-catalogue-read-model`, `fin-finance-closeout`)의 입력으로 `INPUT_VECTOR_CANDIDATE` 역할을 합니다. 여덟 후보 모두 `vectors`가 null이 아니고 `reason`은 null입니다. `fin-finance-closeout`의 그룹 `closeout_digest`는 아래 클로즈아웃 다이제스트를 그대로 내장합니다. `semantic_conformance`는 false이고 `upstream_nodes_completed`는 비어 있습니다. `SEMANTIC_CONFORMANCE`가 아니며 어떤 upstream 노드도 완료하지 않고, 회계 정책을 채택하거나 정산 정책을 고르지도 않습니다. 후보는 자기 upstream 완료 증거가 있어야만 이 벡터를 채택할 수 있습니다. 내장하므로 다이제스트를 먼저 다시 쓴 뒤 `python3 scripts/finance_vectors.py --write`가 다시 쓰고 `python3 scripts/finance_vectors.py --check`가 바이트를 비교해 어긋남이나 누락이면 1로 끝나며, 고정된 로컬 코드가 여전히 같은 바이트를 낸다는 뜻일 뿐 의미 적합성의 증거가 아닙니다.
- 클로즈아웃 다이제스트(`tests/vectors/closeout_digest.json`, 형식 `KIX_CAPITAL_CLOSEOUT_DIGEST_V1`, 라벨 `SIMULATED`/`INPUT_VECTOR_CANDIDATE`). 커밋하지 않는 `build/acceptance-evidence.json`에서 파생한 결정론적 부분집합으로, 수용 단계마다 `stage_id`·명령·`status`·기대 종료 코드·`test_count`·라벨 `SIMULATED`·`funds_executed` false를 싣고 seeded-demo `state_digest`·`content_digest`·`debit`·`credit`, vendor pin commit과 69개 파일 `verified`, 패키지 `sha256`을 더합니다. git `head_sha`, 도구 버전, 시각, instance id, 경로는 `docs/decisions/CAPITAL_CLOSEOUT_ARTIFACT.md`의 제거 키 목록대로 빼고 그 목록을 `stripped_keys`에 적습니다. `python3 scripts/closeout_digest.py --write`는 `ok:true`·`SIMULATED`·`funds_executed` false이고 아홉 단계가 모두 통과한 evidence에서만 다시 쓰고, 두 번 실행해도 같은 바이트입니다. `python3 scripts/closeout_digest.py --check`는 evidence 없이 구조·라벨·제거 키 부재·금융 벡터 팩의 내장 사본과의 바이트 일치를 보고 어긋남이면 1로 끝나며, `--check-evidence`는 새 evidence에서 다시 만들어 비교하고 첫 어긋난 경로를 이름 붙입니다. `SEMANTIC_CONFORMANCE`가 아니고 어떤 upstream 노드도 완료하지 않으며 이 저장소 도구가 스스로 낸 증거일 뿐입니다. 수용 사다리에는 단계를 더하지 않았습니다.
- 로컬 게이트 읽기 스냅샷(`SIMULATED`, `CAPITAL_LOCAL_FAKE_READ_CUT_V1`). `PinnedFsmProducer`와 직접 실행한 `GateHttpProducer`의 `read_cut()`은 한 시점의 상태, 거절을 포함한 명령 이력, 합성 입력을 복사해 반환한다. 게이트는 `GET /v1/read-cut` 한 번으로 가져온 자료를 재생해 검증한다. 결함 벡터는 `tests/vectors/gate_read_cut.json`에 있다. 명령 `UNKNOWN`은 유지되며 게이트 포트폴리오는 계속 `INCOMPLETE`다. CAP-16은 `NOT_BOUND`다.
- 게이트 결함 코퍼스(`tests/vectors/gate_faults.json`, 형식 `KIX_CAPITAL_GATE_FAULTS_V1`, 라벨 `LOCAL_FAKE_GATE`). 옵트인 `--producer gate-fake` 경로를 127.0.0.1의 `scripts/fake_gate.py`에 붙이고 정상 수락·5xx·잘못된 JSON·연결 절단·지연 후 유실·같은 operationId 다른 본문(409 `IDEMPOTENCY_CONFLICT`)을 고정합니다. 유실 응답은 `retry_authorized=false`인 `UNKNOWN`이고 자동 재전송은 없습니다. `python3 scripts/gate_faults.py --check`가 코퍼스를 다시 실행해 어긋남이면 1로 끝나며 아무것도 다시 쓰지 않습니다. SIMULATED이고 ProducerPort는 `NOT_BOUND`입니다. SEMANTIC_CONFORMANCE가 아닙니다.
- 호환 manifest 사전점검 리허설(`tests/vectors/compat/`, 형식 `capital-compat-expected/1`, 라벨 `READ_ONLY_FIXTURE`/`SIMULATED`). `capital/compat_preflight.py`가 합성 `kix-compat-manifest/1` 번들을 호출자가 따로 핀한 expected tuple(`tests/vectors/compat/expected.json`)과 오프라인으로 대조합니다. producer identity·profile·두 contract 파일·generator/toolchain·SDK 출력·vector 해시와 `manifest_sha256`을 모두 검사하고, 중복 키·자기 digest 필드·누락 파일·루트 밖 경로를 거절합니다. 인코딩은 인용된 `kix-canonical-json/1`(kix-protocol `9b462fd2cd6890cd0d8fbc2930f2cc54255e2915`의 `docs/contracts/sdk/COMPATIBILITY_MANIFEST_V1.md`)이고 Capital의 레거시 ASCII 이스케이프 인코딩과 별도로 둡니다. `python3 scripts/compat_preflight.py --check`가 코퍼스 해시·인벤토리·canonical 벡터·expected tuple을 검사해 어긋남이면 1로 끝나고 아무것도 다시 쓰지 않습니다. 바이트 일치(`MATCHED`)는 `semantic_consumption` `HOLD`·`adoption` `NOT_BOUND`를 바꾸지 않고, 자기 선언 `SEMANTIC_CONFORMANCE` 문자열은 어댑터를 승인하지 않습니다. 계약은 [docs/COMPAT_PREFLIGHT.md](docs/COMPAT_PREFLIGHT.md)에 있습니다.
- 현금 사다리 예측(`GET /api/terms/portfolio/forecast`, 권한 `projection:read`, 라벨 `SIMULATED`, `mode` `SIMULATED_CASH_FORECAST`). 오버레이 원장의 `sim_day`·인출일과 `CAPITAL-TERMS-V1`을 접어 날짜가 박힌 세 레그(`SETTLEMENT_CASH_IN` 예상 정산 입금일, `CONTRACT_INTEREST` 만기, `PRINCIPAL` 만기)를 건별로 보여 주고 0-7/8-30/31-60/61-90/91+ sim 일 버킷으로 묶습니다. 버킷마다 정확한 유리수 합을 한 번만 1원에 내리고, 상환 레그는 미상환 원금+만기 계약 이자와 대사(`reconciliation.matched`)합니다. 가정(`SETTLEMENT_ARRIVES_IN_FULL_ON_EXPECTED_DAY`, `NO_DEFAULT_CONTRACTUAL_SCHEDULE`, `NO_PREPAYMENT_BEYOND_RECORDED_ENTRIES`)은 SIMULATED 표시이고, 확률 가중·할인/NPV·FX·자금 이동은 범위 밖입니다. `instance_id`·`expected_settlement_cash_day` 외의 질의 인자는 `400 INVALID_ARGUMENTS`이고 노트가 쓸 수 없으면 `NOT_BOUND`에 숫자가 없습니다. 읽기는 아무것도 쓰지 않습니다. 시드 데모 장부의 예측은 `tests/vectors/forecast_vectors.json`에 바이트로 고정되고 `python3 scripts/forecast_vectors.py --check`가 어긋남·누락이면 1로 끝납니다.
- 가상 시나리오(`GET /api/risk/scenarios`, `GET /api/risk/scenarios/{id}`, 권한 `projection:read`, 라벨 `SIMULATED`, `mode` `SIMULATED_WHATIF`). 고정 네 가지(`largest-advance-default`, `refund-shock`, `all-watch-breach`, `concentration-cap-hit`)가 `GET /api/risk`와 `GET /api/risk/covenants`의 같은 정수 입력을 깊은 복사로 받아 하나의 가정만 적용해 다시 접습니다. `reconciliation`이 시나리오 합계를 라이브 `GET /api/risk`로 되맞추고(`matched`), `applied`·`enforced`는 항상 거짓입니다. 모르는 id는 `400 SCENARIO_UNKNOWN`, 노트가 쓸 수 없으면 숫자 없는 `NOT_BOUND`이고, 저널·오버레이 항목·receipt·예약은 변하지 않습니다. 시드 데모 장부의 응답은 `tests/vectors/risk_scenarios.json`에 바이트로 고정되고 `python3 scripts/risk_scenario_vectors.py --check`가 어긋남·누락이면 1로 끝납니다.
- 최소 치유 견적(`python3 -m capital.cure_quote`, 형식 `KIX_CAPITAL_CURE_QUOTE_V1`, 라벨 `SIMULATED`, `mode` `READ_ONLY_CAPTURED_INPUT_ADVISORY`). 기록된 CALLED 마진 상태 하나에 대해 기존 `margin.measure` 술어를 뒤집어 최소 정수 원금 감소 R, 게시된 미지급 이자 구성(분자·분모 witness 포함), 적격 보유 현금 H와 최소 신규 현금 N = G - A를 계산합니다. `--list`가 고정 아홉 시나리오를, `--scenario ID`가 하나를 canonical JSON으로 냅니다. 충족·최소성 witness는 `post_repayment`을 일회용 복원 사본에서만 실행하고 출발 저널·receipt·시계·작업공간 바이트는 변하지 않으며, 산술 충족·명령 수용 여부·기록된 CURED 상태를 분리해 보고합니다. 용량 거절은 산술을 지우지 않고 `REFUSED`로 남기며, 기한 경과·가속·종결·미기록 콜은 금액 null의 명시 결과를 냅니다. 응답 전체는 `tests/vectors/cure_quote.json`에 바이트로 고정되고 `python3 scripts/cure_quote_vectors.py --check`가 어긋남·누락이면 1로 끝납니다.
- AI 위임 클레임 표(`tests/agent_claims.json`)와 실행 스크립트(`scripts/agent_claims_check.py`). 각 행은 고정된 upstream 초안 `docs/contracts/AI_DELEGATION_AUTHORITY.md`(kix-protocol `e2a029d8ac3af7575888dac22fc4bf173ebec232`)의 클레임 문자열·절·needle을 인용하고, `capital/agent_claims.py`의 검사가 SIMULATED agent lane을 loopback facade로 실행합니다. 표의 `HUMAN_PENDING`은 초안 `PROPOSED` 메모 단계의 Capital 라벨이고, 실행 거절 `EXECUTE_AUTHORITY_DISABLED`(403)는 초안의 항상 거절 `attempt_execution`을 반영합니다. organizer 명령은 pending `proposal_id`를 receipt에 인용으로 새기고 메모를 실행하지 않습니다. `--protocol-dir` 없이는 `SKIPPED`이며 통과가 아니고, `upstream-claims` 수용 단계가 이 스크립트를 두 번째 명령으로 실행해 라벨 `CLAIM_CONFORMANCE` 아래 합산합니다. `ai_delegation_mock.py`는 vendor하지 않고 ActionPermit·EXECUTE·인가 변경은 범위 밖입니다.
- 읽기 모델 질의 클레임 표(`tests/read_model_claims.json`, `KIX_CAPITAL_READ_MODEL_CLAIMS_V1`)와 실행 스크립트(`scripts/read_model_claims_check.py`). `GET /api/read/credit_advance/{id}`, `/api/read/credit_claim/{id}`, `/api/read/settlement/{id}`는 kix-protocol `244595db1524cbb1a01148baa07d6d28cd1b8dc6`의 초안 `docs/contracts/READ_MODEL_QUERIES.md`(0.1) §2.11–2.13 질의를 본뜬 읽기 전용 로컬 소비자 리허설입니다. 본문은 기존 view dict 그대로이고 §3 봉투(`read_schema_version` `0.1`, `query_digest`, `fixture_mode` `REFERENCE_IN_MEMORY`, `accepted_through`)만 감쌉니다. 권한은 `projection:read`이며 observer와 agent는 403이고, 가시성 클래스는 상류에서 UNDETERMINED이므로 응답이 `visibility_enforced: false`라고 적습니다. `list_*`·페이지·`ReadObservationV1` 필드는 만들지 않았습니다. 초안 키 집합은 정산·여신 advance·여신 claim 순서로 25·51·24개입니다. 원본 응답은 25·52·25개이며 두 여신 응답에 `open_terms`만 추가됩니다. 111행은 통과, 두 키 집합은 `DOCUMENTED_DIVERGENCE`로 기록하고, 드리프트 검사는 `--protocol-dir` 체크아웃의 작업 트리에서 절 단위로 키 목록을 다시 읽습니다. `--protocol-dir` 없이는 행을 실행하지 않고 `SKIPPED`이며 통과가 아닙니다. `upstream-claims` 수용 단계가 이 스크립트를 세 번째 명령으로 실행하고, 건너뛴 사실을 evidence의 `skipped`에 남깁니다. SIMULATED이며 읽기 모델이 아닙니다.

- CE1 클레임 표(`tests/ce1_claims.json`)와 실행 스크립트(`scripts/ce1_claims_check.py`). 각 행은 고정된 upstream 규격 `docs/CANONICAL_ENCODING_V1.md`(kix-protocol `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`, vendor 핀과 동일)의 바이트 규칙 절·needle·pinned_sha를 인용하고 `capital/ce1_claims.py`의 `ce1.*` 검사 하나를 부릅니다. 입력 게이트가 중복 키·비표준 상수(NaN·Infinity)·범위 밖 정수·비ASCII 키 등을 해시 전에 거절하고, ASCII 입력은 Capital canonical 바이트와 domain-tag digest 프레이밍을 재계산해 인용된 규칙과 대조합니다. 비ASCII 이스케이프 차이(`ensure_ascii`)는 실패가 아닌 `DOCUMENTED_DIVERGENCE` 행으로 기록하고 `docs/decisions/CAPITAL_UPSTREAM_BINDING.md` §3.4의 stage-7 정렬 근거를 다시 확인합니다. 인코더 동작 변경은 없습니다. `--protocol-dir` 없이는 `SKIPPED`이며 통과가 아니고, `upstream-claims` 수용 단계가 이 스크립트를 네 번째 명령으로 실행해 라벨 `CLAIM_CONFORMANCE` 아래 합산합니다.
- 준비 런타임 경계 클레임 표(`tests/readiness_claims.json`)와 실행 스크립트(`scripts/readiness_claims_check.py`). 각 행은 고정된 upstream 경계 문서 `docs/contracts/READINESS_RUNTIME.md`(kix-protocol `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`, vendor 핀과 동일 — 같은 SHA의 새 소비 범위로서 표 헤더가 `pin_class`·`consumption_scope`를 명시합니다)의 절·needle·pinned_sha를 인용하고 `capital/readiness_claims.py`의 `readiness.*` 검사 하나를 살아 있는 루프백 서버에서 부릅니다. upstream `readiness/` 저널 형식(`journal.v1`, `KIXRDY01`, CRC32 레코드)은 vendor·구현하지 않고 Capital의 `LOCAL_FILE_WORKSPACE` 단일 파일 작업공간을 그 경계 규칙의 analogue로만 관찰합니다. 찢긴 꼬리 부분 복원 부재와 저장 실패 뒤 메모리 `ACCEPTED` receipt 조회 두 행은 `DOCUMENTED_DIVERGENCE`로 기록하고 운영 핸드북 절의 근거 needle을 다시 확인합니다. 13행 중 `passed=11`, `documented_divergences=2`로 별도 집계하며 divergence는 pass에 넣지 않습니다. 잠금 불가 오류는 SIMULATED storage-port 주입이고 OS 잠금 유실 탐지를 주장하지 않습니다. 인용 drift는 `--execute` 사용 여부와 관계없이 `--protocol-dir` 없이는 `SKIPPED`이며 통과가 아닙니다. `upstream-claims` 수용 단계가 이 스크립트를 일곱 번째 명령으로 실행해 라벨 `CLAIM_CONFORMANCE` 아래 합산합니다.
- Contract invariant claims (`tests/contract_invariants.json`, `capital/contract_invariants.py`, `scripts/contract_invariants_check.py --execute`). Six `CLAIM_CONFORMANCE` rows bind Capital analogues of INV-1..INV-5 to pinned kix-protocol `8ba7f6c` `docs/contracts/CONTRACT_INVARIANTS.md` §3. Twelve pinned stdlib-random seeds exercise the real facade, concurrent duplicate ids, shared-face draws on large synthetic fixtures, capacity refusals, overlay days and local reopen; a loopback sequence and the crash-matrix SIGKILL boundary run when loopback is available. `--check` detects seed/reply drift; `--protocol-dir PATH` reads citation needles only; missing checkout is `SKIPPED`, restricted sockets are `SKIPPED_LOOPBACK`, neither is a pass. Command receipt canonical bytes retain the original instance; `inv.3.overlay_projection` is a `DOCUMENTED_DIVERGENCE` excluding rebuilt instance/digest envelope fields while checking the initial folded digest. This is `SIMULATED`, no Rust kernel execution or semantic profile, and not an `upstream-claims` stage command. Pin consumer declaration is `PENDING_NOTE_REGISTRATION`: follow-up **upstream-repin-inventory-contract-invariants** adds this table to binding-note §3.2 `bound_tables`, §3.6 default impact list, and a `decision_bindings` test_module record for `tests/test_contract_invariants.py`.
- 결정 노트 요약(`GET /api/decisions`). `docs/decisions/`의 `capital-decision-v1` 블록마다 `decision_id`, `status`, `provisional`, `version`, 항목별 상태 지도만 보여 줍니다. 값은 복사하지 않고 `scripts/decision_ledger.py`와 같은 파서를 씁니다. 권한은 `reference:read`이며 agent는 거절됩니다. `.pyz`도 번들 노트의 상태와 파일별 출처·해시를 돌려줍니다. 채택이 아니라 노트가 말하는 것의 요약입니다.
- 프로세스 로컬 관측(`GET /api/metrics`, `GET /api/health`). 카운터, 고정 밀리초 지연 버킷, uptime, 작업공간 상태만 보여 준다. 라벨은 `SIMULATED` / `LOCAL_OBSERVABILITY`이고 exporter, tracing, alerting, network sink는 `NOT_BOUND`다. `--event-log FILE`은 크기 제한 JSONL이며 본문과 토큰을 쓰지 않는다. 카운터는 fingerprint와 `state_digest`에 들어가지 않고 프로세스가 끝나면 사라진다. 정확성, 내구성, 실자금의 증거가 아니다.
  `counters.overlay_commands`는 오버레이 명령 시도마다 결과를 한 번 센다. 신규 저장은 `NEW_SUCCESS`, 기존 receipt 재응답은 `REPLAY`다. 작업공간을 다시 열면 0부터 시작하며 복원된 receipt를 재요청하면 `REPLAY`만 증가한다.
- 로컬 부하 하네스(`python3 scripts/load_harness.py`). 워크로드마다 임시 포트의 loopback 서버를 새로 띄우고 stdlib `http.client`·`ThreadPoolExecutor`로 `POST /api/commands`를 보낸다. 여섯 시드 워크로드(`low-load-uniform`, `uniform`, `hot-seat`, `same-command-retry`, `history-growth`, `saturation`)를 메모리와 `--workspace` mode로 돌리고, 예정 도착시각과 서비스 시간을 따로 기록하며 new-success·replay·reject·conflict·capacity를 클래스별로 세어 절대 섞지 않는다. 보고서 `KIX_CAPITAL_LOAD_REPORT_V1`은 `LOCAL_EXPLORATION` 라벨과 입력 fingerprint·Python·OS·CPU 정보만 담는다. SLO·TPS 주장이 없고 **이 보고서는 production 성능 증거가 아니다.** `smoke` 프로필은 unittest 안에서 임계값 없이 돌고, `full`은 수동 실행이며 출력은 커밋하지 않는 `build/` 아래에 둔다.
- 이벤트 로그 오프라인 요약(`python3 -m capital.events FILE --summary`). 서버 없이 파일 하나만 읽어 줄마다 정확히 다섯 필드(`time`, `route`, `status`, `code`, `operation_id`) 모양을 검사하고, 경로·상태·코드별 건수와 `without_code`, 첫·마지막 UTC 시각을 한 줄 JSON으로 낸다. 어긋난 줄이 있으면 그 줄의 1부터 세는 번호를 stderr에 붙여 0이 아닌 코드로 끝나고, 빈 파일은 0건으로 요약한다. 바이트만 읽고 아무것도 쓰지 않는다. `dropped`·`errors`는 프로세스 카운터라 파일에서 관측되지 않아 null과 `NOT_OBSERVABLE_OFFLINE`로 표시하고 `GET /api/metrics`의 `counters.event_log`를 가리킨다. 이벤트 로그 형식·크기 한도·서버 동작은 바꾸지 않는다. exporter, tracing, 감사·금융 증거가 아니다.
- 자산은 KRW 하나만 선언합니다. `GET /api/state`와 export manifest `source_pin`의 `assets`가 `{namespace: fiat, reference: KRW, decimals: 0, max_atoms: 1000000000000}` 한 건이고, 명령 본문의 선택 필드 `asset`이 이와 다르면 `400 ASSET_MISMATCH`로 적용 전에 거절하며 저널·receipt를 남기지 않습니다. 금액은 정수이고 FX·교차 자산 합산·asset registry는 없습니다(PROVISIONAL per `docs/decisions/CAPITAL_UPSTREAM_BINDING.md` §3.6).
- 추가형 `CAPITAL-COA-V1` 후보 투영은 `GET /api/projection?mode=coa-candidate`로만 읽습니다(`capital/coa.py`, chart `SIMULATION_FIXED_V2`). 4자리 코드와 차원(`asset`, `advance_id`, `claim_id`, `sim_day`, `chart_version`, `terms_version`), KRW AssetSpec 한 개, 오버레이 이자 전기(1110/4100/4110, DEFAULTED 이후는 9700 메모), 청구 액면은 9100/9110 메모에만 둡니다. `GET /api/reconciliation?mode=coa-candidate`만 `coa_candidate_totals_vs_v1`, `interest_ledger_vs_projection` 및 `payment_ledger_vs_projection`, `recovery_ledger_vs_projection`, `writeoff_ledger_vs_projection` 검사를 더합니다. 후보는 납입 이자 현금 메모(1000/1110), 회수·상각(4300/5200), 9700 해제의 9790 및 미배분 현금 전용 9810/9890 메모를 포함합니다. V1 응답·manifest·golden은 그대로이고 `accounting_policy`는 `SYNTHETIC_UNADOPTED`, `tax`는 `NOT_BOUND`입니다. 수익인식·세무 채택이 아닙니다.
- 로컬 facade 계약은 `capital-local-facade/1` (`capital/contract/facade-v1.json`)입니다. `ProducerPort`의 기본 구현은 고정 FSM wrapper입니다. 양성·음성 vectors는 SEMANTIC_CONFORMANCE가 아니고, CAP-16 exact tuple은 NOT_BOUND입니다. 옵트인 `--producer gate-fake`는 127.0.0.1의 `LOCAL_FAKE_GATE`(`scripts/fake_gate.py`)에만 붙습니다. 그 라벨은 채택이 아니고 ProducerPort는 NOT_BOUND입니다. 옵트인 `--authorizer fake-idp`는 `POST /api/session`에서만 `scripts/fake_idp.py`의 HS256 토큰(커밋된 테스트 벡터 키, 자격 증명 아님)을 요구하는 `LOCAL_FAKE_IDP`이고, identity와 authentication은 NOT_BOUND입니다. 포트 목록은 [docs/SEAMS.md](docs/SEAMS.md)에 있습니다.
- 어댑터 정체성 클레임 표(`tests/adapter_identity_claims.json`, `KIX_CAPITAL_ADAPTER_IDENTITY_CLAIMS_V1`, 30행). `capital/adapter_identity_claims.py`는 별도 핀 `e2a029d8ac3af7575888dac22fc4bf173ebec232`의 `docs/contracts/ADAPTER_EVENT_IDENTITY.md` §2 정체성·§3 기수·§5 경우 행렬을 `ObservationPort` fake와 loopback facade로 실행합니다. 라벨은 `CLAIM_CONFORMANCE`, 결과는 `SIMULATED`입니다. facade 명령은 `COMMAND_BOUNDARY_ANALOGUE`이며 `COMMAND_RECEIPT_IDEMPOTENCY_IS_NOT_EVENT_IDENTITY`를 명시합니다. facade에 없는 범위는 `ISOLATION_ONLY`, 수단은 `METHOD_IS_CONTENT_NOT_SCOPE_IN_LOCAL_PROFILE` divergence입니다. 실제 제공자·커널·SEMANTIC_CONFORMANCE 주장이 아닙니다. `scripts/adapter_identity_claims_check.py`는 체크아웃 없이 `SKIPPED`, `--protocol-dir`는 읽기 전용 절·needle 드리프트와 `SOURCE_SHA256 match|differs`를 보고합니다.
- 일회성 다중 청구 참여 재생(`capital/participation.py`, `python3 -m capital.participation --input BOOK.json`). `docs/decisions/CAPITAL_PARTICIPATION_WINDOW.md`(`participation-window-decision`)의 여덟 잠정 `ADOPTED`와 `docs/decisions/CAPITAL_SETTLEMENT_POLICY.md`의 `entries.revenue_participation.value`(비율·상한·정책 버전·기간 종료 규칙)만 읽어, 단일 계약·단일 수익자의 합성 분류액 북을 메모리에서만 다시 접습니다. 명세서는 `(book_id, agreement_id, anchor_day)`이고 `(sim_day, sequence)` 순서로만 접습니다. 제외 클래스를 뺀 잔여를 홀더 우선 → 선지급 상계 → 참여 순으로 분해하고, anchor+90일을 포함하는 창 안 보정만 정산 금액을 바꿉니다. 창 밖 사실은 진단과 입력 digest에 남기고 금액을 바꾸지 않으며, 양의 배정은 누적 한도 latch와 기간 `T`까지만, 환수는 그 명세서 순배정 한도입니다. 관측일 `as_of_day` 종료 기준으로 명세서가 닫히고 모두 닫히면 `FINAL_SIMULATED`입니다. 어떤 결과도 저장·전기하지 않고 `SIMULATED`·`SHADOW_NOT_APPLIED`·`UNSUPPORTED_BY_PINNED_FSM`·production `NOT_AUTHORIZED` 라벨과 거짓 실행 플래그를 유지합니다. 독립 계산 기대치는 `tests/vectors/participation_window.json`에 고정되고 `python3 scripts/participation_vectors.py --check`가 어긋난 JSON 경로를 보고하며 아무것도 다시 쓰지 않습니다.

[청사진 요구사항·선행 매핑](docs/CAPITAL_REQUIREMENTS_KO.md), [API·연동 경계](docs/INTEGRATION.md), [검증 범위](docs/VALIDATION.md)를 참고하세요. 운영 절차는 [운영 핸드북](docs/OPERATOR_HANDBOOK_KO.md), [CAP 커버리지](docs/CAP_COVERAGE.md), [수용 점검표](docs/ACCEPTANCE_KO.md)에 있습니다. 채택된 금융 원장·수익참여·채권양수·담보/준비금·다중 자산·실제 Commerce/Protocol 연동은 정의와 선행조건을 유지하며 미구현 상태를 표시합니다. 로컬 복식 투영은 비채택 후보입니다.

## 오프라인 정책 캡슐 (SIMULATED)

기존 `workspace.json`을 담은 디렉터리와 같은 시점의 V2/V3 export manifest를
지정합니다. 원본은 읽기만 하며 캡슐은 작업공간 밖의 새 파일에 저장합니다.

```sh
python3 scripts/policy_capsule.py capture --workspace book --manifest evidence/manifest.json --out evidence/book.policy-capsule.json
python3 scripts/policy_capsule.py verify --workspace book --manifest evidence/manifest.json --capsule evidence/book.policy-capsule.json
python3 scripts/policy_capsule.py --check
```

`--check`는 합성 벡터 `tests/vectors/policy_capsule.json`을 읽기 전용으로
검증합니다. `integrity`와 evaluator `compatibility`는 별도 결과입니다.
`VERIFIED_CAPTURE_ONLY`는 포착 당시의 입력만 확인합니다. 인출 시점의 정책을
인증하거나 과거 포트폴리오를 재계산하지 않습니다.
[입력, 거부 판정과 보관 범위](docs/INTEGRATION.md#offline-policy-capsules-simulated)를 참고하세요.

## 검증

[`ProjectionPort` 교체 검증](docs/SEAMS.md#projectionport-replacement-gate)은 `python3 scripts/projection_vectors.py --check`로 실행합니다. `tests/vectors/projection_vectors.json`의 `SIMULATED` / `READ_ONLY_FIXTURE` 사례로 두 계정표의 원금 보존, 분개 균형, 입력·결과 분리와 오류 처리를 확인합니다. `LOCAL_PORT_CONFORMANCE`는 로컬 직접 호출에만 해당하며 CAP-13은 `NOT_BOUND`입니다.

`GET /api/policy/shadow`의 `multipayee_allocation`은 동결된 합성 스냅샷 세 개에 클래스 우선 배정과 클래스 내 최대 잉여법을 적용합니다. `SHADOW_NOT_APPLIED` 결과는 정산이나 지급에 반영되지 않습니다. 손으로 계산한 `tests/vectors/multipayee_shadow.json`의 일곱 사례는 `python3 scripts/multipayee_shadow_vectors.py --check`로 확인합니다.

`ShadowPolicyPort` 교체 검증은 `tests/vectors/shadow_conformance.json`의 합성 `SIMULATED` / `READ_ONLY_FIXTURE` 벡터로 열 가지 노트 구성에서 아홉 메서드의 결과, 입력 보존, 반복 호출, 정책 노트 누락·손상을 확인합니다. `python3 -m unittest discover -s tests -p 'test_shadow_conformance.py' -v`로 실행합니다. 통과는 로컬 포트 적합성만 뜻하며 업스트림은 `NOT_BOUND`, receipt는 `NONE`입니다.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/decision_bindings.py --check
python3 scripts/finance_properties.py --seeds 200 --check
python3 scripts/fsm_contract_claims_check.py --execute
python3 scripts/contract_invariants_check.py --execute
python3 scripts/contract_invariants_check.py --check
python3 -m unittest discover -s capital/vendor/credit_advance_f04 -p test_mock_credit.py -v
python3 scripts/manifest_vectors.py --check
python3 scripts/workspace_vectors.py --check
python3 scripts/http_hostile.py --check
python3 scripts/pack_vectors.py --check
python3 scripts/finance_vectors.py --check
python3 scripts/closeout_digest.py --check
python3 scripts/gate_faults.py --check
python3 -m unittest discover -s tests -p test_read_cut.py -v
python3 scripts/compat_preflight.py --check
python3 -m unittest discover -s tests -p test_port_composition.py -v
python3 scripts/forecast_vectors.py --check
python3 scripts/risk_scenario_vectors.py --check
python3 scripts/cure_quote_vectors.py --check
python3 scripts/participation_vectors.py --check
python3 scripts/docs_surface.py --check
npm ci
npx playwright install chromium
npm run test:browser
```

Playwright uses loopback ports 18765 and 8766–8768 for the four main projects.
It seeds a temporary workspace for acceptance views and leaves the default
development server on port 8765 and `build/demo-workspace` alone.

`tests/test_port_composition.py` composes `LOCAL_FAKE_IDP` session binding,
the compatibility preflight factory and `LOCAL_FAKE_GATE` through the real
loopback HTTP facade. Its local `CLAIM_CONFORMANCE` evidence uses only
SIMULATED commands and READ_ONLY_FIXTURE inputs, without either upstream
checkout. Identity, authentication and producer adoption remain `NOT_BOUND`;
passing these tests is not SEMANTIC_CONFORMANCE. Coverage includes F04 lifecycle
commands, authorized reads, rejected synthetic credentials, hostile gate replies,
first-result replay/conflict behavior and explicit unsupported-operation refusals.
See [docs/INTEGRATION.md](docs/INTEGRATION.md) for boundaries and
[docs/VALIDATION.md](docs/VALIDATION.md) for builder results.

한 명령 수용 사다리는 위 검사에 패키지 스모크와 시드 데모를 더합니다. 사람 수용 결정은 포함하지 않습니다.

```sh
python3 scripts/acceptance.py
```

결과는 커밋하지 않는 `build/acceptance-evidence.json`입니다. 명령, 종료 코드, 테스트 수, HEAD SHA, 도구 버전, vendor 해시, golden digest가 들어 있습니다. 단계가 실패하거나 빠지면 0이 아닌 코드로 끝납니다. CI는 매 HEAD에서 이 명령을 실행하고 evidence 파일을 올립니다. `storage-conformance` 단계는 `run_storage_vectors(factory)`로 메모리와 `LOCAL_FILE_WORKSPACE`를 같은 벡터에 통과시킨다. 그 통과는 SEMANTIC_CONFORMANCE가 아니고 CAP-11은 `NOT_BOUND`다. `upstream-claims` 단계의 라벨은 `CLAIM_CONFORMANCE`다. 프로토콜 체크아웃이 없으면 `scripts/upstream_claims_check.py`와 `scripts/agent_claims_check.py`, `scripts/read_model_claims_check.py`, `scripts/ce1_claims_check.py`, `scripts/adapter_identity_claims_check.py`, `scripts/lifecycle_claims_check.py`, `scripts/readiness_claims_check.py`의 인용 검증은 `SKIPPED`이며 그 상태는 통과가 아니다.

unittest 결과에서 건너뛴 테스트(`skipped`)와 예상된 실패(`expected_failures`)는 명령별·단계별로 따로 집계합니다. 두 항목은 `ran`에만 포함하고, 예상 밖의 성공(`unexpected successes`)은 unittest 판정에 따라 `failed`에 포함합니다.

`unit` 단계는 `python3 -m unittest discover -s tests -v` 다음에 `python3 scripts/decision_bindings.py --check`, `python3 scripts/finance_properties.py --seeds 200 --check`를 추가 명령으로 순서대로 실행한다. `upstream-claims` 단계는 `python3 scripts/upstream_claims_check.py --execute`, `python3 scripts/agent_claims_check.py --execute`, `python3 scripts/read_model_claims_check.py` (`--protocol-dir` 없이는 행 SKIPPED), `python3 scripts/ce1_claims_check.py --execute`, `python3 scripts/adapter_identity_claims_check.py --execute`, `python3 scripts/lifecycle_claims_check.py --execute`, `python3 scripts/readiness_claims_check.py --execute` 일곱 명령을 순서대로 실행한다. `python3 scripts/fsm_contract_claims_check.py --execute`는 `capital/vendor/manifest.json`에 등록된 69개 파일의 해시를 검증한 뒤 `tests/fsm_contract_claims.json`의 고정 클레임을 vendored `CreditMachine`/`SettlementMachine`으로 실행해 `CLAIM_CONFORMANCE`를 찍는다. `--protocol-dir`는 인용된 절과 needle만 읽기 전용으로 확인하고 실제 연동이 아니다. 이 검사는 unit discovery 안의 `tests/test_fsm_contract_claims.py`로도 실행되며 `upstream-claims` 단계의 명령이 아니다 — 네 번째 명령은 `python3 scripts/ce1_claims_check.py --execute`고 일곱 번째 명령은 `python3 scripts/readiness_claims_check.py --execute`다.

`python3 scripts/seed_demo.py --workspace DIR`는 쓰기 잠금을 얻은 뒤에만 기존 데모 파일을 초기화합니다. 잠긴 작업공간은 그대로 둡니다. `python3 scripts/seed_demo.py`는 고정 operation id로 종결·미이행·거절·취소·UNBOUND·정산 대기 케이스를 만듭니다. `tests/golden/demo.json`은 여섯 케이스의 `phase`·`settlement_gate`(`cases`), `state_digest`, 투영 합계, manifest `content_digest`, 그리고 읽기 전용 위험 분석의 `risk` 블록(`sim_day` 0, 미상환·준비금 요구액·HHI·`risk_digest`)을 고정합니다. instance id와 시각은 넣지 않습니다. 값이 달라지면 실패하고, 핀을 고치려면 `python3 scripts/seed_demo.py --update-golden`이 필요합니다. 금액은 합성 fixture 단위입니다.

`python3 scripts/sim_journeys.py`는 이름 붙은 합성 여정 `T03-sim`(예외 없는 전체 수명주기: 제안·승인·정산 결합·인출·`advance_day` 이자 발생·원금 전액 상환·종결), `T04-sim`(감사인 증적 사슬: 데모 장부 시드·auditor 결합·manifest 내보내기·`python3 -m capital.verify`·오프라인 작업공간 감사·대사 전부 MATCHED), `T05-sim`(부분 배정·상환·상환 중 환불·마진 콜·가속·늦은 현금·종결 또는 부도), `T06-sim`(`--workspace` 서버 SIGKILL 재시작·UNKNOWN 펜스·agent 제안을 사람이 실행)을 루프백 API로 돌립니다. 앞서 소개한 N1-sim부터 N5-sim과 C1-sim을 포함한 열 여정 모두 `SIMULATED`이고 `funds_executed`와 `integrated`는 false이며 T01–T06 자격 주장이 아닙니다. 핀은 `tests/golden/journey_t03_sim.json`, `journey_t04_sim.json`, `journey_t05_sim.json`, `journey_t06_sim.json`이고 어긋나면 실패합니다. 핀을 고치려면 `python3 scripts/sim_journeys.py --update-golden`이 필요합니다. `scripts/acceptance.py`의 `integrated-journeys` 단계가 이를 돌립니다.

브라우저 검사는 포트폴리오, 케이스, 투영, 명세서, 대사, 준비도, 운영 데스크(`#desk`), organizer/auditor/observer 화면을 데스크톱과 375px로 `test-results/`에 저장합니다. 운영 데스크는 `test-results/operator-desk/{desktop,mobile}/`에 `organizer.png`, `auditor.png`, `observer.png`로 남습니다. 빈 화면이나 콘솔 오류면 실패합니다. 스크린샷은 CI 아티팩트이며 커밋하지 않습니다.

CI는 동일 검사를 새 HEAD마다 실행합니다. UI 자동 검증과 독립 코드 리뷰는 실제 사용자 수용·아키텍처 승인·운영 승인과 구분합니다. Python HTTP 서버, 기본 메모리 receipt, 옵트인 `LOCAL_FILE_WORKSPACE` 파일은 개발용입니다. 내구 원장·멀티테넌트 인증·분산 잠금·stage5 durable transaction이 아닙니다.

Lifecycle claim table: `tests/lifecycle_claims.json` and
`python3 scripts/lifecycle_claims_check.py --execute` run twelve existing facade
behaviors over disposable `127.0.0.1` HTTP servers. Each result carries
`CLAIM_CONFORMANCE`, `SIMULATED`, and `funds_executed: false`. The table cites
LC-TERM, LC-FACT and LC-CUT in `docs/contracts/STATE_LIFECYCLE.md` at the separate
Protocol source pin `e2313ab473ea1b5a7b5b9246a564749188c1c2c8`. The 69 FSM vendor
files use the separate `8ba7f6c` delivery pin. Run with optional `--protocol-dir /path/to/protocol`
to check the pinned source blob, section and needle without writing that checkout.
Without a checkout the report is **citation SKIPPED**, including with `--execute`;
this is never citation success. The unchanged `upstream-claims` acceptance stage
runs adapter identity claims fifth, lifecycle claims sixth and readiness claims
seventh (324 claims total). These are limited local analogues:
client-owned UNKNOWN fencing, local instance fencing, development workspace replay,
and a READ_ONLY_FIXTURE late-cash scenario. Operational LC-TERM closure, provider
custody, distributed lease fencing, stage5 durability and SEMANTIC_CONFORMANCE
remain outside this table.

`GET /api/portfolio/snapshot?instance_id=<current instance>` returns one SIMULATED local diagnostic cut of terms rollup, risk, covenant watch and forecast. It requires `projection:read`; current session identity is mandatory. `COMPLETE` is limited to the in-process pinned producer with immutable fixture views, bound loaded terms and healthy reconciled storage. Gate-fake, mutable sources and degraded/unbound inputs return explicit `INCOMPLETE` diagnostics, never fabricated totals. The cut carries business, overlay, fixture and policy-input digests plus a deterministic snapshot digest. Terms rollup keeps draw day 0 while risk/covenants/forecast use recorded draw days; settlement cash day remains `EXPECTED_DAY_NOT_PROVIDED`. No workspace writes or real funds occur. Authentication, cross-process cuts and historical storage remain NOT_BOUND/out of scope. See `tests/test_portfolio_snapshot.py` for controlled concurrency and read-only evidence and `docs/INTEGRATION.md` for the contract.

### Interest accrual trace · SIMULATED

`GET /api/cases/{advance_id}/interest-trace?instance_id=` returns a detached
`KIX_CAPITAL_INTEREST_TRACE_V1` JSON report under the dossier's `projection:read`
permission (organizer/auditor). It explains recorded interest postings and stored
repayment/recovery witnesses, with F04 and overlay digest bindings. It never
accrues interest or changes the dossier, export, commands, or COA postings.

Each segment retains its overlay index/id, F04 journal boundary, posting day,
principal, tier, rates, terms version, elapsed `from_day`/`to_day` boundaries and
recorded contractual/default day split. Components show reduced exact cumulative
fractions before/after, their difference, posted KRW and carried remainders.
Posting equals the difference of cumulative floors independently per bucket;
sub-won carry survives payments. Recorded day counts remain authoritative: the
reader never adjusts interval endpoints or recalculates historical pricing.
Same-day operations add no synthetic segment. See [interval examples and payment
scopes](docs/INTEGRATION.md#interest-accrual-trace).

Payments are `UNVERIFIED_ASSERTED`: allocations, arithmetic witnesses, optional
citations, F04 references and resolved receipts are copied. Recovery quote/policy
witnesses are retained; post-write-off residual recoveries have no interest
allocation. Totals reconcile separate repayment, recovery and write-off scopes
against the existing fold. A drawn case without a recorded overlay terms binding
has `NOT_BOUND` computed blocks, including after a legacy v1 restore. A missing
draw gate affects only its own case. Unbound computed blocks carry status and
reason, and raw recorded payloads remain visible. With usable terms, undrawn
cases use `NOT_APPLICABLE / NOT_DRAWN` and bound cases may have no postings yet.
`trace_digest` is canonical SHA256 with the dossier's volatile-field exclusions,
for local integrity only, with no authentication claim. No hypothetical repricing,
waivers, maturity extension, UI, financial-term choices or external execution.
Tests: `tests/test_interest_trace.py`.

### Interest trace desk · SIMULATED

`/#desk` adds a read-only `#desk-interest-trace` panel (`SIMULATED`) for
`organizer` and `auditor` (`projection:read`) consuming
`GET /api/cases/{advance_id}/interest-trace?instance_id=`. It displays server
cut/digest bindings, accrual intervals, contractual/default exact fraction
carry (`exact_increment`, `cumulative_before/after`, `remainder_before/after`,
`posted_krw` including `0 KRW` carry), `UNVERIFIED_ASSERTED` repayments and
recoveries, context events, diagnostics, and separated totals verbatim with
zero browser arithmetic. Entry and linked F04 receipt references jump to
matching evidence rows in `#desk-audit-chain` (auditor when visible) or
`#desk-timeline-rows`, plus an in-panel verbatim drill-down (`#desk-trace-drilldown`).
Loading, unavailable terms (`NOT_BOUND`), empty history (`NO_POSTINGS_YET` /
`NOT_DRAWN`), request/validation errors, and unauthorized roles (`observer`
issues zero trace GETs) have distinct accessible states; changing cases or
refreshing invalidates prior responses. No repayment entry, waiver controls,
approval workflows, command POSTs, or queued repayment desk changes are added.
Tests: `tests/test_interest_trace_desk.py`, `tests/browser/interest-trace-desk.spec.cjs`.

### Advance case dossier · SIMULATED

`GET /api/cases/{advance_id}/dossier?instance_id=` returns a deterministic
`KIX_CAPITAL_CASE_DOSSIER_V1` document for one advance. Organizer and auditor
can download it from the operations desk; observer and agent receive 403.
The document copies the case, receipt chain, recorded overlay day and rows,
underwriting rule evaluation, terms line, full-payoff allocation proposal,
margin/covenant status and READ_ONLY_FIXTURE settlement evidence from existing
readers under one lock. No new financial arithmetic or workspace writes occur.
Underwriting `proposal`/`approve_authority` fields are copied rule outputs,
not a decision or authority granted to the reader. Missing terms produce
labelled `NOT_BOUND` blocks without numbers. Undrawn cases have
`NOT_APPLICABLE / NOT_DRAWN` terms-dependent blocks when terms are bound.

`dossier_digest` is SHA256 over the canonical document without that field,
with established volatile session/time keys removed recursively. It is a local
content digest; authentication, real identity and remote attestation remain
NOT_BOUND. Receipts without F04 journal rows are workspace-wide and labelled
`case_association: NOT_INFERRED`. PDF, multi-advance bundles and evidence-pack
inclusion are out of scope. The response carries its own cut and does not depend
on the desk manifest's availability.

The six demo dossiers are pinned in `tests/vectors/dossiers/`.
Run `python3 scripts/dossier_vectors.py --check` to detect drift, or use
`--write` to regenerate and `--dir` to target another dossier directory.
Coverage: `tests/test_dossier.py` and `tests/browser/case-dossier.spec.cjs`
(organizer/auditor captures at 1280px and 375px).

The provisional claim-slice registry is implemented under
[CAPITAL_CLAIM_SLICE_REGISTRY.md](docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md).
`GET /api/overlay/slices` lists SIMULATED / SHADOW_NOT_APPLIED slices and optional
registry-aware sizing/price quotes. Six organizer commands on
`POST /api/overlay/commands` register, open, impair, post recourse, resolve and
void. Advances share caps and borrowing base; holder-first arithmetic and shared
set-off sources prevent double use. The registry desk at `/#desk` is read-only.
There is no offering, title transfer, enforcement, real money or COA posting. The golden disposable demo uses demo-book claims:
`python3 scripts/seed_overlay_slices.py` checks
`tests/golden/overlay_claim_slices.json`; `--write` regenerates it explicitly.
See [INTEGRATION.md](docs/INTEGRATION.md) for fields and refusal codes and
[VALIDATION.md](docs/VALIDATION.md) for replay limits and verification evidence.

포트폴리오 현금 데스크 (`portfolio-cashflow-desk`, CAP-01/CAP-20): `#desk`에서 기존 `GET /api/portfolio/snapshot?instance_id=…`의 한 SIMULATED 절단면으로 현금 사다리·미정 일정·코버넌트 사유·위험 타일·advance 상세를 읽는다. 정산 현금/원금/계약 이자는 별도 흐름이며 가용 현금 잔액을 만들지 않는다. 기존 시계·새로고침·UNKNOWN 복구만 사용하고 상환 게시를 구현하지 않는다. `INCOMPLETE`/`NOT_BOUND`와 지연 응답 경계, 접근성·역할·375px 검증은 `tests/test_portfolio_cashflow_desk.py`, `tests/browser/portfolio-cashflow-desk.spec.cjs`에 있다. 상세 운영법은 [한국어 핸드북](docs/OPERATOR_HANDBOOK_KO.md)의 `portfolio-cashflow-desk` 절을 따른다.

[SIMULATED servicing headroom](docs/decisions/CAPITAL_SERVICING_HEADROOM.md)
limits fresh admission to 400 stored F04 receipts and 1,800 overlay entries.
Existing-case servicing and explicit clock commands share the remaining
space up to 500 receipts and 2,000 entries. Every generated record counts.
Byte, per-advance, per-slice and clock limits still apply. Check
`GET /api/state` → `capacity` for the two cutoffs and remaining slots.
See [workspace capacity](docs/INTEGRATION.md#simulated-workspace-capacity)
for replay, restore and refusal rules.

Recorded provider-capture assertions are implemented under
[CAPITAL_OBSERVATION_RECORD.md](docs/decisions/CAPITAL_OBSERVATION_RECORD.md).
`POST /api/overlay/commands` accepts `op: "record_external_fact"` from the
organizer only (agent `403 FACT_AGENT_FORBIDDEN`, other roles
`403 FACT_ROLE_FORBIDDEN`), folding `PROVIDER_PAYMENT_CAPTURE` facts into
`state.observations` keyed by fact id with a derived `ACTIVE`/`SUPERSEDED`
status. Every fact is a constant `SIMULATED` + `UNVERIFIED_ASSERTED` +
`funds_executed: false` + `provider_call_made: false` assertion — never a
provider/bank/chain confirmation and never reconciliation or set-off cash.
Recording enforces `operation_id` dedup (`409 FACT_IDEMPOTENCY_CONFLICT`),
clock CAS (`409 SIM_CLOCK_STALE`), the note's bounds (`409 SIMULATION_CAPACITY`
scope `external_facts`, `409 FACT_SUPERSEDE_DEPTH`), claim existence
(`409 FACT_CLAIM_UNKNOWN`) and the volatile/personal-key ban
(`400 OVERLAY_VOLATILE_KEY`). `GET /api/reconciliation` gains the conditional
check `recorded_captures_vs_claim_face` (`MATCH`/`ASSERTED_MISMATCH`/`NO_FACTS`,
diagnostic `OBSERVED_FACT_MISMATCH` only) only while observations exist; the
offline workspace auditor computes the same row. Facts move no money, never
gate the FSM or shadow derivations, and appear only inside the V3 `overlay`
manifest section — `demo.json` and `overlay_empty.json` stay byte-identical.
The seeded disposable demo pins `tests/golden/overlay_observations.json`:
`python3 scripts/seed_overlay_observations.py` checks it, `--write`
regenerates explicitly.


### Cursor-paginated facts (SIMULATED)

`GET /api/export/facts?instance_id=<current>&limit=100` requires `export:read`.
Save each response's exact bytes as `page-0000.json`, `page-0001.json`, … in an
otherwise empty directory; pass its `next_cursor` as `after` until it is null.
`GET /api/export/facts/schema` serves `KIX_CAPITAL_FACTS_SCHEMA_V1`. Rows contain
accepted F04 journal entries and the overlay journal in commit order, with KRW
integer atoms, declared widths and a duplicate marker. The technical limit is
1..500. A changed journal or overlay cut returns `409 CUT_MOVED`; collection
stops. A new collection requires an explicit invocation with a new directory.
Invalid cursors return `400 INVALID_CURSOR`. Unhealthy storage returns 503,
including for continuing cursors; no empty substitute book is exported.

`python3 -m capital.verify --facts DIR` checks canonical bytes, hashes, chaining,
cut counts, built-in fixtures, F04 replay, overlay fold and overlay links.
It exits 1 on an input refusal or corruption. The pinned schema and tamper
corpus are in `tests/vectors/facts/`. Run `python3 scripts/facts_vectors.py --check`
to check their bytes. Explicit regeneration uses `python3 scripts/facts_vectors.py --write`.

The read phase limits a directory to 4096 entries and 2500 matched `page-*.json`
files before opening any page. It checks the 8 MiB per-page and 64 MiB aggregate
budgets before each open and checks the 32-level JSON nesting budget before
decoding (`capital.facts.INPUT_LIMITS`). The same bounds apply to the facts
directory in `capital.evidence_crosscut`. The verifier refuses symlinks and other
non-regular pages and uses no-follow, nonblocking opens to guard against races.
It compares the pathname and descriptor before and after reading to detect
page replacement and changes in file metadata. Input refusals report `INPUT_DIR_ENTRIES`,
`INPUT_PAGES`, `INPUT_PAGE_TOO_LARGE:<file>`, `INPUT_TOTAL_TOO_LARGE:<file>`,
`INPUT_NOT_REGULAR:<file>`, `INPUT_CHANGED:<file>` and `INPUT_JSON_DEPTH:<file>`,
kept distinct from the semantic mismatch reasons. They are demo technical bounds
sized above the adopted producer caps (500 operations, 2000 overlay entries,
4 KiB entries, 4 MiB envelopes, page limit 1..500), not financial limits; every
export this demo can produce fits them, including the worst pagination of the
maximum book (2500 rows sealed at limit=1: 2500 pages, ~21 MiB).

Labels remain `SIMULATED`, `source_cut: NOT_BOUND`, `authentication: NOT_BOUND`,
with `stage7_authenticated_export: false` and a non-claim of
`k-stage7-authenticated-export`. Hashes detect corruption; consistent replacement
with all hashes rebuilt cannot be detected. No source authority, signing, import,
resume, Arrow/Parquet, SQL or multi-asset support is provided. The offline facts
verifier supports built-in fixtures only; custom fixtures fail `FIXTURES_MISMATCH`.

### Offline statement source trace

`python3 scripts/statement_trace.py --workspace DIR` reads `DIR/workspace.json`
once, audits those captured bytes, restores them offline, and prints the existing
five-category statement plus a separate deterministic contribution map as canonical
JSON. Exit 0 means local consistency; exit 1 reports input/consistency failure;
exit 2 means argument misuse. No file workspace lock, write, repair, keyset or
provider is used. Redirect stdout outside the source workspace to retain evidence.

The `KIX_CAPITAL_STATEMENT_PROVENANCE_V1` document traces every numeric statement
field (including capacity configuration) through named roots and escaped JSON
Pointers. Signed witnesses reconstruct approved amounts, drawn/repaid/outstanding
exposure, claim reservations, fixture settlement cash and refunds. Sibling cases
share one claim reservation in the total; repayment does not release it, close
does, and default retains it. Every built-in fixture contributes cash/refunds once,
including all ten demo-book fixtures, even when multiple cases reference it.

F04 case views and journal-backed amount witnesses use `source_classification: SIMULATED`.
Settlement cash, refunds and the confirmed cash shown on exposure rows use
`READ_ONLY_FIXTURE` sources generated locally. Demo-derived wrappers and witness
terms additionally carry `SYNTHETIC_FIXTURE_PROFILE`,
`profile_version: CAPITAL-DEMO-BOOK-V1`, `policy_adopted: false` and
`funds_executed: false`. Amounts are synthetic KRW integer units; beneficiary and
payee labels are synthetic roles. Historical receipt results are checked against
the immediate journal prefix, including shared reservations. When present,
`receipt.funds_executed` and `receipt.result.funds_executed` must both be the
boolean `false`, even for receipts without a journal entry. Current F04 credit
views must explicitly set all F04 simulation flags to `false`. These include
`ownership_mutated`, `ticket_ownership_authoritative`, `collateral_perfected`,
`legal_debtor_bound`, `revenue_assigned` and `external_pledge_complete`.
Contradictory flags fail the workspace audit at restore. The trace
still identifies the affected receipt and field. Journal-linked
receipts also record replay references for these checks. Optional missing fields
remain `NOT_BOUND`. Unknown extensions and other facade metadata are unvalidated. The
existing audit's required receipt details remain required. Original persisted
receipts are preserved without restore-added labels.
Non-finite numbers, including overflow in receipt extensions, fail the strict JSON audit.
For older F04 workspaces accepted by the audit, the provenance records the
persisted state digest and the statement uses the restored runtime's digest.

`primary_sales`, `resale_sales` and `actual_paid` remain three separate `NOT_BOUND`
categories without numeric substitutes. Hashes and replay prove local consistency,
not workspace authenticity, authenticated historical fixture provenance, external
receipts, provider completeness, actual cash movement or Capital revenue.
No statement categories or legacy export construction change.

Focused synthetic inputs and expected diagnostics/maps live in
`tests/vectors/statement_trace/` (empty, shared claim, lifecycle, optional detail,
rehashed tampered input). Check them with
`python3 scripts/statement_trace_vectors.py --check`; deliberate updates require
`python3 scripts/statement_trace_vectors.py --write`.
### Operator repayment desk · SIMULATED

At `#desk`, an organizer selects a drawn case, enters an `UNVERIFIED_ASSERTED`
amount and optional synthetic `evidence_ref`, selects **서버 배정 미리보기**, then
explicitly selects **모의 상환 명시적 기록** once. A prior explicit sim_day advance
must have bound the terms (`REPAYMENT_TERMS_NOT_BOUND` otherwise). Preview uses
recorded draw_day and sim_day, independently of the hypothetical day fields.
It is a hypothetical constant-principal quote, **not a guaranteed posting
allocation**: accumulated ledger dues, prior payments and held cash can change
what posting records. All allocation amounts come from the server.

The desk shows recorded default interest, interest, principal, held cash,
synthetic evidence, F04 references and the receipt. `SIM_UNAPPLIED_MEMO` is a
held memo; the desk cannot release or refund it. Advisory `close_gate` and quote
`close_ready` never automatically close a case or change the existing close
policy. Auditor records are read-only; observer and agent sessions cannot post.
On UNKNOWN, the persisted operation blocks further commands across tabs and
reloads. After a server restart, reload the page and use the explicit receipt
lookup. A matching receipt restored from the file workspace clears UNKNOWN.
If the receipt is missing or mismatched, the write block stays in place. A
recovered receipt remains visible if the subsequent state refresh fails. No
automatic retry occurs. Stale session/clock errors require a successful refresh
and a fresh explicit preview. The direct F04 repayment flow remains
available separately. Browser coverage: `tests/browser/repayment-desk.spec.cjs`.

## Offline SQLite projection cross-check

```sh
python3 -m capital.sql_audit tests/vectors/pack/clean.json
python3 -m capital.sql_audit /path/to/evidence-pack.json
python3 -m unittest discover -s tests -p test_sql_audit.py -v
```

`capital/sql_audit.py` verifies `KIX_CAPITAL_EVIDENCE_PACK_V1` and its declared fixture-row digest before loading embedded journal and fixture facts into stdlib SQLite `:memory:` with fixed schemas and parameterized inserts. It supports complete embedded V2/V3 manifests with `SIMULATION_FIXED_V1`, the pinned Protocol source and the exact declared KRW AssetSpec. V3 overlay hashes are verified; overlay accounting is `NOT_CHECKED`. No service restore, keys, server, input-file writes, database files or output-file options are involved.

SQL separately recomputes drawn/repaid/outstanding principal, claim/payee face and refund conservation, exact transaction headers (including empty lifecycle entries), V1 posting lines, account balances and debit/credit totals. V1 postings cover `sim-committed`, `sim-pending`, `sim-refund`; statement exposure covers all advances and settlement/refund covers all embedded fixtures. Approved/reserved statement categories are outside the checked scope. The seeded book gives principal 65,000 / 20,000 / 45,000 and debit = credit = 385,000; an empty journal gives principal zero and debit = credit = 300,000, all **SIMULATED** fixture atoms.

Input JSON rejects duplicate keys, invalid UTF-8, BOM/NUL, non-finite numbers and fraction/exponent tokens before float conversion. Checked monetary facts require exact integers (no booleans or numeric strings) in 0..10^12; offers, repayments, claim gross and payee faces must be positive. Aggregates use signed int64 with a conservative preflight budget (documented in [INTEGRATION.md](docs/INTEGRATION.md)); oversized arithmetic fails before SQLite opens. The deterministic JSON report includes input/pack/manifest/section digests and ordered `MATCHED` / `MISMATCH` / `NOT_CHECKED` checks. Failed audits omit aggregate results. Exit 0 means all required checks matched, 1 means input/audit failure, 2 means argument misuse.

This is **LOCAL_ONLY / SYNTHETIC_UNADOPTED**, with `funds_executed:false`. Hash-consistent arithmetic can still describe fabricated facts. Source authentication, completeness, stage7 authenticated export and independent external assurance remain **NOT_BOUND**. This does not adopt an accounting policy, tax treatment, COA payment/write-off postings or a storage backend. Semantic mutants are generated in `tests/test_sql_audit.py`; no vectors or goldens are rewritten. `python3 scripts/docs_surface.py --check` continues to guard the documented surfaces.
### Bounded loopback facts collection

With a local Capital server already running, select a **new** artifact directory
outside the checkout and every source workspace; its parent must exist:

```sh
python3 scripts/collect_facts.py \
  --endpoint http://127.0.0.1:8765 \
  --out /tmp/capital-facts-run-001 \
  --limit 100 --max-pages 1000 \
  --max-response-bytes 4194304 --max-total-bytes 67108864 --timeout 10
python3 -m capital.verify --facts /tmp/capital-facts-run-001
```

The stdlib collector uses GET only, bootstraps one session, and saves exact
canonical response bytes as `page-00000000.json`, `page-00000001.json`, … .
`next_cursor: null` ends fetching; successful offline verification establishes
completion. Exit 0 means `COMPLETE.json` was atomically published with status
`VERIFIED_COMPLETE`, ordered filenames, byte counts, SHA256 hashes and the
existing verifier report. Re-verify the pages before later use: a marker records
collection success and cannot protect files from later edits.

Existing outputs (including empty directories and symlinks) are refused. The
collector creates no parent directories and leaves source workspaces untouched.
Page count, per-response body bytes, aggregate body bytes (including bootstrap
and error responses), and a finite deadline per request bound collection. The
endpoint must be exactly `http://127.0.0.1:PORT` (optional final `/`). Proxy
environment variables are ignored; redirects, compression and chunked/ambiguous
framing are refused. Responses must close after their declared body.
The synthetic bootstrap token stays in memory and never enters artifacts or
collector diagnostics; token-bearing pages are refused before writing.

`CUT_MOVED`, `SESSION_CHANGED`, storage-health refusal, timeout, malformed data,
failed replay or failed file publication terminates with exit 1 and no completion
marker. Invalid CLI arguments exit 2. Partial directories are inspectable but
incomplete and cannot be resumed. Investigate the failure, then explicitly choose
a different new directory for another invocation. No automatic restart, cursor
reset, command submission, polling, server snapshot retention or workspace import
is provided. All output remains `SIMULATED`, source authority and authentication
`NOT_BOUND`, and `stage7_authenticated_export: false`. No new signing or stage-5
durability claim is made. See [integration details](docs/INTEGRATION.md) and the
[operator handbook](docs/OPERATOR_HANDBOOK_KO.md).

### Read-only claim-slice desk · SIMULATED

Open `/#desk` and **Claim-slice registry · 읽기 전용 검사** as an organizer or
an auditor (`projection:read`). The registry shows PROPOSED, OPEN, IMPAIRED,
RESOLVED and VOID rows from `GET /api/overlay/slices`. Use each row's inspection
button to read server-reported encumbrance, outstanding, holder service,
shortfall, recourse receipts, lifecycle flags and recourse source/quote evidence.
Claim links focus the existing settlement evidence row; related advance links
use exact claim/settlement identifiers and open the existing desk timeline and
dossier. These associations establish neither ownership nor authentication.

Choose a fixture claim/payee and explicitly enter a non-negative integer
`expected_days` assumption to inspect a quote. All three query parameters travel
together; server amounts and ordered registry guard reasons are displayed
literally. Missing values stay unavailable. The browser does no financial
arithmetic and the panel sends no command POSTs. Capacity counts/bounds are
server values, not newly calculated limits. There are no slice command forms.

`EMPTY`, `NOT_BOUND`, capacity, invalid-response and `STALE_SESSION` states are
explicit. Input edits, refresh start, role changes and desk exit clear the old
quote immediately, including when `/api/state` fails. After a session error, use **세션 다시 조회 · 페이지 다시 열기** to reload the
page with the selected role, then explicitly inspect again. Overlay reads bracket each registry
read to reject observed changes in instance, F04 digest, overlay digest or day;
this is a local consistency check, not an atomic snapshot or a freshness lease.
`SIMULATED`, `SHADOW_NOT_APPLIED`, `SIMULATION_ONLY_NOT_OFFERED_V1` and false
execution flags remain visible. No title transfer, money movement or production
readiness is claimed; the parked shadow-policy workbench is unchanged.

See [operator guidance](docs/OPERATOR_HANDBOOK_KO.md#slice-registry-desk),
[listing/quote contract](docs/INTEGRATION.md#slice-registry-desk), and
`tests/browser/slice-registry-desk.spec.cjs`. Its stdlib launcher
`tests/browser/helpers/slice_registry_server.py` seeds all five states into a
disposable memory book using the existing registry helpers and
`ScenarioReplaySource`; it binds only to loopback and the tests stop it.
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
`GET /api/risk/shared-caps` (`projection:read`) reports the existing shared-cap
policy from one service-locked local capture. This SIMULATED,
SHADOW_NOT_APPLIED report separates F04 advance principal from counted OPEN /
IMPAIRED slice face and labels their sum
`CONSERVATIVE_SLICE_FACE_POLICY_MEASURE`. PROPOSED, RESOLVED and VOID count zero.
Slice face is a conservative policy measure, distinct from purchase price,
accounting exposure and available cash. `/api/risk` remains advance-only.
Recorded SIMULATED provider captures change the overlay cut without changing
shared capacity; candidate loss allowances remain separate accounting measures.
Existing beneficiary / portfolio caps determine signed remaining capacity and
integer permille utilization; headroom grants no draw authority and changes no
enforcement. Missing, malformed or stale policy inputs and unsupported capture
adapters return `NOT_BOUND`, with null row containers and no invented capacity.
See [integration contract](docs/INTEGRATION.md) and the
[shared-cap operator procedure](docs/OPERATOR_HANDBOOK_KO.md#shared-cap-utilization).
Focused verification: `python3 -m unittest tests.test_shared_caps -v`.
### Offline synthetic event stress

`python3 scripts/event_stress.py --workspace DIR --spec events.json` audits the
single captured `DIR/workspace.json` and emits canonical JSON. It reads no live
route and writes neither workspace nor financial postings. Example request:

```json
{"format":"CAPITAL_EVENT_STRESS_V1","events":[{"event_id":"E1","claim_refs":[{"claim_id":"sim-committed","trade_id":"sim-trade-sim-committed","currency":"KRW"}]}],"scenarios":[{"scenario_id":"S1","event_id":"E1","kind":"ADDITIONAL_OPEN_REFUND_KRW","additional_open_refund_krw":100}]}
```

Every independent scenario raises each distinct member claim's open refund once.
Baseline terms, rates, exposure and logical day stay fixed. Claim witnesses show
membership, source digest, mapped payees, refund increment and integer floor
arithmetic; advance context is NON_ADDITIVE. Eligible face covers unique captured
fixture claims, including outside/unfinanced claims. Borrowing base, headroom
and hypothetical breaches cover recorded drawn advances with proven allocation.
Unfinanced claims acquire no rate or borrowing permission. Shared reservations,
unresolved slices/holders and unsupported refund mappings retain null dependent
metrics and explicit coverage. Reports never assert portfolio safety.

All outputs are `SIMULATED`, provisional, `applied=false`, `funds_executed=false`,
`workspace_mutated=false`, production `NOT_AUTHORIZED`. Input, financial policy,
event policy, implementation mapping, and raw/normalized request digests are
included; historical policy authentication remains `NOT_BOUND`. `COMPLETE` exits
0 (including a hypothetical breach); `PARTIAL`, `UNAVAILABLE`, and `REJECTED`
exit 1; CLI argument misuse exits 2. Invalid requests reject atomically without
financial results. The effective payload cap is the lower of the adopted event
policy and shared 8,192-byte request bound. Other lower existing capacities apply.

The mapping and supported domain are documented in
[CAPITAL_EVENT_STRESS_BINDING.md](docs/decisions/CAPITAL_EVENT_STRESS_BINDING.md).
The deterministic synthetic input/report corpus is `tests/vectors/event_stress.json`;
`python3 scripts/event_stress_vectors.py --check` checks its bytes read-only.
Regenerate intentionally with `python3 scripts/event_stress_vectors.py --write`.

### Local upstream re-pin evidence checker

`python3 scripts/upstream_repin_check.py --check --root .` reads the eight
ADOPTED provisional entries in
[CAPITAL_UPSTREAM_REPINS.md](docs/decisions/CAPITAL_UPSTREAM_REPINS.md).
It classifies only the declared vendor and five claim-table surfaces as
`EXECUTABLE_VENDOR` or `EXECUTABLE_CITATION`. Historical decision sources stay
`RESEARCH_BASELINE`; equal SHA strings do not expand the inventory. Today's
vendor and citation pins remain `HOLD`. The read-model draft at `244595d` is
registered independently by
[CAPITAL_READ_MODEL_QUERY_PIN.md](docs/decisions/CAPITAL_READ_MODEL_QUERY_PIN.md);
its claims are separate from the locked vendor surface.

For a hypothetical local comparison:

```sh
python3 scripts/upstream_repin_check.py --baseline BASELINE --candidate CANDIDATE --evidence EVIDENCE.json
```

The baseline policy governs both snapshots. Evidence and hashed logs must live
outside both snapshots. The checker reads local sources, artifacts and command
records; it never fetches, switches, repairs pins or executes candidate code.
`EVIDENCE_COMPLETE` means completeness for review only. This `SIMULATED`,
provisional checker **does not authenticate an adoption receipt**. Approval,
adoption, seam acceptance and receipt authentication remain `NOT_BOUND`.
Exit 0 reports `HOLD` or `EVIDENCE_COMPLETE`, exit 1 reports findings/invalid input,
and exit 2 reports argument misuse. See [the input contract](docs/INTEGRATION.md#local-upstream-re-pin-evidence)
for dependency, regeneration, content-digest and validation requirements.
The separate `upstream-repin-inventory-contract-invariants` follow-up and its
`PENDING_NOTE_REGISTRATION` remain unchanged.

### Offline servicing agenda (SIMULATED)

Read one audited `DIR/workspace.json` and print a logical-day agenda. To save
the standalone Korean HTML page, redirect stdout to a **new file outside the
workspace**.

```sh
python3 -m capital.servicing_calendar --workspace DIR
python3 -m capital.servicing_calendar --workspace DIR --horizon-days 0
python3 -m capital.servicing_calendar --workspace DIR --horizon-days 90 --html > /tmp/servicing-agenda.html
```

The JSON default covers the recorded day through 30 days ahead, inclusive.
Choose 0–366 days. Earlier open items retain their dates as `OPEN_AT_START`.
Undated rows explain the missing evidence. Check `truncated` and
`omitted_count` for the combined 128-row limit. Each date cites its sources
and conditions. Eligibility grants no execution authority. The reader takes
no lock, sends no notifications and never advances the clock.

See the [agenda contract](docs/INTEGRATION.md#servicing-deadline-agenda)
and [operator guide](docs/OPERATOR_HANDBOOK_KO.md#servicing-deadline-agenda).
Run `python3 -m unittest discover -s tests -p test_servicing_calendar.py -v`
and `python3 scripts/docs_surface.py --check`.

### Servicing by recorded draw cohort (SIMULATED)

Run `python3 -m capital.vintage --workspace DIR` to audit one capture of
`DIR/workspace.json` and print deterministic JSON. The default covers twelve
30-day cohorts starting on simulation day 0. For days 30 through 89 use
`python3 -m capital.vintage --workspace DIR --cohort-start-sim-day 30 --cohort-count 2`.
The reader takes no workspace lock and writes nothing to the source.

Closed, defaulted and written-off draws retain their original denominators.
Check `unassigned` for draws without reliable dates, `outside_range` for
omitted dated draws and each metric's coverage before using its exact ratio.
The report describes recorded servicing only. Historical policy authentication
and actual investment performance remain `NOT_BOUND`.

See the [report contract](docs/INTEGRATION.md#vintage-servicing-report) and
[operator guide](docs/OPERATOR_HANDBOOK_KO.md#vintage-servicing-report).
`python3 scripts/vintage_vectors.py --check` compares the mixed and legacy
books with `tests/vectors/vintage.json` in memory. Run the focused tests with
`python3 -m unittest discover -s tests -p test_vintage.py -v`.

### Residual obligations after terminal status

`python3 -m capital.residuals --workspace DIR` emits canonical JSON from one
captured, audited `DIR/workspace.json`, entirely offline using Python stdlib.
The `KIX_CAPITAL_RESIDUAL_OBLIGATIONS_V1` register is `SIMULATED` /
`READ_ONLY_RESIDUAL_REGISTER`. Terminal FSM status does not mean every obligation
is extinguished: principal can be fully repaid and CLOSED while interest or
unapplied cash remains; DEFAULTED cases can retain claims before and after a
recorded write-off. IMPAIRED slices can retain outstanding amounts and shortfall.

Five separate sections retain case/slice identity, lifecycle, existing fold
values and indexed supporting journal references: `closed_unpaid_interest`,
`unapplied_cash`, `defaulted_unwritten`, `post_writeoff_residual_claims`, and
`impaired_slice_residuals`. Each integer metric has its own reconciliation and
total; there is no grand total, cash netting across cases, addition of F04
exposure to a residual claim, or addition of slice shortfall to outstanding.
Fractional sub-won remainders remain separate from integer totals.

`COMPLETE` means only the declared recorded population was audited and
reconciled. Missing monetary evidence is `NOT_BOUND`, with null amounts and
null category metric totals plus known subtotals; it is never inferred as zero.
Validated zero rows remain visible. Slice figures use the latest recorded slice
witness containing the claim, require its mapped payee and recorded baseline,
and retain its `claim_view_sha`; later settlement history is `NOT_BOUND`.
Audit/restoration failure emits `AUDIT_FAILED` with null sections. Exit codes:
0 `COMPLETE`, 1 `INCOMPLETE`/`AUDIT_FAILED`, 2 argument misuse.

Reads take no workspace lock and preserve source bytes/modes. Identical bytes,
supplied path and local audit inputs produce identical output (the existing
audit path and saved envelope metadata are retained). This register establishes
no authentication, actual payment, waiver, refund/cash release, collection,
slice write-off, legal collectability or accounting recognition. It performs
no workspace mutation, new persistence, statement reclassification or external call.
There is no HTTP route, application navigation, desk, or served-UI change; a
separate read-only offline HTML renderer consumes the existing report.
See [the contract](docs/INTEGRATION.md#residual-obligations-report)
and [the operator handbook](docs/OPERATOR_HANDBOOK_KO.md#residual-obligations-report).
Focused checks: `python3 -m unittest discover -s tests -p test_residuals.py -v`
and `python3 scripts/docs_surface.py --check`.

### F04 exposure and recovery balance bridge

Run `python3 -m capital.exposure_bridge --workspace DIR` to explain the recorded
integer KRW balances for each advance. The read-only `SIMULATED` report audits
one capture of `DIR/workspace.json`, records its hashes, and cites the original
F04 and overlay journal indexes behind each check. Use the residual obligations
register for the obligation inventory.

F04 principal freezes at default. For example, with 90,000 KRW of default-day
principal and 172 KRW of posted interest, a 1,000 KRW simulated receipt pays
172 KRW of interest and 828 KRW of principal. F04 stays at 90,000 KRW while
recovery principal falls to 89,172 KRW. A writeoff can reduce recovery principal
to zero while retaining a separate residual claim. Subsequent receipts reduce
that claim as a single amount. A fully repaid advance stays `DRAWN` until
an explicit close. The report checks unpaid interest on `CLOSED` advances
separately. The measures overlap, so portfolio coverage reports counts.

Interest checks require a posting with the journal-derived principal for each
applicable clock tick, up to the recovery cutoff. The accepted draw and adopted
terms determine the rates and standard maturity. Recorded default and
acceleration events can shorten maturity. The bridge records the terms-note hash
and recalculates the day split, exact cumulative accrual and rounded posting
delta before verifying interest. With terms and the clock already bound at
draw, a same-day payoff with no applicable tick verifies zero interest. Exit 0
means `COMPLETE`.
Exit 1 means `INCOMPLETE` (such as a missing default anchor or inconsistent
accrual, with unverified amounts shown as null) or
`AUDIT_FAILED` (rows null). Exit 2 means argument misuse. Authentication, actual
payments and financial recognition are `NOT_BOUND`. See the [integration
contract](docs/INTEGRATION.md#exposure-basis-bridge) and [operator handbook](docs/OPERATOR_HANDBOOK_KO.md#exposure-basis-bridge).

The hand-calculated expectations in `tests/vectors/exposure_bridge.json` are
exercised by `python3 -m unittest discover -s tests -p test_exposure_bridge.py -v`.

### Scoped agent case brief · SIMULATED

The provisional `POST /api/agent/query_case` is a `SIMULATED`,
`CAPITAL_LOCAL_EXTENSION` outside the pinned five-tool claims. It requires the
agent route permission and an explicit host-issued, in-memory subject grant.
It discloses only the granted IDs, three attributable facts (unknown = null),
local content digest and authority labels. All failures return the same HTTP 200
unavailable result. No receipts, dossiers, commands, models or persistence are
involved. See `tests/test_agent_brief.py` and `tests/test_agent_brief_http.py`.

### Operator command reasons

Optional `operator_reason` records free-form organizer context on F04 and overlay commands; both desks show it as text and offline audit/evidence-pack digests cover it. No personal data; not authentication or approval evidence.

### Offline origination review inventory (SIMULATED)

`python3 -m capital.origination --workspace DIR` reads `DIR/workspace.json`
once, audits that capture, and emits canonical JSON in stable `advance_id`
order for every undrawn, nonterminal F04 case. Each row keeps its recorded
amount and phase, its independent F04 draw preview, and the separate advisory
U1–U6 underwriting record. The proposed phase is `OFFERED`.
`COMPLETE` means inventory coverage. Exit codes are **0** for complete inventory,
**1** for incomplete policy evidence or failed audit/restoration/invariants,
and **2** for argument misuse. Audit failure yields `AUDIT_FAILED` with
`cases: null`; restoration/invariant failure also suppresses all case conclusions.
Missing policy evidence remains `NOT_BOUND` and makes the report `INCOMPLETE`.
Even an empty inventory requires the adopted underwriting inputs, including
the caps, the decision threshold, each U1–U6 check exactly once and an advance
rate for every defined interest tier. Underwriting requires a payee mapping for
the case beneficiary and for beneficiaries whose active slices contribute to
portfolio exposure.

Individually acceptable previews do not establish simultaneous fundability.
Underwriting remains advisory. F04 previews do not evaluate every live command
guard, including the separate slice draw guard. This offline tool takes no
workspace lock, repairs nothing, issues no command, and creates no reservation
or receipt. Authentication and historical policy provenance remain `NOT_BOUND`;
the policy provenance describes currently loaded local inputs. It computes no
combined approval score, funding sequence, shared-cap optimization or admission
decision, and changes no offer, term, live facade or UI.

The labelled synthetic scenarios in `tests/vectors/origination.json` exercise
approved, FSM-refused, policy-declined, proposed and slice-constrained cases.
Amounts are derived from existing policy boundaries. Verify them with
`python3 -m unittest discover -s tests -p test_origination.py -v` and run
`python3 scripts/docs_surface.py --check`. The report contract is documented in
[docs/INTEGRATION.md](docs/INTEGRATION.md).

### Offline origination review page (SIMULATED)

Save the Korean page explicitly **outside the source workspace**. Choose a
new destination because shell redirection opens the file before validation.

```sh
python3 -m capital.origination_html --workspace DIR > /tmp/origination-review.html
```

Open the saved UTF-8 HTML locally. Each summary count links to the first
matching case. The index links to every case. Compare the F04 draw preview,
advisory U1–U6 checks and missing evidence separately. A preview can pass
while underwriting recommends declining. The page includes the workspace
path, case identifiers, amounts, reasons and source and policy digests.
It has embedded CSS, local fragment links and no scripts, forms or external
resources. It cannot approve or draw.

To render saved V1 JSON without reading its workspace, use
`python3 -m capital.origination_html --report FILE` or `--report -` for stdin.
The renderer checks structure, references and consistency. It cannot
authenticate the supplied evidence. Exit 0 means `COMPLETE`. Valid
`INCOMPLETE` and `AUDIT_FAILED` reports emit a diagnostic page and exit 1.
Malformed reports exit 1 with no HTML. Argument errors exit 2.

See the [operator handbook](docs/OPERATOR_HANDBOOK_KO.md#origination-review-page).
Run `python3 -m unittest discover -s tests -p test_origination_html.py -v`
and `python3 scripts/docs_surface.py --check`.

### Disposable UC3 hold replay (SIMULATED)

The replay fixture `tests/vectors/uc3_replay.json` pins synthetic
### Minimum cure quote for a simulated margin call

`python3 -m capital.cure_quote [--scenario ID | --list]` emits canonical JSON
(`KIX_CAPITAL_CURE_QUOTE_V1`, `SIMULATED` / `READ_ONLY_CAPTURED_INPUT_ADVISORY`)
from a bounded registry of built-in disposable scenarios; stdlib only. For one
drawn advance under a recorded `CALLED` margin state it inverts the existing
`margin.measure` predicate: `required_principal_reduction_krw` (R) is the
smallest integer reduction that ends the breach, `posted_interest_due_krw` (I)
is the unpaid posted interest, and `interest_witness` gives the exact accrual
numerators and denominator. `G = I + R`, `A = min(H, G)`, `N = G - A` separate gross
repayment resources, applied held cash and minimum new cash (all zero when
R = 0, with interest still disclosed).

The repayment witnesses share one fresh operation ID across separate disposable
service copies of the same captured state.
The quoted posting checks coverage, the one-KRW-less probe checks for a
remaining breach when N is positive, and `plan_cures` checks whether the planner
proposes a cure entry. The tick can still refuse if the quoted posting uses the
last overlay slot. A command refusal leaves minimum
confirmation unknown unless the coverage predicate was independently checked.
`arithmetic_sufficient`,
`command_admissibility` (`ADMISSIBLE_AT_SNAPSHOT` / `REFUSED` / `UNKNOWN`)
and `recorded_cure` are reported separately; the source journal, receipts,
clock and workspace bytes never change. Refusals keep independently
established arithmetic; missing bindings are `NOT_BOUND` with named fields;
expired windows, accelerations, terminal and recordless cases carry null
amounts. `input_digest` binds the captured inputs, including the loaded state
of the built-in repayment allocator and the overlay and repayment bounds.
Custom allocator adapters return `NOT_BOUND` for an active call. `quote_digest`
binds the whole report, and `is_stale` detects changes to the inputs.
Exit codes: 0 evaluated, 1 internal failure, 2 argument misuse. The full
scenario responses are pinned in `tests/vectors/cure_quote.json` and
`python3 scripts/cure_quote_vectors.py --check` compares bytes.
Focused checks: `python3 -m unittest tests.test_cure_quote -v`
## repayment-schedule-comparison

`python3 -m capital.repayment_compare --workspace DIR --schedule schedules.json`
audits one captured `workspace.json` and compares two explicit payment schedules
on separate disposable memory copies of one drawn, nonterminal advance. This is
`SIMULATED`, with `applied: false`, `workspace_mutated: false` and
`funds_executed: false`. It is a counterfactual comparison, not an optimizer or
funding forecast. The workspace is never locked or saved.

```json
{"format":"KIX_CAPITAL_REPAYMENT_SCHEDULES_V1","advance_id":"sim-a","horizon_sim_day":10,"schedules":[{"id":"earlier","payments":[{"at_sim_day":3,"amount_krw":45000}]},{"id":"later","payments":[{"at_sim_day":6,"amount_krw":45000}]}]}
```

Supply exactly two uniquely named schedules, each with 0–32 payments, using
integer sim-days in nondecreasing order from capture through the shared horizon.
Equal-day payments keep their supplied order. The loaded policy bounds apply;
amounts must be integers in `0..amount_max_krw` (currently `10^12`). Zero payments
still require held cash under the existing handler. Unknown fields, duplicate
JSON keys, floats, booleans, invalid dates, unsupported cases and unusable policy
bindings are rejected. A capture-day payment requires an existing terms binding;
a later positive day advance can establish it normally.

The canonical `KIX_CAPITAL_REPAYMENT_COMPARISON_V1` report includes source hashes,
full audit, local loaded policy provenance, per-step outcomes, exact accrual and
fractional carry, principal/interest/cash, close advisory and selected-advance
residual reconciliation. Failed steps stay visible and later steps on that
branch are `NOT_ATTEMPTED`. Only a `COMPARABLE` report includes numeric B-minus-A
deltas. No independent residual categories are totaled. With a folded terms
binding, a draw-day horizon can show exact `0/1` accrual and zero held cash for
an empty schedule. Missing monetary evidence remains null/`NOT_BOUND`.
Authentication, actual payments and historical policy provenance remain
`NOT_BOUND`.

Exit codes: 0 comparable, 1 validation/audit/execution/report failure, 2 CLI
misuse. Identical captured bytes, specification, workspace path and local
policy/fixture/audit inputs produce identical report bytes. No live posting,
new terms, maturity extension, waiver, policy capsule, external cash assumption,
automatic close/default/recovery/write-off, HTTP or UI surface is added.
Whole-workspace day advances retain the existing handler's effects on unrelated
advances; those advances are never pruned. See the [report contract](docs/INTEGRATION.md#repayment-schedule-comparison).
Focused checks: `python3 -m unittest discover -s tests -p test_repayment_compare.py -v`
and `python3 scripts/docs_surface.py --check`.
Refund frontier analytics (SIMULATED / provisional):
`GET /api/risk?refund_frontier=1&instance_id=…` requires `projection:read`.
It returns integer-KRW boundaries, predecessor witnesses, per-advance margin
measurements, affected cases, coverage and canonical source/result digests.
Portfolio minima are `ASSESSED_CASES_ONLY`; incomplete beneficiary minima are
null unless a validated existing breach proves zero. Immutable fixtures, missing
line refund attribution and positive residual slice encumbrance are explicit
diagnostics. This read writes no journal and makes no forecast or probability claim.
Pinned synthetic evidence: `tests/vectors/refund_frontier.json`;
`python3 scripts/refund_frontier_vectors.py --check`.
Disposable UC3 hold replay: `tests/vectors/uc3_replay.json` pins synthetic
arrival, boundary, conflict, capacity and operator-review evidence. Run
`python3 scripts/uc3_replay.py --check` to compare it without rewriting it.
The CLI uses complete synthetic snapshots (schema and a copyable example in
[INTEGRATION](docs/INTEGRATION.md)); it writes canonical JSON to stdout:

```sh
python3 scripts/uc3_replay.py --snapshot /tmp/uc3-snapshot.json
python3 scripts/uc3_replay.py --replay /tmp/uc3-snapshots.ndjson
python3 scripts/uc3_replay.py --snapshot - < /tmp/uc3-snapshot.json
```

All results are provisional/SIMULATED and `SHADOW_NOT_APPLIED`, with
`funds_executed=false`. Cash stays held even when eligible or proposed for
review. This command has no persistent workspace, provider or release port.

### Offline residual obligation review page

`python3 -m capital.residual_review --workspace DIR > /tmp/residual-review.html`
prints self-contained UTF-8 HTML to stdout; save outside the source workspace.
It calls `capital.residuals.report_workspace` once, preserving its evidence scope
and nonzero failure outcome. Open the saved file locally and use native tables,
fragment navigation and expandable details to inspect the five separate
categories, original journal references, audit checks and exact remainders.
Known subtotals, unknown counts, NOT_BOUND amounts and genuine zero remain
separate; hashes identify integrity, not authentication. No scripts or external
resources, grand total, cash netting, collection, waiver or cash-release controls
are added. COMPLETE covers only the declared recorded population; INCOMPLETE
and AUDIT_FAILED remain prominent (exit 1; CLI misuse 2; COMPLETE 0).
See [operator instructions](docs/OPERATOR_HANDBOOK_KO.md#residual-obligation-review-page).
Focused tests: `python3 -m unittest discover -s tests -p 'test_residual*.py' -v`.

### Loss allowance candidate V2

`GET /api/projection?mode=coa-candidate` includes `ALLOWANCE` delta postings
(1190/5100), an `allowance` population block and `reserve_pool` memo under the
[adopted provisional decision](docs/decisions/CAPITAL_LOSS_ALLOWANCE.md).
Amounts use authoritative TERMS weights and recorded draw tiers, economic
operation order and crossed maturity days. `tier` is required on allowance
posting dimensions. `allowance_vs_risk_reserve` is the sixth candidate check;
seed demo is MATCH at 30,750 KRW. The TERMS portfolio floor and overlay reductions
can expose honest mismatches with the existing risk reader. Missing evidence
is NOT_BOUND/null. Everything remains SIMULATED / SYNTHETIC_UNADOPTED /
`policy_adopted=false` / NOT_IN_EXPORT_V1; 3100/3200 remain unposted.

Offline parity is opt-in: `python3 -m capital.verify --workspace DIR --mode coa-candidate`.
Omitted mode retains the default audit and evidence-pack contract. Recovery and
gross write-off postings 4300/5200 retain their existing behavior; V2 releases
allowance once immediately before the existing gross write-off. The new
ALLOWANCE source posts only 1190/5100. See the [integration contract](docs/INTEGRATION.md#loss-allowance-postings)
and [handbook](docs/OPERATOR_HANDBOOK_KO.md#loss-allowance-postings).

## Protocol delivery

The local bundle pins kix-protocol `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`. It contains all 69 tracked F04 and F01–F03 reference files, the two OpenAPI documents, the FSM command contract and the BOOTSTRAP SDK byte pins. For a read-only checkout at that SHA, run `python3 scripts/protocol_bundle.py --check --protocol-dir PATH` and `python3 scripts/protocol_bundle.py --test-vendor --protocol-dir PATH`. The latter runs both vendored suites and the database-free Stage-5 tests. The local gate checks the delivery tuple before each POST. CAP-16 and upstream query and source-map adoption stay `NOT_BOUND`.

## 정산 지연과 상환 재원 보고서

오프라인 CLI는 감사한 합성 작업공간에서 `demo-org-alpha`의 선택 선지급 상환 의무와 고유 정산 재원의 일별 충족액을 비교합니다. 아래 예제는 `tests/vectors/funding_gap/`의 같은 캡처를 사용합니다.

```sh
python3 scripts/funding_gap.py --workspace tests/vectors/funding_gap --schedule tests/vectors/funding_gap/timely.schedule.json
python3 scripts/funding_gap.py --workspace tests/vectors/funding_gap --schedule tests/vectors/funding_gap/late.schedule.json
python3 scripts/funding_gap.py --workspace tests/vectors/funding_gap --schedule tests/vectors/funding_gap/insufficient.schedule.json
python3 scripts/funding_gap_vectors.py --check
```

60일의 합성 상환 의무는 10,115원입니다. 당일 유입이면 부족액은 0원, 이틀 지연이면 최대 10,115원과 말일 0원, 1원 적은 당일 유입이면 최대·말일 모두 1원입니다. 평가된 시나리오는 부족액이 있어도 종료 코드 0을 반환합니다. 모든 결과는 `SIMULATED`·`READ_ONLY_FIXTURE`이며 실행 권한은 `NOT_AUTHORIZED`입니다. [한국어 운영 절차](docs/OPERATOR_HANDBOOK_KO.md#오프라인-상환-재원-부족-보고서) · [입출력 계약](docs/INTEGRATION.md#offline-funding-gap-report)

같은 정산 재원에서 양수 금액을 여러 번 유입시키는 일정은 각 유입의 `release_offset_krw`로 예산 안에서 서로 겹치지 않는 구간을 지정합니다. 구간이 누락되거나 겹치면 보고서는 `UNEVALUATED`를 반환합니다.
