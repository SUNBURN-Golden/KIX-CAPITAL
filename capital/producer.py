"""SIMULATED ProducerPort over the pinned CreditMachine and settlement fixtures.

Live producer adoption and the CAP-16 exact tuple are NOT_BOUND. Commerce
inputs, when adopted, come through Protocol.
"""
from __future__ import annotations

import copy
import hashlib
import threading

from capital import read_cut
from capital.protocol import CreditError, CreditMachine, SettlementMachine

# Re-exported so command vectors and the service share one error type.
__all__ = ('CreditError', 'FixtureViews', 'PinnedFsmProducer')


_V1_PROFILE = 'fixture-v1'
DEMO_BOOK_PROFILE = 'CAPITAL-DEMO-BOOK-V1'
_POLICY = {'kind': 'PRIMARY_FEE_BPS', 'fee_bps': 500,
           'residual_payee': 'organizer', 'fee_payee': 'platform'}

# SYNTHETIC_FIXTURE_PROFILE claims of docs/decisions/CAPITAL_DEMO_BOOK.md
# (CAPITAL-DEMO-BOOK-V1): (fixture_id, gross, beneficiary_role, tier,
# open_refund_face). tests/test_demo_book.py pins this table to the parsed
# note block; a view field is never set by hand.
DEMO_BOOK = (
    ('demo-alpha-arena', 3_000_000_000, 'demo-org-alpha', 'T1', 0),
    ('demo-alpha-hall', 1_200_000_000, 'demo-org-alpha', 'T1', 0),
    ('demo-beta-festival', 4_000_000_000, 'demo-org-beta', 'T1', 0),
    ('demo-beta-club', 800_000_000, 'demo-org-beta', 'T2', 0),
    ('demo-gamma-tour', 8_000_000_000, 'demo-org-gamma', 'T2', 0),
    ('demo-gamma-annex', 2_400_000_000, 'demo-org-gamma', 'T1', 0),
    ('demo-delta-small', 50_000_000, 'demo-org-delta', 'T1', 0),
    ('demo-delta-mid', 1_000_000_000, 'demo-org-delta', 'T2', 0),
    ('demo-epsilon-refund', 400_000_000, 'demo-org-epsilon', 'T1', 60_000_000),
    ('demo-epsilon-clean', 2_000_000_000, 'demo-org-epsilon', 'T1', 0),
)


class FixtureViews:
    """Read-only views built by SettlementMachine.

    SETTLEMENT_DISTRIBUTION_F01_F03 §§3–5, 7.6 and 9.2 define the mock
    statements, caller-ordered distribution and B5 REQUESTER refunds.
    """

    # The V1 projection keeps folding the original three views only, so its
    # pinned debit/credit totals are the evidence scope it always had.
    projection_ids = frozenset(('sim-committed', 'sim-pending', 'sim-refund'))

    def __init__(self):
        self.rows = {}
        self.profiles = {}
        self.beneficiaries = {}
        for fixture_id, phase, refund in (
            ('sim-committed', 'COMMITTED', False),
            ('sim-pending', 'CAPTURED', False),
            ('sim-refund', 'COMMITTED', True),
        ):
            book = SettlementMachine()
            book.initiate(fixture_id, idempotency_key='init', trade_id='sim-trade-' + fixture_id,
                          gross=100_000, debtor_role='fixture-merchant', policy=_POLICY)
            book.authorize(fixture_id, idempotency_key='authorize')
            book.capture(fixture_id, idempotency_key='capture')
            if phase == 'COMMITTED':
                book.commit(fixture_id, idempotency_key='commit', movement_id='sim-movement',
                            gross=100_000, amount=97_000, fee=3_000, tax=0, held=0, adjustment=0)
            # Adverse fixture: one synthetic partial refund through the pinned FSM, so
            # B5 REQUESTER bearer and the open obligation come from the FSM.
            if refund:
                book.bind_refund(fixture_id, idempotency_key='refund', refund_id='sim-fixture-refund',
                                 amount=10_000, beneficiary_role='fixture-buyer', reason='SYNTHETIC_FIXTURE')
            self._store(fixture_id, _V1_PROFILE, 'fixture-organizer', book)
        for fixture_id, gross, beneficiary, tier, refund_face in DEMO_BOOK:
            book = SettlementMachine()
            book.initiate(fixture_id, idempotency_key='init', trade_id='sim-trade-' + fixture_id,
                          gross=gross, debtor_role='fixture-merchant', policy=_POLICY)
            book.authorize(fixture_id, idempotency_key='authorize')
            book.capture(fixture_id, idempotency_key='capture')
            if tier == 'T1':
                # Same synthetic 97/3 commit split as the v1 fixtures.
                fee = gross * 3 // 100
                book.commit(fixture_id, idempotency_key='commit', movement_id='sim-movement',
                            gross=gross, amount=gross - fee, fee=fee, tax=0, held=0, adjustment=0)
            if refund_face:
                book.bind_refund(fixture_id, idempotency_key='refund', refund_id='demo-fixture-refund',
                                 amount=refund_face, beneficiary_role='demo-buyer',
                                 reason='SYNTHETIC_FIXTURE')
            self._store(fixture_id, DEMO_BOOK_PROFILE, beneficiary, book)

    def _store(self, fixture_id, profile, beneficiary, book):
        self.rows[fixture_id] = book.view(fixture_id)
        self.profiles[fixture_id] = profile
        self.beneficiaries[fixture_id] = beneficiary

    def view(self, key):
        if key not in self.rows:
            raise CreditError('UNKNOWN_SETTLEMENT')
        return copy.deepcopy(self.rows[key])

    def beneficiary(self, key):
        """The beneficiary role a demo-book or v1 offer binds. Synthetic role."""
        if key not in self.rows:
            raise CreditError('UNKNOWN_SETTLEMENT')
        return self.beneficiaries[key]

    def profile(self, key):
        if key not in self.rows:
            raise CreditError('UNKNOWN_SETTLEMENT')
        return self.profiles[key]


