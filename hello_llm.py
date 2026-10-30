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

print(f"Calling {MODEL}...")

resp = client.models.generate_content(model=MODEL, contents=PROMPT)
print(resp.text)
print(resp.usage_metadata)