"""Render saved SIMULATED recovery comparison JSON as a standalone Korean review.

Use --report FILE or --report - for stdin. Only the report is read. Redirect
UTF-8 stdout to a new file outside the source workspace.
"""
from __future__ import annotations

import argparse
from html import escape
from itertools import combinations, groupby, zip_longest
import re
import sys

from capital import store, strict_json

CONTRACT = 'CAPITAL-RECOVERY-COMPETITION-V1'
HASHES = ('workspace_sha256', 'payload_sha256', 'request_sha256', 'canonical_request_sha256',
          'context_sha256', 'policy_sha256', 'terms_sha256', 'recorded_receipts_sha256',
          'f04_journal_sha256', 'overlay_journal_sha256')
DIGESTS = ('starting_f04_digest', 'starting_overlay_digest', 'closing_f04_digest',
           'closing_overlay_digest', 'scenario_receipts_sha256')
RESULTS = {'SIMULATED': '모의 회수', 'REFUSED': '거절', 'NO_EFFECT': '변동 없음'}
REASONS = {
    'SOURCE_EXHAUSTED': '재원 소진', 'CLAIM_SATISFIED': '청구 잔액 없음',
    'ZERO_QUOTE_LIMIT': '견적 한도 없음', 'BENEFICIARY_MISMATCH': '수취인 불일치',
    'SOURCE_CLASSIFICATION_INELIGIBLE': '회수 대상이 아닌 재원',
    'RECOVERY_WATERFALL_ORDER': '먼저 사용할 원청구 재원에 잔액이 남음',
    'APPROVAL_EVIDENCE_MISSING': '모의 확인 근거 누락', 'APPROVAL_LABELS_INVALID': '확인 라벨 오류',
    'TWO_PERSON_REQUIRED': '서로 다른 두 명의 확인 필요', 'SIMULATION_CAPACITY': '모의 저장 한도 도달',
}


def _require(condition):
    if not condition:
        raise ValueError('invalid recovery comparison')


def _name(value):
    return type(value) is str and bool(value.strip())


