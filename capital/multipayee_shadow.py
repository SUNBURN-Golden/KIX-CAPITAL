"""Single-cut, synthetic multi-payee allocation. No journal or FSM dependency."""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy

from capital.resources import note_path, provenance, read_note


_DECISIONS = {
    'multipayee': 'multipayee-shadow-input-decision',
    'settlement': 'settlement-policy-decision',
    'shadow': 'shadow-policy-decision',
}
_CASH = 'shadow_cash_krw'
_DUE = 'shadow_remaining_obligation_krw'
_CASH_LIMIT = 'shadow_cash_limit_krw'
_ROW_LIMIT = 'shadow_row_obligation_limit_krw'
_TOTAL_LIMIT = 'shadow_total_obligation_limit_krw'
_STRUCTURAL = ('max_payload_bytes', 'max_payee_rows', 'max_identifier_bytes', 'max_class_identifier_bytes')
_IDENTIFIER = r'^fx-[a-z0-9][a-z0-9_-]{0,60}$'
_LABELS = ['SIMULATED', 'SYNTHETIC_FIXTURE_PROFILE', 'PROVISIONAL_PRODUCT_DECISION']
_STATUSES = {
    'COMPUTED': 'SHADOW_COMPUTED',
    'INVALID_INPUT/UNKNOWN_CLASS|INVALID_CLASS|MISSING_FIELD': 'SHADOW_INPUT_UNKNOWN',
    'INVALID_INPUT/INVALID_JSON|DUPLICATE_LABEL|DUPLICATE_KEY|UNKNOWN_FIELD|INVALID_IDENTIFIER|INVALID_AMOUNT|SCHEMA_MISMATCH': 'SHADOW_INCONSISTENT',
    f'SIMULATION_CAPACITY/{_CASH_LIMIT}|{_ROW_LIMIT}': 'SHADOW_INCONSISTENT',
    'SIMULATION_CAPACITY/' + '|'.join((*_STRUCTURAL, _TOTAL_LIMIT)): 'SHADOW_DEFERRED',
    'NOT_BOUND': 'SHADOW_NOT_BOUND',
}


def _require(condition):
    if not condition:
        raise ValueError('unsupported allocation policy')


def _supports(value, **semantics):
    for key, expected in semantics.items():
        _require(type(value[key]) is type(expected) and value[key] == expected)


def _adopted(entries, key):
    entry = entries[key]
    _supports(entry, status='ADOPTED', provisional=True)
    _require(type(entry['value']) is dict)
    return entry['value']


def _class_id(value):
    return type(value) is str and value.isascii() and bool(value)


