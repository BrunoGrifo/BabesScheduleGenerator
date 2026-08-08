# Babe's Schedule Bot — Build Plan

A WhatsApp bot that reads Isabel's hospital shift PDF and keeps a Google
Sheet in sync, and later lets her add/delete/swap shifts by just texting in
Portuguese.

## How to use this document

- Work phase by phase, in order. Each phase has its own **testable outcome**
  — don't move to the next phase until that one passes.
- Status legend: `[ ]` not started · `[~]` in progress · `[x]` done.
  Update the checkbox next to each phase (and sub-step) as you go.
- Anything marked **TBD** / **Proposed** is intentionally not locked in yet —
  we'll nail it down together when we reach that phase.
- Decisions already locked in are in [Locked-in decisions](#locked-in-decisions).

---

## Locked-in decisions

| Area | Decision |
|---|---|
| Twilio WhatsApp | Dedicated number via **Sole Proprietor** Meta Business verification (not the shared sandbox) |
| Compute | **Cloud Functions, 2nd gen** for every piece of backend logic (webhook receiver, ScheduleParser, SheetWriter, AddShift/DeleteShift/SwapShift) |
| Terraform state | **Remote state in a GCS bucket**, created via a one-time local-state "bootstrap" config |
| GCP project | Needs to be created (no existing project yet) |
| GCP region | Proposed default: `europe-west1` (Belgium — closest to Portugal, GDPR-friendly). Confirm or change in Phase 3. |
| Language | Python everywhere on the backend |

---

## Architecture (end state, after phase 11)

```
Isabel's WhatsApp
      │
      ▼
Twilio (WhatsApp number) ──webhook──▶ [Cloud Function: whatsapp-webhook]
                                             │
                         ┌───────────────────┴───────────────────┐
                    has PDF media?                          text only?
                         │                                       │
                         ▼                                       ▼
              upload to GCS bucket                    Claude API (tool use)
                         │                                       │
                         ▼                         ┌─────────────┼─────────────┐
        [Cloud Function: ScheduleParser]      AddShift      DeleteShift    SwapShift
           (GCS trigger, parses PDF)                │             │             │
                         │                           └──────┬──────┴──────┬──────┘
                         ▼                                  ▼                     
              Pub/Sub topic: schedule-parsed         Google Sheets API
                         │                                  │
                         ▼                                  ▼
        [Cloud Function: SheetWriter] ───────────▶ Google Sheet (existing)
                         │
                         ▼
              Twilio REST API → WhatsApp reply (success/failure)
```

A small Firestore collection (introduced in Phase 6, expanded in Phase 11)
carries state across the async hops: the sender's phone number through the
upload pipeline, and pending "please confirm" actions for the text-command
flow.

---

## Shared setup, once (secrets & environment)

We'll accumulate these as we go — listed here so you know what's coming:

| Secret | From | Used by |
|---|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com | Phase 1, 7, 8-10 |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` | Twilio Console | Phase 2, 6 |
| `TWILIO_WHATSAPP_NUMBER` | Twilio Console (after Phase 2 approval) | Phase 2, 6 |
| GCP project ID | Phase 3 | everything from Phase 3 on |
| Google Sheet ID + service account share | Phase 5 | Phase 5, 8-10 |

For **local dev**, use a git-ignored `.env` file (already covered by
`.gitignore`? — check when we get there) loaded via `python-dotenv`.
For **deployed** Cloud Functions, we'll store these in **GCP Secret
Manager** and reference them from Terraform rather than as plaintext
environment variables — cleaner and avoids secrets sitting in Terraform
state or Cloud Function config in plain text.

---

## Phase 1 — Claude API connectivity

**Status:** `[ ]`
**Goal:** Prove you can call the Claude API from your machine with an API key, no other moving parts.

### Setup
1. Go to https://console.anthropic.com and sign up / log in.
2. Left sidebar → **API Keys** → **Create Key**. Name it something like
   `babes-schedule-dev`. Copy the key immediately (`sk-ant-...`) — it's
   shown once.
3. Under **Billing**, add a payment method (pay-as-you-go; at this
   project's volume you'll spend cents/month, see earlier cost discussion).
4. Store the key locally as an environment variable:
   - PowerShell (session only): `$env:ANTHROPIC_API_KEY = "sk-ant-..."`
   - Or persist via System Properties → Environment Variables
   - Or a git-ignored `.env` file + `python-dotenv` (recommended, matches
     what we'll do for the other secrets later)
5. `pip install anthropic`
6. Run a minimal test script that sends one message to Claude Sonnet 5 and
   prints the reply (reuse the pattern from `test_pdf_extract.py` we wrote
   earlier, minus the PDF part).

### Testable outcome
Running the script returns a real completion with no auth error, and the
call shows up under **Usage** in console.anthropic.com.

---

## Phase 2 — Twilio WhatsApp (dedicated number)

**Status:** `[ ]`
**Goal:** A real WhatsApp number that can reach a script running on your machine, proven with a dummy echo reply. No GCP/Terraform yet — that starts in Phase 3.

### Setup
1. Create a Twilio account at twilio.com and **upgrade from trial**
   (payment method required — dedicated WhatsApp senders aren't available
   on trial accounts).
2. In the Twilio Console, find **Messaging → Senders → WhatsApp senders**
   (Twilio's menu naming shifts over time — search "WhatsApp sender" in
   the console if it's moved) and start **Register a new WhatsApp sender**.
3. Twilio will walk you through connecting/creating a **Meta Business
   Manager** account if you don't have one. When asked for the business
   verification type, choose **Sole Proprietor** — Meta's simplified path
   for individuals without a registered company. Have ready:
   - Your legal name and address
   - A phone number dedicated to this WhatsApp sender (it must **not**
     currently be active on the personal WhatsApp consumer app — Twilio
     can also provision a number for you)
   - A display name for the bot profile (subject to Meta's naming rules —
     avoid anything implying a company/organization you're not), a short
     description, category, optional profile photo
4. Submit for review. Approval time varies (same-day to a few days) —
   this is the one step in the whole plan that isn't in your control, so
   kick it off early.
5. While waiting, you can still build/test Phase 2's dummy-task logic
   using Twilio's **WhatsApp Sandbox** in parallel (temporary number,
   `join <code>` message) — same webhook code works for both once you
   swap the number later.
6. Locally: write a tiny Python **Flask** (or FastAPI) app with one route
   that Twilio will POST incoming messages to. Have it log the payload and
   reply with a canned TwiML message (e.g. "pong, got: {Body}").
7. Expose it publicly with `ngrok http 5000` (or similar) and paste the
   ngrok URL into the WhatsApp sender's **"When a message comes in"**
   webhook field in the Twilio Console.

### Testable outcome
Send a WhatsApp message to the number → your local terminal logs the
payload → you receive an automatic reply in WhatsApp. This local server's
logic is what gets ported into the real `whatsapp-webhook` Cloud Function
in Phase 3/7.

---

## Phase 3 — GCP project + Terraform foundation

**Status:** `[ ]`
**Goal:** A GCP project and a GCS bucket for PDF uploads, fully managed by Terraform, with remote state — zero manual clicking in the GCP Console beyond the one unavoidable billing step.

### Why Terraform needs one manual step first
Terraform can create almost everything, but **enabling billing on a brand
new Google Cloud account requires entering a payment method**, which
Google doesn't expose through any API — only through the Console. That's
the one manual click in this entire plan. Everything else (project
creation, bucket creation, API enablement) is code.

### Terraform crash course (since you're new to it)
- You write `.tf` files describing **resources** you want to exist (e.g. "a
  GCS bucket named X in region Y").
- `terraform init` downloads the providers (plugins) your config needs.
- `terraform plan` shows you a diff: what Terraform would create/change/
  destroy to match your `.tf` files — nothing happens yet.
- `terraform apply` actually makes the changes, and records what it
  created in a **state file** — Terraform's memory of "what exists and
  which resource block owns it."
- If the state file is lost, Terraform loses track of what it manages
  (resources still exist in GCP, but Terraform would try to recreate them).
  That's why we want the state file durable (in GCS) rather than sitting
  only on your laptop.

### The chicken-and-egg problem, solved
Remote state needs a GCS bucket to live in — but that bucket itself has to
be created by *something*. We solve it with a tiny, separate **bootstrap**
Terraform config that:
1. Creates the GCP project
2. Creates the GCS bucket that will hold everyone else's remote state
3. Enables the base APIs (Cloud Resource Manager, IAM, etc.)

This bootstrap config's own state stays **local** (it's small, rarely
touched again, and there's no bucket yet for it to use). Everything built
from Phase 3 onward (the uploads bucket, and later every Cloud Function,
Pub/Sub topic, etc.) lives in a separate **main** Terraform config that
points its backend at the bucket the bootstrap config just created.

### Setup
1. One-time manual step: https://console.cloud.google.com/billing →
   create a Billing Account → add payment method. Note the billing account
   ID (`gcloud billing accounts list` once you have the CLI installed).
2. Install the `gcloud` CLI, then `gcloud auth login` and
   `gcloud auth application-default login` — this lets Terraform
   authenticate as you, no service account key file to manage yet.
3. Install Terraform (via winget/choco or terraform.io).
4. `infra/bootstrap/` — I'll write `main.tf` with:
   - `google_project` (using your billing account ID)
   - `google_project_service` entries to enable required APIs
   - `google_storage_bucket` for Terraform state (versioning on)
   Run `terraform init && terraform plan && terraform apply` here, once.
5. `infra/main/` — I'll write `main.tf` with:
   - `backend "gcs"` block pointing at the bootstrap bucket
   - `google_storage_bucket` for schedule PDF uploads (region
     `europe-west1`, uniform bucket-level access; optional lifecycle rule
     to auto-delete old uploads after e.g. 90 days)
   Run `terraform init && terraform plan && terraform apply` here.

### Testable outcome
`terraform apply` in `infra/main/` succeeds. You can `gsutil cp` a test
file (or drag one in via the GCP Console, just to look — not to configure
anything) into the bucket and see it land. Running `terraform plan` again
afterward shows no changes (state matches reality).

---

## Phase 4 — ScheduleParser Cloud Function

**Status:** `[ ]`
**Goal:** Uploading a PDF to the bucket automatically triggers a Python Cloud Function that parses it — testable without Twilio or Pub/Sub existing yet.

### What needs to change from `extract_shifts.py`
- Currently takes a local file path via CLI arg → needs to accept a GCS
  event (bucket + object name), download the bytes into memory with the
  `google-cloud-storage` client, then reuse the same `pdfplumber`-based
  extraction logic unchanged.
- `person_name` is currently a CLI arg → likely becomes a fixed constant
  or an environment variable on the function (defaulting to
  `"Isabel Rodrigues"`). We'll confirm at this phase.
- **Output JSON structure: TBD** — we'll define this together when we
  reach this phase (needs to carry enough info for Phase 5's Sheet-writer:
  at minimum date + shift code + location per entry, likely plus a
  status/error field for parse failures).

### Interim testability (before Phase 5 exists)
Since Pub/Sub isn't wired up until Phase 5, this phase's function should
write its parsed JSON somewhere you can inspect directly — e.g. a
`parsed/` prefix in the same bucket, or just structured log output. We'll
swap/extend this to a Pub/Sub publish once Phase 5 exists.

### Setup
1. Terraform: `google_cloudfunctions2_function` with an **Eventarc**
   trigger of type `google.cloud.storage.object.v1.finalized` bound to the
   uploads bucket, Python 3.12 runtime.
2. A small GCS bucket (or prefix in an existing one) to hold the zipped
   function source Terraform uploads on each `apply`.
3. Adapt `extract_shifts.py` per the notes above.

### Testable outcome
Upload a schedule PDF via `gsutil cp` or the Console. Check
`gcloud functions logs read ScheduleParser` and confirm the parsed JSON
appears in the interim output location — independent of WhatsApp, Claude,
or Sheets.

---

## Phase 5 — Pub/Sub → SheetWriter

**Status:** `[ ]`
**Goal:** A Pub/Sub topic that, on receiving the parsed JSON, triggers a function that writes it into your existing Google Sheet.

**TBD before this phase:** the Google Sheet link, and its exact column
structure/layout — bring that when we get here.

### Setup
1. Terraform: `google_pubsub_topic` (e.g. `schedule-parsed`); update
   ScheduleParser's IAM so it's allowed to publish to it.
2. Terraform: second `google_cloudfunctions2_function` (`SheetWriter`,
   name TBD/confirm) with a Pub/Sub-triggered Eventarc binding.
3. Enable the **Google Sheets API** and **Google Drive API** on the GCP
   project.
4. Create a service account for SheetWriter; **share the target Google
   Sheet with that service account's email** (Editor access) — this is
   the simplest auth path for a personal (non-Workspace) Sheet, no
   domain-wide delegation needed.
5. `SheetWriter` code: parse the incoming Pub/Sub message, use
   `google-api-python-client` (or `gspread`) to append/update rows.

### Testable outcome
Manually publish a sample JSON payload straight to the topic:
```
gcloud pubsub topics publish schedule-parsed --message='{...}'
```
and confirm the Sheet updates — fully isolated from the upload pipeline,
per your phase-isolation goal.

---

## Phase 6 — WhatsApp success/failure reply

**Status:** `[ ]`
**Goal:** Isabel gets a WhatsApp message back once the pipeline finishes (or fails).

### Open design point to resolve here
The pipeline is now async and multi-hop (webhook → GCS → ScheduleParser →
Pub/Sub → SheetWriter), so "reply to this webhook" no longer works — by
the time SheetWriter finishes, the original Twilio webhook request is long
closed. We need to **carry the sender's phone number through the whole
pipeline** and send the final reply via Twilio's REST API (not a TwiML
webhook response).

**Proposed:** the `whatsapp-webhook` function sets the sender's number as
GCS object **custom metadata** at upload time; ScheduleParser reads it and
includes it in its Pub/Sub message as a message **attribute**; SheetWriter
reads that attribute and calls Twilio's `messages.create()` REST API
directly with the Account SID/Auth Token. Confirm/adjust when we get here.

### Testable outcome
Upload a PDF via WhatsApp (full Phase 3–6 chain), receive a success or
failure reply on WhatsApp.

---

## Phase 7 — Text-message intent routing (stubs only)

**Status:** `[ ]`
**Goal:** Non-PDF messages get routed through Claude's tool use to one of three stub functions — no real Sheet logic yet, just proving the routing works with correctly structured parameters.

### Setup
1. Extend `whatsapp-webhook`: branch on Twilio's `NumMedia` field —
   `0` → Claude routing path; `>0` with a PDF content type → existing
   upload path (Phase 3).
2. Define three Claude tools: `AddShift`, `DeleteShift`, `SwapShift`
   (descriptions only — the functions themselves do nothing but log for
   now).

### Proposed parameter schema (confirm before Phase 8)
```json
// AddShift / DeleteShift
{ "date": "YYYY-MM-DD", "shift": "M | T | N", "location": "Ped | Enf | UCI | Part-time" }

// SwapShift
{ "shift_a": { "date": "...", "shift": "...", "location": "..." },
  "shift_b": { "date": "...", "shift": "...", "location": "..." } }
```
Relative Portuguese date expressions ("quinta feira", "sexta da próxima
semana") mean Claude needs **today's date** (Lisbon timezone) injected
into its system prompt on every call so it can resolve them to an
absolute `YYYY-MM-DD` — exact phrasing/rules to finalize in Phase 8.

### Testable outcome
Send the example Portuguese prompts via WhatsApp; confirm Cloud Function
logs show the correct tool name and correctly structured parameters (no
Sheet writes yet).

---

## Phase 8 — AddShift (real logic)

**Status:** `[ ]`
**Goal:** Text prompts like "adicionar turno da manhã no dia 3 de agosto" actually add a row to the Sheet.

### Rules to encode (shared by Phases 8-10)
- Shift: `manhã → M`, `tarde → T`, `noite → N`
- Location synonyms → canonical value:
  - `Ped`, `Pediatria` → **Ped** (also the **default** when no location is
    mentioned in the message)
  - `Enf`, `Enfermaria` → **Enf**
  - `UCI`, `Intensivos`, `Unidade` → **UCI**
  - `Velha`, `Domicílio`, `Part-time` → **Part-time**
- **Date resolution — needs precise rules, define at this phase:**
  - What "quinta feira" (no "próxima") means when today itself is a
    Thursday — same day, or the following week?
  - Whether "semana" is Monday-start (per your Phase 9 note) consistently
    across all relative-date phrasing, not just "próxima semana".
  - Whether Claude resolves dates itself (via system-prompt date rules) or
    the `AddShift` function does deterministic date-math in Python from a
    simpler structured input (e.g. `{"weekday": "quinta", "relative": "next"}`)
    — the latter is more testable/predictable; worth discussing.

### Testable outcome
Send the phase's example prompts; confirm the correct row appears in the
Sheet with the right date/shift/location.

---

## Phase 9 — DeleteShift (real logic)

**Status:** `[ ]`
**Goal:** Same as Phase 8 but removing the matching row instead of adding it.

**Question to resolve here:** what happens if the message describes a
shift that doesn't exist in the Sheet (e.g. wrong date, already deleted)?
Silent no-op, or a WhatsApp reply saying "couldn't find that shift"?

### Testable outcome
Send the phase's example prompts; confirm the matching row is removed
from the Sheet (and confirm the "not found" case behaves as agreed).

---

## Phase 10 — SwapShift (real logic)

**Status:** `[ ]`
**Goal:** Swap two shifts in one message.

**Question to resolve here:** does "swap" mean literally exchanging the
date/location between two *existing* rows, or delete-then-add two new
ones? These can produce different results if only one of the two shifts
currently exists in the Sheet — worth pinning down with a concrete example
before building.

### Testable outcome
Send the phase's example prompts; confirm both rows end up correctly
swapped in the Sheet.

---

## Phase 11 — Confirm-before-execute

**Status:** `[ ]`
**Goal:** Nothing gets written to the Sheet from a text message until Isabel explicitly confirms — Claude proposes, it never just acts.

### Proposed flow
1. Claude parses intent (Phase 7-10 logic) but the Add/Delete/Swap
   functions **stop short of writing** — instead they return a
   human-readable summary.
2. `whatsapp-webhook` sends that summary back as a WhatsApp confirmation
   question (e.g. *"Confirmas: adicionar turno da manhã (Ped) no dia 3 de
   agosto? Responde SIM ou NÃO"*).
3. The pending action is stored keyed by phone number — **proposed:
   Firestore** (Native mode; serverless, cheap, simple get/set, already
   GCP-native) with a short TTL (e.g. 10 minutes).
4. The **next** incoming message from that number is checked against "is
   there a pending confirmation" *before* going through Claude routing
   again. Affirmative → execute the stored action for real. Negative or
   timeout → discard, reply with a cancellation message.

### Testable outcome
Trigger an AddShift request → confirm nothing is written to the Sheet
until you reply "sim" → confirm replying "não" (or waiting out the
timeout) results in no write and a cancellation reply.

---

## Open questions summary (quick-scan list)

- [ ] Phase 4: exact JSON structure produced by ScheduleParser
- [ ] Phase 4: is `person_name` a hardcoded constant or a function env var?
- [ ] Phase 5: Google Sheet link + column layout
- [ ] Phase 5: final name for the Sheet-writing function (`SheetWriter`?)
- [ ] Phase 6: confirm the phone-number-through-pipeline design (GCS
      metadata → Pub/Sub attribute)
- [ ] Phase 7: confirm the AddShift/DeleteShift/SwapShift parameter schema
- [ ] Phase 8: exact relative-date resolution rules (Claude vs. Python
      date-math)
- [ ] Phase 9: behavior when a DeleteShift target doesn't exist
- [ ] Phase 10: exact semantics of "swap" when only one side exists
- [ ] Phase 11: confirm Firestore for pending-confirmation state (vs.
      alternatives)
