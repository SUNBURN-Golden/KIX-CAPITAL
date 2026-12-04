# Capital Recovery Competition — 공유 정산 재원에 대한 회수 순서 리허설

> **PROVISIONAL PRODUCT DECISION**
>
> Mandated decision-maker attribution: **Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)**.
>
> Decision date **2026-12-04** · KIX-CAPITAL main **`9cb7d13`** · kix-protocol **`59c23da`**. Both revisions are supervisor-supplied bases.
>
> Simulation/product design only. No real money. Production **`NOT_AUTHORIZED`**. Inherited set-off and holder-priority assumptions carry **`WORKING_ASSUMPTION_PENDING_PROFESSIONAL_REVIEW`**. Their legal effect is `NOT_ASSESSED`. This document provides no legal, tax or accounting advice.
>
> Execution provenance — Three noninteractive Sonnet CLI attempts and the subsequent Fable CLI attempt timed out without a decision. Codex prepared this revision from the supervisor material.

**Node** `recovery-competition-decision` · **Dependencies** `overlay-recovery-writeoff`, `claim-slice-registry` · **Pending consumer** `recovery-order-rehearsal`.

`CAPITAL-RECOVERY-COMPETITION-V1` specifies a disposable Capital-local comparison. `ADOPTED` records a provisional product choice. Existing recovery, slice and human approval rules govern every simulated step.

## 1. 결정 요약

| Item | Decision | CAP rows | Consumer |
|---|---|---|---|
| `comparison_population` | Freeze claims, sources, holder deductions and complete approval buckets for 2–4 `DEFAULTED` advances | CAP-04, CAP-11 | `recovery-order-rehearsal` — PENDING |
| `scenario_order_inputs` | Accept 2–4 caller-supplied permutations of the same advances. Vary only processing order | CAP-04, CAP-20 | `recovery-order-rehearsal` — PENDING |
| `per_step_amount_rule` | Cap each candidate by the request, remaining claim, current quote and available source | CAP-04 | `recovery-order-rehearsal` — PENDING |
| `shared_source_accounting` | Use one balance per canonical distribution. Protect holders and deduct consumption once | CAP-04, CAP-11 | `recovery-order-rehearsal` — PENDING |
| `authority_and_refusal_behavior` | Apply the full per-advance, per-day approval gate. Refuse known violations. Return `UNSUPPORTED` for incomplete history | CAP-04, CAP-19 | `recovery-order-rehearsal` — PENDING |
| `comparison_bounds` | Compare at most 128 attempts on one logical day. Report amounts and signed differences without ranking orders | CAP-04, CAP-20 | `recovery-order-rehearsal` — PENDING |

## 2. KIX 비전 연결

A reviewer should be able to trace a difference in recovery to the advance that consumed a particular payee line first. Capital’s default recovery decision supplies the eligible distributions, claim limits and allocation order. The slice registry protects the holder’s share of that same line. [Capital default recovery, §§4.3–4.8](CAPITAL_DEFAULT_RECOVERY.md) · [Capital claim slice registry](CAPITAL_CLAIM_SLICE_REGISTRY.md)

Protocol’s A-4 authority model separates replay of historical facts from permission for a new external action. A rehearsal can therefore explain a distribution using frozen evidence while conferring no collection authority. [Protocol authority model, A-4](/workspace/capital-run/kixproto-ro/docs/decisions/AUTHORITY_MODEL_1.md)

## 3. 항목별 결정

### 3.1 `comparison_population` — ADOPTED

Use one immutable local synthetic snapshot at one `sim_day`. Select 2–4 distinct `DEFAULTED` advances with positive recoverable claims and 1–8 distinct observed fixture sources. At least two advances must list a common source that meets their beneficiary and source-classification rules. The snapshot supplies:

