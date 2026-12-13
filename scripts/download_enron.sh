#!/usr/bin/env bash
# Downloads the public Enron mail corpus (CMU, 7 May 2015 version) into data/maildir.
# If the link has moved, the current one is on https://www.cs.cmu.edu/~enron/
set -euo pipefail
mkdir -p data && cd data
curl -L -C - -o enron_mail.tar.gz "https://www.cs.cmu.edu/~enron/enron_mail_20150507.tar.gz"
tar -xzf enron_mail.tar.gz
ls maildir | wc -l