def _digest(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _validate_scenario(scenario, report, recorded):
    """Check identities and simulation boundaries, leaving all calculations to the producer."""
    order, sources = scenario['order'], scenario['sources']
    _require(type(order) is list and order and all(map(_name, order)) and len(set(order)) == len(order)
             and set(order) == scenario['advances'].keys() == report['approval_history']['advances'].keys()
             and type(sources) is dict and sources and all(map(_name, sources))
             and type(scenario['exhausted_sources']) is list and set(scenario['exhausted_sources']) <= sources.keys()
             and type(scenario['refusals']) is dict and type(scenario['scenario_receipts']) is list
             and all(_digest(scenario[k]) for k in DIGESTS)
             and scenario['starting_f04_digest'] == scenario['closing_f04_digest'])
    attempts = scenario['attempts']
    _require(type(attempts) is list and [adv for adv, _ in groupby(a['advance_id'] for a in attempts)] == order)
    for row in scenario['advances'].values():
        _require((row['allocation'] is None) == (row['recovery_phase'] == 'POST_WRITEOFF'))
    applied = {}
    for ordinal, step in enumerate(attempts, 1):
        ref, sid, outcome = step['advance_id'], step['source_id'], step['status']
        source = sources[sid]
        _require(step['scenario_id'] == scenario['scenario_id'] and type(step['ordinal']) is int
                 and step['ordinal'] == ordinal and outcome in RESULTS
                 and step['source_ref'] == source['opening']['source_ref'] == source['closing']['source_ref']
                 and step['phase'] == scenario['advances'][ref]['recovery_phase']
                 and step['phase'] in ('POST_DEFAULT', 'POST_WRITEOFF')
                 and scenario['advances'][ref]['f04_phase'] == 'DEFAULTED')
        quote = step['quote']
        if quote is not None:
            _require(quote['executionAuthorized'] is False and quote['proposal_only'] is True
                     and quote['source_ref'] == step['source_ref'] and quote['advance_id'] == ref)
        key = step['scenario_receipt_ref']
        if outcome == 'SIMULATED':
            _require(_name(key) and key not in recorded and key not in applied and step['reason'] is None
                     and quote is not None and step['approval']['satisfied'] is True
                     and (step['allocation'] is None) == (step['phase'] == 'POST_WRITEOFF'))
            applied[key] = step
        else:
            _require(key is None and step['allocation'] is None and _name(step['reason']))
    for receipt in scenario['scenario_receipts']:
        key = receipt['operation_id']
        step, entry = applied.pop(key), receipt['entry']
        _require(receipt['label'] == 'SIMULATED_SCENARIO_RECEIPT' and receipt['outcome'] == 'APPLIED'
                 and receipt['op'] == 'post_recovery' and entry['quote_ref'] == step['quote']['quote_ref']
                 and all(receipt[k] is False for k in ('executionAuthorized', 'persisted', 'funds_executed',
                                                       'f04_journal_written', 'economic_finality_claimed'))
                 and receipt['sim_day'] == report['sim_day'] and key == entry['entry_id']
                 and entry['advance_id'] == step['advance_id'] and entry['source_ref'] == step['source_ref']
                 and entry['phase'] == step['phase'])
    _require(not applied)


def _validate(report):
    _require(report['label'] == 'SIMULATED_DISPOSABLE_COMPARISON' and report['fixture_label'] == 'READ_ONLY_FIXTURE'
             and report['provisional'] is True and report['persisted'] is False
             and report['executionAuthorized'] is False and report['funds_executed'] is False
             and report['contract'] in (CONTRACT, None))
    day, hashes = report['sim_day'], report['hashes']
    _require(day is None or (type(day) is int and day >= 0))
    if report['status'] != 'COMPLETE':
        _require(report['status'] in ('REFUSED', 'UNSUPPORTED') and _name(report['reason'])
                 and all(report[k] is None for k in ('scenarios', 'totals', 'pairwise_deltas'))
                 and all(hashes[k] is None or _digest(hashes[k]) for k in HASHES))
        return
    _require(report['contract'] == CONTRACT and report['reason'] is None and day is not None
             and report['audit']['ok'] is True and report['audit']['recon_status'] == 'MATCHED'
             and report['legal_effect'] == 'NOT_ASSESSED'
             and report['setoff_holder_basis'] == 'WORKING_ASSUMPTION_PENDING_PROFESSIONAL_REVIEW'
             and all(_digest(hashes[k]) for k in HASHES)
             and report['approval_history']['terms_sha256'] == hashes['terms_sha256'])
    scenarios = report['scenarios']
    _require(type(scenarios) is list and len(scenarios) >= 2)
    ids = [s['scenario_id'] for s in scenarios]
    _require(all(map(_name, ids)) and len(set(ids)) == len(ids) and set(ids) == report['totals'].keys())
    recorded = {r['operation_id'] for r in report['recorded_receipts']['f04']}
    recorded.update(r['overlay_id'] for r in report['recorded_receipts']['overlay'])
    baseline = scenarios[0]
    for scenario in scenarios:
        _require(all(scenario[k] == baseline[k] for k in ('starting_f04_digest', 'starting_overlay_digest'))
                 and scenario['sources'].keys() == baseline['sources'].keys()
                 and all(row['opening']['source_ref'] == baseline['sources'][key]['opening']['source_ref']
                         for key, row in scenario['sources'].items()))
        _validate_scenario(scenario, report, recorded)
    for pair, delta in zip_longest(combinations(ids, 2), report['pairwise_deltas']):
        _require(delta is not None and pair == (delta['earlier'], delta['later'])
                 and delta['advances'].keys() == baseline['advances'].keys()
                 and delta['sources'].keys() == baseline['sources'].keys())


def _text(value):
    if value is None:
        return '미기록'
    if type(value) is bool:
        return 'true' if value else 'false'
    _require(type(value) in (str, int))
    # Preserve control characters, lone surrogates and bidi overrides as visible escapes.
    text = re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]',
                  lambda match: ascii(match[0])[1:-1], str(value))
    return escape(text, quote=True)


