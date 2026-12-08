# CAPITAL_MULTIPAYEE_SHADOW — 결정된 클래스 우선 배정을 위한 다중 수취인 입력

**PROVISIONAL PRODUCT DECISION (잠정 제품 결정)**

**결정자(위임 귀속)** — Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)

**결정일** 2026-11-27 · **KIX-CAPITAL main** `bfd5e69` · **kix-protocol 연구 기준** `b6a39e6` · **FSM 실행 핀** `8ba7f6c36373ac0ec49246f51f7471c164ac3a28`

`multipayee-shadow-input-decision`은 `CAPITAL-ALLOC-V1`을 한 번의 동결 스냅샷에서 시험할 Capital 로컬 입력을 정한다. 시뮬레이션·제품 설계 전용이며 실자금 이동은 없다. production은 `NOT_AUTHORIZED`, 모든 그림자 효과는 `SHADOW_NOT_APPLIED`다. 법무·세무·회계 해석은 전문가 검토 전 작업 가정이다.

위 결정자 표기는 선행 결정의 위임 기록을 따른다. 이번 개정에서 Sonnet CLI는 세 번 시도해 한 번은 시간 초과, 두 번은 사용 한도 오류(HTTP 429)로 끝났다. Fable 대체 호출도 같은 한도 오류로 끝나 Codex가 제공된 결정문과 검토 기록에 따라 개정했다.

## 1. 결정 요약

| item | 결정 | CAP rows | consumer |
|---|---|---|---|
| `synthetic_payee_identity` | 스냅샷 전체에서 유일한 합성 ASCII 라벨을 사용하고 수취인당 한 행을 받는다. | CAP-02, CAP-05 | `multipayee-shadow-input` 입력 어댑터 |
| `class_mapping_and_unknowns` | 각 행이 클래스를 명시한다. 정책에서 어휘와 우선순위를 로드하고 미지 클래스가 있으면 입력 전체를 거부한다. | CAP-02, CAP-05 | 정책 로더 |
| `single_cut_allocation_inputs` | 한 시점의 현금과 행별 잔여 의무로 한 번 계산한다. | CAP-02, CAP-05 | `policy-simulator`, `shadow-refund-resale` |
| `within_class_caps_and_rounding` | 상속 클래스 순서와 최대 잉여법을 적용한다. 동률은 라벨 오름차순으로 풀고 각 배정은 잔여 의무로 제한한다. | CAP-02, CAP-05 | 그림자 배정기 |
| `fixture_capacity_bounds` | 최대 64행, 32,768바이트다. 현금·행별 의무·의무 합의 포함 상한은 각각 1조 합성 KRW다. | CAP-08, CAP-20 | 입력 검증 |
| `shadow_comparison_labels` | 개별 금액 초과는 `SHADOW_INCONSISTENT`, fixture 용량만 초과하면 `SHADOW_DEFERRED`다. 같은 동결 입력의 성공 결과만 수치 비교한다. | CAP-09, CAP-20 | 비교 표시 |

여섯 항목 모두 Capital의 잠정 제품 값으로 `ADOPTED`다. 소비 구현 바인딩은 여섯 건 모두 `PENDING_CONSUMER`다.

## 2. KIX 비전 연결

고정 FSM으로 표현할 수 없는 다중 수취인 사례도, 적용한 정책과 입력을 동결하면 Capital에서 결정론적으로 재현할 수 있다. 위 연구 기준은 결정의 출처를, 실행 핀은 전달된 FSM을 식별한다. 로컬 재현 결과의 증거 범위는 `SIMULATED`이며 CAP-16은 `NOT_BOUND`다. [Capital 요구사항](../CAPITAL_REQUIREMENTS_KO.md) · [로컬 포트 경계](../SEAMS.md)

스냅샷 내 라벨 유일성은 계산에서 같은 수취인을 두 번 세는 일을 막는다. 참여 자격, 클레임 슬라이스 유일성, 공유 한도와 차입기초 검사는 기존 노드가 담당한다. 합성 잔여 의무에는 법적 채권자 판정이나 회계 인식 효력이 없다. [클레임 슬라이스 레지스트리 결정](CAPITAL_CLAIM_SLICE_REGISTRY.md) · [회계·세무·법무 결정](CAPITAL_ACCOUNTS_TAX_LEGAL.md)

