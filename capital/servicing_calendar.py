"""Read a SIMULATED servicing agenda from one audited workspace. No scheduler or commands."""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
from html import escape
from itertools import groupby
import json
from pathlib import Path
import sys

from capital import audit, evidence, margin, overlay, policy_capsule, recovery, resources, store
from capital.overlay_replay import journal_day
from capital.verify import loads

NOTE = 'CAPITAL_SERVICING_CALENDAR.md'
FORMAT = 'KIX_CAPITAL_SERVICING_CALENDAR_V1'
ITEMS = ('agenda_event_catalog', 'recorded_anchor_precedence', 'boundary_and_same_day_order',
         'conditional_event_labels', 'missing_evidence_behavior', 'agenda_horizon_bounds')
LABELS = {'label': 'SIMULATED', 'provisional': True, 'execution_authorized': False}
_DEFAULT = object()
# Applicability is independent of date precision. In particular, reaching a gate
# does not prove that its command has been accepted or could be authorized.
CONDITIONS = {
    'CURE_DEADLINE': '기한 당일까지 미상환 원금이 기준액 이내로 줄고 해당 호출의 해소가 확인되어야 합니다.',
    'MATURITY': '미상환 원금이 있고 기록된 만기가 바뀌지 않아야 합니다. 통상 이율의 마지막 날입니다.',
    'DEFAULT_INTEREST_FROM': '미상환 원금이 있고 발생이 중단되지 않은 경우에만 연체이자 적용이 가능합니다.',
    'DEFAULT_ELIGIBLE': '시간 요건만 표시합니다. DRAWN 상태, 미상환 원금과 별도 운영자 권한이 필요합니다.',
    'INTEREST_STOP': '종결일과 상각 적격일 중 적용되는 가장 이른 날부터 발생에서 제외합니다.',
    'WRITEOFF_ELIGIBLE': 'DEFAULTED 상태, 양의 유효 원금, 회수 순서에 관한 근거와 별도 운영자 권한이 필요합니다.',
}
GAPS = {
    'CLOCK_DAY_UNKNOWN': '기록된 기준일이 없어 조회 구간을 정할 수 없습니다.',
    'DRAW_DAY_UNKNOWN': '인출을 논리 일자에 연결할 근거가 없습니다.',
    'TERMS_UNAVAILABLE': '해당 날짜에 필요한 약정 조건을 확인할 수 없습니다.',
    'ANCHOR_CONFLICT': '같은 사례의 기준 기록이 서로 일치하지 않습니다.',
    'DEFAULT_NOT_RECORDED': '부도 명령이 기록되지 않아 상각 기준일을 정할 수 없습니다.',
    'DEFAULT_DAY_UNKNOWN': '부도 명령과 연결된 부도일 기록이 없습니다.',
    'CLOSE_NOT_RECORDED': '원금이 소진되었지만 별도 종결 명령이 없습니다.',
    'CLOSE_DAY_UNKNOWN': '종결 명령의 일자를 확인할 수 없습니다.',
    'NOT_BOUND': '일정 정책의 채택 여부나 조회 범위를 확인할 수 없습니다.',
    'AUDIT_FAILED': '작업공간 검증에 실패했습니다.',
    'INVALID_QUERY': '조회 기간이 허용 범위를 벗어났습니다.',
}


def _inputs():
    """Freeze installed notes for both restores, including the agenda decision."""
    names = {Path(p).name for p in policy_capsule.INVENTORY
             if p not in (policy_capsule.COVERAGE, policy_capsule.DECISION)}
    frozen = {}
    for name in sorted(names | {NOTE}):
        path = resources.note_path(name)
        try:
            frozen[str(path)] = path.read_bytes()
        except (OSError, KeyError):
            frozen[str(path)] = None
    return frozen


