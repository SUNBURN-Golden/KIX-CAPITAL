#!/usr/bin/env python3
"""Pin the SIMULATED draw cohorts of a small disposable book. --check never writes."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capital import margin, overlay, recovery, store
from capital.producer import PinnedFsmProducer
from capital.service import CapitalService
from scripts.seed_overlay_recovery import distribute, post, tick

DEFAULT_FILE = ROOT / 'tests/vectors/vintage.json'


def mixed_book():
    """Return a reproducible workspace in memory. Only the compact evidence is pinned."""
    source = margin.ScenarioReplaySource()
    service = CapitalService(producer=PinnedFsmProducer(fixtures=source))
    service.instance_id = service.storage.writer_instance = 'sim-vintage'

    def accept(ref, op, **args):
        result = service.execute({'instance_id': service.instance_id, 'operation_id': ref + '-' + op.replace('_', '-'),
                                  'advance_id': ref, 'op': op, 'args': args})
        if result['outcome'] != 'ACCEPTED':
            raise ValueError((ref, op, result.get('error')))

    def draw(ref, amount):
        accept(ref, 'offer', fixture_id='sim-committed', amount=amount)
        for op in ('approve', 'bind_settlement', 'draw'):
            accept(ref, op)

    try:
        draw('sim-default', 20_000)
        tick(service, 'day-10', 0, 10)
        accept('sim-default', 'default')
        distribute(source, 'sim-pending')
        post(service, 'early', 4_000, advance='sim-default')
        tick(service, 'day-29', 10, 29)
        draw('sim-close', 10_000)
        tick(service, 'day-30', 29, 30)
        accept('sim-close', 'repay', amount=10_000, sequence=1)
        accept('sim-close', 'close')
        draw('sim-partial', 30_000)
        anchor = recovery.anchor(overlay.fold(service.overlay_entries), 'sim-default')
        due = anchor['writeoff_eligible_sim_day']
        tick(service, 'eligible', 30, due)
        service.overlay_command({'instance_id': service.instance_id, 'operation_id': 'writeoff',
                                 'advance_ref': 'sim-default', 'op': 'post_writeoff', 'at_sim_day': due,
                                 'setoff_declined_reason': 'SIMULATED_OPERATOR_DECLINES_REMAINING_SETOFF'})
        tick(service, 'late-day', due, due + 1)
        post(service, 'late', 2_000, advance='sim-default')
        service.overlay_command({'instance_id': service.instance_id, 'operation_id': 'partial',
                                 'advance_ref': 'sim-partial', 'op': 'post_repayment',
                                 'at_sim_day': due + 1, 'amount_krw': 5_000})
        document = service.storage.load()
        document['saved_at'] = '2026-12-03T00:00:00.000000Z'
        return store.canonical_bytes(document)
    finally:
        service.observability.close()


def build_artifact():
    from capital import vintage
    from capital.verify import loads

    raw = mixed_book()
    legacy = loads(raw)
    del legacy['overlay'], legacy['envelope_version']
    vectors = {}
    for name, data, status in (('mixed', raw, 'COMPLETE'),
                               ('legacy', store.canonical_bytes(legacy), 'INCOMPLETE')):
        report = vintage.report_bytes(data, cohort_count=2)
        if report['status'] != status:
            raise ValueError((name, report['reasons']))
        groups = {}
        for group in [*report['cohorts'], report['unassigned']]:
            key = group.get('population', str(group.get('cohort_start_sim_day')))
            groups[key] = {
                'members': [[r['advance_id'], r['draw_sim_day'], r['phase']] for r in group['draws']],
                'metrics': {k: v['value'] for k, v in group['metrics'].items()},
                'ratios': {k: v['value'] for k, v in group['ratios'].items()},
            }
        vectors[name] = {'status': status, 'sim_day': report['source']['sim_day'],
                         'workspace_sha256': report['source']['workspace_sha256'], 'groups': groups,
                         'report_sha256': hashlib.sha256(store.canonical_bytes(report)).hexdigest()}
    return store.canonical_bytes({'format': 'CAPITAL-VINTAGE-VECTORS-V1', 'label': 'SIMULATED',
                                  'funds_executed': False, 'vectors': vectors}) + b'\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--write', action='store_true')
    parser.add_argument('--file', type=Path, default=DEFAULT_FILE)
    args = parser.parse_args(argv)
    try:
        expected = build_artifact()
        if args.write:
            args.file.write_bytes(expected)
        elif args.file.read_bytes() != expected:
            print('vintage vectors differ', file=sys.stderr)
            return 1
    except (OSError, ValueError) as exc:
        print(f'vintage vectors failed: {exc}', file=sys.stderr)
        return 1
    print(f'vintage vectors {"written" if args.write else "ok"}: {len(expected)} bytes SIMULATED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
