"""Offline auditor for an opt-in LOCAL_FILE_WORKSPACE directory.

`python3 -m capital.verify --workspace DIR` reads DIR/workspace.json bytes
directly: no flock, no mkdir, no write, no repair. The staged checks recompute
the envelope checksum, replay the journal into a scratch machine, run the
service's own restore validation over an in-memory document port, recompute
receipt fingerprints, and embed the same build_reconciliation checks as
GET /api/reconciliation (six, plus overlay_fold_digest_equals_persisted when
the overlay is non-empty). Opt-in mode=coa-candidate adds the six candidate
checks with the same source context as the live route. The first failing check supplies the reason and the
command exits non-zero. This is a local diagnostic, not stage5 durable
transaction evidence and not an import or resume route.
"""
from __future__ import annotations

import copy
import hmac
import json
from pathlib import Path

from capital import coa, store
from capital.producer import FixtureViews, PinnedFsmProducer
from capital.projection import SimulationProjection
from capital.protocol import CreditMachine, matches_workspace_state_digest
from capital.recon import build_reconciliation
from capital.service import MAX_OPERATIONS, CapitalService, digest
from capital.store import FILE_NAME, StoragePort, overlay_section, verify_document
from capital.verify import loads

CHECK_ORDER = (
    'workspace_file',
    'strict_json',
    'envelope_shape',
    'payload_sha256',
    'payload_shape',
    'journal_replay',
    'state_digest',
    'service_restore',
    'receipt_journal_fingerprints',
    'recon',
)

_AUDIT_INSTANCE = 'workspace-offline-audit'
_WORKSPACE_STATUS = 'OFFLINE_AUDIT'
_HEX = frozenset('0123456789abcdef')


class _DocumentStorage(StoragePort):
    """In-memory port over the audited envelope. save() must never run."""

    def __init__(self, document):
        self._document = copy.deepcopy(document)

    def load(self):
        return verify_document(copy.deepcopy(self._document))

    def save(self, document):
        raise AssertionError('offline audit does not write')


def _marks(stop=None):
    """MATCHED for checks before `stop`, MISMATCH at `stop`, NOT_CHECKED after."""
    marks = {}
    for name in CHECK_ORDER:
        if name == stop:
            marks[name] = 'MISMATCH'
            stop = 'done'
        else:
            marks[name] = 'NOT_CHECKED' if stop == 'done' else 'MATCHED'
    return marks


def _report(workspace, marks, *, reason, failed_check, detail, recon=None):
    return {
        **({'operator_reasons': detail['operator_reasons']} if 'operator_reasons' in detail else {}),
        'ok': reason is None,
        'reason': reason,
        'failed_check': failed_check,
        'mode': 'OFFLINE_WORKSPACE_AUDIT',
        'label': 'SIMULATED',
        'diagnostic': 'LOCAL_ONLY',
        'format': store.FORMAT,
        'file': FILE_NAME,
        'workspace': workspace,
        'checks': marks,
        'saved_by_instance': detail.get('saved_by_instance'),
        'saved_at': detail.get('saved_at'),
        'payload_sha256': detail.get('payload_sha256'),
        'state_digest': detail.get('state_digest'),
        'entry_count': detail.get('entry_count'),
        'receipt_count': detail.get('receipt_count'),
        'recon_status': 'NOT_CHECKED' if recon is None else recon['status'],
        'recon': recon,
        'lock_taken': False,
        'writes': False,
        'workspace_mutated': False,
        'repair': 'NOT_IMPLEMENTED',
        'funds_executed': False,
        'durable': 'LOCAL_FILE_WORKSPACE',
        'stage5_durable_transactions': 'NOT_BOUND',
    }


def _is_hex64(value):
    return (type(value) is str and len(value) == 64
            and all(char in _HEX for char in value))


def _envelope_ok(document):
    """Same shape predicates as store.verify_document, without the checksum."""
    if store.envelope_kind(document) is None or type(document['payload']) is not dict:
        return False
    if document['format'] != store.FORMAT:
        return False
    writer, saved_at = document['saved_by_instance'], document['saved_at']
    if not _is_hex64(document['payload_sha256']):
        return False
    return (type(writer) is str and bool(writer) and len(writer) <= 80
            and type(saved_at) is str and bool(saved_at))


def _payload_ok(payload):
    """Same payload predicates as CapitalService._validated_restore."""
    if set(payload) != {'receipts', 'journal', 'case_fixtures', 'state_digest'}:
        return False
    return (type(payload['receipts']) is dict and type(payload['journal']) is list
            and type(payload['case_fixtures']) is dict and type(payload['state_digest']) is str)


def _derived_args(entry, mapping):
    """Service-level args for one journal entry, for the fingerprint recompute.

    REJECTED and reconcile receipts have no journal row and their args are not
    persisted, so they keep the shape and uniqueness checks only.
    """
    try:
        op, body, advance_id = entry['op'], entry['body'], entry['advance_id']
        if op == 'offer':
            return {'fixture_id': mapping[advance_id], 'amount': body['amount']}
        if op == 'repay':
            return {'amount': body['amount'], 'sequence': body['sequence']}
        return {}
    except (KeyError, TypeError):
        return None


