"""Compare caller-supplied recovery orders on independent audited memory copies."""

from __future__ import annotations

import argparse
import copy
import hashlib
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from capital import observation_record, overlay, recovery, slices, store
from capital.overlay_replay import journal_day
from capital.audit import audit_workspace_bytes
from capital.auth import OVERLAY_COMMAND, PROVENANCE as ROLE_PROVENANCE, Principal, require
from capital.policy import DecisionNoteSettlementPolicy
from capital.producer import FixtureViews, PinnedFsmProducer
from capital.protocol import CreditError, CreditMachine, matches_workspace_state_digest
from capital.resources import note_path
from capital.service import ApiError, CapitalService, digest
from capital.setoff import DecisionNoteSetoff
from capital.strict_json import loads
from capital.terms import DecisionNoteTermsPolicy, read_decision_block

CONTEXT_NAME = 'recovery-context.json'
# Published vector workspace SHA-256 -> reviewed sibling context SHA-256.
# Other snapshots use the same context binding, audit and evidence checks.
CONTEXT_PINS = {
    # tests/vectors/recovery_compare/reversal
    'e683926d9341b4e1f29077b80d8ecf664c94d4effc72c63dc2dcd27a47e0288f':
        '159a45eefc9f4fb94fce55739be66e6ff64ebdf77d5a4b195c943eeb70413697',
    # tests/vectors/recovery_compare/exhaustion
    '9d8beefdc7708f04838506157fe9574394578f6cd00ee00e30f935bc4a4d1b5d':
        '72e75624457dfe8d3d9c7a555fdb16a0ad311d3881b8e5cf0a3eb73584d0acbc',
}
SOURCE_FIELDS = {'claim_id', 'payee_label', 'source_cut'}
HEX_SHA = re.compile(r'[0-9a-f]{64}')
ALLOCATION_FIELDS = ('default_interest_krw', 'interest_krw', 'principal_krw')


class ComparisonError(ValueError):
    def __init__(self, reason, *, status='UNSUPPORTED'):
        self.status, self.reason = status, reason
        super().__init__(reason)


def check(condition, reason, *, status='UNSUPPORTED'):
    if not condition:
        raise ComparisonError(reason, status=status)


def request_check(condition, reason='INVALID_SPEC'):
    check(condition, reason, status='REFUSED')


def shape(value, fields):
    return type(value) is dict and set(value) == fields


def label(value, pattern=recovery.LABEL):
    return type(value) is str and pattern.fullmatch(value) is not None


def nonnegative(value):
    return type(value) is int and value >= 0


def raw_sha(raw):
    return hashlib.sha256(raw).hexdigest()


def adopted_entries():
    block = read_decision_block(note_path('CAPITAL_RECOVERY_COMPETITION.md'))
    competition = {
        'population': overlay._adopted(block, 'comparison_population'),
        'order': overlay._adopted(block, 'scenario_order_inputs'),
        'amount': overlay._adopted(block, 'per_step_amount_rule'),
        'sources': overlay._adopted(block, 'shared_source_accounting'),
        'authority': overlay._adopted(block, 'authority_and_refusal_behavior'),
        'bounds': overlay._adopted(block, 'comparison_bounds'),
    }
    block = read_decision_block(note_path('CAPITAL_SECOND_APPROVER.md'))
    approval = {
        'labels': overlay._adopted(block, 'approver_identity_model'),
        'threshold': overlay._adopted(block, 'threshold_value_source'),
        'aggregation': overlay._adopted(block, 'same_advance_aggregation'),
        'proposals': overlay._adopted(block, 'agent_proposal_not_approval'),
    }
    check(all(competition.values()) and all(approval.values()), 'NOT_BOUND')

    # The adapter supports only these semantics. A revised decision needs a
    # matching implementation before its outputs can be called a comparison.
    check(competition['population']['historical_consumption_scope'] == 'ALL_CONSUMERS'
          and competition['population']['approval_history_required'] == 'COMPLETE_BUCKET_FOR_EACH_SELECTED_ADVANCE_AND_SIM_DAY'
          and competition['order']['orders'] == 'CALLER_SUPPLIED_COMPLETE_PERMUTATIONS'
          and competition['order']['variable'] == 'ADVANCE_ORDER_ONLY'
          and competition['order']['primary_before_secondary'] is True
          and competition['order']['primary_check_scope'] == 'ALL_BOUND_CLAIM_SOURCES_IN_SNAPSHOT'
          and competition['amount']['candidate'] == 'MIN_REQUEST_CLAIM_QUOTE_SOURCE'
          and competition['amount']['allocation'] == 'EXISTING_RECOVERY_RULES'
          and competition['amount']['approval_failure'] == 'ZERO_NO_THRESHOLD_CLIPPING'
          and competition['sources']['identity'] == 'EXISTING_CANONICAL_CLAIM_PAYEE_LINE'
          and competition['sources']['holder_rule'] == 'EXISTING_SLICE_RULES_AUTHORITATIVE'
          and competition['sources']['scenario_reset'] == 'FRESH_SNAPSHOT_COPY'
          and competition['authority']['approvals'] == 'EXISTING_CONTEXT_AND_CUMULATIVE_SAME_DAY_GATES'
          and competition['authority']['approval_bucket_key'] == approval['aggregation']['advance_bucket'] == ['advance_id', 'sim_day']
          and competition['authority']['execution'] == 'DISPOSABLE_IN_MEMORY_ONLY'
          and competition['authority']['executionAuthorized'] is False
          and competition['authority']['persisted'] is False
          and competition['authority']['new_approval_identities'] is False
          and competition['bounds']['max_attempts_per_advance_source_pair'] == 1
          and competition['bounds']['logical_days'] == 1
          and approval['threshold']['threshold_ref'].endswith(competition['authority']['threshold_ref'])
          and approval['threshold']['comparison'] == "any applicable bucket's evaluated_total > threshold"
          and approval['labels']['duplicates'] == 'REJECT'
          and approval['labels']['identity_verified'] is False
          and approval['aggregation']['denials_agent_proposals_replays_count'] is False
          and approval['aggregation']['reversals_reduce_aggregate'] is False
          and approval['proposals']['counts_as_approval'] is False
          and approval['proposals']['counts_as_bucket_amount'] is False, 'NOT_BOUND')
    return competition, approval


def capture_service_options():
    terms = DecisionNoteTermsPolicy()
    settlement = DecisionNoteSettlementPolicy()
    options = {'terms': terms, 'policy': settlement, 'recovery_policy': recovery.load_policy(terms),
               'slice_policy': slices.load_policy(terms),
               'overlay_bounds': overlay.load_bounds(note_path(overlay.STATE_NOTE), note_path(overlay.EXPORT_NOTE)),
               'repayment_bounds': overlay.load_repayment_bounds(note_path(overlay.REPAYMENT_NOTE))}
    check(all(value is not None for value in options.values())
          and settlement.outcome == 'DECIDED'
          and DecisionNoteSetoff(terms, settlement)._execution()[2] is None, 'NOT_BOUND')
    return options


