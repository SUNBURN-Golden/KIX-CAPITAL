"""Run the local ShadowPolicyPort replacement gate and its negative controls."""
from copy import deepcopy
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from capital.shadow import DecisionNoteShadow, ShadowInconsistent, ShadowPolicyPort


_SPEC = importlib.util.spec_from_file_location(
    'shadow_conformance', Path(__file__).resolve().with_name('shadow_conformance.py'))
conformance = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(conformance)


class ForwardingShadow:
    """Expose the declared port methods without the decision-note helpers."""

    def __init__(self, port):
        self._port = port

    def status(self):
        return self._port.status()

    def multipayee_allocation(self, payload):
        return self._port.multipayee_allocation(payload)

    def refund(self, vector):
        return self._port.refund(vector)

    def resale(self, vector):
        return self._port.resale(vector)

    def participation_replay(self, book):
        return self._port.participation_replay(book)

    def participation(self, vector):
        return self._port.participation(vector)

    def claim_purchase(self, vector):
        return self._port.claim_purchase(vector)

    def residual_partition(self, vector):
        return self._port.residual_partition(vector)

    def divide(self, total, weighted):
        return self._port.divide(total, weighted)


class ShadowVectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.notes = Path(tmp.name)
        (self.notes / 'malformed.md').write_bytes(conformance.MALFORMED)
        (self.notes / 'override.md').write_bytes(conformance.reduced_capacity_note())

    def reference(self, profile):
        if profile == 'bound':
            return DecisionNoteShadow()
        note, fault = profile.split('_')
        keyword = {'settlement': 'path', 'terms': 'terms_path', 'shadow': 'shadow_path',
                   'multipayee': 'multipayee_path'}[note]
        return DecisionNoteShadow(**{keyword: self.notes / f'{fault}.md'})

    def faulty(self, method, wrap):
        def factory(profile):
            port = ForwardingShadow(self.reference(profile))
            setattr(port, method, wrap(getattr(port, method)))
            return port
        return factory

    def corrupt_envelope(self, method, change, *, resign=True):
        def wrap(operation):
            def run(vector):
                result = operation(vector)
                change(result, vector)
                if resign:
                    body = {key: value for key, value in result.items() if key != 'result_digest'}
                    payload = json.dumps(body, sort_keys=True, ensure_ascii=True, separators=(',', ':'))
                    result['result_digest'] = hashlib.sha256(payload.encode('utf-8')).hexdigest()
                return result
            return run
        return self.faulty(method, wrap)

    def test_fixture_covers_the_declared_port_in_every_profile(self):
        vectors = json.loads(conformance.VECTORS.read_text(encoding='utf-8'))
        self.assertEqual(vectors['format'], 'KIX_CAPITAL_SHADOW_CONFORMANCE_V1')
        self.assertEqual(vectors['label'], 'SIMULATED')
        self.assertEqual(vectors['input_source'], 'READ_ONLY_FIXTURE')
        self.assertEqual(vectors['upstream_binding'], 'NOT_BOUND')
        self.assertEqual(vectors['upstream_receipt'], 'NONE')
        self.assertIs(vectors['semantic_conformance'], False)
        ids = [case['id'] for case in vectors['cases']]
        self.assertEqual(len(ids), len(set(ids)))
        methods = {name for name, value in vars(ShadowPolicyPort).items()
                   if not name.startswith('_') and callable(value)}
        self.assertEqual(methods, {name for name in vars(ForwardingShadow) if not name.startswith('_')})
        self.assertEqual({(case['profile'], case['method']) for case in vectors['cases']},
                         {(profile, method) for profile in conformance.PROFILES for method in methods})

    def test_decision_note_factory_passes(self):
        cases = conformance.run_shadow_vectors(self.reference)
        self.assertIn('purchase-t1-registry', cases)

    def test_forwarding_factory_passes(self):
        profiles = []

        def factory(profile):
            profiles.append(profile)
            return ForwardingShadow(self.reference(profile))

        cases = conformance.run_shadow_vectors(factory)
        self.assertEqual(len(profiles), len(cases))
        self.assertEqual(set(profiles), set(conformance.PROFILES))

    def test_rejects_ignored_capacity_override(self):
        def factory(profile):
            return self.reference('bound' if profile == 'multipayee_override' else profile)

        with self.assertRaisesRegex(AssertionError, r'^multipayee_override-allocation .*result.adapter_outcome'):
            conformance.run_shadow_vectors(factory)

    def test_rejects_wrong_allocation_and_override_hash_even_if_resigned(self):
        def redistribute(result, _payload):
            result['rows'][0]['shadow_allocation_krw'] = 1

        def replace_hash(result, _payload):
            if result['adapter_outcome'] == 'SIMULATION_CAPACITY':
                result['policy_refs']['multipayee']['note_sha256'] = '0' * 64

        for change, path in ((redistribute, r'rows\[0\].shadow_allocation_krw'),
                             (replace_hash, 'policy_refs.multipayee.note_sha256')):
            with self.assertRaisesRegex(AssertionError, 'allocation .*result.' + path):
                conformance.run_shadow_vectors(self.corrupt_envelope('multipayee_allocation', change))

    def test_rejects_early_flooring(self):
        def early_floor(result, vector):
            if result.get('tier') == 'T1_COMMIT_OBSERVED':
                face = result['shadow_slice_face_max']
                annual_discount = face * 700 // 10000
                result['shadow_discount'] = annual_discount * vector['expected_days'] // 365
                result['shadow_price'] = face - result['shadow_discount']

        with self.assertRaisesRegex(AssertionError, r'^purchase-t1-one-floor \(claim_purchase\) result\.shadow_discount:'):
            conformance.run_shadow_vectors(self.corrupt_envelope('claim_purchase', early_floor))

    def test_rejects_rounding_slice_face_and_discount_to_nearest(self):
        def round_face(result, vector):
            if result['status'] == 'SHADOW_COMPUTED' and result['tier'] == 'T1_COMMIT_OBSERVED':
                net = vector['outstanding'] - vector['open_refund_face']
                face = round(net * 8500 / 10000)
                discount = face * 700 * vector['expected_days'] // (10000 * 365)
                result['shadow_slice_face_max'] = face
                result['shadow_discount'] = discount
                result['shadow_price'] = face - discount

        def round_discount(result, vector):
            if result['status'] == 'SHADOW_COMPUTED' and result['tier'] == 'T1_COMMIT_OBSERVED':
                face = result['shadow_slice_face_max']
                discount = round(face * 700 * vector['expected_days'] / (10000 * 365))
                result['shadow_discount'] = discount
                result['shadow_price'] = face - discount

        with self.assertRaisesRegex(AssertionError, r'^purchase-t1-floor-not-round \(claim_purchase\) result\.shadow_slice_face_max:'):
            conformance.run_shadow_vectors(self.corrupt_envelope('claim_purchase', round_face))
        with self.assertRaisesRegex(AssertionError, r'^purchase-t1-floor-not-round \(claim_purchase\) result\.shadow_discount:'):
            conformance.run_shadow_vectors(self.corrupt_envelope('claim_purchase', round_discount))

    def test_rejects_reversed_tie_priority(self):
        def reverse_tie(operation):
            def divide(total, weighted):
                if total == 2 and weighted == [('c', 1), ('a', 1), ('b', 1)]:
                    return [('c', 1), ('a', 0), ('b', 1)]
                return operation(total, weighted)
            return divide

        with self.assertRaisesRegex(AssertionError, r'^divide-tie-codepoint \(divide\) result\[0\]\[1\]:'):
            conformance.run_shadow_vectors(self.faulty('divide', reverse_tie))

    def test_rejects_awarding_leftover_units_in_label_order(self):
        def label_order(operation):
            def divide(total, weighted):
                operation(total, weighted)
                weight_sum = sum(weight for _, weight in weighted)
                quotas = {label: total * weight // weight_sum for label, weight in weighted}
                leftover = total - sum(quotas.values())
                for label in sorted(quotas)[:leftover]:
                    quotas[label] += 1
                return [(label, quotas[label]) for label, _ in weighted]
            return divide

        with self.assertRaisesRegex(AssertionError, r'^divide-unequal-remainders \(divide\) result\[0\]\[1\]:'):
            conformance.run_shadow_vectors(self.faulty('divide', label_order))

    def test_rejects_reverse_input_order_and_case_insensitive_ties(self):
        def reverse_input(operation):
            def divide(total, weighted):
                operation(total, weighted)
                weight_sum = sum(weight for _, weight in weighted)
                quotas = {label: total * weight // weight_sum for label, weight in weighted}
                leftover = total - sum(quotas.values())
                for label, _ in reversed(weighted[-leftover:] if leftover else ()):
                    quotas[label] += 1
                return [(label, quotas[label]) for label, _ in weighted]
            return divide

        def case_insensitive_tie(operation):
            def divide(total, weighted):
                operation(total, weighted)
                weight_sum = sum(weight for _, weight in weighted)
                quotas = {label: total * weight // weight_sum for label, weight in weighted}
                leftover = total - sum(quotas.values())
                ranked = sorted(weighted, key=lambda row: (-((total * row[1]) % weight_sum), row[0].lower()))
                for label, _ in ranked[:leftover]:
                    quotas[label] += 1
                return [(label, quotas[label]) for label, _ in weighted]
            return divide

        with self.assertRaisesRegex(AssertionError, r'^divide-remainder-and-tie \(divide\) result\[1\]\[1\]:'):
            conformance.run_shadow_vectors(self.faulty('divide', reverse_input))
        with self.assertRaisesRegex(AssertionError, r'^divide-remainder-and-tie \(divide\) result\[2\]\[1\]:'):
            conformance.run_shadow_vectors(self.faulty('divide', case_insensitive_tie))

    def test_rejects_input_mutation_on_exception(self):
        def mutate_on_error(operation):
            def divide(total, weighted):
                try:
                    return operation(total, weighted)
                except ShadowInconsistent:
                    weighted.append(('sim-extra', 0))
                    raise
            return divide

        with self.assertRaisesRegex(AssertionError, r'^divide-zero-weight \(divide\) args\[1\]: expected length'):
            conformance.run_shadow_vectors(self.faulty('divide', mutate_on_error))

    def test_rejects_replacing_an_input_list_with_an_equal_copy(self):
        def replace_obligations(operation):
            def refund(vector):
                result = operation(vector)
                if 'obligations' in vector:
                    vector['obligations'] = vector['obligations'].copy()
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) args\[0\]\.obligations:.*replaced'):
            conformance.run_shadow_vectors(self.faulty('refund', replace_obligations))

    def test_rejects_reordering_input_keys(self):
        def reorder_gross(operation):
            def refund(vector):
                result = operation(vector)
                vector['gross'] = vector.pop('gross')
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) args\[0\]: dictionary key order changed'):
            conformance.run_shadow_vectors(self.faulty('refund', reorder_gross))

    def test_rejects_sharing_only_the_nested_cumulative_lines(self):
        def shared_lines(operation):
            lines = None

            def refund(vector):
                nonlocal lines
                result = operation(vector)
                if lines is None:
                    lines = result['cumulative']['lines']
                result['cumulative']['lines'] = lines
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) repeated result\.cumulative\.lines: shares'):
            conformance.run_shadow_vectors(self.faulty('refund', shared_lines))

    def test_rejects_replacing_first_result_lines_with_second_result_lines(self):
        def replace_previous_lines(operation):
            previous = None

            def refund(vector):
                nonlocal previous
                result = operation(vector)
                if previous is not None and result.get('cumulative') is not None:
                    previous['cumulative']['lines'] = result['cumulative']['lines']
                previous = result
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) repeated result\.cumulative\.lines: shares'):
            conformance.run_shadow_vectors(self.faulty('refund', replace_previous_lines))

    def test_rejects_reusing_lines_removed_from_the_first_result(self):
        def reuse_previous_lines(operation):
            previous = None

            def refund(vector):
                nonlocal previous
                result = operation(vector)
                if previous is not None and result.get('cumulative') is not None:
                    lines = previous['cumulative']['lines']
                    previous['cumulative']['lines'] = deepcopy(lines)
                    result['cumulative']['lines'] = lines
                previous = result
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) repeated result\.cumulative\.lines: shares'):
            conformance.run_shadow_vectors(self.faulty('refund', reuse_previous_lines))

    def test_rejects_replacing_and_clearing_the_first_result_lines(self):
        def clear_previous_lines(operation):
            previous = None

            def refund(vector):
                nonlocal previous
                result = operation(vector)
                if previous is not None and previous.get('cumulative') is not None:
                    lines = previous['cumulative']['lines']
                    previous['cumulative']['lines'] = deepcopy(lines)
                    lines.clear()
                previous = result
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) first result after repeat\.cumulative\.lines:.*replaced'):
            conformance.run_shadow_vectors(self.faulty('refund', clear_previous_lines))

    def test_rejects_internal_aliasing_within_one_result(self):
        def alias_refund_and_cumulative_lines(operation):
            def refund(vector):
                result = operation(vector)
                if result.get('cumulative') is not None and len(result['refunds']) == 1 and result['refunds'][0]['lines'] is not None:
                    result['cumulative']['lines'] = result['refunds'][0]['lines']
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc2-partial \(refund\) result\.cumulative\.lines: shares'):
            conformance.run_shadow_vectors(self.faulty('refund', alias_refund_and_cumulative_lines))

    def test_rejects_reordering_first_result_keys_on_repeat(self):
        def reorder_previous_keys(operation):
            previous = None

            def refund(vector):
                nonlocal previous
                result = operation(vector)
                if previous is not None and previous.get('cumulative') is not None:
                    previous['cumulative']['lines'] = previous['cumulative'].pop('lines')
                previous = result
                return result
            return refund

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) first result after repeat\.cumulative: dictionary key order changed'):
            conformance.run_shadow_vectors(self.faulty('refund', reorder_previous_keys))

    def test_rejects_sharing_a_nested_container_with_input(self):
        def share_bounds(result, vector):
            if 'registry_check' in result:
                result['registry_check']['capacity']['bounds'] = vector['registry']['policy']['bounds']

        with self.assertRaisesRegex(AssertionError, r'^purchase-t1-registry \(claim_purchase\) result\.registry_check\.capacity\.bounds: shares'):
            conformance.run_shadow_vectors(self.corrupt_envelope('claim_purchase', share_bounds))

    def test_rejects_result_changes_on_repeat(self):
        def changes_after_first(operation):
            repeat = False

            def status():
                nonlocal repeat
                result = operation()
                if repeat:
                    result['reason'] = 'sim-changed-reason'
                repeat = True
                return result
            return status

        with self.assertRaisesRegex(AssertionError, r'^status-bound \(status\) repeated result\.reason:'):
            conformance.run_shadow_vectors(self.faulty('status', changes_after_first))

    def test_rejects_automatic_payouts_on_replay_rejection(self):
        def promote(result, _book):
            result['automatic_payouts'] = True

        with self.assertRaisesRegex(
            AssertionError, r'^bound-replay-empty-book \(participation_replay\) result\.automatic_payouts:',
        ):
            conformance.run_shadow_vectors(self.corrupt_envelope('participation_replay', promote, resign=False))

    def test_rejects_executed_funds_flag(self):
        def promote(result, _vector):
            result['funds_executed'] = True

        with self.assertRaisesRegex(AssertionError, r'^refund-rc1-split \(refund\) result\.funds_executed:'):
            conformance.run_shadow_vectors(self.corrupt_envelope('refund', promote))

    def test_rejects_allocating_uc2_before_uc1(self):
        def prioritize_refunds(result, vector):
            if result['status'] == 'SHADOW_COMPUTED':
                cash = vector['undistributed_cash']
                outstanding = sum(row['outstanding'] for row in vector['obligations'])
                result['shadow_uc2'] = min(cash, vector['refund_outstanding'])
                result['shadow_uc1'] = min(cash - result['shadow_uc2'], outstanding)

        with self.assertRaisesRegex(AssertionError, r'^partition-uc1-before-uc2 \(residual_partition\) result\.shadow_uc1: expected 100, got 80'):
            conformance.run_shadow_vectors(self.corrupt_envelope('residual_partition', prioritize_refunds))

    def test_rejects_treating_unclassified_cash_as_uc4(self):
        def use_uc4_for_unclassified_cash(result, vector):
            if result['detail'] == 'undistributed cash fits no UC state':
                result.update(status='SHADOW_COMPUTED', detail=None,
                              shadow_uc1=0, shadow_uc2=0, shadow_uc3=0,
                              shadow_uc4=vector['undistributed_cash'])

        with self.assertRaisesRegex(AssertionError, r'^partition-uc4-no-overpayment \(residual_partition\) result\.status:'):
            conformance.run_shadow_vectors(self.corrupt_envelope('residual_partition', use_uc4_for_unclassified_cash))

    def test_rejects_reversing_platform_before_organizer_for_ru3(self):
        def prioritize_platform(result, vector):
            if result['status'] == 'SHADOW_COMPUTED' and 'chargeback_amount' in vector:
                seller_recovery = result['shadow_recovery_due'][0]['shadow_recovery_due']
                remaining = vector['chargeback_amount'] - seller_recovery
                platform_reversal = min(remaining, vector['platform_due'])
                organizer, platform = result['shadow_resale_line_reversal']
                platform['shadow_reversal'] = platform_reversal
                organizer['shadow_reversal'] = remaining - platform_reversal

        with self.assertRaisesRegex(
            AssertionError,
            r'^resale-ru3-organizer-priority \(resale\) result\.shadow_resale_line_reversal\[0\]\.shadow_reversal:',
        ):
            conformance.run_shadow_vectors(self.corrupt_envelope('resale', prioritize_platform))

    def test_rejects_reversing_platform_before_organizer_for_ru1(self):
        def prioritize_platform_ru1(result, vector):
            if (result['status'] == 'SHADOW_COMPUTED'
                    and vector['trigger'] == 'RU1_EVENT_CANCELLED_AFTER_TRANSFER'
                    and vector['P_r'] >= vector['P_p']):
                needed = result['shadow_holder_entitlement'] - vector['P_p']
                platform_reversal = min(needed, vector['platform_due'])
                _seller, organizer, platform = result['shadow_resale_line_reversal']
                platform['shadow_reversal'] = platform_reversal
                organizer['shadow_reversal'] = needed - platform_reversal

        with self.assertRaisesRegex(
            AssertionError,
            r'^resale-ru1-small-premium \(resale\) result\.shadow_resale_line_reversal\[1\]\.shadow_reversal:',
        ):
            conformance.run_shadow_vectors(self.corrupt_envelope('resale', prioritize_platform_ru1))

    def test_requires_each_digest_on_success_and_every_failure_status(self):
        cases = {
            'SHADOW_COMPUTED': 'participation-floor-and-headroom',
            'SHADOW_INPUT_UNKNOWN': 'participation-missing-input',
            'SHADOW_INCONSISTENT': 'participation-inconsistent',
            'SHADOW_NOT_BOUND': 'settlement_missing-participation',
        }
        for status, case in cases.items():
            for field in ('input_digest', 'result_digest'):
                with self.subTest(status=status, field=field):
                    def remove(result, _vector):
                        if result['status'] == status:
                            del result[field]

                    with self.assertRaisesRegex(AssertionError, rf'^{case} \(participation\) result\.{field}: missing field'):
                        conformance.run_shadow_vectors(self.corrupt_envelope(
                            'participation', remove, resign=field == 'input_digest'))

    def test_rejects_incorrect_digests(self):
        for field in ('input_digest', 'result_digest'):
            with self.subTest(field=field):
                def set_incorrect_digest(result, _vector):
                    result[field] = '0' * 64

                with self.assertRaisesRegex(AssertionError, rf'^refund-rc1-split \(refund\) result\.{field}: expected'):
                    conformance.run_shadow_vectors(self.corrupt_envelope(
                        'refund', set_incorrect_digest, resign=field == 'input_digest'))

    def test_rejects_float_amount_and_integer_flag(self):
        for field, substitute in (('shadow_slice_face_max', 80750.0), ('funds_executed', 0)):
            with self.subTest(field=field):
                def use_wrong_type(result, _vector):
                    result[field] = substitute

                with self.assertRaisesRegex(AssertionError, rf'^purchase-t1 \(claim_purchase\) result\.{field}: expected'):
                    conformance.run_shadow_vectors(self.corrupt_envelope('claim_purchase', use_wrong_type))

    def test_rejects_missing_registry_check(self):
        def omit_registry(result, _vector):
            result.pop('registry_check', None)

        with self.assertRaisesRegex(AssertionError, r'^purchase-t1-registry \(claim_purchase\) result\.registry_check: missing field'):
            conformance.run_shadow_vectors(self.corrupt_envelope('claim_purchase', omit_registry))


if __name__ == '__main__':
    unittest.main()
