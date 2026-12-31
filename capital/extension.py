"""One provisional SIMULATED maturity change. F04 remains the principal ledger."""

import copy
import hashlib
import re
from fractions import Fraction
from functools import lru_cache

from capital import overlay, recovery
from capital.overlay_replay import journal_day
from capital.resources import note_path
from capital.terms import DecisionNoteTermsPolicy, read_decision_block

NOTE = 'CAPITAL_MATURITY_EXTENSION.md'
ITEMS = ('extension_eligibility_window', 'extension_during_grace_and_default_interest_kept',
         'extended_term_rate_and_tier', 'hard_cap_180_interaction_with_settlement_linked_term',
         'acceleration_and_default_eligible_refusal', 'forecast_rollup_and_cap_check_treatment',
         'extension_record_fields_and_operator_authority')


def load_policy(terms, note=None):
    """Bind all seven decisions and their referenced financial clauses before writing."""
    block = read_decision_block(note_path(NOTE) if note is None else note)
    rules = {name: overlay._adopted(block, name) for name in ITEMS}
    if not all(rules.values()) or not isinstance(terms, DecisionNoteTermsPolicy):
        return None
    try:
        record = rules['extension_record_fields_and_operator_authority']
        schema = record['terms_refs_schema']['properties']
        paths = schema['clause_paths']['const']
        if (record['entry_kind'] != overlay.KIND_EXTENSION or terms.version != schema['terms_version']['const']
                or len(paths) != 13 or len(set(paths)) != len(paths) or paths != sorted(paths)
                or rules['extension_during_grace_and_default_interest_kept']['grace_extension'] != 'ALLOWED'
                or rules['extended_term_rate_and_tier']['extension_premium'] is not False
                or rules['acceleration_and_default_eligible_refusal']['refusal_writes'] is not False
                or not terms._ready('default_loss_treatment')):
            return None
        for path in paths:
            value = terms.note['block']
            for component in path.split('.'):
                value = value[component]
            item = path.split('.')[1]
            if not terms._ready(item) or terms._value(item) != terms.note['block']['entries'][item]['value']:
                return None
        term = terms._value('term')
        limits = term['extension']
        threshold = terms._value('underwriting_depth')['two_person_threshold_krw']
        if (limits['approval'] != record['authority']['role'] or limits['approval'] != 'HUMAN_OPERATOR'
                or limits['count_max'] != 1 or terms._value('fees')['extension_fee_bps'] != 0
                or record['constants'] != {'fee_krw': 0, 'label': 'SIMULATED'}
                or not all(type(n) is int and n > 0 for n in
                           (limits['count_max'], limits['days_max'], limits['hard_cap_total_days'], threshold))):
            return None
        return {**limits, 'grace': term['grace_days_after_maturity'], 'threshold': threshold,
                'minimum_term': term['min_term_days'], 'fields': frozenset(record['payload_fields']),
                'tiers': {tier['id'].split('_')[0] for tier in terms._value('interest_rate')['tiers']},
                'terms_refs': {'terms_version': terms.version, 'clause_paths': paths,
                               'note_sha256': hashlib.sha256(terms.note['raw_bytes']).hexdigest()}}
    except (KeyError, TypeError, AttributeError, ValueError):
        return None


@lru_cache(maxsize=1)
def _v1():
    """Structural limits for replay are independent of the service's active write policy."""
    return load_policy(DecisionNoteTermsPolicy())


def approvals(items):
    if type(items) is not list or len(items) > 16:
        raise ValueError('approval list')
    labels = set()
    for item in items:
        if type(item) is not dict or set(item) != {'approver_label'}:
            raise ValueError('approval shape')
        label = item['approver_label']
        if type(label) is not str or not re.fullmatch(r'[^\W_][\w.:-]{0,63}', label):
            raise ValueError('approval label')
        labels.add(label)
    return [{'approver_label': label} for label in sorted(labels, key=str.encode)]


def bounds(policy, draw, maturity, day):
    return {'min_admissible_extension_days': max(1, day - maturity),
            'max_admissible_extension_days': max(0, min(policy['days_max'],
                                                        policy['hard_cap_total_days'] - (maturity - draw)))}


