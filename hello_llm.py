import sys
import time
from dotenv import load_dotenv
from google import genai

load_dotenv()
client = genai.Client()

MODEL = "gemini-flash-latest"

PROMPT = """You are a newborn-care log assistant. Turn this messy note into a
clean summary with times, amounts, and anything unusual.
Note: fed like 3oz around 2ish, maybe 2:15? Split up a bit. Wet diaper + poop
at 3. Slept from 3:30 til 5 then fussy, gave pacifier. nanny says she fed 60ml
at 6:10"""

PRICES = {
    "gemini-flash-latest": {"input": 0.75, "output": 3.75},
    "gemini-pro-latest": {"input": 2, "output": 4},
}
def run(model):
    counted = client.models.count_tokens(model=MODEL, contents=PROMPT).total_tokens

    start = time.perf_counter()
    ttft = None # seconds until the first text arrives
    usage = None # the latest usage_metadata seen
    parts = []  #pieces of the reply

    for chunk in client.models.generate_content_stream(model=model, contents=PROMPT):
        if chunk.text:
            # If ttft is None, set ttft = time.perf_counter() - start
            if ttft is None:
                ttft = time.perf_counter() - start
            # Append the text to parts
            parts.append(chunk.text)
            print(chunk.text, end="", flush=True) # watch it stream live
        if chunk.usage_metadata:
            usage = chunk.usage_metadata
            pass

    total = time.perf_counter() - start

    print(f"Calling {MODEL}...")

    n_in = usage.prompt_token_count or 0
    n_out = usage.candidates_token_count or 0
    n_think = usage.thoughts_token_count or 0
    decode = total - ttft
    tok_per_s = round(n_out / decode, 1) if decode > 0 else None

    # print(f"\n\ncounted_in={counted} in={n_in} out={n_out} think={n_think}")
    # print(f"ttft={ttft:.2f}s total={total:.2f}s tok/s={tok_per_s}")

    price = PRICES[MODEL]
    cost = (n_in * price["input"] + (n_out + n_think) * price["output"]) / 1_000_000

    return {
        "counted_in" : counted,
        "in": n_in,
        "out": n_out,
        "think": n_think,
        "ttft_s": round(ttft or 0.0, 2),
        "total_s": round(total, 2),
        "tok_per_s": tok_per_s,
        "cost_usd": round(cost, 6),
        "reply": "".join(parts),
    }
    
if __name__ == "__main__":
    for model in sys.argv[1:] or list(PRICES):
        result = run(model)
        print(f"\n=== {model} ===\n{result.pop('reply')}\n")
        for k, v in result.items():
            print(f"{k:>11}: {v}")
