"""Explain recorded F04 and recovery balances from one audited SIMULATED workspace."""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
import copy
from fractions import Fraction
import hashlib
from pathlib import Path
import sys

from capital import audit, evidence, overlay, recovery, store
from capital.verify import loads

FORMAT = 'KIX_CAPITAL_EXPOSURE_BRIDGE_V1'
RECOVERY_AMOUNTS = (
    'default_anchor_principal_krw', 'principal_recovered_krw', 'written_off_principal_krw',
    'recovery_principal_krw', 'recovery_interest_krw', 'recovery_default_interest_krw',
    'recovery_claim_krw',
)
AMOUNTS = ('f04_exposure_krw', *RECOVERY_AMOUNTS, 'writeoff_opening_claim_krw',
           'post_writeoff_residual_claim_krw', 'closed_unpaid_interest_krw',
           'closed_unpaid_default_interest_krw')
MATURITY_EVENTS = (overlay.KIND_MARGIN_CALL, overlay.KIND_MARGIN_ACCELERATION, 'acceleration_event')
INTERPRETATION = (
    'F04 exposure is drawn principal less accepted F04 repayments and is fixed at default. '
    'Overlay principal recovery and writeoff reduce recovery principal without changing F04. '
    'After writeoff, receipts reduce the undivided residual claim. The recorded interest '
    'buckets describe the writeoff basis and do not allocate that residual. CLOSED interest '
    'is a separate measure. The balances overlap and portfolio coverage contains counts only. '
    'All amounts are recorded integer KRW in simulation. Financial recognition is NOT_BOUND.'
)


def _reference(journal, index, entry):
    f04 = journal == 'F04'
    return {'journal': journal, 'index': index,
            'entry_id': entry['idempotency_key' if f04 else 'overlay_id'],
            'kind': entry['op' if f04 else 'kind'],
            'after_journal_index': entry.get('after_journal_index'), 'sim_day': entry.get('sim_day')}


def _check(row, field, expected, observed, references, *, missing=None):
    if missing is not None:
        status, reason = 'NOT_CHECKED', missing
    elif type(observed) is int and expected == observed:
        status, reason = 'MATCHED', None
    else:
        status, reason = 'MISMATCH', 'ENTRY_ARITHMETIC_DIFFERS'
    row['checks'].append({'id': field, 'status': status, 'reason': reason,
                          'expected_krw': expected, 'observed_krw': observed, 'references': references})
    if status == 'MATCHED' and field in row['amounts']:
        row['amounts'][field] = observed
    if reason is not None and reason not in row['reasons']:
        row['reasons'].append(reason)


def _f04_checks(row, entries, exposure):
    offered, outstanding = None, 0
    balances, defaults = [], {}
    for ref, body in entries:
        kind = ref['kind']
        if kind == 'offer':
            offered = body['amount']
        elif kind == 'draw':
            outstanding = offered
        elif kind == 'repay':
            outstanding -= body['amount']
        elif kind == 'default':
            defaults[ref['index']] = (ref, outstanding)
        if kind in ('offer', 'draw', 'repay'):
            balances.append((ref, outstanding))
    _check(row, 'f04_exposure_krw', outstanding, exposure, [ref for ref, _ in balances])
    return balances, defaults


def _interest(entries):
    """Remaining contractual and default interest recomputed in the adopted order.

    Every repayment and post-default recovery is charged to DEFAULT_INTEREST first
    and then to contractual INTEREST, whatever split the entry stamps. A stamped
    split that disagrees with that derivation fails the pair of buckets closed.
    """
    contract, default = 0, 0
    cumulative = {'contract': Fraction(0), 'default': Fraction(0)}
    applied = {'contract': 0, 'default': 0}
    refs, error = [], None
    for ref, payload in entries:
        kind = ref['kind']
        if kind == overlay.KIND_INTEREST:
            contract += payload['posted_contract_krw']
            default += payload['posted_default_krw']
            cumulative['contract'] = overlay.parse_exact(payload['cumulative_contract_exact'])
            cumulative['default'] = overlay.parse_exact(payload['cumulative_default_exact'])
        elif kind == overlay.KIND_REPAYMENT or (
                kind == 'RECOVERY' and payload['phase'] == 'POST_DEFAULT'):
            held = payload['unapplied_before_krw'] if kind == overlay.KIND_REPAYMENT else 0
            cash = payload['amount_krw'] + held
            expected = {}
            for bucket, field in (('default', 'default_interest_krw'), ('contract', 'interest_krw')):
                due = overlay.floor(cumulative[bucket]) - applied[bucket]
                if due < 0:
                    return contract, default, refs, 'REPAYMENT_ALLOCATION_DIFFERS'
                expected[bucket] = min(cash, due)
                cash -= expected[bucket]
            stamped = payload['allocation']
            if (expected['default'], expected['contract']) != (
                    stamped['default_interest_krw'], stamped['interest_krw']):
                error = 'REPAYMENT_ALLOCATION_DIFFERS'
            contract -= expected['contract']
            default -= expected['default']
            applied['contract'] += expected['contract']
            applied['default'] += expected['default']
        else:
            continue
        refs.append(ref)
    return contract, default, refs, error


