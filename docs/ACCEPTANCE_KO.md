# Capital 로컬 수용 절차

체크아웃과 zipapp에서 로컬 시뮬레이션을 실행하고, 역할별로 이미 있는 자동 검사와 맞춰 본 뒤, 사람이 증거 파일을 읽고 합격·불합격을 적는 절차다.

사람 수용은 아직 일어나지 않았다. `scripts/acceptance.py`가 0으로 끝나도 사람이 수용한 것이 아니다. 금액·역할·공연은 합성이다. 실자금, 실 PG, 은행, KYC, 제공자 호출이 없다.

## Capital-local 추가 여정 (SIMULATED)

`python3 scripts/sim_journeys.py --check`는 `integrated-journeys` 단계에서 기존
T03-sim–T06-sim, N1-sim–N5-sim과 C1-sim까지 열 여정을 검사한다. N과 C 이름은 Capital-local이며
upstream T-rung 의미나 자격을 주장하지 않는다. `funds_executed: false`,
`integrated: false`, `qualification_claimed: false`를 유지한다.

- N1-sim: disposable ScenarioReplaySource의 call-fire → inclusive cure deadline
  (미치유) → acceleration → HUMAN_OPERATOR_DECISION의 DEFAULT_ELIGIBLE 제안.
  F04 default는 호출하지 않으며 DRAWN 상태를 유지한다.
  고정 증거: `tests/golden/journey_n1_sim.json`.
- N2-sim: agent 제안은 HUMAN_PENDING이며 organizer가 proposal_id를 인용한
  실제 모의 repay 명령을 제출한다. receipt의 `effects_executed: false`는 agent가
  실행하지 않았다는 뜻이다. auditor는 receipt와 journal을 대조하고 manifest와
  workspace를 offline 검증한다. 변조된 citation은 검증 실패해야 한다.
  고정 증거: `tests/golden/journey_n2_sim.json`.
- N3-sim: interest-only payment on day 15, final principal-bearing payment on day 30,
  advisory CLEAR, then explicit close. Expected allocations and fractional carry are
  calculated independently from adopted terms. Pin: `tests/golden/journey_n3_sim.json`.
- N4-sim: human default on the adopted eligibility day, bounded recovery, refusal one
  day before write-off eligibility, explicit write-off at the boundary, then late
  recovery. No F04 revival or interest beyond the stop day; loss-reserve absorption
  is zero and `NOT_BOUND`. Pin: `tests/golden/journey_n4_sim.json`.
- N5-sim: 별도 disposable loopback 장부 두 개에서 slice recourse → advance recovery,
  반대 순서를 비교한다. holder 서비스·SERVED_IN_FULL 뒤에도 공제가 유지되고,
  합성 환불 impairment, stale quote, 이중 등록·source 초과, agent의 여섯 slice
  명령과 post_recovery 거절을 HTTP 원 receipt·overlay entry·불변 snapshot으로 검사한다.
  고정 증거: `tests/golden/journey_n5_sim.json`.
- C1-sim은 같은 합성 마진 콜을 세 장부로 복사한다. 기한 당일 최소 금액을
  납입하면 다음 `advance_day`가 기한 당일의 `CURED`를 기록한다. 1원 부족하면
  위반이 남아 다음 날 가속된다. 가속 후 납입해도 가속은 유지된다. 운영자가
  명시적으로 부도를 기록한 뒤 새 상환은 거절되고 이전 상환의 중복 요청도
  원금을 다시 줄이지 않는다. `python3 scripts/sim_journeys.py --journey C1-sim --check`로
  `tests/golden/journey_c1_sim.json`의 견적, 이자·원금 배분, F04 영수증과
  오버레이 순서를 대조한다.

N3-sim and N4-sim restart file workspaces, preserve original posting receipt cores
and both digests, and probe duplicates/conflicting identities without a second economic
effect. Each verifies a V3 manifest, read-only workspace audit and every facts page
(limit 3, through the terminal cursor), including truncated/tampered evidence refusal.
N4 uses a `SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT` on a disposable settlement book.
After closing it, the ordinary workspace server reopens immutable `READ_ONLY_FIXTURE`
inputs; the exported cut describes that reopened context, not a persisted settlement
book. Existing principal-only journeys and their six goldens remain unchanged.
No COA payment postings, allowance mechanics or upstream qualification are added.

