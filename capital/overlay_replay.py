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


def repayment_reference_violation(row, receipt):
    """Identify a conflicting lookup field so a failed restore can still explain it."""
    result = receipt.get('result')
    if type(result) is not dict:
        return ('result',)
    if result.get('applied') != 'repay':
        return ('result', 'applied')
    effect = result.get('effect')
    body = row.get('body')
    if type(effect) is not dict or type(body) is not dict:
        return ('result', 'effect')
    if type(body.get('repay_id')) is not str or effect.get('repay_id') != body['repay_id']:
        return ('result', 'effect', 'repay_id')
    return None


def repayment_effect_violation(row, receipt):
    violation = repayment_reference_violation(row, receipt)
    if violation:
        return violation
    body, effect = row['body'], receipt['result']['effect']
    for name in ('sequence', 'amount'):
        if type(body.get(name)) is not int or type(effect.get(name)) is not int or effect[name] != body[name]:
            return ('result', 'effect', name)
    return None


def repayment_receipt_matches(row, stored):
    """The credit view must also identify the same payment by sequence, amount and ID."""
    receipt = stored.get('receipt') if type(stored) is dict else None
    if (type(receipt) is not dict or receipt.get('outcome') != 'ACCEPTED'
            or receipt.get('operation_id') != row['idempotency_key'] or repayment_effect_violation(row, receipt)):
        return False
    credit = receipt['result'].get('credit')
    if (type(credit) is not dict or type(row.get('advance_id')) is not str
            or credit.get('advance_id') != row['advance_id']):
        return False
    repayments = credit.get('repayments')
    if type(repayments) is not list:
        return False
    body = row['body']
    matched = [item for item in repayments if type(item) is dict
               and item.get('amount') == body['amount'] and item.get('sequence') == body['sequence']]
    return (len(matched) == 1 and type(matched[0]['amount']) is int and type(matched[0]['sequence']) is int
            and matched[0].get('repay_id') == body['repay_id'])


def validate_repayment_links(entries, journal, *, receipts):
    """Index verified principal links. Only paginated facts lack the receipt map."""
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
                or (receipts is not None and not repayment_receipt_matches(row, receipts.get(key)))
                or linked.setdefault(key, entry)['overlay_id'] != entry['overlay_id']):
            raise overlay.OverlayError('repayment link')
    return linked
