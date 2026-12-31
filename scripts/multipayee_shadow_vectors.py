#!/usr/bin/env python3
"""Check hand-derived SIMULATED snapshots without writing vectors or workspace."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capital.shadow import DecisionNoteShadow, canonical
from capital.strict_json import loads

VECTORS = ROOT / 'tests/vectors/multipayee_shadow.json'


def snapshot(case):
    return dict(schema='CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1', fixture_id=case['fixture_id'],
                snapshot_id='fx-cut', shadow_cash_krw=case['shadow_cash_krw'],
                payees=[dict(payee_label=label, class_id=name, shadow_remaining_obligation_krw=due)
                        for label, name, due, _, _ in case['lines']])


def check(path):
    data = loads(path.read_bytes())
    port = DecisionNoteShadow()

    def equal(key, actual, expected):
        if type(actual) is not type(expected) or actual != expected:
            raise ValueError(f'{name}.{key}: expected {expected!r}, got {actual!r}')

    name = 'vectors'
    equal('label', data['label'], 'SIMULATED')
    equal('input_source', data['input_source'], 'READ_ONLY_FIXTURE')
    equal('mode', data['mode'], 'SHADOW_NOT_APPLIED')
    equal('cases', sorted(c['fixture_id'] for c in data['cases']),
          sorted('fx-shortfall fx-tie fx-zero fx-satisfied fx-surplus fx-empty fx-cross'.split()))
    for case in data['cases']:
        name = case['fixture_id']
        for field in ('shadow_cash_krw', 'lines', 'shadow_total_allocated_krw', 'shadow_unallocated_cash_krw'):
            if field not in case:
                raise ValueError(f'{name}.{field}: missing field')
        for i, line in enumerate(case['lines']):
            if type(line) is not list or len(line) != 5:
                raise ValueError(f'{name}.lines[{i}]: expected five fields')
        result = port.multipayee_allocation(canonical(snapshot(case)).encode())
        equal('adapter_outcome', result['adapter_outcome'], 'COMPUTED')
        equal('shadow_status', result['shadow_status'], 'SHADOW_COMPUTED')
        equal('mode', result['mode'], data['mode'])
        equal('rows.length', len(result['rows']), len(case['lines']))
        for i, (row, line) in enumerate(zip(result['rows'], sorted(case['lines']))):
            expected = dict(payee_label=line[0], class_id=line[1],
                            shadow_allocation_krw=line[3], shadow_remaining_after_krw=line[4])
            for field, value in expected.items():
                equal(f'rows[{i}].{field}', row.get(field), value)
        for key in ('shadow_total_allocated_krw', 'shadow_unallocated_cash_krw'):
            equal(key, result[key], case[key])
    return len(data['cases'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', required=True)
    parser.add_argument('--file', type=Path, default=VECTORS)
    args = parser.parse_args()
    try:
        count = check(args.file)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        sys.exit(f'multipayee shadow vectors: {exc}')
    print(f'SIMULATED multipayee shadow vectors: {count} passed')