def _bind(notes, envelope, money_max):
    """Check V1 semantics and extract only the parameters used by this cut."""
    for name, note in notes.items():
        _supports(note['block'], schema='capital-decision-v1', decision_id=_DECISIONS[name], provisional=True,
                  status='PROVISIONAL_PRODUCT_DECISION')
    settlement = notes['settlement']['block']
    _supports(settlement, currency='KRW', policy_version='CAPITAL-SETTLEMENT-POLICY-V1')
    _require(settlement['units']['money'].startswith('KRW integer, minor unit 1 KRW,'))
    order = _adopted(settlement['entries'], 'allocation_order')
    _supports(order, policy_version='CAPITAL-ALLOC-V1',
              method='CLASS_PRIORITY_THEN_PRO_RATA_LARGEST_REMAINDER')
    _require(order['within_class'].startswith('q_i = floor(C * f_i / F)')
             and order['within_class'].endswith('ties by ascending payee label'))
    table = order['class_table_ordered']
    _require(type(table) is list and table and all(type(row) is dict for row in table))
    classes = tuple(row['id'] for row in table)
    _require(all(map(_class_id, classes)) and len(set(classes)) == len(classes))

    shadow = notes['shadow']['block']
    _supports(shadow, policy_version=envelope['shadow_rules_version'])
    vocabulary = _adopted(shadow['entries'], 'shadow_label_vocabulary')
    _supports(vocabulary, label=envelope['label'],
              constant_false_flags=[k for k, v in envelope.items() if v is False])
    _require(vocabulary['mode'] == envelope['mode'] + ' on every shadow result'
             and vocabulary['provenance'].startswith(envelope['provenance'] + ' ')
             and type(vocabulary['shadow_status_closed_set']) is list
             and set(vocabulary['shadow_status_closed_set']) == set(_STATUSES.values())
             and type(vocabulary['reconciliation_closed_set']) is list
             and 'NOT_COMPARABLE' in vocabulary['reconciliation_closed_set'])
    rounding = _adopted(shadow['entries'], 'rounding_and_tiebreak_rules')
    _supports(rounding, rules_version=shadow['policy_version'])
    primitives = rounding['primitives']
    _require(rounding['domain'].startswith(f'non-negative Python int only; no float, no Decimal; inputs <= {money_max} ')
             and primitives['allocate_largest_remainder'].startswith('q_i = floor(T*w_i/W)')
             and 'ties by ascending label in code-point order' in primitives['allocate_largest_remainder']
             and primitives['capped_pro_rata'].startswith('allocate_largest_remainder,'))

    entries = notes['multipayee']['block']['entries']
    identity = _adopted(entries, 'synthetic_payee_identity')
    _supports(identity, input_version='CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1',
              label_pattern=_IDENTIFIER,
              identity_scope=['fixture_id', 'snapshot_id', 'payee_label'],
              duplicate_labels='REJECT_WHOLE_INPUT', rows_per_payee=1,
              input_order_significant=False, legal_identity=False)
    algorithm = order['policy_version']
    _supports(_adopted(entries, 'class_mapping_and_unknowns'),
              membership='EXPLICIT_PER_ROW', vocabulary_and_priority_source=algorithm,
              comparator_source=algorithm, unknown_class='REJECT_WHOLE_INPUT', default_class=None,
              missing_policy_adapter_outcome='NOT_BOUND', not_bound_scope='POLICY_LOAD_FAILURE_ONLY',
              source_binding='FREEZE_LOADED_POLICY_DIGESTS')
    cut = _adopted(entries, 'single_cut_allocation_inputs')
    _supports(cut, fields=['schema', 'fixture_id', 'snapshot_id', _CASH, 'payees'],
              row_fields=['payee_label', 'class_id', _DUE], amount_type='NONNEGATIVE_JSON_INTEGER',
              amount_key_prefix='shadow_', snapshot='ONE_FROZEN_PAYLOAD_AND_POLICY_SET',
              unknown_fields_and_duplicate_keys='REJECT', empty_payees='VALID_ALL_CASH_UNALLOCATED',
              history_lookup=False, persistent_effects=False)
    _supports(_adopted(entries, 'within_class_caps_and_rounding'), policy=algorithm,
              class_budget='MIN_REMAINING_CASH_AND_CLASS_OBLIGATION', weight='REMAINING_OBLIGATION',
              rounding='INHERIT_LARGEST_REMAINDER', equal_remainders='INHERIT_ASCENDING_PAYEE_LABEL',
              payee_cap='REMAINING_OBLIGATION', arithmetic='EXACT_INTEGER',
              surplus_output='shadow_unallocated_cash_krw', fsm_expressible=False,
              fabricated_fsm_rows='FORBIDDEN')
    limits = _adopted(entries, 'fixture_capacity_bounds')
    _supports(limits, overflow_adapter_outcome='SIMULATION_CAPACITY', financial_limit=False)
    for key in _STRUCTURAL:
        _require(type(limits[key]) is int and limits[key] > 0)
    for key in (_CASH_LIMIT, _ROW_LIMIT, _TOTAL_LIMIT):
        _require(type(limits[key]) is int and 0 <= limits[key] <= money_max)
    labels = _adopted(entries, 'shadow_comparison_labels')
    _supports(labels, shadow_mode=envelope['mode'], shadow_status_vocabulary_source='CAPITAL_SHADOW_POLICY',
              shadow_status_vocabulary_extended=False, adapter_outcome_to_shadow_status=_STATUSES,
              validation_order=['PAYLOAD_SIZE', 'PARSE', 'SCHEMA', 'BOUNDS', 'CLASS'], labels=_LABELS,
              comparison_requires='TWO_COMPUTED_RESULTS_WITH_IDENTICAL_FROZEN_INPUTS_AND_EXPLICIT_POLICY_IDENTITIES',
              comparison_states=['COMPARABLE', 'NOT_COMPARABLE'], delta_direction='CANDIDATE_MINUS_BASELINE',
              amount_key_prefix='shadow_', failed_amounts_and_incompatible_deltas=None,
              constant_false_flags_source='CAPITAL_SHADOW_POLICY:shadow_label_vocabulary.value.constant_false_flags',
              funds_executed=False, effects_applied=False, production='NOT_AUTHORIZED')
    statuses = {}
    for group, status in labels['adapter_outcome_to_shadow_status'].items():
        outcome, _, reasons = group.partition('/')
        for reason in reasons.split('|'):
            statuses[reason or outcome] = (outcome, status)
    return dict(classes=classes, limits=dict(limits), pattern=re.compile(identity['label_pattern']),
                schema=identity['input_version'], fields=set(cut['fields']), row_fields=set(cut['row_fields']),
                statuses=statuses, algorithm_id=algorithm, currency=settlement['currency'],
                policy_version=settlement['policy_version'])