def parse_spec(raw, competition):
    try:
        spec = loads(raw)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ComparisonError('INVALID_SPEC', status='REFUSED') from exc
    request_check(shape(spec, {'contract', 'sim_day', 'sources', 'advances', 'scenarios'}))
    request_check(spec['contract'] == competition['population']['contract'] and nonnegative(spec['sim_day']))
    bounds = competition['bounds']
    for name in ('sources', 'advances', 'scenarios'):
        values = spec[name]
        request_check(type(values) is list)
        request_check(bounds[name]['min'] <= len(values) <= bounds[name]['max'], 'BOUNDS_EXCEEDED')
    attempt_count = 0
    for row in spec['advances']:
        request_check(shape(row, {'advance_id', 'attempts'}) and type(row['attempts']) is list)
        attempt_count += len(row['attempts'])
    request_check(attempt_count <= bounds['max_attempts_per_scenario']
                  and attempt_count * len(spec['scenarios']) <= bounds['max_attempts_total'], 'BOUNDS_EXCEEDED')

    sources, lines = {}, set()
    for row in spec['sources']:
        request_check(shape(row, SOURCE_FIELDS | {'source_id'})
                      and all(label(row[key]) for key in ('source_id', 'claim_id', 'payee_label'))
                      and label(row['source_cut'], HEX_SHA))
        source_id = row['source_id']
        line = (row['claim_id'], row['payee_label'])
        request_check(source_id not in sources and line not in lines, 'DUPLICATE_SOURCE')
        sources[source_id] = {key: row[key] for key in SOURCE_FIELDS}
        lines.add(line)

    advances = {}
    for row in spec['advances']:
        ref, attempts = row['advance_id'], row['attempts']
        request_check(label(ref) and ref not in advances and bool(attempts))
        seen = set()
        for attempt in attempts:
            request_check(shape(attempt, {'source_id', 'requested_ceiling_krw'})
                          and label(attempt['source_id']) and attempt['source_id'] in sources
                          and type(attempt['requested_ceiling_krw']) is int
                          and attempt['requested_ceiling_krw'] > 0)
            request_check(attempt['source_id'] not in seen, 'DUPLICATE_ATTEMPT')
            seen.add(attempt['source_id'])
        advances[ref] = attempts

    scenario_ids, orders = set(), set()
    for row in spec['scenarios']:
        request_check(shape(row, {'scenario_id', 'order'}) and label(row['scenario_id']))
        order = row['order']
        request_check(type(order) is list and len(order) == len(advances)
                      and all(label(ref) for ref in order) and set(order) == set(advances))
        request_check(row['scenario_id'] not in scenario_ids and tuple(order) not in orders, 'DUPLICATE_SCENARIO')
        scenario_ids.add(row['scenario_id'])
        orders.add(tuple(order))
    return spec, sources, advances


def fixture_set(data):
    check(shape(data, {'rows', 'profiles', 'beneficiaries', 'projection_ids'}), 'FIXTURE_VIEWS_INCOMPLETE')
    rows, profiles, beneficiaries, projection = (data[key] for key in ('rows', 'profiles', 'beneficiaries', 'projection_ids'))
    check(all(type(table) is dict for table in (rows, profiles, beneficiaries))
          and set(rows) == set(profiles) == set(beneficiaries)
          and type(projection) is list and all(label(key) and key in rows for key in projection)
          and len(projection) == len(set(projection)), 'FIXTURE_VIEWS_INCOMPLETE')
    for key, view in rows.items():
        check(label(key) and label(profiles[key]) and label(beneficiaries[key])
              and view['settlement_id'] == view['claim']['claim_id'] == key
              and view['currency'] == view['claim']['currency'] == 'KRW'
              and view['gross'] == view['claim']['gross']
              and all(part[field] is False for part in (view, view['claim'])
                      for field in ('funds_executed', 'bank_debit_observed'))
              and view['provider_authorization_executed'] is False
              and all(part.get('economic_finality_claimed', False) is False for part in (view, view['claim'])),
              'FIXTURE_VIEW_IDENTITY')
    fixtures = FixtureViews()
    fixtures.rows = copy.deepcopy(rows)
    fixtures.profiles = copy.deepcopy(profiles)
    fixtures.beneficiaries = copy.deepcopy(beneficiaries)
    fixtures.projection_ids = frozenset(projection)
    return fixtures


def approval_index(rows):
    check(type(rows) is list, 'FIXTURE_APPROVAL_SHAPE')
    result = {}
    binding = SOURCE_FIELDS | {'workspace_sha256', 'op', 'sim_day', 'advance_id', 'amount_krw'}
    for row in rows:
        check(shape(row, binding | {'role', 'approvals'})
              and row['op'] == 'post_recovery'
              and all(label(row[key], HEX_SHA) for key in ('workspace_sha256', 'source_cut'))
              and all(label(row[key]) for key in ('advance_id', 'claim_id', 'payee_label', 'role'))
              and nonnegative(row['sim_day']) and nonnegative(row['amount_krw']) and row['amount_krw'] > 0,
              'FIXTURE_APPROVAL_SHAPE')
        key = recovery.sha({field: row[field] for field in binding})
        check(key not in result, 'DUPLICATE_FIXTURE_APPROVAL')
        result[key] = (row['role'], row['approvals'])
    return result


def read_context(directory, workspace_hash, hashes):
    try:
        raw = (directory / CONTEXT_NAME).read_bytes()
    except OSError as exc:
        raise ComparisonError('FIXTURE_CONTEXT_UNREADABLE') from exc
    hashes['context_sha256'] = raw_sha(raw)
    expected = CONTEXT_PINS.get(workspace_hash)
    if expected is not None:
        check(hashes['context_sha256'] == expected, 'FIXTURE_CONTEXT_HASH_MISMATCH')
    context = loads(raw)
    check(shape(context, {'label', 'workspace_sha256', 'sim_day', 'historical', 'comparison', 'approvals'})
          and context['label'] == 'READ_ONLY_FIXTURE' and context['workspace_sha256'] == workspace_hash
          and nonnegative(context['sim_day']), 'FIXTURE_CONTEXT_BINDING')
    historical = fixture_set(context['historical'])
    current = fixture_set(context['comparison'])
    check(historical.beneficiaries == current.beneficiaries and historical.profiles == current.profiles
          and historical.projection_ids == current.projection_ids, 'FIXTURE_VIEWS_INCOMPLETE')
    return historical, current, context['sim_day'], approval_index(context['approvals'])


def restored_service(document, historical, options):
    storage = store.InMemoryStorage()
    storage.writer_instance = document['saved_by_instance']
    storage.save(copy.deepcopy(document['payload']), overlay=copy.deepcopy(store.overlay_section(document)))
    service = CapitalService(storage, producer=PinnedFsmProducer(copy.deepcopy(historical)),
                             setoff=DecisionNoteSetoff(options['terms'], options['policy']), **options)
    check(service.workspace_status == 'ACTIVE'
          and matches_workspace_state_digest(service.producer, document['payload']['state_digest'])
          and overlay.state_digest(overlay.fold(service.overlay_entries)) == document['overlay']['overlay_state']['digest'],
          'SCENARIO_RESTORE_MISMATCH')
    return service


