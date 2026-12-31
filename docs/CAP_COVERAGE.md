# CAP-01..CAP-20 커버리지

이 표는 요구사항 20개를 빼지 않은 분모다. 한 행이 로컬 후보라는 것은 그 행이 끝났다는 뜻이 아니다. `upstream_nodes_completed`는 빈 목록으로 남는다.

상태 칸은 `SIMULATED`, `READ_ONLY_FIXTURE`, `NOT_BOUND`, `DECISION_REQUIRED`, `NOT_AUTHORIZED` 중 하나다. [요구사항 문서](CAPITAL_REQUIREMENTS_KO.md) 상태 칸에서 처음 나오는 같은 토큰과 맞아야 한다. 준비도 그룹이 겹치면 그 그룹들이 허용하는 상태의 합집합 안에 있어야 한다.

`product-journey`는 노드 슬러그가 생기기 전의 PR #1(`a87977b`, Build Capital simulation product journey)이다. 이후 노드가 그 행을 대신 소유하지 않는다.

`terms-overlay`는 이 트리의 시뮬레이티드 오버레이다. 조회는 읽기 전용이고 쓰기는 `POST /api/overlay/commands`의 시계·상환·회수·슬라이스 명령이다. CAP-01과 CAP-04는 [docs/decisions/CAPITAL_FINANCIAL_TERMS.md](decisions/CAPITAL_FINANCIAL_TERMS.md)의 **상태: PROVISIONAL PRODUCT DECISION (잠정 제품 결정).** (`CAPITAL-TERMS-V1`)을 인용한다. 청약·upstream 채택이 아니다. `policy-simulator`는 같은 방식으로 [docs/decisions/CAPITAL_SETTLEMENT_POLICY.md](decisions/CAPITAL_SETTLEMENT_POLICY.md)의 배정 순서만 일회용 장부에서 비교한다. 환불 부담·수익 참여·채권 매입·리셀 취소·잔여 현금은 고정 FSM이 표현하지 못한다. 이 중 환불 부담(RC1–RC4, RC5는 리셀 해제로 라우팅)과 리셀 해제(RU1–RU3)는 `docs/decisions/CAPITAL_SHADOW_POLICY.md`가 정한 범위에서 그림자 산술(`SHADOW_NOT_APPLIED`, 적용·자금 집행 아님)로만 계산하고, 단일 청구 수익 참여 게시·슬라이스 크기/가격·UC1–UC4 분할도 같은 그림자 경로로만 계산한다. `GET /api/policy/shadow`의 선행 고정 벡터는 재현을 위해 다중 청구 기준·90일 창·슬라이스 등록부의 `SHADOW_DEFERRED` 행과 기존 digest를 유지한다. 별도의 [일회용 다중 청구 참여 재생](decisions/CAPITAL_PARTICIPATION_WINDOW.md)과 잠정 슬라이스 등록부(`docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md`)는 로컬에서 구현했다(SIMULATED / SHADOW_NOT_APPLIED). CAP-02와 CAP-03의 상태 칸은 요구사항·준비도와 같이 `DECISION_REQUIRED`다. 계정·세무 잠정 노트는 [docs/decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md](decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md)이고, 바인딩 잠정 노트는 [docs/decisions/CAPITAL_UPSTREAM_BINDING.md](decisions/CAPITAL_UPSTREAM_BINDING.md)다. 그 노트의 `DEFERRED`·`NOT_ADOPTED`는 제품 연결이 아니다. 없는 결정 노트는 원장에서 PENDING이며, 이 표가 그 내용을 만들지 않는다. 추가 잠정 제품 결정(준태님 10-15 14:44 제품화): [docs/decisions/CAPITAL_SHADOW_POLICY.md](decisions/CAPITAL_SHADOW_POLICY.md)(shadow-policy), [docs/decisions/CAPITAL_DEMO_BOOK.md](decisions/CAPITAL_DEMO_BOOK.md)(demo-book), [docs/decisions/CAPITAL_ARTIFACT_BUNDLING.md](decisions/CAPITAL_ARTIFACT_BUNDLING.md)(artifact-bundling), [docs/decisions/CAPITAL_OVERLAY_STATE.md](decisions/CAPITAL_OVERLAY_STATE.md)(overlay-state). 이어서 추가된 잠정 결정(결정자·위임 근거는 각 노트의 표 참조): [docs/decisions/CAPITAL_CLOSEOUT_ARTIFACT.md](decisions/CAPITAL_CLOSEOUT_ARTIFACT.md)(closeout-artifact), [docs/decisions/CAPITAL_OVERLAY_DIGEST_EXPORT.md](decisions/CAPITAL_OVERLAY_DIGEST_EXPORT.md)(overlay-digest-export), [docs/decisions/CAPITAL_DEFAULT_RECOVERY.md](decisions/CAPITAL_DEFAULT_RECOVERY.md)(default-recovery-decision), [docs/decisions/CAPITAL_REPAYMENT_POSTING.md](decisions/CAPITAL_REPAYMENT_POSTING.md)(repayment-posting-decision). 두 노트의 구현은 각각 `overlay-recovery-writeoff`와 `overlay-repayment-posting` 노드가 로컬 SIMULATED 메모로 제공한다. 모두 시뮬레이션·로컬 후보이며 production NOT_AUTHORIZED다. 근거에 upstream이라고 적은 이름은 채택되지 않았다.