- Each advance’s bound claim, beneficiary mapping, recovery phase and outstanding components. `POST_WRITEOFF` uses the existing residual claim.
- Canonical payee lines, observation cuts, holder entitlements and historical consumption by **all** advances and slice-recourse consumers, including those outside the comparison.
- For each selected `(advance_id, sim_day)`, the **complete approval bucket** through the snapshot cut. Include the threshold, existing human approval context and every accepted command at the amount specified by its governing decision. [Capital second approver, §§3.3–3.5](CAPITAL_SECOND_APPROVER.md)

A recovery-only subtotal is insufficient. Only demonstrably complete history can establish an empty bucket. An incomplete bucket for any selected advance makes the **whole comparison `UNSUPPORTED`**, even if a proposed recovery is individually below threshold. The source limit bounds requested attempts. It does not permit truncating history, holder obligations or evidence needed to establish primary availability.

### 3.2 `scenario_order_inputs` — ADOPTED

The caller selects the snapshot, advances and sources. For each advance, supply a nonempty ordered list of selected source references and a positive integer `requested_ceiling_krw` per pair. Supply 2–4 unique scenario IDs, each with a distinct permutation containing every selected advance exactly once. Refuse duplicates, unknown references, omissions and scenario-specific overrides.

Start each scenario from a fresh copy of the same balances, approval buckets and policy context. Finish one advance’s attempts before moving to the next. Process listed bound-claim sources first, then listed sources from other claims, preserving list order within each phase.

A secondary attempt requires the same beneficiary and exhaustion of **all eligible bound-claim sources** in the snapshot, including unlisted sources. If a primary still has funds after a capped or refused attempt, return `REFUSED / RECOVERY_WATERFALL_ORDER`. If its eligibility or balance cannot be established, return `UNSUPPORTED`. Scenario order describes hypothetical processing sequence only. It determines no contractual creditor seniority, lien or insolvency priority.

### 3.3 `per_step_amount_rule` — ADOPTED

Check phase, beneficiary, holder protection and waterfall eligibility. A known prohibition precedes a zero-balance result. For an eligible pair, calculate in integer KRW using existing quotation and rounding rules:

`candidate_krw = min(requested_ceiling_krw, remaining_claim_krw, quote_limit_krw, source_available_krw)`

Use the quote valid against the **current disposable state**. Submit the entire positive candidate to the approval check in §3.5. An approval refusal consumes zero. Never reduce the candidate to fit the threshold.

A successful `POST_DEFAULT` step allocates to default interest, contractual interest and principal in that order. A `POST_WRITEOFF` step reduces the residual claim, with allocation `null`. The logical day and accrued interest are frozen. **Post-default recovery is outside the pinned FSMs’ expressive scope** (`fsm_expressible: false`). The local overlay supplies the calculation. A defaulted advance stays terminal throughout rehearsal.

For an eligible pair, a zero claim gives `NO_EFFECT / CLAIM_SATISFIED`, including when the source is also empty. Otherwise, a zero available balance gives `NO_EFFECT / SOURCE_EXHAUSTED`. With positive claim and source, a known zero quote gives `NO_EFFECT / ZERO_QUOTE_LIMIT`. An unavailable required quote gives `UNSUPPORTED`.

Trace each attempt with scenario and ordinal, advance, canonical source and cut, phase and waterfall step, ceiling, opening claim, quote, opening availability, candidate, recovery, allocation, closing balances, status and reason. For a positive candidate, include the pre-step approval bucket, tested total and gate outcome. Use `null` for unevaluated fields.

### 3.4 `shared_source_accounting` — ADOPTED

Key the balance by the existing canonical `(claim_id, payee line)`. Observation cuts record provenance. Aliases and repeated cuts cannot create additional balances. **Holder-adjusted shared-source accounting is outside the pinned FSMs’ expressive scope** (`fsm_expressible: false`). Use the local slice and recovery calculations.

| Term | Amount on the canonical line |
|---|---|
| `O` | Eligible observed beneficiary distribution after the existing recovery-due deduction |
| `C` | Historical consumption by all advance recoveries and slice recourse |
| `H` | Holder-served amount protected by the slice calculation, including retained served amounts on resolved slices. Use the raw observation and existing slice baseline |
| `R` | Successful rehearsal consumption in the current scenario, initially zero |

