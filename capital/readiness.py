"""Product behavior and blocked prerequisites. No upstream node completion claim."""
from __future__ import annotations

import hashlib

TERMS_NOTE = 'docs/decisions/CAPITAL_FINANCIAL_TERMS.md'
UPSTREAM_BINDING_NOTE = 'docs/decisions/CAPITAL_UPSTREAM_BINDING.md'
# A blocker that starts with this prefix names a decision note. readiness() in the
# service replaces it with the note's live status line, so it never reaches a response.
NOTE_STATUS_PREFIX = '@note-status:'

_PARTICIPATION = '일회용 다중 청구 수익 참여 재생 (단일 계약·단일 수익자, 90일 보정 창은 anchor_day + 90 당일 포함, SHADOW_NOT_APPLIED)'
_SLICES = '잠정 채권 슬라이스 등록부 (SIMULATED 오버레이, 보유자 우선·환불 손상·소구·공유 한도, 실제 양도·집행 없음)'

GROUPS = [
    {'id': 'local-simulation', 'title': '정산·노출·환불의 로컬 검증', 'status': 'AVAILABLE_LOCAL',
     'requirements': ['CAP-01', 'CAP-04', 'CAP-05', 'CAP-06', 'CAP-08', 'CAP-09', 'CAP-10', 'CAP-14', 'CAP-20'],
     'behavior': '모의 제안부터 종결까지 조작하고, 부족 현금·부분 환불·회수 의무와 UNKNOWN을 별도 확인합니다. 대사 예외와 다섯 구분 명세서는 로컬 진단이며 은행 대사·제공자 인증 완전성이 아닙니다.',
     'available': ['F04 모의 여정', 'F01-F03 시나리오 비교', '선택 제안의 읽기 전용 인출 사전점검', '원 결과 조회와 브라우저 경합 검증', '옵트인 로컬 파일 작업공간의 재시작 복원(개발용, stage5 아님)',
                   '로컬 대사 예외 보고 (은행·PG·제공자 관측 아님)', '다섯 구분 명세서 (최초판매·리셀 합산 없음, 실지급 NOT_BOUND)',
                   '잠정 금융 조건 오버레이 (SIMULATED · 청약 아님)',
                   '잠정 배정 순서 시뮬레이션 (simulated policy application · 실행된 배분·은행 이동 아님)',
                   'GET /api/policy/shadow 선행 고정 벡터의 환불 부담·리셀 해제·단일 청구 수익 참여·채권 슬라이스 크기/가격·UC1~UC4 잔여 분할 산술 (SHADOW_NOT_APPLIED · 적용·자금 집행 아님)',
                   _PARTICIPATION, _SLICES],
     'blockers': [], 'owner': 'Capital implementation', 'claim': '로컬 합성 프로파일만 사용 가능; 전체 금융 완료 아님'},
    {'id': 'financial-contracts', 'title': '수익참여·채권 매입·담보 상품', 'status': 'DECISION_REQUIRED',
     'requirements': ['CAP-02', 'CAP-03', 'CAP-04'],
     'behavior': '수익 회수 순서·채권 양수와 약정 조건을 실행하려면 승인된 계약이 필요합니다. CAP-01·CAP-04의 잠정 값은 읽기 전용 오버레이로만 보입니다. 고정 FSM에서는 배정 순서만 일회용 장부에 잠정 적용합니다. 수익 참여 재생과 슬라이스 등록부는 FSM 밖에서 별도로 모의 계산합니다.',
     'available': ['원 청구/수취인별 의무 조회', '공유 노출 한도 시뮬레이션', '잠정 조건 오버레이 조회 (청약 아님)',
                   _PARTICIPATION, _SLICES],
     'blockers': ['수익·원가 정의와 배분 순서/상한', '채권 양도량·보유자·대가·우선순위',
                  NOTE_STATUS_PREFIX + TERMS_NOTE,
                  'UNSUPPORTED_BY_PINNED_FSM · requires upstream FSM change · 환불 부담·리셀 취소 부담·수익 참여·채권 매입·UC1~UC4 잔여 분할의 FSM 적용',
                  '180일 미결 현금 타이머·D+1 영업일 지급 배치·제공자 반환 명령은 SHADOW_DEFERRED'],
     'owner': '사용자 및 지정 금융·법무 담당 / f04-mock-deepening, settlement-policy-deepening',
     'claim': 'CAP-02·CAP-03은 로컬 모의 계산만 가능하며 실제 계약 적용·청약·채권 양도·집행은 없다. 이자·수수료·기간·담보 오버레이는 PROVISIONAL이며 청약이 아니다'},
    {'id': 'producer-binding', 'title': '실제 주문·리셀·Protocol 연결', 'status': 'UPSTREAM_REQUIRED',
     'requirements': ['CAP-07', 'CAP-16'],
     'behavior': '실제 producer의 주문/claim/권리 identity를 읽고 동일 계약의 명령·결과를 연결합니다. 로컬 계약 capital-local-facade/1은 그 tuple이 아닙니다.',
     'available': ['고정 참조 소스 무결성 검사', '로컬 API/receipt의 명시적 분리',
                   '로컬 facade 계약 capital-local-facade/1 (capital/contract/facade-v1.json). SEMANTIC_CONFORMANCE 아님. CAP-16 exact tuple은 NOT_BOUND'],
     'blockers': ['확대 catalogue와 generated SDK의 exact source/manifest', 'SEMANTIC_CONFORMANCE profile과 양성/음성 vectors', 'Commerce/Protocol 동일 producer tuple과 실제 서비스 qualification'],
     'owner': 'Protocol / Commerce producer 및 계약 리뷰', 'claim': 'SDK 작업·UNKNOWN 소유권 변경 없음'},
    {'id': 'durable-finance', 'title': '내구 원장·복식 투영·대사·인증 export', 'status': 'UPSTREAM_REQUIRED',
     'requirements': ['CAP-11', 'CAP-13', 'CAP-14', 'CAP-15'],
     'behavior': '재시작 뒤에도 원 거래와 금융 투영을 복원하고 자료 범위가 증명된 보고서를 제공합니다.',
     'available': ['프로세스 내 저널 재생', '고정 fixture와 source hash 조회',
                   '로컬 후보 복식 투영 (SYNTHETIC_UNADOPTED · 비채택)',
                   '내용 주소 export manifest (SignaturePort · DEV HMAC은 무결성만 · stage7 인증 아님)'],
     'blockers': ['채택 backend와 stage5/6 경제 원천', 'Finance 후보 8개 채택과 계정/세무 정책', 'stage7 source cut·watermark·인증 export·부분 자료 거절'],
     'owner': 'Protocol stage5/6/7 및 사용자/회계 담당',
     'claim': '현재 JSON은 내구 원장·인증 회계 export가 아님. LOCAL_FILE_WORKSPACE도 stage5 내구 거래가 아님. 로컬 대사 예외는 은행 대사·제공자 인증 완전성이 아님. 내용 주소 manifest와 SignaturePort는 stage7 인증 export가 아니며 외부 키·cursor·watermark·보존 기간 값이 없고 보존 칸 다섯은 주인만 있는 빈 칸이다'},
    {'id': 'assets-and-rights', 'title': '다중 자산·권리 규모·비공개·AI', 'status': 'UPSTREAM_REQUIRED',
     'requirements': ['CAP-12', 'CAP-17', 'CAP-18', 'CAP-19'],
     'behavior': '자산별 금액·대규모 권리·최소 공개·위임 권한을 동일 producer 계약으로 연결합니다.',
     'available': ['KRW 목 정수 검증',
                   'KRW 단일 AssetSpec 선언 (fiat/KRW, decimals 0, max_atoms 10^12 fixture 상한). 다른 asset 값은 ASSET_MISMATCH로 거절. '
                   'PROVISIONAL per docs/decisions/CAPITAL_UPSTREAM_BINDING.md §3.6. registry·u128·FX는 NOT_BOUND',
                   '금융권리와 관람권 분리', '개인금융정보 없는 합성 역할', '서버 강제 로컬 합성 역할'],
     'blockers': ['asset registry/u128/FX 계약과 적합성', 'RS 규모·privacy·currentness, TL 및 coin 잠금 결정', 'AgentGrant/ActionPermit 및 최소 공개 계약'],
     'owner': 'Protocol RS/TL/AI 및 사용자 결정', 'claim': '토큰 발행·개인신용판정·대규모 처리량 주장 없음'},
    {'id': 'release', 'title': '실서비스 수용·출시', 'status': 'NOT_AUTHORIZED',
     'requirements': ['CAP-20'], 'behavior': '실제 사용자·제공자·운영 환경에서 제품을 사용합니다.',
     'available': ['브라우저 합성 여정과 독립 코드 리뷰'],
     'blockers': ['사용자 제품 수용과 적용 가능한 독립 감사', '실여신/PG/은행/KYC·면허/법무와 운영 책임', '인증/TLS/보존·복구·개인정보·배포 명시 승인 per docs/decisions/CAPITAL_ACCOUNTS_TAX_LEGAL.md'],
     'owner': '사용자 및 지정 외부/운영 담당', 'claim': '개발 CI는 실거래 또는 배포 승인이 아님'},
]


def resolve_note_blockers(groups, line_for):
    """Replace each note-status placeholder blocker with line_for(note). Returns groups."""
    for group in groups:
        group['blockers'] = [
            line_for(item[len(NOTE_STATUS_PREFIX):]) if item.startswith(NOTE_STATUS_PREFIX) else item
            for item in group['blockers']]
    return groups


def source_integrity(vendor, manifest):
    # vendor is a pathlib.Path in a checkout and a zipfile.Path inside the zipapp.
    # Only `/`, is_file, and read_bytes are used, which both types provide.
    rows = []
    for path, expected in manifest['files'].items():
        file = vendor / path
        actual = hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None
        rows.append({'path': path, 'expected_sha256': expected, 'actual_sha256': actual,
                     'matched': actual == expected})
    return {'all_matched': all(row['matched'] for row in rows), 'files': rows,
            'meaning': 'Pinned local source-byte equality only; no SDK, runtime or service qualification.'}
