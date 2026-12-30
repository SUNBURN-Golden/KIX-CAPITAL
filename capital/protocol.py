"""SIMULATED boundary for the byte-pinned Protocol reference modules.

SETTLEMENT_DISTRIBUTION_F01_F03 §§3–5, 7.6 and 9.2 define mock statement,
distribution and B5 REQUESTER refund behavior. CREDIT_ADVANCE_F04 §§7.11–7.12
define read-only variance and shared exposure with caller-supplied thresholds.
The observers report refund attribution and disposition as NOT_BOUND with
repair NONE and leave the submitted views and both machines untouched.

POINT_F4 pool simulator — NOT an accounting ledger.
The upstream workbench is outside the settlement and credit calculations.
"""
import hashlib
import json

from capital.resources import VENDOR, install_vendor_path

install_vendor_path()

from credit_fsm import CreditError, CreditMachine
from settlement_fsm import SettlementMachine
from mock_settlement import MockSettlement, SettlementError
from settlement_variance import VarianceObservationError, observe_settlement_variance
from shared_exposure import SharedExposureError, observe_shared_exposure

PROVENANCE = 'MOCK_CREDIT_F04_ONLY'
_SIMULATION_LABELS = {
    'provenance': PROVENANCE,
    'lifecycle_authority': 'IN_MEMORY_FSM',
    'exposure_ledger': 'MOCK_EXPOSURE',
    'external_credit': 'UNSUPPORTED',
}
_CREDIT_FALSE_FLAGS = (
    'funds_executed', 'economic_finality_claimed', 'bank_debit_observed', 'repayment_observed',
    'underwriting_executed', 'kyc_executed', 'interest_defined', 'durable',
    'ownership_mutated', 'ticket_ownership_authoritative', 'license_granted', 'regulated_product',
    'collateral_perfected', 'priority_bound', 'disposal_controlled', 'revenue_assigned',
    'admission_granted', 'legal_debtor_bound', 'external_pledge_complete',
)
_FALSE_FLAGS = (*_CREDIT_FALSE_FLAGS, 'effects_executed')


def receipt_violation(receipt):
    """Path to a contradictory simulation claim, or None for a consistent receipt."""
    result = receipt.get('result')
    credit = result.get('credit') if type(result) is dict else None
    for path, row in (((), receipt), (('result',), result), (('result', 'credit'), credit)):
        if type(row) is not dict:
            continue
        for label, expected in _SIMULATION_LABELS.items():
            if label in row and row[label] != expected:
                return (*path, label)
        for flag in _FALSE_FLAGS:
            if row.get(flag, False) is not False:
                return (*path, flag)
    # Current F04 views carry explicit disclaimers. Legacy partial views
    # without credit provenance still have to honor every flag they include.
    if type(credit) is dict and credit.get('provenance') == PROVENANCE:
        for flag in _CREDIT_FALSE_FLAGS:
            if flag not in credit:
                return ('result', 'credit', flag)
    return None


def simulated_receipt(receipt):
    return receipt_violation(receipt) is None


def matches_workspace_state_digest(book, expected):
    """Verify the current digest or the exact pre-open_terms F04 case shape."""
    if book.state_digest() == expected:
        return True
    return legacy_state_digest(book.canonical_state()) == expected


def legacy_state_digest(canonical_state):
    """Digest of the same captured F04 book before open_terms was introduced."""
    state = json.loads(canonical_state)
    for case in state['cases']:
        case.pop('open_terms', None)
    raw = json.dumps(state, sort_keys=True, separators=(',', ':'),
                     ensure_ascii=False, allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()