## 3. 항목별 결정

### 3.1 `synthetic_payee_identity`

`fixture_id`, `snapshot_id`, `payee_label`은 각각 4–64 ASCII 바이트이며 문자열 전체가 `^fx-[a-z0-9][a-z0-9_-]{0,60}$`에 일치해야 한다. 바이트 그대로 비교한다. 트리밍, 정규화, 대소문자 접기, 별칭 처리는 없다.

수취인 식별 범위는 `(fixture_id, snapshot_id, payee_label)`이다. 같은 스냅샷에서 라벨 하나는 정확히 한 행과 한 클래스에 대응한다. 클래스가 다르거나 의무가 0이어도 중복 라벨은 `DUPLICATE_LABEL`로 전체 입력을 거부한다. 다른 스냅샷에서 같은 라벨을 재사용해도 지속적인 채권자 신원이 생기지 않는다.

출력 행 순서는 `payee_label`의 ASCII 바이트 오름차순이다. 입력 배열을 뒤집어도 배정과 출력 순서가 같다. 폐쇄형 행 스키마는 실명·계좌·법적 식별자 필드를 허용하지 않는다.

### 3.2 `class_mapping_and_unknowns`

각 행은 `class_id`를 명시한다. 클래스 어휘와 우선순위는 채택된 정산 정책의 `allocation_order.value.class_table_ordered`에서 로드하고 동률 비교자도 `CAPITAL-ALLOC-V1`을 따른다. 상속 순서는 `PROTECTED_THIRD_PARTY` → `COUNTERPARTY_PROCEEDS` → `ECOSYSTEM_ROYALTY` → `PLATFORM_FEE`다. 구현에는 우선순위 표를 복제하지 않는다.

한도 안의 유효한 클래스 식별자가 정책 어휘에 없으면 `UNKNOWN_CLASS`, 필수 필드가 없으면 `MISSING_FIELD`, 클래스 형식이 잘못되면 `INVALID_CLASS`다. 의무가 0인 행에도 같은 검사를 적용한다. 어느 경우든 입력 전체를 거부하며 라벨을 근거로 클래스를 추정하지 않는다.

계산 전에 필수 배정·그림자 정책을 로드하고 출처 digest를 동결한다. 정책이 없거나 읽기·파싱에 실패하면 `adapter_outcome`은 `NOT_BOUND`, 금액은 null이다. 이 어댑터에서 `NOT_BOUND`는 정책 로드 실패에만 사용한다.

### 3.3 `single_cut_allocation_inputs`

최상위 필드는 정확히 `schema`, `fixture_id`, `snapshot_id`, `shadow_cash_krw`, `payees`다. `schema` 값은 `CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1`이다. `payees`는 행 객체의 배열이며 각 행의 필드는 정확히 `payee_label`, `class_id`, `shadow_remaining_obligation_krw`다. 미지 필드와 중복 JSON 키는 거부한다.

현금과 잔여 의무는 음이 아닌 JSON 정수다. 불리언, 문자열, 분수, 지수 표기는 거부한다. fixture 작성자가 **계산 직전의 잔여 의무**를 직접 제공한다. 액면, 과거 지급, 환불 또는 이전 그림자 결과에서 금액을 유도하지 않는다. 입력 에코, 결과 및 비교 델타의 금액 키는 모두 `shadow_`로 시작한다.

한 번 동결한 입력과 명시된 정책 집합으로 계산한다. 출력은 행별 `payee_label`, `class_id`, `shadow_allocation_krw`, `shadow_remaining_after_krw`와 합계 `shadow_total_allocated_krw`, `shadow_unallocated_cash_krw`다. 의무 0인 행도 결과에 남긴다. 빈 배열은 유효하며 배정 합은 0, 미배정 현금은 입력 현금 전액이다.

계산은 정산 레코드를 쓰거나 다음 스냅샷으로 잔액을 이월하지 않는다. **누적 늦은 현금, 참여, 클레임 슬라이스, 환불·리셀 수명주기와 UC1–UC4 구현은 기존 노드의 범위다.**

### 3.4 `within_class_caps_and_rounding`

