"""SIMULATED workspace admission, shared servicing reserve and existing-history checks."""
import copy
import tempfile
import unittest
from unittest.mock import patch

from capital import capacity, observation_record, overlay, recovery, slices
from capital.producer import PinnedFsmProducer
from capital.resources import note_path
from capital.service import ApiError, CapitalService, MAX_OPERATIONS, OPS, digest
from capital.store import FileWorkspace, InMemoryStorage, canonical_bytes
from capital.terms import read_decision_block
from tests.test_claim_slices import recourse, seed
from tests.test_extension import request as extension_request
from tests.test_margin import drawn_then_refunded
from tests.test_overlay import draw_book, run, tick
from tests.test_provider_capture_recon import command as fact, payload
from tests.test_repayment_posting import body as payment


def approval(key):
    return {'operation_id': key, 'op': 'approve', 'advance_id': 'sim-absent', 'args': {}}


def populate(service, receipt_count, entry_count=0):
    """Build earlier history in one save. The clock prefix predates all F04 draws."""
    example = service.execute(dict(approval('old'), instance_id=service.instance_id))
    assert example['outcome'] == 'REJECTED'
    document = service.storage.load()
    receipts = document['payload']['receipts']
    for i in range(len(receipts), receipt_count):
        key = f'old-{i}'
        receipts[key] = {'fingerprint': digest(approval(key)), 'receipt': dict(example, operation_id=key)}
    section = document['overlay']
    if entry_count:
        binding, clock = overlay.advance_entries(
            'history', overlay.empty_state(), 0, to_day=1, reason='SIMULATED', subjects=[],
            binding={'terms_version': service.terms.version, 'status': service.terms.status()['status']})
        clocks = [dict(clock, overlay_id=f'history-{day}', sim_day=day,
                       payload=dict(clock['payload'], from_sim_day=day - 1, to_sim_day=day))
                  for day in range(1, entry_count)]
        section = overlay.build_section([binding, *clocks])
    service.storage.save(document['payload'], overlay=section)


def record(service, key, day, **changes):
    values = payload(sim_day=day, effective_sim_day=day, captured_sim_day=day, **changes)
    return service.overlay_command(fact(service, key, body=values, at_sim_day=day))