def verify_f04_receipts(payload, historical):
    journal, receipts = payload['journal'], payload['receipts']
    accepted = {row['idempotency_key']: row for row in journal}
    for key, stored in receipts.items():
        receipt = stored['receipt']
        if receipt['outcome'] != 'ACCEPTED':
            continue
        result = receipt['result']
        target = result['credit']['advance_id']
        row = accepted.get(key)
        if row is not None:
            check(result['applied'] == row['op'] and target == row['advance_id']
                  and result['duplicate'] is False, 'APPROVAL_HISTORY_RECEIPT_MISMATCH')
            continue
        # F04 reconcile is the accepted read-only operation without a row.
        identity = {'operation_id': key, 'op': 'reconcile', 'advance_id': target, 'args': {}}
        cut = result.get('entry_count')
        check(result['applied'] == 'reconcile' and result['matched'] is True
              and result['effect'] is None and stored['fingerprint'] == digest(identity)
              and nonnegative(cut) and cut <= len(journal), 'APPROVAL_HISTORY_UNMAPPED_RECEIPT')
        machine = CreditMachine.restore(journal[:cut], historical)
        check(result['credit'] == machine.view(target)
              and matches_workspace_state_digest(machine, result['state_digest']),
              'APPROVAL_HISTORY_RECEIPT_MISMATCH')


def verify_default(entry, number, row, document, historical):
    payload, p = document['payload'], entry['payload']
    key = row['idempotency_key']
    receipt = payload['receipts'][key]['receipt']
    policy = p['policy']
    prefix = CreditMachine.restore(payload['journal'][:number - 1], historical)
    case = prefix.view(row['advance_id'])
    principal = case['outstanding_exposure']
    authority = recovery.authorize('organizer', p['command']['approvals'], principal, policy,
                                   p['command'].get('proposal_id'))
    check(entry['after_journal_index'] == number
          and p['f04_operation_id'] == key and p['advance_id'] == row['advance_id']
          and entry['sim_day'] == journal_day(document['overlay']['journal'], number - 1)
          and case['phase'] == 'DRAWN' and case['claim_id'] == p['claim_id']
          and case['beneficiary_role'] == p['beneficiary_role']
          and p['principal_krw'] == principal == receipt['result']['effect']['outstanding_exposure']
          and receipt['result']['credit']['outstanding_exposure'] == principal
          and receipt['result']['credit']['phase'] == 'DEFAULTED'
          and receipt['role'] == authority['role'] and receipt['role_provenance'] == ROLE_PROVENANCE
          and receipt.get('proposal_id') == authority.get('proposal_id')
          and p['authority'] == authority and receipt['approvals'] == authority['approvals']
          and receipt['recovery_authority'] == {'principal_krw': principal,
                                                'two_person_threshold_krw': policy['two_person_threshold_krw'],
                                                'policy_digest': policy['policy_digest']},
          'APPROVAL_HISTORY_DEFAULT_MISMATCH')
    return principal


def verify_tick_writeoffs(entries):
    by_id = {entry['overlay_id']: (i, entry) for i, entry in enumerate(entries)}
    seen = set()
    for i, entry in enumerate(entries):
        directive = entry['payload'].get('tick_directive') if entry['kind'] == overlay.KIND_CLOCK else None
        if directive is None:
            continue
        key = directive['operation_id']
        check(key in by_id and key not in seen, 'APPROVAL_HISTORY_TICK_WRITEOFF')
        seen.add(key)
        position, writeoff = by_id[key]
        command = {k: v for k, v in directive.items() if k != 'operation_id'} | {'op': 'post_writeoff'}
        check(position > i and writeoff['kind'] == 'WRITEOFF'
              and writeoff['sim_day'] == entry['sim_day']
              and writeoff['after_journal_index'] == entry['after_journal_index']
              and writeoff['payload']['command'] == command, 'APPROVAL_HISTORY_TICK_WRITEOFF')


def covered_overlay_amount(entry, prior, journal, historical):
    p, kind = entry['payload'], entry['kind']
    ref = p['advance_id']
    receipt = recovery.receipt(entry)
    case = CreditMachine.restore(journal[:entry['after_journal_index']], historical).view(ref)
    check(receipt['outcome'] == 'APPLIED' and receipt['sim_day'] == prior['sim_day']
          and case['claim_id'] == p['claim_id'] and case['beneficiary_role'] == p['beneficiary_role'],
          'APPROVAL_HISTORY_OVERLAY_MISMATCH')
    if kind == 'acceleration_event':
        amount = case['outstanding_exposure']
        check(case['phase'] == 'DRAWN' and amount == p['principal_krw'], 'APPROVAL_HISTORY_AMOUNT')
    else:
        pos = recovery.position(prior, ref)
        check(case['phase'] == 'DEFAULTED', 'APPROVAL_HISTORY_TARGET')
        if kind == 'WRITEOFF':
            amount = pos['principal_krw']
            check(amount == p['writeoff_principal_krw'], 'APPROVAL_HISTORY_AMOUNT')
        else:
            amount = p['command']['amount_krw']
            check(amount == p['amount_krw'] <= pos['claim_krw'], 'APPROVAL_HISTORY_AMOUNT')
    check(nonnegative(amount) and amount > 0, 'APPROVAL_HISTORY_AMOUNT')
    return amount


def history(document, historical, advances, day):
    payload, entries = document['payload'], document['overlay']['journal']
    journal = payload['journal']
    verify_f04_receipts(payload, historical)
    # The audit and fold already check that repeated IDs match the first entry.
    unique = list({entry['overlay_id']: entry for entry in entries}.values())
    verify_tick_writeoffs(unique)
    defaults = {ref: [] for ref in advances}
    for number, row in enumerate(journal, 1):
        if row['advance_id'] in defaults and row['op'] == 'default':
            defaults[row['advance_id']].append((number, row))

    covered = {ref: [] for ref in advances}
    slice_buckets = defaultdict(list)
    overlay_refs = []
    seen_defaults = set()
    command_kinds = {*recovery.KINDS, *slices.KINDS, overlay.KIND_CLOCK,
                     overlay.KIND_REPAYMENT, observation_record.KIND}
    for position, entry in enumerate(unique):
        p, kind, key = (entry[field] for field in ('payload', 'kind', 'overlay_id'))
        entry_day = entry['sim_day']
        if kind in command_kinds:
            overlay_refs.append({'overlay_id': key, 'kind': kind, 'sim_day': entry_day,
                                 'entry_sha256': recovery.sha(entry)})
        if kind in slices.KINDS:
            # Current audited SLICE_* records have a slice key only. A command
            # that tries to assert a new advance link must pass restore first.
            amount = p['amount_krw'] if kind == 'SLICE_RECOURSE' else p['slice_face_krw']
            if entry_day == day:
                slice_buckets[p['claim_id'], p['payee_label']].append({
                    'overlay_id': key, 'command': p['command']['op'], 'amount_krw': amount})
            continue
        ref = p.get('advance_id')
        if kind not in recovery.KINDS or ref not in advances:
            continue
        if kind == 'default_anchor':
            check(len(defaults[ref]) == 1 and ref not in seen_defaults, 'APPROVAL_HISTORY_DEFAULT_LINK')
            number, row = defaults[ref][0]
            amount = verify_default(entry, number, row, document, historical)
            seen_defaults.add(ref)
        else:
            amount = covered_overlay_amount(entry, overlay.fold(unique[:position]), journal, historical)
        if entry_day == day:
            covered[ref].append({'overlay_id': key, 'command': p['command']['op'], 'amount_krw': amount})
    check(seen_defaults == set(advances), 'APPROVAL_HISTORY_DEFAULT_LINK')
    recorded = {'f04': [{'operation_id': key, 'outcome': row['receipt']['outcome'],
                         'sha256': recovery.sha(row)} for key, row in sorted(payload['receipts'].items())],
                'overlay': overlay_refs}
    return covered, [{'claim_id': claim, 'payee_label': payee, 'commands': commands,
                      'accepted_total_krw': sum(item['amount_krw'] for item in commands)}
                     for (claim, payee), commands in sorted(slice_buckets.items())], recorded