def quote(state, subject, maturity, policy, days=None):
    """Single command-cut eligibility check shared by POST and the operator desk."""
    if policy is None or maturity is None or (state['terms_binding'] and
            state['terms_binding']['terms_version'] != policy['terms_refs']['terms_version']):
        return {'eligible': False, 'reason': 'NOT_BOUND'}
    ref, day = subject['advance_id'], state['sim_day']
    draw, principal = subject['draw_day'], subject['principal']
    recorded = state['advances'].get(ref, {})
    maturity = recorded.get('maturity_day', maturity)
    maturity = recovery.effective_maturity(state, ref, maturity)
    limits = bounds(policy, draw, maturity, day)
    if days is None:
        days = limits['min_admissible_extension_days']
    margin = state.get('margin', {}).get('advances', {}).get(ref, {}).get('status')
    phase = subject['case']['phase']
    reason = None
    if ref in state.get('accelerations', {}) or margin == 'ACCELERATED':
        reason = 'EXTENSION_AFTER_ACCELERATION'
    elif phase == 'DEFAULTED' or day > maturity + policy['grace']:
        reason = 'EXTENSION_DEFAULT_ELIGIBLE'
    elif phase != 'DRAWN' or principal <= 0:
        reason = 'EXTENSION_NOT_LIVE'
    elif margin == 'CALLED':
        reason = 'EXTENSION_MARGIN_CALL_OPEN'
    elif ref in state.get('maturity_extension', {}):
        reason = 'EXTENSION_ALREADY_USED'
    elif day < draw:
        reason = 'EXTENSION_OUTSIDE_WINDOW'
    elif not limits['min_admissible_extension_days'] <= days <= limits['max_admissible_extension_days']:
        reason = 'EXTENSION_CAP_EXCEEDED'
    return {**limits, 'eligible': reason is None, 'reason': reason, 'maturity_day': maturity,
            'approvals_required': 2 if principal > policy['threshold'] else 1}


def make_entry(body, authority, subject, ledger, state, index, policy, option):
    ref, case = subject['advance_id'], subject['case']
    maturity = option['maturity_day']
    payload = {'advance_id': ref, 'claim_id': case['claim_id'], 'beneficiary_role': case['beneficiary_role'],
               'draw_sim_day': subject['draw_day'], 'original_maturity_sim_day': maturity,
               'extension_days': body['extension_days'], 'new_maturity_sim_day': maturity + body['extension_days'],
               'tier': ledger['tier'], 'outstanding_principal_krw_at_command': subject['principal'],
               'accrued_default_interest_kept_krw': state['advances'].get(ref, {}).get('posted_default_krw', 0),
               'fee_krw': 0, 'terms_refs': copy.deepcopy(policy['terms_refs']),
               'authority': authority, 'label': 'SIMULATED'}
    return {'overlay_id': body['operation_id'], 'kind': overlay.KIND_EXTENSION,
            'sim_day': state['sim_day'], 'after_journal_index': index, 'payload': payload}


