"""CAPITAL-COA-V1 candidate projection (SIMULATION_FIXED_V2): additive, SIMULATED, SYNTHETIC_UNADOPTED.

Expected interest is recomputed here from the CAPITAL-TERMS-V1 block through the test_overlay
helpers, never read back from the code under test. The chart is fenced against the
CAPITAL_ACCOUNTS_TAX_LEGAL note.
"""
import copy
import hashlib
import importlib.util
import json
import subprocess
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from capital import assets, coa, projection, recon
from capital.auth import ROLES
from capital.store import canonical_bytes as canonical_json
from capital.projection import ProjectionError
from capital.server import make_server
from capital.service import ApiError, CapitalService
from capital.terms import read_decision_block
from test_overlay import draw_book, formula, run, tick, tier, row, terms_value
from protocol_history import legacy_f04_digest, replay_t05_prefix

ROOT = Path(__file__).resolve().parents[1]
NOTE = ROOT / 'docs' / 'decisions' / 'CAPITAL_ACCOUNTS_TAX_LEGAL.md'
_SPEC = importlib.util.spec_from_file_location('facade_schema', ROOT / 'tests' / 'facade_schema.py')
facade_schema = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(facade_schema)
USD = {'namespace': 'fiat', 'reference': 'USD', 'decimals': 2, 'max_atoms': 1_000_000_000_000}


# Reviewed digest changes induced by the Protocol pin. All other leaves use the main baseline.
PROTOCOL_GOLDEN_LEAVES = {
    'demo.json': (
        (('content_digest',),
         '2f71dab1a6b7ec3640f2c7c133b0b3acbe95036f8094f9f070bea3b37b651dca',
         'a8c8d22d2e9ae837e45272f093cde1512af9938f39dbcf37abaadb96af2d3718'),
        (('state_digest',),
         'a8609033d8b905c49dd6e5c26b5221a5ad2e5bb67596ef629815c8a230b7ef45',
         'ccf70ca8792289fe6dd8704615a75259bbb028ff582c2fede51f7e5206dcea0c'),
    ),
    'journey_n2_sim.json': (
        (('steps', 7, 'expect', 0),
         'dd1b433bf3f025fcdb2111fe1524161ba3e247055c68c10520ddffe60f4dff0d',
         'fbfd4284cf187eaee1edad852f82c1bbac95ec8b8de107f7225e21d7a438ccd5'),
        (('steps', 7, 'status', 0),
         'dd1b433bf3f025fcdb2111fe1524161ba3e247055c68c10520ddffe60f4dff0d',
         'fbfd4284cf187eaee1edad852f82c1bbac95ec8b8de107f7225e21d7a438ccd5'),
    ),
    'journey_t03_sim.json': (
        (('steps', 20, 'facts', 'state_digest'),
         '680d8180075083a7c216127bdf6c9aabb74696b0ca885b323fd954ffa221cadd',
         '9640c21810765573c1f3ff03cd2c3fbe5603a0f7347434f2f8807ccc9445f842'),
    ),
    'journey_t04_sim.json': (
        (('steps', 23, 'expect'),
         'a8609033d8b905c49dd6e5c26b5221a5ad2e5bb67596ef629815c8a230b7ef45',
         'ccf70ca8792289fe6dd8704615a75259bbb028ff582c2fede51f7e5206dcea0c'),
        (('steps', 23, 'status'),
         'a8609033d8b905c49dd6e5c26b5221a5ad2e5bb67596ef629815c8a230b7ef45',
         'ccf70ca8792289fe6dd8704615a75259bbb028ff582c2fede51f7e5206dcea0c'),
        (('steps', 31, 'facts', 'content_digest'),
         '00d77f9c6935b0b796abeac523db450e519c985157e487cc511b4bd15e40249a',
         'c15ec12bb959a4d32435282a18e3b794c34f36a308bee8c01248354207cafb0f'),
        (('steps', 33, 'facts', 'state_digest'),
         'a8609033d8b905c49dd6e5c26b5221a5ad2e5bb67596ef629815c8a230b7ef45',
         'ccf70ca8792289fe6dd8704615a75259bbb028ff582c2fede51f7e5206dcea0c'),
        (('steps', 36, 'facts', 'state_digest'),
         'a8609033d8b905c49dd6e5c26b5221a5ad2e5bb67596ef629815c8a230b7ef45',
         'ccf70ca8792289fe6dd8704615a75259bbb028ff582c2fede51f7e5206dcea0c'),
    ),
    'journey_t06_sim.json': (
        (('steps', 12, 'expect', 0),
         '3349640c6bbb326ba8dc432e2be40258b33c99200cf1b9a4ef2a18829041b7f7',
         '08c9c6e59fd208e24e77abce2986f4bbf982ba503c3896ac2ba761f203723f77'),
        (('steps', 12, 'facts', 'state_digest'),
         '3349640c6bbb326ba8dc432e2be40258b33c99200cf1b9a4ef2a18829041b7f7',
         '08c9c6e59fd208e24e77abce2986f4bbf982ba503c3896ac2ba761f203723f77'),
        (('steps', 12, 'status', 0),
         '3349640c6bbb326ba8dc432e2be40258b33c99200cf1b9a4ef2a18829041b7f7',
         '08c9c6e59fd208e24e77abce2986f4bbf982ba503c3896ac2ba761f203723f77'),
        (('steps', 18, 'facts', 'state_digest'),
         'cdbc043796b9ea8dd2a13ee1655b47b1b9a62ec304830671a7a7c4908c2ae1c9',
         '194f337062371577bda2fcc23983ed2654fdab8b04a6e01367f1c64073311252'),
        (('steps', 24, 'expect', 0),
         'cdbc043796b9ea8dd2a13ee1655b47b1b9a62ec304830671a7a7c4908c2ae1c9',
         '194f337062371577bda2fcc23983ed2654fdab8b04a6e01367f1c64073311252'),
        (('steps', 24, 'facts', 'state_digest'),
         'cdbc043796b9ea8dd2a13ee1655b47b1b9a62ec304830671a7a7c4908c2ae1c9',
         '194f337062371577bda2fcc23983ed2654fdab8b04a6e01367f1c64073311252'),
        (('steps', 24, 'status', 0),
         'cdbc043796b9ea8dd2a13ee1655b47b1b9a62ec304830671a7a7c4908c2ae1c9',
         '194f337062371577bda2fcc23983ed2654fdab8b04a6e01367f1c64073311252'),
        (('steps', 31, 'facts', 'state_digest'),
         '57def9bb0561bcaba6d730ffb67ea5c735162648604ed48f7db2ab2cf8c978b3',
         '1d7990d7d6a95afe1efa978a2c5d7925591be391db2e7a4cc78e29cfdd7c9d2e'),
    ),
    'overlay_claim_slices.json': (
        (('overlay_digest',),
         '5a0303469ccca253d573a3a67a074634bff922f538dc687a1d437b308ba38132',
         '8ec7100d7804d70663970bec95fb2166ab072c2f8b9836be4f2570971e8277f5'),
    ),
    'overlay_demo.json': (
        (('export_manifest_v3_content_digest',),
         'f315060fc697a3d58ef2554a4c219c623f79b26627dba3e572c498fe01320db6',
         'd113dac446853ee2b021b6116b5a7f42017568bbbc837433e9a660d03136c215'),
    ),
    'overlay_observations.json': (
        (('f04_digest',),
         '825db5553577bfc1c0f73d5f1b6dd925bbe72ae55e751aba26469924a7710d82',
         'e41f1091f02508fc4616e68cbc3fdf3b56c7057fa739421ed0699f6b757cff75'),
    ),
    'overlay_empty.json': (
        (('export_manifest_v2_content_digest',),
         '2f71dab1a6b7ec3640f2c7c133b0b3acbe95036f8094f9f070bea3b37b651dca',
         'a8c8d22d2e9ae837e45272f093cde1512af9938f39dbcf37abaadb96af2d3718'),
        (('f04_state_digest',),
         'a8609033d8b905c49dd6e5c26b5221a5ad2e5bb67596ef629815c8a230b7ef45',
         'ccf70ca8792289fe6dd8704615a75259bbb028ff582c2fede51f7e5206dcea0c'),
    ),
    'overlay_recovery.json': (
        (('f04_digest',),
         '280297d96c9ffaa3f96e3101c79c93f497caadeef1794336f00a2311a6f27b1f',
         'ae855db015d267e5f592c5b3e4e98e5015e0b4e7ed6560b6993fcdbdb20cb465'),
    ),
}

