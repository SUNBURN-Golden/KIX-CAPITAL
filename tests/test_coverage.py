"""CAP coverage map against the requirements doc and readiness groups."""
import json
import re
import unittest
from collections import Counter
from pathlib import Path

from capital.readiness import GROUPS
from capital.service import CapitalService
from scripts import acceptance

ROOT = Path(__file__).resolve().parents[1]
HANDBOOK = ROOT / 'docs' / 'OPERATOR_HANDBOOK_KO.md'
_STALE_REBASE = re.compile(r'(rebase|re-based|재기준|리베이스).{0,160}(DECISION_REQUIRED|결정 대기)'
                           r'|(DECISION_REQUIRED|결정 대기).{0,160}(rebase|re-based|재기준|리베이스)',
                           re.IGNORECASE | re.DOTALL)


def handbook_section(text, name):
    start = '<!-- handbook-section:%s -->' % name
    if start not in text:
        return ''
    body = text.split(start, 1)[1]
    return body.split('<!-- /handbook-section -->', 1)[0]


def handbook_rebase_errors(text):
    errors = []
    risk = handbook_section(text, 'portfolio-risk-analytics')
    if not risk:
        errors.append('risk section missing')
    if 'NOT_REBASED / DECISION_REQUIRED' in risk:
        errors.append('retired NOT_REBASED / DECISION_REQUIRED in risk section')
    for token in ('docs/decisions/CAPITAL_DEFAULT_RECOVERY.md', 'overlay-recovery-writeoff',
                  'PROVISIONAL', 'interest_rebased'):
        if token not in risk:
            errors.append('risk section lacks ' + token)
    if _STALE_REBASE.search(text):
        errors.append('stale rebase wording in handbook')
    return errors
REQUIREMENTS = ROOT / 'docs' / 'CAPITAL_REQUIREMENTS_KO.md'
COVERAGE = ROOT / 'docs' / 'CAP_COVERAGE.md'
REGISTRY_NOTE = ROOT / 'docs' / 'decisions' / 'CAPITAL_CLAIM_SLICE_REGISTRY.md'


def requirements_header(text):
    """Everything before the first '## ' heading: the pin-scope paragraph."""
    return text.split('\n## ', 1)[0]


def claim_table(name):
    return json.loads((ROOT / 'tests' / f'{name}.json').read_text(encoding='utf-8'))


def requirements_header_errors(header, registry_note):
    """The header must scope executable/reference pins and mark each
    decision note's recorded research baseline as provenance, not a binding."""
    errors = []
    for needle in ('8ba7f6c36373ac0ec49246f51f7471c164ac3a28',
                   'e2a029d8ac3af7575888dac22fc4bf173ebec232'):
        if needle not in header:
            errors.append('requirements header lacks executable pin ' + needle[:7])
    manifest = json.loads((ROOT / 'capital/vendor/manifest.json').read_text(encoding='utf-8'))
    entries = re.findall(r'^- \(\d+\) \*\*`([a-f0-9]{40})`\*\* (.*)$', header, re.M)
    scopes = [
        (manifest['commit'], ['capital/vendor/manifest.json', f"파일 {len(manifest['files'])}개",
                              'SHA256', 'OpenAPI', 'SDK', '로컬 게이트'],
         ['upstream_claims', 'fsm_contract_claims', 'ce1_claims', 'readiness_claims',
          'contract_invariants']),
        (claim_table('read_model_claims')['pinned_sha'],
         ['READ_MODEL_QUERIES.md', 'CAPITAL_READ_MODEL_QUERY_PIN.md'], ['read_model_claims']),
        (claim_table('agent_claims')['pinned_sha'],
         ['AI_DELEGATION_AUTHORITY.md', 'ADAPTER_EVENT_IDENTITY.md', 'reference/ai_delegation/'],
         ['agent_claims', 'adapter_identity_claims']),
        (claim_table('lifecycle_claims')['pinned_sha'],
         ['STATE_LIFECYCLE.md', 'LC-TERM', 'LC-FACT', 'LC-CUT'], ['lifecycle_claims']),
    ]
    if len(entries) != len(scopes):
        errors.append('unexpected Protocol inventory size')
    for pin, tokens, tables in scopes:
        entry = dict(entries).get(pin, '')
        for token in tokens:
            if token not in entry:
                errors.append(f'{pin[:7]} lacks {token}')
        for table in tables:
            consumers = [sha for sha, body in entries if f'tests/{table}.json' in body]
            if consumers != [pin] or claim_table(table)['pinned_sha'] != pin:
                errors.append(f'wrong citation for {table}')
    if '모든 Protocol 출처는 위 두 SHA 중' in header:
        errors.append('requirements header still binds every Protocol citation to two SHAs')
    for needle in ('실행·참조', 'bases', 'CAPITAL_CLAIM_SLICE_REGISTRY.md', '9eb6b9f',
                   '구속이 아니'):
        if needle not in header:
            errors.append('requirements header lacks baseline scoping ' + needle)
    if '9eb6b9f' not in registry_note:
        errors.append('CAPITAL_CLAIM_SLICE_REGISTRY.md no longer records the 9eb6b9f baseline')
    return errors