def validate_entry(entry):
    policy, p = _v1(), entry['payload']
    if policy is None or type(p) is not dict or set(p) != policy['fields']:
        raise overlay.OverlayError('extension fields')
    if (not all(overlay._int(p[key]) for key in ('draw_sim_day', 'original_maturity_sim_day',
                'new_maturity_sim_day', 'extension_days', 'fee_krw', 'outstanding_principal_krw_at_command',
                'accrued_default_interest_kept_krw'))
            or not all(type(p[key]) is str and p[key] for key in ('advance_id', 'claim_id', 'beneficiary_role', 'tier'))
            or not re.fullmatch(r'[a-zA-Z0-9-]{1,80}', entry['overlay_id'])
            or not re.fullmatch(r'sim-[a-zA-Z0-9-]{1,60}', p['advance_id'])
            or p['fee_krw'] or p['label'] != 'SIMULATED' or p['tier'] not in policy['tiers']
            or not p['outstanding_principal_krw_at_command'] or not entry['after_journal_index']):
        raise overlay.OverlayError('extension values')
    draw, maturity, day = p['draw_sim_day'], p['original_maturity_sim_day'], entry['sim_day']
    limits = bounds(policy, draw, maturity, day)
    if (not draw <= day <= maturity + policy['grace'] or maturity - draw < policy['minimum_term']
            or not limits['min_admissible_extension_days'] <= p['extension_days'] <= limits['max_admissible_extension_days']
            or p['new_maturity_sim_day'] != maturity + p['extension_days']):
        raise overlay.OverlayError('extension dates')
    refs, auth = p['terms_refs'], p['authority']
    if (type(refs) is not dict or type(refs.get('note_sha256')) is not str
            or not re.fullmatch('[0-9a-f]{64}', refs['note_sha256'])
            or set(refs) != set(policy['terms_refs'])
            or any(refs[key] != policy['terms_refs'][key] for key in ('terms_version', 'clause_paths'))):
        raise overlay.OverlayError('extension references')
    try:
        if (type(auth) is not dict or set(auth) - {'proposal_id'} != {'role', 'approvals'}
                or auth['role'] != policy['approval'] or approvals(auth['approvals']) != auth['approvals']
                or len(auth['approvals']) < 1 + (p['outstanding_principal_krw_at_command'] > policy['threshold'])
                or 'proposal_id' in auth and (type(auth['proposal_id']) is not str
                                              or not recovery.LABEL.fullmatch(auth['proposal_id']))):
            raise ValueError('authority')
    except ValueError as exc:
        raise overlay.OverlayError('extension authority') from exc


def fold_entry(state, entry):
    p = entry['payload']
    ref = p['advance_id']
    prior = state['advances'].get(ref)
    if (state['sim_day'] != entry['sim_day'] or ref in state.get('maturity_extension', {})
            or ref in state.get('accelerations', {}) or recovery.anchor(state, ref)
            or state.get('margin', {}).get('advances', {}).get(ref, {}).get('status') in ('CALLED', 'ACCELERATED')
            or state['terms_binding'] and state['terms_binding']['terms_version'] != p['terms_refs']['terms_version']
            or (prior or {}).get('posted_default_krw', 0) != p['accrued_default_interest_kept_krw']
            or (prior or {}).get('last_accrued_day', p['draw_sim_day']) != entry['sim_day']
            or prior and (prior['tier'], prior['draw_day'], prior['maturity_day']) != (
                p['tier'], p['draw_sim_day'], p['original_maturity_sim_day'])):
        raise overlay.OverlayError('extension cut')
    if prior:
        prior['maturity_day'] = p['new_maturity_sim_day']
    state.setdefault('maturity_extension', {})[ref] = copy.deepcopy(entry)
    state['sections']['decision_records'].append({'record': entry['kind'], 'overlay_id': entry['overlay_id'],
                                                  'advance_id': ref, 'sim_day': entry['sim_day']})


def validate_links(entries, journal, receipts):
    """Cross-check the F04 prefix for both workspace and offline manifest replay."""
    for entry in entries:
        if entry['kind'] != overlay.KIND_EXTENSION:
            continue
        p, stop = entry['payload'], entry['after_journal_index']
        ref = p['advance_id']
        events = [(i, row) for i, row in enumerate(journal[:stop]) if row['advance_id'] == ref]
        draw = next(((i, row) for i, row in events if row['op'] == 'draw'), None)
        if not draw or events[0][1]['op'] != 'offer' or events[-1][1]['op'] not in ('draw', 'repay'):
            raise overlay.OverlayError('extension F04 phase')
        index, event = draw
        offer = events[0][1]['body']
        principal = offer['amount'] - sum(row['body']['amount'] for _, row in events if row['op'] == 'repay')
        credit = receipts[event['idempotency_key']]['receipt']['result']['credit']
        if (journal_day(entries, index) != p['draw_sim_day'] or credit['advance_id'] != ref
                or offer['face']['claim_id'] != p['claim_id'] or offer['beneficiary_role'] != p['beneficiary_role']
                or principal != p['outstanding_principal_krw_at_command']):
            raise overlay.OverlayError('extension F04 link')
        # Later settlement estimates cannot replace the original posting's maturity.
        # At draw itself there is no posting yet and the ledger uses the standard term.
        if p['terms_refs']['note_sha256'] == _v1()['terms_refs']['note_sha256']:
            terms = DecisionNoteTermsPolicy()
            tier = terms._tier(credit, offer['face'], credit['settlement_gate'])
            if not tier or tier['id'].split('_')[0] != p['tier']:
                raise overlay.OverlayError('extension draw tier')
            if entry['sim_day'] == p['draw_sim_day'] and (
                    p['original_maturity_sim_day'] != p['draw_sim_day'] + terms._value('term')['standard_term_days']):
                raise overlay.OverlayError('extension draw schedule')