N5의 변경 가능한 `ScenarioReplaySource` 정산 이벤트는
`SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT` / `DISPOSABLE_BOOK_ONLY`다.
워크스페이스의 불변 `READ_ONLY_FIXTURE`를 변경하거나 변경 소스의 영속성을 주장하지 않는다.
슬라이스는 `SHADOW_NOT_APPLIED`, 회수는 SIMULATED recorded posting, 준비금은
`NOT_BOUND`다. 합성 승인자 이름은 인증된 두 번째 승인자가 아니다.
새 배분 정책·다중 수취인·제공자 호출·실자금 실행은 없다.

실자금·외부 제공자·인증은 없고 제안 자체는 프로세스 메모리 메모다.

## 체크아웃에서 설치하고 실행

Python 3.10 이상. 패키지 설치와 DB는 없다. 저장소 루트에서 실행한다.

1. `python3 -m capital.server`를 실행하고 브라우저로 `http://127.0.0.1:8765`를 연다. 다른 host는 거절된다. 기본 상태는 프로세스 메모리다. 검증: tests/test_capital.py::HttpTests.test_local_headers_and_static
2. 재시작 뒤에도 receipt를 보려면 `python3 -m capital.server --workspace ./var/capital-workspace`를 쓴다. `durable`은 `LOCAL_FILE_WORKSPACE`이며 stage5 내구 거래가 아니다. 검증: tests/test_persistence.py::FileWorkspaceTests.test_round_trip_restores_canonical_state_and_original_receipts

## zipapp에서 실행

0.2.0은 결정 노트를 번들하므로 체크아웃 밖에서도 조건·정책·심사·결정 인덱스가 같은 잠정 정책을 읽는다. `notes_source=BUNDLED_IN_ARTIFACT`와 실제 노트의 `note_sha256`을 manifest에서 대조한다. 금융 조건/심사/결정 본문은 금융 조건 노트, 정책은 정산 노트, 결정 행은 자기 노트 해시다. smoke는 `sim_day` 이자 누적과 workspace 재시작 후 동일 overlay 상태·출처도 확인한다. 실자금이나 사람 수용 결과가 아니다.

`<version>`은 `capital/__init__.py`의 `__version__`이다. 이 문서에 해시나 빌드 횟수를 적지 않는다. 아티팩트는 서명되지 않았고 게시되지 않았다.

1. `python3 scripts/build_release.py --out dist`로 `dist/capital-<version>.pyz`를 만든다. 검증: tests/test_release.py::BuildTests.test_two_builds_match_and_archive_is_pinned
2. `python3 dist/capital-<version>.pyz --version` 다음 `python3 dist/capital-<version>.pyz`로 체크아웃 없이 같은 루프백 서버를 띄운다. 파일이 필요하면 `python3 dist/capital-<version>.pyz --workspace ./var/capital-workspace`다. 검증: tests/test_release.py::SmokeTests.test_smoke_journey_restart_and_version

## 역할별 절차

역할은 `POST /api/session`으로 고르는 합성 역할이다. 인증이 아니다.

### organizer