VIEW_MONEY_FIELDS = ('gross', 'receivable_open', 'confirmed_cash', 'non_cash_accounted',
                     'distributed_cash', 'undistributed_cash', 'recovery_due',
                     'refund_face', 'refund_accepted', 'refund_outstanding',
                     'pg_adjustment_outstanding')
LINE_MONEY_FIELDS = ('face', 'distributed', 'cancelled_unpaid', 'recovery_due', 'outstanding')
POLICY_FIELDS = {'kind', 'fee_bps', 'residual_payee', 'fee_payee'}
SETTLEMENT_FALSE_FLAGS = ('legal_debtor_bound', 'admission_granted', 'right_cancelled',
                          'bank_debit_observed', 'external_return_closed', 'funds_executed')


def ident(value):
    return type(value) is str and 0 < len(value) <= 100 and value.strip() == value


def check_view_invariant(claim, view=None):
    """Replay the pinned settlement view's own invariant on a read-only fixture.

    The comparison view is caller-supplied, so quote nothing unless its cash is
    internally possible: policy faces match the pinned split, confirmed cash
    plus non-cash receipts equal the accounted statement gross, distributions
    respect distribution_order, and every obligation and refund line agrees.
    """
    check(type(claim) is dict
          and claim.get('provenance') == 'MOCK_SETTLEMENT_ONLY'
          and claim.get('currency') == 'KRW'
          and ident(claim.get('claim_id')) and ident(claim.get('trade_id'))
          and ident(claim.get('debtor_role'))
          and all(nonnegative(claim.get(name)) for name in VIEW_MONEY_FIELDS)
          and claim['gross'] > 0
          and type(claim.get('fixture_reclassified')) is bool
          and claim.get('distribution_blocked') is False
          and all(claim.get(flag) is False for flag in SETTLEMENT_FALSE_FLAGS),
          'SOURCE_CASH_MISMATCH')
    policy = claim.get('policy')
    check(type(policy) is dict and set(policy) == POLICY_FIELDS
          and policy['kind'] == 'PRIMARY_FEE_BPS'
          and type(policy['fee_bps']) is int and 0 <= policy['fee_bps'] <= 10000
          and label(policy['residual_payee']) and label(policy['fee_payee'])
          and policy['residual_payee'] != policy['fee_payee'],
          'SOURCE_CASH_MISMATCH')
    fee = claim['gross'] * policy['fee_bps'] // 10000
    expected_faces = {payee: amount for payee, amount in (
        (policy['residual_payee'], claim['gross'] - fee), (policy['fee_payee'], fee)) if amount > 0}
    lines = claim.get('obligations')
    check(type(lines) is list
          and all(type(line) is dict and label(line.get('payee'))
                  and all(nonnegative(line.get(name)) for name in LINE_MONEY_FIELDS)
                  and line['face'] > 0
                  for line in lines), 'SOURCE_CASH_MISMATCH')
    by_payee = {line['payee']: line for line in lines}
    check(len(by_payee) == len(lines)
          and {payee: line['face'] for payee, line in by_payee.items()} == expected_faces,
          'SOURCE_CASH_MISMATCH')
    statement_gross = claim['gross'] - claim['receivable_open']
    distributed = sum(line['distributed'] for line in lines)
    outstanding = sum(line['outstanding'] for line in lines)
    check(all(line['outstanding'] == line['face'] - line['distributed'] - line['cancelled_unpaid']
              and line['recovery_due'] <= line['distributed'] for line in lines)
          and sum(line['face'] for line in lines) == claim['gross']
          and claim['confirmed_cash'] + claim['non_cash_accounted'] == statement_gross
          and 0 <= statement_gross <= claim['gross']
          and claim['distributed_cash'] == distributed <= claim['confirmed_cash']
          and claim['undistributed_cash'] == claim['confirmed_cash'] - distributed
          and claim['recovery_due'] == sum(line['recovery_due'] for line in lines)
          and 0 <= claim['refund_accepted'] <= claim['refund_face'] <= claim['gross']
          and claim['refund_outstanding'] == claim['refund_face'] - claim['refund_accepted']
          and claim['pg_adjustment_outstanding'] == claim['refund_accepted'],
          'SOURCE_CASH_MISMATCH')
    order = claim.get('distribution_order')
    if order is None:
        check(distributed == 0, 'SOURCE_CASH_MISMATCH')
    else:
        check(type(order) is list and len(order) == len(set(order))
              and set(order) == set(by_payee), 'SOURCE_CASH_MISMATCH')
        partial_seen = False
        for payee in order:
            line = by_payee[payee]
            check(not (partial_seen and line['distributed'] > 0), 'SOURCE_CASH_MISMATCH')
            if line['distributed'] < line['face']:
                partial_seen = True
    if claim['fixture_reclassified']:
        check(claim['refund_face'] == claim['gross']
              and claim.get('refund_bearer_policy') == 'FIXTURE_FULL_GROSS_RECLASS'
              and ident(claim.get('refund_beneficiary'))
              and all(line['outstanding'] == 0 and line['recovery_due'] == line['distributed']
                      for line in lines), 'SOURCE_CASH_MISMATCH')
    else:
        expected_bearer = 'REQUESTER' if claim['refund_face'] > 0 else 'NONE'
        beneficiary_ok = (ident(claim.get('refund_beneficiary'))
                          if claim['refund_face'] > 0 else claim.get('refund_beneficiary') is None)
        check(claim.get('refund_bearer_policy') == expected_bearer and beneficiary_ok
              and all(line['cancelled_unpaid'] == 0 and line['recovery_due'] == 0 for line in lines)
              and claim['confirmed_cash'] - distributed <= outstanding, 'SOURCE_CASH_MISMATCH')
    if view is not None:
        phase = view.get('phase')
        check(type(view) is dict and phase in ('CAPTURED', 'COMMITTED')
              and view.get('terminal') is False
              and view.get('provenance') == 'MOCK_SETTLEMENT_ONLY'
              and view.get('settlement_id') == claim['claim_id']
              and view.get('trade_id') == claim['trade_id']
              and view.get('debtor_role') == claim['debtor_role']
              and view.get('currency') == 'KRW'
              and view.get('gross') == claim['gross']
              and view.get('policy') == claim['policy']
              and view.get('durable') is False
              and view.get('provider_authorization_executed') is False
              and all(view.get(flag) is False for flag in SETTLEMENT_FALSE_FLAGS)
              and nonnegative(view.get('accepted_entries')),
              'SOURCE_CASH_MISMATCH')
        if phase == 'CAPTURED':
            check(statement_gross == 0 and order is None
                  and view.get('commit_movement_id') is None
                  and view['accepted_entries'] >= 3, 'SOURCE_CASH_MISMATCH')
        else:
            check(statement_gross > 0 and ident(view.get('commit_movement_id'))
                  and view['accepted_entries'] >= 4, 'SOURCE_CASH_MISMATCH')


