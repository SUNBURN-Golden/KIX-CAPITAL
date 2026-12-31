"""Offline replacement gate for the nine ShadowPolicyPort methods.

The vectors are SIMULATED and READ_ONLY_FIXTURE. A pass is local port
conformance. Upstream binding stays NOT_BOUND with receipt NONE.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Callable

from capital.shadow import ShadowInconsistent, ShadowPolicyPort


VECTORS = Path(__file__).with_name('vectors') / 'shadow_conformance.json'
DECISIONS = Path(__file__).resolve().parents[1] / 'docs' / 'decisions'
COMPUTATIONS = frozenset(('refund', 'resale', 'participation', 'claim_purchase', 'residual_partition'))
PROFILES = (
    'bound', 'settlement_missing', 'settlement_malformed', 'terms_missing',
    'terms_malformed', 'shadow_missing', 'shadow_malformed',
    'multipayee_missing', 'multipayee_malformed', 'multipayee_override',
)
_LABELS = {
    'label': 'shadow arithmetic — not applied to the pinned FSM, not an executed distribution, not a bank movement',
    'mode': 'SHADOW_NOT_APPLIED',
    'provenance': 'SHADOW_ARITHMETIC_ONLY',
    'applied_to_fsm': False,
    'funds_executed': False,
    'policy_adopted': False,
    'bank_debit_observed': False,
    'right_cancelled': False,
    'external_return_closed': False,
    'legal_debtor_bound': False,
    'admission_granted': False,
    'workspace_mutated': False,
}


def _digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _note_digest(filename):
    (block,) = re.findall(r'^```capital-decision-v1\n(.*?)^```$',
                          (DECISIONS / filename).read_text(encoding='utf-8'), re.M | re.S)
    return _digest(json.loads(block))


def _assert_equal(expected, actual, path, *, check_key_order=False):
    if type(actual) is not type(expected):
        raise AssertionError(f'{path}: expected {type(expected).__name__}, got {type(actual).__name__}')
    if isinstance(expected, dict):
        for key, value in expected.items():
            if key not in actual:
                raise AssertionError(f'{path}.{key}: missing field')
            _assert_equal(value, actual[key], f'{path}.{key}', check_key_order=check_key_order)
        for key in actual:
            if type(key) is not str:
                raise AssertionError(f'{path}[{key!r}]: expected a str key, got {type(key).__name__}')
            if key not in expected:
                raise AssertionError(f'{path}.{key}: unexpected field')
        if check_key_order and tuple(expected) != tuple(actual):
            raise AssertionError(f'{path}: dictionary key order changed')
    elif isinstance(expected, (list, tuple)):
        if len(expected) != len(actual):
            raise AssertionError(f'{path}: expected length {len(expected)}, got {len(actual)}')
        for i, (expected_item, actual_item) in enumerate(zip(expected, actual)):
            _assert_equal(expected_item, actual_item, f'{path}[{i}]', check_key_order=check_key_order)
    elif expected != actual:
        raise AssertionError(f'{path}: expected {expected!r}, got {actual!r}')


def _mutable_containers(value, path):
    if isinstance(value, (dict, list)):
        yield path, value
    if isinstance(value, dict):
        for key, item in value.items():
            location = f'{path}.{key}' if key.isidentifier() else f'{path}[{key!r}]'
            yield from _mutable_containers(item, location)
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            yield from _mutable_containers(item, f'{path}[{i}]')


def _assert_detached(result, path, earlier):
    references = {}
    for location, container in _mutable_containers(result, path):
        identity = id(container)
        if identity in earlier:
            raise AssertionError(f'{location}: shares a mutable container with {earlier[identity][0]}')
        if identity in references:
            raise AssertionError(f'{location}: shares a mutable container with {references[identity][0]}')
        references[identity] = (location, container)
    return references


def _assert_original_containers(value, path, originals):
    for location, container in _mutable_containers(value, path):
        if container is not originals[location]:
            raise AssertionError(f'{location}: mutable container was replaced')


def _call(method, args, error):
    snapshot = copy.deepcopy(args)
    containers = dict(_mutable_containers(args, 'args'))
    try:
        result = method(*args)
    except Exception as exc:
        if error is None or type(exc) is not ShadowInconsistent:
            raise AssertionError(f'exception: unexpected {type(exc).__name__}: {exc}') from exc
        _assert_equal(error['detail'], exc.detail, 'exception.detail')
        _assert_equal(error['detail'], str(exc), 'exception.message')
    else:
        if error is not None:
            raise AssertionError('exception: expected ShadowInconsistent')
        return result
    finally:
        _assert_equal(snapshot, args, 'args', check_key_order=True)
        _assert_original_containers(args, 'args', containers)


def _assert_envelope(expected, actual):
    if type(actual) is not dict:
        _assert_equal(expected, actual, 'result')
    body = {key: value for key, value in actual.items() if key != 'result_digest'}
    _assert_equal(expected, body, 'result')
    if 'result_digest' not in actual:
        raise AssertionError('result.result_digest: missing field')
    _assert_equal(_digest(body), actual['result_digest'], 'result.result_digest')


MALFORMED = b'```capital-decision-v1\n{\n```\n'


def reduced_capacity_note():
    raw = (DECISIONS / 'CAPITAL_MULTIPAYEE_SHADOW.md').read_bytes()
    return re.sub(rb'"max_payee_rows": \d+', b'"max_payee_rows": 2', raw)


def _allocation_expected(profile, payload, body):
    refs = {}
    for name, filename, decision in (
        ('multipayee', 'CAPITAL_MULTIPAYEE_SHADOW.md', 'multipayee-shadow-input-decision'),
        ('settlement', 'CAPITAL_SETTLEMENT_POLICY.md', 'settlement-policy-decision'),
        ('shadow', 'CAPITAL_SHADOW_POLICY.md', 'shadow-policy-decision'),
    ):
        raw = (DECISIONS / filename).read_bytes()
        source = 'CHECKOUT'
        if profile.startswith(name + '_'):
            fault = profile.split('_')[1]
            raw = {'missing': None, 'malformed': MALFORMED, 'override': reduced_capacity_note()}[fault]
            source = 'NONE' if raw is None else 'OVERRIDE_FILE'
        refs[name] = dict(decision_id=decision, notes_source=source,
                          note_sha256=hashlib.sha256(raw).hexdigest() if raw else None)
    bound = body['adapter_outcome'] != 'NOT_BOUND'
    rule = dict(algorithm_id='CAPITAL-ALLOC-V1', currency='KRW', unit='1 KRW',
                policy_version='CAPITAL-SETTLEMENT-POLICY-V1', shadow_rules_version='CAPITAL-SHADOW-V1')
    policies = {ref['decision_id']: ref['note_sha256'] for ref in refs.values()}
    rule_digest = _digest(dict(rule, policies=policies)) if bound else None
    if not bound:
        rule.update(algorithm_id=None, currency=None, unit=None, policy_version=None)
    snapshot = None
    input_digest = hashlib.sha256(payload).hexdigest()
    if body['adapter_outcome'] == 'COMPUTED':
        snapshot = json.loads(payload)
        snapshot['payees'].sort(key=lambda row: row['payee_label'])
        input_digest = _digest(snapshot)
    return dict(_LABELS, **body, **rule, policy_refs=refs, rule_digest=rule_digest,
                snapshot=snapshot, input_digest=input_digest, provisional=True,
                labels=['SIMULATED', 'SYNTHETIC_FIXTURE_PROFILE', 'PROVISIONAL_PRODUCT_DECISION'],
                effects_applied=False, production='NOT_AUTHORIZED', upstream_binding='NOT_BOUND',
                fsm_expressible=False, reconciliation='NOT_COMPARABLE')


def _run_case(port, case, vectors, settlement_digest, terms_digest):
    method = case['method']
    profile = case['profile']
    error = case.get('raises')
    if method == 'multipayee_allocation':
        args = (json.dumps(vectors['inputs'][case['args'][0]]).encode(),)
    elif method in COMPUTATIONS:
        (input_name,) = case['args']
        args = (copy.deepcopy(vectors['inputs'][input_name]),)
    elif method == 'divide':
        total, weights = case['args']
        args = (total, [tuple(row) for row in weights])
    else:
        args = tuple(copy.deepcopy(case['args']))

    operation = getattr(port, method, None)
    if not callable(operation):
        raise AssertionError(f'port.{method}: expected callable')
    if error is not None:
        _assert_equal('ShadowInconsistent', error['type'], 'raises.type')
        _call(operation, args, error)
        _call(operation, args, error)
        return

    expected = case['expected']
    if method == 'multipayee_allocation':
        expected = _allocation_expected(profile, args[0], vectors['bodies'][expected])
    elif method == 'participation_replay':
        expected = {
            **{key: value for key, value in _LABELS.items() if value is False},
            **vectors['bodies']['replay-rejection'],
            **vectors['bodies'][expected],
        }
    elif method == 'divide':
        expected = [tuple(row) for row in expected]
    else:
        settlement_bound = not profile.startswith('settlement_')
        expected = {
            **_LABELS,
            'shadow_rules_version': 'CAPITAL-SHADOW-V1' if settlement_bound or method == 'status' else None,
            'note_digest': settlement_digest if settlement_bound else None,
            **vectors['bodies'][expected],
        }
        if method in COMPUTATIONS:
            expected['input_digest'] = _digest(args[0])
        if method == 'claim_purchase' and expected['status'] != 'SHADOW_NOT_BOUND':
            expected['terms_note_digest'] = terms_digest

    first = _call(operation, args, None)
    if method in COMPUTATIONS or method == 'multipayee_allocation':
        _assert_envelope(expected, first)
    elif method == 'participation_replay':
        # Provenance includes the adapter's own note sources and raw byte hashes.
        if type(first) is not dict or type(first.get('provenance')) is not dict:
            raise AssertionError('result.provenance: expected a dictionary')
        _assert_equal(expected, {k: v for k, v in first.items() if k != 'provenance'}, 'result')
    else:
        _assert_equal(expected, first, 'result')
    inputs = {id(container): (path, container) for path, container in _mutable_containers(args, 'args')}
    original_first = _assert_detached(first, 'result', inputs)
    # Preserve each path and keep its original container alive across the repeat.
    first_containers = dict(_mutable_containers(first, 'first result after repeat'))
    snapshot = copy.deepcopy(first)
    second = _call(operation, args, None)
    _assert_equal(snapshot, first, 'first result after repeat', check_key_order=True)
    _assert_equal(snapshot, second, 'repeated result')
    live_first = _assert_detached(first, 'first result after repeat', inputs)
    _assert_detached(second, 'repeated result', {**inputs, **original_first, **live_first})
    _assert_original_containers(first, 'first result after repeat', first_containers)


def run_shadow_vectors(factory: Callable[[str], ShadowPolicyPort]) -> tuple[str, ...]:
    """Call factory(profile) once per case with the named note configuration.

    Each fresh port receives two calls. Return the IDs of all passing cases
    or raise AssertionError with the case ID, method and failing field path.
    """
    vectors = json.loads(VECTORS.read_text(encoding='utf-8'))
    settlement_digest = _note_digest('CAPITAL_SETTLEMENT_POLICY.md')
    terms_digest = _note_digest('CAPITAL_FINANCIAL_TERMS.md')
    matched = []
    for case in vectors['cases']:
        try:
            port = factory(case['profile'])
        except Exception as exc:
            raise AssertionError(f"{case['id']} ({case['method']}) factory: {exc}") from exc
        try:
            _run_case(port, case, vectors, settlement_digest, terms_digest)
        except AssertionError as exc:
            raise AssertionError(f"{case['id']} ({case['method']}) {exc}") from exc
        matched.append(case['id'])
    return tuple(matched)