def _code(value):
    return '<code>' + _text(value) + '</code>'


def _money(value, *, signed=False):
    _require(type(value) is int and (signed or value >= 0))
    return f'<span class="krw">{value}</span>'


def _facts(items):
    return '<dl>' + ''.join(f'<dt>{_text(k)}</dt><dd>{_code(v)}</dd>' for k, v in items) + '</dl>'


def _details(title, body):
    return f'<details><summary>{_text(title)}</summary>{body}</details>'


def _table(title, headers, rows):
    """All cells are already escaped fragments. Only fixed titles and headers enter markup."""
    out = [f'<div class="scroll" role="region" tabindex="0" aria-label="{title}">'
           f'<table><caption>{title}</caption><thead><tr>']
    out.extend(f'<th scope="col">{name}</th>' for name in headers)
    out.append('</tr></thead><tbody>')
    for heading, *cells in rows:
        out.append(f'<tr><th scope="row">{heading}</th>')
        out.extend(f'<td>{cell}</td>' for cell in cells)
        out.append('</tr>')
    return ''.join(out) + '</tbody></table></div>'


def _recorded(report):
    hashes, audit = report['hashes'], report['audit']
    out = ['<section id="baseline" tabindex="-1"><h2>기준 작업공간 · 기록된 근거</h2>',
           _facts([('모의 기준일 · sim_day', report['sim_day']), ('workspace_sha256', hashes['workspace_sha256']),
                   ('context_sha256', hashes['context_sha256']), ('request_sha256', hashes['request_sha256'])])]
    if audit is None:
        out.append('<p>감사 결과가 없습니다.</p>')
    else:
        out.append('<p>원본 감사 ' + ('통과' if audit['ok'] is True else '실패') +
                   ' · 대조 상태 ' + _code(audit['recon_status']) + '</p>')
        if audit['failed_check']:
            out.append('<p>실패 항목 ' + _code(audit['failed_check']) + ' ' + _code(audit['reason']) + '</p>')
    out.append(_details('입력·정책·저널 해시', _facts((key, hashes[key]) for key in HASHES)))
    receipts = report['recorded_receipts']
    if receipts is None:
        out.append('<p>기록된 영수증 참조를 확인할 수 없습니다.</p>')
    else:
        rows = [(_code(r['operation_id']), 'F04', _code(r['outcome']), _code(r['sha256'])) for r in receipts['f04']]
        rows.extend((_code(r['overlay_id']), '오버레이', _code(r['kind']) + ' · ' + _code(r['sim_day']),
                     _code(r['entry_sha256'])) for r in receipts['overlay'])
        out.append(_details('원본 영수증 및 오버레이 기록', _table(
            '기록된 작업공간 참조', ('기록 ID', '구분', '결과 또는 종류·일자', 'SHA-256'), rows)
            if rows else '<p>기록된 참조 없음</p>'))
    history = report['approval_history']
    if history is not None:
        groups = [(_code(ref), row) for ref, row in sorted(history['advances'].items())]
        groups.extend((_code(r['claim_id']) + ' / ' + _code(r['payee_label']), r)
                      for r in history['standalone_slice_buckets'])
        lines = []
        for identity, row in groups:
            commands = ''.join('<p>' + _code(c['command']) + ' · ' + _code(c['overlay_id']) +
                               ' · ' + _money(c['amount_krw']) + '</p>' for c in row['commands'])
            lines.append((identity, commands or '당일 기록 없음', _money(row['accepted_total_krw'])))
        out.append(_details('기준일에 기록된 모의 확인 이력',
                            '<p>기준 금액 ' + _money(history['threshold_krw']) + '원 · ' +
                            _code(history['threshold_ref']) + '</p>' +
                            _table('기준일 원본 이력 (원)', ('선지급 ID 또는 청구 / 수취인', '작업·ID·금액', '기록 합계'), lines)))
    return ''.join(out) + '</section>'


