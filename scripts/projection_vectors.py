#!/usr/bin/env python3
"""Check both direct projection profiles against the pinned local fixture."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

from capital.coa import CoaCandidateProjection
from capital.projection import SimulationProjection
from projection_conformance import DEFAULT_CORPUS, V1, V2, load_projection_vectors, run_cases

CORPUS_SHA256 = '3e47ef0b8f08235a1435ca7a36f5ec95e5d56e7cf278dbc3952638ed3fab4ad3'


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--check', action='store_true', required=True)
    parser.add_argument('--file', type=Path, default=DEFAULT_CORPUS)
    args = parser.parse_args()
    try:
        cases = load_projection_vectors(args.file, required_sha256=CORPUS_SHA256)
        reports = [run_cases(factory, profile=profile, cases=cases)
                   for profile, factory in [(V1, SimulationProjection), (V2, CoaCandidateProjection)]]
    except (ValueError, AssertionError) as exc:
        print(f'LOCAL_PORT_CONFORMANCE SIMULATED FAIL: {exc}', file=sys.stderr)
        return 1
    for report in reports:
        print('{scope} PASS {profile} {label} {mode} cases={cases} accepted={accepted} rejected={rejected} '
              'semantic_conformance=false adoption={adoption}'.format(**report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
