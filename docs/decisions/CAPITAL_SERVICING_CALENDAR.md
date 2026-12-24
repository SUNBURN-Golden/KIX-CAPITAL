# Capital servicing calendar — logical-day deadlines and eligibility boundaries

> **PROVISIONAL PRODUCT DECISION** · `servicing-calendar-decision` · **2026-12-04**
>
> **Prescribed decision attribution** — Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07).
>
> **Execution provenance** — Three noninteractive Sonnet CLI attempts and the Fable fallback each timed out after 120 seconds. Codex completed this revision from the permitted evidence.
>
> **Supervisor-supplied bases** — KIX-CAPITAL main `031c5e8` · kix-protocol `03c7289`. Simulation and product design only. No real money. Production `NOT_AUTHORIZED`. Accounting, tax and legal treatment remain working assumptions pending professional review.

## 1. 결정 요약

The agenda is a read-only projection at the recorded simulation day. Each row identifies the evidence for its date and any condition that still has to hold.

| Item | Decision | CAP rows | Pending consumer |
|---|---|---|---|
| `agenda_event_catalog` | Admit the six boundary kinds in §3.1. Commands supply evidence only. | CAP-01, CAP-04, CAP-13 | `servicing-deadline-agenda` |
| `recorded_anchor_precedence` | Use accepted records for the same advance at one replay cut, then apply its terms. | CAP-01, CAP-04, CAP-20 | `servicing-deadline-agenda` |
| `boundary_and_same_day_order` | Include the last cure day and first eligible day. Exclude the accrual cutoff. Preserve command order. | CAP-01, CAP-04, CAP-13 | `servicing-deadline-agenda` |
| `conditional_event_labels` | Label the source of the day separately from the consequence of reaching it. | CAP-04, CAP-20 | `servicing-deadline-agenda` |
| `missing_evidence_behavior` | Use a null day and a reason for an unsupported date. Retire extinguished opportunities. | CAP-04, CAP-20 | `servicing-deadline-agenda` |
| `agenda_horizon_bounds` | Default to 30 days ahead, allow 0–366, and return at most 128 rows across all advances. | CAP-04, CAP-20 | `servicing-deadline-agenda` |

## 2. KIX 비전 연결

Authority model A-4 preserves an accepted command’s source position and requires current authority for external execution. The agenda uses that distinction locally. A replay can show that the default time gate opened on day 36. To say the operator recorded a default on day 42, it must cite the day attached to that accepted command. See kix-protocol `03c7289`, `docs/decisions/AUTHORITY_MODEL_1.md` §A-4.

Capital’s recovery decision supplies the maturity rebase, distinguishes the estimated and recorded bases for writeoff, and defines the exclusive interest cutoff. The agenda uses the applicable `CAPITAL-TERMS-V1` fields cited through that policy and the supplied decision text. The local seam limits this projection to `SIMULATED` evidence. The CAP-16 producer/SDK binding remains `NOT_BOUND`. [Capital default recovery, §§2, 4.1–4.2 and 4.7](CAPITAL_DEFAULT_RECOVERY.md) · [Capital seams](../SEAMS.md)

## 3. 항목별 결정

### 3.1 `agenda_event_catalog`

All dates are integer `sim_day` values. Resolve tenor, cure window, grace `G` (`term.grace_days_after_maturity`) and writeoff wait `L` (`default_loss_treatment.writeoff_days_after_default`) from the adopted terms applicable to the advance. The numbers in §3.5 are fixture inputs.

