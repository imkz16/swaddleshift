# Labeling guide: SwaddleShift extraction
## Rules for ambiguous cases
  
- Times: time_24h = best clock time given now. If AM vs PM can't be decided from context → null + should_clarify: true.
- Relative times ("20 mins ago", "around 2ish"): resolve from now.
- Amounts: copy as written with the unit (amount + unit). Never convert.
- Not events (produce NO event): pumping, "no poop since…", plans ("will feed at 3").
- Vague counts ("lots of wet ones (4?)"): no events + should_clarify: true.
- Not scored (label sensibly, Day 7 won't compare): time_text, notes, confidence, the clarification's wording.

  
## What code will score exactly
- number of events per type
- time_24h per event; sleep start/end
- method, kind, amount_ml (±1 ml), duration_min
- should_clarify (true/false)

  
## Plausible wrong outputs to watch for
- 02:00 instead of 14:00 (AM/PM)
- pumping logged as a feeding
- second of two feedings dropped
- 3 oz labeled as 3 ml
- sleep start/end swapped

  
## Rules added while labeling