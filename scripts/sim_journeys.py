#!/usr/bin/env python3
"""Seeded, deterministic SIMULATED journeys T03-sim through T06-sim, N1-sim through N5-sim and C1-sim.

All ten journeys are scripts of fixed operation ids against a real ``capital.server`` on
127.0.0.1. They are Capital-local simulations. They are not the T03-T06 rungs of the
acceptance ladder, claim no qualification, move no funds, and call no provider.

T03-sim: the zero-exception full lifecycle of one advance in process (default pinned
FSM): offer, approve, bind_settlement, draw, advance_day accrual under the ACT/365
memo ledger, a full F04 repay of the outstanding principal, and close. Interest stays
a memo (interest_payments.status NONE_YET): these journeys deliberately use direct
F04 repay, so no overlay payment is posted and unpaid interest keeps close_ready false.

T04-sim: the auditor evidence chain on a ``python3 -m capital.server --workspace``
subprocess. The seeded demo book is replayed over HTTP and its state_digest is checked
against the seeded-demo pin, an auditor role is bound through POST /api/session, the
organizer advances the clock, and the auditor reads the overlay, the risk rollup, the
terms portfolio and the reconciliation (all MATCHED), then exports the manifest to a
file. ``python3 -m capital.verify FILE`` rechecks the manifest and
``python3 -m capital.verify --workspace DIR`` audits the live workspace read-only; both
run as subprocesses. The auditor token can neither advance the clock nor post a command.

T05-sim: partial allocation of the shared open face by two advances, ticks, a repay, a
partial refund on the settlement book mid-repay (the pinned refusal REFUND_OBLIGATION_OPEN
with B5 REQUESTER distribution, shown beside the shadow refund split), a
margin call, a cure, an acceleration, late cash quoted and repaid by a human, a close, and a
DEFAULT_ELIGIBLE proposal that a human turns into a default. Capital has no HTTP route for
settlement events, so the refund is replayed on the disposable in-process book out of
band. That step is labelled SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT. Margin rules fire only
on such a disposable book, which is why T05-sim runs in process and not on a --workspace
subprocess.

T06-sim: a ``python3 -m capital.server --workspace`` subprocess is killed with SIGKILL and
restarted on the same directory. A lost response is fenced (UNKNOWN is never retried), the
stale instance gets SESSION_CHANGED, receipts are restored, and nothing is replayed. An
agent EXECUTE attempt is refused and a human executes the agent's proposal, citing
proposal_id on the receipt.

N1-sim: disposable margin call, inclusive uncured deadline, acceleration and human-facing
DEFAULT_ELIGIBLE proposal, with no F04 default. N2-sim: agent proposal, human citation
into a simulated repayment, and auditor offline evidence-chain verification. N names
are Capital-local, not upstream T-rung semantics.

N3-sim: interest-only payment, final principal-bearing payment, advisory CLEAR, explicit
close, file-workspace restart and complete offline evidence chain. N4-sim: human default,
bounded recovery, write-off at the adopted boundary and late recovery without F04 revival
or interest beyond the stop day. N4's disposable settlement book is not persisted; its
exported cut describes the reopened immutable READ_ONLY_FIXTURE context. Both use
independent integer/Fraction arithmetic and bounded duplicate/conflict probes.

N5-sim: two disposable changing ScenarioReplaySource books exercise slice recourse
before advance recovery and the reverse, retaining holder service after resolution.
HTTP receipts, entries, stale quotes, source overruns and agent refusals prove
shared-source conservation. No persistence is claimed for changing fixture sources.

C1-sim: fork a single disposable refund and recorded margin call at the inclusive
deadline. Compare the quoted minimum, one KRW less and payment after acceleration.
The quote is local and read-only. Organizer commands use the loopback API.

Each journey's step list is pinned by digest in tests/golden/journey_t03_sim.json,
journey_t04_sim.json, journey_t05_sim.json, journey_t06_sim.json, journey_n1_sim.json,
journey_n2_sim.json, journey_n3_sim.json, journey_n4_sim.json, journey_n5_sim.json
and journey_c1_sim.json. A mismatch or a
missing golden exits 1 unless --update-golden is passed. The golden carries no
instance id, token, port, path, or timestamp.

Output ends with ``SIM_JOURNEYS {json}`` and ``sim journeys ok SIMULATED ...``.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import http.client
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from capital import cure_quote, margin
from capital.agent_lane import ACTIVE_GENERATION, ACTIVE_GRANT_ID
from capital.producer import PinnedFsmProducer
from capital.server import make_server

SEED = 'CAPITAL-SIM-JOURNEYS-V1'
LABEL = 'SIMULATED'
GOLDEN_DIR = ROOT / 'tests' / 'golden'
GOLDEN_FILES = {
    'T03-sim': 'journey_t03_sim.json', 'T04-sim': 'journey_t04_sim.json',
    'T05-sim': 'journey_t05_sim.json', 'T06-sim': 'journey_t06_sim.json',
    'N1-sim': 'journey_n1_sim.json', 'N2-sim': 'journey_n2_sim.json',
    'N3-sim': 'journey_n3_sim.json', 'N4-sim': 'journey_n4_sim.json',
    'N5-sim': 'journey_n5_sim.json', 'C1-sim': 'journey_c1_sim.json',
}
JOURNEY_IDS = tuple(GOLDEN_FILES)
OUT_OF_BAND = 'SIMULATED_OUT_OF_BAND_SETTLEMENT_EVENT'
LISTEN_TIMEOUT = 20.0
REQUEST_TIMEOUT = 5
# Fixture units on the pinned open face, never a product limit, fee or allocation.
T03_AMOUNT = 30_000
T04_TICK_DAYS = 10
T05_A, T05_B = 48_000, 20_000
T05_B_REPAY = 5_000
T05_LATE_CASH = 5_000
VOLATILE_KEYS = frozenset({
    'instance_id', 'created_at', 'saved_at', 'timestamp', 'timestamps',
    'local_token', 'saved_by_instance', 'port', 'path', 'pid',
})


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_demo = _load('seed_demo')
diff_paths = seed_demo.diff_paths
render = seed_demo.render


class JourneyError(Exception):
    pass


class FenceError(JourneyError):
    """A write was attempted while an earlier write has no known outcome."""


class Fence:
    """Client-side UNKNOWN fence. No write leaves the process while an outcome is unresolved."""

    def __init__(self):
        self.unresolved = {}

    def hold(self, operation_id):
        self.unresolved[operation_id] = 'UNKNOWN'

    def resolve(self, operation_id):
        self.unresolved.pop(operation_id, None)

    def guard(self):
        if self.unresolved:
            raise FenceError('UNKNOWN outcome: ' + ','.join(sorted(self.unresolved)))


class Client:
    """Loopback http.client with no retry. The log holds every request that left the process."""

    def __init__(self, port):
        self.port = port
        self.fence = Fence()
        self.log = []

    def _connection(self):
        return http.client.HTTPConnection('127.0.0.1', self.port, timeout=REQUEST_TIMEOUT)

    @staticmethod
    def _operation_id(body):
        if type(body) is dict and type(body.get('operation_id')) is str:
            return body['operation_id']
        return None

    def request(self, method, path, body=None, token=None):
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        if token is not None:
            headers['X-Capital-Token'] = token
        if method == 'POST':
            self.fence.guard()
        self.log.append((method, path.split('?', 1)[0], self._operation_id(body)))
        connection = self._connection()
        try:
            connection.request(method, path, body=payload, headers=headers)
            response = connection.getresponse()
            data = json.loads(response.read().decode())
            return response.status, data
        finally:
            connection.close()

    def send_lost(self, path, body, token):
        """POST and discard the response. The outcome is UNKNOWN until looked up."""
        operation_id = self._operation_id(body)
        self.fence.guard()
        self.fence.hold(operation_id)
        self.log.append(('POST', path, operation_id))
        connection = self._connection()
        try:
            connection.request('POST', path, body=json.dumps(body).encode(), headers={
                'Content-Type': 'application/json', 'X-Capital-Token': token})
        finally:
            connection.close()

    def posted_operation_ids(self):
        return [operation_id for method, _path, operation_id in self.log
                if method == 'POST' and operation_id is not None]


class Journey:
    """Ordered step records. A step whose actual value differs from its expectation raises."""

    def __init__(self, journey_id):
        self.id = journey_id
        self.steps = []

    def step(self, name, kind, actual, expect, **facts):
        if actual != expect:
            raise JourneyError(f'{self.id} step {len(self.steps) + 1} {name}: {actual!r} != {expect!r}')
        record = {'n': len(self.steps) + 1, 'name': name, 'kind': kind, 'status': actual, 'expect': expect}
        if facts:
            record['facts'] = facts
        self.steps.append(record)

    def result(self):
        body = {
            'journey': self.id,
            'label': LABEL,
            'seed': SEED,
            'funds_executed': False,
            'integrated': False,
            'qualification_claimed': False,
            'steps': self.steps,
            'step_count': len(self.steps),
        }
        body['digest'] = hashlib.sha256(
            json.dumps(self.steps, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        body = json.loads(json.dumps(body))
        _reject_volatile(body)
        return body


def _reject_volatile(value, path='$'):
    if type(value) is dict:
        for key, item in value.items():
            if key in VOLATILE_KEYS:
                raise JourneyError(f'volatile key {path}.{key}')
            _reject_volatile(item, path + '.' + key)
    elif type(value) is list:
        for index, item in enumerate(value):
            _reject_volatile(item, f'{path}[{index}]')


class Session:
    """One organizer-bound client against one server instance."""

    def __init__(self, port):
        self.client = Client(port)
        self.state = None
        self.instance_id = None
        self.token = None
        self.refresh()

    def refresh(self):
        status, state = self.client.request('GET', '/api/state')
        if status != 200:
            raise JourneyError(f'state {status}')
        self.state = state
        self.instance_id = state['instance_id']
        self.token = state['local_token']
        return state

    def get(self, path):
        return self.client.request('GET', path, token=self.token)

    def command(self, op, advance, key, instance=None, proposal_id=None, token=None, **args):
        body = {'instance_id': instance or self.instance_id, 'operation_id': key, 'op': op,
                'advance_id': advance, 'args': args}
        if proposal_id is not None:
            body['proposal_id'] = proposal_id
        return self.client.request('POST', '/api/commands', body, token or self.token)

    def tick(self, key, start, end):
        return self.client.request('POST', '/api/overlay/commands', {
            'instance_id': self.instance_id, 'operation_id': key, 'op': 'advance_day',
            'from_sim_day': start, 'to_sim_day': end, 'reason': 'SIM_JOURNEY'}, self.token)

    def operation(self, operation_id, instance=None):
        return self.get(f'/api/operations/{operation_id}?instance_id={instance or self.instance_id}')

    def overlay(self):
        status, body = self.get('/api/overlay')
        if status != 200:
            raise JourneyError(f'overlay {status}')
        return body

    def advance_row(self, advance_id):
        return next(row for row in self.overlay()['advances'] if row['advance_id'] == advance_id)


def _outcome(response):
    status, body = response
    return (status, body.get('outcome'), body.get('error'))


def _drive(journey, session, label, op, advance, key, **args):
    """A command that must be ACCEPTED."""
    response = session.command(op, advance, key, **args)
    journey.step(label, 'HTTP', _outcome(response), (200, 'ACCEPTED', None), op=op, advance_id=advance)
    return response[1]


def _tick(journey, session, key, start, end, label=None):
    status, body = session.tick(key, start, end)
    journey.step(label or f'advance_day {start}->{end}', 'HTTP', (status, body.get('outcome')), (200, 'APPLIED'),
                 sim_day=end)
    return body


# ----------------------------------------------------------------------- T03-sim

def run_t03():
    """Zero-exception lifecycle: offer -> approve -> bind -> draw -> accrue -> repay -> close."""
    journey = Journey('T03-sim')
    advance = 'sim-t03-a'
    with _InProcessServer(PinnedFsmProducer()) as port:
        session = Session(port)
        journey.step('organizer session on an in-process server', 'PROCESS',
                     (session.state['workspace']['kind'], session.state['funds_executed']),
                     ('MEMORY', False), label=LABEL)
        _drive(journey, session, f'offer {advance}', 'offer', advance, 't03-offer',
               fixture_id='sim-committed', amount=T03_AMOUNT)
        _drive(journey, session, f'approve {advance}', 'approve', advance, 't03-approve')
        _drive(journey, session, f'bind_settlement {advance}', 'bind_settlement', advance, 't03-bind')
        _drive(journey, session, f'draw {advance}', 'draw', advance, 't03-draw')
        row = session.advance_row(advance)
        journey.step('the advance is DRAWN from sim_day 0', 'HTTP',
                     (row['phase'], row['principal_outstanding_krw'], row['draw_day'],
                      row['accrued_through_sim_day'], row['interest_due_krw']),
                     ('DRAWN', T03_AMOUNT, 0, 0, 0),
                     tier=row['tier'], maturity_day=row['maturity_day'],
                     contract_bps=row['contract_bps'], margin_state=row['margin']['state'])
        status, receipt = session.operation('t03-draw')
        journey.step('the draw receipt is queryable by operation id', 'HTTP',
                     (status, receipt['outcome'], receipt['transport_duplicate']),
                     (200, 'ACCEPTED', False))

        _tick(journey, session, 't03-tick-1', 0, 15)
        row = session.advance_row(advance)
        journey.step('ACT/365 memo interest accrues through sim_day 15', 'HTTP',
                     (row['phase'], row['accrued_through_sim_day'], row['interest_due_krw'] > 0,
                      row['default_interest_due_krw'], row['close_ready']),
                     ('DRAWN', 15, True, 0, False),
                     interest_due_krw=row['interest_due_krw'],
                     cumulative_exact_contract=row['cumulative_exact_contract'],
                     carried_remainder_contract=row['carried_remainder_contract'])
        _tick(journey, session, 't03-tick-2', 15, 30)
        accrued_15 = row['interest_due_krw']
        row = session.advance_row(advance)
        journey.step('ACT/365 memo interest accrues through sim_day 30', 'HTTP',
                     (row['accrued_through_sim_day'], row['interest_due_krw'] > accrued_15,
                      row['default_interest_due_krw'], row['close_ready']),
                     (30, True, 0, False),
                     interest_due_krw=row['interest_due_krw'],
                     cumulative_exact_contract=row['cumulative_exact_contract'],
                     carried_remainder_contract=row['carried_remainder_contract'])

        status, recon = session.get('/api/reconciliation')
        journey.step('reconciliation is clean including the overlay fold check', 'HTTP',
                     (status, recon['status'], sorted({check['status'] for check in recon['checks']})),
                     (200, 'MATCHED', ['MATCHED']),
                     checks=[check['id'] for check in recon['checks']])
        status, risk = session.get('/api/risk')
        journey.step('the risk rollup is bound and reconciles to the projection', 'HTTP',
                     (status, risk['status'], risk['reconciliation']['matched'],
                      risk['totals']['outstanding_krw']),
                     (200, 'BOUND', True, T03_AMOUNT),
                     risk_digest=risk['risk_digest'], sim_day=risk['sim_day'])

        cash = row['principal_outstanding_krw'] + row['interest_due_krw'] + row['default_interest_due_krw']
        status, quote = session.get(
            f'/api/terms/{advance}/allocation?instance_id={session.instance_id}&as_of_day=30&cash={cash}')
        journey.step('the full-repayment allocation quote', 'HTTP',
                     (status, quote['allocation']['status'], quote['close_ready']),
                     (200, 'BOUND', True), cash=cash, tier=quote['tier'],
                     order=quote['allocation']['order'],
                     to_interest=quote['allocation']['to_interest'],
                     to_principal=quote['allocation']['to_principal'],
                     fsm_repay=quote['fsm_repay'])
        _drive(journey, session, 'repay the outstanding principal in full', 'repay', advance,
               't03-repay', amount=row['principal_outstanding_krw'], sequence=1)
        row = session.advance_row(advance)
        journey.step('principal is zero; the unpaid interest memo keeps it not close-ready', 'HTTP',
                     (row['phase'], row['principal_outstanding_krw'], row['close_ready'],
                      session.overlay()['interest_payments']['status']),
                     ('DRAWN', 0, False, 'NONE_YET'),
                     interest_due_krw=row['interest_due_krw'])
        _drive(journey, session, f'close {advance}', 'close', advance, 't03-close')
        state = session.refresh()
        journey.step('the advance is CLOSED', 'HTTP',
                     {c['advance_id']: c['phase'] for c in state['cases']}, {advance: 'CLOSED'})

        receipt = _tick(journey, session, 't03-tick-3', 30, 45, 'advance_day 30->45 after close')
        row = session.advance_row(advance)
        journey.step('no interest accrues after close', 'HTTP',
                     (receipt['postings'], row['accrued_through_sim_day'], row['phase']),
                     ([], 30, 'CLOSED'), interest_due_krw=row['interest_due_krw'])
        state = session.refresh()
        overlay = session.overlay()
        status, risk = session.get('/api/risk')
        journey.step('final phases and digests', 'HTTP',
                     {c['advance_id']: c['phase'] for c in state['cases']}, {advance: 'CLOSED'},
                     sim_day=overlay['sim_day'], overlay_state_digest=overlay['overlay_state_digest'],
                     interest_payments=overlay['interest_payments']['status'],
                     risk_digest=risk['risk_digest'], state_digest=state['state_digest'],
                     operation_count=state['operation_count'], funds_executed=state['funds_executed'])
        _audit_no_replay(journey, session.client.posted_operation_ids())
    return journey.result()


# ----------------------------------------------------------------------- T05-sim

class _InProcessServer:
    def __init__(self, producer, workspace=None):
        self.server = make_server(0, producer=producer, workspace=workspace)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self.server.server_port

    def __exit__(self, *_):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()


def _margin_facts(row):
    margin_row = row['margin']
    return {
        'advance_id': row['advance_id'],
        'principal_outstanding_krw': row['principal_outstanding_krw'],
        'margin_state': margin_row['state'],
        'base_krw': margin_row['base_krw'],
        'cure_deadline': margin_row['cure_deadline'],
        'default_eligible_day': margin_row['default_eligible_day'],
        'interest_rebased': margin_row['interest_rebased'],
    }


def _reserved_by_claim(statement):
    """reserved_open per claim. Advances on one claim share that figure, so it is never summed per advance."""
    for category in statement.get('categories', []):
        if category.get('id') == 'reserved':
            claims = {}
            for row in category['rows']:
                if claims.setdefault(row['claim_id'], row['reserved_open']) != row['reserved_open']:
                    raise JourneyError('reserved_open differs between advances of one claim')
            return claims
    raise JourneyError('statement has no reserved category')


def _audit_no_replay(journey, posted):
    journey.step('no operation id was posted twice', 'AUDIT', len(posted) == len(set(posted)), True,
                 posted=len(posted))


def run_t05():
    journey = Journey('T05-sim')
    source = margin.ScenarioReplaySource()
    with _InProcessServer(PinnedFsmProducer(fixtures=source)) as port:
        session = Session(port)
        a, b = 'sim-a', 'sim-b'

        # Partial allocation: two advances reserve part of the organizer line.
        for advance, amount, prefix in ((a, T05_A, 'a'), (b, T05_B, 'b')):
            _drive(journey, session, f'offer {advance}', 'offer', advance, f'{prefix}-offer',
                   fixture_id='sim-committed', amount=amount)
            _drive(journey, session, f'approve {advance}', 'approve', advance, f'{prefix}-approve')
            _drive(journey, session, f'bind_settlement {advance}', 'bind_settlement', advance, f'{prefix}-bind')
            _drive(journey, session, f'draw {advance}', 'draw', advance, f'{prefix}-draw')
        status, statement = session.get('/api/statement')
        reserved = _reserved_by_claim(statement)
        line = next(item for item in session.state['fixtures']['sim-committed']['claim']['obligations']
                    if item['payee'] == 'organizer')['face']
        journey.step('partial allocation reserved on the organizer line', 'HTTP',
                     (status, sorted(reserved), reserved['sim-committed'] < line),
                     (200, ['sim-committed'], True),
                     advances={a: T05_A, b: T05_B}, reserved_open_on_claim=reserved['sim-committed'],
                     organizer_line_face=line, unreserved_remainder=line - reserved['sim-committed'])
        _tick(journey, session, 't-1', 0, 2)
        journey.step('no margin call before the refund', 'HTTP',
                     [session.advance_row(x)['margin']['state'] for x in (a, b)], ['WITHIN_BASE', 'WITHIN_BASE'])

        # Repay mid-journey.
        _drive(journey, session, 'repay sim-b', 'repay', b, 'b-repay-1', amount=T05_B_REPAY, sequence=1)

        # Settlement event: partial refund on the disposable book, out of band.
        refund_outcomes = source.replay_refund_before_distribution('sim-committed')
        assert len(refund_outcomes) == 2 and all(item['matched'] for item in refund_outcomes)
        # B5 distribution is exercised on a second disposable book so the margin path
        # observes the pre-distribution refund cut.
        outcomes = margin.ScenarioReplaySource().replay('sim-committed', 'partial-before')
        journey.step(
            'partial refund before allocation replayed on the disposable settlement book', 'SETTLEMENT_EVENT',
            [(item['op'], item['error'], item['matched']) for item in outcomes],
            [('observe_settlement_statement', None, True), ('bind_refund', None, True),
             ('apply_distribution', None, True)],
            label=OUT_OF_BAND, scope='DISPOSABLE_BOOK_ONLY',
            allocation_scope='SEPARATE_DISPOSABLE_BOOK')

        # The pinned refusal beside the shadow split.
        refused = session.command('offer', 'sim-c', 'c-offer', fixture_id='sim-committed', amount=1_000)
        journey.step('pinned refusal while the refund obligation is open', 'HTTP', _outcome(refused),
                     (200, 'REJECTED', 'REFUND_OBLIGATION_OPEN'), advance_id='sim-c')
        status, shadow = session.get('/api/policy/shadow')
        item = next(row for row in shadow['items'] if row['item'] == 'refund_bearer')
        journey.step(
            'shadow refund split beside the pinned refusal', 'HTTP',
            (status, item['pinned']['status'], item['shadow']['status'], shadow['applied_to_fsm']),
            (200, 'UNSUPPORTED_BY_PINNED_FSM', 'SHADOW_COMPUTED', False),
            label=shadow['mode'], provenance=shadow['provenance'],
            vector='frozen partial-after input, not the live book', policy_adopted=shadow['policy_adopted'],
            per_class=[{'reason_class': entry['refunds'][0]['reason_class'],
                        'lines': entry['cumulative']['lines'],
                        'reconciliation': entry['cumulative']['reconciliation']}
                       for entry in item['shadow']['per_class']])
        journey.step('breach awaits a tick after the refund; sim-b stays within the base', 'HTTP',
                     [session.advance_row(x)['margin']['state'] for x in (a, b)],
                     ['BREACH_AWAITING_TICK', 'WITHIN_BASE'])

        # Margin call.
        _tick(journey, session, 't-2', 2, 3, 'advance_day 2->3 margin call')
        called = session.advance_row(a)
        journey.step('sim-a is called', 'HTTP', (called['margin']['state'], session.advance_row(b)['margin']['state']),
                     ('CALLED', 'WITHIN_BASE'), **_margin_facts(called))
        deadline = called['margin']['cure_deadline']

        # No cure. The deadline day is inclusive; one day later the advance accelerates.
        _tick(journey, session, 't-3', 3, deadline, f'advance_day 3->{deadline} deadline inclusive')
        journey.step('the deadline day is still inside the window', 'HTTP',
                     session.advance_row(a)['margin']['state'], 'CALLED')
        _tick(journey, session, 't-4', deadline, deadline + 1, 'advance_day deadline->deadline+1 acceleration')
        accelerated = session.advance_row(a)
        journey.step('sim-a accelerated; interest is re-based (CAPITAL_DEFAULT_RECOVERY.md §4.10)', 'HTTP', accelerated['margin']['state'],
                     'ACCELERATED', interest_basis='REBASED', **_margin_facts(accelerated))
        eligible_day = accelerated['margin']['default_eligible_day']

        # Late cash after acceleration. The allocation endpoint refuses once the refund has lowered the
        # base (tier NOT_APPLICABLE), so the split is the overlay's adopted order applied to memo dues.
        status, quote = session.get(
            f'/api/terms/{a}/allocation?instance_id={session.instance_id}&as_of_day={deadline + 1}'
            f'&cash={T05_LATE_CASH}')
        journey.step('the allocation quote is not applicable after the refund', 'HTTP',
                     (status, quote['tier'], quote['allocation']['status']), (200, 'NOT_APPLICABLE', 'NOT_APPLICABLE'),
                     cash=T05_LATE_CASH)
        dues = session.advance_row(a)
        interest = dues['interest_due_krw'] + dues['default_interest_due_krw']
        late_principal = T05_LATE_CASH - interest
        journey.step('late cash splits interest first; interest payments stay NONE_YET', 'HTTP',
                     (late_principal > 0, session.overlay()['interest_payments']['status']), (True, 'NONE_YET'),
                     cash=T05_LATE_CASH, order=dues['allocation']['order'],
                     interest_due_krw=dues['interest_due_krw'],
                     default_interest_due_krw=dues['default_interest_due_krw'], principal_share_krw=late_principal)
        _drive(journey, session, 'human repay of the late-cash principal share', 'repay', a, 'a-repay-late',
               amount=late_principal, sequence=1)
        later = session.advance_row(a)
        journey.step('acceleration is not reversed by late cash', 'HTTP', later['margin']['state'],
                     'ACCELERATED', principal_outstanding_krw=later['principal_outstanding_krw'])

        # Repay sim-b to zero and close it.
        remaining = session.advance_row(b)['principal_outstanding_krw']
        _drive(journey, session, 'repay sim-b to zero', 'repay', b, 'b-repay-final', amount=remaining, sequence=2)
        closing = session.advance_row(b)
        journey.step('interest payments are not recorded, so the overlay is not close-ready', 'HTTP',
                     (closing['close_ready'], session.overlay()['interest_payments']['status']),
                     (False, 'NONE_YET'))
        _drive(journey, session, 'human close sim-b', 'close', b, 'b-close')

        # Default-eligible proposal, then a human default.
        _tick(journey, session, 't-5', deadline + 1, eligible_day,
              f'advance_day to the default-eligible day {eligible_day}')
        block = session.overlay()['margin']
        journey.step('one DEFAULT_ELIGIBLE proposal; the FSM default is not called', 'HTTP',
                     (len(block['proposals']), block['proposals'][0]['proposal_kind'],
                      block['f04_default_called'], block['proposal_only']),
                     (1, 'DEFAULT_ELIGIBLE', False, True), default_eligible_day=eligible_day)
        journey.step('the advance is still DRAWN before a human acts', 'HTTP', session.advance_row(a)['phase'],
                     'DRAWN')
        _drive(journey, session, 'human default sim-a', 'default', a, 'a-default')
        state = session.refresh()
        journey.step('final phases', 'HTTP', {c['advance_id']: c['phase'] for c in state['cases']},
                     {a: 'DEFAULTED', b: 'CLOSED'}, state_digest=state['state_digest'],
                     operation_count=state['operation_count'], funds_executed=state['funds_executed'])
        _audit_no_replay(journey, session.client.posted_operation_ids())
    return journey.result()


# ----------------------------------------------------------------------- T06-sim

class ServerProcess:
    """``python3 -m capital.server --port 0 --workspace DIR`` on loopback. Killed with SIGKILL."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.process = None

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, '-m', 'capital.server', '--port', '0', '--workspace', os.fspath(self.workspace)],
            cwd=os.fspath(ROOT), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        deadline = time.monotonic() + LISTEN_TIMEOUT
        pattern = re.compile(r'^KIX Capital simulation: http://127\.0\.0\.1:(\d+)$')
        while time.monotonic() < deadline:
            line = self.process.stdout.readline()
            if not line:
                break
            match = pattern.match(line.strip())
            if match:
                return int(match.group(1))
        self.kill()
        raise JourneyError('server did not report a listening port')

    def kill(self):
        process, self.process = self.process, None
        if process is None:
            return None
        if process.poll() is None:
            process.send_signal(signal.SIGKILL)
        code = process.wait(timeout=10)
        if process.stdout is not None:
            process.stdout.close()
        return code


