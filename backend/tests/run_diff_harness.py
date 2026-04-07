import os
import sys


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tracked_diff import plan_tracked_diff_


CASES = [
    ("selection-substitute", "The clause is weak.", "The clause is commercially stronger."),
    ("selection-insert", "Payment is due on receipt.", "Payment is due within five business days of receipt."),
    ("prompt-delete", "This sentence is redundant redundant.", "This sentence is redundant."),
]


def main():
    for case_name, original_text, revised_text in CASES:
        plan = plan_tracked_diff_(original_text, revised_text)
        print(
            f"{case_name}: ops={plan['op_count']} "
            f"deletions={len(plan['deletions'])} insertions={len(plan['insertions'])}"
        )


if __name__ == "__main__":
    main()