class PinnedFsmProducer:
    """Local ProducerPort. Command bytes go to the pinned credit FSM only."""

    def __init__(self, fixtures=None, machine=None):
        self.fixtures = fixtures if fixtures is not None else FixtureViews()
        self.machine = machine if machine is not None else CreditMachine(self.fixtures)
        self._cut_lock = threading.Lock()
        self._terminal = {}
        self._cut_invalid = False
        self._cut_policy = self._cut_anchor = None
        # An imported F04 journal cannot establish the missing terminal receipts.
        self._clean_start = machine is None and self._immutable_fixtures()
        if self._clean_start:
            self._cut_policy = read_cut.load_policy()
            if self._cut_policy:
                self._initialize_cut()

    def _initialize_cut(self):
        self._cut_anchor = None
        self._cut_invalid = False
        try:
            self._cut_anchor = read_cut.Anchor.fresh(self._cut_policy, self._fixture_inputs())
        except (KeyError, ValueError, TypeError, RecursionError):
            # Unsupported fixture data disables the optional read only.
            self._cut_invalid = True

    def _immutable_fixtures(self):
        return type(self.fixtures) is FixtureViews and not getattr(self.fixtures, 'settlement_views_mutable', False)

    def _fixture_inputs(self):
        return {'rows': self.fixtures.rows, 'profiles': self.fixtures.profiles,
                'beneficiaries': self.fixtures.beneficiaries,
                'projection_ids': sorted(self.fixtures.projection_ids)}

    def snapshot_inputs(self):
        """Optional local-cut capability, outside mandatory ProducerPort.

        Caller holds CapitalService.lock. Only immutable built-in fixture views
        qualify; mutable providers require a future coherent-cut contract.
        """
        if type(self.machine) is not CreditMachine:
            raise ValueError('COHERENT_SNAPSHOT_UNSUPPORTED')
        if not self._immutable_fixtures():
            raise ValueError('IMMUTABLE_FIXTURES_REQUIRED')
        canonical = self.machine.canonical_state()
        return {'canonical_state': canonical,
                'state_digest': hashlib.sha256(canonical.encode('utf-8')).hexdigest(),
                'fixtures': copy.deepcopy(self._fixture_inputs())}

    def freeze_cut(self, deadline):
        """Detach under the mutation lock. The fake also holds its command lock here."""
        if not self._clean_start or not self._immutable_fixtures() or type(self.machine) is not CreditMachine:
            raise read_cut.ReadCutError('SNAPSHOT_UNSUPPORTED')
        deadline = read_cut.budget(self._cut_policy, deadline)
        wait = min(read_cut.remaining(deadline), self._cut_policy['capture_lock_ms'] / 1000)
        if not self._cut_lock.acquire(timeout=wait):
            raise read_cut.ReadCutError('READ_UNAVAILABLE')
        try:
            if self._cut_anchor is None or self._cut_invalid:
                raise read_cut.ReadCutError('INVALID_SNAPSHOT')
            try:
                captured = self.snapshot_inputs()
                journal = copy.deepcopy(list(self._terminal.values()))
            except (ValueError, TypeError, KeyError, RecursionError) as exc:
                raise read_cut.ReadCutError('READ_UNAVAILABLE') from exc
            return dict(self._cut_policy), self._cut_anchor, captured, journal
        finally:
            self._cut_lock.release()

    def read_cut(self, *, deadline=None):
        if not self._clean_start:
            raise read_cut.ReadCutError('SNAPSHOT_UNSUPPORTED')
        deadline = read_cut.budget(self._cut_policy, deadline)
        policy, anchor, captured, journal = self.freeze_cut(deadline)
        raw = read_cut.encode(policy, anchor, captured, journal)
        return read_cut.validate(raw, policy, anchor, deadline)

    def reset(self):
        with self._cut_lock:
            self.machine = CreditMachine(self.fixtures)
            self._terminal = {}
            if self._cut_policy:
                self._initialize_cut()

    def restored(self, journal):
        """New producer, same settlement fixtures, book restored from `journal`."""
        return PinnedFsmProducer(self.fixtures, CreditMachine.restore(journal, self.fixtures))

    def view(self, advance_id):
        return self.machine.view(advance_id)

    def export_journal(self):
        return self.machine.export_journal()

    def state_digest(self) -> str:
        return self.machine.state_digest()

    def canonical_state(self) -> str:
        return self.machine.canonical_state()

    def preview_draw(self, advance_id):
        """Disposable draw. The idempotency key and draw id stay the diagnostic pair."""
        scratch = CreditMachine.restore(self.machine.export_journal(), self.fixtures)
        return scratch.draw(advance_id, idempotency_key='diagnostic:draw', draw_id='diagnostic:draw')

    def _record_terminal(self, row):
        if self._cut_invalid or row['operation_id'] in self._terminal:
            return
        if len(self._terminal) >= self._cut_policy['max_journal_entries']:
            self._cut_invalid = True
            return
        self._terminal[row['operation_id']] = {**row, 'revision': len(self._terminal) + 1}

    def stage(self):
        """A disposable machine with only the next terminal record, never a new baseline."""
        with self._cut_lock:
            machine = copy.deepcopy(self.machine, {id(self.fixtures): self.fixtures})
            staged = PinnedFsmProducer(self.fixtures, machine)
            staged._cut_policy = self._cut_policy
            return staged

    def publish_staged(self, staged):
        """Publish a capacity-checked machine and its one terminal outcome together."""
        with self._cut_lock:
            self.machine = staged.machine
            self._cut_invalid |= staged._cut_invalid
            for row in staged._terminal.values():
                self._record_terminal(row)

    def apply(self, op, advance_id, *, idempotency_key, args, bound_settlement_id, actor='SIMULATED'):
        with self._cut_lock:
            result = error = None
            try:
                result = self._dispatch(op, advance_id, idempotency_key=idempotency_key,
                                        args=args, bound_settlement_id=bound_settlement_id)
                return result
            except CreditError as exc:
                error = exc.code
                raise
            finally:
                if self._cut_policy and not self._cut_invalid and (
                        result is not None or (error and error != 'IDEMPOTENCY_CONFLICT')):
                    try:
                        self._record_terminal(read_cut.terminal(
                            actor, op, idempotency_key, advance_id, copy.deepcopy(args),
                            bound_settlement_id, result, error))
                    except (ValueError, TypeError, RecursionError, OverflowError):
                        # A legacy command outside the V1 encoding still has its original outcome.
                        self._cut_invalid = True

    def _dispatch(self, op, advance_id, *, idempotency_key, args, bound_settlement_id):
        """Pass the inner settlement claim unchanged and delegate credit checks.

        CREDIT_ADVANCE_F04 §§2–3 and 7.2 leave cash and recovery as companion
        fields, reject positive non-reclassified refund faces and freeze the
        whole face at the first accepted draw note for the claim. Under §7.5,
        a bound draw reads the mock COMMITTED view before creating that note.
        """
        method = getattr(self.machine, op)
        kwargs = {'idempotency_key': idempotency_key}
        if op == 'offer':
            fixture_id = args['fixture_id']
            if type(fixture_id) is not str or fixture_id not in self.fixtures.rows:
                raise CreditError('UNKNOWN_SETTLEMENT')
            kwargs.update(face=self.fixtures.view(fixture_id)['claim'],
                          amount=args['amount'], beneficiary_role=self.fixtures.beneficiary(fixture_id))
        elif op == 'bind_settlement':
            if bound_settlement_id is None:
                raise CreditError('UNKNOWN_ADVANCE')
            kwargs['settlement_id'] = bound_settlement_id
        elif op == 'draw':
            kwargs['draw_id'] = 'draw-' + idempotency_key
        elif op == 'repay':
            kwargs.update(amount=args['amount'], sequence=args['sequence'], repay_id='repay-' + idempotency_key)
        elif op in {'reject', 'cancel', 'default'}:
            kwargs['reason'] = 'synthetic-operator-scenario'
        return method(advance_id, **kwargs)
