#!/usr/bin/env python3
"""Capture or verify a SIMULATED policy sidecar offline, or check the synthetic vectors."""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))

from capital import policy_capsule as capsule
from capital.store import canonical_bytes

VECTORS = ROOT / 'tests' / 'vectors'
VECTOR = VECTORS / 'policy_capsule.json'


def vectors():
    """Exercise the existing V2 fixtures in memory. Store only compact witnesses."""
    workspace = VECTORS / 'workspace' / 'clean.json'
    manifest = VECTORS / 'manifest' / 'unsigned.json'
    doc = capsule.capture(workspace, manifest)
    if doc['status'] != 'COMPLETE' or doc != capsule.capture(workspace, manifest):
        raise capsule.CapsuleError('VECTOR_CAPTURE_FAILED')

    def check(name, document, source=manifest):
        report = capsule.verify(capsule.dump(document), workspace, source)
        return dict(case=name, verdict=report['verdict'], integrity=report['integrity'],
                    compatibility=report['compatibility'], codes=[i['code'] for i in report['diagnostics']])

    rows = [check('clean', doc), check('missing-manifest', doc, None),
            check('digest', dict(doc, capsule_digest='0' * 64))]
    for field in ('version', 'bytes_len', 'note_sha256'):
        changed = dict(doc)
        if field == 'version':
            changed['evaluator'] = dict(doc['evaluator'], version='other')
        else:
            notes = list(doc['policy_inputs']['notes'])
            notes[0] = dict(notes[0], **{field: 0 if field == 'bytes_len' else '0' * 64})
            changed['policy_inputs'] = dict(doc['policy_inputs'], notes=notes)
        changed['capsule_digest'] = capsule.capsule_digest(changed)
        rows.append(check(field, changed))
    return {'label': 'SIMULATED', 'format': doc['format'], 'subject': doc['subject'],
            'policy_inputs_sha256': hashlib.sha256(canonical_bytes(doc['policy_inputs'])).hexdigest(),
            'cases': rows}


def capture_file(workspace, manifest, out):
    """Require a fresh, private file outside the source workspace."""
    source = workspace.resolve()
    if workspace.is_file():
        source = source.parent
    destination = out.resolve()
    if destination.is_relative_to(source) or (manifest and destination == manifest.resolve()):
        raise capsule.CapsuleError('UNSAFE_OUTPUT')
    doc = capsule.capture(workspace, manifest)
    with open(out, 'xb', opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(capsule.dump(doc))
    return {key: doc[key] for key in ('label', 'status', 'capsule_digest', 'diagnostics')}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='check pinned synthetic vectors read-only')
    commands = parser.add_subparsers(dest='command')
    for name in ('capture', 'verify'):
        sub = commands.add_parser(name)
        sub.add_argument('--workspace', required=True, type=Path, help='workspace directory or envelope file')
        sub.add_argument('--manifest', type=Path, help='existing export manifest (required for a bound result)')
        if name == 'capture':
            sub.add_argument('--out', '--output', required=True, type=Path, help='new <workspace>.policy-capsule.json')
        else:
            sub.add_argument('--capsule', required=True, type=Path)
    args = parser.parse_args(argv)
    if args.check == bool(args.command):
        parser.error('select exactly one of capture, verify or --check')
    try:
        if args.check:
            if capsule.dump(vectors()) != VECTOR.read_bytes():
                raise capsule.CapsuleError('VECTOR_DRIFT')
            result = {'label': 'SIMULATED', 'ok': True, 'vectors': VECTOR.name}
        elif args.command == 'capture':
            result = capture_file(args.workspace, args.manifest, args.out)
        else:
            result = capsule.verify_file(args.capsule, args.workspace, args.manifest)
    except (OSError, capsule.CapsuleError) as exc:
        reason = str(exc) if isinstance(exc, capsule.CapsuleError) else 'FILE_ERROR'
        result = {'label': 'SIMULATED', 'ok': False, 'verdict': 'REFUSE', 'diagnostics': [{'code': reason}]}
        if args.command == 'verify':
            result.update(integrity='FAILED', compatibility='NOT_CHECKED', policy_evaluated=False)
    print(canonical_bytes(result).decode('ascii'))
    return 0 if result.get('ok', result.get('status') == 'COMPLETE') else 1


if __name__ == '__main__':
    raise SystemExit(main())
