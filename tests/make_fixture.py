"""Write a small fake maildir in the Enron file layout, for tests only."""
import os
import random
import sys
from datetime import datetime, timedelta

PEOPLE = ["alma.reyes", "bo.lindqvist", "carys.doyle", "dev.patel", "elin.strand", "farid.haddad"]
TOPICS = ["gas nominations", "the Houston storage report", "pipeline maintenance window",
          "counterparty credit limits", "the weekly position report", "transport invoices",
          "the trading floor move", "power scheduling for the west desk"]
LINES = ["Numbers for {t} are in line with last week.", "Can we meet tomorrow about {t}?",
         "Thanks, that covers what I needed on {t}.", "Forwarding the latest on {t} for your files.",
         "No change on {t} since Monday.", "Please review the notes on {t} when you have a minute."]


def write(root, cust, folder, n, when, sender, to, subject, body):
    d = os.path.join(root, cust, folder)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, f"{n}."), "w", encoding="utf-8") as fh:
        fh.write(f"Message-ID: <{n}.{cust}@fixture>\nDate: {when:%a, %d %b %Y %H:%M:%S} -0000\n"
                 f"From: {sender}@enron.com\nTo: {to}@enron.com\nSubject: {subject}\n"
                 f"Mime-Version: 1.0\nContent-Type: text/plain; charset=us-ascii\n\n{body}\n")


def main(root, count=400, seed=3):
    rng = random.Random(seed)
    start = datetime(2000, 6, 1, 9, 0)
    n = 0
    for i in range(count):
        when = start + timedelta(days=rng.randint(0, 560), hours=rng.randint(0, 8), minutes=rng.randint(0, 59))
        a, b = rng.sample(PEOPLE, 2)
        t = rng.choice(TOPICS)
        body = " ".join(rng.choice(LINES).format(t=t) for _ in range(rng.randint(2, 6)))
        if i % 9 == 0:
            body += "\n\n-----Original Message-----\nFrom: someone\nSent: Monday\nI'll send you the QUOTED-PROMISE file tomorrow."
        n += 1
        write(root, a.replace(".", "-"), "sent_items", n, when, a, b, f"Re: {t}", body)
        if i % 5 == 0:   # the same message again in the recipient's inbox
            n += 1
            write(root, b.replace(".", "-"), "inbox", n, when, a, b, f"Re: {t}", body)
    n += 1
    write(root, "alma-reyes", "inbox", n, start, "enron.announcements", "alma.reyes", "Announcement", "All hands on Friday at ten in the lobby.")
    n += 1
    write(root, "alma-reyes", "inbox", n, datetime(1979, 12, 31), "bo.lindqvist", "alma.reyes", "old", "This one has a broken date and must be dropped.")
    return n


if __name__ == "__main__":
    print(main(sys.argv[1]))