def check_view_progression(earlier, later, earlier_view=None, later_view=None):
    """Require later settlement state to be reachable from earlier in MockSettlement."""
    before = {line['payee']: line for line in earlier['obligations']}
    after = {line['payee']: line for line in later['obligations']}
    check(later['claim_id'] == earlier['claim_id']
          and later['trade_id'] == earlier['trade_id']
          and later['debtor_role'] == earlier['debtor_role']
          and later['gross'] == earlier['gross']
          and later['policy'] == earlier['policy']
          and set(after) == set(before)
          and later['confirmed_cash'] >= earlier['confirmed_cash']
          and later['non_cash_accounted'] >= earlier['non_cash_accounted']
          and later['receivable_open'] <= earlier['receivable_open']
          and later['distributed_cash'] >= earlier['distributed_cash']
          and later['refund_face'] >= earlier['refund_face']
          and later['refund_accepted'] >= earlier['refund_accepted']
          and (earlier['refund_beneficiary'] is None
               or later['refund_beneficiary'] == earlier['refund_beneficiary'])
          and (earlier['distribution_order'] is None
               or later['distribution_order'] == earlier['distribution_order'])
          and all(after[p]['face'] == before[p]['face']
                  and after[p]['distributed'] >= before[p]['distributed']
                  and after[p]['cancelled_unpaid'] >= before[p]['cancelled_unpaid']
                  and after[p]['recovery_due'] >= before[p]['recovery_due']
                  and after[p]['outstanding'] <= before[p]['outstanding']
                  for p in before),
          'SOURCE_CASH_MISMATCH')
    if later['distributed_cash'] > earlier['distributed_cash']:
        check(later['distributed_cash'] >= earlier['confirmed_cash'], 'SOURCE_CASH_MISMATCH')
    if earlier['fixture_reclassified']:
        check(later['fixture_reclassified'] is True
              and all(after[p] == before[p] for p in before), 'SOURCE_CASH_MISMATCH')
    elif earlier['refund_face'] > 0:
        check(later['fixture_reclassified'] is False, 'SOURCE_CASH_MISMATCH')
    if earlier_view is not None and later_view is not None:
        check(later_view['accepted_entries'] >= earlier_view['accepted_entries']
              and (earlier_view['phase'] != 'COMMITTED'
                   or (later_view['phase'] == 'COMMITTED'
                       and later_view['commit_movement_id'] == earlier_view['commit_movement_id'])),
              'SOURCE_CASH_MISMATCH')


def classify_observations(service, historical, current, state):
    """Resolve every line once, including unrequested primaries and deductions."""
    by_claim = {}
    payee_map = service.setoff._value('additional_margin')['beneficiary_payee_map']
    for key, view in current.rows.items():
        claim = view['claim']
        then_view = historical.rows[key]
        then = then_view['claim']
        beneficiary = current.beneficiary(key)
        check(beneficiary in payee_map and claim['gross'] == then['gross'], 'FIXTURE_VIEW_IDENTITY')
        case = {'settlement_id': key, 'beneficiary_role': beneficiary,
                'phase': 'DEFAULTED', 'outstanding_exposure': 0}
        facts, quote = service.setoff._quote(case, claim, None)
        check(quote['status'] == 'BOUND', 'SOURCE_CLASSIFICATION_UNKNOWN')
        lines = {line['payee']: line for line in facts['lines']}
        before = {line['payee']: line for line in then['obligations']}
        check(len(lines) == len(facts['lines']) == len(then['obligations']) and set(lines) == set(before)
              and all(line['class'] is not None and line['face'] == before[payee]['face']
                      and line['distributed'] >= before[payee]['distributed']
                      and line['recovery_due'] <= line['distributed'] <= line['face']
                      for payee, line in lines.items()), 'SOURCE_LINES_INCOMPLETE')
        # Both fixture cuts must satisfy the pinned settlement invariant and
        # monotonic MockSettlement progression before any quote reads them.
        check_view_invariant(then, then_view)
        check_view_invariant(claim, view)
        check_view_progression(then, claim, then_view, view)
        check(sum(line['distributed'] for line in lines.values()) == facts['distributed_cash']
              and facts['distributed_cash'] + facts['undistributed_cash'] == facts['confirmed_cash']
              and sum(line['recovery_due'] for line in lines.values()) == facts['recovery_due'],
              'SOURCE_CASH_MISMATCH')
        by_claim[key] = lines

    for row in service.machine.export_journal():
        if row['op'] != 'offer':
            continue
        face = row['body']['face']
        target = current.rows.get(face['claim_id'])
        check(target is not None, 'FIXTURE_VIEWS_INCOMPLETE')
        check_view_invariant(face)
        check_view_progression(face, target['claim'])

    for entry in service.overlay_entries:
        p = entry['payload']
        if entry['kind'] == 'RECOVERY':
            src, quote = p['source_ref'], p['quote_witness']
            line = by_claim[src['claim_id']][src['payee_label']]
            check(line['distributed'] >= quote['distributed_krw'], 'SOURCE_DISTRIBUTION_REGRESSION')
            check(line['recovery_due'] >= quote['recovery_due_krw'], 'SOURCE_CASH_MISMATCH')
        if entry['kind'] in slices.KINDS:
            for claim_id, observation in p['witness']['observations'].items():
                observed_claim = current.rows[claim_id]['claim']
                check(observed_claim['refund_face'] >= observation['refund_face_krw']
                      and (not observation['fixture_reclassified'] or observed_claim['fixture_reclassified']),
                      'SOURCE_CASH_MISMATCH')
                for payee, line in observation['lines'].items():
                    current_line = by_claim[claim_id][payee]
                    check(current_line['distributed'] >= line['distributed'], 'SOURCE_DISTRIBUTION_REGRESSION')
                    check(current_line['face'] == line['face']
                          and current_line['recovery_due'] >= line['recovery_due']
                          and current_line['outstanding'] <= line['outstanding'],
                          'SOURCE_CASH_MISMATCH')
    for row in slices.registry(state).values():
        check(row['beneficiary_role'] == current.beneficiary(row['claim_id'])
              and by_claim[row['claim_id']][row['payee_label']]['counted'], 'HOLDER_IDENTITY_UNKNOWN')
    return by_claim


