"""Compare paired performance results. Correctness is enforced in the workload."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def index(rows):
    result = {}
    for row in rows:
        # WAL is an experimental profile, not the shipping configuration.
        if row['journal'] != 'delete' or row['workload'] not in ('summary', 'recent_sales', 'mixed_total'):
            continue
        key = (row['workload'], row.get('sales', row.get('concurrency')))
        if key in result:
            raise ValueError(f'Duplicate benchmark row: {key}')
        result[key] = row
    return result


def compare(baselines, candidates, workload):
    expected = ({(name, n) for name in ('summary', 'recent_sales') for n in (1000, 10000, 100000)}
                if workload == 'history' else {('mixed_total', n) for n in (1, 10, 25, 50)})
    if len(baselines) != 2 or len(candidates) != 2:
        raise ValueError('Two matched trials per revision are required.')
    base, cand = [index(rows) for rows in baselines], [index(rows) for rows in candidates]
    if any(set(rows) != expected for rows in base + cand):
        raise ValueError('Missing or unexpected benchmark rows.')
    checks = []
    for key in sorted(expected):
        b, c = [r[key] for r in base], [r[key] for r in cand]
        if any(not isinstance(r.get(metric), (int, float)) or not math.isfinite(r[metric]) or r[metric] <= 0
               for r in b+c for metric in ('p95_ms', 'operations_per_s')):
            raise ValueError('Invalid benchmark measurement.')
        if workload == 'mixed' and any(r.get('financial_invariants') is not True for r in b+c):
            raise ValueError('Financial correctness invariant failed.')
        bp, cp = median(r['p95_ms'] for r in b), median(r['p95_ms'] for r in c)
        br, cr = median(r['operations_per_s'] for r in b), median(r['operations_per_s'] for r in c)
        # Relative tolerances plus a tiny absolute latency allowance for runner noise.
        # At sub-2ms P95, throughput is still recorded but not gated independently.
        latency_ok = cp <= max(bp*1.25, bp+2)
        throughput_ok = cr >= br*.85 or (bp < 2 and cp < 2)
        checks.append({'workload': key[0], 'size_or_workers': key[1],
                       'baseline_p95_ms': bp, 'candidate_p95_ms': cp,
                       'baseline_ops_s': br, 'candidate_ops_s': cr,
                       'latency_pass': latency_ok, 'throughput_pass': throughput_ok,
                       'passed': latency_ok and throughput_ok})
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--workload', choices=('history','mixed'), required=True)
    a = p.parse_args()
    def load(label):
        return [json.loads((a.input / f'{label}-{a.workload}-{i}.json').read_text())['rows'] for i in (1, 2)]
    checks = compare(load('baseline'), load('candidate'), a.workload)
    report = {'checks': checks, 'passed': all(r['passed'] for r in checks)}
    (a.input / f'gate-{a.workload}.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
