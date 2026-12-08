# CAPITAL_VINTAGE_METRICS — Draw-cohort metrics for simulated servicing

> **PROVISIONAL PRODUCT DECISION** · 2026-12-03  
> **Mandated decision-maker attribution** — Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07). Three Sonnet CLI attempts and one Fable fallback attempt timed out. Neither model returned a decision.  
> **Bases** — KIX-CAPITAL main `9cb7d13` · kix-protocol context `6dbb508`.  
> **Scope** — Simulation and product design only. No real money or offer. Production `NOT_AUTHORIZED`. Write-off timing, loss treatment, setoff and post-write-off recovery treatment are **working assumptions pending professional review** (`WORKING_ASSUMPTION_PENDING_PROFESSIONAL_REVIEW`). They do not constitute accounting, tax or legal advice.

Node `vintage-metrics-decision` builds on `financial-terms-decision`, `overlay-repayment-posting`, `overlay-recovery-writeoff` and `residual-obligations-report`. All seven choices are `ADOPTED` as provisional Capital product policy. Their implementation consumer is `vintage-metrics-report`.

## 1. 결정 요약

| Item | Decision | CAP rows | Consumer responsibility |
|---|---|---|---|
| `cohort_membership_and_width` | Group accepted draws into fixed 30-day cohorts from simulation day 0 | CAP-04, CAP-14 | Assign originating population |
| `draw_day_evidence` | Require draw-linked timing and disclose undated draws separately | CAP-04, CAP-20 | Resolve timing evidence |
| `metric_population_and_denominators` | Use original principal and draw count at one recorded cut | CAP-04, CAP-14 | Calculate ratios |
| `repayment_and_recovery_classification` | Preserve four servicing streams and each recorded allocation | CAP-04, CAP-14 | Reconcile servicing |
| `terminal_case_retention` | Keep closed, defaulted and written-off members | CAP-04, CAP-20 | Retain terminal history |
| `unknown_evidence_treatment` | Return null with per-draw coverage and subtotals in the metric’s unit | CAP-04, CAP-20 | Evaluate completeness |
| `report_bounds_and_labels` | Bound one read-only, descriptive simulation snapshot | CAP-14, CAP-20 | Enforce query limits |

## 2. KIX 비전 연결

A cohort reader should be able to trace each reported won and each counted default to local evidence at the same observation cut. CAP-14 and CAP-16 remain `NOT_BOUND`. The report confers no upstream adoption, authenticated observation or `SEMANTIC_CONFORMANCE`. [Capital requirements](../CAPITAL_REQUIREMENTS_KO.md) · [Local port seams](../SEAMS.md)

The report consumes the existing terms binding and recorded servicing facts. Missing or invalid term bindings follow the existing `NOT_BOUND` path. Recovery allocation, write-off eligibility and residual-claim treatment belong to the prior decisions. The report selects no rate, grace period, reserve percentage or recognition rule. [Default and recovery, §§4.2–4.6](CAPITAL_DEFAULT_RECOVERY.md) · [Accounts, tax and legal assumptions](CAPITAL_ACCOUNTS_TAX_LEGAL.md)

## 3. 항목별 결정

### 3.1 `cohort_membership_and_width`

One member is an accepted draw operation keyed by workspace/run, advance ID and draw-operation identity. Count a replay once. Exclude applications, commitments and rejected operations. Flag conflicting copies. Multiple draws on one advance require draw-specific attribution for each amount. Ambiguity makes the affected amount unknown.

For evidenced draw day `d`, assign `k = floor(d / 30)` and interval `[30k, 30(k+1))`. Day 29 belongs to the first cohort and day 30 to the second. Keep original principal `P_i` and cohort assignment through subsequent servicing. Never pool runs. Label a bucket `OPEN_COHORT` while the snapshot day precedes its exclusive end. It contains draws evidenced through the cut.

### 3.2 `draw_day_evidence`

Require a nonnegative integer `sim_day` explicitly linked to the accepted draw, consistent with source order. Retain its evidence reference. Maturity, term, timestamps, journal position and first servicing activity cannot establish draw day.

Put legacy draws with missing or conflicting timing in `UNASSIGNED_DRAW_DAY`. Report draw count, known original principal, missing/conflicting counts and attributable servicing. Exclude this group from every dated denominator and disclose the omitted inventory. Later evidence can assign a draw in a later snapshot. A proven draw day beyond the snapshot clock invalidates the cut.