상속 순서로 클래스를 처리한다. 클래스에 진입할 때 남은 현금을 `C`, 행별 잔여 의무를 `r_i`, 그 합을 `R`이라 하면 클래스 예산은 `B = min(C, R)`다. `R = 0`이면 나눗셈 없이 모든 행에 0을 배정한다. 그 외에는 다음 순서를 적용한다.

1. 각 행에 `q_i = floor(B × r_i / R)`를 배정하고 잉여 분자 `m_i = (B × r_i) mod R`를 구한다.
2. `m_i` 내림차순으로 정렬하고 동률은 `payee_label` ASCII 바이트 오름차순으로 가른다. 앞의 `B − Σq_i`개 행에 각각 1 KRW를 더한다.
3. 현금에서 `B`를 차감하고 다음 클래스로 간다. 마지막 클래스 뒤에 남은 현금은 미배정으로 보고한다.

정확 정수 산술을 사용한다. 각 배정은 `0 ≤ a_i ≤ r_i`, 배정 후 잔여는 `r_i − a_i`를 만족한다. 전체 배정 합과 미배정 현금의 합은 입력 현금과 같다.

아래 `P1`–`P3`은 보호 클래스의 `fx-p1`–`fx-p3`, `L1`은 하위 클래스의 `fx-l1`이다. 금액 단위는 합성 KRW다.

| 사례 | 잔여 의무 | 현금 | 배정 | 배정 후 잔여 | 미배정 |
|---|---|---:|---|---|---:|
| 보호 클래스 안에서 현금 소진 | P1=5, P2=3, L1=9 | 5 | P1=3, P2=2, L1=0 | P1=2, P2=1, L1=9 | 0 |
| 같은 잉여의 동률 | P1=1, P2=1, P3=1 | 2 | P1=1, P2=1, P3=0 | P1=0, P2=0, P3=1 | 0 |
| 현금 0 | P1=5, P2=3 | 0 | P1=0, P2=0 | P1=5, P2=3 | 0 |
| 이미 전부 충족된 의무 | P1=0, P2=0 | 7 | P1=0, P2=0 | P1=0, P2=0 | 7 |
| 현금이 전체 잔여 의무 초과 | P1=2, P2=1, L1=4 | 10 | P1=2, P2=1, L1=4 | P1=0, P2=0, L1=0 | 3 |

첫 사례의 보호 클래스 기본 배정은 3과 1이고 잉여 분자는 1과 7이다. 따라서 마지막 1 KRW는 P2가 받는다. 동률 사례는 잉여 분자가 모두 2여서 `fx-p1`, `fx-p2`가 각각 1 KRW를 받는다.

**`fsm_expressible: false`.** 고정 FSM `8ba7f6c`의 `PRIMARY_FEE_BPS`와 `distribute(order=…)`는 잔여 수취인·수수료 수취인의 순서 배정을 표현한다. 보호 클래스 안의 복수 수취인에 대한 비례 배정은 Capital에서만 계산한다. 이 계산으로 FSM 명령·전이를 생성하거나 비교용 FSM 행을 꾸며내지 않는다.

### 3.5 `fixture_capacity_bounds`

| 차원 | 포함 경계 |
|---|---:|
| 원본 UTF-8 JSON 페이로드 | 최대 32,768바이트 |
| 수취인 행 수 | 0–64 |
| fixture·snapshot·payee 식별자 | 4–64 ASCII 바이트 |
| 클래스 식별자 | 1–64 ASCII 바이트 |
| `shadow_cash_krw` | 0–1,000,000,000,000 KRW |
| 행별 `shadow_remaining_obligation_krw` | 0–1,000,000,000,000 KRW |
| 전체 행의 잔여 의무 합 | 0–1,000,000,000,000 KRW |

상한은 합성 계산 용량이다. 각 상한 초과의 어댑터 진단은 `SIMULATION_CAPACITY`이며 `reason`은 §4의 해당 한도 키다. 원본 바이트 수는 파싱 전에 검사한다. 유효한 금액을 검사할 때는 현금과 각 행을 먼저 검사하고 그 뒤에 전체 의무 합을 검사한다. 중간 곱은 `10^24`까지 가능하므로 임의 정밀도 정수를 사용한다.