def _agent_body(**extra):
    body = {'grant_id': ACTIVE_GRANT_ID, 'generation': ACTIVE_GENERATION, 'now': 10}
    body.update(extra)
    return body


def _wait_known(session, operation_id):
    """Look an operation up by id. Polls reads only; a write is never re-sent."""
    deadline = time.monotonic() + REQUEST_TIMEOUT
    while True:
        status, body = session.operation(operation_id)
        if body.get('outcome') != 'UNKNOWN' or time.monotonic() > deadline:
            return status, body
        time.sleep(0.05)


def _lookup(session, operation_id):
    status, body = session.operation(operation_id)
    if status != 200 or body.get('outcome') not in ('ACCEPTED', 'REJECTED'):
        raise JourneyError(f'lookup {operation_id}: {status} {body.get("outcome")}')
    return body


def _command_total(counters):
    total = 0
    for value in counters.values() if type(counters) is dict else ():
        if type(value) is int:
            total += value
        elif type(value) is dict:
            total += _command_total(value)
    return total


def run_t06():
    journey = Journey('T06-sim')
    advance = 'sim-t06-a'
    with tempfile.TemporaryDirectory(prefix='capital-sim-t06-') as tmp:
        server = ServerProcess(Path(tmp))
        try:
            session = Session(server.start())
            client = session.client
            old_instance, old_token = session.instance_id, session.token
            journey.step('organizer session on a --workspace server', 'PROCESS',
                         (session.state['workspace']['kind'], session.state['funds_executed']),
                         ('LOCAL_FILE_WORKSPACE', False), label=LABEL)
            status, agent = client.request('POST', '/api/session', {'role': 'agent'}, session.token)
            journey.step('agent role bound', 'HTTP', (status, agent.get('role'), agent.get('agent_grant')),
                         (200, 'agent', 'NOT_BOUND'))
            agent_token = agent['local_token']

            for op, key, args in (('offer', 'o-offer', {'fixture_id': 'sim-committed', 'amount': 20_000}),
                                  ('approve', 'o-approve', {}), ('bind_settlement', 'o-bind', {}),
                                  ('draw', 'o-draw', {})):
                _drive(journey, session, f'{op} {advance}', op, advance, key, **args)
            _tick(journey, session, 'o-tick-1', 0, 5)

            # Agent: query, propose, and an EXECUTE attempt that is refused.
            status, grant = client.request('POST', '/api/agent/query_grant', _agent_body(), agent_token)
            journey.step('agent queries its grant', 'HTTP',
                         (status, grant['grant']['phase'], grant['workspace_mutated']), (200, 'ACTIVE', False),
                         authority=grant['grant']['authority'])
            proposal = _agent_body(proposal_id='sim-t06-proposal', surface='capital:repay', amount=10_000,
                                   kind='PROPOSE')
            status, proposed = client.request('POST', '/api/agent/propose_action', proposal, agent_token)
            journey.step('agent proposes a repay', 'HTTP',
                         (status, proposed['proposal']['phase'], proposed['proposal']['effects_executed']),
                         (200, 'HUMAN_PENDING', False))
            before = session.refresh()
            frozen = (before['state_digest'], before['operation_count'])
            status, refused = client.request('POST', '/api/agent/execute', _agent_body(kind='EXECUTE'), agent_token)
            journey.step('agent EXECUTE is refused', 'HTTP', (status, refused.get('error')),
                         (403, 'EXECUTE_AUTHORITY_DISABLED'))
            execute = _agent_body(proposal_id='sim-t06-exec', surface='capital:repay', amount=10_000, kind='EXECUTE')
            status, refused = client.request('POST', '/api/agent/propose_action', execute, agent_token)
            journey.step('agent propose_action with kind EXECUTE is refused', 'HTTP',
                         (status, refused.get('error')), (403, 'EXECUTE_AUTHORITY_DISABLED'))
            status, denied = session.command('repay', advance, 'x-agent-repay', token=agent_token,
                                             amount=10_000, sequence=1)
            journey.step('the agent token cannot submit a command', 'HTTP', (status, denied.get('error')),
                         (403, 'ROLE_FORBIDDEN'))
            after = session.refresh()
            journey.step('refused agent calls changed nothing', 'HTTP',
                         (after['state_digest'], after['operation_count']), frozen,
                         state_digest=after['state_digest'], operation_count=after['operation_count'])

            # A human executes the proposal and cites it.
            status, receipt = session.command('repay', advance, 'h-repay-proposal',
                                              proposal_id='sim-t06-proposal', amount=10_000, sequence=1)
            journey.step('a human executes the proposal with proposal_id on the receipt', 'HTTP',
                         (status, receipt.get('outcome'), receipt.get('proposal_id'), receipt.get('role'),
                          receipt.get('funds_executed')),
                         (200, 'ACCEPTED', 'sim-t06-proposal', 'organizer', False))
            status, memo = client.request('POST', '/api/agent/propose_action', proposal, agent_token)
            journey.step('the proposal is still a pending memo that executed no effect itself', 'HTTP',
                         (status, memo['duplicate'], memo['proposal']['phase'], memo['proposal']['effects_executed']),
                         (200, True, 'HUMAN_PENDING', False))

            # Lost response and UNKNOWN fencing.
            lost = {'instance_id': session.instance_id, 'operation_id': 'h-repay-lost', 'op': 'repay',
                    'advance_id': advance, 'args': {'amount': 4_000, 'sequence': 2}}
            client.send_lost('/api/commands', lost, session.token)
            fenced = 'SENT'
            try:
                session.command('repay', advance, 'h-repay-blocked', amount=1, sequence=3)
            except FenceError:
                fenced = 'FENCED_NO_NETWORK_CALL'
            journey.step('a write while an outcome is UNKNOWN never leaves the process', 'FENCE', fenced,
                         'FENCED_NO_NETWORK_CALL', held=sorted(client.fence.unresolved))
            status, known = _wait_known(session, 'h-repay-lost')
            client.fence.resolve('h-repay-lost')
            journey.step('lookup by operation id finds the lost response', 'HTTP',
                         (status, known.get('outcome'), known.get('transport_duplicate')),
                         (200, 'ACCEPTED', False))
            status, unknown = session.operation('h-never-sent')
            journey.step('a never-sent operation id is UNKNOWN and not authorized for retry', 'HTTP',
                         (status, unknown.get('outcome'), unknown.get('retry_authorized')), (200, 'UNKNOWN', False))

            # State to compare across the kill.
            pre = session.refresh()
            pre_overlay = session.overlay()
            pre_receipts = {key: _lookup(session, key) for key in
                            ('o-offer', 'o-draw', 'h-repay-proposal', 'h-repay-lost')}
            journey.step('state recorded before the kill', 'HTTP', pre['workspace']['status'], 'ACTIVE',
                         state_digest=pre['state_digest'], operation_count=pre['operation_count'],
                         overlay_state_digest=pre_overlay['overlay_state_digest'], sim_day=pre_overlay['sim_day'])
            posted = client.posted_operation_ids()

            # Kill and restart on the same workspace.
            journey.step('server killed with SIGKILL', 'PROCESS', server.kill(), -signal.SIGKILL)
            restarted = Session(server.start())
            journey.step('server restarted on the same workspace', 'PROCESS',
                         (restarted.state['workspace']['status'], restarted.instance_id != old_instance),
                         ('ACTIVE', True), workspace_kind=restarted.state['workspace']['kind'])
            status, body = restarted.client.request('POST', '/api/commands', {
                'instance_id': old_instance, 'operation_id': 'h-after-restart-old-token', 'op': 'repay',
                'advance_id': advance, 'args': {'amount': 1, 'sequence': 3}}, old_token)
            journey.step('the stale token is refused', 'HTTP', (status, body.get('error')),
                         (403, 'LOCAL_TOKEN_REQUIRED'))
            status, body = restarted.command('repay', advance, 'h-after-restart-stale-instance',
                                             instance=old_instance, amount=1, sequence=3)
            journey.step('the stale instance gets SESSION_CHANGED', 'HTTP', (status, body.get('error')),
                         (409, 'SESSION_CHANGED'))
            status, body = restarted.operation('h-repay-lost', instance=old_instance)
            journey.step('a lookup under the old instance gets SESSION_CHANGED', 'HTTP',
                         (status, body.get('error')), (409, 'SESSION_CHANGED'))

            # Receipts restored, nothing replayed.
            post = restarted.state
            post_overlay = restarted.overlay()
            journey.step('digests and counts survive the restart unchanged', 'HTTP',
                         (post['state_digest'], post['operation_count'], post_overlay['overlay_state_digest']),
                         (pre['state_digest'], pre['operation_count'], pre_overlay['overlay_state_digest']),
                         state_digest=post['state_digest'], operation_count=post['operation_count'])
            restored = {key: _lookup(restarted, key) for key in pre_receipts}
            journey.step('receipts are restored unchanged, with the original instance id', 'HTTP',
                         (restored == pre_receipts, all(r['instance_id'] == old_instance for r in restored.values())),
                         (True, True), operations=sorted(restored),
                         outcomes={key: restored[key]['outcome'] for key in sorted(restored)},
                         proposal_id=restored['h-repay-proposal'].get('proposal_id'))
            status, metrics = restarted.get('/api/metrics')
            journey.step('the new process executed no command at startup', 'HTTP',
                         (status, _command_total(metrics['counters']['commands'])), (200, 0))
            status, body = restarted.command('repay', advance, 'h-after-restart-cites-old-proposal',
                                             proposal_id='sim-t06-proposal', amount=10_000, sequence=3)
            journey.step('proposals are process memory: the old citation is unknown after restart', 'HTTP',
                         (status, body.get('error')), (404, 'UNKNOWN_PROPOSAL'))
            status, recon = restarted.get('/api/reconciliation')
            journey.step('reconciliation checks match after the restart', 'HTTP',
                         (status, sorted({check['status'] for check in recon['checks']})), (200, ['MATCHED']),
                         checks=len(recon['checks']))

            # Continue on the new instance.
            case = next(c for c in restarted.refresh()['cases'] if c['advance_id'] == advance)
            _drive(journey, restarted, 'repay the remainder on the new instance', 'repay', advance, 'h-repay-rest',
                   amount=case['outstanding_exposure'], sequence=3)
            _drive(journey, restarted, 'human close on the new instance', 'close', advance, 'h-close')
            final = restarted.refresh()
            journey.step('final phase', 'HTTP', {c['advance_id']: c['phase'] for c in final['cases']},
                         {advance: 'CLOSED'}, state_digest=final['state_digest'],
                         operation_count=final['operation_count'], funds_executed=final['funds_executed'])
            posted = posted + restarted.client.posted_operation_ids()
            _audit_no_replay(journey, posted)
        finally:
            server.kill()
    return journey.result()


