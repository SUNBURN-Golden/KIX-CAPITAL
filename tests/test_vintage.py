"""Independent evidence and arithmetic checks for SIMULATED draw cohorts."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from capital import audit, overlay, resources, store, vintage
from capital.service import CapitalService
from scripts import vintage_vectors as vectors
from tests.test_overlay import draw_book, run, tick
from tests.test_repayment_posting import pay

ROOT = Path(__file__).resolve().parents[1]


def amounts(group):
    return {key: item['value'] for key, item in group['metrics'].items()}


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = vectors.mixed_book()
        cls.report = vintage.report_bytes(cls.raw, cohort_count=4)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.path = self.directory / store.FILE_NAME
        self.path.write_bytes(self.raw)

    def cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'capital.vintage', '--workspace', str(self.directory),
                               *args], cwd=ROOT, capture_output=True)

    def test_same_bytes_audited_once_and_used_after_source_changes(self):
        original = audit.audit_workspace_bytes

        def replace(raw, **kw):
            self.assertEqual(raw, self.raw)
            self.path.write_bytes(b'changed after capture')
            return original(raw, **kw)

        with patch.object(audit, 'capture_workspace', wraps=audit.capture_workspace) as capture, \
                patch.object(audit, 'audit_workspace_bytes', side_effect=replace) as check, \
                patch.object(store.FileWorkspace, 'open', side_effect=AssertionError('locked')), \
                patch.object(CapitalService, '_persist', side_effect=AssertionError('saved')):
            result = vintage.report_workspace(self.directory, cohort_count=4)
        capture.assert_called_once_with(self.directory)
        check.assert_called_once()
        self.assertEqual(result, self.report)
        self.assertEqual(self.path.read_bytes(), b'changed after capture')
        self.assertEqual(result['source']['workspace_sha256'], hashlib.sha256(self.raw).hexdigest())

    def test_cli_while_locked_canonical_no_writes_or_extra_inputs(self):
        lock = store.FileWorkspace.open(self.directory)
        self.addCleanup(lock.close)
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.directory.iterdir()}
        one, two = self.cli(), self.cli()
        self.assertEqual((one.returncode, two.returncode), (0, 0), one.stderr)
        self.assertEqual(one.stdout, two.stdout)
        self.assertEqual(one.stdout, store.canonical_bytes(vintage.report_bytes(self.raw)) + b'\n')
        self.assertNotIn(str(self.directory).encode(), one.stdout)
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.directory.iterdir()})
        self.assertEqual(self.cli('--status', 'CLOSED').returncode, 2)
        self.assertEqual(self.cli('--workspace', str(self.directory)).returncode, 2)
        self.assertEqual(self.cli('--cohort-count', '1', '--cohort-count', '2').returncode, 2)
        only = self.cli('--cohort-start-sim-day', '30', '--cohort-count', '1')
        self.assertEqual(only.returncode, 0)
        self.assertEqual(len(json.loads(only.stdout)['cohorts']), 1)

    def test_cut_hashes_bind_current_notes_only_and_seven_consumers(self):
        r = self.report
        self.assertEqual(r['format'], 'CAPITAL-VINTAGE-METRICS-V1')
        self.assertEqual(r['labels'], ['SIMULATED', 'DESCRIPTIVE_ONLY', 'PROVISIONAL_PRODUCT_DECISION'])
        self.assertEqual(r['production'], 'NOT_AUTHORIZED')
        for key in ('historical_policy_authentication', 'actual_investment_performance', 'accounting_recognition'):
            self.assertEqual(r[key], 'NOT_BOUND')
        for key in ('funds_executed', 'lock_taken', 'workspace_mutated'):
            self.assertIs(r[key], False)
        for note in ('CAPITAL_VINTAGE_METRICS.md', 'CAPITAL_REPAYMENT_POSTING.md', 'CAPITAL_DEFAULT_RECOVERY.md',
                     'CAPITAL_FINANCIAL_TERMS.md', 'CAPITAL_MATURITY_EXTENSION.md'):
            self.assertEqual(r['current_local_policy_sha256'][note],
                             hashlib.sha256(resources.note_path(note).read_bytes()).hexdigest())
        doc, source = json.loads(self.raw), r['source']
        self.assertEqual(source['overlay_section_sha256'], doc['overlay']['section_sha256'])
        self.assertEqual(source['overlay_state_digest'], doc['overlay']['overlay_state']['digest'])
        self.assertEqual(source['state_digest'], doc['payload']['state_digest'])
        self.assertEqual(source['payload_sha256'], doc['payload_sha256'])
        self.assertEqual(source['f04_end_position'], len(doc['payload']['journal']))
        self.assertEqual(source['overlay_end_position'], len(doc['overlay']['journal']))
        entries = json.loads((ROOT / 'tests/decision_bindings.json').read_bytes())['entries']
        found = {r['entry']: r['bindings'] for r in entries if r['decision_id'] == 'vintage-metrics-decision'}
        self.assertEqual(set(found), set(vintage.ITEMS))
        self.assertEqual(len(found), 7)
        for bindings in found.values():
            self.assertEqual(bindings, [
                {'kind': 'module', 'path': 'capital/vintage.py', 'status': 'CONSUMED'},
                {'kind': 'test_module', 'path': 'tests/test_vintage.py', 'status': 'CONSUMED'}])

    def test_full_f04_journal_oracle_boundary_retention_empty_open_and_outside(self):
        report = self.report
        self.assertEqual(report['status'], 'COMPLETE', report['reasons'])
        first, second, empty, current = report['cohorts']
        self.assertEqual([c['status'] for c in report['cohorts']], ['CLOSED_COHORT'] * 3 + ['OPEN_COHORT'])
        self.assertEqual([(r['draw_sim_day'], r['phase']) for r in first['draws']], [(0, 'DEFAULTED'), (29, 'CLOSED')])
        self.assertEqual([(r['draw_sim_day'], r['phase']) for r in second['draws']], [(30, 'DRAWN')])
        self.assertEqual(first['draws'][1]['close']['operation_id'], 'sim-close-close')
        self.assertEqual(first['ratios']['recorded_default_incidence']['value'], {'numerator': 1, 'denominator': 2})
        self.assertEqual((second['draws'][0]['dpd'], second['draws'][0]['effective_maturity_sim_day']), (11, 90))
        doc = json.loads(self.raw)
        entries = doc['payload']['journal']
        all_draws = {e['idempotency_key'] for e in entries if e['op'] == 'draw'}
        seen = []
        for group in report['cohorts']:
            ids = {r['advance_id'] for r in group['draws']}
            seen.extend(r['draw']['operation_id'] for r in group['draws'])
            journal = [e for e in entries if e['advance_id'] in ids]
            principal = sum(e['body']['amount'] for e in journal if e['op'] == 'offer')
            paid = sum(e['body']['amount'] for e in journal if e['op'] == 'repay')
            m = amounts(group)
            self.assertEqual((m['original_principal_krw'], m['f04_principal_repaid_krw']), (principal, paid))
            self.assertEqual(principal, paid + m['allocated_recovery_principal_krw']
                             + m['recorded_writeoff_principal_krw'] + m['remaining_principal_krw'])
            self.assertEqual(set(group['reconciliation'].values()), {'MATCHED'})
        self.assertCountEqual(seen, all_draws)
        self.assertEqual(report['inventory']['draw_count']['value'], 3)
        for group in (empty, current):
            self.assertEqual(len(group['ratios']), 8)
            for ratio in group['ratios'].values():
                self.assertIsNone(ratio['value'])
                self.assertEqual(ratio['reason_codes'], ['ZERO_DENOMINATOR'])
                self.assertEqual((ratio['numerator'], ratio['denominator'], ratio['eligible_draw_count']), (0, 0, 0))
        narrowed = vintage.report_bytes(self.raw, cohort_start_sim_day=30, cohort_count=1)
        self.assertEqual(narrowed['inventory'], report['inventory'])
        self.assertEqual(narrowed['cohorts'], [second])
        self.assertEqual(narrowed['outside_range']['draw_count']['value'], 2)
        self.assertEqual(narrowed['outside_range']['original_principal_krw']['value'], 30_000)
        for omitted, member in zip(narrowed['outside_range']['draws'], first['draws']):
            self.assertEqual(omitted['draw_day_evidence'], member['draw_day_evidence'])

    def test_allocations_operation_links_and_residual_are_separate(self):
        doc = json.loads(self.raw)
        events = {e['overlay_id']: e['payload'] for e in doc['overlay']['journal']}
        first, second = self.report['cohorts'][:2]
        a, b = amounts(first), amounts(second)
        early = events['early']
        self.assertEqual(a['pre_writeoff_recovery_gross_krw'], sum(early['allocation'].values()))
        for key, value in early['allocation'].items():
            self.assertEqual(a['allocated_recovery_' + key], value)
        self.assertEqual(a['recorded_writeoff_principal_krw'], events['writeoff']['writeoff_principal_krw'])
        self.assertEqual(a['post_writeoff_recovery_gross_krw'], events['late']['amount_krw'])
        self.assertEqual(a['residual_claim_krw'], events['writeoff']['residual_claim_krw'] - 2_000)
        late, = first['draws'][0]['post_writeoff_recoveries']
        self.assertIsNone(late['allocation'])
        self.assertEqual(late['allocation_reason'], 'UNALLOCATED_BY_POLICY')
        self.assertEqual(a['recorded_principal_serviced_krw'], 10_000 + early['allocation']['principal_krw'])
        paid = events['partial']
        self.assertEqual(b['asserted_payment_gross_krw'], paid['amount_krw'])
        for key in ('principal_krw', 'interest_krw', 'default_interest_krw'):
            self.assertEqual(b['asserted_payment_' + key], paid['allocation'][key])
        self.assertEqual(b['recorded_principal_serviced_krw'], paid['allocation']['principal_krw'])
        member, = second['draws']
        self.assertEqual(member['f04_repayments'][0]['operation_id'], paid['f04_operation_id'])
        self.assertEqual(member['asserted_payments'][0]['f04_receipt_ref'], member['f04_repayments'][0]['repay_id'])

    def test_unassigned_without_clock_inference_and_legacy_missing_streams(self):
        doc = json.loads(self.raw)
        del doc['overlay'], doc['envelope_version']
        self.path.write_bytes(store.canonical_bytes(doc))
        process = self.cli('--cohort-count', '1')
        self.assertEqual(process.returncode, 1)
        report = json.loads(process.stdout)
        self.assertEqual(report['status'], 'INCOMPLETE')
        self.assertEqual(report['source']['terms_status'], 'NOT_BOUND')
        self.assertEqual(amounts(report['cohorts'][0])['draw_count'], 0)
        group = report['unassigned']
        self.assertEqual(group['population'], 'UNASSIGNED_DRAW_DAY')
        self.assertFalse(group['ratios'])
        m = amounts(group)
        self.assertEqual((m['missing_draw_day_count'], m['original_principal_krw']), (3, 60_000))
        self.assertEqual((m['f04_principal_repaid_krw'], m['defaulted_draw_count']), (14_565, 1))
        for key in ('asserted_payment_gross_krw', 'allocated_recovery_principal_krw', 'remaining_principal_krw'):
            self.assertIsNone(m[key])
            self.assertEqual(group['metrics'][key]['incomplete_draw_count'], 3)

    def test_invalid_workspace_has_no_partial_report(self):
        doc = json.loads(self.raw)
        wrong = copy.deepcopy(doc)
        wrong['payload']['journal'][0]['body']['amount'] += 1
        resealed = copy.deepcopy(doc)
        section = resealed['overlay']
        section['journal'][-1]['payload']['allocation']['principal_krw'] += 1
        section['section_sha256'] = store.section_checksum(section)
        for raw in (None, b'{"bad":1,"bad":2}', store.canonical_bytes(wrong), store.canonical_bytes(resealed)):
            report = vintage.report_bytes(raw)
            self.assertEqual(report['status'], 'AUDIT_FAILED')
            self.assertNotIn('cohorts', report)
            self.assertFalse(report['source']['audit']['ok'])

    def test_strict_query_and_decision_bounds_applied_before_range_selection(self):
        for start, count in ((-30, 1), (29, 2), (1.0, 1), (False, 1), (0, True), (0, 0), (0, 13), (0, None)):
            with self.subTest(start=start, count=count):
                r = vintage.report_bytes(self.raw, cohort_start_sim_day=start, cohort_count=count)
                self.assertEqual(r['status'], 'INVALID_QUERY')
        inputs, hashes = vintage._installed_inputs()
        path = str(resources.note_path(vintage.NOTE))
        for old, new, status in ((b'"max_draws": 10000', b'"max_draws": 2', 'REPORT_LIMIT_EXCEEDED'),
                                 (b'"max_source_records": 100000', b'"max_source_records": 33', 'REPORT_LIMIT_EXCEEDED'),
                                 (b'"ADOPTED"', b'"DEFERRED"', 'NOT_BOUND')):
            changed = inputs[path].replace(old, new)
            self.assertNotEqual(changed, inputs[path])
            with patch.object(vintage, '_installed_inputs', return_value=({**inputs, path: changed}, hashes)):
                result = vintage.report_bytes(self.raw, cohort_start_sim_day=90, cohort_count=1)
                self.assertEqual(result['status'], status)
                self.assertNotIn('cohorts', result)

    def test_vectors_reproduce_and_check_refuses_drift_without_write(self):
        self.assertEqual(vectors.build_artifact(), vectors.DEFAULT_FILE.read_bytes())
        self.path.write_bytes(b'changed')
        command = [sys.executable, 'scripts/vintage_vectors.py', '--check', '--file', str(self.path)]
        result = subprocess.run(command, cwd=ROOT, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'differ', result.stderr)
        self.assertEqual(self.path.read_bytes(), b'changed')


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.s = CapitalService()
        self.addCleanup(self.s.observability.close)
        draw_book(self.s, amount=20_000)

    def report(self, entries=None):
        doc = self.s.storage.load()
        if entries is not None:
            doc['overlay'] = overlay.build_section(entries)
        return vintage.report_bytes(store.canonical_bytes(doc), cohort_count=1)

    def test_draw_at_cut_not_dated_by_journal_or_payment_and_commitments_excluded(self):
        s = self.s
        tick(s, 'clock', 0, 30)
        draw_book(s, advance='sim-b', prefix='b', amount=10_000)
        pay(s, 'one', 500, advance='sim-b')
        run(s, 'offer', 'sim-c', 'offered', fixture_id='sim-committed', amount=5_000)
        self.assertEqual(run(s, 'draw', 'sim-c', 'refused')['outcome'], 'REJECTED')
        report = self.report()
        self.assertEqual(report['status'], 'INCOMPLETE')
        self.assertEqual(report['inventory']['draw_count']['value'], 2)
        self.assertEqual(report['cohorts'][0]['status'], 'CLOSED_COHORT')
        undated = report['unassigned']
        self.assertEqual(amounts(undated)['asserted_payment_principal_krw'], 500)
        self.assertEqual(amounts(undated)['f04_principal_repaid_krw'], 500)
        self.assertIsNone(undated['draws'][0]['draw_sim_day'])
        self.assertEqual(undated['draws'][0]['timing_status'], 'MISSING')
        tick(s, 'dated', 30, 31)
        later = self.report()
        self.assertEqual(later['status'], 'COMPLETE')
        self.assertEqual(later['outside_range']['draws'][0]['draw_sim_day'], 30)
        self.assertEqual(amounts(undated)['draw_count'], 1)

    def test_repeated_overlay_payment_and_carry_never_double_counted(self):
        tick(self.s, 'clock', 0, 5)
        pay(self.s, 'one', 21_000)
        pay(self.s, 'two', 1_000)
        entries = self.s.overlay_entries
        group = self.report(entries + entries[-2:])['cohorts'][0]
        m = amounts(group)
        self.assertEqual(m['asserted_payment_gross_krw'], 22_000)
        self.assertEqual(m['asserted_payment_unapplied_krw'], entries[-1]['payload']['allocation']['unapplied_after_krw'])
        self.assertEqual(m['recorded_principal_serviced_krw'], 20_000)
        self.assertIsNone(group['draws'][0]['close'])
        self.assertEqual(group['draws'][0]['phase'], 'DRAWN')

    def test_recorded_extension_and_acceleration_change_only_the_schedule(self):
        s = self.s
        tick(s, 'clock', 0, 5)
        common = dict(instance_id=s.instance_id, advance_ref='sim-a')
        s.overlay_command(dict(common, operation_id='extend', op='extend_maturity', at_sim_day=5,
                               approvals=[{'approver_label': 'human'}], extension_days=20))
        row, = self.report()['cohorts'][0]['draws']
        self.assertEqual((row['draw_sim_day'], row['effective_maturity_sim_day']), (0, 80))
        s.overlay_command(dict(common, operation_id='early', op='record_acceleration', at_sim_day=5,
                               event='EVIDENCE_FRAUD_FINDING'))
        tick(s, 'later', 5, 35)
        group = self.report()['cohorts'][0]
        row, = group['draws']
        self.assertEqual((row['effective_maturity_sim_day'], row['dpd']), (5, 30))
        self.assertEqual(amounts(group)['dpd_30_plus_principal_krw'], 20_000)
        self.assertEqual(amounts(group)['defaulted_draw_count'], 0)

    def test_conflicting_day_disclosed_and_proven_future_day_refused(self):
        tick(self.s, 'clock', 0, 5)
        entries = copy.deepcopy(self.s.overlay_entries)
        posting = next(e for e in entries if e['kind'] == 'interest_posting')
        for e in entries:
            e['after_journal_index'] = 3
        report = self.report(entries)
        self.assertEqual(report['status'], 'INCOMPLETE', report['reasons'])
        self.assertEqual(amounts(report['unassigned'])['conflicting_draw_day_count'], 1)
        self.assertEqual(amounts(report['cohorts'][0])['draw_count'], 0)
        posting['payload']['draw_day'] = 6
        with self.assertRaisesRegex(ValueError, 'DRAW_AFTER_SNAPSHOT'):
            vintage._timing([(2, posting)], 3, [], 5)

    def test_case_and_overlay_reconciliation_mismatches_fail_closed(self):
        tick(self.s, 'clock', 0, 1)
        with patch('capital.vintage.recovery.recovered', return_value={
                'principal_recovered_krw': 1, 'paid_interest_krw': 0, 'paid_default_krw': 0,
                'written_off_krw': 0, 'writeoff_sim_day': None}):
            result = self.report()
        self.assertEqual(result['status'], 'RECONCILIATION_FAILED')
        self.assertNotIn('cohorts', result)


class DecisionExampleTests(unittest.TestCase):
    """Section 3.6 hand calculations. No simulated command trace is claimed here."""
    def setUp(self):
        base = {'repayments_complete': True, 'payments_complete': True, 'recovery_complete': True,
                'default_history_complete': True, 'default': None, 'links_verified': True,
                'asserted_payments': [], 'pre_writeoff_recoveries': [], 'post_writeoff_recoveries': [],
                'writeoff': None, 'effective_maturity_sim_day': None, 'original_principal_krw': 10}
        self.a = dict(base, f04_repayments=[{'amount_krw': 10}], close='close')
        self.b = dict(base, f04_repayments=[{'amount_krw': 2}], original_principal_krw=20,
                      default='default', writeoff={'writeoff_principal_krw': 14, 'residual_claim_krw': 14},
                      asserted_payments=[dict(amount_krw=2, interest_krw=0, default_interest_krw=0,
                                              principal_krw=2, unapplied_after_krw=0)],
                      pre_writeoff_recoveries=[dict(amount_krw=4, principal_krw=4, interest_krw=0,
                                                    default_interest_krw=0)],
                      post_writeoff_recoveries=[dict(amount_krw=2, residual_claim_krw=12)])
        self.c = dict(base, f04_repayments=[{'amount_krw': 2}], effective_maturity_sim_day=89)

    def group(self):
        result = vintage._group([self.a, self.b, self.c], 240, dated=True)
        for m in [*result['metrics'].values(), *result['ratios'].values()]:
            self.assertEqual(m['eligible_draw_count'], 3)
            self.assertEqual(m['complete_draw_count'] + m['incomplete_draw_count'], 3)
        return result

    def test_all_eight_unreduced_exact_pairs_and_percent_rounding(self):
        g = self.group()
        expected = {'f04_principal_repaid_share': 14, 'allocated_recovery_principal_share': 4,
                    'recorded_principal_serviced_share': 18, 'recorded_writeoff_principal_share': 14,
                    'remaining_principal_share': 8, 'overdue_principal_share': 8,
                    'dpd_30_plus_principal_share': 8, 'recorded_default_incidence': 1}
        self.assertEqual(set(g['ratios']), set(expected))
        for name, num in expected.items():
            denominator = 3 if name == 'recorded_default_incidence' else 40
            self.assertEqual(g['ratios'][name]['value'], dict(numerator=num, denominator=denominator))
        self.assertEqual(g['ratios']['recorded_default_incidence']['percent'], '33.33')
        self.assertEqual(amounts(g)['dpd_90_plus_principal_krw'], 8)
        self.assertEqual(vintage._metric([vintage._Part(1)], denominators=[vintage._Part(32)])['percent'], '3.13')

    def test_default_history_unknown_keeps_affirmative_and_full_denominator(self):
        for draw in (self.c, self.b):
            draw['default_history_complete'] = False
            ratio = self.group()['ratios']['recorded_default_incidence']
            self.assertIsNone(ratio['value'])
            self.assertEqual(ratio['reason_codes'], ['INCOMPLETE_EVIDENCE'])
            self.assertEqual(ratio['known_defaulted_draw_count'], 1)
            self.assertEqual((ratio['denominator'], ratio['complete_draw_count']), (3, 2))
            draw['default_history_complete'] = True

    def test_missing_maturity_affects_only_positive_remaining_age(self):
        self.c['effective_maturity_sim_day'] = None
        g = self.group()
        self.assertEqual(amounts(g)['remaining_principal_krw'], 8)
        for name in ('overdue_principal_share', 'dpd_30_plus_principal_share'):
            ratio = g['ratios'][name]
            self.assertIsNone(ratio['value'])
            self.assertEqual((ratio['known_subtotal_krw'], ratio['complete_draw_count']), (0, 2))

    def test_missing_recovery_split_keeps_gross_and_f04_only(self):
        self.b['pre_writeoff_recoveries'] = [{'amount_krw': 4}]
        g = self.group()
        self.assertEqual(amounts(g)['pre_writeoff_recovery_gross_krw'], 4)
        self.assertEqual(amounts(g)['f04_principal_repaid_krw'], 14)
        for field in ('allocated_recovery_principal_krw', 'recorded_principal_serviced_krw', 'remaining_principal_krw'):
            metric = g['metrics'][field]
            self.assertIsNone(metric['value'])
            self.assertEqual(metric['complete_draw_count'], 2)
        self.assertEqual(g['metrics']['allocated_recovery_principal_krw']['known_subtotal_krw'], 0)

    def test_denominator_gaps_overlap_and_negative_per_draw_balance(self):
        self.c['original_principal_krw'] = None
        ratio = self.group()['ratios']['f04_principal_repaid_share']
        self.assertEqual((ratio['numerator'], ratio['denominator'], ratio['value']), (14, None, None))
        both = vintage._metric([vintage._Part(0, False)], denominators=[vintage._Part()])
        self.assertCountEqual(both['reason_codes'], ['INCOMPLETE_EVIDENCE', 'ZERO_DENOMINATOR'])
        self.c['original_principal_krw'] = 10
        self.b['links_verified'] = False
        self.assertIsNone(amounts(self.group())['recorded_principal_serviced_krw'])
        self.b['links_verified'] = True
        self.b['writeoff']['writeoff_principal_krw'] += 1
        self.assertIsNone(amounts(self.group())['remaining_principal_krw'])

    def test_dpd_bands_are_disjoint_at_each_boundary(self):
        bands = ('current', 'dpd_1_29', 'dpd_30_59', 'dpd_60_89', 'dpd_90_plus')
        for day, index in ((0, 0), (1, 1), (29, 1), (30, 2), (59, 2), (60, 3), (89, 3), (90, 4)):
            self.c['effective_maturity_sim_day'] = 240 - day
            m = amounts(self.group())
            self.assertEqual([m[name + '_principal_krw'] for name in bands],
                             [8 if i == index else 0 for i in range(5)])
