# Capital 청사진 요구사항과 구현·선행 매핑

CAP-14 observation seam: `ObservationPort` / `LocalFakeObservation` now supplies a
SIMULATED, read-only fixture fold only. CAP-14 and CAP-16 remain NOT_BOUND. The
fixture separately pins ADAPTER_EVENT_IDENTITY draft 0.1 at `e2a029d8ac3af7575888dac22fc4bf173ebec232`,
SHA256 `e640151bbdff15b67584337e6cdb6e95b2cc9c060f48dcc9de45df84f8de5345`,
as cited in CAPITAL_UPSTREAM_BINDING section 2. This is not the FSM pin or an
adoption of production identity, aliasing, authenticated queries, or wire layout.

현재 실행·참조 소비자가 사용하는 Protocol 기준은 다음 네 가지다.

- (1) **`8ba7f6c36373ac0ec49246f51f7471c164ac3a28`** — 현재 F04·F01–F03 전달 핀이다. `capital/vendor/manifest.json`은 reference 파일 69개의 SHA256을 고정한다. OpenAPI·SDK·로컬 게이트와 `tests/upstream_claims.json`, `tests/fsm_contract_claims.json`, `tests/ce1_claims.json`, `tests/readiness_claims.json`, `tests/contract_invariants.json`이 이 기준을 사용한다.
- (2) **`244595db1524cbb1a01148baa07d6d28cd1b8dc6`** — `tests/read_model_claims.json`은 [CAPITAL_READ_MODEL_QUERY_PIN.md](decisions/CAPITAL_READ_MODEL_QUERY_PIN.md)에 따라 `docs/contracts/READ_MODEL_QUERIES.md` 초안 0.1을 전달 핀과 독립적으로 인용한다.
- (3) **`e2a029d8ac3af7575888dac22fc4bf173ebec232`** — `tests/agent_claims.json`은 `docs/contracts/AI_DELEGATION_AUTHORITY.md` 초안 0.1과 `reference/ai_delegation/` mock을 읽기 전용으로 인용한다([CAPITAL_UPSTREAM_BINDING.md](decisions/CAPITAL_UPSTREAM_BINDING.md) §3.9). 이 mock은 `capital/vendor/`와 manifest에 포함되지 않는다. `tests/adapter_identity_claims.json`도 같은 커밋의 `docs/contracts/ADAPTER_EVENT_IDENTITY.md`를 인용한다.
- (4) **`e2313ab473ea1b5a7b5b9246a564749188c1c2c8`** — `tests/lifecycle_claims.json`은 `STATE_LIFECYCLE.md`의 LC-TERM·LC-FACT·LC-CUT을 인용한다.

2026-10-18 조사 당시의 Capital main `f1c5651b40bf9a15077a37a9769276dc28b8e1a1`과 Commerce main `7c2452645c50b8ede17bdd762794adeabe42319e`는 연구 기록이다. `docs/decisions/`의 각 결정 노트는 `기준`·`bases` 칸에 그 노트 작성 시점의 역사적 연구 체크아웃을 따로 기록한다(예: [CAPITAL_CLAIM_SLICE_REGISTRY.md](decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md)의 kix-protocol `9eb6b9f`). 그 값은 노트의 출처 증명이며 실행·참조 구속이 아니므로 위 고정의 범위 밖이다. 이전 CI·설계 후보·미래 계획의 존재를 현재 구현 완료로 옮기지 않는다.

`tests/contract_invariants.json` is a declared, unregistered EXECUTABLE_CITATION consumer of (1), §3 INV-1..INV-5 prose only. `CLAIM_CONFORMANCE` / `SIMULATED`; kernel execution and vendor additions are false. Follow-up `upstream-repin-inventory-contract-invariants` registers binding-note §3.2 bound_tables, §3.6 default impact list and the decision_bindings test_module record; current status `PENDING_NOTE_REGISTRATION`.

DEV_ONLY `--dev-keyset`은 로컬 shared-HMAC 다중 kid·명시적 retirement 실험입니다.
`KEY_RETIRED`는 제공된 keyset snapshot 기준이며 운영 폐기 정책이 아닙니다.
CAP-15 stage7 인증 export, external key, authentication은 계속 NOT_BOUND입니다.

`python3 -m capital.signature_inventory --keyset-file SNAPSHOT.json A.json B.json`은
명시한 export 목록을 한 번 읽은 DEV_ONLY keyset snapshot으로 오프라인 점검합니다.
파일별 선언 digest·kid와 기존 verifier 결과를 순서대로 보고하며 retirement는
그 snapshot 기준만 뜻합니다. 1–100개, 파일당 8 MiB, 합계 64 MiB, JSON 깊이
128의 자원 한도를 적용하고 symlink·비정규 파일·부분 처리의 전체 성공을 거절합니다.
keyset은 정확히 mode 0600이어야 하며 합성 fixture는 임시 복사본만 chmod합니다.
서명·원본 수정·재서명·자동 rotation·운영 폐기 정책은 없습니다. CAP-15 인증 및
source cut은 계속 NOT_BOUND이며 `funds_executed: false`입니다.
## draw-order-rehearsal

범위 권위는 이 노드의 사용자 작업 지시(2026-11-03, KIX Capital program node
`draw-order-rehearsal`: “Rehearse competing draw orders and explain their portfolio
consequences”)다. 새 정책 위임이나 allocation priority 채택이 아니다.
`capital/draw_order.py` / `tests/test_draw_order.py`는 명시적 workspace 캡처를
감사하고 APPROVED advance 2–4개 모든 순열을 독립 메모리 서비스에서 기존
underwriting/command 경로로 리플레이한다. 중복·미등록·부적격 선택은 실행 전
거절한다. 원천 read는 한 번이고 source lock/write·network·signing key는 없다.

CLI는 `python3 -m capital.draw_order --workspace DIR --advance sim-a --advance sim-b`.
`KIX_CAPITAL_DRAW_ORDER_REHEARSAL_V1` canonical JSON+newline에는 SIMULATED,
감사·입력 해시, policy_inputs, baseline, orderings, 각 단계 직전 U1–U6 기록,
실제 영수증/API 오류, claim 예약·advance/slice 노출 전/후/증감, 전체 최종 risk,
순서별 결과 변형·재무 측정값 차이가 들어간다. advisory 실패와 강제 거절을 분리한다.
기존 risk fold와 advance별 내림 준비금 계산을 그대로 쓰며 sim_day는 고정한다.
정상 거절을 포함한 완료 exit 0, 입력/정책 부족·불완전 리플레이 exit 1, 인수 오류
exit 2다. UNKNOWN은 재전송하지 않고 해당 순열을 중단한다. 과거 UNKNOWN이
영속 증거 없이 발생했는지는 알 수 없다고 명시한다.

숫자는 비교 시점 기존 잠정 입력만 사용한다. 출처는 금융조건
`CAPITAL_FINANCIAL_TERMS.md`, slice 등록부 `CAPITAL_CLAIM_SLICE_REGISTRY.md`와
그 settlement sizing 입력 `CAPITAL_SETTLEMENT_POLICY.md`, recovery
`CAPITAL_DEFAULT_RECOVERY.md`, bounds의 `CAPITAL_OVERLAY_STATE.md`,
`CAPITAL_OVERLAY_DIGEST_EXPORT.md`, `CAPITAL_REPAYMENT_POSTING.md`다.
순서 보존 terms 항목·status/provenance·bounds·slice/recovery·가정을 함께 해시한다.
인증·역사 정책·준비금 재원은 NOT_BOUND. 추천 순서·자동 승인·실행 batch·새 lending
policy·시계 전진·준비금 기장·vendor 변경은 제외한다. participation window 및
event stress와 범위가 다르다. 독립 산술 fixtures는 unittest 안에 두고 새 vectors는
추가하지 않는다. 세부 계약은 [INTEGRATION.md](INTEGRATION.md), 실제 실행 결과는
[VALIDATION.md](VALIDATION.md)를 참조한다.
## workspace-relocation-rehearsal