# ----------------------------------------------------------------------- T04-sim

def _verify_report(argv):
    """Run ``python3 -m capital.verify`` and parse its one-line JSON report."""
    proc = subprocess.run(
        [sys.executable, '-m', 'capital.verify', *argv], cwd=os.fspath(ROOT),
        capture_output=True, text=True, timeout=LISTEN_TIMEOUT)
    try:
        return proc.returncode, json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise JourneyError(f'capital.verify {argv}: {exc}: {proc.stdout!r} {proc.stderr!r}') from exc


def _demo_pin():
    """The seeded-demo state_digest the T04 book is checked against."""
    try:
        pin = json.loads((GOLDEN_DIR / 'demo.json').read_text(encoding='utf-8')).get('state_digest')
    except (OSError, json.JSONDecodeError) as exc:
        raise JourneyError(f'seeded-demo pin unreadable: {exc}') from exc
    if type(pin) is not str:
        raise JourneyError('seeded-demo pin has no state_digest')
    return pin


def run_t04():
    """The auditor path: seeded book, manifest export + offline verify, workspace audit, recon."""
    journey = Journey('T04-sim')
    with tempfile.TemporaryDirectory(prefix='capital-sim-t04-') as tmp:
        workspace = Path(tmp) / 'workspace'
        workspace.mkdir()
        server = ServerProcess(workspace)
        try:
            session = Session(server.start())
            client = session.client
            journey.step('organizer session on a --workspace server', 'PROCESS',
                         (session.state['workspace']['kind'], session.state['funds_executed']),
                         ('LOCAL_FILE_WORKSPACE', False), label=LABEL)
            for operation_id, op, advance, args, outcome, error in seed_demo.STEPS:
                response = session.command(op, advance, operation_id, **args)
                journey.step(f'seed {op} {advance}', 'HTTP', _outcome(response),
                             (200, outcome, error), op=op, advance_id=advance)
            state = session.refresh()
            journey.step('the seeded book matches the seeded-demo state_digest pin', 'HTTP',
                         state['state_digest'], _demo_pin(),
                         cases=len(state['cases']), operation_count=state['operation_count'])

            status, auditor = client.request('POST', '/api/session', {'role': 'auditor'}, session.token)
            journey.step('auditor role bound through the organizer session', 'HTTP',
                         (status, auditor.get('role'), auditor.get('identity'),
                          auditor.get('authentication'), auditor.get('agent_grant')),
                         (200, 'auditor', 'NOT_BOUND', 'NOT_BOUND', 'NOT_BOUND'),
                         mode=auditor.get('mode'), role_provenance=auditor.get('role_provenance'))
            auditor_token = auditor['local_token']
            auditor_get = lambda path: client.request('GET', path, token=auditor_token)

            status, refused = client.request('POST', '/api/overlay/commands', {
                'instance_id': session.instance_id, 'operation_id': 't04-auditor-tick',
                'op': 'advance_day', 'from_sim_day': 0, 'to_sim_day': T04_TICK_DAYS,
                'reason': 'SIM_JOURNEY'}, auditor_token)
            journey.step('the auditor token cannot advance the clock', 'HTTP',
                         (status, refused.get('error')), (403, 'ROLE_FORBIDDEN'))
            _tick(journey, session, 't04-tick-1', 0, T04_TICK_DAYS)

            status, overlay = auditor_get('/api/overlay')
            journey.step('auditor reads the overlay after the organizer tick', 'HTTP',
                         (status, overlay['sim_day'], overlay['status'], overlay['export']),
                         (200, T04_TICK_DAYS, 'BOUND', 'INCLUDED_IN_MANIFEST_V3'),
                         overlay_state_digest=overlay['overlay_state_digest'],
                         advances=len(overlay['advances']),
                         interest_payments=overlay['interest_payments']['status'])
            status, risk = auditor_get('/api/risk')
            journey.step('auditor reads the risk rollup', 'HTTP',
                         (status, risk['status'], risk['reconciliation']['matched']),
                         (200, 'BOUND', True), risk_digest=risk['risk_digest'],
                         outstanding_krw=risk['totals']['outstanding_krw'],
                         advances_open=risk['totals']['advances_open'])
            status, portfolio = auditor_get(
                f'/api/terms/portfolio?instance_id={session.instance_id}&as_of_day={T04_TICK_DAYS}')
            journey.step('auditor reads the terms portfolio rollup', 'HTTP',
                         (status, portfolio['status']), (200, 'BOUND'),
                         rows=len(portfolio['rows']), evaluated=portfolio['totals']['evaluated'],
                         interest_krw=portfolio['totals']['interest_krw'])
            status, recon = auditor_get('/api/reconciliation')
            journey.step('auditor reconciliation: every check MATCHED', 'HTTP',
                         (status, recon['status'], sorted({check['status'] for check in recon['checks']})),
                         (200, 'MATCHED', ['MATCHED']),
                         checks=[check['id'] for check in recon['checks']])

            status, manifest = auditor_get('/api/export/manifest')
            journey.step('auditor exports the V3 manifest', 'HTTP',
                         (status, manifest['format'], manifest['status'],
                          manifest['signature']['alg'], manifest['signature']['status']),
                         (200, 'KIX_CAPITAL_EXPORT_MANIFEST_V3', 'COMPLETE', 'UNSIGNED', 'NOT_BOUND'),
                         sections=sorted(manifest['sections']),
                         content_digest=manifest['content_digest'],
                         stage7_authenticated_export=manifest['stage7_authenticated_export'])
            manifest_path = Path(tmp) / 'manifest.json'
            manifest_path.write_bytes(
                json.dumps(manifest, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode())
            code, report = _verify_report([os.fspath(manifest_path)])
            journey.step('capital.verify rechecks the exported manifest offline', 'VERIFY',
                         (code, report['ok'], report['format'], report['content_digest'],
                          report['signature'], report['stage7_authenticated_export']),
                         (0, True, 'KIX_CAPITAL_EXPORT_MANIFEST_V3', 'MATCHED', 'NOT_BOUND', False),
                         sections=report['sections'])
            code, report = _verify_report(['--workspace', os.fspath(workspace)])
            journey.step('capital.verify --workspace audits the live file read-only', 'VERIFY',
                         (code, report['ok'], report['mode'], report['recon_status'],
                          report['writes'], report['funds_executed'], report['lock_taken']),
                         (0, True, 'OFFLINE_WORKSPACE_AUDIT', 'MATCHED', False, False, False),
                         checks=report['checks'], entry_count=report['entry_count'],
                         receipt_count=report['receipt_count'], state_digest=report['state_digest'],
                         durable=report['durable'],
                         stage5_durable_transactions=report['stage5_durable_transactions'])

            status, denied = session.command('repay', 'sim-unbound', 't04-auditor-repay',
                                             token=auditor_token, amount=1, sequence=1)
            journey.step('the auditor token cannot submit a command', 'HTTP',
                         (status, denied.get('error')), (403, 'ROLE_FORBIDDEN'))
            status, observer = client.request('POST', '/api/session', {'role': 'observer'}, session.token)
            status, denied = client.request('GET', '/api/export/manifest', token=observer['local_token'])
            journey.step('the observer token cannot export the manifest', 'HTTP',
                         (status, denied.get('error')), (403, 'ROLE_FORBIDDEN'))

            state = session.refresh()
            overlay = session.overlay()
            status, risk = session.get('/api/risk')
            journey.step('final phases and digests', 'HTTP',
                         {c['advance_id']: c['phase'] for c in state['cases']},
                         {row[0]: row[1] for row in seed_demo.EXPECTED},
                         sim_day=overlay['sim_day'],
                         overlay_state_digest=overlay['overlay_state_digest'],
                         risk_digest=risk['risk_digest'], state_digest=state['state_digest'],
                         operation_count=state['operation_count'],
                         funds_executed=state['funds_executed'])
            _audit_no_replay(journey, client.posted_operation_ids())
        finally:
            server.kill()
    return journey.result()


def run_n1():
    journey = Journey('N1-sim')
    source = margin.ScenarioReplaySource()
    producer = PinnedFsmProducer(fixtures=source)
    advance = 'sim-n1-a'
    with _InProcessServer(producer) as port:
        session = Session(port)
        for op, args in (('offer', {'fixture_id': 'sim-committed', 'amount': T05_A}),
                         ('approve', {}), ('bind_settlement', {}), ('draw', {})):
            _drive(journey, session, op, op, advance, f'sim-n1-{op.replace("_", "-")}', **args)
        refund_outcomes = source.replay_refund_before_distribution('sim-committed')
        assert len(refund_outcomes) == 2 and all(item['matched'] for item in refund_outcomes)
        # B5 distribution is exercised on a second disposable book so the margin path
        # observes the pre-distribution refund cut.
        outcomes = margin.ScenarioReplaySource().replay('sim-committed', 'partial-before')
        journey.step('partial refund on disposable book', 'SETTLEMENT_EVENT',
                     [(item['op'], item['error'], item['matched']) for item in outcomes],
                     [('observe_settlement_statement', None, True), ('bind_refund', None, True),
                      ('apply_distribution', None, True)],
                     label=OUT_OF_BAND, scope='DISPOSABLE_BOOK_ONLY',
                     allocation_scope='SEPARATE_DISPOSABLE_BOOK')
        _tick(journey, session, 'sim-n1-call', 0, 1)
        called = session.advance_row(advance)
        journey.step('call-fire', 'HTTP', called['margin']['state'], 'CALLED', **_margin_facts(called))
        deadline = called['margin']['cure_deadline']
        _tick(journey, session, 'sim-n1-deadline', 1, deadline)
        journey.step('inclusive cure deadline without cure', 'HTTP',
                     session.advance_row(advance)['margin']['state'], 'CALLED', cure_deadline=deadline)
        _tick(journey, session, 'sim-n1-accelerate', deadline, deadline + 1)
        accelerated = session.advance_row(advance)
        journey.step('uncured expiry accelerates', 'HTTP', accelerated['margin']['state'],
                     'ACCELERATED', **_margin_facts(accelerated))
        eligible = accelerated['margin']['default_eligible_day']
        _tick(journey, session, 'sim-n1-eligible', deadline + 1, eligible)
        block = session.overlay()['margin']
        journey.step('margin journal sequence', 'AUDIT', [event['record'] for event in block['events']],
                     ['MARGIN_CALL', 'MARGIN_ACCELERATION', 'DEFAULT_ELIGIBLE_PROPOSAL'],
                     events=block['events'])
        proposal = block['proposals'][0]
        journey.step('one human-facing DEFAULT_ELIGIBLE proposal', 'AUDIT',
                     (len(block['proposals']), proposal['proposal_kind'], proposal['authority'],
                      block['f04_default_called'], block['proposal_only']),
                     (1, 'DEFAULT_ELIGIBLE', 'HUMAN_OPERATOR_DECISION', False, True))
        journal = producer.export_journal()
        journey.step('F04 default never journalled; case remains DRAWN', 'AUDIT',
                     (session.advance_row(advance)['phase'], len(journal)), ('DRAWN', 4),
                     f04_default_called=False)
        _audit_no_replay(journey, session.client.posted_operation_ids())
    return journey.result()


def run_n2():
    journey = Journey('N2-sim')
    advance, proposal_id, operation_id = 'sim-n2-a', 'sim-n2-proposal', 'sim-n2-repay'
    with tempfile.TemporaryDirectory(prefix='capital-sim-n2-') as tmp:
        server = ServerProcess(Path(tmp))
        try:
            session = Session(server.start())
            client = session.client
            for op, args in (('offer', {'fixture_id': 'sim-committed', 'amount': 20_000}),
                             ('approve', {}), ('bind_settlement', {}), ('draw', {})):
                _drive(journey, session, op, op, advance, f'sim-n2-{op.replace("_", "-")}', **args)
            tokens = {}
            for role in ('agent', 'auditor'):
                status, bound = client.request('POST', '/api/session', {'role': role}, session.token)
                journey.step(f'{role} role bound', 'HTTP',
                             (status, bound['role'], bound['authentication']), (200, role, 'NOT_BOUND'))
                tokens[role] = bound['local_token']
            before = session.refresh()
            proposal = _agent_body(proposal_id=proposal_id, surface='capital:repay', amount=10_000, kind='PROPOSE')
            status, proposed = client.request('POST', '/api/agent/propose_action', proposal, tokens['agent'])
            journey.step('agent proposes; HUMAN_PENDING only', 'HTTP',
                         (status, proposed['proposal']['phase'], proposed['proposal']['effects_executed']),
                         (200, 'HUMAN_PENDING', False))
            after = session.refresh()
            journey.step('proposal does not mutate F04', 'AUDIT',
                         (after['state_digest'], after['operation_count']),
                         (before['state_digest'], before['operation_count']))
            status, receipt = session.command('repay', advance, operation_id, proposal_id=proposal_id,
                                              amount=10_000, sequence=1)
            journey.step('organizer command cites the proposal', 'HTTP',
                         (status, receipt['outcome'], receipt['role'], receipt['proposal_id'],
                          receipt['effects_executed'], receipt['funds_executed']),
                         (200, 'ACCEPTED', 'organizer', proposal_id, False, False))
            journey.step('human command applies simulated repayment', 'HTTP',
                         session.advance_row(advance)['principal_outstanding_krw'], 10_000)
            status, memo = client.request('POST', '/api/agent/propose_action', proposal, tokens['agent'])
            journey.step('memo stays HUMAN_PENDING after citation', 'HTTP',
                         (status, memo['duplicate'], memo['proposal']['phase'], memo['proposal']['effects_executed']),
                         (200, True, 'HUMAN_PENDING', False))
            auditor_get = lambda path: client.request('GET', path, token=tokens['auditor'])
            status, found = auditor_get(f'/api/operations/{operation_id}?instance_id={session.instance_id}')
            journey.step('auditor retrieves original citation-bearing receipt', 'AUDIT',
                         (status, found == receipt), (200, True))
            status, recon = auditor_get('/api/reconciliation')
            journey.step('auditor reconciliation MATCHED', 'AUDIT',
                         (status, recon['status'], sorted({c['status'] for c in recon['checks']})),
                         (200, 'MATCHED', ['MATCHED']))
            status, manifest = auditor_get('/api/export/manifest')
            sections = manifest['sections']
            receipts = sections['receipts']['body']['receipts']
            entries = sections['journal']['body']['entries']
            journey.step('auditor correlates receipt to accepted journal entry', 'AUDIT',
                         (status, len([entry for entry in entries if entry.get('idempotency_key') == operation_id]) == 1,
                          receipts[operation_id]['receipt'] == receipt),
                         (200, True, True))
            manifest_path = Path(tmp) / 'manifest.json'
            manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
            code, report = _verify_report([os.fspath(manifest_path)])
            journey.step('offline manifest evidence-chain verification', 'VERIFY',
                         (code, report['ok'], report['content_digest'], report['signature']),
                         (0, True, 'MATCHED', 'NOT_BOUND'))
            code, report = _verify_report(['--workspace', tmp])
            journey.step('offline workspace evidence-chain verification', 'VERIFY',
                         (code, report['ok'], report['recon_status'], report['writes'], report['funds_executed']),
                         (0, True, 'MATCHED', False, False))
            sections['receipts']['body']['receipts'][operation_id]['receipt']['proposal_id'] = 'tampered'
            manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
            code, report = _verify_report([os.fspath(manifest_path)])
            journey.step('tampered citation fails offline verification', 'VERIFY',
                         (code != 0, report['ok']), (True, False))
            _audit_no_replay(journey, client.posted_operation_ids())
        finally:
            server.kill()
    return journey.result()


# ---------------------------------------------------------------- N3/N4 servicing

def _adopted(note, name):
    from capital.terms import read_decision_block
    entry = read_decision_block(ROOT / 'docs' / 'decisions' / note)['entries'][name]
    if entry['status'] != 'ADOPTED':
        raise JourneyError(f'decision not adopted: {note}:{name}')
    return entry['value']


def _servicing_terms():
    rate = _adopted('CAPITAL_FINANCIAL_TERMS.md', 'interest_rate')
    term = _adopted('CAPITAL_FINANCIAL_TERMS.md', 'term')
    loss = _adopted('CAPITAL_FINANCIAL_TERMS.md', 'default_loss_treatment')
    if rate['repayment_allocation_order'] != ['DEFAULT_INTEREST', 'INTEREST', 'PRINCIPAL']:
        raise JourneyError('adopted allocation order changed')
    bps = next(t['all_in_bps_annual'] for t in rate['tiers'] if t['id'] == 'T1_COMMIT_OBSERVED')
    return bps, bps + rate['default_interest_add_bps_annual'], term, loss


def _exact(principal_days, bps):
    # Independent oracle: no production accrual, allocation, or recovery fold helpers.
    from fractions import Fraction
    return Fraction(principal_days * bps, 10000 * 365)


def _seed_servicing(journey, session, advance, prefix, *, amount=T03_AMOUNT):
    for op, args in (('offer', {'fixture_id': 'sim-committed', 'amount': amount}),
                     ('approve', {}), ('bind_settlement', {}), ('draw', {})):
        _drive(journey, session, op, op, advance, f'{prefix}-{op.replace("_", "-")}', **args)


def _posting(session, op, key, advance, day, **args):
    return {'operation_id': key, 'op': op, 'advance_ref': advance, 'at_sim_day': day, **args}


def _send_posting(session, body):
    return session.client.request('POST', '/api/overlay/commands',
                                  {'instance_id': session.instance_id, **body}, session.token)


def _post(journey, session, body, **expected):
    status, receipt = _send_posting(session, body)
    journey.step(body['operation_id'], 'HTTP', (status, receipt.get('outcome')), (200, 'APPLIED'))
    for field, value in expected.items():
        journey.step(f'{body["operation_id"]} {field}', 'AUDIT', receipt[field], value)
    return receipt


def _economic_snapshot(session):
    status, manifest = session.get('/api/export/manifest')
    if status != 200:
        raise JourneyError('manifest unavailable')
    sections = manifest['sections']
    return {'state_digest': session.refresh()['state_digest'],
            'overlay_state_digest': session.overlay()['overlay_state_digest'],
            'journal': sections['journal']['body']['entries'],
            'overlay_journal': sections['overlay']['body']['journal']}


def _snapshot_facts(snapshot):
    return {k: snapshot[k] for k in ('state_digest', 'overlay_state_digest')} | {
        'journal_count': len(snapshot['journal']), 'overlay_entry_count': len(snapshot['overlay_journal'])}


def _receipt_core(receipt):
    # Lookup omits transport-only fields; replay reports the current overlay digest.
    return {k: v for k, v in receipt.items() if k not in
            ('transport_duplicate', 'overlay_state_digest', 'retry_authorized', 'instance_id')}


def _restart_postings(journey, session, server, postings):
    before = _economic_snapshot(session)
    recorded = {b['operation_id']: session.get('/api/overlay?operation_id=' + b['operation_id'])[1]['operation']
                for b, _ in postings}
    linked = {r['f04']['operation_id']: _lookup(session, r['f04']['operation_id'])
              for _, r in postings if r.get('f04')}
    server.kill()
    session = Session(server.start())
    journey.step('restart preserves both digests and original journals', 'AUDIT',
                 _economic_snapshot(session) == before, True, **_snapshot_facts(before))
    for body, original in postings:
        status, found = session.get('/api/overlay?operation_id=' + body['operation_id'])
        found = found['operation']
        # Compare the complete recorded projection; transport envelopes use the new session.
        journey.step(body['operation_id'] + ' original receipt survives', 'AUDIT',
                     (status, found == recorded[body['operation_id']]), (200, True),
                     operation_id=body['operation_id'], entry_no=found.get('entry_no'), entry_id=found.get('entry', {}).get('entry_id'))
        status, duplicate = _send_posting(session, body)
        journey.step(body['operation_id'] + ' bounded duplicate receipt', 'AUDIT',
                     (status, duplicate['transport_duplicate'], _receipt_core(duplicate)),
                     (200, True, _receipt_core(original)))
        changed = dict(body)
        if 'amount_krw' in changed:
            changed['amount_krw'] += 1
        else:
            changed['setoff_declined_reason'] = 'SIMULATED_CONFLICTING_IDENTITY'
        status, refused = _send_posting(session, changed)
        journey.step(body['operation_id'] + ' conflicting identity refused', 'HTTP',
                     (status, refused.get('error')), (409, 'IDEMPOTENCY_CONFLICT'))
    for key, receipt in linked.items():
        journey.step('linked F04 receipt survives ' + key, 'AUDIT', _lookup(session, key) == receipt, True)
    journey.step('duplicate and conflict probes have no second economic effect', 'AUDIT',
                 _economic_snapshot(session) == before, True, **_snapshot_facts(before),
                 duplicate_probes=len(postings), conflict_probes=len(postings))
    return session


def _servicing_evidence(journey, session, workspace):
    from capital.store import canonical_bytes
    status, manifest = session.get('/api/export/manifest')
    recovery_view = session.overlay()['recovery']
    reserve_absorbed = sum(row['absorbed_krw'] for entry in recovery_view['entries']
                           for row in entry.get('waterfall_trace', []) if row['step'] == 'LOSS_RESERVE')
    journey.step('reserve remains zero and NOT_BOUND', 'AUDIT',
                 (recovery_view['reserve_binding'], reserve_absorbed), ('NOT_BOUND', 0))
    journey.step('V3 export in reopened READ_ONLY_FIXTURE context', 'AUDIT',
                 (status, manifest['format'], session.overlay()['margin']['source']),
                 (200, 'KIX_CAPITAL_EXPORT_MANIFEST_V3', 'READ_ONLY_FIXTURE'),
                 settlement_book_persisted=False, source_cut='NOT_BOUND', reserve_binding='NOT_BOUND',
                 loss_reserve_absorbed_krw=0)
    with tempfile.TemporaryDirectory(prefix='capital-servicing-evidence-') as tmp:
        root = Path(tmp)
        manifest_path = root / 'manifest.json'
        manifest_path.write_bytes(canonical_bytes(manifest))
        code, report = _verify_report([str(manifest_path)])
        journey.step('offline V3 manifest verification', 'VERIFY',
                     (code, report['ok'], report['signature']), (0, True, 'NOT_BOUND'))
        code, report = _verify_report(['--workspace', str(workspace)])
        journey.step('offline workspace audit', 'VERIFY',
                     (code, report['ok'], report['recon_status'], report['writes']),
                     (0, True, 'MATCHED', False))
        pages_dir = root / 'pages'
        pages_dir.mkdir()
        pages, rows, cursor = [], [], None
        # Bounded traversal must reach the terminal page, never a selected-page sample.
        for index in range(100):
            query = f'/api/export/facts?instance_id={session.instance_id}&limit=3'
            if cursor is not None:
                query += '&after=' + cursor
            status, page = session.get(query)
            if status != 200:
                raise JourneyError(f'facts: {status} {page}')
            pages.append(page)
            rows.extend(page['rows'])
            (pages_dir / f'page-{index:04d}.json').write_bytes(canonical_bytes(page))
            cursor = page['next_cursor']
            if cursor is None:
                break
        else:
            raise JourneyError('facts page bound exceeded')
        cut = pages[0]['cut']
        sections = manifest['sections']
        journey.step('complete facts chain equals manifest journals and both digests', 'AUDIT',
                     (all(p['cut'] == cut for p in pages),
                      [r['seq'] for r in rows] == list(range(len(rows))),
                      [r['entry'] for r in rows if r['source'] == 'JOURNAL'] == sections['journal']['body']['entries'],
                      [r['entry'] for r in rows if r['source'] == 'OVERLAY'] == sections['overlay']['body']['journal'],
                      cut['state_digest'] == session.refresh()['state_digest'],
                      cut['overlay_state_digest'] == session.overlay()['overlay_state_digest']),
                     (True, True, True, True, True, True), pages=len(pages), rows=len(rows),
                     cut_id=cut['cut_id'], state_digest=cut['state_digest'],
                     overlay_state_digest=cut['overlay_state_digest'])
        code, report = _verify_report(['--facts', str(pages_dir)])
        journey.step('offline complete facts verification', 'VERIFY', (code, report['ok']), (0, True))
        last = pages_dir / f'page-{len(pages)-1:04d}.json'
        saved = last.read_bytes()
        last.unlink()
        code, report = _verify_report(['--facts', str(pages_dir)])
        journey.step('truncated facts chain fails', 'VERIFY', (code != 0, report['ok']), (True, False))
        last.write_bytes(saved)
        first = pages_dir / 'page-0000.json'
        tampered = json.loads(first.read_bytes())
        tampered['rows'][0]['entry']['op'] = 'tampered'
        first.write_bytes(canonical_bytes(tampered))
        code, report = _verify_report(['--facts', str(pages_dir)])
        journey.step('tampered facts chain fails', 'VERIFY', (code != 0, report['ok']), (True, False))
        manifest['sections']['overlay']['body']['journal'][0]['sim_day'] += 1
        manifest_path.write_bytes(canonical_bytes(manifest))
        code, report = _verify_report([str(manifest_path)])
        journey.step('tampered manifest fails', 'VERIFY', (code != 0, report['ok']), (True, False))


def run_n3():
    journey = Journey('N3-sim')
    advance = 'sim-n3-a'
    bps, _, _, _ = _servicing_terms()
    due15, due30 = int(_exact(T03_AMOUNT * 15, bps)), int(_exact(T03_AMOUNT * 30, bps))
    with tempfile.TemporaryDirectory(prefix='capital-sim-n3-') as tmp:
        server = ServerProcess(Path(tmp))
        try:
            session = Session(server.start())
            _seed_servicing(journey, session, advance, 'n3')
            _tick(journey, session, 'n3-day15', 0, 15)
            before = _economic_snapshot(session)
            first = _posting(session, 'post_repayment', 'n3-interest', advance, 15, amount_krw=due15)
            r1 = _post(journey, session, first, allocation={
                'default_interest_krw': 0, 'interest_krw': due15, 'principal_krw': 0, 'unapplied_after_krw': 0})
            after = _economic_snapshot(session)
            journey.step('interest-only payment leaves F04 unchanged', 'AUDIT',
                         (after['state_digest'], after['journal'], r1['f04']),
                         (before['state_digest'], before['journal'], None))
            _tick(journey, session, 'n3-day30', 15, 30)
            row = session.advance_row(advance)
            journey.step('independent cumulative interest and carry', 'AUDIT',
                         (row['interest_due_krw'], row['cumulative_exact_contract'], row['carried_remainder_contract']),
                         (due30 - due15, str(_exact(T03_AMOUNT * 30, bps)),
                          str(_exact(T03_AMOUNT * 30, bps) - due30)))
            final = _posting(session, 'post_repayment', 'n3-final', advance, 30,
                             amount_krw=T03_AMOUNT + due30 - due15)
            r2 = _post(journey, session, final, allocation={
                'default_interest_krw': 0, 'interest_krw': due30-due15,
                'principal_krw': T03_AMOUNT, 'unapplied_after_krw': 0})
            row = session.advance_row(advance)
            journey.step('advisory CLEAR precedes explicit close', 'AUDIT',
                         (r2['close_gate']['status'], row['phase'], row['close_ready'],
                          row['principal_outstanding_krw'], row['interest_due_krw'], row['default_interest_due_krw'],
                          len(_economic_snapshot(session)['journal']) - len(before['journal'])),
                         ('CLEAR', 'DRAWN', True, 0, 0, 0, 1))
            _drive(journey, session, 'explicit close', 'close', advance, 'n3-close')
            tick = _tick(journey, session, 'n3-after-close', 30, 45)
            journey.step('closed advance accrues nothing', 'AUDIT',
                         (session.advance_row(advance)['phase'], tick['postings']), ('CLOSED', []))
            session = _restart_postings(journey, session, server, [(first, r1), (final, r2)])
            _servicing_evidence(journey, session, Path(tmp))
        finally:
            server.kill()
    return journey.result()


def run_n4():
    journey = Journey('N4-sim')
    advance = 'sim-n4-a'
    bps, default_bps, term, loss = _servicing_terms()
    maturity = term['standard_term_days']
    default_day = maturity + term['grace_days_after_maturity'] + 1
    recover_day = default_day + 10
    stop = default_day + loss['writeoff_days_after_default']
    interest = int(_exact(T03_AMOUNT * maturity, bps))
    default_exact = _exact(T03_AMOUNT * (recover_day - maturity), default_bps)
    default_due = int(default_exact)
    recovered, late_cash = 5000, 1000  # Synthetic fixture cash, never financial terms.
    principal = T03_AMOUNT - (recovered - interest - default_due)
    stopped_exact = default_exact + _exact(principal * (stop - recover_day), default_bps)
    unpaid = int(stopped_exact) - default_due
    source = margin.ScenarioReplaySource()
    with tempfile.TemporaryDirectory(prefix='capital-sim-n4-') as tmp:
        # The disposable settlement book is deliberately not persisted or used for facts export.
        local = _InProcessServer(PinnedFsmProducer(fixtures=source), workspace=Path(tmp))
        postings = []
        with local as port:
            session = Session(port)
            _seed_servicing(journey, session, advance, 'n4')
            _tick(journey, session, 'n4-default-day', 0, default_day)
            _drive(journey, session, 'human records default', 'default', advance, 'n4-default')
            terminal = _economic_snapshot(session)
            outcomes = _load('seed_overlay_recovery').distribute(source, 'sim-committed')
            journey.step('synthetic distribution on disposable settlement book', 'SETTLEMENT_EVENT',
                         all(x['matched'] for x in outcomes), True, label=OUT_OF_BAND,
                         scope='DISPOSABLE_BOOK_ONLY')
            _tick(journey, session, 'n4-recovery-day', default_day, recover_day)

            def recovery_body(key, day, amount):
                row = next(r for r in session.overlay()['recovery']['advances'] if r['advance_id'] == advance)
                q = next(q for q in row['quotes'] if q['source_ref']['claim_id'] == 'sim-committed')
                return _posting(session, 'post_recovery', key, advance, day, amount_krw=amount,
                                source_ref=q['source_ref'], quote_ref=q['quote_ref'])

            before = _economic_snapshot(session)
            status, refused = _send_posting(session, recovery_body('n4-oversized', recover_day,
                                            T03_AMOUNT + interest + default_due + 1))
            journey.step('oversized recovery refused with no effect', 'HTTP',
                         (status, refused.get('error'), _economic_snapshot(session) == before),
                         (409, 'RECOVERY_EXCEEDS_CLAIM', True))
            body = recovery_body('n4-recovery', recover_day, recovered)
            receipt = _post(journey, session, body)
            journey.step('independent bounded recovery allocation', 'AUDIT', receipt['entry']['allocation'],
                         {'default_interest_krw': default_due, 'interest_krw': interest,
                          'principal_krw': T03_AMOUNT - principal})
            postings.append((body, receipt))
            _tick(journey, session, 'n4-before-boundary', recover_day, stop - 1)
            before = _economic_snapshot(session)
            status, refused = _send_posting(session, _posting(session, 'post_writeoff', 'n4-early', advance, stop-1))
            journey.step('writeoff one day early refused with no effect', 'HTTP',
                         (status, refused.get('error'), _economic_snapshot(session) == before),
                         (409, 'WRITEOFF_NOT_ELIGIBLE', True))
            _tick(journey, session, 'n4-boundary', stop - 1, stop)
            row = session.advance_row(advance)
            journey.step('independent interest at decided stop day', 'AUDIT',
                         (row['cumulative_exact_default'], row['default_interest_due_krw']),
                         (str(stopped_exact), unpaid), default_sim_day=default_day, stop_day=stop,
                         remaining_principal_krw=principal)
            body = _posting(session, 'post_writeoff', 'n4-writeoff', advance, stop,
                            setoff_declined_reason='SIMULATED_OPERATOR_DECLINES_REMAINING_SETOFF')
            receipt = _post(journey, session, body)
            entry = receipt['entry']
            journey.step('explicit writeoff at eligibility boundary; reserve NOT_BOUND', 'AUDIT',
                         (entry['writeoff_effective_sim_day'], entry['writeoff_principal_krw'],
                          entry['accrued_interest_reversed_krw'], entry['suspended_interest_released_krw'],
                          entry['residual_claim_krw'], entry['reserve_binding'], entry['waterfall_trace'][2]),
                         (stop, principal, 0, unpaid, principal + unpaid, 'NOT_BOUND',
                          {'step': 'LOSS_RESERVE', 'status': 'NOT_BOUND', 'absorbed_krw': 0}))
            postings.append((body, receipt))
            _tick(journey, session, 'n4-late-day', stop, stop + 1)
            body = recovery_body('n4-late', stop+1, late_cash)
            receipt = _post(journey, session, body)
            journey.step('late recovery reduces residual without allocation', 'AUDIT',
                         (receipt['entry']['phase'], receipt['entry']['residual_claim_krw'],
                          'allocation' in receipt['entry']),
                         ('POST_WRITEOFF', principal + unpaid - late_cash, False))
            postings.append((body, receipt))
            tick = _tick(journey, session, 'n4-after-stop', stop+1, stop+10)
            row = session.advance_row(advance)
            state = session.refresh()
            case = next(c for c in state['cases'] if c['advance_id'] == advance)
            journey.step('no F04 revival or interest beyond stop day', 'AUDIT',
                         (case['phase'], case['note_status'], row['accrued_through_sim_day'],
                          row['cumulative_exact_default'], tick['postings'], state['state_digest'],
                          _economic_snapshot(session)['journal'] == terminal['journal']),
                         ('DEFAULTED', 'NOTED', stop, str(stopped_exact), [],
                          terminal['state_digest'], True))
            before_handoff = _economic_snapshot(session)
        server = ServerProcess(Path(tmp))
        try:
            session = Session(server.start())
            journey.step('immutable fixture handoff preserves economic witnesses', 'AUDIT',
                         _economic_snapshot(session) == before_handoff, True,
                         **_snapshot_facts(before_handoff), settlement_book_persisted=False)
            session = _restart_postings(journey, session, server, postings)
            _servicing_evidence(journey, session, Path(tmp))
        finally:
            server.kill()
    return journey.result()


# ------------------------------------------------------------------------ N5-sim

def _n5_get(session, path):
    status, body = session.get(path)
    if status != 200:
        raise JourneyError(f'N5 read {path}: {status} {body}')
    return body


def _n5_manifest(session):
    return {k: v['body'] for k, v in _n5_get(session, '/api/export/manifest')['sections'].items()}


def _n5_snapshot(session):
    """HTTP evidence only; exclude process identity when pinning the snapshot digest."""
    manifest = _n5_manifest(session)
    state = session.refresh()
    ov = session.overlay()
    return {'journal': manifest['journal']['entries'],
            'receipts': manifest['receipts']['receipts'],
            'overlay': manifest.get('overlay', {}).get('journal', []),
            'reservations': _reserved_by_claim(manifest['statement']),
            'fixtures_digest': manifest['fixtures']['fixtures_digest'],
            'state_digest': state['state_digest'], 'operation_count': state['operation_count'],
            'overlay_state_digest': ov['overlay_state_digest']}


def _n5_digest(value):
    def stable(v):
        if type(v) is dict:
            return {k: stable(x) for k, x in v.items() if k not in VOLATILE_KEYS}
        if type(v) is list:
            return [stable(x) for x in v]
        return v
    return hashlib.sha256(json.dumps(stable(value), sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _n5_post(session, op, key, token=None, **fields):
    return session.client.request('POST', '/api/overlay/commands', {
        'instance_id': session.instance_id, 'operation_id': key, 'op': op,
        'at_sim_day': 0, 'approvals': [{'approver_label': 'sim-human-a'},
                                    {'approver_label': 'sim-human-b'}], **fields}, token or session.token)


def _n5_applied(journey, session, op, key, **fields):
    status, receipt = _n5_post(session, op, key, **fields)
    journey.step(key + ' applied', 'HTTP', (status, receipt.get('outcome')), (200, 'APPLIED'), op=op)
    original = _n5_get(session, '/api/overlay?operation_id=' + key)['operation']
    entries = _n5_manifest(session)['overlay']['journal']
    entry = next(e for e in entries if e['overlay_id'] == key)
    command = entry['payload']['command']
    from capital.shadow import FALSE_FLAGS
    # Recovery lookup keeps its SIMULATED label; the POST adds the common overlay label.
    journey.step(key + ' original receipt and entry correlate', 'AUDIT',
                 ({k: v for k, v in original.items() if k != 'label'}
                  == {k: v for k, v in receipt.items() if k in original and k != 'label'}, original['entry'] == entry['payload'],
                  all(command[k] == v for k, v in fields.items()),
                  all(receipt[k] is False for k in FALSE_FLAGS if k in receipt)
                  and receipt['funds_executed'] is False and receipt['f04_journal_written'] is False,
                  receipt.get('application', 'RECORDED_POSTING'), receipt['transport_duplicate']),
                 (True, True, True, True,
                  'RECORDED_POSTING' if op == 'post_recovery' else 'SHADOW_NOT_APPLIED', False),
                 entry_id=entry['overlay_id'], entry_kind=entry['kind'],
                 entry_digest=_n5_digest(entry), funds_executed=receipt['funds_executed'],
                 false_flags={k: receipt[k] for k in (*FALSE_FLAGS, 'economic_finality_claimed',
                                                     'executionAuthorized') if k in receipt})
    return receipt


def _n5_refused(journey, session, op, key, code, status=409, token=None, **fields):
    before = _n5_snapshot(session)
    http, body = _n5_post(session, op, key, token=token, **fields)
    after = _n5_snapshot(session)
    original = _n5_get(session, '/api/overlay?operation_id=' + key)['operation']
    f04_status, f04_receipt = session.operation(key)
    journey.step(key + ' refused without mutation', 'HTTP',
                 (http, body.get('error'), after == before, original['outcome'],
                  f04_status, f04_receipt['outcome'],
                  any(e['overlay_id'] == key for e in after['overlay'])),
                 (status, code, True, 'UNKNOWN', 200, 'UNKNOWN', False),
                 unchanged_digest=_n5_digest(after), checked=list(before), op=op,
                 attempted_amount_krw=fields.get('amount_krw'))


def _n5_slices(session):
    return _n5_get(session, '/api/overlay/slices')


def _n5_register(journey, session, sid, face, claim):
    listing = _n5_get(session, '/api/overlay/slices?quote_claim_id=' + claim
                       + '&quote_payee_label=organizer&expected_days=60')
    q = listing['quote']
    journey.step(sid + ' sizing and cap prerequisites', 'HTTP',
                 (q['status'], q['registry_check']['status'],
                  0 < face <= q['registry_check']['admissible_face_max_krw']),
                 ('SHADOW_COMPUTED', 'ADMISSIBLE', True), face_krw=face,
                 sizing_max_krw=q['shadow_slice_face_max'])
    fields = dict(claim_id=claim, payee_label='organizer', slice_face_krw=face,
                  holder_role='KIX_CAPITAL_LENDER', expected_days=60, quote_ref=q['result_digest'])
    _n5_applied(journey, session, 'register_slice', sid, **fields)
    _n5_applied(journey, session, 'open_slice', sid + '-open', slice_id=sid,
                expected_after_journal_index=_n5_slices(session)['after_journal_index'])
    return fields


def _n5_replay(journey, source, claim, key, op, **args):
    result = source.replay(claim, key, steps=[{'op': op, 'args': args, 'expected_error': None}])
    journey.step(key, 'SETTLEMENT_EVENT', [(r['op'], r['error'], r['matched']) for r in result],
                 [(op, None, True)], label=OUT_OF_BAND, scope='DISPOSABLE_BOOK_ONLY')


def _n5_quotes(session, sid, advance):
    recourse = next(r for r in _n5_slices(session)['slices'] if r['slice_id'] == sid)['quotes']
    recovery = next(r for r in session.overlay()['recovery']['advances'] if r['advance_id'] == advance)['quotes']
    def select(rows):
        return next((q for q in rows if q['source_ref']['claim_id'] == 'demo-delta-mid'
                     and q['source_ref']['payee_label'] == 'organizer'), None)
    return {'recourse': select(recourse), 'recovery': select(recovery)}


def _n5_lane_fields(lane, q, sid, advance, amount):
    return {('slice_id' if lane == 'recourse' else 'advance_ref'): sid if lane == 'recourse' else advance,
            'source_ref': q['source_ref'], 'quote_ref': q['quote_ref'], 'amount_krw': amount}


def _n5_conservation(journey, session, prefix, sid, holder, advance, stage):
    """Calculate cash use from observations/baselines/entries, never availability helpers."""
    manifest = _n5_manifest(session)
    entries = manifest['overlay']['journal']
    claim = manifest['fixtures']['rows']['demo-delta-mid']['claim']
    line = next(l for l in claim['obligations'] if l['payee'] == 'organizer')
    opened = next(e['payload'] for e in entries if e['overlay_id'] == holder + '-open')
    face = next(e['payload']['slice_face_krw'] for e in entries if e['overlay_id'] == holder)
    served = min(face, max(0, line['distributed'] - opened['baseline_distributed_krw']))
    totals = {kind: sum(e['payload']['amount_krw'] for e in entries if e['kind'] == kind
                       and e['payload']['source_ref']['claim_id'] == 'demo-delta-mid'
                       and e['payload']['source_ref']['payee_label'] == 'organizer')
              for kind in ('SLICE_RECOURSE', 'RECOVERY')}
    cash = max(0, line['distributed'] - line['recovery_due'])
    used = served + sum(totals.values())
    available = max(0, cash - used)
    quotes = _n5_quotes(session, sid, advance)
    journey.step(prefix + ' conservation ' + stage, 'AUDIT',
                 (used <= cash, quotes['recourse']['available_krw'] == available,
                  (quotes['recovery']['available_krw'] == available) if available else quotes['recovery'] is None,
                  quotes['recourse']['observed_eligible_krw'] - available == used,
                  (quotes['recovery']['slice_held_krw'] == served) if available else True),
                 (True, True, True, True, True),
                 cash_krw=cash, holder_service_krw=served, accepted_recourse_krw=totals['SLICE_RECOURSE'],
                 accepted_recovery_krw=totals['RECOVERY'], available_krw=available,
                 distributed_krw=line['distributed'], recovery_due_krw=line['recovery_due'])
    return available


def run_n5():
    """Two disposable books prove both consumers share holder-first settlement cash."""
    from capital.slices import COMMANDS, load_policy
    from capital.terms import DecisionNoteTermsPolicy
    threshold = load_policy(DecisionNoteTermsPolicy())['threshold']
    cash, posted = threshold // 5, []
    holder_face = cash // 4
    journey = Journey('N5-sim')
    for first, second in (('recourse', 'recovery'), ('recovery', 'recourse')):
        prefix = 'n5-' + first + '-first'
        sid, holder, advance = prefix + '-slice', prefix + '-holder', 'sim-' + prefix + '-advance'
        source = margin.ScenarioReplaySource()
        with _InProcessServer(PinnedFsmProducer(source)) as port:
            session = Session(port)
            initial = _n5_snapshot(session)
            journey.step(prefix + ' isolated empty book', 'PROCESS',
                         (initial['journal'], initial['overlay'], initial['receipts'],
                          initial['reservations'], session.state['workspace']['kind']),
                         ([], [], {}, {}, 'MEMORY'), label=LABEL, scope='DISPOSABLE_BOOK_ONLY',
                         threshold_krw=threshold, cash_krw=cash, holder_face_krw=holder_face,
                         approvals='UNAUTHENTICATED_SYNTHETIC_LABELS')
            for op in ('offer', 'approve', 'bind_settlement', 'draw'):
                _drive(journey, session, prefix + ' ' + op, op, advance, prefix + '-' + op.replace('_', '-'),
                       **({'fixture_id': 'demo-delta-small', 'amount': cash} if op == 'offer' else {}))
            fields = _n5_register(journey, session, sid, cash, 'demo-delta-small')
            _n5_refused(journey, session, 'register_slice', prefix + '-double-use', 'SLICE_OPEN_EXISTS', **fields)
            claim = 'demo-delta-mid'
            gross = source.view(claim)['claim']['gross']
            _n5_replay(journey, source, claim, prefix + '-held-cash', 'commit_settlement',
                       movement_id=prefix + '-movement', gross=gross, amount=cash, fee=0, tax=0,
                       held=gross-cash, adjustment=0)
            _n5_register(journey, session, holder, holder_face, claim)
            _n5_replay(journey, source, claim, prefix + '-holder-distribution', 'apply_distribution',
                       order=['organizer', 'platform'])
            row = next(r for r in _n5_slices(session)['slices'] if r['slice_id'] == holder)
            journey.step(prefix + ' holder served first', 'HTTP',
                         (row['served_krw'], row['holder_first']), (holder_face, True))
            _n5_applied(journey, session, 'resolve_slice', holder + '-resolve', slice_id=holder,
                        resolution='SERVED_IN_FULL')
            target_gross = source.view('demo-delta-small')['claim']['gross']
            _n5_replay(journey, source, 'demo-delta-small', prefix + '-refund', 'bind_refund',
                       refund_id=prefix + '-refund-event', amount=target_gross,
                       beneficiary_role='demo-buyer', reason='SIMULATED_REFUND')
            row = next(r for r in _n5_slices(session)['slices'] if r['slice_id'] == sid)
            journey.step(prefix + ' refund impairment eligibility', 'HTTP',
                         (row['SLICE_IMPAIRMENT_ELIGIBLE'], row['shortfall_krw']), (True, cash))
            _n5_applied(journey, session, 'impair_slice', prefix + '-impair', slice_id=sid,
                        reason='REFUND_REDUCED_LINE')
            default_key = prefix + '-default'
            default = _drive(journey, session, prefix + ' organizer default', 'default', advance, default_key)
            status, original = session.operation(default_key)
            anchor = next(e for e in _n5_manifest(session)['overlay']['journal'] if e['overlay_id'] == default_key + ':default')
            journey.step(prefix + ' F04 default receipt anchors overlay', 'AUDIT',
                         (status, original == default, anchor['payload']['f04_operation_id']),
                         (200, True, default_key), anchor_id=anchor['overlay_id'])
            # All six slice commands and recovery remain forbidden to the agent.
            status, agent = session.client.request('POST', '/api/session', {'role': 'agent'}, session.token)
            journey.step(prefix + ' agent session', 'HTTP', status, 200)
            for op in (*COMMANDS, 'post_recovery'):
                _n5_refused(journey, session, op, prefix + '-agent-' + op.replace('_', '-'),
                            'RECOVERY_AGENT_FORBIDDEN' if op == 'post_recovery' else 'SLICE_AGENT_FORBIDDEN',
                            status=403, token=agent['local_token'])
            _n5_conservation(journey, session, prefix, sid, holder, advance, 'before postings')
            quotes = _n5_quotes(session, sid, advance)
            def op(lane):
                return 'post_slice_recourse' if lane == 'recourse' else 'post_recovery'
            _n5_applied(journey, session, op(first), prefix + '-first',
                        **_n5_lane_fields(first, quotes[first], sid, advance, holder_face))
            _n5_conservation(journey, session, prefix, sid, holder, advance, 'after first')
            _n5_refused(journey, session, op(second), prefix + '-stale', 'RECOVERY_QUOTE_STALE',
                        **_n5_lane_fields(second, quotes[second], sid, advance, holder_face))
            q = _n5_quotes(session, sid, advance)[second]
            _n5_applied(journey, session, op(second), prefix + '-second',
                        **_n5_lane_fields(second, q, sid, advance, holder_face))
            available = _n5_conservation(journey, session, prefix, sid, holder, advance, 'after second')
            for lane in (first, second):
                q = _n5_quotes(session, sid, advance)[lane]
                journey.step(prefix + '-' + lane + ' overrun below outstanding claim', 'AUDIT',
                             available + 1 < q['claim_due_krw'] if lane == 'recovery'
                             else available + 1 < next(r for r in _n5_slices(session)['slices']
                                                       if r['slice_id'] == sid)['outstanding_krw'], True)
                _n5_refused(journey, session, op(lane), prefix + '-overrun-' + lane, 'RECOVERY_SOURCE_EXCEEDED',
                            **_n5_lane_fields(lane, q, sid, advance, available + 1))
            q = _n5_quotes(session, sid, advance)[first]
            _n5_applied(journey, session, op(first), prefix + '-drain',
                        **_n5_lane_fields(first, q, sid, advance, available))
            _n5_conservation(journey, session, prefix, sid, holder, advance, 'exhausted')
            q = _n5_quotes(session, sid, advance)['recourse']
            _n5_refused(journey, session, 'post_slice_recourse', prefix + '-exhausted', 'RECOVERY_SOURCE_EXCEEDED',
                        **_n5_lane_fields('recourse', q, sid, advance, 1))
            final = _n5_snapshot(session)
            resolved = next(r for r in _n5_slices(session)['slices'] if r['slice_id'] == holder)
            journey.step(prefix + ' final evidence and retained holder deduction', 'AUDIT',
                         (resolved['status'], resolved['served_krw'], session.state['funds_executed']),
                         ('RESOLVED', holder_face, False),
                         state_digest=final['state_digest'], overlay_state_digest=final['overlay_state_digest'],
                         operation_count=final['operation_count'], application='SHADOW_NOT_APPLIED',
                         source='DISPOSABLE_CHANGING_SCENARIO', persistence_claimed=False,
                         reserve_binding=session.overlay()['recovery']['reserve_binding'])
            posted.extend(session.client.posted_operation_ids())
    _audit_no_replay(journey, posted)
    return journey.result()


# ------------------------------------------------------------------------ C1-sim

def _c1_deadline(journey, advance):
    """Draw and bind the refund exactly once. Freeze the book before any payment."""
    from capital.store import canonical_bytes
    source = margin.ScenarioReplaySource()
    seed = _InProcessServer(PinnedFsmProducer(fixtures=source))
    with seed as port:
        session = Session(port)
        _seed_servicing(journey, session, advance, 'c1', amount=T05_A)
        refund = source.replay_refund_before_distribution('sim-committed')
        claim = source.view('sim-committed')['claim']
        face = next(line['outstanding'] for line in claim['obligations'] if line['payee'] == 'organizer')
        journey.step('C1 refund before distribution', 'SETTLEMENT_EVENT',
                     [(r['op'], r['matched']) for r in refund],
                     [('observe_settlement_statement', True), ('bind_refund', True)],
                     label=OUT_OF_BAND, scope=source.scope, organizer_face_krw=face,
                     refund_face_krw=claim['refund_face'])
        _tick(journey, session, 'c1-call', 0, 1)
        called = session.advance_row(advance)
        deadline = called['margin']['cure_deadline']
        policy = _adopted('CAPITAL_FINANCIAL_TERMS.md', 'additional_margin')
        rate = policy['advance_rate_bps_by_tier']['T1_COMMIT_OBSERVED']
        eligible = face - claim['refund_face']
        base = eligible * rate // 10_000
        journey.step('C1 call on reduced base', 'AUDIT',
                     (called['margin']['state'], called['margin']['base_krw'], deadline),
                     ('CALLED', base, 1 + policy['cure_window_days']), **_margin_facts(called))
        _tick(journey, session, 'c1-deadline', 1, deadline)
        service = seed.server.service
        cut = _economic_snapshot(session)
        envelope = canonical_bytes(service.storage.load())
        quote = cure_quote.quote(service, advance)
        journey.step('C1 read-only deadline quote', 'AUDIT',
                     (quote['outcome'], quote['recorded_cure'], quote['sim_day'], quote['cure_deadline'],
                      quote['arithmetic_sufficient'], quote['command_admissibility']['status'],
                      quote['executionAuthorized'], quote['funds_executed'], cut == _economic_snapshot(session),
                      envelope == canonical_bytes(service.storage.load())),
                     ('AT_DEADLINE', 'CALLED', deadline, deadline, True, 'ADMISSIBLE_AT_SNAPSHOT',
                      False, False, True, True),
                     input_digest=quote['input_digest'], quote_digest=quote['quote_digest'],
                     advance_id=advance, terms_version=quote['terms_version'], **_snapshot_facts(cut))
        interest = int(_exact(T05_A * deadline, _servicing_terms()[0]))
        reduction = T05_A - base
        amounts = quote['amounts']
        journey.step('C1 minimum includes posted interest', 'AUDIT',
                     (amounts['eligible_face_krw'], amounts['base_krw'], amounts['outstanding_principal_krw'],
                      amounts['required_principal_reduction_krw'], amounts['posted_interest_due_krw'],
                      amounts['eligible_held_cash_krw'], amounts['minimum_new_cash_krw'],
                      quote['allocation_projection']['split']['to_principal'], reduction > 1),
                     (eligible, base, T05_A, reduction, interest, 0, interest + reduction, reduction, True),
                     **amounts)
    return source, envelope, cut, quote


def _c1_payment(journey, branch, session, service, quote):
    """Correlate one organizer posting with its overlay entry and one F04 repay."""
    advance = quote['advance_id']
    deadline, amounts = quote['cure_deadline'], quote['amounts']
    late = branch == 'late'
    day = deadline + 1 if late else deadline
    before = _economic_snapshot(session)
    row = session.advance_row(advance)
    shortfall = 1 if branch == 'short' else 0
    if late:
        # No cure quote is available. Pay current posted dues plus the live excess.
        cash = (row['interest_due_krw'] + row['default_interest_due_krw']
                + row['principal_outstanding_krw'] - row['margin']['base_krw'])
    else:
        cash = amounts['minimum_new_cash_krw'] - shortfall
    principal = amounts['required_principal_reduction_krw'] - shortfall
    remaining = T05_A - principal
    expected = {'default_interest_krw': int(_exact(T05_A, _servicing_terms()[1])) if late else 0,
                'interest_krw': amounts['posted_interest_due_krw'], 'principal_krw': principal,
                'unapplied_after_krw': 0}
    key = f'c1-{branch}-pay'
    body = _posting(session, 'post_repayment', key, advance, day, amount_krw=cash)
    receipt = _post(journey, session, body, allocation=expected)
    after = _economic_snapshot(session)
    entry = after['overlay_journal'][-1]
    payload = entry['payload']
    link = receipt['f04']
    posting = {'advance_ref': advance, 'amount_krw': cash, 'allocation': expected,
               'f04_operation_id': link['operation_id'], 'f04_receipt_ref': link['receipt_ref']}
    journey.step(branch + ' linked payment', 'AUDIT',
                 (receipt['role'], receipt['funds_executed'], receipt['transport_duplicate'],
                  after['overlay_journal'][:-1] == before['overlay_journal'],
                  entry['kind'], entry['overlay_id'], entry['sim_day'], entry['after_journal_index'],
                  all(payload[k] == v for k, v in posting.items()), sum(expected.values())),
                 ('organizer', False, False, True, 'repayment', key, day, len(before['journal']) + 1, True, cash),
                 operation_id=key, payment_day=day, **posting)
    f04 = _lookup(session, link['operation_id'])
    effect = f04['result']['effect']
    repay = {'op': 'repay', 'advance_id': advance, 'idempotency_key': link['operation_id'],
             'body': {'amount': principal, 'sequence': 1, 'repay_id': link['receipt_ref']}}
    journey.step(branch + ' one F04 principal movement', 'AUDIT',
                 (after['journal'] == before['journal'] + [repay], f04['outcome'], f04['funds_executed'],
                  effect['repay_id'] == link['receipt_ref'], effect['amount'], effect['outstanding_exposure'],
                  row['principal_outstanding_krw'] - effect['outstanding_exposure']),
                 (True, 'ACCEPTED', False, True, principal, remaining, principal),
                 operation_id=f04['operation_id'], repay_id=effect['repay_id'],
                 principal_before_krw=row['principal_outstanding_krw'], principal_after_krw=effect['outstanding_exposure'],
                 **_snapshot_facts(after))
    paid = session.advance_row(advance)
    fresh = cure_quote.quote(service, advance)
    outcome, gap = {'sufficient': ('NO_REDUCTION_REQUIRED', 0), 'short': ('AT_DEADLINE', 1),
                    'late': ('ALREADY_ACCELERATED', None)}[branch]
    journey.step(branch + ' payment before evaluation', 'AUDIT',
                 (paid['principal_outstanding_krw'], paid['margin']['headroom_krw'], paid['margin']['state'],
                  fresh['outcome'], None if fresh['amounts'] is None else fresh['amounts']['minimum_new_cash_krw'],
                  cure_quote.is_stale(service, quote)),
                 (remaining, amounts['base_krw'] - remaining, 'ACCELERATED' if late else 'CALLED', outcome, gap, True),
                 sim_day=day, input_digest=fresh['input_digest'], **_margin_facts(paid))
    return body, receipt


def _c1_probes(journey, branch, session, payment, path):
    """Probe a known APPLIED result only, including after the terminal transition."""
    body, original = payment
    before, raw = _economic_snapshot(session), path.read_bytes()
    status, duplicate = _send_posting(session, body)
    journey.step(branch + ' known payment replay', 'AUDIT',
                 (status, duplicate['transport_duplicate'], _receipt_core(duplicate) == _receipt_core(original),
                  _economic_snapshot(session) == before, path.read_bytes() == raw),
                 (200, True, True, True, True), operation_id=body['operation_id'])
    status, conflict = _send_posting(session, dict(body, amount_krw=body['amount_krw'] + 1))
    journey.step(branch + ' conflicting amount has no effect', 'AUDIT',
                 (status, conflict.get('error'), _economic_snapshot(session) == before, path.read_bytes() == raw),
                 (409, 'IDEMPOTENCY_CONFLICT', True, True), **_snapshot_facts(before))


def _c1_on_time(journey, branch, session, service, quote, path):
    advance, deadline = quote['advance_id'], quote['cure_deadline']
    payment = _c1_payment(journey, branch, session, service, quote)
    _tick(journey, session, 'c1-' + branch + '-evaluate', deadline, deadline + 1, branch + ' evaluate')
    row = session.advance_row(advance)
    events = session.overlay()['margin']['events']
    # The clock evaluates a cure on the old day, acceleration on the new day.
    clock = [('clock', deadline + 1), ('interest_posting', deadline + 1)]
    if branch == 'sufficient':
        result = ('CURED', 0, ['MARGIN_CALL', 'MARGIN_CURE'], deadline)
        expected = [('margin_cure', deadline)] + clock
    else:
        result = ('ACCELERATED', -1, ['MARGIN_CALL', 'MARGIN_ACCELERATION'], deadline + 1)
        expected = clock + [('margin_acceleration', deadline + 1)]
    journal = _economic_snapshot(session)['overlay_journal']
    journey.step(branch + ' evaluation order', 'AUDIT',
                 [(e['kind'], e['sim_day']) for e in journal[payment[1]['entry_no']:]], expected)
    journey.step(branch + ' recorded result', 'AUDIT',
                 (row['phase'], row['margin']['state'], row['margin']['headroom_krw'],
                  [e['record'] for e in events], events[-1]['sim_day']),
                 ('DRAWN', *result), events=events, **_margin_facts(row))
    _c1_probes(journey, branch, session, payment, path)


def _c1_late(journey, session, service, quote, path):
    advance, deadline = quote['advance_id'], quote['cure_deadline']
    day = deadline + 1
    _tick(journey, session, 'c1-miss', deadline, day, 'late missed deadline')
    row = session.advance_row(advance)
    expired = cure_quote.quote(service, advance)
    journey.step('late acceleration precedes payment', 'AUDIT',
                 (row['margin']['state'], row['margin']['effective_maturity_day'], row['interest_rebased'],
                  expired['outcome'], expired['amounts'], cure_quote.is_stale(service, quote)),
                 ('ACCELERATED', deadline, True, 'ALREADY_ACCELERATED', None, True),
                 input_digest=expired['input_digest'], **_margin_facts(row))
    before, raw = _economic_snapshot(session), path.read_bytes()
    stale = _posting(session, 'post_repayment', 'c1-stale', advance, deadline,
                     amount_krw=quote['amounts']['minimum_new_cash_krw'])
    status, refused = _send_posting(session, stale)
    journey.step('late stale day refused without posting', 'HTTP',
                 (status, refused.get('error'), _economic_snapshot(session) == before, path.read_bytes() == raw),
                 (409, 'SIM_CLOCK_STALE', True, True))
    payment = _c1_payment(journey, 'late', session, service, quote)
    eligible = row['margin']['default_eligible_day']
    _tick(journey, session, 'c1-eligible', day, eligible, 'late evaluate after payment')
    block = session.overlay()['margin']
    current = session.advance_row(advance)
    journey.step('late proposal leaves acceleration and draw intact', 'AUDIT',
                 ([e['record'] for e in block['events']], block['proposals'][0]['authority'],
                  block['f04_default_called'], current['phase'], current['margin']['state'],
                  current['margin']['effective_maturity_day']),
                 (['MARGIN_CALL', 'MARGIN_ACCELERATION', 'DEFAULT_ELIGIBLE_PROPOSAL'],
                  'HUMAN_OPERATOR_DECISION', False, 'DRAWN', 'ACCELERATED', deadline),
                 events=block['events'])
    _drive(journey, session, 'late explicit organizer default', 'default', advance, 'c1-default')
    before, raw = _economic_snapshot(session), path.read_bytes()
    status, refused = _send_posting(session, dict(payment[0], operation_id='c1-terminal', at_sim_day=eligible))
    terminal = cure_quote.quote(service, advance)
    journey.step('late terminal payment refused', 'AUDIT',
                 (status, refused.get('error'), refused.get('reason'), terminal['outcome'], terminal['amounts'],
                  _economic_snapshot(session) == before, path.read_bytes() == raw),
                 (409, 'REPAYMENT_ADVANCE_STATE', 'RECOVERY_LEDGER_ONLY', 'TERMINAL_CASE', None, True, True))
    _c1_probes(journey, 'late', session, payment, path)
    final = session.advance_row(advance)
    journey.step('late terminal case stays defaulted', 'AUDIT',
                 (final['phase'], final['margin']['state'], [r['op'] for r in before['journal']]),
                 ('DEFAULTED', 'ACCELERATED', ['offer', 'approve', 'bind_settlement', 'draw', 'repay', 'default']),
                 **_margin_facts(final))


def run_c1():
    journey = Journey('C1-sim')
    advance = 'sim-c1-a'
    source, envelope, cut, quote = _c1_deadline(journey, advance)
    for branch in ('sufficient', 'short', 'late'):
        # The envelope contains no settlement book. Give each fork its own copy
        # of the same pre-distribution fixture views alongside the same journals.
        with tempfile.TemporaryDirectory(prefix='capital-sim-c1-') as tmp:
            path = Path(tmp) / 'workspace.json'
            path.write_bytes(envelope)
            server = _InProcessServer(PinnedFsmProducer(fixtures=copy.deepcopy(source)), workspace=tmp)
            with server as port:
                session = Session(port)
                service = server.server.service
                observed = cure_quote.quote(service, advance)
                journey.step(branch + ' same deadline cut', 'AUDIT',
                             (observed == quote, _economic_snapshot(session) == cut, path.read_bytes() == envelope),
                             (True, True, True), input_digest=observed['input_digest'],
                             quote_digest=observed['quote_digest'], **_snapshot_facts(cut))
                if branch == 'late':
                    _c1_late(journey, session, service, quote, path)
                else:
                    _c1_on_time(journey, branch, session, service, quote, path)
    return journey.result()


RUNNERS = {'T03-sim': run_t03, 'T04-sim': run_t04, 'T05-sim': run_t05, 'T06-sim': run_t06,
           'N1-sim': run_n1, 'N2-sim': run_n2, 'N3-sim': run_n3, 'N4-sim': run_n4,
           'N5-sim': run_n5, 'C1-sim': run_c1}


# ------------------------------------------------------------------------ golden

def golden_path(directory, journey_id):
    return Path(directory) / GOLDEN_FILES[journey_id]


def check_or_update(body, path, update):
    """Return the differing paths. A missing golden is a failure unless updating."""
    if update:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(body), encoding='utf-8')
        return []
    if not path.is_file():
        raise JourneyError(f'golden missing: {path}. Pass --update-golden to write it.')
    try:
        expected = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise JourneyError(f'golden unreadable: {path}') from exc
    _reject_volatile(expected)
    return diff_paths(expected, body)


def summary(results):
    return {
        'label': LABEL,
        'seed': SEED,
        'funds_executed': False,
        'integrated': False,
        'qualification_claimed': False,
        'journeys': [{'id': r['journey'], 'label': r['label'], 'steps': r['step_count'],
                      'digest': r['digest'], 'funds_executed': r['funds_executed'],
                      'integrated': r['integrated'], 'qualification_claimed': r['qualification_claimed']}
                     for r in results],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--journey', choices=JOURNEY_IDS, default=None, help='Run one journey. Default all ten.')
    parser.add_argument('--golden-dir', type=Path, default=GOLDEN_DIR, help='Default tests/golden')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Check pins without writing (the default)')
    mode.add_argument('--update-golden', action='store_true', help='Rewrite the pins from this run')
    args = parser.parse_args(argv)
    results = []
    drifted = []
    for journey_id in ([args.journey] if args.journey else JOURNEY_IDS):
        try:
            body = RUNNERS[journey_id]()
            paths = check_or_update(body, golden_path(args.golden_dir, journey_id), args.update_golden)
        except JourneyError as exc:
            print(f'sim journeys failed: {exc}', file=sys.stderr)
            return 1
        except (OSError, http.client.HTTPException, KeyError, TypeError, ValueError, StopIteration) as exc:
            print(f'sim journeys failed: {journey_id}: {type(exc).__name__}: {exc}', file=sys.stderr)
            return 1
        results.append(body)
        drifted.extend(f'{journey_id}{path[1:]}' for path in paths)
    if drifted:
        print('golden drift: ' + ', '.join(drifted), file=sys.stderr)
        print('pass --update-golden to rewrite the pins', file=sys.stderr)
        return 1
    action = 'updated' if args.update_golden else 'ok'
    print('SIM_JOURNEYS ' + json.dumps(summary(results), sort_keys=True))
    print(f'sim journeys {action} SIMULATED ' + ' '.join(
        f'{r["journey"]} steps={r["step_count"]}' for r in results))
    return 0


if __name__ == '__main__':
    sys.exit(main())
