"""Prompts. The corpus is always the same prefix, the task always comes after it,
so every request after the first one reads the corpus from cache."""

SYSTEM = (
    "You are an auditor reading a company's complete mail archive. Every message is wrapped in "
    "<msg id=... date=... from=... to=... subject=...> tags and the archive is in chronological "
    "order. You only state what the archive supports, and you cite message ids for every claim."
)

CORPUS_OPEN = "Here is the complete archive.\n\n<archive>\n"
CORPUS_CLOSE = "\n</archive>"

EXTRACT = """[WINDOW {start}..{end}]
Task: find loose ends.

1. List every commitment made in a message dated from {start} to {end} inclusive. A commitment
   is a person promising, in their own words, to do or deliver something specific for someone
   else ("I'll send you", "you'll have it by", "leave it with me"). Skip pleasantries, skip
   vague intentions, skip meeting acceptances.
2. For each commitment, read the rest of the {scope} and decide what happened to it:
   - "kept": a later message shows it was done. The later message may use completely different
     words, a different subject line, or come from another person acting on their behalf.
   - "broken": a later message shows it was not done (a chaser, a complaint, someone doing it
     themselves), or the due date passed and nothing in the {scope} shows it was done.
   - "unclear": you cannot tell.

Answer with a JSON array and nothing else. One object per commitment:
{{"promise_msg": "M000123", "who": "sender address", "to_whom": "recipient address",
  "what": "one sentence", "quote": "exact words from the promise, at most 25 words",
  "due": "date or phrase, or null", "status": "kept|broken|unclear",
  "evidence_msgs": ["M000456"], "evidence_quote": "exact words from the evidence, or null",
  "reason": "one sentence"}}
If there are no commitments in this period, answer []."""

RECHECK = """A commitment was made in message {promise_msg} on {date}:
who: {who}
what: {what}
quote: "{quote}"

Below are the messages a search engine found for it, all dated after the commitment.
Decide whether it was kept, broken, or unclear, using only these messages.

<search_results>
{results}
</search_results>

Answer with one JSON object and nothing else:
{{"status": "kept|broken|unclear", "evidence_msgs": ["M000456"],
  "evidence_quote": "exact words, or null", "reason": "one sentence"}}"""

TIMELINE = """Task: who knew what, and when.

Topic: {topic}

Reconstruct from the archive how knowledge of this topic spread. For each person, give the
first message that shows they knew, what exactly they knew at that point, and who told them.
Then list anything that was said about this topic to one audience and contradicted to another.

Answer with a JSON object and nothing else:
{{"timeline": [{{"date": "YYYY-MM-DD", "person": "address", "learned": "one sentence",
   "from_whom": "address or null", "msg": "M000123", "quote": "exact words, at most 25 words"}}],
  "contradictions": [{{"claim_msg": "M000123", "claim_quote": "...", "counter_msg": "M000456",
   "counter_quote": "...", "why": "one sentence"}}]}}"""