### 3.3 `metric_population_and_denominators`

At cut `C`, `N` counts originating draws and `P = Σ P_i` sums their original principal. `F` sums accepted F04 principal repayments. `R_p`, `R_i` and `R_d` sum recorded pre-write-off recovery allocated to principal, contractual interest and default interest. `W` sums recorded principal written off. `D` counts distinct originating draws with an accepted default command through `C`.

Compute `B_i = P_i − F_i − R_p,i − W_i` per draw before aggregation. A negative balance or unsupported reduction invalidates dependent metrics. For positive `B_i`, use recorded effective maturity, including an evidenced acceleration or extension. `DPD_i = max(0, C.sim_day − effective_maturity_i)`. A proven zero balance contributes zero overdue principal even if maturity is missing. Disclose disjoint principal buckets for current, 1–29, 30–59, 60–89 and 90+ DPD. Default requires command evidence independently of DPD.

| Ratio | Numerator through or at `C` | Denominator at `C` | §3.6 complete example |
|---|---|---|---|
| `f04_principal_repaid_share` | `F` | `P` | 14/40 = 35% |
| `allocated_recovery_principal_share` | `R_p` | `P` | 4/40 = 10% |
| `recorded_principal_serviced_share` | `F + R_p` | `P` | 18/40 = 45% |
| `recorded_writeoff_principal_share` | `W` | `P` | 14/40 = 35% |
| `remaining_principal_share` | `Σ B_i` | `P` | 8/40 = 20% |
| `overdue_principal_share` | `Σ B_i` for `DPD_i ≥ 1` | `P` | 8/40 = 20% |
| `dpd_30_plus_principal_share` | `Σ B_i` for `DPD_i ≥ 30` | `P` | 8/40 = 20% |
| `recorded_default_incidence` | `D` | `N` | 1/3 = 33.33% |

For **every row**, a zero denominator produces `null` with `ZERO_DENOMINATOR`. An incomplete input produces `null` with `INCOMPLETE_EVIDENCE`. Preserve all applicable reasons and each known side of the fraction. Store exact integer pairs for complete ratios. Displayed percentages round half-up to two decimals.

### 3.4 `repayment_and_recovery_classification`

| Stream | Recorded treatment |
|---|---|
| F04 principal repayments | Sum accepted principal once in `F`. Retain operation references. |
| Asserted overlay payments | Show gross, principal, contractual interest, default interest and unapplied amount as recorded. Link mirrored F04 principal by operation evidence. |
| Pre-write-off recovery | Show gross and the recorded default-interest, contractual-interest and principal components. Require their sum to equal gross. Only `R_p` enters principal serviced. |
| Post-write-off recovery | Show unallocated gross `L` and the recorded residual claim where available. Allocation is `null` with `UNALLOCATED_BY_POLICY`. |

Day or amount equality cannot link operations. An unlinked assertion supplies no F04 reduction. An unresolved overlap invalidates any combined metric that depends on reconciliation. Consume recorded recovery allocations without rerunning the waterfall. Missing pre-write-off components create an evidence gap. Unallocated late recovery is complete policy evidence when its gross and phase are known. It neither reverses `W` nor increases principal serviced.

### 3.5 `terminal_case_retention`

Closed, defaulted and written-off members stay in originating `N` and `P`. Require separate evidence for closure because other obligations can survive full principal repayment. Keep positive default evidence through subsequent recovery. Attach late recoveries to the original draw without reopening the case or issuing an F04 repayment. Archive gaps reduce coverage while preserving membership.

### 3.6 `unknown_evidence_treatment`

For **every monetary or count metric**, expose `value`, `eligible_draw_count`, `complete_draw_count`, `incomplete_draw_count` and `reason_codes`. Complete plus incomplete equals eligible. For cohort ratios, eligible equals `N`. Evaluate numerator and denominator evidence through `C`. A complete empty stream proves zero. An unavailable stream leaves a gap.

Report established contributions in the numerator’s unit, using `known_subtotal_krw` for money and `known_subtotal_draw_count` for counts. For default incidence, expose the count subtotal as `known_defaulted_draw_count`. Count each draw with affirmative command evidence once, including a proven default in an otherwise incomplete history. Count a history as complete only when default-command coverage through `C` is established. Any incomplete history makes incidence null. Event counts may supplement draw coverage. They cannot establish it or replace the originating denominator.

