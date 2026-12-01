import importlib.util
from pathlib import Path


def test_day2_delivered_corpus_cli_acceptance():
    script = Path(__file__).resolve().parents[1] / "ingestion/verify_day2.py"
    spec = importlib.util.spec_from_file_location("verify_day2", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    report = module.verify(offline=True)
    assert report["documents"] >= 14  # 14 delivered in J2, 35 after J3
    assert report["live_azure_validated"] is False
    assert report["nominal_issues"] == []