def source_witness(state, source, lines, scenario_consumption):
    claim, payee = source['claim_id'], source['payee_label']
    line = lines[claim][payee]
    distributed, eligible = line['distributed'], line['eligible_krw']
    recovered = state.get('recovery', {}).get('sources', {}).get(recovery.source_key(claim, payee), 0)
    recourse = slices.recourse_consumed(state, claim, payee)
    registry = slices.registry(state)
    resolved = {key: row for key, row in registry.items() if row['status'] == 'RESOLVED'}
    retained = slices.held_on_line({'claim_slices': {'slices': resolved}}, claim, payee, distributed)
    held = slices.held_on_line(state, claim, payee, distributed)
    historical = recovered - scenario_consumption + recourse
    available = slices.source_available(state, claim, payee, eligible, distributed)
    check(recovered >= scenario_consumption
          and scenario_consumption <= max(0, eligible - historical - held)
          and available == max(0, eligible - historical - held - scenario_consumption),
          'SOURCE_CONSERVATION_MISMATCH')
    return {'source_ref': source, 'distributed_krw': distributed, 'recovery_due_krw': line['recovery_due'],
            'O_eligible_cash_krw': eligible, 'C_historical_consumption_krw': historical,
            'historical_advance_recovery_krw': recovered - scenario_consumption,
            'historical_slice_recourse_krw': recourse, 'H_holder_protected_krw': held,
            'active_holder_krw': held - retained, 'retained_resolved_holder_krw': retained,
            'R_scenario_consumption_krw': scenario_consumption, 'available_krw': available}


def scenario_inputs(service, state, sources, advances, current, lines, competition):
    for source in sources.values():
        key, payee = source['claim_id'], source['payee_label']
        request_check(key in lines and payee in lines[key], 'UNKNOWN_SOURCE')
        request_check(source['source_cut'] == recovery.sha(current.rows[key]['claim']), 'SOURCE_CUT_MISMATCH')
    subjects = {}
    common = Counter()
    offer_faces = {row['advance_id']: row['body']['face'] for row in service.machine.export_journal()
                   if row['op'] == 'offer'}
    for ref, attempts in advances.items():
        request_check(ref in service.case_fixtures, 'UNKNOWN_ADVANCE')
        case = service.machine.view(ref)
        request_check(case['phase'] == competition['population']['state'], 'ADVANCE_NOT_DEFAULTED')
        a = recovery.anchor(state, ref)
        check(a is not None, 'APPROVAL_HISTORY_DEFAULT_LINK')
        claim, beneficiary = case['claim_id'], case['beneficiary_role']
        check(case['settlement_id'] == claim == a['claim_id']
              and beneficiary == a['beneficiary_role'] == current.beneficiary(claim), 'PRIMARY_IDENTITY_UNKNOWN')
        # Even if the two fixture views agree, the original offer must
        # independently bind every primary obligation and its face.
        offered = offer_faces[ref]['obligations']
        check(len(offered) == len(lines[claim])
              and {line['payee']: line['face'] for line in offered}
              == {payee: line['face'] for payee, line in lines[claim].items()}, 'PRIMARY_LINES_INCOMPLETE')
        check(a['policy'] == service.recovery_policy
              and a['policy']['terms_version'] == state['terms_binding']['terms_version']
              and state['terms_binding']['status'] == service.terms.top, 'RECOVERY_POLICY_MISMATCH')
        request_check(recovery.position(state, ref)['claim_krw'] > 0, 'NO_RECOVERABLE_CLAIM')
        subject, = service._overlay_subjects(service.overlay_entries, advance_id=ref)
        check(advance_phase(state, ref) in competition['population']['phases'], 'NOT_BOUND')
        subjects[ref] = subject
        for attempt in attempts:
            source_id = attempt['source_id']
            source = sources[source_id]
            key = source['claim_id']
            if beneficiary == current.beneficiary(key) and lines[key][source['payee_label']]['counted']:
                common[source_id] += 1
    request_check(any(count >= 2 for count in common.values()), 'NO_ELIGIBLE_SHARED_SOURCE')
    return subjects


def evaluate_approval(service, approval_policy, approvals, binding, historical_total, scenario_total):
    rule = approval_policy['labels']
    role, labels = approvals.get(recovery.sha(binding), (None, None))
    threshold = service.recovery_policy['two_person_threshold_krw']
    tested = historical_total + scenario_total + binding['amount_krw']
    required = rule['required_when_triggered'] if tested > threshold else rule['min_labels']
    pattern = re.compile(rule['pattern'])
    reason = None
    count = None
    if role is None:
        reason = 'TWO_PERSON_REQUIRED' if tested > threshold else 'APPROVAL_EVIDENCE_MISSING'
    else:
        try:
            require(service.authorizer, Principal(role), OVERLAY_COMMAND)
        except ApiError as exc:
            reason = exc.code
        if reason is None:
            valid = (type(labels) is list and rule['min_labels'] <= len(labels) <= rule['max_labels']
                     and all(shape(item, {'approver_label'}) and label(item['approver_label'], pattern)
                             for item in labels))
            if not valid or len({item['approver_label'] for item in labels}) != len(labels):
                reason = 'APPROVAL_LABELS_INVALID'
            else:
                count = len(labels)
                try:
                    recovery.authorize(role, labels, tested, service.recovery_policy)
                except recovery.RecoveryError as exc:
                    reason = exc.code
                if count < required and reason is None:
                    reason = 'TWO_PERSON_REQUIRED'
    evaluation = {
        'binding_sha256': recovery.sha(binding), 'bucket': [binding['advance_id'], binding['sim_day']],
        'historical_accepted_krw': historical_total, 'scenario_accepted_krw': scenario_total,
        'prior_accepted_krw': historical_total + scenario_total, 'tested_krw': tested,
        'threshold_krw': threshold, 'threshold_ref': approval_policy['threshold']['threshold_ref'],
        'required_labels': required, 'distinct_labels': count, 'satisfied': reason is None,
        'reason': reason,
    }
    return evaluation, role, labels


def advance_phase(state, ref):
    return 'POST_DEFAULT' if recovery.recovered(state, ref)['writeoff_sim_day'] is None else 'POST_WRITEOFF'