class _Rejected(Exception):
    pass


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise _Rejected('DUPLICATE_KEY')
        obj[key] = value
    return obj


def _invalid_constant(_token):
    raise _Rejected('INVALID_JSON')


def _closed(obj, fields):
    if type(obj) is not dict:
        raise _Rejected('SCHEMA_MISMATCH')
    if fields - obj.keys():
        raise _Rejected('MISSING_FIELD')
    if obj.keys() - fields:
        raise _Rejected('UNKNOWN_FIELD')


def _snapshot(payload, rules):
    limits = rules['limits']

    def check(value, key):
        if value > limits[key]:
            raise _Rejected(key)

    check(len(payload), 'max_payload_bytes')
    # Very long integer tokens are valid JSON. Preserve the sign and overflow
    # classification without converting unbounded digit strings to Python ints.
    largest = max(limits[_CASH_LIMIT], limits[_ROW_LIMIT])

    def integer(token):
        if len(token.lstrip('-')) > len(str(largest)):
            return -1 if token.startswith('-') else largest + 1
        return int(token)

    try:
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=_unique_object,
                          parse_constant=_invalid_constant, parse_float=lambda _: None, parse_int=integer)
    except (ValueError, RecursionError):
        raise _Rejected('INVALID_JSON') from None
    _closed(data, rules['fields'])
    rows = data['payees']
    if data['schema'] != rules['schema'] or type(rows) is not list:
        raise _Rejected('SCHEMA_MISMATCH')
    for row in rows:
        _closed(row, rules['row_fields'])
    identifiers = [data['fixture_id'], data['snapshot_id']]
    seen = set()
    for row in rows:
        label = row['payee_label']
        if type(label) is not str:
            raise _Rejected('INVALID_IDENTIFIER')
        if label in seen:
            raise _Rejected('DUPLICATE_LABEL')
        seen.add(label)
        identifiers.append(label)
        if not _class_id(row['class_id']):
            raise _Rejected('INVALID_CLASS')
    for value in identifiers:
        if type(value) is not str or not value.isascii():
            raise _Rejected('INVALID_IDENTIFIER')
        if len(value) <= limits['max_identifier_bytes'] and not rules['pattern'].fullmatch(value):
            raise _Rejected('INVALID_IDENTIFIER')
    if any(type(v) is not int or v < 0 for v in [data[_CASH], *(row[_DUE] for row in rows)]):
        raise _Rejected('INVALID_AMOUNT')
    check(len(rows), 'max_payee_rows')
    for value in identifiers:
        check(len(value), 'max_identifier_bytes')
    for row in rows:
        check(len(row['class_id']), 'max_class_identifier_bytes')
    check(data[_CASH], _CASH_LIMIT)
    for row in rows:
        check(row[_DUE], _ROW_LIMIT)
    check(sum(row[_DUE] for row in rows), _TOTAL_LIMIT)
    if any(row['class_id'] not in rules['classes'] for row in rows):
        raise _Rejected('UNKNOWN_CLASS')
    rows.sort(key=lambda row: row['payee_label'])
    return data