def _ledger_basis(service, binding, case, draw, draw_day):
    if (binding is None or binding['terms_version'] != service.terms.version
            or binding['status'] not in ('BOUND', 'PARTIAL')):
        return None
    try:
        gate = service.receipts[draw['entry_id']]['receipt']['result']['credit']['settlement_gate']
    except (KeyError, TypeError):
        return None
    # The pinned F04 fold retains the settlement gate fixed at draw.
    if gate != case['settlement_gate']:
        return None
    claim = service.fixtures.view(case['claim_id'])['claim']
    terms = service.terms.ledger_terms(case, claim, gate=gate, draw_day=draw_day)
    if terms is None:
        return None
    margin = service.terms.items.get('additional_margin', {}).get('value') or {}
    loss = service.terms.items['default_loss_treatment']['value']
    return {**terms, 'cure_window_days': margin.get('cure_window_days'),
            'writeoff_delay': loss['writeoff_days_after_default']}


def _f04_phase(entries, position):
    """Phase of one advance over the F04 journal entries below `position` (a journal length)."""
    offered, outstanding, drawn, terminal = 0, 0, False, None
    for ref, body in entries:
        if ref['index'] >= position:
            break
        if ref['kind'] == 'offer':
            offered = body['amount']
        elif ref['kind'] == 'draw':
            drawn, outstanding = True, offered
        elif ref['kind'] == 'repay':
            outstanding -= body['amount']
        elif ref['kind'] in ('default', 'close'):
            terminal = ref['kind'].upper()
    if not drawn:
        return None
    if terminal is not None:
        return terminal
    return 'DRAWN' if outstanding > 0 else 'CLOSED'


def _acceleration_phase_ok(ref, f04_entries):
    """A manual acceleration must reference an F04 position where the advance is still drawn.

    Margin accelerations are auto-journaled after their tick's postings and may share an
    F04 position with a default, so their phase is fixed by the fold instead.
    """
    if ref['kind'] != 'acceleration_event':
        return True
    return _f04_phase(f04_entries, ref['after_journal_index']) == 'DRAWN'