def _allocation(values, phase):
    if values is None:
        return '상각 후 배분 없음' if phase == 'POST_WRITEOFF' else '배분 없음'
    return ('<p>연체이자 ' + _money(values['default_interest_krw']) + '</p><p>약정이자 ' + _money(values['interest_krw'])
            + '</p><p>원금 ' + _money(values['principal_krw']) + '</p>')


def _source_name(source):
    return _code(source['claim_id']) + ' / ' + _code(source['payee_label'])


def _source_rows(scenario):
    for sid, source in sorted(scenario['sources'].items()):
        first = source['opening']
        line = first['source_ref']
        breakdown = _facts([('source_cut', line['source_cut'])])
        for title, key in (('분배액', 'distributed_krw'), ('회수 의무', 'recovery_due_krw'),
                           ('기존 선지급 회수', 'historical_advance_recovery_krw'),
                           ('슬라이스 구상', 'historical_slice_recourse_krw'),
                           ('활성 보유자', 'active_holder_krw'), ('종료 후 보호액', 'retained_resolved_holder_krw')):
            breakdown += '<p>' + title + ' ' + _money(first[key]) + '</p>'
        identity = _code(sid) + '<p>' + _source_name(line) + '</p>' + _details('재원 근거', breakdown)
        remaining = _money(source['remainder_krw'])
        if sid in scenario['exhausted_sources']:
            remaining += '<p class="notice">소진</p>'
        yield (identity, _money(first['O_eligible_cash_krw']), _money(first['C_historical_consumption_krw']),
               _money(first['H_holder_protected_krw']), _money(first['available_krw']),
               _money(source['consumption_krw']), remaining)


def _advance_rows(scenario):
    for ref in scenario['order']:
        row = scenario['advances'][ref]
        phase = row['recovery_phase']
        yield (_code(ref), _code(row['f04_phase']) + '<p>' + _code(phase) + '</p>', _money(row['recovery_krw']),
               _allocation(row['allocation'], phase), _money(row['residual_claim_krw']))


def _step_evidence(step):
    proof = [_facts([('회수 순서 규칙', step['waterfall_step']), ('재원 해시', step['source_ref']['source_cut']),
                     ('모의 영수증 ID', step['scenario_receipt_ref'])])]
    for witness in step['primary_witnesses']:
        proof.append('<p>원청구 재원 ' + _source_name(witness['source_ref']) +
                     ' · 가용액 ' + _money(witness['available_krw']) + '원</p>')
    quote, gate = step['quote'], step['approval']
    if quote is None:
        proof.append('<p>견적 없음</p>')
    else:
        proof.append(_facts([('견적 참조', quote['quote_ref']), ('견적 상태 해시', quote['state_digest'])]))
    if gate is None:
        proof.append('<p>확인 요건 미평가</p>')
    else:
        _require(type(gate['satisfied']) is bool)
        proof.append('<p>모의 확인 요건 ' + ('충족' if gate['satisfied'] else '미충족') + '</p>')
        for title, key in (('기록분', 'historical_accepted_krw'), ('앞선 모의 회수', 'scenario_accepted_krw'),
                           ('시도 전 합계', 'prior_accepted_krw'), ('평가 금액', 'tested_krw'), ('기준 금액', 'threshold_krw')):
            proof.append('<p>' + title + ' ' + _money(gate[key]) + '원</p>')
        proof.append(_facts([('필요 라벨 수', gate['required_labels']), ('서로 다른 라벨 수', gate['distinct_labels']),
                             ('확인 근거 해시', gate['binding_sha256'])]))
    return _details('시도 근거', ''.join(proof))


