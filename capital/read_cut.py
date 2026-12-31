"""Optional SIMULATED producer cut. No Capital alignment or upstream authority."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from capital.ports import ProducerPort
from capital.protocol import CreditError, CreditMachine
from capital.resources import note_path
from capital.strict_json import loads
from capital.terms import read_decision_block


@runtime_checkable
class ReadCutProducer(ProducerPort, Protocol):
    """Optional ProducerPort refinement, independent of the portfolio read model."""

    def read_cut(self, *, deadline: float | None = None) -> dict:
        """Return one detached V1 envelope or raise ReadCutError. Deadline is absolute monotonic time."""


class ReadCutError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


NOTE = 'CAPITAL_FAKE_GATE_READ_CUT.md'
_LIMITS = ('total_deadline_ms', 'connect_ms', 'capture_lock_ms', 'body_read_ms',
           'max_header_bytes', 'max_body_bytes', 'max_journal_entries', 'max_fixture_inputs',
           'max_fixture_bytes_each', 'max_fixture_bytes_total', 'max_json_depth', 'max_json_values')
_ID = re.compile(r'[A-Za-z0-9-]{1,80}')
_ACTOR = re.compile(r'[A-Za-z0-9._:-]{1,80}')
_SHA = re.compile(r'[0-9a-f]{64}')
_TOKEN = re.compile(rb'\\.|["\[\]{}]|[^"\\\[\]{}:, \t\r\n]+')
_KEY_END = re.compile(rb'[ \t\r\n]*:')
_FIELDS = {'schema', 'incarnation_id', 'revision', 'fixture_digest', 'cut_id',
           'state', 'journal', 'fixtures', 'payload_digest'}
_COMMANDS = {
    'offer': {'fixture_id', 'amount'}, 'repay': {'amount', 'sequence'},
    'approve': set(), 'reject': set(), 'cancel': set(), 'bind_settlement': set(),
    'draw': set(), 'close': set(), 'default': set(), 'reconcile': set(),
}


def load_policy():
    """Read the provisional transport decision at initialization, never during replay."""
    block = read_decision_block(note_path(NOTE)) or {}
    if (type(block) is not dict or block.get('decision_id') != 'fake-gate-read-cut-decision'
            or block.get('provisional') is not True):
        return None
    entries = block.get('entries')
    if type(entries) is not dict:
        return None

    def adopted(row):
        if (type(row) is dict and row.get('status') == 'ADOPTED' and row.get('provisional') is True
                and type(row.get('value')) is dict):
            return row['value']
        return {}

    scope = adopted(entries.get('snapshot_payload_scope'))
    atomic = adopted(entries.get('atomic_capture_boundary'))
    binding = adopted(entries.get('producer_incarnation_binding'))
    limits = adopted(entries.get('response_validation_and_bounds'))
    retry = adopted(entries.get('failure_and_retry_semantics'))
    if (scope.get('schema') != 'CAPITAL_LOCAL_FAKE_READ_CUT_V1'
            or scope.get('partial_snapshots') is not False or scope.get('digests') != 'SHA256'
            or scope.get('encoding') != 'LOCAL_CANONICAL_JSON'
            or scope.get('contents') != ['canonical_state', 'complete_journal', 'immutable_fixture_inputs']
            or atomic.get('mechanism') != 'SHARED_FAKE_COMMAND_CAPTURE_LOCK'
            or atomic.get('freeze_before_serialization') is not True
            or atomic.get('state_journal_revision_atomic') is not True
            or atomic.get('capture_mutates_business_state') is not False
            or type(binding.get('incarnation_random_bits')) is not int or binding['incarnation_random_bits'] != 256
            or binding.get('revision') != 'MONOTONIC_PER_TERMINAL_JOURNAL_ENTRY'
            or binding.get('automatic_rebaseline') is not False
            or binding.get('fixture_digest_required') is not True
            or binding.get('restart_action') != 'INVALIDATE_AND_EXPLICITLY_INITIALIZE'
            or limits.get('network') != 'OWNED_NUMERIC_LOOPBACK_ONLY'
            or limits.get('strict_schema_and_digest_validation') is not True
            or any(type(limits.get(k)) is not int or limits[k] <= 0 for k in _LIMITS)
            or type(retry.get('capture_attempts_per_query')) is not int or retry['capture_attempts_per_query'] != 1
            or type(retry.get('automatic_retries')) is not int or retry['automatic_retries'] != 0
            or retry.get('failures') != 'UNAVAILABLE_WITH_NO_PORTFOLIO'
            or retry.get('policy_unavailable') != 'BLOCK' or retry.get('command_unknown') != 'PRESERVE'
            or retry.get('command_retransmission') is not False
            or retry.get('snapshot_resolves_command_unknown') is not False):
        return None
    return {**limits, 'schema': scope['schema'], 'bits': binding['incarnation_random_bits']}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def _require(condition, code='INVALID_SNAPSHOT'):
    if not condition:
        raise ReadCutError(code)


def remaining(deadline):
    left = deadline - time.monotonic()
    _require(left > 0, 'READ_UNAVAILABLE')
    return left


def budget(policy, deadline=None):
    _require(policy is not None, 'POLICY_UNAVAILABLE')
    end = time.monotonic() + policy['total_deadline_ms'] / 1000
    return end if deadline is None else min(end, deadline)


def _bundle(fixtures):
    rows = fixtures['rows']
    _require(set(rows) == set(fixtures['profiles']) == set(fixtures['beneficiaries'])
             and set(fixtures['projection_ids']) <= set(rows))
    bundle = {}
    for name, row in rows.items():
        item = {'row': row, 'profile': fixtures['profiles'][name],
                'beneficiary': fixtures['beneficiaries'][name],
                'projection': name in fixtures['projection_ids']}
        bundle[name] = {'input': item, 'sha256': digest(item)}
    return bundle


@dataclass(frozen=True)
class Anchor:
    incarnation_id: str
    fixture_digest: str

    @classmethod
    def fresh(cls, policy, fixtures):
        return cls(secrets.token_hex(policy['bits'] // 8), digest(_bundle(fixtures)))


def terminal(actor, action, operation_id, advance_id, args, bound, result, error):
    request = {'operation_id': operation_id, 'actor': actor, 'action': action,
               'body': {'advance_id': advance_id, 'args': args, 'bound_settlement_id': bound}}
    return {**request, 'request_digest': digest(request), 'outcome': 'REJECTED' if error else 'ACCEPTED',
            'error': error, 'result_digest': digest({'result': result, 'error': error})}


def cut_id(cut):
    identity = {key: cut[key] for key in ('schema', 'incarnation_id', 'revision', 'fixture_digest')}
    return digest({**identity, 'state_digest': digest(cut['state']), 'journal_digest': digest(cut['journal'])})


def encode(policy, anchor, captured, journal):
    """Only frozen objects reach this function. No live getters or policy reloads."""
    fixtures = _bundle(captured['fixtures'])
    _require(digest(fixtures) == anchor.fixture_digest, 'INCARNATION_MISMATCH')
    state = json.loads(captured['canonical_state'])
    _require(digest(state) == captured['state_digest'])
    cut = {'schema': policy['schema'], 'incarnation_id': anchor.incarnation_id,
           'revision': len(journal), 'fixture_digest': anchor.fixture_digest, 'fixtures': fixtures,
           'state': state, 'journal': journal}
    cut['cut_id'] = cut_id(cut)
    cut['payload_digest'] = digest(cut)
    raw = canonical(cut)
    _require(len(raw) <= policy['max_body_bytes'])
    return raw


def _check_budget(raw, policy, deadline):
    """Bound containers and values before allocating a tree. The strict decoder checks grammar."""
    _require(len(raw) <= policy['max_body_bytes'])
    count = depth = 0
    quoted = False
    for index, token in enumerate(_TOKEN.finditer(raw)):
        if index % 4096 == 0:
            remaining(deadline)
        kind = token[0]
        if kind == b'"':
            quoted = not quoted
            if quoted or _KEY_END.match(raw, token.end()):
                continue
        elif quoted:
            continue
        elif kind in (b'{', b'['):
            depth += 1
            _require(depth <= policy['max_json_depth'])
        elif kind in (b'}', b']'):
            depth -= 1
            _require(depth >= 0)
            continue
        elif kind not in (b'null', b'true', b'false'):
            _require(len(kind) <= 20 and -(1 << 63) <= int(kind) < (1 << 63))
        count += 1
        _require(count <= policy['max_json_values'])


def _parse(raw, policy, deadline):
    _check_budget(raw, policy, deadline)
    cut = loads(raw)
    _require(type(cut) is dict and cut.keys() == _FIELDS and cut['schema'] == policy['schema'])
    _require(type(cut['journal']) is list and len(cut['journal']) <= policy['max_journal_entries'])
    _require(type(cut['revision']) is int and cut['revision'] == len(cut['journal']))
    _require(type(cut['state']) is dict and cut['state'].keys() == {'cases', 'journal'}
             and type(cut['state']['cases']) is list and type(cut['state']['journal']) is list
             and len(cut['state']['journal']) <= policy['max_journal_entries'])
    for key in ('incarnation_id', 'fixture_digest', 'cut_id', 'payload_digest'):
        _require(type(cut[key]) is str and _SHA.fullmatch(cut[key]))
    # Re-encoding the complete payload also refuses unpaired Unicode surrogates.
    _require(digest({k: v for k, v in cut.items() if k != 'payload_digest'}) == cut['payload_digest'])
    _require(cut_id(cut) == cut['cut_id'])
    return cut


def _fixtures(bundle, policy):
    from capital.producer import FixtureViews

    _require(type(bundle) is dict and 0 < len(bundle) <= policy['max_fixture_inputs'])
    views = FixtureViews.__new__(FixtureViews)
    views.rows, views.profiles, views.beneficiaries = {}, {}, {}
    total = 0
    for name, record in bundle.items():
        _require(_ID.fullmatch(name) and type(record) is dict and record.keys() == {'input', 'sha256'})
        item = record['input']
        _require(type(item) is dict and item.keys() == {'row', 'profile', 'beneficiary', 'projection'})
        size = len(canonical(item))
        total += size
        _require(size <= policy['max_fixture_bytes_each'] and total <= policy['max_fixture_bytes_total'])
        _require(digest(item) == record['sha256'] and type(item['projection']) is bool
                 and type(item['row']) is dict and item['row'].get('settlement_id') == name
                 and type(item['profile']) is str and type(item['beneficiary']) is str)
        views.rows[name] = item['row']
        views.profiles[name] = item['profile']
        views.beneficiaries[name] = item['beneficiary']
    views.projection_ids = frozenset(k for k, v in bundle.items() if v['input']['projection'])
    return views


def _replay(cut, views, deadline):
    from capital.producer import PinnedFsmProducer

    book = PinnedFsmProducer(views, CreditMachine(views))
    seen = set()
    for index, row in enumerate(cut['journal'], 1):
        remaining(deadline)
        _require(type(row) is dict and type(row['revision']) is int and row['revision'] == index)
        op, key, actor, body = row['action'], row['operation_id'], row['actor'], row['body']
        _require(_ID.fullmatch(key) and _ACTOR.fullmatch(actor) and op in _COMMANDS)
        _require(key not in seen, 'UNEXPLAINED_PRODUCER_CHANGE')
        seen.add(key)
        _require(type(body) is dict and body.keys() == {'advance_id', 'args', 'bound_settlement_id'})
        advance, args, bound = body['advance_id'], body['args'], body['bound_settlement_id']
        _require(_ID.fullmatch(advance) and (bound is None or _ID.fullmatch(bound)))
        _require(type(args) is dict and args.keys() == _COMMANDS[op])
        for name, value in args.items():
            _require((type(value) is str and 1 <= len(value) <= 80) if name == 'fixture_id'
                     else (type(value) is int and abs(value) <= 10**18))
        result = error = None
        try:
            result = book._dispatch(op, advance, idempotency_key=key, args=args, bound_settlement_id=bound)
        except CreditError as exc:
            error = exc.code
        expected = terminal(actor, op, key, advance, args, bound, result, error)
        _require(row.keys() == {*expected, 'revision'})
        _require(row['request_digest'] == expected['request_digest'] and row['result_digest'] == expected['result_digest'])
        _require(row['outcome'] == expected['outcome'] and row['error'] == error, 'UNEXPLAINED_PRODUCER_CHANGE')
    _require(book.canonical_state().encode('utf-8') == canonical(cut['state']), 'UNEXPLAINED_PRODUCER_CHANGE')


def validate(raw, policy, anchor, deadline):
    """Replay the pinned FSM using only the captured, launcher-pinned synthetic fixtures."""
    try:
        remaining(deadline)
        cut = _parse(raw, policy, deadline)
        remaining(deadline)
        views = _fixtures(cut['fixtures'], policy)
        _require(digest(cut['fixtures']) == cut['fixture_digest'])
        _require(Anchor(cut['incarnation_id'], cut['fixture_digest']) == anchor, 'INCARNATION_MISMATCH')
        _replay(cut, views, deadline)
        remaining(deadline)
        return cut
    except ReadCutError:
        raise
    except (TypeError, ValueError, KeyError, OverflowError, RecursionError) as exc:
        raise ReadCutError('INVALID_SNAPSHOT') from exc