def _interest_arithmetic(postings, clocks, basis, events, anchor, f04_entries):
    standard_maturity = accelerated_maturity = basis['maturity_day']
    denominator = basis['denominator']
    call_day = None
    anchor_ref, anchor_payload = anchor if anchor is not None else (None, None)
    if anchor_ref is not None:
        stop_day = anchor_ref['sim_day'] + basis['writeoff_delay']
        if anchor_payload['writeoff_eligible_sim_day'] != stop_day:
            return 'ACCRUAL_ARITHMETIC_DIFFERS'

    cumulative = dict.fromkeys(('contract', 'default'), Fraction(0))
    events = deque(events)
    for (_, payload), clock in zip(postings, clocks):
        while events:
            ref, event = events[0]
            # Margin acceleration is journaled after its tick's postings and already
            # applies to their accrual. Manual accelerations apply to later ticks.
            same_margin_tick = (ref['kind'] == overlay.KIND_MARGIN_ACCELERATION
                                and ref['sim_day'] == clock['sim_day']
                                and ref['after_journal_index'] == clock['after_journal_index'])
            if ref['index'] >= clock['index'] and not same_margin_tick:
                break
            events.popleft()
            if not _acceleration_phase_ok(ref, f04_entries):
                return 'ACCRUAL_ARITHMETIC_DIFFERS'
            if ref['kind'] == overlay.KIND_MARGIN_CALL:
                call_day = ref['sim_day']
                continue
            if ref['kind'] == overlay.KIND_MARGIN_ACCELERATION:
                window = basis['cure_window_days']
                if call_day is None or type(window) is not int or event['cure_deadline'] != call_day + window:
                    return 'ACCRUAL_ARITHMETIC_DIFFERS'
                maturity_after = min(standard_maturity, call_day + window)
            else:
                maturity_after = min(accelerated_maturity, ref['sim_day'])
            if (event['maturity_before'], event['maturity_after']) != (standard_maturity, maturity_after):
                return 'ACCRUAL_ARITHMETIC_DIFFERS'
            accelerated_maturity = min(accelerated_maturity, maturity_after)

        defaulted = anchor_ref is not None and anchor_ref['index'] < clock['index']
        maturity = min(accelerated_maturity, anchor_ref['sim_day']) if defaulted else accelerated_maturity
        witness = None
        if defaulted or maturity != standard_maturity:
            witness = {'policy_version': 'DEFAULT_RECOVERY_V1', 'denominator': denominator,
                       'stop_day': stop_day if defaulted else None}
        if (payload['maturity_day'] != maturity or payload.get('recovery_witness') != witness
                or any(payload[k] != basis[k] for k in ('tier', 'contract_bps', 'default_bps'))):
            return 'ACCRUAL_ARITHMETIC_DIFFERS'

        draw = payload['draw_day']
        minimum = basis['min_interest_days']
        start = payload['from_day'] - draw
        end = payload['to_day'] - draw
        before = max(start, minimum) if start > 0 else 0
        after = max(end, minimum)
        term = maturity - draw
        contract_days = min(after, term) - min(before, term)
        default_days = after - before - contract_days
        if (payload['contractual_days'], payload['default_days']) != (contract_days, default_days):
            return 'ACCRUAL_ARITHMETIC_DIFFERS'
        for bucket, days in (('contract', contract_days), ('default', default_days)):
            prior = cumulative[bucket]
            exact = prior + Fraction(payload['principal'] * days * basis[f'{bucket}_bps'], denominator)
            delta = overlay.floor(exact) - overlay.floor(prior)
            if (overlay.parse_exact(payload[f'cumulative_{bucket}_exact']) != exact
                    or payload[f'posted_{bucket}_krw'] != delta):
                return 'ACCRUAL_ARITHMETIC_DIFFERS'
            cumulative[bucket] = exact
    # Events after the last observed clock are still journaled against an F04 position.
    if any(not _acceleration_phase_ok(ref, f04_entries) for ref, _ in events):
        return 'ACCRUAL_ARITHMETIC_DIFFERS'
    return None


def _interest_evidence(row, entries, balances, clocks, terms, ledger_basis, f04_entries, *, stop, anchor=None):
    draw = next(ref for ref, _ in balances if ref['kind'] == 'draw')
    anchor_ref, anchor_payload = anchor if anchor is not None else (None, None)
    f04_steps = deque(balances)
    recovery_steps = deque((ref['index'], p['allocation']['principal_krw']) for ref, p in entries
                           if ref['kind'] == 'RECOVERY' and p['phase'] == 'POST_DEFAULT')
    f04_principal = recovered_principal = 0
    draw_day = start = 0
    draw_clock = None
    expected, posting_clocks = [], []
    for clock in clocks:
        # A tick at journal length N sees F04 entries with indexes below N.
        length = clock['after_journal_index']
        if length <= draw['index']:
            draw_day = start = clock['sim_day']
            draw_clock = clock
            continue
        if stop is not None:
            if stop['journal'] == 'F04' and length > stop['index']:
                break
            if stop['journal'] == 'OVERLAY' and clock['index'] > stop['index']:
                break
        day = end = clock['sim_day']
        if anchor_ref is not None and clock['index'] > anchor_ref['index']:
            end = min(day, anchor_payload['writeoff_eligible_sim_day'])
        if end <= start:
            break  # Already at the recorded accrual cutoff.
        while f04_steps and f04_steps[0][0]['index'] < length:
            _, f04_principal = f04_steps.popleft()
        # Only receipts earlier in overlay journal order reduce this tick's principal.
        while recovery_steps and recovery_steps[0][0] < clock['index']:
            _, recovered = recovery_steps.popleft()
            recovered_principal += recovered
        principal = f04_principal - recovered_principal
        if principal > 0:
            expected.append((length, day, draw_day, start, end, principal))
            posting_clocks.append(clock)
            start = end
    postings = [(ref, payload) for ref, payload in entries if ref['kind'] == overlay.KIND_INTEREST]
    posted = [(ref['after_journal_index'], ref['sim_day'], p['draw_day'], p['from_day'], p['to_day'],
               p['principal']) for ref, p in postings]

    clock_refs = posting_clocks if draw_clock is None else [draw_clock, *posting_clocks]
    row['references'].extend(clock_refs)
    refs = [ref for ref, _ in balances]
    refs.extend(ref for ref in (stop, anchor_ref, terms) if ref is not None and ref not in refs)
    refs.extend(clock_refs)
    events = [(ref, payload) for ref, payload in entries if ref['kind'] in MATURITY_EVENTS]
    refs.extend(ref for ref, _ in events)
    if terms is None:
        row['reasons'].append('TERMS_BINDING_NOT_BOUND')
    terms_at_draw = terms is not None and terms['after_journal_index'] <= draw['index']
    if posted != expected or (not expected and (draw_clock is None or not terms_at_draw)):
        return 'ACCRUAL_NOT_BOUND', refs
    basis = ledger_basis(draw, draw_day)
    if basis is None:
        return 'TERMS_BINDING_NOT_BOUND', refs
    return _interest_arithmetic(postings, posting_clocks, basis, events, anchor, f04_entries), refs


