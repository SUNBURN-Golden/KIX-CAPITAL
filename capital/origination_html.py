"""Render one SIMULATED origination inventory as a Korean, offline HTML page.

Use --workspace DIR for a fresh offline report, or --report FILE ( - for stdin)
for an existing JSON report. Redirect stdout outside the source workspace.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from html import escape
from pathlib import Path
import re
import sys

from capital import audit, origination, store, strict_json, underwriting
from capital.protocol import PROVENANCE

FLAGS = ('funds_executed', 'workspace_mutated', 'write_authorized')
PREVIEWS = {'WOULD_ACCEPT': '통과 예상', 'WOULD_REJECT': '거절 예상', 'NOT_APPLICABLE': '단계 미충족'}
ADVICE = {'APPROVE': '승인 권고', 'DECLINE': '거절 권고', 'NOT_BOUND': '심사 근거 부족'}
CHECKS = {
    'U1_SETTLEMENT_EVIDENCE': '정산 근거',
    'U2_REFUND_EXPOSURE': '환불 부담',
    'U3_BORROWING_BASE': '인출 기준액',
    'U4_CONCENTRATION': '집중 한도',
    'U5_DECISION_AUTHORITY': '결정 권한',
    'U6_KYC_AML_STATUS': '고객 확인·자금세탁방지 상태',
}
CAPS = {'single_advance_krw': '개별 잔여 한도', 'beneficiary_aggregate_krw': '수취인 잔여 한도',
        'portfolio_krw': '전체 잔여 한도'}
GATES = ('UNBOUND', 'BOUND', 'MOCK_COMMIT_OBSERVED')
SUPPRESSED = ('WORKSPACE_RESTORE_FAILED', 'INVENTORY_FAILED', 'READ_ONLY_INVARIANT')
BLOCKERS = {
    'APPROVED_PHASE_REQUIRED': '승인 단계에 도달하지 않았습니다.',
    'SETTLEMENT_NOT_COMMITTED': '정산 확정 근거가 없습니다.',
    'ADVANCE_EXCEEDS_OPEN_FACE': '미예약 청구액을 초과합니다.',
    'REFUND_OBLIGATION_OPEN': '미해결 환불 의무가 있습니다.',
    'NO_TIER_FOR_GATE': '해당 정산 상태에 적용할 등급이 없습니다.',
    'BORROWING_BASE_UNDETERMINED': '인출 기준액을 확인할 수 없습니다.',
    'BORROWING_BASE_EXCEEDED': '인출 기준액을 초과합니다.',
    'OPEN_FACE_RESIDUAL_EXCEEDED': '남은 청구액을 초과합니다.',
    'CAP_EXCEEDED': '심사 한도를 초과합니다.',
}


def _require(condition):
    if not condition:
        raise ValueError('invalid origination report')


def _fields(obj, keys):
    _require(type(obj) is dict and set(obj) == set(keys.split()))


def _string(value):
    return type(value) is str and bool(value.strip())


def _sha(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _indexes(actual, expected):
    _require(type(actual) is list and all(type(i) is int for i in actual) and actual == expected)


def _validate_checks(record):
    checks = record['checks']
    _require(type(checks) is list and len(checks) == len(CHECKS))
    failed = []
    for check in checks:
        _fields(check, 'id rule outcome detail')
        key, outcome, detail = check['id'], check['outcome'], check['detail']
        _require(key in CHECKS and outcome in ('PASS', 'FAIL') and type(detail) is dict)
        _require(check['rule'] is None or type(check['rule']) is str)
        if outcome == 'FAIL':
            failed.append(key)
            _require(_string(detail['reason']))
        else:
            _require('reason' not in detail)
        if key == 'U1_SETTLEMENT_EVIDENCE':
            _fields(detail, 'gate tier' if outcome == 'PASS' else 'gate reason')
            _require(detail['gate'] == record['gate'])
            if outcome == 'PASS':
                _require(_string(detail['tier']))
        elif key == 'U2_REFUND_EXPOSURE':
            _fields(detail, 'refund_face' if outcome == 'PASS' else 'refund_face refund_outstanding reason')
            _require(type(detail['refund_face']) is int)
            if outcome == 'FAIL':
                _require(type(detail['refund_outstanding']) is int)
        elif key == 'U3_BORROWING_BASE':
            _fields(detail, 'amount base_krw open_face_residual_krw' + (' reason' if outcome == 'FAIL' else ''))
            base = record['borrowing_base']
            _require(type(detail['amount']) is int and detail['amount'] == record['amount']
                     and type(detail['open_face_residual_krw']) is int)
            if base is None:
                _require(outcome == 'FAIL' and detail['base_krw'] is None)
            else:
                _require(type(detail['base_krw']) is int and detail['base_krw'] == base['base_krw'])
        elif key == 'U4_CONCENTRATION':
            if outcome == 'PASS':
                _require(detail == record['caps_remaining'] and all(type(v) is int for v in detail.values()))
            else:
                _fields(detail, 'cap cap_krw required_krw remaining_krw reason')
                _require(_string(detail['cap']) and all(type(detail[k]) is int for k in
                                                       ('cap_krw', 'required_krw', 'remaining_krw')))
        elif key == 'U5_DECISION_AUTHORITY':
            _fields(detail, 'two_person_required decided_by_role approve_authority')
            _require(outcome == 'PASS' and detail['two_person_required'] is record['two_person_required']
                     and detail['decided_by_role'] == 'auditor' and detail['approve_authority'] == 'CALLER_DECIDED')
        elif key == 'U6_KYC_AML_STATUS':
            _fields(detail, 'kyc_executed')
            _require(outcome == 'PASS' and detail['kyc_executed'] is False)
    _require({c['id'] for c in checks} == CHECKS.keys())
    _require(record['failed_check'] == (failed[0] if failed else None)
             and record['proposal'] == ('DECLINE' if failed else 'APPROVE'))


def _validate_readers(row, source):
    preview, record = row['fsm_preview'], row['underwriting']
    for reader in (preview, record):
        _require(reader['advance_id'] == row['advance_id'] and all(reader[k] is False for k in FLAGS)
                 and reader['observed_state_digest'] == source['restored_state_digest'])
    _require(_string(preview['instance_id']) and preview['instance_id'] == record['instance_id'])
    outcome = preview['outcome']
    _fields(preview, 'instance_id advance_id mode provenance observed_state_digest funds_executed '
            'workspace_mutated write_authorized settlement_gate outcome ' +
            ('predicted_exposure' if outcome == 'WOULD_ACCEPT' else 'reason'))
    _require(outcome in PREVIEWS and preview['mode'] == 'READ_ONLY_PREVIEW'
             and preview['provenance'] == PROVENANCE and preview['settlement_gate'] in GATES)
    _require((row['phase'] == 'OFFERED') == (outcome == 'NOT_APPLICABLE'))
    if outcome == 'WOULD_ACCEPT':
        _require(type(preview['predicted_exposure']) is int and preview['predicted_exposure'] == row['amount'])
    else:
        _require(_string(preview['reason']))
    terms = source['loaded_policy']['terms']
    _require(record['label'] == underwriting.UNDERWRITE_LABEL and record['provisional'] is True
             and record['mode'] == 'SIMULATED_UNDERWRITING_RECORD' and record['decided_by_role'] == 'auditor'
             and all(record[k] is False for k in ('candidate', 'kyc_executed', 'underwriting_executed'))
             and all(record[k] == terms[k] for k in ('note_sha256', 'notes_source', 'terms_version')))
    common = ('label mode provisional status reason terms_version notes_source note_sha256 '
              'rules_version advance_id candidate decided_by_role kyc_executed underwriting_executed '
              'funds_executed workspace_mutated write_authorized instance_id observed_state_digest')
    if record['status'] == 'NOT_BOUND':
        _require(_string(record['reason']) and record['rules_version'] is None)
        _fields(record, common)
        return
    _fields(record, common + ' phase gate tier amount beneficiary_role borrowing_base caps_remaining '
            'two_person_required checks failed_check proposal inputs_digest sim_day')
    _require(record['status'] == 'BOUND' and record['reason'] is None and _sha(record['inputs_digest'])
             and _sha(record['note_sha256']) and _string(record['rules_version']) and _string(record['terms_version'])
             and type(record['sim_day']) is int and record['sim_day'] == source['recorded_sim_day']
             and type(record['amount']) is int and record['amount'] == row['amount']
             and record['phase'] == row['phase'] and record['gate'] in GATES and _string(record['tier'])
             and type(record['two_person_required']) is bool and terms['status'] != 'NOT_BOUND'
             and _string(record['beneficiary_role']))
    caps, base = record['caps_remaining'], record['borrowing_base']
    _require(type(caps) is dict and caps.keys() == CAPS.keys() and all(type(n) is int for n in caps.values()))
    if base is not None:
        _fields(base, 'eligible_face advance_rate_bps base_krw' +
                (' slice_encumbered_krw' if 'slice_encumbered_krw' in base else ''))
        _require(all(type(n) is int for n in base.values()))
    _validate_checks(record)


def _validate_policy(source):
    policy = source['loaded_policy']
    _fields(policy, 'terms slice_policy inputs_digest')
    terms = policy['terms']
    _require(type(source['recorded_sim_day']) is int and source['recorded_sim_day'] >= 0
             and all(_sha(source[k]) for k in ('restored_state_digest', 'overlay_state_digest', 'fixtures_digest'))
             and _sha(policy['inputs_digest']) and _string(source['vendor_pin']['commit']))
    _require(terms['status'] in ('BOUND', 'PARTIAL', 'NOT_BOUND') and terms['provisional'] is True
             and (terms['note_sha256'] is None or _sha(terms['note_sha256']))
             and (terms['terms_version'] is None or _string(terms['terms_version'])) and _string(terms['notes_source']))
    if policy['slice_policy'] is not None:
        _require(_sha(policy['slice_policy']['policy_digest']))


def _validate_inventory(source, rows):
    refs = source['references']
    terms = source['loaded_policy']['terms']
    _fields(refs, 'f04 overlay fixtures portfolio')
    _require(all(type(items) is list for items in refs.values()))
    recon = source['audit']['recon']
    _require(type(source['audit']['entry_count']) is int
             and len(refs['f04']) == source['audit']['entry_count'] == recon['entry_count']
             and recon['fixtures_digest'] == source['fixtures_digest']
             and (not refs['overlay'] or recon['scope']['overlay_state_digest'] == source['overlay_state_digest']))
    by_case = defaultdict(list)
    for kind, prefix in (('f04', 'payload'), ('overlay', 'overlay')):
        for i, ref in enumerate(refs[kind]):
            _require(type(ref['index']) is int and ref['index'] == i and _sha(ref['sha256'])
                     and ref['pointer'] == f'/{prefix}/journal/{i}')
            if kind == 'f04':
                _require(_string(ref['operation_id']) and _string(ref['advance_id']) and _string(ref['op']))
                by_case[ref['advance_id']].append(i)
            else:
                _require(_string(ref['overlay_id']) and _string(ref['kind']))
    # Use the report's accepted-operation references to reject omitted or extra
    # inventory rows, without replaying the FSM or inferring any financial amount.
    portfolio = refs['portfolio']
    _require([p['advance_id'] for p in portfolio] == sorted(by_case))
    expected = {}
    for item in portfolio:
        aid = item['advance_id']
        _require(_sha(item['view_sha256']))
        _indexes(item['f04_indexes'], by_case[aid])
        ops = {refs['f04'][i]['op'] for i in by_case[aid]}
        _require('offer' in ops and ops <= {'offer', 'approve', 'bind_settlement', 'reject', 'cancel',
                                           'draw', 'repay', 'default', 'close'})
        if not ops.intersection(('draw', 'reject', 'cancel')):
            expected[aid] = (item['fixture_id'], 'APPROVED' if 'approve' in ops else 'OFFERED')
    _require([row['advance_id'] for row in rows] == list(expected))
    for row in rows:
        _fields(row, 'advance_id fixture_id claim_id phase amount fsm_preview underwriting source_references')
        aid, links = row['advance_id'], row['source_references']
        _fields(links, 'f04_indexes fixture_index portfolio_indexes overlay_indexes policy_note_sha256')
        _require(_string(row['claim_id']) and _string(row['fixture_id']) and type(row['amount']) is int
                 and row['amount'] > 0 and (row['fixture_id'], row['phase']) == expected[aid])
        _indexes(links['f04_indexes'], by_case[aid])
        _indexes(links['portfolio_indexes'], list(range(len(portfolio))))
        _indexes(links['overlay_indexes'], list(range(len(refs['overlay']))))
        pos = links['fixture_index']
        _require(type(pos) is int and 0 <= pos < len(refs['fixtures']))
        fixture = refs['fixtures'][pos]
        _require(links['policy_note_sha256'] == terms['note_sha256']
                 and fixture['fixture_id'] == row['fixture_id'] and fixture['claim_id'] == row['claim_id']
                 and _sha(fixture['claim_sha256']) and _sha(fixture['view_sha256']))
        _validate_readers(row, source)


def validate_report(report):
    """Validate V1 structure and cross-references. This cannot authenticate a saved JSON file."""
    try:
        _fields(report, 'format label mode status reasons cases source limitations authentication '
                'historical_policy_provenance funds_executed workspace_mutated write_authorized')
        _require(report['format'] == origination.FORMAT and report['label'] == 'SIMULATED'
                 and report['mode'] == 'READ_ONLY_ORIGINATION_REVIEW'
                 and report['authentication'] == report['historical_policy_provenance'] == 'NOT_BOUND'
                 and all(report[k] is False for k in FLAGS) and report['limitations'] == list(origination.LIMITATIONS))
        status, rows, reasons = report['status'], report['cases'], report['reasons']
        source = report['source']
        check = source['audit']
        base = 'workspace file captured_sha256 payload_sha256 state_digest audit'
        inventory = ' restored_state_digest recorded_sim_day overlay_state_digest fixtures_digest vendor_pin loaded_policy references'
        _fields(source, base + (inventory if 'loaded_policy' in source else ''))
        _require(status in ('COMPLETE', 'INCOMPLETE', 'AUDIT_FAILED') and type(reasons) is list
                 and _string(source['workspace']) and source['file'] == store.FILE_NAME
                 and check['label'] == 'SIMULATED' and check['mode'] == 'OFFLINE_WORKSPACE_AUDIT'
                 and all(check[k] is False for k in ('writes', 'lock_taken', 'workspace_mutated', 'funds_executed'))
                 and all(check[k] == source[k] for k in ('workspace', 'file', 'payload_sha256', 'state_digest'))
                 and (source['captured_sha256'] is None or _sha(source['captured_sha256'])))
        if status == 'AUDIT_FAILED':
            _require(check['ok'] is False and rows is None and 'loaded_policy' not in source and _string(check['reason'])
                     and reasons == [check['reason']] and check['failed_check'] in audit.CHECK_ORDER
                     and check['checks'] == audit._marks(check['failed_check']))
            return
        _require(check['ok'] is True and check['recon_status'] == 'MATCHED' and check['failed_check'] is None
                 and check['reason'] is None and check['checks'] == dict.fromkeys(audit.CHECK_ORDER, 'MATCHED')
                 and all(_sha(source[k]) for k in ('captured_sha256', 'payload_sha256', 'state_digest')))
        recon = check['recon']
        _require(recon['status'] == 'MATCHED' and recon['replay_matched'] is True
                 and recon['state_digest'] == recon['cut'] == source['state_digest']
                 and recon['scope']['state_digest'] == recon['scope']['cut'] == source['state_digest']
                 and recon['label'] == 'SIMULATED'
                 and recon['funds_executed'] is False and recon['workspace_mutated'] is False)
        if 'loaded_policy' in source:
            _validate_policy(source)
        if rows is None:
            _require(status == 'INCOMPLETE' and len(reasons) == 1 and reasons[0] in SUPPRESSED)
            return
        _require(type(rows) is list)
        _validate_inventory(source, rows)
        missing = any(row['underwriting']['status'] == 'NOT_BOUND' for row in rows)
        if status == 'COMPLETE':
            _require(not missing and not reasons and source['loaded_policy']['terms']['status'] != 'NOT_BOUND')
        else:
            _require(reasons == ['POLICY_EVIDENCE_NOT_BOUND'] and (missing or not rows))
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError('invalid origination report') from exc


STYLE = """
* { box-sizing: border-box }
body { margin: 0; color: #192f3b; background: #f4f6f6; font: 1rem/1.6 system-ui,sans-serif;
       font-variant-numeric: tabular-nums; word-break: keep-all; overflow-wrap: anywhere }