Reconcile `source_available_krw = max(0, O − C − H − R)` with existing availability. Apply each deduction once. Unresolved identity, holder protection or consumption makes the comparison `UNSUPPORTED`. On success, reduce the advance’s claim and shared balance atomically. Total simulated recovery must equal total rehearsal source consumption.

**SIMULATED reversal.** A and B each owe 80,000 KRW in principal, belong to beneficiary P and have zero available on their distinct bound claims. Both request up to 80,000 KRW from P’s secondary source S. Quotes and approval evidence permit the amounts shown. S opens with `150,000 − 30,000 − 20,000 = 100,000` KRW after historical consumption and holder protection.

| Order | Attempt | Recovery (KRW) | S remaining (KRW) | Attempted advance’s remaining claim (KRW) |
|---|---|---:|---:|---:|
| A, B | A → S | 80,000 | 20,000 | 0 |
| A, B | B → S | 20,000 | 0 | 60,000 |
| B, A | B → S | 80,000 | 20,000 | 0 |
| B, A | A → S | 20,000 | 0 | 60,000 |

Taking the first order minus the second gives **+60,000 KRW for A, −60,000 KRW for B and zero difference in total recovery**.

**SIMULATED exhaustion and beneficiary refusal.** In a second fixture, S opens with `130,000 − 30,000 − 20,000 = 80,000` KRW. B lists S followed by T, each with an 80,000 KRW ceiling. In order A, B, A consumes all 80,000 KRW from S. B → S returns `NO_EFFECT / SOURCE_EXHAUSTED`. B → T returns `REFUSED / BENEFICIARY_MISMATCH` because T belongs to Q. Both steps recover zero. T retains its 40,000 KRW and B’s claim remains 80,000 KRW.

### 3.5 `authority_and_refusal_behavior` — ADOPTED

For each positive candidate, test the following amount against `underwriting_depth.two_person_threshold_krw` for its `(advance_id, sim_day)`:

`tested_krw = complete_historical_covered_command_total_krw + earlier_successful_scenario_recoveries_for_this_bucket_krw + candidate_krw`

Use the cross-command bucket defined in the second-approver decision, including same-day default, recovery and writeoff wherever applicable. Count each accepted covered command once at its policy-defined amount. Refusals, no-effect attempts, proposals and idempotent replays add zero. Reversals preserve the amount already counted. Keep a separate bucket for each advance and discard scenario increments before the next permutation. [Capital second approver, §3.4](CAPITAL_SECOND_APPROVER.md)

**SIMULATED mixed-command example.** A same-day default counted at 40,000,000 KRW followed by a 20,000,000 KRW recovery candidate tests **60,000,000 KRW**. At the fixture threshold of 50,000,000 KRW, this requires two distinct qualifying human labels for the recovery. With only one, return `REFUSED / TWO_PERSON_REQUIRED`. The bucket stays at 40,000,000 KRW and the source and claim retain their opening balances. With both required labels and all other gates satisfied, simulate the full 20,000,000 KRW. If coverage of earlier commands is unknown, return `UNSUPPORTED` for the comparison.

Use the existing strict-above-threshold rule and all existing role and label checks. Only approval evidence already present for the attempted action can qualify. Labels are unauthenticated simulation controls. AI may request or describe a comparison. A proposal supplies no human approval, and the request cannot introduce identities.

| Result | Effect |
|---|---|
| `SIMULATED` | All gates pass. Update disposable claim, source and approval bucket together |
| `NO_EFFECT` | An eligible step yields zero. Record the reason and continue |
| `REFUSED` | A known rule prohibits the request or attempt. A refused step changes no balances and later attempts undergo all checks |
| `UNSUPPORTED` | Required evidence or semantics are unavailable. Return the whole comparison with totals and pairwise deltas `null`. Partial traces are diagnostic only |