# Only the provider-capture dispatch bytes may be removed before legacy hashing.
OBSERVATION_DISPATCH = (
    (b"    from capital import observation_record\n    if entry['kind'] == observation_record.KIND:\n        observation_record.validate_entry(entry)\n        return\n", b""),
    (b"        from capital import observation_record\n        from capital import recovery, slices\n        if entry['kind'] == observation_record.KIND:\n            observation_record.fold_entry(state, entry)\n        elif entry['kind'] in slices.KINDS:\n",
     b"        from capital import recovery, slices\n        if entry['kind'] in slices.KINDS:\n"),
    (b"    from capital import observation_record\n    for entry in entries:\n        if entry['overlay_id'] == operation_id and entry['kind'] == observation_record.KIND:\n            return observation_record.receipt(entry)\n", b""),
)


def without_observation_dispatch(source):
    for extension, original in OBSERVATION_DISPATCH:
        if source.count(extension) != 1:
            raise AssertionError('observation dispatch must occur exactly once')
        source = source.replace(extension, original)
    return source


def note_value():
    return read_decision_block(NOTE)['entries']['chart_of_accounts_mapping']['value']


def candidate(service):
    return service.projection('coa-candidate')


def by_code(body):
    return {row['code']: row for row in body['accounts']}


def lines(body, code):
    return [(entry, line) for entry in body['entries'] for line in entry['lines'] if line['account'] == code]


def total(body, code, side):
    return sum(line['amount'] for _, line in lines(body, code) if line['side'] == side)


class ChartFenceTests(unittest.TestCase):
    def test_chart_literal_equals_the_note_accounts_table(self):
        note = {row['code']: (row['name'], row['class'], row['normal']) for row in note_value()['accounts']}
        self.assertEqual(len(note), 23)
        self.assertEqual({code: spec for code, spec in coa.CHART.items() if code not in coa.CANDIDATE_ONLY}, note)
        self.assertEqual(set(coa.CHART) - set(note), {'9790', '9810', '9890'})
        self.assertEqual(coa.CHART['9790'][2], 'credit')
        self.assertEqual(coa.CHART['9700'][2], 'debit')

    def test_codes_are_four_digits_and_dimensions_are_not_in_the_code(self):
        self.assertTrue(all(len(code) == 4 and code.isdigit() for code in coa.CHART))
        self.assertEqual(note_value()['chart_version'], coa.COA_VERSION)
        self.assertEqual(coa.CHART_VERSION, 'SIMULATION_FIXED_V2')

    def test_every_v1_account_maps_to_exactly_one_coa_code(self):
        mapping = note_value()['v1_account_mapping']
        self.assertEqual(set(mapping), set(projection._CHART))
        self.assertEqual(set(coa.V1_TO_COA), set(projection._CHART))
        for prefix, code in coa.V1_TO_COA.items():
            with self.subTest(v1=prefix):
                self.assertIn(code, coa.CHART)
                self.assertEqual(mapping[prefix][:4], code)
                self.assertEqual(type(code), str)
        # the mapping is a function: one code per V1 account (dict keys are unique by construction)
        self.assertEqual(len(coa.V1_TO_COA), len(projection._CHART))

    def test_v1_sides_survive_the_mapping_on_a_real_book(self):
        service = CapitalService()
        draw_book(service)
        run(service, 'repay', 'sim-a', 'a-repay', amount=10000, sequence=1)
        v1 = service.projection(None)
        coa_body = candidate(service)
        v1_sides = [(line['account'].split(':', 1)[0], line['side'], line['amount'])
                    for entry in v1['entries'] for line in entry['lines']]
        mapped = [(coa.V1_TO_COA[prefix], side, amount) for prefix, side, amount in v1_sides]
        got = [(line['account'], line['side'], line['amount'])
               for entry in coa_body['entries'] if entry['source'] in ('EVIDENCE', 'JOURNAL') for line in entry['lines']]
        self.assertEqual(got, mapped)

    def test_chart_status_covers_the_whole_chart(self):
        body = candidate(CapitalService())
        status = {row['code']: row['status'] for row in body['chart_status']}
        self.assertEqual(set(status), set(coa.CHART))
        self.assertEqual(status['9150'], 'DERIVED_MEMO')
        self.assertEqual(status['9160'], 'DERIVED_MEMO')
        self.assertEqual(status['1190'], 'POSTED')
        self.assertEqual(status['4200'], 'ZERO_FEE_PLACEHOLDER')
        self.assertEqual(status['1300'], 'NOT_MODELED_V1_FIELD_RESERVED')
        self.assertEqual(status['9200'], 'NOT_POSTED')


