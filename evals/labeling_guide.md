# Labeling guide: SwaddleShift extraction
## Rules for ambiguous cases
  
- Times: time_24h = best clock time given now. If AM vs PM can't be decided from context → null + should_clarify: true.
- Relative times ("20 mins ago", "around 2ish"): resolve from now.
- Amounts: copy as written with the unit (amount + unit). Never convert.
- Not events (produce NO event): "no poop since…", plans ("will feed at 3").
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

- one nursing session = one feeding. "nursed L ~15 min, then R 10 min" -> ONE feeding: method breast, time = start of the session, duration_min = total(25), notes = "L 15, R 10".
- Pumping produces a pumping event, never a feeding. Record duration_min, left_amount, right_amount, total_amount, and unit exactly as written (if left and right are given without total, total = left + right). Vague pumping ("pumped a bit") → pumping event with amounts/duration null and should_clarify: false.
- Ongoing sleep with unknown start ("she's still asleep") → NO sleep event + should_clarify: true (ask when she fell asleep). If the start is known but the end isn't ("down at 1:30, still asleep") → sleep with end_24h: null, no clarification.
- Plans are not events ("will feed her at 3") → no event.
- Vague counts ("maybe 3 or 4 diapers", "lots of wet ones") → NO events + should_clarify: true. Never pick a number.

### When to set should_clarify: true
Only when a missing or ambiguous detail would change an event's existence, count, or time:
- the event count is vague
- an ongoing event has no start
- a time can't be decided under the Times rule above

### When NOT to ask (should_clarify: false)
- the event is clear but the amount or method is missing ("after the bottle", "fed, not sure how much", "fed at 6") → log it with amount: null / method: "unknown"
- a minor event has only a vague time ("two wet diapers overnight", "after feeding") → log it with time_24h: null 
- the time is already decided by the Times rule