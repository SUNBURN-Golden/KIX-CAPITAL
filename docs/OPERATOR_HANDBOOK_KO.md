# KIX Capital 운영 핸드북

## 인출 순서 리허설 (`SIMULATED`)

```sh
python3 -m capital.draw_order --workspace SNAPSHOT_DIR --advance sim-a --advance sim-b
```

명시한 캡처 디렉터리에서 `workspace.json`을 한 번 읽어 감사한다. 이미 APPROVED인
advance ID 2–4개를 `--advance`로 반복 지정하면 정렬된 모든 순열 2/6/24개를 각각
새 메모리 서비스로 복원하여 기존 underwriting → draw 경로로 실행한다. 중복·미등록·
부적격 ID는 모든 리플레이 전에 실패한다. 이전 거절 영수증만 있는 APPROVED 항목은
가능하지만 성공 draw 이력이 있으면 불가하다. 기록되지 않은 과거 UNKNOWN은 알 수 없다.

출력 JSON의 `steps[].underwriting`은 해당 시도 직전 U1–U6 기록이고 `command`는
실제 수락/거절 영수증 또는 `{code,status,detail}` API 오류다. 권고 심사 FAIL과
강제 명령 거절을 구분한다. `movements`는 전/후/증감이며 `reserved_open`은 청구별로
한 번 센다. 일부 원금 상환 후에도 기존 F04 예약 액면은 유지될 수 있다. slice 노출은
advance 노출과 별도로 표시한다. `final.risk`는 선택하지 않은 기존 포트폴리오도
포함하며 기존 정수 내림 준비금 요구량을 사용한다. 준비금을 적립하거나 충당하지 않는다.
`comparison`은 결과 변형과 달라진 재무 측정값을 보여주며 순위를 추천하지 않는다.

`inputs`의 workspace/fixture/policy 해시는 감사한 바이트와 비교 시점 잠정 정책을
식별한다. 원천 파일·mode·잠금 파일을 변경하지 않고 키·네트워크를 사용하지 않는다.
캡처한 sim_day를 고정하며 시계·상환·회수·준비금 기장 명령을 추가하지 않는다.
정상 거절도 완료(exit 0)이고 입력/정책 부족 또는 UNKNOWN/예상 밖 오류는
INCOMPLETE(exit 1), 인수 문법 오류는 exit 2다. UNKNOWN은 재전송하지 않고 해당
순열을 중단한다. 인증·역사적 정책 출처·준비금 재원은 `NOT_BOUND`다.
`CAPITAL_PARTICIPATION_WINDOW.md`의 bounded multi-claim participation과
`CAPITAL_EVENT_STRESS.md`의 순서 독립 scenario와 다른 탐색 보고서다.
자세한 형식·정책 출처는 [INTEGRATION.md](INTEGRATION.md)를 참조한다.

이 문서는 로컬 시뮬레이션을 켜고, 화면과 증거 파일을 읽고, 막힌 항목을 오해하지 않기 위한 절차다. 제품 동작을 바꾸지 않는다. 실대출·신용심사·은행 잔액·운영 출시가 아니다.

사람 수용은 아직 없다. 자동 검사가 통과해도 사람이 수용한 것이 아니다.

## 정직한 라벨

화면에 나오는 숫자는 합성 fixture다. 아래 말은 서로 바꾸어 쓰지 않는다.

| 라벨 | 의미 |
|---|---|
| `SIMULATED` | 이 프로세스 안의 합성 여정. 실거래가 아니다. |
| `READ_ONLY_FIXTURE` | 고정된 참조 조회. 운영 정책 채택이 아니다. |
| `NOT_BOUND` | 실제 producer·원장·인증·외부 관측이 연결되지 않음. |
| `DECISION_REQUIRED` | 정책 값이 정해지지 않음. 기본값을 만들지 않는다. |
| `NOT_AUTHORIZED` | 실서비스 실행이 승인되지 않음. |
| `UNKNOWN` | 그 operation의 최초 결과를 이 프로세스가 갖고 있지 않음. 재시도 허가가 아니다. |
| `LOCAL_FILE_WORKSPACE` | 개발용 JSON 파일. stage5 내구 거래가 아니다. |
| `SYNTHETIC_UNADOPTED` | 로컬 복식 투영 후보. `fin-ledger-contract` 채택이 아니다. |
| `SYNTHETIC_FIXTURE_PROFILE` | 결정된 합성 fixture 프로필(`CAPITAL-DEMO-BOOK-V1`)의 대형 액면·수익자 role. 실제 익스포저·매출·법적 당사자가 아니다. |
| `DEV_ONLY` | 옵트인 HMAC. 무결성만이고 인증·외부 키가 아니다. |

잠정 조건 오버레이는 이 트리의 읽기 전용 조회다. 결정 노트의 상태 줄은 **상태: PROVISIONAL PRODUCT DECISION (잠정 제품 결정).** 이다. 값은 `docs/decisions/CAPITAL_FINANCIAL_TERMS.md` (`CAPITAL-TERMS-V1`)에서만 읽는다. 청약·실자금·벤더 FSM 산술이 아니다. zipapp도 번들 노트에 바인딩하며 `notes_source=BUNDLED_IN_ARTIFACT`를 보고한다.

요구 20개의 소유와 상태는 [CAP 커버리지](CAP_COVERAGE.md)에 있다. 행을 분모에서 빼지 않는다.

## 체크아웃에서 실행

Python 3.10 이상이면 된다. runtime 패키지와 DB는 필요 없다. 저장소 루트에서 실행한다.

```sh
python3 -m capital.server
```

출력의 주소는 `http://127.0.0.1:<port>`다. 기본 포트는 8765다. 브라우저는 그 루프백 주소만 연다. 다른 host, Origin, cross-site 요청은 거절된다.

기본 저장은 프로세스 메모리다. 프로세스를 끄면 제안과 receipt가 사라진다. 그것이 장애가 아니다.

버전만 보려면 `python3 -m capital.server --version`이다. 출력은 `kix-capital <version>`이고 `<version>`은 `capital/__init__.py`의 `__version__` 하나다.

## zipapp에서 실행

체크아웃 없이 돌릴 로컬 아티팩트다. 서명·PyPI 게시·배포가 아니다. 이 문서에 파일 해시나 테스트 개수를 적지 않는다. `<version>`은 위와 같은 단일 출처다.

```sh
python3 scripts/build_release.py --out dist
python3 dist/capital-<version>.pyz --version
python3 dist/capital-<version>.pyz
python3 dist/capital-<version>.pyz --workspace ./var/capital-workspace
python3 scripts/smoke_release.py dist/capital-<version>.pyz
```

같은 인터프리터로 두 번 빌드하면 바이트가 같다. 다른 플랫폼에서 같다는 뜻은 아니다.

## `--workspace`

옵트인이다. 주지 않으면 메모리만 쓴다.

```sh
python3 -m capital.server --workspace ./var/capital-workspace
```

`DIR/workspace.json` 하나에 저널과 receipt를 넣고, 배타 잠금을 프로세스가 끝날 때까지 잡는다. 재시작하면 receipt를 복원하고 `instance_id`는 새로 만든다. state와 export의 `durable` 값은 `LOCAL_FILE_WORKSPACE`다. DB도 inbox/outbox도 다른 호스트 fencing도 아니다. CAP-11은 계속 `NOT_BOUND`다.

`--dev-hmac`은 `--workspace`와 함께만 쓴다. `DIR/export-dev.key`를 mode 0600으로 만들고, 그 키는 응답과 로그에 나오지 않는다. 무결성 검사용이며 인증이 아니다.

## 역할

`organizer`, `auditor`, `observer`는 화면에서 고르는 합성 역할이다. `agent`는 화면 역할이 아니다. `POST /api/session`이 루프백 토큰에 묶는다. 계정·비밀번호·실명·KYC가 없다. 인증이 아니다.

| 역할 | 쓰는 일 | 읽지 못하는 것 |
|---|---|---|
| organizer | 사례 문서(`GET /api/cases/{advance_id}/dossier`) 조회·다운로드. 명령과 민감 조회. 자기 명령에 `proposal_id`를 인용하면 receipt에 표시. 시뮬레이션 시계 전진과 상환 기장 명령(`POST /api/overlay/commands`의 `advance_day`·`post_repayment`, 권한 `overlay:command`, organizer 전용) | agent 레인 전체 (`POST /api/agent/query_grant`, `POST /api/agent/query_subject`, `POST /api/agent/query_case`, `POST /api/agent/propose_action`, `POST /api/agent/withdraw_proposal`, `POST /api/agent/propose_grant_change`, `POST /api/agent/execute`) |
| auditor | 없음. 사례 문서(`GET /api/cases/{advance_id}/dossier`) 조회·다운로드. 읽기 경로는 모두 읽음: state·receipt·참조(`GET /api/scenarios[/…]`, `GET /api/readiness`, `GET /api/decisions`)·export·투영·대사·명세서·evidence·preview·심사 기록(`GET /api/underwrite/…`)·`GET /api/metrics`·`GET /api/health`. 조건 오버레이(`/api/terms*`)와 오버레이 장부(`GET /api/overlay`), 정책 시뮬레이터(`/api/policy*`)도 읽음 | 명령, agent 레인 |
| observer | 없음. state·receipt·참조(`GET /api/scenarios[/…]`, `GET /api/readiness`, `GET /api/decisions`)·`GET /api/health`를 읽음 | 명령, `GET /api/metrics`, export, 투영, 대사, 명세서, evidence, preview, 심사 기록(`GET /api/underwrite/…`), 조건 오버레이(`/api/terms*`), 오버레이 장부(`GET /api/overlay`), 정책 시뮬레이터(`/api/policy*`), agent 레인 |
| agent | `POST /api/agent/query_grant`, `POST /api/agent/query_subject`, `POST /api/agent/query_case`, `POST /api/agent/propose_action`, `POST /api/agent/withdraw_proposal`, `POST /api/agent/propose_grant_change`. 제안은 `HUMAN_PENDING`이고 `effects_executed`는 false. `POST /api/agent/execute`는 항상 `403 EXECUTE_AUTHORITY_DISABLED` | 모든 GET 경로 (`403 ROLE_FORBIDDEN`; state·참조·receipt·export·투영·대사·명세서·metrics·health 읽기 모두 거절), 모든 `command:*`, `session:bind` |

일반 역할 거절 코드는 `403 ROLE_FORBIDDEN`이다. `query_case` 실패는 HTTP 200 unavailable로 통일한다. 거절된 명령은 operation 수와 저널을 바꾸지 않는다. 실제 IdP·AgentGrant/ActionPermit은 `NOT_BOUND`다. `agent` 레인은 그 계약을 대신하지 않는 `SIMULATED` 픽스처다. 제안 등록부는 프로세스 메모리이고 workspace payload에 넣지 않는다.

## 증거와 `acceptance.py`

한 번에 로컬 사다리를 돌리려면 저장소 루트에서 다음을 실행한다.

```sh
python3 scripts/acceptance.py
```

결과는 커밋하지 않는 `build/acceptance-evidence.json`이다. 형식은 `KIX_CAPITAL_ACCEPTANCE_EVIDENCE_V1`이고 `label`은 `SIMULATED`다. `funds_executed`는 false다. 단계가 빠지거나 실패하면 0이 아닌 코드로 끝난다.

사람이 보는 필드는 다음이다.

- `evidence.ok`
- `evidence.label`
- `evidence.funds_executed`
- `evidence.head_sha`
- `evidence.tool_versions.*` (`python`, `node`, `npm`, `playwright`, `capital`)
- `evidence.vendor_hashes.verified`
- `evidence.golden_digests.status`
- `evidence.stages[*].status` — stage id는 `unit`, `storage-conformance`, `pinned-vendor`, `upstream-claims`, `node-check`, `browser`, `packaged-smoke`, `seeded-demo`, `integrated-journeys` 아홉이다.

합격·불합격 문장은 [수용 점검표](ACCEPTANCE_KO.md)에 있다. 그 점검표를 사람이 채우기 전에는 수용이 아니다.

`unit` 단계는 `python3 -m unittest discover -s tests -v` 다음에 `python3 scripts/decision_bindings.py --check`, `python3 scripts/finance_properties.py --seeds 200 --check`를 추가 명령으로 순서대로 실행한다. `storage-conformance` 단계도 벡터 discovery 다음에 `python3 -m unittest tests.test_crash_replay -v`를 둘째 명령으로 실행한다.

### 현재 `upstream-claims` 단계

`scripts/acceptance.py`의 `build_plan()`은 다음 일곱 명령을 순서대로 실행하도록 지정한다. 아래 노드별 기록의 명령 수와 합계(324행 등)는 각 노드 작성 당시의 값이다.

| 순서 | 기본 명령 | 표의 행 수 |
|---:|---|---:|
| 1 | `python3 scripts/upstream_claims_check.py --execute` | 87 |
| 2 | `python3 scripts/agent_claims_check.py --execute` | 94 |
| 3 | `python3 scripts/read_model_claims_check.py` | 113 |
| 4 | `python3 scripts/ce1_claims_check.py --execute` | 49 |
| 5 | `python3 scripts/adapter_identity_claims_check.py --execute` | 30 |
| 6 | `python3 scripts/lifecycle_claims_check.py --execute` | 12 |
| 7 | `python3 scripts/readiness_claims_check.py --execute` | 13 |

세 번째 명령에는 `--execute`를 붙이지 않는다. Protocol 체크아웃을 지정하지 않으면 이 명령은 `SKIPPED`를 출력하고 0행을 실행한다. `stages[*].skipped`에 해당 스크립트가 기록되며 나머지 여섯 명령은 로컬에서 실행된다. `python3 scripts/acceptance.py --protocol-dir PATH`로 실행하면 세 번째 명령에만 이 인자를 전달한다. 이때 읽기 모델 113행을 실행하고 체크아웃의 작업 트리에서 인용 절·문구·키 목록의 변경 여부를 읽기 전용으로 확인한다. 검사기 단독 실행 시 `--execute`는 인용 대조 없이 로컬 행만 실행한다.

성공 시 예상하는 `CLAIM_CONFORMANCE` 집계는 다음과 같다. `SIMULATED` 검사이며 의미론적 적합성을 보증하지 않는다.

| Protocol 체크아웃 | passed | total | failed | documented_divergences | skipped |
|---|---:|---:|---:|---:|---|
| 미지정 | 283 | 285 | 0 | 2 | `scripts/read_model_claims_check.py` |
| 유효한 `--protocol-dir PATH` | 394 | 398 | 0 | 4 | 없음 |

readiness의 2행과 읽기 모델 실행 시 추가되는 2행은 `DOCUMENTED_DIVERGENCE`로 따로 집계하므로 `total`에만 포함하고 `passed`에서는 제외한다.

FSM 계약 클레임 표(`tests/fsm_contract_claims.json`)는 unit discovery가 `tests/test_fsm_contract_claims.py`로도 실행하고, 단독 명령 `python3 scripts/fsm_contract_claims_check.py --execute`로도 돌린다. 그 표는 `upstream-claims` 단계의 명령이 아니다 — 네 번째 명령은 `python3 scripts/ce1_claims_check.py --execute`고 일곱 번째 명령은 `python3 scripts/readiness_claims_check.py --execute`다.

결정 노트 색인:

```sh
python3 scripts/decision_ledger.py
```

`docs/decisions/*.md` 안의 `capital-decision-v1` 블록을 검사한다. `ADOPTED`는 `provided_by`와 ISO 날짜와 `value`가 있어야 한다. `UNDETERMINED`에 `value`·`provided_by`·`date`가 있으면 실패다. `DEFERRED`와 `NOT_ADOPTED`는 `value`가 null이고 `provided_by`·ISO 날짜·`target`이 있어야 한다. 커버리지가 가리키는데 파일이 없으면 `PENDING`이고, 그것만으로는 실패가 아니다. 없는 노트의 내용을 만들지 않는다.

## `NOT_BOUND`와 `UNKNOWN` 읽기

`GET /api/readiness`는 행동 단위로 20개 요구를 보여 준다. `upstream_binding`은 `NOT_BOUND`다. `source_integrity.all_matched`는 고정 vendor 바이트가 매니페스트와 같은지만 말한다. SDK나 실서비스 자격이 아니다. `upstream_nodes_completed`는 빈 목록이다. `production_authorized`와 `policy_adopted`는 false다.

`AVAILABLE_LOCAL`이 아닌 그룹의 차단 이유는 [수용 점검표](ACCEPTANCE_KO.md)의 생성 블록과 같다. 그 블록을 고치려면 준비도 데이터를 바꾼 노드가 `python3 scripts/not_bound_checklist.py --write`로 다시 써야 한다. 손수 고치면 `--check`가 실패한다.

없는 operation을 조회하면 `UNKNOWN`이다. 그 결과는 명령을 다시 보내도 된다는 뜻이 아니다. 서버를 다시 띄우면 `instance_id`가 바뀌고, 이전 탭의 조회는 `SESSION_CHANGED`다. 이전 명령을 다시 보내지 않는다. 대사에서 없는 receipt는 `UNKNOWN_UNRESOLVED`이고 `retry_authorized`는 false다.

## 작업공간 오류

손상된 파일을 빈 장부로 바꾸지 않는다. 쓰기를 멈추고 읽기는 상태를 그대로 보여 준다.

| 코드 | 언제 | 운영자가 할 일 |
|---|---|---|
| `WORKSPACE_UNREADABLE` | 잘림, 변조, 체크섬 불일치, JSON 키 중복, 저널·receipt·fixture·digest 불일치 | POST `/api/commands`는 503이다. 파일을 지우거나 빈 객체로 덮어 시작하지 않는다. 마지막 정상 사본이 있으면 그 파일로 되돌린 뒤 프로세스를 다시 연다. |
| `WORKSPACE_LOCKED` | 다른 프로세스가 잠금을 잡고 있음 | 그 프로세스를 끝내기 전에는 이 프로세스가 읽지도 쓰지도 않는다. 잠금 파일을 지워서 두 프로세스를 동시에 열지 않는다. |
| `WORKSPACE_WRITE_FAILED` | 명령은 이 프로세스에 적용됐는데 임시 파일 교체가 실패 | 그 receipt는 이 프로세스에서만 조회된다. 이후 명령은 503이다. 나중 프로세스는 마지막 완전 파일만 보고, 실패한 쓰기의 명령은 보지 못한다. |

`workspace.status`가 `ACTIVE`일 때만 파일 장부에 쓸 수 있다.

## 노드별 추가 절

이후 노드는 이 제목 아래에 자기 절만 추가한다. 시작은 `<!-- handbook-section:<node-id> -->`, 끝은 `<!-- /handbook-section -->`다. 이미 있는 절의 문장을 고치지 않는다.

<!-- handbook-section:operator-handbook-ko -->

### operator-handbook-ko

이 노드는 문서와 검사만 추가한다. `capital/`의 동작, vendor 바이트, `.aiops`는 그대로다.

- 이 핸드북.
- `docs/CAP_COVERAGE.md`의 CAP-01부터 CAP-20까지 한 행.
- `scripts/decision_ledger.py`와 `scripts/not_bound_checklist.py`.
- `docs/ACCEPTANCE_KO.md`의 설치·역할 절차·사람 점검표.

CAP-02와 CAP-03의 잠정 값은 `docs/decisions/CAPITAL_SETTLEMENT_POLICY.md`에 있다. 요구사항 상태와 준비도 그룹은 `DECISION_REQUIRED`다. 그 값을 제품에 적용하지 않는다. 계정·세무 노트는 `docs/decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md`, 바인딩 노트는 `docs/decisions/CAPITAL_UPSTREAM_BINDING.md`다. `DEFERRED`와 `NOT_ADOPTED`는 연결 완료가 아니다. 금리·수수료·한도·배분 순서를 이 노드가 새로 정하지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:terms-overlay -->

### terms-overlay

`GET /api/terms`와 `GET /api/terms/{advance_id}`는 읽기 전용 시뮬레이티드 오버레이다. 라벨은 `simulated overlay — not vendor FSM arithmetic, not an offer`다. 결정 노트 `docs/decisions/CAPITAL_FINANCIAL_TERMS.md`의 상태 줄은 **상태: PROVISIONAL PRODUCT DECISION (잠정 제품 결정).** 이고 `terms_version`은 `CAPITAL-TERMS-V1`이다. 가정 일(`draw_day`, `as_of_day`, 선택 `expected_settlement_cash_day`)은 질의 인자이며 저장하지 않는다. 노트가 없거나 항목이 모두 쓸 수 없으면 응답은 `terms not bound`다. 금리·수수료·기간 숫자는 코드에 복사하지 않는다. `.pyz`도 빌드 시점 번들 노트의 같은 판정 규칙을 쓴다. 이것은 청약이 아니고 실자금이 아니다. CAP-02와 CAP-03은 계속 `DECISION_REQUIRED`다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:policy-simulator -->

### policy-simulator

`GET /api/policy`와 `GET /api/policy/simulation`은 읽기 전용 시뮬레이티드 정책 적용이다. 라벨은 `simulated policy application — not executed distribution, not bank movement`다. 결정 노트 `docs/decisions/CAPITAL_SETTLEMENT_POLICY.md`의 `allocation_order`가 ADOPTED이면 도출된 순서를 기존 fixture 두 순서와 나란히 보여 준다. UNDETERMINED이면 `POLICY_UNDECIDED`이고 fixture 비교만 남는다. 이 고정 FSM에서 환불 부담, 리셀 취소, 수익 참여, 채권 매입, 잔여·늦은 현금은 `UNSUPPORTED_BY_PINNED_FSM`이며 금액을 계산하지 않는다. 그림자 산술은 별도 읽기 전용 경로 `GET /api/policy/shadow`에 있다. 환불 부담 RC1–RC4(RC5는 리셀 해제로 라우팅)와 리셀 해제 RU1–RU3를 `SHADOW_NOT_APPLIED` 모드로만 계산하고, 핀드 FSM에는 적용하지 않는다. 노트가 없으면 `SHADOW_NOT_BOUND`다. 권한은 `projection:read`(관찰자 403), `applied_to_fsm`·`funds_executed`·`policy_adopted`는 항상 거짓이며 `state_digest`는 변하지 않는다. 단일 청구 수익 참여 게시·채권 슬라이스 크기/가격·UC1–UC4 분할도 같은 그림자 경로로만 계산한다. 선행 HTTP 벡터의 `SHADOW_DEFERRED` 행은 재현용이다. 다중 청구 참여는 별도 일회용 장부에서 재생하고 잠정 슬라이스 등록부는 오버레이에서 조회한다(아래 `shadow-refund-resale` 절). `policy_adopted`는 false다. 노트가 없으면 `policy not bound`다. `.pyz`도 빌드 시점 번들 노트의 같은 판정 규칙을 쓴다. 이것은 실행된 배분이 아니고 은행 이동이 아니다. 병합은 JunTae가 한다. 이 노드는 배정 우선순위를 인코딩하므로 스스로 병합하지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:upstream-claims-conformance -->

### upstream-claims-conformance

`scripts/upstream_claims_check.py --execute`는 고정된 FSM 래퍼와 로컬 facade에 대해 클레임 표를 실행한다. 수용 사다리 단계 id는 `upstream-claims`이고 그 단계의 label은 `CLAIM_CONFORMANCE`다. `passed`와 `total`은 그 표의 검사 수다. 인자 없이 실행하면 프로토콜 체크아웃이 없어 `SKIPPED`이며, 그 상태는 통과가 아니다. `--protocol-dir`는 인용된 제목과 문자열만 읽기 전용으로 확인한다. 결과는 SIMULATED다. 실자금을 움직이지 않는다. 이 단계는 프로듀서 프로필 채택이 아니다.

<!-- /handbook-section -->

<!-- handbook-section:underwriting-rules -->

### underwriting-rules

`GET /api/underwrite/{advance_id}?instance_id=&sim_day=&amount=`는 읽기 전용 시뮬레이티드 심사 결정 레코드다. 라벨은 `simulated underwriting record — rule checks only, not an approval`이고 `mode`는 `SIMULATED_UNDERWRITING_RECORD`다. 결정 노트 `docs/decisions/CAPITAL_FINANCIAL_TERMS.md`의 `underwriting_depth`(`EVIDENCE_RULES_V1`)가 정한 여섯 검사 U1–U6을 노트 순서대로 평가한다: 정산 증거 등급, 환불 노출, 차입기초, 집중도 한도, 결정 권한(2인 원칙 임계값), `kyc_executed=false` 기록. 한도·비율·임계값 숫자는 노트에서 읽으며 코드에 복사하지 않는다. `approve`는 여전히 호출자 결정이고 이 레코드는 제안(`proposal`)일 뿐 승인을 막지 않는다. 기존 F04 케이스는 기록된 금액으로, fixture id(예: `sim-refund`)는 `?amount=`를 요구하는 후보 평가로 읽는다. 노트가 없거나 필요 항목이 ADOPTED가 아니면 `NOT_BOUND`이고 숫자 필드를 내지 않는다. 권한은 `projection:read`라 observer는 `403 ROLE_FORBIDDEN`이다. 호출은 receipt·저널·`state_digest`·`operation_count`를 바꾸지 않는다. `underwriting_executed`·`kyc_executed`는 스키마상 const false로 남는다. 이것은 실제 심사·KYC·승인이 아니다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:observability-metrics -->

### observability-metrics

`GET /api/metrics`와 `GET /api/health`는 이 프로세스 안의 관측 값이다. `mode`는 `LOCAL_OBSERVABILITY`이고 metrics의 `label`은 `SIMULATED`이다. 외부 exporter, tracing, network sink, alerting은 `NOT_BOUND`다. `funds_executed`는 false다. 권한 `metrics:read`는 organizer와 auditor만 가진다. observer는 metrics에서 `403 ROLE_FORBIDDEN`이다. `health:read`는 organizer, auditor, observer가 가진다. observer의 health는 `200`이고 본문은 `status`, `uptime_seconds`, `workspace_status`, `mode`뿐이다. agent는 두 권한 모두 없다.

카운터는 프로세스 메모리에만 있다. 프로세스가 끝나면 0부터 다시 센다. idempotency fingerprint, `state_digest`, `operation_count`, workspace payload, export manifest 섹션에 들어가지 않는다. metrics와 health를 읽어도 장부는 바뀌지 않는다. metrics 응답은 그 요청 자신을 세지 않는다. 다음 조회부터 직전 조회가 보인다.

| 이름 | 이 프로세스에서 의미하는 것 | 증명하지 않는 것 |
|---|---|---|
| `counters.commands.{op}.ACCEPTED` / `REJECTED` | 반환된 receipt의 op와 outcome. 미지원 명령은 receipt 없이 HTTP 400을 반환해도 `other.REJECTED`에 센다. | 저널의 서로 다른 명령 수, 내구성, 정확성, 실자금. transport duplicate도 반환될 때마다 다시 센다. 저장 후 파일 쓰기가 503이면 명령 outcome으로 세지 않는다. |
| `counters.overlay_commands.{op}.{outcome}` | 오버레이 서비스가 받은 시도당 한 건. 신규 저장 `NEW_SUCCESS`, 기존 receipt 반환 `REPLAY`, idempotency 충돌 `CONFLICT`, 시뮬레이션 용량 초과 `CAPACITY`, 저장 예외 `PERSISTENCE_FAILURE`, 그 외 실패 `REFUSAL`. | 서비스에 도달하지 못한 JSON 파싱·권한 오류는 HTTP 카운터에서 확인한다. |
| `counters.rejections.{code}` | receipt에 담긴 도메인 거절 코드와 HTTP `ApiError` 코드. 코드 모양이 아니면 `other`. | 거절이 옳다는 것, 감사 로그, 금융 증거. |
| `counters.operation_lookups.KNOWN` / `UNKNOWN` | `GET /api/operations/…`가 영수증을 찾았는지. | 재시도 허가. UNKNOWN은 retry를 허가하지 않는다. |
| `counters.http_requests.{route}.{2xx\|4xx\|5xx}` | 응답을 보낸 뒤의 HTTP 상태 계급. 경로 라벨은 등록된 dispatch이거나 `other`. | 원인 분석, SLO, 추적. 등록되지 않은 경로의 원문은 라벨이 되지 않는다. |
| `counters.event_log` | `--event-log FILE`이 켜졌는지, 쓴 줄 수, 열기·쓰기 `OSError` 수, 크기 한도로 버린 줄 수, `max_bytes`(1048576). | 전달 보장, 외부 수집, 감사 보관. |
| `latency_ms.{route}` | 고정 밀리초 버킷 `le_5`, `le_25`, `le_100`, `le_500`, `le_2500`, `gt_2500`와 `count`, `max_ms`. 한 요청은 한 버킷만 증가하고 `count`는 그 합이다. | 백분위 SLO, 용량 계획, 분산 추적. |
| `uptime_seconds` | 이 프로세스의 observability 객체가 살아 있는 초. | 호스트 가동 시간, 무중단. |
| `workspace.status`와 health의 `workspace_status` | 로컬 작업공간 상태. `ACTIVE`가 아니면 health는 `degraded`다. path는 넣지 않는다. | 파일 무결성 그 자체. 그 판단은 기존 workspace 코드가 한다. |