예를 들어 현금 또는 한 행이 `1,000,000,000,001`이면 `SHADOW_INCONSISTENT`다. 그 행 때문에 의무 합도 상한을 넘더라도 개별 금액 위반이 우선한다. 반면 두 행의 의무가 각각 `1,000,000,000,000`과 `1`이고 다른 입력이 유효하면, 두 금액은 각각 허용되지만 합계만 fixture 한도를 넘으므로 `SHADOW_DEFERRED`다. 어느 실패에서도 금액은 null이며 잘라내기·부분 계산·배치 분할은 없다.

### 3.6 `shadow_comparison_labels`

모든 결과의 mode는 `SHADOW_NOT_APPLIED`다. 라벨은 `SIMULATED`, `SYNTHETIC_FIXTURE_PROFILE`, `PROVISIONAL_PRODUCT_DECISION`이다. `effects_applied`, `funds_executed` 및 선행 그림자 정책의 `constant_false_flags`는 모두 false이며 production은 `NOT_AUTHORIZED`다.

| `adapter_outcome` | `reason` 또는 조건 | 상속 `shadow_status` | 금액 |
|---|---|---|---|
| `COMPUTED` | 검증과 계산 성공 | `SHADOW_COMPUTED` | 계산값 |
| `INVALID_INPUT` | `UNKNOWN_CLASS`, `INVALID_CLASS`, `MISSING_FIELD` | `SHADOW_INPUT_UNKNOWN` | null |
| `INVALID_INPUT` | `INVALID_JSON`, `DUPLICATE_LABEL`, `DUPLICATE_KEY`, `UNKNOWN_FIELD`, `INVALID_IDENTIFIER`, `INVALID_AMOUNT`, `SCHEMA_MISMATCH` | `SHADOW_INCONSISTENT` | null |
| `SIMULATION_CAPACITY` | `shadow_cash_limit_krw` 또는 `shadow_row_obligation_limit_krw` 초과 | `SHADOW_INCONSISTENT` | null |
| `SIMULATION_CAPACITY` | `max_payload_bytes`, `max_payee_rows`, `max_identifier_bytes`, `max_class_identifier_bytes` 초과 또는 개별 금액이 유효한 상태에서 `shadow_total_obligation_limit_krw` 초과 | `SHADOW_DEFERRED` | null |
| `NOT_BOUND` | 필수 정책 로드 실패 | `SHADOW_NOT_BOUND` | null |

정책 로드 후 검증 순서는 원본 크기 → 파싱 → 스키마 → 한도 → 클래스 멤버십이다. 잘못된 UTF-8·JSON은 `INVALID_JSON`, 객체·배열 타입 또는 버전 불일치는 `SCHEMA_MISMATCH`, 음수·금액 형식 오류는 `INVALID_AMOUNT`다. 첫 위반에서 종료하고 실패 결과에 부분 배정 행을 싣지 않는다. 성공 시 계산된 0은 그대로 숫자 0이다.

비교는 두 결과가 `COMPUTED`이고 같은 동결 스냅샷을 사용할 때만 `COMPARABLE`이다. 식별자와 함께 현금, KRW 단위, 라벨 집합, 라벨별 클래스와 잔여 의무를 확인한다. 배열 순서는 무관하다. 기준선과 후보 각각의 fixture·snapshot 식별자, 알고리즘·정책 신원 및 출처 digest를 기록한다. 같은 입력에 두 정책을 적용하는 의도적 비교는 허용한다.

델타는 후보 − 기준선이다. 행별 `shadow_allocation_delta_krw`, `shadow_remaining_after_delta_krw`와 합계 `shadow_total_allocated_delta_krw`, `shadow_unallocated_cash_delta_krw`를 출력한다. 조건을 충족하지 못하면 `NOT_COMPARABLE`과 이유를 반환하고 델타는 null로 둔다. 비교 상태는 각 계산의 `shadow_status`와 독립적이다.

## 4. 기계 판독 결정 블록

