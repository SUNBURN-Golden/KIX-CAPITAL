"""Independent logical-day examples from the provisional servicing calendar, §3.5."""
import copy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from capital import audit, evidence, overlay, resources, servicing_calendar as agenda, store
from capital.service import CapitalService
from scripts.seed_overlay_recovery import distribute, post
from tests.test_margin import drawn_then_refunded
from tests.test_overlay import draw_book, run, tick
from tests.test_residual_review import Page

ROOT = Path(__file__).resolve().parents[1]
FINANCIAL = 'CAPITAL_FINANCIAL_TERMS.md'


def capture(service):
    return store.canonical_bytes(service.storage.load())


def events(report):
    return {r['kind']: r for r in report['events']}


def dates(report):
    return {r['kind']: r['sim_day'] for r in report['events'] if r['sim_day'] is not None}


def changed_note(name, *changes):
    frozen = agenda._inputs()
    path = str(resources.note_path(name))
    for old, new in changes:
        assert old in frozen[path], old
        frozen[path] = frozen[path].replace(old, new)
    return patch.object(agenda, '_inputs', return_value=frozen)


class CalendarTests(unittest.TestCase):
    def book(self, day=0, amount=9000):
        service = CapitalService()
        self.addCleanup(service.observability.close)
        if day:
            tick(service, 'before-draw', 0, day)
        draw_book(service, amount=amount)
        return service

    def call(self):
        source, service = drawn_then_refunded()
        self.addCleanup(service.observability.close)
        tick(service, 'call', 0, 20)
        return source, service

    def report(self, service, horizon=366, status='COMPLETE'):
        report = agenda.report_bytes(capture(service), horizon_days=horizon)
        self.assertEqual(report['status'], status, report['reasons'])
        for row in (report, *report['events']):
            self.assertEqual(row['label'], 'SIMULATED')
            self.assertIs(row['provisional'], True)
            self.assertIs(row['execution_authorized'], False)
        for row in report['events']:
            self.assertTrue(row['condition'])
            self.assertTrue(row['anchor'])
            if row['sim_day'] is None:
                self.assertEqual((row['window'], row['date_basis'], row['meaning']), ('UNAVAILABLE',) * 3)
                self.assertTrue(row['reason'])
            else:
                self.assertIsNone(row['reason'])
                self.assertIs(type(row['sim_day']), int)
        return report

    def test_recorded_draw_and_horizon_both_ends_maturity_late_and_grace(self):
        s = self.book(day=12)
        self.assertEqual(dates(self.report(s, 59)), {})
        self.assertEqual(dates(self.report(s, 60)), {'MATURITY': 72})
        report = self.report(s)
        self.assertEqual(dates(report), {'MATURITY': 72, 'DEFAULT_INTEREST_FROM': 73, 'DEFAULT_ELIGIBLE': 83})
        row = events(report)['MATURITY']
        self.assertEqual(row['date_basis'], 'POLICY_FROM_RECORDS')
        self.assertEqual(row['anchor']['draw'], {'operation_id': 'a-draw', 'journal_index': 3, 'op': 'draw'})
        self.assertEqual(row['anchor']['clock']['overlay_id'], 'before-draw')
        self.assertEqual(row['anchor']['standard_term_days'], 60)
        start = 12
        for now, expected in (
                (71, {}), (72, {'MATURITY': 72}), (73, {'MATURITY': 72, 'DEFAULT_INTEREST_FROM': 73}),
                (82, {'MATURITY': 72}), (83, {'MATURITY': 72, 'DEFAULT_ELIGIBLE': 83}),
                (84, {'MATURITY': 72, 'DEFAULT_ELIGIBLE': 83})):
            tick(s, 'at-' + str(now), start, now)
            start = now
            report = self.report(s, 0)
            self.assertEqual(dates(report), expected)
            rows = events(report)
            for kind, day in expected.items():
                self.assertEqual(rows[kind]['window'], 'IN_HORIZON' if now == day else 'OPEN_AT_START')
            if now >= 72:
                self.assertEqual(rows['MATURITY']['meaning'], 'EFFECTIVE_BOUNDARY')
                self.assertEqual(rows['MATURITY']['date_basis'], 'RECORDED')
            if now >= 83:
                self.assertEqual(rows['DEFAULT_ELIGIBLE']['meaning'], 'CONDITIONAL_BOUNDARY')
            for kind in ('WRITEOFF_ELIGIBLE', 'INTEREST_STOP'):
                self.assertEqual(rows[kind]['reason'], 'DEFAULT_NOT_RECORDED')
            self.assertEqual(s.machine.view('sim-a')['phase'], 'DRAWN')

    def test_call_inclusive_and_timely_cure_retire_only_this_call(self):
        _, s = self.call()
        tick(s, 'before', 20, 24)
        self.assertNotIn('CURE_DEADLINE', events(self.report(s, 0)))
        deadline = events(self.report(s, 1))['CURE_DEADLINE']
        self.assertEqual((deadline['sim_day'], deadline['date_basis'], deadline['meaning']),
                         (25, 'RECORDED', 'RECORDED_BOUNDARY'))
        self.assertEqual(deadline['anchor']['call_day'], 20)
        tick(s, 'deadline', 24, 25)
        self.assertEqual(dates(self.report(s, 0)), {'CURE_DEADLINE': 25})
        self.assertEqual(dates(self.report(s))['MATURITY'], 60)
        run(s, 'repay', 'sim-a', 'cure-on-deadline', amount=1, sequence=1)
        tick(s, 'evaluate', 25, 26)
        self.assertEqual(dates(self.report(s)), {'MATURITY': 60, 'DEFAULT_INTEREST_FROM': 61, 'DEFAULT_ELIGIBLE': 71})
        self.assertEqual(overlay.fold(s.overlay_entries)['margin']['advances']['sim-a']['status'], 'CURED')

    def test_uncured_jump_partial_repayment_delayed_default_and_writeoff(self):
        source, s = self.call()
        tick(s, 'jump', 20, 26)
        self.assertEqual(dates(self.report(s)), {'MATURITY': 25, 'DEFAULT_INTEREST_FROM': 26, 'DEFAULT_ELIGIBLE': 36})
        tick(s, 'late', 26, 27)
        run(s, 'repay', 'sim-a', 'too-late', amount=1, sequence=1)
        early = events(self.report(s))
        self.assertEqual(early['MATURITY']['anchor']['accelerations'][0]['cure_deadline'], 25)
        self.assertEqual(early['MATURITY']['sim_day'], 25)
        tick(s, 'eligible', 27, 36)
        self.assertEqual(events(self.report(s))['WRITEOFF_ELIGIBLE']['reason'], 'DEFAULT_NOT_RECORDED')
        tick(s, 'delayed', 36, 42)
        run(s, 'default', 'sim-a', 'recorded-default')
        self.assertEqual(dates(self.report(s, 89)), {})
        report = self.report(s, 90)
        self.assertEqual(dates(report), {'INTEREST_STOP': 132, 'WRITEOFF_ELIGIBLE': 132})
        proof = report['events'][-1]['anchor']
        self.assertEqual(proof['default']['operation_id'], 'recorded-default')
        self.assertEqual(proof['default_sim_day'], 42)
        self.assertEqual(proof['default_anchor']['after_journal_index'], proof['default']['journal_index'] + 1)
        self.assertEqual(proof['writeoff_days_after_default'], 90)
        tick(s, 'before-stop', 42, 131)
        self.assertEqual(self.report(s, 0)['events'], [])
        tick(s, 'at-stop', 131, 132)
        stop, gate = self.report(s, 0)['events']
        self.assertEqual((stop['kind'], stop['meaning'], stop['exclusive']), ('INTEREST_STOP', 'EFFECTIVE_BOUNDARY', True))
        self.assertEqual((gate['kind'], gate['meaning'], gate['exclusive']), ('WRITEOFF_ELIGIBLE', 'CONDITIONAL_BOUNDARY', False))
        tick(s, 'after-stop', 132, 133)
        gate, = self.report(s, 0)['events']
        self.assertEqual((gate['kind'], gate['sim_day'], gate['window']), ('WRITEOFF_ELIGIBLE', 132, 'OPEN_AT_START'))
        tick(s, 'post-late', 133, 140)
        s.overlay_command(dict(instance_id=s.instance_id, operation_id='writeoff', op='post_writeoff',
                               advance_ref='sim-a', at_sim_day=140, setoff_declined_reason='SIMULATED_DECLINED'))
        self.assertEqual(self.report(s)['events'], [])
        distribute(source, 'sim-pending')
        post(s, 'residual', 1, advance='sim-a')
        self.assertEqual(self.report(s)['events'], [])
        anchor = overlay.fold(s.overlay_entries)['default_anchors']['sim-a']
        self.assertEqual(anchor['writeoff_eligible_sim_day'], 132)

    def test_payoff_does_not_date_close_and_past_cutoff_is_not_carried(self):
        s = self.book()
        tick(s, 'payoff-day', 0, 55)
        run(s, 'repay', 'sim-a', 'payoff', amount=9000, sequence=1)
        gap, = self.report(s)['events']
        self.assertEqual((gap['kind'], gap['reason']), ('INTEREST_STOP', 'CLOSE_NOT_RECORDED'))
        tick(s, 'close-day', 55, 58)
        run(s, 'close', 'sim-a', 'separate-close')
        stop, = self.report(s, 0)['events']
        self.assertEqual((stop['sim_day'], stop['date_basis'], stop['meaning']), (58, 'RECORDED', 'EFFECTIVE_BOUNDARY'))
        self.assertEqual(stop['anchor']['close']['operation_id'], 'separate-close')
        self.assertEqual(stop['anchor']['clock']['overlay_id'], 'close-day')
        tick(s, 'later', 58, 59)
        self.assertEqual(self.report(s)['events'], [])

    def test_same_day_payoff_and_default_follow_accepted_order(self):
        s = self.book()
        draw_book(s, 'sim-b', amount=1000, prefix='b')
        tick(s, 'both', 0, 71)
        run(s, 'repay', 'sim-a', 'paid', amount=9000, sequence=1)
        self.assertEqual(run(s, 'default', 'sim-a', 'failed')['outcome'], 'REJECTED')
        run(s, 'default', 'sim-b', 'first')
        self.assertEqual(run(s, 'repay', 'sim-b', 'refused', amount=1000, sequence=1)['outcome'], 'REJECTED')
        self.assertEqual([(r['advance_id'], r['kind'], r['sim_day']) for r in self.report(s)['events']], [
            ('sim-b', 'INTEREST_STOP', 161), ('sim-b', 'WRITEOFF_ELIGIBLE', 161), ('sim-a', 'INTEREST_STOP', None)])

    def test_extension_then_multiple_external_events_take_earliest_established_day(self):
        s = self.book()
        tick(s, 'day5', 0, 5)
        common = dict(instance_id=s.instance_id, advance_ref='sim-a')
        s.overlay_command(dict(common, operation_id='extend', op='extend_maturity', at_sim_day=5,
                               approvals=[{'approver_label': 'human'}], extension_days=20))
        self.assertEqual(dates(self.report(s))['MATURITY'], 80)
        s.overlay_command(dict(common, operation_id='notice', op='record_acceleration', at_sim_day=5,
                               event='BENEFICIARY_INSOLVENCY_NOTICE'))
        tick(s, 'day8', 5, 8)
        s.overlay_command(dict(common, operation_id='fraud', op='record_acceleration', at_sim_day=8,
                               event='EVIDENCE_FRAUD_FINDING'))
        row = events(self.report(s))['MATURITY']
        self.assertEqual(row['sim_day'], 5)
        self.assertEqual(row['anchor']['schedule']['overlay_id'], 'extend')
        self.assertEqual([a['sim_day'] for a in row['anchor']['accelerations']], [5, 8])

    def test_missing_clock_and_undated_terminal_commands_never_borrow_current_day(self):
        s = self.book()
        draw_book(s, 'sim-b', amount=1000, prefix='b')
        run(s, 'default', 'sim-a', 'default')
        run(s, 'repay', 'sim-b', 'payoff', amount=1000, sequence=1)
        run(s, 'close', 'sim-b', 'undated-close')
        tick(s, 'first-later-clock', 0, 5)
        rows = self.report(s, status='INCOMPLETE')['events']
        self.assertEqual([(r['advance_id'], r['reason']) for r in rows], [
            ('sim-a', 'DEFAULT_DAY_UNKNOWN'), ('sim-b', 'CLOSE_DAY_UNKNOWN'), ('sim-a', 'DEFAULT_DAY_UNKNOWN')])
        doc = s.storage.load()
        del doc['overlay'], doc['envelope_version']
        report = agenda.report_bytes(store.canonical_bytes(doc))
        self.assertEqual((report['status'], report['sim_day'], report['events']), ('UNAVAILABLE', None, None))
        self.assertEqual(report['reasons'], ['CLOCK_DAY_UNKNOWN'])

    def test_policy_loaded_bounds_and_no_assumed_draw_or_fallback_term(self):
        s = self.book()
        normal = agenda.report_bytes(capture(s))
        self.assertEqual((normal['sim_day'], normal['end_sim_day'], normal['max_rows_total']), (0, 30, 128))
        with changed_note(agenda.NOTE, (b'"default_horizon_days": 30', b'"default_horizon_days": 65'),
                          (b'"max_rows_total": 128', b'"max_rows_total": 1')):
            report = agenda.report_bytes(capture(s))
            self.assertEqual((report['end_sim_day'], report['omitted_count'], dates(report)), (65, 3, {'MATURITY': 60}))
        with changed_note(agenda.NOTE, (b'"status": "ADOPTED"', b'"status": "DEFERRED"')):
            report = agenda.report_bytes(capture(s))
            self.assertEqual((report['status'], report['events']), ('NOT_BOUND', None))
        with changed_note(FINANCIAL, (b'"standard_term_days": 60', b'"standard_term_days": 61')):
            self.assertEqual(dates(self.report(s))['MATURITY'], 61)
        with changed_note(FINANCIAL, (b'"standard_term_days": 60', b'"standard_term_days": false')):
            rows = events(self.report(s, status='INCOMPLETE'))
            for kind in ('MATURITY', 'DEFAULT_INTEREST_FROM', 'DEFAULT_ELIGIBLE'):
                self.assertEqual(rows[kind]['reason'], 'TERMS_UNAVAILABLE')
        self.assertEqual(events(self.report(s))['MATURITY']['anchor']['draw_day'], 0)
        with patch.object(overlay, 'draw_day_for', return_value=None):
            self.assertEqual(events(self.report(s, status='INCOMPLETE'))['MATURITY']['reason'], 'DRAW_DAY_UNKNOWN')

    def test_missing_terms_keep_recorded_schedule_and_independent_call(self):
        _, s = self.call()
        with changed_note(FINANCIAL, (b'"grace_days_after_maturity": 10', b'"grace_days_after_maturity": -1')):
            rows = events(self.report(s, status='INCOMPLETE'))
        self.assertEqual(rows['CURE_DEADLINE']['sim_day'], 25)
        self.assertEqual(rows['MATURITY']['sim_day'], 60)
        self.assertEqual(rows['DEFAULT_ELIGIBLE']['reason'], 'TERMS_UNAVAILABLE')
        self.assertEqual(rows['DEFAULT_INTEREST_FROM']['sim_day'], 61)
        # Legacy call without an explicit deadline uses its own day and the adopted window.
        marker = {'call_day': 20}
        self.assertEqual(agenda._cure(marker, [], {'cure_window_days': 7})[0], 27)
        self.assertEqual(agenda._cure(marker, [], None)[2], 'TERMS_UNAVAILABLE')

    def test_changed_grace_does_not_silently_redate_recorded_acceleration_gate(self):
        _, s = self.call()
        tick(s, 'acceleration', 20, 26)
        with changed_note(FINANCIAL, (b'"grace_days_after_maturity": 10', b'"grace_days_after_maturity": 11')):
            result = self.report(s, status='INCOMPLETE')
        self.assertEqual(dates(result), {'MATURITY': 25, 'DEFAULT_INTEREST_FROM': 26})
        row = events(result)['DEFAULT_ELIGIBLE']
        self.assertEqual((row['sim_day'], row['reason']), (None, 'ANCHOR_CONFLICT'))
        self.assertEqual(row['anchor']['accelerations'][0]['default_eligible_day'], 36)

    def test_missing_interest_policy_affects_only_interest_cutoff_after_default(self):
        s = self.book()
        tick(s, 'day10', 0, 10)
        run(s, 'default', 'sim-a', 'accepted')
        with changed_note(FINANCIAL, (b'"accrual_stop": "AT_CLOSE_OR_WRITEOFF"', b'"accrual_stop": "UNKNOWN"')):
            result = self.report(s, status='INCOMPLETE')
        self.assertEqual(dates(result), {'WRITEOFF_ELIGIBLE': 100})
        self.assertEqual(events(result)['INTEREST_STOP']['reason'], 'TERMS_UNAVAILABLE')

    def test_same_day_writeoff_keeps_exclusive_endpoint_without_open_gate(self):
        s = self.book()
        tick(s, 'day10', 0, 10)
        run(s, 'default', 'sim-a', 'accepted')
        tick(s, 'eligible', 10, 100)
        s.overlay_command(dict(instance_id=s.instance_id, operation_id='wo', op='post_writeoff',
                               advance_ref='sim-a', at_sim_day=100, setoff_declined_reason='SIMULATED_DECLINED'))
        stop, = self.report(s, 0)['events']
        self.assertEqual((stop['kind'], stop['sim_day'], stop['exclusive']), ('INTEREST_STOP', 100, True))

    def test_consistent_replay_with_conflicting_schedule_or_wait_keeps_other_evidence(self):
        s = self.book()
        tick(s, 'day5', 0, 5)
        doc = s.storage.load()
        entries = doc['overlay']['journal']
        for entry in entries:
            entry['after_journal_index'] = 3
        doc['overlay'] = overlay.build_section(entries)
        report = agenda.report_bytes(store.canonical_bytes(doc), horizon_days=100)
        self.assertTrue(report['source']['audit']['ok'])
        self.assertEqual(report['reasons'], ['ANCHOR_CONFLICT'])
        self.assertEqual(dates(report), {})
        run(s, 'default', 'sim-a', 'default')
        with changed_note(FINANCIAL, (b'"writeoff_days_after_default": 90', b'"writeoff_days_after_default": 91')):
            report = self.report(s, status='INCOMPLETE')
        self.assertEqual(report['reasons'], ['ANCHOR_CONFLICT'])
        self.assertEqual(dates(report), {})

    def test_duplicate_clock_cannot_move_draw_or_duplicate_rows(self):
        s = self.book(12)
        tick(s, 'second', 12, 20)
        draw_book(s, 'sim-b', amount=1000, prefix='b')
        doc = s.storage.load()
        entries = doc['overlay']['journal']
        entries.append(copy.deepcopy(next(e for e in entries if e['kind'] == 'clock')))
        doc['overlay'] = overlay.build_section(entries)
        report = agenda.report_bytes(store.canonical_bytes(doc), horizon_days=100)
        self.assertEqual([r['sim_day'] for r in report['events'] if r['kind'] == 'MATURITY'], [72, 80])
        self.assertEqual(report['sim_day'], 20)

    def test_single_global_limit_after_sort_with_129_qualifying_rows(self):
        s = self.book(amount=1)
        # 25 drawn cases x 5 rows and two defaulted cases x 2 rows.
        for i in reversed(range(26)):
            draw_book(s, f'sim-{i:02}', amount=1, prefix=f'b{i}')
        tick(s, 'day1', 0, 1)
        for i in (24, 25):
            run(s, 'default', f'sim-{i}', f'default-{i}')
        report = self.report(s)
        rows = report['events']
        self.assertEqual((len(rows), report['omitted_count'], report['truncated']), (128, 1, True))
        expected = [f'sim-{i:02}' for i in range(24)] + ['sim-a']
        for i, kind in enumerate(('MATURITY', 'DEFAULT_INTEREST_FROM', 'DEFAULT_ELIGIBLE')):
            self.assertEqual([(r['kind'], r['advance_id']) for r in rows[i*25:(i+1)*25]], [(kind, ref) for ref in expected])
        self.assertEqual([r['kind'] for r in rows[75:79]], ['INTEREST_STOP'] * 2 + ['WRITEOFF_ELIGIBLE'] * 2)
        self.assertEqual([(r['kind'], r['advance_id']) for r in rows[79:]],
                         [('INTEREST_STOP', ref) for ref in expected] + [('WRITEOFF_ELIGIBLE', ref) for ref in expected[:-1]])
        small = self.report(s, 0)
        self.assertEqual((len(small['events']), small['omitted_count'], small['truncated']), (50, 0, False))


class OfflineAgendaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.path = self.directory / store.FILE_NAME
        service = CapitalService()
        self.addCleanup(service.observability.close)
        draw_book(service)
        tick(service, 'day50', 0, 50)
        self.raw = capture(service)
        self.path.write_bytes(self.raw)

    def cli(self, *args, seed=1):
        return subprocess.run([sys.executable, '-m', 'capital.servicing_calendar',
                               '--workspace', str(self.directory), *args], cwd=ROOT,
                              env={**os.environ, 'PYTHONHASHSEED': str(seed), 'PYTHONIOENCODING': 'ascii'},
                              capture_output=True, timeout=30)

    def disk(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in self.directory.iterdir()}

    def test_cli_byte_determinism_locked_directory_and_query_errors(self):
        lock = store.FileWorkspace.open(self.directory)
        self.addCleanup(lock.close)
        before = self.disk()
        report = agenda.report_bytes(self.raw)
        first, second = self.cli(), self.cli('--horizon-days', '30', seed=193)
        self.assertEqual((first.returncode, second.returncode, first.stderr, second.stderr), (0, 0, b'', b''))
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(first.stdout, store.canonical_bytes(report) + b'\n')
        self.assertNotIn(str(self.directory).encode(), first.stdout)
        page = self.cli('--html')
        self.assertEqual((page.returncode, page.stderr), (0, b''))
        self.assertEqual(page.stdout, agenda.render_report(report).encode() + b'\n')
        self.assertEqual(self.disk(), before)
        for value in (-1, 367, None, True, 1.0, '0'):
            invalid = agenda.report_bytes(self.raw, horizon_days=value)
            self.assertEqual((invalid['status'], invalid['events']), ('INVALID_QUERY', None))
        for value in ('-1', '367'):
            result = self.cli('--horizon-days', value)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)['status'], 'INVALID_QUERY')
        for args in (('--horizon-days', '1.2'), ('--horizon-days', '1', '--horizon-days', '2'),
                     ('--workspace', 'dir'), ('--as-of-day', '1'), ('--output', 'agenda.html')):
            result = self.cli(*args)
            self.assertEqual((result.returncode, result.stdout), (2, b''))
        self.assertEqual(self.disk(), before)

    def test_once_audited_capture_no_command_rollup_clock_change_or_write(self):
        before = self.disk()
        restored = evidence.offline_service(json.loads(self.raw))
        original = (restored.machine.export_journal(), copy.deepcopy(restored.overlay_entries),
                    copy.deepcopy(restored.receipts), restored.machine.state_digest())
        forbidden = AssertionError('unexpected execution or rollup')
        with patch.object(audit, 'capture_workspace', wraps=audit.capture_workspace) as capture_once, \
                patch.object(audit, 'audit_workspace_bytes', wraps=audit.audit_workspace_bytes) as check, \
                patch.object(evidence, 'offline_service', return_value=restored) as restore, \
                patch.object(store.FileWorkspace, 'open', side_effect=forbidden), \
                patch.object(CapitalService, 'execute', side_effect=forbidden), \
                patch.object(CapitalService, 'overlay_command', side_effect=forbidden), \
                patch.object(CapitalService, 'terms_portfolio', side_effect=forbidden), \
                patch.object(overlay, 'advance_entries', side_effect=forbidden):
            report = agenda.report_workspace(self.directory)
            self.assertEqual(report['status'], 'COMPLETE')
            detached = copy.deepcopy(report)
            with patch('builtins.open', side_effect=forbidden), patch('socket.socket', side_effect=forbidden):
                self.assertEqual(agenda.render_report(report), agenda.render_report(report))
            self.assertEqual(detached, report)
            capture_once.assert_called_once_with(self.directory)
            check.assert_called_once_with(self.raw, workspace=store.FILE_NAME)
            restore.assert_called_once_with(json.loads(self.raw))
        self.assertEqual(self.disk(), before)
        self.assertEqual(original, (restored.machine.export_journal(), restored.overlay_entries,
                                    restored.receipts, restored.machine.state_digest()))
        self.assertEqual(overlay.fold(restored.overlay_entries)['sim_day'], 50)
        self.assertEqual(report, agenda.report_workspace(self.directory))
        for key in ('execution_authorized', 'funds_executed', 'workspace_mutated', 'lock_taken'):
            self.assertIs(report[key], False)
        for token in ('_krw', 'forecast', 'priority_score', 'scheduler'):
            self.assertNotIn(token, json.dumps(report))

    def test_semantic_grouped_static_html_escapes_case_anchor_and_condition(self):
        report = agenda.report_bytes(self.raw)
        hostile = '</code><script>alert(1)</script><img src="https://bad.invalid" onerror="x"> & 한글'
        row = report['events'][0]
        row['advance_id'] = row['condition'] = row['anchor']['draw']['operation_id'] = hostile
        html = agenda.render_report(report)
        page = Page(html)
        self.assertEqual(page.find('html')[0].attrs['lang'], 'ko')
        self.assertEqual(len(page.find('h1')), 1)
        self.assertIn('SIMULATED', page.root.text)
        self.assertIn('execution_authorized=false', page.root.text)
        self.assertIn('조건부', page.root.text)
        self.assertIn('DEFAULT_NOT_RECORDED', page.root.text)
        self.assertIn('부도 명령이 기록되지 않아', page.root.text)
        self.assertNotIn(hostile, html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn(hostile, page.find('tbody')[0].text)
        self.assertNotIn('url(', html.lower())
        self.assertNotIn('@import', html.lower())
        for tag in ('script', 'img', 'form', 'input', 'button', 'iframe', 'link', 'a', 'object', 'embed'):
            self.assertFalse(page.find(tag))
        self.assertEqual([h.text for h in page.find('h2')[:-1]], ['sim_day 60', 'sim_day 61', 'sim_day 71', '날짜 미확정'])
        tables = page.find('table')
        self.assertEqual([len(t.find('tbody')[0].find('tr')) for t in tables], [1, 1, 1, 2])
        for table in tables:
            self.assertTrue(table.find('caption')[0].text)
            self.assertEqual([th.attrs['scope'] for th in table.find('thead')[0].find('th')], ['col'] * 4)
            for tr in table.find('tbody')[0].find('tr'):
                self.assertEqual(tr.find('th')[0].attrs['scope'], 'row')
                self.assertEqual(len(tr.find('td')), 3)
        self.assertEqual([tr.find('td')[0].find('code')[0].text for tr in page.find('tbody')[-1].find('tr')],
                         ['INTEREST_STOP', 'WRITEOFF_ELIGIBLE'])

    def test_invalid_capture_no_partial_rows_and_read_failure_creates_nothing(self):
        doc = json.loads(self.raw)
        doc['overlay']['overlay_state']['state']['sim_day'] += 1
        doc['overlay']['section_sha256'] = store.section_checksum(doc['overlay'])
        for raw in (None, b'{', b'{"k":0,"k":1}', store.canonical_bytes(doc)):
            report = agenda.report_bytes(raw)
            self.assertEqual((report['status'], report['events']), ('AUDIT_FAILED', None))
            self.assertFalse(report['source']['audit']['ok'])
            page = Page(agenda.render_report(report))
            self.assertIn('AUDIT_FAILED', page.root.text)
            self.assertFalse(page.find('table'))
        missing = self.directory / 'missing'
        self.assertEqual(agenda.report_workspace(missing)['status'], 'AUDIT_FAILED')
        self.assertFalse(missing.exists())

    def test_evidence_digests_and_decision_bindings(self):
        report = agenda.report_bytes(self.raw)
        source = report['source']
        self.assertEqual(source['workspace_sha256'], sha256(self.raw).hexdigest())
        doc = json.loads(self.raw)
        self.assertEqual(source['payload_sha256'], doc['payload_sha256'])
        self.assertEqual(source['state_digest'], doc['payload']['state_digest'])
        self.assertEqual(source['overlay_state_digest'], doc['overlay']['overlay_state']['digest'])
        for name in (agenda.NOTE, FINANCIAL, 'CAPITAL_DEFAULT_RECOVERY.md'):
            self.assertEqual(source['current_local_policy_sha256'][name],
                             sha256(resources.note_path(name).read_bytes()).hexdigest())
        bindings = json.loads((ROOT / 'tests/decision_bindings.json').read_bytes())['entries']
        rows = [r for r in bindings if r['decision_id'] == 'servicing-calendar-decision']
        self.assertCountEqual([r['entry'] for r in rows], agenda.ITEMS)
        self.assertEqual(len(rows), 6)
        for row in rows:
            self.assertEqual(row['bindings'], [
                {'kind': 'module', 'path': 'capital/servicing_calendar.py', 'status': 'CONSUMED'},
                {'kind': 'test_module', 'path': 'tests/test_servicing_calendar.py', 'status': 'CONSUMED'}])


if __name__ == '__main__':
    unittest.main()