`advance_day`에 상각 지시를 넣어도 시계 명령 한 건으로 센다. 원금이 포함된 `post_repayment`도 오버레이 명령 한 건이며, 여기서 파생된 F04 receipt는 `counters.commands`를 증가시키지 않는다. 생성할 오버레이 항목 ID가 이미 있으면 `409 IDEMPOTENCY_CONFLICT`로 응답하고 `CONFLICT`를 센다. 저장 중 임시 파일 삭제까지 실패하면 첫 저장 실패를 기준으로 `PERSISTENCE_FAILURE`를 센다. 이미 degraded 상태에 들어간 작업공간에 다시 보내면 `REFUSAL`이다. 사례 ID, 금액, 토큰, 승인 라벨, 본문은 오버레이 카운터에 담지 않는다.

예를 들어 시계를 한 번 전진시키고 같은 요청을 재전송하면 `advance_day.NEW_SUCCESS`와 `advance_day.REPLAY`가 각각 1이다. 같은 파일 작업공간을 열어 서버를 재시작하면 모두 0이다. 새 instance ID와 로컬 토큰으로 같은 명령을 보내면 `REPLAY`만 1이 된다.

`--event-log FILE`은 옵트인 JSONL이다. 한 줄의 키는 정확히 `time`, `route`, `status`, `code`, `operation_id`다. 본문, 인자, 토큰은 쓰지 않는다. `time`은 UTC ISO-8601이다. HTTP 200인 거절 receipt의 `code`는 null이다. 도메인 코드는 `counters.rejections`에만 있다. 다음 줄이 `max_bytes`를 넘으면 그 줄을 쓰지 않고 `dropped`를 올린다. 경로를 열거나 쓸 수 없어도 명령은 실패하지 않고 `errors`가 증가한다. 부모 디렉터리를 만들지 않는다. 이 파일은 감사 증거도 금융 증거도 아니다.

이 카운터는 정확성, 내구성, 자금 이동, 신원, SLO를 증명하지 않는다. 외부로 내보내지 않는다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:decision-status-surface -->

### decision-status-surface

`GET /api/decisions`는 `docs/decisions/`의 `capital-decision-v1` 블록을 기계가 읽을 수 있게 요약한다. 라벨은 `simulated decision index — local note summary, not an adoption`이고 `mode`는 `READ_ONLY_DECISION_INDEX`다. `rows`는 노트마다 한 줄이다. 각 줄은 `note`, `decision_id`, `status`, `provisional`, `version`, 항목별 상태 지도 `entries`를 가진다. `status`는 노트 블록의 상태이거나 검사기가 보고한 `INVALID`(블록이 틀림)와 `PENDING`(커버리지가 가리키는데 파일이 없음)이다. `provisional`과 `version`은 블록에 있는 값만 보이고 없으면 null이다. 현재 계정·세무 노트와 바인딩 노트에는 버전 필드가 없으므로 `version`이 null이다. `entries` 값은 `ADOPTED`, `UNDETERMINED`, `DEFERRED`, `NOT_ADOPTED` 중 하나다. `DEFERRED`와 `NOT_ADOPTED`는 연결 완료가 아니다. 금리·수수료·한도 같은 값은 응답에 복사하지 않는다.

파싱은 `python3 scripts/decision_ledger.py`와 같은 코드를 쓴다. 그 스크립트의 출력은 바뀌지 않는다. 권한은 `reference:read`라 organizer, auditor, observer가 읽고 agent는 `403 ROLE_FORBIDDEN`이다. 호출은 receipt·저널·`state_digest`·`operation_count`를 바꾸지 않는다.

인덱스 입력을 읽지 못하면 `status=NOT_BOUND`, `reason=decision notes not bound`, `rows=[]`다. 금융 조건 anchor가 없거나 무효이면 본문은 `NOT_BOUND`지만 읽을 수 있는 행은 남는다. expected 파일 누락은 `PENDING`과 `NONE`/null, 읽을 수 있는 무효 노트는 `INVALID`와 실제 출처·해시를 보존한다. 정상 `.pyz`는 번들 노트로 `BOUND`다.

`GET /api/readiness`의 `financial-contracts` 차단 사유 중 금융 조건 노트를 인용하는 줄은 이제 이 노트 행에서 만든다. 형식은 `<status> per <note> (<version>)`이고, 예를 들면 `PROVISIONAL_PRODUCT_DECISION per docs/decisions/CAPITAL_FINANCIAL_TERMS.md (CAPITAL-TERMS-V1)`다. 노트를 읽을 수 없으면 `NOT_BOUND per docs/decisions/CAPITAL_FINANCIAL_TERMS.md`다. 그룹 상태 `DECISION_REQUIRED`와 `policy_adopted=false`는 그대로다. 이 줄이 바뀌면 [수용 점검표](ACCEPTANCE_KO.md)의 생성 블록도 `python3 scripts/not_bound_checklist.py --write`로 다시 쓴다. 이 응답은 채택이 아니고 청약이 아니며 실자금과 무관하다. 법무·세무 항목은 전문가 검토 전까지 작업 가정이다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:auth-matrix-freeze -->

### auth-matrix-freeze

등록된 모든 경로를 organizer, auditor, observer, agent와 토큰 없는 호출자로 나눠 허용·거절을 `tests/auth_matrix.json`에 고정했다. 이 노드는 표와 검사만 추가한다. 경로, 권한, 역할은 바뀌지 않았고 새 권한도 IdP도 없다. 위 `## 역할`의 요약 표는 그대로 두며, 두 표가 다르면 아래 생성 표가 맞다. 아래 표는 루프백 서버로 칸마다 확인한 값이다. 이 표는 합성 역할의 자리표시자이며 권한 정책이 아니다. 신원과 인증은 계속 `NOT_BOUND`다.

<!-- generated:auth-matrix begin -->
이 블록은 `tests/auth_matrix.json`(`KIX_CAPITAL_AUTH_MATRIX_V1`)에서 `python3 scripts/auth_matrix.py --write`가 만든다. 손으로 고치지 않는다. 라벨은 `SIMULATED`이고 역할 출처는 `SYNTHETIC_LOCAL_ROLE`다. 신원과 인증은 `NOT_BOUND`이며 이 표는 권한 정책이 아니라 합성 자리표시자다. `python3 -m unittest tests.test_auth_matrix`가 모든 칸을 루프백 서버에 실제로 보내 확인한다.

`허용`은 그 역할이 권한을 가진다는 뜻이고 `거절`은 `403 ROLE_FORBIDDEN`이다. `no-token`은 `X-Capital-Token`이 없는 호출자다. GET은 기본 `organizer`로 처리돼 그 열과 같고, 일반 POST는 `403 LOCAL_TOKEN_REQUIRED`(`토큰 필요`)다. `query_case` 실패는 항상 `200 CASE_BRIEF_UNAVAILABLE`이며 별도 fixture grant가 필요하다. 정적 파일(`/`, `/app.js`, `/style.css`)은 인증 전에 응답해 권한이 없다.

| 권한 | organizer | auditor | observer | agent | no-token | 경로 |
|---|---|---|---|---|---|---|
| `command:submit` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` |
| `command:offer` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `offer`) |
| `command:approve` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `approve`) |
| `command:reject` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `reject`) |
| `command:cancel` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `cancel`) |
| `command:bind_settlement` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `bind_settlement`) |
| `command:draw` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `draw`) |
| `command:repay` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `repay`) |
| `command:close` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `close`) |
| `command:default` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `default`) |
| `command:reconcile` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/commands` (op `reconcile`) |
| `state:read` | 허용 | 허용 | 허용 | 거절 | 허용 | `GET /api/state` |
| `reference:read` | 허용 | 허용 | 허용 | 거절 | 허용 | `GET /api/permissions`, `GET /api/scenarios[/…]`, `GET /api/readiness`, `GET /api/decisions` |
| `projection:read` | 허용 | 허용 | 거절 | 거절 | 허용 | `GET /api/evidence`, `GET /api/projection`, `GET /api/terms[/…]`, `GET /api/overlay`, `GET /api/overlay/slices`, `GET /api/portfolio/snapshot`, `GET /api/risk`, `GET /api/risk/shared-caps`, `GET /api/risk/covenants`, `GET /api/risk/scenarios[/…]`, `GET /api/policy[/…]`, `GET /api/preview/…`, `GET /api/underwrite/…`, `GET /api/cases/…`, `GET /api/read/…` |
| `receipt:read` | 허용 | 허용 | 허용 | 거절 | 허용 | `GET /api/operations/…` |
| `export:read` | 허용 | 허용 | 거절 | 거절 | 허용 | `GET /api/export`, `GET /api/export/manifest`, `GET /api/export/facts`, `GET /api/export/facts/schema` |
| `reconciliation:read` | 허용 | 허용 | 거절 | 거절 | 허용 | `GET /api/reconciliation` |
| `statement:read` | 허용 | 허용 | 거절 | 거절 | 허용 | `GET /api/statement` |
| `metrics:read` | 허용 | 허용 | 거절 | 거절 | 허용 | `GET /api/metrics` |
| `health:read` | 허용 | 허용 | 허용 | 거절 | 허용 | `GET /api/health` |
| `session:bind` | 허용 | 허용 | 허용 | 거절 | 토큰 필요 | `POST /api/session` |
| `overlay:command` | 허용 | 거절 | 거절 | 거절 | 토큰 필요 | `POST /api/overlay/commands` |
| `agent:query_grant` | 거절 | 거절 | 거절 | 허용 | 토큰 필요 | `POST /api/agent/query_grant` |
| `agent:query_subject` | 거절 | 거절 | 거절 | 허용 | 토큰 필요 | `POST /api/agent/query_subject` |
| `agent:query_case` | 거절 | 거절 | 거절 | 허용 | 토큰 필요 | `POST /api/agent/query_case` |
| `agent:propose_action` | 거절 | 거절 | 거절 | 허용 | 토큰 필요 | `POST /api/agent/propose_action`, `POST /api/agent/execute` |
| `agent:withdraw_proposal` | 거절 | 거절 | 거절 | 허용 | 토큰 필요 | `POST /api/agent/withdraw_proposal` |
| `agent:propose_grant_change` | 거절 | 거절 | 거절 | 허용 | 토큰 필요 | `POST /api/agent/propose_grant_change` |

권한 표 밖에서 표가 고정한 오류 코드는 다음과 같다.

| 코드 | 뜻 |
|---|---|
| `ROLE_FORBIDDEN` | 토큰의 역할에 그 권한이 없다. |
| `LOCAL_TOKEN_REQUIRED` | 토큰이 없거나 알 수 없다. 모든 POST는 먼저 토큰을 본다. |
| `EXECUTE_AUTHORITY_DISABLED` | agent 레인이 EXECUTE를 거절한다. 게이트는 통과했다. |
| `INVALID_ARGUMENTS` | 게이트를 통과한 뒤 인자 검사에서 쓰기 전에 거절됐다. |
| `RECOVERY_AGENT_FORBIDDEN` | 부도·회수·상각은 사람 운영자 전용이다. |
| `NOT_FOUND` | 등록되지 않은 (메서드, 경로)다. 기본 거절이다. |
| `ROLE_MISMATCH` | `X-Capital-Role`이 토큰의 역할과 다르다. 헤더로 역할을 바꿀 수 없다. |
| `SESSION_REQUIRED` | 토큰 없이 organizer가 아닌 역할을 주장했다. 먼저 `POST /api/session`이 필요하다. |
| `ROLE_UNKNOWN` | `X-Capital-Role`이 알 수 없거나 중복된 역할이다. |
| `EXTENSION_AGENT_FORBIDDEN` | 만기 연장은 사람 운영자 전용이다. |
| `SLICE_AGENT_FORBIDDEN` | 슬라이스 레지스트리 게시 작업은 사람 운영자 전용이다. |
<!-- generated:auth-matrix end -->

경로나 권한을 바꾸면 `python3 scripts/auth_matrix.py --write`로 표와 두 문서의 생성 블록을 다시 쓴다. 그 전에는 `python3 -m unittest discover -s tests`가 실패한다. 표만 검사하려면 `python3 scripts/auth_matrix.py --check`를 쓴다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:retention-slots-sync -->

### retention-slots-sync

