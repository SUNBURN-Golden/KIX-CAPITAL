"""Bounded, data-only policy evidence for an offline SIMULATED workspace audit."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from capital import __version__, audit, export, resources, store, strict_json
from capital.store import canonical_bytes
from capital.terms import DecisionNoteTermsPolicy

COVERAGE = 'docs/CAP_COVERAGE.md'
DECISION = 'docs/decisions/CAPITAL_POLICY_CAPSULE.md'
TERMS = 'docs/decisions/CAPITAL_FINANCIAL_TERMS.md'
# Closed V1 inventory for workspace restore (including optional overlay records),
# its coverage index and the evidence format. No Markdown links are followed.
INVENTORY = {
    COVERAGE: 'CAP_COVERAGE',
    DECISION: 'policy-capsule-decision',
    TERMS: 'financial-terms-decision',
    'docs/decisions/CAPITAL_AGENT_CASE_DISCLOSURE.md': 'agent-case-disclosure-decision',
    'docs/decisions/CAPITAL_ARTIFACT_BUNDLING.md': 'artifact-docs-bundling-decision',
    'docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md': 'claim-slice-registry-decision',
    'docs/decisions/CAPITAL_DEFAULT_RECOVERY.md': 'default-recovery-decision',
    'docs/decisions/CAPITAL_FAKE_GATE_READ_CUT.md': 'fake-gate-read-cut-decision',
    'docs/decisions/CAPITAL_MATURITY_EXTENSION.md': 'maturity-extension-decision',
    'docs/decisions/CAPITAL_MULTIPAYEE_SHADOW.md': 'multipayee-shadow-input-decision',
    'docs/decisions/CAPITAL_OBSERVATION_RECORD.md': 'observation-record-decision',
    'docs/decisions/CAPITAL_OVERLAY_DIGEST_EXPORT.md': 'overlay-digest-export-decision',
    'docs/decisions/CAPITAL_OVERLAY_STATE.md': 'overlay-state-decision',
    'docs/decisions/CAPITAL_REPAYMENT_POSTING.md': 'repayment-posting-decision',
    'docs/decisions/CAPITAL_SERVICING_HEADROOM.md': 'servicing-headroom-decision',
    'docs/decisions/CAPITAL_SETTLEMENT_POLICY.md': 'settlement-policy-decision',
    'docs/decisions/CAPITAL_SHADOW_POLICY.md': 'shadow-policy-decision',
}
_SHA = re.compile('[0-9a-f]{64}')
_TOOL = 'capital.policy_capsule'
_LIMIT = 'CAPSULE_LIMIT_EXCEEDED'
_INVALID = 'INVALID_CAPSULE'
_UNSUPPORTED = 'UNSUPPORTED_CAPSULE_VERSION'
_UNBOUND = 'WORKSPACE_UNBOUND'
_BAD_INPUT = (KeyError, TypeError, ValueError, AttributeError, IndexError, RecursionError, OverflowError)


class CapsuleError(ValueError):
    """Fixed diagnostic codes only. Never include input bytes or local paths."""


def _require(ok, code=_INVALID):
    if not ok:
        raise CapsuleError(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _read(path, limit):
    """Read a bounded regular file or an installed zipapp resource."""
    try:
        if isinstance(path, Path):
            with open(path, 'rb', opener=lambda name, flags: os.open(
                    name, flags | os.O_NONBLOCK | os.O_NOFOLLOW)) as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    return None
                raw = stream.read(limit + 1)
        else:
            with path.open('rb') as stream:
                raw = stream.read(limit + 1)
    except (OSError, KeyError):
        return None
    _require(len(raw) <= limit, _LIMIT)
    return raw


def _resource(path):
    if path == COVERAGE:
        return resources.ARCHIVE_ROOT / 'docs' / 'CAP_COVERAGE.md'
    return resources.note_path(Path(path).name)


@dataclass(frozen=True)
class _Bytes:
    raw: bytes

    def read_bytes(self):
        return self.raw


@dataclass(frozen=True)
class _Spec:
    ledger: object
    raw: bytes
    labels: dict
    limits: dict
    precedence: list
    verdicts: dict
    sources: list


def _spec():
    """Bootstrap only from installed code and the installed provisional decision."""
    ledger = resources.load_ledger()
    _require(ledger is not None, 'PARSER_NOT_BOUND')
    raw = _read(_resource(DECISION), 1024 * 1024)  # bootstrap ceiling before parsing V1
    _require(raw is not None, 'MISSING_NOTE')
    _require(_valid_note(ledger, DECISION, raw), 'INVALID_NOTE')
    block = resources.read_note(_Bytes(raw), ledger=ledger)['block']

    def value(key):
        item = block['entries'][key]
        _require(item['status'] == 'ADOPTED' and item['provisional'] is True, 'NOT_BOUND')
        return item['value']

    try:
        content = value('capsule_contents')
        binding = value('workspace_and_policy_binding')
        grade = value('capture_time_evidence_grade')
        identity = value('evaluator_identity')
        rules = value('compatibility_and_refusal_rules')
        scope = value('storage_and_consumption_scope')
        _require(content['format'] == 'KIX_CAPITAL_POLICY_CAPSULE_V1'
                 and content['manifest_formats'] == [export.FORMAT, export.FORMAT_V3]
                 and content['kind'] == 'DATA_ONLY_SIDECAR'
                 and binding['missing_manifest'] and binding['missing_terms_binding']
                 and grade['claimed'] == 'CAPTURE_TIME_POLICY_EVIDENCE'
                 and grade['explicit_non_claims']['AUTHENTICATED_HISTORICAL_POLICY'] is False
                 and grade['explicit_non_claims']['ORIGINAL_DRAW_TIME_PROVENANCE'] is False
                 and identity['bytes_embedded'] is False and identity['auto_acceptance'] is False
                 and identity['notes_source_enum'] == ['CHECKOUT', 'BUNDLED_IN_ARTIFACT', 'OVERRIDE_FILE', 'NONE']
                 and scope['labels'] == ['LOCAL_SIMULATION_ARTIFACT', 'SIMULATED']
                 and scope['signed'] is False and scope['published'] is False
                 and scope['not_bound'] == ['CAP-11', 'CAP-16']
                 and rules['precedence'] == ['REFUSE', 'REFUSE_VERIFIED', 'INCOMPLETE',
                                             'NOT_EVALUATED', 'VERIFIED_CAPTURE_ONLY'], 'NOT_BOUND')
        verdicts = {rule.get('marker', rule.get('status')): rule['verdict']
                    for rule in rules.values() if type(rule) is dict}
        _require(verdicts == {'CAPTURE_INCONSISTENT': 'REFUSE_VERIFIED', 'MISSING_NOTE': 'INCOMPLETE',
                              'EVALUATOR_MISMATCH': 'NOT_EVALUATED', 'BINDING_DISAGREEMENT': 'REFUSE',
                              _UNSUPPORTED: 'REFUSE', _UNBOUND: 'REFUSE'}, 'NOT_BOUND')
        verdicts.update(MISSING_WORKSPACE='INCOMPLETE', MISSING_MANIFEST='INCOMPLETE',
                        UNKNOWN_EVALUATOR='INCOMPLETE')
        limits = content['limits']
        for name in ('max_notes', 'max_note_bytes', 'max_total_note_bytes', 'max_capsule_bytes'):
            _require(type(limits[name]) is int and limits[name] > 0, 'NOT_BOUND')
        labels = dict(format=content['format'], capsule_version='V1', evidence_grade=grade['claimed'],
                      explicit_non_claims=grade['explicit_non_claims'], mode=scope['labels'][0],
                      label=scope['labels'][1], signed=False, published=False,
                      not_bound=scope['not_bound'])
        return _Spec(ledger, raw, labels, limits, rules['precedence'], verdicts, identity['notes_source_enum'])
    except CapsuleError:
        raise
    except _BAD_INPUT:
        raise CapsuleError('NOT_BOUND') from None


def _valid_note(ledger, path, raw):
    try:
        if path == COVERAGE:
            text = raw.decode('utf-8')
            rows = re.findall(r'^\| (CAP-\d+) \|', text, re.MULTILINE)
            return TERMS in ledger.expected_note_paths(text) and rows == [f'CAP-{i:02d}' for i in range(1, 21)]
        errors, summary = ledger.validate_note_bytes(raw, path)
        return (not errors and summary['decision_id'] == INVENTORY[path]
                and summary['provisional'] is True and bool(summary['entries']))
    except _BAD_INPUT:
        return False


def _evaluator():
    """Use the actual release manifest, including uncommitted checkout bytes.

    The checkout release builder computes its normal manifest in memory only.
    Never read code, parser paths or a release manifest from the evidence directory.
    """
    root = resources.ARCHIVE_ROOT
    pin, hashes = None, {}
    try:
        if isinstance(root, Path):
            from scripts import build_release
            # The release builder also inventories non-capsule decision notes.
            # Never follow a substituted policy link while deriving the pin.
            docs = root / 'docs'
            paths = [docs / 'CAP_COVERAGE.md', *(docs / 'decisions').glob('*.md')]
            if any(path.is_symlink() or not path.is_file() for path in paths):
                raise ValueError('unavailable release inputs')
            version, commit, files = build_release._package_entries(root)
            raw = build_release._release_manifest(version, commit, files)
        else:
            raw = (root / 'RELEASE-MANIFEST.json').read_bytes()
        manifest = strict_json.loads(raw)
        if (manifest['format'] == 'KIX_CAPITAL_RELEASE_V1' and manifest['version'] == __version__
                and type(manifest['files']) is dict and manifest['files']
                and all(type(d) is str and _SHA.fullmatch(d) for d in manifest['files'].values())):
            hashes = manifest['files']
            pin = {'kind': 'RELEASE_MANIFEST_SHA256', 'value': _sha(raw)}
    except (OSError, ImportError, RuntimeError, ValueError, KeyError, TypeError):
        pass
    return {'name': 'kix-capital', 'version': __version__, 'source_pin': pin,
            'notes_source': resources.resource_source(root), 'interface': 'OFFLINE_WORKSPACE_AUDIT/V1'}, hashes


def capsule_digest(document):
    material = dict(document)
    material.pop('capsule_digest', None)
    material['capture'] = {k: v for k, v in material['capture'].items() if k != 'volatile'}
    return _sha(canonical_bytes(material))


def _issue(code, path=None):
    return {'code': code, **({'path': path} if path else {})}


def _verdict(spec, issues):
    verdicts = {spec.verdicts.get(row['code'], 'REFUSE') for row in issues}
    verdicts.add('VERIFIED_CAPTURE_ONLY')
    return next(v for v in spec.precedence if v in verdicts)


def _status(spec, issues):
    verdict = _verdict(spec, issues)
    return {'VERIFIED_CAPTURE_ONLY': 'COMPLETE', 'REFUSE_VERIFIED': 'CAPTURE_INCONSISTENT'}.get(verdict, verdict)


def _bindings(workspace):
    """Project only recorded terms references. Never copy a journal or receipt."""
    overlay = store.overlay_section(workspace) or {}
    rows = []

    def record(path, source):
        if type(source) is not dict or 'terms_version' not in source:
            return
        binding = {k: source[k] for k in ('terms_version', 'status', 'note_sha256') if k in source}
        _require(all(type(v) is str for v in binding.values()), _UNBOUND)
        rows.append({'path': path, 'binding': binding,
                     'byte_binding': 'RECORDED' if 'note_sha256' in binding else 'NOT_BOUND'})

    for index, entry in enumerate(overlay.get('journal', [])):
        path = f'/overlay/journal/{index}/payload'
        payload = entry['payload']
        record(path, payload)
        for name in ('terms_binding', 'terms_refs', 'policy'):
            record(f'{path}/{name}', payload.get(name))
    state = overlay.get('overlay_state', {}).get('state', {})
    record('/overlay/overlay_state/state/terms_binding', state.get('terms_binding'))
    return sorted(rows, key=canonical_bytes)


def _check_terms(raw, bindings, issues):
    if raw is None:
        return
    # Only validate usability and version. Never quote, allocate or run a portfolio.
    try:
        terms = DecisionNoteTermsPolicy(_Bytes(raw))
        note_hash = _sha(raw)
        usable = ('BOUND', 'PARTIAL')
        if terms.top not in usable:
            issues.append(_issue('INVALID_NOTE', TERMS))
        for row in bindings or ():
            binding = row['binding']
            if (binding['terms_version'] != terms.version or terms.top not in usable
                    or 'status' in binding and binding['status'] not in usable
                    or 'note_sha256' in binding and binding['note_sha256'] != note_hash):
                issues.append(_issue('BINDING_DISAGREEMENT', row['path']))
    except _BAD_INPUT:
        issues.append(_issue('INVALID_NOTE', TERMS))


def _matches_manifest(workspace, manifest):
    """Check existing digest scopes and the common cut, without credentials or re-export."""
    payload = workspace['payload']
    entries = (store.overlay_section(workspace) or {}).get('journal', [])
    fmt = manifest['format']
    sections = manifest['sections']
    if (fmt != (export.FORMAT_V3 if entries else export.FORMAT)
            or set(sections) != set(export.section_ids_for(fmt))
            or manifest['content_digest'] != export.content_digest(manifest)):
        return False
    for section in sections.values():
        if set(section) != {'body', 'sha256'} or export.sha256_hex(section['body']) != section['sha256']:
            return False
    # Receipt instance IDs can differ across exports. Apply the manifest's own
    # volatile-key rule while still committing to both full original byte streams.
    if (canonical_bytes(sections['journal']['body']['entries']) != canonical_bytes(payload['journal'])
            or canonical_bytes(export.strip_volatile(sections['receipts']['body']['receipts']))
            != canonical_bytes(export.strip_volatile(payload['receipts']))
            or sections['reconciliation']['body']['state_digest'] != payload['state_digest']):
        return False
    if not entries:
        return True
    body = sections['overlay']['body']
    cached = workspace['overlay']['overlay_state']
    return (canonical_bytes(body['journal']) == canonical_bytes(entries)
            and body['overlay_state_digest'] == cached['digest']
            and canonical_bytes(body['state']) == canonical_bytes(cached['state'])
            and canonical_bytes(body['terms_binding']) == canonical_bytes(cached['state']['terms_binding']))


def _subject(workspace_raw, manifest_raw, name, issues):
    subject = dict(workspace_sha256=_sha(workspace_raw) if workspace_raw is not None else None,
                   workspace_id=None, workspace_id_reason='NOT_RECORDED',
                   manifest_format=None, manifest_sha256=None, export_digests=[])
    workspace, bindings = None, []
    if workspace_raw is None:
        issues.append(_issue('MISSING_WORKSPACE'))
    else:
        try:
            workspace = store.verify_document(strict_json.loads(workspace_raw))
            bindings = _bindings(workspace)
        except (*_BAD_INPUT, store.WorkspaceError):
            issues.append(_issue(_UNBOUND))
    if manifest_raw is None:
        subject['binding_note'] = 'MISSING_MANIFEST'
        issues.append(_issue('MISSING_MANIFEST'))
    else:
        subject['manifest_sha256'] = _sha(manifest_raw)
        subject['export_digests'] = [{'path': name, 'sha256': subject['manifest_sha256']}]
        try:
            manifest = strict_json.loads(manifest_raw)
            fmt = manifest['format']
            if fmt not in (export.FORMAT, export.FORMAT_V3):
                issues.append(_issue(_UNSUPPORTED))
            else:
                subject['manifest_format'] = fmt
                if workspace is not None and not _matches_manifest(workspace, manifest):
                    issues.append(_issue(_UNBOUND))
        except (*_BAD_INPUT, export.ExportError):
            issues.append(_issue(_UNBOUND))
    return subject, bindings


def _evidence(workspace, manifest, spec):
    workspace = Path(workspace)
    path = workspace if workspace.is_file() else workspace / store.FILE_NAME
    raw = _read(path, spec.limits['max_capsule_bytes'])
    if manifest is None:
        return raw, None, None
    path = Path(manifest)
    _require(path.name not in ('', '.', '..') and '\\' not in path.name, _UNBOUND)
    return raw, _read(path, spec.limits['max_capsule_bytes']), path.name


def _inventory():
    return {path: _resource(path) for path in sorted(INVENTORY)}


def _notes(inventory, spec):
    limits = spec.limits
    _require(len(inventory) <= limits['max_notes'], _LIMIT)
    _require(set(inventory) == set(INVENTORY), 'NOTE_INVENTORY_MISMATCH')
    total = 0
    notes = {}
    for path, resource in inventory.items():
        raw = _read(resource, limits['max_note_bytes'])
        total += len(raw or b'')
        _require(total <= limits['max_total_note_bytes'], _LIMIT)
        notes[path] = raw
    return notes


def _inputs(notes, bindings, spec, hashes, issues):
    rows, missing = [], []
    for path, raw in sorted(notes.items()):
        if raw is None:
            missing.append(dict(path=path, expected_sha256=hashes.get(path), reason='MISSING_NOTE'))
            issues.append(_issue('MISSING_NOTE', path))
            continue
        if not _valid_note(spec.ledger, path, raw):
            issues.append(_issue('INVALID_NOTE', path))
        if hashes and hashes.get(path) != _sha(raw):
            issues.append(_issue('SUBSTITUTED_NOTE', path))
        rows.append(dict(path=path, bytes_len=len(raw), note_sha256=_sha(raw), encoding='utf-8',
                         bytes_b64=base64.b64encode(raw).decode('ascii'), binding_role=INVENTORY[path]))
    _check_terms(notes.get(TERMS), bindings, issues)
    return dict(notes=rows, missing_notes=missing, terms_bindings=bindings or None,
                terms_binding_reason=None if bindings else 'NO_RECORDED_TERMS_BINDING')


def capture(workspace, manifest=None):
    """Capture without locking, writing, or retrying. The caller owns the sidecar."""
    spec = _spec()
    inventory = _inventory()
    notes = _notes(inventory, spec)
    evidence = _evidence(workspace, manifest, spec)
    evaluator, hashes = _evaluator()
    issues = []
    subject, bindings = _subject(*evidence, issues)
    inputs = _inputs(notes, bindings, spec, hashes, issues)
    if evaluator['source_pin'] is None:
        issues.append(_issue('UNKNOWN_EVALUATOR'))
    if evidence[0] is not None and not inputs['missing_notes']:
        frozen = {str(resource): notes[path] for path, resource in inventory.items()}
        with resources.offline_audit_notes(frozen, spec.ledger):
            report = audit.audit_workspace_bytes(evidence[0], workspace=store.FILE_NAME)
        if not report['ok']:
            issues.append(_issue('WORKSPACE_AUDIT_FAILED'))

    # Re-read once. Capture differences even when another refusal has priority.
    if {k: str(v) for k, v in _inventory().items()} != {k: str(v) for k, v in inventory.items()}:
        issues.append(_issue('CAPTURE_INCONSISTENT', 'inventory'))
    again = _notes(inventory, spec)
    for path in notes:
        if notes[path] != again[path] or path == DECISION and notes[path] != spec.raw:
            issues.append(_issue('CAPTURE_INCONSISTENT', path))
    if _evaluator()[0] != evaluator:
        issues.append(_issue('CAPTURE_INCONSISTENT', 'evaluator'))
    current = _evidence(workspace, manifest, spec)
    for index, path in enumerate((store.FILE_NAME, 'manifest')):
        if evidence[index] != current[index]:
            issues.append(_issue('CAPTURE_INCONSISTENT', path))
    doc = dict(spec.labels, subject=subject, policy_inputs=inputs, evaluator=evaluator,
               capture={'tool': _TOOL, 'tool_version': __version__, 'volatile': {}},
               diagnostics=sorted(issues, key=canonical_bytes), status=_status(spec, issues))
    doc['capsule_digest'] = capsule_digest(doc)
    _require(len(dump(doc)) <= spec.limits['max_capsule_bytes'], _LIMIT)
    return doc


def dump(document):
    return canonical_bytes(document) + b'\n'


def _no_number(_):
    raise CapsuleError(_INVALID)


def _decode(raw, spec):
    _require(type(raw) is bytes and len(raw) <= spec.limits['max_capsule_bytes'], _LIMIT)
    doc = json.loads(raw.decode('utf-8'), object_pairs_hook=strict_json._strict_object,
                     parse_float=_no_number, parse_constant=_no_number)
    _require(type(doc) is dict)
    for key in ('format', 'capsule_version'):
        _require(doc.get(key) == spec.labels[key], _UNSUPPORTED)
    _require(set(doc) == set(spec.labels) | {'capsule_digest', 'subject', 'policy_inputs', 'evaluator',
                                           'capture', 'diagnostics', 'status'})
    _require(canonical_bytes({k: doc[k] for k in spec.labels}) == canonical_bytes(spec.labels))
    capture = doc['capture']
    _require(set(capture) == {'tool', 'tool_version', 'volatile'} and capture['tool'] == _TOOL
             and type(capture['tool_version']) is str and type(capture['volatile']) is dict)
    _require(set(capture['volatile']) <= {'timestamp', 'host', 'local_path'}
             and all(type(v) is str for v in capture['volatile'].values()))
    return doc


def _compatible(identity, target, spec):
    _require(type(identity) is dict and set(identity) == set(target)
             and all(type(identity[k]) is str and identity[k] for k in identity if k != 'source_pin')
             and identity['notes_source'] in spec.sources)
    pin = identity['source_pin']
    if pin is None:
        return False
    _require(type(pin) is dict and set(pin) == {'kind', 'value'} and type(pin['value']) is str)
    _require(pin['kind'] == 'RELEASE_MANIFEST_SHA256' and _SHA.fullmatch(pin['value'])
             or pin['kind'] == 'SOURCE_COMMIT' and re.fullmatch('[a-f0-9]{40}', pin['value']))
    return identity == target


def _verify_notes(inputs, spec, hashes, issues):
    _require(set(inputs) == {'notes', 'missing_notes', 'terms_bindings', 'terms_binding_reason'})
    rows, missing = inputs['notes'], inputs['missing_notes']
    limits = spec.limits
    _require(type(rows) is list and type(missing) is list)
    _require(len(rows) + len(missing) <= limits['max_notes'], _LIMIT)
    paths = [row['path'] for row in rows]
    absent = [row['path'] for row in missing]
    _require(paths == sorted(paths) and absent == sorted(absent)
             and len(paths + absent) == len(INVENTORY) and set(paths + absent) == set(INVENTORY),
             'NOTE_INVENTORY_MISMATCH')
    for row in missing:
        _require(set(row) == {'path', 'expected_sha256', 'reason'} and row['reason'] == 'MISSING_NOTE')
        _require(row['expected_sha256'] is None or _SHA.fullmatch(row['expected_sha256']))
        issues.append(_issue('MISSING_NOTE', row['path']))

    total = 0
    terms = None
    for row in rows:
        path = row['path']
        _require(set(row) == {'path', 'bytes_len', 'bytes_b64', 'encoding', 'note_sha256', 'binding_role'}
                 and row['binding_role'] == INVENTORY[path] and row['encoding'] == 'utf-8'
                 and type(row['bytes_len']) is int and type(row['bytes_b64']) is str)
        encoded = row['bytes_b64']
        _require(len(encoded) <= 4 * ((limits['max_note_bytes'] + 2) // 3), _LIMIT)
        try:
            raw = base64.b64decode(encoded, validate=True)
        except ValueError:
            issues.append(_issue('INVALID_BASE64', path))
            continue
        total += len(raw)
        _require(len(raw) <= limits['max_note_bytes'] and total <= limits['max_total_note_bytes'], _LIMIT)
        if base64.b64encode(raw).decode('ascii') != encoded:
            issues.append(_issue('INVALID_BASE64', path))
        if len(raw) != row['bytes_len']:
            issues.append(_issue('NOTE_LENGTH_MISMATCH', path))
        if _sha(raw) != row['note_sha256']:
            issues.append(_issue('NOTE_HASH_MISMATCH', path))
        if hashes and hashes.get(path) != _sha(raw):
            issues.append(_issue('SUBSTITUTED_NOTE', path))
        if not _valid_note(spec.ledger, path, raw):
            issues.append(_issue('INVALID_NOTE', path))
        if path == TERMS:
            terms = raw
    return terms


def _check_subject(doc, workspace, manifest, spec, issues):
    # Never open a path supplied by a capsule. Both originals are caller inputs.
    subject = doc['subject']
    if subject['manifest_format'] not in (None, export.FORMAT, export.FORMAT_V3):
        issues.append(_issue(_UNSUPPORTED))
    expected, bindings = _subject(*_evidence(workspace, manifest, spec), issues)
    if (canonical_bytes(expected) != canonical_bytes(subject)
            or expected['manifest_sha256'] is None or expected['workspace_sha256'] is None):
        issues.append(_issue(_UNBOUND))
    inputs = doc['policy_inputs']
    if (canonical_bytes(bindings or None) != canonical_bytes(inputs['terms_bindings'])
            or inputs['terms_binding_reason'] != (None if bindings else 'NO_RECORDED_TERMS_BINDING')):
        issues.append(_issue('BINDING_DISAGREEMENT'))
    return bindings


def _check_diagnostics(doc, spec):
    # A capture-time race cannot be inferred again offline. Never upgrade any
    # diagnostic sidecar, even when all supplied originals now match.
    issues = doc['diagnostics']
    _require(type(issues) is list and issues == sorted(issues, key=canonical_bytes))
    allowed = set(spec.verdicts) | {'INVALID_NOTE', 'SUBSTITUTED_NOTE', 'WORKSPACE_AUDIT_FAILED'}
    for row in issues:
        _require(type(row) is dict and set(row) in ({'code'}, {'code', 'path'}) and row['code'] in allowed)
        if row['code'] == 'BINDING_DISAGREEMENT':
            _require(re.fullmatch(r'/overlay/[a-z0-9_/]+', row['path']))
        else:
            _require(row.get('path') in (None, *INVENTORY, 'inventory', 'evaluator', 'manifest', store.FILE_NAME))
    _require(doc['status'] == _status(spec, issues))
    return issues


def verify(raw, workspace, manifest=None):
    """Check bytes, installed parser, recorded references and evaluator separately."""
    issues = []
    compatibility = integrity = 'NOT_CHECKED'
    verdict = 'REFUSE'
    try:
        spec = _spec()
        doc = _decode(raw, spec)
        if capsule_digest(doc) != doc['capsule_digest']:
            issues.append(_issue('CAPSULE_DIGEST_MISMATCH'))
        target, hashes = _evaluator()
        matches = _compatible(doc['evaluator'], target, spec)
        compatibility = 'MATCHED' if matches else 'NOT_EVALUATED'
        if not matches:
            issues.append(_issue('EVALUATOR_MISMATCH'))
        if doc['evaluator']['source_pin'] is None:
            issues.append(_issue('UNKNOWN_EVALUATOR'))
        terms = _verify_notes(doc['policy_inputs'], spec, hashes if matches else {}, issues)
        bindings = _check_subject(doc, workspace, manifest, spec, issues)
        _check_terms(terms, bindings, issues)
        issues.extend(_check_diagnostics(doc, spec))
        integrity = 'FAILED' if any(i['code'] in {
            'CAPSULE_DIGEST_MISMATCH', 'INVALID_BASE64', 'NOTE_LENGTH_MISMATCH',
            'NOTE_HASH_MISMATCH', 'SUBSTITUTED_NOTE', _UNBOUND} for i in issues) else 'MATCHED'
        verdict = _verdict(spec, issues)
    except CapsuleError as exc:
        issues.append(_issue(str(exc)))
        integrity = 'FAILED'
    except _BAD_INPUT:
        issues.append(_issue(_INVALID))
        integrity = 'FAILED'
    unique = {canonical_bytes(row): row for row in issues}
    return {'label': 'SIMULATED', 'ok': verdict == 'VERIFIED_CAPTURE_ONLY', 'verdict': verdict,
            'integrity': integrity, 'compatibility': compatibility, 'policy_evaluated': False,
            'diagnostics': [unique[k] for k in sorted(unique)]}


def verify_file(path, workspace, manifest=None):
    raw = _read(Path(path), _spec().limits['max_capsule_bytes'])
    _require(raw is not None, 'CAPSULE_UNREADABLE')
    return verify(raw, workspace, manifest)