def _policy(note, ledger):
    block = note['block'] or {}
    if (not ledger or ledger.validate_note_bytes(note['raw_bytes'], NOTE)[0]
            or block.get('decision_id') != 'servicing-calendar-decision'
            or block.get('status') != 'PROVISIONAL_PRODUCT_DECISION' or block.get('provisional') is not True):
        return None
    catalog, anchors, order, labels, gaps, bounds = (overlay._adopted(block, name) for name in ITEMS)
    if not all((catalog, anchors, order, labels, gaps, bounds)):
        return None
    rank = order.get('display_rank')
    if not (type(rank) is list and rank == catalog.get('kinds')
            and all(type(k) is str for k in rank) and sorted(rank) == sorted(CONDITIONS)
            and rank.index('INTEREST_STOP') < rank.index('WRITEOFF_ELIGIBLE')
            and catalog.get('default_command_day') == 'recorded anchor only'
            and anchors.get('cut') == 'same advance, consistent FSM and overlay cut'
            and anchors.get('sources') == ['accepted dated records', 'policy derivation from those records']
            and anchors.get('default_day_source') == 'overlay sim_day of accepted default'
            and anchors.get('close_day_source') == 'sim_day linked to accepted close'
            and anchors.get('derive_default_day_from_eligibility') is False and anchors.get('rollup_fallback') is False
            and order.get('cure') == 'through C inclusive' and order.get('late_interest') == 'M+1'
            and order.get('default_eligible') == 'from M+G+1 inclusive'
            and order.get('writeoff_eligible') == 'from W=D+L inclusive'
            and order.get('accrual_end') == 'earliest applicable accepted close day or W, exclusive'
            and order.get('payoff_dates_close') is False and order.get('state_order') == 'journal order'
            and labels.get('execution_authorized') is False and labels.get('conditional_predicate_required') is True
            and labels.get('date_basis') == ['RECORDED', 'POLICY_FROM_RECORDS', 'UNAVAILABLE']
            and labels.get('meaning') == ['RECORDED_BOUNDARY', 'CONDITIONAL_BOUNDARY', 'EFFECTIVE_BOUNDARY', 'UNAVAILABLE']
            and gaps.get('unavailable_day', False) is None and gaps.get('require_reason') is True
            and gaps.get('default_day_fallback') == gaps.get('close_day_fallback') == 'NONE'
            and gaps.get('known_inapplicable') == 'omit' and gaps.get('terminal') == 'suppress extinguished obligations'
            and gaps.get('independent_rows') == 'retain' and bounds.get('include_open_carry_ins') is True
            and bounds.get('start') == 'recorded S' and bounds.get('end_inclusive') == 'S+H'
            and bounds.get('overflow') == ['truncated', 'omitted_count']
            and all(type(bounds.get(k)) is int for k in
                    ('min_horizon_days', 'max_horizon_days', 'default_horizon_days', 'max_rows_total'))
            and 0 <= bounds['min_horizon_days'] <= bounds['default_horizon_days'] <= bounds['max_horizon_days']
            and bounds['max_rows_total'] > 0):
        return None
    return {**bounds, 'rank': rank}


def _day(n):
    return type(n) is int and n >= 0


def _ref(index, entry):
    return {'overlay_index': index, **{k: entry[k] for k in ('overlay_id', 'kind', 'after_journal_index', 'sim_day')}}


def _index(journal, entries):
    """Retain physical positions while ignoring identical replays as the fold does."""
    commands, records = defaultdict(dict), defaultdict(list)
    clocks, seen = [], set()
    for index, row in enumerate(journal):
        if row['op'] in ('draw', 'default', 'close', 'repay'):
            commands[row['advance_id']][row['op']] = {
                'journal_index': index, 'operation_id': row['idempotency_key'], 'op': row['op']}
    for i, entry in enumerate(entries):
        if entry['overlay_id'] in seen:
            continue
        seen.add(entry['overlay_id'])
        if entry['kind'] == overlay.KIND_CLOCK:
            clocks.append(_ref(i, entry))
        elif 'advance_id' in entry['payload']:
            records[entry['payload']['advance_id']].append((_ref(i, entry), entry['payload']))
    return commands, records, clocks


def _clock_at(clocks, command):
    return next((e for e in reversed(clocks) if e['after_journal_index'] <= command['journal_index']), None)