```capital-decision-v1
{
  "schema": "capital-decision-v1",
  "decision_id": "multipayee-shadow-input-decision",
  "status": "PROVISIONAL_PRODUCT_DECISION",
  "decided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
  "date": "2026-11-27",
  "provisional": true,
  "entries": {
    "synthetic_payee_identity": {
      "status": "ADOPTED",
      "value": {
        "input_version": "CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1",
        "label_pattern": "^fx-[a-z0-9][a-z0-9_-]{0,60}$",
        "identity_scope": ["fixture_id", "snapshot_id", "payee_label"],
        "duplicate_labels": "REJECT_WHOLE_INPUT",
        "rows_per_payee": 1,
        "input_order_significant": false,
        "legal_identity": false
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-11-27",
      "cap_rows": ["CAP-02", "CAP-05"],
      "rationale": "Use unique snapshot-scoped synthetic labels without asserting legal identity.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "class_mapping_and_unknowns": {
      "status": "ADOPTED",
      "value": {
        "membership": "EXPLICIT_PER_ROW",
        "vocabulary_and_priority_source": "CAPITAL-ALLOC-V1",
        "comparator_source": "CAPITAL-ALLOC-V1",
        "unknown_class": "REJECT_WHOLE_INPUT",
        "default_class": null,
        "missing_policy_adapter_outcome": "NOT_BOUND",
        "not_bound_scope": "POLICY_LOAD_FAILURE_ONLY",
        "source_binding": "FREEZE_LOADED_POLICY_DIGESTS"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-11-27",
      "cap_rows": ["CAP-02", "CAP-05"],
      "rationale": "Load adopted classes and priorities without fallback or new economic terms.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "single_cut_allocation_inputs": {
      "status": "ADOPTED",
      "value": {
        "fields": ["schema", "fixture_id", "snapshot_id", "shadow_cash_krw", "payees"],
        "row_fields": ["payee_label", "class_id", "shadow_remaining_obligation_krw"],
        "amount_type": "NONNEGATIVE_JSON_INTEGER",
        "amount_key_prefix": "shadow_",
        "snapshot": "ONE_FROZEN_PAYLOAD_AND_POLICY_SET",
        "unknown_fields_and_duplicate_keys": "REJECT",
        "empty_payees": "VALID_ALL_CASH_UNALLOCATED",
        "history_lookup": false,
        "persistent_effects": false
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-11-27",
      "cap_rows": ["CAP-02", "CAP-05"],
      "rationale": "Compute one frozen hypothetical snapshot without cumulative settlement effects.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "within_class_caps_and_rounding": {
      "status": "ADOPTED",
      "value": {
        "policy": "CAPITAL-ALLOC-V1",
        "class_budget": "MIN_REMAINING_CASH_AND_CLASS_OBLIGATION",
        "weight": "REMAINING_OBLIGATION",
        "rounding": "INHERIT_LARGEST_REMAINDER",
        "equal_remainders": "INHERIT_ASCENDING_PAYEE_LABEL",
        "payee_cap": "REMAINING_OBLIGATION",
        "arithmetic": "EXACT_INTEGER",
        "surplus_output": "shadow_unallocated_cash_krw",
        "fsm_expressible": false,
        "fsm_baseline": "PINNED_TWO_PAYEE_8ba7f6c",
        "fabricated_fsm_rows": "FORBIDDEN"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-11-27",
      "cap_rows": ["CAP-02", "CAP-05"],
      "rationale": "Preserve inherited allocation and rounding while capping allocations at remaining obligations.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "fixture_capacity_bounds": {
      "status": "ADOPTED",
      "value": {
        "max_payload_bytes": 32768,
        "max_payee_rows": 64,
        "max_identifier_bytes": 64,
        "max_class_identifier_bytes": 64,
        "shadow_cash_limit_krw": 1000000000000,
        "shadow_row_obligation_limit_krw": 1000000000000,
        "shadow_total_obligation_limit_krw": 1000000000000,
        "overflow_adapter_outcome": "SIMULATION_CAPACITY",
        "financial_limit": false
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-11-27",
      "cap_rows": ["CAP-08", "CAP-20"],
      "rationale": "Bound parsing and exact computation independently of financial limits.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "shadow_comparison_labels": {
      "status": "ADOPTED",
      "value": {
        "shadow_mode": "SHADOW_NOT_APPLIED",
        "shadow_status_vocabulary_source": "CAPITAL_SHADOW_POLICY",
        "shadow_status_vocabulary_extended": false,
        "adapter_outcome_to_shadow_status": {
          "COMPUTED": "SHADOW_COMPUTED",
          "INVALID_INPUT/UNKNOWN_CLASS|INVALID_CLASS|MISSING_FIELD": "SHADOW_INPUT_UNKNOWN",
          "INVALID_INPUT/INVALID_JSON|DUPLICATE_LABEL|DUPLICATE_KEY|UNKNOWN_FIELD|INVALID_IDENTIFIER|INVALID_AMOUNT|SCHEMA_MISMATCH": "SHADOW_INCONSISTENT",
          "SIMULATION_CAPACITY/shadow_cash_limit_krw|shadow_row_obligation_limit_krw": "SHADOW_INCONSISTENT",
          "SIMULATION_CAPACITY/max_payload_bytes|max_payee_rows|max_identifier_bytes|max_class_identifier_bytes|shadow_total_obligation_limit_krw": "SHADOW_DEFERRED",
          "NOT_BOUND": "SHADOW_NOT_BOUND"
        },
        "validation_order": ["PAYLOAD_SIZE", "PARSE", "SCHEMA", "BOUNDS", "CLASS"],
        "labels": ["SIMULATED", "SYNTHETIC_FIXTURE_PROFILE", "PROVISIONAL_PRODUCT_DECISION"],
        "comparison_requires": "TWO_COMPUTED_RESULTS_WITH_IDENTICAL_FROZEN_INPUTS_AND_EXPLICIT_POLICY_IDENTITIES",
        "comparison_states": ["COMPARABLE", "NOT_COMPARABLE"],
        "delta_direction": "CANDIDATE_MINUS_BASELINE",
        "amount_key_prefix": "shadow_",
        "failed_amounts_and_incompatible_deltas": null,
        "constant_false_flags_source": "CAPITAL_SHADOW_POLICY:shadow_label_vocabulary.value.constant_false_flags",
        "funds_executed": false,
        "effects_applied": false,
        "production": "NOT_AUTHORIZED"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-11-27",
      "cap_rows": ["CAP-09", "CAP-20"],
      "rationale": "Preserve inherited amount statuses and compare only computed results for the same frozen input.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    }
  }
}
```