def _allocate(snapshot, classes, capped_pro_rata):
    cash = snapshot[_CASH]
    groups = {name: [] for name in classes}
    for row in snapshot['payees']:
        groups[row['class_id']].append((row['payee_label'], row[_DUE], row[_DUE]))
    amounts = {}
    for lines in groups.values():
        total = sum(weight for _, weight, _ in lines)
        if not total:
            continue
        budget = min(cash, total)
        shares, leftover = capped_pro_rata(budget, lines)
        if leftover:
            raise ArithmeticError('unallocated class budget')
        amounts.update(shares)
        cash -= budget
    rows = []
    for row in snapshot['payees']:
        label = row['payee_label']
        paid = amounts.get(label, 0)
        rows.append(dict(payee_label=label, class_id=row['class_id'], shadow_allocation_krw=paid,
                         shadow_remaining_after_krw=row[_DUE] - paid))
    return dict(snapshot=snapshot, rows=rows, shadow_total_allocated_krw=snapshot[_CASH] - cash,
                shadow_unallocated_cash_krw=cash)


class Allocation:
    """Bind once. Each call parses a new payload and returns detached JSON."""

    def __init__(self, settlement, shadow, path, *, envelope, canonical, capped_pro_rata, money_max):
        self._canonical = canonical
        self._split = capped_pro_rata
        resource = note_path('CAPITAL_MULTIPAYEE_SHADOW.md') if path is None else path
        notes = dict(settlement=settlement, shadow=shadow, multipayee=read_note(resource, override=path is not None))
        refs = {name: dict(decision_id=_DECISIONS[name], **provenance(note)) for name, note in notes.items()}
        self._base = dict(envelope, policy_refs=refs, labels=_LABELS, effects_applied=False,
                          production='NOT_AUTHORIZED', upstream_binding='NOT_BOUND', fsm_expressible=False,
                          reconciliation='NOT_COMPARABLE', currency=None, unit=None, algorithm_id=None,
                          policy_version=None, rule_digest=None)
        try:
            self._rules = _bind(notes, envelope, money_max)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError):
            self._rules = None
            return
        # Raw hashes commit to the complete policies, independent of resource location.
        rule = {key: self._rules[key] for key in ('currency', 'algorithm_id', 'policy_version')}
        rule.update(unit='1 KRW', shadow_rules_version=envelope['shadow_rules_version'])
        self._base.update(rule, rule_digest=self._digest(dict(rule, policies={
            ref['decision_id']: ref['note_sha256'] for ref in refs.values()})))

    def _digest(self, value):
        return hashlib.sha256(self._canonical(value).encode()).hexdigest()

    def evaluate(self, payload: bytes) -> dict:
        result = deepcopy(self._base)
        result.update(snapshot=None, rows=[], shadow_total_allocated_krw=None, shadow_unallocated_cash_krw=None)
        if self._rules is None:
            outcome, status, reason = 'NOT_BOUND', 'SHADOW_NOT_BOUND', 'POLICY_LOAD_FAILURE'
        else:
            try:
                snapshot = _snapshot(payload, self._rules)
            except _Rejected as exc:
                reason = str(exc)
                outcome, status = self._rules['statuses'][reason]
            else:
                result.update(_allocate(snapshot, self._rules['classes'], self._split))
                outcome, status = self._rules['statuses']['COMPUTED']
                reason = None
        result.update(adapter_outcome=outcome, shadow_status=status, reason=reason,
                      input_digest=self._digest(result['snapshot']) if reason is None
                      else hashlib.sha256(payload).hexdigest())
        result['result_digest'] = self._digest(result)
        return result


def _reference(result):
    snapshot = result.get('snapshot')
    if type(snapshot) is not dict:
        snapshot = {}
    return dict(fixture_id=snapshot.get('fixture_id'), snapshot_id=snapshot.get('snapshot_id'),
                **{key: deepcopy(result.get(key)) for key in (
                    'algorithm_id', 'policy_version', 'shadow_rules_version', 'policy_refs', 'rule_digest')})


def _has_policy(ref):
    for key in ('algorithm_id', 'policy_version', 'shadow_rules_version', 'rule_digest'):
        if type(ref[key]) is not str or not ref[key].strip():
            return False
    if not re.fullmatch('[0-9a-f]{64}', ref['rule_digest']):
        return False
    refs = ref['policy_refs']
    if type(refs) is not dict or refs.keys() != _DECISIONS.keys():
        return False
    for source in refs.values():
        if (type(source) is not dict or type(source.get('decision_id')) is not str
                or not source['decision_id'].strip() or type(source.get('note_sha256')) is not str
                or not re.fullmatch('[0-9a-f]{64}', source['note_sha256'])):
            return False
    return True