def _schedule(ref, draw, clocks, records, state, term):
    """Prefer dated schedules. A new extension supersedes earlier contractual stamps.

    Rebased interest postings can already contain the acceleration for the same
    clock tick. Only the folded acceleration evidence establishes that change.
    """
    stamp = _clock_at(clocks, draw)
    day = overlay.draw_day_for(clocks, draw['journal_index'])
    proof = {'draw': draw, 'clock': stamp or 'INITIAL_SIM_DAY', 'draw_day': day}
    contractual = None
    accelerations = []
    for link, p in records:
        kind = link['kind']
        if kind not in (overlay.KIND_INTEREST, overlay.KIND_MARGIN_CALL, overlay.KIND_EXTENSION,
                        overlay.KIND_MARGIN_ACCELERATION, 'acceleration_event'):
            continue
        if (link['after_journal_index'] <= draw['journal_index']
                or p.get('draw_day', p.get('draw_sim_day', day)) != day):
            return None, {**proof, 'conflict': link}, 'ANCHOR_CONFLICT'
        if kind in (overlay.KIND_MARGIN_ACCELERATION, 'acceleration_event'):
            if contractual is None:
                contractual = p['maturity_before']
                proof['schedule'] = link
            trigger = ({'cure_deadline': p['cure_deadline']} if kind == overlay.KIND_MARGIN_ACCELERATION
                       else {'event': p['command']['event']})
            accelerations.append({**link, **trigger, 'maturity_after': p['maturity_after'],
                                  'default_eligible_day': p['default_eligible_day']})
            continue
        if kind == overlay.KIND_INTEREST and 'recovery_witness' in p:
            continue
        before = p['original_maturity_sim_day'] if kind == overlay.KIND_EXTENSION else p['maturity_day']
        if contractual is not None and contractual != before:
            return None, {**proof, 'conflict': link}, 'ANCHOR_CONFLICT'
        contractual = p.get('new_maturity_sim_day', before)
        if kind == overlay.KIND_EXTENSION or 'schedule' not in proof:
            proof['schedule'] = link
    if contractual is None:
        if not _day(day):
            return None, proof, 'DRAW_DAY_UNKNOWN'
        if not term:
            return None, proof, 'TERMS_UNAVAILABLE'
        proof.update(maturity_rule='draw_day + term.standard_term_days', standard_term_days=term['standard_term_days'])
        contractual = day + term['standard_term_days']
    proof['contractual_maturity'] = contractual
    if _day(day) and contractual < day:
        return None, proof, 'ANCHOR_CONFLICT'
    if accelerations:
        proof.update(accelerations=accelerations, rebase_rule='min(contractual_maturity, cure_deadline or event sim_day)')
    maturity = recovery.effective_maturity(state, ref, contractual)
    if maturity != min([contractual] + [a.get('cure_deadline', a['sim_day']) for a in accelerations]):
        return None, proof, 'ANCHOR_CONFLICT'
    return maturity, proof, None


def _last(records, kind):
    return next((link for link, _ in reversed(records) if link['kind'] == kind), None)


def _cure(marker, records, terms):
    link = _last(records, overlay.KIND_MARGIN_CALL)
    proof = {'call': link, 'call_day': marker.get('call_day')}
    deadline = marker.get('cure_deadline')
    if _day(deadline):
        return deadline, proof, None
    window = (terms or {}).get('cure_window_days')
    if not _day(window) or window < 1 or not _day(proof['call_day']):
        return None, proof, 'TERMS_UNAVAILABLE'
    proof.update(rule='call_day + additional_margin.cure_window_days', cure_window_days=window)
    return proof['call_day'] + window, proof, None


def _writeoff(ref, commands, records, state, loss):
    default = commands.get('default')
    if default is None:
        return None, {'draw': commands['draw']}, 'DEFAULT_NOT_RECORDED'
    anchor = recovery.anchor(state, ref)
    proof = {'default': default, 'default_anchor': _last(records, 'default_anchor')}
    if not anchor or not _day(anchor.get('default_sim_day')):
        return None, proof, 'DEFAULT_DAY_UNKNOWN'
    delay = (loss or {}).get('writeoff_days_after_default')
    proof.update(default_sim_day=anchor['default_sim_day'], writeoff_days_after_default=delay,
                 rule='default_sim_day + default_loss_treatment.writeoff_days_after_default')
    if not _day(delay) or delay < 1:
        return None, proof, 'TERMS_UNAVAILABLE'
    # The restore validated the command link and its stamped policy. A
    # disagreement with the applicable local wait cannot move that date.
    due = anchor['writeoff_eligible_sim_day']
    if due != anchor['default_sim_day'] + delay:
        return None, proof, 'ANCHOR_CONFLICT'
    return due, proof, None


