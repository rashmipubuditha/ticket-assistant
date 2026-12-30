"""Apply config/gate.json to an evaluation report. Exit code 1 means rejected."""

import argparse
import json
from pathlib import Path

GATE_PATH = Path(__file__).resolve().parents[1] / "config" / "gate.json"


def load_gate(path=GATE_PATH):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(report, gate):
    """Return the list of reasons for rejection. An empty list means the model passes."""
    metrics = report["multiclass_classification_metrics"]
    reasons = []
    for name, minimum in gate.items():
        value = metrics[name]["value"]
        # "not >=" also rejects NaN.
        if not value >= minimum:
            reasons.append(f"{name} is {value:.3f}, below the minimum {minimum:.2f}")
    if reasons:
        for category, recall in report["category_recall"].items():
            if not recall >= gate["min_category_recall"]:
                reasons.append(f"category '{category}' has recall {recall:.3f}")
    return reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    reasons = check(json.loads(args.report.read_text(encoding="utf-8")), load_gate())
    if reasons:
        parser.exit(1, "REJECTED: not registered\n" + "".join(f"- {r}\n" for r in reasons))
    print("PASSED: the model can be registered for approval")


if __name__ == "__main__":
    main()