def _indexed(result):
    snapshot = result['snapshot']
    original = {row['payee_label']: (row['class_id'], row[_DUE]) for row in snapshot['payees']}
    rows = {row['payee_label']: row for row in result['rows']}
    _require(all(re.fullmatch(_IDENTIFIER, snapshot[key]) for key in ('fixture_id', 'snapshot_id')))
    _require(type(result['rows']) is list and type(snapshot['payees']) is list)
    _require(len(rows) == len(result['rows']) == len(original) == len(snapshot['payees'])
             and rows.keys() == original.keys())
    total = 0
    for label, row in rows.items():
        name, due = original[label]
        paid, remaining = row['shadow_allocation_krw'], row['shadow_remaining_after_krw']
        _require(re.fullmatch(_IDENTIFIER, label) and _class_id(name) and name == row['class_id']
                 and all(type(v) is int and v >= 0 for v in (due, paid, remaining))
                 and paid + remaining == due)
        total += paid
    allocated, surplus = result['shadow_total_allocated_krw'], result['shadow_unallocated_cash_krw']
    _require(type(allocated) is int and type(surplus) is int and type(snapshot[_CASH]) is int
             and allocated == total and surplus >= 0 and allocated + surplus == snapshot[_CASH])
    return original, rows


def compare_allocations(baseline, candidate):
    """Compare two policies on the same cut. FSM reconciliation stays separate."""
    # Inherit the constant false flags even on incompatible cuts.
    baseline = baseline if type(baseline) is dict else {}
    candidate = candidate if type(candidate) is dict else {}
    flags = {k: False for k, v in baseline.items() if v is False}
    comparison = dict(flags, comparison_state='NOT_COMPARABLE', reconciliation='NOT_COMPARABLE',
                      baseline=_reference(baseline), candidate=_reference(candidate),
                      rows=None, shadow_total_allocated_delta_krw=None, shadow_unallocated_cash_delta_krw=None,
                      mode='SHADOW_NOT_APPLIED', labels=list(_LABELS), production='NOT_AUTHORIZED',
                      provisional=True, upstream_binding='NOT_BOUND',
                      effects_applied=False, funds_executed=False)
    for result, side in ((baseline, 'baseline'), (candidate, 'candidate')):
        if (result.get('adapter_outcome') != 'COMPUTED' or result.get('shadow_status') != 'SHADOW_COMPUTED'
                or result.get('mode') != 'SHADOW_NOT_APPLIED' or result.get('effects_applied') is not False
                or result.get('funds_executed') is not False):
            return dict(comparison, reason='NON_COMPUTED')
        if not _has_policy(comparison[side]):
            return dict(comparison, reason='MISSING_POLICY')
    try:
        for key, unit in (('currency', 'KRW'), ('unit', '1 KRW')):
            if baseline[key] != unit or candidate[key] != unit:
                return dict(comparison, reason='UNIT_MISMATCH')
        if baseline['snapshot']['schema'] != 'CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1':
            return dict(comparison, reason='INVALID_RESULT')
        for key in ('schema', 'fixture_id', 'snapshot_id', _CASH):
            if baseline['snapshot'][key] != candidate['snapshot'][key]:
                return dict(comparison, reason='SNAPSHOT_MISMATCH')
        left, before = _indexed(baseline)
        right, after = _indexed(candidate)
    except (KeyError, TypeError, ValueError):
        return dict(comparison, reason='INVALID_RESULT')
    if left != right:
        return dict(comparison, reason='PAYEE_MISMATCH')
    rows = []
    for label in sorted(left):
        a, b = before[label], after[label]
        rows.append(dict(payee_label=label, class_id=a['class_id'],
                         shadow_allocation_delta_krw=b['shadow_allocation_krw'] - a['shadow_allocation_krw'],
                         shadow_remaining_after_delta_krw=b['shadow_remaining_after_krw'] - a['shadow_remaining_after_krw']))
    return dict(comparison, comparison_state='COMPARABLE', reason=None, rows=rows,
                shadow_total_allocated_delta_krw=(candidate['shadow_total_allocated_krw']
                                                  - baseline['shadow_total_allocated_krw']),
                shadow_unallocated_cash_delta_krw=(candidate['shadow_unallocated_cash_krw']
                                                   - baseline['shadow_unallocated_cash_krw']))
