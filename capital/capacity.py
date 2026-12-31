"""Provisional SIMULATED workspace budgets. All occupancy comes from the proposed records."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass

from capital import observation_record, overlay
from capital.overlay import _adopted
from capital.resources import note_path
from capital.store import canonical_bytes, overlay_section
from capital.terms import read_decision_block

NOTE = 'CAPITAL_SERVICING_HEADROOM.md'
_DECISION_KINDS = (overlay.KIND_TERMS, overlay.KIND_EXTENSION, *overlay.MARGIN_KINDS, 'default_anchor', 'acceleration_event')


@dataclass(frozen=True)
class Policy:
    classes: dict
    receipt_admission: int
    overlay_admission: int
    hard_limits: dict

    def classify(self, surface, op, *, existing_target):
        kind = self.classes.get((surface, op))
        if kind == 'SERVICING' and not existing_target:
            return 'ADMISSION'
        return kind


def _positive(mapping, names):
    return type(mapping) is dict and all(type(mapping.get(k)) is int and mapping[k] > 0 for k in names)


def _valid_threshold(row, ceiling):
    return (_positive(row, ('hard_max', 'reserve_count', 'admission_max'))
            and row['hard_max'] == ceiling == row['reserve_count'] + row['admission_max'])


def load_policy(note=None, *, overlay_bounds=None):
    """Require all seven adopted entries and consistent reserves. No inferred command classes."""
    block = read_decision_block(note_path(NOTE) if note is None else note)
    if (not block or block.get('decision_id') != 'servicing-headroom-decision'
            or block.get('provisional') is not True):
        return None
    commands = _adopted(block, 'command_budget_classes')
    receipts = _adopted(block, 'receipt_headroom')
    entries = _adopted(block, 'overlay_entry_headroom')
    compound = _adopted(block, 'compound_command_accounting')
    history = _adopted(block, 'existing_workspace_behavior')
    refusal = _adopted(block, 'capacity_refusal_precedence')
    hard = _adopted(block, 'remaining_hard_limits')
    if not all((commands, receipts, entries, compound, history, refusal, hard)):
        return None
    if (not _positive(hard, ('MAX_OPERATIONS', *overlay.BOUND_NAMES))
            or (overlay_bounds is not None and any(
                overlay_bounds.get(k) != hard[k] for k in overlay.BOUND_NAMES))
            or not _valid_threshold(receipts, hard['MAX_OPERATIONS'])
            or not _valid_threshold(entries, hard['OVERLAY_MAX_ENTRIES'])
            or entries.get('admission_requires_both_postcounts') is not True
            or commands.get('servicing_requires_persisted_target') is not True
            or commands.get('stored_rejection_without_servicing_target') != 'ADMISSION_BUDGET'
            or commands.get('mixed_effects') != 'ADMISSION_WINS'
            or commands.get('unmapped') != 'REFUSE_BEFORE_MUTATION'
            or commands.get('exact_replay') != 'ZERO_GROWTH'
            or compound.get('commit') != 'ALL_OR_NONE'
            or compound.get('preflight_and_commit_use_same_locked_workspace_state') is not True
            or compound.get('extra_parent_receipt_charge') != 0
            or history.get('rewrite_history') is not False
            or history.get('replenish_on_restore') is not False
            or refusal.get('capacity_code') != 'SIMULATION_CAPACITY'
            or refusal.get('capacity_status') != 409 or refusal.get('capacity_refusal_appends') != 0):
        return None
    classes = {}
    for group in ('facade_admission', 'facade_servicing', 'overlay_admission',
                  'overlay_servicing', 'overlay_maintenance'):
        surface, kind = group.split('_')
        names = commands.get(group)
        if type(names) is not list or not names:
            return None
        for name in names:
            if type(name) is not str or not name or (surface, name) in classes:
                return None
            classes[surface, name] = kind.upper()
    # Optional new duration must leave the existing servicing reserve intact.
    classes['overlay', overlay.COMMAND_EXTEND] = 'ADMISSION'
    ceilings = {k: hard[k] for k in ('MAX_OPERATIONS', *overlay.BOUND_NAMES)}
    return Policy(classes, receipts['admission_max'], entries['admission_max'], ceilings)


def bounded_by(adopted, requested, keys):
    """Clamp named limits to adopted maxima and retain policy metadata for replay digests."""
    if not _positive(adopted, keys):
        return None
    if requested is None:
        return deepcopy(adopted)
    if not _positive(requested, keys):
        return None
    effective = deepcopy(requested)
    for key in keys:
        effective[key] = min(adopted[key], requested[key])
    return effective


def decision_records(entries):
    return sum(e['kind'] in _DECISION_KINDS for e in entries)


def _dimension(current, admission, hard):
    admission = min(admission, hard)
    return {'current': current, 'admission_max': admission, 'hard_max': hard,
            'admission_remaining': max(0, admission - current), 'hard_remaining': max(0, hard - current),
            'status': ('HARD_EXHAUSTED' if current >= hard else
                       'ADMISSION_CUTOFF' if current >= admission else 'AVAILABLE')}


def diagnostics(policy, receipts, entries, receipt_max, bounds):
    if policy is None or bounds is None:
        return 'NOT_BOUND'
    receipt_max = min(receipt_max, policy.hard_limits['MAX_OPERATIONS'])
    return {'receipts': _dimension(len(receipts), policy.receipt_admission, receipt_max),
            'overlay_entries': _dimension(len(entries), policy.overlay_admission, bounds['OVERLAY_MAX_ENTRIES'])}


def evaluate(document, *, receipt_max, bounds, repayment_bounds, policy, budget=None,
             recording_fact=False):
    """First limiting bound on a complete candidate. Historical restore has no fresh budget.

    Domain checks (including slice and fact references) precede this check. Count physical
    journal entries, including superseded facts, even when the fold coalesces duplicate ids.
    """
    receipts = len(document['payload']['receipts'])
    if policy is not None:
        receipt_max = min(receipt_max, policy.hard_limits['MAX_OPERATIONS'])
    section = overlay_section(document)
    entries = section['journal'] if section else []
    payments = [e for e in entries if e['kind'] == overlay.KIND_REPAYMENT]
    if payments:
        if not _positive(repayment_bounds, overlay.REPAYMENT_BOUND_NAMES):
            return {'reason': 'repayment capacity not bound'}
        counts = Counter(e['payload']['advance_ref'] for e in payments)
        if max(counts.values()) > repayment_bounds['entries_per_advance_max']:
            return {'bound': 'REPAYMENT_ENTRIES_PER_ADVANCE'}
        if any(e['payload']['amount_krw'] > repayment_bounds['amount_max_krw'] for e in payments):
            return {'bound': 'REPAYMENT_AMOUNT_MAX_KRW'}
        if any(e['payload']['allocation']['unapplied_after_krw'] > repayment_bounds['unapplied_max_krw_per_advance']
               for e in payments):
            return {'bound': 'REPAYMENT_UNAPPLIED_CAP'}
        if any(overlay.entry_size(e) > repayment_bounds['entry_canonical_bytes_max'] for e in payments):
            return {'bound': 'REPAYMENT_ENTRY_MAX_BYTES'}
    if any(overlay.entry_size(e) > bounds['OVERLAY_ENTRY_MAX_BYTES'] for e in entries):
        return {'bound': 'OVERLAY_ENTRY_MAX_BYTES'}
    if len(canonical_bytes(document)) > bounds['ENVELOPE_MAX_BYTES']:
        return {'bound': 'ENVELOPE_MAX_BYTES'}
    if 'SIM_DAY_MAX' in bounds and any(e['sim_day'] > bounds['SIM_DAY_MAX'] for e in entries):
        return {'bound': 'SIM_DAY_MAX'}
    if 'max_step_days' in bounds and any(
            e['sim_day'] - e['payload']['from_sim_day'] > bounds['max_step_days']
            for e in entries if e['kind'] == overlay.KIND_CLOCK):
        return {'bound': 'max_step_days'}
    if 'DECISION_RECORDS_MAX' in bounds and decision_records(entries) > bounds['DECISION_RECORDS_MAX']:
        return {'bound': 'DECISION_RECORDS_MAX'}
    if section and 'AGENT_PROPOSALS_MAX' in bounds:
        proposals = section['overlay_state']['state']['sections']['agent_proposals']
        if len(proposals) > bounds['AGENT_PROPOSALS_MAX']:
            return {'bound': 'AGENT_PROPOSALS_MAX'}
    if recording_fact and receipts + sum(e['kind'] == observation_record.KIND for e in entries) > receipt_max:
        return {'scope': 'external_facts'}
    if receipts > receipt_max:
        return {'bound': 'MAX_OPERATIONS'}
    if 'OVERLAY_MAX_ENTRIES' in bounds and len(entries) > bounds['OVERLAY_MAX_ENTRIES']:
        return {'bound': 'OVERLAY_MAX_ENTRIES'}
    if budget == 'ADMISSION':
        if receipts > policy.receipt_admission:
            return {'bound': 'RECEIPT_ADMISSION_MAX'}
        if len(entries) > policy.overlay_admission:
            return {'bound': 'OVERLAY_ADMISSION_MAX'}
    return None
