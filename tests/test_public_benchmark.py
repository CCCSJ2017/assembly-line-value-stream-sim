from pathlib import Path

from assembly_line_sim.benchmarks import evaluate_salbp_directory, load_salbp_instance


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_public_salbp_loader_and_benchmark() -> None:
    path = PROJECT_ROOT / "data" / "public" / "salbp" / "P11_13_JACKSON.txt"
    instance = load_salbp_instance(path)
    assert len(instance.tasks) == 11
    assert instance.cycle_time == 13
    frame = evaluate_salbp_directory(path.parent)
    assert len(frame) == 10
    assert frame["valid"].all()