def _closed_checks(row, gate, entries, terms, balances, clocks, ledger_basis, f04_entries):
    # An accepted close requires zero F04 principal. The final repay stopped accrual.
    stop, _ = balances[-1]
    missing, coverage_refs = _interest_evidence(row, entries, balances, clocks, terms, ledger_basis,
                                                f04_entries, stop=stop)
    # Both buckets are recomputed from the adopted allocation order, never read back.
    contract, default, refs, allocation_gap = _interest(entries)
    if missing is None and allocation_gap is not None:
        missing = allocation_gap
    refs = coverage_refs + refs
    _check(row, 'closed_unpaid_interest_krw', None if missing else contract,
           gate['interest_due_krw'], refs, missing=missing)
    _check(row, 'closed_unpaid_default_interest_krw', None if missing else default,
           gate['default_interest_due_krw'], refs, missing=missing)


def _writeoff_checks(row, writeoff, late_entries, opening, missing, opening_refs, rec, pos):
    writeoff_ref, payload = writeoff
    _check(row, 'writeoff_opening_claim_krw', opening, payload['residual_claim_krw'],
           opening_refs, missing=missing)
    running = opening
    previous = writeoff_ref
    late_refs = []
    for ref, receipt in late_entries:
        if ref['kind'] != 'RECOVERY' or receipt['phase'] != 'POST_WRITEOFF':
            continue
        late_refs.append(ref)
        if running is not None:
            running -= receipt['amount_krw']
        _check(row, f'running_residual_claim_krw:{ref["index"]}', running,
               receipt['residual_claim_krw'], [previous, ref], missing=missing)
        previous = ref
    refs = opening_refs + late_refs
    _check(row, 'post_writeoff_residual_claim_krw', running, rec['residual_claim_krw'], refs,
           missing=missing)
    _check(row, 'recovery_claim_krw', running, pos['claim_krw'], refs, missing=missing)


