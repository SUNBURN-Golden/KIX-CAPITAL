"""Capture-time SIMULATED evidence. No historical execution or service overrides."""
import base64
import copy
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from capital import audit, export, overlay, policy_capsule as capsule, resources, store
from capital.service import CapitalService
from capital.terms import DecisionNoteTermsPolicy
from scripts import policy_capsule as cli
from test_overlay import draw_book, tick


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def codes(result):
    return {row['code'] for row in result['diagnostics']}


def seal(doc):
    material = copy.deepcopy(doc)
    material.pop('capsule_digest')
    material['capture'].pop('volatile')
    doc['capsule_digest'] = sha(json.dumps(material, sort_keys=True, ensure_ascii=True,
                                           separators=(',', ':')).encode())
    return capsule.dump(doc)


def replace_note(doc, path, raw):
    row = next(r for r in doc['policy_inputs']['notes'] if r['path'] == path)
    row.update(bytes_b64=base64.b64encode(raw).decode(), note_sha256=sha(raw), bytes_len=len(raw))


class PolicyCapsuleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / 'book'
        self.workspace.mkdir()
        self.source = self.workspace / 'workspace.json'
        self.manifest = self.root / 'manifest.json'
        self.out = self.root / 'book.policy-capsule.json'
        self.service = CapitalService()
        draw_book(self.service)
        self.save_cut()

    def save_cut(self):
        document = self.service.storage.load()
        document['overlay'] = overlay.build_section(self.service.overlay_entries)
        self.source.write_bytes(json.dumps(document, indent=1).encode() + b'\r\n')
        restored = CapitalService(store.InMemoryStorage.from_envelope(document))
        manifest = restored.export_manifest()
        self.assertEqual(manifest['status'], 'COMPLETE')
        self.manifest.write_bytes(store.canonical_bytes(manifest) + b'\n')

    def capture(self):
        return capsule.capture(self.workspace, self.manifest)

    def verify(self, raw):
        return capsule.verify(raw, self.workspace, self.manifest)

    def extend(self):
        self.service.overlay_command({'op': 'extend_maturity', 'instance_id': self.service.instance_id,
                                      'operation_id': 'extend', 'at_sim_day': 0, 'advance_ref': 'sim-a',
                                      'extension_days': 1, 'approvals': [{'approver_label': 'human'}]})

    def test_original_bytes_no_source_writes_exact_inventory_and_independent_digest(self):
        source, manifest = self.source.read_bytes(), self.manifest.read_bytes()
        with patch.object(audit, 'audit_workspace_bytes', wraps=audit.audit_workspace_bytes) as reader:
            doc = self.capture()
            reader.assert_called_once_with(source, workspace='workspace.json')
        self.assertEqual(doc['status'], 'COMPLETE')
        self.assertEqual(doc['evidence_grade'], 'CAPTURE_TIME_POLICY_EVIDENCE')
        self.assertFalse(any(doc['explicit_non_claims'].values()))
        self.assertFalse(doc['signed'] or doc['published'])
        self.assertEqual(doc['subject']['workspace_sha256'], sha(source))
        self.assertIsNone(doc['subject']['workspace_id'])
        self.assertEqual(doc['subject']['manifest_sha256'], sha(manifest))
        self.assertEqual(doc['subject']['export_digests'], [{'path': 'manifest.json', 'sha256': sha(manifest)}])
        self.assertEqual(doc['subject']['manifest_format'], 'KIX_CAPITAL_EXPORT_MANIFEST_V2')
        inputs = doc['policy_inputs']
        self.assertIsNone(inputs['terms_bindings'])
        self.assertTrue(inputs['terms_binding_reason'])
        self.assertEqual([r['path'] for r in inputs['notes']], sorted(capsule.INVENTORY))
        self.assertIn('docs/CAP_COVERAGE.md', capsule.INVENTORY)
        for row in inputs['notes']:
            raw = (cli.ROOT / row['path']).read_bytes()
            self.assertEqual(base64.b64decode(row['bytes_b64'], validate=True), raw)
            self.assertEqual((row['bytes_len'], row['note_sha256']), (len(raw), sha(raw)))
        raw = capsule.dump(doc)
        self.assertEqual(sha(raw), sha(seal(doc)))
        self.assertEqual(sha(raw), sha(capsule.dump(self.capture())))
        with patch.object(audit, 'audit_workspace_bytes', side_effect=AssertionError), \
                patch.object(DecisionNoteTermsPolicy, 'portfolio', side_effect=AssertionError):
            report = self.verify(raw)
        self.assertEqual(report['verdict'], 'VERIFIED_CAPTURE_ONLY')
        self.assertFalse(report['policy_evaluated'])
        self.assertEqual((self.source.read_bytes(), self.manifest.read_bytes()), (source, manifest))
        self.assertEqual(list(self.workspace.iterdir()), [self.source])
        doc['capture']['volatile'] = {'host': 'sim-node'}
        self.assertTrue(self.verify(capsule.dump(doc))['ok'])
        doc['capture']['tool_version'] = 'different'
        self.assertIn('CAPSULE_DIGEST_MISMATCH', codes(self.verify(capsule.dump(doc))))

    def test_v3_recorded_hash_and_version_only_bindings_and_missing_hash(self):
        self.extend()
        tick(self.service, 'tick', 0, 1)
        self.save_cut()
        doc = self.capture()
        self.assertEqual(doc['subject']['manifest_format'], 'KIX_CAPITAL_EXPORT_MANIFEST_V3')
        rows = doc['policy_inputs']['terms_bindings']
        self.assertEqual(rows, sorted(rows, key=store.canonical_bytes))
        self.assertEqual({r['byte_binding'] for r in rows}, {'RECORDED', 'NOT_BOUND'})
        self.assertTrue(self.verify(capsule.dump(doc))['ok'])
        rows.pop()
        self.assertIn('BINDING_DISAGREEMENT', codes(self.verify(seal(doc))))
        self.service.overlay_entries[0]['payload']['terms_refs']['note_sha256'] = 'a' * 64
        self.save_cut()
        doc = self.capture()
        self.assertEqual(doc['status'], 'REFUSE')
        self.assertEqual(codes(doc), {'BINDING_DISAGREEMENT'})
        self.assertEqual(next(r['binding']['note_sha256'] for r in doc['policy_inputs']['terms_bindings']
                              if r['byte_binding'] == 'RECORDED'), 'a' * 64)
        self.assertEqual(self.verify(capsule.dump(doc))['verdict'], 'REFUSE')

    def test_recorded_status_or_version_disagreement_and_partial_compatibility(self):
        tick(self.service, 'tick', 0, 1)
        entry = self.service.overlay_entries[0]
        self.assertEqual(entry['kind'], overlay.KIND_TERMS)
        entry['payload']['status'] = 'PARTIAL'
        self.save_cut()
        self.assertEqual(self.capture()['status'], 'COMPLETE')
        entry['payload']['status'] = 'NOT_BOUND'
        self.save_cut()
        self.assertIn('BINDING_DISAGREEMENT', codes(self.capture()))
        entry['payload']['status'] = 'BOUND'
        for item in self.service.overlay_entries:
            if 'terms_version' in item['payload']:
                item['payload']['terms_version'] = 'OLD-VERSION'
        self.save_cut()
        self.assertIn('BINDING_DISAGREEMENT', codes(self.capture()))

    def test_resealed_v3_manifest_cannot_substitute_a_terms_binding(self):
        tick(self.service, 'tick', 0, 1)
        self.save_cut()
        original = capsule.dump(self.capture())
        manifest = json.loads(self.manifest.read_bytes())
        section = manifest['sections']['overlay']
        section['body']['terms_binding']['terms_version'] = 'OTHER'
        section['sha256'] = export.sha256_hex(section['body'])
        manifest['content_digest'] = export.content_digest(manifest)
        self.manifest.write_bytes(store.canonical_bytes(manifest))
        self.assertIn('WORKSPACE_UNBOUND', codes(self.capture()))
        self.assertIn('WORKSPACE_UNBOUND', codes(self.verify(original)))

    def test_unknown_evaluator_is_incomplete_and_mismatch_is_separate_from_integrity(self):
        doc = self.capture()
        doc['evaluator']['version'] = 'archived'
        result = self.verify(seal(doc))
        self.assertEqual((result['integrity'], result['compatibility'], result['verdict']),
                         ('MATCHED', 'NOT_EVALUATED', 'NOT_EVALUATED'))
        self.assertIn('EVALUATOR_MISMATCH', codes(result))
        doc['policy_inputs']['notes'][0]['note_sha256'] = '0' * 64
        result = self.verify(capsule.dump(doc))
        self.assertEqual((result['integrity'], result['verdict']), ('FAILED', 'REFUSE'))
        self.assertTrue({'EVALUATOR_MISMATCH', 'NOTE_HASH_MISMATCH', 'CAPSULE_DIGEST_MISMATCH'} <= codes(result))
        target, hashes = capsule._evaluator()
        with patch.object(capsule, '_evaluator', return_value=(dict(target, source_pin=None), hashes)):
            doc = self.capture()
        self.assertEqual(doc['status'], 'INCOMPLETE')
        self.assertIn('UNKNOWN_EVALUATOR', codes(doc))
        self.assertFalse(self.verify(capsule.dump(doc))['ok'])

    def test_absent_manifest_legacy_and_changed_external_commitments(self):
        legacy = json.loads(self.source.read_bytes())
        del legacy['overlay'], legacy['envelope_version']
        self.source.write_bytes(store.canonical_bytes(legacy))
        self.assertEqual(self.capture()['status'], 'COMPLETE')
        doc = capsule.capture(self.workspace)
        self.assertEqual(doc['status'], 'INCOMPLETE')
        self.assertIsNone(doc['subject']['manifest_sha256'])
        self.assertIsNone(doc['subject']['manifest_format'])
        self.assertIn('WORKSPACE_UNBOUND', codes(capsule.verify(capsule.dump(doc), self.workspace)))
        raw = capsule.dump(self.capture())
        self.manifest.write_bytes(self.manifest.read_bytes() + b' ')
        self.assertIn('WORKSPACE_UNBOUND', codes(self.verify(raw)))
        raw = capsule.dump(self.capture())
        self.source.write_bytes(self.source.read_bytes() + b' ')
        self.assertIn('WORKSPACE_UNBOUND', codes(self.verify(raw)))
        self.manifest.write_bytes((cli.VECTORS / 'manifest/unsigned.json').read_bytes())
        self.assertIn('WORKSPACE_UNBOUND', codes(self.capture()))
        self.manifest.write_bytes(b'{"format":"OTHER"}')
        self.assertIn('UNSUPPORTED_CAPSULE_VERSION', codes(self.capture()))

    def test_logically_bad_workspace_cannot_pass_by_resealing_checksums(self):
        self.source.write_bytes((cli.VECTORS / 'workspace/stale-digest.json').read_bytes())
        doc = self.capture()
        self.assertEqual(doc['status'], 'REFUSE')
        self.assertIn('WORKSPACE_AUDIT_FAILED', codes(doc))

    def test_absent_invalid_and_substituted_note_capture(self):
        path = capsule.TERMS
        resource = capsule._resource(path)
        original = capsule._read
        for raw, expected in [(None, 'MISSING_NOTE'), (b'', 'INVALID_NOTE'), (b'\xff', 'INVALID_NOTE'),
                              (capsule._resource(capsule.DECISION).read_bytes(), 'INVALID_NOTE'),
                              (resource.read_bytes() + b' ', 'SUBSTITUTED_NOTE')]:
            def read(file, limit):
                return raw if file == resource else original(file, limit)
            with self.subTest(expected=expected), patch.object(capsule, '_read', side_effect=read):
                doc = self.capture()
                self.assertNotEqual(doc['status'], 'COMPLETE')
                self.assertIn(expected, codes(doc))
                if raw is None:
                    self.assertEqual(doc['status'], 'INCOMPLETE')
                    missing, = doc['policy_inputs']['missing_notes']
                    self.assertEqual(missing['path'], path)
                    self.assertNotIn(path, [r['path'] for r in doc['policy_inputs']['notes']])
                self.assertFalse(self.verify(capsule.dump(doc))['ok'])

    def test_change_during_audit_no_retry_and_precedence(self):
        self.extend()
        self.service.overlay_entries[0]['payload']['terms_refs']['note_sha256'] = 'f' * 64
        self.save_cut()
        original = audit.audit_workspace_bytes
        read = capsule._read
        changed = False

        def audit_and_change(raw, **kwargs):
            nonlocal changed
            changed = True
            result = original(raw, **kwargs)
            self.source.write_bytes(raw + b' ')
            self.manifest.write_bytes(self.manifest.read_bytes() + b' ')
            return result

        def reread(resource, limit):
            raw = read(resource, limit)
            return raw + b' ' if changed and resource == capsule._resource(capsule.TERMS) else raw

        with patch.object(capsule, '_read', side_effect=reread), \
                patch.object(audit, 'audit_workspace_bytes', side_effect=audit_and_change) as runner:
            doc = self.capture()
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(doc['status'], 'REFUSE')
        self.assertIn('BINDING_DISAGREEMENT', codes(doc))
        self.assertEqual({r['path'] for r in doc['diagnostics'] if r['code'] == 'CAPTURE_INCONSISTENT'},
                         {capsule.TERMS, 'workspace.json', 'manifest'})

    def test_audit_consumers_read_only_frozen_notes_and_normal_readers_resume(self):
        original = audit.audit_workspace_bytes
        disk_read = Path.read_bytes
        terms = capsule._resource(capsule.TERMS)
        expected = sha(terms.read_bytes())
        reads = []

        def observe(path):
            if path.suffix == '.md':
                reads.append(path)
            return disk_read(path)

        def check_snapshot(raw, **kwargs):
            with patch.object(Path, 'read_bytes', observe):
                self.assertEqual(DecisionNoteTermsPolicy().note['note_sha256'], expected)
                report = original(raw, **kwargs)
                self.assertEqual(reads, [])
                return report

        with patch.object(audit, 'audit_workspace_bytes', side_effect=check_snapshot):
            self.assertEqual(self.capture()['status'], 'COMPLETE')
        with patch.object(Path, 'read_bytes', observe):
            self.assertEqual(resources.read_note(terms)['note_sha256'], expected)
            self.assertEqual(reads, [terms])

    def test_inventory_change_refuses_verified_even_if_restored(self):
        inventory = capsule._inventory()
        changed = dict(inventory)
        changed.pop(capsule.TERMS)
        with patch.object(capsule, '_inventory', side_effect=[inventory, changed]):
            doc = self.capture()
        self.assertEqual(doc['status'], 'CAPTURE_INCONSISTENT')
        self.assertEqual(self.verify(capsule.dump(doc))['verdict'], 'REFUSE_VERIFIED')

    def test_untrusted_markdown_and_parser_are_never_executed(self):
        sentinel = self.root / 'executed'
        program = f'from pathlib import Path\nPath({str(sentinel)!r}).touch()\n'.encode()
        (self.root / 'scripts').mkdir()
        (self.root / 'scripts/decision_ledger.py').write_bytes(program)
        doc = self.capture()
        doc['evaluator']['version'] = 'another'
        data = capsule._resource(capsule.TERMS).read_bytes() + b'\n```python\n' + program + b'```\n'
        replace_note(doc, capsule.TERMS, data)
        with patch.object(resources, 'load_ledger', wraps=resources.load_ledger) as loader:
            self.assertEqual(self.verify(seal(doc))['verdict'], 'NOT_EVALUATED')
            self.assertTrue(all(not call.args and not call.kwargs for call in loader.call_args_list))
        replace_note(doc, capsule.TERMS, data + b'```capital-decision-v1\n{}\n```\n')
        self.assertIn('INVALID_NOTE', codes(self.verify(seal(doc))))
        doc['policy_inputs']['notes'][0]['path'] = 'scripts/decision_ledger.py'
        self.assertIn('NOTE_INVENTORY_MISMATCH', codes(self.verify(seal(doc))))
        self.assertFalse(sentinel.exists())

    def test_forged_but_rehashed_archive_shape_and_policy_rejected(self):
        doc = self.capture()
        mutated = copy.deepcopy(doc)
        replace_note(mutated, capsule.TERMS, capsule._resource(capsule.TERMS).read_bytes() + b' ')
        self.assertIn('SUBSTITUTED_NOTE', codes(self.verify(seal(mutated))))
        for mutate in [
            lambda d: d.update(capsule_version='V2'), lambda d: d.update(signed=0),
            lambda d: d['explicit_non_claims'].update(ORIGINAL_DRAW_TIME_PROVENANCE=True),
            lambda d: d['subject'].update(workspace_id='invented'),
            lambda d: d['subject']['export_digests'][0].update(path='../../manifest.json'),
            lambda d: d['subject']['export_digests'][0].update(sha256='a' * 64),
            lambda d: d['policy_inputs']['notes'].reverse(),
            lambda d: d['policy_inputs']['notes'].pop(),
            lambda d: d['policy_inputs']['notes'][0].update(path=d['policy_inputs']['notes'][1]['path']),
            lambda d: d['policy_inputs']['notes'][0].update(bytes_b64='!!!!'),
            lambda d: d['policy_inputs']['notes'][0].update(bytes_len=True),
            lambda d: d['policy_inputs']['notes'][0].update(path='/absolute.md'),
            lambda d: d['policy_inputs']['notes'][0].update(path='../outside.md'),
            lambda d: d['policy_inputs']['notes'][0].update(encoding='utf-16'),
            lambda d: d['policy_inputs']['notes'][0].update(binding_role='other'),
            lambda d: d['capture'].update(parser='scripts/decision_ledger.py'),
        ]:
            with self.subTest(line=mutate.__code__.co_firstlineno):
                changed = copy.deepcopy(doc)
                mutate(changed)
                self.assertEqual(self.verify(seal(changed))['verdict'], 'REFUSE')
        for bad in (b'{"x":0,"x":1}', b'{"n":0.5}', b'{"n":NaN}', b'\xff', b'[1]', b'null'):
            self.assertIn('INVALID_CAPSULE', codes(self.verify(bad)))

    def test_every_bound_on_both_paths_without_large_fixtures(self):
        raw = capsule.dump(self.capture())
        spec = capsule._spec()
        for key in spec.limits:
            with self.subTest(key=key), patch.object(capsule, '_spec', return_value=spec), \
                    patch.dict(spec.limits, {key: 1}):
                with self.assertRaisesRegex(capsule.CapsuleError, 'CAPSULE_LIMIT_EXCEEDED'):
                    self.capture()
                self.assertIn('CAPSULE_LIMIT_EXCEEDED', codes(self.verify(raw)))

    def test_cli_no_key_session_log_or_workspace_writes_and_no_clobber(self):
        private = b'PRIVATE-SYNTHETIC-MARKER'
        for name in ('export-dev.key', 'sessions.json', 'events.jsonl', 'workspace.json.lock'):
            (self.workspace / name).write_bytes(private)
        before = {p.name: p.read_bytes() for p in self.workspace.iterdir()}
        args = ['--workspace', str(self.workspace), '--manifest', str(self.manifest)]
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli.main(['capture', *args, '--out', str(self.out)]), 0)
            self.assertEqual(cli.main(['verify', *args, '--capsule', str(self.out)]), 0)
            data = self.out.read_bytes()
            for path in (self.out, self.manifest, self.source, self.workspace / 'new.json'):
                self.assertEqual(cli.main(['capture', *args, '--out', str(path)]), 1)
        self.assertEqual(self.out.read_bytes(), data)
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.assertEqual({p.name: p.read_bytes() for p in self.workspace.iterdir()}, before)
        self.assertNotIn(private, data + output.getvalue().encode())
        self.assertNotIn(str(self.root).encode(), data)
        self.assertNotIn(b'"receipts"', data)
        self.assertNotIn(b'"journal"', data)
        for row in json.loads(data)['policy_inputs']['notes']:
            self.assertNotIn(private, base64.b64decode(row['bytes_b64']))

    def test_read_only_check_catches_drift(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['--check']), 0)
            self.out.write_bytes(b'{}')
            with patch.object(cli, 'VECTOR', self.out):
                self.assertEqual(cli.main(['--check']), 1)
            self.assertEqual(self.out.read_bytes(), b'{}')