def acceptance_summary_errors(text):
    section = text.partition('## 증거와 `acceptance.py`')[2].split('\n## ', 1)[0]
    inventory = re.findall(r'^\| (\d+) \| `python3 ([^`]+)` \| (\d+) \|$', section, re.M)
    errors = []
    for checkout in (None, 'PATH'):
        plan = acceptance.build_plan(ROOT, protocol_dir=checkout)
        commands = next(stage['commands'] for stage in plan if stage['id'] == 'upstream-claims')
        expected = []
        total = divergences = 0
        skipped = []
        for number, (_, script, *args) in enumerate(commands, 1):
            name = Path(script).stem.removesuffix('_check')
            rows = claim_table(name)['claims']
            if name == 'read_model_claims':
                if args != (['--protocol-dir', checkout] if checkout else []):
                    errors.append('unexpected read-model arguments')
                args = []
            expected.append((str(number), ' '.join([script, *args]), str(len(rows))))
            if not checkout and name == 'read_model_claims':
                skipped.append(f'`{script}`')
                continue
            total += len(rows)
            # Only these checkers report divergences separately from passes.
            if name in ('read_model_claims', 'readiness_claims'):
                divergences += sum(row.get('disposition') == 'DOCUMENTED_DIVERGENCE'
                                   for row in rows)
        if inventory != expected:
            errors.append('incorrect command order, flags or row counts')
        label = '유효한 `--protocol-dir PATH`' if checkout else '미지정'
        summary = (f'| {label} | {total - divergences} | {total} | 0 | {divergences} | '
                   f'{" ".join(skipped) or "없음"} |')
        if summary not in section.splitlines():
            errors.append('expected ' + summary)
    for token in ('SKIPPED', '0행', 'stages[*].skipped', '세 번째 명령에만'):
        if token not in section:
            errors.append('missing skip or checkout detail ' + token)
    return errors


CAP_IDS = [f'CAP-{index:02d}' for index in range(1, 21)]
STATUS_TOKENS = (
    'SIMULATED',
    'READ_ONLY_FIXTURE',
    'NOT_BOUND',
    'DECISION_REQUIRED',
    'NOT_AUTHORIZED',
)
LOCAL_CANDIDATE = ('CAP-09', 'CAP-10', 'CAP-13', 'CAP-14', 'CAP-15', 'CAP-16')
_TOKEN = re.compile(
    r'(?<![A-Z_])(SIMULATED|READ_ONLY_FIXTURE|NOT_BOUND|DECISION_REQUIRED|NOT_AUTHORIZED)(?![A-Z_])')