def _close(commands, clocks):
    close = commands.get('close')
    if close is None:
        return None, {'payoff': commands['repay']}, 'CLOSE_NOT_RECORDED'
    stamp = _clock_at(clocks, close)
    proof = {'close': close, 'clock': stamp}
    if stamp is None:
        return None, proof, 'CLOSE_DAY_UNKNOWN'
    return journal_day(clocks, close['journal_index']), proof, None


def _case_events(case, commands, records, clocks, state, terms):
    ref, start = case['advance_id'], state['sim_day']
    interest = terms['interest_rate'] or {}

    def event(kind, day, proof, reason=None, *, basis='RECORDED', meaning='CONDITIONAL_BOUNDARY'):
        return {**LABELS, 'kind': kind, 'advance_id': ref, 'phase': case['phase'], 'sim_day': day,
                'anchor': proof, 'date_basis': 'UNAVAILABLE' if reason else basis,
                'meaning': 'UNAVAILABLE' if reason else meaning, 'condition': CONDITIONS[kind],
                'reason': reason, 'exclusive': kind == 'INTEREST_STOP'}

    defaulted = 'default' in commands
    if not defaulted and not case['outstanding_exposure']:
        stop, proof, gap = _close(commands, clocks)
    else:
        if not defaulted:
            marker = state.get('margin', {}).get('advances', {}).get(ref, {})
            if marker.get('status') == margin.CALLED:
                deadline, proof, gap = _cure(marker, records, terms['additional_margin'])
                derived = 'rule' in proof
                yield event('CURE_DEADLINE', deadline, proof, gap,
                            basis='POLICY_FROM_RECORDS' if derived else 'RECORDED',
                            meaning='CONDITIONAL_BOUNDARY' if derived else 'RECORDED_BOUNDARY')
            term = terms['term']
            maturity, proof, gap = _schedule(ref, commands['draw'], clocks, records, state, term)
            yield event('MATURITY', maturity, proof, gap,
                        basis='RECORDED' if 'schedule' in proof and 'accelerations' not in proof else 'POLICY_FROM_RECORDS',
                        meaning='EFFECTIVE_BOUNDARY' if maturity is not None and maturity <= start else 'CONDITIONAL_BOUNDARY')
            late_gap = gap or (None if interest else 'TERMS_UNAVAILABLE')
            yield event('DEFAULT_INTEREST_FROM', None if late_gap else maturity + 1,
                        {**proof, 'maturity_day': maturity, 'rule': 'M + 1'}, late_gap, basis='POLICY_FROM_RECORDS')
            grace = (term or {}).get('grace_days_after_maturity')
            eligible_gap = gap or (None if _day(grace) else 'TERMS_UNAVAILABLE')
            eligible = None if eligible_gap else maturity + grace + 1
            # Only witnesses for the final maturity constrain E. A later
            # acceleration may have legitimately superseded an earlier schedule.
            if eligible is not None and any(a['maturity_after'] == maturity and a['default_eligible_day'] != eligible
                                            for a in proof.get('accelerations', ())):
                eligible, eligible_gap = None, 'ANCHOR_CONFLICT'
            yield event('DEFAULT_ELIGIBLE', eligible,
                        {**proof, 'maturity_day': maturity, 'grace_days_after_maturity': grace,
                         'rule': 'M + term.grace_days_after_maturity + 1'}, eligible_gap, basis='POLICY_FROM_RECORDS')

        # Default and close are mutually exclusive in the accepted F04 history.
        # While principal remains live neither endpoint has an established date.
        stop, proof, gap = _writeoff(ref, commands, records, state, terms['default_loss_treatment'])
        recovered = recovery.recovered(state, ref)
        if recovered['writeoff_sim_day'] is None and case['outstanding_exposure'] > recovered['principal_recovered_krw']:
            yield event('WRITEOFF_ELIGIBLE', stop, proof, gap)
    if interest.get('accrual_stop') != 'AT_CLOSE_OR_WRITEOFF':
        stop, gap = None, 'TERMS_UNAVAILABLE'
    yield event('INTEREST_STOP', stop, {**proof, 'accrual_stop': interest.get('accrual_stop')}, gap,
                meaning='EFFECTIVE_BOUNDARY' if stop is not None and stop <= start else 'RECORDED_BOUNDARY')