`scripts/relocation_rehearsal.py` / `tests/test_relocation_rehearsal.py`는 임시 zipapp과
합성 workspace를 만들고 writer 종료 후 감사한 바이트를 별도 보존한다. 실제 디렉터리를
다른 runtime root로 이동하며 이전 경로 부재를 검증한다. 체크아웃과 무관한 cwd에서
`PYTHONPATH` 없이 zipapp을 실행하고 번들 정책 출처를 검증한다. 라이브 workspace
인수는 없으며 rehearsal 쓰기는 모두 자동 삭제되는 임시 디렉터리 안에 한정한다.

상환 원금 1000을 포함한 메모, default anchor/write-off, 별도 claim의 slice 등록/open
이력을 실제 명령으로 만든다. 기존 정책 reader가 정한 자격일·quote·journal index와
합성 승인 label을 사용한다. 이동 전후 F04/overlay digest·journal·최초 receipt·statement
합계·reconciliation·검증된 manifest content_digest를 비교하고 session 변경은 분리한다.
이전 token/instance를 거절하며 동일 operation_id 재제출의 최초 결과 및 경제 효과
중복 부재를 검증한다. 잘린/체크섬 손상/재봉인된 F04 link 손상 사본은 fail-closed다.

기본 명령 `python3 scripts/relocation_rehearsal.py`는 unsigned 및 `--case dev-keyset`
경우를 별도로 실행한다 (`--case unsigned`도 지원). 합성 DEV_ONLY keyset은 로딩 전에
정확히 0600으로 staging하며 보고서·zipapp에 넣지 않는다. mode 0644 거절도 검사한다.
JSON 형식은 `KIX_CAPITAL_RELOCATION_REHEARSAL_V1`, `SIMULATED`,
`LOCAL_FILE_WORKSPACE`, `funds_executed: false`다. 실제 검증 결과는
`docs/VALIDATION.md`를 참조한다. backup service·live snapshot copy·자동 복구·DR 인증·
cross-host fencing은 구현 범위 밖이다. CAP-11/stage5와 stage7/authentication은
계속 `NOT_BOUND`이며 실제 자금·PG·은행·KYC·provider 호출은 없다.

## portfolio-aging-migrations

`capital/portfolio_migrations.py` / `tests/test_portfolio_migrations.py`:
`python3 -m capital.portfolio_migrations --before SNAPSHOT_A --after SNAPSHOT_B`는
기존 `portfolio_compare.compare_workspaces()`를 유일한 호환성 게이트로 한 번
호출한다. 기존 비교 출력은 변경하지 않고 별도 결정적
`KIX_CAPITAL_PORTFOLIO_MIGRATIONS_V1` 보고서를 추가한다. 포트폴리오 및 합성
beneficiary_role별 연체/워치 상태 전이 행렬에 인출 건수, 전후 원금, 양수 원금
건수를 담는다. 행·열·전체 합계는 양 끝점 및 수익자별 합계와 대사한다.

전체 인출을 포함하므로 종결·원금 0도 존재하는 행이다. `ABSENT_BEFORE`와
`ABSENT_AFTER`는 끝점 부재이며 상환을 의미하지 않는다. 시계만 변경한 연체,
부분 원금 감소, default, 종결, 신규 인출을 수기 기대값으로 검증한다.
손상·비호환 입력은 집계하지 않고 `NON_COMPARABLE`, `matrices: null`을 반환한다.
대사 실패도 행렬을 숨긴다. 테스트는 입력 바이트·모드·이름 불변, 쓰기·잠금 없음,
호환성 위임, 결정성, 종료 코드 및 수익자별 합산을 검증한다.

결과는 `SIMULATED` 관측 전이이며 historical_policy_provenance/authentication/
common_ownership/actual_payments는 계속 `NOT_BOUND`다. 전이 확률·신용 점수·인과
추론·이력 DB·예측 변경·portfolio-cashflow-desk·HTTP/UI는 범위 밖이다.
운영 준비도 주장은 변경하지 않는다. 계약은 `docs/INTEGRATION.md`, 실제 실행
결과는 `docs/VALIDATION.md`를 참조한다.

## portfolio-history-comparison

`capital/portfolio_compare.py` / `tests/test_portfolio_compare.py`:
`python3 -m capital.portfolio_compare --before SNAPSHOT_A --after SNAPSHOT_B`는
명시한 두 디렉터리의 `workspace.json`을 각각 한 번 읽고 같은 바이트로 오프라인
감사·메모리 복원을 수행한다. 기존 risk/covenant 계산을 재실행하여 advance별·합성
beneficiary_role별 노출, 만기/연체, 준비금 요구량, watch 상태·사유의 관측 차이를
결정적 `KIX_CAPITAL_PORTFOLIO_COMPARISON_V1` JSON으로 출력한다. 입력 해시와
순서가 고정된 비교 가능성 사유, 합계·증감 대사를 포함하며 입력 트리에 쓰거나
잠금을 잡지 않는다. 결과는 `SIMULATED`다.

필수 정책 6개(`interest_rate`, `term`, `default_loss_treatment`, `reserve`,
`additional_margin`, `underwriting_depth`)가 모두 존재하고 사용 가능한 ADOPTED여야
한다. 빈 장부나 BOUND 표시만으로 완전성을 대신하지 않는다.
실제 임시 결정 노트를 읽는 회귀 테스트도 빈 장부·인출 장부 양쪽에서 필수 항목별
검증 실패를 확인한다. 해시가 같아도 사용 불가 정책은 비교할 수 없다. 적용 대상 tier의
margin cure/rate/payee 입력도 필요하다. fixture/policy 입력 해시 및 fixture
profile/수익자 매핑 일치, sim_day 비감소, F04/overlay journal prefix 호환,
기존 advance 매핑·draw gate 안정성, 기록된 terms binding 호환을 요구한다.
추가 overlay는 이전 F04 journal 끝 이후에만 위치해야 한다. 불일치 시
`NON_COMPARABLE`, `changes: null`(exit 1), 성공 exit 0, 인수 오류 exit 2다.

차이는 after-before이며 준비금은 advance별 기존 정수 내림 계산이다. 실제 지급,
인과관계, 파일의 인증된 공통 소유권은 추론하지 않는다. 비교 시점 로컬 정책을
사용하므로 historical_policy_provenance/authentication/common_ownership/actual_payments는
`NOT_BOUND`다. reserve funding/coverage도 `NOT_BOUND`이며 준비금을 기장하지 않는다.
자동 수집·import·예측·what-if·영속 이력 DB·새 회계정책은 범위 밖이다.
계약은 `docs/INTEGRATION.md`, 실제 실행 증거는 `docs/VALIDATION.md`를 참조한다.

## evidence-crosscut-check

`capital/evidence_crosscut.py` / `tests/test_evidence_crosscut.py`:
`python3 -m capital.evidence_crosscut --workspace FILE --manifest FILE --facts DIR`은
명시한 워크스페이스 파일, export manifest, facts 디렉터리를 각각 한 번 캡처해
기존 오프라인 검증기(`audit_workspace_bytes`, `verify_manifest`, 캡처한 페이지
바이트에 대한 `facts.verify_dir` 재생 코어)로 검증한 뒤 셋이 공유하는 F04 저널
내용, 재생 `state_digest`·`journal_length`, 오버레이 존재·내용·digest, fixture
digest를 비교한다. 서로 다른 컷에서 온 개별적으로 유효한 아티팩트는 각자의 내부
해시가 맞아도 `CROSS_*` 이름의 사유로 실패한다. 빈 오버레이 V2 조합과 비어 있지
않은 V3 조합은 통과하며, 누락·검증 실패 입력은 의존 검사를 `NOT_CHECKED`로 두고
exit 1이다. 서명은 선택적 DEV_ONLY 키/키셋으로 manifest 무결성만 검사한다.
페이지 수집·SQL 투영·새 manifest 형식·서명·출처 인증·완전히 일관된 대체 장부로의
통째 교체 탐지는 범위 밖이고 `wholesale_replacement`는 `NOT_DETECTABLE`이다.
계약은 `docs/INTEGRATION.md`, 실제 실행 증거는 `docs/VALIDATION.md`를 참조한다.

