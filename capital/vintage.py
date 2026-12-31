"""Describe recorded SIMULATED servicing at one audited draw-cohort cut."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import hashlib
from pathlib import Path
import sys

from capital import audit, evidence, overlay, policy_capsule, recovery, resources, store
from capital.overlay_replay import journal_day, validate_repayment_links
from capital.verify import loads

NOTE = 'CAPITAL_VINTAGE_METRICS.md'
FORMAT = 'CAPITAL-VINTAGE-METRICS-V1'
LABELS = ['SIMULATED', 'DESCRIPTIVE_ONLY', 'PROVISIONAL_PRODUCT_DECISION']
ITEMS = ('cohort_membership_and_width', 'draw_day_evidence', 'metric_population_and_denominators',
         'repayment_and_recovery_classification', 'terminal_case_retention',
         'unknown_evidence_treatment', 'report_bounds_and_labels')
COMPONENTS = ('principal_krw', 'interest_krw', 'default_interest_krw')
# Section 3.3. The DPD bands are independent of the cohort width.
BANDS = (('current', 0, 1), ('dpd_1_29', 1, 30), ('dpd_30_59', 30, 60),
         ('dpd_60_89', 60, 90), ('dpd_90_plus', 90, None))
RATIOS = {
    'f04_principal_repaid_share': 'f04_principal_repaid_krw',
    'allocated_recovery_principal_share': 'allocated_recovery_principal_krw',
    'recorded_principal_serviced_share': 'recorded_principal_serviced_krw',
    'recorded_writeoff_principal_share': 'recorded_writeoff_principal_krw',
    'remaining_principal_share': 'remaining_principal_krw',
    'overdue_principal_share': 'overdue_principal_krw',
    'dpd_30_plus_principal_share': 'dpd_30_plus_principal_krw',
    'recorded_default_incidence': 'defaulted_draw_count',
}
_DEFAULT = object()


class _Refusal(ValueError):
    pass


def _policy(note, ledger):
    """Read the bounds and reject semantics unsupported by this V1 evaluator."""
    block = note['block'] or {}
    if (not ledger or ledger.validate_note_bytes(note['raw_bytes'], NOTE)[0]
            or block.get('decision_id') != 'vintage-metrics-decision'
            or block.get('provisional') is not True or block.get('status') != LABELS[-1]):
        raise _Refusal('NOT_BOUND')
    origin, timing, ratios, streams, terminal, gaps, bounds = (overlay._adopted(block, k) for k in ITEMS)
    if not all((origin, timing, ratios, streams, terminal, gaps, bounds)):
        raise _Refusal('NOT_BOUND')
    width = origin.get('width_sim_days')
    if not (origin.get('unit') == 'accepted draw operation' and type(width) is int and width > 0
            and type(origin.get('origin_sim_day')) is int and origin['origin_sim_day'] == 0
            and origin.get('interval') == f'[{width}k,{width}(k+1))'
            and timing.get('inference') == 'FORBIDDEN' and timing.get('require') == 'explicit draw-linked logical day'
            and timing.get('legacy_population') == 'UNASSIGNED_DRAW_DAY'
            and ratios.get('principal_denominator') == 'P' and ratios.get('count_denominator') == 'N'
            and ratios.get('observation_cut') == 'C' and ratios.get('ratios') == 'section 3.3'
            and ratios.get('zero_reason') == 'ZERO_DENOMINATOR' and ratios.get('zero_denominator', 1) is None
            and streams.get('streams') == ['F04_PRINCIPAL', 'ASSERTED_OVERLAY_PAYMENT',
                                           'ALLOCATED_PRE_WRITEOFF_RECOVERY', 'UNALLOCATED_POST_WRITEOFF_RECOVERY']
            and streams.get('principal_serviced') == 'F + R_p'
            and streams.get('late_recovery_allocation', 1) is None
            and streams.get('allocation_reason') == 'UNALLOCATED_BY_POLICY'
            and terminal.get('retain') == ['CLOSED', 'DEFAULTED', 'WRITTEN_OFF']
            and terminal.get('keep') == ['N', 'P', 'originating_cohort']
            and terminal.get('late_recovery') == 'attach to original draw'
            and gaps.get('imputation') == 'FORBIDDEN' and gaps.get('affected_metric', 1) is None
            and gaps.get('reason') == 'INCOMPLETE_EVIDENCE'
            and gaps.get('all_metrics') == ['eligible_draw_count', 'complete_draw_count',
                                            'incomplete_draw_count', 'reason_codes']
            and gaps.get('money') == 'known_subtotal_krw' and gaps.get('counts') == 'known_subtotal_draw_count'
            and gaps.get('default_incidence') == 'known_defaulted_draw_count'
            and bounds.get('format') == FORMAT and bounds.get('labels') == LABELS
            and bounds.get('parameters') == ['snapshot_ref', 'cohort_start_sim_day', 'cohort_count']
            and bounds.get('production') == 'NOT_AUTHORIZED' and bounds.get('read_only') is True
            and type(bounds.get('snapshot_count')) is int and bounds['snapshot_count'] == 1
            and all(type(bounds.get(k)) is int and bounds[k] > 0
                    for k in ('max_cohorts', 'max_draws', 'max_source_records'))):
        raise _Refusal('NOT_BOUND')
    return {**bounds, 'width': width, 'unassigned': timing['legacy_population']}


@dataclass(frozen=True)
class _Part:
    """Per-draw evidence. A known contribution can survive a gap in its stream."""
    known: int = 0
    complete: bool = True

    @property
    def value(self):
        return self.known if self.complete else None


def _total(rows, key, available):
    values = [r.get(key) for r in rows]
    known = [v for v in values if type(v) is int and v >= 0]
    return _Part(sum(known), available and len(known) == len(rows))


def _measure(draw, day):
    """Measure one draw before pooling. Never offset a negative balance with another draw."""
    original = _total([draw], 'original_principal_krw', True)
    repaid = _total(draw['f04_repayments'], 'amount_krw', draw['repayments_complete'])
    default = _Part(int(draw['default'] is not None), draw['default_history_complete'])
    paid = draw['asserted_payments']
    pre, late = draw['pre_writeoff_recoveries'], draw['post_writeoff_recoveries']
    payments_ok, recovery_ok = draw['payments_complete'], draw['recovery_complete']
    writeoff = draw['writeoff']
    written = _total([writeoff] if writeoff else [], 'writeoff_principal_krw', recovery_ok)
    residual = late[-1] if late else writeoff
    parts = {
        'draw_count': _Part(1), 'original_principal_krw': original, 'defaulted_draw_count': default,
        'f04_principal_repaid_krw': repaid,
        'asserted_payment_gross_krw': _total(paid, 'amount_krw', payments_ok),
        # Unapplied cash carries forward. Adding successive ending stocks would count it twice.
        'asserted_payment_unapplied_krw': _total(paid[-1:], 'unapplied_after_krw', payments_ok),
        'pre_writeoff_recovery_gross_krw': _total(pre, 'amount_krw', recovery_ok),
        'recorded_writeoff_principal_krw': written,
        'post_writeoff_recovery_gross_krw': _total(late, 'amount_krw', recovery_ok),
        'residual_claim_krw': _total([residual] if residual else [], 'residual_claim_krw', recovery_ok),
    }
    for key in COMPONENTS:
        parts['asserted_payment_' + key] = _total(paid, key, payments_ok)
        parts['allocated_recovery_' + key] = _total(pre, key, recovery_ok)
    recovered = parts['allocated_recovery_principal_krw']
    reconciled = draw['links_verified'] and repaid.complete and recovered.complete
    serviced = repaid.known + recovered.known
    remaining = original.known - serviced - written.known
    valid = reconciled and original.complete and written.complete and remaining >= 0
    supported = reconciled and (not original.complete or serviced <= original.known)
    parts['recorded_principal_serviced_krw'] = _Part(serviced, supported)
    parts['remaining_principal_krw'] = _Part(remaining if valid else 0, valid)
    maturity = draw['effective_maturity_sim_day']
    dpd = max(0, day - maturity) if valid and remaining and maturity is not None else None
    known_age = valid and (remaining == 0 or dpd is not None)
    for key, lo, hi in (*BANDS, ('overdue', 1, None), ('dpd_30_plus', 30, None)):
        included = dpd is not None and lo <= dpd and (hi is None or dpd < hi)
        parts[key + '_principal_krw'] = _Part(remaining if included else 0, known_age)
    return parts, dpd


def _metric(values, *, count=False, denominators=None):
    """For ratios intersect coverage by draw, keeping each independently known side."""
    subtotal = sum(v.known for v in values)
    complete = sum(v.complete for v in values)
    value = subtotal if complete == len(values) else None
    key = 'known_subtotal_draw_count' if count else 'known_subtotal_krw'
    reasons, extra = [], {}
    if denominators is not None:
        denominator = sum(d.known for d in denominators) if all(d.complete for d in denominators) else None
        complete = sum(v.complete and d.complete for v, d in zip(values, denominators))
        if denominator == 0:
            reasons.append('ZERO_DENOMINATOR')
        extra.update(numerator=value, denominator=denominator, percent=None)
        if count:
            extra['known_defaulted_draw_count'] = subtotal
        if denominator and value is not None:
            hundredths = (value * 10_000 + denominator // 2) // denominator
            extra['percent'] = f'{hundredths // 100}.{hundredths % 100:02d}'
            value = {'numerator': value, 'denominator': denominator}
        else:
            value = None
    if complete != len(values):
        reasons.append('INCOMPLETE_EVIDENCE')
    return {'value': value, key: subtotal, 'eligible_draw_count': len(values),
            'complete_draw_count': complete, 'incomplete_draw_count': len(values) - complete,
            'reason_codes': reasons, **extra}


def _inventory(rows):
    return {'draw_count': _metric([_Part(1) for _ in rows], count=True),
            'original_principal_krw': _metric([_total([r], 'original_principal_krw', True) for r in rows])}


def _group(rows, day, *, dated):
    columns = defaultdict(list)
    members = []
    for row in rows:
        parts, dpd = _measure(row, day)
        for name, part in parts.items():
            columns[name].append(part)
        members.append({**row, 'dpd': dpd, 'remaining_principal_krw': parts['remaining_principal_krw'].value,
                        'incomplete_metrics': sorted(k for k, v in parts.items() if not v.complete)})
    names = {'draw_count', 'defaulted_draw_count', 'original_principal_krw', *RATIOS.values(),
             'asserted_payment_gross_krw', 'asserted_payment_unapplied_krw',
             'pre_writeoff_recovery_gross_krw', 'post_writeoff_recovery_gross_krw', 'residual_claim_krw',
             *('asserted_payment_' + k for k in COMPONENTS), *('allocated_recovery_' + k for k in COMPONENTS),
             *(k + '_principal_krw' for k, _, _ in BANDS)}
    metrics = {k: _metric(columns[k], count=k.endswith('_count')) for k in sorted(names)}
    ratios = {}
    if dated:
        for key, numerator in RATIOS.items():
            count = numerator == 'defaulted_draw_count'
            denominator = 'draw_count' if count else 'original_principal_krw'
            ratios[key] = _metric(columns[numerator], count=count, denominators=columns[denominator])
    else:
        for reason in ('MISSING', 'CONFLICTING'):
            metrics[reason.lower() + '_draw_day_count'] = _metric(
                [_Part(int(row['timing_status'] == reason)) for row in rows], count=True)
    return {'draws': members, 'metrics': metrics, 'ratios': ratios}


def _unique(journal, key):
    seen = {}
    for i, entry in enumerate(journal):
        identity = entry[key]
        if identity in seen:
            if entry != seen[identity]:
                raise _Refusal('CONFLICTING_OPERATION')
            continue
        seen[identity] = entry
        yield i, entry


def _timing(events, draw_index, clocks, day):
    # The clock can disprove a conflicting stamp. It cannot supply a missing one.
    stamps = []
    for index, entry in events:
        field = {overlay.KIND_INTEREST: 'draw_day', overlay.KIND_EXTENSION: 'draw_sim_day'}.get(entry['kind'])
        if field:
            stamp = entry['payload'][field]
            if stamp > day:
                raise _Refusal('DRAW_AFTER_SNAPSHOT')
            stamps.append({'index': index, 'overlay_id': entry['overlay_id'], 'field': field,
                           'draw_sim_day': stamp, 'after_journal_index': entry['after_journal_index']})
    if not stamps:
        return None, 'MISSING', []
    observed = journal_day(clocks, draw_index)
    if any(s['draw_sim_day'] != observed or s['after_journal_index'] <= draw_index for s in stamps):
        return None, 'CONFLICTING', stamps
    return stamps[0]['draw_sim_day'], 'RECORDED', stamps


def _maturity(events):
    """Use only explicit schedule stamps, preserving subsequent accelerations."""
    day, accelerated = None, None
    refs = []
    for index, entry in events:
        kind, payload = entry['kind'], entry['payload']
        if kind == overlay.KIND_INTEREST:
            day = payload['maturity_day']
        elif kind == overlay.KIND_EXTENSION:
            day = payload['new_maturity_sim_day']
        elif kind in (overlay.KIND_MARGIN_ACCELERATION, 'acceleration_event'):
            after = payload['maturity_after']
            accelerated = after if accelerated is None else min(accelerated, after)
        elif kind == overlay.KIND_MARGIN_CALL:
            day = payload['maturity_day']
        else:
            continue
        refs.append({'index': index, 'overlay_id': entry['overlay_id'], 'kind': kind})
    candidates = [v for v in (day, accelerated) if v is not None]
    return min(candidates, default=None), refs


def _stream_rows(events, links):
    payments, before, late = [], [], []
    writeoff = None
    for index, entry in events:
        kind, payload = entry['kind'], entry['payload']
        ref = {'index': index, 'overlay_id': entry['overlay_id'], 'sim_day': entry['sim_day']}
        if kind == overlay.KIND_REPAYMENT:
            key = payload['f04_operation_id']
            if key is not None and links[key]['overlay_id'] != entry['overlay_id']:
                raise _Refusal('PAYMENT_LINK_MISMATCH')
            payments.append({**ref, 'amount_krw': payload['amount_krw'], **payload['allocation'],
                             'unapplied_before_krw': payload['unapplied_before_krw'],
                             'f04_operation_id': key, 'f04_receipt_ref': payload['f04_receipt_ref']})
        elif kind == 'WRITEOFF':
            writeoff = {**ref, 'writeoff_principal_krw': payload['writeoff_principal_krw'],
                        'residual_claim_krw': payload['residual_claim_krw']}
        elif kind == 'RECOVERY':
            gross = payload['amount_krw']
            if payload['phase'] == 'POST_DEFAULT' and writeoff is None:
                split = payload.get('allocation') or {}
                if all(k in split for k in COMPONENTS) and sum(split[k] for k in COMPONENTS) != gross:
                    raise _Refusal('RECOVERY_ALLOCATION_MISMATCH')
                before.append({**ref, 'amount_krw': gross, **split})
            elif payload['phase'] == 'POST_WRITEOFF' and writeoff is not None:
                late.append({**ref, 'amount_krw': gross, 'allocation': None,
                             'allocation_reason': 'UNALLOCATED_BY_POLICY',
                             'residual_claim_krw': payload['residual_claim_krw']})
            else:
                raise _Refusal('RECOVERY_PHASE_MISMATCH')
    return {'asserted_payments': payments, 'pre_writeoff_recoveries': before,
            'post_writeoff_recoveries': late, 'writeoff': writeoff}


def _draws(service, state, journal, entries, bound, policy):
    """Index the accepted F04 journal and the distinct, linked overlay entries.

    This path requires a full replay and successful receipt reconciliation.
    Therefore command histories are complete even for a legacy F04-only file.
    The overlay may independently lack a binding or a dated default anchor.
    """
    if len(journal) + len(entries) > policy['max_source_records']:
        raise _Refusal('REPORT_LIMIT_EXCEEDED')
    draws, original, repayments, defaults, closes = [], {}, defaultdict(list), {}, {}
    for index, entry in _unique(journal, 'idempotency_key'):
        ref, op, body = entry['advance_id'], entry['op'], entry['body']
        link = {'index': index, 'operation_id': entry['idempotency_key']}
        if op == 'offer':
            original[ref] = body['amount']
        elif op == 'draw':
            draws.append((ref, link))
        elif op == 'repay':
            repayments[ref].append({**link, 'amount_krw': body['amount'], 'repay_id': body['repay_id']})
        elif op == 'default':
            defaults[ref] = link
        elif op == 'close':
            closes[ref] = link
    if len(draws) > policy['max_draws']:
        raise _Refusal('REPORT_LIMIT_EXCEEDED')
    # The pinned F04 replay accepts at most one draw per advance. Never
    # distribute an advance-level amount across ambiguous draw identities.
    drawn = {ref for ref, _ in draws}
    if len(drawn) != len(draws):
        raise _Refusal('AMBIGUOUS_DRAW_ATTRIBUTION')
    links = validate_repayment_links(entries, journal, receipts=service.receipts)
    clocks, by_ref = [], defaultdict(list)
    for i, entry in _unique(entries, 'overlay_id'):
        kind, payload = entry['kind'], entry['payload']
        if kind == overlay.KIND_CLOCK:
            clocks.append(entry)
        elif kind in (overlay.KIND_INTEREST, overlay.KIND_REPAYMENT, overlay.KIND_EXTENSION,
                      *overlay.MARGIN_KINDS, *recovery.KINDS):
            ref = payload.get('advance_ref') if kind == overlay.KIND_REPAYMENT else payload['advance_id']
            if ref not in drawn:
                raise _Refusal('UNLINKED_OVERLAY_ENTRY')
            by_ref[ref].append((i, entry))
    rows = []
    for ref, link in draws:
        events = by_ref[ref]
        day, timing, stamps = _timing(events, link['index'], clocks, state['sim_day'])
        if any(e['after_journal_index'] <= link['index'] and e['kind'] != overlay.KIND_INTEREST
               for _, e in events):
            raise _Refusal('SERVICING_BEFORE_DRAW')
        maturity, maturity_refs = _maturity(events)
        coverage = bound and (ref not in defaults or recovery.anchor(state, ref) is not None)
        row = {'advance_id': ref, 'draw': link, 'original_principal_krw': original[ref],
               'phase': service.machine.view(ref)['phase'], 'draw_sim_day': day,
               'timing_status': timing, 'draw_day_evidence': stamps,
               'effective_maturity_sim_day': maturity if bound else None, 'maturity_evidence': maturity_refs,
               'default': defaults.get(ref), 'close': closes.get(ref), 'f04_repayments': repayments[ref],
               'default_history_complete': True, 'repayments_complete': True,
               'payments_complete': bound, 'recovery_complete': coverage, 'links_verified': True,
               **_stream_rows(events, links)}
        rows.append(row)
    return rows


def _reconcile(group, service, state):
    """Compare the journal sums to independent FSM and overlay fold balances."""
    expected = dict.fromkeys((
        'original_principal_krw', 'f04_principal_repaid_krw', 'defaulted_draw_count',
        'asserted_payment_unapplied_krw', 'recorded_writeoff_principal_krw',
        'remaining_principal_krw', 'residual_claim_krw', 'post_writeoff_recovery_gross_krw',
        *('asserted_payment_' + k for k in COMPONENTS), *('allocated_recovery_' + k for k in COMPONENTS),
    ), 0)
    expected['draw_count'] = len(group['draws'])
    for row in group['draws']:
        ref = row['advance_id']
        case = service.machine.view(ref)
        paid = overlay._payments(state, ref)
        rec = recovery.recovered(state, ref)
        expected['original_principal_krw'] += case['drawn_exposure']
        expected['f04_principal_repaid_krw'] += case['repaid_exposure']
        expected['defaulted_draw_count'] += int(case['phase'] == 'DEFAULTED')
        expected['asserted_payment_principal_krw'] += paid['principal_krw']
        expected['asserted_payment_interest_krw'] += paid['paid_interest_krw']
        expected['asserted_payment_default_interest_krw'] += paid['paid_default_krw']
        expected['asserted_payment_unapplied_krw'] += paid['unapplied_cash_krw']
        expected['allocated_recovery_principal_krw'] += rec['principal_recovered_krw']
        expected['allocated_recovery_interest_krw'] += rec['paid_interest_krw']
        expected['allocated_recovery_default_interest_krw'] += rec['paid_default_krw']
        expected['recorded_writeoff_principal_krw'] += rec['written_off_krw']
        expected['remaining_principal_krw'] += (case['outstanding_exposure'] - rec['principal_recovered_krw']
                                                - rec['written_off_krw'])
        if rec['writeoff_sim_day'] is not None:
            expected['residual_claim_krw'] += rec['residual_claim_krw']
            expected['post_writeoff_recovery_gross_krw'] += (row['writeoff']['residual_claim_krw']
                                                             - rec['residual_claim_krw'])
    expected['asserted_payment_gross_krw'] = (sum(expected['asserted_payment_' + k] for k in COMPONENTS)
                                              + expected['asserted_payment_unapplied_krw'])
    expected['pre_writeoff_recovery_gross_krw'] = sum(expected['allocated_recovery_' + k] for k in COMPONENTS)
    expected['recorded_principal_serviced_krw'] = (expected['f04_principal_repaid_krw']
                                                  + expected['allocated_recovery_principal_krw'])
    metrics = group['metrics']
    for name, amount in expected.items():
        if metrics[name]['value'] is not None and metrics[name]['value'] != amount:
            raise _Refusal('RECONCILIATION_FAILED')
    group['reconciliation'] = {name: 'MATCHED' if metrics[name]['value'] is not None else 'NOT_CHECKED'
                               for name in sorted(expected)}


def _compose(service, document, source, policy, start, count):
    journal, entries = document['payload']['journal'], service.overlay_entries
    state = overlay.fold(entries, len(journal))
    day, width = state['sim_day'], policy['width']
    binding = state['terms_binding']
    terms = service.terms.status()
    bound = bool(binding and binding['status'] == 'BOUND' and terms['status'] == 'BOUND'
                 and binding['terms_version'] == terms['terms_version'])
    source.update(sim_day=day, f04_end_position=len(journal), overlay_end_position=len(entries),
                  overlay_state_digest=overlay.state_digest(state),
                  overlay_section_sha256=document.get('overlay', {}).get('section_sha256'),
                  recorded_terms_binding=binding, terms_status='BOUND' if bound else 'NOT_BOUND')
    rows = _draws(service, state, journal, entries, bound, policy)
    buckets = {start + i * width: [] for i in range(count)}
    unassigned, outside = [], []
    for row in rows:
        stamp = row['draw_sim_day']
        if stamp is None:
            unassigned.append(row)
        else:
            buckets.get(stamp // width * width, outside).append(row)
    cohorts = []
    for first, members in buckets.items():
        group = _group(members, day, dated=True)
        _reconcile(group, service, state)
        cohorts.append({'cohort_start_sim_day': first, 'end_sim_day_exclusive': first + width,
                        'status': 'OPEN_COHORT' if day < first + width else 'CLOSED_COHORT', **group})
    undated = _group(unassigned, day, dated=False)
    _reconcile(undated, service, state)
    reasons = []
    if rows and not bound:
        reasons.append('TERMS_BINDING_NOT_BOUND')
    if unassigned:
        reasons.append(policy['unassigned'])
    if any(row['incomplete_metrics'] for group in (*cohorts, undated) for row in group['draws']):
        reasons.append('INCOMPLETE_EVIDENCE')
    return {'status': 'INCOMPLETE' if reasons else 'COMPLETE', 'reasons': reasons,
            'inventory': _inventory(rows), 'cohorts': cohorts,
            'unassigned': {'population': policy['unassigned'], **undated},
            'outside_range': {**_inventory(outside), 'draws': [
                {k: row[k] for k in ('advance_id', 'draw', 'draw_sim_day', 'draw_day_evidence',
                                     'original_principal_krw')}
                for row in outside]}}


def _installed_inputs():
    # Use the workspace restore inventory so the audit and second, in-memory
    # restore see the same local policies, even if the checkout changes.
    names = {Path(p).name for p in policy_capsule.INVENTORY
             if p not in (policy_capsule.COVERAGE, policy_capsule.DECISION)}
    frozen, hashes = {}, {}
    for name in sorted(names | {NOTE}):
        path = resources.note_path(name)
        try:
            raw = path.read_bytes()
        except (OSError, KeyError):
            raw = None
        frozen[str(path)] = raw
        hashes[name] = hashlib.sha256(raw).hexdigest() if raw is not None else None
    return frozen, hashes


def report_bytes(raw, *, cohort_start_sim_day=0, cohort_count=_DEFAULT):
    """A snapshot reference is the SHA-256 of the sole captured envelope."""
    snapshot = hashlib.sha256(raw).hexdigest() if raw is not None else None
    frozen, hashes = _installed_inputs()
    ledger = resources.load_ledger()
    source = {'workspace_sha256': snapshot}
    result = {'format': FORMAT, 'label': LABELS[0], 'labels': LABELS.copy(), 'production': 'NOT_AUTHORIZED',
              'source': source, 'current_local_policy_sha256': hashes, 'funds_executed': False,
              'lock_taken': False, 'workspace_mutated': False, 'historical_policy_authentication': 'NOT_BOUND',
              'actual_investment_performance': 'NOT_BOUND', 'accounting_recognition': 'NOT_BOUND',
              'legal_tax_basis': 'WORKING_ASSUMPTION_PENDING_PROFESSIONAL_REVIEW'}
    service = None
    try:
        with resources.offline_audit_notes(frozen, ledger):
            policy = _policy(resources.read_note(resources.note_path(NOTE)), ledger)
            start = cohort_start_sim_day
            count = policy['max_cohorts'] if cohort_count is _DEFAULT else cohort_count
            if (type(start) is not int or start < 0 or start % policy['width']
                    or type(count) is not int or not 1 <= count <= policy['max_cohorts']):
                raise _Refusal('INVALID_QUERY')
            result['query'] = {'snapshot_ref': snapshot, 'cohort_start_sim_day': start, 'cohort_count': count}
            checked = audit.audit_workspace_bytes(raw, workspace=store.FILE_NAME)
            source.update(payload_sha256=checked['payload_sha256'], state_digest=checked['state_digest'],
                          audit={k: checked[k] for k in ('ok', 'checks', 'failed_check', 'reason', 'recon_status')})
            if not checked['ok']:
                return {**result, 'status': 'AUDIT_FAILED', 'reasons': [checked['reason']]}
            document = loads(raw)
            service = evidence.offline_service(document)
            if service.workspace_status != 'ACTIVE':
                raise _Refusal('RESTORE_NOT_ACTIVE')
            result.update(_compose(service, document, source, policy, start, count))
    except _Refusal as exc:
        result.update(status=str(exc), reasons=[str(exc)])
    except (KeyError, ValueError, TypeError, ArithmeticError, IndexError, RecursionError):
        result.update(status='AUDIT_FAILED', reasons=['RESTORE_OR_COMPOSITION_FAILED'])
    finally:
        if service is not None:
            service.observability.close()
    return result


def report_workspace(directory, *, cohort_start_sim_day=0, cohort_count=_DEFAULT):
    return report_bytes(audit.capture_workspace(directory), cohort_start_sim_day=cohort_start_sim_day,
                        cohort_count=cohort_count)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--workspace', type=Path, required=True, action='append',
                        help='Read one DIR/workspace.json offline.', metavar='DIR')
    parser.add_argument('--cohort-start-sim-day', type=int, action='append',
                        help='First cohort boundary (default day 0).')
    parser.add_argument('--cohort-count', type=int, action='append',
                        help='Number of consecutive cohorts (default policy maximum).')
    args = parser.parse_args(argv)
    if any(values and len(values) != 1 for values in vars(args).values()):
        parser.error('supply each argument only once')
    report = report_workspace(args.workspace[0], cohort_start_sim_day=(args.cohort_start_sim_day or [0])[0],
                              cohort_count=(args.cohort_count or [_DEFAULT])[0])
    sys.stdout.buffer.write(store.canonical_bytes(report) + b'\n')
    return 0 if report['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