class PolicyTests(unittest.TestCase):
    def test_adopted_classes_are_exhaustive_and_only_existing_cases_get_servicing(self):
        block = read_decision_block(note_path(capacity.NOTE))
        commands = block['entries']['command_budget_classes']
        self.assertEqual(commands['status'], 'ADOPTED')
        self.assertIn(overlay.COMMAND_EXTEND, commands['value']['overlay_admission'])
        policy = capacity.load_policy()
        self.assertEqual({op for surface, op in policy.classes if surface == 'facade'}, set(OPS))
        self.assertEqual({op for surface, op in policy.classes if surface == 'overlay'},
                         {*slices.COMMANDS, *recovery.COMMANDS, observation_record.OP,
                          overlay.COMMAND_OP, overlay.COMMAND_REPAY, overlay.COMMAND_EXTEND})
        for (surface, op), kind in policy.classes.items():
            expected = ('ADMISSION' if op in ('offer', 'approve', 'bind_settlement', 'draw',
                                              'register_slice', 'open_slice', 'record_external_fact', 'extend_maturity')
                        else 'MAINTENANCE' if op == 'advance_day' else 'SERVICING')
            self.assertEqual(kind, expected, op)
            self.assertEqual(policy.classify(surface, op, existing_target=False),
                             'MAINTENANCE' if op == 'advance_day' else 'ADMISSION', op)
        self.assertIsNone(policy.classify('facade', 'recognize_claim', existing_target=True))
        self.assertEqual(policy.hard_limits['MAX_OPERATIONS'], MAX_OPERATIONS)
        for key, value in overlay.load_bounds().items():
            if key in overlay.BOUND_NAMES:
                self.assertEqual(policy.hard_limits[key], value)

    def test_thresholds_are_loaded_and_missing_or_inconsistent_policy_fails_closed(self):
        block = read_decision_block(note_path(capacity.NOTE))
        for item in block['entries']:
            changed = copy.deepcopy(block)
            changed['entries'][item]['status'] = 'DEFERRED'
            with self.subTest(item=item), patch.object(capacity, 'read_decision_block', return_value=changed):
                self.assertIsNone(capacity.load_policy())
        with patch.object(capacity, 'read_decision_block', return_value=block):
            limits = block['entries']['receipt_headroom']['value']
            limits['admission_max'] = 1
            self.assertIsNone(capacity.load_policy())
            limits['reserve_count'] = limits['hard_max'] - 1
            s = CapitalService()
            s.execute(dict(approval('first'), instance_id=s.instance_id))
            with self.assertRaisesRegex(ApiError, 'SIMULATION_CAPACITY'):
                s.execute(dict(approval('second'), instance_id=s.instance_id))
        with patch.object(capacity, 'load_policy', return_value=None):
            restored = CapitalService(s.storage)
        self.assertEqual(restored.snapshot()['capacity'], 'NOT_BOUND')
        self.assertTrue(restored.execute(dict(approval('first'), instance_id=restored.instance_id))['transport_duplicate'])
        with self.assertRaisesRegex(ApiError, 'NOT_BOUND'):
            restored.execute(dict(approval('second'), instance_id=restored.instance_id))
        with self.assertRaisesRegex(ApiError, 'NOT_BOUND'):
            tick(restored, 'tick', 0, 1)

    def test_first_slice_needs_both_binding_and_proposal_slots(self):
        block = read_decision_block(note_path(capacity.NOTE))
        limit = block['entries']['overlay_entry_headroom']['value']
        limit.update(admission_max=1, reserve_count=limit['hard_max'] - 1)
        with patch.object(capacity, 'read_decision_block', return_value=block):
            s = CapitalService()
        with self.assertRaises(ApiError) as caught:
            seed.register(s, 'pending', 100)
        self.assertEqual(caught.exception.detail, {'bound': 'OVERLAY_ADMISSION_MAX'})
        self.assertEqual(s.overlay_entries, [])
        self.assertIsNone(s.storage.load())

    def test_local_overrides_cannot_expand_note_limits(self):
        baseline = CapitalService()
        slice_policy = copy.deepcopy(baseline.slice_policy)
        slice_policy['bounds']['max_recourse_entries_per_slice'] += 1
        s = CapitalService(slice_policy=slice_policy,
                           overlay_bounds={k: v + 1 for k, v in baseline.overlay_bounds.items()},
                           repayment_bounds={k: v + 1 for k, v in baseline.repayment_bounds.items()})
        self.assertEqual(s.overlay_bounds, baseline.overlay_bounds)
        self.assertEqual(s.repayment_bounds, baseline.repayment_bounds)
        self.assertEqual(s.slice_policy, baseline.slice_policy)

    def test_rehearsal_bounds_retain_detached_metadata_while_clamping_limits(self):
        adopted = overlay.load_repayment_bounds()
        requested = dict(adopted, amount_max_krw=adopted['amount_max_krw'] + 1,
                         entries_per_advance_max=1, source={'label': 'SIMULATED'})
        effective = CapitalService(repayment_bounds=requested).repayment_bounds
        self.assertEqual(requested['amount_max_krw'], adopted['amount_max_krw'] + 1)
        requested['source']['label'] = 'changed'
        self.assertEqual(effective, dict(adopted, entries_per_advance_max=1, source={'label': 'SIMULATED'}))
        requested['entries_per_advance_max'] = True
        self.assertIsNone(CapitalService(repayment_bounds=requested).repayment_bounds)


