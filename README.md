# Energy Tender Radar

[![tests](https://github.com/ikergilg/energy-tender-radar/actions/workflows/tests.yml/badge.svg)](https://github.com/ikergilg/energy-tender-radar/actions/workflows/tests.yml)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

**Which public energy tenders in the EU are worth a bid for my company?**

The radar downloads every open energy tender from two sources: TED, the EU's
official tender journal, and PLACSP, Spain's public procurement platform, for
the Spanish tenders that are too small to reach TED. An LLM reads each one and
extracts two facts. Plain code then
gives each tender a score from 0 to 100 for a company profile, with one reason
per point.

For Spanish tenders the radar goes one step further: it [reads the tender
specification](#reading-the-specification). It says what solvency is asked,
whether a contractor classification is required and whether a site visit is
mandatory, and shows the sentence from the document and its page next to it.

**Live demo:** https://ikergilg.github.io/energy-tender-radar/ (updated daily)
· [Versión en español](README.es.md)

![The radar for a solar EPC profile: each dot is a tender, and the closer to the centre, the better the fit](docs/img/dashboard-en.jpg)

## The idea: the LLM extracts, the code decides

Asking a language model "is this tender good, from 1 to 5?" gives a number
that nobody can check. This project splits the job in two:

1. **The LLM extracts facts from closed lists.** Which technology is it (11
   values) and what is being bought (6 values). A fact is right or wrong, so
   it can be measured.
2. **Code computes the score.** A pure function adds fixed points per
   criterion. Every point has a visible reason and a test.

Changing the company profile re-ranks every tender without calling the LLM
again.

```mermaid
flowchart LR
    TED[TED API<br/>EU, above thresholds] --> CLEAN[Clean<br/>quality check<br/>amounts in EUR]
    PLACSP[PLACSP open data<br/>Spain, below thresholds] --> CLEAN
    CLEAN --> DB[(SQLite)]
    DB --> LLM[LLM extracts<br/>technology + scope]
    LLM --> DB
    PLACSP -. link to the document .-> PDF[Specification PDF]
    PDF --> READ[LLM reads the<br/>solvency paragraphs]
    READ --> CHECK[Code checks every<br/>quote against the PDF]
    CHECK --> DB
    DB --> SCORE[Score 0-100<br/>per company profile]
    SCORE --> WEB[Dashboard<br/>local or static site]
    SCORE --> CSV[CSV for Power BI]
```

## Quick start

With Python 3.11 or later:

    pip install -e .
    radar demo       # dashboard at http://localhost:8501, with bundled demo data

With Docker, without installing Python:

    docker compose up

`radar demo` needs no API key and downloads nothing: the package includes real
tenders that are already extracted. To work with your own data:

    radar run        # download, clean, store, read specifications and extract facts with the LLM
    radar serve      # dashboard with your data
    radar export     # CSV for Power BI, with the score of one profile

Every command accepts `--help`.

The first `radar run` reads the last 30 days of PLACSP: about 170 files and
roughly 2 GB. The time depends on the server: about 10 minutes on a fast day
and more than an hour on a slow one. The radar downloads four files at once and
stops after 90 minutes with what it has. After that it only reads what is new,
about 100 MB per working day. `radar run --placsp-days 0` skips PLACSP.

### Configuration

- **LLM key.** Create a `.env` file with `GROQ_API_KEY=...`. Without a key the
  pipeline still downloads and stores tenders; it only skips the extraction.
- **Model.** `GROQ_MODEL` in `.env`. Default: `openai/gpt-oss-120b`.
- **Data folder.** The database, data and logs go to the folder where you run
  the command. Set `RADAR_HOME` to choose another one.

## Profiles and score

A profile says what a company looks for: countries, technologies, type of
work and contract size. Three example profiles live in
`radar/scoring/bundled_profiles/`. To add your own, put a `.toml` file in the
`profiles/` folder of your data folder.

| Criterion | Points |
| --- | --- |
| Technology is one of the profile's | 35 |
| Type of work is one of the profile's | 25 |
| Home country (secondary country: 10) | 20 |
| Amount inside the profile's range (unknown amount: 7) | 15 |
| Amount far outside the range: under half the minimum or over twice the maximum | -20 |
| Enough days left to prepare a bid | 5 |

70 or more is a **fit**. From 40 to 69 it needs a **review**. A tender far
outside the range can never be a fit: without the amount the most it adds is
85, and it loses 20. A tender is
discarded, with its reason, when the deadline has passed, the country is
outside the profile, or the type of work is one the company does not do.

The weights are a first proposal, not a measured truth. They live in one place
(`radar/scoring/score.py`) so they are easy to change and test.

### Your own profile, in the browser

The demo does not stop at the three examples. Press **Create my profile**,
choose your countries, technologies, types of work and contract size, and the
page ranks every tender for your company.

- The score is computed in your browser. No server, no LLM call, no key.
- The profile is stored only in your browser. It is not sent anywhere.
- You can copy a link that carries the profile, download it as a `.toml` file
  for your own installation, and export the filtered list as CSV.

This works because of the split above: the LLM reads each tender once, for
everybody, and the score is cheap arithmetic that can be repeated for any
company. The page repeats the scoring code in JavaScript, and a test runs both
versions on more than 4,000 cases per profile and fails if one result differs.

Limits: the facts come from the LLM, so a wrong fact gives a wrong score to
everybody. The LLM reads the tenders of the example profiles' countries first,
so other countries can show tenders as "pending". The lists are closed: a
company outside these 11 technologies cannot describe itself well.

## Reading the specification

The labels say what a tender is about. What decides whether a company can bid
is in the tender specification (the *pliego*): 30 to 80 pages of PDF. For
PLACSP tenders, the tender sheet shows two more things.

**Tender conditions, with no LLM.** With every notice, PLACSP publishes the
data the authority typed into the form: award criteria and their weights,
solvency, guarantees, duration, lots and the links to the documents. The radar
stores them as they are. They are named fields: there is nothing to interpret.

**What the specification says, read by an LLM and checked by code.** Every day
the radar downloads a few administrative specifications. Many of them are a
general template and leave the figures of the contract in an annex ("Anexo I",
"cuadro de características"). When the tender publishes that annex, the radar
reads it too. An LLM looks for six things: the annual turnover required, the
similar work required, whether the document says that no solvency is required,
the contractor classification, the site visit and other concrete requirements
(an insurance policy, an ISO standard, an installer registration).

![Sheet of a real tender: the turnover required, the classification and the installer registration, each fact with its sentence, its page and the link to the document](docs/img/pliego-en.jpg)

The rule is the same as in the rest of the project, applied to a long text:
the LLM proposes and the code checks.

1. Code picks the paragraphs on solvency, classification and site visit. The
   LLM does not see the rest of the document: a whole specification does not
   fit in the free tier.
2. The LLM returns each fact with the sentence from the document that says it.
3. Code looks for that sentence in the PDF. A fact is stored only if the
   sentence is in the document, is about that fact and has the figure written
   in it. Everything else is dropped and counted.
4. The sheet shows the fact with the sentence as written in the document, its
   page and a link to the PDF. Checking it takes a minute.

Code also drops what looks like a fact and is not one:

- **A form with no answer.** "The visit is mandatory: NO YES" does not say
  which box is ticked. "Insurance for a minimum of ______ €" is an option of
  the template that the authority did not fill in.
- **A general sentence of the law.** "The licence that may be required, if
  any" applies to every contract and says nothing about this one.
- **"No solvency required" in a large contract.** The law allows it only below
  80,000 € of estimated value for works (Spanish Act 9/2017, art. 159.6,
  consolidated text in the BOE). Above that, the sentence belongs to the template.

The LLM does no arithmetic. If the document asks for "one and a half times the
estimated value", code does the multiplication with the official amount, and
the sheet marks it with "≈".

A made-up fact does not reach the page: at worst, a fact is missing.

### Test with real documents

On 3 December 2026 the radar read the specifications of the five open PLACSP
energy tenders that best fitted the example profiles. Then every fact was
checked by hand against its sentence and its document.

| | First reading | With today's rules |
|---|---|---|
| Facts shown | 12 | 9 |
| Correct | 7 | 8 |
| Could not be confirmed | 1 | 1 |
| Wrong | 2 | 0 |
| Filler (general sentences) | 2 | 0 |
| Documents with at least one fact | 4 of 5 | 5 of 5 |
| Facts the LLM gave and code dropped | 4 | 10 |

What the first reading showed, and what changed:

- One wrong fact was a "mandatory" site visit read from a checkbox form. That
  quote is no longer accepted.
- The other was a "commitment to assign means". In the document, the next
  sentence said that none are set. That sentence no longer counts.
- The filler was general sentences of the law. Now "other requirement" must
  name something concrete.
- Two specifications left the figures in a separate annex. The annex is now
  read: the turnover and the installer registrations in the image come from it.
- The specification of a 78,000 € photovoltaic installation said "No solvency
  is required". The radar could not say so. Now it does, with its sentence.

The fact that could not be confirmed is an ISO 14001 standard. The sentence is
in the document, but it sits in a list of options, and the text of the PDF
does not say whether it is ticked.

This test is small and its limits are clear: five documents from a single day,
checked by the author of the program, not by a procurement expert. It does not
measure missing facts. It is not an exam like the ones in the next section.

Limits of the reading:

- **PLACSP, Catalonia and the Basque Country only.** TED does not publish the
  document with the notice. Tenders from regional platforms keep the document
  on the regional server. The radar downloads from the Catalan and Basque ones,
  and at the hours that the Catalan one asks for. The Madrid one forbids
  automatic downloads in its `robots.txt`, so the radar does not read it and
  the sheet says so. Other regions are not read yet.
- **A few documents a day.** On the free tier the radar reads 5 per run: those
  of the tenders that fit an example profile, starting with the one that closes
  first. The sheet says when a document has not been read yet.
- **A requirement tied to the average yearly value is not turned into euros.**
  The notice publishes the value of the whole contract, not of one year.
- **A fact can be missing.** The check drops what is doubtful, and a
  requirement written in a section without the words the code looks for is not
  found. Nobody has measured yet how many are missing.
- **The LLM does not always answer the same.** With the same document, one
  reading gave the amount of similar work and another did not. What is shown
  always passes the same check.
- **A box ticked with a drawing cannot be seen.** The text of a PDF does not
  carry the mark. Code drops the forms it recognises, but not all of them.
- **The annex is recognised by its name.** If the document with the figures
  has another name, it is not read. Of 38 tenders with a specification, 3 had
  an annex with a recognisable name.
- **The quote proves that the sentence is in the document, not that the LLM
  understood it.** That is why the sentence is always next to the fact.
- **Scanned documents cannot be read.** The sheet says so.
- **One reading per tender.** In a tender with lots, solvency can change from
  lot to lot.
- **The form is not the specification.** The official conditions are what the
  authority typed into the notice. The binding document is the specification.
  In the test, one notice described the solvency and its specification said
  that none is required.

## Evaluation

How often is the LLM right? The radar is measured against reference labels.
Next to it go two rules with no LLM. One only looks at the CPV code. The other
searches for words in the title and the description, in four languages. If
they were just as good, the LLM would be useless.

There are two exams, of 60 tenders each.

### Exam 2: tenders the prompt has never seen

Prompt v2 was tuned on the tenders of exam 1, so that number was optimistic.
Exam 2 uses 60 other tenders: 40 from TED and 20 from PLACSP, the Spanish
source. None of them was used to write the prompt.

| Measure | LLM, prompt v2 | CPV rule | Word rule |
| --- | --- | --- | --- |
| Technology correct | 97% (58 of 60) | 77% (44 of 60) | 86% (51 of 60) |
| Scope correct | 98% (59 of 60) | 84% (50 of 60) | 93% (55 of 60) |

The LLM, by data source:

| Source | Technology correct | Scope correct |
| --- | --- | --- |
| TED | 97% (39 of 40) | 97% (39 of 40) |
| PLACSP | 97% (19 of 20) | 100% (20 of 20) |

What exam 2 says:

- **The LLM beats a word search, but by less than it beats the CPV code.**
  The word rule is wrong on 12 of the 60 tenders; the LLM, on 3. The rule
  gets none right that the LLM gets wrong. The gap is smaller in the
  decisions: for the retailer and for the EPC, the word rule gives the same
  "fit" labels as the LLM. For the engineering firm it loses 3 of 12
  opportunities. Of the 12 mistakes, 4 are titles in Catalan: the rule was
  written in Spanish, French, Portuguese and Italian, and each new language
  needs its own word list. The LLM does not need one. The full story of this
  measurement is in `evaluation/LEEME.md` (in Spanish).
- **The facts hold on new tenders.** The LLM does not read PLACSP worse than
  TED, although PLACSP gives it little more than a title.
- **The "fit" label failed for the solar EPC, and the cause is the score, not
  the LLM.** The radar marked 5 tenders as a fit. The reference accepts 1.
  Three of the four false alarms are small solar jobs, from 37,000 to 78,000
  EUR, for a company that looks for 300,000 EUR or more. The contract size is
  worth 15 points of 100, so a tender far below the minimum still reaches
  "fit". TED never showed this, because its tenders are large.
- **The score was changed after the exam.** An amount far outside the range
  now takes 20 points away, so that tender is at most a "review". With the
  new rule, the four false alarms leave the "fit" list of the EPC. This is
  not a new measurement: the rule was written looking at these same cases.
- The LLM made three mistakes. Works of "renewable energy" in a sports centre
  came out as solar, and the CPV codes say air conditioning: this is the
  fourth false alarm. Bio-CNG for vehicles came out as fuel, and the
  definitions say gas. Supplies for works that a council does with its own
  staff came out as a build.

Limits of exam 2:

- It only uses tenders that the LLM had already read with prompt v2: 133 of
  about 330 open in the four countries. The daily job reads the newest first,
  so the sample leans to recent tenders.
- The reference labels come from a second model, the same assistant that
  wrote the prompt. It disagreed with the radar on 4 tenders, and changed its
  own answer on 1 of them after seeing the radar's.
- Only 1 tender is a real fit. "1 of 5" is the fact; a percentage of it means
  little.
- In the reference, a tender with an amount far outside the profile's range
  is not a fit. That rule is the labeller's, and nobody with tender
  experience has checked it.

### Exam 1: prompt v1 against prompt v2

The first exam ran twice on the same 60 TED tenders: with prompt v1, and with
prompt v2, which was written to fix the mistakes of v1.

| Measure | LLM, prompt v2 | LLM, prompt v1 | CPV rule |
| --- | --- | --- | --- |
| Technology correct | 96% (58 of 60) | 92% (55 of 60) | 74% (42 of 60) |
| Scope correct | 96% (58 of 60) | 93% (54 of 60) | 82% (46 of 60) |
| "Fit" for the solar EPC profile: precision | 100% (4 of 4) | 60% (3 of 5) | 25% (1 of 4) |
| "Fit" for the solar EPC profile: recall | 100% (4 of 4) | 75% (3 of 4) | 25% (1 of 4) |

**The v2 column of exam 1 is optimistic.** Prompt v2 was written after seeing
the mistakes of v1 on this same sample, and it was adjusted three times
against it. It shows that the known mistakes are fixed. Exam 2 is the number
to trust.

What exam 1 says:

- The LLM reads better than the CPV code. The gap is large for technology.
- **Where the LLM adds nothing, this is stated.** For the energy retailer
  profile, the CPV rule flags almost the same tenders: buying electricity or
  gas has a clear CPV code. For the EPC and the consultancy it does not.
- Measuring found real problems. With prompt v1, 2 of the 5 tenders marked as
  a fit for the EPC were false alarms.

What prompt v2 changed, after the v1 exam:

1. "Supply and installation" came out as equipment supply. The definition of
   `build` now says that a supply with installation is a build.
2. Oils and lubricants came out as fuel. They now go to `other`.
3. State support auctions for solar producers came out as a solar build. An
   EPC cannot bid there. There is a new scope value, `support`, and the three
   example profiles discard it.

In exam 1, v2 still makes three mistakes, and two are new: a mixed lot of
tyres and petroleum products comes out as fuel, fuel cards come out as
equipment supply, and a street lighting contract comes out as an electricity
purchase. Prompt v2 also asks for answers with temperature 0 and v1 did not,
so part of the gap between the two may come from there.

**In both exams** the reference labels come from a model, not from a person.
The tables measure agreement with that model, not the truth.

Method, samples and every label (in Spanish): [evaluation/LEEME.md](evaluation/LEEME.md).
Full tables: [exam 2](evaluation/examen2/resultados.md),
[exam 1 with v2](evaluation/resultados.md) and [exam 1 with v1](evaluation/v1/resultados.md).
A test fails if these numbers stop matching the files.

## Online demo

The radar is also published as a static site, with no server:

    radar site       # writes the page and one JSON file per profile to site/

A daily GitHub Actions job (`.github/workflows/demo.yml`) runs the pipeline,
exports the site and publishes it to the `gh-pages` branch. The state between
runs travels in that same branch, which is replaced with a single commit every
day. The page is the same file locally and online: it asks for the same
relative `.json` paths in both places.

## Design decisions

[docs/decisiones.md](docs/decisiones.md) lists more than 90 decisions (in Spanish). Each
one has its reason, the alternative that was rejected, and when it would
change. Some of them:

- Facts from closed lists instead of a score given by the LLM.
- The score is computed on read and never stored: it cannot go stale.
- The score also runs in the browser for the visitor's own profile, and a test
  compares it with the Python score case by case.
- One page with no libraries and no `innerHTML`: tender text can never run as
  code.
- Every extraction is saved as it is produced: a crash loses nothing.
- A PLACSP row is hidden as a duplicate only when TED really gave the same
  tender. Trusting the "sent to TED" mark lost 2 of 5 real tenders in a check.
- TED keeps an old notice open after a new one corrects it. The old one is
  hidden only when TED itself marks the new one as a correction.
- Amounts are converted to EUR with ECB reference rates.
- A fact read in a specification is stored only if its quote is in the
  document, and the quote shown is the document's text, not the LLM's.
- The specification is downloaded only from the platform's servers, over https
  and with a size limit. Only text is taken from the PDF.

## Known limits

- **One national source.** TED carries tenders above the EU thresholds.
  Below them, the radar only reads Spain (PLACSP). Small tenders from other
  countries are still missing. Spanish minor contracts are not included: they
  are a separate dataset.
- **Spanish tenders have little text.** PLACSP gives a title and the lot
  names, with no description. The extraction was measured on TED tenders
  only; it has not been measured on PLACSP tenders yet.
- **The same tender in both sources.** A Spanish tender above the threshold
  is in TED and in PLACSP. The radar keeps the TED row and hides the PLACSP
  one, by the TED procedure identifier or by title and deadline. PLACSP
  publishes one or two days earlier, so for that time the tender shows as a
  PLACSP row. Before the PLACSP row is hidden, its terms and documents move to
  the TED row, so the TED row can get its specification read. Tenders hidden
  before this change do not have it.
- **Example profiles.** The three profiles are illustrative. No real company
  has validated them.
- **Free LLM tier.** About 120 extractions per day with the current prompt
  (200,000 tokens per day, about 1,650 per tender). TED publishes about 47
  new energy tenders every working day, and PLACSP adds about 10 more. New
  tenders from the profiles' countries go first, and the two sources take
  turns, so neither one uses the whole quota. The 5 specifications read each
  day use about 22,000 tokens, the same as about 13 tenders.
- **Small evaluation**, with a model as the reference. See above.

## Project layout

| Folder | Contents |
| --- | --- |
| `radar/ingestion/` | TED and PLACSP downloads, with retries and size limits |
| `radar/processing/` | Cleaning, quality check, EUR conversion, duplicates between sources, SQLite |
| `radar/ai_layer/` | Priority order, LLM extraction and validation |
| `radar/pliegos/` | Specification download, PDF text, LLM reading and the check of every quote |
| `radar/scoring/` | Company profiles, score, radar |
| `radar/dashboard/` | FastAPI API and a single web page with no libraries: radar, tender list, tender sheet, own profile, market and method views |
| `radar/evaluation/` | Sample, CPV baseline rule and metrics |
| `radar/site.py` | Static site export |
| `radar/cli.py` | The `radar` command |
| `sql/consultas.sql` | Analysis queries on the database |
| `tests/` | More than 700 automated tests. They never use the network: a guard blocks any request |

## Tests

    pip install -e ".[dev]"
    pytest

They run on GitHub Actions on Linux and Windows, with Python 3.11 and 3.13.

## Data sources

- TED (Tenders Electronic Daily), https://ted.europa.eu, the official journal
  of EU public procurement.
- PLACSP (Plataforma de Contratación del Sector Público), open data files
  published at https://www.hacienda.gob.es (Gobierno Abierto, Datos Abiertos).
  Source of the data: Ministerio de Hacienda. The files are reused under the
  conditions of the Ministry's legal notice: the source is cited, the date of
  the data is shown on the page, and the Ministry does not take part in or
  endorse this project. What was measured on the real source is in
  [docs/fuente-placsp.md](docs/fuente-placsp.md) (in Spanish).

## How it was built

Built by Iker Gil, energy engineer, with AI assistance (Claude Code) for the
code and the documents. Every decision is written down with its reason so it
can be explained and challenged.

## License

[AGPL-3.0](LICENSE). You can use, study and change this code. If you run a
modified version as a service, you must publish your changes.