Execute only in disposable memory. Output carries `SIMULATED_DISPOSABLE_COMPARISON`, `persisted:false` and `executionAuthorized:false`. Rehearsal performs no journal append, FSM transition, posting, provider observation, reserve funding, signature or upstream call.

### 3.6 `comparison_bounds` — ADOPTED

Limit each advance/source pair to one attempt per scenario. Four advances and eight sources give at most **32 attempts per scenario**, **128 per comparison**, on **one logical day**. Reject excess input before simulation with `REFUSED / BOUNDS_EXCEEDED`. Use exact integer arithmetic. Exclude retries, replenishment and generated permutations.

Preserve caller order. Report each advance’s recovery, allocation and residual claim, each source’s consumption and remainder, total recovery, exhausted sources and refusal counts by reason. For every pair of complete scenarios, report signed KRW differences as **earlier supplied scenario minus later supplied scenario** for advance recovery and residual, source consumption and remainder, and total recovery.

The report gives no ranking, optimization or preferred-order recommendation. Operating policy, rates, reserves, holder rights, writeoff timing and human gates remain under their existing decisions.

## 4. 기계 판독 결정

```capital-decision-v1
{
  "schema": "capital-decision-v1",
  "decision_id": "recovery-competition-decision",
  "decided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
  "date": "2026-12-04",
  "provisional": true,
  "status": "PROVISIONAL_PRODUCT_DECISION",
  "entries": {
    "comparison_population": {
      "status": "ADOPTED",
      "value": {
        "contract": "CAPITAL-RECOVERY-COMPETITION-V1",
        "state": "DEFAULTED",
        "phases": ["POST_DEFAULT", "POST_WRITEOFF"],
        "snapshot": "FROZEN_LOCAL_SYNTHETIC",
        "historical_consumption_scope": "ALL_CONSUMERS",
        "approval_history_required": "COMPLETE_BUCKET_FOR_EACH_SELECTED_ADVANCE_AND_SIM_DAY",
        "consumer": "recovery-order-rehearsal",
        "consumer_status": "PENDING"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-04", "CAP-11"],
      "rationale": "Outside consumers and earlier covered commands can constrain the selected advances.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "scenario_order_inputs": {
      "status": "ADOPTED",
      "value": {
        "orders": "CALLER_SUPPLIED_COMPLETE_PERMUTATIONS",
        "variable": "ADVANCE_ORDER_ONLY",
        "source_lists_and_ceilings": "FIXED_ACROSS_SCENARIOS",
        "primary_before_secondary": true,
        "primary_check_scope": "ALL_BOUND_CLAIM_SOURCES_IN_SNAPSHOT",
        "contractual_seniority": false,
        "consumer": "recovery-order-rehearsal",
        "consumer_status": "PENDING"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "Holding other inputs fixed isolates the effect of processing order.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "per_step_amount_rule": {
      "status": "ADOPTED",
      "value": {
        "candidate": "MIN_REQUEST_CLAIM_QUOTE_SOURCE",
        "amount_unit": "INTEGER_KRW",
        "allocation": "EXISTING_RECOVERY_RULES",
        "fsm_expressible": false,
        "approval_failure": "ZERO_NO_THRESHOLD_CLIPPING",
        "zero_amount": "NO_EFFECT",
        "consumer": "recovery-order-rehearsal",
        "consumer_status": "PENDING"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-04"],
      "rationale": "The current quote, claim and source jointly cap each recovery.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "shared_source_accounting": {
      "status": "ADOPTED",
      "value": {
        "identity": "EXISTING_CANONICAL_CLAIM_PAYEE_LINE",
        "available": "MAX_ZERO_ELIGIBLE_OBSERVED_MINUS_HISTORICAL_CONSUMPTION_MINUS_PROTECTED_HOLDER_AMOUNT_MINUS_SCENARIO_CONSUMPTION",
        "holder_rule": "EXISTING_SLICE_RULES_AUTHORITATIVE",
        "inherited_setoff_and_holder_priority_basis": "WORKING_ASSUMPTION_PENDING_PROFESSIONAL_REVIEW",
        "legal_effect": "NOT_ASSESSED",
        "fsm_expressible": false,
        "scenario_reset": "FRESH_SNAPSHOT_COPY",
        "consumer": "recovery-order-rehearsal",
        "consumer_status": "PENDING"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-04", "CAP-11"],
      "rationale": "One balance per line protects the holder amount and accounts for each deduction once.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "authority_and_refusal_behavior": {
      "status": "ADOPTED",
      "value": {
        "execution": "DISPOSABLE_IN_MEMORY_ONLY",
        "approvals": "EXISTING_CONTEXT_AND_CUMULATIVE_SAME_DAY_GATES",
        "approval_bucket_ref": "second-approver-decision.same_advance_aggregation",
        "approval_bucket_key": ["advance_id", "sim_day"],
        "approval_test_krw": "ALL_HISTORICAL_COVERED_COMMAND_AMOUNTS_PLUS_EARLIER_SCENARIO_SUCCESSES_PLUS_CANDIDATE",
        "threshold_ref": "underwriting_depth.two_person_threshold_krw",
        "incomplete_approval_bucket": "UNSUPPORTED_WHOLE_COMPARISON",
        "new_approval_identities": false,
        "executionAuthorized": false,
        "persisted": false,
        "missing_semantics": "UNSUPPORTED_COMPARISON_WITH_NULL_TOTALS",
        "result_label": "SIMULATED_DISPOSABLE_COMPARISON",
        "refusal_consumption_krw": 0,
        "consumer": "recovery-order-rehearsal",
        "consumer_status": "PENDING"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-04", "CAP-19"],
      "rationale": "Mixed command types and split attempts must pass the same human approval gate.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    },
    "comparison_bounds": {
      "status": "ADOPTED",
      "value": {
        "advances": {"min": 2, "max": 4},
        "sources": {"min": 1, "max": 8},
        "scenarios": {"min": 2, "max": 4},
        "max_attempts_per_advance_source_pair": 1,
        "max_attempts_per_scenario": 32,
        "max_attempts_total": 128,
        "logical_days": 1,
        "measures": ["RECOVERY", "ALLOCATION", "RESIDUAL_CLAIM", "SOURCE_CONSUMPTION", "SOURCE_REMAINDER", "EXHAUSTED_SOURCES", "TOTAL_RECOVERY", "REFUSALS", "PAIRWISE_KRW_DIFFERENCES"],
        "recommendation": "NONE",
        "optimization": false,
        "consumer": "recovery-order-rehearsal",
        "consumer_status": "PENDING"
      },
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04",
      "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "Every difference can be traced to at most 32 attempts in either order.",
      "provisional": true,
      "basis": "PRODUCT_DECISION"
    }
  }
}
```

## 5. 수용 기준 매핑

| Acceptance | Location |
|---|---|
| Six decisions, pending consumer and bounded caller orders | §§1, 3.1–3.2, 3.6, 4 |
| Primary precedence, beneficiary match, holder protection and historical deductions | §§3.2–3.4 |
| Reversal, exhaustion and foreign-beneficiary refusal with balances | §3.4 |
| Full approval bucket, mixed-command threshold and incomplete history | §§3.1, 3.5 |
| Disposable execution, FSM limits, unsupported results and descriptive comparison | §§3.3–3.6 |

## 6. Open risks

A fixture may establish a settlement balance while omitting a covered command or retained holder amount. Either gap can change who appears to recover. The consumer must surface the missing evidence and return `UNSUPPORTED`.

## 7. 후속 작업

`recovery-order-rehearsal` is pending. Its verification must reproduce the worked balances, reject primary bypass, and distinguish the one-label, two-label and incomplete-history outcomes for the 40M + 20M KRW example. Replay each permutation from the same snapshot and verify scenario isolation, input equality after execution, and zero durable writes or external calls.