def _attempt_rows(scenario):
    for step in scenario['attempts']:
        outcome, reason, phase = step['status'], step['reason'], step['phase']
        label = RESULTS[outcome] + ' ' + _code(outcome)
        if reason:
            label += '<p class="notice">' + _text(REASONS.get(reason, '보고서 사유')) + ' ' + _code(reason) + '</p>'
        identity = (_code(step['ordinal']) + '<p>' + _code(step['advance_id']) + ' → ' + _code(step['source_id'])
                    + '</p>' + _code(phase))
        quote = '없음' if step['quote'] is None else _money(step['quote']['amount_krw'])
        candidate = '미평가' if step['candidate_krw'] is None else _money(step['candidate_krw'])
        limits = ('<p>요청 ' + _money(step['requested_ceiling_krw']) + '</p><p>견적 ' + quote + '</p><p>후보 ' + candidate + '</p>')
        before, after = step['opening'], step['closing']
        yield (identity, label + _step_evidence(step), limits, _money(step['recovery_krw']),
               _allocation(step['allocation'], phase),
               _money(before['source_available_krw']) + ' → ' + _money(after['source_available_krw']),
               _money(before['claim_krw']) + ' → ' + _money(after['claim_krw']))


def _summary(report):
    rows = []
    for i, scenario in enumerate(report['scenarios'], 1):
        sid = scenario['scenario_id']
        exhausted = ', '.join(map(_code, scenario['exhausted_sources'])) or '소진 없음'
        refusals = []
        for reason, count in sorted(scenario['refusals'].items()):
            _require(type(count) is int and count > 0)
            refusals.append('<p>' + _code(reason) + f' {count}건</p>')
        rows.append((f'<a href="#scenario-{i}">{_text(sid)}</a>', ' → '.join(map(_code, scenario['order'])),
                     _money(report['totals'][sid]), exhausted, ''.join(refusals) or '거절 없음'))
    return ('<section id="orders" tabindex="-1"><h2>시나리오 비교</h2>'
            '<p>각 시나리오는 같은 기준 잔액에서 시작합니다. 이름을 선택하면 해당 순서의 시도로 이동합니다.</p>'
            + _table('입력 순서별 결과 (원)', ('시나리오', '처리 순서', '모의 회수 합계', '소진 재원', '거절 사유별 건수'), rows)
            + '</section>')


def _scenario(scenario, index):
    sid = scenario['scenario_id']
    receipts = []
    for receipt in scenario['scenario_receipts']:
        entry = receipt['entry']
        receipts.append((_code(receipt['operation_id']), _code(entry['advance_id']), _source_name(entry['source_ref']),
                         _money(entry['amount_krw']), _code(receipt['outcome'])))
    return (f'<article id="scenario-{index}" tabindex="-1"><h2>시나리오 · {_text(sid)}</h2>'
            '<p>' + ' → '.join(map(_code, scenario['order'])) + ' · 모의 회수 합계 ' +
            _money(scenario['total_recovery_krw']) + '원</p>'
            + _table('시도 순서와 배분 (원)', ('단계 · 선지급 → 재원', '결과와 사유', '요청 상한·견적·후보', '모의 회수',
                                         '배분', '재원 가용액 전 → 후', '청구 잔액 전 → 후'), _attempt_rows(scenario))
            + _table('선지급별 잔여 청구액 (원)', ('선지급 ID', 'F04 · 회수 단계', '모의 회수', '배분', '잔여 청구액'),
                     _advance_rows(scenario))
            + _table('공유 정산 재원 (원)', ('재원 · 청구 / 수취인', '적격액 O', '기존 사용 C', '보유자 보호 H',
                                        '시작 가용액', '모의 사용 R', '잔액'), _source_rows(scenario))
            + '<h3>모의 영수증 · SIMULATED_SCENARIO_RECEIPT</h3>'
            '<p><code>persisted=false · executionAuthorized=false</code></p>'
            + ('<p>APPLIED는 시나리오 사본에만 반영된 결과입니다.</p>' +
               _details('모의 영수증 참조', _table('시나리오 사본의 영수증 (원)',
                                               ('영수증 ID', '선지급 ID', '청구 / 수취인', '회수액', '사본 결과'), receipts))
               if receipts else '<p>발생한 모의 영수증 없음</p>')
            + _details('시작·종료 상태와 모의 영수증 해시', _facts((k, scenario[k]) for k in DIGESTS))
            + '<a href="#orders">시나리오 비교로</a></article>')


