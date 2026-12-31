"""Capital-local simulation facade. The pinned Protocol FSM owns all arithmetic."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import uuid

from capital import __version__
from capital.assets import declared as declared_assets, matches as asset_matches
from capital import (
    agent_brief, assets, capacity, coa, covenants, dossier, forecast, interest_trace, margin, overlay, portfolio_snapshot,
    recovery, refund_frontier, risk, risk_whatif, shared_caps,
)
from capital.agent_lane import AgentLane, AgentLaneError, ident as agent_ident
from capital.auth import (
    AGENT_PROPOSE, AGENT_PROPOSE_CHANGE, AGENT_QUERY, AGENT_QUERY_SUBJECT, AGENT_QUERY_CASE, AGENT_WITHDRAW,
    DEFAULT_ROLE, OP_PERMISSIONS, OVERLAY_COMMAND, PROVENANCE as ROLE_PROVENANCE,
    ROLES, UNLABELED, Principal, require, LocalRoleAuthorizer,
)
from capital.observability import OVERLAY_OPERATIONS, Observability
from capital.overlay_replay import (
    f04_repayment_operation_id, journal_day, repayment_effect_violation, restore_entries, validate_repayment_links,
)
from capital.decisions import DecisionIndex
from capital.export import VOLATILE_KEYS, UnsignedSigner, build_manifest, manifest_status
from capital.gate_producer import GateProtocolError, TransportLost
from capital.producer import CreditError, PinnedFsmProducer
from capital.projection import ProjectionError, SimulationProjection
from capital.protocol import (
    PROVENANCE, VENDOR, MockSettlement, SettlementMachine, matches_workspace_state_digest, simulated_receipt,
)
from capital.recon import build_reconciliation
from capital.policy import (
    POLICY_LABEL, POLICY_NOT_BOUND, SCENARIO_ID, DecisionNoteSettlementPolicy,
    apply_order, probe_order_freeze,
)
from capital.scenarios import ORDER, POLICY, STATEMENT, definitions, replay_scenarios
from capital.shadow import DecisionNoteShadow, SHADOW_LABEL, SHADOW_MODE, SHADOW_PROVENANCE
from capital.statement import build_statement
from capital.setoff import DecisionNoteSetoff
from capital.resources import note_path
from capital.terms import TERMS_NOT_BOUND, DecisionNoteTermsPolicy
from capital.underwriting import DecisionNoteUnderwriting
from capital import extension, slices, observation_record
from capital.readiness import GROUPS, UPSTREAM_BINDING_NOTE, resolve_note_blockers, source_integrity
from capital.resources import vendor_manifest
from capital.store import InMemoryStorage, WorkspaceError, canonical_bytes, envelope, overlay_section, verify_document

OVERLAY_LABEL = 'SIMULATED memo ledger — not a payment, not a receivable, not an F04 journal entry'
CAPACITY_LABEL = 'DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY'
_REASON_MAX = 120  # a reason is a short note; the entry byte bound still applies
_OVERLAY_TERMS = ('interest_rate', 'term', 'default_loss_treatment')
_OVERLAY_ID = re.compile(r'[a-zA-Z0-9-]{1,80}\Z')
_ADVANCE_REF = re.compile(r'sim-[a-zA-Z0-9-]{1,60}\Z')
MAX_OPERATIONS = 500  # bounded local demo, not a financial limit
# CAPITAL_OVERLAY_STATE §3.4. If the notes are unavailable, existing receipts
# remain readable within these ceilings. Writes still require loaded bounds.
_RESTORE_BYTE_LIMITS = {'ENVELOPE_MAX_BYTES': 4 * 1024 * 1024, 'OVERLAY_ENTRY_MAX_BYTES': 4096}
_LOAD_POLICY = object()
OPS = {
    'offer': {'fixture_id', 'amount'}, 'approve': set(),
    'reject': set(), 'cancel': set(), 'bind_settlement': set(),
    'draw': set(), 'repay': {'amount', 'sequence'}, 'close': set(),
    'default': set(), 'reconcile': set(),
}


def _allocation_fixture(name, cash, rows):
    """Packaged synthetic examples. Class membership is input, priority comes from policy."""
    return canonical_bytes({
        'schema': 'CAPITAL-MULTIPAYEE-SHADOW-INPUT-V1', 'fixture_id': name, 'snapshot_id': 'fx-cut',
        'shadow_cash_krw': cash, 'payees': [
            dict(payee_label=label, class_id=group, shadow_remaining_obligation_krw=due)
            for label, group, due in rows],
    })


_ALLOCATION_FIXTURES = {
    'fx-shortfall': _allocation_fixture('fx-shortfall', 5, [
        ('fx-p2', 'PROTECTED_THIRD_PARTY', 3), ('fx-l1', 'COUNTERPARTY_PROCEEDS', 9),
        ('fx-p1', 'PROTECTED_THIRD_PARTY', 5)]),
    'fx-tie': _allocation_fixture('fx-tie', 2, [
        ('fx-p3', 'PROTECTED_THIRD_PARTY', 1), ('fx-p2', 'PROTECTED_THIRD_PARTY', 1),
        ('fx-p1', 'PROTECTED_THIRD_PARTY', 1)]),
    'fx-surplus': _allocation_fixture('fx-surplus', 10, [
        ('fx-l1', 'COUNTERPARTY_PROCEEDS', 4), ('fx-p1', 'PROTECTED_THIRD_PARTY', 2),
        ('fx-p2', 'PROTECTED_THIRD_PARTY', 1)]),
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def _operator_reason(body):
    if 'operator_reason' not in body:
        return None
    reason = body['operator_reason']
    if type(reason) is not str or overlay.OPERATOR_REASON.fullmatch(reason) is None:
        raise ApiError('INVALID_REASON')
    return reason


def _release_producer(producer):
    """Close an opt-in gate client. The pinned producer has no close method."""
    close = getattr(producer, 'close', None)
    if callable(close):
        close()


def _agent_api_error(code, role=None):
    """Map a lane code to HTTP. Literals stay visible to the facade error scan."""
    detail = {'role': role} if role is not None else None
    if code == 'EXECUTE_AUTHORITY_DISABLED':
        raise ApiError('EXECUTE_AUTHORITY_DISABLED', 403, detail)
    if code == 'TOOL_NOT_ALLOWED':
        raise ApiError('TOOL_NOT_ALLOWED', 403, detail)
    if code == 'GRANT_NOT_CURRENT':
        raise ApiError('GRANT_NOT_CURRENT', 403, detail)
    if code == 'GRANT_EXPIRED':
        raise ApiError('GRANT_EXPIRED', 403, detail)
    if code == 'GRANT_REVOKED':
        raise ApiError('GRANT_REVOKED', 403, detail)
    if code == 'UNKNOWN_GRANT':
        raise ApiError('UNKNOWN_GRANT', 404, detail)
    if code == 'UNKNOWN_PROPOSAL':
        raise ApiError('UNKNOWN_PROPOSAL', 404, detail)
    if code == 'PROPOSAL_BINDING_CONFLICT':
        raise ApiError('PROPOSAL_BINDING_CONFLICT', 409, detail)
    if code == 'PER_ACTION_EXCEEDED':
        raise ApiError('PER_ACTION_EXCEEDED', 400, detail)
    if code == 'CUMULATIVE_EXCEEDED':
        raise ApiError('CUMULATIVE_EXCEEDED', 400, detail)
    if code == 'COUNT_EXCEEDED':
        raise ApiError('COUNT_EXCEEDED', 400, detail)
    if code == 'SCOPE_VIOLATION':
        raise ApiError('SCOPE_VIOLATION', 400, detail)
    if code == 'INVALID_AMOUNT':
        raise ApiError('INVALID_AMOUNT', 400, detail)
    if code == 'INVALID_PERIOD':
        raise ApiError('INVALID_PERIOD', 400, detail)
    if code == 'INVALID_ARGUMENTS':
        raise ApiError('INVALID_ARGUMENTS', 400, detail)
    if code == 'NOT_BOUND':
        raise ApiError('NOT_BOUND', 400, detail)
    raise ApiError('NOT_BOUND', 500, detail)


READ_SCHEMA_VERSION = '0.1'
READ_FIXTURE_MODE = 'REFERENCE_IN_MEMORY'
READ_MODE = 'READ_MODEL_REHEARSAL'
READ_LABEL = ('SIMULATED consumer rehearsal of the READ_MODEL_QUERIES draft 0.1 envelope. '
              'Not a read model, not a ReadObservationV1, not a payment or a loan.')
READ_QUERIES = {
    'credit_advance': 'get_credit_advance',
    'credit_claim': 'get_credit_claim',
    'settlement': 'get_settlement',
}


def _read_api_error(code):
    """Map a pinned reader code to HTTP. Literals stay visible to the facade error scan."""
    if code == 'INVALID_ID':
        raise ApiError('INVALID_ID', 400)
    if code == 'UNKNOWN_ADVANCE':
        raise ApiError('UNKNOWN_ADVANCE', 404)
    if code == 'UNKNOWN_CLAIM':
        raise ApiError('UNKNOWN_CLAIM', 404)
    if code == 'UNKNOWN_SETTLEMENT':
        raise ApiError('UNKNOWN_SETTLEMENT', 404)
    raise ApiError('READ_ONLY_INVARIANT', 500)


class ApiError(Exception):
    def __init__(self, code, status=400, detail=None):
        self.code, self.status, self.detail = code, status, detail
        super().__init__(code)


class CapitalService:
    def __init__(self, storage=None, authorizer=None, signer=None, *, projection=None, coa_projection=None, producer=None, terms=None, policy=None, underwriting=None, setoff=None, observability=None, decisions=None, shadow=None, overlay_bounds=None, repayment_bounds=None, recovery_policy=_LOAD_POLICY, slice_policy=_LOAD_POLICY, extension_policy=_LOAD_POLICY):
        self.lock = threading.RLock()
        self.authorizer = authorizer or LocalRoleAuthorizer()
        self.signer = signer if signer is not None else UnsignedSigner()
        self.storage = InMemoryStorage() if storage is None else storage
        self.instance_id = str(uuid.uuid4())
        self.storage.writer_instance = self.instance_id
        # Default producer is the pinned FSM adapter. Injection replaces that
        # object; the command path below does not call CreditMachine directly.
        self.producer = producer if producer is not None else PinnedFsmProducer()
        self.projection_port = projection if projection is not None else SimulationProjection()
        self.coa_projection = coa_projection if coa_projection is not None else coa.CoaCandidateProjection()
        self.terms = terms if terms is not None else DecisionNoteTermsPolicy()
        self.policy = policy if policy is not None else DecisionNoteSettlementPolicy()
        self.underwriting = underwriting if underwriting is not None else DecisionNoteUnderwriting(self.terms)
        self.setoff = setoff if setoff is not None else DecisionNoteSetoff(self.terms, self.policy)
        self.shadow = shadow if shadow is not None else DecisionNoteShadow(
            allocation_note=policy.note if isinstance(policy, DecisionNoteSettlementPolicy) else None)
        self.decision_index = decisions if decisions is not None else DecisionIndex()
        self.agent_lane = AgentLane(self.terms)
        self.agent_brief_policy = agent_brief.DisclosurePolicy()
        self.agent_case_grants = agent_brief.GrantRegistry(self.instance_id, self.agent_brief_policy)
        self.observability = observability or Observability()
        self.receipts = {}
        self.case_fixtures = {}
        self.workspace_status = 'ACTIVE'
        self.overlay_entries = []
        self.recovery_principals = {}
        adopted = overlay.load_bounds(note_path(overlay.STATE_NOTE), note_path(overlay.EXPORT_NOTE))
        self.capacity_policy = capacity.load_policy(note_path(capacity.NOTE), overlay_bounds=adopted)
        self.overlay_bounds = capacity.bounded_by(adopted, overlay_bounds, (*overlay.BOUND_NAMES, 'max_step_days'))
        self.recovery_policy = recovery.load_policy(self.terms) if recovery_policy is _LOAD_POLICY else recovery_policy
        self.extension_policy = extension.load_policy(self.terms) if extension_policy is _LOAD_POLICY else extension_policy
        self.slice_policy = slices.load_policy(self.terms)
        if slice_policy is not _LOAD_POLICY:
            limits = slice_policy.get('bounds') if type(slice_policy) is dict else None
            original = self.slice_policy and self.slice_policy['bounds']
            limits = capacity.bounded_by(original, limits, original) if original and limits else None
            self.slice_policy = {**slice_policy, 'bounds': limits} if limits else None
        self.repayment_bounds = capacity.bounded_by(
            overlay.load_repayment_bounds(note_path(overlay.REPAYMENT_NOTE)),
            repayment_bounds, overlay.REPAYMENT_BOUND_NAMES)
        self.source = vendor_manifest()
        self._scenario_results = None
        self._load_workspace()

    @property
    def scenario_results(self):
        """Replay disposable scenarios only when read, once per service instance."""
        with self.lock:
            if self._scenario_results is None:
                self._scenario_results = replay_scenarios()
            return self._scenario_results

    @property
    def machine(self):
        return self.producer.machine

    @property
    def fixtures(self):
        return self.producer.fixtures

    def workspace_view(self):
        kind = 'LOCAL_FILE_WORKSPACE' if self.storage.durable_label == 'LOCAL_FILE_WORKSPACE' else 'MEMORY'
        path = getattr(self.storage, 'path', None)
        return {'kind': kind, 'status': self.workspace_status, 'path': None if path is None else str(path)}

    def _load_workspace(self):
        try:
            document = self.storage.load()
        except WorkspaceError as exc:
            self.workspace_status = exc.code
            return
        if document is None:
            return
        try:
            installed = self._validated_restore(document)
        except WorkspaceError as exc:
            self.workspace_status = exc.code
            self.producer.reset()
            self.receipts = {}
            self.case_fixtures = {}
            self.overlay_entries = []
            return
        restored, self.receipts, self.case_fixtures, self.overlay_entries = installed
        self.recovery_principals = self._index_recovery_principals(overlay_section(document))
        previous = self.producer
        self.producer = restored
        if previous is not restored:
            _release_producer(previous)

    def _validated_restore(self, document):
        verify_document(document)
        payload = document['payload']
        if type(payload) is not dict or set(payload) != {'receipts', 'journal', 'case_fixtures', 'state_digest'}:
            raise WorkspaceError('WORKSPACE_UNREADABLE')
        receipts, journal, mapping, state_digest = (
            payload['receipts'], payload['journal'], payload['case_fixtures'], payload['state_digest'])
        if type(receipts) is not dict or type(journal) is not list or type(mapping) is not dict or type(state_digest) is not str:
            raise WorkspaceError('WORKSPACE_UNREADABLE')
        # Historical occupancy never goes through the fresh admission or fact gates.
        section = overlay_section(document)
        bounds = self.overlay_bounds or (self.capacity_policy.hard_limits if self.capacity_policy else _RESTORE_BYTE_LIMITS)
        if (len(receipts) > MAX_OPERATIONS
                or (section and 'OVERLAY_MAX_ENTRIES' in bounds and len(section['journal']) > bounds['OVERLAY_MAX_ENTRIES'])):
            raise WorkspaceError('WORKSPACE_UNREADABLE')
        self._require_receipts(receipts)
        restored = None
        try:
            try:
                restored = self.producer.restored(copy.deepcopy(journal))
            except CreditError as exc:
                raise WorkspaceError('WORKSPACE_UNREADABLE') from exc
            if not matches_workspace_state_digest(restored, state_digest):
                raise WorkspaceError('WORKSPACE_UNREADABLE')
            expected = {}
            seen = []
            for entry in journal:
                advance_id = entry['advance_id']
                if advance_id not in seen:
                    seen.append(advance_id)
                    expected[advance_id] = restored.view(advance_id)['claim_id']
            if mapping != expected or any(fixture_id not in self.fixtures.rows for fixture_id in mapping.values()):
                raise WorkspaceError('WORKSPACE_UNREADABLE')
            for entry in journal:
                stored = receipts.get(entry['idempotency_key'])
                if stored is None or stored['receipt'].get('outcome') != 'ACCEPTED':
                    raise WorkspaceError('WORKSPACE_UNREADABLE')
                if entry['op'] == 'repay' and repayment_effect_violation(entry, stored['receipt']):
                    raise WorkspaceError('WORKSPACE_UNREADABLE')
            labeled = self._label_restored_receipts(receipts)
            mapping_copy = copy.deepcopy(mapping)
            entries = self._restore_overlay(document, len(journal))
            if capacity.evaluate(document, receipt_max=MAX_OPERATIONS, bounds=bounds,
                                 repayment_bounds=self.repayment_bounds, policy=self.capacity_policy):
                raise WorkspaceError('WORKSPACE_UNREADABLE')
            try:
                validate_repayment_links(entries, journal, receipts=receipts)
                recovery.validate_links(entries, journal)
                slices.validate_links(entries, journal, self.fixtures,
                                      reason_bounds=self.slice_policy.get('bounds') if self.slice_policy else None)
                observation_record.validate_links(entries, journal, self.fixtures)
                extension.validate_links(entries, journal, receipts)
            except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
                raise WorkspaceError('WORKSPACE_UNREADABLE') from exc
        except Exception:
            if restored is not None and restored is not self.producer:
                _release_producer(restored)
            raise
        return restored, labeled, mapping_copy, entries

    def _restore_overlay(self, document, journal_length):
        """FOLD_THEN_VERIFY. A legacy v1 record is an empty overlay; a broken section is fatal, never repaired."""
        section = overlay_section(document)
        if section is None:
            return []
        try:
            return restore_entries(section, journal_length)
        except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
            raise WorkspaceError('WORKSPACE_UNREADABLE') from exc

    def _label_restored_receipts(self, receipts):
        """Keep a stored role. A pre-label workspace file loads as UNLABELED and is not rewritten here."""
        labeled = copy.deepcopy(receipts)
        for stored in labeled.values():
            receipt = stored['receipt']
            if 'role' not in receipt and 'role_provenance' not in receipt:
                receipt['role'] = UNLABELED
                receipt['role_provenance'] = UNLABELED
                continue
            role, provenance = receipt.get('role'), receipt.get('role_provenance')
            if role == UNLABELED and provenance == UNLABELED:
                continue
            if type(role) is not str or role not in ROLES or provenance != ROLE_PROVENANCE:
                raise WorkspaceError('WORKSPACE_UNREADABLE')
        return labeled

    def _require_receipts(self, receipts):
        for key, stored in receipts.items():
            if type(key) is not str or type(stored) is not dict or set(stored) != {'fingerprint', 'receipt'}:
                raise WorkspaceError('WORKSPACE_UNREADABLE')
            fingerprint, receipt = stored['fingerprint'], stored['receipt']
            if type(fingerprint) is not str or len(fingerprint) != 64 or any(char not in '0123456789abcdef' for char in fingerprint):
                raise WorkspaceError('WORKSPACE_UNREADABLE')
            if type(receipt) is not dict or receipt.get('operation_id') != key or receipt.get('outcome') not in ('ACCEPTED', 'REJECTED'):
                raise WorkspaceError('WORKSPACE_UNREADABLE')
            if 'operator_reason' in receipt and (type(receipt['operator_reason']) is not str
                    or overlay.OPERATOR_REASON.fullmatch(receipt['operator_reason']) is None):
                raise WorkspaceError('WORKSPACE_UNREADABLE')
            if type(receipt.get('instance_id')) is not str or not simulated_receipt(receipt):
                raise WorkspaceError('WORKSPACE_UNREADABLE')

    def _workspace_payload(self, producer, receipts, case_fixtures):
        return {'receipts': receipts, 'journal': producer.export_journal(),
                'case_fixtures': case_fixtures, 'state_digest': producer.state_digest()}

    @staticmethod
    def _index_recovery_principals(section):
        """Index only binding and principal fields from a freshly folded or verified section."""
        if section is None:
            return {}
        state = section['overlay_state']['state']
        return {
            ref: {'advance_id': anchor['advance_id'], 'claim_id': anchor['claim_id'],
                  'beneficiary_role': anchor['beneficiary_role'],
                  'principal_krw': anchor['principal_krw'],
                  'outstanding_krw': recovery.position(state, ref)['principal_krw']}
            for ref, anchor in state.get('default_anchors', {}).items()
        }

    def _persist(self, entries=None):
        entries = self.overlay_entries if entries is None else entries
        payload = self._workspace_payload(self.producer, self.receipts, self.case_fixtures)
        if entries:
            section = overlay.build_section(entries)
            principals = self._index_recovery_principals(section)
            self.storage.save(payload, overlay=section)
            self.recovery_principals = principals
        else:
            self.storage.save(payload)
            self.recovery_principals = {}

    def snapshot(self, role=None):
        with self.lock:
            cases = [self.machine.view(key) for key in sorted(self.case_fixtures)]
            principal = Principal(role or DEFAULT_ROLE)
            gate = {'close_gate': overlay.close_gates(overlay.fold(self.overlay_entries))} if self.overlay_entries else {}
            return {**gate, 'instance_id': self.instance_id, 'version': __version__, 'mode': 'LOCAL_SIMULATION',
                    'provenance': PROVENANCE, 'durable': self.storage.durable_label, 'funds_executed': False,
                    'source_commit': self.source['commit'], 'assets': declared_assets(), 'cases': cases,
                    'fixtures': copy.deepcopy(self.fixtures.rows),
                    'state_digest': self.machine.state_digest(),
                    'operation_count': len(self.receipts), 'operation_capacity': MAX_OPERATIONS,
                    'capacity': self._capacity_diagnostics(),
                    'auth': self.authorizer.describe(principal),
                    'workspace': self.workspace_view(),
                    'terms': self._terms_snapshot(),
                    'decisions': [self._terms_decision_line(),
                                  self._policy_decision_line(),
                                  'Bank/PG, production DB and deployment: NOT_AUTHORIZED',
                                  'Finance projection/backend/export design: PENDING_NOT_ADOPTED']}

    def evidence(self):
        """Pass through immutable source values; never derive sales or real cash."""
        with self.lock:
            rows = []
            for key in sorted(self.fixtures.rows):
                view = self.fixtures.view(key)
                claim = view['claim']
                rows.append({'claim_id': key, 'trade_id': view['trade_id'],
                             'phase': view['phase'], 'currency': view['currency'],
                             'gross_face': claim['gross'],
                             'confirmed_cash': claim['confirmed_cash'],
                             'distributed_cash': claim['distributed_cash'],
                             'undistributed_cash': claim['undistributed_cash'],
                             'refund_face': claim['refund_face'],
                             'refund_outstanding': claim['refund_outstanding'],
                             'refund_bearer_policy': claim['refund_bearer_policy'],
                             'recovery_due': claim['recovery_due'],
                             'obligations': claim['obligations'],
                             'profile': self.fixtures.profile(key),
                             'source_view_digest': digest(view)})
            return {'mode': 'READ_ONLY_FIXTURE', 'provenance': 'MOCK_SETTLEMENT_ONLY',
                    'instance_id': self.instance_id, 'source_commit': self.source['commit'],
                    'source_scope': ('13 immutable synthetic settlement views; fixture-v1 plus the '
                                     'CAPITAL-DEMO-BOOK-V1 SYNTHETIC_FIXTURE_PROFILE claims'),
                    'source_cut': None, 'live_completeness': 'NOT_BOUND',
                    'unavailable': ['provider_authorized_amount', 'issued_rights_amount',
                                    'primary_sales', 'resale_sales', 'actual_paid',
                                    'unconfirmed_external_payout', 'tax_reporting'],
                    'rows': rows, 'funds_executed': False, 'durable': False}

    def scenarios(self, scenario_id=None):
        with self.lock:
            common = {'instance_id': self.instance_id, 'source_commit': self.source['commit'],
                      'mode': 'READ_ONLY_SCENARIOS', 'funds_executed': False,
                      'workspace_state_digest': self.machine.state_digest()}
            if scenario_id is not None:
                if scenario_id not in self.scenario_results:
                    raise ApiError('UNKNOWN_SCENARIO', 404)
                return {**common, 'scenario': copy.deepcopy(self.scenario_results[scenario_id])}
            return {**common, 'scenarios': [{'id': row['id'], 'title': row['title'],
                      'description': row['description'], 'steps': len(row['steps']),
                      'all_predicates_matched': row['all_predicates_matched']}
                     for row in self.scenario_results.values()]}

    def _terms_provenance(self):
        status = self.terms.status()
        return {key: status.get(key, 'NONE' if key == 'notes_source' else None)
                for key in ('notes_source', 'note_sha256')}

    def _terms_quote(self):
        policy = self.terms.status()
        if policy.get('status') == 'NOT_BOUND':
            return TERMS_NOT_BOUND
        version = policy.get('terms_version') or ''
        return f'PROVISIONAL per docs/decisions/CAPITAL_FINANCIAL_TERMS.md ({version})'

    def _terms_snapshot(self):
        policy = self.terms.status()
        return {
            'status': policy['status'],
            'reason': policy['reason'],
            'terms_version': policy['terms_version'],
            **self._terms_provenance(),
        }

    def _terms_decision_line(self):
        return self._terms_quote()

    def _policy_quote(self):
        applied = self.policy.allocation(POLICY)
        version = applied.get('policy_version')
        if applied.get('outcome') == 'NOT_BOUND' or not version:
            return POLICY_NOT_BOUND
        return f'PROVISIONAL per docs/decisions/CAPITAL_SETTLEMENT_POLICY.md ({version})'

    def _asset_quote(self):
        line = self.decision_index.note_line(UPSTREAM_BINDING_NOTE)
        return (f'KRW declared once as an AssetSpec (fiat/KRW, decimals 0, max_atoms 10^12 fixture bound), '
                f'{line}; any other asset on a command is rejected ASSET_MISMATCH before it is applied; '
                f'asset registry, u128 and FX stay NOT_BOUND')

    def _policy_decision_line(self):
        return self._policy_quote() + ' — ' + POLICY_LABEL

    def _terms_envelope(self, payload):
        return {
            **payload,
            'funds_executed': False,
            'workspace_mutated': False,
            'write_authorized': False,
            'instance_id': self.instance_id,
            'observed_state_digest': self.machine.state_digest(),
        }

    def _require_day(self, value):
        if type(value) is not int or value < 0 or len(str(value)) > 6:
            raise ApiError('INVALID_ARGUMENTS')

    def _require_cash(self, value):
        if type(value) is not int or value < 0 or len(str(value)) > 13:
            raise ApiError('INVALID_ARGUMENTS')

    def _case_gate(self, advance_id, case):
        """Caller holds the lock. Gate from the view; APPROVED peeks at preview_draw."""
        gate = case['settlement_gate']
        if case['phase'] == 'APPROVED':
            try:
                preview = self.producer.preview_draw(advance_id)
            except CreditError:
                preview = None
            if preview is not None:
                gate = preview['credit']['settlement_gate']
        return gate

    def terms_status(self):
        """Read-only policy status. Does not touch receipts or the FSM journal."""
        with self.lock:
            frozen = self._frozen()
            try:
                return self._terms_envelope(self.terms.status())
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _extension_inputs(self, advance_id, case, as_of_day, state=None):
        if state is None:
            if not any(e['kind'] == overlay.KIND_EXTENSION for e in self.overlay_entries):
                return {}
            state = overlay.fold(self.overlay_entries)
        view = extension.projection(state, self.overlay_entries, self.terms, advance_id,
                                    case['outstanding_exposure'], as_of_day)
        return {'extended': view} if view else {}

    def case_terms(self, advance_id, instance_id, draw_day, as_of_day, expected_settlement_cash_day=None):
        """Read-only simulated overlay for one case. Days are hypothetical query inputs."""
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if advance_id not in self.case_fixtures:
                raise ApiError('UNKNOWN_ADVANCE', 404)
            self._require_day(draw_day)
            self._require_day(as_of_day)
            if expected_settlement_cash_day is not None:
                self._require_day(expected_settlement_cash_day)
            frozen = self._frozen()
            try:
                case = self.machine.view(advance_id)
                claim = self.fixtures.view(self.case_fixtures[advance_id])['claim']
                gate = self._case_gate(advance_id, case)
                body = self.terms.overlay(
                    case, claim, draw_day=draw_day, as_of_day=as_of_day,
                    expected_settlement_cash_day=expected_settlement_cash_day, gate=gate,
                    **self._extension_inputs(advance_id, case, as_of_day))
                body = dict(body)
                body['advance_id'] = advance_id
                return self._terms_envelope({**body, **self._terms_provenance()})
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def case_allocation(self, advance_id, instance_id, *, draw_day, as_of_day, cash, expected_settlement_cash_day=None):
        """Read-only repayment allocation quote. Days and cash are hypothetical query inputs."""
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if advance_id not in self.case_fixtures:
                raise ApiError('UNKNOWN_ADVANCE', 404)
            self._require_day(draw_day)
            self._require_day(as_of_day)
            if expected_settlement_cash_day is not None:
                self._require_day(expected_settlement_cash_day)
            self._require_cash(cash)
            frozen = self._frozen()
            try:
                case = self.machine.view(advance_id)
                claim = self.fixtures.view(self.case_fixtures[advance_id])['claim']
                gate = self._case_gate(advance_id, case)
                body = self.terms.allocation(
                    case, claim, draw_day=draw_day, as_of_day=as_of_day,
                    expected_settlement_cash_day=expected_settlement_cash_day, gate=gate, cash=cash,
                    **self._extension_inputs(advance_id, case, as_of_day))
                body = dict(body)
                body['advance_id'] = advance_id
                return self._terms_envelope({**body, **self._terms_provenance()})
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def case_setoff(self, advance_id, instance_id, *, draw_day, as_of_day, expected_settlement_cash_day=None):
        """Read-only set-off proposal quote on the bound settlement view. A proposal only; nothing is posted."""
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if advance_id not in self.case_fixtures:
                raise ApiError('UNKNOWN_ADVANCE', 404)
            self._require_day(draw_day)
            self._require_day(as_of_day)
            if expected_settlement_cash_day is not None:
                self._require_day(expected_settlement_cash_day)
            frozen = self._frozen()
            try:
                case = self.machine.view(advance_id)
                claim = self.fixtures.view(self.case_fixtures[advance_id])['claim']
                gate = self._case_gate(advance_id, case)
                holds = self._slice_source_holds(claim)
                body = self.setoff.proposal(
                    case, claim, draw_day=draw_day, as_of_day=as_of_day,
                    expected_settlement_cash_day=expected_settlement_cash_day, gate=gate,
                    **({'source_holds': holds} if holds else {}))
                body = dict(body)
                body['advance_id'] = advance_id
                return self._terms_envelope(body)
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def terms_portfolio(self, instance_id, *, draw_day=None, as_of_day, expected_settlement_cash_day=None):
        """Read-only simulated rollup across every case. Days are hypothetical query inputs."""
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if draw_day is None:
                draw_day, draw_day_source = 0, 'DEFAULT'
            else:
                self._require_day(draw_day)
                draw_day_source = 'QUERY_PARAMETER'
            self._require_day(as_of_day)
            if expected_settlement_cash_day is not None:
                self._require_day(expected_settlement_cash_day)
            frozen = self._frozen()
            try:
                subjects = []
                folded = overlay.fold(self.overlay_entries)
                for advance_id in sorted(self.case_fixtures):
                    case = self.machine.view(advance_id)
                    claim = self.fixtures.view(self.case_fixtures[advance_id])['claim']
                    subjects.append({'advance_id': advance_id, 'case': case, 'claim': claim,
                                     'gate': self._case_gate(advance_id, case),
                                     **self._extension_inputs(advance_id, case, as_of_day, folded)})
                body = self.terms.portfolio(
                    subjects, draw_day=draw_day, draw_day_source=draw_day_source,
                    as_of_day=as_of_day, expected_settlement_cash_day=expected_settlement_cash_day)
                return self._terms_envelope(body)
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _underwrite_subject(self, advance_id, fixture_id, case, fixture_view, amount, candidate):
        """Caller holds the lock. Collects the read inputs the rule record needs."""
        claim = fixture_view['claim']
        beneficiary = self.fixtures.beneficiary(fixture_id) if candidate else case['beneficiary_role']
        beneficiary_outstanding = 0
        portfolio_outstanding = 0
        sibling_reserved = 0
        for other_id, bound in self.case_fixtures.items():
            view = self.machine.view(other_id)
            portfolio_outstanding += view['outstanding_exposure']
            if view['beneficiary_role'] == beneficiary:
                beneficiary_outstanding += view['outstanding_exposure']
            if bound == fixture_id:
                sibling_reserved = view['reserved_open']
        slice_inputs = self._slice_underwrite_inputs(beneficiary, fixture_id)
        if candidate:
            return {
                **slice_inputs,
                'advance_id': advance_id, 'candidate': True, 'phase': 'CANDIDATE',
                'amount': amount, 'beneficiary_role': beneficiary,
                'settlement_id': fixture_id, 'commit_observed': False,
                'settlement_phase': fixture_view['phase'], 'claim': claim,
                'open_face': sum(line['outstanding'] for line in claim['obligations']),
                'other_reserved': sibling_reserved,
                'beneficiary_outstanding': beneficiary_outstanding,
                'portfolio_outstanding': portfolio_outstanding,
                'incremental': amount,
            }
        own_note = case['amount'] if case['note_status'] == 'NOTED' else 0
        return {
            **slice_inputs,
            'advance_id': advance_id, 'candidate': False, 'phase': case['phase'],
            'amount': amount, 'beneficiary_role': beneficiary,
            'settlement_id': case['settlement_id'],
            'commit_observed': case['mock_settlement_commit_observed'],
            'settlement_phase': fixture_view['phase'], 'claim': claim,
            'open_face': case['open_face'],
            'other_reserved': case['reserved_open'] - own_note,
            'beneficiary_outstanding': beneficiary_outstanding,
            'portfolio_outstanding': portfolio_outstanding,
            'incremental': amount if case['drawn_exposure'] == 0 else 0,
        }

    def underwrite(self, advance_id, instance_id, role, *, sim_day=0, amount=None):
        """Read-only simulated decision record. No receipt and no journal write."""
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            self._require_day(sim_day)
            if amount is not None and (type(amount) is not int or amount < 1):
                raise ApiError('INVALID_ARGUMENTS')
            candidate = False
            case = None
            if advance_id in self.case_fixtures:
                case = self.machine.view(advance_id)
                fixture_id = self.case_fixtures[advance_id]
                if amount is not None and amount != case['amount']:
                    raise ApiError('INVALID_ARGUMENTS')
                amount = case['amount']
            elif advance_id in self.fixtures.rows:
                if amount is None:
                    raise ApiError('INVALID_ARGUMENTS')
                candidate = True
                fixture_id = advance_id
            else:
                raise ApiError('UNKNOWN_ADVANCE', 404)
            frozen = self._frozen()
            try:
                fixture_view = self.fixtures.view(fixture_id)
                subject = self._underwrite_subject(
                    advance_id, fixture_id, case, fixture_view, amount, candidate)
                body = self.underwriting.record(subject, decided_by_role=role, sim_day=sim_day)
                return self._terms_envelope(body)
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _policy_envelope(self, payload):
        return {
            **payload,
            'funds_executed': False,
            'workspace_mutated': False,
            'write_authorized': False,
            'instance_id': self.instance_id,
            'observed_state_digest': self.machine.state_digest(),
        }

    def _comparison_row(self, row_id, kind, order):
        applied = apply_order(STATEMENT['gross'], POLICY, STATEMENT, order)
        return {
            'id': row_id,
            'kind': kind,
            'order': list(applied['order']),
            'per_payee': applied['per_payee'],
            'distributed_cash': applied['distributed_cash'],
            'undistributed_cash': applied['undistributed_cash'],
            'invariants': applied['invariants'],
            'label': POLICY_LABEL,
        }

    def _policy_body(self):
        """Caller holds the lock. Uses disposable books only."""
        applied = self.policy.allocation(POLICY)
        note = self.policy.status()
        outcome = applied['outcome']
        rows = []
        decided = None
        if outcome == 'DECIDED' and applied['order'] is not None:
            decided_order = list(applied['order'])
            rows.append(self._comparison_row(SCENARIO_ID, 'DECIDED', decided_order))
            decided = {
                'id': SCENARIO_ID,
                'order': decided_order,
                'policy_version': applied['alloc_version'],
                'policy_digest': applied['policy_digest'],
                'label': POLICY_LABEL,
            }
        rows.append(self._comparison_row('shortfall-platform', 'FIXTURE', list(ORDER)))
        rows.append(self._comparison_row('shortfall-organizer', 'FIXTURE', list(reversed(ORDER))))
        first = list(applied['order']) if outcome == 'DECIDED' and applied['order'] else list(ORDER)
        attempted = list(reversed(ORDER)) if first == list(ORDER) else list(ORDER)
        freeze = probe_order_freeze(STATEMENT['gross'], POLICY, STATEMENT, first, attempted)
        return {
            'label': POLICY_LABEL,
            'mode': 'SIMULATED_POLICY_APPLICATION',
            'provisional': True,
            'outcome': outcome,
            'policy_version': note['policy_version'],
            **{key: note.get(key) for key in ('notes_source', 'note_sha256')},
            'policy_digest': applied['policy_digest'],
            'decided': decided,
            'comparison': rows,
            'order_freeze': {
                'attempted_order': freeze['attempted_order'],
                'refused': freeze['refused'],
                'code': freeze['code'],
                'label': POLICY_LABEL,
            },
            'unsupported': self.policy.unsupported(),
            'upstream_fsm_change_requests': {
                'ownership': 'upstream-owned',
                'items': self.policy.upstream_requests(),
                'label': POLICY_LABEL,
            },
        }

    def policy_status(self):
        """Read-only policy mark. Does not touch receipts or the workspace FSM."""
        with self.lock:
            frozen = self._frozen()
            try:
                applied = self.policy.allocation(POLICY)
                return self._policy_envelope({
                    **{key: self.policy.status().get(key) for key in ('notes_source', 'note_sha256')},
                    'label': POLICY_LABEL,
                    'mode': 'SIMULATED_POLICY_APPLICATION',
                    'provisional': True,
                    'policy_version': applied['policy_version'],
                    'policy_digest': applied['policy_digest'],
                    'outcome': applied['outcome'],
                    'reason': applied['reason'],
                })
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def policy_simulation(self):
        """Apply the decided order on disposable books. Workspace digest stays put."""
        with self.lock:
            frozen = self._frozen()
            try:
                return self._policy_envelope(self._policy_body())
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _shadow_claim_vector(self, claim):
        """Frozen input vector from a pinned view() snapshot. No amounts invented."""
        return {
            'gross': claim['gross'],
            'policy': {'residual_payee': claim['policy']['residual_payee'],
                       'fee_payee': claim['policy']['fee_payee']},
            'obligations': [
                {'payee': row['payee'], 'face': row['face'], 'distributed': row['distributed'],
                 'cancelled_unpaid': row['cancelled_unpaid'], 'outstanding': row['outstanding'],
                 'recovery_due': row['recovery_due']}
                for row in claim['obligations']],
        }

    def _shadow_refund_verdict(self):
        """Per-class shadow of the pinned partial-after view's open refund face."""
        if self.shadow.outcome != 'BOUND':
            return self.shadow.deferred('refund_bearer', None)
        claim = self.scenario_results['partial-after']['final']
        vector = self._shadow_claim_vector(claim)
        per_class = []
        for row in self.shadow.refund_classes():
            variants = [False, True] if row['working_assumption'] else [False]
            for adjudicated in variants:
                refund_id = 'shadow-sim-' + row['id'] + ('-adjudicated' if adjudicated else '')
                result = self.shadow.refund({**vector, 'refunds': [{
                    'refund_id': refund_id, 'amount': claim['refund_face'],
                    'reason_class': row['id'], 'evidence_ref': 'SIMULATED',
                    'adjudicated_platform_fault': adjudicated}]})
                per_class.append(result)
        verdict = {
            'status': 'SHADOW_COMPUTED' if all(
                item['status'] in ('SHADOW_COMPUTED', 'SHADOW_INPUT_UNKNOWN') for item in per_class)
            else 'SHADOW_INCONSISTENT',
            'detail': None,
            'mode': SHADOW_MODE, 'label': SHADOW_LABEL, 'provenance': SHADOW_PROVENANCE,
            'shadow_rules_version': self.shadow.status()['shadow_rules_version'],
            'note_digest': self.shadow.note_digest,
            'source': {'kind': 'PINNED_VIEW_SNAPSHOT', 'claim_id': claim['claim_id'],
                       'scenario': 'partial-after'},
            'per_class': per_class,
        }
        verdict.update({name: False for name in (
            'applied_to_fsm', 'funds_executed', 'policy_adopted', 'bank_debit_observed',
            'right_cancelled', 'external_return_closed', 'legal_debtor_bound',
            'admission_granted', 'workspace_mutated')})
        return verdict

    def _shadow_resale_verdict(self):
        """Shadow unwind of the note's synthetic worked resale example vectors."""
        if self.shadow.outcome != 'BOUND':
            return self.shadow.deferred('resale_prior_contract_cancel_burden', None)
        claim = self.fixtures.view('sim-committed')['claim']
        primary = self._shadow_claim_vector(claim)
        triggers = []
        for item in self.shadow.worked_resale_vectors():
            vector = {**item['vector'], 'primary': primary}
            result = self.shadow.resale(vector)
            result['vector_id'] = item['id']
            triggers.append(result)
        status = 'SHADOW_COMPUTED' if triggers and all(
            row['status'] == 'SHADOW_COMPUTED' for row in triggers) else 'SHADOW_INCONSISTENT'
        verdict = {
            'status': status, 'detail': None,
            'mode': SHADOW_MODE, 'label': SHADOW_LABEL, 'provenance': SHADOW_PROVENANCE,
            'shadow_rules_version': self.shadow.status()['shadow_rules_version'],
            'note_digest': self.shadow.note_digest,
            'source': {'kind': 'NOTE_SYNTHETIC_LITERALS',
                       'note': 'docs/decisions/CAPITAL_SETTLEMENT_POLICY.md',
                       'primary_claim_id': claim['claim_id']},
            'triggers': triggers,
        }
        verdict.update({name: False for name in (
            'applied_to_fsm', 'funds_executed', 'policy_adopted', 'bank_debit_observed',
            'right_cancelled', 'external_return_closed', 'legal_debtor_bound',
            'admission_granted', 'workspace_mutated')})
        return verdict

    def _shadow_item_verdict(self, item, vectors):
        """Computed vectors plus the note's deferred rows, each with its unblock seam."""
        reason = self.shadow.item_binding(item)
        if reason is not None:
            return self.shadow.not_bound(reason)
        results = [self._shadow_run(item, vector) for vector in vectors]
        verdict = self.shadow.not_bound(None)
        verdict.update({
            'status': 'SHADOW_COMPUTED' if results and all(
                row['status'] == 'SHADOW_COMPUTED' for row in results) else 'SHADOW_INCONSISTENT',
            'detail': None,
            'shadow_rules_version': self.shadow.status()['shadow_rules_version'],
            'vectors': results,
            'deferred': self.shadow.deferred_rows(item),
        })
        return verdict

    def _shadow_run(self, item, vector):
        method = {'revenue_participation': self.shadow.participation,
                  'claim_purchase': self.shadow.claim_purchase,
                  'residual_and_late_cash': self.shadow.residual_partition}[item]
        return method(vector)

    @staticmethod
    def _shadow_uc_vector(vector_id, source, view):
        return {
            'vector_id': vector_id, 'input_source': source,
            'confirmed_cash': view['confirmed_cash'],
            'undistributed_cash': view['undistributed_cash'],
            'refund_outstanding': view['refund_outstanding'],
            'reclassified': view['fixture_reclassified'],
            'pg_adjustment_outstanding': view['pg_adjustment_outstanding'],
            'obligations': [
                {'face': row['face'], 'distributed': row['distributed'],
                 'cancelled_unpaid': row['cancelled_unpaid'], 'outstanding': row['outstanding']}
                for row in view['obligations']],
        }

    def _shadow_late_cash_accepted_view(self):
        """late-cash replayed on a disposable book, then a full mock cancel acceptance."""
        late = next(row for row in definitions() if row[0] == 'late-cash')
        book = MockSettlement()
        claim_id = 'sim-lab-late-cash-accepted'
        book.recognize_claim(claim_id, trade_id='sim-lab-trade', gross=100_000,
                             debtor_role='fixture-merchant', policy=POLICY)
        for command in late[3]:
            getattr(book, command['op'])(claim_id, **copy.deepcopy(command['args']))
        book.observe_mock_cancel_acceptance(claim_id, source_id='sim-accept-late', amount=100_000)
        return book.view(claim_id)

    def _shadow_participation_verdict(self):
        vectors = [{**(row['inputs'] or {}), 'paid_to_date': 0, 'vector_id': row['id'],
                    'input_source': 'NOTE_VECTOR_FIRST_POSTING_NO_STORED_STATE'}
                   for row in self.shadow.note_vectors('revenue_participation')]
        return self._shadow_item_verdict('revenue_participation', vectors)

    def _shadow_claim_purchase_verdict(self):
        vectors = [{**(row['inputs'] or {}), 'vector_id': row['id'],
                    'input_source': 'NOTE_SYNTHETIC_VECTOR'}
                   for row in self.shadow.note_vectors('claim_purchase')]
        return self._shadow_item_verdict('claim_purchase', vectors)

    def _shadow_residual_verdict(self):
        if self.shadow.item_binding('residual_and_late_cash') is not None:
            return self._shadow_item_verdict('residual_and_late_cash', [])
        overpay_rows = [{'face': 95_000, 'distributed': 95_000, 'cancelled_unpaid': 0, 'outstanding': 0},
                        {'face': 5_000, 'distributed': 5_000, 'cancelled_unpaid': 0, 'outstanding': 0}]
        vectors = [
            self._shadow_uc_vector('V-UC-split-statement', 'PINNED_VIEW_SNAPSHOT:split-statement:step3',
                                   self.scenario_results['split-statement']['steps'][2]['view']),
            self._shadow_uc_vector('V-UC-late-cash-open-refund', 'PINNED_VIEW_SNAPSHOT:late-cash:final',
                                   self.scenario_results['late-cash']['final']),
            self._shadow_uc_vector('V-UC-late-cash-accepted',
                                   'DISPOSABLE_REPLAY:late-cash+full-mock-acceptance',
                                   self._shadow_late_cash_accepted_view()),
            {'vector_id': 'V-UC-overpay', 'input_source': 'SYNTHETIC_LITERAL',
             'confirmed_cash': 101_000, 'undistributed_cash': 1_000, 'refund_outstanding': 0,
             'reclassified': False, 'pg_adjustment_outstanding': 0, 'obligations': overpay_rows},
        ]
        return self._shadow_item_verdict('residual_and_late_cash', vectors)

    def _shadow_body(self):
        """Side-by-side pinned and shadow verdicts for the unsupported items."""
        items = []
        for row in self.policy.unsupported():
            name = row['item']
            if name == 'refund_bearer':
                verdict = self._shadow_refund_verdict()
            elif name == 'resale_prior_contract_cancel_burden':
                verdict = self._shadow_resale_verdict()
            elif name == 'revenue_participation':
                verdict = self._shadow_participation_verdict()
            elif name == 'claim_purchase':
                verdict = self._shadow_claim_purchase_verdict()
            elif name == 'residual_and_late_cash':
                verdict = self._shadow_residual_verdict()
            else:
                verdict = self.shadow.deferred(name, None)
            items.append({'item': name, 'pinned': row, 'shadow': verdict})
        bound = self.shadow.outcome == 'BOUND'
        body = {
            'label': SHADOW_LABEL,
            'mode': SHADOW_MODE,
            'provenance': SHADOW_PROVENANCE,
            'provisional': True,
            'shadow_rules_version': 'CAPITAL-SHADOW-V1',
            'policy_version': self.shadow.policy_version,
            'note_digest': self.shadow.note_digest,
            'outcome': 'SHADOW_COMPUTED' if bound else 'SHADOW_NOT_BOUND',
            'reason': None if bound else self.shadow.reason,
            'multipayee_allocation': {name: self.shadow.multipayee_allocation(raw)
                                      for name, raw in _ALLOCATION_FIXTURES.items()},
            'items': items,
            'applied_to_fsm': False,
            'policy_adopted': False,
            'bank_debit_observed': False,
            'right_cancelled': False,
            'external_return_closed': False,
            'legal_debtor_bound': False,
            'admission_granted': False,
        }
        return body

    def policy_shadow(self):
        """Shadow arithmetic on frozen input vectors. Nothing is applied."""
        with self.lock:
            frozen = self._frozen()
            try:
                return self._policy_envelope(self._shadow_body())
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def decisions(self):
        """Read-only index of the decision notes. Does not touch receipts or the workspace FSM."""
        with self.lock:
            frozen = self._frozen()
            try:
                return self._terms_envelope(self.decision_index.body())
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def readiness(self):
        with self.lock:
            terms_note = self._terms_quote()
            policy_note = self._policy_quote()
            groups = resolve_note_blockers(copy.deepcopy(GROUPS), self.decision_index.note_line)
            return {'instance_id': self.instance_id, 'mode': 'LOCAL_READINESS_ONLY',
                    'source_commit': self.source['commit'], 'upstream_binding': 'NOT_BOUND',
                    'source_integrity': source_integrity(VENDOR, self.source),
                    'groups': groups, 'production_authorized': False,
                    'upstream_nodes_completed': [], 'policy_adopted': False,
                    'requirement_notes': {
                        'CAP-01': terms_note,
                        'CAP-02': policy_note,
                        'CAP-03': policy_note,
                        'CAP-04': terms_note,
                        'CAP-05': policy_note,
                        'CAP-06': policy_note,
                        'CAP-09': 'local five-category statement only; primary_sales, resale_sales and actual_paid stay NOT_BOUND and are never summed',
                        'CAP-12': self._asset_quote(),
                        'CAP-13': 'local candidate projection; fin-ledger-contract still upstream',
                        'CAP-14': 'local reconciliation diagnostics only; no bank reconciliation or provider-authenticated completeness',
                        'CAP-15': 'local hashed manifest and SignaturePort only; not stage7 authenticated export; no external key, cross-service cursor, watermark, or retention duration; retention_policy names five empty owner slots',
                        'CAP-16': 'local facade contract capital-local-facade/1 at capital/contract/facade-v1.json; producer vectors are not SEMANTIC_CONFORMANCE; exact producer/SDK tuple stays NOT_BOUND'}}

    def projection(self, mode=None):
        """Fold copies of the accepted journal and fixture views. Nothing is cached or written."""
        with self.lock:
            if mode == coa.MODE:
                return self._projection_coa()
            if mode not in (None, 'simulation'):
                raise ApiError('NOT_BOUND', 400)
            before_canon = self.machine.canonical_state()
            before_receipts = copy.deepcopy(self.receipts)
            before_rows = copy.deepcopy(self.fixtures.rows)
            journal = self.machine.export_journal()
            evidence = [self.fixtures.view(key) for key in sorted(self.fixtures.projection_ids)]
            cut = self.machine.state_digest()
            try:
                projected = self.projection_port.project(journal, evidence)
            except ProjectionError as exc:
                raise ApiError(exc.code, 500) from exc
            if (self.machine.canonical_state() != before_canon or self.receipts != before_receipts
                    or self.fixtures.rows != before_rows or self.machine.state_digest() != cut
                    or len(self.receipts) != len(before_receipts)):
                raise ApiError('PROJECTION_INVARIANT', 500)
            return {'instance_id': self.instance_id, 'mode': 'LOCAL_PROJECTION_CANDIDATE',
                    'chart': SimulationProjection.CHART_VERSION,
                    'accounting_policy': 'SYNTHETIC_UNADOPTED', 'tax': 'NOT_BOUND', 'legal': 'NOT_BOUND',
                    'cut': cut, 'source_commit': self.source['commit'], 'funds_executed': False,
                    'policy_adopted': False, 'workspace_mutated': False, 'operating_ledger': 'NOT_BOUND',
                    'entries': projected['entries'], 'accounts': projected['accounts'],
                    'read_model': projected['read_model'], 'conservation': projected['conservation']}

    def _allowance_context(self):
        """Caller holds lock: detached facts for the separate read-only V2 candidate."""
        policy = coa.allowance_policy()
        journal = self.machine.export_journal()
        state = overlay.fold(self.overlay_entries)
        cut = {'f04_state_digest': self.machine.state_digest(),
               'overlay_digest': overlay.state_digest(state), 'overlay_sim_day': state['sim_day']}
        population = {'asset': copy.deepcopy(assets.KRW), 'advance_ids': sorted(self.case_fixtures)}
        try:
            drawn = {r['advance_id']: r for r in self._overlay_subjects(self.overlay_entries)}
            advances = []
            for ref in population['advance_ids']:
                ledger = self._ledger_terms(drawn[ref]) if ref in drawn else None
                advances.append({'advance_id': ref, 'case': copy.deepcopy(self.machine.view(ref)),
                                 'ledger_terms': ledger})
            risk_body = self.risk()
        except (ApiError, ValueError, KeyError, TypeError):
            return None
        reserve = risk_body.get('reserve', {})
        risk_evidence = {'source_cut': copy.deepcopy(cut), 'population': copy.deepcopy(population),
                         'policy_context': copy.deepcopy(policy),
                         'requirement_krw': reserve.get('requirement_krw'),
                         'provision_total_krw': (sum(r['provision_krw'] for r in reserve['rows'])
                                                 if reserve.get('complete') else None),
                         'complete': reserve.get('complete', False)}
        return copy.deepcopy({'source_cut': cut, 'population': population, 'policy_context': policy,
                              'journal_digest': risk._digest(journal), 'advances': advances,
                              'terms_version': self.terms.status()['terms_version'],
                              'reserve_terms': risk._value(self.terms, 'reserve'), 'risk': risk_evidence})

    def _projection_coa(self):
        """Additive CAPITAL-COA-V1 candidate. Folds copies; V1 output and state are untouched."""
        with self.lock:
            frozen = self._frozen()
            try:
                journal = self.machine.export_journal()
                evidence = [self.fixtures.view(key) for key in sorted(self.fixtures.projection_ids)]
                cut = self.machine.state_digest()
                try:
                    projected = self.coa_projection.project(
                        journal, evidence, overlay_entries=copy.deepcopy(self.overlay_entries),
                        allowance_context=self._allowance_context())
                except ProjectionError as exc:
                    raise ApiError(exc.code, 500) from exc
                return {'instance_id': self.instance_id, 'mode': 'LOCAL_PROJECTION_COA_CANDIDATE',
                        'chart': coa.CHART_VERSION, 'coa_version': coa.COA_VERSION,
                        'accounting_policy': 'SYNTHETIC_UNADOPTED', 'tax': 'NOT_BOUND', 'legal': 'NOT_BOUND',
                        'cut': cut, 'source_commit': self.source['commit'], 'funds_executed': False,
                        'policy_adopted': False, 'workspace_mutated': False, 'operating_ledger': 'NOT_BOUND',
                        **projected}
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('PROJECTION_INVARIANT', 500)

    def preview_draw(self, advance_id, instance_id):
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if advance_id not in self.case_fixtures:
                raise ApiError('UNKNOWN_ADVANCE', 404)
            case = self.machine.view(advance_id)
            result = {'instance_id': self.instance_id, 'advance_id': advance_id,
                      'mode': 'READ_ONLY_PREVIEW', 'provenance': PROVENANCE,
                      'observed_state_digest': self.machine.state_digest(),
                      'funds_executed': False, 'workspace_mutated': False,
                      'write_authorized': False, 'settlement_gate': case['settlement_gate']}
            if case['phase'] != 'APPROVED':
                return {**result, 'outcome': 'NOT_APPLICABLE', 'reason': 'APPROVED_PHASE_REQUIRED'}
            # Replay only into a disposable process-local copy. No active receipt/key
            # or reservation is added; the actual command must re-evaluate its gates.
            try:
                preview = self.producer.preview_draw(advance_id)
                return {**result, 'outcome': 'WOULD_ACCEPT',
                        'predicted_exposure': preview['credit']['outstanding_exposure'],
                        'settlement_gate': preview['credit']['settlement_gate']}
            except CreditError as exc:
                return {**result, 'outcome': 'WOULD_REJECT', 'reason': exc.code}

    def issue_agent_case_grant(self, subject, claim_id, advance_id):
        """Host-only explicit SIMULATED fixture setup; no HTTP management route."""
        with self.lock:
            return self.agent_case_grants.issue(subject, claim_id, advance_id)

    def revoke_agent_case_grant(self, grant_id):
        with self.lock:
            self.agent_case_grants.revoke(grant_id)

    def set_agent_logical_period(self, period):
        with self.lock:
            self.agent_case_grants.set_period(period)

    def agent_query_case(self, body, role=DEFAULT_ROLE):
        with self.lock:
            try:
                if role != 'agent':
                    raise agent_brief.Unavailable()
                require(self.authorizer, Principal(role), AGENT_QUERY_CASE)
                grant = self.agent_case_grants.authorize(body, self.instance_id, self.agent_lane)
                return agent_brief.build(self, grant)
            except Exception:
                return self.agent_brief_policy.denial()

    def agent_query(self, body, role=DEFAULT_ROLE):
        with self.lock:
            principal = Principal(role if type(role) is str else '')
            require(self.authorizer, principal, AGENT_QUERY)
            frozen = self._machine_frozen()
            try:
                return self._agent_call(lambda: self.agent_lane.query_grant(body))
            finally:
                self._machine_same(frozen)

    def agent_propose(self, body, role=DEFAULT_ROLE):
        with self.lock:
            principal = Principal(role if type(role) is str else '')
            require(self.authorizer, principal, AGENT_PROPOSE)
            frozen = self._machine_frozen()
            try:
                return self._agent_call(lambda: self.agent_lane.propose_action(body))
            finally:
                self._machine_same(frozen)

    def agent_query_subject(self, body, role=DEFAULT_ROLE):
        with self.lock:
            principal = Principal(role if type(role) is str else '')
            require(self.authorizer, principal, AGENT_QUERY_SUBJECT)
            frozen = self._machine_frozen()
            try:
                return self._agent_call(lambda: self.agent_lane.query_subject(body))
            finally:
                self._machine_same(frozen)

    def agent_withdraw_proposal(self, body, role=DEFAULT_ROLE):
        with self.lock:
            principal = Principal(role if type(role) is str else '')
            require(self.authorizer, principal, AGENT_WITHDRAW)
            frozen = self._machine_frozen()
            try:
                return self._agent_call(lambda: self.agent_lane.withdraw_proposal(body))
            finally:
                self._machine_same(frozen)

    def agent_propose_grant_change(self, body, role=DEFAULT_ROLE):
        with self.lock:
            principal = Principal(role if type(role) is str else '')
            require(self.authorizer, principal, AGENT_PROPOSE_CHANGE)
            frozen = self._machine_frozen()
            try:
                return self._agent_call(lambda: self.agent_lane.propose_grant_change(body))
            finally:
                self._machine_same(frozen)

    def agent_execute(self, body, role=DEFAULT_ROLE):
        """An EXECUTE attempt. The body is ignored and nothing is written."""
        del body
        with self.lock:
            principal = Principal(role if type(role) is str else '')
            require(self.authorizer, principal, AGENT_PROPOSE)
            frozen = self._machine_frozen()
            proposals = len(self.agent_lane.proposals)
            try:
                self.agent_lane.refuse_execute()
            except AgentLaneError as exc:
                _agent_api_error(exc.code, principal.role)
            finally:
                self._machine_same(frozen)
                if len(self.agent_lane.proposals) != proposals:
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _agent_call(self, call):
        try:
            return call()
        except AgentLaneError as exc:
            _agent_api_error(exc.code)

    def _machine_frozen(self):
        return (self.machine.state_digest(), self.machine.canonical_state(), len(self.receipts))

    def read_query(self, kind, ident):
        """get_credit_advance, get_credit_claim, get_settlement of READ_MODEL_QUERIES 0.1.

        The body is the pinned view dict, unmodified. The permission is checked by the
        route registry. Visibility classes are UNDETERMINED upstream and not enforced.
        """
        if kind not in READ_QUERIES:
            raise ApiError('NOT_FOUND', 404)
        with self.lock:
            frozen = (self._machine_frozen(), self.machine.export_journal())
            try:
                body = self._read_body(kind, ident)
                accepted = len(self.machine.export_journal())
                if kind == 'settlement':
                    # One settlement book per fixture, so its entry count is its journal length.
                    accepted = body['accepted_entries']
            finally:
                if (self._machine_frozen(), self.machine.export_journal()) != frozen:
                    raise ApiError('READ_ONLY_INVARIANT', 500)
            query = READ_QUERIES[kind]
            return {
                'read_schema_version': READ_SCHEMA_VERSION,
                'query': query,
                'query_digest': digest({'query': query, 'id': ident}),
                'fixture_mode': READ_FIXTURE_MODE,
                'accepted_through': accepted,
                'visibility_enforced': False,
                'visibility_matrix': 'UNDETERMINED',
                'mode': READ_MODE,
                'label': READ_LABEL,
                'body': body,
            }

    def _read_body(self, kind, ident):
        try:
            if kind == 'credit_advance':
                return self.producer.view(ident)
            if kind == 'credit_claim':
                view_claim = getattr(self.machine, 'view_claim', None)
                if view_claim is None:
                    raise ApiError('NOT_BOUND', 400)
                return view_claim(ident)
            try:
                # The fixture reader reports every miss as UNKNOWN_SETTLEMENT. A scratch
                # pinned machine tells a malformed id (INVALID_ID) from an absent one.
                SettlementMachine().view(ident)
            except Exception as exc:
                if getattr(exc, 'code', None) == 'INVALID_ID':
                    raise CreditError('INVALID_ID') from exc
            return self.fixtures.view(ident)
        except CreditError as exc:
            _read_api_error(exc.code)
        except Exception as exc:
            if isinstance(exc, ApiError):
                raise
            _read_api_error(getattr(exc, 'code', None))

    def _machine_same(self, frozen):
        if self._machine_frozen() != frozen:
            raise ApiError('READ_ONLY_INVARIANT', 500)

    def execute(self, body, role=DEFAULT_ROLE):
        with self.lock:
            if type(body) is not dict:
                raise ApiError('INVALID_COMMAND')
            allowed = {'instance_id', 'operation_id', 'op', 'advance_id', 'args'}
            if set(body) - {'proposal_id', 'asset', 'approvals', 'operator_reason'} != allowed or not allowed <= set(body):
                raise ApiError('INVALID_COMMAND')
            # Before instance and idempotency lookups, so a denied role cannot read
            # another role's receipt by replaying its operation_id.
            principal = Principal(role if type(role) is str else '')
            op = body['op']
            if op == 'default' and principal.role == 'agent':
                raise ApiError('RECOVERY_AGENT_FORBIDDEN', 403)
            if type(op) is str and op in OP_PERMISSIONS:
                require(self.authorizer, principal, OP_PERMISSIONS[op])
            else:
                require(self.authorizer, principal, 'command:submit')
            if self.workspace_status != 'ACTIVE':
                raise ApiError(self.workspace_status, 503)
            if body['instance_id'] != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            # The optional asset must equal the one declared spec. A mismatch is a boundary
            # error like INVALID_COMMAND: before the fingerprint and receipt lookup, so no
            # journal entry, receipt or idempotency record exists for it. After the
            # authorizer, so a denied role learns nothing from validation. asset is not in
            # the fingerprint: only one value is ever accepted, so it cannot conflict.
            if 'asset' in body and not asset_matches(body['asset']):
                raise ApiError('ASSET_MISMATCH')
            operator_reason = _operator_reason(body)
            operation_id = body['operation_id']
            if type(operation_id) is not str or not re.fullmatch(r'[a-zA-Z0-9-]{1,80}', operation_id):
                raise ApiError('INVALID_OPERATION_ID')
            # Instance id authorizes the session. proposal_id is a citation, not identity.
            # A bad citation is rejected before the fingerprint, which stays
            # operation_id, op, advance_id, and args. Observability counters are not inputs.
            if 'proposal_id' in body and not agent_ident(body['proposal_id']):
                raise ApiError('INVALID_ARGUMENTS')
            if op == 'default' and (type(body['args']) is not dict or body['args'] != {} or type(body['advance_id']) is not str or not _ADVANCE_REF.fullmatch(body['advance_id'])):
                raise ApiError('INVALID_ARGUMENTS')
            if 'approvals' in body and op != 'default':
                raise ApiError('INVALID_COMMAND')
            labels = self._recovery_approvals(body.get('approvals', [])) if op == 'default' else []
            identity = {'operation_id': operation_id, 'op': body['op'],
                        'advance_id': body['advance_id'], 'args': body['args']}
            if labels:
                identity['approvals'] = labels
            fingerprint = digest(identity)
            prior = self.receipts.get(operation_id)
            if prior:
                if prior['fingerprint'] != fingerprint or prior['receipt'].get('operator_reason') != operator_reason:
                    raise ApiError('IDEMPOTENCY_CONFLICT', 409)
                result = copy.deepcopy(prior['receipt'])
                result['transport_duplicate'] = True
                self._note_receipt(body['op'], result)
                return result
            op, case, args = body['op'], body['advance_id'], body['args']
            if type(op) is not str or op not in OPS:
                self.observability.record_command(op if type(op) is str else None, 'REJECTED', None)
                raise ApiError('UNSUPPORTED_OPERATION')
            if type(case) is not str or not re.fullmatch(r'sim-[a-zA-Z0-9-]{1,60}', case):
                raise ApiError('SYNTHETIC_ID_REQUIRED')
            if type(args) is not dict or set(args) != OPS[op]:
                raise ApiError('INVALID_ARGUMENTS')
            budget = self._command_budget('facade', op, existing_target=case in self.case_fixtures)
            cited = None
            if 'proposal_id' in body:
                try:
                    cited = self.agent_lane.reference(op, args, body['proposal_id'])
                except AgentLaneError as exc:
                    _agent_api_error(exc.code)
            receipt = {'operation_id': operation_id, 'instance_id': self.instance_id,
                       'provenance': PROVENANCE, 'funds_executed': False,
                       'economic_finality_claimed': False, 'transport_duplicate': False,
                       'role': principal.role, 'role_provenance': ROLE_PROVENANCE}
            if cited is not None:
                receipt['proposal_id'] = cited
                receipt['effects_executed'] = False
            if operator_reason is not None:
                receipt['operator_reason'] = operator_reason
            default_entry = None
            recovery_context = {}
            before_journal = self.machine.export_journal()
            if op == 'draw' and case in self.case_fixtures:
                self._slice_draw_guard(case, principal.role)
            if op == 'default':
                if self.recovery_policy is None:
                    raise self._overlay_not_bound('default recovery policy not bound')
                if case in self.case_fixtures:
                    view = self.machine.view(case)
                    self._recovery_authorize(principal.role, labels, view['outstanding_exposure'], body.get('proposal_id'))
                    if self.overlay_entries and view['phase'] == 'DRAWN':
                        if type(self.producer) is not PinnedFsmProducer:
                            raise self._overlay_not_bound('atomic default requires pinned local producer')
                        state = overlay.fold(self.overlay_entries)
                        subject = next(x for x in self._overlay_subjects(self.overlay_entries) if x['advance_id'] == case)
                        command = {'op': 'default', 'approvals': labels}
                        if 'proposal_id' in body:
                            command['proposal_id'] = body['proposal_id']
                        authority = self._recovery_authorize(principal.role, labels, subject['principal'], body.get('proposal_id'))
                        default_entry = recovery.entry(operation_id + ':default', 'default_anchor', state, len(before_journal) + 1, {
                            **self._recovery_identity(subject), 'principal_krw': subject['principal'],
                            'authority': authority, 'command': command, 'f04_operation_id': operation_id})
                    if labels or default_entry is not None:
                        recovery_context = {'approvals': labels, 'recovery_authority': {
                            'principal_krw': view['outstanding_exposure'],
                            'two_person_threshold_krw': self.recovery_policy['two_person_threshold_krw'],
                            'policy_digest': self.recovery_policy['policy_digest']}}
            bound = self.case_fixtures.get(case) if op == 'bind_settlement' else None
            apply_args = {'idempotency_key': operation_id, 'args': args, 'bound_settlement_id': bound}
            try:
                # Plan a stored rejection as well as an acceptance. Copy the live local
                # book so a changed fixture cannot reprice an earlier journal prefix.
                pinned = type(self.producer) is PinnedFsmProducer
                if pinned:
                    scratch = self.producer.stage()
                else:
                    scratch = self.producer.restored(before_journal)
                try:
                    projected = {**receipt, **self._f04_outcome(scratch, op, case, apply_args, recovery_context)}
                    receipts = {**self.receipts, operation_id: {'fingerprint': fingerprint, 'receipt': projected}}
                    fixtures = self.case_fixtures
                    entries = self.overlay_entries
                    if projected['outcome'] == 'ACCEPTED':
                        if op == 'offer':
                            fixtures = {**fixtures, case: args['fixture_id']}
                        if default_entry is not None:
                            entries = entries + [default_entry]
                    payload = self._workspace_payload(scratch, receipts, fixtures)
                    self._check_capacity(budget, entries, payload)
                finally:
                    _release_producer(scratch)
                # The pinned book is the complete local effect. Publish the exact
                # candidate we measured. Injected adapters and instance overrides
                # still own their live dispatch (including transport failures).
                if pinned and 'apply' not in vars(self.producer):
                    self.producer.publish_staged(scratch)
                    receipt = projected
                else:
                    receipt.update(self._f04_outcome(self.producer, op, case, apply_args, recovery_context))
                if op == 'offer' and receipt['outcome'] == 'ACCEPTED':
                    self.case_fixtures[case] = args['fixture_id']
            except TransportLost:
                # The gate may or may not have applied the command. No false
                # rejection is stored and the command is never resent; the
                # receipt lookup keeps reporting UNKNOWN.
                self.observability.record_command(op, 'UNKNOWN', 'UNKNOWN')
                return self._unknown(operation_id)
            except GateProtocolError as exc:
                # The gate answered with a non-command response (5xx, invalid
                # JSON, label mismatch). Controlled gateway error, not a
                # business rejection and not a retry authorization.
                code = exc.code if type(exc.code) is str else 'GATE_FAILED'
                self.observability.record_command(op, 'UNKNOWN', code)
                raise ApiError(code, 502)
            self.receipts[operation_id] = {'fingerprint': fingerprint, 'receipt': copy.deepcopy(receipt)}
            try:
                candidate = self.overlay_entries + [default_entry] if default_entry is not None and receipt['outcome'] == 'ACCEPTED' else self.overlay_entries
                self._persist(candidate)
            except WorkspaceError as exc:
                if default_entry is not None:
                    self._rollback_machine(before_journal)
                    self.receipts.pop(operation_id, None)
                self.workspace_status = exc.code
                raise ApiError(exc.code, 503)
            self.overlay_entries = candidate
            self._note_receipt(op, receipt)
            return receipt

    @staticmethod
    def _f04_outcome(producer, op, case, apply_args, recovery_context):
        try:
            if op == 'bind_settlement' and apply_args['bound_settlement_id'] is None:
                raise CreditError('UNKNOWN_ADVANCE')
            result = producer.apply(op, case, **apply_args)
        except CreditError as exc:
            return {'outcome': 'REJECTED', 'error': exc.code}
        return {'outcome': 'ACCEPTED', 'result': result, **recovery_context}

    def _note_receipt(self, op, receipt):
        """Count one returned receipt. A persist failure never reaches this."""
        outcome = receipt.get('outcome') if type(receipt) is dict else None
        code = None
        if outcome == 'REJECTED' and type(receipt) is dict:
            error = receipt.get('error')
            if type(error) is str:
                code = error
        self.observability.record_command(op, outcome, code)

    def _unknown(self, operation_id):
        """The honest UNKNOWN envelope. Gate-backed commands keep the label."""
        envelope = {'outcome': 'UNKNOWN', 'operation_id': operation_id,
                    'instance_id': self.instance_id, 'retry_authorized': False}
        if getattr(self.producer, 'label', None) == 'LOCAL_FAKE_GATE':
            envelope['label'] = 'LOCAL_FAKE_GATE'
        return envelope

    def operation(self, operation_id, instance_id):
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            stored = self.receipts.get(operation_id)
            if stored is None:
                self.observability.record_lookup('UNKNOWN')
                return self._unknown(operation_id)
            self.observability.record_lookup('KNOWN')
            return copy.deepcopy(stored['receipt'])

    def metrics(self):
        """Process-local counters. The read does not write a receipt or the digest."""
        with self.lock:
            frozen = self._frozen()
            try:
                view = self.workspace_view()
                observed = self.observability.snapshot()
                return {
                    'mode': 'LOCAL_OBSERVABILITY',
                    'label': 'SIMULATED',
                    'instance_id': self.instance_id,
                    'version': __version__,
                    'uptime_seconds': observed['uptime_seconds'],
                    'workspace': {'kind': view['kind'], 'status': view['status']},
                    'counters': observed['counters'],
                    'latency_ms': observed['latency_ms'],
                    'external_exporters': 'NOT_BOUND',
                    'tracing': 'NOT_BOUND',
                    'alerting': 'NOT_BOUND',
                    'network_sinks': 'NOT_BOUND',
                    'funds_executed': False,
                }
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def health(self):
        """Minimal liveness. The read does not write a receipt or the digest."""
        with self.lock:
            frozen = self._frozen()
            try:
                return {
                    'status': 'ok' if self.workspace_status == 'ACTIVE' else 'degraded',
                    'uptime_seconds': self.observability.uptime_seconds(),
                    'workspace_status': self.workspace_status,
                    'mode': 'LOCAL_OBSERVABILITY',
                }
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    # ------------------------------------------------------------ overlay ledger

    def _overlay_terms(self):
        """The terms status when the ledger can accrue from it, else None (NOT_BOUND)."""
        status = self.terms.status()
        items = status.get('items') or {}
        usable = (status.get('status') in ('BOUND', 'PARTIAL') and type(status.get('terms_version')) is str
                  and callable(getattr(self.terms, 'ledger_terms', None))
                  and all(items.get(name) == 'ADOPTED' for name in _OVERLAY_TERMS)
                  and self.overlay_bounds is not None)
        return status if usable else None

    def _overlay_not_bound(self, reason=TERMS_NOT_BOUND):
        return ApiError('NOT_BOUND', 400, {'reason': reason})

    def _command_budget(self, surface, op, *, existing_target=False):
        if self.capacity_policy is None or self.overlay_bounds is None:
            raise self._overlay_not_bound('workspace capacity not bound')
        budget = self.capacity_policy.classify(surface, op, existing_target=existing_target)
        if budget is None:
            raise ApiError('UNSUPPORTED_OPERATION')
        return budget

    def _capacity_diagnostics(self):
        return capacity.diagnostics(self.capacity_policy, self.receipts, self.overlay_entries,
                                    MAX_OPERATIONS, self.overlay_bounds)

    def _check_capacity(self, budget, entries, payload=None, *, recording_fact=False):
        # Measure exactly what the storage port serializes, including the folded cache.
        if payload is None:
            payload = self._workspace_payload(self.producer, self.receipts, self.case_fixtures)
        state = overlay.fold(entries, len(payload['journal']))
        document = envelope(self.storage.writer_instance, payload, overlay.build_section(entries, state))
        detail = capacity.evaluate(document, receipt_max=MAX_OPERATIONS, bounds=self.overlay_bounds,
                                   repayment_bounds=self.repayment_bounds, policy=self.capacity_policy,
                                   budget=budget, recording_fact=recording_fact)
        if detail:
            if 'reason' in detail:
                raise self._overlay_not_bound(detail['reason'])
            raise ApiError('SIMULATION_CAPACITY', 409, detail)

    def _overlay_subjects(self, entries, *, advance_id=None):
        """One subject per drawn advance. Tier comes from the accepted draw receipt's gate."""
        draws = {}
        for index, row in enumerate(self.machine.export_journal()):
            if row['op'] == 'draw' and (advance_id is None or row['advance_id'] == advance_id):
                draws[row['advance_id']] = (index, row['idempotency_key'])
        subjects = []
        for ref in sorted(draws):
            index, key = draws[ref]
            case = self.machine.view(ref)
            try:
                gate = self.receipts[key]['receipt']['result']['credit']['settlement_gate']
            except (KeyError, TypeError):
                raise self._overlay_not_bound('draw receipt gate not found')
            claim = self.fixtures.view(self.case_fixtures[ref])['claim']
            draw_day = journal_day(entries, index)
            subjects.append({'advance_id': ref, 'case': case, 'claim': claim, 'gate': gate,
                             'draw_day': draw_day, 'principal': case['outstanding_exposure']})
        return subjects

    def _ledger_terms(self, subject):
        claim = subject['claim']
        # Price at the frozen draw gate. A later refund changes collateral, not
        # the rate already assigned to a drawn advance (same rule as margin).
        if margin.views_mutable(self.fixtures):
            claim = {**claim, 'refund_face': 0}
        return self.terms.ledger_terms(subject['case'], claim, gate=subject['gate'], draw_day=subject['draw_day'])

    def _margin_subjects(self, drawn, state=None):
        """Drawn advances that carry margin terms; the rest are NOT_BOUND for the margin rules."""
        if state is None:
            state = overlay.fold(self.overlay_entries)
        provider = getattr(self.terms, 'margin_terms', None)
        if not callable(provider):
            return []
        out = []
        for subject in drawn:
            terms = provider(subject['case'], subject['claim'], gate=subject['gate'], draw_day=subject['draw_day'],
                             refund_after_draw=margin.views_mutable(self.fixtures))
            if terms is not None:
                ref = subject['advance_id']
                if ref in state.get('maturity_extension', {}):
                    terms['maturity_day'] = recovery.effective_maturity(state, ref, terms['maturity_day'])
                out.append({**subject, 'margin': terms})
        return out

    def _overlay_volatile(self, value, top=True):
        """Volatile keys would be stripped from digests, leaving data uncovered. instance_id is the one
        top-level session key the command body must carry; it is never written into an entry."""
        if type(value) is dict:
            for key, item in value.items():
                if key in VOLATILE_KEYS and not (top and key == 'instance_id'):
                    raise ApiError('OVERLAY_VOLATILE_KEY')
                self._overlay_volatile(item, False)
        elif type(value) is list:
            for item in value:
                self._overlay_volatile(item, False)

    def _overlay_capacity(self, state):
        bounds = self.overlay_bounds
        records = capacity.decision_records(self.overlay_entries)
        return {
            'label': CAPACITY_LABEL, 'headroom': self._capacity_diagnostics(),
            'entries': {'current': len(self.overlay_entries), 'max': bounds['OVERLAY_MAX_ENTRIES']},
            'entry_max_bytes': bounds['OVERLAY_ENTRY_MAX_BYTES'],
            'sim_day_max': bounds['SIM_DAY_MAX'],
            'max_step_days': bounds['max_step_days'],
            'decision_records': {'current': records, 'max': bounds['DECISION_RECORDS_MAX']},
            'agent_proposals': {'current': len(state['sections']['agent_proposals']), 'max': bounds['AGENT_PROPOSALS_MAX']},
            'envelope_max_bytes': bounds['ENVELOPE_MAX_BYTES'],
        }

    def _overlay_check_entry_ids(self, entries, new):
        used = {entry['overlay_id'] for entry in entries}
        for entry in new:
            entry_id = entry['overlay_id']
            if entry_id in used:
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            used.add(entry_id)

    def overlay_command(self, body, role=DEFAULT_ROLE):
        """Dispatch and classify one submitted overlay command under the service lock."""
        with self.lock:
            operation = body.get('op') if type(body) is dict else None
            if type(operation) is not str or operation not in OVERLAY_OPERATIONS:
                operation = 'other'
            try:
                receipt = self._dispatch_overlay_command(body, role)
            except Exception as exc:
                outcome = 'REFUSAL'
                if isinstance(exc, ApiError):
                    if isinstance(exc.__cause__, WorkspaceError):
                        outcome = 'PERSISTENCE_FAILURE'
                    elif exc.code in ('IDEMPOTENCY_CONFLICT', 'FACT_IDEMPOTENCY_CONFLICT'):
                        outcome = 'CONFLICT'
                    elif exc.code == 'SIMULATION_CAPACITY':
                        outcome = 'CAPACITY'
                self.observability.record_overlay_command(operation, outcome)
                raise
            outcome = 'REPLAY' if receipt['transport_duplicate'] else 'NEW_SUCCESS'
            self.observability.record_overlay_command(operation, outcome)
            return receipt

    def _dispatch_overlay_command(self, body, role):
        principal = Principal(role if type(role) is str else '')
        if principal.role == 'agent' and type(body) is dict and body.get('op') == overlay.COMMAND_EXTEND:
            raise ApiError('EXTENSION_AGENT_FORBIDDEN', 403)
        if type(body) is dict and body.get('op') == observation_record.OP:
            if principal.role != 'organizer':
                raise ApiError('FACT_AGENT_FORBIDDEN' if principal.role == 'agent' else 'FACT_ROLE_FORBIDDEN', 403)
        if principal.role == 'agent' and type(body) is dict and type(body.get('op')) is str and body['op'] in slices.COMMANDS:
            raise ApiError('SLICE_AGENT_FORBIDDEN', 403)
        if principal.role == 'agent' and type(body) is dict and (
                body.get('op') in recovery.COMMANDS or 'writeoff' in body):
            raise ApiError('RECOVERY_AGENT_FORBIDDEN', 403)
        require(self.authorizer, principal, OVERLAY_COMMAND)
        if self.workspace_status != 'ACTIVE':
            raise ApiError(self.workspace_status, 503)
        if type(body) is not dict:
            raise ApiError('INVALID_COMMAND')
        operator_reason = _operator_reason(body)
        if operator_reason is not None:
            body = {key: value for key, value in body.items() if key != 'operator_reason'}
        self._overlay_volatile(body)
        if body.get('op') == overlay.COMMAND_EXTEND:
            if operator_reason is not None:
                raise ApiError('INVALID_COMMAND')
            return self._extend_maturity(body, principal)
        if body.get('op') == observation_record.OP:
            return self._post_external_fact(body, principal, operator_reason)
        if type(body.get('op')) is str and body['op'] in slices.COMMANDS:
            return self._post_slice_command(body, principal, operator_reason)
        if body.get('op') in recovery.COMMANDS:
            return self._post_recovery_command(body, principal, operator_reason)
        if body.get('op') == overlay.COMMAND_REPAY:
            return self._post_repayment(body, principal, operator_reason)
        if set(body) - {'writeoff'} != {'instance_id', 'operation_id', 'op', 'from_sim_day', 'to_sim_day', 'reason'}:
            raise ApiError('INVALID_COMMAND')
        if body['instance_id'] != self.instance_id:
            raise ApiError('SESSION_CHANGED', 409)
        if body['op'] != overlay.COMMAND_OP:
            raise ApiError('UNSUPPORTED_OPERATION')
        operation_id = body['operation_id']
        if type(operation_id) is not str or _OVERLAY_ID.match(operation_id) is None:
            raise ApiError('INVALID_OPERATION_ID')
        from_day, to_day, reason = body['from_sim_day'], body['to_sim_day'], body['reason']
        self._require_day(from_day)
        self._require_day(to_day)
        if type(reason) is not str or not reason.strip() or len(reason) > _REASON_MAX:
            raise ApiError('INVALID_ARGUMENTS')
        try:
            reason.encode('utf-8')
        except UnicodeEncodeError:
            raise ApiError('INVALID_ARGUMENTS')
        directive = body.get('writeoff')
        if 'writeoff' in body:
            if type(directive) is not dict or 'op' in directive or 'instance_id' in directive:
                raise ApiError('INVALID_COMMAND')
            normalized = self._validate_recovery_command({**directive, 'op': 'post_writeoff', 'instance_id': self.instance_id}, principal)
            directive = {k: v for k, v in normalized.items() if k != 'op'} | {'operation_id': directive['operation_id']}
            if directive['operation_id'] == operation_id or directive['at_sim_day'] != to_day:
                raise ApiError('INVALID_ARGUMENTS')
        prior = self._overlay_operation_receipt(self.overlay_entries, operation_id)
        if prior is not None:
            recorded_directive = next((e['payload'].get('tick_directive') for e in self.overlay_entries if e['overlay_id'] == operation_id), None)
            if directive != recorded_directive:
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            if prior['op'] != overlay.COMMAND_OP or (
                    prior['from_sim_day'], prior['to_sim_day'], prior['reason'], prior.get('operator_reason')) != (from_day, to_day, reason, operator_reason):
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            prior.update(self._overlay_receipt_common(principal), transport_duplicate=True)
            return prior
        if any(e['overlay_id'] == operation_id for e in self.overlay_entries):
            raise ApiError('IDEMPOTENCY_CONFLICT', 409)
        budget = self._command_budget('overlay', body['op'])
        status = self._overlay_terms()
        if status is None:
            raise self._overlay_not_bound()
        state = overlay.fold(self.overlay_entries)
        binding = state['terms_binding']
        if binding is not None and binding['terms_version'] != status['terms_version']:
            raise self._overlay_not_bound('terms version mismatch')
        if from_day != state['sim_day']:
            raise ApiError('SIM_CLOCK_STALE', 409, {'sim_day': state['sim_day']})
        if to_day <= from_day:
            raise ApiError('SIM_CLOCK_NOT_ADVANCING')
        if to_day - from_day > self.overlay_bounds['max_step_days']:
            raise ApiError('SIM_CLOCK_STEP')
        journal = self.machine.export_journal()
        frozen = self._machine_frozen()
        subjects = []
        drawn = self._overlay_subjects(self.overlay_entries)
        for subject in drawn:
            terms = self._ledger_terms(subject)
            if terms is not None:
                subjects.append({**subject, 'terms': terms})
        binding = {'terms_version': status['terms_version'], 'status': status['status']}
        # Margin rules journal only against a source whose settlement views can change
        # (a disposable book). Immutable workspace fixtures are reported, never journaled.
        margin_subjects = self._margin_subjects(drawn, state) if margin.views_mutable(self.fixtures) else []
        cures = margin.plan_cures(state, margin_subjects, operation_id=operation_id,
                                  journal_length=len(journal), day=from_day)
        scheduled = margin.plan_rules(state, margin_subjects, operation_id=operation_id,
                                      journal_length=len(journal), day=to_day) if margin_subjects else []
        for subject in subjects:
            ref = subject['advance_id']
            terms = dict(subject['terms'])
            maturity = recovery.effective_maturity(state, ref, terms['maturity_day'])
            for event in scheduled:
                if event['kind'] == overlay.KIND_MARGIN_ACCELERATION and event['payload']['advance_id'] == ref:
                    maturity = min(maturity, event['payload']['maturity_after'])
            a = recovery.anchor(state, ref)
            if a:
                maturity = min(maturity, a['default_sim_day'])
            terms.update(maturity_day=maturity, term_days=maturity - subject['draw_day'])
            terms['writeoff_day'] = a['writeoff_eligible_sim_day'] if a else None
            if a or maturity != subject['terms']['maturity_day']:
                terms['recovery_witness'] = {'policy_version': 'DEFAULT_RECOVERY_V1',
                                             'denominator': terms['denominator'],
                                             'stop_day': terms['writeoff_day']}
            subject['terms'] = terms
            r = recovery.recovered(state, ref)
            subject['principal'] -= r['principal_recovered_krw'] + r['written_off_krw']
        new = overlay.advance_entries(
            operation_id, state, len(journal), to_day=to_day, reason=reason,
            binding=binding, subjects=subjects, margin_before=cures, operator_reason=operator_reason)
        self._overlay_check_entry_ids(self.overlay_entries, new)
        if margin_subjects:
            try:
                stepped = overlay.fold(self.overlay_entries + new, len(journal))
            except ValueError:
                raise ApiError('READ_ONLY_INVARIANT', 500)
            rules = margin.plan_rules(stepped, margin_subjects, operation_id=operation_id,
                                      journal_length=len(journal), day=to_day)
            self._overlay_check_entry_ids(self.overlay_entries + new, rules)
            new += rules
        if directive is not None:
            if any(e['overlay_id'] == directive['operation_id'] for e in self.overlay_entries + new):
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            clock = next(e for e in new if e['kind'] == overlay.KIND_CLOCK)
            clock['payload']['tick_directive'] = copy.deepcopy(directive)
            stepped = overlay.fold(self.overlay_entries + new, len(journal))
            command = {**directive, 'op': 'post_writeoff', 'instance_id': self.instance_id}
            new.append(self._plan_recovery_command(command, principal, stepped, self.overlay_entries + new))
        payload = {'receipts': self.receipts, 'journal': journal,
                   'case_fixtures': dict(self.case_fixtures), 'state_digest': self.machine.state_digest()}
        candidate = self.overlay_entries + new
        try:
            self._check_capacity(budget, candidate, payload)
        except ValueError:
            raise ApiError('READ_ONLY_INVARIANT', 500)
        try:
            self._persist(candidate)
        except WorkspaceError as exc:
            self.workspace_status = exc.code
            raise ApiError(exc.code, 503) from exc
        self.overlay_entries = candidate
        self._machine_same(frozen)
        receipt = self._overlay_operation_receipt(candidate, operation_id)
        receipt.update(self._overlay_receipt_common(principal), transport_duplicate=False,
                       overlay_state_digest=overlay.state_digest(overlay.fold(candidate)))
        return receipt

    def _post_external_fact(self, body, principal, operator_reason):
        try:
            observation_record.reject_volatile(body, transport=True)
            if set(body) != {'instance_id', 'operation_id', 'op', 'at_sim_day', 'payload'}:
                raise ApiError('INVALID_COMMAND')
            if body['instance_id'] != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if not observation_record._token(body['operation_id']):
                raise ApiError('INVALID_OPERATION_ID')
            self._require_day(body['at_sim_day'])
            observation_record.validate_payload(body['payload'])
            if body['payload']['sim_day'] != body['at_sim_day']:
                raise ApiError('INVALID_ARGUMENTS')
            payload = {**copy.deepcopy(body['payload']), 'recorded_by_role': 'organizer'}
            if operator_reason is not None:
                payload['operator_reason'] = operator_reason
            prior = next((e for e in self.overlay_entries if e['overlay_id'] == body['operation_id']), None)
            if prior is not None:
                if prior['kind'] != observation_record.KIND or prior['payload'] != payload:
                    raise ApiError('FACT_IDEMPOTENCY_CONFLICT', 409)
                return {**self._overlay_receipt_common(principal), **observation_record.receipt(prior),
                        'transport_duplicate': True}
            if body['operation_id'] in self.receipts:
                raise ApiError('FACT_IDEMPOTENCY_CONFLICT', 409)
            budget = self._command_budget('overlay', body['op'])
            state = overlay.fold(self.overlay_entries)
            if body['at_sim_day'] != state['sim_day']:
                raise ApiError('SIM_CLOCK_STALE', 409)
            policy = observation_record.load_policy()
            if policy is None or self.overlay_bounds is None:
                raise ApiError('NOT_BOUND', 409)
            for key, value in policy['constants'].items():
                payload[key] = value
            journal = self.machine.export_journal()
            entry = {'overlay_id': body['operation_id'], 'kind': observation_record.KIND,
                     'after_journal_index': len(journal), 'sim_day': state['sim_day'], 'payload': payload}
            candidate = self.overlay_entries + [entry]
            observation_record.validate_facts(candidate, journal, self.fixtures, policy)
            self._check_capacity(budget, candidate, recording_fact=True)
            self._persist(candidate)
            self.overlay_entries = candidate
            return {**self._overlay_receipt_common(principal), **observation_record.receipt(entry),
                    'transport_duplicate': False}
        except observation_record.FactError as exc:
            raise ApiError(exc.code, exc.status, exc.detail) from exc
        except WorkspaceError as exc:
            self.workspace_status = exc.code
            raise ApiError(exc.code, 503) from exc

    def _slice_observations(self, state):
        policy = self.slice_policy
        if policy is None:
            raise self._overlay_not_bound('claim slice policy not bound')
        return {c: slices.observation(v['claim'], policy['payees'].get(self.fixtures.beneficiary(c), []))
                for c, v in self.fixtures.rows.items()}

    def _slice_underwrite_inputs(self, beneficiary, claim_id):
        state = overlay.fold(self.overlay_entries)
        if not slices.registry(state):
            return {}
        values = slices.exposures(state, self._slice_observations(state), beneficiary, claim_id)
        return {k: v for k, v in values.items() if v}

    def _slice_draw_guard(self, advance_id, role):
        state = overlay.fold(self.overlay_entries)
        observations = self._slice_observations(state) if slices.registry(state) else {}
        if not any(slices.derived(r, observations[r['claim_id']])['exposure_krw'] for r in slices.registry(state).values()):
            return
        case = self.machine.view(advance_id)
        if case['phase'] != 'APPROVED':
            return
        claim_id = self.case_fixtures[advance_id]
        subject = self._underwrite_subject(advance_id, claim_id, case, self.fixtures.view(claim_id), case['amount'], False)
        record = self.underwriting.record(subject, decided_by_role=role, sim_day=state['sim_day'])
        if subject.get('slice_encumbered_krw'):
            # Reservations are shared per claim in F04, not per advance. G4 must
            # retain I-BASE even when several smaller notes exist on one line.
            eligible = sum(slices.eligible(observations[claim_id], p) for p in observations[claim_id]['lines'])
            if case['reserved_open'] + case['amount'] + subject['slice_encumbered_krw'] > eligible:
                raise ApiError('SLICE_DRAW_REFUSED', 409, {'failed_check': 'U3_BORROWING_BASE', 'reason': 'BASE_ALREADY_ENCUMBERED'})
        for check in record.get('checks', []):
            if check['id'] in ('U3_BORROWING_BASE', 'U4_CONCENTRATION') and check['outcome'] != 'PASS':
                raise ApiError('SLICE_DRAW_REFUSED', 409, {'failed_check': check['id'], 'reason': check['detail']})

    def _slice_source_holds(self, claim):
        state = overlay.fold(self.overlay_entries)
        if not slices.registry(state):
            return {}
        holds = {}
        for line in claim['obligations']:
            c, p = claim['claim_id'], line['payee']
            consumed = state.get('recovery', {}).get('sources', {}).get(recovery.source_key(c, p), 0)
            amount = consumed + sum(slices.source_terms(state, c, p, line['distributed']).values())
            if amount:
                holds[p] = amount
        return holds

    def _slice_context(self, state, claim_id, payee, policy=None):
        policy = policy or self.slice_policy
        if policy is None:
            raise self._overlay_not_bound('claim slice policy not bound')
        if claim_id not in self.fixtures.rows:
            raise ApiError('UNKNOWN_SETTLEMENT', 404)
        beneficiary = self.fixtures.beneficiary(claim_id)
        view = self.fixtures.view(claim_id)
        gate = 'MOCK_COMMIT_OBSERVED' if view['phase'] == 'COMMITTED' else 'BOUND'
        tier = policy['tier_gates'].get(gate, 'NOT_BOUND')
        claims = {claim_id} | {r['claim_id'] for r in slices.registry(state).values()}
        advances = slices.advance_witness(self.producer, self.machine.export_journal())
        claims |= {a['claim_id'] for a in advances.values() if a['beneficiary_role'] == beneficiary}
        observations = {c: slices.observation(self.fixtures.view(c)['claim'], policy['payees'].get(self.fixtures.beneficiary(c), [])) for c in sorted(claims)}
        witness = {'observations': observations, 'advances': advances,
                   'beneficiaries': {c: self.fixtures.beneficiary(c) for c in sorted(claims)}, 'gates': {claim_id: gate}}
        return {'state': state, 'identity': {'claim_id': claim_id, 'payee_label': payee, 'beneficiary_role': beneficiary, 'tier': tier},
                'witness': witness, 'policy': policy}

    def _slice_quote(self, context, expected_days):
        ident = context['identity']
        obs = context['witness']['observations'][ident['claim_id']]
        line = obs['lines'].get(ident['payee_label'])
        outstanding = 0 if line is None else line['outstanding']
        refund = outstanding - slices.eligible(obs, ident['payee_label'])
        return self.shadow.claim_purchase({'vector_id': 'slice:' + ident['claim_id'] + ':' + ident['payee_label'],
                                          'input_source': 'SIMULATED_DISPOSABLE_BOOK' if margin.views_mutable(self.fixtures) else 'READ_ONLY_FIXTURE',
                                          'outstanding': outstanding, 'open_refund_face': refund,
                                          'tier': ident['tier'], 'expected_days': expected_days, 'registry': context})

    def overlay_slices(self, quote_claim_id=None, quote_payee_label=None, expected_days=None):
        """Read-only SIMULATED registry and optional state-bound sizing quote."""
        with self.lock:
            if self.workspace_status != 'ACTIVE':
                raise ApiError(self.workspace_status, 503)
            state = overlay.fold(self.overlay_entries)
            if self.slice_policy is None:
                return {**slices.labels(), 'status': 'NOT_BOUND', 'slices': []}
            observations = self._slice_observations(state)
            rows = [{**copy.deepcopy(r), **slices.derived(r, observations[r['claim_id']]), **slices.labels(),
                     'holder_first': True, 'quotes': slices.recourse_quotes(state, r, self.fixtures, self.setoff)}
                    for r in slices.registry(state).values()]
            from capital.shadow import slice_price
            for row in rows:
                pricing = slice_price(row['slice_face_krw'], row['policy']['price_rates'][row['tier']],
                                      next(e['payload']['command']['expected_days'] for e in state['claim_slices']['entries'] if e['kind'] == 'SLICE_PROPOSE' and e['payload']['slice_id'] == row['slice_id']))
                row.update({'shadow_' + k: v for k, v in pricing.items()})
            result = {**slices.labels(), 'status': 'BOUND', 'read_only': True, 'holder_first': True,
                      'slices': rows, 'capacity': slices.capacity(state, self.slice_policy),
                      'sim_day': state['sim_day'], 'after_journal_index': len(self.machine.export_journal())}
            if any(x is not None for x in (quote_claim_id, quote_payee_label, expected_days)):
                if (type(quote_claim_id) is not str or not recovery.LABEL.fullmatch(quote_claim_id)
                        or type(quote_payee_label) is not str or not recovery.LABEL.fullmatch(quote_payee_label)
                        or type(expected_days) is not int or not 0 <= expected_days <= self.overlay_bounds['SIM_DAY_MAX']):
                    raise ApiError('INVALID_ARGUMENTS')
                result['quote'] = self._slice_quote(self._slice_context(state, quote_claim_id, quote_payee_label), expected_days)
            return result

    def _post_slice_command(self, body, principal, operator_reason):
        if set(body) & {'token', 'holder_ref', 'transfer_to'}:
            raise ApiError('SLICE_FIELD_NOT_ADOPTED')
        if not {'instance_id', 'operation_id'} <= set(body):
            raise ApiError('INVALID_COMMAND')
        if body['instance_id'] != self.instance_id:
            raise ApiError('SESSION_CHANGED', 409)
        if type(body['operation_id']) is not str or not recovery.LABEL.fullmatch(body['operation_id']):
            raise ApiError('INVALID_OPERATION_ID')
        command = {k: copy.deepcopy(v) for k, v in body.items() if k not in ('instance_id', 'operation_id')}
        try:
            command['approvals'] = recovery.approvals(command.get('approvals', []))
            slices.validate_command(command)
            self._require_day(command['at_sim_day'])
            if 'expected_days' in command:
                self._require_day(command['expected_days'])
            prior = self._overlay_operation_receipt(self.overlay_entries, body['operation_id'])
            if prior is not None:
                if prior.get('entry', {}).get('command') != command or prior.get('operator_reason') != operator_reason:
                    raise ApiError('IDEMPOTENCY_CONFLICT', 409)
                return {**self._overlay_receipt_common(principal), **prior, 'transport_duplicate': True}
            if any(e['overlay_id'] == body['operation_id'] for e in self.overlay_entries) or body['operation_id'] in self.receipts:
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            state = overlay.fold(self.overlay_entries)
            budget = self._command_budget('overlay', command['op'],
                                          existing_target=command.get('slice_id') in slices.registry(state))
            index = len(self.machine.export_journal())
            if command['op'] == 'open_slice' and command['expected_after_journal_index'] != index:
                raise ApiError('REGISTRY_STALE_CAS', 409)
            if command['at_sim_day'] != state['sim_day']:
                raise ApiError('SIM_CLOCK_STALE', 409)
            if self.slice_policy is None or self._overlay_terms() is None:
                raise self._overlay_not_bound('claim slice policy not bound')
            kind = slices.COMMANDS[command['op']]
            if kind == 'SLICE_PROPOSE':
                context = self._slice_context(state, command['claim_id'], command['payee_label'])
                ident = {**context['identity'], 'slice_id': body['operation_id'], 'slice_face_krw': command['slice_face_krw'], 'holder_role': command['holder_role']}
                if command['holder_role'] != 'KIX_CAPITAL_LENDER':
                    raise ApiError('SLICE_HOLDER_NOT_ADOPTED', 409)
                # Stable uniqueness refusal precedes the now-stale quote lookup.
                check = slices.registry_check(context, 0)
                if check['codes']:
                    raise ApiError(check['codes'][0], 409)
                quote = self._slice_quote(context, command['expected_days'])
                if quote.get('status') != 'SHADOW_COMPUTED':
                    raise self._overlay_not_bound('claim slice quote not bound')
                if quote['result_digest'] != command['quote_ref'] or command['slice_face_krw'] > quote['shadow_slice_face_max']:
                    raise ApiError('SLICE_QUOTE_MISMATCH', 409)
            else:
                row = slices.registry(state).get(command['slice_id'])
                if row is None:
                    raise ApiError('UNKNOWN_SLICE', 404)
                context = self._slice_context(state, row['claim_id'], row['payee_label'], row['policy'])
                ident = {'slice_id': row['slice_id']}
                if kind == 'SLICE_RECOURSE':
                    source = command['source_ref']
                    c = source['claim_id']
                    if c in self.fixtures.rows:
                        b = self.fixtures.beneficiary(c)
                        context['witness']['observations'][c] = slices.observation(self.fixtures.view(c)['claim'], context['policy']['payees'].get(b, []))
                        context['witness']['beneficiaries'][c] = b
                    quotes = slices.recourse_quotes(state, row, self.fixtures, self.setoff)
                    q = next((q for q in quotes if q['source_ref'] == source and q['quote_ref'] == command['quote_ref']), None)
                    if q is None: raise ApiError('RECOVERY_QUOTE_STALE', 409)
                    ident['quote_witness'] = {k: q[k] for k in ('source_ref', 'slice_id', 'state_digest', 'observed_eligible_krw', 'available_krw')}
            additions = []
            if state['terms_binding'] is None:
                binding = {'overlay_id': body['operation_id'] + ':terms', 'after_journal_index': index, 'sim_day': state['sim_day'], 'kind': overlay.KIND_TERMS, 'payload': {'terms_version': self.terms.version, 'status': self.terms.status()['status']}}
                additions.append(binding)
                self._overlay_check_entry_ids(self.overlay_entries, additions)
                state = overlay.fold(self.overlay_entries + additions)
            payload = {**ident, 'command': command, 'policy': context['policy'], 'witness': context['witness']}
            # A follow-up's context contains the proposal's stamped policy.
            reason_bounds = self.slice_policy.get('bounds')
            slices.check_capacity(state, kind, ident, self.slice_policy, operator_reason)
            if operator_reason is not None:
                payload['operator_reason'] = operator_reason
            entry = slices.entry(body['operation_id'], kind, state, index, payload)
            candidate = self.overlay_entries + additions + [entry]
            slices.validate_links(candidate, self.machine.export_journal(), self.fixtures, reason_bounds=reason_bounds)
            self._check_capacity(budget, candidate)
            try:
                self._persist(candidate)
            except WorkspaceError as exc:
                self.workspace_status = exc.code
                raise ApiError(exc.code, 503) from exc
            self.overlay_entries = candidate
            return {**self._overlay_receipt_common(principal), **slices.receipt(entry), 'transport_duplicate': False}
        except (slices.SliceError, recovery.RecoveryError) as exc:
            raise ApiError(exc.code, exc.status, getattr(exc, 'detail', None)) from exc

    def _invalid_recovery(self):
        raise ApiError('INVALID_COMMAND')

    def _recovery_approvals(self, labels):
        try:
            return recovery.approvals(labels)
        except recovery.RecoveryError as exc:
            raise ApiError(exc.code, exc.status) from exc

    def _recovery_authorize(self, role, labels, amount, proposal=None):
        try:
            return recovery.authorize(role, labels, amount, self.recovery_policy, proposal)
        except recovery.RecoveryError as exc:
            raise ApiError(exc.code, exc.status) from exc

    def _recovery_identity(self, subject):
        terms = self.terms.margin_terms(subject['case'], subject['claim'], gate=subject['gate'],
                                        draw_day=subject['draw_day'], refund_after_draw=margin.views_mutable(self.fixtures))
        return {'advance_id': subject['advance_id'], 'claim_id': subject['case']['claim_id'],
                'beneficiary_role': subject['case']['beneficiary_role'],
                'tier': terms['tier'] if terms else 'NOT_APPLICABLE',
                'policy': copy.deepcopy(self.recovery_policy)}

    def _validate_recovery_command(self, body, principal):
        common = {'instance_id', 'operation_id', 'op', 'advance_ref', 'at_sim_day'}
        optional = {'approvals', 'proposal_id'}
        if body.get('op') == 'post_recovery':
            common |= {'amount_krw', 'source_ref', 'quote_ref'}
        elif body.get('op') == 'post_writeoff':
            optional |= {'setoff_declined_reason'}
        elif body.get('op') == 'record_acceleration':
            common |= {'event'}
        else:
            raise ApiError('UNSUPPORTED_OPERATION')
        if not common <= set(body) <= common | optional:
            raise ApiError('INVALID_COMMAND')
        if body['instance_id'] != self.instance_id:
            raise ApiError('SESSION_CHANGED', 409)
        if type(body['operation_id']) is not str or not _OVERLAY_ID.fullmatch(body['operation_id']):
            raise ApiError('INVALID_OPERATION_ID')
        if type(body['advance_ref']) is not str or not _ADVANCE_REF.fullmatch(body['advance_ref']):
            raise ApiError('INVALID_ARGUMENTS')
        self._require_day(body['at_sim_day'])
        labels = self._recovery_approvals(body.get('approvals', []))
        for key in ('proposal_id', 'quote_ref', 'event'):
            if key in body and (type(body[key]) is not str or not recovery.LABEL.fullmatch(body[key])):
                raise ApiError('INVALID_ARGUMENTS')
        if 'source_ref' in body:
            source = body['source_ref']
            if (type(source) is not dict or set(source) != {'claim_id', 'payee_label', 'source_cut'}
                    or any(type(v) is not str or not recovery.LABEL.fullmatch(v) for v in source.values())):
                raise ApiError('INVALID_ARGUMENTS')
            if type(body['amount_krw']) is not int or body['amount_krw'] < 1:
                raise ApiError('INVALID_ARGUMENTS')
        reason = body.get('setoff_declined_reason')
        if reason is not None and (type(reason) is not str or not recovery.LABEL.fullmatch(reason)):
            raise ApiError('INVALID_ARGUMENTS')
        return {k: copy.deepcopy(v) for k, v in body.items() if k not in ('instance_id', 'operation_id')} | {'approvals': labels}

    def _plan_recovery_command(self, body, principal, state, entries):
        command = self._validate_recovery_command(body, principal)
        ref = body['advance_ref']
        if state['sim_day'] != body['at_sim_day']:
            raise ApiError('SIM_CLOCK_STALE', 409)
        if ref not in self.case_fixtures:
            raise ApiError('UNKNOWN_ADVANCE', 404)
        if self.recovery_policy is None:
            raise self._overlay_not_bound('recovery policy not bound')
        subject = next((s for s in self._overlay_subjects(entries) if s['advance_id'] == ref), None)
        if subject is None:
            raise ApiError('RECOVERY_NOT_DEFAULTED', 409)
        if body['op'] != 'record_acceleration' and subject['case']['phase'] != 'DEFAULTED':
            raise ApiError('RECOVERY_NOT_DEFAULTED', 409)
        kind = {'post_recovery': 'RECOVERY', 'post_writeoff': 'WRITEOFF', 'record_acceleration': 'acceleration_event'}[body['op']]
        payload = {**self._recovery_identity(subject), 'command': command}
        if kind == 'acceleration_event':
            if subject['case']['phase'] != 'DRAWN':
                raise ApiError('RECOVERY_NOT_DEFAULTED', 409)
            terms = self.terms.margin_terms(subject['case'], subject['claim'], gate=subject['gate'], draw_day=subject['draw_day'], refund_after_draw=margin.views_mutable(self.fixtures))
            if terms is None:
                raise self._overlay_not_bound()
            payload.update(principal_krw=subject['principal'], maturity_before=recovery.effective_maturity(state, subject['advance_id'], terms['maturity_day']),
                           authority=self._recovery_authorize(principal.role, command['approvals'], subject['principal'], command.get('proposal_id')))
        else:
            a = recovery.anchor(state, ref)
            if a is None:
                raise ApiError('DEFAULT_DAY_UNKNOWN', 409)
            payload['policy'] = a['policy']
            quotes = recovery.source_quotes(state, subject, {k: v for k, v in self.fixtures.rows.items() if self.fixtures.beneficiary(k) == subject['case']['beneficiary_role']}, self.setoff)
            payload['source_quotes'] = [{k: q[k] for k in ('source_ref', 'quote_ref', 'available_krw', 'waterfall_step')} for q in quotes]
            if kind == 'RECOVERY':
                quote = next((q for q in quotes if q['quote_ref'] == body['quote_ref'] and q['source_ref'] == body['source_ref']), None)
                if quote is None:
                    raise ApiError('RECOVERY_QUOTE_STALE', 409)
                payload['quote_witness'] = {k: v for k, v in quote.items() if k in ('source_ref', 'observed_eligible_krw', 'distributed_krw', 'recovery_due_krw', 'consumed_krw', 'state_digest', 'advance_id', 'claim_due_krw', 'slice_held_krw', 'slice_recourse_consumed_krw')}
        try:
            return recovery.entry(body['operation_id'], kind, state, len(self.machine.export_journal()), payload)
        except recovery.RecoveryError as exc:
            raise ApiError(exc.code, exc.status) from exc

    def _extend_maturity(self, body, principal):
        if set(body) - {'proposal_id'} != {'instance_id', 'operation_id', 'op', 'advance_ref',
                                          'at_sim_day', 'extension_days', 'approvals'}:
            raise ApiError('INVALID_COMMAND')
        if body['instance_id'] != self.instance_id:
            raise ApiError('SESSION_CHANGED', 409)
        key, ref, day = body['operation_id'], body['advance_ref'], body['at_sim_day']
        if type(key) is not str or not _OVERLAY_ID.fullmatch(key):
            raise ApiError('INVALID_OPERATION_ID')
        self._require_day(day)
        if type(ref) is not str or not _ADVANCE_REF.fullmatch(ref) or type(body['extension_days']) is not int:
            raise ApiError('INVALID_ARGUMENTS')
        try:
            labels = extension.approvals(body['approvals'])
        except ValueError as exc:
            raise ApiError('INVALID_ARGUMENTS') from exc
        authority = {'role': 'HUMAN_OPERATOR', 'approvals': labels}
        if 'proposal_id' in body:
            if type(body['proposal_id']) is not str or not recovery.LABEL.fullmatch(body['proposal_id']):
                raise ApiError('INVALID_ARGUMENTS')
            authority['proposal_id'] = body['proposal_id']
        prior = self._overlay_operation_receipt(self.overlay_entries, key)
        if prior is not None:
            if (prior['op'] != overlay.COMMAND_EXTEND or prior['entry']['authority'] != authority
                    or any(prior[k] != body[k] for k in ('advance_ref', 'at_sim_day', 'extension_days'))):
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            return {**prior, **self._overlay_receipt_common(principal), 'transport_duplicate': True}
        self._overlay_check_entry_ids(self.overlay_entries, [{'overlay_id': key}])
        state = overlay.fold(self.overlay_entries)
        if day != state['sim_day']:
            raise ApiError('SIM_CLOCK_STALE', 409, {'sim_day': state['sim_day']})
        if not self._overlay_terms() or not self.extension_policy:
            raise self._overlay_not_bound('maturity extension not bound')
        drawn = self._overlay_subjects(self.overlay_entries, advance_id=ref)
        if not drawn:
            raise ApiError('EXTENSION_NOT_LIVE', 409)
        subject = drawn[0]
        ledger = self._ledger_terms(subject)
        option = extension.quote(state, subject, ledger and ledger['maturity_day'],
                                 self.extension_policy, body['extension_days'])
        reason = option['reason']
        if reason == 'NOT_BOUND':
            raise self._overlay_not_bound()
        if reason:
            code = 'EXTENSION_LIMIT' if reason == 'EXTENSION_ALREADY_USED' else reason
            detail = {'reason': reason}
            if reason == 'EXTENSION_CAP_EXCEEDED':
                detail.update({k: option[k] for k in ('min_admissible_extension_days', 'max_admissible_extension_days')})
            raise ApiError(code, 409, detail)
        if len(labels) < option['approvals_required']:
            raise ApiError('TWO_PERSON_REQUIRED' if option['approvals_required'] > 1 else 'HUMAN_APPROVAL_REQUIRED', 409)
        entry = extension.make_entry(body, authority, subject, ledger, state, len(self.machine.export_journal()),
                                     self.extension_policy, option)
        candidate = self.overlay_entries + [entry]
        self._check_capacity(self._command_budget('overlay', body['op'], existing_target=True), candidate)
        try:
            self._persist(candidate)
        except WorkspaceError as exc:
            self.workspace_status = exc.code
            raise ApiError(exc.code, 503) from exc
        self.overlay_entries = candidate
        return {**extension.receipt(entry), **self._overlay_receipt_common(principal), 'transport_duplicate': False}

    def _post_recovery_command(self, body, principal, operator_reason):
        command = self._validate_recovery_command(body, principal)
        prior = self._overlay_operation_receipt(self.overlay_entries, body['operation_id'])
        if prior is not None:
            if prior.get('entry', {}).get('command') != command or prior.get('operator_reason') != operator_reason:
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            return {**prior, **self._overlay_receipt_common(principal), 'transport_duplicate': True}
        if any(e['overlay_id'] == body['operation_id'] for e in self.overlay_entries):
            raise ApiError('IDEMPOTENCY_CONFLICT', 409)
        budget = self._command_budget('overlay', body['op'], existing_target=body['advance_ref'] in self.case_fixtures)
        state = overlay.fold(self.overlay_entries)
        if state['terms_binding'] is None:
            raise self._overlay_not_bound('overlay not active')
        entry = self._plan_recovery_command(body, principal, state, self.overlay_entries)
        if operator_reason is not None:
            entry['payload']['operator_reason'] = operator_reason
        candidate = self.overlay_entries + [entry]
        self._check_capacity(budget, candidate)
        try:
            self._persist(candidate)
        except WorkspaceError as exc:
            self.workspace_status = exc.code
            raise ApiError(exc.code, 503) from exc
        self.overlay_entries = candidate
        return {**recovery.receipt(entry), **self._overlay_receipt_common(principal), 'transport_duplicate': False}

    def _f04_repay_receipt(self, principal, f04_id, args, case_id, result):
        """The F04 receipt of the principal repay, stored under the derived id with the execute() shape."""
        fingerprint = digest({'operation_id': f04_id, 'op': 'repay', 'advance_id': case_id, 'args': args})
        receipt = {'operation_id': f04_id, 'instance_id': self.instance_id, 'provenance': PROVENANCE,
                   'funds_executed': False, 'economic_finality_claimed': False, 'transport_duplicate': False,
                   'role': principal.role, 'role_provenance': ROLE_PROVENANCE, 'outcome': 'ACCEPTED',
                   'result': result}
        return {'fingerprint': fingerprint, 'receipt': receipt}

    def _rollback_machine(self, journal):
        """Put the pinned machine back to `journal`. Only reachable for the pinned in-process producer."""
        self.producer.machine = self.producer.restored(journal).machine

    def _post_repayment(self, body, principal, operator_reason):
        """post_repayment: split an asserted payment over the posted dues and issue only the principal
        portion to F04, in the same single save as the overlay entry (CAPITAL_REPAYMENT_POSTING.md)."""
        if set(body) - {'evidence_ref', 'proposal_id'} != {
                'instance_id', 'operation_id', 'op', 'advance_ref', 'at_sim_day', 'amount_krw'}:
            raise ApiError('INVALID_COMMAND')
        if body['instance_id'] != self.instance_id:
            raise ApiError('SESSION_CHANGED', 409)
        operation_id = body['operation_id']
        if type(operation_id) is not str or _OVERLAY_ID.match(operation_id) is None:
            raise ApiError('INVALID_OPERATION_ID')
        ref, day, amount = body['advance_ref'], body['at_sim_day'], body['amount_krw']
        if type(ref) is not str or _ADVANCE_REF.match(ref) is None:
            raise ApiError('INVALID_ARGUMENTS')
        self._require_day(day)
        self._require_cash(amount)
        evidence, proposal = body.get('evidence_ref'), body.get('proposal_id')
        if 'evidence_ref' in body and (type(evidence) is not str or overlay.EVIDENCE_REF.fullmatch(evidence) is None):
            raise ApiError('INVALID_ARGUMENTS')
        if 'proposal_id' in body and not agent_ident(proposal):
            raise ApiError('INVALID_ARGUMENTS')
        prior = self._overlay_operation_receipt(self.overlay_entries, operation_id)
        if prior is not None:
            wanted = (overlay.COMMAND_REPAY, ref, day, amount, evidence, proposal, operator_reason)
            recorded = (prior['op'], prior.get('advance_ref'), prior.get('at_sim_day'), prior.get('amount_krw'),
                        prior.get('evidence_ref'), prior.get('proposal_id'), prior.get('operator_reason'))
            if recorded != wanted:
                raise ApiError('IDEMPOTENCY_CONFLICT', 409)
            prior.update(self._overlay_receipt_common(principal), f04_journal_written=prior['f04'] is not None,
                         transport_duplicate=True)
            return prior
        budget = self._command_budget('overlay', body['op'], existing_target=ref in self.case_fixtures)
        if proposal is not None:
            try:
                self.agent_lane.reference('repay', {'amount': amount}, proposal)
            except AgentLaneError as exc:
                _agent_api_error(exc.code)
        status = self._overlay_terms()
        bounds = self.repayment_bounds
        if status is None or bounds is None or not callable(getattr(self.terms, 'allocate', None)):
            raise self._overlay_not_bound()
        state = overlay.fold(self.overlay_entries)
        binding = state['terms_binding']
        if binding is None or binding['terms_version'] != status['terms_version']:
            raise ApiError('REPAYMENT_TERMS_NOT_BOUND', 409)
        if day != state['sim_day']:
            raise ApiError('SIM_CLOCK_STALE', 409, {'sim_day': state['sim_day']})
        if ref not in self.case_fixtures:
            raise ApiError('UNKNOWN_ADVANCE', 404)
        subject = next((item for item in self._overlay_subjects(self.overlay_entries)
                        if item['advance_id'] == ref), None)
        if subject is None:
            raise ApiError('REPAYMENT_ADVANCE_STATE', 409, {'reason': 'NOT_DRAWN'})
        # A dated default permanently routes cash through recovery, including when
        # sources are absent or exhausted and after write-off. Historical defaults
        # without an anchor retain their recorded repayment behavior.
        if recovery.anchor(state, ref) is not None:
            raise ApiError('REPAYMENT_ADVANCE_STATE', 409,
                           {'reason': 'RECOVERY_LEDGER_ONLY', 'phase': subject['case']['phase']})
        terms = self._ledger_terms(subject)
        # An advance with no matching tier accrues nothing, but its principal can still be repaid.
        denominator = terms['denominator'] if terms is not None else getattr(
            self.terms, 'ledger_denominator', lambda: None)()
        if denominator is None:
            raise self._overlay_not_bound('no ledger denominator')
        _witness, default_due, interest_due, held = overlay.repayment_position(state, ref, denominator)
        if amount == 0 and held == 0:
            raise ApiError('REPAYMENT_AMOUNT')
        split = self.terms.allocate(subject['principal'], interest_due=interest_due,
                                    default_interest_due=default_due, cash=amount + held)
        if split.get('status') != 'BOUND':
            raise self._overlay_not_bound()
        if amount > bounds['amount_max_krw']:
            raise ApiError('SIMULATION_CAPACITY', 409, {'bound': 'REPAYMENT_AMOUNT_MAX_KRW'})
        postings = state.get('repayment', {}).get('advances', {}).get(ref, {}).get('postings', 0)
        if postings >= bounds['entries_per_advance_max']:
            raise ApiError('SIMULATION_CAPACITY', 409, {'bound': 'REPAYMENT_ENTRIES_PER_ADVANCE'})
        if split['unapplied_cash'] > bounds['unapplied_max_krw_per_advance']:
            raise ApiError('REPAYMENT_UNAPPLIED_CAP', 409)
        journal = self.machine.export_journal()
        part = split['to_principal']
        f04, f04_stored, scratch_digest, scratch_journal = None, None, None, journal
        if part > 0:
            if type(self.producer) is not PinnedFsmProducer:
                raise ApiError('REPAYMENT_PRODUCER_UNSUPPORTED', 409)
            f04_id = f04_repayment_operation_id(operation_id)
            # Rejected first results occupy IDs even though they are absent from the F04 journal.
            if f04_id in self.receipts:
                raise ApiError('REPAYMENT_ADVANCE_STATE', 409, {'reason': 'IDEMPOTENCY_CONFLICT'})
            sequence = subject['case'].get('next_repayment_sequence')
            if type(sequence) is not int:
                # A terminal F04 phase (DEFAULTED, CLOSED) exposes no sequence and takes no repay.
                raise ApiError('REPAYMENT_ADVANCE_STATE', 409,
                               {'reason': 'NO_REPAYMENT_SEQUENCE', 'phase': subject['case']['phase']})
            args = {'amount': part, 'sequence': sequence}
            # The FSM decides. A scratch copy takes the repay first, so a rejection leaves the real
            # machine, the receipts and the overlay journal exactly as they were.
            try:
                scratch = self.producer.restored(journal)
                try:
                    result = scratch.apply('repay', ref, idempotency_key=f04_id, args=args, bound_settlement_id=None)
                    scratch_digest, scratch_journal = scratch.state_digest(), scratch.export_journal()
                finally:
                    _release_producer(scratch)
            except CreditError as exc:
                raise ApiError('REPAYMENT_ADVANCE_STATE', 409, {'reason': exc.code})
            f04 = (f04_id, result['effect']['repay_id'])
            f04_stored = self._f04_repay_receipt(principal, f04_id, args, ref, result)
        entry = overlay.repayment_entry(
            operation_id, state, journal_index=len(scratch_journal), advance_ref=ref, amount=amount,
            denominator=denominator, principal_before=subject['principal'],
            terms_version=status['terms_version'], split=split, f04=f04, evidence_ref=evidence, proposal_id=proposal,
            operator_reason=operator_reason)
        candidate = self.overlay_entries + [entry]
        receipts = self.receipts if f04_stored is None else {**self.receipts, f04[0]: f04_stored}
        try:
            self._check_capacity(budget, candidate, {
                'receipts': receipts, 'journal': scratch_journal, 'case_fixtures': dict(self.case_fixtures),
                'state_digest': self.machine.state_digest() if scratch_digest is None else scratch_digest})
        except ValueError:
            raise ApiError('READ_ONLY_INVARIANT', 500)
        if part > 0:
            try:
                self.producer.apply('repay', ref, idempotency_key=f04[0], args=args, bound_settlement_id=None)
            except CreditError:
                self._rollback_machine(journal)
                raise ApiError('READ_ONLY_INVARIANT', 500)
            if self.machine.state_digest() != scratch_digest:
                self._rollback_machine(journal)
                raise ApiError('READ_ONLY_INVARIANT', 500)
            self.receipts[f04[0]] = f04_stored
        try:
            self._persist(candidate)
        except WorkspaceError as exc:
            if part > 0:
                self.receipts.pop(f04[0], None)
                self._rollback_machine(journal)
            self.workspace_status = exc.code
            raise ApiError(exc.code, 503) from exc
        self.overlay_entries = candidate
        receipt = self._overlay_operation_receipt(candidate, operation_id)
        receipt.update(self._overlay_receipt_common(principal), f04_journal_written=part > 0, transport_duplicate=False,
                       overlay_state_digest=overlay.state_digest(overlay.fold(candidate)))
        return receipt

    @staticmethod
    def _overlay_operation_receipt(entries, operation_id):
        """Limit a clock receipt's derived terms and interest ids to their matching kinds."""
        if any(entry['overlay_id'] == operation_id and entry['kind'] == overlay.KIND_CLOCK
               for entry in entries):
            terms_id = f'{operation_id}:terms'
            prefix = f'{operation_id}:interest:'
            entries = [
                entry for entry in entries
                if (entry['kind'] == overlay.KIND_TERMS or entry['overlay_id'] != terms_id)
                and (entry['kind'] == overlay.KIND_INTEREST or not entry['overlay_id'].startswith(prefix))
            ]
        return overlay.operation_receipt(entries, operation_id)

    def _overlay_receipt_common(self, principal):
        return {'label': OVERLAY_LABEL, 'instance_id': self.instance_id, 'clock_source': overlay.CLOCK_SOURCE,
                'actor': overlay.ACTOR, 'role': principal.role, 'role_provenance': ROLE_PROVENANCE,
                'funds_executed': False, 'f04_journal_written': False, 'economic_finality_claimed': False}

    @staticmethod
    def _overlay_interest_due(state, advance_id):
        gate = overlay.advance_gate(state, advance_id)
        recovered = recovery.recovered(state, advance_id)
        if recovered['writeoff_sim_day'] is not None:
            return {'interest_due_krw': 0, 'default_interest_due_krw': 0}
        return {'interest_due_krw': gate['interest_due_krw'] - recovered['paid_interest_krw'],
                'default_interest_due_krw': gate['default_interest_due_krw'] - recovered['paid_default_krw']}

    def _overlay_row(self, subject, state, status):
        case, advance_id = subject['case'], subject['advance_id']
        recorded = state['advances'].get(advance_id)
        terms = (self._ledger_terms(subject)
                 if status is not None else None)
        paid = state.get('repayment', {}).get('advances', {}).get(advance_id)
        paid_interest = paid['paid_interest_krw'] if paid else 0
        paid_default = paid['paid_default_krw'] if paid else 0
        due = self._overlay_interest_due(state, advance_id)
        interest, default = due['interest_due_krw'], due['default_interest_due_krw']
        recovered = recovery.recovered(state, advance_id)
        outstanding = subject['principal'] - recovered['principal_recovered_krw'] - recovered['written_off_krw']
        row = {'advance_id': advance_id, 'phase': case['phase'], 'draw_day': subject['draw_day'],
               'tier': 'NOT_APPLICABLE' if terms is None else terms['tier'],
               'principal_outstanding_krw': outstanding,
               **due,
               'interest_paid_krw': paid_interest, 'default_interest_paid_krw': paid_default,
               'unapplied_cash_krw': paid['unapplied_cash_krw'] if paid else 0,
               'accrued_through_sim_day': recorded['last_accrued_day'] if recorded else subject['draw_day']}
        fact = state.get('maturity_extension', {}).get(advance_id)
        if fact:
            row.update(maturity_extended=True, original_maturity_sim_day=fact['payload']['original_maturity_sim_day'],
                       extension_days=fact['payload']['extension_days'])
        if self.overlay_entries:
            row['close_gate'] = overlay.advance_gate(state, advance_id)
        if recorded:
            for bucket, key in (('contract', 'cumulative_contract_exact'), ('default', 'cumulative_default_exact')):
                exact = overlay.parse_exact(recorded[key])
                row[f'carried_remainder_{bucket}'] = overlay.exact_text(exact - overlay.floor(exact))
            row['cumulative_exact_contract'] = recorded['cumulative_contract_exact']
            row['cumulative_exact_default'] = recorded['cumulative_default_exact']
        if terms is not None:
            maturity = recovery.effective_maturity(state, advance_id, terms['maturity_day'])
            a = recovery.anchor(state, advance_id)
            row.update(maturity_day=maturity, writeoff_day=a['writeoff_eligible_sim_day'] if a else None,
                       contract_bps=terms['contract_bps'], default_bps=terms['default_bps'])
        split = None
        if status is not None and callable(getattr(self.terms, 'allocate', None)):
            split = self.terms.allocate(outstanding, interest_due=interest, default_interest_due=default,
                                        cash=outstanding + interest + default)
        row['allocation'] = split
        fsm_repay = None
        sequence = case.get('next_repayment_sequence')
        if split and split.get('status') == 'BOUND' and case['phase'] == 'DRAWN' and split['to_principal'] > 0 \
                and type(sequence) is int:
            fsm_repay = {'amount': split['to_principal'], 'sequence': sequence, 'proposal_only': True}
        row['fsm_repay'] = fsm_repay
        row['close_ready'] = (case['phase'] == 'DRAWN' and outstanding == 0 and interest == 0 and default == 0)
        return row

    def _interest_payments(self, state, status):
        """Recorded payments with paid and due amounts, summed over the advances the overlay knows."""
        advances = state.get('repayment', {}).get('advances', {})
        gate = overlay.close_gates(state)
        recorded = sum(item['postings'] for item in advances.values())
        return {
            'status': 'RECORDED' if recorded else ('NOT_BOUND' if status is None else 'NONE_YET'),
            'payments_recorded': recorded,
            'paid_default_interest_krw': sum(item['paid_default_krw'] for item in advances.values()),
            'paid_interest_krw': sum(item['paid_interest_krw'] for item in advances.values()),
            'default_interest_due_krw': gate['default_interest_due_krw'],
            'interest_due_krw': gate['interest_due_krw'],
            'unapplied_cash_krw': gate['unapplied_cash_krw'],
            'basis': overlay.BASIS, 'amounts': overlay.PAYMENT_BASIS}

    def _overlay_warnings(self):
        """UNPOSTED_F04_REPAY: a direct F04 repay with no repayment entry, attributed to the sim_day in force.

        Computed at read time from the F04 journal and not digested: the fold has no F04 access.
        """
        if not self.overlay_entries:
            return []
        posted = {entry['payload']['f04_operation_id'] for entry in self.overlay_entries
                  if entry['kind'] == overlay.KIND_REPAYMENT}
        return [{'code': 'UNPOSTED_F04_REPAY', 'advance_id': row['advance_id'], 'journal_index': index,
                 'amount_krw': row['body']['amount'],
                 'attributed_sim_day': journal_day(self.overlay_entries, index)}
                for index, row in enumerate(self.machine.export_journal())
                if row['op'] == 'repay' and row['idempotency_key'] not in posted]

    def overlay_state(self, operation_id=None):
        """Read-only overlay quote. Nothing is accrued or written here."""
        with self.lock:
            frozen = self._frozen()
            try:
                state = overlay.fold(self.overlay_entries)
                status = self._overlay_terms()
                body = {
                    'label': OVERLAY_LABEL, 'mode': 'SIMULATED_OVERLAY', 'provisional': True,
                    'clock_source': overlay.CLOCK_SOURCE, 'sim_day': state['sim_day'],
                    'terms_version': self.terms.status()['terms_version'],
                    'status': 'NOT_BOUND' if status is None else 'BOUND',
                    'reason': TERMS_NOT_BOUND if status is None else None,
                    'terms_binding': state['terms_binding'],
                    'overlay_state_digest': overlay.state_digest(state),
                    'entry_count': state['entry_count'],
                    'interest_payments': self._interest_payments(state, status), 'export': 'INCLUDED_IN_MANIFEST_V3' if self.overlay_entries else 'ABSENT_WHEN_EMPTY',
                    'f04_journal_written': False, 'workspace_status': self.workspace_status,
                    'capacity': 'NOT_BOUND' if self.overlay_bounds is None else self._overlay_capacity(state),
                    'advances': [], 'warnings': self._overlay_warnings(),
                }
                if self.overlay_entries:
                    body['close_gate'] = overlay.close_gates(state)
                if state.get('observations'):
                    body['observations'] = copy.deepcopy(state['observations'])
                if status is not None:
                    body['terms_binding_matches'] = (
                        state['terms_binding'] is None
                        or state['terms_binding']['terms_version'] == status['terms_version'])
                    drawn = self._overlay_subjects(self.overlay_entries)
                    body['advances'] = [self._overlay_row(subject, state, status) for subject in drawn]
                    # Command availability is transient. Keep it out of the recorded ledger row and dossier.
                    body['extension_options'] = [
                        {'advance_id': subject['advance_id'],
                         **extension.quote(state, subject, row.get('maturity_day'), self.extension_policy)}
                        for subject, row in zip(drawn, body['advances'])]
                    margin_subjects = self._margin_subjects(drawn, state)
                    mutable = margin.views_mutable(self.fixtures)
                    by_id = margin.row_blocks(state, margin_subjects, mutable=mutable)
                    body['margin'] = margin.status_block(
                        state, by_id, mutable=mutable, bound=True,
                        cure_terms=margin_subjects[0]['margin'] if margin_subjects else None)
                    for item in body['advances']:
                        item['margin'] = by_id.get(item['advance_id']) or margin.unbound_row(item['advance_id'])
                else:
                    body['margin'] = margin.status_block(
                        state, {}, mutable=margin.views_mutable(self.fixtures), bound=False)
                policy = self.recovery_policy
                recovery_rows = []
                for subject in self._overlay_subjects(self.overlay_entries) if status is not None else []:
                    ref = subject['advance_id']
                    terms = self.terms.margin_terms(subject['case'], subject['claim'], gate=subject['gate'], draw_day=subject['draw_day'], refund_after_draw=margin.views_mutable(self.fixtures))
                    if terms is None or policy is None:
                        continue
                    maturity = recovery.effective_maturity(state, ref, terms['maturity_day'])
                    a = recovery.anchor(state, ref)
                    rebased = maturity < terms['maturity_day'] or ref in state.get('accelerations', {}) or state.get('margin', {}).get('advances', {}).get(ref, {}).get('status') == 'ACCELERATED'
                    detail = {'advance_id': ref, 'status': 'REBASED' if rebased else 'NOT_ACCELERATED',
                              'interest_rebased': rebased, 'accelerated_maturity_sim_day': maturity if rebased else None,
                              'default_interest_from_sim_day': maturity + 1,
                              'default_eligible_sim_day': maturity + terms['grace_days'] + 1,
                              'earliest_writeoff_sim_day': maturity + terms['grace_days'] + 1 + policy['writeoff_days_after_default'],
                              'default_sim_day': a['default_sim_day'] if a else None,
                              'writeoff_sim_day': a['writeoff_eligible_sim_day'] if a else None,
                              'writeoff_eligible': bool(a and state['sim_day'] >= a['writeoff_eligible_sim_day']),
                              'default_day_status': 'KNOWN' if a else 'DEFAULT_DAY_UNKNOWN',
                              'flags': []}
                    # The note binds this display delay in prose; load it rather than inventing a term.
                    overdue = policy['default_command_overdue_days']
                    if subject['case']['phase'] == 'DRAWN' and overdue is not None and state['sim_day'] >= detail['default_eligible_sim_day'] + overdue:
                        detail['flags'].append('DEFAULT_COMMAND_OVERDUE')
                    if a:
                        detail.update(recovery.position(state, ref))
                        detail['outstanding_loss_krw'] = detail['principal_krw']
                        detail['residual_claim_krw'] = recovery.recovered(state, ref)['residual_claim_krw']
                        detail['quotes'] = recovery.source_quotes(state, subject, {k: v for k, v in self.fixtures.rows.items() if self.fixtures.beneficiary(k) == subject['case']['beneficiary_role']}, self.setoff)
                    else:
                        detail['quotes'] = []
                    recovery_rows.append(detail)
                    row = next(x for x in body['advances'] if x['advance_id'] == ref)
                    row['interest_rebased'] = rebased
                    row['interest_rebase'] = copy.deepcopy(detail)
                    row['margin']['interest_rebased'] = rebased
                body['margin']['interest_rebased'] = any(x['interest_rebased'] for x in recovery_rows)
                body['interest_rebased'] = body['margin']['interest_rebased']
                body['recovery'] = {'label': 'SIMULATED', 'provisional': True,
                                    'status': 'BOUND' if policy else 'NOT_BOUND', 'proposal_only': True,
                                    'f04_default_called': False, 'executionAuthorized': False,
                                    'entries': copy.deepcopy(state['sections']['recovery_ledger']),
                                    'advances': recovery_rows, 'reserve_binding': 'NOT_BOUND',
                                    'reserve_step_version': 'UNBUILT_V1'}
                if operation_id is not None:
                    receipt = self._overlay_operation_receipt(self.overlay_entries, operation_id)
                    body['operation'] = receipt if receipt is not None else {
                        'outcome': 'UNKNOWN', 'operation_id': operation_id, 'retry_authorized': False}
                return self._terms_envelope(body)
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def dossier(self, advance_id, instance_id):
        """Compose one read-only case document under a single workspace lock."""
        with self.lock:
            if not instance_id or instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if advance_id not in self.case_fixtures:
                raise ApiError('CASE_NOT_FOUND', 404)
            frozen = self._frozen()
            journal_length = len(self.machine.export_journal())
            try:
                return self._terms_envelope(dossier.build(self, instance_id, advance_id))
            finally:
                if not self._same_frozen(frozen) or len(self.machine.export_journal()) != journal_length:
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def interest_trace(self, advance_id, instance_id):
        """Explain recorded postings under the dossier's read-only boundary."""
        with self.lock:
            if not instance_id or instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if advance_id not in self.case_fixtures:
                raise ApiError('CASE_NOT_FOUND', 404)
            frozen = self._frozen()
            journal_length = len(self.machine.export_journal())
            try:
                return interest_trace.build(self, instance_id, advance_id)
            finally:
                if not self._same_frozen(frozen) or len(self.machine.export_journal()) != journal_length:
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _watch_inputs(self):
        """Caller holds the lock. One snapshot of the integer inputs the risk and
        covenant folds share, so every read folds the same book at the same sim_day."""
        overlay_state = overlay.fold(self.overlay_entries)
        drawn = self._overlay_subjects(self.overlay_entries)
        for subject in drawn:
            ref = subject['advance_id']
            if ref in overlay_state.get('maturity_extension', {}):
                subject['extended_maturity'] = recovery.effective_maturity(overlay_state, ref, None)
        margin_subjects = self._margin_subjects(drawn, overlay_state)
        mutable = margin.views_mutable(self.fixtures)
        margin_rows = margin.row_blocks(overlay_state, margin_subjects, mutable=mutable)
        margin_block = margin.status_block(
            overlay_state, margin_rows, mutable=mutable, bound=True,
            cure_terms=margin_subjects[0]['margin'] if margin_subjects else None)
        outstanding = sum(row['outstanding'] for row in self.projection()['read_model']['advances'])
        return {
            'sim_day': overlay_state['sim_day'], 'drawn': drawn,
            'margin_subjects': margin_subjects, 'margin_rows': margin_rows,
            'margin_block': margin_block, 'projection_outstanding_krw': outstanding,
        }

    def _watch_bound(self):
        """Caller holds the lock. The input snapshot when the terms note is usable, else None."""
        status = self._overlay_terms()
        if status is None or not risk.usable(self.terms):
            return None
        return self._watch_inputs()

    def portfolio_snapshot(self, instance_id):
        """One lock-held, detached local diagnostic cut. No persistence or remote reads."""
        with self.lock:
            if not instance_id or instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            body = portfolio_snapshot.diagnostic(self.instance_id)
            marks = body['completeness']
            # Reject before touching machines on remote/unknown adapters.
            from capital.gate_producer import GateHttpProducer
            if type(self.producer) is not PinnedFsmProducer or not callable(getattr(self.producer, 'snapshot_inputs', None)):
                marks['producer'] = 'UNSUPPORTED'
                marks['reasons'].append('GATE_FAKE_UNSUPPORTED' if isinstance(self.producer, GateHttpProducer)
                                        else 'COHERENT_SNAPSHOT_UNSUPPORTED')
                return portfolio_snapshot.finish(body)
            marks['producer'] = 'SUPPORTED'
            try:
                captured = self.producer.snapshot_inputs()
            except ValueError as exc:
                reason = str(exc)
                marks['producer' if reason == 'COHERENT_SNAPSHOT_UNSUPPORTED' else 'fixtures'] = 'UNSUPPORTED'
                marks['reasons'].append(reason)
                return portfolio_snapshot.finish(body)
            marks['fixtures'] = 'IMMUTABLE'
            if type(self.terms) is not DecisionNoteTermsPolicy:
                marks['terms'] = 'UNSUPPORTED'
                marks['reasons'].append('FROZEN_TERMS_UNSUPPORTED')
                return portfolio_snapshot.finish(body)
            frozen = portfolio_snapshot.FrozenInputs.capture(
                captured, self.receipts, self.case_fixtures, self.overlay_entries, self.terms, self.overlay_bounds)
            data = frozen.detached()
            error = portfolio_snapshot.storage_health(self.storage, self.workspace_status, data)
            if error:
                marks['storage'] = 'DEGRADED'
                marks['reasons'].append(error)
                return portfolio_snapshot.finish(body)
            marks['storage'] = 'HEALTHY'
            before = (self._frozen(), copy.deepcopy(self.case_fixtures), copy.deepcopy(self.terms.__dict__),
                      copy.deepcopy(self.overlay_bounds))
            try:
                try:
                    return portfolio_snapshot.compose(frozen, body)
                except (CreditError, ProjectionError, ValueError, KeyError, TypeError, ArithmeticError):
                    for name in portfolio_snapshot.SECTIONS:
                        body[name] = None
                        marks['sections'][name] = 'UNAVAILABLE'
                    marks['reasons'].append('CAPTURE_RECONCILIATION_FAILED')
                    return portfolio_snapshot.finish(body)
            finally:
                if before != (self._frozen(), self.case_fixtures, self.terms.__dict__, self.overlay_bounds):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _refund_frontier_inputs(self):
        """Caller holds lock. Exact local producers only; no adapter fallback calls.

        This cut includes every journal draw, even when its mapping or receipt is
        missing. It never uses the legacy subject filters, which drop diagnostics.
        """
        from capital.producer import FixtureViews
        from capital.protocol import CreditMachine
        if (type(self.producer) is not PinnedFsmProducer
                or type(self.producer.machine) is not CreditMachine
                or type(self.fixtures) not in (FixtureViews, margin.ScenarioReplaySource)
                or type(self.terms) is not DecisionNoteTermsPolicy
                or type(self.projection_port) is not SimulationProjection):
            raise self._overlay_not_bound('COHERENT_SNAPSHOT_UNSUPPORTED')
        state = json.loads(self.producer.canonical_state())
        entries = copy.deepcopy(self.overlay_entries)
        try:
            folded = overlay.fold(entries)
        except (ValueError, KeyError, TypeError, overlay.OverlayError):
            folded = None
        cases = {r['advance_id']: r for r in state['cases']}
        mutable = type(self.fixtures) is margin.ScenarioReplaySource
        subjects = []
        draw_receipts_complete = True
        for index, draw in enumerate(state['journal']):
            if draw['op'] != 'draw':
                continue
            key = draw['advance_id']
            case = cases.get(key, {})
            fixture_id = self.case_fixtures.get(key)
            view = self.fixtures.rows.get(fixture_id) if type(fixture_id) is str else None
            claim = copy.deepcopy(view.get('claim')) if type(view) is dict else None
            record = self.receipts.get(draw['idempotency_key'])
            stored = record.get('receipt') if type(record) is dict else None
            stored = stored if type(stored) is dict else {}
            try:
                gate = stored['result']['credit']['settlement_gate']
            except (KeyError, TypeError):
                draw_receipts_complete = False
                gate = None
            gate = gate if stored.get('outcome') == 'ACCEPTED' and type(gate) is str and gate.strip() else None
            day = journal_day(entries, index) if folded is not None else None
            terms = self.terms.margin_terms(case, claim, gate=gate, draw_day=day,
                                            refund_after_draw=mutable) if gate and day is not None else None
            subjects.append({'advance_id': key, 'case': case, 'claim': claim, 'gate': gate,
                             'draw_day': day, 'principal': case.get('outstanding_exposure'),
                             'margin': terms, 'mapping_valid': fixture_id == case.get('claim_id'),
                             'writeoff': any(e.get('kind') == 'WRITEOFF' and
                                             e.get('payload', {}).get('advance_id') == key for e in entries)})
        subjects.sort(key=lambda row: row['advance_id'].encode('utf-8'))
        claim_ids = {s['case'].get('claim_id') for s in subjects if s['case'].get('claim_id')}
        registry = refund_frontier.registry_evidence(entries, folded, claim_ids)
        policy = refund_frontier.load_policy()
        data = {'subjects': subjects, 'registry': registry, 'policy': policy,
                'workspace': margin.SOURCE_DISPOSABLE if mutable else margin.SOURCE_FIXTURE,
                'capture': {'canonical_state': state, 'mappings': copy.deepcopy(self.case_fixtures),
                            'draw_receipts_complete': draw_receipts_complete,
                            'overlay_entries': entries, 'terms_items': self.terms.items,
                            'terms_items_json': json.dumps(self.terms.items, separators=(',', ':')),
                            'terms_provenance': self.terms.note,
                            'fixtures': copy.deepcopy(self.fixtures.rows),
                            'projection_ids': sorted(self.fixtures.projection_ids),
                            'terms_version': self.terms.version, 'terms_top': self.terms.top,
                            'terms_reason': self.terms.reason, 'overlay_bounds': self.overlay_bounds,
                            'sim_day': folded['sim_day'] if folded is not None else None}}
        # raw_bytes are provenance at load time, not JSON input. The digest is retained.
        data['capture']['terms_provenance'] = {k: v for k, v in self.terms.note.items()
                                              if k != 'raw_bytes'}
        return refund_frontier.FrozenInputs.capture(data)

    def risk_refund_frontier(self, instance_id):
        """Opt-in read; identity and all financial inputs captured under one lock."""
        with self.lock:
            if not instance_id or instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if self.workspace_status != 'ACTIVE':
                raise ApiError(self.workspace_status, 503)
            frozen = self._refund_frontier_inputs()
            data = frozen.detached()
            capture = data['capture']
            # Rebuild the loaded policy with original iteration order; no live reads
            # occur during numerical evaluation or legacy risk composition.
            terms = DecisionNoteTermsPolicy.__new__(DecisionNoteTermsPolicy)
            terms.items = json.loads(capture['terms_items_json'])
            terms.version, terms.top, terms.reason = (capture['terms_version'], capture['terms_top'], capture['terms_reason'])
            subjects = data['subjects']
            sim_day = capture['sim_day']
            body = risk.not_bound(terms.version, sim_day)
            terms_ready = (capture['overlay_bounds'] is not None and terms.top in ('BOUND', 'PARTIAL')
                           and type(terms.version) is str and terms._ready(*_OVERLAY_TERMS) and risk.usable(terms))
            if terms_ready and sim_day is not None:
                body = risk.not_bound(terms.version, sim_day, reason='FRONTIER_LEGACY_INPUTS_INCOMPLETE')
                if capture['draw_receipts_complete'] and all(
                        type(s['claim']) is dict and refund_frontier.nonnegative(s['principal']) for s in subjects):
                    try:
                        projected = SimulationProjection().project(
                            capture['canonical_state']['journal'],
                            [capture['fixtures'][k] for k in capture['projection_ids']])
                    except ProjectionError:
                        # A damaged projection does not erase per-case frontier diagnostics.
                        pass
                    else:
                        outstanding = sum(r['outstanding'] for r in projected['read_model']['advances'])
                        # Match _margin_subjects: risk counts open draws without margin inputs as unassessed.
                        margin_subjects = [s for s in subjects if s['margin'] is not None]
                        body = risk.build(subjects, margin_subjects, terms=terms, sim_day=sim_day,
                                          projection_outstanding_krw=outstanding)
            body['refund_frontier'] = refund_frontier.build(frozen)
            return self._terms_envelope(body)

    def shared_caps(self):
        """One lock-held read of existing shared-cap policy; never persist."""
        with self.lock:
            body = shared_caps.diagnostic()
            if (type(self.producer) is not PinnedFsmProducer
                    or not callable(getattr(self.producer, 'snapshot_inputs', None))):
                return shared_caps.not_bound(body, 'COHERENT_SNAPSHOT_UNSUPPORTED')
            if type(self.terms) is not DecisionNoteTermsPolicy:
                return shared_caps.not_bound(body, 'FROZEN_TERMS_UNSUPPORTED')
            try:
                captured = self.producer.snapshot_inputs()
            except ValueError as exc:
                return shared_caps.not_bound(body, str(exc))
            before = (self._frozen(), copy.deepcopy(self.case_fixtures), copy.deepcopy(self.fixtures.__dict__),
                      copy.deepcopy(self.terms.__dict__), copy.deepcopy(self.overlay_bounds), copy.deepcopy(self.slice_policy))
            try:
                frozen = portfolio_snapshot.FrozenInputs.capture(
                    captured, self.receipts, self.case_fixtures, self.overlay_entries, self.terms, self.overlay_bounds)
                policy = copy.deepcopy(self.slice_policy)
                body = shared_caps.captured_diagnostic(frozen, policy)
                error = portfolio_snapshot.storage_health(self.storage, self.workspace_status, frozen.detached())
                if error:
                    return shared_caps.not_bound(body, error)
                return shared_caps.build(frozen, policy)
            except (CreditError, ValueError, KeyError, TypeError, ArithmeticError, AttributeError):
                return shared_caps.not_bound(body, 'CAPTURE_RECONCILIATION_FAILED')
            finally:
                if before != (self._frozen(), self.case_fixtures, self.fixtures.__dict__,
                              self.terms.__dict__, self.overlay_bounds, self.slice_policy):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def risk(self):
        """Read-only portfolio risk analytics. Nothing is accrued, journaled or written here."""
        with self.lock:
            frozen = self._frozen()
            try:
                inputs = self._watch_bound()
                if inputs is None:
                    sim_day = overlay.fold(self.overlay_entries)['sim_day']
                    return self._terms_envelope(risk.not_bound(self.terms.status()['terms_version'], sim_day))
                body = risk.build(
                    inputs['drawn'], inputs['margin_subjects'], terms=self.terms,
                    sim_day=inputs['sim_day'],
                    projection_outstanding_krw=inputs['projection_outstanding_krw'])
                return self._terms_envelope(body)
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def covenants(self):
        """Read-only covenant and watch-list projection. No command or enforcement is applied."""
        with self.lock:
            frozen = self._frozen()
            try:
                inputs = self._watch_bound()
                if inputs is None:
                    sim_day = overlay.fold(self.overlay_entries)['sim_day']
                    return self._terms_envelope(covenants.not_bound(
                        self.terms.status()['terms_version'], sim_day))
                risk_body = risk.build(
                    inputs['drawn'], inputs['margin_subjects'], terms=self.terms,
                    sim_day=inputs['sim_day'],
                    projection_outstanding_krw=inputs['projection_outstanding_krw'])
                return self._terms_envelope(covenants.build(
                    inputs['drawn'], inputs['margin_rows'], inputs['margin_block'], risk_body,
                    terms=self.terms, sim_day=inputs['sim_day']))
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def risk_scenarios(self, scenario_id=None):
        """Read-only named what-if scenarios. Deep copies re-fold; nothing is written."""
        with self.lock:
            if scenario_id is not None and scenario_id not in risk_whatif.CATALOG:
                raise ApiError('SCENARIO_UNKNOWN', 400, {'scenarios': list(risk_whatif.CATALOG)})
            frozen = self._frozen()
            try:
                inputs = self._watch_bound()
                if scenario_id is None:
                    sim_day = overlay.fold(self.overlay_entries)['sim_day']
                    return self._terms_envelope(risk_whatif.index(
                        inputs is not None, sim_day, self.terms.status()['terms_version']))
                if inputs is None:
                    sim_day = overlay.fold(self.overlay_entries)['sim_day']
                    return self._terms_envelope(risk_whatif.not_bound(
                        scenario_id, self.terms.status()['terms_version'], sim_day))
                inputs['baseline_risk'] = risk.build(
                    inputs['drawn'], inputs['margin_subjects'], terms=self.terms,
                    sim_day=inputs['sim_day'],
                    projection_outstanding_krw=inputs['projection_outstanding_krw'])
                inputs['baseline_cov'] = covenants.build(
                    inputs['drawn'], inputs['margin_rows'], inputs['margin_block'],
                    inputs['baseline_risk'], terms=self.terms, sim_day=inputs['sim_day'])
                return self._terms_envelope(risk_whatif.build(scenario_id, inputs, terms=self.terms))
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def forecast(self, instance_id, *, expected_settlement_cash_day=None):
        """Read-only expected-cash ladder over the overlay ledger. Nothing is posted or written."""
        with self.lock:
            if instance_id != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            if expected_settlement_cash_day is not None:
                self._require_day(expected_settlement_cash_day)
            frozen = self._frozen()
            try:
                state = overlay.fold(self.overlay_entries)
                sim_day = state['sim_day']
                status = self._overlay_terms()
                if status is None or not forecast.usable(self.terms):
                    return self._terms_envelope(forecast.not_bound(
                        self.terms.status()['terms_version'], sim_day,
                        expected_settlement_cash_day=expected_settlement_cash_day))
                drawn = self._overlay_subjects(self.overlay_entries)
                posted = {advance_id: row['posted_contract_krw'] + row['posted_default_krw']
                          for advance_id, row in state['advances'].items()}
                for subject in drawn:
                    subject['extended'] = extension.projection(state, self.overlay_entries, self.terms,
                                                               subject['advance_id'], subject['principal'])
                body = forecast.build(drawn, terms=self.terms, sim_day=sim_day,
                                      expected_settlement_cash_day=expected_settlement_cash_day,
                                      posted_interest=posted)
                return self._terms_envelope(body)
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def _replay_journal(self):
        """Caller holds the service lock. Restores a scratch machine and does not write."""
        journal = self.producer.export_journal()
        restored = self.producer.restored(journal)
        try:
            matched = restored.canonical_state() == self.producer.canonical_state()
        finally:
            if restored is not self.producer:
                _release_producer(restored)
        return journal, matched

    def _frozen(self):
        return (
            json.dumps(self.receipts, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode(),
            self.machine.state_digest(),
            len(self.receipts),
            self.machine.canonical_state(),
            digest(self.fixtures.rows),
            json.dumps(self.overlay_entries, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode(),
        )

    def _same_frozen(self, frozen):
        return self._frozen() == frozen

    def _subject_payload(self, export_inputs=None):
        """Checksum-valid workspace payload and overlay section when they exist; otherwise the live book."""
        try:
            document = self.storage.load()
        except WorkspaceError as exc:
            return None, exc.code, None
        if export_inputs is not None and portfolio_snapshot.document_health(document, export_inputs):
            return None, 'RECON_MISMATCH', None
        if document is None:
            return {
                'receipts': copy.deepcopy(self.receipts),
                'journal': self.machine.export_journal(),
                'case_fixtures': copy.deepcopy(dict(self.case_fixtures)),
                'state_digest': self.machine.state_digest(),
            }, None, overlay.build_section(copy.deepcopy(self.overlay_entries))
        persisted = overlay_section(document)
        return copy.deepcopy(document['payload']), None, copy.deepcopy(persisted)

    def reconciliation(self, probe_operation_id=None, mode=None, *, _export_legacy=False, _subject=None):
        """Read-only exception report. No receipt is written and nothing is retried.

        mode=coa-candidate appends the six COA candidate checks; the default report and the
        manifest are unchanged.
        """
        with self.lock:
            if mode not in (None, 'simulation', coa.MODE):
                raise ApiError('NOT_BOUND', 400)
            frozen = self._frozen()
            try:
                payload, unreadable, persisted = self._subject_payload() if _subject is None else _subject
                rows = copy.deepcopy(self.fixtures.rows)
                entries = copy.deepcopy(self.overlay_entries)
                if _export_legacy:
                    entries = [e for e in entries if e['kind'] != observation_record.KIND]
                    persisted = overlay.build_section(entries)
                return build_reconciliation(
                    payload=payload, unreadable=unreadable, fixture_rows=rows,
                    fixtures_digest=digest(rows), settlement_source=self.fixtures,
                    projection_port=self.projection_port, probe_operation_id=probe_operation_id,
                    instance_id=self.instance_id, operation_capacity=MAX_OPERATIONS,
                    workspace_status=self.workspace_status,
                    coa_port=self.coa_projection if mode == coa.MODE else None,
                    overlay_entries=entries or None,
                    overlay_persisted=persisted,
                    allowance_context=self._allowance_context() if mode == coa.MODE else None,
                )
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def statement(self):
        """Read-only five-category statement. Primary and resale sales are not summed."""
        with self.lock:
            frozen = self._frozen()
            try:
                cases = [self.machine.view(key) for key in sorted(self.case_fixtures)]
                fixtures = [self.fixtures.view(key) for key in sorted(self.fixtures.rows)]
                rows = copy.deepcopy(self.fixtures.rows)
                return build_statement(
                    cases=cases, fixture_views=fixtures, fixtures_digest=digest(rows),
                    state_digest=self.machine.state_digest(), instance_id=self.instance_id,
                    operation_capacity=MAX_OPERATIONS, workspace_status=self.workspace_status,
                )
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def export(self):
        with self.lock:
            journal, matched = self._replay_journal()
            durable = self.storage.durable_label
            if durable == 'LOCAL_FILE_WORKSPACE':
                note = ('Accepted commands from an opt-in local file workspace. Rejected receipts are not in the Protocol journal. '
                        'durable=LOCAL_FILE_WORKSPACE is a development workspace file, not stage5 durable transaction recovery, inbox/outbox, or cross-host fencing.')
            else:
                note = ('Accepted in-memory commands only. Rejected receipts are not in the Protocol journal. No bank reconciliation or durable recovery. '
                        'An opt-in LOCAL_FILE_WORKSPACE file is not stage5 durable transaction recovery.')
            return {'format': 'KIX_CAPITAL_SIMULATION_V1', 'instance_id': self.instance_id,
                    'provenance': PROVENANCE, 'source': copy.deepcopy(self.source),
                    'fixtures_digest': digest(self.fixtures.rows), 'journal': journal,
                    'state_digest': self.machine.state_digest(),
                    'replay_matched': matched,
                    'durable': durable, 'funds_executed': False, 'note': note}

    def export_facts(self, query):
        """Read a bounded canonical page at one healthy local cut; never persist."""
        from capital import facts
        from urllib.parse import parse_qs
        with self.lock:
            values = parse_qs(query, keep_blank_values=True)
            if set(values) - {'after', 'limit', 'instance_id'} or any(len(v) != 1 for v in values.values()):
                raise ApiError('INVALID_ARGUMENTS')
            instance = values.get('instance_id', [None])[0]
            if instance != self.instance_id:
                raise ApiError('SESSION_CHANGED', 409)
            limit_text = values.get('limit', [str(facts.LIMIT_DEFAULT)])[0]
            if re.fullmatch(r'[1-9][0-9]{0,2}', limit_text) is None or int(limit_text) > facts.LIMIT_MAX:
                raise ApiError('INVALID_ARGUMENTS')
            if self.workspace_status != 'ACTIVE':
                raise ApiError(self.workspace_status, 503)
            if type(self.producer) is not PinnedFsmProducer:
                raise ApiError('COHERENT_SNAPSHOT_UNSUPPORTED', 503)
            try:
                captured = self.producer.snapshot_inputs()
            except ValueError as exc:
                raise ApiError('COHERENT_SNAPSHOT_UNSUPPORTED', 503) from exc
            frozen_inputs = portfolio_snapshot.FrozenInputs.capture(
                captured, self.receipts, self.case_fixtures, self.overlay_entries, self.terms, self.overlay_bounds)
            error = portfolio_snapshot.storage_health(self.storage, self.workspace_status, frozen_inputs.detached())
            if error:
                raise ApiError(error, 503)
            frozen = self._frozen()
            try:
                return facts.paginate(json.loads(captured['canonical_state'])['journal'],
                                      copy.deepcopy(self.overlay_entries), captured['state_digest'],
                                      digest(captured['fixtures']['rows']), values.get('after', [None])[0], int(limit_text))
            except facts.FactsError as exc:
                raise ApiError(exc.code, exc.status) from exc
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)

    def export_manifest(self):
        """Read-only v2 (empty overlay) or v3 (non-empty overlay) manifest of hashed sections. No import, resume, or key material."""
        with self.lock:
            frozen = self._frozen()
            try:
                journal, matched = self._replay_journal()
                projection = self.projection(None)
                # Both reports must describe the same stored book as the live sections.
                inputs = {'producer': {'canonical_state': self.machine.canonical_state(),
                                       'state_digest': self.machine.state_digest()},
                          'receipts': self.receipts, 'case_fixtures': self.case_fixtures,
                          'overlay_entries': self.overlay_entries}
                subject = self._subject_payload(inputs if self.workspace_status == 'ACTIVE' else None)
                if not matched:
                    subject = None, 'RECON_MISMATCH', None
                full_reconciliation = self.reconciliation(_subject=subject)
                reconciliation = (self.reconciliation(_export_legacy=True, _subject=subject)
                                  if any(e['kind'] == observation_record.KIND for e in self.overlay_entries)
                                  else full_reconciliation)
                statement = self.statement()
                rows = copy.deepcopy(self.fixtures.rows)
                sections = {
                    'journal': {'label': 'SIMULATED', 'entries': copy.deepcopy(journal)},
                    'receipts': {'label': 'SIMULATED', 'receipts': copy.deepcopy(self.receipts)},
                    'projection': copy.deepcopy(projection),
                    'reconciliation': copy.deepcopy(reconciliation),
                    'statement': copy.deepcopy(statement),
                    'fixtures': {
                        'label': 'READ_ONLY_FIXTURE',
                        'fixtures_digest': digest(rows),
                        'rows': rows,
                    },
                    'source_pin': {
                        'label': 'READ_ONLY_FIXTURE',
                        'commit': self.source['commit'],
                        'repository': self.source['repository'],
                        'files': copy.deepcopy(self.source['files']),
                        'integrity': source_integrity(VENDOR, self.source),
                        'assets': declared_assets(),
                    },
                }
                if self.overlay_entries:
                    sections['overlay'] = overlay.export_section(self.overlay_entries, len(journal))
                status, reasons = manifest_status(full_reconciliation['status'], self.workspace_status)
                return build_manifest(
                    sections=sections, instance_id=self.instance_id, signer=self.signer,
                    status=status, incomplete_reasons=reasons,
                )
            finally:
                if not self._same_frozen(frozen):
                    raise ApiError('READ_ONLY_INVARIANT', 500)