class WorkspaceBudgetTests(unittest.TestCase):
    def history(self, receipts, entries, draws=1):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        storage = FileWorkspace.open(temp.name)
        self.addCleanup(storage.close)
        initial = CapitalService(storage)
        for i in range(draws):
            name = chr(ord('a') + i)
            draw_book(initial, advance='sim-' + name, prefix=name, amount=10000)
        populate(initial, receipts, entries)
        saved = storage.path.read_bytes()
        restored = CapitalService(storage)
        self.assertEqual(storage.path.read_bytes(), saved)
        return restored

    def unchanged(self, service, call, bound=None, *, code='SIMULATION_CAPACITY', status=409):
        def capture():
            return (service._frozen(), copy.deepcopy(service.case_fixtures),
                    copy.deepcopy(service.recovery_principals), service.storage.path.read_bytes())
        before = capture()
        with patch.object(service.storage, 'save', side_effect=AssertionError('unexpected publication')), \
                self.assertRaises(ApiError) as caught:
            call()
        self.assertEqual((caught.exception.code, caught.exception.status), (code, status))
        if bound:
            self.assertEqual(caught.exception.detail, {'bound': bound})
        self.assertEqual(capture(), before)
        return caught.exception.detail

    def test_local_preflight_applies_once_per_fresh_receipt_and_never_on_replay(self):
        s = CapitalService()
        offer = dict(instance_id=s.instance_id, operation_id='offer', op='offer',
                     advance_id='sim-a', args={'fixture_id': 'sim-committed', 'amount': 1000})
        missing = dict(approval('missing'), instance_id=s.instance_id)
        with patch.object(PinnedFsmProducer, 'apply', autospec=True, side_effect=PinnedFsmProducer.apply) as apply:
            self.assertEqual(s.execute(offer)['outcome'], 'ACCEPTED')
            self.assertEqual(s.execute(missing)['outcome'], 'REJECTED')
            for request in (offer, missing):
                self.assertTrue(s.execute(request)['transport_duplicate'])
            self.assertEqual([call.kwargs['idempotency_key'] for call in apply.call_args_list], ['offer', 'missing'])
        saved = s.storage.load()['payload']
        self.assertEqual(saved['state_digest'], s.machine.state_digest())
        self.assertEqual([row['idempotency_key'] for row in saved['journal']], ['offer'])
        self.assertEqual(saved['receipts'], s.receipts)

    def test_unmapped_extension_refuses_fresh_request_but_preserves_replay(self):
        s = self.history(9, 0, draws=2)
        s.overlay_command(extension_request(s))
        block = read_decision_block(note_path(capacity.NOTE))
        block['entries']['command_budget_classes']['value']['overlay_admission'].remove(overlay.COMMAND_EXTEND)
        with patch.object(capacity, 'read_decision_block', return_value=block):
            restored = CapitalService(s.storage)
        self.assertIsNone(restored.capacity_policy.classify('overlay', overlay.COMMAND_EXTEND, existing_target=True))
        self.assertTrue(restored.overlay_command(extension_request(restored))['transport_duplicate'])
        self.unchanged(restored, lambda: restored.overlay_command(extension_request(restored, days=21)),
                       code='IDEMPOTENCY_CONFLICT')
        fresh = extension_request(restored, key='extend-b', ref='sim-b')
        self.unchanged(restored, lambda: restored.overlay_command(fresh), code='UNSUPPORTED_OPERATION', status=400)

    def test_receipt_boundary_stored_rejections_and_authorized_replay(self):
        s = self.history(399, 0)
        request = dict(approval('last'), instance_id=s.instance_id)
        self.assertEqual(s.execute(request)['outcome'], 'REJECTED')
        self.assertEqual(s.snapshot()['capacity']['receipts']['status'], 'ADMISSION_CUTOFF')
        for op, args in [('offer', {'fixture_id': 'sim-pending', 'amount': 1}),
                         ('approve', {}), ('bind_settlement', {}), ('draw', {})]:
            with self.subTest(op=op):
                self.unchanged(s, lambda: run(s, op, 'sim-a', 'next', **args), 'RECEIPT_ADMISSION_MAX')
        self.unchanged(s, lambda: run(s, 'close', 'sim-absent', 'next'), 'RECEIPT_ADMISSION_MAX')
        # Equality with zero receipt growth permits an overlay admission.
        record(s, 'fact', 0)
        self.assertEqual(run(s, 'close', 'sim-a', 'next')['outcome'], 'REJECTED')
        self.assertEqual(len(s.receipts), 401)
        self.unchanged(s, lambda: record(s, 'fact2', 0), 'RECEIPT_ADMISSION_MAX')
        self.unchanged(s, lambda: s.overlay_command(extension_request(s)), 'RECEIPT_ADMISSION_MAX')
        self.assertTrue(s.execute(request)['transport_duplicate'])
        self.unchanged(s, lambda: s.execute(request, role='observer'), code='ROLE_FORBIDDEN', status=403)
        self.unchanged(s, lambda: s.execute(dict(request, advance_id='sim-b')), code='IDEMPOTENCY_CONFLICT')
        self.unchanged(s, lambda: run(s, 'close', 'sim-a', 'invalid', bad=True), code='INVALID_ARGUMENTS', status=400)

    def test_overlay_boundary_and_receipt_only_servicing_at_full_overlay(self):
        s = self.history(20, 1799)
        record(s, 'fits', 1798)
        self.assertEqual(len(s.overlay_entries), 1800)
        self.unchanged(s, lambda: record(s, 'over', 1798), 'OVERLAY_ADMISSION_MAX')
        self.assertEqual(run(s, 'offer', 'sim-b', 'fits-r', fixture_id='sim-pending', amount=1)['outcome'], 'ACCEPTED')
        tick(s, 'more', 1798, 1799)
        self.unchanged(s, lambda: run(s, 'approve', 'sim-b', 'over-r'), 'OVERLAY_ADMISSION_MAX')
        self.assertTrue(record(s, 'fits', 1798)['transport_duplicate'])
        self.unchanged(s, lambda: record(s, 'fits', 1798, amount_krw=2), code='FACT_IDEMPOTENCY_CONFLICT')
        full = self.history(20, 2000)
        self.unchanged(full, lambda: record(full, 'over', 1999), 'OVERLAY_MAX_ENTRIES')
        self.unchanged(full, lambda: run(full, 'default', 'sim-a', 'anchor'), 'OVERLAY_MAX_ENTRIES')
        self.assertEqual(run(full, 'repay', 'sim-a', 'repay', sequence=1, amount=1)['outcome'], 'ACCEPTED')
        self.assertEqual((len(full.receipts), len(full.overlay_entries)), (21, 2000))

    def test_old_populated_file_restores_without_migration_or_replenishment(self):
        s = self.history(450, 1850)
        self.assertEqual(s.workspace_status, 'ACTIVE')
        view = s.snapshot()['capacity']
        self.assertEqual(view, s.overlay_state()['capacity']['headroom'])
        for key, remaining in [('receipts', 50), ('overlay_entries', 150)]:
            self.assertEqual(view[key]['status'], 'ADMISSION_CUTOFF')
            self.assertEqual((view[key]['admission_remaining'], view[key]['hard_remaining']), (0, remaining))
        self.unchanged(s, lambda: run(s, 'approve', 'sim-a', 'over'), 'RECEIPT_ADMISSION_MAX')
        self.assertTrue(s.execute(dict(approval('old'), instance_id=s.instance_id))['transport_duplicate'])
        self.assertEqual(run(s, 'default', 'sim-a', 'new-default')['outcome'], 'ACCEPTED')
        reopened = CapitalService(s.storage)
        self.assertEqual((len(reopened.receipts), len(reopened.overlay_entries)), (451, 1851))
        self.assertEqual(reopened._frozen(), s._frozen())

    def test_excess_history_is_preserved_and_unwritable(self):
        for counts in ((501, 0), (450, 2001)):
            with self.subTest(counts=counts):
                s = self.history(*counts)
                self.assertEqual(s.workspace_status, 'WORKSPACE_UNREADABLE')
                self.unchanged(s, lambda: tick(s, 't', 0, 1), code='WORKSPACE_UNREADABLE', status=503)

    def test_coupled_repayment_last_two_slots_and_replay_at_both_hard_limits(self):
        s = self.history(499, 1999)
        request = payment(s, 'principal', 1, day=1998)
        first = s.overlay_command(request)
        self.assertEqual(first['allocation']['principal_krw'], 1)
        self.assertEqual((len(s.receipts), len(s.overlay_entries)), (500, 2000))
        s = CapitalService(s.storage)
        self.assertEqual(s.workspace_status, 'ACTIVE')
        self.assertTrue(all(d['status'] == 'HARD_EXHAUSTED' for d in s.snapshot()['capacity'].values()))
        saved = s.storage.path.read_bytes()
        request['instance_id'] = s.instance_id
        with patch.object(s.producer, 'apply', side_effect=AssertionError('regenerated')):
            self.assertTrue(s.overlay_command(request)['transport_duplicate'])
            self.assertTrue(run(s, 'repay', 'sim-a', first['f04']['operation_id'], amount=1, sequence=1)['transport_duplicate'])
            self.assertTrue(tick(s, 'history-1', 0, 1, 'SIMULATED')['transport_duplicate'])
        self.assertEqual(saved, s.storage.path.read_bytes())
        self.unchanged(s, lambda: s.overlay_command(dict(request, amount_krw=2)), code='IDEMPOTENCY_CONFLICT')
        self.unchanged(s, lambda: tick(s, 'history-1', 0, 1), code='IDEMPOTENCY_CONFLICT')
        self.unchanged(s, lambda: s.overlay_command(dict(request, operation_id='fresh')), 'MAX_OPERATIONS')
        self.assertEqual(self.unchanged(s, lambda: record(s, 'new-fact', 1998)), {'scope': 'external_facts'})
        self.unchanged(s, lambda: tick(s, 'full', 1998, 1999), 'OVERLAY_MAX_ENTRIES')
        self.unchanged(s, lambda: tick(s, 'stale', 0, 1), code='SIM_CLOCK_STALE')

    def test_no_partial_repay_and_interest_only_fits_at_receipt_limit(self):
        s = self.history(500, 1997)
        with patch.object(s.producer, 'apply', side_effect=AssertionError('live repay')):
            self.unchanged(s, lambda: s.overlay_command(payment(s, 'principal', 10, day=1996)), 'MAX_OPERATIONS')
            tick(s, 'post', 1996, 1997)
            result = s.overlay_command(payment(s, 'interest', 1, day=1997))
            self.assertIsNone(result['f04'])
        self.assertEqual((len(s.receipts), len(s.overlay_entries)), (500, 2000))

    def test_repayment_checks_exact_projected_envelope_including_generated_receipt(self):
        s = self.history(450, 2)
        twin = CapitalService(InMemoryStorage.from_envelope(s.storage.load()))
        twin.overlay_command(payment(twin, 'pay', 1, day=1))
        size = len(canonical_bytes(twin.storage.load()))
        s.overlay_bounds['ENVELOPE_MAX_BYTES'] = size - 1
        request = payment(s, 'pay', 1, day=1)
        self.unchanged(s, lambda: s.overlay_command(request), 'ENVELOPE_MAX_BYTES')
        s.overlay_bounds['ENVELOPE_MAX_BYTES'] = size
        s.overlay_command(request)
        self.assertEqual(len(s.storage.path.read_bytes()), size)

    def test_clock_plans_all_interest_and_explicit_writeoff_or_none(self):
        s = self.history(450, 1997, draws=3)
        self.unchanged(s, lambda: tick(s, 'four', 1996, 1997), 'OVERLAY_MAX_ENTRIES')
        s = self.history(450, 1997, draws=2)
        self.assertEqual(len(tick(s, 'three', 1996, 1997)['postings']), 2)
        self.assertEqual(len(s.overlay_entries), 2000)
        s = self.history(450, 1997)
        run(s, 'default', 'sim-a', 'anchor')
        directive = dict(operation_id='wo', advance_ref='sim-a', at_sim_day=2086)
        request = dict(instance_id=s.instance_id, operation_id='clock', op='advance_day',
                       from_sim_day=1996, to_sim_day=2086, reason='SIMULATED', writeoff=directive)
        self.unchanged(s, lambda: s.overlay_command(request), 'OVERLAY_MAX_ENTRIES')
        self.assertEqual(s.overlay_state('wo')['operation']['outcome'], 'UNKNOWN')
        tick(s, 'clock', 1996, 2086)
        self.assertEqual(len(s.overlay_entries), 2000)

    def test_bytes_decision_records_and_day_precede_counts(self):
        s = self.history(500, 0)
        s.overlay_bounds['ENVELOPE_MAX_BYTES'] = len(s.storage.path.read_bytes())
        self.unchanged(s, lambda: run(s, 'approve', 'sim-a', 'over'), 'ENVELOPE_MAX_BYTES')
        s = self.history(450, 2000)
        s.overlay_bounds['DECISION_RECORDS_MAX'] = 1
        self.unchanged(s, lambda: run(s, 'default', 'sim-a', 'anchor'), 'DECISION_RECORDS_MAX')
        s.overlay_bounds['SIM_DAY_MAX'] = 1999
        self.unchanged(s, lambda: tick(s, 'day', 1999, 2000), 'SIM_DAY_MAX')
        s.overlay_bounds['OVERLAY_ENTRY_MAX_BYTES'] = 1
        self.unchanged(s, lambda: tick(s, 'day', 1999, 2000), 'OVERLAY_ENTRY_MAX_BYTES')


