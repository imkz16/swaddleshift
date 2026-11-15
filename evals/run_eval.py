import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
import datetime as dt
import json
from pathlib import Path
import sys

# Ensure repo root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError
from evals import golden, score
import extractor
from schemas import ExtractionResult


def compute_percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    sorted_v = sorted(values)
    k = (len(sorted_v) - 1) * (p / 100.0)
    floor_k = int(k)
    ceil_k = min(floor_k + 1, len(sorted_v) - 1)
    weight = k - floor_k
    return sorted_v[floor_k] * (1.0 - weight) + sorted_v[ceil_k] * weight


def run_eval(
    split: str = "dev",
    version: str = "v1",
    model: str = "gemini-flash-latest",
    golden_path: Path | str = "evals/golden_extraction.json",
):
    all_cases = golden.load(golden_path)
    if split != "all":
        cases = [c for c in all_cases if c.split == split]
    else:
        cases = all_cases

    if not cases:
        print(f"No cases found for split: {split}")
        return

    print(f"Evaluating {len(cases)} cases (split={split}, version={version}, model={model})...\n")

    case_rows = []
    scores = []
    latencies = []
    costs = []
    invalid_count = 0
    assertion_counts = Counter()
    failed_cases = []

    tag_totals = Counter()
    tag_perfects = Counter()
    source_totals = Counter()
    source_perfects = Counter()

    for idx, case in enumerate(cases, 1):
        now_dt = dt.datetime.strptime(case.now, "%Y-%m-%d %H:%M")
        pred = None
        r = None
        is_invalid = False
        error_msg = None

        try:
            pred, r = extractor.extract(case.note, now=now_dt, version=version, model=model)
            latencies.append(r.total_s)
            costs.append(r.cost_usd)
        except ValidationError as ve:
            is_invalid = True
            invalid_count += 1
            error_msg = f"ValidationError: {ve}"
            pred = ExtractionResult(feedings=[], sleeps=[], diapers=[], clarification_needed=None, confidence=0.0)
        except Exception as ex:
            is_invalid = True
            invalid_count += 1
            error_msg = f"ExtractionError: {ex}"
            pred = ExtractionResult(feedings=[], sleeps=[], diapers=[], clarification_needed=None, confidence=0.0)

        cs = score.score_case(pred, case)
        if is_invalid and error_msg:
            cs.errors.append(error_msg)

        scores.append(cs)

        # Assertions
        assert_results = {}
        for aname, afn in score.ASSERTIONS.items():
            res = afn(case.note, pred)
            assert_results[aname] = res
            if res:
                assertion_counts[aname] += 1

        # Track tag and source breakdowns
        for tag in case.tags:
            tag_totals[tag] += 1
            if cs.perfect:
                tag_perfects[tag] += 1

        source_totals[case.source] += 1
        if cs.perfect:
            source_perfects[case.source] += 1

        if not cs.perfect or any(not passed for passed in assert_results.values()):
            failed_cases.append((case, cs, assert_results))

        case_rows.append({
            "id": case.id,
            "split": case.split,
            "source": case.source,
            "tags": case.tags,
            "now": case.now,
            "note": case.note,
            "expected": case.expected.model_dump(),
            "pred": pred.model_dump() if pred else None,
            "score": asdict(cs),
            "assertions": assert_results,
            "latency_s": r.total_s if r else None,
            "ttft_s": r.ttft_s if r else None,
            "cost_usd": r.cost_usd if r else None,
        })
        print(f"[{idx}/{len(cases)}] {case.id}: {'PERFECT' if cs.perfect else 'FAILED'}")

    n_cases = len(cases)
    total_tp = sum(s.tp for s in scores)
    total_fp = sum(s.fp for s in scores)
    total_fn = sum(s.fn for s in scores)

    precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0.0
    recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0

    total_field_total = sum(s.field_total for s in scores)
    total_field_correct = sum(s.field_correct for s in scores)
    field_acc = total_field_correct / total_field_total if total_field_total > 0 else 1.0

    clarify_acc = sum(1 for s in scores if s.clarify_ok) / n_cases if n_cases > 0 else 0.0
    perfect_rate = sum(1 for s in scores if s.perfect) / n_cases if n_cases > 0 else 0.0

    p50_latency = compute_percentile(latencies, 50.0)
    p95_latency = compute_percentile(latencies, 95.0)
    total_cost = sum(costs)

    print("\n================ EVAL SUMMARY ================")
    print(f"Split: {split} | Version: {version} | Model: {model}")
    print(f"Total Cases: {n_cases} | Invalid: {invalid_count}")
    print(f"Event Precision: {precision:.3f} | Recall: {recall:.3f} | F1: {f1:.3f}")
    print(f"Field Accuracy: {field_acc:.3f} ({total_field_correct}/{total_field_total})")
    print(f"Clarification Accuracy: {clarify_acc:.3f} ({sum(1 for s in scores if s.clarify_ok)}/{n_cases})")
    print(f"Perfect-Case Rate: {perfect_rate:.3f} ({sum(1 for s in scores if s.perfect)}/{n_cases})")
    print(f"Latency P50: {p50_latency:.2f}s | P95: {p95_latency:.2f}s")
    print(f"Total Cost: ${total_cost:.6f}")

    print("\n=== Assertions Pass Rate ===")
    for aname in score.ASSERTIONS:
        pass_cnt = assertion_counts[aname]
        rate = pass_cnt / n_cases if n_cases > 0 else 0.0
        print(f"  {aname:<22}: {rate:.1%} ({pass_cnt}/{n_cases})")

    print("\n=== Perfect Rate by Tag ===")
    print(f"  {'Tag':<22} | {'Perfect':<8} | {'Total':<6} | {'Rate':<6}")
    print("  " + "-" * 50)
    for tag in sorted(tag_totals):
        perf = tag_perfects[tag]
        tot = tag_totals[tag]
        pct = (perf / tot) if tot > 0 else 0.0
        print(f"  {tag:<22} | {perf:<8} | {tot:<6} | {pct:.1%}")

    print("\n=== Perfect Rate by Source ===")
    print(f"  {'Source':<22} | {'Perfect':<8} | {'Total':<6} | {'Rate':<6}")
    print("  " + "-" * 50)
    for src in sorted(source_totals):
        perf = source_perfects[src]
        tot = source_totals[src]
        pct = (perf / tot) if tot > 0 else 0.0
        print(f"  {src:<22} | {perf:<8} | {tot:<6} | {pct:.1%}")

    if failed_cases:
        print("\n=== Failing Cases & Errors ===")
        for case, cs, aresults in failed_cases:
            print(f"\n[{case.id}] Note: {case.note!r}")
            if cs.errors:
                for err in cs.errors:
                    print(f"  - {err}")
            for aname, passed in aresults.items():
                if not passed:
                    print(f"  - Assertion Failed: {aname}")

    # Save run artifact
    runs_dir = Path("evals/runs")
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    out_file = runs_dir / f"{stamp}-{split}-{version}.json"

    run_payload = {
        "metadata": {
            "timestamp": stamp,
            "split": split,
            "version": version,
            "model": model,
            "total_cases": n_cases,
            "invalid_cases": invalid_count,
        },
        "metrics": {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "field_accuracy": round(field_acc, 4),
            "clarification_accuracy": round(clarify_acc, 4),
            "perfect_rate": round(perfect_rate, 4),
            "latency_p50_s": round(p50_latency, 3),
            "latency_p95_s": round(p95_latency, 3),
            "total_cost_usd": round(total_cost, 6),
            "assertions": {aname: round(assertion_counts[aname] / n_cases, 4) for aname in score.ASSERTIONS},
            "tag_breakdown": {tag: {"perfect": tag_perfects[tag], "total": tag_totals[tag]} for tag in tag_totals},
            "source_breakdown": {src: {"perfect": source_perfects[src], "total": source_totals[src]} for src in source_totals},
        },
        "cases": case_rows,
    }

    out_file.write_text(json.dumps(run_payload, indent=2) + "\n")
    print(f"\nSaved evaluation run results to {out_file}")


def main():
    parser = argparse.ArgumentParser(description="Run evaluation on golden dataset.")
    parser.add_argument("--split", choices=["dev", "test", "all"], default="dev", help="Split to evaluate")
    parser.add_argument("--version", choices=["v0", "v1"], default="v1", help="Extractor prompt version")
    parser.add_argument("--model", default="gemini-flash-latest", help="Model identifier")
    parser.add_argument("--golden", default="evals/golden_extraction.json", help="Path to golden set")
    args = parser.parse_args()

    run_eval(
        split=args.split,
        version=args.version,
        model=args.model,
        golden_path=args.golden,
    )


if __name__ == "__main__":
    main()

