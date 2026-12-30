"""Static fences and loopback HTTP parity checks for interest-trace-desk (SIMULATED)."""
from __future__ import annotations

import copy
import json
import re
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from capital.server import make_server
from capital.terms import DecisionNoteTermsPolicy
from tests.browser.helpers.interest_trace_server import seed_workspace, verify_seeded
from tests.facade_schema import load_contract, validate

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / 'capital' / 'static' / 'app.js').read_text(encoding='utf-8')
INDEX_HTML = (ROOT / 'capital' / 'static' / 'index.html').read_text(encoding='utf-8')
STYLE_CSS = (ROOT / 'capital' / 'static' / 'style.css').read_text(encoding='utf-8')
HANDBOOK = (ROOT / 'docs' / 'OPERATOR_HANDBOOK_KO.md').read_text(encoding='utf-8')

FORBIDDEN_SINKS = (
    'innerHTML', 'outerHTML', 'insertAdjacentHTML', 'eval(', 'new Function',
    'document.write', "setAttribute('style'", 'setAttribute("style"', '.style.',
)
FORBIDDEN_MATHS = (
    'BigInt', 'Math.', 'Number(', 'parseInt', 'parseFloat', 'toFixed', '.reduce(', 'Intl.',
    ' * ', ' / ', ' % ', '||0', '|| 0', '??0', '?? 0',
)
FORBIDDEN_IO = (
    'setInterval', 'setTimeout', 'method:', "'POST'", '"POST"', 'fetch(',
    "'/api/commands", '"/api/commands', "'/api/overlay", '"/api/overlay',
)


def trace_block():
    start = APP_JS.index('// INTEREST TRACE BEGIN')
    end = APP_JS.index('// INTEREST TRACE END')
    return APP_JS[start:end]


def trace_section_html():
    start = INDEX_HTML.index('<section id="desk-interest-trace"')
    end = INDEX_HTML.index('<section id="desk-slices"', start)
    return INDEX_HTML[start:end]


