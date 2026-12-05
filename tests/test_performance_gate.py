import pytest
from scripts.check_performance_regression import compare


def rows(latency, throughput):
    return [{'workload':'mixed_total','journal':'delete','concurrency':workers,
             'p95_ms':latency,'operations_per_s':throughput,'financial_invariants':True}
            for workers in (1,10,25,50)]


def test_gate_accepts_improvement_and_rejects_regression():
    assert all(r['passed'] for r in compare([rows(100,100)]*2,[rows(80,120)]*2,'mixed'))
    assert not any(r['passed'] for r in compare([rows(100,100)]*2,[rows(140,70)]*2,'mixed'))


def test_gate_refuses_incomplete_or_incorrect_evidence():
    with pytest.raises(ValueError):
        compare([rows(100,100)]*2,[rows(100,100)],'mixed')
    broken = rows(100,100)
    broken[0]['financial_invariants'] = False
    with pytest.raises(ValueError):
        compare([rows(100,100)]*2,[broken]*2,'mixed')