def attempt_quote(service, state, subject, source, lines, opening, consumed):
    case = subject['case']
    claim, payee = source['claim_id'], source['payee_label']
    primary = case['claim_id']
    fixtures = service.fixtures
    beneficiary = case['beneficiary_role']
    observed = {key: view for key, view in fixtures.rows.items() if fixtures.beneficiary(key) == beneficiary}
    quotes = recovery.source_quotes(state, subject, observed, service.setoff)
    quote = next((item for item in quotes if item['source_ref'] == source), None)
    primaries = []
    for primary_payee, line in sorted(lines[primary].items()):
        if not line['counted']:
            continue
        ref = {'claim_id': primary, 'payee_label': primary_payee,
               'source_cut': recovery.sha(observed[primary]['claim'])}
        witness = source_witness(state, ref, lines, consumed[primary, primary_payee])
        primaries.append(witness)
        if witness['available_krw']:
            check(any(q['source_ref'] == ref and q['available_krw'] == witness['available_krw'] for q in quotes),
                  'PRIMARY_QUOTE_UNAVAILABLE')

    if fixtures.beneficiary(claim) != beneficiary:
        return quote, primaries, 'REFUSED', 'BENEFICIARY_MISMATCH'
    if not lines[claim][payee]['counted']:
        return quote, primaries, 'REFUSED', 'SOURCE_CLASSIFICATION_INELIGIBLE'
    if claim != primary and any(item['available_krw'] > 0 for item in primaries):
        return quote, primaries, 'REFUSED', 'RECOVERY_WATERFALL_ORDER'
    if opening['claim_krw'] == 0:
        return quote, primaries, 'NO_EFFECT', 'CLAIM_SATISFIED'
    if opening['source_available_krw'] == 0:
        return quote, primaries, 'NO_EFFECT', 'SOURCE_EXHAUSTED'
    check(quote is not None and quote['available_krw'] == opening['source_available_krw']
          and quote['claim_due_krw'] == opening['claim_krw']
          and nonnegative(quote['amount_krw']), 'RECOVERY_QUOTE_UNAVAILABLE')
    if quote['amount_krw'] == 0:
        return quote, primaries, 'NO_EFFECT', 'ZERO_QUOTE_LIMIT'
    return quote, primaries, None, None


def operation_id(scenario_id, ordinal, workspace_hash, used):
    nonce = 0
    while True:
        key = 'rehearsal-' + recovery.sha([workspace_hash, scenario_id, ordinal, nonce])
        if key not in used:
            used.add(key)
            return key
        nonce += 1


def run_scenario(service, scenario, sources, advances, subjects, lines, covered, approvals, approval_policy, workspace_hash):
    entries = service.overlay_entries
    starting_state = overlay.fold(entries)
    state, day = starting_state, starting_state['sim_day']
    f04_digest = service.machine.state_digest()
    receipt_digest = recovery.sha(service.receipts)
    used = set(service.receipts) | {entry['overlay_id'] for entry in entries}
    traces, scenario_receipts = [], []
    consumed = Counter()
    recovered = Counter()
    refused = Counter()
    allocated = {ref: Counter() for ref in advances}
    historical = {ref: sum(record['amount_krw'] for record in records) for ref, records in covered.items()}
    source_opening = {key: source_witness(state, src, lines, 0) for key, src in sources.items()}

    for ref in scenario['order']:
        subject = subjects[ref]
        primary = subject['case']['claim_id']
        ordered = sorted(advances[ref], key=lambda row: sources[row['source_id']]['claim_id'] != primary)
        for attempt in ordered:
            ordinal, source_id = len(traces) + 1, attempt['source_id']
            source = sources[source_id]
            line = (source['claim_id'], source['payee_label'])
            phase = advance_phase(state, ref)
            ceiling = attempt['requested_ceiling_krw']
            opening = {'claim_krw': recovery.position(state, ref)['claim_krw'],
                       'source_available_krw': source_witness(state, source, lines, consumed[line])['available_krw']}
            quote, primaries, status, reason = attempt_quote(service, state, subject, source, lines, opening, consumed)
            candidate = None
            evaluation, allocation, receipt_ref = None, None, None
            amount = 0
            if status is None:
                candidate = min(ceiling, opening['claim_krw'], quote['amount_krw'], opening['source_available_krw'])
                binding = {**source, 'workspace_sha256': workspace_hash, 'op': 'post_recovery',
                           'sim_day': day, 'advance_id': ref, 'amount_krw': candidate}
                evaluation, role, labels = evaluate_approval(service, approval_policy, approvals, binding,
                                                            historical[ref], recovered[ref])
                reason = evaluation['reason']
                if reason is None:
                    key = operation_id(scenario['scenario_id'], ordinal, workspace_hash, used)
                    try:
                        receipt = service.overlay_command({
                            'instance_id': service.instance_id, 'operation_id': key,
                            'op': 'post_recovery', 'advance_ref': ref, 'at_sim_day': day,
                            'amount_krw': candidate, 'source_ref': source, 'quote_ref': quote['quote_ref'],
                            'approvals': labels}, role=role)
                    except ApiError as exc:
                        if exc.code != 'SIMULATION_CAPACITY':
                            raise ComparisonError('RECOVERY_COMMAND_' + exc.code) from exc
                        reason = exc.code
                    else:
                        posted = receipt['entry']
                        amount, allocation = posted['amount_krw'], posted.get('allocation')
                        check(receipt['outcome'] == 'APPLIED' and receipt['transport_duplicate'] is False
                              and posted['source_ref'] == source and posted['advance_id'] == ref
                              and posted['phase'] == phase and amount == candidate
                              and ((allocation is None and phase == 'POST_WRITEOFF')
                                   or (allocation is not None and sum(allocation.values()) == amount)),
                              'SCENARIO_RECEIPT_MISMATCH')
                        receipt_ref = receipt['operation_id']
                        scenario_receipts.append({k: v for k, v in receipt.items()
                                                  if k not in ('instance_id', 'recorded_posting', 'label')}
                                                 | {'label': 'SIMULATED_SCENARIO_RECEIPT',
                                                    'persisted': False, 'executionAuthorized': False})
                        recovered[ref] += amount
                        consumed[line] += amount
                        if allocation is not None:
                            allocated[ref].update(allocation)
                        state = overlay.fold(service.overlay_entries)
                status = 'SIMULATED' if reason is None else 'REFUSED'
            elif status == 'NO_EFFECT':
                candidate = 0
            closing = {'claim_krw': recovery.position(state, ref)['claim_krw'],
                       'source_available_krw': source_witness(state, source, lines, consumed[line])['available_krw']}
            check(all(closing[key] == opening[key] - amount for key in opening), 'STEP_CONSERVATION_MISMATCH')
            if status == 'REFUSED':
                refused[reason] += 1
            traces.append({'scenario_id': scenario['scenario_id'], 'ordinal': ordinal, 'advance_id': ref,
                           'source_id': source_id, 'source_ref': source, 'phase': phase,
                           'waterfall_step': recovery.waterfall(state, ref)[line[0] != primary],
                           'requested_ceiling_krw': ceiling, 'candidate_krw': candidate,
                           'quote': quote, 'primary_witnesses': primaries, 'approval': evaluation,
                           'opening': opening, 'closing': closing, 'recovery_krw': amount,
                           'allocation': allocation, 'scenario_receipt_ref': receipt_ref,
                           'status': status, 'reason': reason})

    sources_summary = {}
    for key, source in sources.items():
        amount = consumed[source['claim_id'], source['payee_label']]
        ending = source_witness(state, source, lines, amount)
        check(source_opening[key]['available_krw'] - amount == ending['available_krw'],
              'SOURCE_CONSERVATION_MISMATCH')
        sources_summary[key] = {'opening': source_opening[key], 'closing': ending,
                                'consumption_krw': amount, 'remainder_krw': ending['available_krw']}
    total = sum(recovered.values())
    check(total == sum(row['consumption_krw'] for row in sources_summary.values())
          and f04_digest == service.machine.state_digest() and receipt_digest == recovery.sha(service.receipts)
          and service.overlay_entries[:len(entries)] == entries and state['sim_day'] == day,
          'SCENARIO_CONSERVATION_MISMATCH')
    advances_summary = {
        ref: {'recovery_krw': recovered[ref], 'residual_claim_krw': recovery.position(state, ref)['claim_krw'],
              'f04_phase': service.machine.view(ref)['phase'], 'recovery_phase': advance_phase(state, ref),
              'allocation': (None if advance_phase(state, ref) == 'POST_WRITEOFF'
                             else {key: allocated[ref][key] for key in ALLOCATION_FIELDS})}
        for ref in advances
    }
    return {**scenario, 'attempts': traces, 'scenario_receipts': scenario_receipts,
            'scenario_receipts_sha256': recovery.sha(scenario_receipts),
            'advances': advances_summary, 'sources': sources_summary, 'total_recovery_krw': total,
            'exhausted_sources': [key for key, row in sources_summary.items() if row['remainder_krw'] == 0],
            'refusals': dict(refused), 'starting_f04_digest': f04_digest,
            'starting_overlay_digest': overlay.state_digest(starting_state),
            'closing_f04_digest': service.machine.state_digest(), 'closing_overlay_digest': overlay.state_digest(state)}


