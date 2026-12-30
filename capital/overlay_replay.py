"""Cross-journal checks on folded simulation entries. Never issue a command."""

import hashlib

from capital import overlay


def f04_repayment_operation_id(operation_id):
    """Derive the F04 principal repay ID for an overlay command per the repayment decision."""
    return 'rp-' + hashlib.sha256(f'KIX_CAPITAL_REPAY_F04_V1|{operation_id}'.encode()).hexdigest()[:32]


def restore_entries(section, journal_length):
    """Also verify the typed cache. Python equality equates false, 0 and 0.0."""
    entries = overlay.restore(section, journal_length)
    cached = section['overlay_state']
    if overlay.state_digest(cached['state']) != cached['digest']:
        raise overlay.OverlayError('persisted overlay state type mismatch')
    return entries


def journal_day(entries, index):
    """Logical day at a zero-based F04 index, ignoring repeated old clocks.

    Fold validates monotone days and skips identical duplicates. Raw exports
    retain those duplicates, so the last physical clock can be an older one.
    """
    return max((entry['sim_day'] for entry in entries
                if entry['kind'] == overlay.KIND_CLOCK and entry['after_journal_index'] <= index),
               default=0)


def validate_repayment_links(entries, journal):
    """A posted principal portion must name its one matching accepted F04 repay."""
    linked = {}
    for entry in entries:
        if entry['kind'] != overlay.KIND_REPAYMENT:
            continue
        payload = entry['payload']
        key = payload['f04_operation_id']
        if key is None:
            continue
        index = entry['after_journal_index'] - 1
        if not 0 <= index < len(journal):
            raise overlay.OverlayError('repayment position')
        row = journal[index]
        if (key != f04_repayment_operation_id(entry['overlay_id'])
                or row['op'] != 'repay' or row['idempotency_key'] != key
                or row['advance_id'] != payload['advance_ref']
                or type(row['body']['amount']) is not int
                or row['body']['amount'] != payload['allocation']['principal_krw']
                or row['body']['repay_id'] != payload['f04_receipt_ref']
                or linked.setdefault(key, entry['overlay_id']) != entry['overlay_id']):
            raise overlay.OverlayError('repayment link')