_OWNER_NODE = re.compile(r'`[^`]+`')
_OWNER_NOTE = re.compile(r'docs/decisions/[A-Za-z0-9][A-Za-z0-9_.-]*\.md')
_ALLOWED = {
    'AVAILABLE_LOCAL': {'SIMULATED', 'READ_ONLY_FIXTURE'},
    'DECISION_REQUIRED': {'DECISION_REQUIRED', 'SIMULATED'},
    'UPSTREAM_REQUIRED': {'NOT_BOUND', 'NOT_AUTHORIZED', 'SIMULATED'},
    'NOT_AUTHORIZED': {'NOT_AUTHORIZED', 'SIMULATED'},
}


def first_status(cell):
    match = _TOKEN.search(cell)
    return match.group(1) if match else None


def table_rows(text):
    rows = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith('|'):
            continue
        cells = [cell.strip() for cell in stripped.strip('|').split('|')]
        if not cells or not re.fullmatch(r'CAP-\d+', cells[0]):
            continue
        rows.append((cells, line))
    return rows


def readiness_map(groups):
    """cap -> list of group statuses, in group order."""
    found = {cap: [] for cap in CAP_IDS}
    for group in groups:
        status = group['status']
        for cap in group['requirements']:
            found.setdefault(cap, []).append(status)
    return found


def allowed_statuses(group_statuses):
    union = set()
    for status in group_statuses:
        if status not in _ALLOWED:
            return None
        union |= _ALLOWED[status]
    return union


def check_coverage(coverage_text, requirements_text, groups):
    """Errors for a coverage table. Empty means the table agrees."""
    errors = []
    coverage_rows = table_rows(coverage_text)
    ids = [cells[0] for cells, _line in coverage_rows]
    counts = Counter(ids)
    for cap in CAP_IDS:
        if counts[cap] == 0:
            errors.append(f'missing {cap}')
        elif counts[cap] > 1:
            errors.append(f'duplicate {cap}')
    for cap in counts:
        if cap not in CAP_IDS:
            errors.append(f'unknown id {cap}')
    if ids != CAP_IDS and not any(error.startswith(('missing ', 'duplicate ', 'unknown id ')) for error in errors):
        errors.append('CAP ids are not in order CAP-01..CAP-20')

    requirement_status = {}
    requirement_rows = table_rows(requirements_text)
    requirement_ids = [cells[0] for cells, _line in requirement_rows]
    if requirement_ids != CAP_IDS:
        errors.append('requirements doc does not list CAP-01..CAP-20 once each')
    for cells, line in requirement_rows:
        if '완료 아님' not in line and '완료' in line:
            errors.append(f'{cells[0]}: requirements row contains 완료')
        if re.search(r'\bCOMPLETE\b|\bDONE\b', line):
            errors.append(f'{cells[0]}: requirements row contains COMPLETE or DONE')
        if len(cells) < 4:
            errors.append(f'{cells[0]}: requirements row is short')
            continue
        token = first_status(cells[3])
        if token is None:
            errors.append(f'{cells[0]}: requirements status has no token')
        else:
            requirement_status[cells[0]] = token
        if cells[0] in LOCAL_CANDIDATE and '로컬' not in cells[3]:
            errors.append(f'{cells[0]}: requirements status missing local-candidate marker')

    groups_for = readiness_map(groups)
    seen = set()
    for cells, _line in coverage_rows:
        cap = cells[0]
        if cap in seen or cap not in CAP_IDS:
            continue
        seen.add(cap)
        if len(cells) != 5:
            errors.append(f'{cap}: coverage row must have 5 columns')
            continue
        _identity, requirement, owner, status, reason = cells
        if not requirement or not reason:
            errors.append(f'{cap}: requirement and reason must be non-empty')
        if not owner or not (_OWNER_NODE.search(owner) or _OWNER_NOTE.search(owner)):
            errors.append(f'{cap}: owner must name a node or a decision note')
        if status not in STATUS_TOKENS:
            errors.append(f'{cap}: status {status!r} is not allowed')
            continue
        if cap in requirement_status and status != requirement_status[cap]:
            errors.append(
                f'{cap}: coverage {status} disagrees with requirements token {requirement_status[cap]}')
        group_statuses = groups_for.get(cap) or []
        if not group_statuses:
            errors.append(f'{cap}: missing from readiness groups')
            continue
        union = allowed_statuses(group_statuses)
        if union is None:
            errors.append(f'{cap}: unknown readiness status in {group_statuses}')
            continue
        if status not in union:
            errors.append(f'{cap}: {status} is outside readiness statuses {group_statuses}')
        if status == 'DECISION_REQUIRED' and 'DECISION_REQUIRED' not in group_statuses:
            errors.append(f'{cap}: DECISION_REQUIRED coverage needs a DECISION_REQUIRED group')
    return errors