`GET /api/export/manifest`의 `retention_policy`가 `NOT_BOUND` 상수에서 다섯 이름 있는 빈 칸으로 바뀌었다. 칸과 주인은 upstream RETENTION_PERIODS_PROPOSAL R1(kix-protocol PR #139 `6e54e723`, 사용자 병합)의 네 칸과 `docs/decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md`의 `CAPITAL-RETENTION-PRIVACY-V1`이 더한 세무·회계 칸이다.

| 칸 | owner | status |
|---|---|---|
| `legal_dispute_hold` | legal/privacy counsel designated by JunTae | `UNDETERMINED` |
| `business_reconciliation` | Toss contract/technical | `UNDETERMINED` |
| `retry_support` | Astra | `DECISION_REQUIRED` |
| `memory_residency` | Astra | `DECISION_REQUIRED` |
| `tax_accounting_records` | accountant and tax adviser designated by JunTae | `UNDETERMINED` |

각 칸은 `{owner, status}` 두 필드뿐이다. 기간·상한 숫자는 어디에도 없다 — `memory_residency`의 `{count, bytes, age}` 상한은 노트에 prose로만 있고 manifest에는 `DECISION_REQUIRED` 하나로 눌린다. `MAX_OPERATIONS 500`은 데모 용량 상한이지 보존 값이 아니다. `not_bound` 목록에는 `retention_policy` 행이 그대로 남아 기간과 상한 값이 정해지지 않았음을 말한다. 삭제·축출·타이머 코드는 없다 — 시뮬레이션은 `RETAIN_ALL_NO_AUTOMATIC_DELETION`이고, 열린 법정·분쟁 보류가 다른 칸의 삭제를 막는다는 규칙은 노트의 문장이지 이 코드의 동작이 아니다.

`python3 -m capital.verify FILE`는 섹션 해시·content digest·서명만 검사하므로 새 manifest도 그대로 검증된다. `retention_policy`는 `content_digest`에 들어가므로 구조를 바꾸면 `python3 scripts/seed_demo.py --update-golden`으로 golden을, `python3 scripts/manifest_vectors.py --write`로 `tests/vectors/manifest/`를 다시 쓴다. golden diff는 `content_digest` 한 줄만 달라야 한다. `capital/contract/facade-v1.json`은 다섯 칸을 `additionalProperties: false`로 고정하고 status를 칸별 `const`로 잠근다. 값을 채우는 것은 `k-stage5-durable-tx` 저장이 생기고 주인들이 답한 뒤다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:delegation-claims-conformance -->

### delegation-claims-conformance

`tests/agent_claims.json`(`KIX_CAPITAL_AGENT_CLAIMS_V1`, 66행)은 시뮬레이티드 agent 레인을 kix-protocol `e2a029d8ac3af7575888dac22fc4bf173ebec232`의 초안 `docs/contracts/AI_DELEGATION_AUTHORITY.md`에 비춰 고정한 클레임 표다. `python3 scripts/agent_claims_check.py --execute`가 `CLAIM_CONFORMANCE passed=66 total=66 failed=0`을 낸다. 위 `upstream-claims-conformance` 절의 "그 표의 검사 수"는 표가 하나였을 때의 문장이며 고치지 않는다. 지금 값은 이 절이 말한다.

수용 사다리의 `upstream-claims` 단계는 이제 명령을 둘 실행한다. 첫째가 `scripts/upstream_claims_check.py --execute`(`tests/upstream_claims.json`, 87행)이고 둘째가 `scripts/agent_claims_check.py --execute`(66행)다. 단계가 보고하는 `passed`와 `total`은 두 표의 `CLAIM_CONFORMANCE` 줄을 합한 값이다. 87+66=153이고 label은 그대로 `CLAIM_CONFORMANCE`다. 첫 명령이 0이 아닌 코드로 끝나면 둘째는 실행하지 않고, 둘째가 0이 아니어도 그 단계는 `failed`다.

인자 없이 실행하면(`--execute`도 `--protocol-dir`도 없을 때) 두 스크립트 모두 `SKIPPED`를 찍고 종료 코드 0으로 끝난다. 그 상태는 통과가 아니고 성공 개수도 없다. `--protocol-dir`는 초안의 제목과 인용 문자열만 읽기 전용으로 확인하며 `CLAIM_DRIFT verified=N total=N`을 낸다.

표 안의 두 이름은 어댑터 매핑이다. `HUMAN_PENDING`은 초안의 `PROPOSED` 메모 단계를 가리키는 Capital 레인의 라벨이고, 저장된 메모는 `effects_executed` false로 남는다. `EXECUTE_AUTHORITY_DISABLED`(403)는 초안의 항상 실패하는 `attempt_execution`(`DELEGATED_EXECUTION_DISABLED`)에 대응하는 레인의 거절이다. 초안의 `PROPOSED`/`HUMAN_APPROVED` 결정 흐름에는 레인 쪽 짝이 없다. 업스트림 `ai_delegation_mock.py`는 vendor하지 않았고 읽기 전용 참조로만 남는다. 결과는 SIMULATED이고 실자금을 움직이지 않는다. 이 단계는 SEMANTIC_CONFORMANCE도 프로듀서 프로필 채택도 아니다. 인증, EXECUTE, ActionPermit은 바뀌지 않았다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:asset-spec-krw -->

### asset-spec-krw

Capital이 선언하는 자산은 하나다. `capital/assets.py`의 AssetSpec `{namespace: "fiat", reference: "KRW", decimals: 0, max_atoms: 1000000000000}`이다. `max_atoms`는 고정된 FSM의 `MONEY_MAX` fixture 상한이지 registry 한도가 아니다. 이 선언은 `docs/decisions/CAPITAL_UPSTREAM_BINDING.md` 3.6절의 `PROVISIONAL` 항목이다. 자산 registry는 `DEFERRED`, FX와 자산 간 합산은 `NOT_ADOPTED`이며 둘째 자산은 어디서도 받지 않는다. 금액은 이 한 자산의 정수로 남는다.

선언은 `GET /api/state`의 `assets`(항목이 정확히 하나인 배열)와 export manifest의 `source_pin`에서 읽는다. organizer, auditor, observer가 읽는 값은 같고(agent는 GET이 모두 거절이다) 읽어도 장부는 바뀌지 않는다.

`POST /api/commands`의 `asset`은 선택 필드다. 있으면 선언된 AssetSpec과 모든 필드와 그 자료형까지 같아야 한다. 문자열 `"KRW"`, 정수 자리의 float나 bool, 키가 더하거나 모자란 객체는 모두 틀린 값이다. 틀리면 `400 ASSET_MISMATCH`다. 이 검사는 역할 검사와 `SESSION_CHANGED` 뒤, idempotency 조회 앞에서 한다. 그래서 권한 없는 역할은 이 검증으로 아무것도 알 수 없다. 거절된 요청은 저널 항목도 receipt도 idempotency 기록도 남기지 않는다. `GET /api/operations/{operation_id}`는 계속 `UNKNOWN`이고 `state_digest`와 `operation_count`는 그대로이며 그 operation id는 아직 비어 있다. 이미 받아들여진 operation id에 틀린 `asset`을 실어 다시 보내도 `400 ASSET_MISMATCH`일 뿐 저장된 receipt를 돌려주지도 바꾸지도 않는다. 선언된 값을 실은 요청은 `asset` 없는 요청과 똑같이 처리되고, `asset`은 receipt나 idempotency fingerprint에 들어가지 않는다. 같은 operation id에 다른 인자를 보내면 `asset`이 있어도 `IDEMPOTENCY_CONFLICT`다.

이것은 통화 지원이 아니다. 둘째 자산, 환산, u128 금액은 `NOT_BOUND`다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:manifest-verifier-vectors -->

### manifest-verifier-vectors

`python3 -m capital.verify FILE [--key-file KEY]`가 오프라인 manifest 검증기다. `tests/vectors/manifest/`는 그 검증기가 변조를 잡는지 보는 SIMULATED 변조 코퍼스다. 같은 `seed_demo` 이야기를 파일 작업공간에 고정 instance id `manifest-vectors`로 다시 돌려 만들어서 실행마다 같은 바이트가 나온다.

| 파일 | 만든 방법 | 기대하는 결과 |
|---|---|---|
| `unsigned.json` | 서명 없는 깨끗한 manifest | `ok` true, signature `NOT_BOUND` |
| `dev-hmac.json` | 같은 장부를 `DEV_HMAC_SHA256`으로 서명 | `ok` true, signature `VERIFIED_DEV_ONLY_INTEGRITY` (키 필요) |
| `section-<id>.json` | 그 섹션 본문의 한 바이트를 뒤집음. 섹션은 `journal`, `receipts`, `projection`, `reconciliation`, `statement`, `fixtures`, `source_pin` 일곱 개 | `SECTION_HASH_MISMATCH:<id>` |
| `content-digest.json` | `content_digest`의 16진 한 글자를 뒤집음 | `CONTENT_DIGEST_MISMATCH` |
| `signature.json` | HMAC 값의 16진 한 글자를 뒤집음 | `SIGNATURE_MISMATCH` (키 필요) |
| `malformed.json` | 서명된 manifest를 문서 중간에서 자름 | `MANIFEST_UNREADABLE` |

`tests/vectors/export-dev.key`는 `dev-hmac.json`과 `signature.json`을 위한 고정 합성 DEV_ONLY 키로, 시험 재료이지 자격 증명이 아니고 다른 곳에 쓰지 않는다. git에서는 모드 0644로 저장되는데 검증기는 모드 0600인 키 파일만 읽는다. 그대로 `--key-file`에 주면 `SIGNATURE_KEY_MODE`다. 임시 위치에 복사한 뒤 `chmod 0600`을 하고 그 사본을 넘긴다. 통과하면 종료 코드 0, 거절이면 1이다.

`python3 scripts/manifest_vectors.py --check`는 메모리에서 코퍼스를 다시 만들어 바이트를 비교하고, 다르거나 빠졌거나 `manifest/` 아래에 예상 밖 파일이 있으면 1로 끝난다. `--write`는 파일을 다시 쓰고 나머지 `manifest/*.json`을 지운다. manifest 구조를 바꾸면 `python3 scripts/seed_demo.py --update-golden`과 함께 `--write`가 필요하다. 공유 HMAC은 무결성만 확인하고 인증이 아니다. 이것은 stage7 인증 export가 아니고 새 서명 방식도 아니다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:finance-vector-pack -->

### finance-vector-pack

`tests/vectors/finance_vectors.json`(`KIX_CAPITAL_FINANCE_VECTORS_V1`)은 결정적 입력 벡터 묶음이다. `label`은 `SIMULATED`, `vector_role`은 `INPUT_VECTOR_CANDIDATE`다. `docs/decisions/CAPITAL_UPSTREAM_BINDING.md`의 `stage6_finance_candidates`(DEFERRED)가 말하는 대로, Capital이 두 번째 원장을 만들지 않고 로컬 산출물을 여덟 `FINANCE_PENDING_NODES` 후보의 입력 벡터 후보로 내놓는다. 파일은 고정 instance `finance-vectors`로 만들지만 instance id는 담지 않는다. 시계, 무작위 값, 경로도 없다.

| 묶음 | 후보 | 담는 것 |
|---|---|---|
| `scenario_obligations` | `fin-multi-payee-refund-proof` | F01–F03 시나리오 9개, 35 단계의 payee별 의무 값과 현금·환불 합계. 정책은 고르지 않는다. |
| `f04_command_outcomes` | `fin-ledger-contract` | `seed_demo` 명령 22개의 outcome·오류·phase·`state_digest`와 받아들여진 저널 항목 21개 |
| `journal_projection_digests` | `fin-double-entry-projection` | 저널 prefix마다 복원한 `state_digest`와 `SIMULATION_FIXED_V1` 항목·계정·read-model digest, 차변·대변 합계 |
| `seed_reconciliation` | `fin-observation-reconciliation` | 고정 instance seed 장부의 대사 검사 여섯 개 보고서와 발급된 적 없는 operation id 하나 |
| `statement_and_previews` | `fin-credit-exposure-reconciliation` | 다섯 범주 명세서와 모든 케이스의 읽기 전용 draw preview |
| `manifest_section_digests` | `fin-consistent-accounting-export` | manifest v2 섹션 sha256과 `content_digest` |
| `facade_read_model` | `fin-catalogue-read-model` | `capital/contract/facade-v1.json`의 모든 GET 경로 응답 정의 digest |

여덟 번째 그룹 `closeout_digest` → `fin-finance-closeout`은 커밋된 클로즈아웃 다이제스트 `tests/vectors/closeout_digest.json`을 그대로 내장한다. 그 원천 `build/acceptance-evidence.json`은 실행마다 달라지고 커밋하지 않는 파일이라 직접은 고정할 수 없고, 결정론적 부분집합만 다이제스트로 고정한다(아래 `closeout-evidence-vector` 절). 후보 색인은 여덟 행 모두 `vectors`가 null이 아니고 `reason`이 null이다.

`python3 scripts/finance_vectors.py --check`는 메모리에서 다시 만들어 파일과 비교하고, 다르거나 파일이 없으면 1로 끝난다. 통과는 고정된 로컬 코드가 아직 이 바이트를 만든다는 말뿐이다. 투영, 계정과목, 회계 정책을 바꾸지 않는다. 원본 산출물이 바뀌어 검사가 실패하면 `--write`로 다시 쓴다. 파일은 `semantic_conformance` false, `funds_executed` false, `upstream_nodes_completed` 빈 목록을 스스로 적는다. SEMANTIC_CONFORMANCE가 아니고 어떤 업스트림 노드도 끝내지 않으며 회계·정산 정책을 채택하지 않는다. 후보가 이 벡터를 쓰려면 그 후보 자신의 업스트림 완료 증거가 있어야 한다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:setoff-proposal-quote -->

### setoff-proposal-quote

`GET /api/terms/{advance_id}/setoff`는 읽기 전용 상계·회수 제안 견적이다. 라벨은 `simulated overlay — not vendor FSM arithmetic, not an offer`이고 `mode`는 `SIMULATED_OVERLAY`다. 결정 노트 `docs/decisions/CAPITAL_FINANCIAL_TERMS.md`의 ADOPTED `collateral_execution` 1차 단계(`SETOFF_AGAINST_BENEFICIARY_SETTLEMENT_DISTRIBUTION`)를 그 advance가 결합한 불변 정산 조회에 적용한다. 수익자 매핑 수취인 줄 가운데 결정 노트 `docs/decisions/CAPITAL_SETTLEMENT_POLICY.md`의 CAPITAL-ALLOC-V1 클래스 표에서 상대방 수익(COUNTERPARTY_PROCEEDS) 클래스인 줄만 세고, `setoff_amount`는 `min(outstanding_exposure, 그 줄들의 배정 현금 − recovery_due)`다. 회수 의무 아래의 현금은 세지 않고 배정이 없으면 `ALLOCATION_NOT_OBSERVED`로 0을 보고하며 현금을 지어내지 않는다. `allocation` 절은 노트의 `repayment_allocation_order`(DEFAULT_INTEREST → INTEREST → PRINCIPAL)로 나누고 `fsm_repay`는 원금 몫만 들거나 null이다. `route`는 DRAWN이면 `FSM_REPAY`, DEFAULTED이면 `OVERLAY_RECOVERY_LEDGER`, 그 외는 `NOT_APPLICABLE`이고 `post_default`는 `OVERLAY_RECOVERY_LEDGER_NOT_IN_SCOPE`다. 집행 권한은 노트의 사람 2인(`HUMAN_OPERATOR_TWO_PERSON; AI proposes only`)에 머물고 채택된 1차 단계가 상계가 아니거나 권한이 사람이 아니면 견적은 숫자를 내지 않는다. 권한은 `projection:read`(organizer·auditor)이고 observer는 `403 ROLE_FORBIDDEN`이다. 노트가 없거나 필요한 항목이 ADOPTED가 아니면 숫자 없이 `terms not bound`다. `.pyz`도 빌드 시점 번들 노트의 같은 판정 규칙을 쓴다. `proposal_only`는 true이고 `applied`는 false이며 receipt·예약·저널·`state_digest`·`operation_count`는 바뀌지 않는다. 이것은 제안일 뿐이며 집행이 아니고 청약이 아니고 고정 FSM을 부르지 않는다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:terms-portfolio-rollup -->

### terms-portfolio-rollup

`GET /api/terms/portfolio`는 읽기 전용 포트폴리오 조건 롤업이다. 라벨은 `simulated overlay — not vendor FSM arithmetic, not an offer`이고 `mode`는 `SIMULATED_OVERLAY`다. 리터럴 `/api/terms/portfolio`는 `{advance_id}` 패턴보다 먼저 매치되고, 알 수 없는 advance id는 여전히 `404 UNKNOWN_ADVANCE`다. 평가된 각 줄은 등급·가정 인출일 출처(`draw_day_source`, `QUERY_PARAMETER` 또는 `DEFAULT`)·기간·만기일·만기 경과일·계약/연체 이자(정확한 유리수, 줄마다 1원 내림)·연환산 총비용 bps(유리수 문자열)·`cap_check`(PASS/FAIL)를 담고, 상한은 실행 시 노트의 `interest_rate.all_in_cost_cap_bps_annual`에서 읽는다. 코드에 옮기지 않는다. `cap` 절은 그 값과 `fees.policy`·`fee_schedule_version`을 함께 인용한다. 저널에는 노출별 시계가 없어 모든 줄이 질의의 가정 `draw_day`를 공유한다. 합계 줄은 유리수를 먼저 더하고 한 번만 내리며 `cap_check`는 하나라도 FAIL이면 FAIL, 평가된 줄이 없으면 NOT_APPLICABLE이다. 티어·원금을 정할 수 없거나 필요한 항목이 ADOPTED가 아닌 줄은 숫자 없이 `NOT_APPLICABLE`/`NOT_BOUND`만 담는다. 노트가 없거나 쓸 수 없으면 `rows` 없이 `terms not bound`이고 숫자가 없다. `.pyz`도 빌드 시점 번들 노트의 같은 판정 규칙을 쓴다. 상한 FAIL은 상한을 낮춘 임시 합성 노트(`--terms-note`)로만 재현하며 커밋된 노트는 바꾸지 않는다. 권한은 `projection:read`(organizer·auditor)이고 observer는 `403 ROLE_FORBIDDEN`이다. receipt·예약·저널·`state_digest`·`operation_count`는 바뀌지 않는다. 이 롤업은 노출 버킷·집중도 한도·준비금·환불 충격 스트레스를 계산하지 않는다. 그것들은 `GET /api/risk`와 아래 `portfolio-risk-analytics` 절이 다룬다. 이것은 청약도 심사도 아니고 벤더 FSM 산술도 아니다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:portfolio-risk-analytics -->

### portfolio-risk-analytics

`GET /api/risk`는 읽기 전용 포트폴리오 위험 분석이다. 라벨은 `SIMULATED portfolio risk analytics — read-only, not a credit decision, not an accounting policy`이고 `mode`는 `SIMULATED_RISK_ANALYTICS`, 권한은 `projection:read`라 observer·agent는 `403 ROLE_FORBIDDEN`이다. 수락된 저널, 오버레이 시계 `sim_day`, `CAPITAL-TERMS-V1` 노트를 정수 나눗셈으로만 접으며 영수증·저널·오버레이 항목을 쓰지 않는다. 등급별 노출, 만기 버킷(표준 만기까지 남은 일수 0-30, 31-60, 61-90, >90; 만기일 당일과 연체 노출은 0-30), 연체 경과(`NOT_DUE`, 만기 후 1-30, 31-60, 61-90, >90일, `DEFAULTED`)의 합은 총 미상환과 같고 `reconciliation`이 로컬 투영의 advance 미상환과 맞춘다. 집중도는 수익자(`beneficiary_role`)별 정수 permille HHI와 `underwriting_depth` U4 세 한도(단일 건, 수익자 합계, 포트폴리오)에 대한 사용률(permille)이다. 준비금 요구액은 노트 `reserve.provision_bps_of_outstanding` 표(현재 150/500/2500/10000 bps)를 건별로 적용해 `floor(미상환 × bps / 10000)`을 더한 값이며 회계 정책이 아니고 `applied`는 false다. 스트레스는 마진 조건이 있는 `DRAWN` 건의 `eligible_face`를 고정 정수 충격 `[500, 1000, 2500, 5000]` bps만큼 줄여 다시 재고, 충격이 클수록 마진콜 건수는 줄지 않는다. 이 마진콜은 가정이며 오버레이에 기록되지 않는다. 표준 만기는 60일이며 연장한 건은 기록된 새 만기로 버킷을 계산한다. 마진 가속 후의 만기 재기준은 이 패널의 만기 버킷에 반영하지 않는다. 연체이자·상각일을 가속 만기로 다시 잡는 재기준은 `docs/decisions/CAPITAL_DEFAULT_RECOVERY.md`(`acceleration_interest_rebase`)의 잠정 제품 결정(PROVISIONAL)대로 `overlay-recovery-writeoff`가 구현했고 가속 건은 `interest_rebased` true다. 노트가 없으면 `NOT_BOUND`이고 숫자가 없다. 브라우저 패널 `#risk`는 `textContent`만 쓴다. 확률 모형, 부동소수점, 외부 데이터, 회계 채택은 범위 밖이다.

<!-- /handbook-section -->

<!-- handbook-section:cashflow-forecast -->

### cashflow-forecast

`GET /api/terms/portfolio/forecast`는 읽기 전용 현금 사다리 예측이다. 라벨은 `SIMULATED cash forecast — read-only ladder, not a payment schedule, not funds movement`이고 `mode`는 `SIMULATED_CASH_FORECAST`, 권한은 `projection:read`라 observer·agent는 `403 ROLE_FORBIDDEN`이다. 오버레이 원장의 `sim_day`·건별 `draw_day`와 `CAPITAL-TERMS-V1`을 접어, 인출된 건마다 세 레그를 낸다: `expected_settlement_cash_day`의 `SETTLEMENT_CASH_IN`(미상환 원금, 가정 `SETTLEMENT_ARRIVES_IN_FULL_ON_EXPECTED_DAY`; 인자가 없으면 `day`/`bucket`이 null이고 상태는 `EXPECTED_DAY_NOT_PROVIDED`), 만기일의 `CONTRACT_INTEREST`(ACT/365 단리 정확 유리수, 가정 `NO_DEFAULT_CONTRACTUAL_SCHEDULE`), 만기일의 `PRINCIPAL`(가정 `NO_PREPAYMENT_BEYOND_RECORDED_ENTRIES`). 연장 기록이 없는 건에 정산일을 주면 기간은 노트의 settlement-linked 클램프(`term_source` `settlement_linked`)를 따른다. 버킷은 sim_day 이후 0-7/8-30/31-60/61-90/91+일이고 과거 날짜는 0-7에 놓인다. 버킷마다 성분별 유리수 합(`settlement_exact`, `repayment_exact`, `expected_exact`)과 한 번만 내린 `expected_cash_krw`를 담는다 — 레그별 내림이 아니다. `reconciliation.matched`는 상환 레그가 미상환 원금+만기 계약 이자와 정확히 같을 때만 true이고, `posted_accrued_interest_krw`는 오버레이 계상 메모를 참고로만 보여 준다. 미상환 0이거나 티어가 없는 건은 숫자 없이 `NOT_APPLICABLE`이고, 노트가 없거나 쓸 수 없으면 `NOT_BOUND`/`terms not bound`에 숫자 절이 없다. 이 경로만 문서화된 질의 인자(`instance_id`, `expected_settlement_cash_day`) 외에는 `400 INVALID_ARGUMENTS`로 거절한다. 리터럴 경로라 `{advance_id}` 폴스루보다 먼저 매치된다. receipt·저널·오버레이·작업공간 바이트는 바뀌지 않는다. 확률 가중, 할인/NPV, FX, 자금 이동은 범위 밖이다. 시드 데모 장부의 결과는 `tests/vectors/forecast_vectors.json`에 고정되고 `python3 scripts/forecast_vectors.py --check`가 바이트를 비교한다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:agent-lane-tools -->

### agent-lane-tools

시뮬레이티드 agent 레인이 고정된 초안(`docs/contracts/AI_DELEGATION_AUTHORITY.md`, kix-protocol `e2a029d8ac3af7575888dac22fc4bf173ebec232`)의 허용 목록 다섯을 모두 연다. `POST /api/agent/query_subject`(`agent:query_subject`)는 `surface`와 선택 `subject`의 소속만 확인하는 QUERY 조회다. fixture의 `subjects`는 null이고 그 값은 제한 없음을 뜻한다. `POST /api/agent/withdraw_proposal`(`agent:withdraw_proposal`)는 저장된 대기 제안을 `WITHDRAWN`으로 두고 `effects_executed`는 false로 남는다. 두 번째 철회는 `duplicate: true`고 기간 창은 이 도구를 거절하지 않는다. 철회된 줄은 한도 몫을 되돌리고 사람 명령이 더는 인용할 수 없다(`PROPOSAL_BINDING_CONFLICT`). `POST /api/agent/propose_grant_change`(`agent:propose_grant_change`)는 `requested` 메모(`authority`, `scope`, `limits`, `period`, `note`만)를 `HUMAN_PENDING`으로 저장하고 부여 본문은 바뀌지 않는다. 메모는 금액 없이 건수만 쓰고 `authority`에 `EXECUTE`가 있으면 `EXECUTE_AUTHORITY_DISABLED`(403)로 아무것도 남기지 않는다. 세 경로 모두 organizer·auditor·observer는 `403 ROLE_FORBIDDEN`, 토큰 없음은 `403 LOCAL_TOKEN_REQUIRED`다. `POST /api/agent/execute`는 여전히 `403 EXECUTE_AUTHORITY_DISABLED`로 아무것도 쓰지 않는다. 제안은 프로세스 메모리에만 있고 workspace payload에 넣지 않는다. 레이블은 그대로 `SIMULATED_AGENT_GRANT`/`IN_MEMORY_FIXTURE`/`NOT_BOUND`다.

`tests/agent_claims.json`은 이제 94행이고 `python3 scripts/agent_claims_check.py --execute`가 `CLAIM_CONFORMANCE passed=94 total=94 failed=0`을 낸다. 위 `delegation-claims-conformance` 절의 66행과 87+66=153 문장은 그 표가 작았을 때의 문장이며 고치지 않는다. 지금 값은 이 절이 말한다(87+94=181). facade 계약은 `agent_subject_*`, `agent_withdraw_*`, `agent_grant_change_*`, `agent_memo_view` 정의를 더했고 재전송된 철회 제안이 저장된 단계를 그대로 보고하므로 `agent_proposal_view`의 `phase`는 `HUMAN_PENDING`/`WITHDRAWN` enum이다. `python3 scripts/auth_matrix.py --write`가 표와 이 파일의 생성 블록을 다시 썼다. 병합은 JunTae가 한다.

`POST /api/agent/query_case`는 잠정 `SIMULATED` 사례 요약이다.
`agent:query_case`와 호스트가 명시 발급한 단일 수익자·사례 fixture grant가
모두 필요하다. 호스트 Python 설정 외 발급·폐기 HTTP 경로는 없다.
case_id는 이 fixture에서 advance_id와 같다. grant는 메모리에만 있고
한 logical_period 동안 유효하다. sim_day와 별개이며 재시작 때 복구하지 않는다.
폐기·기간 변경·응답 쓰기는 같은 잠금으로 직렬화한다. 실패는 경계·권한·파싱
실패를 포함해 모두 HTTP 200 `CASE_BRIEF_UNAVAILABLE`이다. 개별 금액 미확정은
null이고 0으로 해석하면 안 된다. 전체 dossier·영수증·원장·다른 사례를 보내지
않고 관측 이벤트도 쓰지 않는다. `CAPITAL_LOCAL_EXTENSION`으로 upstream
다섯 도구 클레임 범위를 늘리지 않는다. 실인증·실행 권한은 `NOT_BOUND`다.

<!-- /handbook-section -->

<!-- handbook-section:workspace-offline-audit -->

### workspace-offline-audit

`python3 -m capital.verify --workspace DIR`은 서버를 띄우지 않고 `DIR/workspace.json`을 감사한다. 바이트를 직접 읽을 뿐 `workspace.json.lock`을 열지도 잠그지도 않고 아무것도 쓰지 않아서, 살아 있는 서버가 잠금을 잡고 있는 동안에도 읽기만 한다. 출력은 한 줄 JSON이고 `mode`는 `OFFLINE_WORKSPACE_AUDIT`, `label`은 `SIMULATED`, `diagnostic`은 `LOCAL_ONLY`다.

검사는 순서대로 `workspace_file`, `strict_json`(절단·BOM/NUL·NaN·중복 키), `envelope_shape`, `payload_sha256`, `payload_shape`, `journal_replay`(스크래치 기계로 재생), `state_digest`, `service_restore`(서버가 쓰는 `verify_document`/`_validated_restore` 경로 그대로), `receipt_journal_fingerprints`(저널 항목마다 지문 재계산; REJECTED와 reconcile receipt는 args가 저장되지 않아 모양과 유일성만 본다), `recon`(`GET /api/reconciliation`과 같은 여섯 검사를 그대로 싣고, overlay가 비어 있지 않으면 `overlay_fold_digest_equals_persisted` 검사와 `scope.overlay_state_digest`도 싣는다)다. 첫 어긋남이 이유를 정한다: `WORKSPACE_UNREADABLE`이거나, 봉투는 온전한데 대사 검사가 어긋나면 `RECON_MISMATCH`다. 종료 코드는 `ok`면 0, 첫 불일치면 1, 인자 오용이면 2다. 파일을 고치거나 교체하지 않고 가져오기·재개 경로도 없다.

고정 변조 코퍼스는 `tests/vectors/workspace/` 아래 여섯 파일이다: `clean.json`, 중간에서 잘린 `truncated.json`, payload 한 바이트를 뒤집은 `payload-byte.json`, `payload_sha256`의 16진 한 글자를 뒤집은 `digest.json`, 최상위 `format` 키를 하나 더 넣은 `duplicate-key.json`, `state_digest`만 바꾸고 `payload_sha256`은 다시 계산한 `stale-digest.json`. `python3 scripts/workspace_vectors.py --write`가 같은 바이트로 다시 쓰고 `--check`가 어긋남·누락·예상 밖 파일에 1로 끝난다. 이것은 로컬 진단이지 stage5 내구 거래 증거가 아니고 CAP-11은 `NOT_BOUND`다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:event-log-summary -->

### event-log-summary

`python3 -m capital.events FILE --summary`는 `--event-log FILE`이 남긴 JSONL 파일 하나를 서버 없이 읽는 오프라인 요약 도구다. 출력은 한 줄 JSON이고 `mode`는 `OFFLINE_EVENT_LOG_SUMMARY`, `label`은 `SIMULATED`, `diagnostic`은 `LOCAL_ONLY`다. 줄마다 정확히 다섯 필드(`time`, `route`, `status`, `code`, `operation_id`) 모양을 검사한다. `time`은 작성자가 쓰는 `YYYY-MM-DDTHH:MM:SS.ffffffZ` 여섯 자리 마이크로초 고정 형식이어야 하고 달·날짜도 실제여야 한다(13월, 2월 30일 거절). `route`는 비지 않은 ASCII 문자열이면 족하고 등록된 경로 집합 검사는 하지 않는다. 다른 빌드가 남긴 로그도 요약되어야 하기 때문이다. `status`는 0..599 정수(불린·문자열 거절)이고, `code`는 `null`이거나 대문자 토큰 모양, `operation_id`는 `null`이거나 영숫자·하이픈 1..80자다.

보고서는 `by_route`, `by_status`, `by_status_class`(2xx/4xx/5xx, 분류 안 되는 상태는 `other`), `by_code`, `without_code`, `events`, `first_time`, `last_time`을 낸다. HTTP 200 거절 receipt의 `code`는 null이므로 도메인 거절 코드는 `by_code`에 없고 `GET /api/metrics`의 `counters.rejections`에만 있다. `event_log.dropped`와 `event_log.errors`는 프로세스 카운터라 파일에서 관측되지 않는다. 보고서는 그 두 칸을 null로 찍고 `dropped_errors`를 `NOT_OBSERVABLE_OFFLINE`로 표시하며 metrics를 가리킨다. 0을 지어내어 실제 숫자처럼 보고하지 않는다.

어긋난 줄(잘못된 JSON, 중복 키, 여분·누락·이름이 다른 필드, 배열이나 문자열 줄, 빈 줄, 비ASCII 바이트, BOM, NUL, 모양이 틀린 값)을 만나면 그 줄의 1부터 세는 번호와 이유를 stderr에 찍고 1로 끝난다. 읽을 수 없는 경로는 `EVENT_LOG_UNREADABLE`로 1, 인자 오용은 2다. 빈 파일은 0건으로 요약하고 0으로 끝난다. 파일을 한 개만 바이트로 읽고, 아무것도 쓰지 않으며, 잠금도 열지 않는다. 이벤트 로그 형식·크기 한도·서버 동작은 바꾸지 않았다. 이 도구는 exporter도 tracing도 감사·금융 증거도 아니다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

<!-- handbook-section:shadow-refund-resale -->

### shadow-refund-resale

`GET /api/policy/shadow`는 환불 부담자(RC1–RC4. RC5는 재판매로 간다)와 재판매 되감기(RU1–RU3), 단일 청구 수익 참여 게시, 채권 슬라이스 크기·가격, 잔여 현금 UC1–UC4 분할을 `CAPITAL-SHADOW-V1` 노트로 산수만 해 보여 주는 읽기 경로다. 권한은 `projection:read`이고 observer는 `403 ROLE_FORBIDDEN`을 받는다. 모드는 `SHADOW_NOT_APPLIED`이고 라벨은 "shadow arithmetic — not applied to the pinned FSM, not an executed distribution, not a bank movement"다. 항목마다 고정 FSM의 `UNSUPPORTED_BY_PINNED_FSM` 판정과 그림자 판정이 나란히 나온다.

그림자 판정은 `SHADOW_COMPUTED`, `SHADOW_DEFERRED`, `SHADOW_NOT_BOUND`, `SHADOW_INPUT_UNKNOWN`, `SHADOW_INCONSISTENT` 중 하나다. 수익 참여, 채권 슬라이스, 잔여·늦은 현금 항목은 노트가 정한 단일 청구 산술만 `vectors`로 계산한다. 비율·상한·선지급률·금리는 노트에서 읽는다. 선행 HTTP 벡터는 다중 청구 기준·90일 창·슬라이스 등록부의 `SHADOW_DEFERRED` 행과 해제 조건(`unblock`), 기존 digest를 그대로 반환한다. 입력이 빠지면 `SHADOW_INPUT_UNKNOWN`이다. `applied_to_fsm`, `funds_executed`, `policy_adopted`를 포함한 상수 false 플래그가 붙는다. 고정 FSM은 호출하지 않고 `state_digest`도 바뀌지 않는다. 노트가 없거나 깨지면 `SHADOW_NOT_BOUND`다. `.pyz`도 같은 번들 정산 노트로 그림자 산술을 평가한다. 이것은 `SIMULATED` 산수이지 집행된 분배가 아니다.

다음 두 기능은 이 HTTP 응답과 별도로 구현한 `SIMULATED` / `SHADOW_NOT_APPLIED` 계산이다. CAP-02와 CAP-03은 모두 `DECISION_REQUIRED`다.

- [수익 참여](decisions/CAPITAL_PARTICIPATION_WINDOW.md)는 `python3 -m capital.participation --input BOOK.json` 또는 `ShadowPolicyPort.participation_replay(book)`으로 확인한다. `capital-participation-book-v1` 일회용 장부에서 단일 계약·단일 수익자의 다중 청구를 재생한다. 90일 보정 창은 `anchor_day + 90` 당일을 포함한다. 이후 사실은 진단과 입력 digest에만 남는다. HTTP 경로·저장·전기는 없다.
- [잠정 슬라이스 등록부](decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md)는 `GET /api/overlay/slices` 또는 읽기 전용 데스크에서 조회한다. 사람 운영자(organizer)만 `POST /api/overlay/commands`로 슬라이스 명령 6종을 모의 실행한다. 보유자 우선·환불 손상·소구·공유 한도를 계산하며 실제 청약·양도·집행은 없다(`SIMULATION_ONLY_NOT_OFFERED_V1`).

UC3 일회용 평가로 운영 타이머가 시작되지는 않는다. 180일 미결 현금 타이머·D+1 영업일 지급 배치·제공자 반환 명령은 여전히 `SHADOW_DEFERRED`다.

`ShadowPolicyPort` 교체 후보는 `tests/shadow_conformance.py`의 `run_shadow_vectors(factory)`에 연결한다. `factory(profile)`은 각 케이스마다 새 포트를 만들고, `bound`와 정산·금융조건·그림자 노트 각각의 누락·손상 조건을 재현한다. `python3 -m unittest discover -s tests -p 'test_shadow_conformance.py' -v`로 합성 `SIMULATED` / `READ_ONLY_FIXTURE` 벡터를 실행한다. 여덟 메서드의 값과 자료형, 다이제스트, 입력 보존과 반복 호출 간 결과 분리를 검사한다. `participation_replay`는 빈 장부 거부와 정산 정책 미연결만 확인하며 참여 기간 계산은 제외한다. 두 번째 호출 뒤에도 첫 결과의 각 가변 컨테이너가 원래 경로에서 같은 객체로 유지되는지 확인한다. 통과는 로컬 포트 적합성만 뜻한다. 업스트림은 `NOT_BOUND`, receipt는 `NONE`, `semantic_conformance`는 false다. 프로필 이름과 팩토리 계약은 [SEAMS](SEAMS.md#shadowpolicyport-replacement-gate)에 있다.

<!-- /handbook-section -->

<!-- handbook-section:caps-binding-fixtures -->

### caps-binding-fixtures

데모 장부 `CAPITAL-DEMO-BOOK-V1`(라벨 `SYNTHETIC_FIXTURE_PROFILE`)은 합성 청구 열 건과 수혜자 다섯을 fixture-v1 세 뷰에 더한다. 고정 `SettlementMachine` 호출로만 재생한다. `demo-epsilon-refund`가 열린 환불 면을 묶기 때문에 `GET /api/underwrite`가 실제 `DECLINE` 기록을 낼 수 있다. 청구 면가는 결정 노트 `docs/decisions/CAPITAL_DEMO_BOOK.md`에 있고 이 문서는 숫자를 옮겨 적지 않는다.

U4 한도 검사는 단건, 수혜자, 포트폴리오 순이다. 필드는 `single_advance_cap_krw`, `beneficiary_aggregate_cap_krw`, `portfolio_cap_krw`이고 값은 실행 때 `CAPITAL-TERMS-V1`에서 읽는다. V1 투영과 `state_digest`는 그대로이고 `content_digest`만 움직였다.

<!-- /handbook-section -->

<!-- handbook-section:sim-clock-ledger -->

### sim-clock-ledger

`sim_day`를 쓰는 길은 `POST /api/overlay/commands`의 `op: advance_day` 하나다. 권한은 `overlay:command`이고 organizer만 쓴다. auditor, observer, agent는 `403 ROLE_FORBIDDEN`이다. `from_sim_day`를 `to_sim_day`로 바꾸는 compare-and-set이다. `from_sim_day`가 접힌 `sim_day`와 다르면 `409 SIM_CLOCK_STALE`이니 `GET /api/overlay`를 다시 읽고 그 `sim_day`로 보낸다. 되감기나 제자리는 `400 SIM_CLOCK_NOT_ADVANCING`, 결정 노트의 `max_step_days`를 넘기면 `400 SIM_CLOCK_STEP`, 용량 한도를 넘기면 `409 SIMULATION_CAPACITY`다. 시계 원천은 `SIM_LOGICAL_CLOCK`이고 벽시계를 쓰지 않는다.

응답을 잃었으면 `GET /api/overlay?operation_id=…`로 조회한다. 기록된 receipt를 돌려주거나 `{outcome: UNKNOWN, retry_authorized: false}`를 돌려준다. `UNKNOWN`은 재시도 허락이 아니다. 같은 본문을 다시 보내면 저장된 receipt가 `transport_duplicate: true`로 돌아오고, 같은 id에 다른 본문은 `409 IDEMPOTENCY_CONFLICT`다.

오버레이가 읽히지 않으면 `WORKSPACE_UNREADABLE`이다. 항목을 고쳐 다시 서명했거나, digest가 낡았거나, 매달린 항목이 있거나, `overlay_schema`가 1이 아니거나, 섹션 키가 더 있거나, v2 봉투에 `overlay`가 없거나, `envelope_version`이 틀린 경우다. 봉투 전체를 거절하고 수리도 부분 오버레이도 없으며 파일을 빈 것으로 바꾸지 않는다. `POST /api/overlay/commands`와 `POST /api/commands`는 503이다. `GET /api/overlay`는 읽히고 `workspace_status`를 보고한다. 이때 메모리의 오버레이는 비어 있어 `sim_day` 0과 `entry_count` 0이 진짜 빈 오버레이라는 뜻이 아니므로 `workspace_status`를 먼저 본다. `python3 -m capital.verify --workspace DIR`도 `WORKSPACE_UNREADABLE`을 보고한다. F04 저널, `state_digest`, receipt는 바뀌지 않는다. 이자는 `SIMULATED` 메모이고 `funds_executed`는 false다.

<!-- /handbook-section -->

<!-- handbook-section:margin-cure-default -->

### margin-cure-default

`advance_day`마다 `additional_margin` 규칙을 평가하고 같은 원자 저장 안에 `margin_call`, `margin_cure`, `margin_acceleration`, `default_eligible_proposal` 항목을 쓴다. `GET /api/overlay`에는 최상위와 행마다 `margin` 블록이 붙는다.

workspace의 정산 뷰는 바꿀 수 없다. 그곳에서는 `checked` true, `triggered` false, `limit` `FIXTURE_VIEWS_IMMUTABLE`(원천 `READ_ONLY_FIXTURE`)이고 아무것도 기록하지 않는다. 마진 콜은 버려지는 `ScenarioReplaySource` 장부(`SIMULATED_DISPOSABLE_BOOK`)에서만 일어난다. `DEFAULT_ELIGIBLE`은 사람 운영자를 위한 제안일 뿐이다. `proposal_only` true, `f04_default_called` false이고 F04 저널을 쓰지 않으며 F04 `default`를 호출하지 않는다. 치유 선택지 2와 3은 `NOT_BOUND`다. 가속 뒤 이자와 상각일은 `docs/decisions/CAPITAL_DEFAULT_RECOVERY.md`의 잠정 제품 결정(PROVISIONAL)대로 다시 기준을 잡는다(가속 건은 `interest_rebased` true). 구현은 `overlay-recovery-writeoff`가 맡았다. 치유 기간과 이율 값은 여기에 옮겨 적지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:audit70-fix1 -->

### audit70-fix1

`default-recovery-decision`(`docs/decisions/CAPITAL_DEFAULT_RECOVERY.md`)과 `repayment-posting-decision`(`docs/decisions/CAPITAL_REPAYMENT_POSTING.md`)은 잠정 제품 결정(PROVISIONAL PRODUCT DECISION) 노트다. 시뮬레이션 전용이고 production은 `NOT_AUTHORIZED`이며 법무·회계 항목은 작업 가정이다.

`overlay-repayment-posting`은 `post_repayment` 명령과 오버레이 납부 기록을 구현한다. `GET /api/overlay`의 `interest_payments.status`는 기장 여부에 따라 `NONE_YET` 또는 `RECORDED`다. 재기준·회수·상각은 `overlay-recovery-writeoff`가 구현했고 가속 건은 `interest_rebased` true다. COA 분개는 `coa-payment-writeoff-postings` 노드가 맡는다. COA 납부 기장은 이 오버레이 기능의 범위 밖이다.

이 절은 바로 위 `margin-cure-default` 절의 재기준 문장을 대체한다. 이율·일수·한도 같은 수치는 여기에 옮기지 않으며 `CAPITAL-TERMS-V1`에 둔다.

<!-- /handbook-section -->

<!-- handbook-section:coa-candidate-projection -->

### coa-candidate-projection

`GET /api/projection?mode=coa-candidate`는 `projection:read`, `GET /api/reconciliation?mode=coa-candidate`는 `reconciliation:read` 권한이 필요하다. 두 경로 모두 organizer와 auditor만 읽고 observer와 agent는 `403 ROLE_FORBIDDEN`을 받는다. 읽기 전용이라 영수증, 저널, `state_digest`, `operation_count`는 바뀌지 않는다. `mode`를 생략하거나 `mode=simulation`이면 기존대로 `SIMULATION_FIXED_V1`(`LOCAL_PROJECTION_CANDIDATE`)이 나온다. 후보 모드는 `mode=LOCAL_PROJECTION_COA_CANDIDATE`, `chart=SIMULATION_FIXED_V2`, `coa_version=CAPITAL-COA-V1`을 돌려준다. 그 밖의 `mode`(`operating`, `ledger` 등)나 `mode` 키 중복은 `400 NOT_BOUND`다.

후보 계정표는 `accounting_policy=SYNTHETIC_UNADOPTED`다. `tax`, `legal`, `operating_ledger`는 `NOT_BOUND`이고 `policy_adopted`, `funds_executed`, `workspace_mutated`는 false다. `fin-ledger-contract`나 수익 인식 정책을 채택한 것이 아니며 공식 원장도 아니다. 모든 계정 코드에는 `chart_status`(`NOT_RECORDED`, `DERIVED_MEMO` 등)가 붙고 조용히 빠지는 계정은 없다. 이자 납부의 COA 기장은 여전히 `NOT_RECORDED`라서 1110 계정은 감소하지 않는다. 오버레이의 `post_repayment` 납부 메모와 COA 기장은 별개다.

`9790 MEMO_SUSPENDED_INTEREST_CONTRA`는 계정 노트에 없는(`adopted_in_note=false`) 후보 전용 메모 계정이다. 수락된 `default` 이후의 이자 발생은 수익 계정 4100/4110이 아니라 `9700` 차변 메모와 `9790` 대변 상대 메모로 기록된다. 자체 금액 가치는 없으며 유지·개명·삭제는 회계 담당자가 정한다. 대사 모드는 `coa_candidate_totals_vs_v1`, `interest_ledger_vs_projection` 검사와 `coa_candidate` 라벨 블록을 추가한다. 오버레이가 비어 있지 않으면 `overlay_fold_digest_equals_persisted`도 나온다(`audit60-fix2` 절 참고). 기본 대사 보고서와 매니페스트의 `reconciliation` 절에는 이 두 COA 검사가 없다. 세무 신고는 범위 밖이다.

<!-- /handbook-section -->

<!-- handbook-section:projection-port-vectors -->

### projection-port-vectors

저장소 루트에서 `python3 scripts/projection_vectors.py --check`를 실행한다. Protocol 체크아웃이나 서버 없이 `tests/vectors/projection_vectors.json`의 `SIMULATED` / `READ_ONLY_FIXTURE` 사례를 두 계정표로 확인한다. `--file PATH`로 지정한 사본도 원본과 바이트가 같아야 한다. 종료 코드 1이면 오류에 표시된 사례와 항목 또는 파일 무결성을 확인한다. 2이면 명령 인자를 확인한다.

교체 구현은 [ProjectionPort 계약](SEAMS.md#projectionport-replacement-gate)에 따라 `tests/projection_conformance.py`의 `run_projection_vectors(factory, *, profile, corpus_path=DEFAULT_CORPUS)`로 검사한다. 인자 없는 `factory()`는 매번 새 객체를 반환한다. `project(journal, evidence)`는 위치 인자 두 개를 받고, 입력을 보존하고 매번 독립된 결과를 반환해야 한다. 잘못된 입력 사례는 `ProjectionError`와 `PROJECTION_INVARIANT`로 거부하고 다음 정상 호출에 영향을 주지 않아야 한다.

`SimulationProjection`에는 `SIMULATION_FIXED_V1`, `CoaCandidateProjection`에는 `SIMULATION_FIXED_V2`를 지정한다. 인출과 부분 상환 뒤의 원금, 종결·채무불이행 시 잔액, 환불 근거의 액면과 차변·대변을 확인한다. 후보는 기본 KRW와 빈 오버레이를 사용한다. `LOCAL_PORT_CONFORMANCE`는 직접 호출 범위의 결과다. CAP-13은 `NOT_BOUND`, 회계 정책은 `SYNTHETIC_UNADOPTED`이며 실제 지급이나 업스트림 채택을 뜻하지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:audit60-fix2 -->

### audit60-fix2

오버레이 저널이 비어 있으면 내보내기는 `KIX_CAPITAL_EXPORT_MANIFEST_V2`이며 `tests/golden/demo.json`과 바이트가 같다. 첫 `advance_day` 이후 오버레이가 비어 있지 않으면 `KIX_CAPITAL_EXPORT_MANIFEST_V3`가 되어 기존 일곱 절에 `overlay` 절(파트 태그 `overlaypart`)이 더해진다. `GET /api/overlay`의 `export`는 `INCLUDED_IN_MANIFEST_V3` 또는 `ABSENT_WHEN_EMPTY`로 표시된다. 매니페스트 읽기는 `export:read`(organizer, auditor)가 필요하다. 서명 방식은 그대로이며 단일 `content_digest`를 서명한다. 인증된 내보내기가 아니다.

`python3 -m capital.verify FILE`은 V2와 V3를 모두 받는다. V3에 `overlay`가 없거나 V2에 `overlay`가 있으면 `SECTION_SET`을, 그 밖의 절 구성 차이는 `MANIFEST_SHAPE`를 돌려준다. `overlay` 절의 바이트가 바뀌면 `SECTION_HASH_MISMATCH:overlay`다. 대사 검사 `overlay_fold_digest_equals_persisted`와 `scope.overlay_state_digest`는 오버레이가 비어 있지 않을 때만 나타나며, 불일치하면 매니페스트가 `INCOMPLETE`(`RECONCILIATION_NOT_CLEAN`)가 된다. 빈 오버레이는 기존 여섯 검사를 유지한다.

`tests/golden/overlay_demo.json`은 `SIMULATED` 라벨, `overlay_schema` 1이며 `export_manifest_v3_content_digest`, `overlay_state_digest`, `entry_count`, `sim_day`, `interest_krw`, `scenario`를 고정한다. 시나리오는 고정된 F04 `repay` 명령을 쓴다. `tests/test_overlay.py`의 `GoldenTests`가 비교만 하며 재생성하지 않는다. `CAPITAL_REPAYMENT_POSTING.md`에 따라 재생성은 repayment-posting 노드만 한 번 할 수 있다. 운영자가 다이제스트 불일치를 보면 골든을 고칠 일이 아니라 드리프트로 취급한다. `demo.json`과 `overlay_empty.json`은 바이트가 그대로다.

<!-- /handbook-section -->

<!-- handbook-section:t05-t06-sim-journeys -->

### t05-t06-sim-journeys

`python3 scripts/sim_journeys.py`는 이름 붙은 합성 여정 `T05-sim`과 `T06-sim`을 루프백 HTTP API로 끝까지 돌린다. 둘 다 `label`은 `SIMULATED`, `funds_executed`는 false, `integrated`는 false다. `docs/decisions/CAPITAL_UPSTREAM_BINDING.md`가 말하듯 T05/T06의 합성 변형을 Q0 안에 이름 붙이는 일이며, 통합 수용(Q3)도 T01–T06 자격 주장도 아니다. 사람 점검표 칸은 이 여정이 채우지 않는다. 고정 operation id와 고정 시드(`CAPITAL-SIM-JOURNEYS-V1`)로 돌고 시계·무작위 값·instance id·토큰·포트·경로를 기록하지 않는다.

`T05-sim`(35단계)은 한 서버 프로세스 안의 일회용 정산 장부(`ScenarioReplaySource`) 위에서 돈다. 마진 규칙은 이 장부에서만 저널에 남기 때문이다. `--workspace` 서버의 fixture는 읽기 전용이다. 순서: 두 건의 advance가 정산채권의 주최자 줄 일부만 점유(부분 배정) → 상환 → 상환 중 부분 환불. Capital에는 정산 이벤트 HTTP 경로가 없으므로 환불은 장부에서 직접 재생하고, 그 단계에 `SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT`를 붙인다. 마진 장부는 배정 전 환불에서 멈추고, 별도 일회용 장부에서 B5 `REQUESTER` 배정을 재생한다. F04 고정 거절 `REFUND_OBLIGATION_OPEN` 옆에 `GET /api/policy/shadow`의 환불 분할(`UNSUPPORTED_BY_PINNED_FSM`인 pinned 쪽과 `SHADOW_COMPUTED`인 shadow 쪽, `applied_to_fsm` false)을 나란히 기록한다. shadow 벡터는 고정 입력(`partial-after`)이지 이 장부가 아니다. 그 뒤 마진 콜 → 기한일 포함 → 하루 뒤 가속(`REBASED`, `docs/decisions/CAPITAL_DEFAULT_RECOVERY.md` §4.10에 따라 이자·상각 기준일을 가속 만기로 다시 잡는다) → 늦은 현금. 환불로 기준이 낮아져 할당 조회는 `NOT_APPLICABLE`이고, 사람이 `post_repayment` 대신 직접 F04 `repay`를 써서 `interest_payments.status`가 `NONE_YET`인 채 이자 우선 순서로 원금 몫만 상환한다. 가속은 되돌려지지 않는다. 다른 advance는 0까지 상환 후 `close`. 마지막으로 `DEFAULT_ELIGIBLE` 제안이 한 건 생기고(`f04_default_called` false) 사람이 `default` 명령을 낸다.

`T06-sim`(33단계)은 `python3 -m capital.server --port 0 --workspace TMP` 하위 프로세스를 쓴다. agent가 `query_grant`와 `propose_action`을 부르고, `POST /api/agent/execute`와 `kind: EXECUTE` 제안은 `403 EXECUTE_AUTHORITY_DISABLED`, agent 토큰의 명령은 `403 ROLE_FORBIDDEN`이며 digest와 operation 수는 그대로다. 사람(organizer)이 `proposal_id`를 인용해 `repay`하면 receipt에 `proposal_id`와 `role`이 남고 제안은 여전히 `HUMAN_PENDING`이다. 응답을 일부러 버린 요청은 UNKNOWN으로 막힌다: 하네스는 그동안 어떤 쓰기도 네트워크로 보내지 않고, operation id 조회만 한다. 조회 결과가 `UNKNOWN`이어도 `retry_authorized`는 false다. 그 다음 하위 프로세스를 SIGKILL로 죽이고 같은 작업공간으로 다시 띄운다. 옛 토큰은 `LOCAL_TOKEN_REQUIRED`, 새 토큰에 옛 `instance_id`를 쓰면 `SESSION_CHANGED`(명령과 조회 모두)다. `state_digest`·operation 수·오버레이 digest가 같고, receipt는 원래 `instance_id`와 `proposal_id` 그대로 복원되며, 새 프로세스의 명령 카운터는 0이다. 제안 등록부는 프로세스 메모리라 재시작 뒤 옛 `proposal_id` 인용은 `404 UNKNOWN_PROPOSAL`이다. 하네스는 같은 operation id를 두 번 보내지 않았음을 마지막에 확인한다.

핀은 `tests/golden/journey_t05_sim.json`과 `tests/golden/journey_t06_sim.json`이다. 여정이 어긋나거나 핀이 없으면 1로 끝난다. 의도한 변경일 때만 사람이 확인한 뒤 `python3 scripts/sim_journeys.py --update-golden`으로 다시 쓴다. 핀은 결정 노트(`CAPITAL-TERMS-V1`)의 수치에 의존하므로 노트가 바뀌면 같이 바뀐다. `scripts/acceptance.py`의 `integrated-journeys` 단계가 이 스크립트를 돌리고 evidence의 `stages[*].journeys.items`에 `T05-sim`·`T06-sim`의 단계 수와 `SIMULATED` 라벨과 digest를 싣는다. evidence 최상위의 `integrated`는 false이고 `qualification.claimed`도 false다.

<!-- /handbook-section -->

<!-- handbook-section:operator-console-ux -->

### operator-console-ux

운영 데스크는 `http://127.0.0.1:<port>/#desk`로 연다. 왼쪽 메뉴의 `10 운영 데스크`도 같은 주소다. 열면 다른 패널은 숨고, 다른 메뉴를 누르면 원래 화면으로 돌아간다. 서버 경로, 권한, 역할은 바뀌지 않았다. 화면은 계산하지 않고 서버가 준 숫자와 사유 문장을 그대로 보여 준다. 예외는 `to_sim_day = from_sim_day + 진행 일수`뿐이며, 이는 요청 형식이 요구하는 논리 시계 정수다. 단계 상한과 낡은 시계 판정은 서버가 한다.

기존 영역 다음에 포트폴리오 현금 사다리와 코버넌트 watch-list가 이어진다.

- **위험 요약 타일**: `GET /api/portfolio/snapshot`의 `risk` 절에서 받은 미상환, 열린·기록된 노출, 준비금 요구액(기장 안 함), HHI, 마지막 충격 행의 부족액, sim_day. 조건이 `NOT_BOUND`이면 라벨과 사유만 나온다.
- **sim_day 제어**: `진행 일수`를 넣고 `sim_day 진행`을 누르면 `POST /api/overlay/commands`(`advance_day`)를 한 번 보낸다. 같은 탭 간 쓰기 잠금(`kix-capital-writer`)과 대기 기록을 쓴다. 응답을 잃으면 `UNKNOWN`이며 자동 재시도하지 않는다. `원 요청 결과 조회`는 `GET /api/overlay?operation_id=`만 읽고, 서버에 반영돼 있을 때만 대기 기록을 지운다. `SIM_CLOCK_STALE`, `SIM_CLOCK_NOT_ADVANCING`, `SIM_CLOCK_STEP`, `SIMULATION_CAPACITY`는 서버 거절이다.
- **다음 작업**: 선택한 사례에서 보낼 수 있는 F04 명령. 활성·비활성과 사유는 서버 값이다. 노출 기록은 `GET /api/preview`의 `WOULD_REJECT` 사유, 종결은 `close_ready`와 원금·이자 필드, 미이행 메모는 마진 `default_eligible` 제안과 `margin.state`, `margin.limit`, `default_eligible_day`, 권한은 역할 권한 사유다. 심사 기록(`GET /api/underwrite`)의 `DECLINE`은 승인 옆에 자문 문장으로만 나오고 승인을 막지 않는다. 비활성 항목은 `aria-disabled`이며 눌러도 명령을 보내지 않는다.
- **조건 오버레이 원장**: `GET /api/overlay`의 `interest_due_krw`, `default_interest_due_krw`, `close_ready`.
- **사례 타임라인**: 내보내기 매니페스트의 F04 저널과 오버레이 저널을 `after_journal_index` 기준으로 합친다. 같은 위치에서는 오버레이가 F04 행 앞에 온다. F04 행에는 sim_day를 만들어 붙이지 않는다. 시계와 조건 연결 행은 `오버레이 · 전역`으로 표시한다.

역할별 모습은 다음과 같다. organizer는 전부 본다. auditor는 타일, 원장, 타임라인, 현금 사다리와 코버넌트 사유를 읽고 명령 조작은 숨겨지며 사유가 한 줄 나온다. observer는 `projection:read` 금지 사유와 `health:read`로 허용된 `GET /api/health`의 건강 정보를 본다. observer 화면은 metrics·overlay·포트폴리오 snapshot을 요청하지 않는다.

키보드만으로 쓰려면 Tab 순서가 `데스크 새로고침` → `사례` → `진행 일수` → `sim_day 진행` → 다음 작업 버튼 → 오버레이 원장 → 타임라인이다. 일수를 넣고 `sim_day 진행`에서 Enter 또는 Space를 누른다. 완료 후 초점은 `sim_day 진행`에 남는다. 375px 폭에서 가로 넘침이 없고, 표는 자체 영역 안에서만 가로로 스크롤된다.

스크린샷은 `npm run test:browser` 실행이 `test-results/operator-desk/desktop/`와 `test-results/operator-desk/mobile/`에 `organizer.png`, `auditor.png`, `observer.png`로 저장한다(데스크톱 1280px, 모바일 375px). 합성 데모 작업공간(`scripts/seed_demo.py`)에서 찍은 `SIMULATED` 화면이며 실제 자금·승인 화면이 아니다. 저장소에 커밋하지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:closeout-evidence-vector -->

### closeout-evidence-vector

`tests/vectors/closeout_digest.json`(형식 `KIX_CAPITAL_CLOSEOUT_DIGEST_V1`)은 수용 사다리 evidence의 결정론적 다이제스트다. 단계마다 단계 id, 명령, `status`, 기대 종료 코드, `test_count`, 라벨 `SIMULATED`, `funds_executed` false를 싣고, seeded-demo `state_digest`·`content_digest`·`debit`·`credit`, vendor pin commit과 69개 파일 `verified`, 패키지 `sha256`을 더한다. git `head_sha`, 도구 버전, 시각, instance id, 경로·호스트는 `docs/decisions/CAPITAL_CLOSEOUT_ARTIFACT.md`가 정한 제거 키 목록대로 빠지고, 그 목록은 파일 안 `stripped_keys`에 적힌다. 그래서 같은 코드는 어느 기계에서나 같은 바이트를 낸다.

명령은 세 가지다. 먼저 `python3 scripts/acceptance.py`로 새 evidence를 만든다.
- `python3 scripts/closeout_digest.py --write`: evidence가 `ok:true`, `SIMULATED`, `funds_executed` false이고 아홉 단계가 모두 통과했을 때만 다시 쓴다. 아니면 1로 끝나고 파일을 건드리지 않는다. 손으로 고치지 않는다.
- `python3 scripts/closeout_digest.py --check`: evidence 없이 깨끗한 체크아웃에서 돈다. 형식·바이트 형태·정직 라벨·제거 키 부재와 금융 벡터 팩 그룹 `closeout_digest`의 내장 사본이 다이제스트와 바이트 일치하는지 본다. 어긋나거나 파일이 없으면 1이다.
- `python3 scripts/closeout_digest.py --check-evidence`: 새 evidence에서 다시 만들어 비교하고 첫 번째로 다른 JSON 경로를 말한다. 커버 면(단계 결과, 카운트, golden digest, 패키지 `sha256`, vendor pin)을 건드린 작업 뒤에 쓴다. 새 `head_sha`나 다른 도구 버전만 다르면 어긋남이 아니다.

재생성 순서는 `acceptance.py`, `closeout_digest.py --write`, `finance_vectors.py --write`, 다시 `acceptance.py`이고 두 번째 evidence가 같은 다이제스트를 내야 한다. 수용 사다리에는 이 다이제스트용 단계를 더하지 않았다. evidence가 사다리를 설명하고 다이제스트는 그 아래쪽이라 사다리 안에 넣으면 자기참조가 되기 때문이다.

다이제스트는 `SEMANTIC_CONFORMANCE`가 아니고 어떤 upstream 노드도 완료하지 않는다. `fin-finance-closeout`은 PENDING 후보로 남고 분모는 여덟이다. 이 저장소 도구가 스스로 낸 증거이지 독립 리뷰도 CI도 사람 수용도 아니다.

<!-- /handbook-section -->

<!-- handbook-section:overlay-repayment-posting -->

### overlay-repayment-posting

**모의 미이행 기록과 원 요청 조회**

organizer만 `POST /api/commands`로 `default`를 기록한다. `args`는 빈 객체이고 이 명령에만 최상위 `approvals`를 선택적으로 넣을 수 있다. 중복 제거 전 최대 16건이며 각 항목에는 `[A-Za-z0-9][A-Za-z0-9._:-]{0,63}`에 맞는 합성 문자열 `approver_label`만 넣는다. 미상환 원금이 정책 기준을 초과하면 서로 다른 라벨 2개가 필요하다(`409 TWO_PERSON_REQUIRED`). 사례 화면은 승인 라벨을 자동으로 만들지 않는다.

서버는 라벨을 중복 제거하고 정렬한다. 멱등성 지문에는 `operation_id`, `op`, `advance_id`, `args`와 비어 있지 않은 정규화된 `approvals`가 들어간다. 생략과 빈 배열은 같고, 같은 요청 ID로 라벨 집합을 바꾸면 `409 IDEMPOTENCY_CONFLICT`가 발생한다.

미이행일이 기록되거나 승인 라벨이 있으면 수락 영수증에 `approvals`와 `recovery_authority`(원금, 2인 승인 기준, 정책 다이제스트)가 함께 표시된다. 거절 영수증에는 둘 다 없다. 응답이 유실되거나 증빙이 맞지 않으면 `UNKNOWN` 상태에서 재전송하지 말고 원 요청 결과를 조회한다. 회수 가능 여부는 영수증만으로 판단하지 않고 `GET /api/overlay`의 미이행일과 회수 견적으로 확인한다.

미이행일이 기록된 뒤에는 회수 원장으로만 현금을 기장한다. 이자만 내거나 회수 재원이 없거나 소진된 경우, 상각 후에도 새 `post_repayment`는 `409 REPAYMENT_ADVANCE_STATE`(사유 `RECOVERY_LEDGER_ONLY`)로 거절된다. 오버레이 도입 전에 미이행일 없이 기록한 건은 `DEFAULT_DAY_UNKNOWN`이며 회수 견적이 없다. 이런 과거 건과 `CLOSED` 건은 일반 검사를 통과하면 이자만 기장할 수 있다.

상환 기장은 `POST /api/overlay/commands`의 `op: post_repayment` 하나다. 권한은 `overlay:command`이고 organizer만 쓴다. auditor, observer, agent는 `403 ROLE_FORBIDDEN`이다. 본문은 `operation_id`, `advance_ref`, `at_sim_day`, `amount_krw`와 선택 `evidence_ref`(영문·숫자와 `._:-`만, 64자까지, 계좌·성명 금지)·`proposal_id`다. 분할, 시각, 납부자는 보내지 않는다. 모르는 키는 `400 INVALID_COMMAND`다. `at_sim_day`는 현재 `sim_day`와 같아야 하며 다르면 `409 SIM_CLOCK_STALE`이니 `GET /api/overlay`를 다시 읽는다. 첫 `advance_day`로 terms가 바인딩되기 전에는 `409 REPAYMENT_TERMS_NOT_BOUND`다.

금액은 operator가 주장한 값(`UNVERIFIED_ASSERTED`)이지 은행 관측이 아니다. 서버가 `GET /api/terms/{advance_id}/allocation`과 같은 함수로 연체이자, 이자, 원금 순서로 나누고, 이자는 정확한 분자(분모 3,650,000)로 쌓아 1원 미만 이월을 잃지 않는다. 원금 몫이 있을 때만 같은 저장 안에서 핀 F04 `repay`를 발행하고 F04 id는 `rp-`로 시작한다. 이자만 있는 납부는 F04를 부르지 않는다. F04가 거절하면(`DEFAULTED`·`CLOSED` 포함) `409 REPAYMENT_ADVANCE_STATE`이고 쓰기는 없다. 종결 상태인 `DEFAULTED`·`CLOSED`에서는 원금 상환이 불가능하다. 원금 몫이 있는데 producer가 in-process 핀이 아니면 `409 REPAYMENT_PRODUCER_UNSUPPORTED`다. 금액이 0이면 보류분이 있을 때만 허용하고 아니면 `400 REPAYMENT_AMOUNT`다.

초과분은 광고별 `SIM_UNAPPLIED_MEMO`로 한도까지 보류하고(`409 REPAYMENT_UNAPPLIED_CAP`) 다음 기장 때 먼저 적용한다. 환급·지급 명령은 없다. 한도(`SIMULATION_CAPACITY`)는 결정 노트에서 읽는다. 같은 `operation_id`와 같은 본문은 저장된 receipt를 `transport_duplicate: true`로 돌려주고, 시계가 전진한 뒤에도 같다. 다른 본문은 `409 IDEMPOTENCY_CONFLICT`다. 응답을 잃으면 `GET /api/overlay?operation_id=…`로 조회하고 `UNKNOWN`은 재시도 허락이 아니다.

`GET /api/overlay`의 `interest_payments.status`는 `RECORDED` 또는 `NONE_YET`이며 납입 금액과 남은 `interest_due_krw`를 보인다. `close_gate`(`CLEAR`, `INTEREST_DUE`, `UNAPPLIED_HELD`)는 경고일 뿐 F04 `close`를 막지 않는다. `UNPOSTED_F04_REPAY` 경고는 기장 없이 직접 낸 F04 repay이고 읽는 순간 계산하며 digest에 들어가지 않는다. 기장은 마진 cure·default 상태를 쓰지 않고 다음 `advance_day` fold가 읽을 뿐이며 보류 현금은 인정하지 않는다. 회수 폭포, 상각, 면제, 은행 관측, 실자금은 없다. 모든 값은 `SIMULATED`이고 `funds_executed`는 false다.

<!-- /handbook-section -->

<!-- handbook-section:read-model-claims-conformance -->

### read-model-claims-conformance

`tests/read_model_claims.json`(`KIX_CAPITAL_READ_MODEL_CLAIMS_V1`, 113행)은 upstream 초안 `docs/contracts/READ_MODEL_QUERIES.md` 0.1을 kix-protocol `244595db1524cbb1a01148baa07d6d28cd1b8dc6`에 고정한다. FSM 전달 핀은 `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`다. 기존 39개 읽기 표면 검사(`GET /api/state`, `CreditMachine.view`, `CreditMachine.view_claim`)를 보존하고 원래 인용은 `original_pinned_sha`에 남긴다. 이 검사들은 canonical_state·저널 길이·오버레이 fold digest·operation_count의 §8 비변경 가드를 유지한다. `GET /api/evidence`의 정산 claim과 §2.13의 credit claim은 서로 다른 객체다.

새 74개 행은 `GET /api/read/credit_advance/{id}`, `GET /api/read/credit_claim/{id}`, `GET /api/read/settlement/{id}`의 초안 키 집합(51·24·25개)과 실제 본문 키 집합(52·25·25개), 항상 거짓 플래그, 오류, §3 봉투와 §8 비변경을 검사한다. 로컬 소비자 리허설이며 SIMULATED이고 카탈로그 승격이나 ReadObservationV1이 아니다. 권한은 `projection:read`, observer·agent는 403이다. 가시성은 `visibility_enforced: false`, `visibility_matrix: UNDETERMINED`이고 list_*·페이지는 범위 밖이다.

`python3 scripts/read_model_claims_check.py --execute`는 로컬 표만 실행해 `CLAIM_CONFORMANCE passed=111 total=113 failed=0 documented_divergences=2`을 낸다. 인자 없이 실행하면 행을 실행하지 않고 `SKIPPED`이며 통과가 아니다. `--protocol-dir`가 있으면 행 실행과 함께 체크아웃의 각 절·needle·키 목록을 읽기 전용으로 검증한다. 수용 사다리의 세 번째 명령은 `scripts/read_model_claims_check.py`이며 체크아웃이 없으면 evidence의 `skipped`에 남고 집계에 들어가지 않는다. 다른 다섯 클레임 명령은 계속 실행한다.

<!-- /handbook-section -->

<!-- handbook-section:t03-t04-sim-journeys -->

### t03-t04-sim-journeys

`python3 scripts/sim_journeys.py`에 두 여정이 더 붙는다. `T03-sim`(22단계)은 한 advance(`sim-t03-a`, 30,000 합성 fixture 단위)가 인프로세스 서버에서 예외 없이 `offer → approve → bind_settlement → draw → advance_day 0→15→30` 이자 발생 → `repay` 전액 → `close`를 지나는 수명주기다. 이자는 ACT/365 메모로만 남는다: `interest_payments.status`는 `NONE_YET`이고 이 여정은 `post_repayment` 대신 직접 F04 `repay`를 쓰므로 원금이 0이어도 `close_ready`는 false이며, 사람의 `close` 명령이 `CLOSED`를 만든다. 종결 뒤 `advance_day 30→45`는 새 이자 게시물을 만들지 않는다. 도중에 `GET /api/reconciliation`의 일곱 검사(`overlay_fold_digest_equals_persisted` 포함)가 전부 `MATCHED`이고 `GET /api/risk`가 `BOUND`다.

`T04-sim`(38단계)은 `python3 -m capital.server --workspace TMP` 하위 프로세스 위의 감사인 경로다. 데모 장부(`scripts/seed_demo.py`의 고정 operation id 스물한 건, `SETTLEMENT_NOT_COMMITTED`로 거절되는 draw 포함)를 HTTP로 다시 넣고 `state_digest`가 `tests/golden/demo.json` 핀과 같은지 본다. organizer가 `POST /api/session`으로 `auditor`를 결합하면, auditor 토큰으로 `/api/overlay`·`/api/risk`·`/api/terms/portfolio`·`/api/reconciliation`을 읽고 `/api/export/manifest`로 `KIX_CAPITAL_EXPORT_MANIFEST_V3`(status `COMPLETE`, signature `UNSIGNED`/`NOT_BOUND`)를 받아 파일로 쓴다. 그 파일을 `python3 -m capital.verify FILE`가 하위 프로세스로 다시 검사하고, `python3 -m capital.verify --workspace DIR`가 살아 있는 작업공간을 잠금 없이 읽기 전용으로 감사한다(`OFFLINE_WORKSPACE_AUDIT`, 열 개 검사 `MATCHED`, `writes` false, `stage5_durable_transactions` `NOT_BOUND`). auditor 토큰의 `advance_day`와 `POST /api/commands`는 `403 ROLE_FORBIDDEN`이고 observer 토큰은 manifest를 받지 못한다.

둘 다 `label`은 `SIMULATED`, `funds_executed`와 `integrated`는 false이며 T01–T06 자격 주장이 아니다. 실제 증적 주장도 아니다. 핀은 `tests/golden/journey_t03_sim.json`과 `tests/golden/journey_t04_sim.json`이고 어긋나거나 없으면 1로 끝난다. 의도한 변경일 때만 `python3 scripts/sim_journeys.py --update-golden`으로 다시 쓴다. `scripts/acceptance.py`의 `integrated-journeys` 단계는 C1-sim을 포함한 열 여정을 돌리고 evidence의 `stages[*].journeys.items`에 각 여정의 단계 수·`SIMULATED` 라벨·digest를 싣는다.

<!-- /handbook-section -->

<!-- handbook-section:covenant-watch -->

### covenant-watch

`GET /api/risk/covenants`는 읽기 전용 코버넌트 감시 투영이다. 라벨은 `SIMULATED covenant watch — read-only, not an enforcement gate`이고 `mode`는 `SIMULATED_COVENANT_WATCH`다. 권한은 `projection:read`라 organizer와 auditor가 읽고 observer·agent는 `403 ROLE_FORBIDDEN`이다. 수락된 F04 저널, 오버레이 시계 `sim_day`, `CAPITAL-TERMS-V1` 노트만 접어 건별 `CLEAR`/`WATCH`/`BREACH` 상태와 서버가 만든 사유(`code`, `severity`, `detail`)를 낸다. 사유 코드는 `MATURITY_WINDOW`, `PAST_MATURITY`, `RESERVE_CLASS_ESCALATED`, `U4_CAP_BREACHED`, `MARGIN_CALL_ACTIVE`, `CURE_DEADLINE_PASSED`, `MARGIN_BREACH_PENDING`, `MARGIN_ACCELERATED`, `DEFAULT_ELIGIBLE`, `DEFAULTED`다. `watch_list`는 `CLEAR`가 아닌 행만 모은다. `totals.outstanding_krw`는 `GET /api/risk`와 `reconciliation.matched`로 맞춘다. 건별 `applied`와 `enforced`는 항상 false이고 `reserve`의 `funding_source`와 `coverage`는 `NOT_BOUND`, `policy_adopted`는 false, `accounting_policy`는 `SYNTHETIC_UNADOPTED`다. 노트가 없거나 쓸 수 없으면 숫자 감시 절 없이 `NOT_BOUND`다. 명령을 막지 않고 코버넌트를 집행하지 않으며 채택된 회계 정책도 아니다. `tests/test_covenant_watch.py`가 고정 벡터·합계 대사·역할 거절을 확인한다.

<!-- /handbook-section -->

<!-- handbook-section:gate-fake-fault-corpus -->

### gate-fake-fault-corpus

`tests/vectors/gate_faults.json`(`KIX_CAPITAL_GATE_FAULTS_V1`, 라벨 `LOCAL_FAKE_GATE`, `mode` SIMULATED)은 옵트인 `--producer gate-fake` 경로의 결함 주입 코퍼스다. `scripts/fake_gate.py`는 127.0.0.1에만 묶이는 stdlib 가짜 게이트이고 일곱 케이스를 고정한다: 정상 수락, `error-5xx`(502 `GATE_FAILED`), `malformed-json`(502 `INVALID_JSON`, 원 receipt 유지), `drop-before`·`drop-after`·`timeout`(유실 응답은 `retry_authorized` false인 `UNKNOWN`, 자동 재전송 없음, 나중 GET은 원 receipt), 같은 `operationId`의 다른 본문 재전송(파사드와 게이트 모두 `409 IDEMPOTENCY_CONFLICT`). 5xx와 깨진 본문은 전송 오류이지 업무 거절이 아니다. `python3 scripts/gate_faults.py --check`가 실제 루프백 파사드를 통해 코퍼스를 다시 돌려 어긋나면 0이 아닌 코드로 끝나고 아무것도 다시 쓰지 않는다. `tests/test_gate_faults.py`가 같은 코퍼스를 단위 시험으로도 확인한다. ProducerPort와 CAP-16 exact tuple은 `NOT_BOUND`이고 이 코퍼스는 SEMANTIC_CONFORMANCE가 아니다.

<!-- /handbook-section -->

<!-- handbook-section:crash-replay-matrix -->

### crash-replay-matrix

`tests/crash_matrix.py`와 핀 `tests/vectors/workspace_crash.json`(`KIX_CAPITAL_WORKSPACE_CRASH_V1`)은 `LOCAL_FILE_WORKSPACE`의 크래시 경계 재생 행렬이다. 고정 일곱 저장 명령열(F04 저널 추가 `journal-append`와 오버레이 항목 `overlay-entry`)을 재생하면서 각 쓰기 경계의 앞·뒤에 크래시를 넣고, 임시 파일 rename 경계(`replace`·`dir-fsync`)와 잘린 payload, payload·overlay 절 바이트 뒤집기, 남은 `.workspace.json.*.tmp`, `python3 -m capital.server --workspace` 하위 프로세스의 격리된 SIGKILL 칸을 돌린다. 재시작은 핀에 박힌 `state_digest`·`overlay_state_digest`를 바이트 그대로 복원하거나 `WORKSPACE_UNREADABLE`로 닫혀야 하고, 조용한 빈 장부나 찢긴 바이트 덮어쓰기는 실패다. 비행 중 SIGKILL 칸은 결과가 양쪽 모두 정당하므로 핀이 `overlay_state_digest_one_of`로 인접한 두 완전 digest만 허용한다. `python3 tests/crash_matrix.py --check`는 표 드리프트에 1로 끝나고 `--write`만 다시 쓴다. 실행은 unit discovery의 `tests/test_crash_replay.py`와 수용 사다리 `storage-conformance` 단계의 둘째 명령 두 길로 된다. 라벨은 `SIMULATED`이고 `stage5_durable_transactions`·`cross_host_fencing`은 `NOT_BOUND`/`NOT_CLAIMED`이며 CAP-11은 `NOT_BOUND`다. SEMANTIC_CONFORMANCE가 아니다.

<!-- /handbook-section -->

<!-- handbook-section:decision-binding-fence -->

### decision-binding-fence

`tests/decision_bindings.json`(스키마 `capital-decision-bindings-v1`)은 `capital-decision-v1` 노트의 ADOPTED 항목마다 소비 지점을 고정한 표다. `python3 scripts/decision_bindings.py --check`는 모든 ADOPTED 항목이 표에 있는지, 각 바인딩이 기존 모듈(`capital/`·`scripts/`의 .py), 시험 모듈(`tests/test_*.py`), 살아 있는 (method, route) 쌍을 가리키는지 본다. 상태는 `CONSUMED` 또는 `PENDING_CONSUMER`뿐이고 대기 바인딩은 `consumer_node`와 `reason` 메타가 필요하다. 스크립트는 소스를 AST로 훑어 `entries.get`·`entries[...]`·`_value`·`_ready`·`_adopted`·`_USABLE`의 리터럴 사용을 찾아 표에 없는 `CONSUMED` 모듈을 발견하면 실패한다. 인식 범위가 제한된 선언 참조 fence일 뿐이다: 금융 정확성의 증거가 아니고, 일반 열거·동적 접근의 완전한 소비도 증명하지 못하며, `PENDING_CONSUMER` 앵커는 구현 주장이 아니라 기존 통합 앵커다. 수용 사다리에서 이 명령은 `unit` 단계의 추가 명령으로 discovery(`python3 -m unittest discover -s tests -v`) 뒤에 실행된다. `tests/test_decision_bindings.py`가 표와 변이 케이스를 시험한다.

<!-- /handbook-section -->

<!-- handbook-section:fsm-contract-claims -->

### fsm-contract-claims

`tests/fsm_contract_claims.json`(`KIX_CAPITAL_FSM_CONTRACT_CLAIMS_V1`, 라벨 `CLAIM_CONFORMANCE`, pinned_sha `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`)는 vendored `CreditMachine`과 `SettlementMachine`에 대한 결정적 클레임 표다. 각 행은 고정 계약 문서의 절과 needle을 인용하고 `check_id`로 등록된 검사 하나를 부른다: 공유 액면 예약(`shared_face`), 환불·회수 의미(`refund`, `recovery`), 재생·멱등(`restore_digest`, `restore_duplicate`, `idempotent_replay`), 대사(`reconcile`), 거절 시 저널 비증가, vendor 정체(`vendor.commit`, `vendor.hashes`, 파일별 SHA). `python3 scripts/fsm_contract_claims_check.py --execute`는 먼저 `capital/vendor/manifest.json`의 69개 파일 SHA256을 모두 맞추고(`VENDOR_HASH_MISMATCH`면 1) 그 다음 표를 실행해 `CLAIM_CONFORMANCE passed=N total=N failed=0`을 찍는다. 결과는 SIMULATED `CLAIM_CONFORMANCE`이지 SEMANTIC_CONFORMANCE도 제품 채택도 아니다. `--protocol-dir`는 인용된 제목과 needle을 읽기 전용으로만 확인하고 체크아웃에 쓰지 않으며 실제 연동을 세우지 않는다. `--execute`도 `--protocol-dir`도 없으면 `SKIPPED`이고 통과가 아니다. 이 표는 unit discovery가 `tests/test_fsm_contract_claims.py`로도 실행하며 `upstream-claims` 단계의 네 번째 명령이 아니다 — 그 단계는 `python3 scripts/upstream_claims_check.py --execute`, `python3 scripts/agent_claims_check.py --execute`, `python3 scripts/read_model_claims_check.py` (`--protocol-dir` 없이는 행 SKIPPED), `python3 scripts/ce1_claims_check.py --execute`, `python3 scripts/adapter_identity_claims_check.py --execute`, `python3 scripts/lifecycle_claims_check.py --execute` 여섯이다.

<!-- /handbook-section -->

<!-- handbook-section:lifecycle-claims-conformance -->

### lifecycle-claims-conformance

`tests/lifecycle_claims.json`의 12행을 `python3 scripts/lifecycle_claims_check.py --execute`가 실제 loopback HTTP로 실행한다. `upstream-claims`의 여섯 번째 명령이며 기존 다섯 표와 합산한다(체크아웃을 주면 87+94+113+49+30+12=385, 없으면 읽기 모델 행은 제외해 272). LC-TERM 최초 결과·UNKNOWN, LC-CUT 로컬 instance fence·workspace 복원, LC-FACT 후기 현금의 제한된 대응이다. 결과는 CLAIM_CONFORMANCE / SIMULATED / funds_executed false다. 운영 종결·provider custody·분산 lease fencing·stage5 durability·SEMANTIC_CONFORMANCE 구현은 아니다. UNKNOWN 재송신 fence는 합성 클라이언트가 소유하며 서버 전체의 새 명령 금지가 아니다. LC-FACT 검사는 기존 READ_ONLY_FIXTURE를 읽는다. STATE_LIFECYCLE.md 인용 핀 e2313ab473ea1b5a7b5b9246a564749188c1c2c8은 vendor 8ba7f6c와 별개다. `--protocol-dir` 없으면 실행 여부와 무관하게 인용은 SKIPPED이며 통과가 아니다. 위 절의 220은 lifecycle 표 추가 전 기록이다.

<!-- /handbook-section -->
<!-- handbook-section:ce1-canonical-claims -->

### ce1-canonical-claims

`tests/ce1_claims.json`(`KIX_CAPITAL_CE1_CLAIMS_V1`, 라벨 `CLAIM_CONFORMANCE`, pinned_sha `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`, vendor 핀과 동일, 49행)은 pinned `docs/CANONICAL_ENCODING_V1.md`(CE1)의 바이트 규칙을 Capital의 canonical JSON(`capital/store.py`의 `canonical_bytes`)과 digest 프레이밍에 비춰 고정한 클레임 표다. 각 행은 규격의 절·needle·`pinned_sha`를 인용하고 `input`으로 `capital/ce1_claims.py`의 `ce1.*` 검사 하나를 부른다: `ce1.encode`는 canonical 바이트를 재계산하고(키는 ASCII 사전순, 배열은 순서 보존, 구분자에 공백 없음), `ce1.reject`는 중복 키·비표준 상수(NaN·Infinity)·범위 밖 정수·비ASCII 키·비NFC 문자열·깊이·크기 초과가 해시 전에 거절됨을 확인하며, `ce1.plain_digest`·`ce1.framed_digest`·`ce1.part_tag_digest`·`ce1.domain_tag`·`ce1.digest_family`는 domain/part 태그를 품은 프레이밍 형상과 소문자 64자 hex 출력을 재계산한다. 비ASCII 이스케이프(`ensure_ascii=True`, 규격은 UTF-8 기록)는 실패가 아니라 `DOCUMENTED_DIVERGENCE` 행으로 기록하고 검사가 `docs/decisions/CAPITAL_UPSTREAM_BINDING.md` §3.4의 `ensure_ascii` 근거 인용을 다시 확인한다. `python3 scripts/ce1_claims_check.py --execute`가 `CLAIM_CONFORMANCE passed=49 total=49 failed=0`을 낸다. 인코더 동작 변경은 없고 `KIX-CE1` 접두 wire 프레임은 stage-7 어댑터 범위다. 결과는 SIMULATED이지 SEMANTIC_CONFORMANCE도 채택도 아니다. `--protocol-dir`는 인용된 절과 needle만 읽기 전용으로 확인하고, `--execute`도 `--protocol-dir`도 없으면 `SKIPPED`이고 통과가 아니다. `tests/test_ce1_claims.py`가 표 검증·변이·드리프트·단계 배치를 시험한다.

수용 사다리의 `upstream-claims` 단계는 이제 명령을 여섯 실행한다. 첫째가 `scripts/upstream_claims_check.py --execute`(87행), 둘째가 `scripts/agent_claims_check.py --execute`(94행), 셋째가 `scripts/read_model_claims_check.py`(113행, `--protocol-dir` 없이는 SKIPPED), 넷째가 `scripts/ce1_claims_check.py --execute`(49행), 다섯째가 `scripts/adapter_identity_claims_check.py --execute`(30행), 여섯째가 `scripts/lifecycle_claims_check.py --execute`(12행)다. 단계의 `passed`와 `total`은 여섯 표의 `CLAIM_CONFORMANCE` 줄을 합한 값이다. 체크아웃을 주면 87+94+113+49+30+12=385, 없으면 읽기 모델 행은 제외해 272이고 label은 그대로 `CLAIM_CONFORMANCE`다. 위 절들(`read-model-claims-conformance`의 "셋"과 220 합계, `fsm-contract-claims`의 "셋뿐이다" 문장 포함)의 옛 열거는 표가 적었을 때의 문장이며 고치지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:adapter-identity-claims -->

### adapter-identity-claims

`tests/adapter_identity_claims.json` (`KIX_CAPITAL_ADAPTER_IDENTITY_CLAIMS_V1`, 30행)은 별도 pinned_sha `e2a029d8ac3af7575888dac22fc4bf173ebec232`의 `docs/contracts/ADAPTER_EVENT_IDENTITY.md` §2·§3·§5를 인용한다. `capital/adapter_identity_claims.py`가 ObservationPort fake의 재전달·충돌 보존·UNMATCHED 결합·역순·늦은 사실을 검사하고 같은 행에서 loopback facade를 실행한다. facade는 명령 영수증 또는 읽기/시나리오의 analogue이며 이벤트 정체성 구현 주장이 아니다. `COMMAND_BOUNDARY_ANALOGUE`에는 `COMMAND_RECEIPT_IDEMPOTENCY_IS_NOT_EVENT_IDENTITY`가 붙는다. provider/account/profile-version의 facade 증거는 `ISOLATION_ONLY`다. 수단은 `METHOD_IS_CONTENT_NOT_SCOPE_IN_LOCAL_PROFILE` divergence로 남긴다. 별도의 isolation guard는 fake가 facade의 상태·저널 길이·overlay digest·영수증을 바꾸면 실패한다. 모두 SIMULATED, CLAIM_CONFORMANCE이며 커널·실제 제공자·SEMANTIC_CONFORMANCE가 아니다.

`upstream-claims` 단계는 이제 다음 여섯 명령을 순서대로 실행한다. 위 절의 이전 열거와 합계는 당시 기록이다.

```bash
python3 scripts/upstream_claims_check.py --execute
python3 scripts/agent_claims_check.py --execute
python3 scripts/read_model_claims_check.py
python3 scripts/ce1_claims_check.py --execute
python3 scripts/adapter_identity_claims_check.py --execute
python3 scripts/lifecycle_claims_check.py --execute
```

체크아웃을 주면 87+94+113+49+30+12=385, 없으면 읽기 모델 행은 제외해 272행을 합산한다. `tests/test_adapter_identity_claims.py`는 표 변이·잘못된 함수·fake drift·isolation·드리프트를 검증한다. `--execute`는 SIMULATED 실행이며 체크아웃이 없고 실행 옵션도 없으면 `SKIPPED` (통과 아님)다. `--protocol-dir`는 절과 needle을 읽기 전용으로 확인하고 전체 파일 해시는 `SOURCE_SHA256 match|differs`로 별도 보고한다. `differs`이면 전체 고정 원문과 동일하다는 뜻이 아니며, 절·needle 검증과 구분한다. 새 route, stage, durable alias 또는 EventItemId 원천 선택은 없다.

<!-- /handbook-section -->

<!-- handbook-section:risk-whatif-scenarios -->

### risk-whatif-scenarios

`GET /api/risk/scenarios`와 `GET /api/risk/scenarios/{id}`는 읽기 전용 가상 시나리오 평가기다. `mode`는 `SIMULATED_WHATIF`이고 권한은 `projection:read`라 organizer·auditor가 읽고 observer·agent는 `403 ROLE_FORBIDDEN`이다. 인덱스는 고정 넷 `largest-advance-default`, `refund-shock`, `all-watch-breach`, `concentration-cap-hit`을 이름 붙이고, 각 id는 `GET /api/risk`·`GET /api/risk/covenants`가 쓰는 정수 입력을 깊은 복사해 가정 하나를 적용한 뒤 `risk.build`·`covenants.build`를 다시 접는다. 가정은 최대 미상환 잔액의 미디폴트 오픈 전진을 `DEFAULTED`로 두기, 스펙 고정 최대 충격(`SHOCKS_BPS` 마지막 값)만큼 `refund_face`를 올리기(새로 위반하는 대상엔 `hypothetical` `CALLED` 행만 보고, 기록은 안 함), 마지막 기록 만기 하루 뒤로 `sim_day`를 투영하기, 가장 빡빡한 bound U4 캡을 넘는 가상 인출 `sim-whatif-cap` 하나 넣기다. `reconciliation`은 `baseline_outstanding_krw`·`assumption_delta_krw`·`scenario_outstanding_krw`·`matched`와 기준 digest를 싣고, `applied`·`enforced`·`policy_adopted`는 항상 false다. 대상이 없으면 `evaluated` false에 `unevaluated_reason`만 둔다. 모르는 id는 `400 SCENARIO_UNKNOWN`, 노트가 없거나 쓸 수 없으면 숫자 절 없는 `NOT_BOUND`이며 인덱스는 이름만 계속 낸다. 저널·오버레이 항목·receipt·예약은 변하지 않는다. 시드 데모 응답은 `tests/vectors/risk_scenarios.json`(`KIX_CAPITAL_RISK_WHATIF_VECTORS_V1`)에 바이트로 고정되고 `python3 scripts/risk_scenario_vectors.py --check`가 어긋남·누락이면 1로 끝난다. `tests/test_risk_whatif.py`가 고정 벡터·대사·역할 거절·읽기 불변을 확인한다.

<!-- /handbook-section -->

<!-- handbook-section:facade-load-harness -->

### facade-load-harness

`python3 scripts/load_harness.py`는 stdlib만 쓰는 loopback 부하 하네스다. 워크로드마다 `capital.server.make_server(0)`를 임시 포트에 새로 띄우고 `http.client`와 `ThreadPoolExecutor`로 `POST /api/commands`를 보낸다. 여섯 시드 워크로드는 `low-load-uniform`, `uniform`, `hot-seat`, `same-command-retry`, `history-growth`, `saturation`이고 메모리와 `--workspace` 두 mode로 돈다. `saturation`은 신규 접수 한도(영수증 400건)에서 `SIMULATION_CAPACITY`를 확인한 뒤 기존 사례의 처리 요청으로 `MAX_OPERATIONS`(500)까지 채운다. 만석에서도 같은 operation_id와 본문으로 재요청하면 저장된 영수증을 돌려준다.

`GET /api/state`의 `capacity`에서 `receipts`와 `overlay_entries`를 함께 확인한다. `ADMISSION_CUTOFF`는 해당 항목의 신규 접수 여유가 0이라는 뜻이다. `HARD_EXHAUSTED`이면 그 항목을 늘리는 명령이 모두 거부된다. 오버레이의 신규 접수 한도는 1,800건, 절대 한도는 2,000건이다. 기존 사례 처리와 명시적 시계 진행은 남은 공간을 공유한다. 복원해도 사용량이 초기화되지 않는다.

보고서 형식은 `KIX_CAPITAL_LOAD_REPORT_V1`이고 라벨은 `LOCAL_EXPLORATION`이다. 예정 도착시각(`scheduled_at_ms`)과 서비스 시간(`service_ms`)을 따로 기록하고 new-success·replay·reject·conflict·capacity를 클래스별로 세어 최근접 순위 백분위를 낸다 — 클래스를 절대 섞지 않는다. 입력 fingerprint, python, OS, CPU 정보만 담고 토큰은 쓰지 않는다. 매 실행 뒤 하네스는 저널 길이가 new-success 수와 같고, replay가 새 저널 없이 저장 receipt를 돌려주며, conflict와 capacity가 아무것도 쓰지 않고, 마지막 `state_digest`가 저널 재생과 같음을 확인한다. SLO나 TPS 주장은 없고 **이 보고서는 production 성능 증거가 아니다**. `smoke`는 unittest 안에서 임계값 없이 돌고, `full`은 수동 실행이며 출력은 커밋하지 않는 `build/` 아래에 둔다. 병합은 JunTae가 한다.

<!-- /handbook-section -->
<!-- handbook-section:readiness-runtime-claims -->

### readiness-runtime-claims

`tests/readiness_claims.json`(`KIX_CAPITAL_READINESS_CLAIMS_V1`, 라벨 `CLAIM_CONFORMANCE`, pinned_sha `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`, vendor 핀과 동일, 13행)은 pinned `docs/contracts/READINESS_RUNTIME.md`의 준비 런타임 경계 산문을 Capital 루프백 facade와 옵트인 `LOCAL_FILE_WORKSPACE` 파일 작업공간에 비춰 고정한 클레임 표다. upstream `readiness/` 저널 래퍼(`journal.v1` 파일, `KIXRDY01` 헤더, 길이·정규화 JSON·CRC32 레코드)는 vendor하지도 구현하지도 않고, Capital의 단일 파일 작업공간을 그 경계 규칙의 analogue로만 관찰한다 — 저널 형식 부합 주장이 아니다. 각 행은 고정 문서의 절·needle·`pinned_sha`를 인용하고 `surface`로 관찰 표면을 명시하며 `capital/readiness_claims.py`의 `readiness.*` 검사 하나를 살아 있는 루프백 서버에서 부른다: 127.0.0.1 전용 bind와 비루프백 Host 거절(403 `LOOPBACK_HOST_REQUIRED`), 같은 `operation_id` 재전송의 저장된 첫 결과 반환과 저널 1회 적용, 읽기가 저널·receipt·canonical state·workspace 바이트를 늘리지 않음, 디렉터리 잠금 경합의 `WORKSPACE_LOCKED` 닫힘(upstream `JOURNAL_LOCKED`의 analogue — 코드 이름이 다르다), SIMULATED 잠금 불가 storage-port 오류(`WORKSPACE_LOCKED`) 뒤 fail-closed(503과 `degraded` health; OS 잠금 유실 탐지는 주장하지 않음), SIMULATED 전송 유실의 `UNKNOWN`·`retry_authorized` false·재전송 없음, FSM `durable` false와 `durableAcrossRestart` analogue 부재, `보류` 항목의 `NOT_BOUND` 유지. `python3 scripts/readiness_claims_check.py --execute`가 `CLAIM_CONFORMANCE passed=11 total=13 failed=0 documented_divergences=2`을 낸다. 결과는 SIMULATED이지 SEMANTIC_CONFORMANCE도 채택도 아니다. `--protocol-dir`는 인용된 절과 needle만 읽기 전용으로 확인하고, `--protocol-dir`가 없으면 `--execute`를 실행해도 인용 drift는 `SKIPPED`이고 인용 검증 통과가 아니다. `tests/test_readiness_claims.py`가 표 검증·변이·드리프트·단계 배치를 시험한다.

두 행은 통과가 아니라 `DOCUMENTED_DIVERGENCE`로 기록된다. 첫째, upstream은 찢긴 쓰기의 꼬리만 버리고 체크섬이 맞는 앞선 레코드를 재생하지만 Capital은 찢긴 꼬리를 버리지 않고 파일 전체를 WORKSPACE_UNREADABLE로 닫는다 — 단일 파일 작업공간에는 부분 프레임 재생 경로가 없으므로 실패 쪽으로 닫고, 앞선 상태를 조용히 부분 복원하지 않는다. 둘째, upstream은 응답 전 내구 기록 완료를 요구하지만 Capital은 receipt를 persist 전에 메모리에 저장하므로 저장 실패 뒤 조회는 메모리의 ACCEPTED receipt를 돌려준다 — 503으로 성공은 반환하지 않지만 조회 결과는 upstream의 record-first 의미와 어긋난다. 각 행은 `divergent` 관측과 이 절 안의 근거 needle 재확인(`note_cited`)을 함께 고정하며, Capital이 divergence를 없애면 그 행은 실패한다.

수용 사다리의 `upstream-claims` 단계는 이제 명령을 일곱 실행한다. 첫째가 `scripts/upstream_claims_check.py --execute`(87행), 둘째가 `scripts/agent_claims_check.py --execute`(94행), 셋째가 `scripts/read_model_claims_check.py --execute`(39행), 넷째가 `scripts/ce1_claims_check.py --execute`(49행), 다섯째가 `scripts/adapter_identity_claims_check.py --execute`(30행), 여섯째가 `scripts/lifecycle_claims_check.py --execute`(12행), 일곱째가 `scripts/readiness_claims_check.py --execute`(13행)다. 단계의 `passed`와 `total`은 일곱 표의 `CLAIM_CONFORMANCE` 줄을 합한 값이다. 87+94+39+49+30+12+13=324행이고 label은 그대로 `CLAIM_CONFORMANCE`다. 이 노드의 두 `DOCUMENTED_DIVERGENCE`(`documented_divergences=2`)는 passed에 더하지 않고 따로 센다. 앞선 절들의 옛 열거와 합계(다섯·여섯 명령, 282·311)는 표가 적었을 때의 기록이며 고치지 않는다. CAP-11(내구 거래·inbox/outbox)과 CAP-16(exact producer/SDK tuple)은 이 표에서도 계속 NOT_BOUND다. 이 표는 vendor 핀 `8ba7f6c`의 새 소비 범위로 리핀 정책 §3.1의 소비자 명시(대상 경로·소비 범위·검사·binding)를 표 헤더의 `pin_class`·`consumption_scope`에 담는다; `docs/decisions/CAPITAL_UPSTREAM_REPINS.md`의 `bound_tables` 인벤토리 등록은 그 노트 소유자의 다음 갱신에서 이루어지며 이 노드는 노트를 갱신하지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:artifact-docs-bundling -->

### artifact-docs-bundling

0.2.0 zipapp은 최상위 `docs/decisions/*.md` 전부와 `docs/CAP_COVERAGE.md`, `scripts/decision_ledger.py`만 추가로 담는다. 원본 바이트를 `RELEASE-MANIFEST.json`의 파일별 SHA256으로 대조한다. 다른 문서·스크립트·테스트·keyset·workspace는 제외하며 핀된 vendor `test_mock_credit.py`는 유지한다. 파서는 한 출처이고 체크아웃·zipapp 모두 Traversable을 읽는다.

`notes_source`는 `CHECKOUT`, `BUNDLED_IN_ARTIFACT`, `OVERRIDE_FILE`, `NONE`이다. `note_sha256`은 읽은 원본 바이트의 해시다. 조건 상태/상세/배정, state terms 스냅샷, 심사와 결정 인덱스 본문 anchor는 `CAPITAL_FINANCIAL_TERMS.md`를 쓴다. 정책 상태/시뮬레이션은 `CAPITAL_SETTLEMENT_POLICY.md`, 각 결정 행은 자기 노트를 쓴다. 본문 해시는 집계 digest가 아니다. 읽을 수 없는 입력은 `NONE`/null이며 읽을 수 있는 무효 입력은 실제 출처·해시를 유지한다. 무효 결정 행은 `INVALID`, 누락 expected 행은 예외적으로 `PENDING`이다. 금융 조건 anchor 누락·무효는 본문 `NOT_BOUND`이며 가능한 행은 보존한다.

`--terms-note PATH`와 `--policy-note PATH`는 파일 override가 우선한다. 그 파일이 없거나 무효여도 번들로 돌아가지 않는다. 기존 `NOT_BOUND` 판정을 확인한다. `.pyz`는 빌드 시점 노트 바이트를 서빙하며 이후 체크아웃 편집을 추적하지 않는다. 노트 변경을 반영하려면 다시 빌드하고 manifest 해시를 대조한다.

`python3 scripts/smoke_release.py dist/capital-<version>.pyz`는 체크아웃 밖 임시 cwd에서 합성 advance 인출 → `sim_day` 진행 → 노트 기반 이자·나머지 확인 → 임시 workspace 재시작 후 동일 overlay digest·receipt·출처 확인 → 상환·종료를 검증한다. SIMULATED/provisional이고 `LOCAL_SIMULATION_ARTIFACT`, `signed:false`, `published:false`다. 운영·실자금·상위 채택 권한을 만들지 않는다. 법무·세무 항목은 전문가 검토 전 작업 가정이다.

<!-- /handbook-section -->

<!-- handbook-section:advance-case-dossier -->
### advance-case-dossier

운영 데스크에서 사례를 선택하고 **dossier 다운로드**를 누르면
`GET /api/cases/{advance_id}/dossier?instance_id=`로 한 사례의 JSON 문서를
읽는다. 형식은 `KIX_CAPITAL_CASE_DOSSIER_V1`, 라벨은 `SIMULATED`, 모드는
`READ_ONLY_CASE_DOSSIER`다. `projection:read`를 가진 organizer·auditor만
조회하며 observer·agent는 `403 ROLE_FORBIDDEN`이다. 실명·인증은 NOT_BOUND다.

기존 조회의 사례·원본 receipt chain·심사 기록·조건·오버레이 full-payoff
allocation quote·margin/covenant 상태·READ_ONLY_FIXTURE 정산 근거를 단일
잠금 아래 복사한다. 날짜는 기록된 `sim_day`이며 가정 날짜나 금액을 받지 않는다.
underwriting은 `DOSSIER_READ_ONLY` 역할의 rule evaluation copied for audit;
not a decision by the reader다. `proposal`·`approve_authority`는 규칙 출력이며
읽는 사람에게 심사 결정 권한을 주지 않는다. 장부와 operation_count는 바뀌지 않는다.

조건 미결합은 숫자 없는 `NOT_BOUND`, 조건 결합 후 미인출은
`NOT_APPLICABLE / NOT_DRAWN` 블록이다. 알 수 없는 사례는
`404 CASE_NOT_FOUND`, instance가 다르면 `409 SESSION_CHANGED`, 불필요하거나
중복된 질의는 `400 INVALID_ARGUMENTS`다. 저널 없는 receipt는 workspace 전체
목록이며 `case_association: NOT_INFERRED`로 표시한다.

`cut`은 상태·오버레이·fixture digest와 terms version을 담는다.
`dossier_digest`는 자신을 제외하고 기존 volatile session/time 키를 재귀적으로
제거한 canonical JSON의 SHA256이다. 같은 작업공간의 반복 조회는 동일 바이트다.
콘텐츠 해시는 원격 증명이나 인증이 아니다. 데스크 매니페스트 호환 여부와 독립적으로
다운로드하며 서버 문자열은 textContent로만 표시한다. JSON만 제공하고 PDF·복수
사례 묶음·evidence-pack 포함·실제 신원은 범위 밖이다.

고정 예제: `tests/vectors/dossiers/`, `python3 scripts/dossier_vectors.py --check`.
검증: `tests/test_dossier.py`, `tests/browser/case-dossier.spec.cjs`.
브라우저 사양은 organizer·auditor 각 1280px·375px 화면을 캡처한다.
<!-- /handbook-section -->

<!-- handbook-section:contract-invariants-claims -->

### contract-invariants-claims

`tests/contract_invariants.json` (`KIX_CAPITAL_CONTRACT_INVARIANTS_V1`) maps six `CLAIM_CONFORMANCE` rows to `CONTRACT_INVARIANTS.md` §3 INV-1..INV-5 at kix-protocol `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`. `capital/contract_invariants.py` observes the real CapitalService + FileWorkspace facade: twelve pinned seeds, concurrent duplicate ids, shared-face competing draws on demo-beta-festival/demo-gamma-tour, capacity `SIMULATION_CAPACITY` refusals without eviction, repay/cancel, advance_day, reopen and the crash-matrix SIGKILL boundary. Rust is a read-only contract source, nothing is vendored or executed upstream. Labels are `SIMULATED` / `CLAIM_CONFORMANCE`; finite traces prove no general correctness or bank exactly-once guarantee.

Run `python3 scripts/contract_invariants_check.py --execute`, then `python3 scripts/contract_invariants_check.py --check`. `--seed N` reproduces a sequence without modifying pins; `--write` explicitly regenerates the default seed digests after successful predicates. `--protocol-dir PATH` reads section needles only. No checkout gives citation `SKIPPED`; forbidden loopback bind gives `SKIPPED_LOOPBACK` for HTTP/SIGKILL, not a pass. Tests are `tests/test_contract_invariants.py`; sensitivity corrupts copies of observed traces. This is not an `upstream-claims` stage command.

INV-3 compares canonical receipt projection bytes after every later step, including reopen and errors. Command receipts retain the original instance_id; post-restart reads require the current session and reject the old session with SESSION_CHANGED. `inv.3.overlay_projection` is a `DOCUMENTED_DIVERGENCE`: replay rebuilds the overlay instance and omits overlay_state_digest, so those envelope fields and transport_duplicate are excluded. Operation payload fields remain covered and the initial overlay digest must equal the folded state digest. INV-5 retains claim/trade/currency/amount, drawn_exposure/draw_id/journal index and journal/overlay entries; repayment may lower outstanding exposure. These are mock reservation and capture facts, not money.

The pin consumer is declared but unregistered: `PENDING_NOTE_REGISTRATION`. Follow-up `upstream-repin-inventory-contract-invariants` registers `tests/contract_invariants.json` in binding-note §3.2 bound_tables and §3.6 default impact list, plus a decision_bindings test_module record for `tests/test_contract_invariants.py`. Stage5 durability and external authority stay `NOT_BOUND`.

<!-- /handbook-section -->

<!-- handbook-section:portfolio-cashflow-desk -->
### portfolio-cashflow-desk

`#desk`의 포트폴리오 현금 사다리는 `GET /api/portfolio/snapshot?instance_id=…` 한 응답으로 버킷, 미정 일정, 코버넌트 watch-list, 위험 타일, 연결된 advance 상세를 표시한다. 모든 데이터는 SIMULATED이며 `authenticated_source_cut=NOT_BOUND`다. 기존 `데스크 새로고침`과 `sim_day 진행`을 사용한다. 시계 진행은 기존 `POST /api/overlay/commands`의 `advance_day`뿐이다. 이 화면은 상환을 게시하지 않는다.

버킷 `0-7`, `8-30`, `31-60`, `61-90`, `91+` 안에서 `SETTLEMENT_CASH_IN` (정산 현금), `PRINCIPAL` (원금 상환), `CONTRACT_INTEREST` (계약 이자)를 별도로 읽는다. 서버의 `exact` KRW 분수를 그대로 표시하며 브라우저가 합계·나눗셈·반올림·버킷 재배정을 하지 않는다. 가용 현금 잔액을 만들지 않는다. 예측 계약 이자는 원장에 기장된 미지급 `interest_due_krw`와 다르다. 정산일이 없으면 `EXPECTED_DAY_NOT_PROVIDED`로 미정 일정에 표시하며 날짜를 추정하지 않는다. `NOT_APPLICABLE` 사례는 별도 목록에 서버 사유를 표시한다. 이 사례에 `legs`가 포함된 응답은 `INCOMPLETE`로 처리한다.

버킷 또는 watch-list의 사례 링크를 누르면 기존 `?case=…#desk` 주소와 사례 선택이 바뀌고, 같은 snapshot에서 나온 상세 영역으로 초점이 이동한다. 상세에는 단계, 등급, 기록된 `draw_day`, `maturity_day`, 원금, 흐름, 코버넌트의 `code`, `severity`, `detail`, facts가 나온다. 조건 롤업의 기본 draw_day를 기록일로 바꾸어 쓰지 않는다. `MATURITY_WINDOW`는 만기 후 `PAST_MATURITY`로 바뀌며 지난 일정은 `0-7` 버킷에 남는다. 만기 통과 자체로 상환을 실행하지 않는다.

`sim_day`, `snapshot_digest`, 가정, 행과 선택 상세는 함께 갱신한다. 이전 새로고침·역할 세션·데스크 이탈의 지연 응답은 버린다. 별도 오버레이는 sim_day와 overlay_state_digest가 일치할 때만 함께 표시한다. `INCOMPLETE`, null 절, `NOT_BOUND`, 잘못된 응답 또는 맞지 않는 절단면에서는 이전 예측 숫자·상세·타일을 지우고 진단을 표시한다. 별도 예측·코버넌트 API로 대체하지 않는다. 준비금 coverage와 funding_source의 `NOT_BOUND`, `RESERVE_POOL_NOT_BOUND`는 그대로 보인다. 코버넌트는 자문이며 applied=false, enforced=false다.

snapshot 조회 자체가 실패하면 `INCOMPLETE · portfolio snapshot unavailable`로 표시하고 이전 digest와 가정도 지운다. 서버가 다른 instance_id를 돌려주거나 절단면이 없을 때도 이전 숫자를 재사용하지 않는다. 시계 진행만으로 F04 state_digest가 유지되더라도 상세 사전점검은 snapshot 식별자로 이전 응답을 구분하며, 이전 역할 세션의 지연 응답이 현재 토큰을 바꾸지 않는다.

organizer와 auditor는 `projection:read`로 읽는다. auditor의 명령 조작은 숨겨지고 observer는 현금 사다리 금지 안내와 허용된 건강 정보를 본다. observer 세션은 snapshot 요청을 보내지 않는다. 데스크를 다시 열거나 역할을 전환하면 새 조회가 끝날 때까지 본문을 숨긴다. 상태 조회가 실패하면 오류 안내를 표시하고 본문은 숨긴 상태로 둔다. 새 접근 가능 영역과 링크는 기존 타임라인 뒤에 있어 기존 키보드 순서를 유지한다. 표는 375px에서 영역 안으로 스크롤된다. 접근성·CSP·서버 금액 소유권은 `tests/test_portfolio_cashflow_desk.py`, 실제 브라우저 동작과 지연 응답은 `tests/browser/portfolio-cashflow-desk.spec.cjs`로 검사한다. stdlib 루프백 여정은 HTTP offer/approve/bind/draw 뒤 시계 명령과 읽기만으로 만기 창·만기·만기 다음 날을 확인하고 F04 저널·영수증·노출·operation_count·state_digest 불변을 확인한다.
<!-- /handbook-section -->

<!-- handbook-section:coa-payment-writeoff-postings -->
### coa-payment-writeoff-postings

`GET /api/projection?mode=coa-candidate`는 오버레이 순서대로
`OVERLAY_REPAYMENT`, `OVERLAY_RECOVERY`, `OVERLAY_WRITEOFF`를 읽습니다.
납입 이자는 1000/1110, 부도 후 메모 이자 회수는 1000/4110 및 9790/9700 해제,
원금 회수는 1000/1100입니다. 상각은 원금 전액 5200/1100, 인식 이자 환입은
4100·4110/1110, 메모 이자 해제는 9790/9700이며 늦은 회수는 1000/4300입니다.
납입 원금은 기존 F04 분개에만 전기합니다. 미배분 현금은 후보 전용
9810 `MEMO_UNAPPLIED_CASH_HELD` / 9890 `MEMO_UNAPPLIED_CASH_CONTRA`입니다.
9790도 후보 전용이며 세 계정 모두 `adopted_in_note=false`입니다.

`GET /api/reconciliation?mode=coa-candidate`의 `payment_ledger_vs_projection`,
`recovery_ledger_vs_projection`, `writeoff_ledger_vs_projection`는 advance별로
누락·추가 분개까지 검사합니다. `interest_ledger_vs_projection`도 납입·상각 뒤
MATCHED여야 하며 `balance_groups`의 asset·sim_day별 차변과 대변이 같습니다.
읽기는 저장하지 않습니다. V1·manifest·golden은 그대로입니다.
모든 결과는 SIMULATED / `SYNTHETIC_UNADOPTED`, 세무·법률·운영 원장은 NOT_BOUND,
`policy_adopted=false`이며 수익인식 채택이나 실제 현금 수령 증빙이 아닙니다.
기존 UNBUILT_V1은 1190/5100을 전기하지 않습니다. 별도 V2 후보는 아래 loss-allowance-postings 절을 따르며 3100/3200은 무분개입니다.

검증: `tests/test_coa_payment_writeoff.py`의 seeded disposable-book,
combined-book, loopback GET, 변조·읽기 불변 검사를 실행합니다.
<!-- /handbook-section -->


### Facts 페이지 오프라인 확인 · SIMULATED

`GET /api/export/facts?instance_id=<현재 세션>&limit=100`은 `export:read`가
필요하다. 각 응답의 원본 바이트를 `page-0000.json`, `page-0001.json` 순으로
저장하고 `next_cursor`를 다음 요청의 `after`로 보낸다. null은 수집 종료일 뿐이며,
오프라인 검증 성공이 완료를 확정한다.
`GET /api/export/facts/schema`는 고정 열·폭·KRW 정수 단위 스키마다.
`python3 -m capital.verify --facts DIR`로 페이지 연결·행 해시·F04 재생·오버레이
fold와 두 링크 검사를 확인한다. 실패 시 종료 코드는 1이다.
`CUT_MOVED`와 `SESSION_CHANGED`는 수집을 중단한다. 저장소 오류 503이면 페이지가 없다.
원인을 확인한 뒤 새 디렉터리를 지정한 명시적 실행으로만 다시 시작한다.
빈 오버레이는 cut의 오버레이 키 자체가 없다. 동일 overlay_id의 원본 중복은
`duplicate: 1`로 남는다. `SIMULATED`, source_cut과 authentication은 `NOT_BOUND`이며
`k-stage7-authenticated-export`가 아니다. 해시를 모두 다시 만든 일관된 대체 장부는
탐지하지 못한다. 내장 fixture만 검증하며 import/resume은 제공하지 않는다.

<!-- handbook-section:facts-verifier-input-bounds -->

### facts-verifier-input-bounds

`python3 -m capital.verify --facts DIR`는 디렉터리 항목 4096개, 일치하는
`page-*.json` 2500개, 페이지당 8 MiB, 합계 64 MiB를 확인한 뒤 파일을 연다.
JSON 디코딩 전 중첩이 32단계 이하인지 확인한다(`capital.facts.INPUT_LIMITS`,
`verify_dir(..., limits=dict)`로 재정의 가능). 교차 검사
`capital.evidence_crosscut --facts DIR`에도 같은 상한이 적용된다.
심볼릭 링크·FIFO·디렉터리 등
비정규 페이지는 `lstat`에서 `INPUT_NOT_REGULAR:<file>`로 거절한다. `lstat`과
열기 사이의 교체에 대비해 링크를 따라가지 않는 논블로킹 플래그가 필요하다.
열기 전과 읽기 후에 파일 경로와 디스크립터의 장치·inode·크기·mtime·ctime을
대조해 관찰된 변경을 `INPUT_CHANGED:<file>`로 보고한다. 제자리 수정 탐지의
정밀도는 파일시스템 타임스탬프 해상도에 따른다. 예산 위반 사유는 `INPUT_DIR_ENTRIES`,
`INPUT_PAGES`, `INPUT_PAGE_TOO_LARGE:<file>`, `INPUT_TOTAL_TOO_LARGE:<file>`,
`INPUT_JSON_DEPTH:<file>`이며 `PAGE_SHAPE`·`*_MISMATCH`·`UNREADABLE` 같은 의미
불일치와 구분된다. 실패는 종료 코드 1이며 부분 성공 없고 사유에는 파일 이름만
담는다. 이 상한은 도입된 생산자 상한(`MAX_OPERATIONS=500`, `OVERLAY_MAX_ENTRIES=2000`,
`OVERLAY_ENTRY_MAX_BYTES=4096`, `ENVELOPE_MAX_BYTES=4 MiB`, 페이지 limit 1..500) 위에
여유를 둔 데모 기술 경계이지 금융 한도가 아니다. 최대 생성 export는 limit=500에서
페이지 5장(약 12 MiB), 최악 페이지네이션인 limit=1에서도 2500장(약 21 MiB)으로
기본값 안에 든다. 검증은 `tests/test_facts_bounds.py`가 고정한다.

<!-- /handbook-section -->

<!-- handbook-section:http-hostile-corpus -->

### http-hostile-corpus

`tests/vectors/http/`는 loopback 서버에 보내는 비정상 원시 요청 76건을 바이트로 고정한 코퍼스다. 각 파일은 요청 바이트(`request_b64`, 자리표시자 `__PORT__`·`__TOKEN__`만 치환)와 고정된 결과(`expect.status`, `expect.code`, 응답 접두·표지)를 담고, `tests/test_http_hostile.py`가 in-process `make_server(0)`에 replay한다. 매건 뒤에 `state_digest`·`operation_count` 불변과 `GET /api/health` 200을 다시 확인하고, 어느 응답에도 traceback·토큰·저장소 경로가 없어야 한다. `python3 scripts/http_hostile.py --write`가 같은 바이트로 다시 쓰고 `--check`가 어긋남·누락·예상 밖 파일에 1로 끝난다.

코퍼스는 Host(`127.0.0.1.evil`, 뒤점, IPv6, 중복·빈 값)·Origin(`null`, 외부, 뒤 슬래시)·`Sec-Fetch-Site` 위장, 경로 순회·인코딩 점·백슬래시·NUL·비UTF-8·absolute-form, 본문 초과(8192 초과 선언)·Content-Length 어긋남·중복·비숫자·청크 전송, 비UTF-8·BOM·NUL·중복 키·NaN·깊은 중첩 본문, 잘못된 Content-Type, 헤더 CRLF·폴딩·폭주·초장 줄, TRACE/OPTIONS/HEAD/CONNECT·소문자 메서드, 요청행 초과·잘못된 버전·HTTP/0.9 형태·빈 줄·파이프라인을 고정한다. 일부 결과는 의도된 stdlib 동작을 그대로 고정한다(501은 비JSON, `//`는 `/`로 정규화, HTTP/0.9 스타일은 상태 줄 없는 body-only 응답). 이 코퍼스가 서버 결함 하나를 잡았다: 잘못된 IPv6 authority가 든 target이 `urlsplit`의 `ValueError`를 던져 연결이 응답 없이 끊겼고, 이제 `400 INVALID_TARGET`으로 거절된다(`target-invalid-ipv6`, `target-unclosed-ipv6`가 그 두 벡터다). 새 라우트·TLS·공개 endpoint·인증 모델 변경·속도 제한은 범위 밖이다. 라벨은 `SIMULATED`다. 병합은 JunTae가 한다.

<!-- /handbook-section -->

### 만기 연장 · SIMULATED

1. 운영 데스크에서 인출된 건을 선택하고 다음 작업의 **만기 연장**을 확인한다.
   주최자(`organizer`, `overlay:command`)만 기록한다. 버튼에
   `aria-disabled=true`가 있으면 서버가 보낸 거절 사유를 먼저 읽는다.
   미해결 마진콜, 가속, 부도 적격일 도달, 미상환 원금 소진 또는
   `NOT_BOUND` 상태에서는 진행하지 않는다.
2. 서버가 표시한 범위 안에서 연장 일수를 입력한다. 기존 만기에서 최대 30일,
   인출일부터 합계 180일까지 한 번만 허용한다. 마지막 유예일까지 신청할 수
   있고 새 만기는 현재 `sim_day` 이상이어야 한다. 화면에 표시된 인원만큼
   서로 다른 모의 사람 승인 라벨을 쉼표로 구분해 입력한다. 실명·개인정보는
   입력하지 않는다. AI 제안은 승인에 포함하지 않는다.
3. **일회성 만기 연장 기록**을 누르면 `extend_maturity`가 현재 일자를 대조한 뒤
   `MATURITY_EXTENSION` 한 건을 기록한다. `SIM_CLOCK_STALE`이면 새로고침한다.
   이미 연장한 건은 `EXTENSION_LIMIT`으로 거절하고 사유는
   `EXTENSION_ALREADY_USED`로 표시한다. 응답이 끊기면 `UNKNOWN`을 유지하고
   원 요청 결과 조회로 `GET /api/overlay?operation_id=…`만 확인한다.
   일치하는 기록을 찾을 때까지 다시 보내거나 새 명령을 실행하지 않는다.
4. 포트폴리오·배분·현금 예측에서 `maturity_extended=true`와 새 만기를 확인한다.
   승인일까지의 연체이자와 지급 이력을 보존하고 이후 새 만기까지 인출 시
   티어의 계약금리를 쓴다. 새 만기 후 유예 10일을 다시 적용한다. 수수료는
   0원이며 F04 저널, 시계, 원금, 자금 이동에는 변화가 없다. 잠정 모의 조건이며
   법률·세무 판단은 전문가 검토 전의 작업 가정이다.

### 상환 데스크 · SIMULATED / UNVERIFIED_ASSERTED

`#desk`에서 organizer는 사례를 선택하고 양의 정수 모의 주장 금액과 선택적
합성 evidence_ref를 입력한다. 계좌·실명·실제 입금 근거를 넣지 않는다.
먼저 명시적 sim_day 진행으로 조건을 연결해야 한다. 연결 전에는
`REPAYMENT_TERMS_NOT_BOUND`를 표시하며 자동으로 시간을 진행하지 않는다.
**서버 배정 미리보기**로 연체이자·이자·원금·미배정 가정 금액을 확인한 뒤
**모의 상환 명시적 기록**을 한 번 누른다. 가정 조회는 기록된 draw_day와
sim_day를 쓰며 다른 화면의 가정 일자 입력을 사용하지 않는다.

미리보기는 현재 원금을 일정하다고 보는 가정이며 실제 배정을 보장하지
않는다. 실제 기록은 누적 이자, 이전 상환, 보유 현금을 사용하므로 결과가
다를 수 있다. 화면의 기록된 dues, 배정, receipt의 entry_no·F04 참조·합성
근거를 함께 확인한다. 모든 금액은 서버 결과이며 입금 검증이 아니다.
`UNVERIFIED_ASSERTED`는 주장 금액이다. `SIM_UNAPPLIED_MEMO`는 보유 메모이며
환불·해제 기능이 아니다. advisory close_gate와 가정 close_ready는 자동
종결이나 종결 정책 변경을 뜻하지 않는다. 기존 직접 F04 상환 경로와 dossier
다운로드는 별도로 유지한다.

응답을 잃으면 operation_id와 전체 명령이 브라우저에 남고 다른 명령을
차단한다. 서버를 재시작한 뒤에는 브라우저를 새로고침하고 **원 요청 결과
조회**를 누른다. 파일 작업공간에서 복원된 기록이 원 명령과 일치하면
UNKNOWN이 해소된다. 기록이 없거나 일치하지 않으면 재시작 뒤에도 쓰기
차단을 유지한다. 명령은 자동으로 재전송되지 않는다. 결과 확인 후 상태
새로고침에 실패하면 확인한 receipt는 계속 표시되며 다음 미리보기 전에
상태를 다시 조회해야 한다. SESSION_CHANGED·SIM_CLOCK_STALE도 성공한 상태
새로고침 뒤 명시적 미리보기가 필요하다. auditor는 읽기 전용 기록을 보고
observer·agent는 상환을 제출할 수 없다.

<!-- handbook-section:observation-http-fake -->

### observation-http-fake

`capital/observation_http.py`의 `ObservationHttpAdapter`는 `ObservationPort`의 opt-in 루프백 transport 연습용 구현이다(라벨 `LOCAL_FAKE_OBSERVATION`). `fold` 한 번은 `{"facts": [...], "bindings": [...]}` 배치를 `scripts/fake_observation.py`에 최대 한 번 POST한다. 그 가짜는 127.0.0.1에만 묶이는 stdlib 서버로 `LocalFakeObservation`에 위임하고, 인증·durable inbox·기록이 없다. 클라이언트는 비루프백 주소(`NON_LOOPBACK`)와 redirect(`REDIRECT_REFUSED`)를 거절하고 요청·응답·timeout 경계를 둔다. `drop`·`timeout`은 `OBSERVATION_UNAVAILABLE`, `malformed-json`·`duplicate-key`는 `INVALID_JSON`, `oversized`는 `REPLY_TOO_LARGE`, `alter-identity`는 `IDENTITY_MISMATCH`, `alter-execution`은 `FUNDS_EXECUTED`/`EFFECTS_CLAIMED`다. transport 실패는 빈 성공 fold가 아니고 자동 재시도도 없다. `tests/test_observation_http.py`가 같은 벡터와 결함을 확인한다. SIMULATED, `NOT_BOUND`, SEMANTIC_CONFORMANCE가 아니며 CAP-14·CAP-16은 그대로다.
<!-- /handbook-section -->

### 제한된 loopback facts 수집기 · SIMULATED

서버가 이미 로컬에서 실행 중일 때 다음을 실행한다. 출력은 체크아웃 및 원본
workspace 밖의 **새 디렉터리**여야 하고 부모 디렉터리는 미리 존재해야 한다.
기존 빈 디렉터리·파일·심볼릭 링크도 덮어쓰지 않는다.

```sh
python3 scripts/collect_facts.py --endpoint http://127.0.0.1:8765 \
  --out /tmp/capital-facts-run-001 --limit 100 --max-pages 1000 \
  --max-response-bytes 4194304 --max-total-bytes 67108864 --timeout 10
python3 -m capital.verify --facts /tmp/capital-facts-run-001
```

`--endpoint`와 `--out`은 필수다. endpoint는 정확히 `http://127.0.0.1:PORT`이고
끝 `/`만 선택 가능하다. 프록시 환경변수는 사용하지 않고, 같은 origin을 포함한
모든 redirect와 비loopback 목적지를 거절한다. GET만 사용하고 원본 workspace,
저널과 receipt는 변경하지 않는다. 한 번 받은 세션·합성 토큰만 사용하며 토큰,
bootstrap 본문·HTTP 헤더·요청 URL은 파일이나 수집기 진단에 남기지 않는다.
토큰을 포함한 페이지도 쓰기 전에 거절한다.

`--limit`은 1..500(기본 100)이고 수집 중 고정이다. 페이지 수 기본 상한은 1000,
응답 본문 바이트 상한은 4194304, bootstrap·오류 응답을 포함한 누적 본문 상한은
67108864다. 모두 양의 정수인 기술적 자원 제한이다. `--timeout`은 요청별 유한한
양수 초(기본 10)이며 느린 헤더·본문 수신도 전체 deadline 안에 끝나야 한다.
Content-Length 하나와 정확한 길이 뒤 연결 종료를 요구한다. 압축·chunked·모호한
framing은 거절한다.

원본 응답 바이트는 `page-00000000.json`, `page-00000001.json` 순서로 저장한다.
`next_cursor: null`은 다음 요청이 없다는 뜻이다. 기존 오프라인 검증기로 페이지,
F04 replay·overlay fold·링크·내장 fixture를 검증한 뒤에만 `COMPLETE.json`을
원자적으로 게시한다. 종료 코드 0과 `status: VERIFIED_COMPLETE`가 수집 완료다.
마커에는 순서·바이트 수·SHA256·검증 보고서가 있다. 나중에 사용할 때도 반드시
`python3 -m capital.verify --facts DIR`로 다시 검증한다. 마커는 이후 파일 변조를
막지 못한다. 로컬 디렉터리 권한은 0700, 파일은 0600이다.

`CUT_MOVED`, `SESSION_CHANGED`, 저장소 거절, timeout, 잘못된 페이지, 파일 쓰기나
검증 실패는 종료 코드 1로 끝나고 완료 마커를 남기지 않는다. HTTP 오류는 본문
대신 `HTTP_409` / `HTTP_503` 같은 상태만 진단한다. 인자 오류는 2다. 부분 파일이나
`.COMPLETE.tmp`가 남아도 완료가 아니며 resume하지 않는다. 게시 후 임시 링크
삭제만 실패하면 완료 마커와 임시 링크가 함께 남을 수 있다. 원인을 확인한 뒤
다른 새 디렉터리를 선택해 명시적으로 다시 실행한다. 자동 재시작·cursor reset·
명령 제출·polling·서버 snapshot 보관·workspace import는 없다.
`SIMULATED`, `source_cut: NOT_BOUND`, `authentication: NOT_BOUND`,
`stage7_authenticated_export: false`, `funds_executed: false`가 유지된다.
새 서명 체계·stage-7 인증·stage-5 내구성을 주장하지 않는다.

<!-- handbook-section:operator-health-desk -->

### operator-health-desk

운영 데스크(`#desk`)를 열면 맨 아래 진단 구역(`#desk-diag`)에 현재 역할로
조회할 수 있는 값이 표시된다. 데스크가 열린 상태에서 역할을 바꾸거나
데스크 새로고침이 끝나면 진단 값도 갱신된다. 직접 다시 조회하려면
`진단 새로고침`을 누른다. 기존 읽기 경로 네 개를 사용하며 백그라운드
폴링·자동 재시도·복구 조작은 없다. 새 라우트·권한·텔레메트리 스키마·
외부 exporter는 추가하지 않는다.

- `GET /api/health`의 `status`, `uptime_seconds`, `workspace_status`,
  `mode`를 그대로 보여 준다. `health:read`는 organizer·auditor·observer가
  가진다. 응답이 `LOCAL_OBSERVABILITY` 모양이 아니면 그 블록만
  `unavailable`로 둔다.
- 명령 용량은 `GET /api/state`의 `operation_count`/`operation_capacity`를,
  오버레이 용량은 `GET /api/overlay`의 `capacity`를 `현재/최대`로 표시한다.
  라벨 열은 서버 값 `DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY`다.
  현재 상태 절단면과 일치하는 오버레이 응답의 용량은 포트폴리오 snapshot이
  `INCOMPLETE`여도 표시한다. 오버레이 조회가 실패하면 용량을 `unavailable`로 둔다.
- `GET /api/metrics`의 `counters.commands`에서 op별 ACCEPTED/REJECTED를
  그대로 보여 준다. 반환된 receipt의 결과에 따라 세므로 수락된 요청의
  transport duplicate도 반환할 때마다 ACCEPTED에 더한다. 저널의 서로 다른
  명령 수와 다를 수 있다. `other.REJECTED`에는 receipt 없이 HTTP 400을
  반환하는 미지원 명령(`UNSUPPORTED_OPERATION`)도 포함된다.
  `rejections`, `operation_lookups`, `http_requests`(0이 아닌 경로만),
  `event_log`의 `enabled`·`written`·`errors`·`dropped`·`max_bytes`와
  `workspace`도 표시한다. 필수 카운터가 없거나 0 이상의 안전한 정수가
  아니면 해당 metrics 응답 전체를 표시하지 않는다. 유효한 건강 정보와
  용량은 그대로 표시한다. 외부 exporter·tracing·alerting·network_sinks는
  `NOT_BOUND` 행으로 둔다.

역할: organizer와 auditor는 `metrics:read`·`projection:read`가 허용한 전체
진단을 본다. observer는 `health:read`가 허용한 건강 정보만 보고 용량·
카운터 칸에는 서버의 `metrics:read` 거절 사유가 표시되며 `/api/metrics`와
`/api/overlay` 요청을 보내지 않는다. agent는 화면 역할이 없고 두 권한이
없어 제한 진단 요청은 `403 ROLE_FORBIDDEN`이다.

카운터는 프로세스 메모리에만 있고 서버 재시작 시 0부터 다시 센다.
`GET /api/metrics` 응답은 그 조회 요청 자신을 세지 않는다. 역할 전환을
시작하거나 서버의 instance_id가 바뀌면 이전 진단 값을 즉시 지운다.
진단 새로고침의 선행 조회(`GET /api/state`·`GET /api/evidence`)가
실패하면 이전에 성공한 값도 남기지 않고 건강·용량·카운터·이벤트 로그 칸
전체를 `unavailable`로 바꾼다. 현재 요청에서 세션 오류가 확인되면
이미 읽어 둔 값까지 모두 지운다. metrics 조회가 성공한 뒤 서버가 재시작해
overlay가 `403 LOCAL_TOKEN_REQUIRED`를 반환하거나 슬라이스만 새로고침해
`STALE_SESSION`이 표시되는 경우도 같다. 이때는 페이지를 다시 열어 새
로컬 세션을 조회한다. 자동 재시도나 복구·수리 조작은 없고 UNKNOWN 명령의
쓰기 차단은 유지된다. 세션 오류 없이 metrics 조회만 실패하면 명령 카운터에 실패 사유를
표시하고 이벤트 로그를 `unavailable`로 바꾼다. `health`의 `ok`는 대사
일치·내구성·출시 준비를 뜻하지 않으며 금융 근거·감사 증거·SLO가 아니다.

키보드 동선: Tab으로 `진단 새로고침`까지 이동(데스크 마지막 초점 순서)하고
Enter·Space로 다시 조회한다. 용량 칸은 `현재/최대`로 읽힌다. 조회 중에는
버튼이 비활성화되어 초점이 풀리므로 다시 Tab으로 버튼에 도달한다. 제어된
선행 조회 실패(라우트 차단)에서는 Tab·Enter 한 번으로 실패 안내와 전체
`unavailable` 표시를 확인하고, 차단 해제 뒤 Tab·Enter로 값을 되돌린다.
페이지를 열어 둔 채 로컬 서버를 재시작한 뒤 Tab으로 `등록부 새로고침 (GET)`에
이동해 Enter를 누른다. `STALE_SESSION`과 진단 전체의 `unavailable`을 확인한다.
재시작 시점별 동작은 `tests/test_health_desk.py`,
`tests/browser/operator-health-desk.spec.cjs`와
`tests/browser/slice-registry-desk.spec.cjs`에서 검사한다.
<!-- /handbook-section -->

### repayment-recovery-journeys (SIMULATED)

`python3 scripts/sim_journeys.py --check` runs ten Capital-local journeys in the
existing `integrated-journeys` stage covering T03-sim–T06-sim, N1-sim–N5-sim and C1-sim.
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

### C1-sim 마진 콜 기한 비교 (SIMULATED)

`python3 scripts/sim_journeys.py --journey C1-sim --check`로
`tests/golden/journey_c1_sim.json`과 대조한다. N1-sim과 같은 방식으로
`ScenarioReplaySource`에서 배분 전 환불을 한 번 재생한다.
이 단계는 `SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT`이며 일회용 장부에만 적용된다.
기한 당일의 장부와 정산 뷰를 세 벌로 복사한다. 각 분기의 `same deadline cut`
단계에서 `input_digest`, `quote_digest`와 두 장부의 다이제스트가 같은지 확인한다.

최소 치유 견적은 읽기 전용이다. organizer가 `post_repayment`로 상환을
기록하고 `advance_day`로 치유 여부를 평가한다. 아래 금액은 이 합성 사례에서만
관찰되는 값이다.

| 분기 | 납입과 배분 | 확인할 기록 |
| --- | --- | --- |
| 충분 | 6일에 1,305원 중 이자 55원, 원금 1,250원 | 납입 직후 `CALLED`다. 7일로 넘기는 명령이 시계를 옮기기 전에 6일자 `MARGIN_CURE`를 기록해 `CURED`가 된다. |
| 1원 부족 | 6일에 1,304원 중 원금 1,249원 | 원금이 기준보다 1원 많다. 7일로 넘어가면 `ACCELERATED`가 된다. |
| 기한 경과 | 7일 가속 후 연체이자 13원, 이자 55원, 원금 1,250원 | 이전 견적은 만료되고 새 치유 금액은 비어 있다. 현재 미납액으로 별도 납입해도 가속은 유지된다. |

각 분기의 `linked payment`에서 F04 operation ID와 영수증 참조를
`one F04 principal movement`와 맞춰 본다. 기한 경과 분기의
`DEFAULT_ELIGIBLE`은 제안이며 이때도 `DRAWN`이다. 이후 organizer가 별도로
`default`를 실행하면 새 상환은 `RECOVERY_LEDGER_ONLY`로 거절된다.
성공이 확인된 요청만 중복·충돌 검사에 사용한다. 응답을 잃으면 `UNKNOWN`으로
두고 기존 operation ID로 조회하며 재전송하지 않는다. 실자금 실행, 통합 및
상위 자격 주장은 모두 false다.

<!-- handbook-section:slice-registry-desk -->

### slice-registry-desk

`/#desk`의 **Claim-slice registry · 읽기 전용 검사**는 organizer와 auditor의
`projection:read` 조회 화면이다. observer 또는 권한 거절 세션은 등록부 GET을
보내지 않는다. 이 패널에는 명령 폼이 없고 command POST를 보내지 않는다.
`GET /api/overlay/slices`의 PROPOSED, OPEN, IMPAIRED, RESOLVED, VOID 행에서
검사 버튼을 누르면 서버의 `outstanding_krw`, `encumbered_face_krw`,
`served_krw`, `eligible_line_krw`, `exposure_krw`, `shortfall_krw`,
`recourse_received_krw`, `shadow_discount`, `shadow_price`, holder-first 및
lifecycle 플래그를 읽는다. recourse quotes 원본에는 `source_ref`,
`available_krw`, `amount_krw`, `waterfall_step`, `quote_ref`와 provenance가 있다.
은행 회수 실적·채권 소유권·실명 인증으로 해석하지 않는다.

청구 링크는 기존 정산 근거 행에 키보드 초점을 옮긴다. advance 연결은
현재 서버 사례의 claim_id 또는 settlement_id가 정확히 같은 경우에만
`?case=…#desk`의 타임라인·dossier로 이동한다. 일치 사례가 없으면
`no linked advance`다. beneficiary나 holder_role만으로 연결하지 않는다.
좁은 화면에서는 등록부 영역에 Tab으로 초점을 두고 가로 스크롤할 수 있으며,
검사 버튼은 Enter로 열고 상세 제목으로 초점을 옮긴다.

견적은 fixture의 청구·수취인을 선택하고 `expected_days`에 0 이상 정수 가정을
직접 입력한 다음 **견적 검사 (GET)**를 누른다. 자동 채택되는 금융 조건은 없다.
`quote_claim_id`, `quote_payee_label`, `expected_days`를 함께 보내며
`instance_id`를 이 경로에 추가하지 않는다. 서버 `quote.status`, `detail`,
`missing_inputs`, 크기·가격, `input_source`, `result_digest` 및
`registry_check`의 상태·순서 있는 codes·가용액·capacity를 그대로 표시한다.
SHADOW_NOT_BOUND, SHADOW_INPUT_UNKNOWN, SHADOW_INCONSISTENT는 사용할 수
없는 근거를 설명하며 없는 금액을 0으로 바꾸지 않는다. 액면·매입가·advance
노출을 브라우저에서 합산하지 않는다. capacity counts/bounds도 서버 보고값이다.

빈 등록부는 EMPTY, 정책 미연결은 NOT_BOUND, 용량 거절은 CAPACITY,
세션/역할/서버 인스턴스 오류는 STALE_SESSION이다. 입력 변경, 새로고침 시작,
역할 변경, 데스크 이탈은 기존 견적을 즉시 지운다. 상태 GET 실패·잘못된 JSON·
응답 shape 불일치·겹친 늦은 응답도 이전 견적을 현재값으로 복구하지 않는다.
일반 조회 실패는 데스크 새로고침 뒤 가정을 다시 검사한다. STALE_SESSION은
역할을 확인하고 **세션 다시 조회 · 페이지 다시 열기**로 명시적으로 페이지를
다시 열어 새 로컬 세션을 조회한다. 기존 세션 토큰을 조용히 재발급하지 않는다.
등록부 전후 overlay GET에서 instance·F04 digest·overlay digest·sim_day를
검사하지만 atomic snapshot이나 계속 유효한 견적을 보장하지 않는다.

모든 예시는 SIMULATED / SHADOW_NOT_APPLIED /
SIMULATION_ONLY_NOT_OFFERED_V1이다. 실제 집행·명의 이전·multi-payee 배분·새
금융 합계는 없다. 기존 parked shadow-policy workbench는 바뀌지 않는다.
테스트 `tests/browser/slice-registry-desk.spec.cjs`는 disposable memory registry와
명시적으로 표시한 합성 오류 응답으로 검증한다. 실제 PG·은행·KYC·제공자를
호출하지 않는다.

<!-- /handbook-section -->

<!-- handbook-section:risk-scenario-desk -->
### risk-scenario-desk

`#risk-comparison` 위험 시나리오 비교는 organizer/auditor의 `projection:read` 전용입니다.
observer/agent는 제한된 비교 요청을 보내지 않습니다. `GET /api/risk/scenarios` 목록의
`largest-advance-default`, `refund-shock`, `all-watch-breach`, `concentration-cap-hit`만 선택합니다.
`Capture / refresh comparison`은 `GET /api/portfolio/snapshot?instance_id=…` 기준선과
`GET /api/risk/scenarios/{id}`를 조회합니다. 선택 변경은 기준선을 유지하고 해당 시나리오만 읽습니다.
상단 상태 재조회·역할/세션 전환·명령 뒤 재조회는 진행 중 응답과 표시 결과를 무효화합니다.

결과는 SIMULATED_WHATIF / SYNTHETIC_UNADOPTED입니다. 서버 금액·비중·대사 차이만 표시합니다.
기준선의 risk_digest와 covenant_digest가 각각 baseline_risk_digest와 baseline_covenant_digest에
일치하고 완전한 snapshot 및 captured cut 검사를 통과해야 나란히 표시합니다. absent/null digest는
일치가 아닙니다. overlay 시계만 바뀌어 F04 digest가 같아도 비교는 stale일 수 있습니다.
REFRESH_REQUIRED가 나오면 결과가 지워지며 선택 변경으로 해제되지 않습니다. 명시적 캡처로만
복구합니다. INCOMPLETE는 completeness 사유를 유지하며 독립 위험 조회로 대체하지 않습니다.
NOT_BOUND와 not evaluated는 서버 사유를 유지하고 가상 숫자 결과·적용 버튼을 표시하지 않습니다.
null은 unavailable입니다. 준비금 자금원·coverage와 authenticated source cut은 NOT_BOUND입니다.
이것은 캡처된 비교이며 현재 상태를 계속 추적하지 않습니다. 자동 갱신, 정책 편집, 명령 실행,
새 시나리오, cashflow desk, slice servicing은 범위 밖입니다.

키보드 점검 (합성 fixture / 제어된 오류만 사용):

1. 내비게이션의 위험 시나리오 비교 링크를 Enter로 열고 Tab으로 selector에 이동합니다.
2. ArrowDown/ArrowUp으로 네 시나리오를 선택합니다. 선택 후 focus는 selector에 남습니다.
3. Tab으로 캡처 버튼에 이동하여 Enter 또는 Space로 조회합니다. 응답 후 버튼 focus가 유지됩니다.
4. Tab으로 스크롤 가능한 표 영역과 details summary에 이동합니다. summary에서 Enter로 펼치고
   Tab/방향키로 표를 읽습니다. 기준선과 projected sim_day를 구분하고 375px에서도 페이지 넘침이 없는지 확인합니다.
5. `tests/browser/risk-scenario-desk.spec.cjs`의 제어된 digest mismatch/네트워크 오류를 사용합니다.
   결과가 사라지고 live status가 REFRESH_REQUIRED 또는 조회/검증 실패를 알리는지 확인합니다.
   시나리오 선택만으로 stale이 풀리지 않아야 합니다. 명시적 캡처로 복구하며 응답이 focus를 빼앗지 않아야 합니다.
6. 역할 selector에서 observer로 전환합니다. 비교 결과가 사라지고 추가 제한 요청이 없어야 합니다.
   역할 selector focus가 유지되어야 합니다. auditor로 전환한 뒤 다시 명시적으로 캡처합니다.

검증: `tests/test_risk_scenario_desk.py`의 ComparisonHTTPTests와 ComparisonStaticTests,
`tests/browser/risk-scenario-desk.spec.cjs`의 keyboard/digest/role/error recovery 시나리오.

<!-- /handbook-section -->

<!-- handbook-section:shared-cap-utilization -->
### shared-cap-utilization

`GET /api/risk/shared-caps`는 기존 공유 한도의 읽기 전용 SIMULATED 보고서다.
`projection:read` 권한의 organizer/auditor 및 기본 organizer GET만 허용한다.
observer/agent는 `403 ROLE_FORBIDDEN`, 쿼리 인자는 `400 INVALID_ARGUMENTS`다.
`advance_principal_krw`는 F04 미상환 원금이며 `/api/risk`의 advance-only 합계는
유지된다. OPEN/IMPAIRED의 서비스·구상 수령 차감 후 잔여 액면만
`counted_slice_face_krw`에 포함한다. PROPOSED/RESOLVED/VOID는 0이다.
합계 `combined_policy_exposure_krw`는 `CONSERVATIVE_SLICE_FACE_POLICY_MEASURE`
(보수적 정책 지표)이며 매입가격·회계노출·가용현금과 구별한다. 담보 기초의
encumbrance는 별도 지표다. 기존 beneficiary/portfolio cap에서 합계를 차감한
`remaining_capacity_krw`는 음수일 수 있다. 한도와 같으면 PASS, 1원 초과면 FAIL이다.
`utilization_permille`는 합계 × 1000 // cap이다. 여유 한도는 실행 권한이 아니다.

`KIX_CAPITAL_SHARED_CAPS_V1` 응답의 `cut`에서 state_digest,
overlay_state_digest, fixtures_digest, policy_inputs_digest, inputs_digest 및
sim_day를 확인한다. 서비스 잠금 안에서 한 번 캡처하며 읽기로 영수증·두 저널·파일을
변경하지 않는다. 정책 누락/불일치, 손상된 저장소, 가변 fixture 또는 미지원 adapter는
`NOT_BOUND`와 null beneficiaries/portfolio로 표시한다. 진단 digest는 유지될 수 있다.
`authenticated_source_cut:NOT_BOUND`는 외부 인증된 스냅샷을 뜻하지 않는다.
SHADOW_NOT_APPLIED, SIMULATION_ONLY_NOT_OFFERED_V1, title_transferred:false,
legal_effect:NOT_ASSESSED, policy_adopted:false, funds_executed:false를 유지한다.
새 대출 한도·집행 변경·준비금 전기·slice lifecycle UI는 범위 밖이다.
SIMULATED / UNVERIFIED_ASSERTED provider capture 기록은 overlay/input digest를
바꾸지만 원금·slice 액면·공유 여유 한도를 줄이지 않는다. 후보 loss allowance도
이 정책 노출에서 차감하지 않는다. 두 projection의 조회는 저장소를 변경하지 않는다.

검증: tests/test_shared_caps.py::SharedCapsTests.test_all_lifecycle_states_agree_with_registry_and_u4
검증: tests/test_shared_caps.py::SharedCapsTests.test_exact_cap_and_one_won_over_match_admission_and_candidate_u4
검증: tests/test_shared_caps.py::SharedCapsTests.test_read_only_file_workspace_and_damaged_storage
검증: tests/test_shared_caps.py::SharedCapsTests.test_reader_writer_cuts_are_entirely_before_or_after
검증: tests/test_shared_caps.py::SharedCapsTests.test_recorded_capture_and_allowance_reads_preserve_shared_capacity

<!-- /handbook-section -->

## 오프라인 합성 이벤트 스트레스

`python3 scripts/event_stress.py --workspace DIR --spec events.json`은 캡처한
`workspace.json` 한 개를 감사하고 표준 출력으로 정규 JSON 보고서를 만든다.
README의 `CAPITAL_EVENT_STRESS_V1` 예제를 사용한다. 이벤트 구성원은 정확한
claim_id/trade_id/currency로 지정하며 각 시나리오는 같은 기준 캡처에서 독립적으로
시작한다. 추가 미결 환불 금액은 구성 채권마다 한 번만 적용된다.

채권별 적격 액면과 환불·수취인·반올림 증거, 인출별 기준/충격 차입기준·여유액·가상
마진 위반, 이벤트/포트폴리오 증감 및 계산 범위를 확인한다. 인출별 채권 문맥은
NON_ADDITIVE이므로 합산하지 않는다. 외부 구성 채권과 미금융 픽스처도 채권 범위에
남는다. 미금융 채권에 금리나 차입 권한을 만들지 않는다. 공유 배분·환불 매핑·보유자·
슬라이스 의미가 미확정이면 해당 값과 종속 합계는 null이다. PARTIAL은 전체 안전을
뜻하지 않는다. 잘못된 구성원이나 용량 초과는 전체 요청을 거절한다.

COMPLETE는 종료 0(가상 위반도 포함), PARTIAL/UNAVAILABLE/REJECTED는 종료 1,
인수 오류는 종료 2다. 입력·정책·요청 해시로 계산 자료를 구분하지만 과거 정책 인증은
NOT_BOUND다. 모든 값은 SIMULATED/provisional이며 applied=false,
funds_executed=false, workspace_mutated=false, production NOT_AUTHORIZED다.
원본 파일·원장·시계는 바뀌지 않으며 실제 지급·환불·권리확인이나 검색 최적화가 아니다.
`python3 scripts/event_stress_vectors.py --check`로 합성 고정 벡터를 검증한다.

### Local upstream re-pin evidence / 로컬 리핀 증거

```sh
python3 scripts/upstream_repin_check.py --check --root .
python3 scripts/upstream_repin_check.py --baseline BASELINE --candidate CANDIDATE --evidence EVIDENCE.json
```

정책 권위는 `docs/decisions/CAPITAL_UPSTREAM_REPINS.md`의 여덟 ADOPTED 항목이다.
단독 검사는 지정 root의 HOLD 목록을, 비교는 명시한 baseline의 정책을 소비한다.
후보는 정책 범위·증거 의무를 줄일 수 없다. `EXECUTABLE_VENDOR`는 manifest와
vendor 바이트, `EXECUTABLE_CITATION`은 지정 인용 소비자를 구속한다.
`RESEARCH_BASELINE`은 별도 역사 출처이며 실행 핀에 맞춰 일괄 치환하지 않는다.
정정은 원래 출처와 digest, 날짜·이유·대체 근거를 함께 남긴다.

증거 JSON과 해시된 로컬 로그는 두 snapshot 밖에 둔다. 후보 전체 digest와
각 영향 표·벡터·골든·현행 참조 문서·binding의 재생성 증거 및 등록된 명령별
결과가 필요하다. 같은 바이트 결과에도 재생성 증거가 필요하며, 수동 재구성은
주장별 source 근거와 독립 기대값이 필요하다. 인용 검사는 명시한 로컬
source_material 자료를 대상으로 성공해야 한다. `SKIPPED`는 성공이 아니다.
checker는 네트워크·pin 전환·복구·후보 코드 실행을 수행하지 않는다.

`HOLD`는 현행 유지, `EVIDENCE_COMPLETE`는 검토용 완전성이다. 결과는
`SIMULATED` / provisional이며 checker **does not authenticate an adoption receipt**.
승인·채택·seam·영수증 인증은 계속 `NOT_BOUND`다. exit 0은 HOLD 또는 증거 완전,
exit 1은 findings/입력 오류, exit 2는 인자 오류다. 상세 입력 계약은
[INTEGRATION.md](INTEGRATION.md#local-upstream-re-pin-evidence)를 따른다.
`upstream-repin-inventory-contract-invariants`의 `PENDING_NOTE_REGISTRATION`은
별도 후속이며 이 checker가 범위를 확장하지 않는다.

<!-- handbook-section:servicing-deadline-agenda -->

### servicing-deadline-agenda

상환 관리 일정을 확인할 때 `DIR`을 로컬 모의 작업공간으로 지정한다.
첫 명령은 JSON을 출력한다. 두 번째 명령처럼 HTML을 저장할 때는 셸이
출력 파일을 먼저 열기 때문에 **작업공간 밖의 새 파일**을 선택한다.

```sh
python3 -m capital.servicing_calendar --workspace DIR
python3 -m capital.servicing_calendar --workspace DIR --horizon-days 0 --html > /tmp/servicing-agenda.html
```

원본을 한 번 읽고 같은 바이트를 감사·복원한다. 잠금, 시계 변경, 자동 실행,
알림은 없다. 날짜는 모의 일자 `sim_day`다. 기본 조회 범위는 기록된 기준일부터
30일 뒤까지이며 양끝을 포함한다. `--horizon-days`는 0~366을 받는다.
0이어도 미해결 만기와 열린 적격일은 원래 날짜로 한 번 표시한다
(`OPEN_AT_START`). 지난 이자 발생 중단일은 이월하지 않는다.
전체 상한은 128행이다. `truncated`가 참이면 `omitted_count`로 생략 건수를 확인한다.

1. 날짜별 표에서 사례와 조건을 읽고 **기준 기록과 규칙**을 펼쳐 인출·호출·부도·종결
   기록의 위치를 대조한다. `RECORDED`는 기록된 날짜이고 `POLICY_FROM_RECORDS`는
   기록에 약정 규칙을 적용한 날짜다. `CONDITIONAL_BOUNDARY`에는 추가 조건이 있다.
2. 호출 기한 당일까지 해소할 수 있다. 기한을 넘겨 미해소 가속이 기록되면
   기존 만기와 호출 기한 중 이른 날을 적용한다. 원금이 남아 있고 이자 발생이
   계속되면 만기 다음 날부터 연체이자 적용이 가능하다. 유예기간 마지막 날의
   다음 날부터 부도 시간 요건을 충족한다.
3. 부도 적격일과 실제 부도 기록일을 구별한다. 예를 들어 36일에 적격이 되고
   42일에 부도를 기록했다면 90일 대기 후 132일부터 이자 발생을 제외한다.
   같은 날 상각 적격 여부를 검토한다. 상각 전에는 잔여 원금과 회수 순서의
   근거, 권한을 별도로 확인한다. 완납한 경우 종결 기록이 있어야 중단일이 정해진다.
4. **날짜 미확정**에서 사유를 확인한다. 아직 부도나 종결이 기록되지 않은 경우와
   이미 수락한 명령의 일자를 확인할 수 없는 경우를 구별한다. 기준일 자체가
   없으면 `CLOCK_DAY_UNKNOWN`이다. `events=null`을 0건으로 해석하지 않는다.

모든 결과는 `SIMULATED`이며 `execution_authorized=false`다. 적격일이 지나도
승인이나 실행을 의미하지 않는다. `COMPLETE`는 종료 코드 0, 그 밖의 결과는 1,
인자 오류는 2다. [출력 계약](INTEGRATION.md#servicing-deadline-agenda)에서
상태와 증거 항목을 확인한다.

<!-- /handbook-section -->

<!-- handbook-section:vintage-servicing-report -->

### vintage-servicing-report

`python3 -m capital.vintage --workspace DIR`는 `workspace.json`을 한 번만
읽고 같은 바이트를 감사한 후 메모리에서 복원한다. 원본을 잠그거나 저장하지
않는다. 기본값은 0일부터 30일 단위 12개 구간이다. 30일부터 89일까지는
`python3 -m capital.vintage --workspace DIR --cohort-start-sim-day 30 --cohort-count 2`로
조회한다. 시작일은 0 이상의 30의 배수이고 구간 수는 1~12다.

`source`에서 기준일과 두 저널의 끝 위치, 원본 해시를 확인한다. 인출일이
29일이면 첫 구간, 30일이면 둘째 구간에 들어간다. 종료일 전인 구간은
`OPEN_COHORT`다. `inventory`의 전체 인출 건수와 원금을 조회 구간,
`outside_range`, `unassigned`로 나누어 대조한다. 인출일 기록이 없거나
서로 맞지 않으면 `UNASSIGNED_DRAW_DAY`로 남기고 만기나 첫 납입일로 추정하지 않는다.

종결·부도·상각 뒤에도 원래 인출 건수와 원금이 분모에 남는다. 상환의 원금은
F04에서 한 번만 센다. 상각 전 회수는 기록된 배분에서 원금만 반영하고,
상각 뒤 회수는 `UNALLOCATED_BY_POLICY`로 잔존 청구권에서만 차감한다.
연체 일수와 부도 명령은 별도로 확인한다. `value`가 null이면
`ZERO_DENOMINATOR`와 `INCOMPLETE_EVIDENCE`를 구분하고 지표별 완전·누락
건수와 확인된 소계를 함께 본다.

`COMPLETE`는 종료 코드 0이다. 증거 부족, 감사·대사 실패, 범위 초과는 1,
명령행 형식 오류는 2다. `SIMULATED` / `DESCRIPTIVE_ONLY`인 잠정 결과이며
현재 로컬 정책 해시는 과거 정책을 인증하지 않는다. 실제 투자 성과·회계 인식은
`NOT_BOUND`다. 법률·세무 가정은 전문가 검토 전 잠정값이다.
`python3 scripts/vintage_vectors.py --check`로 `tests/vectors/vintage.json`을
변경 없이 검사한다.

<!-- /handbook-section -->

<!-- handbook-section:residual-obligations-report -->

### residual-obligations-report

`python3 -m capital.residuals --workspace DIR`는 `workspace.json`을 한 번만
캡처하고 동일 바이트를 오프라인 감사한 뒤 메모리로 복원하여
`KIX_CAPITAL_RESIDUAL_OBLIGATIONS_V1` canonical JSON을 출력한다. Python stdlib만
사용하며 `SIMULATED` / `READ_ONLY_RESIDUAL_REGISTER`이다. 저장·잠금·회수 실행은 없다.

FSM 종결은 모든 의무의 소멸을 뜻하지 않는다. 원금 상환 후 CLOSED여도 미지급
계약/연체이자 또는 미배정 현금이 남을 수 있다. DEFAULTED와 상각은 회수 후 잔존
청구권의 소멸을 증명하지 않으며 IMPAIRED 슬라이스에도 잔액이 남을 수 있다.
`closed_unpaid_interest`, `unapplied_cash`, `defaulted_unwritten`,
`post_writeoff_residual_claims`, `impaired_slice_residuals`를 각각 조회한다.

행은 케이스/슬라이스 신원, 종결 상태, 기존 fold 값, 원본 저널의 인덱스/ID를
보존한다. 각 금액 열은 독립적으로 대사·합산하며 총괄 합계는 없다. 미배정 현금으로
다른 케이스를 상계하지 않고 F04 노출을 동일 잔존 청구권에 더하지 않으며 슬라이스
shortfall과 outstanding을 더하지 않는다. 원 미만 유리수는 합계에서 제외한다.

증거 부족은 0이 아닌 `NOT_BOUND`/null이다. 금액별 알려진 소계와 미확인 행 수를
함께 표시하며 확인된 0행도 보존한다. 슬라이스는 해당 claim이 포함된 마지막 기록
witness만 사용하고 payee 줄·baseline이 없으면 과거 witness나 현재 fixture로
대체하지 않는다. `claim_view_sha`와 witness 참조를 보존하며 이후 정산은 `NOT_BOUND`다.

`COMPLETE`는 선언된 기록 모집단의 감사·대사 완료만 뜻한다. 인증·전체 정산 이력·실제
지급을 보장하지 않는다. 금액 증거 누락이나 대사 불일치는 `INCOMPLETE`, 감사/복원
실패는 `AUDIT_FAILED` 및 sections null이다. 종료 코드는 각각 0, 1, 인자 오류 2다.
동일 파일 바이트·입력 경로·로컬 감사 입력이면 출력도 동일하며 감사의 기존 경로와
saved_at/saved_by_instance는 그대로 남긴다.

면제, 환불/현금 해제, 추심, 슬라이스 상각, 법적 회수 가능성, 회계 인식은 결정하지
않는다. 새 영속 포맷·명세서 재분류·외부 호출은 없다. HTTP route, application
navigation, desk, served-UI 변경은 없으며 별도 read-only offline HTML renderer가
기존 보고서를 소비한다.

<!-- /handbook-section -->

## 운영자 명령 사유 (`operator_reason`)

선택 필드 `operator_reason`은 organizer의 F04 명령과 기존 overlay 명령(시계, 상환, 회수, 슬라이스, 외부 사실, 만기 연장 제외)의 최상위에 붙이는 free-form operator context다. Printable ASCII 0x20–0x7E, 1–200자만 받는다. 빈 문자열·null·비문자열·제어문자·비ASCII·201자 이상은 apply나 idempotency 조회 전에 400 `INVALID_REASON`이다. 기존 clock `reason`은 별도 필드다. no personal data: 개인정보를 적지 않는다. not authentication or approval evidence: 인증이나 승인 증거가 아니다. 필수 사유나 추가 승인자는 도입하지 않는다. agent는 사유를 제안에 붙일 수 없고 organizer만 자신의 명령 receipt에 기록한다. UI 입력란은 추가하지 않으며 두 desk의 timeline은 사유를 text node로 표시한다. 작업공간 시계와 F04 사례가 연결되지 않은 fixture의 사유는 선택한 사례가 없어도 표시한다. 거절된 명령과 성공한 `reconcile`은 F04 저널 행이 없으므로 두 데스크에서 특정 사례나 순서를 부여하지 않고 작업공간 영수증 목록에 사유를 표시한다.

F04 receipt의 선택 키는 journal fingerprint 밖에 둔다. 재전송의 사유가 달라지면 409 `IDEMPOTENCY_CONFLICT`다. Overlay entry와 재구성 receipt에 사유가 남는다. 외부 사실 재전송에서 사유가 달라지면 409 `FACT_IDEMPOTENCY_CONFLICT`다. 외부 사실과 슬라이스는 JSON 이스케이프 전 문자열당 64바이트 한도를 적용한다. 다른 조건을 충족한 새 명령이라도 사유가 65–200자이면 409 `SIMULATION_CAPACITY`이며 `scope`는 각각 `external_facts`, `claim_slice_registry`다. 전체 작업공간과 엔트리 용량에는 JSON escaping 후 크기로 합산하므로 200자 이하도 1,024-byte repayment entry 한도를 넘으면 409 `SIMULATION_CAPACITY` (`REPAYMENT_ENTRY_MAX_BYTES`)다. envelope version과 금융 한도는 바뀌지 않는다.

복원할 때도 사유 유무와 관계없이 작업공간 전체는 4 MiB, 오버레이 엔트리는 각각 4,096바이트까지 허용한다. 모든 상환 엔트리에는 1,024바이트 한도가 적용된다. 용량은 정규화한 JSON으로 계산한다. 슬라이스 명령을 접수하거나 복원할 때는 별도로 읽은 레지스트리 정책에 따라 이스케이프 전 사유 길이도 확인한다. 저장된 제안의 `max_string_bytes`를 늘려도 제안과 후속 명령의 사유 한도는 64바이트로 유지된다. 한도를 넘거나 슬라이스 사유에 적용할 정책 한도를 확인할 수 없으면 체크섬이 일치해도 `WORKSPACE_UNREADABLE`로 복원을 중단한다. 이때 오프라인 감사는 `service_restore`에서 실패하고 증거 팩은 `INCOMPLETE`로 표시된다.

Offline workspace audit의 선택 `operator_reasons` 블록은 count와 F04 operation id / overlay id별 사유의 SHA256을 제공한다. Evidence pack의 manifest 및 workspace audit section digest에도 포함된다. 원시 변조는 checksum으로, 잘못된 형식의 reseal은 restore 검증으로 검출한다. 유효한 사유로 바꾸고 unkeyed checksum을 다시 계산한 경우 이전 신뢰 digest와 비교하거나 DEV_ONLY shared-HMAC manifest로 검증해야 한다. 이것은 원격 인증 증거가 아니다.

<!-- handbook-section:exposure-basis-bridge -->

### exposure-basis-bridge

`python3 -m capital.exposure_bridge --workspace DIR`는 `workspace.json`을 한 번
캡처하고 동일 바이트를 감사한 뒤 메모리에서 복원한다. 출력은 읽기 전용
`SIMULATED` JSON이다. `source`에서 파일 SHA-256, payload SHA-256, F04와 overlay
상태 digest, `sim_day`, 감사 결과를 확인할 수 있다. 각 대사 항목에는 원본 저널의
0부터 시작하는 인덱스와 항목 ID가 있다. 동일한 overlay ID는 최초 항목만 센다.

F04의 실행 원금은 부도 시점에 고정된다. 부도 시 원금 90,000원과 기록된 이자
172원에 1,000원이 회수되면 이자 172원과 원금 828원이 줄어든다. F04 노출은
90,000원이고 회수 원장의 원금은 89,172원이다. 이후 이자 2,198원이 기록되고
상각 직전 100원을 회수하면 상각 시 잔존 청구액은 91,270원이다. 이후 회수
300원과 700원은 총 잔존 청구액을 90,270원으로 줄인다. 상각 뒤 회수액은 원금과
이자로 배분하지 않는다. 같은 날의 기록도 원본 overlay 순서로 대사한다.

원금을 전액 상환해도 명시적으로 종료할 때까지 F04 상태는 `DRAWN`이다.
이 기간에 가속 이벤트를 기록해도 이미 발생한 이자는 유지된다.
`CLOSED`의 미지급 계약이자와 연체이자는 F04 노출과 별도로 확인한다. `amounts`는
검증된 정수 원화 금액이며, 근거 부족이나 대사 불일치 시 해당 금액은 null로 표시한다.
각 시뮬레이션 시계 진행 시점의 F04 원금에서 이전 부도 후 회수 원금을 빼고,
그 잔액과 이자 게시 기간을 저널과 대조한다. 실행 전에 약정과 시계가 기록되어 있고
같은 날 전액 상환할 때까지 게시가 필요한 시계 진행이 없었다면 이자 0원을 검증한다.
원금 전액 상환·회수 시점까지 확인하며, 부도 건의 이자 누적은 기록된 상각 적격일을
상한으로 한다. 부도 앵커 누락은 `DEFAULT_ANCHOR_NOT_BOUND`, 이자 게시 누락이나 원금 불일치는
`ACCRUAL_NOT_BOUND`로 표시한다. 인출 영수증과 재생된 F04의 정산 게이트를
대조하고, 채택 약정 버전에서 등급·이율·표준 만기일을 가져온다. 저널의
가속 및 부도 이벤트를 반영한 만기로 계약일수와 연체일수를 나누고,
약정의 분모로 누적 이자를 다시 계산해 원 단위 게시액을 검증한다.
사용한 약정 문서의 해시는 `terms_note_sha256`에 기록한다. 약정이나 인출 근거가
부족하면 `TERMS_BINDING_NOT_BOUND`로 표시한다. 만기·이율·회수 근거 또는
일수 배분·누적 분수·게시액이 일치하지 않으면
`ACCRUAL_ARITHMETIC_DIFFERS`로 표시하며 관련 금액은 null이다.
확인된 0원과 검증되지 않은 금액의 구분을 위해 `checks`와 `fold_values`를
함께 본다. 여러 잔액이 겹치므로 포트폴리오에는 행 수만 제공한다. 의무 목록은
`residual-obligations-report`에서 조회한다. 인증·실제 지급·회계 인식은 `NOT_BOUND`다.

종료 코드 0은 `COMPLETE`, 1은 `INCOMPLETE` 또는 `AUDIT_FAILED`, 2는 인자 오류다.
감사 또는 메모리 복원에 실패하면 `rows`는 null이다. 세부 계산식과 필드는
[INTEGRATION.md](INTEGRATION.md#exposure-basis-bridge)를 참고한다.

<!-- /handbook-section -->

<!-- handbook-section:recovery-order-review-page -->

### recovery-order-review-page

같은 정산 재원을 여러 선지급 건이 사용할 때, 처리 순서에 따라 어느 건의
청구액이 얼마나 남는지 확인한다. 아래 예시는 재원이 소진되는 모의 자료다.
셸이 출력 파일을 먼저 여므로 **원본 작업공간 밖의 새 경로**를 사용한다.

```sh
python3 -m capital.recovery_compare --workspace tests/vectors/recovery_compare/exhaustion --spec tests/vectors/recovery_compare/exhaustion/orders.json > /tmp/recovery-comparison.json
python3 -m capital.recovery_review --report /tmp/recovery-comparison.json > /tmp/recovery-review.html
```

기존 비교 JSON이 있으면 두 번째 명령만 실행한다. 표준 입력은 `--report -`로
지정한다. 렌더러는 작업공간을 열거나 리허설을 다시 실행하지 않는다. UTF-8
HTML을 로컬에서 열고 Tab과 Enter로 링크를 따라가거나 근거를 펼친다.

1. **기준 작업공간**에서 `sim_day`, 원본·맥락·요청 해시와 감사 결과를 확인한다.
   원본 영수증과 오버레이 기록은 캡처 당시의 근거다. 해시로 자료를 대조할 수
   있지만 출처나 승인자의 신원을 인증할 수는 없다.
2. **시나리오 비교**에서 입력 순서별 회수 합계, 소진 재원, 사유별 거절 건수를
   확인한다. 시나리오 이름을 선택하면 해당 시도로 이동한다. 각 순서는 같은
   시작 잔액을 사용한다. 순서 사이에 회수액을 합산하지 않는다.
3. **시도 순서와 배분**에서 재원 가용액과 청구 잔액의 전후 값을 대조한다.
   `NO_EFFECT / SOURCE_EXHAUSTED`는 가용액이 소진된 경우다.
   `REFUSED / BENEFICIARY_MISMATCH`는 수취인이 달라 거절된 경우다.
   미평가 항목과 기록된 0원을 구별한다. `POST_WRITEOFF`에서 회수하면
   잔여 청구액이 줄고 배분은 `null`로 남는다.
4. **공유 정산 재원**에서 청구와 수취인별 적격액 O, 기존 사용 C, 보유자 보호 H,
   모의 사용 R과 잔액을 확인한다. 각 시나리오의 `SIMULATED_SCENARIO_RECEIPT`와
   `APPLIED`는 해당 메모리 사본의 결과다. 원본에 저장되지 않는다.
5. **시나리오 간 차이**는 먼저 입력한 순서에서 나중 순서를 뺀 보고서의 원 단위
   값이다. 부호는 증감 방향만 나타낸다. 순위나 우선권을 정하지 않는다.

비교 전체가 `COMPLETE`이면 개별 거절이 있어도 종료 코드는 0이다. 전체가
`REFUSED` 또는 `UNSUPPORTED`이면 사유와 확인 가능한 근거만 표시하고 1로
종료한다. 이때 합계와 차이를 0원으로 해석하지 않는다. 잘못된 입력은 HTML
없이 종료 코드 1, 인자 오류는 2다. 모든 결과는 `SIMULATED_DISPOSABLE_COMPARISON`이며
`persisted=false`, `executionAuthorized=false`, `funds_executed=false`다.
페이지에는 기장 기능과 외부 요청이 없다. 상계와 보유자 우선순위는 전문가
검토 전의 잠정 가정이다. [비교 입력과 증거 계약](INTEGRATION.md#recovery-order-rehearsal)을 참고한다.

<!-- /handbook-section -->

<!-- handbook-section:origination-review-page -->

### origination-review-page

미인출·미종결 사례를 검토할 때 다음 명령으로 한국어 페이지를 저장한다.
셸이 검사 전에 출력 파일을 여므로 **원본 작업공간 밖의 새 경로**를 선택한다.
아래 예시에서 `DIR`은 검토할 작업공간이다.

```sh
python3 -m capital.origination_html --workspace DIR > /tmp/origination-review.html
```

명령은 `capital.origination.report_workspace`를 한 번 호출해 같은 시점에
기록한 사례와 근거를 읽는다. 작업공간을 잠그거나 수정하지 않는다. 기존
`KIX_CAPITAL_ORIGINATION_READINESS_V1` JSON이 있으면
`python3 -m capital.origination_html --report FILE`을 사용한다. 표준 입력은
`--report -`로 지정한다. 이때 원본 경로를 다시 열지 않는다. 두 방식 모두
UTF-8 HTML을 표준 출력으로 보낸다. 파일에 작업공간 경로, 사례 ID와 금액이
남으므로 보관 위치에 유의한다.

저장한 파일을 브라우저에서 직접 연다. 서버, 외부 리소스, 스크립트, 입력
양식이 없다. Tab으로 링크를 선택하고 Enter로 이동한다. 검토 요약의 건수는
해당 결과의 첫 사례로, 목록의 사례 ID는 개별 검토로 연결된다. 두 요약은
같은 사례를 서로 다른 기준으로 나눈다. 각 기준의 건수 합을 전체 건수와 대조한다.

- **F04 인출 미리보기**에서 `WOULD_REJECT`와 `NOT_APPLICABLE`의 사유를
  확인한다. `WOULD_ACCEPT`도 슬라이스 제약 등 모든 실행 조건을 검사하지
  않으며 여러 사례의 동시 인출 가능성을 보장하지 않는다.
- **심사 의견**은 자문이다. 인출 미리보기를 통과해도 `DECLINE`이 나올 수
  있다. 첫 미충족 항목과 U1–U6 표의 원문 사유, 금액을 확인한다. `APPROVE`는
  권고에 그친다. 이 페이지에서 승인·인출 명령을 보낼 수 없다.
- **부족한 근거**에서 기준액 미확정과 정책 근거 누락을 구별한다.
  `NOT_BOUND`이면 심사 의견과 한도 수치를 추정하지 않는다. 원본과 정책 근거의
  해시를 보관 자료와 대조한다. 구조와 참조 검사만으로 보고서의 진위나
  과거 적용 정책을 인증할 수 없다. 모의 평가 역할에도 실제 권한은 없다.

모든 결과는 `SIMULATED`다. `COMPLETE`는 목록 검토 완료로 종료 코드 0이다.
`INCOMPLETE`와 `AUDIT_FAILED`는 진단 페이지를 출력하고 1로 종료한다.
감사·복원 실패로 사례 수를 확인할 수 없으면 0건으로 해석하지 않는다.
잘못된 JSON이나 일관성이 깨진 보고서는 HTML 없이 종료 코드 1, 인자 오류는 2다.

`python3 -m unittest discover -s tests -p test_origination_html.py -v`와
`python3 scripts/docs_surface.py --check`로 확인한다.

<!-- /handbook-section -->

<!-- handbook-section:residual-obligation-review-page -->

### residual-obligation-review-page

`python3 -m capital.residual_review --workspace DIR > /tmp/residual-review.html`
명령은 `capital.residuals.report_workspace`를 한 번 호출하고 self-contained UTF-8
HTML을 stdout에 출력한다. 반드시 source workspace 밖의 경로에 저장한다. 실패해도
진단 HTML이 출력되므로 셸 종료 코드를 함께 확인한다: COMPLETE 0,
INCOMPLETE/AUDIT_FAILED 1, 인자 오류 2. 브라우저에서 저장 파일을 로컬로 연다.
서버·HTTP route·application navigation·desk·served-UI 변경은 없다.

5개 native table의 제목과 열 머리글로 독립 금액을 비교하고 fragment navigation으로
이동한다. details를 펼쳐 case/slice 신원, reasons, basis, remainders, 7개
fold_values 블록과 원본 저널 journal/index/entry_id/kind/after_journal_index/sim_day를
확인한다. index는 0부터 시작하며 F04 날짜 null은 not recorded다. CLOSED,
DEFAULTED, 상각 후에도 잔존 의무와 원본 저널 참조가 남는다.

known_subtotal_krw, unknown_rows, total_krw는 각각 별도 표시한다. NOT_BOUND — unknown은
0이 아니며 정확한 원 미만 분수는 정수 합계에서 제외한다. 범주 총합, cash netting,
F04 노출 추가, shortfall + outstanding 합산은 없다. 감사/복원 실패의 unavailable
모집단은 감사된 empty 모집단과 구분한다. NOT_CHECKED 대사와 감사 메타데이터·해시는
그대로 남긴다. Hashes identify integrity, not authentication.

SIMULATED / READ_ONLY_RESIDUAL_REGISTER이며 authentication, actual_payments,
legal_collectability는 NOT_BOUND, funds_executed/workspace_mutated는 false다.
COMPLETE는 선언된 recorded population의 감사·대사만 뜻한다. 이후 정산, 법적 회수,
전체 정산 이력·인증을 보증하지 않는다. INCOMPLETE와 AUDIT_FAILED의 status/reasons를
먼저 읽는다. 추심·면제·cash-release controls·실제 금융 계산·PDF 의존성은 없다.
원본 바이트와 모드·디렉터리 목록은 변경하지 않는다. 스크립트·외부 리소스 없이
native tables/details만 사용하며 식별자와 이유 문자열은 literal text로 표시한다.
감사 메타데이터에 고립된 서로게이트가 있으면 `\ud800`처럼 이스케이프 표기로 표시한다.

<!-- /handbook-section -->

<!-- handbook-section:minimum-cure-quote -->

### minimum-cure-quote

`python3 -m capital.cure_quote [--scenario ID | --list]`는 고정 아홉 일회용 시나리오 위에서 기록된 CALLED 마진 상태의 최소 치유 견적(`KIX_CAPITAL_CURE_QUOTE_V1`, `SIMULATED`/`READ_ONLY_CAPTURED_INPUT_ADVISORY`)을 canonical JSON으로 낸다. 기존 `margin.measure` 술어를 뒤집어 최소 정수 원금 감소 R을 구하고, 미지급 게시 이자는 분자·분모 witness를 유지하며, G = I + R, A = min(H, G), N = G - A로 총 상환 자원·적격 보유 현금·신규 현금을 나눈다(R = 0이면 셋 다 0, 이자는 계속 공시). 충족 witness는 N을, 최소성 witness는 N - 1을 일회용 복원 사본의 `post_repayment`로만 확인하고, 출발 저널·receipt·sim_day·작업공간 바이트는 변하지 않는다. `arithmetic_sufficient`, `command_admissibility`(`ADMISSIBLE_AT_SNAPSHOT`/`REFUSED`/`UNKNOWN`), `recorded_cure`를 분리 보고하고 기록된 CURE는 기존 tick 순서로만 생긴다. 기한 포함(`AT_DEADLINE`), 기한 경과·가속·종결·미기록 콜은 금액 null의 명시 결과다. 용량 거절은 산술을 유지하고 `REFUSED`를 남긴다. `input_digest`·`quote_digest`는 서명이 아닌 로컬 진단 식별자고 `is_stale`이 재검증한다. 종료 코드는 평가 0, 내부 실패 1, 인자 오류 2다. `python3 scripts/cure_quote_vectors.py --check`가 `tests/vectors/cure_quote.json` 바이트를 비교한다.
<!-- /handbook-section -->

<!-- handbook-section:loss-allowance-postings -->

### loss-allowance-postings

`GET /api/projection?mode=coa-candidate`의 `allowance`는 잠정 채택된
CAPITAL_LOSS_ALLOWANCE V2 결정을 읽습니다. 기록된 인출 등급과 TERMS bps로
건별 실효 원금 충당액을 내림하고 차액만 1190/5100에 게시합니다. 원금 상환,
연체 M*+1, 기록된 가속·부도 명령·원금 회수·종결마다 평가합니다. 틱을 나누거나
건너뛰어도 금액 분개열은 같습니다. 부도 적격일만으로 자동 부도나 상각하지 않습니다.

전체 KRW 모집단은 미인출·종결·상각의 0행도 보존합니다. source_cut의 F04 digest,
overlay digest와 sim_day, 정책 버전·결정문 digest, advance_id·tier·원장 순서를
확인할 수 있습니다. 증거 누락은 NOT_BOUND/null이며 음수 원금·모순·순서 오류는
실패입니다. 실제 상환을 두 번 빼지 않고 회수의 이자와 상각 뒤 회수는 원금을
줄이지 않습니다. 상각 직전 충당금을 한 번 환입하고 기존 5200 총액 상각을
그대로 한 번 표시합니다. 기존 4300 회수도 유지하며 원본 UNBUILT_V1 표식과
V2 posting_profile을 구분합니다.

`reserve_pool`은 무분개 메모입니다. A=충당금 합계, F=전체 실효 원금에 TERMS
공식의 floor_bps를 적용해 한 번 내린 금액, 목표=max(A,F)입니다. 동률은 ALLOWANCE,
funded_krw=0, shortfall_krw=목표입니다. 3100/3200 분개와 LOSS_RESERVE 바인딩은 없습니다.

후보 대사의 여섯 번째 검사 `allowance_vs_risk_reserve`는 같은 cut·모집단·정책의
목표와 risk 필요액을 오차 0으로 비교합니다. MATCH만 MATCHED이며 MISMATCH,
CUT_MISMATCH, NOT_BOUND는 통과가 아닙니다. seed demo는 30,750 KRW로 일치합니다.
T1 66원 두 건은 A=0,F=1,risk=0,delta=1 불일치가 정상입니다. 기존 risk가
반영하지 않는 가속·오버레이 원금 감소나 불완전한 등급 증거도 숨기지 않습니다.

`python3 -m capital.verify --workspace DIR --mode coa-candidate`로 오프라인에서
동일 검사를 재계산합니다. mode 생략 시 기존 감사와 evidence pack을 유지합니다.
종료 코드는 성공 0, 감사/대사 실패 1, 인자 오류 2입니다. 감사는 lock을 잡거나
파일을 수정하지 않습니다. 모든 신규 블록은 SIMULATED / SYNTHETIC_UNADOPTED /
policy_adopted=false / NOT_IN_EXPORT_V1입니다. V1·export·golden은 변경하지 않으며
실제 회계·세무 채택·자금 이동을 뜻하지 않습니다.

<!-- /handbook-section -->

### Protocol delivery 8ba7f6c

부분 환불은 B5 `REQUESTER`이며 수취인 액면을 유지하고 가용 현금을 기존 순서대로 배정한다. 부분 환불이 열린 동안 F04는 `REFUND_OBLIGATION_OPEN`을 반환한다. 정산 차이와 공유 노출 관측에는 호출자가 KRW tolerance와 limit를 각각 입력한다. 관측은 승인 권한을 부여하지 않으며 RC별 shadow 환불 분할은 `SHADOW_NOT_APPLIED`다.

## 오프라인 상환 재원 부족 보고서

저장소 루트에서 합성 캡처와 정산 유입 일정을 함께 지정한다. 서버를 시작할 필요가 없다. 결과는 표준 출력으로 한 줄의 JSON을 반환한다.

```sh
python3 scripts/funding_gap.py --workspace tests/vectors/funding_gap --schedule tests/vectors/funding_gap/timely.schedule.json
python3 scripts/funding_gap.py --workspace tests/vectors/funding_gap --schedule tests/vectors/funding_gap/late.schedule.json
python3 scripts/funding_gap.py --workspace tests/vectors/funding_gap --schedule tests/vectors/funding_gap/insufficient.schedule.json
```

세 일정의 상환 의무는 논리일 60일에 10,115원이다. 당일 유입의 최대·말일 부족은 0원, 이틀 지연은 최대 10,115원과 말일 0원, 1원 적은 당일 유입은 최대·말일 모두 1원이다. `daily`에서 전일 이월과 미충족액, 당일 유입과 새 의무, 충족액과 일말 부족을 확인한다. `outside_horizon`은 종료일 뒤 유입과 의무를 각각 집계한다.

다른 캡처를 검토하려면 기준일 종료 후의 `workspace.json`과 같은 컷의 `GET /api/portfolio/snapshot?instance_id=…` 결과를 확보한다. 일정의 `workspace_id`에는 파일 바이트의 SHA-256 앞에 `sha256:`을 붙이고, `snapshot_digest`에는 스냅샷이 반환한 값을 그대로 넣는다. `advance_ids`는 `demo-org-alpha`의 기존 인출을 선택한다. `sources: []`는 명시적으로 재원이 없는 상황이다. 정산 재원을 입력할 때는 `PROSPECTIVE_PRE_SETOFF_ALLOCATION` 가정과 예산, 기준 유입일, 지연 일수, 금액을 명시한다. 기초현금은 생략 시 0원이며 따로 가정할 때는 기준일과 출처별 내역을 함께 지정한다. 일정 파일은 1 MiB 이하의 로컬 JSON 파일이다. [필드와 검증 규칙](INTEGRATION.md#offline-funding-gap-report)

동일한 정산 권리에서 양수 금액을 여러 번 유입시키려면 각각의 `release_offset_krw`를 입력한다. 시작값 0, 금액 40원인 유입과 시작값 40, 금액 40원인 유입은 예산에서 서로 다른 구간을 사용한다. 정산 권리를 다른 방식으로 참조해도 같은 예산을 기준으로 검증한다. 구간이 누락되거나 겹치면 `UNEVALUATED`를 반환한다.

이자 발생은 각 구간의 F04 미상환 원금으로 검증하며, 기록된 상환은 당시 잔액과 공용 충당 순서에 따라 다시 확인한다. 선택하지 않은 선지급이 종결된 경우에도 이자 발생과 상환 근거가 확인되고 잔액이 모두 소거되어야 그 정산 재원을 사용할 수 있다. 이자 기록이 누락되거나 기장된 충당 내역이 어긋나면 해당 재원 또는 의무가 `NOT_BOUND`가 된다.

`EVALUATED_HYPOTHETICAL`은 종료 코드 0이다. 입력 오류 `INVALID_INPUT`과 미평가 `UNEVALUATED`는 1이며, 행별 `NOT_BOUND` 사유와 작업공간 감사의 `failed_check`를 확인할 수 있다. 잘못된 CLI 인자에는 2를 반환한다. `SIMULATED`, `READ_ONLY_FIXTURE`, `HYPOTHETICAL_FUNDING_GAP`는 합성 재원과 상환 의무의 비교를 뜻한다. 가정은 잠정이며, 실행 권한은 `NOT_AUTHORIZED`이다.

<!-- handbook-section:interest-trace-desk -->

### interest-trace-desk

`/#desk`의 **이자 발생 설명 (interest-trace) · 읽기 전용**(`#desk-interest-trace`)은
organizer와 auditor(`projection:read`) 전용 패널이다. `GET /api/cases/{advance_id}/interest-trace?instance_id=`만
조회하며, 명령 POST·상환 입력·면제·승인·자동 새로고침·브라우저 산술을 수행하지 않는다.
observer나 권한 거절 세션에서는 trace GET 요청을 보내지 않는다.

- **표시 내용**: 절단면·다이제스트 결합(`trace_digest`, `cut.state_digest`, `cut.overlay_state_digest`, `terms_binding`),
  구분된 서버 합계(`posted_krw`, `cumulative_exact`, `due_reader`, `repayment`, `recovery_paid`,
  `writeoff_adjustments`, `residual_recovery_krw`, `recovery_fold`), 서버 진단(`diagnostics`),
  발생 구간별 계약·연체 정확 분수(`exact_increment`, `cumulative_before/after`, `remainder_before/after`,
  `0 KRW` 반올림 이월 포함), `UNVERIFIED_ASSERTED` 상환·회수 증거, 맥락 이벤트(`default_anchor`, `WRITEOFF`, 마진·가속)와 원본 JSON.
- **근거 이동**: 구간·지급·이벤트의 오버레이 참조(`overlay_index`, `overlay_id`)와
  연결 F04 영수증·저널 참조(`f04_operation_id`, `journal_index`) 버튼은 auditor의
  `#desk-audit-chain`이 열려 있으면 그 일치 행으로, organizer이거나 auditor 체인이
  숨겨진 경우 `#desk-timeline-rows`의 일치 행으로 강조 표시와 키보드 초점을 옮긴다.
  항상 패널 내 `#desk-trace-drilldown`에 서버 기록 원본 JSON을 함께 표시하며, 매니페스트를
  사용할 수 없거나 이자 전용 상환·회수처럼 `f04_receipt`가 `null`인 경우 안내 문구와 함께
  패널 상세로 초점을 옮긴다.
- **접근성 상태와 무효화**: `idle`, `loading`(`aria-busy="true"`), `ready`, `empty`
  (`NO_POSTINGS_YET` 또는 `NOT_APPLICABLE / NOT_DRAWN`), `unavailable`(`NOT_BOUND`, 계산 숫자 없음),
  `error`(조회·중단·응답 검증 실패 시 본문 비움 및 재시도), `forbidden` 상태를 구분한다.
  사례를 바꾸거나 새로고침·역할 전환·데스크 이탈 시 진행 중이거나 이전 사례의 응답을
  즉시 무효화하므로 이전 사례의 숫자가 새 사례에 표시되지 않는다.
- **키보드·좁은 화면**: `#desk-trace-open`에서 Enter/Space로 열고, `role="region" tabindex="0"`
  표 영역에서 가로 스크롤하며, 근거 버튼 Enter로 대상 행에 이동하고 `#desk-trace-close`로 닫으면
  초점이 열기 버튼으로 돌아온다. 375px 폭에서 페이지 가로 넘침이 없다.

모두 `SIMULATED`이며 지급·회수는 `UNVERIFIED_ASSERTED`(실제 입금·은행 관측 아님)다.
검증: `tests/test_interest_trace_desk.py`, `tests/browser/interest-trace-desk.spec.cjs`.

<!-- /handbook-section -->
