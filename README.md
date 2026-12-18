# Competitive intelligence agent

It reads a company's official results PDFs and recent headlines, then makes one Claude call to write a short competitor brief (Markdown and HTML). Plain code, not the model, checks every fact against the page it cites.

## Results

Six real briefs, made on 2026-12-17 with `claude-opus-5-5`: Hermès, LVMH, Kering, Richemont, L'Oréal and Estée Lauder.

| Measure | Result |
| --- | --- |
| Key facts found, from a list of 10 per company written before any brief | 45 of 60 (75%) |
| Document facts fully correct, checked one by one against the source page | 145 of 154 (94%) |
| Facts that passed the code check | 182 of 205 (89%) |
| Cost per brief, as reported by Claude Code | $0.35 on average ($0.21 to $0.85) |
| Time per brief | 60 seconds on average (48 to 71) |

| Company | Key facts found | Document facts fully correct |
| --- | --- | --- |
| Kering | 9 of 10 | 23 of 23 |
| Hermès | 8 of 10 | 24 of 25 |
| LVMH | 8 of 10 | 27 of 28 |
| L'Oréal | 8 of 10 | 18 of 22 |
| Richemont | 7 of 10 | 29 of 31 |
| Estée Lauder | 5 of 10 | 24 of 25 |

**What went wrong**
- The 9 facts not graded correct: 4 had a wrong or blank period label, 3 could mislead a reader, and 2 could not be settled from the page. None had a wrong number. Every grade is in [eval/audit](eval/audit/2026-12-17-facts.md).
- It does worst on long documents. The Estée Lauder brief left out total sales and net earnings.
- All 7 LVMH headlines were removed because Claude gave the wrong source id, so that brief has no news.
- The code check is strict and also removes some true facts.

**Who checked it:** Claude wrote the key facts and a separate Claude reviewer, not shown the scores, graded the facts. No person has checked either yet, so treat the scores as provisional. Six companies is a small test, run once.

## How the check works

Claude must return each fact with a quote copied from one page. Code then confirms that:
- the quote is really on that page (spaces and line breaks may differ, but two separate numbers are never joined);
- every number written with digits in the claim (and the number words two to twelve) is in the quote, with the same unit, currency and direction (up or down). A fall in a %, bp or pt figure needs a minus sign or a down word in the quote. A unit or currency the quote leaves out is taken only from a heading such as "in millions of euros" or "€m", or from the page if it names only one;
- any quarter (Q1 to Q4, "third quarter", "3Q26") or year named appears on the page or in the document title or date;
- numbers in the judgments come only from the facts they cite.

A fact that fails is removed and listed, with the reason, under "Unverified, removed". Example: the quote says "revenue of EUR 12.3 billion, up 6%" and the claim says "EUR 12.3 million" or "fell 6%". Code removes the fact.

## Limits

- The check proves the quote and numbers are real, not that the sentence describes them correctly. Read the quote.
- Judgments are the model's opinion. Their numbers are checked, but their direction words (rose, fell) are not.
- The check does not prove a period belongs to its number. The document title and date count as stating a period (a Q3 report's nine-month figure labelled "Q3 2026" passes), and month names are never checked.
- Up and down words are a fixed list of common ones (rose, fell, grew, declined, plunged, surged, and similar). Rarer wording is not recognised, and then no direction is checked.
- Number words above twelve, and words such as "doubled" or "a third", are not checked.
- A claim can leave out a table's unit: "5,182" passes when the table is in millions.
- In a table row with space-grouped numbers, "26 391" counts as 26,391 and also as 26 and 391, and "417 403" counts as 417,403 and also as 417 and 403. A claim using either reading passes.
- Headlines are not confirmed. Only the feed is read, never the article.
- Long documents are read in part. The brief lists the pages it skipped.
- Scanned PDFs have no text to read.
- A new brief replaces an old one only if at least 5 document facts pass the check; otherwise nothing is saved and the old brief stays.
- The answer keys in `eval/keys/` were written by Claude (the coordinator in this build) from the companies' documents before any brief was run. No person has checked them yet, so treat scores as provisional.
- Documents are added by hand in `brands.json`.
- Cost is the figure Claude Code reports. On a subscription it is an estimate, not a bill.

## Run it

You need Python 3 and [Claude Code](https://claude.com/claude-code), signed in; no API key is needed.

```
git clone https://github.com/sanyare/competitive-intel-agent.git && cd competitive-intel-agent
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Sign in once: run `claude`, then type `/login`.

```
.venv/bin/python -m ci brief hermes --dry-run   # download and show what would be sent, no Claude call
.venv/bin/python -m ci brief hermes             # make the brief in output/hermes/
.venv/bin/python -m ci brief --all
.venv/bin/python -m ci watch hermes             # what changed since the last check, no Claude call
.venv/bin/python -m ci compare hermes lvmh     # side by side, from saved briefs
.venv/bin/python -m ci eval hermes              # score against eval/keys/hermes.json
```

Tests: `.venv/bin/python -m unittest discover -s tests -v`

### Add your own company

Add an entry to `brands.json` (copy the `hermes` one: name, group, a news `query`, and at least one official results PDF under `documents`), then run `.venv/bin/python -m ci brief <your-id>`. The checker keeps a quote or number only if it finds it in that PDF.

## Credits

Ideas were adapted from these projects. The code and prompts here are our own.
- [startup-skill, `startup-competitors`](https://github.com/ferdinandobons/startup-skill) by Ferdinando Bons (MIT): honesty labels, a verification step, battle-card shape, stating gaps.
- [porter-strategy-skills, `profile-competitor`](https://github.com/gnurio/porter-strategy-skills) by George Nurijanian (CC BY 4.0): Porter's four parts, then likely moves and vulnerabilities. The idea was changed for this project. Licence: https://creativecommons.org/licenses/by/4.0/
- [competitive-intelligence-multi-agent](https://github.com/bcefghj/competitive-intelligence-multi-agent) by bcefghj (MIT): comparing content hashes to spot changes, and a quality gate.

Headlines come from the Google News feed.