def _window(events, start, end, policy):
    rank = {kind: i for i, kind in enumerate(policy['rank'])}
    rows = []
    for row in events:
        day = row['sim_day']
        if day is None:
            window = 'UNAVAILABLE'
        elif day < start:
            if row['kind'] not in ('MATURITY', 'DEFAULT_ELIGIBLE', 'WRITEOFF_ELIGIBLE'):
                continue
            window = 'OPEN_AT_START'
        elif day <= end:
            window = 'IN_HORIZON'
        else:
            continue
        rows.append({**row, 'window': window})
    rows.sort(key=lambda r: (r['sim_day'] is None, r['sim_day'], rank[r['kind']], r['advance_id'],
                             store.canonical_bytes(r['anchor'])))
    # Prospective commands that have not happened are expected gaps, distinct
    # from an undated accepted command or an unusable input.
    problems = sorted({r['reason'] for r in rows}
                      - {None, 'DEFAULT_NOT_RECORDED', 'CLOSE_NOT_RECORDED'})
    cap = policy['max_rows_total']
    return {'status': 'INCOMPLETE' if problems else 'COMPLETE', 'reasons': problems,
            'events': rows[:cap], 'truncated': len(rows) > cap, 'omitted_count': max(0, len(rows) - cap)}


def _compose(service, document, source, policy, horizon):
    journal, entries = document['payload']['journal'], service.overlay_entries
    state = overlay.fold(entries, len(journal))
    # A legacy envelope restores an empty overlay for service compatibility.
    # It supplies no recorded clock cut for an offline horizon.
    start = state.get('sim_day') if 'overlay' in document else None
    if not _day(start):
        return {'status': 'UNAVAILABLE', 'reasons': ['CLOCK_DAY_UNKNOWN']}
    commands, records, clocks = _index(journal, entries)
    binding = state['terms_binding']
    current = service.terms
    compatible = binding is None or (binding['status'] == 'BOUND' and binding['terms_version'] == current.version)
    terms = {key: current._value(key) if compatible else None
             for key in ('term', 'additional_margin', 'interest_rate', 'default_loss_treatment')}
    source.update(f04_end_position=len(journal), overlay_end_position=len(entries),
                  overlay_state_digest=overlay.state_digest(state), clock=clocks[-1] if clocks else 'INITIAL_SIM_DAY',
                  recorded_terms_binding=binding, current_terms_version=current.version,
                  terms_inputs={k: 'BOUND' if v else 'NOT_BOUND' for k, v in terms.items()})
    events = (event for ref, ops in commands.items() if 'draw' in ops
              for event in _case_events(service.machine.view(ref), ops, records[ref], clocks, state, terms))
    return {'sim_day': start, 'end_sim_day': start + horizon,
            **_window(events, start, start + horizon, policy)}