[docs/decisions/CAPITAL_MULTIPAYEE_SHADOW.md](decisions/CAPITAL_MULTIPAYEE_SHADOW.md)는 CAP-02·CAP-05의 클래스 우선 배정을 시험할 단일 스냅샷의 합성 입력 계약을 정한다. `multipayee-shadow-allocation`은 여섯 항목을 읽어 `GET /api/policy/shadow`의 고정 합성 사례에 적용한다. CAP-02·CAP-05는 클래스 내 잔여 의무 상한과 최대 잉여법, CAP-08·CAP-20은 입력 용량 및 전체 거부, CAP-09·CAP-20은 동일 스냅샷의 정책별 차이와 출처 검증을 `tests/test_multipayee_shadow.py`에서 확인한다. 결과는 `SIMULATED` / `SHADOW_NOT_APPLIED`이며 정산·지급·준비도 상태를 변경하지 않는다.

| ID | 요구 | 소유 노드 / 결정 노트 | 상태 | 근거 |
|---|---|---|---|---|
| CAP-01 | 대여·선지급 전 기간 | docs/decisions/CAPITAL_FINANCIAL_TERMS.md | SIMULATED | 로컬 F04 여정은 합성이다. 오버레이가 docs/decisions/CAPITAL_FINANCIAL_TERMS.md (CAPITAL-TERMS-V1, PROVISIONAL PRODUCT DECISION)를 표시하고, `GET /api/terms/portfolio`는 모든 노출의 만기·이자·총비용 상한 검사를 같은 노트 값으로 읽는다. `GET /api/overlay`는 조회 전용이고 `POST /api/overlay/commands`(organizer 전용 advance_day)가 sim_day 시계를 전진시키며 ACT/365 단리 메모를 계상한다. F04 저널·실자금은 건드리지 않는다. 청약이 아니고 upstream 채택이 아니다. 가속 이자 재기준·상각일·회수 폭포는 docs/decisions/CAPITAL_DEFAULT_RECOVERY.md의 PROVISIONAL 값대로 `overlay-recovery-writeoff`가 구현했다(가속 건은 `interest_rebased` true와 REBASED 상세를 보이고, 부도 명령일+상각 대기일에 이자 발생이 멈추며, 부도 뒤 `post_recovery`·`post_writeoff`가 4단계 폭포(③ `NOT_BOUND`/`UNBUILT_V1`)로 SIMULATED 메모만 남긴다). 상환 기록 명령 `post_repayment`는 docs/decisions/CAPITAL_REPAYMENT_POSTING.md의 PROVISIONAL 값대로 `overlay-repayment-posting`이 구현했다(interest_payments는 기장 여부를 보고하고 COA 기장은 여전히 NOT_RECORDED). |
| CAP-02 | 수익참여·배분 | docs/decisions/CAPITAL_SETTLEMENT_POLICY.md | DECISION_REQUIRED | 잠정 노트 `settlement-policy-decision`의 `revenue_participation`이다. 단일 청구 게시 산술은 `GET /api/policy/shadow`의 SHADOW_NOT_APPLIED 그림자로만 계산한다. `python3 -m capital.participation --input BOOK.json`은 단일 계약·단일 수익자의 다중 청구를 일회용 장부에서 재생한다. 90일 보정 창은 `anchor_day + 90` 당일을 포함하며 이후 사실은 진단에만 남긴다. 저장·전기·계약 적용은 없으며 수익 참여는 UNSUPPORTED_BY_PINNED_FSM이다. 이 표가 비율·상한·회수 순서를 정하지 않는다. |
| CAP-03 | 정산채권 양도·매입 | docs/decisions/CAPITAL_SETTLEMENT_POLICY.md | DECISION_REQUIRED | 잠정 노트 `settlement-policy-decision`의 `claim_purchase`다. 제품에 적용되지 않았고 준비도 그룹은 DECISION_REQUIRED다. 채권 매입은 FSM 경로에서 UNSUPPORTED_BY_PINNED_FSM이며, 선행 `GET /api/policy/shadow` 벡터는 슬라이스 크기·가격만 계산한다. 이 표가 배정량·보유자·대가·우선순위를 정하지 않는다. `claim-slice-registry`: docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md에 따른 잠정 등록부 조회(`GET /api/overlay/slices`)와 사람 운영자 전용 명령 6종(`POST /api/overlay/commands`), 홀더 우선·환불 손상·전액 소구·공유 한도 산술과 V3 검증을 SIMULATED / SHADOW_NOT_APPLIED로 구현했다. 실제 청약·양도·집행은 없다. |
| CAP-04 | 담보·준비금 | docs/decisions/CAPITAL_FINANCIAL_TERMS.md | SIMULATED | 공유 액면 예약은 로컬 합성이다. 담보 완전성·차입기초·준비금 표시는 오버레이 조회이며 docs/decisions/CAPITAL_FINANCIAL_TERMS.md (CAPITAL-TERMS-V1, PROVISIONAL PRODUCT DECISION)를 인용한다. 읽기 전용 상계·회수 제안 견적 `GET /api/terms/{advance_id}/setoff`가 같은 노트의 `collateral_execution` 1차 단계를 `proposal_only`로만 읽는다. 집행은 applied false다. 마진콜·치유기간·가속·DEFAULT_ELIGIBLE 제안은 `POST /api/overlay/commands`의 advance_day 틱이 일회용 장부에서만 SIMULATED 메모로 기록하며(사람 운영자용 제안뿐, F04 default 미호출·F04 저널 불변), 워크스페이스 fixture는 triggered false다. 회수 폭포는 docs/decisions/CAPITAL_DEFAULT_RECOVERY.md의 결정대로 `overlay-recovery-writeoff`가 구현했다: 단계 ①② 상계 회수와 ④ 플랫폼 상각을 `waterfall_trace`와 함께 기록하고 ③은 `NOT_BOUND`/`UNBUILT_V1`(0원 흡수)로 남긴다. 상각 뒤 회수는 잔여 청구액 한도로만 받고 케이스를 되살리지 않으며, 상계 견적은 여전히 proposal_only, applied false다. 읽기 전용 `GET /api/risk`(SIMULATED, `projection:read`)는 같은 노트의 준비금 표로 손실 준비금 요구액을 접고(회계 정책 아님, 기장 안 함, applied false) 고정 환불 충격 스트레스를 SIMULATED 가정으로 보여 주며 마진콜을 기록하지 않는다. `claim-slice-registry`는 docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md의 G0–G4, 공유 cap과 줄별 이중사용 방지를 구현한다 (`tests/test_claim_slices.py`). |
| CAP-05 | 청구·수취인·분할 정산 | `product-journey` | READ_ONLY_FIXTURE | PR #1의 고정 F01–F03 시나리오다. 운영 배분 순서는 제품에 채택되지 않았다. 잠정 순서는 docs/decisions/CAPITAL_SETTLEMENT_POLICY.md를 일회용 장부에서만 비교하고 fixture를 바꾸지 않는다. |
| CAP-06 | 환불·공연취소·회수 | `product-journey` | SIMULATED | PR #1의 일부 합성 환불 비교다. 잠정 환불·리셀 부담은 docs/decisions/CAPITAL_SETTLEMENT_POLICY.md에 있고 합성 비교를 바꾸지 않는다. RC1–RC4와 RU1–RU3은 `GET /api/policy/shadow`(`SHADOW_NOT_APPLIED`)가 그림자 산술로만 계산하며 FSM에 적용하지 않고 자금을 움직이지 않는다. 적용은 여전히 requires upstream FSM change다. 단일 청구 수익 참여 게시, 채권 슬라이스 크기·가격, 잔여 현금 UC1–UC4 분할도 같은 경로에서 그림자 산술로만 계산한다. 선행 HTTP 벡터의 `SHADOW_DEFERRED` 행은 유지한다. 참여액 보정은 CAP-02의 일회용 재생에서, 슬라이스 손상은 CAP-03의 잠정 등록부에서 별도로 계산한다. UC3 일회용 평가와 별개로 180일 미결 현금 타이머·D+1 영업일 지급 배치·제공자 반환 명령은 여전히 보류다. |
| CAP-07 | 최초 판매·반복 리셀·입장 연계 | `Commerce` · `Protocol` | NOT_BOUND | upstream, not adopted. Commerce 실여정과 Protocol producer tuple이 없다. |
| CAP-08 | 초과 배정·현금/한도 구별 | `product-journey` | SIMULATED | 공유 액면과 읽기 전용 인출 사전점검이다. 외부 한도가 아니다. `claim-slice-registry`는 docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md의 G0–G4, 공유 cap과 줄별 이중사용 방지를 구현한다 (`tests/test_claim_slices.py`). |
| CAP-09 | 승인액/매출/권리확정/지급/환불 보고 | `recon-statement` | SIMULATED | 로컬 다섯 구분 명세서다. 실지급이 아니고 최초 판매와 리셀을 합산하지 않는다. |
| CAP-10 | 원 operation/최초 결과/UNKNOWN | `persistence-port` | SIMULATED | 개발용 LOCAL_FILE_WORKSPACE다. stage5 내구 거래가 아니다. |
| CAP-11 | 내구 거래·inbox/outbox·장애복구 | `k-stage5-durable-tx` | NOT_BOUND | upstream, not adopted. 자체 저장엔진을 만들지 않는다. docs/decisions/CAPITAL_REPAYMENT_POSTING.md는 중복 방지·응답 유실 UNKNOWN·단일 저장 시뮬레이션 오버레이만 정하며 stage5 내구 거래가 아니므로 CAP-11은 NOT_BOUND 그대로다. |
| CAP-12 | 자산별 정확한 금액·FX | `product-journey` | SIMULATED | KRW 정수 검증과 KRW AssetSpec 단일 선언(`assets`, 다른 asset은 `ASSET_MISMATCH`, node `asset-spec-krw`, PROVISIONAL per `docs/decisions/CAPITAL_UPSTREAM_BINDING.md` §3.6)만 로컬이다. u128·registry·FX는 upstream, not adopted. |
| CAP-13 | 복식 금융 투영 | `finance-projection` | SIMULATED | 로컬 후보 SYNTHETIC_UNADOPTED다. `fin-ledger-contract`는 upstream, not adopted.  별도 ALLOWANCE_CANDIDATE_V2: TERMS 건별 차액 1190/5100·단일 상각 환입·reserve_pool 무분개 메모, 전체 KRW cut 증거. SIMULATED / policy_adopted=false / NOT_IN_EXPORT_V1. |
| CAP-14 | 원관측·대사 예외 | `recon-statement` | SIMULATED | 로컬 진단이다. 은행·PG·제공자 관측은 NOT_BOUND다.  후보 allowance_vs_risk_reserve는 TERMS 풀 목표와 risk 필요액을 동일 cut·모집단·정책으로 대사하며 offline --mode coa-candidate와 같다. 기본 여섯 검사는 유지; MATCH만 통과, 증거 누락 NOT_BOUND. |
| CAP-15 | 인증 export·일관 source cut | `export-manifest` | SIMULATED | 로컬 해시 manifest와 SignaturePort다. stage7 인증 export가 아니다. |
| CAP-16 | SDK·API 적합성 | `facade-contract-seams` | NOT_BOUND | 로컬 capital-local-facade/1은 exact tuple이 아니다. SEMANTIC_CONFORMANCE가 아니다. |
| CAP-17 | 공개/비공개·권리 규모 | `RS-0~5` | NOT_BOUND | upstream, not adopted. privacy·currentness와 규모 검증이 없다. |
| CAP-18 | 선택적 토큰 담보·보상 | `TL` | NOT_AUTHORIZED | upstream, not adopted. coin lock 결정이 없고 토큰 호출 코드가 없다. |
| CAP-19 | AI 운영·권한·최소공개 | `CAPITAL-AUTH-BOUNDARY` | NOT_BOUND | 로컬 합성 역할과 SIMULATED QUERY/PROPOSE 픽스처가 있다. 제안은 HUMAN_PENDING이고 effects_executed는 false다. IdP·KYC·AgentGrant/ActionPermit은 upstream, not adopted. |
| CAP-20 | 접근성·통합 수용 | `acceptance-suite` | SIMULATED | 자동 검증만이다. 브라우저 여정은 `journeys-portfolio`에도 있다. 사람 수용은 PENDING이고 실서비스 출시는 승인되지 않았다. `#desk` 운영 데스크(`POST /api/overlay/commands` sim_day 제어, 사례 타임라인, 서버가 사유를 붙인 다음 작업)의 브라우저 검증도 `tests/browser/operator-desk.spec.cjs`에 있다. 자동 검증이며 사람 수용이 아니다. |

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
`event-stress-report` extends CAP-01/CAP-04/CAP-08/CAP-20 locally with an audited,
detached offline claim shock report (`capital/event_stress.py`,
`tests/test_event_stress.py`). Policy: docs/decisions/CAPITAL_EVENT_STRESS.md;
implementation mapping: docs/decisions/CAPITAL_EVENT_STRESS_BINDING.md.
Both remain provisional SIMULATED. Shared allocation and historical policy
authentication remain NOT_BOUND; no production permission or financial posting.

`interest-trace-desk` extends CAP-01/CAP-04/CAP-20 locally with a read-only
`SIMULATED` browser explanation panel (`#desk-interest-trace` in
`capital/static/index.html`, `app.js`, `style.css`) over existing
`GET /api/cases/{advance_id}/interest-trace?instance_id=`, with verbatim
accrual/carry/payment display, evidence drill-down, zero client arithmetic, and
zero command POSTs (`tests/test_interest_trace_desk.py`,
`tests/browser/interest-trace-desk.spec.cjs`). All 20 CAP row statuses, human
acceptance PENDING, and upstream NOT_BOUND boundaries remain unchanged.