1. 화면의 기본 역할로 결합 여정(제안, 승인, 정산 결합, 인출, 상환, 종결)을 끝까지 진행하고 export 재생이 맞는지 본다. 금액은 합성 fixture다. 검증: tests/browser/journey.spec.cjs::complete bound lifecycle, repayment and export
2. 같은 여정이 API에서 액면 예약과 상환 순서를 지키는지 확인한다. 검증: tests/test_capital.py::DomainTests.test_full_journey_and_read_only_settlement
3. 운영 데스크(#desk) 진단 구역이 건강·workspace 상태·명령/오버레이 용량·op별 receipt 카운터·event_log written/errors/dropped를 데스크 진입·역할 전환·데스크 새로고침 시 권한 범위에서 서버 값 그대로 보여 주는지 본다. `진단 새로고침`으로도 값을 다시 조회할 수 있는지 확인한다. 검증: tests/browser/operator-health-desk.spec.cjs::organizer sees health, capacity and counters that match the APIs, refreshed only on demand
4. 키보드만으로 `진단 새로고침`에 도달해 Enter로 다시 조회하고 용량 표기가 `현재/최대`로 읽히는지 본다. 검증: tests/browser/operator-health-desk.spec.cjs::keyboard walkthrough reaches the diagnostics refresh and capacity labels stay readable
5. 조회 실패 시 재시도·복구 조작 없이 unavailable로만 표시되는지 본다. 검증: tests/browser/operator-health-desk.spec.cjs::a failed metrics read shows an unavailable state once, with no retry or repair controls
6. 서버 재시작 뒤 이전 프로세스의 진단 값이 남지 않고 새 프로세스 카운터만 표시되는지 본다. 검증: tests/browser/operator-health-desk.spec.cjs::a restarted session clears stale diagnostic values back to the new process counters

### auditor

1. auditor로 바꾼 뒤 쓰기는 거절되고 export와 대사는 읽히는지 본다. 검증: tests/browser/auditor-role.spec.cjs::auditor session blocks every write and still reads export and reconciliation
2. 민감 읽기 경로가 역할 행렬과 같은지 확인한다. 검증: tests/test_auth.py::HttpAuthTests.test_sensitive_reads_follow_the_matrix
3. 등록된 모든 경로를 네 역할과 토큰 없는 호출자로 나눈 표 전체가 루프백 서버의 실제 응답과 같은지, agent 레인과 등록되지 않은 경로 404를 포함해 확인한다. 검증: tests/test_auth_matrix.py::LiveMatrixTests.test_every_cell
4. auditor도 허용된 진단(건강·용량·metrics 카운터)을 같은 값으로 읽는지 본다. 검증: tests/browser/operator-health-desk.spec.cjs::auditor gets the same permitted diagnostics

### observer

1. observer는 manifest를 받지 못하고 쓰기 횟수가 늘지 않는지 본다. 검증: tests/browser/export-manifest.spec.cjs::observer cannot export
2. observer의 export 요청이 403인지 확인한다. 검증: tests/test_export_manifest.py::ManifestTests.test_http_auditor_may_export_the_manifest_and_observer_may_not
3. observer는 진단 구역에서 허용된 건강 정보만 보고 `/api/metrics`·`/api/overlay` 요청 없이 서버 거절 사유만 표시되는지 본다. 검증: tests/browser/operator-health-desk.spec.cjs::observer gets health only with the server denial shown

## 사람 점검표

아래 칸은 사람이 `build/acceptance-evidence.json`을 읽고 채운다. 자동 사다리가 파일을 만들어도 이 점검표가 통과한 것은 아니다. 칸은 비워 둔다.

`stages[*]`는 stage id `unit`, `storage-conformance`, `pinned-vendor`, `upstream-claims`, `node-check`, `browser`, `packaged-smoke`, `seeded-demo`, `integrated-journeys` 아홉 전부다.
`unit`의 세 번째 명령은 `python3 scripts/finance_properties.py --seeds 200 --check`이며, 서버 없이 여섯 금융 산술 속성을 고정 시드로 검사합니다. 실패 시 seed와 축소 입력을 출력하고 1로 끝납니다. 라벨은 `SIMULATED`, cap 경계 입력은 메모리 안의 `SYNTHETIC_PROBE`입니다.

- [ ] 사다리 결과
  - PASS: evidence.ok == true 이고 evidence.stages[*].status == "passed"
  - FAIL: evidence.ok 가 false 이거나 한 stage의 status가 passed가 아니다
- [ ] 정직 라벨
  - PASS: evidence.label == "SIMULATED" 이고 evidence.funds_executed == false
  - FAIL: evidence.label 이 SIMULATED가 아니거나 evidence.funds_executed 가 true다
- [ ] vendor 바이트
  - PASS: evidence.vendor_hashes.verified == true
  - FAIL: evidence.vendor_hashes.verified 가 false다
- [ ] golden digest
  - PASS: evidence.golden_digests.status == "recorded"
  - FAIL: evidence.golden_digests.status 가 recorded가 아니다
- [ ] 추적 정보
  - PASS: evidence.head_sha 가 있고 evidence.tool_versions.* 의 python, node, npm, playwright, capital 이 비어 있지 않다
  - FAIL: evidence.head_sha 가 없거나 evidence.tool_versions.* 의 한 값이 비어 있다

## 아직 묶이지 않은 준비도

이 블록은 `python3 scripts/not_bound_checklist.py --write`가 `CapitalService().readiness()`로 만든다. `GET /api/readiness`와 같은 함수다. instance id와 시각은 넣지 않는다. 사람 수용 결과가 아니다. 준비도가 바뀌면 `--write`로 다시 쓰고, `python3 scripts/not_bound_checklist.py --check`가 어긋남을 실패로 본다.

<!-- generated:not-bound begin -->
- [ ] financial-contracts (DECISION_REQUIRED; CAP-02, CAP-03, CAP-04): 수익·원가 정의와 배분 순서/상한
- [ ] financial-contracts (DECISION_REQUIRED; CAP-02, CAP-03, CAP-04): 채권 양도량·보유자·대가·우선순위
- [ ] financial-contracts (DECISION_REQUIRED; CAP-02, CAP-03, CAP-04): PROVISIONAL_PRODUCT_DECISION per docs/decisions/CAPITAL_FINANCIAL_TERMS.md (CAPITAL-TERMS-V1)
- [ ] financial-contracts (DECISION_REQUIRED; CAP-02, CAP-03, CAP-04): UNSUPPORTED_BY_PINNED_FSM · requires upstream FSM change · 환불 부담·리셀 취소 부담·수익 참여·채권 매입·UC1~UC4 잔여 분할의 FSM 적용
- [ ] financial-contracts (DECISION_REQUIRED; CAP-02, CAP-03, CAP-04): 180일 미결 현금 타이머·D+1 영업일 지급 배치·제공자 반환 명령은 SHADOW_DEFERRED
- [ ] producer-binding (UPSTREAM_REQUIRED; CAP-07, CAP-16): 확대 catalogue와 generated SDK의 exact source/manifest
- [ ] producer-binding (UPSTREAM_REQUIRED; CAP-07, CAP-16): SEMANTIC_CONFORMANCE profile과 양성/음성 vectors
- [ ] producer-binding (UPSTREAM_REQUIRED; CAP-07, CAP-16): Commerce/Protocol 동일 producer tuple과 실제 서비스 qualification
- [ ] durable-finance (UPSTREAM_REQUIRED; CAP-11, CAP-13, CAP-14, CAP-15): 채택 backend와 stage5/6 경제 원천
- [ ] durable-finance (UPSTREAM_REQUIRED; CAP-11, CAP-13, CAP-14, CAP-15): Finance 후보 8개 채택과 계정/세무 정책
- [ ] durable-finance (UPSTREAM_REQUIRED; CAP-11, CAP-13, CAP-14, CAP-15): stage7 source cut·watermark·인증 export·부분 자료 거절
- [ ] assets-and-rights (UPSTREAM_REQUIRED; CAP-12, CAP-17, CAP-18, CAP-19): asset registry/u128/FX 계약과 적합성
- [ ] assets-and-rights (UPSTREAM_REQUIRED; CAP-12, CAP-17, CAP-18, CAP-19): RS 규모·privacy·currentness, TL 및 coin 잠금 결정
- [ ] assets-and-rights (UPSTREAM_REQUIRED; CAP-12, CAP-17, CAP-18, CAP-19): AgentGrant/ActionPermit 및 최소 공개 계약
- [ ] release (NOT_AUTHORIZED; CAP-20): 사용자 제품 수용과 적용 가능한 독립 감사
- [ ] release (NOT_AUTHORIZED; CAP-20): 실여신/PG/은행/KYC·면허/법무와 운영 책임
- [ ] release (NOT_AUTHORIZED; CAP-20): 인증/TLS/보존·복구·개인정보·배포 명시 승인 per docs/decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md
upstream_binding: NOT_BOUND
source_integrity.all_matched: true
<!-- generated:not-bound end -->