class CoverageTests(unittest.TestCase):
    def test_committed_map_matches_requirements_and_readiness(self):
        errors = check_coverage(
            COVERAGE.read_text(encoding='utf-8'),
            REQUIREMENTS.read_text(encoding='utf-8'),
            GROUPS)
        self.assertEqual(errors, [])
        ready = CapitalService().readiness()
        self.assertEqual(ready['upstream_nodes_completed'], [])
        self.assertEqual([cells[0] for cells, _line in table_rows(REQUIREMENTS.read_text(encoding='utf-8'))], CAP_IDS)

    def test_decision_notes_are_cited_and_rebase_wording_retired(self):
        text = COVERAGE.read_text(encoding='utf-8')
        rows = {l.split('|')[1].strip(): l for l in text.splitlines() if l.startswith('| CAP-')}
        recovery = 'docs/decisions/CAPITAL_DEFAULT_RECOVERY.md'
        posting = 'docs/decisions/CAPITAL_REPAYMENT_POSTING.md'
        for cap in ('CAP-01', 'CAP-04'):
            self.assertIn(recovery, rows[cap])
        for cap in ('CAP-01', 'CAP-11'):
            self.assertIn(posting, rows[cap])
        line9 = text.splitlines()[8]
        self.assertIn(recovery, line9)
        self.assertIn(posting, line9)
        for rel in ('README.md', 'docs/INTEGRATION.md', 'docs/CAPITAL_REQUIREMENTS_KO.md',
                    'docs/OPERATOR_HANDBOOK_KO.md'):
            body = (ROOT / rel).read_text(encoding='utf-8')
            self.assertIsNone(_STALE_REBASE.search(body), rel)

    def test_requirements_header_scopes_pins_to_consumers(self):
        header = requirements_header(REQUIREMENTS.read_text(encoding='utf-8'))
        note = REGISTRY_NOTE.read_text(encoding='utf-8')
        self.assertEqual(requirements_header_errors(header, note), [])
        stale = header + '\n모든 Protocol 출처는 위 두 SHA 중 해당 범위의 것에 고정한다.\n'
        self.assertTrue(requirements_header_errors(stale, note))
        for needle in ('bases', '9eb6b9f', '구속이 아니'):
            mutated = header.replace(needle, 'x', 1)
            self.assertNotEqual(mutated, header)
            self.assertTrue(requirements_header_errors(mutated, note), needle)
        self.assertTrue(
            requirements_header_errors(header, note.replace('9eb6b9f', '0000000')))

    def test_read_model_citation_is_independent_of_delivery(self):
        text = REQUIREMENTS.read_text(encoding='utf-8')
        pin = claim_table('read_model_claims')['pinned_sha']
        delivery = claim_table('upstream_claims')['pinned_sha']
        header = requirements_header(text)
        note = REGISTRY_NOTE.read_text(encoding='utf-8')
        self.assertTrue(requirements_header_errors(header.replace(pin, delivery), note))
        cap01, = [line for cells, line in table_rows(text) if cells[0] == 'CAP-01']
        self.assertIn(f'`docs/contracts/READ_MODEL_QUERIES.md`(`{pin[:7]}`)', cap01)

    def test_current_acceptance_summary_tracks_both_plans(self):
        text = HANDBOOK.read_text(encoding='utf-8')
        self.assertEqual(acceptance_summary_errors(text), [])
        for current, stale in (('read_model_claims_check.py` | 113 |',
                                'read_model_claims_check.py` | 39 |'),
                               ('| 394 | 398 |', '| 322 | 324 |'),
                               ('| 283 | 285 | 0 | 2 |', '| 283 | 285 | 0 | 0 |')):
            self.assertTrue(acceptance_summary_errors(text.replace(current, stale, 1)), stale)

    def test_handbook_risk_section_rebase_wording_and_fence(self):
        text = HANDBOOK.read_text(encoding='utf-8')
        self.assertEqual(handbook_rebase_errors(text), [])
        old = '마진 가속 후의 만기 재기준(`NOT_REBASED / DECISION_REQUIRED`)은 반영하지 않는다.'
        for name in ('portfolio-risk-analytics', 'margin-cure-default'):
            section = handbook_section(text, name)
            self.assertTrue(section, name)
            mutated = text.replace(section, section + ' ' + old, 1)
            self.assertNotEqual(mutated, text)
            self.assertIsNotNone(_STALE_REBASE.search(mutated))
            self.assertTrue(handbook_rebase_errors(mutated), name)
        risk = handbook_section(text, 'portfolio-risk-analytics')
        for token in ('overlay-recovery-writeoff', 'CAPITAL_DEFAULT_RECOVERY.md'):
            self.assertIn(token, risk)
            mutated = text.replace(risk, risk.replace(token, 'x'), 1)
            self.assertTrue(handbook_rebase_errors(mutated), token)

    def test_missing_duplicate_and_flipped_status_fail(self):
        original = COVERAGE.read_text(encoding='utf-8')
        requirements = REQUIREMENTS.read_text(encoding='utf-8')
        dropped = original.replace(
            '| CAP-07 | 최초 판매·반복 리셀·입장 연계 | `Commerce` · `Protocol` | NOT_BOUND | upstream, not adopted. Commerce 실여정과 Protocol producer tuple이 없다. |\n',
            '',
            1)
        self.assertTrue(any(error == 'missing CAP-07' for error in check_coverage(dropped, requirements, GROUPS)))
        duplicated = original.replace(
            '| CAP-01 |',
            '| CAP-01 |\n| CAP-01 | 중복 | `product-journey` | SIMULATED | 중복 행 |',
            1)
        self.assertTrue(any(error == 'duplicate CAP-01' for error in check_coverage(duplicated, requirements, GROUPS)))
        flipped = original.replace(
            '| CAP-05 | 청구·수취인·분할 정산 | `product-journey` | READ_ONLY_FIXTURE |',
            '| CAP-05 | 청구·수취인·분할 정산 | `product-journey` | NOT_BOUND |',
            1)
        flipped_errors = check_coverage(flipped, requirements, GROUPS)
        self.assertTrue(any('CAP-05' in error and 'disagrees' in error for error in flipped_errors))
        self.assertTrue(any('CAP-05' in error and 'outside readiness' in error for error in flipped_errors))

    def test_requirements_row_without_a_token_is_an_error(self):
        text = REQUIREMENTS.read_text(encoding='utf-8')
        mutated = text.replace(
            'SIMULATED(자동검증만); 사용자 수용 PENDING',
            '사용자 수용 PENDING',
            1)
        errors = check_coverage(COVERAGE.read_text(encoding='utf-8'), mutated, GROUPS)
        self.assertTrue(any('CAP-20: requirements status has no token' in error for error in errors))

    def test_decision_required_coverage_needs_that_group(self):
        groups = [
            {'id': 'local-only', 'status': 'AVAILABLE_LOCAL', 'requirements': ['CAP-02']},
        ]
        text = (
            '| ID | 요구 | 소유 노드 / 결정 노트 | 상태 | 근거 |\n'
            '| CAP-02 | 수익 | docs/decisions/revenue-participation.md | DECISION_REQUIRED | 미정 |\n'
        )
        requirements = '| CAP-02 | 수익 | 본문 | DECISION_REQUIRED: 미정 |\n'
        errors = check_coverage(text, requirements, groups)
        self.assertTrue(any('DECISION_REQUIRED group' in error for error in errors))


if __name__ == '__main__':
    unittest.main()
