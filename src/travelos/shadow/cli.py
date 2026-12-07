"""CLI for the synthetic shadow comparison (task 018c)."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from travelos.shadow.comparator import compare, load_staff_quotes, system_from_replay

DEFAULT_STAFF = Path("data/eval/staff_quotes_synthetic.csv")
DEFAULT_OUTPUT = Path("data/shadow")


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staff-csv", type=Path, default=DEFAULT_STAFF)
    parser.add_argument("--replay-report", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--tolerance-paise",
        type=int,
        default=None,
        help="owner-supplied price tolerance; omitted means the tolerance gate is unmeasured",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _arguments(argv)
    staff = load_staff_quotes(args.staff_csv)
    payload = json.loads(args.replay_report.read_text(encoding="utf-8"))
    report = compare(
        staff,
        system_from_replay(payload),
        tolerance_paise=args.tolerance_paise,
    )

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "comparison_report.json").write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (output / "weekly_report.md").write_text(report.render_weekly(), encoding="utf-8")

    print(
        f"shadow: {len(report.compared)}/{len(report.rows)} compared, "
        f"{report.exact_price_count} exact prices, "
        f"{report.components_match_rate:.1%} component match, "
        f"tolerance={'not set' if report.tolerance_paise is None else report.tolerance_paise}, "
        f"review={report.review_status}"
    )
    print(f"reports: {output / 'comparison_report.json'}, {output / 'weekly_report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