| Kind, in display order | Authoritative date | Boundary |
|---|---|---|
| `CURE_DEADLINE` | Folded margin record’s `cure_deadline`, or its recorded `call_day` plus `additional_margin.cure_window_days` | Last day `C` for a qualifying cure of this call. |
| `MATURITY` | Recorded contractual maturity, or recorded draw day plus applicable tenor. Apply established acceleration anchors under §3.2 to obtain `M`. | Last ordinary-rate day while accrual is open. |
| `DEFAULT_INTEREST_FROM` | `M + 1` | First possible late-interest day on outstanding principal. |
| `DEFAULT_ELIGIBLE` | `E = M + G + 1` | First day satisfying the time condition for default. |
| `INTEREST_STOP` | Under `AT_CLOSE_OR_WRITEOFF`, use the earlier applicable endpoint among `K` (the recorded logical day of the accepted FSM `close`) and `W` (defined below). | First day excluded from accrual. Payoff and close have separate records. |
| `WRITEOFF_ELIGIBLE` | `W = D + L`, where `D` is the overlay `sim_day` attached to the accepted FSM `default` for this advance. | First day satisfying the time condition for writeoff. Posting also requires the existing state, positive effective principal, waterfall evidence and operator authority. |

### 3.2 `recorded_anchor_precedence`

Read the recorded clock, FSM history and overlay at the same journal cut. Cite the advance and the entry or replay position establishing each anchor. For a derived day, also cite the rule and its inputs. For a draw, use `overlay.draw_day_for` at the accepted draw’s F04 journal index. The last clock entry with `after_journal_index` at or before that index supplies the day. A complete history with no preceding clock advance establishes the initial day zero. A portfolio query’s assumed draw day, including its default zero, cannot establish this fact.

An established uncured call rebases maturity at `C`. For insolvency notice or evidence fraud, use the operator-recorded event day. For each established acceleration take `min(current maturity, anchor)`. While a cure is still possible, retain current maturity. A projection may explain what would follow *if uncured*.

An assumption-based rollup supplies no anchor, even when its number agrees with the records. **Never derive `D` from `E`.** Neither `DEFAULTED` alone, the current day nor a journal ordinal dates the default. A rollup’s `earliest_writeoff_sim_day = E + L` stays outside the agenda’s dated rows even after default. Use the validated `default_anchor` linked to the accepted command. Its `default_sim_day` supplies `D` and its `writeoff_eligible_sim_day` supplies `W`. The recovery fold’s actual writeoff posting day cannot move `W`.

For `K`, require evidence linking the **accepted `close` command itself** to its logical day at that journal position. The accepted final `repay` dates the payoff and can establish zero outstanding principal. Only the separately dated `close` establishes the close-based cutoff. On the writeoff path, `W` applies even when posting occurs later.

### 3.3 `boundary_and_same_day_order`

Fold accepted commands and clock records in journal order before evaluating the agenda. A qualifying cure on `C` is timely. An unresolved call establishes uncured acceleration only when the existing fold observes a day strictly after `C`, with maturity anchored at `C`. A clock jump across `C` creates no intermediate command. A later partial repayment may reduce principal while accelerated maturity stays fixed.

Grace includes `M + G`. From `E` onward, repayment and default retain their existing state and balance checks. If a repayment has already extinguished the exposure at the cut, omit the default opportunity. If an accepted default came first, use the resulting defaulted state. Display order never decides which command succeeds.

Accrual includes the draw day and excludes the applicable endpoint. Zero outstanding principal contributes zero interest while a paid-off advance awaits `close`. After default, memo accrual includes `D` and excludes `W`, subject to earlier applicable close. On a shared `W`, display `INTEREST_STOP` before `WRITEOFF_ELIGIBLE`. Reaching that day does not post a writeoff.

### 3.4 `conditional_event_labels`

Each row has a `date_basis` and a `meaning`. Use `RECORDED` for a day carried by its cited record and `POLICY_FROM_RECORDS` for arithmetic on established anchors. `UNAVAILABLE` on both axes requires `sim_day=null` and a reason.

Use `CONDITIONAL_BOUNDARY` when the consequence depends on a predicate, and name that predicate even if the date is recorded or already reached. Use `EFFECTIVE_BOUNDARY` when replay establishes the consequence. Use `RECORDED_BOUNDARY` when reporting only an expressly assigned date, such as the deadline recorded on a call. A default-eligibility row cannot attest that default occurred. Every result carries `SIMULATED`, `provisional=true` and `execution_authorized=false`.

### 3.5 `missing_evidence_behavior`