def _recovery_checks(row, entries, balances, defaults, terms, clocks, ledger_basis, f04_entries):
    values = row['fold_values']
    anchor = values['anchor']
    stamped_anchor = next((item for item in entries if item[0]['kind'] == 'default_anchor'), None)
    if anchor is None or stamped_anchor is None:
        row['recovery_basis'] = 'NOT_BOUND'
        for field in RECOVERY_AMOUNTS:
            _check(row, field, None, None, [ref for ref, _ in defaults.values()],
                   missing='DEFAULT_ANCHOR_NOT_BOUND')
        return

    anchor_ref, anchor_payload = stamped_anchor
    link = defaults.get(anchor_ref['after_journal_index'] - 1)
    f04_refs = [ref for ref, _ in balances]
    anchor_refs = [*f04_refs, anchor_ref]
    expected_anchor = None
    if link is not None:
        default_ref, default_exposure = link
        anchor_refs = [*f04_refs, default_ref, anchor_ref]
        if default_ref['entry_id'] == anchor_payload['f04_operation_id'] == anchor['f04_operation_id']:
            expected_anchor = default_exposure
    _check(row, 'default_anchor_principal_krw', expected_anchor, anchor['principal_krw'], anchor_refs)

    rec, pos = values['recovered'], values['position']
    writeoff = next((item for item in entries if item[0]['kind'] == 'WRITEOFF'), None)
    row['recovery_basis'] = 'POST_DEFAULT' if writeoff is None else 'POST_WRITEOFF'
    before = entries
    after, writeoff_refs = [], []
    written_off = 0
    if writeoff is not None:
        writeoff_ref, payload = writeoff
        cut = writeoff_ref['index']
        before = [item for item in entries if item[0]['index'] < cut]
        after = [item for item in entries if item[0]['index'] > cut]
        writeoff_refs = [writeoff_ref]
        written_off = payload['writeoff_principal_krw']

    early = [(ref, payload) for ref, payload in before if ref['kind'] == 'RECOVERY'
             and payload['phase'] == 'POST_DEFAULT']
    recovered_principal = sum(p['allocation']['principal_krw'] for _, p in early)
    early_refs = [ref for ref, _ in early]
    principal_refs = [anchor_ref, *early_refs, *writeoff_refs]
    principal_before_writeoff = anchor_payload['principal_krw'] - recovered_principal
    remaining_principal = principal_before_writeoff - written_off
    _check(row, 'principal_recovered_krw', recovered_principal, rec['principal_recovered_krw'],
           [anchor_ref, *early_refs])
    _check(row, 'written_off_principal_krw', written_off, rec['written_off_krw'], principal_refs)
    _check(row, 'recovery_principal_krw', remaining_principal, pos['principal_krw'], principal_refs)
    displayed = (pos['principal_krw'], rec['principal_recovered_krw'], rec['written_off_krw'])
    _check(row, 'f04_principal_bridge', sum(displayed), values['f04_exposure_krw'],
           anchor_refs + early_refs + writeoff_refs)

    stop = writeoff[0] if writeoff is not None else None
    if stop is None and remaining_principal == 0:
        stop = early[-1][0]  # The final allocated recovery cleared principal.
    missing, coverage_refs = _interest_evidence(row, before, balances, clocks, terms, ledger_basis,
                                                f04_entries, stop=stop, anchor=stamped_anchor)
    contract, default, interest_refs, allocation_gap = _interest(before)
    if missing is None and allocation_gap is not None:
        missing = allocation_gap
    interest_refs = coverage_refs + [ref for ref in interest_refs if ref != stop]
    _check(row, 'recovery_interest_krw', None if missing else contract, pos['interest_krw'],
           interest_refs, missing=missing)
    _check(row, 'recovery_default_interest_krw', None if missing else default, pos['default_interest_krw'],
           interest_refs, missing=missing)
    claim = None if missing else principal_before_writeoff + contract + default
    if writeoff is None:
        _check(row, 'recovery_claim_krw', claim, pos['claim_krw'], interest_refs, missing=missing)
    else:
        _check(row, 'writeoff_cutoff_principal_krw', principal_before_writeoff, written_off, principal_refs)
        _writeoff_checks(row, writeoff, after, claim, missing, interest_refs, rec, pos)


