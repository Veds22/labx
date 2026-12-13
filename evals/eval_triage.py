"""Eval: hand-written triage cases checked against expected tiers."""

from labx.classify import classify_value

# (test_id, value, ref_low, ref_high, expected tier, why)
CASES = [
    ("alt", 30, 0, 40, "normal", "inside the range"),
    ("alt", 40, 0, 40, "normal", "exactly at the upper limit"),
    ("alt", 41, 0, 40, "mild", "just above the limit"),
    ("alt", 80, 0, 40, "mild", "exactly 2x the limit"),
    ("alt", 81, 0, 40, "marked", "just over 2x"),
    ("alt", 200, 0, 40, "marked", "exactly 5x the limit"),
    ("alt", 201, 0, 40, "see_doctor_promptly", "just over 5x"),
    ("alt", 520, 0, 40, "see_doctor_promptly", "far outside"),
    ("alt", 62, 7, 35, "mild", "uses this report's own range, not a generic one"),
    ("albumin", 3.5, 3.5, 5.0, "normal", "exactly at the lower limit"),
    ("albumin", 3.3, 3.5, 5.0, "mild", "slightly low"),
    ("albumin", 1.5, 3.5, 5.0, "marked", "low side, between 1/3 and 1/2 of the limit"),
    ("albumin", 1.0, 3.5, 5.0, "see_doctor_promptly", "low side, under a third of the limit"),
    ("total_protein", 5.0, 6.0, 8.3, "mild", "low-side test, mildly low"),
    ("bilirubin_direct", 0.2, 0.0, 0.3, "normal", "small values with a zero lower bound"),
    ("alt", 50, None, None, "unknown_range", "no range saved: never guess a range"),
    ("alt", 50, 0, None, "unknown_range", "no upper limit saved"),
    ("alp", 30, 50, 20, "unknown_range", "inverted range is unusable"),
]


def run() -> tuple[str, bool]:
    """Run every case and return a markdown section and whether all passed."""
    rows, passed = [], 0
    for test_id, value, low, high, expected, why in CASES:
        got = classify_value(test_id, value, low, high).value
        ok = got == expected
        passed += ok
        verdict = "PASS" if ok else "FAIL"
        rows.append(
            f"| {test_id} | {value} | {low} to {high} | {expected} | {got} | {verdict} | {why} |"
        )
    head = (
        f"## Triage ({passed}/{len(CASES)} passed)\n\n"
        "Rules only, no model. Each value is judged against the range printed on its report.\n\n"
        "| Test | Value | Range | Expected | Got | Result | Why |\n|---|---|---|---|---|---|---|\n"
    )
    return head + "\n".join(rows) + "\n", passed == len(CASES)


def main() -> None:
    """Print the triage eval."""
    print(run()[0])


if __name__ == "__main__":
    main()
