#!/usr/bin/env python3
"""Disposable SIMULATED loopback server for interest-trace-desk browser tests.

Seeds five cases via real commands into a temporary FileWorkspace (using
ScenarioReplaySource only during recovery seeding), then reopens the workspace
through standard make_server with immutable FixtureViews so portfolio_snapshot
is COMPLETE and deskData.overlay matches the reopened cut.
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capital import overlay, recovery
from capital.agent_lane import ACTIVE_GENERATION, ACTIVE_GRANT_ID
from capital.margin import ScenarioReplaySource
from capital.producer import PinnedFsmProducer
from capital.server import make_server
from capital.service import CapitalService
from capital.store import FileWorkspace
from capital.terms import DecisionNoteTermsPolicy


def _exec(service, op, advance_id, operation_id, **args):
    receipt = service.execute({
        'instance_id': service.instance_id,
        'operation_id': operation_id,
        'op': op,
        'advance_id': advance_id,
        'args': args,
    })
    assert receipt['outcome'] == 'ACCEPTED', (op, advance_id, receipt)
    return receipt


def _draw(service, advance_id, fixture_id, amount, prefix):
    _exec(service, 'offer', advance_id, f'{prefix}-offer', fixture_id=fixture_id, amount=amount)
    _exec(service, 'approve', advance_id, f'{prefix}-approve')
    _exec(service, 'bind_settlement', advance_id, f'{prefix}-bind')
    _exec(service, 'draw', advance_id, f'{prefix}-draw')


def _tick(service, operation_id, from_day, to_day):
    receipt = service.overlay_command({
        'instance_id': service.instance_id,
        'operation_id': operation_id,
        'op': 'advance_day',
        'from_sim_day': from_day,
        'to_sim_day': to_day,
        'reason': 'SIMULATED interest-trace-desk seed tick',
    })
    assert receipt['outcome'] == 'APPLIED', (operation_id, receipt)
    return receipt


def _distribute(source, claim_id):
    outcomes = source.replay(claim_id, 'recovery-distribution', steps=[
        {'op': 'apply_distribution', 'args': {'order': ['platform', 'organizer']}, 'expected_error': None},
    ])
    assert all(x['matched'] for x in outcomes), outcomes


def _recovery_cmd(service, advance_id, amount_krw, operation_id):
    state = service.overlay_state()
    row = next(item for item in state['recovery']['advances'] if item['advance_id'] == advance_id)
    quote = row['quotes'][0]
    receipt = service.overlay_command({
        'instance_id': service.instance_id,
        'operation_id': operation_id,
        'op': 'post_recovery',
        'advance_ref': advance_id,
        'at_sim_day': state['sim_day'],
        'amount_krw': amount_krw,
        'source_ref': dict(quote['source_ref']),
        'quote_ref': quote['quote_ref'],
        'approvals': [],
    })
    assert receipt['outcome'] == 'APPLIED', (operation_id, receipt)
    return receipt


def seed_workspace(workspace_dir):
    source = ScenarioReplaySource()
    with FileWorkspace.open(workspace_dir) as storage:
        service = CapitalService(storage, producer=PinnedFsmProducer(fixtures=source))
        _draw(service, 'sim-trace-carry', 'demo-alpha-hall', 100, 'tr-carry')
        _draw(service, 'sim-trace-recovery', 'sim-committed', 60000, 'tr-rec')
        _exec(service, 'offer', 'sim-trace-undrawn', 'tr-undrawn-offer',
              fixture_id='demo-gamma-annex', amount=50000)

        # Daily ticks produce 0 KRW carry postings with non-zero exact remainder on sim-trace-carry.
        _tick(service, 'tr-tick-1', 0, 1)
        _tick(service, 'tr-tick-2', 1, 2)
        _tick(service, 'tr-tick-3', 2, 3)
        _tick(service, 'tr-tick-10', 3, 10)

        # Default, pre-writeoff recovery, stop-day accrual freeze, write-off, and late residual recovery.
        # Post all recovery entries before post_repayment so historical fold digests stay invariant.
        _exec(service, 'default', 'sim-trace-recovery', 'tr-rec-default')
        _distribute(source, 'sim-committed')
        _tick(service, 'tr-tick-20', 10, 20)
        _recovery_cmd(service, 'sim-trace-recovery', 5000, 'tr-rec-pre-writeoff')

        anchor = recovery.anchor(overlay.fold(service.overlay_entries), 'sim-trace-recovery')
        stop = anchor['writeoff_eligible_sim_day']
        _tick(service, 'tr-tick-beyond-stop', 20, stop + 20)
        writeoff = service.overlay_command({
            'instance_id': service.instance_id,
            'operation_id': 'tr-rec-writeoff',
            'op': 'post_writeoff',
            'advance_ref': 'sim-trace-recovery',
            'at_sim_day': stop + 20,
            'setoff_declined_reason': 'SIMULATED_DECLINED',
            'approvals': [],
        })
        assert writeoff['outcome'] == 'APPLIED', writeoff

        _tick(service, 'tr-tick-late', stop + 20, stop + 30)
        _recovery_cmd(service, 'sim-trace-recovery', 1000, 'tr-rec-late')

        # Performing multi-segment accrual + partial repayment (F04 linked + proposal) + interest-only repayment.
        repay_start = stop + 30
        _draw(service, 'sim-trace-repay', 'demo-delta-small', 90000, 'tr-repay')
        _tick(service, 'tr-tick-repay-1', repay_start, repay_start + 3)
        _tick(service, 'tr-tick-repay-2', repay_start + 3, repay_start + 6)
        proposal_resp = service.agent_propose({
            'grant_id': ACTIVE_GRANT_ID,
            'generation': ACTIVE_GENERATION,
            'now': 10,
            'proposal_id': 'SIMULATED-trace-proposal',
            'kind': 'PROPOSE',
            'surface': 'capital:repay',
            'amount': 5000,
        }, role='agent')
        assert proposal_resp['proposal']['phase'] == 'HUMAN_PENDING', proposal_resp
        repay_partial = service.overlay_command({
            'instance_id': service.instance_id,
            'operation_id': 'tr-repay-partial',
            'op': 'post_repayment',
            'advance_ref': 'sim-trace-repay',
            'at_sim_day': repay_start + 6,
            'amount_krw': 5000,
            'evidence_ref': 'SIMULATED-trace-rcpt',
            'proposal_id': 'SIMULATED-trace-proposal',
        })
        assert repay_partial['outcome'] == 'APPLIED', repay_partial

        _tick(service, 'tr-tick-repay-3', repay_start + 6, repay_start + 12)
        ov_now = service.overlay_state()
        repay_row = next(r for r in ov_now['advances'] if r['advance_id'] == 'sim-trace-repay')
        assert repay_row['interest_due_krw'] > 0, repay_row
        repay_int_only = service.overlay_command({
            'instance_id': service.instance_id,
            'operation_id': 'tr-repay-interest-only',
            'op': 'post_repayment',
            'advance_ref': 'sim-trace-repay',
            'at_sim_day': repay_start + 12,
            'amount_krw': repay_row['interest_due_krw'],
        })
        assert repay_int_only['outcome'] == 'APPLIED', repay_int_only

        # Drawn AFTER advance_day recorded terms_binding, with no subsequent accrual tick:
        # produces genuine COMPUTED totals + NO_POSTINGS_YET (never NOT_BOUND).
        _draw(service, 'sim-trace-empty', 'demo-epsilon-clean', 50000, 'tr-empty')


def verify_seeded(service):
    snap = service.portfolio_snapshot(service.instance_id)
    assert snap['status'] == 'COMPLETE' and snap['complete'] is True, snap['completeness']

    repay = service.interest_trace('sim-trace-repay', service.instance_id)
    assert repay['totals']['status'] == 'COMPUTED' and len(repay['segments']) >= 3
    assert len(repay['payments']) == 2
    assert repay['payments'][0]['f04_receipt'] is not None
    assert repay['payments'][0]['f04_journal_row'] is not None
    assert repay['payments'][1]['f04_receipt'] is None
    assert repay['payments'][1]['recorded_payload']['f04_operation_id'] is None

    carry = service.interest_trace('sim-trace-carry', service.instance_id)
    assert carry['totals']['status'] == 'COMPUTED'
    assert any(
        s['components']['contract']['posted_krw'] == 0
        and s['components']['contract']['remainder_after'] != '0/1'
        for s in carry['segments']
    )

    rec = service.interest_trace('sim-trace-recovery', service.instance_id)
    assert rec['totals']['status'] == 'COMPUTED'
    assert rec['totals']['recovery_paid']['paid_interest_krw'] > 0
    assert rec['totals']['residual_recovery_krw'] == 1000
    assert any(e['kind'] == 'WRITEOFF' for e in rec['events'])
    assert rec['segments'][-1]['recorded_payload']['recovery_witness']['stop_day'] is not None

    empty = service.interest_trace('sim-trace-empty', service.instance_id)
    assert empty['drawn'] is True
    assert empty['segments'] == []
    assert empty['totals']['status'] == 'COMPUTED'
    assert any(d['reason'] == 'NO_POSTINGS_YET' for d in empty['diagnostics'])

    undrawn = service.interest_trace('sim-trace-undrawn', service.instance_id)
    assert undrawn['drawn'] is False
    assert undrawn['totals'] == {'status': 'NOT_APPLICABLE', 'reason': 'NOT_DRAWN'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--terms-not-bound', action='store_true')
    args = parser.parse_args()

    def _stop(_signum, _frame):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, _stop)
    with tempfile.TemporaryDirectory(prefix='kix-interest-trace-desk-') as tmp:
        workspace = Path(tmp) / 'workspace'
        seed_workspace(str(workspace))
        terms = (DecisionNoteTermsPolicy(Path(tmp) / '__SIMULATED_missing_terms_note__.md')
                 if args.terms_not_bound else None)
        with make_server(args.port, workspace=str(workspace), terms=terms) as server:
            if not args.terms_not_bound:
                verify_seeded(server.service)
            else:
                tr = server.service.interest_trace('sim-trace-repay', server.service.instance_id)
                assert tr['totals']['status'] == 'NOT_BOUND', tr['totals']
            print(json.dumps({
                'url': f'http://127.0.0.1:{server.server_port}',
                'port': server.server_port,
                'label': 'SIMULATED',
                'terms_not_bound': args.terms_not_bound,
            }), flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