def _compose(service, state, journal, entries):
    f04, by_advance = defaultdict(list), defaultdict(list)
    for index, entry in enumerate(journal):
        f04[entry['advance_id']].append((_reference('F04', index, entry), entry['body']))
    seen = set()
    terms = None
    clocks = []
    for index, entry in enumerate(entries):
        if entry['overlay_id'] in seen:
            continue
        seen.add(entry['overlay_id'])
        ref, payload = _reference('OVERLAY', index, entry), entry['payload']
        if entry['kind'] == overlay.KIND_TERMS:
            terms = ref
        elif entry['kind'] == overlay.KIND_CLOCK:
            clocks.append(ref)
        elif entry['kind'] == overlay.KIND_REPAYMENT:
            by_advance[payload['advance_ref']].append((ref, payload))
        elif entry['kind'] in (overlay.KIND_INTEREST, 'default_anchor', 'RECOVERY', 'WRITEOFF', *MATURITY_EVENTS):
            by_advance[payload['advance_id']].append((ref, payload))

    binding = state['terms_binding']

    rows = []
    for advance in sorted(f04):
        case = service.machine.view(advance)
        exposure, phase = case['outstanding_exposure'], case['phase']
        anchor = recovery.anchor(state, advance)
        gate = overlay.advance_gate(state, advance) if phase == 'CLOSED' else None
        values = {'f04_exposure_krw': exposure, 'anchor': anchor, 'closed_interest_gate': gate,
                  'recovered': recovery.recovered(state, advance) if anchor is not None else None,
                  'position': recovery.position(state, advance) if anchor is not None else None}
        advance_entries = by_advance[advance]
        overlay_refs = [ref for ref, _ in advance_entries]
        if terms is not None:
            overlay_refs.append(terms)
        row = {'advance_id': advance, 'phase': phase, 'recovery_basis': 'NOT_APPLICABLE',
               'fold_values': values, 'amounts': dict.fromkeys(AMOUNTS), 'checks': [], 'reasons': [],
               'references': [ref for ref, _ in f04[advance]] + overlay_refs}
        balances, defaults = _f04_checks(row, f04[advance], exposure)

        def ledger_basis(draw, draw_day):
            return _ledger_basis(service, binding, case, draw, draw_day)

        if phase == 'DEFAULTED':
            _recovery_checks(row, advance_entries, balances, defaults, terms, clocks, ledger_basis,
                             f04[advance])
        elif phase == 'CLOSED':
            _closed_checks(row, gate, advance_entries, terms, balances, clocks, ledger_basis, f04[advance])
        row['references'].sort(key=lambda ref: (ref['journal'], ref['index']))
        row['status'] = 'INCOMPLETE' if row['reasons'] else 'COMPLETE'
        rows.append(row)
    return rows


def report_workspace(directory) -> dict:
    """Capture the workspace once, audit and restore that capture, and reconcile its balances."""
    try:
        path = Path(directory) / store.FILE_NAME
        raw = path.read_bytes() if path.is_file() else None
    except (OSError, TypeError, ValueError):
        raw = None
    audited = audit.audit_workspace_bytes(raw, workspace=str(directory))
    report = {'format': FORMAT, 'label': 'SIMULATED', 'mode': 'READ_ONLY_EXPOSURE_BRIDGE',
              'status': 'AUDIT_FAILED', 'reasons': [], 'rows': None, 'coverage': None,
              'source': {'workspace_sha256': None if raw is None else hashlib.sha256(raw).hexdigest(),
                         'payload_sha256': audited['payload_sha256'], 'state_digest': audited['state_digest'],
                         'overlay_state_digest': None, 'terms_note_sha256': None,
                         'sim_day': None, 'audit': audited},
              'interpretation': INTERPRETATION, 'authentication': 'NOT_BOUND', 'actual_payments': 'NOT_BOUND',
              'funds_executed': False, 'workspace_mutated': False}
    if not audited['ok']:
        report['reasons'].append(audited['reason'])
        return report

    service = None
    try:
        service = evidence.offline_service(loads(raw))
        if service.workspace_status != 'ACTIVE':
            report['reasons'].append('RESTORE_NOT_ACTIVE')
            return report
        journal = service.machine.export_journal()
        entries = copy.deepcopy(service.overlay_entries)
        state = overlay.fold(entries, len(journal))
        report['source'].update(overlay_state_digest=overlay.state_digest(state), sim_day=state['sim_day'],
                                terms_note_sha256=service.terms.status()['note_sha256'])
        rows = _compose(service, state, journal, entries)
    except (ValueError, KeyError, TypeError, ArithmeticError):
        report['reasons'].append('RESTORE_OR_COMPOSITION_FAILED')
        return report
    finally:
        if service is not None:
            service.observability.close()

    statuses = {check['status'] for row in rows for check in row['checks']}
    if 'NOT_CHECKED' in statuses:
        report['reasons'].append('MONETARY_EVIDENCE_NOT_BOUND')
    if 'MISMATCH' in statuses:
        report['reasons'].append('RECONCILIATION_FAILED')
    incomplete = sum(row['status'] == 'INCOMPLETE' for row in rows)
    report.update(rows=rows, status='INCOMPLETE' if incomplete else 'COMPLETE',
                  coverage={'advances': len(rows), 'complete': len(rows) - incomplete,
                            'incomplete': incomplete})
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    args = parser.parse_args(argv)
    report = report_workspace(args.workspace)
    sys.stdout.buffer.write(store.canonical_bytes(report) + b'\n')
    return 0 if report['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
