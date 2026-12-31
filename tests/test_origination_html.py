"""Offline Korean origination review over the audited SIMULATED scenario corpus."""
import copy
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from capital import evidence, origination, origination_html as review, store
from capital.service import CapitalService, digest
from tests.protocol_history import legacy_f04_digest
from tests.test_origination import add_case, disk_cut, workspace
from tests.test_residual_review import Element, Page  # strict stdlib HTMLParser tree
from tests.test_underwriting import write_note

ROOT = Path(__file__).resolve().parents[1]


def nodes(parent):
    for child in parent.children:
        if isinstance(child, Element):
            yield child
            yield from nodes(child)


def visible(node):
    if node.tag in ('details', 'style', 'head'):
        return ''
    return ''.join(visible(child) if isinstance(child, Element) else child for child in node.children)


class OriginationPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.directory = Path(tmp.name)
        workspace(cls.directory)
        cls.report = origination.report_workspace(cls.directory)
        with patch('capital.terms.default_note_path', return_value=cls.directory / 'missing.md'):
            cls.missing = origination.report_workspace(cls.directory)
        cls.failed = origination.report_workspace(cls.directory / 'absent')

    def cli(self, *args, raw=None):
        return subprocess.run([sys.executable, '-m', 'capital.origination_html', *args],
                              cwd=ROOT, env={**os.environ, 'PYTHONIOENCODING': 'ascii'},
                              capture_output=True, input=raw, timeout=30)

    def page(self, report):
        html = review.render_report(report)
        page = Page(html)
        self.assertTrue(html.startswith('<!doctype html>'))
        self.assertEqual(page.find('html')[0].attrs['lang'], 'ko')
        self.assertEqual(page.find('meta')[0].attrs, {'charset': 'utf-8'})
        self.assertEqual([h.text for h in page.find('h1')], ['인출 전 사례 검토'])
        self.assertEqual(len(page.find('style')), 1)
        css = page.find('style')[0].text.lower()
        self.assertIn(':focus-visible', css)
        self.assertIn('overflow-x: auto', css)
        self.assertIn('@media', css)
        for token in ('url(', '@import', '@font-face', 'javascript:'):
            self.assertNotIn(token, css)
        ids = {}
        last_level = 0
        for element in nodes(page.root):
            self.assertIn(element.tag, {
                'html', 'head', 'meta', 'title', 'style', 'body', 'header', 'main', 'nav', 'article',
                'section', 'h1', 'h2', 'h3', 'h4', 'a', 'p', 'div', 'span', 'bdi', 'strong', 'code',
                'ul', 'li', 'dl', 'dt', 'dd', 'table', 'caption', 'thead', 'tbody', 'th', 'td', 'tr',
                'details', 'summary'})
            for k, v in element.attrs.items():
                self.assertIn(k, {'lang', 'charset', 'name', 'content', 'id', 'class', 'scope', 'href',
                                  'aria-labelledby', 'aria-label', 'role', 'tabindex', 'data-result'})
                if k == 'id':
                    self.assertRegex(v, r'^[a-z0-9-]+$')
                    self.assertNotIn(v, ids)
                    ids[v] = element
                if k == 'tabindex':
                    self.assertIn(v, ('0', '-1'))
                if k == 'href':
                    self.assertEqual(element.tag, 'a')
                    self.assertTrue(v.startswith('#'))
            if element.tag in ('h1', 'h2', 'h3', 'h4'):
                depth = int(element.tag[1])
                self.assertLessEqual(depth, last_level + 1)
                last_level = depth
        for link in page.find('a'):
            self.assertTrue(link.text.strip())
            self.assertNotIn('tabindex', link.attrs)
            target = ids[link.attrs['href'][1:]]
            self.assertEqual(target.attrs['tabindex'], '-1')
        for table in page.find('table'):
            self.assertEqual(len(table.find('caption')), 1)
            self.assertTrue(table.find('caption')[0].text)
            self.assertEqual(table.parent.attrs['tabindex'], '0')
            columns = table.find('thead')[0].find('th')
            self.assertTrue(all(h.attrs.get('scope') == 'col' for h in columns))
            for row in table.find('tbody')[0].find('tr'):
                self.assertEqual([h.attrs.get('scope') for h in row.find('th')], ['row'])
                self.assertEqual(len(row.find('td')) + 1, len(columns))
        text = visible(page.root)
        for label in ('SIMULATED', '읽기 전용', 'authentication', 'historical_policy_provenance',
                      'NOT_BOUND', 'funds_executed', 'write_authorized', 'workspace_mutated', report['status']):
            self.assertIn(label, text)
        return page

    def assert_counts(self, page, report):
        cases = report['cases']
        buckets = {node.attrs['data-result']: node for node in page.find('li') if 'data-result' in node.attrs}
        self.assertEqual(len(buckets), 6)
        articles = page.find('article')
        self.assertEqual(len(articles), len(cases))
        for options, field in ((('WOULD_ACCEPT', 'WOULD_REJECT', 'NOT_APPLICABLE'), 'fsm_preview'),
                               (('APPROVE', 'DECLINE', 'NOT_BOUND'), 'underwriting')):
            total = 0
            for key in options:
                expected = [i for i, row in enumerate(cases) if (
                    row[field]['outcome'] if field == 'fsm_preview' else row[field].get('proposal', 'NOT_BOUND')) == key]
                cell = buckets[key]
                count = int(cell.find('strong')[0].text.removesuffix('건'))
                self.assertEqual(count, len(expected))
                total += count
                self.assertEqual([a.attrs['href'] for a in cell.find('a')],
                                 ['#' + articles[expected[0]].attrs['id']] if expected else [])
            self.assertEqual(total, len(cases))

    def test_counts_case_links_and_visible_independent_findings(self):
        page = self.page(self.report)
        self.assert_counts(page, self.report)
        rows = page.find('table')[0].find('tbody')[0].find('tr')
        self.assertEqual(len(rows), 5)
        for row, article, case in zip(rows, page.find('article'), self.report['cases']):
            with self.subTest(case=case['advance_id']):
                self.assertEqual(row.find('a')[0].attrs['href'], '#' + article.attrs['id'])
                self.assertIn(case['advance_id'], article.find('h3')[0].text)
                self.assertEqual(row.find('td')[0].text, str(case['amount']))
                self.assertIn(case['phase'], row.text)
                fsm, advisory, missing = article.find('h4')
                self.assertIn('F04', fsm.text)
                self.assertIn('자문', advisory.text)
                self.assertIn('부족한 근거', missing.text)
                preview, record = case['fsm_preview'], case['underwriting']
                self.assertIn(preview['outcome'], visible(fsm.parent))
                self.assertIn(record['proposal'], visible(advisory.parent))
                if 'reason' in preview:
                    self.assertIn(preview['reason'], visible(fsm.parent))
                else:
                    self.assertIn(str(preview['predicted_exposure']), visible(fsm.parent))
                if record['failed_check']:
                    self.assertIn(record['failed_check'], visible(advisory.parent))
                self.assertIn(record['inputs_digest'], visible(article))
                if preview['settlement_gate'] == 'UNBOUND':
                    self.assertIn('정산 미연결', visible(missing.parent))
                if record['borrowing_base'] is None:
                    self.assertIn('기준액 확인 불가', missing.parent.text)
                for value in [*record['caps_remaining'].values(), *(record['borrowing_base'] or {}).values()]:
                    self.assertIn(str(value), visible(article))
                checks = article.find('tbody')[0].find('tr')
                self.assertEqual(len(checks), 6)
                for tr, check in zip(checks, record['checks']):
                    self.assertIn(check['id'], tr.find('th')[0].text)
                    self.assertIn(check['outcome'], visible(tr))
                    self.assertIn(check['rule'], tr.text)
                    if check['outcome'] == 'FAIL':
                        self.assertIn(check['detail']['reason'], visible(tr))
        opposite = next(r for r in rows if 'sim-policy-decline' in r.text)
        self.assertIn('WOULD_ACCEPT', opposite.text)
        self.assertIn('DECLINE', opposite.text)
        self.assertIn('U3_BORROWING_BASE', opposite.text)
        self.assertIn('동시에 인출', visible(page.root))
        self.assertIn('슬라이스 제약', visible(page.root))

    def test_policy_and_capture_digests_visible_and_saved_digest_may_differ(self):
        document = json.loads((self.directory / store.FILE_NAME).read_bytes())
        service = evidence.offline_service(document)
        try:
            document['payload']['state_digest'] = legacy_f04_digest(service.machine)
        finally:
            service.observability.close()
        document['payload_sha256'] = digest(document['payload'])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / store.FILE_NAME).write_bytes(store.canonical_bytes(document))
            report = origination.report_workspace(tmp)
        self.assertEqual(report['status'], 'COMPLETE')
        source = report['source']
        self.assertNotEqual(source['state_digest'], source['restored_state_digest'])
        text = visible(self.page(report).root)
        policy = source['loaded_policy']
        for key in ('captured_sha256', 'payload_sha256', 'state_digest', 'restored_state_digest',
                    'overlay_state_digest', 'fixtures_digest'):
            self.assertIn(source[key], text)
        for value in (policy['inputs_digest'], policy['terms']['note_sha256'],
                      policy['slice_policy']['policy_digest'], source['vendor_pin']['commit']):
            self.assertIn(value, text)

    def test_negative_cap_and_two_person_rule_remain_visible_as_advice(self):
        service = CapitalService()
        self.addCleanup(service.observability.close)
        amount = service.slice_policy['caps']['single_advance_cap_krw'] + 1
        add_case(service, 'sim-large', 'demo-alpha-arena', amount)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / store.FILE_NAME).write_bytes(store.canonical_bytes(service.storage.load()))
            report = origination.report_workspace(tmp)
        page = self.page(report)
        self.assert_counts(page, report)
        article = page.find('article')[0]
        check = next(row for row in article.find('tr') if 'U4_CONCENTRATION' in row.text)
        self.assertIn('CAP_EXCEEDED', visible(check))
        self.assertIn('remaining_krw = -1', visible(check))
        self.assertIn('two_person_required = true', visible(article))
        self.assertIn('2인 확인 요건', visible(article))

    def test_unbound_mixed_and_empty_inventory_preserve_distinct_coverage(self):
        def omit(block):
            del block['entries']['additional_margin']['value']['beneficiary_payee_map']['fixture-organizer']

        with tempfile.TemporaryDirectory() as tmp:
            note = write_note(Path(tmp), omit)
            with patch('capital.terms.default_note_path', return_value=note):
                partial = origination.report_workspace(self.directory)
            workspace(tmp, mixed=False)
            empty = origination.report_workspace(tmp)
            with patch('capital.terms.default_note_path', return_value=Path(tmp) / 'missing'):
                empty_missing = origination.report_workspace(tmp)
        for report, count in ((partial, 4), (self.missing, 5)):
            page = self.page(report)
            self.assert_counts(page, report)
            self.assertIn('POLICY_EVIDENCE_NOT_BOUND', visible(page.root))
            self.assertEqual(len(page.find('table')), 1 + len(report['cases']) - count)
            for article, case in zip(page.find('article'), report['cases']):
                if case['underwriting']['status'] == 'NOT_BOUND':
                    self.assertIn(case['underwriting']['reason'], visible(article))
                    self.assertIn(case['fsm_preview']['outcome'], visible(article))
                    self.assertIn('NOT_BOUND', article.text)
                    self.assertNotIn('잔여 한도', article.text)
                    self.assertNotIn('APPROVE', article.find('h4')[1].parent.text)
                    self.assertFalse(article.find('table'))
        for report in (empty, empty_missing):
            page = self.page(report)
            self.assert_counts(page, report)
            self.assertIn('전체 0건', visible(page.root))
            self.assertIn('미인출 사례가 없습니다', visible(page.root))
        self.assertEqual((empty['status'], empty_missing['status']), ('COMPLETE', 'INCOMPLETE'))

    def test_failed_audit_and_suppressed_conclusions_do_not_look_empty(self):
        with patch.object(evidence, 'offline_service', side_effect=ValueError('unavailable')):
            suppressed = origination.report_workspace(self.directory)
        with patch.object(origination, '_require_cut', side_effect=ValueError('inventory failed')):
            failed_inventory = origination.report_workspace(self.directory)
        policy_hash = failed_inventory['source']['loaded_policy']['inputs_digest']
        self.assertIn(policy_hash, visible(self.page(failed_inventory).root))
        for report in (self.failed, suppressed, failed_inventory):
            page = self.page(report)
            self.assertIsNone(report['cases'])
            self.assertFalse(page.find('article'))
            self.assertFalse(page.find('table'))
            self.assertNotIn('0건', visible(page.root))
            self.assertIn('표시할 수 없습니다', visible(page.root))
            self.assertIn(report['reasons'][0], visible(page.root))

    def test_hostile_identifiers_and_rules_stay_in_text_only(self):
        hostile = '"><script>1</script><img src="//bad.invalid" onerror="x">&\' 한글'
        raw = json.dumps(self.report, ensure_ascii=False)
        name = 'sim-slice-constrained'
        report = json.loads(raw.replace(name, name + json.dumps(hostile, ensure_ascii=False)[1:-1]))
        source = report['source']
        source['workspace'] = source['audit']['workspace'] = hostile
        case = report['cases'][0]
        case['fsm_preview']['reason'] = hostile
        case['underwriting']['checks'][0]['detail']['reason'] = hostile
        case['underwriting']['checks'][0]['rule'] = '</style>' + hostile
        page = self.page(report)
        self.assertIn(name + hostile, page.find('article')[-1].text)
        self.assertGreaterEqual(visible(page.root).count(hostile), 5)
        self.assertFalse(any(hostile in value for node in nodes(page.root) for value in node.attrs.values()))
        html = review.render_report(report)
        self.assertNotIn(hostile, html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('&quot;', html)
        self.assertIn('&#x27;', html)

    def test_renderer_pure_and_does_not_recompute_reported_values(self):
        report = copy.deepcopy(self.report)
        record = next(c['underwriting'] for c in report['cases'] if c['advance_id'] == 'sim-ready')
        # Presentation copies the reported amount. It cannot derive a replacement from rates.
        record['borrowing_base']['base_krw'] = 123456789
        next(c for c in record['checks'] if c['id'] == 'U3_BORROWING_BASE')['detail']['base_krw'] = 123456789
        before = copy.deepcopy(report)
        with patch('builtins.open', side_effect=AssertionError('I/O')), \
                patch.object(socket, 'socket', side_effect=AssertionError('network')), \
                patch.object(origination, 'report_workspace', side_effect=AssertionError('reread')):
            first = review.render_report(report)
            self.assertEqual(first, review.render_report(report))
        self.assertIn('123456789', first)
        self.assertEqual(report, before)

    def test_malformed_or_inconsistent_reports_rejected_before_output(self):
        for invalid in (None, [], {}, 1, 'COMPLETE'):
            with self.assertRaises(ValueError):
                review.render_report(invalid)
        for field, value in (
                ('format', 'V2'), ('status', 'APPROVED'), ('label', 'REAL'), ('mode', 'LIVE'),
                ('write_authorized', 0), ('funds_executed', True), ('authentication', 'BOUND'),
                ('historical_policy_provenance', 'BOUND'), ('limitations', []), ('cases', []),
                ('source.audit.ok', False), ('source.audit.recon.replay_matched', False),
                ('source.audit.recon.cut', 'a' * 64), ('source.audit.recon.scope.state_digest', 'b' * 64),
                ('source.loaded_policy.inputs_digest', 'bad'), ('source.captured_sha256', None),
                ('source.recorded_sim_day', False), ('source.references.f04.0.index', False),
                ('cases.0.amount', True), ('cases.1.amount', '1'), ('cases.0.phase', 'CLOSED'),
                ('cases.0.advance_id', 'sim-ready'), ('cases.0.claim_id', 'wrong'),
                ('cases.0.source_references.policy_note_sha256', '0' * 64),
                ('cases.0.source_references.fixture_index', -1), ('cases.0.source_references.overlay_indexes', []),
                ('cases.0.fsm_preview.mode', 'COMMAND'), ('cases.0.fsm_preview.reason', None),
                ('cases.0.fsm_preview.workspace_mutated', True), ('cases.0.fsm_preview.outcome', 'ACCEPTED'),
                ('cases.1.fsm_preview.predicted_exposure', False), ('cases.0.underwriting.proposal', 'APPROVE'),
                ('cases.0.underwriting.decided_by_role', 'organizer'), ('cases.0.underwriting.candidate', True),
                ('cases.0.underwriting.kyc_executed', True), ('cases.0.underwriting.underwriting_executed', True),
                ('cases.0.underwriting.observed_state_digest', '1' * 64),
                ('cases.0.underwriting.failed_check', None), ('cases.0.underwriting.checks', []),
                ('cases.0.underwriting.checks.0.id', 'U3_BORROWING_BASE'),
                ('cases.0.underwriting.checks.0.outcome', 'UNKNOWN'),
                ('cases.0.underwriting.checks.0.detail.reason', []),
                ('cases.0.underwriting.caps_remaining.portfolio_krw', 0.25),
                ('cases.1.underwriting.borrowing_base.base_krw', False)):
            with self.subTest(field=field):
                report = copy.deepcopy(self.report)
                keys = field.split('.')
                obj = report
                for key in keys[:-1]:
                    obj = obj[int(key)] if key.isdigit() else obj[key]
                obj[keys[-1]] = value
                with self.assertRaises(ValueError):
                    review.render_report(report)
        for source, change in ((self.report, lambda r: r['cases'].pop()),
                               (self.report, lambda r: r['cases'].reverse()),
                               (self.report, lambda r: r['cases'][0].pop('fsm_preview')),
                               (self.missing, lambda r: r['cases'][0]['underwriting'].update(proposal='APPROVE')),
                               (self.missing, lambda r: r.update(status='COMPLETE', reasons=[])),
                               (self.failed, lambda r: r.update(cases=[]))):
            report = copy.deepcopy(source)
            change(report)
            with self.assertRaises(ValueError):
                review.render_report(report)

    def test_cli_one_workspace_read_and_no_partial_html_on_bad_report(self):
        for report, expected in ((self.report, 0), (self.missing, 1), (self.failed, 1), ({}, 1)):
            out = Mock(buffer=io.BytesIO())
            with patch.object(origination, 'report_workspace', return_value=report) as read, \
                    patch.object(sys, 'stdout', out), patch.object(sys, 'stderr', io.StringIO()):
                self.assertEqual(review.main(['--workspace', str(self.directory)]), expected)
            read.assert_called_once_with(self.directory)
            self.assertEqual(out.buffer.getvalue(), (review.render_report(report).encode() + b'\n') if report else b'')

    def test_cli_portable_stdout_locked_source_and_report_only_parity(self):
        lock = store.FileWorkspace.open(self.directory)
        self.addCleanup(lock.close)
        before = disk_cut(self.directory)
        page = self.cli('--workspace', str(self.directory))
        self.assertEqual((page.returncode, page.stderr), (0, b''))
        self.assertEqual(page.stdout, review.render_report(self.report).encode() + b'\n')
        self.assertEqual(before, disk_cut(self.directory))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'inventory.json'
            raw = store.canonical_bytes(self.report)
            path.write_bytes(raw)
            self.assertEqual(self.cli('--report', str(path)).stdout, page.stdout)
            self.assertEqual(self.cli('--report', '-', raw=raw).stdout, page.stdout)
            self.assertEqual(disk_cut(tmp), {'inventory.json': (path.stat().st_mode & 0o777, raw)})
        missing = self.cli('--workspace', str(self.directory / 'absent'))
        self.assertEqual(missing.returncode, 1)
        self.assertIn(b'AUDIT_FAILED', missing.stdout)
        self.assertFalse((self.directory / 'absent').exists())

    def test_cli_strict_json_and_argument_errors_never_emit_html(self):
        raw = store.canonical_bytes(self.report)
        for invalid in (b'{', b'\xff', b'{"label":"SIMULATED",' + raw[1:], b'{"cases": NaN}',
                        raw.replace(b'WOULD_ACCEPT', b'<script>injected</script>')):
            result = self.cli('--report', '-', raw=invalid)
            self.assertEqual((result.returncode, result.stdout), (1, b''))
            self.assertNotIn(b'injected', result.stderr)
        for args in ((), ('--workspace', 'dir', '--report', '-'), ('--workspace', 'dir', '--output', 'out')):
            result = self.cli(*args)
            self.assertEqual((result.returncode, result.stdout), (2, b''))


if __name__ == '__main__':
    unittest.main()
