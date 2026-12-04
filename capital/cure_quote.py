"""Minimum-cure quote for a recorded simulated margin call.

SIMULATED read-only advisory (cure-quote-scope-decision,
docs/decisions/CAPITAL_MINIMUM_CURE_QUOTE.md). For one identified drawn
advance under a recorded CALLED margin state the quote computes:

- `required_principal_reduction_krw` (R): the smallest integer principal
  reduction in [0, outstanding] that makes the existing `margin.measure`
  predicate true, preserving the borrowing base, thresholds, rounding and
  equality treatment of that predicate.
- `posted_interest_due_krw` (I): unpaid posted contractual and
  default-interest dues the existing pre-default waterfall consumes before
  principal, with the accrual witness numerator/denominator retained so the
  sub-won carry stays visible.
- `gross_repayment_resources_krw` (G), `held_cash_applied_krw` (A) and
  `minimum_new_cash_krw` (N): G = I + R when R > 0, A = min(H, G),
  N = G - A, where H is the recorded unconsumed held cash of the same
  advance (`overlay.repayment_position`). When R = 0, G = A = N = 0 and the
  outstanding interest stays disclosed.

Independence: the quote is a pure read of captured inputs. Sufficiency and
minimality are verified by applying the existing `post_repayment` command on
disposable service copies restored from the same captured state. The source
journal, receipts, sim_day clock and workspace bytes stay unchanged.
`recorded_cure` reports the folded margin
status and is never synthesized from the quote; a recorded CURE requires the
existing tick ordering. Three conclusions are separate:
`arithmetic_sufficient`, `command_admissibility` and `recorded_cure`.

All policy constants come from the adopted decision notes at quote time;
this module copies no financial literals. Quotes require the six adopted
policy values supported by this evaluator. Unsupported bindings return
NOT_BOUND with named reasons.

CLI: `python3 -m capital.cure_quote [--scenario ID | --list]` over the
bounded SCENARIOS registry of built-in disposable books. Canonical JSON on
stdout; exit 0 when evaluated, 1 on internal failure, 2 on misuse.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import sys
from dataclasses import dataclass
from itertools import count

from capital import __version__, margin, overlay, recovery
from capital.auth import DEFAULT_ROLE, OVERLAY_COMMAND, Decision, LocalRoleAuthorizer, Principal
from capital.export import strip_volatile
from capital.idp_fake import FakeIdpAuthorizer
from capital.producer import PinnedFsmProducer
from capital.resources import as_resource, note_path, read_note
from capital.service import ApiError, CapitalService, _F04_DOMAIN
from capital.store import canonical_bytes
from capital.terms import BPS_SCALE, DecisionNoteTermsPolicy

FORMAT = 'KIX_CAPITAL_CURE_QUOTE_V1'
NOTE_NAME = 'CAPITAL_MINIMUM_CURE_QUOTE.md'
DECISION_ID = 'cure-quote-scope-decision'
# These describe the algorithm this evaluator supports. Monetary inputs and
# inherited financial terms come from the captured overlay and terms policy.
_SUPPORTED_POLICY = {
    'cure_target_predicate': {
        'mode': 'MINIMUM_INTEGER_REDUCTION_USING_EXISTING_MARGIN_PREDICATE',
        'preserve': ['borrowing_base', 'thresholds', 'rounding', 'repayment_effects'],
        'proof': ['sufficiency', 'minimality', 'principal_bounds'],
        'consumer': 'minimum-cure-quote',
        'consumer_state': 'PENDING',
    },
    'new_cash_and_held_cash': {
        'held_cash': 'PROVEN_ELIGIBLE_UNCONSUMED_SAME_ADVANCE_ONLY',
        'positive_reduction': 'G=I+R; A=min(H,G); N=G-A',
        'zero_reduction': 'G=A=N=0',
        'allocation_validation': 'EXISTING_REPAYMENT_PROJECTION_REQUIRED',
        'unknown_held_cash': 'NULL_NOT_ZERO',
        'new_cash_zero': 'NO_NEW_COMMAND_OR_CURE_IMPLIED',
    },
    'posted_interest_basis': {
        'source': 'CAPTURED_UNPAID_POSTED_DUES',
        'waterfall': 'EXISTING_PRE_DEFAULT_REPAYMENT_RULES',
        'quote_posts_interest': False,
        'unposted_accrual': 'EXCLUDED_FROM_POSTED_DUES',
        'required_intervening_posting': 'INVALIDATE_AND_REQUOTE',
        'unverified_mapping': 'NOT_BOUND',
    },
    'deadline_and_acceleration_boundary': {
        'before_deadline': 'ADVISORY_ELIGIBLE_SUBJECT_TO_EXISTING_GUARDS',
        'inclusive_deadline': 'AT_DEADLINE_EXISTING_COMMAND_ORDER_CONTROLS',
        'after_deadline': 'WINDOW_EXPIRED_NULL_CURE_AMOUNTS',
        'accelerated': 'ALREADY_ACCELERATED_NULL_CURE_AMOUNTS',
        'terminal': 'TERMINAL_CASE_NULL_CURE_AMOUNTS',
        'acceleration_reversal': False,
        'deadline_extension': False,
    },
    'quote_snapshot_binding': {
        'mode': 'READ_ONLY_CAPTURED_INPUT_ADVISORY',
        'identity': 'VERSIONED_LOCAL_CANONICAL_SHA256',
        'separate': ['arithmetic_sufficient', 'command_admissibility', 'recorded_cure'],
        'revalidation': 'RECAPTURE_COMPARE_AND_RUN_EXISTING_GUARDS',
        'mutation': False,
        'executionAuthorized': False,
        'reservation': False,
    },
    'unsupported_case_handling': {
        'missing_evidence': 'NOT_BOUND',
        'invalid_evidence': 'INVALID_INPUT',
        'unsupported_producer': 'UNSUPPORTED_PRODUCER',
        'unsupported_calculation': 'UNSUPPORTED_CALCULATION',
        'capacity_refusal': 'RETAIN_VALID_ARITHMETIC_MARK_COMMAND_REFUSED',
        'unknown_admissibility': 'UNKNOWN',
        'infeasible': 'NO_FEASIBLE_CURE',
        'changed_snapshot': 'STALE_QUOTE',
        'unavailable_amount': None,
        'automatic_workarounds': False,
    },
}
ENTRIES = tuple(_SUPPORTED_POLICY)
OUTCOMES = ('QUOTED', 'AT_DEADLINE', 'NO_REDUCTION_REQUIRED', 'WINDOW_EXPIRED',
            'ALREADY_ACCELERATED', 'TERMINAL_CASE', 'NO_ACTIVE_MARGIN_CALL',
            'NO_FEASIBLE_CURE', 'NOT_BOUND', 'INVALID_INPUT',
            'UNSUPPORTED_PRODUCER', 'UNSUPPORTED_CALCULATION', 'STALE_QUOTE')
AMOUNT_KEYS = ('required_principal_reduction_krw', 'posted_interest_due_krw',
               'interest_due_krw', 'default_interest_due_krw',
               'gross_repayment_resources_krw', 'eligible_held_cash_krw',
               'held_cash_applied_krw', 'minimum_new_cash_krw',
               'outstanding_principal_krw', 'base_krw', 'eligible_face_krw')
_LABEL = 'SIMULATED'
_MODE = 'READ_ONLY_CAPTURED_INPUT_ADVISORY'
_MONOTONIC = 'PRINCIPAL_REDUCTION_LINEAR_IN_CASH_ABOVE_POSTED_DUES'
_WITNESS_ID = 'cq-witness-cure'
_CURE_PROBE = 'cq-cure-plan-probe'
_AUTHORIZATION_NOT_CAPTURED = 'AUTHORIZATION_NOT_CAPTURED'
_TERMS_POLICY_FIELDS = frozenset(('path', 'note', 'items', 'version', 'top', 'reason'))
_ALLOCATOR_METHODS = {name: getattr(DecisionNoteTermsPolicy, name)
                      for name in ('allocate', '_repay_allocation', '_ready', '_value')}


class QuoteError(Exception):
    """An internal scenario or capture failure, not a product outcome."""


def _sha(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def note_binding(path=None):
    """Check the decision identity and the policy implemented by this evaluator."""
    resource = note_path(NOTE_NAME) if path is None else as_resource(path)
    note = read_note(resource, override=path is not None)
    block = note['block'] or {}
    header_valid = (block.get('decision_id') == DECISION_ID
                    and block.get('status') == 'PROVISIONAL_PRODUCT_DECISION'
                    and block.get('provisional') is True)
    entries = block.get('entries')
    if type(entries) is not dict:
        entries = {}

    def supported(entry, expected):
        return (type(entry) is dict and entry.get('status') == 'ADOPTED'
                and entry.get('provisional') is True
                and canonical_bytes(entry.get('value')) == canonical_bytes(expected))

    missing = [name for name, expected in _SUPPORTED_POLICY.items()
               if not supported(entries.get(name), expected)]
    return {'note': NOTE_NAME, 'notes_source': note['notes_source'],
            'note_sha256': note['note_sha256'], 'bound': header_valid and not missing,
            'invalid_header': bool(block) and not header_valid,
            'missing_entries': missing, 'decision_id': block.get('decision_id')}


def _producer_of(service):
    producer = getattr(service, 'producer', None)
    source = getattr(service, 'source', None) or {}
    return {'type': type(producer).__name__,
            'supported': type(producer) is PinnedFsmProducer and callable(getattr(producer, 'restored', None)),
            'fixture_type': type(getattr(producer, 'fixtures', None)).__name__,
            'mutable_fixtures': margin.views_mutable(getattr(producer, 'fixtures', None)),
            'source_repository': source.get('repository'), 'source_commit': source.get('commit')}


def _margin_subject(service, advance_id):
    """The one margin subject of a drawn advance, or None."""
    try:
        subjects = service._overlay_subjects(service.overlay_entries, advance_id=advance_id)
    except ApiError:
        return None
    return next(iter(service._margin_subjects(subjects)), None)


@dataclass(frozen=True)
class _ReplayAuthorizer:
    decision: Decision | None

    def authorize(self, principal, permission):
        if self.decision is not None and principal == Principal(DEFAULT_ROLE) and permission == OVERLAY_COMMAND:
            return self.decision
        return Decision(False, _AUTHORIZATION_NOT_CAPTURED)


def _capture_repayment_authorization(authorizer):
    # Only these local adapters have a known pure decision method. No tokens
    # or adapter state are needed to replay this synthetic permission check.
    if type(authorizer) not in (LocalRoleAuthorizer, FakeIdpAuthorizer):
        return None
    authorize = authorizer.authorize
    if getattr(authorize, '__func__', None) is not LocalRoleAuthorizer.authorize:
        return None
    return authorize(Principal(DEFAULT_ROLE), OVERLAY_COMMAND)


def _allocator_binding(terms):
    # Replay is defined only for the built-in policy and its loaded note state.
    if (type(terms) is not DecisionNoteTermsPolicy or vars(terms).keys() != _TERMS_POLICY_FIELDS
            or any(getattr(DecisionNoteTermsPolicy, name, None) is not method
                   for name, method in _ALLOCATOR_METHODS.items())):
        return None
    try:
        policy_digest = _sha({'items': terms.items, 'version': terms.version,
                              'status': terms.top, 'reason': terms.reason})
    except (TypeError, ValueError):
        return None
    return {'implementation': 'DecisionNoteTermsPolicy.allocate', 'policy_digest': policy_digest}


def capture(service, advance_id, *, note=None, _with_replay=False):
    """Capture quote inputs and optionally detach the state needed for replay."""
    binding = note_binding(note)
    cap = {'advance_id': advance_id, 'binding': binding, 'missing': [], 'invalid': [],
           'phase': None, 'terminal': False, 'record': None, 'measured': None,
           'tier': None, 'dues': None, 'sim_day': None, 'terms_version': None,
           'producer': None, 'notes': {}, 'input_digest': None}
    cap['missing'].extend('decision_entry:' + name for name in binding['missing_entries'])
    if binding['invalid_header']:
        cap['missing'].append('decision_header')
    if not isinstance(service, CapitalService) or type(advance_id) is not str or not advance_id:
        cap['invalid'].append('SERVICE_OR_ADVANCE_INPUT')
        return cap
    with service.lock:
        cap['producer'] = _producer_of(service)
        authorization = _capture_repayment_authorization(service.authorizer)
        allocator_binding = _allocator_binding(service.terms)
        if allocator_binding is None:
            cap['missing'].append('allocator')
        journal = service.machine.export_journal()
        try:
            state = overlay.fold(service.overlay_entries, len(journal))
        except (ValueError, KeyError, TypeError, ArithmeticError):
            cap['invalid'].append('OVERLAY_FOLD_UNREADABLE')
            return cap
        record = state.get('margin', {}).get('advances', {}).get(advance_id)
        cap['record'] = copy.deepcopy(record)
        replay = None
        if (_with_replay and allocator_binding is not None and cap['producer']['supported']
                and binding['bound'] and record is not None and record.get('status') == margin.CALLED
                and service.overlay_bounds is not None and service.repayment_bounds is not None):
            # Read the measurement and replay commands against detached fixture views.
            replay = disposable_copy(service, journal=journal, authorizer=_ReplayAuthorizer(authorization))
            service = replay
        terms = service.terms if allocator_binding is not None else None
        cap['notes'] = {
            'cure_quote': binding['note_sha256'],
            'financial_terms': None if terms is None else terms.note['note_sha256'],
            'repayment_posting': read_note(note_path(overlay.REPAYMENT_NOTE)).get('note_sha256'),
        }
        cap['sim_day'] = state['sim_day']
        if state['terms_binding'] is not None:
            cap['terms_version'] = state['terms_binding']['terms_version']
        elif terms is not None:
            cap['terms_version'] = terms.version
        try:
            drawn = service._overlay_subjects(service.overlay_entries, advance_id=advance_id)
        except ApiError:
            cap['invalid'].append('SUBJECTS_NOT_BOUND')
            return cap
        if not drawn:
            cap['invalid'].append('ADVANCE_NOT_DRAWN')
            return cap
        plain = drawn[0]
        cap['phase'] = plain['case'].get('phase')
        cap['terminal'] = (cap['phase'] != margin.DRAWN
                           or recovery.anchor(state, advance_id) is not None)
        subject = ledger_terms = None
        if terms is not None:
            subject = next(iter(service._margin_subjects(drawn)), None)
            if subject is None:
                cap['missing'].append('margin_terms')
            else:
                cap['tier'] = subject['margin'].get('tier')
                cap['measured'] = margin.measure(subject)
                if cap['measured'] is None:
                    cap['invalid'].append('MARGIN_MEASURE_UNUSABLE')
            ledger_terms = service._ledger_terms(plain)
            denominator = terms.ledger_denominator() if ledger_terms is None else ledger_terms['denominator']
            if type(denominator) is not int or denominator <= 0:
                cap['missing'].append('ledger_denominator')
            else:
                try:
                    witness, default_due, interest_due, held = overlay.repayment_position(
                        state, advance_id, denominator)
                except overlay.OverlayError:
                    cap['invalid'].append('ACCRUAL_CUT_INCONSISTENT')
                else:
                    cap['dues'] = {'default_interest_due_krw': default_due,
                                   'interest_due_krw': interest_due,
                                   'unapplied_cash_krw': held,
                                   'witness': dict(witness)}
        if service.repayment_bounds is None:
            cap['missing'].append('repayment_bounds')
        if service.overlay_bounds is None:
            cap['missing'].append('overlay_bounds')
        material = {'format': FORMAT, 'advance_id': advance_id,
                    'sim_day': state['sim_day'], 'margin_record': cap['record'],
                    'measured': cap['measured'], 'dues': cap['dues'],
                    'subject': copy.deepcopy(subject if subject is not None else plain),
                    'ledger_terms': copy.deepcopy(ledger_terms),
                    'phase': cap['phase'], 'terminal': cap['terminal'],
                    'tier': cap['tier'], 'terms_version': cap['terms_version'],
                    'terms_binding': copy.deepcopy(state['terms_binding']),
                    'journal': {'length': len(journal), 'digest': _sha(journal),
                                'state_digest': service.machine.state_digest()},
                    'overlay': {'entry_count': len(service.overlay_entries),
                                'journal_digest': _sha(service.overlay_entries),
                                'digest': overlay.state_digest(state)},
                    'receipts': {'count': len(service.receipts), 'byte_size': len(canonical_bytes(service.receipts)),
                                 'digest': _sha(strip_volatile(service.receipts))},
                    'case_fixtures': dict(service.case_fixtures),
                    'producer': cap['producer'], 'notes': cap['notes'],
                    'repayment_allocator': allocator_binding,
                    'workspace_status': service.workspace_status,
                    'repayment_authorization': None if authorization is None else {
                        'role': DEFAULT_ROLE, 'permission': OVERLAY_COMMAND,
                        'allowed': authorization.allowed, 'reason': authorization.reason},
                    'overlay_bounds': copy.deepcopy(service.overlay_bounds),
                    'repayment_bounds': copy.deepcopy(service.repayment_bounds),
                    'version': __version__}
        cap['input'] = material
        cap['input_digest'] = _sha({'format': FORMAT, 'kind': 'quote-inputs', 'material': material})
        outcome = classify(cap)
        if outcome == 'NO_REDUCTION_REQUIRED':
            cap['cure_would_record'] = bool(margin.plan_cures(
                state, [subject], operation_id=_CURE_PROBE, journal_length=len(journal), day=cap['sim_day']))
        elif replay is not None and outcome in ('QUOTED', 'AT_DEADLINE'):
            cap['_replay'] = replay
    return cap


def classify(cap):
    """The §3.4/§3.6 outcome token of a captured state. Pure."""
    if cap.get('invalid'):
        return 'INVALID_INPUT'
    if cap.get('terminal'):
        return 'TERMINAL_CASE'
    record = cap.get('record')
    if type(record) is dict and record.get('status') == margin.ACCELERATED:
        return 'ALREADY_ACCELERATED'
    if cap.get('missing'):
        return 'NOT_BOUND'
    if record is None or record.get('status') != margin.CALLED:
        return 'NO_ACTIVE_MARGIN_CALL'
    sim_day, deadline = cap.get('sim_day'), record.get('cure_deadline')
    if type(sim_day) is not int or type(deadline) is not int:
        return 'INVALID_INPUT'
    if sim_day > deadline:
        return 'WINDOW_EXPIRED'
    measured = cap.get('measured')
    if measured is None or type(measured.get('outstanding_krw')) is not int \
            or type(measured.get('base_krw')) is not int:
        return 'INVALID_INPUT'
    if not measured['breach']:
        return 'NO_REDUCTION_REQUIRED'
    return 'AT_DEADLINE' if sim_day == deadline else 'QUOTED'


def evaluate(cap, allocator=None):
    """The §3.2 amounts of a captured state. Pure; None when inputs are missing."""
    measured, dues = cap.get('measured'), cap.get('dues')
    if measured is None or dues is None:
        return None
    principal, base = measured['outstanding_krw'], measured['base_krw']
    interest_due, default_due = dues['interest_due_krw'], dues['default_interest_due_krw']
    held = dues['unapplied_cash_krw']
    interest = interest_due + default_due
    reduction = max(0, principal - base) if measured['breach'] else 0
    if reduction > 0:
        gross = interest + reduction
        applied = min(held, gross)
        new_cash = gross - applied
    else:
        gross = applied = new_cash = 0
    amounts = {'required_principal_reduction_krw': reduction,
               'posted_interest_due_krw': interest,
               'interest_due_krw': interest_due,
               'default_interest_due_krw': default_due,
               'gross_repayment_resources_krw': gross,
               'eligible_held_cash_krw': held,
               'held_cash_applied_krw': applied,
               'minimum_new_cash_krw': new_cash,
               'outstanding_principal_krw': principal,
               'base_krw': base,
               'eligible_face_krw': measured['eligible_face_krw']}
    result = {'amounts': amounts, 'allocation_projection': None, 'allocation_status': None}
    if reduction > 0 and allocator is not None:
        split = allocator(principal, interest_due=interest_due,
                          default_interest_due=default_due, cash=new_cash + held)
        # The inversion depends on all posted interest being senior to principal.
        order = split.get('order') if type(split) is dict else None
        if type(order) is not list or not order or split.get('status') != 'BOUND':
            result['allocation_status'] = 'NOT_BOUND'
        elif (len(order) == 3 and order[-1] == 'PRINCIPAL'
              and 'DEFAULT_INTEREST' in order[:2] and 'INTEREST' in order[:2]
              and split['to_default_interest'] == default_due
              and split['to_interest'] == interest_due and split['to_principal'] >= reduction):
            result['allocation_projection'] = {
                'split': {key: split[key] for key in
                          ('to_default_interest', 'to_interest', 'to_principal', 'unapplied_cash')},
                'cash_projected_krw': new_cash + held}
            result['allocation_status'] = 'BOUND'
        else:
            result['allocation_status'] = 'UNSUPPORTED_CALCULATION'
    return result


def disposable_copy(service, *, authorizer, journal=None):
    """Restore a disposable book. The caller holds the source lock unless it is already detached."""
    if journal is None:
        journal = service.machine.export_journal()
    producer = PinnedFsmProducer(fixtures=copy.deepcopy(service.fixtures)).restored(journal)
    terms = service.terms
    if type(terms) is DecisionNoteTermsPolicy:
        # The resource path can be archive-backed. Restore the already loaded policy.
        terms = copy.deepcopy(terms, {id(terms.path): terms.path})
    twin = CapitalService(producer=producer, authorizer=authorizer, signer=service.signer,
                          terms=terms, policy=service.policy, underwriting=service.underwriting,
                          setoff=service.setoff, decisions=service.decision_index,
                          overlay_bounds=copy.deepcopy(service.overlay_bounds),
                          repayment_bounds=copy.deepcopy(service.repayment_bounds))
    twin.overlay_entries = copy.deepcopy(service.overlay_entries)
    twin.receipts = copy.deepcopy(service.receipts)
    twin.case_fixtures = copy.deepcopy(service.case_fixtures)
    twin.workspace_status = service.workspace_status
    return twin


def _fresh_witness_id(service):
    """Check both namespaces used by post_repayment before choosing the probe id."""
    overlay_ids = {entry['overlay_id'] for entry in service.overlay_entries}
    journal_ids = {row['idempotency_key'] for row in service.machine.export_journal()}
    credit_ids = journal_ids | service.receipts.keys()
    for suffix in count():
        operation_id = _WITNESS_ID if suffix == 0 else f'{_WITNESS_ID}-{suffix}'
        f04_id = 'rp-' + hashlib.sha256((_F04_DOMAIN + operation_id).encode()).hexdigest()[:32]
        if operation_id not in overlay_ids and f04_id not in credit_ids:
            return operation_id


def _post_on_copy(service, advance_id, sim_day, amount, operation_id):
    twin = disposable_copy(service, authorizer=service.authorizer)
    result = {'twin': twin, 'operation_id': operation_id}
    try:
        result['receipt'] = twin.overlay_command({
            'instance_id': twin.instance_id, 'operation_id': operation_id,
            'op': overlay.COMMAND_REPAY, 'advance_ref': advance_id,
            'at_sim_day': sim_day, 'amount_krw': amount}, role=DEFAULT_ROLE)
    except ApiError as exc:
        result['error'] = {'code': exc.code, 'detail': exc.detail}
    return result


def _measure_on(service, advance_id):
    subject = _margin_subject(service, advance_id)
    return None if subject is None else margin.measure(subject)


def _cure_plan(service, advance_id):
    """Check whether the cure planner proposes an entry for this state."""
    subject = _margin_subject(service, advance_id)
    if subject is None:
        return None
    state = overlay.fold(service.overlay_entries)
    return bool(margin.plan_cures(state, [subject], operation_id=_CURE_PROBE,
                                  journal_length=len(service.machine.export_journal()),
                                  day=state['sim_day']))


def _same_base(before, after):
    return after is not None and all(before[key] == after[key] for key in
                                     ('base_krw', 'eligible_face_krw', 'advance_rate_bps'))


def _minimum_witness(service, cap, new_cash, operation_id):
    if new_cash == 0:
        return {'attempted': False, 'result': 'NOT_EXPRESSIBLE_ZERO_MINIMUM', 'minimum_confirmed': None}

    below = new_cash - 1
    probe = _post_on_copy(service, cap['advance_id'], cap['sim_day'], below, operation_id)
    witness = {'attempted': True, 'operation_id': probe['operation_id'], 'minimum_confirmed': None}
    if 'error' in probe:
        witness.update(result='COMMAND_REFUSED', error=probe['error'])
        # With zero resources and no posting, independently check the unchanged predicate.
        if below != 0 or cap['dues']['unapplied_cash_krw'] != 0 or probe['error']['code'] != 'REPAYMENT_AMOUNT':
            return witness
    else:
        witness['receipt'] = strip_volatile(probe['receipt'])

    measured = _measure_on(probe['twin'], cap['advance_id'])
    witness['predicate'] = measured
    if _same_base(cap['measured'], measured):
        witness['result'] = 'STILL_BREACHED' if measured['breach'] else 'ALSO_SATISFIED'
        witness['minimum_confirmed'] = measured['breach']
    else:
        witness['result'] = 'PREDICATE_UNVERIFIED'
    return witness


def _witnesses(service, cap, amounts):
    """Replay both boundaries on fresh copies of the detached snapshot."""
    sim_day, advance_id = cap['sim_day'], cap['advance_id']
    new_cash = amounts['minimum_new_cash_krw']
    operation_id = _fresh_witness_id(service)
    report = {'scope': margin.SOURCE_DISPOSABLE,
              'cure_would_record': {'at_snapshot': _cure_plan(service, advance_id), 'after_quote': None},
              'sufficiency': None, 'minimality': _minimum_witness(service, cap, new_cash, operation_id)}
    posted = _post_on_copy(service, advance_id, sim_day, new_cash, operation_id)
    sufficiency = {'attempted': True, 'operation_id': posted['operation_id']}
    report['sufficiency'] = sufficiency
    minimum_disproved = report['minimality']['result'] in ('ALSO_SATISFIED', 'PREDICATE_UNVERIFIED')
    if 'error' in posted:
        sufficiency.update(result='COMMAND_REFUSED', error=posted['error'])
        admissibility = {'status': 'REFUSED', 'reason': posted['error']['code'], 'detail': posted['error']['detail']}
        return report, admissibility, minimum_disproved
    after = _measure_on(posted['twin'], advance_id)
    if not _same_base(cap['measured'], after):
        result = 'PREDICATE_UNVERIFIED'
    else:
        result = 'COVERAGE_NOT_SATISFIED' if after['breach'] else 'COVERAGE_SATISFIED'
    sufficiency.update(result=result, receipt=strip_volatile(posted['receipt']), predicate=after)
    report['cure_would_record']['after_quote'] = _cure_plan(posted['twin'], advance_id)
    admissibility = {'status': 'ADMISSIBLE_AT_SNAPSHOT', 'reason': None}
    return report, admissibility, minimum_disproved or result != 'COVERAGE_SATISFIED'


def _report(cap, outcome):
    record = cap.get('record')
    return {'format': FORMAT, 'label': _LABEL, 'mode': _MODE, 'provisional': True,
            'advisory': True, 'executionAuthorized': False, 'funds_executed': False,
            'decision_id': DECISION_ID, 'advance_id': cap['advance_id'], 'outcome': outcome,
            'reasons': list(cap.get('missing', ())) + list(cap.get('invalid', ())),
            'sim_day': cap.get('sim_day'),
            'cure_deadline': None if record is None else record.get('cure_deadline'),
            'tier': cap.get('tier'), 'terms_version': cap.get('terms_version'),
            'margin_record': record,
            'recorded_cure': None if record is None else record.get('status'),
            'amounts': None, 'interest_witness': None, 'arithmetic_sufficient': None,
            'allocation_projection': None,
            'command_admissibility': {'status': 'UNKNOWN', 'reason': 'NOT_EVALUATED'},
            'monotonicity': None, 'witnesses': None,
            'notes': cap.get('notes'), 'producer': cap.get('producer'),
            'input_digest': cap.get('input_digest'),
            'stale_check': 'RECAPTURE_COMPARE_AND_RUN_EXISTING_GUARDS',
            'version': __version__}


def quote(service, advance_id, *, note=None):
    """The full minimum-cure quote. Never mutates the source service."""
    cap = capture(service, advance_id, note=note, _with_replay=True)
    outcome = classify(cap)
    report = _report(cap, outcome)
    if outcome in ('QUOTED', 'AT_DEADLINE', 'NO_REDUCTION_REQUIRED'):
        replay = cap.get('_replay')
        ev = evaluate(cap, replay.terms.allocate if replay is not None else None)
        if ev is None:
            report['outcome'] = 'INVALID_INPUT'
        elif outcome != 'NO_REDUCTION_REQUIRED' and not cap['producer']['supported']:
            report['outcome'] = 'UNSUPPORTED_PRODUCER'
        elif ev['allocation_status'] == 'NOT_BOUND':
            report['outcome'] = 'NOT_BOUND'
            report['reasons'].append('repayment_allocation_order')
        elif ev['allocation_status'] == 'UNSUPPORTED_CALCULATION':
            report['outcome'] = 'UNSUPPORTED_CALCULATION'
        else:
            report['amounts'] = ev['amounts']
            report['allocation_projection'] = ev['allocation_projection']
            report['monotonicity'] = _MONOTONIC
            if outcome == 'NO_REDUCTION_REQUIRED':
                report['arithmetic_sufficient'] = True
                report['command_admissibility'] = {'status': 'UNKNOWN',
                                                   'reason': 'NO_COMMAND_FOR_ZERO_QUOTE'}
                report['witnesses'] = {
                    'scope': margin.SOURCE_DISPOSABLE,
                    'cure_would_record': {'at_snapshot': cap['cure_would_record'],
                                          'after_quote': None},
                    'sufficiency': {'attempted': False, 'result': 'PREDICATE_ALREADY_SATISFIED'},
                    'minimality': {'attempted': False, 'result': 'NOT_EXPRESSIBLE_ZERO_MINIMUM',
                                   'minimum_confirmed': None}}
            elif replay.authorizer.decision is None:
                report['arithmetic_sufficient'] = ev['allocation_status'] == 'BOUND'
                report['command_admissibility'] = {'status': 'UNKNOWN', 'reason': _AUTHORIZATION_NOT_CAPTURED}
            else:
                witnesses, admissibility, unsupported = _witnesses(replay, cap, ev['amounts'])
                report['witnesses'] = witnesses
                report['command_admissibility'] = admissibility
                if unsupported:
                    report['outcome'] = 'UNSUPPORTED_CALCULATION'
                    report['amounts'] = None
                else:
                    # A command refusal leaves the separately checked allocation projection intact.
                    report['arithmetic_sufficient'] = (
                        witnesses['sufficiency']['result'] == 'COVERAGE_SATISFIED'
                        or ev['allocation_status'] == 'BOUND')
    if report['amounts'] is not None:
        report['interest_witness'] = cap['dues']['witness']
    report['quote_digest'] = _sha({'format': FORMAT, 'kind': 'quote',
                                   'body': {key: value for key, value in report.items()
                                            if key != 'quote_digest'}})
    return report


def is_stale(service, quoted, *, note=None):
    """True when the captured inputs changed since `quoted` was produced."""
    if type(quoted) is not dict or quoted.get('format') != FORMAT \
            or type(quoted.get('advance_id')) is not str:
        return True
    current = capture(service, quoted['advance_id'], note=note)
    return (bool(current['invalid']) or 'allocator' in current['missing'] or current['input_digest'] is None
            or current['input_digest'] != quoted.get('input_digest'))


# ---------------------------------------------------------------- bounded scenarios

def _run(service, op, advance, key, **args):
    receipt = service.execute({'instance_id': service.instance_id, 'operation_id': key,
                               'op': op, 'advance_id': advance, 'args': args})
    if receipt.get('outcome') != 'ACCEPTED':
        raise QuoteError(f'{op} rejected in scenario: {receipt.get("error")}')
    return receipt


def _draw(service, fixture, amount, *, bind=True, advance='sim-a', prefix='cq'):
    _run(service, 'offer', advance, f'{prefix}-offer', fixture_id=fixture, amount=amount)
    _run(service, 'approve', advance, f'{prefix}-approve')
    if bind:
        _run(service, 'bind_settlement', advance, f'{prefix}-bind')
    _run(service, 'draw', advance, f'{prefix}-draw')


def _tick(service, key, start, end):
    receipt = service.overlay_command({'instance_id': service.instance_id, 'operation_id': key,
                                       'op': overlay.COMMAND_OP, 'from_sim_day': start,
                                       'to_sim_day': end, 'reason': 'cure quote scenario'},
                                      role='organizer')
    if receipt.get('outcome') not in ('APPLIED', 'ACCEPTED'):
        raise QuoteError(f'tick rejected in scenario: {receipt}')
    return receipt


def _pay(service, key, amount, advance='sim-a', day=None):
    day = overlay.fold(service.overlay_entries)['sim_day'] if day is None else day
    receipt = service.overlay_command({'instance_id': service.instance_id, 'operation_id': key,
                                       'op': overlay.COMMAND_REPAY, 'advance_ref': advance,
                                       'at_sim_day': day, 'amount_krw': amount}, role='organizer')
    if receipt.get('outcome') != 'APPLIED':
        raise QuoteError(f'post_repayment rejected in scenario: {receipt}')
    return receipt


def _disposable(**kwargs):
    source = margin.ScenarioReplaySource()
    return source, CapitalService(producer=PinnedFsmProducer(fixtures=source), **kwargs)


def _refund_steps(refund_id, amount):
    return [{'op': 'bind_refund',
             'args': {'refund_id': refund_id, 'amount': amount,
                      'beneficiary_role': 'fixture-buyer', 'reason': 'SYNTHETIC_SCENARIO'},
             'expected_error': None}]


def _breach_draw(service, fixture_id, gate, refund_amount, advance='sim-a'):
    """Draw one KRW above the base that a later refund replay leaves.

    The FSM refuses an offer on a claim with an open refund, so the refund is
    bound on the disposable book only after the draw; the amount is projected
    from the post-refund eligible face through the same margin terms.
    """
    claim = service.fixtures.view(fixture_id)['claim']
    case = {'phase': margin.DRAWN, 'beneficiary_role': service.fixtures.beneficiary(fixture_id)}
    terms = service.terms.margin_terms(case, claim, gate=gate, draw_day=0,
                                       refund_after_draw=margin.views_mutable(service.fixtures))
    if terms is None:
        raise QuoteError('margin terms not bound for scenario')
    eligible = margin.eligible_face({**claim, 'refund_face': refund_amount}, terms['payees'])
    if eligible is None:
        raise QuoteError('eligible face not bound for scenario')
    base = eligible * terms['advance_rate_bps'] // BPS_SCALE
    _draw(service, fixture_id, base + 1, bind=gate == 'MOCK_COMMIT_OBSERVED', advance=advance)


def _tier1_breach_book(**kwargs):
    source, service = _disposable(**kwargs)
    _breach_draw(service, 'sim-committed', 'MOCK_COMMIT_OBSERVED', 40_000)
    outcomes = source.replay_refund_before_distribution('sim-committed')
    if not all(step['matched'] for step in outcomes):
        raise QuoteError(f'Tier 1 refund replay did not match the fixture: {outcomes}')
    return service


def _scenario_breach_tier1(**kwargs):
    service = _tier1_breach_book(**kwargs)
    _tick(service, 'cq-tick-1', 0, 3)
    return service, 'sim-a'


def _scenario_breach_tier2_unbound():
    source, service = _disposable()
    _breach_draw(service, 'sim-pending', 'UNBOUND', 60_000)
    source.replay('sim-pending', 'cure-quote-refund', steps=_refund_steps('sim-cure-refund', 60_000))
    _tick(service, 'cq-tick-1', 0, 3)
    return service, 'sim-a'


def _tier1_deadline_book(days_after):
    service, advance = _scenario_breach_tier1()
    state = overlay.fold(service.overlay_entries)
    deadline = state['margin']['advances'][advance]['cure_deadline']
    _tick(service, 'cq-tick-2', state['sim_day'], deadline + days_after)
    return service, advance


def _scenario_at_deadline():
    return _tier1_deadline_book(0)


def _scenario_fractional_carry():
    service = _tier1_breach_book()
    _tick(service, 'cq-tick-1', 0, 1)
    _tick(service, 'cq-tick-2', 1, 3)
    return service, 'sim-a'


def _scenario_zero_required_cash():
    service, advance = _scenario_breach_tier1()
    state = overlay.fold(service.overlay_entries)
    subject = _margin_subject(service, advance)
    measured = margin.measure(subject)
    terms = service._ledger_terms(subject)
    _w, default_due, interest_due, _held = overlay.repayment_position(state, advance, terms['denominator'])
    _pay(service, 'cq-pay-1', default_due + interest_due + measured['outstanding_krw'] - measured['base_krw'])
    return service, advance


def _scenario_missing_terms():
    source, service = _disposable(terms=DecisionNoteTermsPolicy(note_path('CAPITAL_TERMS_ABSENT.md')))
    _draw(service, 'sim-committed', 90_000)
    return service, 'sim-a'


def _scenario_capacity_refusal():
    bounds = dict(overlay.load_repayment_bounds(), amount_max_krw=1)
    return _scenario_breach_tier1(repayment_bounds=bounds)


def _scenario_already_accelerated():
    return _tier1_deadline_book(1)


def _scenario_no_call():
    source, service = _disposable()
    _draw(service, 'sim-committed', 80_000)
    _tick(service, 'cq-tick-1', 0, 3)
    return service, 'sim-a'


SCENARIOS = {
    'breach-tier1': _scenario_breach_tier1,
    'breach-tier2-unbound': _scenario_breach_tier2_unbound,
    'at-deadline': _scenario_at_deadline,
    'fractional-carry': _scenario_fractional_carry,
    'zero-required-cash': _scenario_zero_required_cash,
    'missing-terms': _scenario_missing_terms,
    'capacity-refusal': _scenario_capacity_refusal,
    'already-accelerated': _scenario_already_accelerated,
    'no-call': _scenario_no_call,
}


def _release(producer):
    close = getattr(producer, 'close', None)
    if callable(close):
        close()


def evaluate_scenario(scenario_id):
    """Build one bounded scenario and quote it. Returns the stripped report."""
    builder = SCENARIOS.get(scenario_id)
    if builder is None:
        raise QuoteError(f'unknown scenario {scenario_id}')
    service, advance_id = builder()
    try:
        return strip_volatile(quote(service, advance_id))
    finally:
        _release(service.producer)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--scenario', choices=sorted(SCENARIOS),
                       help='One bounded scenario id from --list')
    group.add_argument('--list', action='store_true', help='List the bounded scenario ids')
    args = parser.parse_args(argv)
    try:
        if args.list:
            out = {'format': FORMAT, 'label': _LABEL, 'mode': _MODE,
                   'scenarios': sorted(SCENARIOS)}
        elif args.scenario is not None:
            out = evaluate_scenario(args.scenario)
        else:
            out = {'format': FORMAT, 'label': _LABEL, 'mode': _MODE,
                   'scenarios': {name: evaluate_scenario(name) for name in sorted(SCENARIOS)}}
    except (ApiError, QuoteError, ValueError, KeyError, TypeError) as exc:
        print(f'cure quote failed: {exc}', file=sys.stderr)
        return 1
    sys.stdout.buffer.write(canonical_bytes(out) + b'\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
