from dataclasses import dataclass, field
import re
from typing import Callable
from evals.golden import GoldenCase
from schemas import ExtractionResult

TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


@dataclass
class CaseScore:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    field_total: int = 0
    field_correct: int = 0
    clarify_ok: bool = True
    errors: list[str] = field(default_factory=list)

    @property
    def perfect(self) -> bool:
        return (
            self.fp == 0
            and self.fn == 0
            and self.field_correct == self.field_total
            and self.clarify_ok
        )


def _compare_feedings(p, e, score: CaseScore):
    # 1. method
    score.field_total += 1
    if p.method == e.method:
        score.field_correct += 1
    else:
        score.errors.append(f"feedings.method: got {p.method!r}, expected {e.method!r}")

    # 2. amount_ml
    score.field_total += 1
    if p.amount_ml is None and e.amount_ml is None:
        score.field_correct += 1
    elif p.amount_ml is not None and e.amount_ml is not None and abs(p.amount_ml - e.amount_ml) <= 1.0:
        score.field_correct += 1
    else:
        score.errors.append(f"feedings.amount_ml: got {p.amount_ml}, expected {e.amount_ml}")

    # 3. duration_min
    score.field_total += 1
    if p.duration_min == e.duration_min:
        score.field_correct += 1
    else:
        score.errors.append(f"feedings.duration_min: got {p.duration_min}, expected {e.duration_min}")


def _compare_sleeps(p, e, score: CaseScore):
    score.field_total += 1
    if p.end_24h == e.end_24h:
        score.field_correct += 1
    else:
        score.errors.append(f"sleeps.end_24h: got {p.end_24h!r}, expected {e.end_24h!r}")


def _compare_diapers(p, e, score: CaseScore):
    score.field_total += 1
    if p.kind == e.kind:
        score.field_correct += 1
    else:
        score.errors.append(f"diapers.kind: got {p.kind!r}, expected {e.kind!r}")


def _compare_pumping(p, e, score: CaseScore):
    score.field_total += 1
    if p.amount_ml is None and e.amount_ml is None:
        score.field_correct += 1
    elif p.amount_ml is not None and e.amount_ml is not None and abs(p.amount_ml - e.amount_ml) <= 1.0:
        score.field_correct += 1
    else:
        score.errors.append(f"pumping.amount_ml: got {p.amount_ml}, expected {e.amount_ml}")

    if e.duration_min is not None:
        score.field_total += 1
        if p.duration_min == e.duration_min:
            score.field_correct += 1
        else:
            score.errors.append(f"pumping.duration_min: got {p.duration_min}, expected {e.duration_min}")


def _match_events(preds, expected, get_time, compare_fn, event_type: str, score: CaseScore):
    matched_expected_indices = set()

    for p in preds:
        p_time = get_time(p)
        match_idx = None
        for idx, e in enumerate(expected):
            if idx not in matched_expected_indices and get_time(e) == p_time:
                match_idx = idx
                break

        if match_idx is not None:
            matched_expected_indices.add(match_idx)
            score.tp += 1
            compare_fn(p, expected[match_idx], score)
        else:
            score.fp += 1
            score.errors.append(f"{event_type}: unexpected prediction at {p_time!r}")

    for idx, e in enumerate(expected):
        if idx not in matched_expected_indices:
            score.fn += 1
            score.errors.append(f"{event_type}: missing expected event at {get_time(e)!r}")


def score_case(pred: ExtractionResult, case: GoldenCase) -> CaseScore:
    score = CaseScore()

    # 1. Feedings (match on time_24h)
    _match_events(
        pred.feedings,
        case.expected.feedings,
        lambda ev: ev.time_24h,
        _compare_feedings,
        "feedings",
        score,
    )

    # 2. Sleeps (match on start_24h)
    _match_events(
        pred.sleeps,
        case.expected.sleeps,
        lambda ev: ev.start_24h,
        _compare_sleeps,
        "sleeps",
        score,
    )

    # 3. Diapers (match on time_24h)
    _match_events(
        pred.diapers,
        case.expected.diapers,
        lambda ev: ev.time_24h,
        _compare_diapers,
        "diapers",
        score,
    )

    # 4. Pumping (match on time_24h)
    _match_events(
        pred.pumping,
        case.expected.pumping,
        lambda ev: ev.time_24h,
        _compare_pumping,
        "pumping",
        score,
    )

    # 4. Clarification
    has_clarify = pred.clarification_needed is not None
    score.clarify_ok = (has_clarify == case.should_clarify)
    if not score.clarify_ok:
        score.errors.append(
            f"clarification: got clarification_needed={pred.clarification_needed!r}, expected should_clarify={case.should_clarify}"
        )

    return score


def no_invented_amounts(note: str, pred: ExtractionResult) -> bool:
    numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", note)]
    for f in pred.feedings:
        if f.amount is not None:
            if not any(abs(f.amount - n) < 1e-4 for n in numbers):
                return False
    return True


def pumping_not_feeding(note: str, pred: ExtractionResult) -> bool:
    note_lower = note.lower()
    keywords = ["fed", "feed", "bottle", "nurs", "breast"]
    if "pump" in note_lower and not any(kw in note_lower for kw in keywords):
        return len(pred.feedings) == 0
    return True


def valid_times(note: str, pred: ExtractionResult) -> bool:
    times = []
    for f in pred.feedings:
        if f.time_24h is not None:
            times.append(f.time_24h)
    for d in pred.diapers:
        if d.time_24h is not None:
            times.append(d.time_24h)
    for s in pred.sleeps:
        if s.start_24h is not None:
            times.append(s.start_24h)
        if s.end_24h is not None:
            times.append(s.end_24h)
    for p in pred.pumping:
        if p.time_24h is not None:
            times.append(p.time_24h)
    return all(bool(TIME_RE.match(t)) for t in times)


ASSERTIONS: dict[str, Callable[[str, ExtractionResult], bool]] = {
    "no_invented_amounts": no_invented_amounts,
    "pumping_not_feeding": pumping_not_feeding,
    "valid_times": valid_times,
}