Keep independent rows when one anchor is missing. Use `DRAW_DAY_UNKNOWN` or `TERMS_UNAVAILABLE` for a missing input and `ANCHOR_CONFLICT` for inconsistent authoritative evidence on which a date depends. For a prospective writeoff before default, use `DEFAULT_NOT_RECORDED`. For an accepted but undated default, use `DEFAULT_DAY_UNKNOWN`.

After payoff, until an accepted `close` is recorded, the cutoff is unavailable with `CLOSE_NOT_RECORDED`. An accepted but undated `close` gives `CLOSE_DAY_UNKNOWN`. Use a sole established endpoint if the other route is inapplicable. If a missing applicable endpoint could change which day is earlier, leave the cutoff unavailable. Omit known-inapplicable opportunities, including cure and default after full payoff and writeoff eligibility after posting.

| Worked case | Expected result at the stated cut |
|---|---|
| Normal maturity | Draw on 12 plus a 60-day tenor gives `M=72`. With 10 grace days, late interest can start on 73, grace includes 82 and `E=83`. A rollup assuming draw on zero gives no agenda date. |
| Timely cure | Draw on 0, maturity 60, call on 20, `C=25`. A qualifying repayment on 25 retires that call’s deadline. Maturity stays 60. |
| Irreversible acceleration | If the same call remains unresolved when the clock reaches 26, `M=25`, late interest can start on 26 and `E=36`. A partial repayment on 27 leaves `M=25`. |
| Delayed default | On day 36, eligibility alone leaves `D` and `W` unavailable. An accepted default dated 42 and a 90-day wait give `W=132`. Memo accrual includes 131 and excludes 132. Discard the rollup estimate of 126. |
| Terminal cases | Full `repay` on 55 leaves zero principal and retires prospective cure and default. At that cut `K` is unavailable. An accepted `close` dated 58 establishes `INTEREST_STOP=58` exclusive. No interest accrues on the zero balance on days 55–57. On the default path above, writeoff posted on 140 retains cutoff 132. Later residual recovery creates no new deadline. |

### 3.6 `agenda_horizon_bounds`

Start at recorded day `S`. Accept integer lookahead `H` from 0 through 366, default 30. Include both ends of `[S, S+H]`. Reject invalid lookaheads. A missing `S` returns an unavailable agenda with `CLOCK_DAY_UNKNOWN`.

Carry in an earlier outstanding maturity or still-open eligibility gate once as `OPEN_AT_START`, preserving its original day. A past interest stop is ineligible for carry-in. A zero-day horizon includes today, those carry-ins and applicable unavailable rows. Sort dated rows by day, catalog rank, advance ID and source identity. Put unavailable rows last, ordered by catalog rank, advance ID and source identity. After filtering and ordering, return the first 128 rows across all categories. Report `omitted_count` as the exact overflow and `truncated` as whether that count is positive.

## 4. 결정 레코드