def report_bytes(raw, *, horizon_days=_DEFAULT):
    """Audit and restore one captured byte string. No portfolio or query-day assumptions."""
    frozen, ledger = _inputs(), resources.load_ledger()
    source = {'workspace_sha256': hashlib.sha256(raw).hexdigest() if raw is not None else None,
              'current_local_policy_sha256': {
                  Path(path).name: hashlib.sha256(value).hexdigest() if value is not None else None
                  for path, value in frozen.items() if Path(path).name in (NOTE, recovery.NOTE, Path(policy_capsule.TERMS).name)}}
    result = {**LABELS, 'format': FORMAT, 'source': source, 'funds_executed': False,
              'workspace_mutated': False, 'lock_taken': False, 'historical_policy_authentication': 'NOT_BOUND',
              'sim_day': None, 'end_sim_day': None, 'events': None, 'truncated': False, 'omitted_count': 0}
    service = None
    try:
        with resources.offline_audit_notes(frozen, ledger):
            policy = _policy(resources.read_note(resources.note_path(NOTE)), ledger)
            if policy is None:
                return {**result, 'status': 'NOT_BOUND', 'reasons': ['NOT_BOUND']}
            horizon = policy['default_horizon_days'] if horizon_days is _DEFAULT else horizon_days
            if type(horizon) is not int or not policy['min_horizon_days'] <= horizon <= policy['max_horizon_days']:
                return {**result, 'status': 'INVALID_QUERY', 'reasons': ['INVALID_QUERY']}
            result.update(horizon_days=horizon, max_rows_total=policy['max_rows_total'])
            checked = audit.audit_workspace_bytes(raw, workspace=store.FILE_NAME)
            source.update(payload_sha256=checked['payload_sha256'], state_digest=checked['state_digest'],
                          audit={k: checked[k] for k in ('ok', 'failed_check', 'reason', 'recon_status')})
            if not checked['ok']:
                return {**result, 'status': 'AUDIT_FAILED', 'reasons': [checked['reason']]}
            document = loads(raw)
            service = evidence.offline_service(document)
            if service.workspace_status != 'ACTIVE':
                return {**result, 'status': 'AUDIT_FAILED', 'reasons': ['RESTORE_NOT_ACTIVE']}
            result.update(_compose(service, document, source, policy, horizon))
    except (KeyError, ValueError, TypeError, ArithmeticError, IndexError, RecursionError):
        return {**result, 'status': 'AUDIT_FAILED', 'reasons': ['RESTORE_OR_COMPOSITION_FAILED']}
    finally:
        if service is not None:
            service.observability.close()
    return result


def report_workspace(directory, *, horizon_days=_DEFAULT):
    return report_bytes(audit.capture_workspace(directory), horizon_days=horizon_days)


_STYLE = """
body { margin: auto; max-width: 76rem; padding: 1.3rem; color: #183443; background: #f2f6f7;
       font: 1rem/1.6 system-ui,sans-serif; word-break: keep-all; overflow-wrap: anywhere }
header, section { background: white; border-top: .25rem solid #14655f; padding: 1rem; margin: 1rem 0 }
h1,h2,p { margin: .4rem 0 }
h2 { font-size: 1.25rem }
table { border-collapse: collapse; width: 100%; min-width: 43rem; text-align: left }
caption { text-align: left; padding: .5rem 0 }
th,td { padding: .7rem; border-bottom: 1px solid #bccbd1; vertical-align: top }
th { background: #e7eff2; width: 19% }
code { font-size: .9em; unicode-bidi: isolate; overflow-wrap: anywhere }
strong { color: #84390d }
div { overflow-x: auto }
div:focus-visible { outline: .16rem solid #14655f }
summary { cursor: pointer; color: #075f76 }
"""


def _text(value):
    return escape(str(value).encode('utf-8', 'backslashreplace').decode('utf-8'))