class InterestTraceDeskStaticTests(unittest.TestCase):
    def test_trace_js_block_has_no_sinks_math_posts_or_timers(self):
        block = trace_block()
        for token in (*FORBIDDEN_SINKS, *FORBIDDEN_MATHS, *FORBIDDEN_IO):
            self.assertNotIn(token, block, token)
        code_only = re.sub(r'//[^\n]*|"[^"\n]*"|\'[^\'\n]*\'|`[^`]*`', '', block)
        self.assertNotRegex(code_only, r'\s[+*/%]\s|\s-\s')
        paths = re.findall(r'request\(([^\n;]+)', block)
        self.assertEqual(len(paths), 1)
        self.assertIn('/api/cases/${encodeURIComponent(id)}/interest-trace?instance_id=', paths[0])

    def test_trace_js_enforces_role_gates_validation_and_lifecycle_hooks(self):
        block = trace_block()
        for needle in (
            "['organizer','auditor'].includes(currentRole())",
            'state?.auth?.role===currentRole()',
            "can('projection:read')",
            'function traceValid(',
            'function traceCut(',
            'desk?.overlay||desk?.recoveryOverlay||desk?.snapshot?.cut',
            'overlayCut:traceCut(capturedDesk)',
            'traceStatusBlock',
            'traceComp',
            'traceFrac',
            'fmtRaw',
            'fmtKrw',
            'function navigateTraceEvidence(',
            'function syncInterestTrace(',
            'function invalidateInterestTrace(',
            'function updateTraceControls(',
            "dataset.evidenceSelected='true'",
        ):
            self.assertIn(needle, block, needle)
        refresh_body = APP_JS.split('function refresh(){', 1)[1].split('}', 1)[0]
        self.assertIn("typeof invalidateInterestTrace==='function'&&invalidateInterestTrace('refresh');", refresh_body)
        self.assertIn('invalidateComparison();', refresh_body)
        desk_fence_body = APP_JS.split('function deskFence(){', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('updateTraceControls();', desk_fence_body)
        self.assertNotIn('loadInterestTrace', desk_fence_body)
        self.assertNotIn('syncInterestTrace', desk_fence_body)
        render_desk_body = APP_JS.split('function renderDesk(){', 1)[1].split('\n}\n', 1)[0]
        self.assertTrue(render_desk_body.lstrip().startswith('syncInterestTrace();'))
        update_route_body = APP_JS.split('function updateDeskRoute(){', 1)[1].split('\n}\n', 1)[0]
        self.assertIn("invalidateInterestTrace('nav');", update_route_body)
        role_handler = APP_JS.split("$('role').addEventListener('change',", 1)[1].split('\n});\n', 1)[0]
        self.assertIn("invalidateInterestTrace('role');", role_handler)
        timeline_fn = APP_JS.split('function timelineRows(', 1)[1].split('function paintDeskTimeline(', 1)[0]
        self.assertIn("Object.hasOwn(payload,'advance_id')?payload.advance_id:payload.advance_ref", timeline_fn)
        self.assertIn("key!=='advance_ref'", timeline_fn)

    def test_markup_and_styles_preserve_accessibility_order_and_readonly_bounds(self):
        self.assertLess(INDEX_HTML.index('id="desk-timeline-region"'), INDEX_HTML.index('id="desk-interest-trace"'))
        self.assertLess(INDEX_HTML.index('id="desk-dossier-result"'), INDEX_HTML.index('id="desk-interest-trace"'))
        self.assertLess(INDEX_HTML.index('id="desk-interest-trace"'), INDEX_HTML.index('id="desk-slices"'))
        panel = trace_section_html()
        for needle in (
            'aria-labelledby="desk-interest-trace-title"',
            'data-state="idle"',
            'SIMULATED',
            'UNVERIFIED_ASSERTED',
            'id="desk-trace-open" type="button"',
            'id="desk-trace-close" type="button"',
            'id="desk-trace-status" role="status" aria-live="polite" aria-atomic="true"',
            'id="desk-trace-body" hidden aria-busy="false"',
            'id="desk-trace-cut"',
            'id="desk-trace-totals"',
            'id="desk-trace-diagnostics"',
            'id="desk-trace-segments"',
            'id="desk-trace-payments"',
            'id="desk-trace-events"',
            'id="desk-trace-nav-status" role="status" aria-live="polite" aria-atomic="true"',
            'id="desk-trace-drilldown" hidden tabindex="-1"',
            'id="desk-trace-drilldown-json"',
            'id="desk-trace-raw"',
            'role="region"',
            'tabindex="0"',
        ):
            self.assertIn(needle, panel, needle)
        for forbidden in ('<form', '<input', 'data-op=', 'style=', 'onclick=', 'onchange='):
            self.assertNotIn(forbidden, panel, forbidden)
        self.assertNotRegex(panel, r'tabindex="[1-9]')
        for css_needle in (
            '#desk-interest-trace',
            '#desk-interest-trace .table-wrap',
            '#desk-interest-trace :focus-visible',
            '[data-evidence-selected="true"]',
            '@media(max-width:680px)',
        ):
            self.assertIn(css_needle, STYLE_CSS, css_needle)

    def test_handbook_documents_interest_trace_desk_boundaries(self):
        handbook = (ROOT / 'docs' / 'OPERATOR_HANDBOOK_KO.md').read_text(encoding='utf-8')
        self.assertIn('<!-- handbook-section:interest-trace-desk -->', handbook)
        start = handbook.index('<!-- handbook-section:interest-trace-desk -->')
        section = handbook[start:handbook.index('<!-- /handbook-section -->', start)]
        for needle in (
            '### interest-trace-desk',
            'GET /api/cases/{advance_id}/interest-trace',
            'projection:read',
            'SIMULATED',
            'UNVERIFIED_ASSERTED',
            'NOT_BOUND',
            'NO_POSTINGS_YET',
            'NOT_DRAWN',
            '375px',
            'tests/test_interest_trace_desk.py',
            'tests/browser/interest-trace-desk.spec.cjs',
        ):
            self.assertIn(needle, section, needle)


class InterestTraceDeskHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='kix-trace-desk-http-')
        self.workspace = Path(self.tmp.name) / 'workspace'
        seed_workspace(str(self.workspace))
        self.server = make_server(0, workspace=str(self.workspace))
        self.worker = threading.Thread(target=self.server.serve_forever)
        self.worker.start()
        self.service = self.server.service
        verify_seeded(self.service)
        self.tokens = {'organizer': self.call('/api/state')[1]['local_token']}
        for role in ('auditor', 'observer', 'agent'):
            self.tokens[role] = self.call('/api/session', role=role, token=self.tokens['organizer'])[1]['local_token']

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(timeout=5)
        self.assertFalse(self.worker.is_alive())
        self.tmp.cleanup()

    def call(self, path, token=None, role=None):
        client = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            headers = {}
            if token:
                headers['X-Capital-Token'] = token
            if role:
                headers['Content-Type'] = 'application/json'
            client.request('POST' if role else 'GET', path,
                           json.dumps({'role': role}) if role else None, headers)
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def test_role_gates_schema_and_evidence_manifest_parity_leave_workspace_unchanged(self):
        frozen = copy.deepcopy((
            self.service._frozen(),
            self.service.case_fixtures,
            self.service.producer.snapshot_inputs(),
        ))
        files = {p.name: p.read_bytes() for p in self.workspace.iterdir()}
        contract = load_contract()
        cases = ('sim-trace-repay', 'sim-trace-carry', 'sim-trace-recovery', 'sim-trace-empty', 'sim-trace-undrawn')

        status, manifest = self.call('/api/export/manifest', token=self.tokens['auditor'])
        self.assertEqual(status, 200)
        self.assertEqual(manifest['format'], 'KIX_CAPITAL_EXPORT_MANIFEST_V3')
        journal_entries = manifest['sections']['journal']['body']['entries']
        receipts = manifest['sections']['receipts']['body']['receipts']
        overlay_journal = manifest['sections']['overlay']['body']['journal']

        for cid in cases:
            path = f'/api/cases/{cid}/interest-trace?instance_id={self.service.instance_id}'
            org_code, org_body = self.call(path, token=self.tokens['organizer'])
            aud_code, aud_body = self.call(path, token=self.tokens['auditor'])
            self.assertEqual((org_code, aud_code), (200, 200), cid)
            self.assertEqual(org_body, aud_body, cid)
            validate(org_body, {'$ref': '#/definitions/interest_trace'}, contract)
            self.assertEqual(org_body['cut']['overlay_state_digest'],
                             manifest['sections']['overlay']['body']['overlay_state_digest'])
            for item in (*org_body['segments'], *org_body['payments'], *org_body['events']):
                entry = overlay_journal[item['overlay_index']]
                self.assertEqual(entry['overlay_id'], item['overlay_id'])
                self.assertEqual(entry['payload'], item['recorded_payload'])
            for pay in org_body['payments']:
                if pay['f04_journal_row'] is not None:
                    j_idx = pay['f04_journal_row']['journal_index']
                    self.assertEqual(journal_entries[j_idx], pay['f04_journal_row']['entry'])
                    op_id = journal_entries[j_idx]['idempotency_key']
                    self.assertEqual(receipts[op_id]['receipt'], pay['f04_receipt'])
            for denied_role in ('observer', 'agent'):
                code, err = self.call(path, token=self.tokens[denied_role])
                self.assertEqual((code, err['error'], err['permission']),
                                 (403, 'ROLE_FORBIDDEN', 'projection:read'), (cid, denied_role))

        self.assertEqual(frozen, (
            self.service._frozen(),
            self.service.case_fixtures,
            self.service.producer.snapshot_inputs(),
        ))
        self.assertEqual(files, {p.name: p.read_bytes() for p in self.workspace.iterdir()})

    def test_terms_not_bound_cut_matches_snapshot_without_numeric_totals(self):
        unbound_ws = Path(self.tmp.name) / 'workspace_unbound'
        unbound_ws.mkdir()
        (unbound_ws / 'workspace.json').write_bytes((self.workspace / 'workspace.json').read_bytes())
        missing_terms = DecisionNoteTermsPolicy(Path(self.tmp.name) / '__SIMULATED_missing__.md')
        srv = make_server(0, workspace=str(unbound_ws), terms=missing_terms)
        worker = threading.Thread(target=srv.serve_forever)
        worker.start()
        try:
            client = HTTPConnection('127.0.0.1', srv.server_port, timeout=5)
            try:
                client.request('GET', '/api/state')
                st = json.loads(client.getresponse().read())
                headers = {'X-Capital-Token': st['local_token']}
                client.request('GET', f"/api/portfolio/snapshot?instance_id={st['instance_id']}", headers=headers)
                snap = json.loads(client.getresponse().read())
                client.request('GET', f"/api/cases/sim-trace-repay/interest-trace?instance_id={st['instance_id']}", headers=headers)
                trace = json.loads(client.getresponse().read())
            finally:
                client.close()
            self.assertEqual(st['terms']['status'], 'NOT_BOUND')
            self.assertEqual(snap['completeness']['terms'], 'NOT_BOUND')
            self.assertEqual(trace['totals'], {'status': 'NOT_BOUND', 'reason': 'terms not bound'})
            self.assertEqual(trace['cut']['overlay_state_digest'], snap['cut']['overlay_state_digest'])
            self.assertEqual(trace['sim_day'], snap['cut']['sim_day'])
            self.assertTrue(trace['segments'])
            for seg in trace['segments']:
                self.assertEqual(seg['components'], {'status': 'NOT_BOUND', 'reason': 'terms not bound'})
        finally:
            srv.shutdown()
            srv.server_close()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive())


if __name__ == '__main__':
    unittest.main()
