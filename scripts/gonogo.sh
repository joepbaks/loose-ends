#!/usr/bin/env bash
# Go/no-go: about 1M tokens, the 20 planted cases, one result file and one report.
# Needs SUBQ_API_KEY in the environment. Expect a wait of tens of seconds per request.
set -euo pipefail
BOXES="${BOXES:-kean-s,dasovich-j,skilling-j,lay-k,delainey-d,kitchen-l,lavorato-j,haedicke-m,kaminski-v,buy-r,whalley-g}"
python -m loose_ends.pack --maildir data/maildir --out build/gonogo --custodians "$BOXES" \
  --start "${START:-2001-01-01}" --end "${END:-2001-12-31}" --budget-tokens "${BUDGET:-1000000}"
python -m loose_ends.extract commitments --build build/gonogo --window half
python -m loose_ends.check --build build/gonogo --result build/gonogo/commitments_savant.json