**Worked example.** The cut is simulation day 240. All amounts are synthetic whole KRW. Each repayment occurs on its draw day. Assume recorded closure for A. For B, assume an accepted default on day 100, a quote-backed recovery that day, an eligible operator-posted write-off on day 200 and a late recovery on day 201. The pre-write-off record allocates all 4 KRW to principal with zero whole KRW in both interest components. For C, the input records ordinary maturity on day 89, consistent with a day-29 draw on the standard 60-day schedule. These are hand-calculation inputs. The pack supplies no command trace for these three draws.

| Draw | Draw day | `P_i` | `F_i` | Recovery `(R_d,R_i,R_p)` | `W_i` | Unallocated `L_i` | At cut |
|---|---:|---:|---:|---|---:|---:|---|
| A | 0 | 10 | 10 | `(0,0,0)` | 0 | 0 | Closed |
| B | 10 | 20 | 2 | `(0,0,4)` | 14 | 2 | Defaulted, written off |
| C | 29 | 10 | 2 | `(0,0,0)` | 0 | 0 | 8 principal remaining |

The `[0,30)` cohort retains all three draws. Original principal 40 reconciles to F04 principal 14, recovery principal 4, write-off principal 14 and remaining principal 8. C is `240 − 89 = 151` DPD, so all 8 falls in the 90+ bucket. A separately evidenced overlay assertion for B has gross 2, principal 2 and zero interest and unapplied amount. Its operation link identifies the same 2 already counted in B’s F04 repayment. Late recovery of 2 remains separately visible. The eight ratios appear in §3.3.

| Independent change to the example | Required result at the same cut |
|---|---|
| Remove C’s default-history coverage | Incidence `null`, `INCOMPLETE_EVIDENCE`. `N=3`, `known_defaulted_draw_count=1` (B), eligible 3, complete 2, incomplete 1. Neither `1/3` nor `1/2` is reportable. |
| Remove C’s recorded maturity | Overdue and 30+ shares `null`. Each has known overdue subtotal 0 KRW, eligible 3, complete 2, incomplete 1. Remaining principal 8 is still evidenced. |
| Keep B’s recovery gross 4 but remove its allocation | Recovery-principal and dependent servicing/balance metrics are `null`. For `R_p`, known subtotal 0 KRW, eligible 3, complete 2, incomplete 1. Gross 4 and `F=14` remain known. |
| Add an undated legacy draw of 6 KRW | Inventory 4, dated `N=3`, unassigned count 1 and known unassigned original principal 6 KRW. |
| Request an empty cohort with complete inventory | `N=P=0`, eligible/complete/incomplete counts all zero. Every ratio is `null` with `ZERO_DENOMINATOR`. |

### 3.7 `report_bounds_and_labels`

`CAPITAL-VINTAGE-METRICS-V1` accepts only `snapshot_ref` for one local workspace/run, a nonnegative integer `cohort_start_sim_day` divisible by 30, and integer `cohort_count` from 1 through 12. Include empty requested buckets, unassigned inventory, and count/known principal outside the requested range. Outcome, borrower and status filters are excluded.

Record the snapshot day, F04 and overlay end positions, and available source digests in `C`. Require a consistent cut. A later posting with an earlier effective day cannot enter that cut. Count the full snapshot before range filtering. Above 10,000 accepted draws or 100,000 relevant records, return `REPORT_LIMIT_EXCEEDED` without truncation.

Label every read `SIMULATED`, `DESCRIPTIVE_ONLY`, `PROVISIONAL_PRODUCT_DECISION`, production `NOT_AUTHORIZED`. Reading changes no business state. The report excludes predictive models, PD/LGD estimates, underwriting or policy recalibration, actual yield, bank cash, booked loss, accounting recognition, reserve funding and multi-snapshot migration matrices.

## 4. 기계 판독 결정 블록

