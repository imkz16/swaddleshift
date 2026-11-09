from collections import Counter
from pathlib import Path
import sys

# Ensure repo root is on sys.path if run directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals import golden


def validate(path: Path | str = "evals/golden_extraction.json") -> list[golden.GoldenCase]:
    """Validate golden extraction file, fail on duplicates or invalid entries, and print coverage."""
    cases = golden.load(path)

    seen_ids = set()
    for c in cases:
        if c.id in seen_ids:
            raise ValueError(f"Duplicate id found: {c.id}")
        seen_ids.add(c.id)

    split_counts = Counter(c.split for c in cases)
    print("=== Split Counts ===")
    print(f"dev:   {split_counts['dev']}")
    print(f"test:  {split_counts['test']}")
    print(f"total: {len(cases)}\n")

    # Tag by split coverage table
    all_tags = sorted({t for c in cases for t in c.tags})
    dev_tags = Counter(t for c in cases if c.split == "dev" for t in c.tags)
    test_tags = Counter(t for c in cases if c.split == "test" for t in c.tags)

    print("=== Tag-by-Split Coverage ===")
    print(f"{'Tag':<25} | {'dev':<6} | {'test':<6} | {'total':<6}")
    print("-" * 51)
    for tag in all_tags:
        d = dev_tags[tag]
        t = test_tags[tag]
        print(f"{tag:<25} | {d:<6} | {t:<6} | {d + t:<6}")

    return cases


if __name__ == "__main__":
    target_path = sys.argv[1] if len(sys.argv) > 1 else "evals/golden_extraction.json"
    try:
        validate(target_path)
    except Exception as e:
        print(f"VALIDATION FAILED: {e}", file=sys.stderr)
        sys.exit(1)