def _differences(report):
    out = ['<section id="deltas" tabindex="-1"><h2>시나리오 간 차이</h2>'
           '<p>먼저 입력한 시나리오에서 나중에 입력한 시나리오를 뺀 보고서 값입니다. 부호는 차이의 방향만 나타냅니다.</p>']
    for delta in report['pairwise_deltas']:
        out.append('<h3>' + _text(delta['earlier']) + ' − ' + _text(delta['later']) + '</h3>'
                   '<p>회수 합계 차이 ' + _money(delta['total_recovery_krw'], signed=True) + '원</p>')
        rows = []
        for group, label, first, second in (('advances', '선지급', 'recovery_krw', 'residual_claim_krw'),
                                             ('sources', '재원', 'consumption_krw', 'remainder_krw')):
            for key, values in sorted(delta[group].items()):
                rows.append((label + ' ' + _code(key), _money(values[first], signed=True),
                             _money(values[second], signed=True)))
        out.append(_table('보고된 차이 (원)', ('대상', '회수액 또는 사용액 차이', '잔여 청구액 또는 재원 잔액 차이'), rows))
    return ''.join(out) + '</section>'


_STYLE = """
* { box-sizing: border-box }
body { margin: 0; color: #193041; background: #f1f4f6; font: 1rem/1.5 system-ui,sans-serif;
       word-break: keep-all; overflow-wrap: anywhere }
header { background: #153649; color: white; border-top: .35rem solid #5acab8 }
header > div, main { margin: auto; width: min(94%, 78rem); padding: 1.4rem 0 }
header strong { color: #99efdb; font-size: .9rem }
header p { color: #e0ebef }
h1,h2,h3 { margin: 0; line-height: 1.35 }
h1 { font-size: clamp(1.55rem,4vw,2.25rem); margin: .4rem 0 }
h2 { font-size: 1.3rem }
h3 { font-size: 1rem; margin-top: 1.2rem }
p { margin: .45rem 0 }
a,summary { color: #005675; text-underline-offset: .18em; font-weight: 650 }
nav { display: flex; flex-wrap: wrap; gap: 1rem; margin-top: 1rem }
nav a { color: white }
section,article { padding: clamp(1rem,2vw,1.6rem); margin-bottom: 1.25rem; background: white;
                  border: 1px solid #cbd6de; border-radius: .6rem }
article { border-top: .25rem solid #276771 }
:target { scroll-margin-top: .8rem; box-shadow: 0 0 0 .15rem #237475 }
:focus-visible { outline: .18rem solid #bc4700; outline-offset: .2rem }
nav :focus-visible { outline-color: #ffdf9a }
code { font: .91em/1.45 ui-monospace,monospace; unicode-bidi: isolate; overflow-wrap: anywhere }
.krw { font-variant-numeric: tabular-nums; font-weight: 600 }
.notice { color: #903308; font-weight: 650 }
dl { display: grid; grid-template-columns: minmax(12rem,1fr) 3fr; gap: .3rem 1rem; font-size: .94rem }
dt { color: #456071 }
dd { margin: 0 }
details { margin: .65rem 0 }
summary { cursor: pointer }
.scroll { overflow-x: auto; margin: 1rem 0 }
table { border-collapse: collapse; table-layout: fixed; width: 100%; min-width: 46rem; font-size: .91rem }
caption { text-align: left; font-size: 1rem; font-weight: 700; padding: .45rem 0 }
th,td { text-align: left; vertical-align: top; padding: .65rem; border-bottom: 1px solid #ccd8df }
thead { background: #e5eef2 }
tbody tr:nth-child(even) { background: #f6f9fb }
td p,th p { margin: .18rem 0 }
td dl,th dl { display: block }
td dt,th dt { margin-top: .5rem }
@media (max-width: 46rem) { dl { display: block } dd { margin-bottom: .5rem } }
@media print { body { background: white } .scroll { overflow: visible } table { min-width: 0; font-size: 8pt }
               tr { break-inside: avoid } }
"""


