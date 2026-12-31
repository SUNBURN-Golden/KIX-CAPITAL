"""Operator desk: static pins on the browser source. SIMULATED.

The desk adds no server arithmetic and no client money maths. These checks read the shipped
static files; behaviour is covered by tests/browser/operator-desk.spec.cjs.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'capital' / 'static'
APP_JS = (STATIC / 'app.js').read_text(encoding='utf-8')
INDEX = (STATIC / 'index.html').read_text(encoding='utf-8')
STYLE = (STATIC / 'style.css').read_text(encoding='utf-8')
SERVER = (ROOT / 'capital' / 'server.py').read_text(encoding='utf-8')
CSP = ("default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
FORBIDDEN_SINKS = ('innerHTML', 'outerHTML', 'insertAdjacentHTML', 'eval(', 'new Function', 'document.write',
                   "setAttribute('style'", 'setAttribute("style"', '.style.')
FORBIDDEN_MATHS = ('BigInt', 'Math.', 'parseFloat', 'toFixed', '.reduce(', 'parseInt', 'Intl.')


def desk_block():
    start = APP_JS.index('// DESK BEGIN')
    end = APP_JS.index('// DESK END')
    return APP_JS[start:end]


class OperatorDeskStaticTests(unittest.TestCase):
    def test_script_has_no_html_or_code_sinks(self):
        for token in FORBIDDEN_SINKS:
            self.assertFalse(token in APP_JS, token)
        self.assertEqual(re.findall(r'\bFunction\s*\(', APP_JS), [])

    def test_csp_literal_is_unchanged_and_page_has_no_inline_code_or_style(self):
        self.assertIn(CSP, SERVER)
        self.assertEqual(SERVER.count('Content-Security-Policy'), 1)
        self.assertNotRegex(INDEX, r'<script(?![^>]*\bsrc=)')
        self.assertNotRegex(INDEX, r'\sstyle=')
        self.assertNotRegex(INDEX, r'\son[a-z]+=')
        self.assertNotIn('<style', INDEX)

    def test_desk_block_has_no_client_money_maths(self):
        block = desk_block()
        for token in FORBIDDEN_MATHS:
            self.assertFalse(token in block, token)
        # the only arithmetic on the wire is the logical day: to_sim_day = from_sim_day + N
        sums = re.findall(r'[A-Za-z_.\]\)]\s*\+\s*Number\(', block)
        self.assertEqual(len(sums), 1)
        self.assertIn('to_sim_day:from+Number(days)', block)
        for forbidden in (' * ', ' / ', ' % '):
            self.assertFalse(forbidden in block, forbidden)

    def test_desk_reads_server_text_and_uses_the_overlay_command_route(self):
        block = desk_block()
        for needle in ('/api/overlay/commands', "op:'advance_day'", "'/api/overlay'", '/api/export/manifest',
                       '/api/preview/', '/api/underwrite/', 'close_ready', 'proposals',
                       'permissionReason', 'aria-disabled', '/api/portfolio/snapshot?instance_id=', 'covenant.reasons',
                       "covenant.status!=='CLEAR'", 'WATCH', 'BREACH'):
            self.assertTrue(needle in block, needle)
        self.assertIn("navigator.locks.request('kix-capital-writer'", APP_JS)
        self.assertEqual(APP_JS.count("navigator.locks.request('kix-capital-writer'"), 2)
        self.assertIn('operation_id=', APP_JS)

    def test_auditor_panel_is_text_only_and_has_no_command_callbacks(self):
        block = desk_block()
        audit = block[block.index('function paintDeskAudit('):block.index('function renderDesk(')]
        for forbidden in ('request(', 'fetch(', 'onclick', 'command(', 'Number(', *FORBIDDEN_MATHS):
            self.assertNotIn(forbidden, audit)
        for needle in ('after_journal_index', 'desk-audit-chain', 'desk-audit-checks',
                       'READ_ONLY_FIXTURE', 'not executed here', 'python3 -m capital.verify'):
            self.assertIn(needle, INDEX)
        self.assertIn("check.detail??'—'", audit)
        self.assertIn('report.scope.overlay_state_digest===overlay?.overlay_state_digest', audit)
        self.assertIn("currentRole()!=='auditor'", audit)

    def test_repayment_panel_reuses_server_allocation_and_shared_fence(self):
        block = desk_block()
        for needle in ("op:'post_repayment'", 'paymentQuoteValid', 'validatePaymentReceipt',
                       'validatePaymentLookup', 'paymentIdentity()', 'overlay_state_digest',
                       'REPAYMENT_TERMS_NOT_BOUND', 'UNVERIFIED_ASSERTED', 'SIM_UNAPPLIED_MEMO',
                       'paymentCoreValid', 'paymentDrafts', 'payload.advance_ref',
                       'body.allocation.remaining', 'body.fsm_repay'):
            self.assertIn(needle, block)
        self.assertIn("original.op==='post_repayment'", APP_JS)
        self.assertIn("writeFenced('/api/overlay/commands'", block)
        self.assertLess(INDEX.index('id="desk-timeline-region"'), INDEX.index('id="desk-payment-amount"'))
        self.assertIn('id="desk-payment-controls" hidden', INDEX)
        self.assertIn('id="desk-payment-status" role="status" aria-live="polite"', INDEX)
        self.assertIn('실제 기록 배정을 보장하지 않습니다', INDEX)
        self.assertIn('close_gate는 자문', INDEX)

    def test_markup_pins_focus_order_and_roles(self):
        order = ['desk-refresh', 'desk-case', 'desk-days', 'desk-advance', 'desk-overlay-region', 'desk-timeline-region']
        positions = [INDEX.index(f'id="{name}"') for name in order]
        self.assertEqual(positions, sorted(positions))
        self.assertNotRegex(INDEX, r'tabindex="[1-9]')
        self.assertIn('id="desk-forbidden" role="status"', INDEX)
        self.assertIn('<a href="#desk">', INDEX)
        self.assertRegex(INDEX, r'<section class="panel" id="desk" hidden')
        self.assertIn('body.desk-open', STYLE)
        self.assertIn(':focus-visible', STYLE)
        self.assertIn('@media(max-width:480px)', STYLE)

    def test_recovery_panel_uses_existing_commands_and_explicit_simulation_labels(self):
        block = desk_block()
        recovery_panel = block[block.index('const RECOVERY_LABEL='):block.index('function paintDeskTiles(')]
        for needle in ("deskPostRecovery('post_recovery')", "deskPostRecovery('post_writeoff')",
                       'source_ref:{...quote.source_ref}', 'quote_ref:quote.quote_ref',
                       'at_sim_day:deskData.recoveryOverlay.sim_day', 'approvals', 'setoff_declined_reason',
                       'RECOVERY_DRAFT_CHANGED',
                       'sameRecoveryValue(entry.command,command)', 'reserve_step_version',
                       "e.entry_kind==='WRITEOFF'", 'overlay.overlay_state_digest'):
            self.assertIn(needle, recovery_panel)
        self.assertIn('validateRecoveryReceipt(op,original,false)', block)
        for needle in ('SIMULATED controls', 'identity/authentication NOT_BOUND',
                       'not authenticated second-person approval', 'sim-approver-a', 'sim-approver-b'):
            self.assertIn(needle, INDEX)
        self.assertNotRegex(INDEX, r'id="desk-recovery-approval-[ab]"[^>]*\bchecked')
        self.assertNotIn("op:'record_acceleration'", block)
        self.assertNotIn("op:'post_repayment'", recovery_panel)

    def test_receipt_lookups_use_endpoint_permissions_and_preserve_pending_identity(self):
        routing = APP_JS[APP_JS.index('function receiptLookup('):APP_JS.index('function fence(')]
        self.assertIn("const overlay=['advance_day','post_recovery','post_writeoff','post_repayment','extend_maturity'].includes(op);", routing)
        self.assertIn("return {overlay,permission:overlay?'projection:read':'receipt:read'};", routing)
        self.assertIn("storageBlocked||!can(receiptLookup(pending.op).permission)", APP_JS)
        lookup = APP_JS[APP_JS.index("$('recover').onclick="):APP_JS.index("$('new-session').onclick=")]
        self.assertIn('const {overlay,permission}=receiptLookup(original.op);', lookup)
        self.assertLess(lookup.index('if(!can(permission))'), lookup.index('await request('))
        self.assertNotIn("method:'POST'", lookup)
        overlay, legacy = lookup.rsplit('}else{', maxsplit=1)
        self.assertIn('if(overlay){', overlay)
        self.assertIn('`/api/overlay?operation_id=${encodeURIComponent(original.operation_id)}`', overlay)
        self.assertIn('validatePaymentLookup(view,original,current);clearMatching(original);', overlay)
        self.assertIn('validateOverlayLookup(view,original);clearMatching(original);', overlay)
        self.assertIn('`/api/operations/${encodeURIComponent(original.operation_id)}'
                      '?instance_id=${encodeURIComponent(original.instance_id)}`', legacy)
        for branch in (overlay, legacy):
            self.assertIn('clearMatching(original)', branch)



class OperatorReasonTimelineTests(unittest.TestCase):
    def test_timeline_associates_receipts_clock_and_repayment_context(self):
        import json
        import shutil
        import subprocess
        if not shutil.which('node'): self.skipTest('node unavailable')
        function = APP_JS[APP_JS.index('function timelineRows('):APP_JS.index('function paintDeskTimeline(')]
        journal = [{'advance_id': 'sim-a', 'op': 'offer', 'idempotency_key': 'offer'},
                   {'advance_id': 'sim-a', 'op': 'draw', 'idempotency_key': 'draw'}]
        entries = [dict(after_journal_index=2, sim_day=1, kind=kind, payload=payload) for kind, payload in [
            ('clock', {'operator_reason': '<b>clock</b>'}),
            ('repayment', {'advance_ref': 'sim-a', 'operator_reason': '<b>payment</b>'}),
            ('repayment', {'advance_ref': 'sim-other', 'operator_reason': 'other'}),
            ('EXTERNAL_FACT', {'claim_id': 'sim-fixture-a', 'operator_reason': 'case claim'}),
            ('EXTERNAL_FACT', {'claim_id': 'sim-fixture-other', 'operator_reason': 'other claim'}),
            ('EXTERNAL_FACT', {'claim_id': 'sim-unlinked', 'operator_reason': 'unlinked claim'}),
            ('interest', {'advance_id': 'sim-a', 'operator_reason': 5})]]
        journal.append({'advance_id': 'sim-other', 'op': 'offer', 'idempotency_key': 'other-offer'})
        receipts = {key: {'receipt': {'operator_reason': value}} for key, value in [
            ('offer', '<b>offer</b>'), ('other-offer', 'other case'),
            ('refused', 'rejected context'), ('check', 'reconcile context')]}
        manifest = {'sections': {'journal': {'body': {'entries': journal}},
            'receipts': {'body': {'receipts': receipts}},
            'overlay': {'body': {'journal': entries}}}}
        cases = [{'advance_id': 'sim-a', 'claim_id': 'sim-fixture-a'},
                 {'advance_id': 'sim-other', 'settlement_id': 'sim-fixture-other'}]
        proc = subprocess.run(['node', '-e', function + '\nconst manifest=' + json.dumps(manifest) +
            ';const cases=' + json.dumps(cases) +
            ';console.log(JSON.stringify([timelineRows(manifest,cases[0],cases),timelineRows(manifest,null,[]),'
            'receiptsWithoutJournalRows(manifest)]));'],
            capture_output=True, text=True, check=True)
        rows, workspace_rows, unlinked = json.loads(proc.stdout)
        self.assertEqual(dict(unlinked), {key: receipts[key] for key in ('refused', 'check')})
        self.assertEqual([row['cells'][5] for row in rows],
                         ['<b>offer</b>', '—', '<b>clock</b>', '<b>payment</b>', 'case claim', 'unlinked claim', '—'])
        self.assertEqual([row['cells'][5] for row in workspace_rows],
                         ['<b>clock</b>', 'case claim', 'other claim', 'unlinked claim'])
        self.assertTrue(all(len(row['cells']) == 6 for row in rows))
        self.assertTrue(all('operator_reason' not in row['cells'][4] for row in rows))
        self.assertIn('운영자 사유', INDEX)
        self.assertIn('Operator reason', INDEX)

    def test_docs_describe_context_and_privacy_rule(self):
        for name in ['docs/OPERATOR_HANDBOOK_KO.md', 'docs/INTEGRATION.md']:
            text = (ROOT / name).read_text()
            for needle in ['operator_reason', 'not authentication or approval evidence', 'no personal data',
                           'external_facts', 'claim_slice_registry', '65–200']:
                self.assertIn(needle, text, name)
        integration = (ROOT / 'docs/INTEGRATION.md').read_text()
        for route in ('/api/commands', '/api/overlay/commands'):
            self.assertEqual(integration.count(f'- `POST {route}`'), 1)

if __name__ == '__main__':
    unittest.main()