class V1UnchangedTests(unittest.TestCase):
    def assert_ports_append_only(self, baseline, current):
        # Supervisor-authorized compatibility check: preserve every existing AST
        # node (including Protocol bodies/imports), permitting only ObservationPort
        # and the exact reviewed fake-idp-session vector function.
        import ast
        pinned = ast.parse(baseline).body
        actual = ast.parse(current).body
        self.assertEqual([ast.dump(node) for node in actual[:len(pinned)]],
                         [ast.dump(node) for node in pinned])
        additions = actual[len(pinned):]
        self.assertLessEqual(len(additions), 2)
        self.assertEqual(len({node.name for node in additions if hasattr(node, 'name')}), len(additions))
        for node in additions:
            if isinstance(node, ast.FunctionDef):
                self.assertEqual(node.name, 'run_authorizer_vectors')
                self.assertEqual(hashlib.sha256(ast.get_source_segment(current, node).encode()).hexdigest(),
                                 '9e818434bcda31ca77882524634c16355662b300a0131c12cd3b3b602ed24046')
                continue
            self.assertIsInstance(node, ast.ClassDef)
            self.assertEqual(node.name, 'ObservationPort')
            self.assertEqual([ast.dump(base) for base in node.bases],
                             [ast.dump(ast.Name(id='Protocol', ctx=ast.Load()))])
            self.assertEqual([ast.dump(item) for item in node.decorator_list],
                             [ast.dump(ast.Name(id='runtime_checkable', ctx=ast.Load()))])

    def test_ports_compatibility_check_rejects_existing_definition_changes(self):
        baseline = 'from typing import Protocol\nclass StoragePort(Protocol):\n    def load(self): ...\n'
        addition = ('\n@runtime_checkable\nclass ObservationPort(Protocol):\n'
                    '    def fold(self, facts, *, bindings) -> dict: ...\n')
        self.assert_ports_append_only(baseline, baseline + addition)
        import ast
        ports = (ROOT / 'capital/ports.py').read_text()
        vector = next(node for node in ast.parse(ports).body
                      if isinstance(node, ast.FunctionDef) and node.name == 'run_authorizer_vectors')
        vector_source = '\n' + ast.get_source_segment(ports, vector) + '\n'
        self.assert_ports_append_only(baseline, baseline + addition + vector_source)
        for changed in (vector_source.replace('factory()', 'factory(1)'),
                        vector_source.replace('run_authorizer_vectors', 'other_vectors'),
                        vector_source + vector_source):
            with self.subTest(changed=changed), self.assertRaises(AssertionError):
                self.assert_ports_append_only(baseline, baseline + addition + changed)
        for changed in (baseline.replace('load(self)', 'load(self, changed)'),
                        baseline.replace('Protocol', 'object'), '',
                        baseline + addition.replace('ObservationPort', 'OtherPort'),
                        addition + baseline):
            with self.subTest(changed=changed), self.assertRaises(AssertionError):
                self.assert_ports_append_only(baseline, changed)

    def test_v1_response_bytes_do_not_move_across_candidate_calls_and_ticks(self):
        service = CapitalService()
        draw_book(service)
        first = canonical_json(service.projection(None))
        again = canonical_json(service.projection('simulation'))
        self.assertEqual(first, again)
        tick(service, 'c1', 0, 10)
        candidate(service)
        service.reconciliation(None, 'coa-candidate')
        self.assertEqual(canonical_json(service.projection(None)), first)

    GUARDED = ('capital/projection.py', 'capital/ports.py', 'capital/overlay.py', 'capital/export.py',
               'tests/golden', 'capital/vendor', '.aiops', 'docs/decisions')

    def assert_protocol_bundle(self):
        vendor = ROOT / 'capital/vendor'
        manifest = (vendor / 'manifest.json').read_bytes()
        self.assertEqual(hashlib.sha256(manifest).hexdigest(),
                         '62056902f9344c4f092d1652baeac607b31ea0ecf4672b86638ac9a740a72d36')
        files = json.loads(manifest)['files']
        self.assertEqual(set(files), {
            path.relative_to(vendor).as_posix() for path in vendor.rglob('*')
            if (path.is_file() or path.is_symlink()) and path != vendor / 'manifest.json'
            and '__pycache__' not in path.parts and path.suffix != '.pyc'
        })
        for relative, digest in files.items():
            path = vendor / relative
            self.assertFalse(path.is_symlink(), relative)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, relative)
        return {'capital/vendor/manifest.json', *(f'capital/vendor/{path}' for path in files)}

    def apply_protocol_golden_migration(self, name, pinned):
        # Both old and already-migrated main can be comparison baselines.
        for location, before, after in PROTOCOL_GOLDEN_LEAVES.get(name, ()):
            parent = pinned
            for part in location[:-1]:
                parent = parent[part]
            leaf = location[-1]
            self.assertIn(parent[leaf], (before, after), (name, location))
            parent[leaf] = after
        if name in ('journey_n1_sim.json', 'journey_t05_sim.json'):
            step = pinned['steps'][4 if name == 'journey_n1_sim.json' else 12]
            for field in ('expect', 'status'):
                self.assertEqual(step[field][2][0], 'apply_distribution')
                self.assertIn(step[field][2][1], ('DISTRIBUTION_BLOCKED_REFUND_BEARER_UNDEFINED', None))
                self.assertIs(step[field][2][2], True)
                step[field][2][1] = None
            scope = step['facts'].setdefault('allocation_scope', 'SEPARATE_DISPOSABLE_BOOK')
            self.assertEqual(scope, 'SEPARATE_DISPOSABLE_BOOK')
        if name.startswith('journey_'):
            pinned['digest'] = hashlib.sha256(canonical_json(pinned['steps'])).hexdigest()

    @staticmethod
    def _git(*args):
        return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True)

    def test_v1_and_golden_files_are_untouched(self):
        # The guard is about the coa-candidate-projection change itself: the commit that introduced
        # capital/coa.py must not have touched the V1 projection, the goldens, the vendor pin, .aiops or
        # any decision note. It is compared with its own parent, so files other nodes changed on main are
        # not this node's edits, and neither are the edits a later branch legitimately makes to these
        # paths (a decision note, a golden regeneration). A checkout without that history (a shallow CI
        # clone, or a branch where the file is not in HEAD yet) falls back to the working tree against
        # HEAD, which is what the check amounted to before.
        introduced = None
        for ref in ('HEAD', 'MERGE_HEAD'):
            if self._git('rev-parse', '--verify', '-q', ref).returncode != 0:
                continue
            found = self._git('log', '--diff-filter=A', '--format=%H', ref, '--', 'capital/coa.py')
            if found.returncode == 0 and found.stdout.split():
                introduced = found.stdout.split()[-1]
                break
        if introduced is not None and self._git('rev-parse', '--verify', '-q', introduced + '^').returncode == 0:
            touched = self._git('diff', '--name-only', introduced + '^', introduced)
            self.assertEqual(touched.returncode, 0, touched.stderr)
            self.assertIn('capital/coa.py', touched.stdout.split())
            guarded = self._git('diff', '--name-only', introduced + '^', introduced, '--', *self.GUARDED)
            self.assertEqual(guarded.returncode, 0, guarded.stderr)
            self.assertEqual(guarded.stdout.split(), [])
            base = introduced
        else:
            status = self._git('diff', '--name-only', 'HEAD', '--', *self.GUARDED)
            if status.returncode != 0:
                self.skipTest('git unavailable')
            self.assertEqual(status.stdout.split(), [])
            base = 'HEAD'
        vendor_paths = self.assert_protocol_bundle()
        # Keep main's live byte guard as well as the original COA change's historical guard.
        # ports.py uses the authorized append-only ObservationPort check below; overlay.py is
        # byte-pinned below to the reviewed recovery implementation. The merged closeout binding
        # note is guarded against main's reviewed bytes with every other note.
        probe = self._git('rev-parse', '--verify', '-q', 'origin/main')
        if probe.returncode == 0:
            base = 'origin/main'
            # New decision notes (status A) are allowed: an added note never rewrites a
            # reviewed one. Modified, deleted or renamed guarded files still fail.
            guarded = self._git('diff', '--name-only', '--diff-filter=MDRTCUXB', base, '--',
                                *[name for name in self.GUARDED if name not in
                                  ('tests/golden', 'capital/ports.py', 'capital/overlay.py')],
                                'tests/golden/demo.json', 'tests/golden/overlay_empty.json')
            self.assertEqual(guarded.returncode, 0, guarded.stderr)
            changed = [path for path in guarded.stdout.split() if path not in vendor_paths]
            # The JSON leaf fence below covers the two repin-derived demo digests.
            changed = [path for path in changed if path not in
                       ('tests/golden/demo.json', 'tests/golden/overlay_empty.json')]
            repins = 'docs/decisions/CAPITAL_UPSTREAM_REPINS.md'
            if repins in changed:
                self.assertEqual(hashlib.sha256((ROOT / repins).read_bytes()).hexdigest(),
                                 'b9e79b66e6be91254b112affffb7c1aab9308ef2c046e69b3690089a9e9c8804')
                changed.remove(repins)
            clarification = 'docs/decisions/CAPITAL_ARTIFACT_BUNDLING.md'
            if clarification in changed:
                # Adopted supervisor clarification: pin the entire reviewed note.
                self.assertEqual(hashlib.sha256((ROOT / clarification).read_bytes()).hexdigest(),
                                 'a87f5f3cde492ac31c4d90a3c785a827c067e9c066dbed15027f3b53e3672103')
                changed.remove(clarification)
            # command-reason-trail: the adopted notes below carry the scoped,
            # dated operator_reason amendment authorized for this node. Only these
            # exact reviewed bytes may differ from main; any other note change,
            # deletion or rename still fails the guard.
            reason_notes = {
                'docs/decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md':
                    '3e23cbf1a09d6c09a504e7e722561e4d94b5086690cce759ea357253ba385049',
                'docs/decisions/CAPITAL_REPAYMENT_POSTING.md':
                    'b2581059084cd8ecf1b04b9af211ddbe7caa01b48456c761b5e1b30894ed17df',
                'docs/decisions/CAPITAL_OBSERVATION_RECORD.md':
                    'c653ee33c1c87f8b8ccddc987f2d5edc227ba269bdfd52178b39a489a57adfcb',
                'docs/decisions/CAPITAL_CLAIM_SLICE_REGISTRY.md':
                    'ed93e8268a6fdaaad7faff16d5001c2117991920eb9f7549b006eef1244cf113',
            }
            for note, pinned_sha in reason_notes.items():
                if note in changed:
                    self.assertEqual(hashlib.sha256((ROOT / note).read_bytes()).hexdigest(), pinned_sha)
                    changed.remove(note)
            # Pin both sides of the adopted extend_maturity admission amendment.
            headroom = 'docs/decisions/CAPITAL_SERVICING_HEADROOM.md'
            if headroom in changed:
                original = subprocess.check_output(['git', 'show', f'{base}:{headroom}'], cwd=ROOT)
                self.assertEqual(hashlib.sha256(original).hexdigest(),
                                 'c8ea0cefeddd1594ecb61b535cb26dc29d1f3013282b94f874d83f3128129c0d')
                self.assertEqual(hashlib.sha256((ROOT / headroom).read_bytes()).hexdigest(),
                                 '21244a835cedb91600fff49b1a5f599716a86f6144fda190d205f8036633bb9e')
                changed.remove(headroom)
            self.assertEqual(changed, [])
            # Also preserve the closeout binding note against the incoming reviewed
            # commit during a merge, when HEAD still points at the old branch tip.
            binding_note = 'docs/decisions/CAPITAL_UPSTREAM_BINDING.md'
            reviewed_ref = ('MERGE_HEAD' if self._git(
                'rev-parse', '--verify', '-q', 'MERGE_HEAD').returncode == 0 else 'HEAD')
            reviewed = self._git('show', f'{reviewed_ref}:{binding_note}')
            self.assertEqual(reviewed.returncode, 0, reviewed.stderr)
            self.assertEqual((ROOT / binding_note).read_bytes(), reviewed.stdout.encode('utf-8'))
        # CAPITAL_DEFAULT_RECOVERY.md requires the recovery fold and decided interest stop/rebase.
        # Pin the reviewed command-reason-trail overlay, removing only main's
        # three exact provider-capture dispatch additions before legacy hashing.
        # Export, V1 projection and vendor remain pinned to main.
        # Pin the entire extended module too. Only these exact additions are
        # removed to check every earlier byte against its existing digest.
        overlay_bytes = (ROOT / 'capital/overlay.py').read_bytes()
        self.assertEqual(hashlib.sha256(overlay_bytes).hexdigest(),
                         'f0654d86367134764bfa40a99ee56020041d019add922ace149da2f341181983')
        for addition in (
            b"\nCOMMAND_EXTEND = 'extend_maturity'\nKIND_EXTENSION = 'MATURITY_EXTENSION'",
            b"    if entry['kind'] == KIND_EXTENSION:\n        from capital import extension\n        extension.validate_entry(entry)\n        return\n",
            b"        elif entry['kind'] == KIND_EXTENSION:\n            from capital import extension\n            extension.fold_entry(state, entry)\n",
            b"        if entry['overlay_id'] == operation_id and entry['kind'] == KIND_EXTENSION:\n            from capital import extension\n            return extension.receipt(entry)\n",
        ):
            self.assertEqual(overlay_bytes.count(addition), 1)
            overlay_bytes = overlay_bytes.replace(addition, b'')
        overlay_bytes = without_observation_dispatch(overlay_bytes)
        self.assertEqual(hashlib.sha256(overlay_bytes).hexdigest(),
                         '8874a13abc7cefd689fa9079c877261c6695430b44acd195fbe3045378a36a03')
        # Claim slices add only these three exact dispatch extensions. Keep the
        # reviewed recovery byte guard on every remaining byte, as well as the
        # live exact-byte guard above; no legacy fold is exempted.
        extensions = (
            (b"    from capital import recovery, slices\n    if entry['kind'] in slices.KINDS:\n        slices.validate_entry(entry)\n        return\n",
             b"    from capital import recovery\n"),
            (b"        from capital import recovery, slices\n        if entry['kind'] in slices.KINDS:\n            slices.fold_entry(state, entry)\n        elif entry['kind'] in recovery.KINDS:\n",
             b"        from capital import recovery\n        if entry['kind'] in recovery.KINDS:\n"),
            (b"    from capital import recovery, slices\n    for entry in entries:\n        if entry['overlay_id'] == operation_id and entry['kind'] in slices.KINDS:\n            return slices.receipt(entry)\n",
             b"    from capital import recovery\n    for entry in entries:\n"),
        )
        for extension, original in extensions:
            self.assertEqual(overlay_bytes.count(extension), 1)
            overlay_bytes = overlay_bytes.replace(extension, original)
        self.assertEqual(hashlib.sha256(overlay_bytes).hexdigest(),
                         'f97d3990a4da4ae017ec2797b9884b7e54d3343cb8af5e110aea92ff71675efc')
        ports_ref = 'origin/main' if probe.returncode == 0 else 'HEAD'
        ports_base = self._git('show', f'{ports_ref}:capital/ports.py')
        self.assertEqual(ports_base.returncode, 0, ports_base.stderr)
        self.assert_ports_append_only(ports_base.stdout, (ROOT / 'capital/ports.py').read_text())
        # Goldens: every value pinned on the base stays equal and no golden disappears. Another node may
        # add a key through its explicit regeneration path (seed_demo.py --update-golden adds `risk` to
        # demo.json), but no V1 pin -- state_digest, projection totals, content_digest, cases -- moves.
        listed = self._git('ls-tree', '--name-only', base, 'tests/golden/')
        self.assertEqual(listed.returncode, 0)
        names = listed.stdout.split()
        self.assertIn('tests/golden/demo.json', names)
        # The reviewed repayment-posting migration predates this repin. Preserve it when
        # comparing against the historical introduction, and fence the current demo on main.
        if base != 'origin/main':
            names = [name for name in names if name != 'tests/golden/overlay_demo.json']
        if base == 'origin/main':
            # A golden that main added after this branch's merge point is another node's file; the merge
            # cannot contain it, so it is pinned when a worktree holds it, not here. A golden this branch
            # does hold, or did hold at its merge point, is still compared against main.
            merge_base = subprocess.run(['git', 'merge-base', 'HEAD', 'origin/main'], cwd=ROOT,
                                        capture_output=True, text=True)
            if merge_base.returncode == 0:
                added_on_main = subprocess.run(
                    ['git', 'diff', '--name-only', '--diff-filter=A', merge_base.stdout.strip(), 'origin/main',
                     '--', 'tests/golden/'],
                    cwd=ROOT, capture_output=True, text=True)
                if added_on_main.returncode == 0:
                    absent = set(added_on_main.stdout.split())
                    names = [name for name in names if name not in absent or (ROOT / name).exists()]
        for name in names:
            shown = self._git('show', f'{base}:{name}')
            self.assertEqual(shown.returncode, 0, name)
            pinned = json.loads(shown.stdout)
            if name in ('tests/golden/journey_t03_sim.json', 'tests/golden/journey_t04_sim.json',
                        'tests/golden/journey_t05_sim.json'):
                # Repayment posting replaces NOT_RECORDED with interest_payments.status NONE_YET
                # in journeys that still use direct F04 repay. Permit exactly this label migration;
                # all steps, numeric facts and F04/overlay/export digests remain guarded against main.
                def payment_status(value):
                    if value == 'NOT_RECORDED':
                        return 'NONE_YET'
                    if value == 'late cash splits interest first; interest payments stay NOT_RECORDED':
                        return 'late cash splits interest first; interest payments stay NONE_YET'
                    if isinstance(value, list):
                        return [payment_status(item) for item in value]
                    if isinstance(value, dict):
                        return {key: payment_status(item) for key, item in value.items()}
                    return value
                pinned = payment_status(pinned)
                pinned['digest'] = hashlib.sha256(
                    json.dumps(pinned['steps'], sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            if name == 'tests/golden/journey_t05_sim.json':
                # CAPITAL_DEFAULT_RECOVERY.md §4.10: only these fresh-scenario fields
                # change. Historical journals/golden stay byte-identical and replay below.
                from capital.producer import PinnedFsmProducer
                history = json.loads((ROOT / 'tests/historical/t05_replay.json').read_text())
                source = replay_t05_prefix(history)
                accelerated = pinned['steps'][21]
                accelerated['name'] = 'sim-a accelerated; interest is re-based (CAPITAL_DEFAULT_RECOVERY.md §4.10)'
                accelerated['facts'].update(interest_rebased=True, interest_basis='REBASED')
                facts = pinned['steps'][23]['facts']
                amount = accelerated['facts']['principal_outstanding_krw']
                deadline = accelerated['facts']['cure_deadline']
                contract = formula(amount * deadline, tier('T1')['all_in_bps_annual'])
                default = formula(amount, tier('T1')['all_in_bps_annual'] + terms_value('interest_rate')['default_interest_add_bps_annual'])
                principal = facts['cash'] - contract - default
                facts.update(interest_due_krw=contract, default_interest_due_krw=default, principal_share_krw=principal)
                pinned['steps'][25]['facts']['principal_outstanding_krw'] = amount - principal
                journal = copy.deepcopy(history['journal'])
                repayment = next(e for e in journal if e['idempotency_key'] == 'a-repay-late')
                unchanged = repayment['body']['amount'] == principal
                repayment['body']['amount'] = principal
                restored = PinnedFsmProducer(fixtures=source).restored(journal)
                if unchanged:
                    self.assertEqual(legacy_f04_digest(restored), history['f04_digest'])
                self.assertIn(pinned['steps'][33]['facts']['state_digest'],
                              (legacy_f04_digest(restored), restored.state_digest(), history['f04_digest']))
                pinned['steps'][33]['facts']['state_digest'] = restored.state_digest()
            self.apply_protocol_golden_migration(Path(name).name, pinned)
            current = json.loads((ROOT / name).read_text(encoding='utf-8'))
            self.assertIsInstance(current, dict, name)
            for key, value in pinned.items():
                self.assertIn(key, current, f'{name} ${key} dropped against {base}')
                self.assertEqual(current[key], value, f'{name} ${key} moved against {base}')

    def test_default_reconciliation_still_has_the_six_checks(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        for mode in (None, 'simulation'):
            checks = [check['id'] for check in service.reconciliation(None, mode)['checks']]
            # A non-empty overlay adds main's overlay fold check; the COA checks stay opt-in.
            self.assertEqual(tuple(checks), recon.CHECK_IDS + (recon.OVERLAY_CHECK_ID,))
        self.assertNotIn('coa_candidate', service.reconciliation())
        self.assertEqual(len(recon.CHECK_IDS), 6)

    def test_unknown_modes_stay_not_bound(self):
        service = CapitalService()
        for mode in ('operating-ledger', 'COA-CANDIDATE', 'coa-candidate ', '', ['coa-candidate']):
            for call in (service.projection, lambda m: service.reconciliation(None, m)):
                with self.assertRaises(ApiError) as caught:
                    call(mode)
                self.assertEqual(caught.exception.code, 'NOT_BOUND')


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.service = CapitalService()
        draw_book(self.service)
        self.journal = self.service.machine.export_journal()
        self.evidence = [self.service.fixtures.view(key) for key in sorted(self.service.fixtures.projection_ids)]

    def test_krw_is_the_declared_assetspec(self):
        body = candidate(self.service)
        self.assertEqual(body['assets'], [assets.KRW])
        self.assertEqual({entry['dimensions']['asset'] for entry in body['entries']}, {'fiat:KRW'})
        port = coa.CoaCandidateProjection()
        self.assertEqual(port.project(self.journal, self.evidence, asset=dict(assets.KRW))['assets'], [assets.KRW])

    def test_a_fake_non_krw_asset_is_rejected_asset_mismatch(self):
        port = coa.CoaCandidateProjection()
        for fake in (USD, 'KRW', {**assets.KRW, 'decimals': 2}, {**assets.KRW, 'reference': 'USD'}, {**assets.KRW, 'extra': 1}):
            with self.subTest(asset=fake):
                with self.assertRaises(ProjectionError) as caught:
                    port.project(self.journal, self.evidence, asset=fake)
                self.assertEqual(caught.exception.code, 'ASSET_MISMATCH')

    def test_a_posting_in_a_non_declared_asset_is_rejected(self):
        body = candidate(self.service)
        bad = copy.deepcopy(body['entries'])
        for entry in bad:
            entry['dimensions']['asset'] = 'fiat:USD'
        with self.assertRaises(ProjectionError) as caught:
            coa.check_entries(bad)
        self.assertEqual(caught.exception.code, 'ASSET_MISMATCH')

    def test_a_mixed_asset_entry_with_equal_sums_is_rejected(self):
        entry = {'dimensions': {'asset': 'fiat:KRW', 'sim_day': 0}, 'lines': [
            {'account': '1100', 'side': 'debit', 'amount': 100, 'asset': 'fiat:KRW'},
            {'account': '1000', 'side': 'credit', 'amount': 100, 'asset': 'fiat:USD'}]}
        with self.assertRaises(ProjectionError) as caught:
            coa.check_entries([entry])
        self.assertEqual(caught.exception.code, 'ASSET_MISMATCH')
        entry['lines'][1]['asset'] = 'fiat:KRW'
        self.assertEqual(coa.check_entries([entry])[0]['matched'], True)

    def test_an_unbalanced_entry_is_a_projection_invariant(self):
        entry = {'dimensions': {'asset': 'fiat:KRW', 'sim_day': 0}, 'lines': [
            {'account': '1100', 'side': 'debit', 'amount': 100}, {'account': '1000', 'side': 'credit', 'amount': 99}]}
        with self.assertRaises(ProjectionError) as caught:
            coa.check_entries([entry])
        self.assertEqual(caught.exception.code, 'PROJECTION_INVARIANT')


class BalanceTests(unittest.TestCase):
    def test_debit_equals_credit_per_asset_per_sim_day_recomputed_from_entries(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        run(service, 'repay', 'sim-a', 'a-repay', amount=20000, sequence=1)
        tick(service, 'c2', 10, 25)
        body = candidate(service)
        groups = {}
        for entry in body['entries']:
            dims = entry['dimensions']
            for line in entry['lines']:
                cell = groups.setdefault((dims['asset'], dims['sim_day']), {'debit': 0, 'credit': 0})
                cell[line['side']] += line['amount']
        self.assertEqual({(g['asset'], g['sim_day']) for g in body['balance_groups']}, set(groups))
        self.assertIn(('fiat:KRW', 10), groups)
        self.assertIn(('fiat:KRW', 25), groups)
        for group in body['balance_groups']:
            expected = groups[(group['asset'], group['sim_day'])]
            self.assertEqual((group['debit'], group['credit']), (expected['debit'], expected['credit']))
            self.assertEqual(group['debit'], group['credit'])
            self.assertTrue(group['matched'])
        self.assertTrue(all(row['matched'] for row in body['conservation']))
        accounts = body['accounts']
        self.assertEqual(sum(a['debit_total'] for a in accounts), sum(a['credit_total'] for a in accounts))

    def test_labels_and_derived_memos(self):
        service = CapitalService()
        draw_book(service)
        run(service, 'repay', 'sim-a', 'a-repay', amount=20000, sequence=1)
        body = candidate(service)
        self.assertEqual(body['mode'], 'LOCAL_PROJECTION_COA_CANDIDATE')
        self.assertEqual((body['chart'], body['coa_version']), ('SIMULATION_FIXED_V2', 'CAPITAL-COA-V1'))
        self.assertEqual((body['accounting_policy'], body['tax'], body['legal'], body['operating_ledger']),
                         ('SYNTHETIC_UNADOPTED', 'NOT_BOUND', 'NOT_BOUND', 'NOT_BOUND'))
        self.assertIs(body['policy_adopted'], False)
        self.assertIs(body['funds_executed'], False)
        self.assertIs(body['workspace_mutated'], False)
        self.assertEqual(body['cut'], service.machine.state_digest())
        self.assertEqual(body['memo_balances'], {'9150': 70000, '9160': 20000})
        self.assertEqual(by_code(body)['1100']['balance'], 70000)
        # 1000 is a contra memo: a draw credits it and a repayment debits it
        self.assertEqual((by_code(body)['1000']['debit_total'], by_code(body)['1000']['credit_total']), (20000, 90000))

    def test_dimensions_ride_on_entries_not_in_codes(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        body = candidate(service)
        for entry in body['entries']:
            self.assertEqual(set(entry['dimensions']),
                             {'asset', 'advance_id', 'claim_id', 'sim_day', 'chart_version', 'terms_version'}
                             | ({'tier'} if entry['source'] == 'ALLOWANCE' else set()))
            self.assertEqual(entry['dimensions']['chart_version'], 'SIMULATION_FIXED_V2')
            for line in entry['lines']:
                self.assertNotIn(':', line['account'])
                self.assertIn(line['account'], coa.CHART)
        interest = [entry for entry in body['entries'] if entry['source'] == 'OVERLAY_INTEREST']
        self.assertEqual(len(interest), 1)
        self.assertEqual(interest[0]['dimensions']['advance_id'], 'sim-a')
        self.assertEqual(interest[0]['dimensions']['sim_day'], 10)
        self.assertEqual(interest[0]['dimensions']['terms_version'], service.terms.status()['terms_version'])
        draws = [e for e in body['entries'] if e['source'] == 'JOURNAL' and e['lines'][0]['account'] == '1100']
        self.assertEqual(draws[0]['dimensions']['claim_id'], 'sim-committed')
        self.assertTrue(any(row['advance_id'] == 'sim-a' and row['code'] == '1100' for row in body['subledger']))

    def test_empty_overlay_and_unbound_terms_post_no_interest(self):
        service = CapitalService()
        draw_book(service)
        body = candidate(service)
        self.assertEqual({e['dimensions']['terms_version'] for e in body['entries'] if e['source'] == 'JOURNAL'}, {'NOT_BOUND'})
        self.assertFalse([e for e in body['entries'] if e['source'] == 'OVERLAY_INTEREST'])
        self.assertTrue({'1110', '4100', '4110', '9700', '9790'}.isdisjoint(by_code(body)))
        self.assertEqual(body['sim_day'], 0)

    def test_empty_book_is_a_valid_candidate(self):
        body = candidate(CapitalService())
        self.assertEqual(body['mode'], 'LOCAL_PROJECTION_COA_CANDIDATE')
        self.assertTrue(all(row['matched'] for row in body['conservation']))


class InterestTests(unittest.TestCase):
    def test_ten_days_post_1110_debit_and_4100_credit(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        body = candidate(service)
        expected = formula(90000 * 10, tier('T1')['all_in_bps_annual'])
        self.assertEqual(expected, 172)
        accounts = by_code(body)
        self.assertEqual((accounts['1110']['debit_total'], accounts['1110']['credit_total']), (expected, 0))
        self.assertEqual((accounts['4100']['credit_total'], accounts['4100']['debit_total']), (expected, 0))
        self.assertTrue({'4110', '9700', '9790'}.isdisjoint(accounts))
        self.assertEqual(total(body, '1110', 'debit'), row(service)['interest_due_krw'])
        for entry, line in lines(body, '1110'):
            self.assertEqual((entry['source'], line['interest_kind']), ('OVERLAY_INTEREST', 'CONTRACT'))

    def test_default_interest_after_maturity_while_performing_goes_to_4110(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        tick(service, 'c2', 10, 75)
        body = candidate(service)
        bps = tier('T1')['all_in_bps_annual']
        accounts = by_code(body)
        self.assertEqual(accounts['4100']['credit_total'], row(service)['interest_due_krw'])
        self.assertEqual(accounts['4110']['credit_total'], row(service)['default_interest_due_krw'])
        self.assertGreater(accounts['4110']['credit_total'], 0)
        self.assertEqual(accounts['1110']['debit_total'], accounts['4100']['credit_total'] + accounts['4110']['credit_total'])
        self.assertEqual(accounts['4100']['credit_total'], formula(90000 * 60, bps))
        self.assertTrue({'9700', '9790'}.isdisjoint(accounts))

    def test_accrual_after_default_goes_to_the_9700_memo_not_4100(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        self.assertEqual(run(service, 'default', 'sim-a', 'a-default')['outcome'], 'ACCEPTED')
        tick(service, 'c2', 10, 20)
        body = candidate(service)
        bps = tier('T1')['all_in_bps_annual']
        first = formula(90000 * 10, bps)
        second = formula(90000 * 10, bps + terms_value('interest_rate')['default_interest_add_bps_annual'])
        self.assertEqual(row(service)['default_interest_due_krw'], second)
        self.assertGreater(second, 0)
        accounts = by_code(body)
        # before DEFAULTED: income. After: the memo only, and income does not grow.
        self.assertEqual(accounts['4100']['credit_total'], first)
        self.assertEqual(accounts['1110']['debit_total'], first)
        self.assertEqual(accounts['9700']['debit_total'], second)
        self.assertEqual(accounts['9790']['credit_total'], second)
        self.assertEqual(accounts['9700']['normal'], 'debit')
        for entry, line in lines(body, '9700'):
            self.assertEqual(entry['dimensions']['sim_day'], 20)
        self.assertEqual(coa.CHART['9700'][0], 'MEMO_SUSPENDED_INTEREST_AFTER_DEFAULT')

    def test_demo_book_defaulted_advance_is_memo_and_a_performing_one_is_income(self):
        service = CapitalService()
        for advance, fixture, prefix in (('sim-defaulted', 'sim-committed', 'd'), ('sim-unbound', 'sim-committed', 'u')):
            run(service, 'offer', advance, f'{prefix}-offer', fixture_id=fixture, amount=40000)
            run(service, 'approve', advance, f'{prefix}-approve')
            run(service, 'bind_settlement', advance, f'{prefix}-bind')
            run(service, 'draw', advance, f'{prefix}-draw')
        run(service, 'default', 'sim-defaulted', 'd-default')
        tick(service, 'c1', 0, 10)
        body = candidate(service)
        for entry, line in lines(body, '9700'):
            self.assertEqual(entry['dimensions']['advance_id'], 'sim-defaulted')
        for entry, line in lines(body, '4100'):
            self.assertEqual(entry['dimensions']['advance_id'], 'sim-unbound')
        self.assertGreater(total(body, '9700', 'debit'), 0)
        self.assertGreater(total(body, '4100', 'credit'), 0)
        self.assertEqual(service.reconciliation(None, 'coa-candidate')['status'], 'MATCHED')


class MemoOnlyTests(unittest.TestCase):
    def test_settlement_claim_face_appears_only_in_9100_and_9110(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        body = candidate(service)
        evidence = [entry for entry in body['entries'] if entry['source'] == 'EVIDENCE']
        self.assertTrue(evidence)
        for entry in evidence:
            self.assertEqual(entry['dimensions']['advance_id'], None)
            self.assertEqual({line['account'] for line in entry['lines']} - {'9100', '9110'}, set())
        others = [entry for entry in body['entries'] if entry['source'] != 'EVIDENCE']
        for entry in others:
            self.assertFalse({line['account'] for line in entry['lines']} & {'9100', '9110'})
        gross = sum(view['claim']['gross'] for view in
                    (service.fixtures.view(key) for key in sorted(service.fixtures.projection_ids)))
        self.assertEqual(total(body, '9100', 'debit'), gross)
        self.assertEqual(total(body, '9110', 'credit'), gross)
        asset_codes = {code for code, spec in coa.CHART.items() if spec[1] in ('ASSET', 'CONTRA_ASSET')}
        for entry in body['entries']:
            for line in entry['lines']:
                if line['account'] in asset_codes:
                    self.assertNotEqual(entry['source'], 'EVIDENCE')
        # the asset side sees principal and interest only, never the face
        asset_debits = sum(total(body, code, 'debit') for code in asset_codes)
        self.assertEqual(asset_debits, 90000 + total(body, '1110', 'debit'))
        self.assertNotEqual(asset_debits, gross)


class ReconciliationTests(unittest.TestCase):
    def clean_book(self):
        service = CapitalService()
        draw_book(service)
        tick(service, 'c1', 0, 10)
        run(service, 'repay', 'sim-a', 'a-repay', amount=10000, sequence=1)
        tick(service, 'c2', 10, 30)
        return service

    def test_both_new_checks_are_matched_on_a_clean_book(self):
        report = self.clean_book().reconciliation(None, 'coa-candidate')
        status = {check['id']: check['status'] for check in report['checks']}
        self.assertEqual(tuple(status), recon.CHECK_IDS + (recon.OVERLAY_CHECK_ID,) + recon.COA_CHECK_IDS)
        self.assertEqual(status['coa_candidate_totals_vs_v1'], 'MATCHED')
        self.assertEqual(status['interest_ledger_vs_projection'], 'MATCHED')
        self.assertEqual(report['status'], 'MATCHED')
        self.assertEqual(report['coa_candidate'], {
            'chart': 'SIMULATION_FIXED_V2', 'coa_version': 'CAPITAL-COA-V1',
            'accounting_policy': 'SYNTHETIC_UNADOPTED', 'tax': 'NOT_BOUND', 'policy_adopted': False})
        self.assertEqual(report['source_cut'], 'NOT_BOUND')

    def test_empty_and_untouched_books_are_matched(self):
        self.assertEqual(CapitalService().reconciliation(None, 'coa-candidate')['status'], 'MATCHED')
        service = CapitalService()
        draw_book(service)
        self.assertEqual(service.reconciliation(None, 'coa-candidate')['status'], 'MATCHED')

    def test_tampered_totals_flip_the_matching_check(self):
        service = self.clean_book()
        journal = service.machine.export_journal()
        evidence = [service.fixtures.view(key) for key in sorted(service.fixtures.projection_ids)]
        v1 = projection.SimulationProjection().project(journal, evidence)
        good = coa.CoaCandidateProjection().project(journal, evidence, overlay_entries=service.overlay_entries)
        self.assertTrue(coa.totals_match_v1(good, v1))
        self.assertTrue(coa.interest_matches_ledger(good, service.overlay_entries))
        for code, field in (('1100', 'debit_total'), ('1100', 'credit_total'), ('1100', 'balance'),
                            ('9100', 'debit_total'), ('9110', 'credit_total')):
            bad = copy.deepcopy(good)
            next(a for a in bad['accounts'] if a['code'] == code)[field] += 1
            with self.subTest(code=code, field=field):
                self.assertFalse(coa.totals_match_v1(bad, v1))
        bad = copy.deepcopy(good)
        next(a for a in bad['accounts'] if a['code'] == '4100')['credit_total'] += 1
        self.assertFalse(coa.interest_matches_ledger(bad, service.overlay_entries))
        bad = copy.deepcopy(good)
        next(line for entry in bad['entries'] for line in entry['lines'] if line['account'] == '1110')['amount'] += 1
        self.assertFalse(coa.interest_matches_ledger(bad, service.overlay_entries))
        self.assertFalse(coa.totals_match_v1({}, v1))
        self.assertFalse(coa.interest_matches_ledger({}, service.overlay_entries))

    def test_a_dropped_overlay_posting_is_a_mismatch(self):
        service = self.clean_book()
        journal = service.machine.export_journal()
        evidence = [service.fixtures.view(key) for key in sorted(service.fixtures.projection_ids)]
        good = coa.CoaCandidateProjection().project(journal, evidence, overlay_entries=service.overlay_entries)
        # the ledger records more than the projection posted
        shorter = [entry for entry in service.overlay_entries if entry['overlay_id'] != 'c2:interest:sim-a']
        short_projection = coa.CoaCandidateProjection().project(journal, evidence, overlay_entries=shorter)
        self.assertFalse(coa.interest_matches_ledger(short_projection, service.overlay_entries))

    def test_recon_payload_shape_failure_marks_all_checks(self):
        report = recon.build_reconciliation(
            payload=None, unreadable=None, fixture_rows={}, fixtures_digest='x', settlement_source=None,
            projection_port=projection.SimulationProjection(), probe_operation_id=None, instance_id='i',
            operation_capacity=1, workspace_status='ACTIVE', coa_port=coa.CoaCandidateProjection(), overlay_entries=[])
        self.assertEqual([check['id'] for check in report['checks']], list(recon.CHECK_IDS + recon.COA_CHECK_IDS))
        self.assertTrue(all(check['status'] == 'RECON_MISMATCH' for check in report['checks']))

    def test_projection_and_recon_are_read_only(self):
        service = self.clean_book()
        before = service._frozen()
        candidate(service)
        service.reconciliation(None, 'coa-candidate')
        self.assertEqual(service._frozen(), before)

    def test_manifest_is_unchanged_by_the_candidate(self):
        service = self.clean_book()
        first = service.export_manifest()
        candidate(service)
        service.reconciliation(None, 'coa-candidate')
        second = service.export_manifest()
        self.assertEqual(first['content_digest'], second['content_digest'])
        self.assertEqual(first['sections']['projection'], second['sections']['projection'])


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(0)
        cls.port = cls.server.server_port
        cls.service = cls.server.service
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()
        cls.doc = facade_schema.load_contract()
        draw_book(cls.service)
        tick(cls.service, 'h1', 0, 10)
        cls.tokens = {'organizer': json.loads(cls.get('/api/state')[1])['local_token']}
        for role in ROLES:
            if role != 'organizer':
                cls.tokens[role] = cls.post('/api/session', {'role': role})['local_token']

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(timeout=2)

    @classmethod
    def get(cls, path, token=None):
        client = HTTPConnection('127.0.0.1', cls.port, timeout=5)
        client.request('GET', path, headers={'X-Capital-Token': token} if token else {})
        response = client.getresponse()
        raw, status = response.read(), response.status
        client.close()
        return status, raw

    @classmethod
    def post(cls, path, body):
        client = HTTPConnection('127.0.0.1', cls.port, timeout=5)
        client.request('POST', path, body=json.dumps(body).encode(),
                       headers={'Content-Type': 'application/json', 'X-Capital-Token': cls.tokens['organizer']})
        response = client.getresponse()
        raw = response.read()
        client.close()
        return json.loads(raw)

    def route(self, path):
        return next(item for item in self.doc['routes'] if item['method'] == 'GET' and item['path'] == path)

    def test_candidate_route_balances_and_matches_the_facade_schema(self):
        status, raw = self.get('/api/projection?mode=coa-candidate')
        self.assertEqual(status, 200)
        body = json.loads(raw)
        facade_schema.validate(body, self.route('/api/projection')['response'], self.doc)
        self.assertEqual(body['chart'], 'SIMULATION_FIXED_V2')
        self.assertTrue(body['balance_groups'])
        self.assertTrue(all(g['debit'] == g['credit'] for g in body['balance_groups']))
        status, raw = self.get('/api/projection')
        v1 = json.loads(raw)
        self.assertEqual(v1['chart'], 'SIMULATION_FIXED_V1')
        facade_schema.validate(v1, self.route('/api/projection')['response'], self.doc)
        tainted = dict(body, not_in_facade=1)
        with self.assertRaises(facade_schema.SchemaError):
            facade_schema.validate(tainted, self.route('/api/projection')['response'], self.doc)

    def test_recon_candidate_route_matches_the_facade_schema(self):
        status, raw = self.get('/api/reconciliation?mode=coa-candidate')
        self.assertEqual(status, 200)
        body = json.loads(raw)
        facade_schema.validate(body, self.route('/api/reconciliation')['response'], self.doc)
        self.assertEqual(body['status'], 'MATCHED')
        plain = json.loads(self.get('/api/reconciliation')[1])
        self.assertEqual(len(plain['checks']), 6 + (recon.OVERLAY_CHECK_ID in [c['id'] for c in plain['checks']]))
        self.assertEqual(len(body['checks']), len(plain['checks']) + len(recon.COA_CHECK_IDS))
        self.assertNotIn('coa_candidate', plain)
        facade_schema.validate(plain, self.route('/api/reconciliation')['response'], self.doc)

    def test_allowance_route_has_required_tier_provenance_and_strict_line_evidence(self):
        body = json.loads(self.get('/api/projection?mode=coa-candidate')[1])
        entry = next(e for e in body['entries'] if e['source'] == 'ALLOWANCE')
        self.assertEqual(entry['dimensions']['tier'], 'T1')
        self.assertEqual(entry['dimensions']['advance_id'], 'sim-a')
        self.assertEqual(entry['evidence']['operation_id'], 'a-draw')
        self.assertEqual(body['allowance']['allowance_component_krw'], 1350)
        self.assertEqual(body['allowance']['export'], 'NOT_IN_EXPORT_V1')
        for mutate in ('tier', 'leg', 'extra'):
            bad = copy.deepcopy(body)
            changed = next(e for e in bad['entries'] if e['source'] == 'ALLOWANCE')
            if mutate == 'tier':
                changed['dimensions'].pop('tier')
            elif mutate == 'leg':
                changed['lines'][0].pop('leg')
            else:
                changed['evidence']['not_in_contract'] = True
            with self.assertRaises(facade_schema.SchemaError):
                facade_schema.validate(bad, self.route('/api/projection')['response'], self.doc)

    def test_roles_and_bad_modes(self):
        for role in ('organizer', 'auditor'):
            self.assertEqual(self.get('/api/projection?mode=coa-candidate', self.tokens[role])[0], 200, role)
        for role in ('observer', 'agent'):
            plain = self.get('/api/projection', self.tokens[role])[0]
            self.assertEqual(self.get('/api/projection?mode=coa-candidate', self.tokens[role])[0], plain, role)
        for path in ('/api/projection?mode=coa-candidate&mode=simulation', '/api/projection?mode=coa',
                     '/api/reconciliation?mode=coa-candidate&mode=simulation', '/api/reconciliation?mode=nope'):
            status, raw = self.get(path)
            self.assertEqual((status, json.loads(raw)['error']), (400, 'NOT_BOUND'), path)

    def test_the_contract_lists_the_new_query_and_error(self):
        self.assertIn('ASSET_MISMATCH', self.route('/api/projection')['errors'])
        self.assertEqual(self.route('/api/reconciliation')['query'], ['operation_id', 'mode'])


if __name__ == '__main__':
    unittest.main()