## 5. 수용 기준 매핑

| 수용 기준 | 근거 및 검증 상태 |
|---|---|
| 단일 결정 블록과 여섯 항목 | §4의 JSON 파싱, 여섯 `ADOPTED` 항목의 귀속·날짜·근거, 일곱 한도 차원의 상태 대응을 확인했다. |
| 유일 라벨·클래스·입력 한도 | §§3.1–3.3, 3.5에 입력 규칙이 있고, §3.6과 §4에 개별 금액 초과의 `SHADOW_INCONSISTENT`가 일치한다. |
| 클래스 우선·최대 잉여 | §3.4의 다섯 사례에서 행별 배정과 미배정 현금을 재계산해 확인했다. |
| 단일 스냅샷·미적용 경계 | §§3.3, 3.6에 동결 범위, 기존 노드의 책임, 효과 플래그를 명시했다. |
| 문서 색인·바인딩·팩 | 색인은 [CAP 커버리지](../CAP_COVERAGE.md)다. 제공된 `97c9baa` 검토 기록에서 [여섯 소비 대기 바인딩](../../tests/decision_bindings.json)과 [합성 팩 결정 행](../../tests/vectors/pack/clean.json)을 확인했다. |
| 결정 원장·CI | 제공된 이전 검증 기록은 원장 통과다. 이번 문서가 반영된 커밋의 원장 및 CI 결과는 미확인이다. |

## 6. Open risks

`playwright-report`와 `test-results`의 추적 심볼릭 링크 삭제는 별도 PR 차단 사항이다. 두 경로는 이번 문서 제출의 수정 허용 범위 밖이므로 복원 여부는 미해결이다. 병합 조건은 두 링크의 대상과 Git 모드가 기준 트리와 일치하는 것이다.

소비 구현에서 개별 의무 검사보다 합계 검사를 먼저 하면 상속 상태가 달라질 수 있다. §3.5의 단일 행 초과와 합계 단독 초과가 이 오류를 구별하는 검증 사례다.

## 7. 후속 작업

`multipayee-shadow-input` 구현 노드는 정책 digest 동결, 행 순열과 동률, 상한과 상한+1, 실패 시 null, 같은 스냅샷의 비교를 검증한다. 문서 반영 커밋에서 결정 원장·바인딩·팩 일치 여부와 두 심볼릭 링크의 복원을 확인한다. production은 `NOT_AUTHORIZED`이며 모든 그림자 효과는 `SHADOW_NOT_APPLIED`다.