```capital-decision-v1
{
  "schema": "capital-decision-v1",
  "decision_id": "vintage-metrics-decision",
  "decided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
  "date": "2026-12-03",
  "provisional": true,
  "status": "PROVISIONAL_PRODUCT_DECISION",
  "entries": {
    "cohort_membership_and_width": {
      "status": "ADOPTED",
      "value": {"unit": "accepted draw operation", "width_sim_days": 30, "origin_sim_day": 0, "interval": "[30k,30(k+1))"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-03", "cap_rows": ["CAP-04", "CAP-14"],
      "rationale": "One stable origin for every attributable draw.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "draw_day_evidence": {
      "status": "ADOPTED",
      "value": {"require": "explicit draw-linked logical day", "inference": "FORBIDDEN", "legacy_population": "UNASSIGNED_DRAW_DAY"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-03", "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "Undated draws remain visible without guessing their cohort.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "metric_population_and_denominators": {
      "status": "ADOPTED",
      "value": {"principal_denominator": "P", "count_denominator": "N", "observation_cut": "C", "zero_denominator": null, "zero_reason": "ZERO_DENOMINATOR", "ratios": "section 3.3"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-03", "cap_rows": ["CAP-04", "CAP-14"],
      "rationale": "Both denominators retain closed and defaulted draws.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "repayment_and_recovery_classification": {
      "status": "ADOPTED",
      "value": {"streams": ["F04_PRINCIPAL", "ASSERTED_OVERLAY_PAYMENT", "ALLOCATED_PRE_WRITEOFF_RECOVERY", "UNALLOCATED_POST_WRITEOFF_RECOVERY"], "principal_serviced": "F + R_p", "late_recovery_allocation": null, "allocation_reason": "UNALLOCATED_BY_POLICY"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-03", "cap_rows": ["CAP-04", "CAP-14"],
      "rationale": "Operation links prevent double counting and recorded allocations preserve recovery semantics.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "terminal_case_retention": {
      "status": "ADOPTED",
      "value": {"retain": ["CLOSED", "DEFAULTED", "WRITTEN_OFF"], "keep": ["N", "P", "originating_cohort"], "late_recovery": "attach to original draw"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-03", "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "Closure and write-off cannot remove the original exposure from its cohort.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "unknown_evidence_treatment": {
      "status": "ADOPTED",
      "value": {"affected_metric": null, "reason": "INCOMPLETE_EVIDENCE", "all_metrics": ["eligible_draw_count", "complete_draw_count", "incomplete_draw_count", "reason_codes"], "money": "known_subtotal_krw", "counts": "known_subtotal_draw_count", "default_incidence": "known_defaulted_draw_count", "imputation": "FORBIDDEN"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-03", "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "Draw coverage distinguishes a proven zero from a gap, including in default history.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "report_bounds_and_labels": {
      "status": "ADOPTED",
      "value": {"format": "CAPITAL-VINTAGE-METRICS-V1", "parameters": ["snapshot_ref", "cohort_start_sim_day", "cohort_count"], "max_cohorts": 12, "max_draws": 10000, "max_source_records": 100000, "snapshot_count": 1, "read_only": true, "labels": ["SIMULATED", "DESCRIPTIVE_ONLY", "PROVISIONAL_PRODUCT_DECISION"], "production": "NOT_AUTHORIZED"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-03", "cap_rows": ["CAP-14", "CAP-20"],
      "rationale": "One bounded read can be reproduced from retained evidence.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    }
  }
}
```

## 5. 수용 기준 매핑

| Acceptance | Evidence |
|---|---|
| Membership, parameters and legacy timing | §§3.1–3.2 and 3.7 define the cut, interval, inventory reconciliation and query limits. |
| Denominators, terminal cases and four streams | §§3.3–3.6 reconcile 40 KRW, retain three draws and disclose late recovery separately. |
| Incomplete evidence | §3.6 gives independent monetary and count examples with nulls, coverage and known subtotals. |
| Seven decisions and registrations | The JSON parses. All seven keys match distinct `PENDING_CONSUMER` registrations for `vintage-metrics-report` in `tests/decision_bindings.json`. The supplied review records passing ledger and binding checks on the preceding note. |
| Report-path deletion finding | Git lists neither `playwright-report` nor `test-results` in the `9cb7d13` tree, current `HEAD` tree or index. Its tracked-deletion query returned neither path. This document introduces no deletion. |

## 6. Open risks

Archived draws may lack timing, complete default histories or operation links. Cohort ages and simulation scenarios also differ. Coverage disclosures and the single recorded cut bound the interpretation of each result.

## 7. 후속 작업

After the supervisor writes this file, its new bytes require a refresh of the nine existing pack fixtures and verification with the decision-ledger, binding and pack checks. Those exact-byte checks remain pending for this revision. The consumer must replay the boundaries, four streams, terminal cases and missing-history examples before its registrations can become `CONSUMED`.
