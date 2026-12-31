"""Acceptance ladder evidence, missing stages, and an injected failure."""
import importlib.util
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location('acceptance', ROOT / 'scripts' / 'acceptance.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


acceptance = _load()


def _ok_stage(stage_id, passed=2):
    script = f'print("Ran {passed} tests in 0.001s\\n\\nOK")'
    return {
        'id': stage_id,
        'timeout': 20,
        'commands': [[sys.executable, '-c', script]],
    }


class AcceptanceTests(unittest.TestCase):
    def test_default_plan_lists_the_required_stages(self):
        plan = acceptance.build_plan(ROOT)
        self.assertEqual([stage['id'] for stage in plan], list(acceptance.REQUIRED_STAGES))
        commands = {stage['id']: stage['commands'] for stage in plan}
        self.assertEqual(commands['unit'][0][1:5], ['-m', 'unittest', 'discover', '-s'])
        self.assertEqual(commands['unit'][0][5], 'tests')
        self.assertEqual(commands['unit'][2][1:],
                         ['scripts/finance_properties.py', '--seeds', '200', '--check'])
        self.assertEqual(commands['storage-conformance'][0][1:], [
            '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_storage_conformance.py', '-v',
        ])
        self.assertEqual(commands['storage-conformance'][1][1:], [
            '-m', 'unittest', 'tests.test_crash_replay', '-v',
        ])
        self.assertIn('test_mock_credit.py', commands['pinned-vendor'][0])
        self.assertEqual(
            commands['upstream-claims'][0][1:],
            ['scripts/upstream_claims_check.py', '--execute'],
        )
        self.assertEqual(len(commands['upstream-claims']), 7)
        self.assertEqual(commands['upstream-claims'][3][1:],
                         ['scripts/ce1_claims_check.py', '--execute'])
        self.assertEqual(commands['upstream-claims'][4][1:],
                         ['scripts/adapter_identity_claims_check.py', '--execute'])
        self.assertEqual(commands['upstream-claims'][5][1:],
                         ['scripts/lifecycle_claims_check.py', '--execute'])
        self.assertEqual(commands['upstream-claims'][6][1:],
                         ['scripts/readiness_claims_check.py', '--execute'])
        self.assertEqual(commands['node-check'][0][1:], ['--check', 'capital/static/app.js'])
        self.assertEqual(commands['browser'][0], ['npm', 'run', 'test:browser'])
        self.assertEqual(commands['packaged-smoke'][0][1:], ['scripts/build_release.py', '--out', 'build/acceptance-dist'])
        self.assertEqual(commands['seeded-demo'][0][1:], ['scripts/seed_demo.py'])
        self.assertEqual(commands['integrated-journeys'][0][1:], ['scripts/sim_journeys.py', '--check'])
        self.assertEqual(plan[-1]['id'], 'integrated-journeys')
        self.assertEqual(plan[-1]['kind'], 'integrated-journeys')
        self.assertEqual(len(plan), 9)
        workflow = (ROOT / '.github' / 'workflows' / 'verify.yml').read_text(encoding='utf-8')
        self.assertIn('python3 scripts/acceptance.py', workflow)
        self.assertIn('acceptance-evidence', workflow)
        self.assertIn('build/', (ROOT / '.gitignore').read_text(encoding='utf-8'))
        spec = (ROOT / 'tests' / 'browser' / 'acceptance-views.spec.cjs').read_text(encoding='utf-8')
        for name in (
            'portfolio', 'case', 'projection', 'statement', 'reconciliation',
            'readiness', 'role-organizer', 'role-auditor', 'role-observer',
        ):
            self.assertIn(name, spec)
        self.assertIn('375', spec)
        self.assertIn('console', spec)

    def test_lifecycle_failure_propagates_and_counts_are_aggregated(self):
        stage = next(s for s in acceptance.build_plan() if s['id'] == 'upstream-claims')
        replies = [(0, 'CLAIM_CONFORMANCE passed=2 total=2 failed=0', '')] * 3
        replies += [(0, 'CLAIM_CONFORMANCE passed=49 total=49 failed=0', '')]
        replies += [(0, 'CLAIM_CONFORMANCE passed=30 total=30 failed=0', '')]
        replies += [(1, 'CLAIM_CONFORMANCE passed=11 total=12 failed=1', '')]
        with patch.object(acceptance, 'run_argv', side_effect=replies) as run:
            records, code = acceptance._run_stage(stage, ROOT)
        self.assertEqual(run.call_args_list[-1].args[0][1:],
                         ['scripts/lifecycle_claims_check.py', '--execute'])
        self.assertEqual(code, 1)
        self.assertEqual(acceptance._merge_counts(records), {'ran': 97, 'passed': 96, 'failed': 1})
        body = {'test_count': acceptance._merge_counts(records), 'exit_code': code}
        acceptance._annotate_upstream(stage, body)
        self.assertEqual(body['status'], 'failed')
        self.assertEqual(body['label'], 'CLAIM_CONFORMANCE')

    def test_injected_failing_stage_writes_evidence_and_exits_nonzero(self):
        plan = acceptance.inject_failure([_ok_stage(stage_id) for stage_id in acceptance.REQUIRED_STAGES], 'node-check')
        node = next(stage for stage in plan if stage['id'] == 'node-check')
        self.assertTrue(node['injected'])
        self.assertEqual(node['commands'], [[sys.executable, '-c', 'import sys; sys.exit(1)']])
        unit = next(stage for stage in plan if stage['id'] == 'unit')
        self.assertNotIn('injected', unit)
        with tempfile.TemporaryDirectory() as tmp:
            evidence = Path(tmp) / 'acceptance-evidence.json'
            code = acceptance.execute_plan(
                plan, root=ROOT, evidence_path=evidence, required=acceptance.REQUIRED_STAGES)
            self.assertEqual(code, 1)
            data = json.loads(evidence.read_text(encoding='utf-8'))
        self.assertFalse(data['ok'])
        self.assertEqual(data['label'], 'SIMULATED')
        self.assertFalse(data['funds_executed'])
        self.assertEqual(data['head_sha'], acceptance.head_sha(ROOT)[0])
        self.assertTrue(data['vendor_hashes']['verified'])
        self.assertEqual(data['vendor_hashes']['commit'], '8ba7f6c36373ac0ec49246f51f7471c164ac3a28')
        self.assertEqual(data['golden_digests']['status'], 'recorded')
        self.assertEqual(len(data['golden_digests']['state_digest']), 64)
        self.assertEqual(len(data['golden_digests']['content_digest']), 64)
        self.assertIn('debit', data['golden_digests']['projection_totals'])
        self.assertIn('python', data['tool_versions'])
        failed = next(stage for stage in data['stages'] if stage['id'] == 'node-check')
        self.assertEqual(failed['status'], 'failed')
        self.assertEqual(failed['exit_code'], 1)
        self.assertEqual(failed['commands'][0]['exit_code'], 1)
        self.assertTrue(failed['injected'])
        passed = next(stage for stage in data['stages'] if stage['id'] == 'unit')
        self.assertEqual(passed['status'], 'passed')
        self.assertEqual(passed['exit_code'], 0)
        self.assertEqual(passed['test_count']['passed'], 2)

    def test_unit_timeout_still_fails_and_stops_followup_commands(self):
        stage = next(s for s in acceptance.build_plan(ROOT) if s['id'] == 'unit')
        stage['timeout'] = 0.1
        stage['commands'] = [
            [sys.executable, '-c', 'import time; print("seed demo ok SIMULATED", flush=True); time.sleep(60)'],
            [sys.executable, '-c', 'print("must not run after timeout")'],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            evidence = Path(tmp) / 'acceptance-evidence.json'
            code = acceptance.execute_plan(
                [stage], root=ROOT, evidence_path=evidence, required=('unit',))
            data = json.loads(evidence.read_text(encoding='utf-8'))
        self.assertEqual(code, 1)
        self.assertFalse(data['ok'])
        unit = data['stages'][0]
        self.assertEqual(unit['status'], 'failed')
        self.assertEqual(unit['exit_code'], 124)
        self.assertEqual(len(unit['commands']), 1)
        self.assertIsNone(unit['test_count'])
        self.assertIsNone(unit['commands'][0]['test_count'])
        self.assertIn('stage timed out', unit['commands'][0]['output_tail'])

    def test_missing_stage_is_unrun_and_fails(self):
        plan = [_ok_stage(stage_id) for stage_id in acceptance.REQUIRED_STAGES if stage_id != 'browser']
        with tempfile.TemporaryDirectory() as tmp:
            evidence = Path(tmp) / 'acceptance-evidence.json'
            code = acceptance.execute_plan(
                plan, root=ROOT, evidence_path=evidence, required=acceptance.REQUIRED_STAGES)
            self.assertEqual(code, 1)
            data = json.loads(evidence.read_text(encoding='utf-8'))
        browser = next(stage for stage in data['stages'] if stage['id'] == 'browser')
        self.assertEqual(browser['status'], 'unrun')
        self.assertIsNone(browser['exit_code'])
        self.assertEqual(browser['commands'], [])
        self.assertFalse(data['ok'])

    def test_seed_and_smoke_lines_count_as_checks(self):
        seed = acceptance.parse_test_count('seed demo ok SIMULATED state_digest=abc\n')
        self.assertEqual(seed, {'ran': 1, 'passed': 1, 'failed': 0})
        smoke = acceptance.parse_test_count('smoke ok: version-flag, state-version\n')
        self.assertEqual(smoke, {'ran': 2, 'passed': 2, 'failed': 0})
        mixed = acceptance.parse_test_count('seed demo ok SIMULATED\nRan 4 tests in 0.1s\n\nOK\n')
        self.assertEqual(mixed, {'ran': 4, 'passed': 4, 'failed': 0})
        claims = acceptance.parse_test_count('CLAIM_CONFORMANCE passed=87 total=87 failed=0\n')
        self.assertEqual(claims, {'ran': 87, 'passed': 87, 'failed': 0})

    def test_skipped_tests_are_never_counted_as_passes(self):
        summary = ('smoke ok: fixture\nCLAIM_CONFORMANCE passed=2 total=3 failed=0 documented_divergences=1\n'
                   'Ran 5 tests in 0.1s\n')
        ok = acceptance.parse_test_count(summary + 'OK (skipped=2)')
        failed = acceptance.parse_test_count(summary + 'FAILED (errors=1, skipped=1)')
        self.assertEqual(ok, {'ran': 5, 'passed': 3, 'failed': 0, 'skipped': 2})
        self.assertEqual(acceptance._merge_counts([{'test_count': ok}, {'test_count': failed}]),
                         {'ran': 10, 'passed': 6, 'failed': 1, 'skipped': 3})

    def test_expected_failures_count_separately_even_alongside_real_failures(self):
        ok = acceptance.parse_test_count('Ran 1 test in 0.1s\nOK (expected failures=1)')
        self.assertEqual(ok, {'ran': 1, 'passed': 0, 'failed': 0, 'expected_failures': 1})
        mixed = acceptance.parse_test_count(
            'Ran 9 tests in 0.1s\n'
            'FAILED (failures=2, errors=1, skipped=1, expected failures=3, unexpected successes=1)')
        self.assertEqual(mixed, {'ran': 9, 'passed': 1, 'failed': 4, 'skipped': 1, 'expected_failures': 3})
        self.assertEqual(acceptance._merge_counts([{'test_count': ok}, {'test_count': mixed}]),
                         {'ran': 10, 'passed': 1, 'failed': 4, 'skipped': 1, 'expected_failures': 4})
        self.assertEqual(acceptance.parse_test_count(
            'Ran 1 test\nOK (expected failures=1)\nRan 2 tests\nOK'),
            {'ran': 2, 'passed': 2, 'failed': 0})

    def test_journey_line_counts_as_nine_checks_and_the_summary_is_parsed(self):
        line = (
            'sim journeys ok SIMULATED T03-sim steps=22 T04-sim steps=38 T05-sim steps=35 T06-sim steps=33 '
            'N1-sim steps=16 N2-sim steps=18 N3-sim steps=34 N4-sim steps=43 N5-sim steps=105\n'
        )
        self.assertEqual(acceptance.parse_test_count(line), {'ran': 9, 'passed': 9, 'failed': 0})
        with_cure = line.rstrip() + ' C1-sim steps=48\n'
        self.assertEqual(acceptance.parse_test_count(with_cure), {'ran': 10, 'passed': 10, 'failed': 0})
        self.assertEqual(acceptance.parse_test_count('sim journeys ok SIMULATED C1-sim steps=48'),
                         {'ran': 1, 'passed': 1, 'failed': 0})
        summary = {'label': 'SIMULATED', 'journeys': [{'id': 'T05-sim', 'steps': 35}]}
        text = 'noise\nSIM_JOURNEYS ' + json.dumps(summary) + '\n' + line
        self.assertEqual(acceptance.parse_journeys(text), summary)
        self.assertIsNone(acceptance.parse_journeys('SIM_JOURNEYS {not json}\n'))
        self.assertIsNone(acceptance.parse_journeys(line))

    def test_documented_divergences_are_counted_separately_and_do_not_hide_failures(self):
        for passed, failed, divergences, expected_status in (
                (11, 0, 2, 'passed'),
                (10, 1, 2, 'failed'),
                (11, 0, 1, 'failed'),
                (11, 0, 3, 'failed')):
            with self.subTest(passed=passed, failed=failed, divergences=divergences):
                line = (f'CLAIM_CONFORMANCE passed={passed} total=13 failed={failed} '
                        f'documented_divergences={divergences}')
                stage = {
                    'id': 'upstream-claims', 'kind': 'upstream-claims', 'timeout': 20,
                    'commands': [[sys.executable, '-c', f'print({line!r})']],
                }
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / 'evidence.json'
                    code = acceptance.execute_plan(
                        [stage], root=ROOT, evidence_path=path, required=('upstream-claims',))
                    data = json.loads(path.read_text())
                result = data['stages'][0]
                self.assertEqual(result['status'], expected_status)
                self.assertEqual(code, 0 if expected_status == 'passed' else 1)
                self.assertEqual(result['passed'], passed)
                self.assertEqual(result['documented_divergences'], divergences)
                self.assertEqual(result['test_count']['failed'], failed)

    def test_unknown_inject_target_exits_two(self):
        self.assertEqual(acceptance.main(['--inject-fail', 'not-a-stage', '--evidence', '/tmp/unused-acceptance.json']), 2)


if __name__ == '__main__':
    unittest.main()
