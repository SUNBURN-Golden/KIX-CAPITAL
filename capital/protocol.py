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


def simulated_receipt(receipt):
    """Legacy rows may lack labels, but cannot assert real effects."""
    result = receipt.get('result')
    credit = result.get('credit') if type(result) is dict else None
    for row in (receipt, result, credit):
        if type(row) is not dict:
            continue
        if row.get('provenance', PROVENANCE) != PROVENANCE:
            return False
        if any(row.get(flag, False) is not False for flag in (
                'funds_executed', 'economic_finality_claimed', 'bank_debit_observed',
                'repayment_observed', 'underwriting_executed', 'kyc_executed', 'effects_executed')):
            return False
    return True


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
