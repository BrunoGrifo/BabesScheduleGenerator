# BabesScheduleGenerator

A WhatsApp bot that keeps my partner Isabel's hospital shift schedule in a
Google Sheet automatically — no manual copying from the monthly PDF, and
no manual editing when a shift gets added, dropped, or swapped.

## What it does (end state)

1. **Monthly schedule upload** — Isabel sends the hospital's schedule PDF
   (a multi-nurse shift grid) to a WhatsApp number. The bot finds her row,
   extracts every shift for the month, and writes it into her Google
   Sheet.
2. **Day-to-day changes by text** — she can text things like *"adicionar
   turno da manhã no dia 3 de agosto"* or *"trocar manhã de 5 com noite de
   7"* in plain Portuguese, and the bot updates the Sheet accordingly
   (add / delete / swap a shift), asking for a quick confirmation first.
3. She gets a WhatsApp reply either way — success, or what went wrong.

## Current status

🚧 Early build — see **[PLAN.md](PLAN.md)** for the full 11-phase build
plan, what's done, and what's still open. Each phase is designed to be
testable on its own before the next one gets wired in.

## Repo contents

| File | Purpose |
|---|---|
| [`PLAN.md`](PLAN.md) | The build plan — architecture, phases, setup instructions, open decisions |
| [`extract_shifts.py`](extract_shifts.py) | Standalone script: given a schedule PDF, extracts one person's shifts as JSON/CSV. This is the parsing logic Phase 4's `ScheduleParser` Cloud Function will be built from. |

## Running the extractor locally

```
pip install pdfplumber
python extract_shifts.py "path\to\schedule.pdf" "Isabel Rodrigues" --out shifts.csv
```

Prints the extracted shifts as JSON and (with `--out`) writes them to a
CSV. See the script's docstring for details on how it locates the target
person's row and maps table columns to calendar dates.

## Domain vocabulary

- **Shifts:** `M` = manhã (morning), `T` = tarde (afternoon), `N` = noite
  (night)
- **Locations:** `Ped` (Pediatria — default when unspecified), `Enf`
  (Enfermaria), `UCI` (Intensivos / Unidade), `Part-time` (Velha /
  Domicílio)
