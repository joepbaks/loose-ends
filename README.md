# Loose Ends

**Every promise a company made by mail, and what became of it. Judged against the whole archive, in one context.**

Loose Ends reads a year of company mail and answers a question nobody typed: what did people
commit to, and was it ever done? It was built for The Contextmaxxing Competition on SubQ Savant,
and tested on 8,695 messages of the public Enron corpus: 2.66M tokens in a single request.

#BuiltWithSavant

## The finding

We tried three ways to do this on the same archive, with 60 planted test cases as the answer key.

| | Savant alone | Short windows + search | Short windows find, Savant judges |
| --- | --- | --- | --- |
| Planted promises found | 30 of 60 | 45 of 60 | 58 of 60 |
| Kept promises recognised as kept | 9 of 14 | 3 of 21 | 23 of 29 |
| Broken promises recognised, where the archive shows it | 10 of 14 | 6 of 18 | 12 of 23 |
| Kept promises wrongly called broken | 0 | 0 | 0 |
| Right from start to finish | 20 of 60 | 15 of 60 | 41 of 60 |

On the 45 planted promises that both the search pipeline and Savant judged, search got 15
right and the whole archive got 29 right. Same promises, same model: the only difference is
what it could read.

Three things came out of it.

1. **Asking a 4M-token model to do everything is not the answer.** At 835K tokens Savant alone
   found 19 of 20 planted promises. At 2.66M it found half. Listing hundreds of items out of a
   huge context is not what long context is good at.
2. **Judging is where long context is essential.** Whether a promise was kept is answered by a
   message weeks later that rarely repeats its words. "I'll send you the curtailment schedule"
   is answered by "the table you needed is attached". Search retrieves by similarity, so it
   misses exactly these. With the whole archive in context, Savant recognised 79% of kept
   promises. The same model with search results recognised 14%.
3. **So: detect locally, judge globally.** Short windows find the promises. Savant then judges
   each one against the entire archive, sent once as a cached prefix.

It is not free. Judging 587 promises took 63 requests and 167 million input tokens, 97% of them
from cache: $2.45 and about two and a half hours, against $0.93 for the search pipeline. The full
table is in [RESULTS.md](RESULTS.md).

## How Savant is used

| Step | Model call | Context |
| --- | --- | --- |
| `pack` | none | Cleans and deduplicates the mail, strips quoted history, writes one chronological corpus. |
| `baseline` (map stage) | Savant, 100K windows | Finds promises. This is the detection step of the final pipeline. |
| `judge` | **Savant, whole archive** | 2.66M tokens as a fixed prefix, then ten promises per question. Decides kept, broken or unclear, with message ids and quotes. |
| `check` | none | Every cited message must exist and every quote must stand in it word for word. |
| `viewer` | none | One HTML page: the list, and one click to the mail behind each item. |

The archive is append-only and chronological, so the prefix never changes and stays in cache.
After the first request 99.96% of each prompt was read from cache: a question over
2.66M tokens cost about 3 cents and typically started answering in 10 to 25 seconds, against 27 cents
and 60 to 85 seconds uncached. The cache lasted about one hour from creation.

The comparison is a controlled one. `baseline` and `judge` see the same list of promises and
run on the same model. The only difference is what the model can read when it decides: twenty
search hits, or everything.

## Measuring it

The Enron corpus has no answer key for promises, so we planted one: 60 short threads between
fictional employees (`data/plants.json`), mixed into the real mail at seeded dates.

- 30 are kept. The follow-up deliberately avoids the wording of the promise.
- 24 are broken, shown by a chaser, a complaint, or someone doing the job themselves.
- 6 are silent: nothing follows. The right answer there is "unclear".

## Where it falls short

- Broken promises are judged cautiously. Savant often says "unclear" where a chaser exists.
- Evidence quotes were word-for-word in 82% of cases, and one cited message did not exist.
  `check` flags these, and the viewer marks unverified quotes.
- Long answers get cut off. One month of the Savant-alone run hit the output cap and was lost.
  `judge` now keeps whatever arrived and picks up the rest on the next run.
- All numbers come from one archive and one run per method. Planted cases are cleaner than
  real mail. Treat the gap as a direction, not a constant.

## Run it

```bash
pip install -r requirements.txt
bash scripts/download_enron.sh
export SUBQ_API_KEY=...

python -m loose_ends.pack --maildir data/maildir --out build/full \
    --custodians lay-k,skilling-j,kitchen-l,lavorato-j,haedicke-m \
    --start 2001-01-01 --end 2001-12-31 --chars-per-token 3.7
python -m loose_ends.baseline --build build/full --chars-per-token 3.7
python -m loose_ends.judge --build build/full --candidates build/full/commitments_baseline.json
python -m loose_ends.check --build build/full --result build/full/commitments_hybrid.json
python -m loose_ends.report --build build/full
python -m loose_ends.viewer --build build/full
```

Tests run without an API key: `python tests/test_pipeline.py`

## Data and responsible use

- The Enron mail corpus is a public record, released during the federal investigation and
  maintained by CMU. It contains real people.
- Model output about a real person is a lead, never a finding. Every item carries message ids
  and quotes so a human can check it, and the viewer shows the cited mail next to every verdict.
- The planted threads use invented names and are listed in full in `data/plants.json`.
- Savant is a US-hosted API. Do not send private company mail to it without the right to.
