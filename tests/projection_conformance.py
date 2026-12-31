"""Offline, SIMULATED replacement checks for the two-argument ProjectionPort surface."""
from __future__ import annotations

import copy
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from capital.projection import ProjectionError

DEFAULT_CORPUS = Path(__file__).resolve().parent / 'vectors' / 'projection_vectors.json'
MAX_BYTES = 256 * 1024
V1, V2 = 'SIMULATION_FIXED_V1', 'SIMULATION_FIXED_V2'
PROFILES = (V1, V2)
LABELS = dict(label='SIMULATED', mode='READ_ONLY_FIXTURE', semantic_conformance=False, adoption='NOT_BOUND')
HEADER = dict(format='KIX_CAPITAL_PROJECTION_VECTORS_V1', **LABELS)
ERRORS = dict.fromkeys(PROFILES, 'PROJECTION_INVARIANT')
FACTS = ('drawn', 'repaid', 'outstanding')


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _equal(actual, expected, path):
    """Compare complete ordered arrays and exact scalar types (including bool vs int)."""
    _require(type(actual) is type(expected), f'{path}: expected {type(expected).__name__}')
    if isinstance(expected, dict):
        _require(actual.keys() == expected.keys(), f'{path}: different fields')
        for key, value in expected.items():
            _equal(actual[key], value, f'{path}.{key}')
    elif isinstance(expected, list):
        _require(len(actual) == len(expected), f'{path}: expected {len(expected)} rows')
        for i, value in enumerate(expected):
            _equal(actual[i], value, f'{path}[{i}]')
    else:
        _require(actual == expected, f'{path}: expected {expected!r}')


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate JSON key')
    return obj


def _finite(token):
    number = float(token)
    if not math.isfinite(number):
        raise ValueError('non-finite JSON number')
    return number


def _keys(row, names, path):
    _require(type(row) is dict and set(row) == set(names), f'{path}: invalid fields')


def _principal(case):
    """Reconcile the separate literal facts with the inputs, without projecting either chart."""
    offers = {}
    draws = {}
    repayments = defaultdict(int)
    for row in case['journal']:
        _keys(row, ('op', 'idempotency_key', 'advance_id', 'body'), 'journal row')
        op, ref, body = row['op'], row['advance_id'], row['body']
        _require(type(body) is dict and all(type(s) is str and s for s in (op, ref, row['idempotency_key'])),
                 'journal row types')
        if op in ('offer', 'repay'):
            _require(type(body['amount']) is int and body['amount'] > 0, 'journal amount')
        if op == 'offer':
            offers[ref] = body['amount']
        elif op == 'draw':
            draws[ref] = offers[ref]
        elif op == 'repay':
            repayments[ref] += body['amount']
    facts = {}
    for ref in offers:
        drawn, paid = draws.get(ref, 0), repayments[ref]
        _require(paid <= drawn, 'negative outstanding principal')
        facts[ref] = dict(drawn=drawn, repaid=paid, outstanding=drawn - paid)
    _equal(case['principal'], facts, 'principal')


def _check_principal(book, profile, facts, accounts):
    drawn, paid, outstanding = (sum(f[key] for f in facts.values()) for key in FACTS)
    _require(drawn == paid + outstanding, 'global principal conservation')
    if profile == V1:
        advances = book['read_model']['advances']
        rows = {row['advance_id']: {k: row[k] for k in FACTS} for row in advances}
        _require(len(rows) == len(advances), 'duplicate advance')
        _equal(rows, facts, 'principal.read_model')
        for ref, fact in facts.items():
            flow = accounts.get('SIM_ADVANCE_OBLIGATION:' + ref, {})
            _equal([flow.get(key, 0) for key in ('credit_total', 'debit_total', 'balance')],
                   [fact[key] for key in FACTS], f'principal.{ref}.obligation')
            for prefix, field in [('SIM_ADVANCE_EXPOSURE:', 'drawn'), ('SIM_REPAY_MEMO:', 'repaid')]:
                _equal(accounts.get(prefix + ref, {}).get('balance', 0), fact[field], f'principal.{ref}.{field}')
    else:
        principal = accounts.get('1100', {})
        _equal([principal.get(key, 0) for key in ('debit_total', 'credit_total', 'balance')],
               [drawn, paid, outstanding], 'principal.1100')
        _equal(book['memo_balances'], {'9150': outstanding, '9160': paid}, 'principal.memo_balances')
        for ref, fact in facts.items():
            rows = [row for row in book['subledger'] if row['code'] == '1100' and row['advance_id'] == ref]
            debit = sum(r['debit_total'] for r in rows)
            credit = sum(r['credit_total'] for r in rows)
            _equal(dict(drawn=debit, repaid=credit, outstanding=debit - credit), fact, f'principal.{ref}')