## 권위와 전체 범위

사용자의 2026-10-07 지시는 Capital을 `SUNBURN-Golden/KIX-CAPITAL`에 구현하며 KIX Protocol의 큰 청사진을 따르라는 것이다. 따라서 과거 Finance 후보의 “새 저장소 없음/화면은 Commerce” 토폴로지는 이번 **Capital 로컬 개발 위치**에 적용하지 않는다. 그것이 후보 금융 정책 채택·AIOPS 신규 프로그램 생성·upstream 노드 완료·운영 권한 확대를 뜻하지는 않는다. Protocol·Commerce는 수정하지 않는다.

현행 범위의 정본은 [DEVELOPMENT_PLAN](https://github.com/SUNBURN-Golden/kix-protocol/blob/8ba7f6c36373ac0ec49246f51f7471c164ac3a28/docs/DEVELOPMENT_PLAN.md)과 채택된 결정이다. `BLUEPRINT_20260914` 및 `PROTOCOL_MASTERPLAN_V2/V23/V24`의 폐기 표시는 **현행 작업 승인으로 사용하지 말라는 의미**다. 금융 목표와 과거 안전 요구를 버리라는 의미로 읽지 않는다. `FINANCE_COMPLETION_DESIGN_KO`는 PENDING_NOT_ADOPTED이며 stage5/6 선행을 유지한다.

읽은 계획군과 적용 사항:

- `docs/BLUEPRINT_20260914.md` §§5–7,10–16: 원 요청·관측·금전 의무·실행 분리, 금융 근거의 기준시점/범위, 최초 판매·리셀·환불·미회수금, 통합 수용 및 비공개/독립 복구.
- `docs/PROTOCOL_MASTERPLAN_V2.md` §§3–14: 전체 객체, 복수 결제·부분 성공, 다중 자산, 네 금융 계약군, 관람권 분리, AI 권한, T01→T03→T04→T05→T06 통합 수용.
- `docs/PROTOCOL_MASTERPLAN_V23.md` §§2–8 및 `V24` 전체: Rust-first 운영 경계, u128/asset registry, source-consistent export, UNKNOWN와 자원 격리. 역사적 PostgreSQL-only·자동 R2를 현재 결정으로 채택하지 않음.
- `docs/decisions/AUTHORITY_MODEL_1.md`, `PROGRAM_DECISIONS_20260928.md`, `PROGRAM_ROADMAP_20260930.md` R-1~R-11: 체인 권리/위임 실행, 현재 mock 허용, 정책 심화·stage5/6/7·RS/TL 선행, User-only 결정.
- `docs/decisions/TOKEN_LAYER_AND_RIGHTS_SCALE_SCOPE_20260929.md`: RS와 TL은 별개 선행, 16슬롯 역사 참조를 큰 규모 완료로 읽지 않음, coin/운영 잠금.
- `docs/aiops/FINANCE_COMPLETION_DESIGN_KO.md` §§1–10: 금융 투영·복식 수치·관측·대사·노출·export·조회 8개 후보를 삭제하지 않음. 회계·정산 정책과 실제 producer 선행 유지.
- `docs/aiops/CONTRACT_RELEASE_AND_COMPLETION_DESIGN_KO.md`: exact producer/SDK/manifest/profile/vector 계약, pending 소비·분모·실제 서비스 qualification 구분.
- `docs/contracts/CREDIT_ADVANCE_F04.md`, `SETTLEMENT_DISTRIBUTION_F01_F03.md`: 이미 구현된 참조 의미와 미정 금융 정책 구별.
- Commerce `docs/credit-depth-apps-bind.md`, `settlement-depth-apps-bind.md`, `docs/aiops/COMMERCE_PRODUCT_EVOLUTION_KO.md`: 클라이언트 산술 금지, UNKNOWN 재전송 차단, read cut/모드/사용자 수용 분리. 실제 확대 catalogue와 live mode는 NOT_BOUND.

## 요구사항 매트릭스

`SIMULATED`는 현재 main 구현의 로컬 합성 범위만, `READ_ONLY_FIXTURE`는 불변 참조 데이터 조회만, `NOT_BOUND`는 실제 producer 계약 미연결, `DECISION_REQUIRED`는 정책 미정이다. 행을 완료 분모에서 제거하지 않는다.

| ID | 청사진 요구 | 현재 제품·검증 | 상태 / 다음 선행 |
|---|---|---|---|
| CAP-01 | 대여·선지급 전 기간 | F04 offer/approve/reject/cancel/bind/draw/repay/close/default/reconcile API·화면, 조건 오버레이(조회 `GET /api/overlay`; sim_day 시계의 유일한 작성자 `POST /api/overlay/commands` — organizer 전용 advance_day from→to CAS가 sim_day를 전진시키고 ACT/365 단리 이자 메모를 계상, F04 저널·state_digest 불변), 읽기 전용 상환 배분 견적(`GET /api/terms/{id}/allocation`), 읽기 전용 포트폴리오 조건 롤업(`GET /api/terms/portfolio`), 읽기 전용 현금 사다리 예측(`GET /api/terms/portfolio/forecast`, `SIMULATED_CASH_FORECAST`)과 U1–U6 인수 기록(`GET /api/underwrite/{id}`, `SIMULATED_UNDERWRITING_RECORD`), 운영 데스크(`#desk`, 한 `GET /api/portfolio/snapshot`에서 현금 사다리·미정 일정·코버넌트 사유·연결 사례를 표시하는 브라우저 전용 화면: `POST /api/overlay/commands`의 advance_day로 sim_day를 전진시키는 제어, F04 저널과 오버레이 기록을 합친 사례 타임라인, 서버가 사유를 붙인 다음 작업; 새 서버 경로·권한 없음). `tests/read_model_claims.json`과 `scripts/read_model_claims_check.py`는 `docs/contracts/READ_MODEL_QUERIES.md`(`244595d`)의 §2.11–2.13·§3·§8을 기준으로 기존 읽기 표면(`GET /api/state`, `CreditMachine.view`, `CreditMachine.view_claim`)과 로컬 단건 조회 리허설(`GET /api/read/credit_advance/{id}`, `GET /api/read/credit_claim/{id}`, `GET /api/read/settlement/{id}`)을 검사한다(§8 비변경 가드, `CLAIM_CONFORMANCE`, 카탈로그 승격 아님). N3-sim 이자 전용·최종 원금 배분·CLEAR 후 명시 종결, N4-sim 부도·회수·상각·늦은 회수 (`tests/test_sim_journeys.py`, `tests/golden/journey_n3_sim.json`, `tests/golden/journey_n4_sim.json`) | SIMULATED; 이자·기간·손실은 [docs/decisions/CAPITAL_FINANCIAL_TERMS.md](decisions/CAPITAL_FINANCIAL_TERMS.md)의 **PROVISIONAL (CAPITAL-TERMS-V1)** 를 오버레이가 표시한다. 청약·실자금·upstream 채택 아님. 로컬 합성만: 시계·상환·회수·상각 메모, 실자금 이동 없음 |
| CAP-02 | 수익참여·배분 | 제품 연동 준비 카드와 일회용 장부의 잠정 배정 순서 비교 | DECISION_REQUIRED: 수익/원가·회수 순서·비율/상한·조정은 PROVISIONAL per docs/decisions/CAPITAL_SETTLEMENT_POLICY.md 이고 고정 FSM이 표현하지 못해 FSM 경로는 계산하지 않음; 단일 청구 게시만 `GET /api/policy/shadow`가 SHADOW_NOT_APPLIED 그림자로 계산(CAPITAL_SHADOW_POLICY §3.7); 다중 청구·90일 창 재생은 `capital/participation.py`가 `ShadowPolicyPort.participation_replay`와 `python3 -m capital.participation` CLI로 SHADOW_NOT_APPLIED 그림자로만 계산(HTTP 라우트 없음, CAPITAL_PARTICIPATION_WINDOW.md); V2 §7 |
| CAP-03 | 정산채권 양도·매입 | 금융권리/관람권 분리 표시, 원 claim 조회 | DECISION_REQUIRED: 원 채권·배정량·보유자·대가·우선순위·회수는 PROVISIONAL per docs/decisions/CAPITAL_SETTLEMENT_POLICY.md 이고 UNSUPPORTED_BY_PINNED_FSM; 슬라이스 크기·가격과 로컬 provisional 등록부는 SHADOW_NOT_APPLIED / SIMULATION_ONLY_NOT_OFFERED_V1이며 CAPITAL_CLAIM_SLICE_REGISTRY 결정 노트를 따른다. /#desk는 organizer·auditor의 읽기 전용 상태·담보 예약·holder service·recourse·견적 검사만 제공하고 실제 양도·인증·집행·운영 채택은 NOT_BOUND다 (기존 parked shadow-policy workbench는 변경 없음) |
| CAP-04 | 담보·준비금 | 공유 액면 예약·해제·미이행 유지 검사, 읽기 전용 완전성·차입기초·준비금 표시, 읽기 전용 상계·회수 제안 견적(`GET /api/terms/{advance_id}/setoff` — CAPITAL-TERMS-V1의 ADOPTED `collateral_execution` 1차 단계 `SETOFF_AGAINST_BENEFICIARY_SETTLEMENT_DISTRIBUTION`만 적용, `proposal_only` true·`applied` false), 마진콜·치유기간(cure window)·가속·DEFAULT_ELIGIBLE 제안(사람 운영자용 제안뿐, F04 default 미호출·F04 저널 불변)을 `POST /api/overlay/commands`의 advance_day 틱이 오버레이에 기록하고 `GET /api/overlay`의 margin 블록이 조회한다. 일회용 장부(SIMULATED_DISPOSABLE_BOOK, ScenarioReplaySource)에서만 발동하고 워크스페이스 fixture는 FIXTURE_VIEWS_IMMUTABLE로 triggered false, 읽기 전용 포트폴리오 위험 분석 `GET /api/risk`(라벨 SIMULATED, `projection:read`): 손실 준비금 요구액은 CAPITAL-TERMS-V1 표(150/500/2500/10000 bps)의 건별 내림 합이며 회계 정책이 아니고 기장하지 않음(applied false), 고정 환불 충격 `[500, 1000, 2500, 5000]` bps 스트레스는 SIMULATED 가정이며 마진콜을 기록하지 않음(applied false); UC3 일회용 합성 replay는 각 도착별 보류·경계일 적격성·운영자 검토 제안을 산출한다(`capital/uc3_replay.py`, SHADOW_NOT_APPLIED·funds_executed false). 제안 후에도 현금은 보류되며 실제 집행 없음. N4-sim 적격일 상각·늦은 회수·준비금 흡수 0/NOT_BOUND (`tests/test_sim_journeys.py`, `tests/golden/journey_n3_sim.json`, `tests/golden/journey_n4_sim.json`) | SIMULATED; [docs/decisions/CAPITAL_FINANCIAL_TERMS.md](decisions/CAPITAL_FINANCIAL_TERMS.md) **PROVISIONAL (CAPITAL-TERMS-V1)**. 집행·심사 규칙은 applied false. 청약·upstream 채택 아님. 로컬 합성만; 마진 규칙은 SIMULATED 메모이며 담보 집행·법적 채무불이행 아님; 가속 후 이자 재기준과 부도 명령일 기준 상각 적격일, 부도 후 회수·상각 메모는 PROVISIONAL per docs/decisions/CAPITAL_DEFAULT_RECOVERY.md 를 적용한 overlay-recovery-writeoff로 구현됨(가속 건 interest_rebased true, recovery 블록 SIMULATED·proposal_only true·f04_default_called false); 준비금 원장은 NOT_BOUND |
| CAP-05 | 청구·수취인·분할 정산 | F01–F03 고정 시나리오에서 두 배정 순서·부분 명세서·중복/상충·늦은 현금의 단계별 의무 비교. 잠정 순서는 일회용 장부에서만 비교 | READ_ONLY_FIXTURE; 운영 배분 순서는 미채택. 잠정 순서는 PROVISIONAL per docs/decisions/CAPITAL_SETTLEMENT_POLICY.md |
| CAP-06 | 환불·공연취소·회수 | 배정 전/후 부분 환불, 단일 전액 vs 분할 환불, 취소 수락·회수·은행 미종결 비교; 환불 부담 RC1–RC4(RC5는 리셀로 라우팅)·리셀 해제 RU1–RU3의 읽기 전용 그림자 산술 `GET /api/policy/shadow`(SHADOW_NOT_APPLIED, 적용·자금 집행 아님) | 일부 SIMULATED; 부분 환불·리셀 과거계약 취소 부담은 PROVISIONAL per docs/decisions/CAPITAL_SETTLEMENT_POLICY.md 이고 requires upstream FSM change; 그림자 결과는 FSM에 적용하지 않음(applied_to_fsm false), 단일 청구 수익 참여 게시·슬라이스 크기/가격·UC1–UC4 분할은 SHADOW_NOT_APPLIED 그림자로만 계산하고, 다중 청구·창은 일회성 `capital/participation.py` 재생이 SHADOW_NOT_APPLIED 그림자로만 계산(라우트·저장 없음)하며 타이머·배치는 SHADOW_DEFERRED |
| CAP-07 | 최초 판매·반복 리셀·입장 연계 | trade/claim identity 조회, 권리/금융 분리 | NOT_BOUND: Commerce 실여정·Protocol producer tuple; 이 PR은 티켓 생성/이전 없음 |
| CAP-08 | 초과 배정·현금/한도 구별 | 동일 claim 두 draw 경합, 부분 repay 후 예약 유지, close만 해제; 활성 상태를 바꾸지 않는 인출 사전점검 | SIMULATED; 외부 담보/분산 자원 한도 아님 |
| CAP-09 | 승인액/매출/권리확정/지급/환불 보고 | 로컬 다섯 구분 명세서: 승인·노출/상환/잔액·예약은 FSM 조회(SIMULATED), 정산 확인/배정·환불은 고정 fixture. `primary_sales`·`resale_sales`·`actual_paid`는 NOT_BOUND이고 최초판매와 리셀은 합산하지 않음. cut·fixtures digest·capacity bound 표기. `scripts/statement_trace.py --workspace DIR`는 한 번 캡처·감사한 바이트에서 별도 기여 맵(원본 case/claim/저널/receipt 포인터·가산 증거)을 생성하고 공유 claim 예약·fixture 현금을 한 번만 계산함. receipt는 당시 저널 prefix와 검증하며 demo는 SYNTHETIC_FIXTURE_PROFILE, 외부 증거는 NOT_BOUND | SIMULATED(로컬 후보); 로컬 진단만; 실지급·세무 보고·은행 대사 아님 |
| CAP-10 | 원 operation/최초 결과/UNKNOWN | 단일 POST, 원 receipt 조회, absent→UNKNOWN, reload·old-instance fence, 옵트인 로컬 파일 재시작 복원. `tests/lifecycle_claims.json`·`scripts/lifecycle_claims_check.py --execute`의 12개 loopback HTTP 대응 검사(CLAIM_CONFORMANCE / SIMULATED / funds_executed false); 체크아웃 없으면 인용 SKIPPED. 후기 현금은 READ_ONLY_FIXTURE이며 운영 종결·provider custody·분산 lease fencing 구현은 아님 ; N3/N4-sim 재시작 원 receipt·양 digest 보존, 동일/상충 ID의 추가 경제효과 없음 (`tests/test_sim_journeys.py`, `tests/golden/journey_n3_sim.json`, `tests/golden/journey_n4_sim.json`) | SIMULATED(로컬 후보); 개발용 LOCAL_FILE_WORKSPACE. stage5 내구 거래·inbox/outbox·호스트 간 fencing은 CAP-11 |
| CAP-11 | 내구 거래·inbox/outbox·장애복구 | 연동 계약과 미지원 상태; UC3 replay의 수량·논리일 검증은 일회용 메모리 검사만 제공하며 내구성·저장·inbox/outbox 연동을 구현하지 않음 | NOT_BOUND: `k-stage5-durable-tx`·backend 채택·v5, 자체 저장엔진 만들지 않음 |
| CAP-12 | 자산별 정확한 금액·FX | KRW 고정 프로파일, int 검증, 포트폴리오 BigInt 표시. KRW를 코드에 한 번 선언한 AssetSpec(`{namespace: fiat, reference: KRW, decimals: 0, max_atoms: 10^12}`)을 `GET /api/state`와 export manifest `source_pin`의 `assets`로 노출하고, 명령 본문의 선택 `asset`이 그 선언과 다르면 `ASSET_MISMATCH`로 적용 전에 거절한다(저널·receipt 없음). `docs/decisions/CAPITAL_UPSTREAM_BINDING.md` §3.6의 PROVISIONAL 결정 | 일부 SIMULATED; u128·registry/정밀도·FX quote/execution은 별도 계약. registry DEFERRED, FX NOT_ADOPTED, 다중 자산 원장·교차 자산 합산 없음 |
| CAP-13 | 복식 금융 투영 | 로컬 후보 복식 투영 · `SYNTHETIC_UNADOPTED` 표기 · 운영 원장 `NOT_BOUND` | SIMULATED(로컬 후보); fin-ledger-contract·stage5/6 선행 유지, 계정/수익인식/세무 미정; 추가형 `CAPITAL-COA-V1` 후보(`mode=coa-candidate`, `SIMULATION_FIXED_V2`)도 `SYNTHETIC_UNADOPTED`  별도 ALLOWANCE_CANDIDATE_V2: TERMS 건별 차액 1190/5100·단일 상각 환입·reserve_pool 무분개 메모, 전체 KRW cut 증거. SIMULATED / policy_adopted=false / NOT_IN_EXPORT_V1. |
| CAP-14 | 원관측·대사 예외 | 로컬 대사 예외: receipt↔저널 키, 거절 receipt의 저널 부재, 재생 digest, 제안↔fixture, 투영↔조회, fixtures digest. 오버레이가 비어 있지 않을 때만 조건부 검사 `overlay_fold_digest_equals_persisted`(오버레이 fold digest가 저장된 digest와 같은지)가 붙는다. `GET /api/reconciliation?mode=coa-candidate`에서만 `coa_candidate_totals_vs_v1`(후보 투영 합계가 V1과 같은지)과 `interest_ledger_vs_projection`(후보 이자 기장이 오버레이 fold와 같은지) 검사를 포함한 다섯 COA 검사와 allowance 검사가 더 붙고, 기본 검사 여섯 개(`CHECK_IDS`)는 그대로다. 없는 receipt는 UNKNOWN_UNRESOLVED이며 재시도·해소하지 않음; 기본 CHECK_IDS 여섯 검사와 조건부 overlay 검사 유지. 후보 모드만 기존 다섯 COA 검사 및 allowance_vs_risk_reserve 추가: 같은 cut·모집단·정책의 max(충당금, TERMS 바닥)와 risk 필요액을 오차 0으로 대사. MATCH만 통과, MISMATCH/CUT_MISMATCH/NOT_BOUND는 실패. offline verify --workspace DIR --mode coa-candidate 동일 재계산. | SIMULATED(로컬 후보); 로컬 진단만; 은행·PG·제공자 관측, source cut, 제공자 인증 완전성은 NOT_BOUND; SIMULATED 로컬 진단; 은행·PG·제공자 관측·인증 완전성 NOT_BOUND; policy_adopted=false / NOT_IN_EXPORT_V1 |
| CAP-15 | 인증 export·일관 source cut | v1 journal JSON은 그대로 두고, 오버레이가 비어 있으면 `KIX_CAPITAL_EXPORT_MANIFEST_V2`(`tests/golden/demo.json`과 바이트 동일)가 journal·receipts·projection·reconciliation·statement·fixtures·source pin 일곱 섹션을 각각 canonical JSON sha256으로 묶고, 오버레이가 비어 있지 않으면 `KIX_CAPITAL_EXPORT_MANIFEST_V3`가 그 일곱 섹션에 `overlay` 섹션을 더한다. 오프라인 verifier는 V2와 V3를 모두 받고, 포맷과 섹션 집합이 어긋나면(`overlay` 없는 V3, `overlay` 있는 V2) `SECTION_SET`으로 거절한다. content_digest는 instance_id와 시각을 제외한다. cursor·watermark·source_cut은 null이며 NOT_BOUND. SignaturePort의 기본 서명은 NOT_BOUND이고, 옵트인 Dev HMAC은 DEV_ONLY·무결성만이다. 오프라인 verifier가 섹션 해시·digest·서명을 다시 계산한다 ; N3/N4-sim V3 manifest·workspace audit·전체 facts 페이지 사슬 및 변조/절단 거절 (`tests/test_sim_journeys.py`, `tests/golden/journey_n3_sim.json`, `tests/golden/journey_n4_sim.json`) | SIMULATED(로컬 후보); 로컬 진단만. stage7 인증 export가 아니다. 외부 키·교차 서비스 cursor·watermark·보존 기간 값은 없다. retention_policy는 다섯 이름 있는 빈 칸(칸마다 owner·status)이다. SignaturePort가 이후 인증을 붙이는 채택 경계다 |
| CAP-16 | SDK·API 적합성 | 로컬 계약 `capital-local-facade/1` (`capital/contract/facade-v1.json`)와 ProducerPort 양성·음성 vectors. strict 로컬 envelope와 vendor byte hash. 이 vectors는 SEMANTIC_CONFORMANCE가 아니다. 합성 `kix-compat-manifest/1` 번들 사전점검 리허설(`capital/compat_preflight.py`, `tests/vectors/compat/` READ_ONLY_FIXTURE)은 expected tuple과의 바이트 일치만 검사하고 `semantic_consumption` `HOLD`·`adoption` `NOT_BOUND`를 유지한다 | NOT_BOUND(로컬 후보); 확대 OpenAPI/SDK/SEMANTIC_CONFORMANCE exact tuple. 로컬 facade 계약이 그 tuple을 대체하지 않는다 |
| CAP-17 | 공개/비공개·권리 규모 | 외부 의존성과 관람권 비권위 표시 | NOT_BOUND: RS-0~5, privacy/currentness, 1024/16384/65536 규모 검증 없음 |
| CAP-18 | 선택적 토큰 담보·보상 | 향후 연동 설명, 외부 호출·발행 코드 없음 | NOT_AUTHORIZED: TL 계약·coin lock/user 결정; KRW 목을 토큰 한도로 확장 안 함 |
| CAP-19 | AI 운영·권한·최소공개 | 로컬 합성 역할(organizer/auditor/observer/agent)을 서버가 강제하고 receipt에 표시. agent는 SIMULATED QUERY/PROPOSE 픽스처만 호출하고 제안은 HUMAN_PENDING이며 effects_executed는 false. 계정·비밀번호·개인정보 없음. `tests/agent_claims.json`과 `scripts/agent_claims_check.py`가 초안 `e2a029d`의 클레임을 이 SIMULATED agent lane에 대조한다(`CLAIM_CONFORMANCE`; 결과는 SIMULATED이고, upstream 인용 드리프트 검사는 프로토콜 체크아웃 없이는 `SKIPPED`이며 통과가 아니다) | NOT_BOUND: AgentGrant/ActionPermit, 실제 IdP·KYC·자격증명, 현재 근거·권한·비밀 분리. SIMULATED 레인은 실권한 아님 |
| CAP-20 | 접근성·통합 수용 | 실제 browser 정상/거절/UNKNOWN/reload, mobile, keyboard, screenshot, 운영 데스크 `#desk`(sim_day 제어·사례 타임라인·서버 사유 다음 작업)의 organizer/auditor/observer 데스크톱·375px 검증(`tests/browser/operator-desk.spec.cjs`); 현금 사다리의 snapshot 일관성·지연 응답·별도 현금 흐름·상환 없는 만기 통과 검증(`tests/browser/portfolio-cashflow-desk.spec.cjs`, `tests/test_portfolio_cashflow_desk.py`); `tests/vectors/uc3_replay.json` 및 `scripts/uc3_replay.py --check`는 UC3 경계일·중복·충돌·역행·용량 거절과 제안/보류 보존의 결정적 SIMULATED CLI 증거를 제공. integrated-journeys의 아홉 SIMULATED 여정(N3-sim/N4-sim/N5-sim 포함); 사람 수용·upstream 자격 아님 (`tests/test_sim_journeys.py`, `tests/golden/journey_n3_sim.json`, `tests/golden/journey_n4_sim.json`) | SIMULATED(자동검증만); 사용자 수용 PENDING, full T01→T06/서비스 qualification 미실행 |

`recovery-posting-desk`는 CAP-04/10의 기존 `recovery` 읽기 모델과 `post_recovery`/`post_writeoff`를 `#desk`에 연결합니다. 서버의 source/quote·가용 금액·waterfall·상각 적격일·잔여 청구액을 그대로 표시하고 브라우저에서 금융 산술을 하지 않습니다. CAP-19: organizer만 기록하며 직접 선택한 합성 승인 라벨은 SIMULATED controls / identity·authentication NOT_BOUND로서 인증된 2인 승인이 아닙니다. auditor는 읽기 전용이고 observer는 receipt 조회도 금지합니다. CAP-20: `tests/browser/recovery-posting-desk.spec.cjs`가 상각 전 회수·명시적 상각·상각 후 회수, 서버 거절, UNKNOWN/reload/원 receipt 조회, 역할, 키보드, 375px·데스크톱을 검증합니다. 준비금 기장은 NOT_BOUND / UNBUILT_V1이며 상환·가속 UI, 새 경로·금융조건·정책·실제 추심은 추가하지 않습니다.

## 다중 수취인 동결 스냅샷 배정

`multipayee-shadow-allocation`은 [잠정 입력 결정](decisions/CAPITAL_MULTIPAYEE_SHADOW.md)에 따라
`GET /api/policy/shadow`에 고정 사례 세 개를 제공한다. CAP-02·CAP-05는 클래스 우선순위,
잔여 의무 상한과 동률 처리를 검증한다. CAP-08·CAP-20은 바이트·행·금액 한도 초과 시
전체 입력을 거부한다. CAP-09·CAP-20은 동결 입력이 같은 두 계산의 정책 출처와
후보에서 기준선을 뺀 차이를 확인한다. `SIMULATED` / `SHADOW_NOT_APPLIED` 범위이며
고정 FSM, 수익참여, 슬라이스, 누적 지연 입금에는 반영하지 않는다.
법무·세무 가정은 전문가 검토 전 잠정값이고 production은 `NOT_AUTHORIZED`다.

## Finance 후보 8개를 유지하는 후속 위치

`fin-ledger-contract`(계약), `fin-double-entry-projection`, `fin-multi-payee-refund-proof`, `fin-observation-reconciliation`, `fin-credit-exposure-reconciliation`, `fin-consistent-accounting-export`, `fin-catalogue-read-model`, `fin-finance-closeout`의 정확한 이름/선행은 upstream `FINANCE_PENDING_NODES.json`이 정본이다. 이 PR에서 노드를 adopt/DONE으로 바꾸거나 분모를 줄이지 않는다. Capital 시뮬레이션·참조 pin·문서 매핑은 그 실행 영수증을 대신하지 않는다. 후보 node ID가 개정되면 원 정의와 digest를 함께 대조한다.

## 현재 필요한 결정과 진행 가능한 부분

현재 로컬 시뮬레이션은 정책 결정 없이 검증 가능하다. 따라서 단계마다 승인을 요구하지 않고 구현·검증·Draft PR을 진행한다. 향후 금융계약 실행을 열 때만 정확한 미정 항목(수익/우선순위·이자/수수료/기간·환불 부담·계정/법무/면허·source backend 채택)을 사용자/지정 담당자에게 결정 요청한다. 소스 리뷰/CI 통과는 해당 결정을 대신하지 않는다.

## 추가 제품화와 실제 차단점

같은 PR에서 DB 없이 가능한 CAP-05/06의 참조 시나리오를 9개·35단계로 구현했다. 모든 배정·환불 수치는 고정한 upstream 목에서 계산한다. 클라이언트는 수치를 재계산하지 않는다. 다섯 읽기 전용 보존식·예상 거절·거절 시 상태 보존은 별도로 검사한다. CAP-08의 인출 사전점검은 현재 저널의 별도 복제본만 변경하므로 활성 제안·예약·receipt에 효과가 없다. CAP-16의 파일 무결성 표시는 source byte 일치에만 한정된다. 로컬 부분은 `capital-local-facade/1` 계약과 ProducerPort vectors이며, SEMANTIC_CONFORMANCE exact tuple은 NOT_BOUND다.

나머지는 화면에서 제품 행동별로 구분한다. CAP-13의 로컬 후보는 `SYNTHETIC_UNADOPTED` 표식의 읽기 전용 투영이며 계정·수익인식·세무를 정하지 않고 `fin-ledger-contract`를 채택하지 않는다. CAP-09의 다섯 구분 명세서와 CAP-14의 대사 예외는 로컬 진단이다. 은행 대사·제공자 인증 완전성·실지급을 주장하지 않고, 최초 판매와 리셀 매출을 합산하지 않는다. 수익참여·채권매입·외부담보 실행은 금융 조건 결정이 필요하다. 실제 주문/리셀/권리 연결은 exact producer/SDK/profile이, 내구 원장·채택 복식·인증 export는 stage5/6/7과 Finance 후보 채택이 필요하다. 로컬 manifest와 SignaturePort는 그 채택을 대체하지 않는다. 공유 HMAC 키는 무결성일 뿐 인증이 아니다. 다중 자산·권리 규모·비공개·AI 권한은 해당 upstream 계약이 필요하다. 실서비스 실행은 현재 승인되지 않았다. 이 차단점을 가상 계산이나 자체 backend로 대체하지 않는다. 각 행은 계속 전체 Capital 범위에 남는다.

- portfolio-consistent-read: `GET /api/portfolio/snapshot` / `capital/portfolio_snapshot.py` / `tests/test_portfolio_snapshot.py`: one lock-held SIMULATED local diagnostic cut of terms, risk, covenants and forecast; explicit completeness, current instance and projection:read. Authenticated/cross-process cuts and historical storage remain NOT_BOUND/out of scope.

어댑터 정체성의 로컬 CLAIM_CONFORMANCE: `tests/adapter_identity_claims.json`과 `python3 scripts/adapter_identity_claims_check.py --execute` (SIMULATED, facade analogue, method divergence 명시). 운영 절차는 [adapter-identity-claims](OPERATOR_HANDBOOK_KO.md#adapter-identity-claims)를 참조한다. 체크아웃 없는 drift는 SKIPPED다.

### Interest accrual trace — CAP-01 / CAP-04

`GET /api/cases/{advance_id}/interest-trace?instance_id=`는 dossier와 같은
`projection:read` 권한으로 기록된 이자 구간과 상환·회수 증거를 설명한다.
CAP-01: 원금·금리·기간·정확한 분수·누적 내림·잔여 이월 및 저장된 상환 배분을
F04/overlay digest에 연결한다. CAP-04: 가속·부도 anchor·상각 적격일의 이자 중지와
상각 전 이자 회수, 상각 후 residual claim 회수를 구분한다. 모두 `SIMULATED`,
지급 증거는 `UNVERIFIED_ASSERTED`이며 실자금·실제 회수·새 금융 조건이 아니다.
결합 누락은 숫자 없는 `NOT_BOUND`, 미인출은 `NOT_APPLICABLE / NOT_DRAWN`이다.
기존 fold만 사용하고 dossier/export/명령/COA/Protocol/Commerce는 변경하지 않는다.
`sql-projection-crosscheck`의 추가 로컬 증적: `python3 -m capital.sql_audit FILE`은 먼저 evidence pack 해시를 검증한 다음 stdlib SQLite `:memory:`에서 별도로 표현한 SQL로 원금·청구 액면·수취인 액면·환불 보존과 V1 차변/대변을 비교한다. CAP-12는 KRW의 정확한 정수·10^12 개별 금액 한도와 signed-int64 사전 예산 검증, CAP-13은 `SIMULATION_FIXED_V1`의 거래 헤더(빈 거래 포함)·기장·계정 합계 비교, CAP-14는 해시를 다시 맞춘 산술 오류·중복 source event를 구분하는 테스트, CAP-15는 입력/pack/manifest/section digest와 검사별 결과를 추가한다. V2/V3를 지원하되 V3 오버레이는 해시만 확인하고 회계 검사는 `NOT_CHECKED`다. 결과는 `SIMULATED / LOCAL_ONLY / SYNTHETIC_UNADOPTED`, `funds_executed:false`이며 기존 upstream·stage5/6/7 차단점은 그대로다. 원관측 인증·독립 외부 보증·제공자 인증 완전성·운영 회계 채택을 주장하지 않는다. 영속 DB·COA 지급/상각·세무 처리·실제 자금 실행은 범위 밖이다.
- portfolio-cashflow-desk (CAP-01/CAP-20): snapshot-backed `#desk` cash ladder, unscheduled legs, server-owned covenant reasons and linked advance details. Settlement cash, principal and contract interest remain separate; no spendable balance, new financial terms, repayment posting or provider integration. Existing clock/refresh/role/CSP boundaries apply.


## N5-sim shared-source 로컬 증거

`scripts/sim_journeys.py::run_n5`, `tests/test_sim_journeys.py::SharedSourceJourneyTests`,
`tests/golden/journey_n5_sim.json`은 다음 행의 좁은 합성 증거를 추가한다.

전체 행 완료·준비도 승격 없이 다음 증거만 추가된다.

- `CAP-03`: 기존 HTTP offer/approve/bind/draw/default와 overlay 원 receipt 연결.
- `CAP-04`: 환불 impairment, holder 우선 서비스·해소 후 공제 유지, recourse/recovery 양 순서 공유 source 보존.
- `CAP-08`: 활성 slice 이중 등록과 두 lane source 초과 거절; 독립 관측 산술로 현금 초과 사용 없음.
- `CAP-10`: GET 원 receipt와 entry 대조; 거절 ID는 UNKNOWN, 재게시 없음; 저널·receipt·예약·digest 불변.
- `CAP-19`: agent의 여섯 slice 명령 및 post_recovery는 403, 상태 변화 없음.
- `CAP-20`: 기존 `integrated-journeys` 단계에 결정론적 N5 pin 추가. 현재 C1-sim을 포함해 Capital-local 열 여정을 검사한다.

변경 가능한 ScenarioReplaySource는 disposable 장부 전용이며 워크스페이스
READ_ONLY_FIXTURE는 불변이다. SIMULATED / SHADOW_NOT_APPLIED,
funds_executed false, integrated false, qualification_claimed false를 유지한다.
준비금 NOT_BOUND, 변경 소스 영속성·인증된 두 번째 승인·다중 수취인·실제 실행·upstream
적합성·사람 수용은 주장하지 않는다.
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
## 합성 관측 조사 CLI 확장

`python3 scripts/observation_triage.py --input tests/vectors/observation_triage/input.json`은
명시한 로컬 합성 파일과 바인딩만 읽고 기존 ObservationPort fold를 한 번 호출한다.
전달 순서와 모든 내용 변형을 보존하며 동일 재전달, 전송 메타데이터 변경,
내용 충돌, 바인딩 불일치, 미매칭을 설명한다. 첫 내용은 비교 기준일 뿐 권위 있는
승자가 아니며 충돌을 해결하거나 금융 사실로 기록하지 않는다. 각 변형의 scoped
operation 조회와 payment/order 차이를 별도로 제시한다. 입력 크기·개수·문자열·깊이
제한과 엄격 JSON 파싱을 적용하며 오류 종료 코드는 INTEGRATION 문서에 고정한다.
결과는 항상 SIMULATED / applied=false / funds_executed=false 이며 CAP-14와 CAP-16은
NOT_BOUND다. HTTP 전송, 실 제공자 payload, 인증, 영속 상태, 워크스페이스 변경은
범위 밖이다. `python3 scripts/observation_triage_vectors.py --check`는 합성 벡터를
읽기 전용으로 검증하며 upstream semantic conformance를 주장하지 않는다.

### event-stress-report (CAP-04, CAP-08, CAP-20)

`capital/event_stress.py`와 `scripts/event_stress.py`는 감사된 단일 워크스페이스의
분리 입력에서 명시적 합성 이벤트별 절대 미결 환불 증가를 평가한다. 공유 채권 충격은
한 번이며 적격 액면은 채권별, 노출은 인출별로 한 번 계산한다. 기준 약정은 고정하고
미지원 배분/환불/보유자/슬라이스 의미의 종속 값과 합계는 null로 보고한다. 외부 구성
채권도 범위에 남으며 부분 결과는 전체 안전 판단이 아니다. 누락 정책은 UNAVAILABLE,
잘못된 구성원·상한 초과는 원자적 REJECTED다. 입력/정책 해시 및 계산 증거를 제공하며
SIMULATED, funds_executed=false, 원본 불변을 유지한다. 온라인 경로·최적화·금융
전표는 추가하지 않는다. 검증: `tests/test_event_stress.py`, `tests/vectors/event_stress.json`.

## residual-obligations-report — 로컬 기록 잔존 의무 조회

`capital/residuals.py`의 오프라인 stdlib CLI는 감사된 workspace의 기존 상환·회수·
슬라이스 fold를 메모리에서 읽어 종결 후 미지급 이자, 미배정 현금, 상각 전 부도
청구권, 상각 후 잔존 청구권, IMPAIRED 슬라이스 잔액을 각각 표시한다. FSM의
CLOSED/DEFAULTED는 모든 의무 소멸의 근거가 아니다. 각 금액은 독립 대사하고
F04 노출 중복 합산·케이스 간 현금 상계·shortfall 중복 합산을 하지 않는다.
금액 증거 누락은 `NOT_BOUND`/null이며 COMPLETE는 선언된 기록 모집단의 감사·대사
완료만 뜻한다. 최신 기록 slice witness 이후의 정산 이력은 보장하지 않는다.

이 기능은 `SIMULATED` / `READ_ONLY_RESIDUAL_REGISTER` 로컬 보고 확장이다. 면제,
환불/현금 해제, 추심, 슬라이스 상각, 법적 회수 가능성, 회계 인식 또는 실제 지급을
결정하지 않는다. 새 저장 형식·workspace 변경·명세서 재분류는 없다.
HTTP route, application navigation, desk, served-UI 변경은 없으며 별도 read-only
offline HTML renderer가 기존 보고서를 소비한다.
Protocol/Commerce 및 CAP-11/CAP-16 등 upstream readiness와 NOT_BOUND 경계는 그대로다.
검증 계약과 종료 코드는 [INTEGRATION.md](INTEGRATION.md#residual-obligations-report)에 있다.

## agent-case-brief — 시뮬레이션 사례 요약

`agent-case-brief` implements the adopted provisional disclosure policy in
`CAPITAL_AGENT_CASE_DISCLOSURE.md`: one explicitly granted synthetic case and
beneficiary, pinned claim/advance, three attributable facts, uniform unavailable
result and case-scoped digest. `POST /api/agent/query_case` is a
`CAPITAL_LOCAL_EXTENSION`, not a sixth covered upstream tool. No command
permission, model integration or real authentication is created. Authentication
and execution authority stay `NOT_BOUND`; production is `NOT_AUTHORIZED`.

## 회수 순서 리허설 (SIMULATED)

- **CAP-04**. 호출자가 지정한 순서마다 현재 견적과 기존 회수 명령을 적용한다. 미지정 1차 재원, 타 수익자 거절, 홀더 보호, 과거 소비, 상각 후 잔여 청구를 검증한다.
- **CAP-11**. 한 번 읽고 오프라인 감사를 통과한 스냅샷을 시나리오별 독립 메모리에서 재생한다. 원본 receipt와 저널, 잠금 파일을 보존하고 재원별 보존식을 검증한다. 내구 거래는 `NOT_BOUND` 상태다.
- **CAP-19**. 명령일과 선지급별 합산 승인 버킷, 합성 라벨, 정확한 재원과 후보액 바인딩을 검증한다. 이력이 불완전하면 `UNSUPPORTED`다. `executionAuthorized`는 `false`다.
- **CAP-20**. CLI는 결정적 JSON으로 요청 순서별 회수·잔여액과 앞 순서에서 뒤 순서를 뺀 차이를 제시한다. `tests/test_recovery_compare.py`가 독립 계산 fixture 두 건을 대조한다.
### CAP-01 / CAP-08 한정 확장: 오프라인 인출 전 검토 목록

`python3 -m capital.origination --workspace DIR`은 캡처한 로컬 작업공간을
먼저 감사한 뒤, 아직 인출하지 않았고 종료되지 않은 F04 건을 ID 순서로
나열합니다. 기존 제안 단계는 `OFFERED`이며 각 행은 기존 F04 인출 미리보기와
U1–U6 자문 심사 기록을 분리해서 보존합니다. 슬라이스의 차입기준액 차감과
집중도 노출도 기존 규칙을 사용하며 새 금리·수수료·한도를 정하지 않습니다.

라벨은 `SIMULATED`, 모드는 `READ_ONLY_ORIGINATION_REVIEW`입니다.
`COMPLETE`는 목록의 완전성만 뜻합니다. 개별 미리보기의 수락은 동시 자금조달
가능성을 보장하지 않으며 심사는 자문입니다. F04 미리보기에는 별도 슬라이스
인출 가드를 포함한 모든 실시간 명령 가드가 들어 있지 않습니다. 인가·과거
정책 출처는 `NOT_BOUND`이고, 정책 근거 누락은 `INCOMPLETE`와 기존
`NOT_BOUND` 기록으로 남습니다. 감사 실패 시 `cases: null`, 종료 코드 1로
검토 결론을 억제합니다. 정상 완전 목록은 0, 인자 오류는 2입니다.
작업공간 잠금·수정·예약·영수증 생성이나 실제 자금 이동은 없고, 인출 순서
최적화·입장 집행·신규 제안·만기 연장·라이브 화면 변경은 범위 밖입니다.
이는 CAP-01/CAP-08의 제한된 로컬 검토 보조이며 운영 준비 완료를 뜻하지 않습니다.

## residual-obligation-review-page — 오프라인 운영자 검토

`python3 -m capital.residual_review --workspace DIR`는 기존 감사 보고서를 직접
소비하여 self-contained HTML을 stdout에 출력한다. 원본 workspace 밖에 저장하고
로컬 파일로 연다. native table 5개와 details로 종결 의무·원본 저널·감사·대사
근거를 조회한다. 알려진 소계, 미확인 행 수, NOT_BOUND 금액, 0, 원 미만 분수를
구분하며 범주 총합과 현금 상계는 없다. SIMULATED / READ_ONLY_RESIDUAL_REGISTER,
인증·실제 지급·법적 회수 가능성 NOT_BOUND, funds_executed/workspace_mutated false를
항상 표시한다. Hashes identify integrity, not authentication. COMPLETE는 선언된
기록 모집단만 뜻한다. INCOMPLETE/AUDIT_FAILED는 사유와 종료 코드 1을 유지한다.
HTTP route, application navigation, desk, served-UI 변경이나 추심·면제·현금 해제
기능, PDF 의존성, 실시간 금융 계산은 없다.
## repayment-schedule-comparison

한 번 캡처하고 감사한 workspace의 동일한 DRAWN 비종결 advance에 대해,
명시적 상환 일정 두 개를 독립적인 폐기용 메모리 서비스에서 실행한다.
`python3 -m capital.repayment_compare --workspace DIR --schedule FILE`은
`KIX_CAPITAL_REPAYMENT_SCHEDULES_V1` 입력과 공통 horizon을 사용한다.
각 일정은 0–32개의 정수 sim-day/금액을 가지며 같은 날짜의 입력 순서를
보존한다. 캡처 이전/기간 밖 날짜, 미지원 사례, 불용 정책 바인딩, 중복
JSON 키와 알 수 없는 필드를 명시적으로 거부한다.

기존 `advance_day`와 `post_repayment`만 배분·이자·원금·미배분 현금을
결정한다. 보고서는 `SIMULATED_REPAYMENT_COMPARISON`이며 `SIMULATED`,
`applied: false`, `workspace_mutated: false`, `funds_executed: false`이다.
원본 해시, 감사, 로컬 정책 출처, 단계별 결과, 정확한 유리수 잔여,
close advisory와 선택 advance의 residual 대사를 포함한다. 거부된 단계는
숨기지 않고 이후 작업은 `NOT_ATTEMPTED`로 남긴다. 양쪽이 horizon에
도달하고 금액 근거와 residual 대사가 완전할 때만 `COMPARABLE` 및
B-minus-A 차이를 출력한다. 금액 근거 부재는 null/`NOT_BOUND`이다.

이는 최적화·자금 예측이 아닌 명시적 반사실 비교다. 실제 결제·인증·과거
정책 출처는 `NOT_BOUND`이다. live posting, 새 금융 조건, 만기 연장,
면제 결정, policy capsule, 외부 현금 가정, 자동 close/default/recovery/
write-off, HTTP/UI를 제외한다. claim slice는 선택 residual 범위 밖이며
독립 residual 범주를 합산하지 않는다. 기존 portfolio-history-comparison의
what-if 제외 범위는 그대로 유지한다. 원본 바이트·권한을 변경하지 않는다.
### interest-trace-desk

`/#desk`의 `#desk-interest-trace` 읽기 전용 패널(`capital/static/index.html`,
`capital/static/app.js`, `capital/static/style.css`)은 organizer와 auditor가
기존 `GET /api/cases/{advance_id}/interest-trace?instance_id=` 응답을 조회해
발생 구간, 계약·연체 정확 분수 반올림 이월(`0 KRW` 이월 포함), `UNVERIFIED_ASSERTED`
상환·회수 증거, 맥락 이벤트, 진단과 분리된 서버 합계를 브라우저 산술 없이 그대로
검사하게 한다. 오버레이·연결 F04 영수증 참조는 보이는 `#desk-audit-chain` 또는
`#desk-timeline-rows`의 일치 행과 패널 내 원본 상세(`#desk-trace-drilldown`)로
이동하며, 사례 전환·새로고침·역할 전환 시 이전 응답을 즉시 무효화한다. 로딩,
조건 미연결(`NOT_BOUND`), 빈 이력(`NO_POSTINGS_YET`/`NOT_DRAWN`), 조회·검증 실패는
구분된 접근성 상태를 유지하고 권한 없는 역할(`observer`)은 trace GET을 보내지 않는다.
상환 입력, 면제, 승인 워크플로, 명령 POST, 서버/계약/내보내기/COA 변경은 범위 밖이다.
모두 `SIMULATED`이며 기존 CAP 상태·사람 수용 PENDING·upstream NOT_BOUND 경계는 유지된다.
검증: `tests/test_interest_trace_desk.py`, `tests/browser/interest-trace-desk.spec.cjs`.
Refund frontier evidence (CAP-01/03/04/08/09/12): `capital/refund_frontier.py`,
`tests/test_refund_frontier.py`, `tests/vectors/refund_frontier.json` and
`python3 scripts/refund_frontier_vectors.py --check`. SIMULATED/provisional,
read-only integer additional refunds on distinct mapped physical lines; existing
`margin.measure` predicate and frozen draw terms. Binary search is bounded by
integer bit length and checked against the adopted exact inverse. Exhaustive
Cartesian synthetic allocations independently verify minima and rounding plateaus.
Unknown inputs never become zero; positive residual slice occupancy is unsupported.
Beneficiary minima require complete evaluation except validated zero. Portfolio
minima cover assessed cases only. Ordinary risk responses and fixed shocks remain
unchanged. Legal/tax assumptions remain pending professional review.