def receipt(entry):
    p = entry['payload']
    return {'operation_id': entry['overlay_id'], 'op': overlay.COMMAND_EXTEND, 'outcome': 'APPLIED',
            'advance_ref': p['advance_id'], 'at_sim_day': entry['sim_day'], 'sim_day': entry['sim_day'],
            'entry': copy.deepcopy(p),
            'extension_days': p['extension_days'], 'maturity_day': p['new_maturity_sim_day'],
            'maturity_extended': True}


def projection(state, entries, terms, ref, outstanding, day=None):
    """Price the recorded segments once, then project the remaining principal.

    A forecast (day=None) includes dues through today and any remaining term.
    Earlier cuts have no knowledge of the change. No APR or settlement re-quote.
    """
    fact = state.get('maturity_extension', {}).get(ref)
    if not fact or (day is not None and day < fact['sim_day']) or not terms._ready('interest_rate', 'term'):
        return None
    p = fact['payload']
    draw = p['draw_sim_day']
    if day is not None and day < state['sim_day']:
        state = overlay.fold([entry for entry in entries if entry['sim_day'] <= day])
    maturity = recovery.effective_maturity(state, ref, p['new_maturity_sim_day'])
    if day is None:
        day = max(maturity, state['sim_day'])
    tier = next(t for t in terms._value('interest_rate')['tiers'] if t['id'].split('_')[0] == p['tier'])
    contract = default = Fraction(0)
    paid = overlay._payments(state, ref)
    recovered = recovery.recovered(state, ref)
    paid_contract = paid['paid_interest_krw'] + recovered['paid_interest_krw']
    paid_default = paid['paid_default_krw'] + recovered['paid_default_krw']
    contractual_days = default_days = 0
    last = draw
    seen = set()
    for entry in entries:
        item = entry['payload']
        if entry['overlay_id'] in seen or item.get('advance_id', item.get('advance_ref')) != ref:
            continue
        seen.add(entry['overlay_id'])
        if entry['kind'] == overlay.KIND_INTEREST and item['from_day'] < day:
            end = min(day, item['to_day'])
            span = end - item['from_day']
            regular = min(span, item['contractual_days'])
            if end == item['to_day']:
                contract = overlay.parse_exact(item['cumulative_contract_exact'])
                default = overlay.parse_exact(item['cumulative_default_exact'])
            else:
                denominator = terms.ledger_denominator()
                contract += Fraction(item['principal'] * regular * item['contract_bps'], denominator)
                default += Fraction(item['principal'] * (span - regular) * item['default_bps'], denominator)
            contractual_days += regular
            default_days += span - regular
            last = end
    anchor = recovery.anchor(state, ref)
    if anchor:
        day = min(day, anchor['writeoff_eligible_sim_day'])
    outstanding -= recovered['principal_recovered_krw'] + recovered['written_off_krw']
    if day > last and outstanding > 0:
        regular = max(0, min(day, maturity) - last)
        late = day - last - regular
        _, c, d = terms._interest_exacts(outstanding, regular, late, tier)
        contract += c
        default += d
        contractual_days += regular
        default_days += late
    return {'fields': {'maturity_extended': True, 'maturity_day': maturity,
                       'original_maturity_sim_day': p['original_maturity_sim_day'],
                       'extension_days': p['extension_days']},
            'draw_day': draw, 'term_days': maturity - draw, 'tier': tier,
            'contractual_days': contractual_days, 'default_days': default_days,
            'cap_term_days': p['new_maturity_sim_day'] - draw,
            'contract': contract - paid_contract, 'default': default - paid_default}
