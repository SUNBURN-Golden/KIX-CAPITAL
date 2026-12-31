"""HTML semantics and value fidelity for the disposable recovery comparison."""
import copy
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from capital import recovery_compare, recovery_review as review, store
from capital.service import CapitalService
from tests import test_recovery_compare as fixtures
from tests.test_residual_review import Element, Page

ROOT = Path(__file__).resolve().parents[1]


def nodes(element):
    for node in element.children:
        if isinstance(node, Element):
            yield node
            yield from nodes(node)


def displayed(element):
    """Text available without expanding evidence."""
    if element.tag in ('details', 'head'):
        return ''
    return ''.join(displayed(c) if isinstance(c, Element) else c for c in element.children)


def amounts(element):
    return [n.text for n in element.find('span') if n.attrs.get('class') == 'krw']


def rows(parent, title):
    table, = [t for t in parent.find('table') if t.find('caption')[0].text == title]
    return table.find('tbody')[0].find('tr')


def vector(name):
    directory = fixtures.VECTORS / name
    return recovery_compare.compare_workspace(directory, directory / 'orders.json')


def comparison(book, spec, grants=()):
    raw, context = fixtures.fixture_bytes(*book, spec, grants)
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        fixtures.write_inputs(directory, raw, context, spec)
        return recovery_compare.compare_workspace(directory, directory / 'orders.json')


class RecoveryReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reversal = vector('reversal')
        cls.exhaustion = vector('exhaustion')
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            cls.unsupported = recovery_compare.compare_workspace(directory, directory / 'missing')
            cls.refused = recovery_compare.compare_workspace(fixtures.VECTORS / 'reversal', directory / 'missing')

    def page(self, report):
        html = review.render_report(report)
        page = Page(html)
        self.assertIsInstance(page, HTMLParser)
        self.assertTrue(html.startswith('<!doctype html>'))
        self.assertEqual(page.find('html')[0].attrs['lang'], 'ko')
        self.assertEqual(page.find('meta')[0].attrs, {'charset': 'utf-8'})
        self.assertEqual([h.text for h in page.find('h1')], ['회수 순서 비교'])
        css, = page.find('style')
        for token in ('url(', '@import', '@font-face', 'javascript:'):
            self.assertNotIn(token, css.text.lower())
        self.assertIn(':focus-visible', css.text)
        targets = {}
        depth = 0
        for element in nodes(page.root):
            self.assertIn(element.tag, {
                'html', 'head', 'meta', 'title', 'style', 'body', 'header', 'main', 'nav', 'article',
                'section', 'h1', 'h2', 'h3', 'a', 'p', 'div', 'span', 'strong', 'code', 'dl', 'dt', 'dd',
                'table', 'caption', 'thead', 'tbody', 'th', 'td', 'tr', 'details', 'summary'})
            self.assertFalse(set(element.attrs) - {'lang', 'charset', 'name', 'content', 'id', 'class', 'role',
                                                   'aria-label', 'tabindex', 'scope', 'href'})
            if element.tag in ('h1', 'h2', 'h3'):
                level = int(element.tag[1])
                self.assertLessEqual(level, depth + 1)
                depth = level
            if 'id' in element.attrs:
                target = element.attrs['id']
                self.assertRegex(target, '^[a-z0-9-]+$')
                self.assertNotIn(target, targets)
                targets[target] = element
            if 'href' in element.attrs:
                self.assertEqual(element.tag, 'a')
        for a in page.find('a'):
            self.assertTrue(a.text.strip())
            self.assertRegex(a.attrs['href'], '^#[a-z0-9-]+$')
            self.assertEqual(targets[a.attrs['href'][1:]].attrs['tabindex'], '-1')
        for table in page.find('table'):
            self.assertEqual(table.parent.attrs['tabindex'], '0')
            caption, = table.find('caption')
            self.assertTrue(caption.text.strip())
            header, = table.find('thead')
            body, = table.find('tbody')
            headers = header.find('th')
            self.assertTrue(headers)
            self.assertTrue(all(h.attrs.get('scope') == 'col' and h.text.strip() for h in headers))
            for tr in body.find('tr'):
                self.assertEqual([h.attrs['scope'] for h in tr.find('th')], ['row'])
                self.assertEqual(len(tr.find('td')) + 1, len(headers))
        for label in (report['status'], 'SIMULATED_DISPOSABLE_COMPARISON', 'READ_ONLY_FIXTURE',
                      'provisional=true', 'executionAuthorized=false', 'persisted=false',
                      'funds_executed=false', '우선권이나 승인 효력이 없으며'):
            self.assertIn(label, displayed(page.root))
        return page

    def check_allocation(self, cell, allocation):
        if allocation is None:
            self.assertEqual(amounts(cell), [])
            self.assertIn('배분 없음', displayed(cell))
        else:
            self.assertEqual(amounts(cell), [str(allocation[key]) for key in
                             ('default_interest_krw', 'interest_krw', 'principal_krw')])
            for label in ('연체이자', '약정이자', '원금'):
                self.assertIn(label, displayed(cell))

    def check_steps(self, article, scenario):
        attempts = rows(article, '시도 순서와 배분 (원)')
        self.assertEqual(len(attempts), len(scenario['attempts']))
        for tr, step in zip(attempts, scenario['attempts']):
            ordinal, advance, source, phase = tr.find('th')[0].find('code')
            self.assertEqual((ordinal.text, advance.text, source.text, phase.text),
                             (str(step['ordinal']), step['advance_id'], step['source_id'], step['phase']))
            outcome, limits, recovered, allocation, available, claim = tr.find('td')
            self.assertIn(step['status'], displayed(outcome))
            if step['reason']:
                self.assertIn(step['reason'], displayed(outcome))
            self.assertIn(step['waterfall_step'], outcome.text)
            self.assertIn(step['source_ref']['source_cut'], outcome.text)
            if step['scenario_receipt_ref']:
                self.assertIn(step['scenario_receipt_ref'], outcome.text)
            if step['approval'] is not None:
                for key in ('historical_accepted_krw', 'scenario_accepted_krw', 'prior_accepted_krw',
                            'tested_krw', 'threshold_krw'):
                    self.assertIn(str(step['approval'][key]), amounts(outcome))
            else:
                self.assertIn('확인 요건 미평가', outcome.text)
            quote = step['quote']['amount_krw'] if step['quote'] is not None else None
            self.assertEqual(amounts(limits), [str(n) for n in (step['requested_ceiling_krw'], quote,
                                                               step['candidate_krw']) if n is not None])
            self.assertEqual('미평가' in limits.text, step['candidate_krw'] is None)
            self.assertEqual(amounts(recovered), [str(step['recovery_krw'])])
            self.check_allocation(allocation, step['allocation'])
            for field, cell in (('source_available_krw', available), ('claim_krw', claim)):
                self.assertEqual(amounts(cell), [str(step[k][field]) for k in ('opening', 'closing')])

    def check_summaries(self, article, scenario):
        claims = rows(article, '선지급별 잔여 청구액 (원)')
        self.assertEqual([tr.find('th')[0].text for tr in claims], scenario['order'])
        for tr, advance in zip(claims, scenario['order']):
            record = scenario['advances'][advance]
            phase, amount, allocation, residual = tr.find('td')
            self.assertIn(record['f04_phase'], phase.text)
            self.assertIn(record['recovery_phase'], phase.text)
            self.assertEqual(amount.text, str(record['recovery_krw']))
            self.assertEqual(residual.text, str(record['residual_claim_krw']))
            self.check_allocation(allocation, record['allocation'])
        sources = rows(article, '공유 정산 재원 (원)')
        self.assertEqual(len(sources), len(scenario['sources']))
        for tr, key in zip(sources, sorted(scenario['sources'])):
            source = scenario['sources'][key]
            first = source['opening']
            label, = tr.find('th')
            self.assertIn(key, label.text)
            for value in first['source_ref'].values():
                self.assertIn(value, label.text)
            self.assertEqual(amounts(label), [str(first[k]) for k in (
                'distributed_krw', 'recovery_due_krw', 'historical_advance_recovery_krw',
                'historical_slice_recourse_krw', 'active_holder_krw', 'retained_resolved_holder_krw')])
            expected = [first[k] for k in ('O_eligible_cash_krw', 'C_historical_consumption_krw',
                                           'H_holder_protected_krw', 'available_krw')]
            expected.extend((source['consumption_krw'], source['remainder_krw']))
            self.assertEqual([amounts(td) for td in tr.find('td')], [[str(n)] for n in expected])
            self.assertEqual('소진' in tr.find('td')[-1].text, key in scenario['exhausted_sources'])

    def test_worked_orders_keep_every_step_source_claim_and_signed_delta(self):
        for report in (self.reversal, self.exhaustion):
            with self.subTest(workspace=report['hashes']['workspace_sha256']):
                page = self.page(report)
                summary = rows(page.root, '입력 순서별 결과 (원)')
                self.assertEqual(len(summary), len(report['scenarios']))
                self.assertEqual(len(page.find('article')), len(summary))
                for tr, article, sc in zip(summary, page.find('article'), report['scenarios']):
                    name, = tr.find('a')
                    self.assertEqual(name.text, sc['scenario_id'])
                    self.assertEqual(name.attrs['href'], '#' + article.attrs['id'])
                    order, total, exhausted, refused = tr.find('td')
                    self.assertEqual(order.text, ' → '.join(sc['order']))
                    self.assertEqual(total.text, str(report['totals'][name.text]))
                    self.assertIn(sc['scenario_id'], article.find('h2')[0].text)
                    self.assertEqual([item.text for item in exhausted.find('code')], sc['exhausted_sources'])
                    self.assertEqual([p.text for p in refused.find('p')],
                                     [f'{key} {n}건' for key, n in sorted(sc['refusals'].items())])
                    self.check_steps(article, sc)
                    self.check_summaries(article, sc)
                diff, = report['pairwise_deltas']
                expected = [str(diff['total_recovery_krw'])]
                for section, fields in (('advances', ('recovery_krw', 'residual_claim_krw')),
                                        ('sources', ('consumption_krw', 'remainder_krw'))):
                    for key in sorted(diff[section]):
                        expected.extend(str(diff[section][key][field]) for field in fields)
                section, = [s for s in page.find('section') if s.attrs.get('id') == 'deltas']
                self.assertEqual(amounts(section), expected)
                self.assertIn(diff['earlier'] + ' − ' + diff['later'], section.text)
                for word in ('추천', '최적', 'winner', 'recommended'):
                    self.assertNotIn(word, page.root.text.lower())
        first = self.page(self.exhaustion).find('article')[0]
        self.assertIn('SOURCE_EXHAUSTED', displayed(first))
        self.assertIn('BENEFICIARY_MISMATCH', displayed(first))
        self.assertIn('변동 없음', displayed(first))
        self.assertIn('거절 없음', displayed(self.page(self.reversal).root))

    def test_four_orders_and_all_six_pairs_are_never_sorted_by_id_or_amount(self):
        book = fixtures.build_fixture(historical_use=10_000)
        spec = fixtures.orders(*book[2:])
        a, b, c = fixtures.A, fixtures.B, fixtures.OUTSIDE
        spec['advances'].append({'advance_id': c, 'attempts': [{'source_id': 'S', 'requested_ceiling_krw': 10_000}]})
        names = ['last', 'next', 'alt', 'alpha']
        spec['scenarios'] = [{'scenario_id': key, 'order': order}
                             for key, order in zip(names, ([b, c, a], [a, b, c], [c, b, a], [b, a, c]))]
        report = comparison(book, spec, [fixtures.grant(a, 'S', 80_000), fixtures.grant(b, 'S', 80_000),
                                         fixtures.grant(c, 'S', 10_000), fixtures.grant(b, 'S', 40_000)])
        self.assertEqual(list(report['totals'].values()), [90_000, 120_000, 90_000, 90_000])
        page = self.page(json.loads(store.canonical_bytes(report)))
        self.assertEqual([row.find('a')[0].text for row in rows(page.root, '입력 순서별 결과 (원)')], names)
        self.assertEqual([a.find('h2')[0].text for a in page.find('article')], ['시나리오 · ' + name for name in names])
        section, = [s for s in page.find('section') if s.attrs.get('id') == 'deltas']
        self.assertEqual([h.text for h in section.find('h3')],
                         ['last − next', 'last − alt', 'last − alpha', 'next − alt', 'next − alpha', 'alt − alpha'])
        self.assertEqual(len(section.find('table')), 6)
        self.assertEqual([amounts(p) for p in section.find('p') if amounts(p)],
                         [[str(d['total_recovery_krw'])] for d in report['pairwise_deltas']])

    def test_baseline_receipts_and_simulated_receipts_remain_distinct(self):
        report = self.exhaustion
        page = self.page(report)
        baseline = page.find('section')[0]
        self.assertIn('기록된 근거', displayed(baseline))
        self.assertIn(report['hashes']['workspace_sha256'], displayed(baseline))
        for digest in report['hashes'].values():
            self.assertIn(digest, baseline.text)
        recorded = report['recorded_receipts']
        for row in recorded['f04']:
            self.assertIn(row['operation_id'], baseline.text)
            self.assertIn(row['sha256'], baseline.text)
        for row in recorded['overlay']:
            self.assertIn(row['overlay_id'], baseline.text)
            self.assertIn(row['entry_sha256'], baseline.text)
        self.assertIn('outside-recovery', baseline.text)
        for article, scenario in zip(page.find('article'), report['scenarios']):
            self.assertNotIn('outside-recovery', article.text)
            self.assertIn('SIMULATED_SCENARIO_RECEIPT', displayed(article))
            for key in ('starting_f04_digest', 'starting_overlay_digest', 'closing_f04_digest',
                        'closing_overlay_digest', 'scenario_receipts_sha256'):
                self.assertIn(scenario[key], article.text)
            receipt_rows = rows(article, '시나리오 사본의 영수증 (원)')
            self.assertEqual(len(receipt_rows), len(scenario['scenario_receipts']))
            for row, receipt in zip(receipt_rows, scenario['scenario_receipts']):
                self.assertNotIn(receipt['operation_id'], baseline.text)
                self.assertEqual(row.find('th')[0].text, receipt['operation_id'])
                self.assertEqual(amounts(row), [str(receipt['entry']['amount_krw'])])
                self.assertIn(receipt['outcome'], row.text)

    def test_interest_allocation_and_post_writeoff_null_are_distinct(self):
        for written in (False, True):
            book = fixtures.build_fixture(accrue=True, writeoff=written)
            report = comparison(book, fixtures.orders(*book[2:], a=5000),
                                [fixtures.grant(fixtures.A, 'S', 5000), fixtures.grant(fixtures.B, 'S', 80000)])
            page = self.page(report)
            article = page.find('article')[0]
            first = rows(article, '시도 순서와 배분 (원)')[0]
            self.check_steps(article, report['scenarios'][0])
            self.check_summaries(article, report['scenarios'][0])
            allocation = first.find('td')[3]
            if written:
                self.assertIn('상각 후 배분 없음', allocation.text)
                self.assertEqual(amounts(allocation), [])
            else:
                self.assertEqual(amounts(allocation), ['328', '920', '3752'])

    def test_complete_with_no_receipts_or_exhaustion_and_unevaluated_steps(self):
        book = fixtures.build_fixture(holder=0, primary_cash=30000)
        report = comparison(book, fixtures.orders(*book[2:]))
        self.assertEqual(report['status'], 'COMPLETE')
        page = self.page(report)
        self.assertIn('소진 없음', displayed(page.root))
        for article, sc in zip(page.find('article'), report['scenarios']):
            self.check_steps(article, sc)
            self.assertIn('발생한 모의 영수증 없음', displayed(article))
            self.assertIn('RECOVERY_WATERFALL_ORDER', displayed(article))
            self.assertIn('APPROVAL_EVIDENCE_MISSING', displayed(article))
            self.assertIn('후보 미평가', displayed(article))
            self.assertEqual(sc['scenario_receipts'], [])
            self.assertEqual(sc['total_recovery_krw'], 0)

    def test_refused_and_unsupported_preserve_diagnostics_and_withhold_totals(self):
        for expected, report in (('REFUSED', self.refused), ('UNSUPPORTED', self.unsupported)):
            self.assertEqual(report['status'], expected)
            page = self.page(report)
            self.assertIn(report['reason'], displayed(page.root))
            self.assertIn('비교 결과 없음', displayed(page.root))
            self.assertNotIn('모의 회수 합계', page.root.text)
            self.assertFalse(page.find('table'))
            self.assertFalse(page.find('article'))
            self.assertFalse(amounts(page.root))
            self.assertIn('감사 결과가 없습니다', page.root.text)
        self.assertIn(self.refused['hashes']['workspace_sha256'], displayed(self.page(self.refused).root))

    def test_late_missing_quote_preserves_audited_baseline_only(self):
        book = fixtures.build_fixture(primary_cash=30_000)
        with patch.object(fixtures.recovery, 'source_quotes', return_value=[]):
            report = comparison(book, fixtures.orders(*book[2:]))
        self.assertEqual(report['status'], 'UNSUPPORTED')
        self.assertTrue(report['audit']['ok'])
        page = self.page(report)
        self.assertIn('PRIMARY_QUOTE_UNAVAILABLE', displayed(page.root))
        self.assertIn('outside-recovery', page.root.text)
        self.assertNotIn('SIMULATED_SCENARIO_RECEIPT', page.root.text)
        self.assertFalse(page.find('article'))
        self.assertFalse(page.find('nav'))

    def test_hostile_text_never_becomes_html_attributes_or_commands(self):
        hostile = '</code><script>go()</script><img src="//bad.invalid" onerror="post()">&\' 한글'
        raw = json.dumps(self.exhaustion)
        for token in ('a-first', 'sim-b', 'S', 'BENEFICIARY_MISMATCH', 'outside-recovery'):
            raw = raw.replace(json.dumps(token), json.dumps(token + hostile))
        report = json.loads(raw)
        page = self.page(report)
        self.assertIn(hostile, displayed(page.root))
        self.assertIn(hostile, page.find('section')[0].text)
        html = review.render_report(report)
        self.assertNotIn(hostile, html)
        for entity in ('&lt;script&gt;', '&quot;', '&#x27;', '&amp;'):
            self.assertIn(entity, html)
        diagnostic = dict(self.refused, reason=hostile + '\ud800\u202e')
        self.assertIn(hostile + r'\ud800\u202e', displayed(self.page(diagnostic).root))

    def test_no_io_rehearsal_or_mutation_and_no_recomputed_financial_values(self):
        report = copy.deepcopy(self.reversal)
        # Deliberately unrelated sentinel values make recomputation observable.
        scenario = report['scenarios'][0]
        first = scenario['attempts'][0]
        first['candidate_krw'] = 9007199254740993
        first['closing']['claim_krw'] = 987654321
        scenario['advances'][fixtures.A]['allocation']['interest_krw'] = 7654321
        report['pairwise_deltas'][0]['total_recovery_krw'] = -123456789
        before = copy.deepcopy(report)
        forbidden = AssertionError('unexpected side effect')
        with patch('builtins.open', side_effect=forbidden), patch('socket.socket', side_effect=forbidden), \
                patch.object(CapitalService, 'execute', side_effect=forbidden), \
                patch.object(CapitalService, 'overlay_command', side_effect=forbidden), \
                patch.object(recovery_compare, 'compare_workspace', side_effect=forbidden), \
                patch.object(recovery_compare, 'pairwise', side_effect=forbidden):
            html = review.render_report(report)
            self.assertEqual(html, review.render_report(report))
            self.assertEqual(html, review.render_report(json.loads(store.canonical_bytes(report))))
        self.assertEqual(report, before)
        cash = amounts(Page(html).root)
        for value in ('9007199254740993', '987654321', '7654321', '-123456789'):
            self.assertIn(value, cash)

    def test_cli_file_and_stdin_are_identical_and_leave_source_unchanged(self):
        raw = store.canonical_bytes(self.exhaustion)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'comparison.json'
            path.write_bytes(raw)
            before = path.stat()
            for source, seed in ((str(path), '1'), ('-', '231')):
                proc = subprocess.run([sys.executable, '-m', 'capital.recovery_review', '--report', source],
                                      input=raw if source == '-' else b'', capture_output=True, cwd=ROOT, timeout=10,
                                      env={**os.environ, 'PYTHONHASHSEED': seed, 'PYTHONIOENCODING': 'ascii'})
                self.assertEqual((proc.returncode, proc.stderr), (0, b''))
                self.assertEqual(proc.stdout, review.render_report(self.exhaustion).encode() + b'\n')
            self.assertEqual(list(Path(tmp).iterdir()), [path])
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual((before.st_mode, before.st_mtime_ns), (path.stat().st_mode, path.stat().st_mtime_ns))

    def cli(self, raw, *args):
        stdin, stdout, stderr = Mock(buffer=io.BytesIO(raw)), Mock(buffer=io.BytesIO()), io.StringIO()
        with patch.object(sys, 'stdin', stdin), patch.object(sys, 'stdout', stdout), patch.object(sys, 'stderr', stderr):
            code = review.main(list(args))
        return code, stdout.buffer.getvalue(), stderr.getvalue()

    def test_cli_diagnostics_malformed_json_and_misuse(self):
        for report in (self.refused, self.unsupported):
            code, output, error = self.cli(store.canonical_bytes(report), '--report', '-')
            self.assertEqual((code, error), (1, ''))
            self.assertEqual(output, review.render_report(report).encode() + b'\n')
        raw = store.canonical_bytes(self.reversal)
        for invalid in (b'[]', b'{', b'null', b'\xff', b'{"provisional":true,' + raw[1:],
                        b'{"invalid":NaN}', b'{"status":"<script>"}', b'{}'):
            code, output, error = self.cli(invalid, '--report', '-')
            self.assertEqual((code, output), (1, b''))
            self.assertNotIn('<script>', error)
        for args in ((), ('--report', '-', '--report', '-'), ('--workspace', 'dir', '--spec', 'spec'),
                     ('--report', '-', '--output', 'page.html')):
            with self.assertRaises(SystemExit) as error:
                self.cli(raw, *args)
            self.assertEqual(error.exception.code, 2)

    def test_malformed_reports_never_present_authority_or_crossed_receipts(self):
        for field, value in (
                ('contract', 'other'), ('provisional', 1), ('persisted', True), ('funds_executed', True),
                ('executionAuthorized', True), ('audit.ok', False), ('scenarios', []),
                ('hashes.workspace_sha256', None), ('pairwise_deltas', []),
                ('scenarios.0.starting_overlay_digest', 'a' * 64),
                ('scenarios.0.attempts.0.ordinal', True), ('scenarios.0.attempts.0.status', 'POSTED'),
                ('scenarios.0.attempts.0.scenario_receipt_ref', 'outside-recovery'),
                ('scenarios.0.attempts.0.quote.executionAuthorized', True),
                ('scenarios.0.attempts.0.recovery_krw', False), ('scenarios.0.attempts.0.allocation', None),
                ('scenarios.0.sources.S.remainder_krw', 0.0), ('scenarios.0.scenario_receipts', []),
                ('scenarios.0.scenario_receipts.0.persisted', True), ('scenarios.0.scenario_receipts.0.label', 'REAL'),
                ('scenarios.0.scenario_receipts.0.executionAuthorized', True),
                ('scenarios.0.scenario_receipts.0.entry.advance_id', fixtures.B)):
            with self.subTest(path=field):
                report = copy.deepcopy(self.reversal)
                target = report
                keys = field.split('.')
                for name in keys[:-1]:
                    target = target[int(name)] if name.isdigit() else target[name]
                target[keys[-1]] = value
                with self.assertRaises(ValueError):
                    review.render_report(report)
                self.assertEqual(self.cli(store.canonical_bytes(report), '--report', '-')[:2], (1, b''))
        with self.assertRaises(ValueError):
            review.render_report(dict(self.unsupported, totals=self.reversal['totals']))


if __name__ == '__main__':
    unittest.main()