def _check_book(book, profile, case):
    """Recompute balances from the lines, never from reported conservation flags."""
    v2 = profile == V2
    entries = book['entries']
    count = len(case['evidence']) + sum(not v2 or row['op'] in ('draw', 'repay') for row in case['journal'])
    _require(len(entries) == count, 'entry count')
    totals = defaultdict(lambda: [0, 0])
    groups = defaultdict(lambda: [0, 0])
    ledger = defaultdict(lambda: [0, 0])
    running = [0, 0]
    for step, entry in enumerate(entries, 1):
        _equal(entry['step'], step, 'entry.step')
        amounts = [0, 0]
        fields = {'step', 'source', 'txn_id', 'lines'}
        if v2:
            fields.add('dimensions')
        elif entry['source'] == 'JOURNAL':
            fields.add('advance_id')
        _keys(entry, fields, 'entry')
        _require(type(entry['lines']) is list and entry['source'] in ('EVIDENCE', 'JOURNAL'), 'entry shape')
        if v2:
            dims = entry['dimensions']
            _keys(dims, ('asset', 'advance_id', 'claim_id', 'sim_day', 'chart_version', 'terms_version'),
                  'dimensions')
            group = (dims['asset'], dims['sim_day'])
            _require(entry['lines'], 'empty COA entry')
        for line in entry['lines']:
            _keys(line, ('account', 'side', 'amount'), 'line')
            side, amount, code = line['side'], line['amount'], line['account']
            _require(side in ('debit', 'credit'), f'entry {step} side')
            _require(type(amount) is int and amount >= 0, f'entry {step} amount')
            index = 0 if side == 'debit' else 1
            amounts[index] += amount
            totals[code][index] += amount
            running[index] += amount
            if v2:
                groups[group][index] += amount
                ledger[code, dims['asset'], dims['advance_id'], dims['claim_id']][index] += amount
        _require(amounts[0] == amounts[1], f'unbalanced entry {step}')
        _require(running[0] == running[1], f'unbalanced running total {step}')

    accounts = {row['code']: row for row in book['accounts']}
    _require(len(accounts) == len(book['accounts']) and accounts.keys() == totals.keys(), 'account set')
    for code, (debit, credit) in totals.items():
        row = accounts[code]
        normal_debit = (row['normal'] == 'debit' if v2 else
                        code.startswith(('SIM_CLAIM_FACE:', 'SIM_ADVANCE_EXPOSURE:')))
        balance = debit - credit if normal_debit else credit - debit
        _require(balance >= 0 or (v2 and code == '1000'), f'negative balance {code}')
        _equal([row['debit_total'], row['credit_total'], row['balance']],
               [debit, credit, balance], f'account {code}')
    if v2:
        _equal(book['balance_groups'], [
            dict(asset=asset, sim_day=day, debit=d, credit=c, matched=True)
            for (asset, day), (d, c) in sorted(groups.items())], 'balance_groups')
        _require(all(d == c for d, c in groups.values()), 'unbalanced asset/day')
        _require(len(book['subledger']) == len(ledger), 'subledger size')
        for row in book['subledger']:
            key = tuple(row[k] for k in ('code', 'asset', 'advance_id', 'claim_id'))
            _equal([row['debit_total'], row['credit_total']], ledger.pop(key), f'subledger {key}')
    _check_principal(book, profile, case['principal'], accounts)


def _validate_case(case):
    common = {'id', 'journal', 'evidence'}
    if 'expected_error' in case:
        _keys(case, common | {'expected_error'}, 'rejection case')
        _equal(case['expected_error'], ERRORS, 'expected_error')
        return
    _keys(case, common | {'expected', 'principal'}, 'success case')
    _keys(case['expected'], PROFILES, 'profiles')
    for key, limit in [('journal', 32), ('evidence', 4)]:
        _require(type(case[key]) is list and len(case[key]) <= limit, f'invalid {key} or over {limit}')
    for view in case['evidence']:
        _require(type(view) is dict and type(view['claim']) is dict and
                 type(view['claim']['obligations']) is list, 'evidence view')
    _principal(case)
    for profile, book in case['expected'].items():
        shape = dict(entries=list, accounts=list, conservation=list)
        if profile == V1:
            shape.update(read_model=dict)
            _keys(book['read_model'], ('claims', 'advances'), 'read_model')
            _require(all(type(rows) is list for rows in book['read_model'].values()), 'read_model rows')
        else:
            shape.update(assets=list, sim_day=int, overlay_state_digest=str, subledger=list, balance_groups=list,
                         memo_balances=dict, chart_status=list, allowance=dict, reserve_pool=dict)
            for row in book['chart_status']:
                _keys(row, ('code', 'name', 'class', 'normal', 'status', 'adopted_in_note'), 'chart_status')
        _keys(book, shape, profile)
        for key, kind in shape.items():
            _require(type(book[key]) is kind, f'{profile}.{key}')
        _require(book['conservation'], f'{profile}.conservation')
        for row in book['conservation']:
            _keys(row, ('predicate', 'matched'), 'conservation')
            _require(type(row['predicate']) is str and row['matched'] is True, 'conservation predicate')
        _check_book(book, profile, case)