def pairwise(scenarios):
    def difference(earlier, later, measures):
        return {key: {name: row[name] - later[key][name] for name in measures} for key, row in earlier.items()}

    return [{'earlier': first['scenario_id'], 'later': second['scenario_id'],
             'advances': difference(first['advances'], second['advances'], ('recovery_krw', 'residual_claim_krw')),
             'sources': difference(first['sources'], second['sources'], ('consumption_krw', 'remainder_krw')),
             'total_recovery_krw': first['total_recovery_krw'] - second['total_recovery_krw']}
            for first, second in combinations(scenarios, 2)]


def compare_workspace(directory, spec_path):
    """Return canonicalizable simulation evidence from one capture of each input."""
    directory = Path(directory)
    report = {'label': 'SIMULATED_DISPOSABLE_COMPARISON', 'provisional': True, 'persisted': False,
              'executionAuthorized': False, 'funds_executed': False, 'fixture_label': 'READ_ONLY_FIXTURE',
              'contract': None, 'sim_day': None, 'scenarios': None, 'totals': None, 'pairwise_deltas': None,
              'audit': None, 'recorded_receipts': None, 'approval_history': None}
    hashes = report['hashes'] = dict.fromkeys((
        'workspace_sha256', 'payload_sha256', 'request_sha256', 'canonical_request_sha256',
        'context_sha256', 'policy_sha256', 'terms_sha256', 'recorded_receipts_sha256',
        'f04_journal_sha256', 'overlay_journal_sha256'))
    try:
        try:
            raw_workspace = store.read_regular_bytes(directory / store.FILE_NAME)
        except OSError as exc:
            raise ComparisonError('WORKSPACE_UNREADABLE') from exc
        hashes['workspace_sha256'] = raw_sha(raw_workspace)
        try:
            raw_spec = Path(spec_path).read_bytes()
        except OSError as exc:
            raise ComparisonError('SPEC_UNREADABLE', status='REFUSED') from exc
        hashes['request_sha256'] = raw_sha(raw_spec)
        competition, approval_policy = adopted_entries()
        report['contract'] = competition['population']['contract']
        check(competition['authority']['result_label'] == report['label'], 'NOT_BOUND')
        spec, sources, advances = parse_spec(raw_spec, competition)
        hashes['canonical_request_sha256'] = recovery.sha(spec)
        report['sim_day'] = spec['sim_day']
        historical, current, day, approvals = read_context(directory, hashes['workspace_sha256'], hashes)
        request_check(day == spec['sim_day'], 'SIM_CLOCK_STALE')
        options = capture_service_options()
        terms = options['terms']
        hashes['terms_sha256'] = recovery.sha(terms.items)
        hashes['policy_sha256'] = recovery.sha({
            **{key: options[key] for key in ('recovery_policy', 'slice_policy', 'overlay_bounds', 'repayment_bounds')},
            'terms': hashes['terms_sha256'], 'settlement': options['policy'].policy_digest,
            'competition': competition, 'approval': approval_policy})
        report['legal_effect'] = competition['sources']['legal_effect']
        report['setoff_holder_basis'] = competition['sources']['inherited_setoff_and_holder_priority_basis']
        audit = audit_workspace_bytes(raw_workspace, workspace=store.FILE_NAME, fixtures=historical,
                                      service_options=options)
        report['audit'] = {key: audit[key] for key in ('ok', 'reason', 'failed_check', 'checks', 'recon_status')}
        check(audit['ok'], 'WORKSPACE_AUDIT_FAILED')
        document = loads(raw_workspace)
        payload, section = document['payload'], store.overlay_section(document)
        check(section is not None, 'DATED_OVERLAY_REQUIRED')
        hashes['payload_sha256'] = document['payload_sha256']
        hashes['recorded_receipts_sha256'] = recovery.sha(payload['receipts'])
        hashes['f04_journal_sha256'] = recovery.sha(payload['journal'])
        hashes['overlay_journal_sha256'] = recovery.sha(section['journal'])
        state = section['overlay_state']['state']
        check(state['sim_day'] == day, 'FIXTURE_DAY_MISMATCH')
        service = restored_service(document, historical, options)
        lines = classify_observations(service, historical, current, state)
        subjects = scenario_inputs(service, state, sources, advances, current, lines, competition)
        covered, slice_buckets, report['recorded_receipts'] = history(document, historical, advances, day)
        report['approval_history'] = {
            'threshold_krw': options['recovery_policy']['two_person_threshold_krw'],
            'threshold_ref': approval_policy['threshold']['threshold_ref'],
            'terms_sha256': hashes['terms_sha256'],
            'advances': {ref: {'commands': commands, 'accepted_total_krw': sum(row['amount_krw'] for row in commands)}
                         for ref, commands in covered.items()},
            'standalone_slice_buckets': slice_buckets}
        results = []
        for index, scenario in enumerate(spec['scenarios']):
            if index:
                service = restored_service(document, historical, options)
            # Rebind only reads on the producer. The already-replayed F04 book
            # retains its historical fixture port and is frozen during posting.
            service.producer.fixtures = copy.deepcopy(current)
            results.append(run_scenario(service, scenario, sources, advances, subjects, lines, covered,
                                        approvals, approval_policy, hashes['workspace_sha256']))
        report.update(status='COMPLETE', reason=None, scenarios=results, pairwise_deltas=pairwise(results),
                      totals={row['scenario_id']: row['total_recovery_krw'] for row in results})
    except ComparisonError as exc:
        report.update(status=exc.status, reason=exc.reason)
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError, CreditError,
            RecursionError, store.WorkspaceError, ApiError):
        report.update(status='UNSUPPORTED', reason='EVIDENCE_UNREADABLE')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--spec', type=Path, required=True)
    args = parser.parse_args(argv)
    report = compare_workspace(args.workspace, args.spec)
    sys.stdout.buffer.write(store.canonical_bytes(report) + b'\n')
    return 0 if report['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