def _fingerprints_match(receipts, journal, mapping):
    fingerprints = []
    for key, stored in receipts.items():
        if type(key) is not str or type(stored) is not dict or set(stored) != {'fingerprint', 'receipt'}:
            return False
        fingerprint = stored['fingerprint']
        if not _is_hex64(fingerprint):
            return False
        fingerprints.append(fingerprint)
    if len(set(fingerprints)) != len(fingerprints):
        return False
    for entry in journal:
        args = _derived_args(entry, mapping)
        if args is None:
            return False
        try:
            stored = receipts.get(entry['idempotency_key'])
        except TypeError:
            return False
        if stored is None:
            return False
        identity = {'operation_id': entry['idempotency_key'], 'op': entry['op'],
                    'advance_id': entry['advance_id'], 'args': args}
        if entry['op'] == 'default' and stored['receipt'].get('approvals'):
            from capital.recovery import approvals
            try:
                labels = approvals(stored['receipt']['approvals'])
            except ValueError:
                return False
            if labels != stored['receipt']['approvals']:
                return False
            identity['approvals'] = labels
        expected = digest(identity)
        if not hmac.compare_digest(expected, stored['fingerprint']):
            return False
    return True


def capture_workspace(directory):
    """Return the bytes of one workspace file or None on a failed capture."""
    try:
        return store.read_regular_bytes(Path(directory) / FILE_NAME)
    except (OSError, TypeError, ValueError):
        return None


def audit_workspace(directory, mode=None):
    """Audit DIR/workspace.json read-only. Returns the JSON report dict."""
    return audit_workspace_bytes(capture_workspace(directory), workspace=str(directory), mode=mode)


def audit_workspace_bytes(raw, *, workspace, mode=None, fixtures=None, service_options=None):
    """Audit captured bytes with the same stages as audit_workspace.

    None represents a failed file capture. A captured historical fixture set can
    be supplied for all three replay consumers. Service options let the caller
    reuse its captured policies and bounds for restore.
    """
    if mode not in (None, 'simulation', coa.MODE):
        raise ValueError('unsupported workspace audit mode')
    detail = {}

    def fail(reason, check, recon=None):
        return _report(workspace, _marks(check), reason=reason, failed_check=check,
                       detail=detail, recon=recon)

    def unreadable(check):
        return fail('WORKSPACE_UNREADABLE', check)

    if raw is None:
        return unreadable('workspace_file')

    try:
        document = loads(raw)
    except (UnicodeError, ValueError, json.JSONDecodeError, RecursionError):
        return unreadable('strict_json')

    if not _envelope_ok(document):
        return unreadable('envelope_shape')
    detail['saved_by_instance'] = document['saved_by_instance']
    detail['saved_at'] = document['saved_at']
    detail['payload_sha256'] = document['payload_sha256']
    payload = document['payload']

    if not hmac.compare_digest(store._checksum(payload), document['payload_sha256']):
        return unreadable('payload_sha256')

    if not _payload_ok(payload):
        return unreadable('payload_shape')
    receipts, journal, mapping = payload['receipts'], payload['journal'], payload['case_fixtures']
    detail['state_digest'] = payload['state_digest']
    detail['entry_count'] = len(journal)
    detail['receipt_count'] = len(receipts)

    fixtures = FixtureViews() if fixtures is None else fixtures
    try:
        restored = CreditMachine.restore(copy.deepcopy(journal), fixtures)
    except Exception:
        return unreadable('journal_replay')

    if not matches_workspace_state_digest(restored, payload['state_digest']):
        return unreadable('state_digest')

    try:
        service = CapitalService(_DocumentStorage(document), producer=PinnedFsmProducer(fixtures),
                                 **(service_options or {}))
        active = service.workspace_status == 'ACTIVE'
    except Exception:
        active = False
    if not active:
        return unreadable('service_restore')

    # Context is outside F04 identity and the overlay fold, but still auditable.
    # A valid unkeyed reseal needs comparison with a previously trusted digest.
    reasons = {
        'f04': {key: row['receipt']['operator_reason'] for key, row in receipts.items()
                if 'operator_reason' in row['receipt']},
        'overlay': {entry['overlay_id']: entry['payload']['operator_reason']
                    for entry in service.overlay_entries if 'operator_reason' in entry['payload']},
    }
    count = sum(len(rows) for rows in reasons.values())
    if count:
        detail['operator_reasons'] = {'count': count, 'sha256': digest(reasons)}

    if not _fingerprints_match(receipts, journal, mapping):
        return unreadable('receipt_journal_fingerprints')

    try:
        recon = build_reconciliation(
            payload=copy.deepcopy(payload), unreadable=None,
            fixture_rows=copy.deepcopy(fixtures.rows), fixtures_digest=digest(fixtures.rows),
            settlement_source=fixtures, projection_port=SimulationProjection(),
            probe_operation_id=None, instance_id=_AUDIT_INSTANCE,
            operation_capacity=MAX_OPERATIONS, workspace_status=_WORKSPACE_STATUS,
            overlay_entries=copy.deepcopy(service.overlay_entries) or None,
            overlay_persisted=copy.deepcopy(overlay_section(document)),
            coa_port=service.coa_projection if mode == coa.MODE else None,
            allowance_context=service._allowance_context() if mode == coa.MODE else None)
    except Exception:
        return fail('RECON_MISMATCH', 'recon')
    if recon['status'] != 'MATCHED':
        return fail('RECON_MISMATCH', 'recon', recon=recon)
    return _report(workspace, _marks(), reason=None, failed_check=None,
                   detail=detail, recon=recon)