```capital-decision-v1
{
  "schema": "capital-decision-v1",
  "decision_id": "servicing-calendar-decision",
  "decided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
  "date": "2026-12-04",
  "provisional": true,
  "status": "PROVISIONAL_PRODUCT_DECISION",
  "pending_consumer": "servicing-deadline-agenda",
  "entries": {
    "agenda_event_catalog": {
      "status": "ADOPTED",
      "value": {"kinds": ["CURE_DEADLINE", "MATURITY", "DEFAULT_INTEREST_FROM", "DEFAULT_ELIGIBLE", "INTEREST_STOP", "WRITEOFF_ELIGIBLE"], "default_command_day": "recorded anchor only"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04", "cap_rows": ["CAP-01", "CAP-04", "CAP-13"],
      "rationale": "Each boundary has a servicing rule and an attributable date source.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "recorded_anchor_precedence": {
      "status": "ADOPTED",
      "value": {"cut": "same advance, consistent FSM and overlay cut", "sources": ["accepted dated records", "policy derivation from those records"], "default_day_source": "overlay sim_day of accepted default", "close_day_source": "sim_day linked to accepted close", "derive_default_day_from_eligibility": false, "rollup_fallback": false},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04", "cap_rows": ["CAP-01", "CAP-04", "CAP-20"],
      "rationale": "Dating each command at its own journal position distinguishes eligibility, payoff and closure.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "boundary_and_same_day_order": {
      "status": "ADOPTED",
      "value": {"cure": "through C inclusive", "late_interest": "M+1", "default_eligible": "from M+G+1 inclusive", "writeoff_eligible": "from W=D+L inclusive", "accrual_end": "earliest applicable accepted close day or W, exclusive", "payoff_dates_close": false, "state_order": "journal order", "display_rank": ["CURE_DEADLINE", "MATURITY", "DEFAULT_INTEREST_FROM", "DEFAULT_ELIGIBLE", "INTEREST_STOP", "WRITEOFF_ELIGIBLE"]},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04", "cap_rows": ["CAP-01", "CAP-04", "CAP-13"],
      "rationale": "Replay resolves same-day actions. Zero principal can precede the formal accrual cutoff.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "conditional_event_labels": {
      "status": "ADOPTED",
      "value": {"date_basis": ["RECORDED", "POLICY_FROM_RECORDS", "UNAVAILABLE"], "meaning": ["RECORDED_BOUNDARY", "CONDITIONAL_BOUNDARY", "EFFECTIVE_BOUNDARY", "UNAVAILABLE"], "conditional_predicate_required": true, "execution_authorized": false},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04", "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "An exact date can carry a conditional consequence.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "missing_evidence_behavior": {
      "status": "ADOPTED",
      "value": {"unavailable_day": null, "require_reason": true, "default_day_fallback": "NONE", "close_day_fallback": "NONE", "known_inapplicable": "omit", "terminal": "suppress extinguished obligations", "independent_rows": "retain"},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04", "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "A missing date affects only boundaries that depend on it.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    },
    "agenda_horizon_bounds": {
      "status": "ADOPTED",
      "value": {"start": "recorded S", "end_inclusive": "S+H", "default_horizon_days": 30, "min_horizon_days": 0, "max_horizon_days": 366, "max_rows_total": 128, "include_open_carry_ins": true, "overflow": ["truncated", "omitted_count"]},
      "provided_by": "Sonnet 5.5 xhigh (Fable 5.1 after 3 failed attempts), delegated by JunTae 2026-10-08 (lanes 10-16 09:07)",
      "date": "2026-12-04", "cap_rows": ["CAP-04", "CAP-20"],
      "rationale": "A finite view preserves open gates and reports exactly how many rows it omits.",
      "provisional": true, "basis": "PRODUCT_DECISION"
    }
  }
}
```

## 5. 수용 기준 매핑

| Acceptance criterion | Evidence |
|---|---|
| Six adopted items and pending consumer | §4 contains one decision block. All six entries have verified `PENDING_CONSUMER` bindings to `servicing-deadline-agenda` in `tests/decision_bindings.json`. |
| Admitted boundaries and authority for every date | §§3.1–3.2 give the catalog, terms and record sources, including the accepted `close` after payoff. |
| Inclusive and exclusive days and same-day order | §3.3 covers cure, maturity, grace, default eligibility, accrual and writeoff. Command outcomes follow journal order. |
| Recorded, conditional and unavailable dates | §§3.4–3.5 define evidence, predicates, null reasons and retirement. §3.2 prohibits deriving a default-command day from eligibility. |
| Worked cases | §3.5 covers normal maturity, timely cure, irreversible acceleration, delayed default, separate payoff and close, and post-writeoff recovery. |
| Horizon and output bounds | §3.6 specifies the inclusive 0–366-day lookahead, 30-day default, carry-ins and combined 128-row cap with exact overflow. |

## 6. Open risks

Legacy terminal records can lack a command day. The affected boundary remains unavailable.

## 7. 후속 작업

`servicing-deadline-agenda` owns the pending read-only implementation. Verify §3.5 at each indicated cut, including the interval between payoff and close. Check an undated terminal command, a zero-day horizon and 129 qualifying rows with exactly one omission. Repeated reads must preserve the clock, journal and results. Scope excludes new terms, extensions, waivers, scheduling commands, automatic clock advancement, calendar integrations and wall-clock deadlines.