class SubordinateLimitsTests(unittest.TestCase):
    def test_generated_margin_event_counts_against_both_overlay_and_decision_limits(self):
        _, s = drawn_then_refunded()
        before = s._frozen(), s.storage.load()
        s.overlay_bounds.update(OVERLAY_MAX_ENTRIES=3, DECISION_RECORDS_MAX=1)
        for bound in ('DECISION_RECORDS_MAX', 'OVERLAY_MAX_ENTRIES'):
            with self.assertRaises(ApiError) as caught:
                tick(s, 'first', 0, 3)
            self.assertEqual(caught.exception.detail, {'bound': bound})
            self.assertEqual((s._frozen(), s.storage.load()), before)
            s.overlay_bounds[bound] += 1
        tick(s, 'first', 0, 3)
        self.assertEqual([e['kind'] for e in s.overlay_entries],
                         [overlay.KIND_TERMS, overlay.KIND_CLOCK, overlay.KIND_INTEREST, overlay.KIND_MARGIN_CALL])

    def test_combined_fact_gate_counts_superseded_entries_only_on_new_fact_writes(self):
        s = CapitalService()
        draw_book(s)
        record(s, 'first', 0)
        record(s, 'next', 0, supersedes_fact_id='first')
        populate(s, 498)
        s = CapitalService(s.storage)
        with self.assertRaises(ApiError) as caught:
            record(s, 'over', 0)
        self.assertEqual(caught.exception.detail, {'scope': 'external_facts'})
        self.assertEqual(run(s, 'repay', 'sim-a', 'service', amount=1, sequence=1)['outcome'], 'ACCEPTED')
        self.assertEqual(CapitalService(s.storage).workspace_status, 'ACTIVE')
        self.assertTrue(record(s, 'first', 0)['transport_duplicate'])

    def test_slice_activation_cannot_spend_reserve_and_recourse_keeps_its_own_ceiling(self):
        source, s = seed.book()
        seed.register(s, 'pending', 100)
        seed.register(s, 'opened', 100, 'demo-alpha-arena')
        seed.open_slice(s, 'opened')
        populate(s, 450)
        s = CapitalService(s.storage, producer=s.producer)
        with self.assertRaises(ApiError) as caught:
            seed.open_slice(s, 'pending')
        self.assertEqual(caught.exception.detail, {'bound': 'RECEIPT_ADMISSION_MAX'})
        seed.post(s, 'void_slice', 'void', slice_id='pending', reason='OPERATOR_WITHDRAWN')
        seed.refund(source, 'demo-alpha-arena', source.view('demo-alpha-arena')['claim']['gross'])
        seed.post(s, 'impair_slice', 'impair', slice_id='opened', reason='REFUND_REDUCED_LINE')
        seed.distribute(source, 'demo-alpha-hall')
        limit = s.slice_policy['bounds']['max_recourse_entries_per_slice']
        for i in range(limit):
            recourse(s, 'opened', 1, key=f'recourse-{i}', source='demo-alpha-hall')
        before = canonical_bytes(s.storage.load())
        with self.assertRaises(ApiError) as caught:
            recourse(s, 'opened', 1, key='over', source='demo-alpha-hall')
        self.assertEqual((caught.exception.code, caught.exception.detail),
                         ('SIMULATION_CAPACITY', {'scope': 'claim_slice_registry'}))
        self.assertEqual(canonical_bytes(s.storage.load()), before)

    def test_restore_checks_full_envelope_and_repayment_bounds_without_operator_context(self):
        s = CapitalService()
        draw_book(s)
        tick(s, 'post', 0, 10)
        for i in range(2):
            s.overlay_command(payment(s, f'p-{i}', 1, day=10))
        document = s.storage.load()
        bounds = dict(s.overlay_bounds, ENVELOPE_MAX_BYTES=len(canonical_bytes(document)) - 1)
        smaller = dict(s.repayment_bounds, entries_per_advance_max=1)
        for options in ({'overlay_bounds': bounds}, {'repayment_bounds': smaller}):
            with self.subTest(options=options):
                storage = InMemoryStorage.from_envelope(document)
                self.assertEqual(CapitalService(storage, **options).workspace_status, 'WORKSPACE_UNREADABLE')
                self.assertEqual(storage.load(), document)