header { color: white; background: #10343e; border-top: .35rem solid #37b49a }
header > div, main { width: min(72rem, 92%); margin: auto; padding: 1.6rem 0 }
header p { margin: .35rem 0; color: #d6e8eb }
header strong { letter-spacing: .09em; color: #97edcf }
header a { color: white }
a { color: #005b79; text-underline-offset: .22em }
a:hover { text-decoration-thickness: .15em }
:focus-visible { outline: .2rem solid #c45500; outline-offset: .2rem }
header :focus-visible { outline-color: #ffce78 }
:target { scroll-margin-top: 1rem; box-shadow: 0 0 0 3px #087962 }
h1, h2, h3, h4 { margin: 0; line-height: 1.35; letter-spacing: -.03em }
h1 { font-size: clamp(1.7rem,4vw,2.6rem); margin: .45rem 0 }
h2 { font-size: 1.35rem }
h3 { font-size: 1.18rem }
h4 { font-size: 1rem; margin-bottom: .55rem }
p { margin: .5rem 0 }
code { font: .9em/1.55 ui-monospace,monospace; overflow-wrap: anywhere; unicode-bidi: isolate }
section, article, .summary { background: white; border: 1px solid #cbd6da; border-radius: .7rem;
                            padding: clamp(1rem,3vw,1.75rem); margin-bottom: 1.25rem }
.bar { display: flex; align-items: baseline; justify-content: space-between; gap: .6rem; flex-wrap: wrap }
.links { display: flex; flex-wrap: wrap; gap: .5rem 1.4rem; margin-top: 1.2rem }
.note, small, dt { color: #465e68; font-size: .9rem }
.warn { border-left: .3rem solid #a4431e; background: #fff3e9; padding: .7rem 1rem }
.summary > div { margin-top: 1.3rem }
.counts, .split, .facts { display: grid; gap: .75rem }
.counts, .split { grid-template-columns: repeat(3,minmax(0,1fr)); padding: 0; list-style: none; margin: .7rem 0 }
.counts a, .counts span { display: flex; justify-content: space-between; align-items: baseline;
                          gap: .5rem; background: #eff4f5; border-radius: .4rem; padding: .7rem 1rem }
.counts strong { font-size: 1.2rem }
.counts span { color: #516974 }
.split { margin: 1.3rem 0 }
.split > div { padding: 1rem; border-top: .18rem solid #738d99; background: #f3f7f8 }
.tag { display: inline-block; color: #175866; background: #e2f2f4; border-radius: .3rem;
       padding: .12rem .5rem; font-weight: 700 }
.block { color: #922e16; background: #ffe8de }
.gap { color: #744311; background: #fff0c8 }
.facts { grid-template-columns: repeat(auto-fit,minmax(min(12rem,100%),1fr)); margin: 1rem 0 }
dl, dd { margin: 0 }
.facts > div { border-top: 1px solid #d6e0e4; padding-top: .5rem }
.hashes { display: grid; grid-template-columns: minmax(9rem,1fr) 3fr; margin: .8rem 0; gap: .4rem .9rem }
details { margin: .7rem 0 }
summary { cursor: pointer; color: #005b79; font-weight: 600 }
.scroll { overflow-x: auto; margin: .9rem 0 }
table { border-collapse: collapse; width: 100%; min-width: 36rem; font-size: .93rem }
caption { text-align: left; font-weight: 700; margin-bottom: .45rem }
th, td { padding: .8rem; vertical-align: top; text-align: left; border-bottom: 1px solid #ccd7dc }
thead { background: #e6eef1 }
tbody th { width: 23% }
tr:nth-child(even) { background: #f8fafb }
.amount { text-align: right; white-space: nowrap }
td > code, th > code { display: block; font-weight: 400; margin-top: .2rem }
.return { display: inline-block; margin-top: .6rem }
@media (max-width: 46rem) {
  .counts, .split, .hashes { grid-template-columns: 1fr }
  .counts, .hashes { gap: .25rem }
  .hashes dd { margin-bottom: .5rem }
}
"""


def _text(value):
    if value is None:
        return '미기록'
    if type(value) is bool:
        return 'true' if value else 'false'
    # Identifiers may contain markup, directional overrides or lone surrogates.
    text = re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]',
                  lambda match: ascii(match[0])[1:-1], str(value))
    return escape(text, quote=True)


def _facts(pairs, style='facts'):
    cells = (f'<dt>{_text(label)}</dt><dd><code>{_text(value)}</code></dd>' for label, value in pairs)
    if style == 'facts':
        cells = ('<div>' + cell + '</div>' for cell in cells)
    return f'<dl class="{style}">' + ''.join(cells) + '</dl>'


def _tag(code):
    style = ' block' if code in ('FAIL', 'DECLINE', 'WOULD_REJECT', 'AUDIT_FAILED') else (
        ' gap' if code in ('INCOMPLETE', 'NOT_BOUND', 'NOT_APPLICABLE') else '')
    return f'<code class="tag{style}">{_text(code)}</code>'


def _advice(row):
    return row['underwriting'].get('proposal', 'NOT_BOUND')


def _blocker(reason):
    return _text(BLOCKERS.get(reason, '제약 사유')) + ' <code>' + _text(reason) + '</code>'


def _gap(row):
    record = row['underwriting']
    gaps = []
    if row['fsm_preview']['settlement_gate'] == 'UNBOUND':
        gaps.append('<span class="tag gap">정산 미연결 · UNBOUND</span>')
    if record['status'] == 'NOT_BOUND':
        gaps.append(_tag('NOT_BOUND') + '<p>심사 정책 근거 부족</p><code>' + _text(record['reason']) + '</code>')
    elif record['borrowing_base'] is None:
        gaps.append('<span class="tag gap">인출 기준액 확인 불가</span>')
    return ' '.join(gaps) or '보고된 누락 없음'


def _summary(rows):
    out = ['<nav class="summary" aria-labelledby="summary"><div class="bar">'
           '<h2 id="summary">검토 요약</h2><a href="#cases">전체 ' + str(len(rows)) + '건</a></div>',
           '<p class="note">같은 사례를 두 기준으로 나누었습니다. 건수를 선택하면 해당 결과의 첫 사례로 이동합니다.</p>']
    for title, labels, key in (('F04 인출 미리보기', PREVIEWS, lambda r: r['fsm_preview']['outcome']),
                               ('심사 의견 · 자문', ADVICE, _advice)):
        out.append(f'<div><h3>{title}</h3><ul class="counts">')
        for code, label in labels.items():
            matches = [i for i, row in enumerate(rows, 1) if key(row) == code]
            text = f'{label} <strong>{len(matches)}건</strong>'
            if matches:
                text = f'<a href="#case-{matches[0]}">{text}</a>'
            else:
                text = f'<span>{text}</span>'
            out.append(f'<li data-result="{code}">{text}</li>')
        out.append('</ul></div>')
    out.append('</nav>')
    return ''.join(out)


def _table(caption, headers, body):
    columns = ''.join(f'<th scope="col">{name}</th>' for name in headers)
    return (f'<div class="scroll" role="region" aria-label="{caption}" tabindex="0">'
            f'<table><caption>{caption}</caption><thead><tr>{columns}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _index(rows):
    body = []
    for i, row in enumerate(rows, 1):
        preview, record = row['fsm_preview'], row['underwriting']
        reason, failed = preview.get('reason'), record.get('failed_check')
        body.append(f'<tr><th scope="row"><a href="#case-{i}">{i}. <bdi>{_text(row["advance_id"])}</bdi></a>'
                    f'<code>{_text(row["phase"])}</code></th><td class="amount">{row["amount"]}</td>'
                    f'<td>{_tag(preview["outcome"])}' + (f'<code>{_text(reason)}</code>' if reason else '') +
                    f'</td><td>{_tag(_advice(row))}' + (f'<code>{_text(failed)}</code>' if failed else '') +
                    f'</td><td>{_gap(row)}</td></tr>')
    return _table('인출 전 사례별 결과', ('사례 / 단계', '기록 금액 (원)', 'F04 인출', '심사 의견', '부족한 근거'),
                  ''.join(body))


def _checks(record):
    rows = []
    for check in record['checks']:
        key, detail = check['id'], check['detail']
        reason = detail.get('reason')
        explanation = _blocker(reason) if reason else ''
        facts = ' · '.join(f'{_text(k)} = {_text(detail[k])}' for k in sorted(detail) if k != 'reason')
        rows.append(f'<tr><th scope="row">{CHECKS[key]}<code>{key}</code></th>'
                    f'<td>{_tag(check["outcome"])}</td><td>{explanation}<code>{facts}</code>'
                    f'<details><summary>검사 규칙 원문</summary><p>{_text(check["rule"])}</p></details></td></tr>')
    return _table('U1–U6 심사 근거', ('검사 항목', '결과', '사유 및 기록값'), ''.join(rows))


def _case(i, row, source):
    preview, record = row['fsm_preview'], row['underwriting']
    outcome, proposal = preview['outcome'], _advice(row)
    out = [f'<article id="case-{i}" tabindex="-1" aria-labelledby="title-{i}">'
           f'<div class="bar"><h3 id="title-{i}">{i}. <bdi>{_text(row["advance_id"])}</bdi></h3>'
           f'<strong>기록 금액 {_text(row["amount"])}원</strong></div>',
           _facts([('현재 단계', row['phase']), ('정산 청구 ID', row['claim_id']), ('모의 자료 ID', row['fixture_id'])]),
           '<div class="split"><div><h4>F04 인출 미리보기</h4>',
           f'{_tag(outcome)} <strong>{PREVIEWS[outcome]}</strong><p>정산 상태 <code>{_text(preview["settlement_gate"])}</code></p>']
    if 'reason' in preview:
        out.append('<p>' + _blocker(preview['reason']) + '</p>')
    else:
        out.append(f'<p>예상 노출액 {preview["predicted_exposure"]}원</p>')
    out.append(f'</div><div><h4>심사 의견 · 자문</h4>{_tag(proposal)} <strong>{ADVICE[proposal]}</strong>')
    if record.get('failed_check'):
        failed = next(c for c in record['checks'] if c['id'] == record['failed_check'])
        out.append(f'<p>첫 미충족 항목 <code>{failed["id"]}</code></p><p>' +
                   _blocker(failed['detail']['reason']) + '</p>')
    elif proposal == 'NOT_BOUND':
        out.append('<p>심사 의견과 검사 결과를 제공할 수 없습니다.</p>')
    else:
        out.append('<p>심사 규칙을 통과해도 승인은 별도입니다.</p>')
    out.append('</div><div><h4>부족한 근거</h4>' + _gap(row) + '</div></div>')
    if record['status'] == 'BOUND':
        base = record['borrowing_base']
        values = [('심사 등급', record['tier']), ('심사 정산 상태', record['gate']), ('수취인 역할', record['beneficiary_role']),
                  ('2인 확인 요건', '해당' if record['two_person_required'] else '해당 없음')]
        if base is not None:
            values.extend([('적격 금액 (원)', base['eligible_face']), ('인출 기준액 (원)', base['base_krw']),
                           ('적용 비율 (bps)', base['advance_rate_bps'])])
            if 'slice_encumbered_krw' in base:
                values.append(('슬라이스 제약액 (원)', base['slice_encumbered_krw']))
        values.extend((label + ' (원)', record['caps_remaining'][k]) for k, label in CAPS.items())
        out.extend([_facts(values), _checks(record),
                    _facts([('심사 규칙', record['rules_version']), ('심사 입력 해시', record['inputs_digest'])], 'hashes')])
    links = row['source_references']
    refs = source['references']
    fixture = refs['fixtures'][links['fixture_index']]
    evidence = [('청구 해시', fixture['claim_sha256']), ('모의 자료 해시', fixture['view_sha256'])]
    for index in links['f04_indexes']:
        item = refs['f04'][index]
        evidence.append((f'F04 [{index}] ' + item['op'], item['operation_id'] + ' · ' + item['sha256']))
    out.append('<details><summary>사례 원본 참조</summary>' + _facts(evidence, 'hashes') + '</details>'
               '<a class="return" href="#cases">사례 목록으로</a></article>')
    return ''.join(out)


def _source(report):
    source = report['source']
    check = source['audit']
    values = [('작업공간', source['workspace']), ('파일', source['file']),
              ('오프라인 감사', '통과' if check['ok'] else '실패')]
    if not check['ok']:
        values.append(('실패 항목', check['failed_check']))
    for key, title in (('captured_sha256', '원본 파일'), ('payload_sha256', '저장 데이터'),
                       ('state_digest', '저장된 F04 상태'), ('restored_state_digest', '복원한 F04 상태'),
                       ('overlay_state_digest', '오버레이 상태'), ('fixtures_digest', '모의 자료 묶음')):
        if _sha(source.get(key)):
            values.append((title + ' · ' + key, source[key]))
    if 'loaded_policy' in source:
        policy = source['loaded_policy']
        terms = policy['terms']
        values.extend([('기준일 · sim_day', source['recorded_sim_day']),
                       ('F04 참조 버전', source['vendor_pin']['commit']),
                       ('조건 상태', terms['status']), ('조건 버전', terms['terms_version']),
                       ('정책 출처', terms['notes_source']),
                       ('조건 문서 · note_sha256', terms['note_sha256']),
                       ('정책 입력 · inputs_digest', policy['inputs_digest']),
                       ('슬라이스 정책 · policy_digest', (policy['slice_policy'] or {}).get('policy_digest'))])
    values.extend((k, report[k]) for k in ('authentication', 'historical_policy_provenance', *FLAGS))
    return ('<section id="source" tabindex="-1"><h2>원본과 정책 근거</h2>'
            '<p>해시는 자료를 대조할 때 사용합니다. 보고서의 진위와 과거 적용 정책은 인증되지 않았습니다.</p>'
            '<p>정책 해시는 보고서를 만들 때 불러온 로컬 자료를 가리킵니다.</p>'
            + _facts(values, 'hashes') + f'<p><code>{origination.FORMAT} · {_text(report["mode"])}</code></p>'
            '<details><summary>보고서의 범위와 한계 원문</summary><ul lang="en">'
            + ''.join(f'<li>{_text(s)}</li>' for s in report['limitations']) +
            '</ul></details><a class="return" href="#top">처음으로</a></section>')


def render_report(report: dict) -> str:
    """Validate before producing any HTML. Only presentation and row counts happen here."""
    validate_report(report)
    rows, status = report['cases'], report['status']
    out = ['<!doctype html><html lang="ko"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width, initial-scale=1">'
           '<title>인출 전 사례 검토 · KIX Capital · SIMULATED</title><style>' + STYLE +
           '</style></head><body><header id="top" tabindex="-1"><div>'
           '<div class="bar"><strong>KIX CAPITAL</strong><span>SIMULATED · 오프라인 읽기 전용</span></div>'
           '<h1>인출 전 사례 검토</h1><p>인출하지 않은 미종결 사례의 모의 결과입니다. 승인과 자금 이동은 실행하지 않습니다.</p>'
           '<nav class="links" aria-label="보고서 탐색"><a href="#coverage">검토 범위</a>']
    if rows is not None:
        out.append('<a href="#cases">사례 목록</a>')
    out.append('<a href="#source">원본과 정책 근거</a></nav></div></header><main>'
               '<section id="coverage" tabindex="-1"><div class="bar"><h2>검토 범위</h2>' + _tag(status) + '</div>')
    if rows is None:
        problem = '작업공간 감사에 실패했습니다.' if status == 'AUDIT_FAILED' else '복원 또는 검토 과정에서 오류가 발생했습니다.'
        out.append(f'<p class="warn">{problem} 사례 수와 개별 판단을 표시할 수 없습니다.</p>')
    else:
        out.append(f'<p>모의 기준일 {report["source"]["recorded_sim_day"]}일 · '
                   'F04 미리보기는 슬라이스 제약 등 모든 실행 조건을 검사하지 않습니다. '
                   '개별 결과만으로 여러 사례를 동시에 인출할 수 있는지 판단할 수 없습니다.</p>')
        if status == 'COMPLETE':
            out.append('<p>목록 검토가 완료되었습니다. 거절 예상과 거절 권고도 검토 결과에 포함됩니다.</p>')
        else:
            out.append('<p class="warn">심사 정책 근거가 부족합니다. NOT_BOUND 항목에는 심사 의견이 없습니다.</p>')
        out.append('<p class="note">심사 의견은 자문입니다. auditor는 모의 평가 역할이며 실제 권한이나 고객 확인을 증명하지 않습니다.</p>')
    if report['reasons']:
        out.append('<p>보고서 사유 <code>' + _text(report['reasons'][0]) + '</code></p>')
    out.append('</section>')
    if rows is not None:
        out.extend([_summary(rows), '<section id="cases" tabindex="-1"><h2>사례 목록</h2>'])
        if rows:
            out.append(_index(rows))
        else:
            out.append('<p>감사한 작업공간에 해당하는 미인출 사례가 없습니다.</p>')
        out.append('</section>')
        if rows:
            out.append('<h2>사례별 검토</h2><p class="note">심사표의 금액은 원 단위이며, U6 통과는 모의 상태 확인만 뜻합니다.</p>')
            out.extend(_case(i, row, report['source']) for i, row in enumerate(rows, 1))
    out.extend([_source(report), '</main></body></html>'])
    return ''.join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--workspace', type=Path, metavar='DIR')
    source.add_argument('--report', metavar='FILE', help='Read V1 JSON from a regular file or - for stdin.')
    args = parser.parse_args(argv)
    try:
        if args.workspace is not None:
            report = origination.report_workspace(args.workspace)
        else:
            raw = sys.stdin.buffer.read() if args.report == '-' else store.read_regular_bytes(args.report)
            report = strict_json.loads(raw)
        page = render_report(report).encode('utf-8')
    except (OSError, ValueError, RecursionError):
        print('Invalid or unreadable origination report.', file=sys.stderr)
        return 1
    sys.stdout.buffer.write(page + b'\n')
    return 0 if report['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