def _json(value):
    return _text(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _links(proof):
    """Keep the principal journal references visible even with details closed."""
    refs = []
    for key in ('draw', 'payoff', 'default', 'close', 'clock', 'schedule', 'call', 'default_anchor'):
        link = proof.get(key)
        if type(link) is not dict:
            continue
        if 'journal_index' in link:
            refs.append(f'F04 [{link["journal_index"]}] {link["operation_id"]}')
        else:
            refs.append(f'오버레이 [{link["overlay_index"]}] {link["overlay_id"]}')
    return ''.join(f'<p><code>{_text(ref)}</code></p>' for ref in refs)


def _row(event):
    meaning = event['meaning']
    tag = {'CONDITIONAL_BOUNDARY': '조건부', 'RECORDED_BOUNDARY': '지정일',
           'EFFECTIVE_BOUNDARY': '효력 발생', 'UNAVAILABLE': '일자 미확정'}[meaning]
    reason = event['reason']
    gap = (f'<p><strong>{_text(reason)}</strong> {_text(GAPS[reason])}</p>' if reason else '')
    return (f'<tr><th scope="row"><code>{_text(event["advance_id"])}</code><p>{_text(event["phase"])}</p></th>'
            f'<td><code>{_text(event["kind"])}</code><p>{_text(event["window"])}</p></td>'
            f'<td><strong>{tag}</strong> <code>{_text(meaning)}</code><p>{_text(event["condition"])}</p>{gap}</td>'
            f'<td><code>{_text(event["date_basis"])}</code>{_links(event["anchor"])}'
            '<details><summary>기준 기록과 규칙</summary>'
            f'<code>{_json(event["anchor"])}</code></details></td></tr>')


def render_report(report):
    """Group already selected rows without looking up dates or opening any resources."""
    out = ['<!doctype html><html lang="ko"><head><meta charset="utf-8">'
           '<meta name="viewport" content="width=device-width, initial-scale=1">'
           '<title>상환 관리 일정 · SIMULATED</title><style>' + _STYLE +
           '</style></head><body><header><b>SIMULATED · 잠정 정책 · 읽기 전용</b>'
           '<h1>상환 관리 일정</h1><p>시뮬레이션 일자 기준입니다. 자동 실행이나 알림이 없습니다. '
           '적격일 도달은 실행 기록이나 권한 부여를 뜻하지 않습니다.</p>'
           '<p><code>provisional=true · execution_authorized=false · funds_executed=false</code></p>',
           f'<p>검토 상태 <strong>{_text(report["status"])}</strong></p>']
    events = report['events']
    if events is not None:
        out.append(f'<p>sim_day {_text(report["sim_day"])} ~ {_text(report["end_sim_day"])} 양끝 포함 · '
                   f'표시 {len(events)}건 · 생략 {_text(report["omitted_count"])}건</p>'
                   '<p>OPEN_AT_START는 기준일 전에 도래해 아직 열려 있는 항목입니다. 원래 일자를 표시합니다.</p>')
        if not events:
            out.append('<p>이 구간에 표시할 항목이 없습니다.</p>')
    else:
        out.append('<p>일정을 확인할 수 없습니다.</p>')
    for code in report['reasons']:
        out.append(f'<p>{_text(code)} {_text(GAPS.get(code, GAPS["AUDIT_FAILED"]))}</p>')
    out.append('</header><main>')
    for day, rows in groupby(events or (), key=lambda row: row['sim_day']):
        heading = '날짜 미확정' if day is None else 'sim_day ' + _text(day)
        out.append(f'<section><h2>{heading}</h2><div role="region" aria-label="{heading}" tabindex="0">'
                   f'<table><caption>{heading} · 사례별 조건과 근거</caption><thead><tr>'
                   '<th scope="col">사례</th><th scope="col">항목</th><th scope="col">적용 조건</th>'
                   '<th scope="col">일자 근거</th></tr></thead><tbody>')
        out.extend(_row(row) for row in rows)
        out.append('</tbody></table></div></section>')
    out.append('<section><h2>원본과 현재 정책</h2><p>과거 정책 인증은 NOT_BOUND입니다.</p>'
               f'<code>{_json(report["source"])}</code></section></main></body></html>')
    return ''.join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--workspace', type=Path, required=True, action='append', metavar='DIR')
    parser.add_argument('--horizon-days', '--horizon', type=int, action='append', metavar='H',
                        help='Inclusive lookahead in logical days. Default and bounds come from the calendar decision.')
    parser.add_argument('--html', action='store_true', help='Write a standalone Korean HTML agenda instead of JSON.')
    args = parser.parse_args(argv)
    if len(args.workspace) != 1 or (args.horizon_days and len(args.horizon_days) != 1):
        parser.error('supply one workspace and at most one horizon')
    report = report_workspace(args.workspace[0], horizon_days=(args.horizon_days or [_DEFAULT])[0])
    data = render_report(report).encode('utf-8') if args.html else store.canonical_bytes(report)
    sys.stdout.buffer.write(data + b'\n')
    return 0 if report['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    raise SystemExit(main())