def load_projection_vectors(corpus_path=DEFAULT_CORPUS, *, required_sha256=None):
    """Read once so the CLI checks and executes exactly the bytes it validated."""
    location = 'corpus'
    try:
        with Path(corpus_path).open('rb') as source:
            raw = source.read(MAX_BYTES + 1)
        _require(len(raw) <= MAX_BYTES, 'over 256 KiB')
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_object, parse_constant=_finite, parse_float=_finite)
        _keys(data, {*HEADER, 'cases'}, 'corpus')
        _equal({key: data[key] for key in HEADER}, HEADER, 'header')
        cases = data['cases']
        _require(type(cases) is list and 1 <= len(cases) <= 40, 'expected 1 to 40 cases')
        seen = set()
        for i, case in enumerate(cases):
            location = f'case[{i}]'
            name = case['id']
            _require(type(name) is str and name.strip() and name not in seen, 'empty or duplicate case id')
            seen.add(name)
            location = name
            _validate_case(case)
        if required_sha256 is not None and hashlib.sha256(raw).hexdigest() != required_sha256:
            raise ValueError('projection corpus byte drift')
        return cases
    except (AssertionError, OSError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError(f'{location}: {exc}') from exc


def _containers(value):
    if isinstance(value, (dict, list)):
        yield value
        for child in value.values() if isinstance(value, dict) else value:
            yield from _containers(child)


def _snapshot(value):
    # Retain the original containers so replacing one with an equal copy is observable.
    return json.dumps(value), list(_containers(value))


def _unchanged(value, snapshot, path):
    content, refs = _snapshot(value)
    same_objects = len(refs) == len(snapshot[1]) and all(a is b for a, b in zip(refs, snapshot[1]))
    _require(content == snapshot[0] and same_objects, f'{path} mutated')


def _disturb(value):
    for obj in list(_containers(value)):
        if isinstance(obj, list):
            obj.append(None)
        else:
            obj['__caller_probe__'] = True


def _call(port, profile, case, inputs):
    original = _snapshot(inputs)
    error = case.get('expected_error')
    try:
        result = port.project(inputs[0], inputs[1])
    except Exception as exc:
        if not error or type(exc) is not ProjectionError:
            raise AssertionError(f'unexpected {type(exc).__name__}: {exc}') from exc
        _equal(exc.code, error[profile], 'ProjectionError.code')
        return None
    finally:
        _unchanged(inputs, original, 'inputs')
    _require(error is None, 'expected ProjectionError')
    _check_book(result, profile, case)
    _equal(result, case['expected'][profile], 'result')
    return result


def run_cases(factory, *, profile, cases):
    """Exercise already validated cases, keeping callers' objects alive across factories."""
    if profile not in PROFILES:
        raise ValueError(f'unknown projection profile {profile!r}')
    valid = [c for c in cases if 'expected' in c]
    populated = [c for c in valid if c['journal'] or c['evidence']]
    empty = [c for c in valid if not c['journal'] and not c['evidence']]
    mixed = [c for c in valid if c['journal'] and c['evidence']]
    recovery = (mixed or populated or valid or [None])[0]
    retained = []
    seen = set()

    def exercise(port, case, *, disturb=False, inputs=None):
        if inputs is None:
            inputs = copy.deepcopy([case['journal'], case['evidence']])
            seen.update(map(id, _containers(inputs)))
        result = _call(port, profile, case, inputs)
        if retained:
            name, pair, snapshot = retained[-1]
            _unchanged(pair, snapshot, f'{name} earlier inputs or result')
        for obj in _containers(result):
            _require(id(obj) not in seen, 'result shares a mutable container')
            seen.add(id(obj))
        if disturb:
            _disturb(inputs)
            _equal(result, case['expected'][profile], 'result after input mutation')
            _disturb(result)
        pair = [inputs, result]
        retained.append((case['id'], pair, _snapshot(pair)))
        return inputs

    try:
        case = cases[0]
        shared = factory()
        for case in cases:
            fresh = factory()
            _require(fresh is not shared, 'factory must supply a fresh port')
            inputs = exercise(fresh, case)
            exercise(fresh, case, inputs=inputs)
            if 'expected' in case:
                exercise(shared, case, disturb=True)
                exercise(shared, case)
            else:
                if recovery:
                    exercise(fresh, recovery)
                exercise(shared, case)
                if recovery:
                    exercise(shared, recovery)
        # Cross an empty book and a different populated book before revisiting the first.
        other = [c for c in populated if c is not recovery]
        if recovery:
            for case in [recovery] + empty[:1] + other[:1] + [recovery]:
                exercise(shared, case)
        for name, pair, snapshot in retained:
            _unchanged(pair, snapshot, f'{name} earlier inputs or result')
    except Exception as exc:
        raise AssertionError(f"{profile} {case['id']}: {exc}") from exc
    return dict(scope='LOCAL_PORT_CONFORMANCE', profile=profile, cases=len(cases),
                accepted=len(valid), rejected=len(cases) - len(valid), **LABELS)


def run_projection_vectors(factory, *, profile, corpus_path=DEFAULT_CORPUS):
    """Run a fresh zero-argument factory against a local corpus, including alternate fixtures."""
    return run_cases(factory, profile=profile, cases=load_projection_vectors(corpus_path))