def render_report(report: dict) -> str:
    """Render the supplied fields only. No replay, source lookup or financial arithmetic."""
    try:
        _validate(report)
        complete = report['status'] == 'COMPLETE'
        out = ['<!doctype html><html lang="ko"><head><meta charset="utf-8">'
               '<meta name="viewport" content="width=device-width, initial-scale=1">'
               '<title>회수 순서 비교 · KIX Capital · SIMULATED</title><style>' + _STYLE +
               '</style></head><body><header><div><strong>KIX CAPITAL · SIMULATED · 읽기 전용</strong>'
               '<h1>회수 순서 비교</h1><p>' + _code(report['status']) + ' · ' + _code(report['label']) +
               ' · ' + _code(report['fixture_label']) + '</p>'
               '<p>입력한 순서에 따라 같은 정산 재원을 어떻게 사용하는지 비교합니다. '
               '순서에 우선권이나 승인 효력이 없으며 실제 자금은 이동하지 않습니다.</p>'
               '<p><code>provisional=true · persisted=false · executionAuthorized=false · funds_executed=false</code></p>'
               '<p>금액은 보고서에 기록된 정수 원(KRW) 단위입니다. 미평가와 배분 없음은 숫자 0과 구별합니다.</p>']
        if complete:
            out.append('<nav aria-label="검토 문서 탐색"><a href="#baseline">원본 근거</a>'
                       '<a href="#orders">시나리오 비교</a><a href="#deltas">차이</a></nav>')
        out.append('</div></header><main>')
        if not complete:
            message = '비교 요청이 거절되었습니다.' if report['status'] == 'REFUSED' else '비교에 필요한 근거나 규칙을 확인할 수 없습니다.'
            out.append('<section><h2>비교 결과 없음</h2><p class="notice">' + message + ' ' + _code(report['reason']) +
                       '</p><p>시나리오별 금액과 차이가 제공되지 않았습니다. 회수액이 0원이라는 뜻이 아닙니다.</p></section>')
        out.append(_recorded(report))
        if complete:
            out.append(_summary(report))
            out.extend(_scenario(scenario, index) for index, scenario in enumerate(report['scenarios'], 1))
            out.append(_differences(report))
        out.append('<section><h2>검토 범위</h2><p>로컬 모의 자료입니다. 해시로 입력을 대조할 수 있으나 진위를 인증하지 않습니다. '
                   '상계와 보유자 우선순위는 전문가 검토 전의 잠정 가정입니다.</p>' +
                   _facts([('contract', report['contract']), ('legal_effect', report.get('legal_effect')),
                           ('setoff_holder_basis', report.get('setoff_holder_basis'))]) +
                   '</section></main></body></html>')
        return ''.join(out)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError('invalid recovery comparison') from exc


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--report', metavar='FILE', required=True, action='append',
                        help='Read one recovery_compare JSON file or - for standard input.')
    args = parser.parse_args(argv)
    if len(args.report) != 1:
        parser.error('supply one report')
    path, = args.report
    try:
        raw = sys.stdin.buffer.read() if path == '-' else store.read_regular_bytes(path)
        report = strict_json.loads(raw)
        page = render_report(report).encode('utf-8')
    except (OSError, ValueError, RecursionError):
        print('Invalid or unreadable recovery comparison report.', file=sys.stderr)
        return 1
    sys.stdout.buffer.write(page + b'\n')
    return 0 if report['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
