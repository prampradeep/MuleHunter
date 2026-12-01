# MuleHunter Command Center: video demo flow (~9 min)

**Goal:** show how a fraud team goes from *"a victim called 1930"* to *"mule accounts found, explained and
frozen"* in one app, on one governed five-bank lakehouse.

**One line to repeat:** *Money leaves the victim's bank and crosses four or five banks within hours. No single bank
sees the chain. The consortium does, and this app turns that view into action.*

> Numbers below are from the **local demo data** (`bash scripts/run_local.sh --reset`, seed 42). They are identical
> on every rebuild. On Cloudera the story is the same but the figures can differ, so do one dry run there first.

---

## 0. Before you hit record

| Check | Why |
|---|---|
| `bash scripts/run_local.sh --reset` (laptop) or restart the Cloudera AI application | Clean data: no liens or decisions left over from rehearsals |
| Open every page once, then go back to **Overview** | Warms the queries, so there are no spinners on camera |
| **Demo** menu (top right): answer key **off**, investigator name e.g. `fru.analyst` | You turn the answer key on for the reveal; the name appears in the case file |
| Light theme, browser zoom 100–110%, window ≥ 1440 px wide, bookmarks bar hidden | The money journey fits without sideways scrolling |
| Optional: `LLM_BASE_URL` / `LLM_MODEL` set | Richer STR drafts and free-form questions; without them the app uses templates and prepared questions |

Each page has a **How to read this page** link under its title. Open it once on camera (Overview) to show the app
explains itself, then leave it closed.

---

## 1. Overview: the problem and the scale (≈1 min)

**Show:** the 4-step strip (*Detect → Explain → Trace → Act*), the KPI tiles (3,000 accounts · 224 victim complaints
· ₹4.33 Cr reported lost · 40 alerts), then the dark **Early detection** banner.

**Say:**
> "This is the Command Center for a five-bank consortium, all on one governed Iceberg lakehouse. Every account at
> every bank is scored nightly. The model rates 75 accounts as high-risk, and 42 of them have never been reported by
> any victim or bank. Those are the early catches."

Point at **Why accounts are risky**: "Shared phones controlled by a handler drive most of the risk. Only the
consortium can see that, because the same phone logs into accounts at different banks."

---

## 2. Alerts to review: where an analyst starts (≈1 min)

**Navigate:** *Review alerts* button (or sidebar **Alerts to review**).

**Show:** status chips (*Needs a decision 40*), filter **Risk level → Critical**, the **Main reasons** column. Click
the top row: **Aarav Rao · 34043000138990 · Deccan Kisan Bank · 100%**.

**Say:**
> "Forty alerts, because that's what the team can review in a day. Each one says *why* in plain language, not just a score."

---

## 3. Investigate account: explain, verify, decide (≈2 min)

**Show, in order:**
1. **Header:** government employee, full KYC, account from 2021, yet *Riskier than 99.8% of 3,000 accounts*.
2. **Re-score now:** live score and latency. *"Same model, called in real time."*
3. **Why flagged:** *74% of logins from VPN / data-centre IPs*, *part of a 10-account shared device cluster*,
   marked **Strong evidence**. Point at the orange callout explaining "Shared or controlled phone".
4. **Devices & logins:** one Oppo phone also used by **8 other accounts at 4 banks**, rooted.
5. **Risk over time:** *"We can see the week the behaviour started, exactly what the model saw on each date."*
6. **Case file → Suspicious Transaction Report (STR) draft:** let it generate, scroll, **Save to case file**.

**Say:**
> "Not a black box. Every reason comes from a governed signal definition. The investigator checks the evidence,
> and the draft STR for FIU-IND is written from the same facts, for a human to review."

Then click **Confirm mule** → add a note → **Confirm**. The toast shows it's recorded; the decision becomes a training label.

---

## 4. Mule network: rings, not individuals (≈1 min)

**Navigate:** **See connections** (top right of the account page).

**Show:** the yellow summary (*80 accounts at 5 banks, 8 high-risk across 4 banks, 3 confirmed mules, they share 2
phones*). Switch **Colour by → Ring**, then **→ Bank**. Click a big red node → **Make centre**.

**Say:**
> "One flagged account leads to its ring. Colour by bank and you see why no single bank could catch this."

---

## 5. Follow the money: the golden hour ★ (≈2 min)

**Navigate:** sidebar **Follow the money**. It opens on the largest complaint.

**Show:**
1. **The story:** *"A victim in Rajasthan lost ₹17.51 L to an investment scam. The money passed through 13 accounts
   at 5 banks, and the first rupees left the banking system after just 1 h 21 min."*
2. **Where the ₹17.51 L is now:** green **61% still in consortium accounts (₹10.67 L)**; the rest went to ATM cash,
   crypto and outside banks.
3. **Money journey → Play:** watch the money spread step by step; the right panel counts accounts reached and money
   already gone. Click the big **NovaPay ••8139** card to highlight its path (₹8.85 L still here).
4. **Freeze what's left:** 6 accounts holding ₹10.67 L, all pre-selected → **Mark lien on 6 accounts**.

**Say:**
> "From one 1930 call we trace the money across five banks, see how fast it's leaving, and freeze what's still
> there in one click, while it can still go back to the victim."

*(Do the lien click last in this segment: it changes account status.)*

---

## 6. Hidden-mule reveal (≈30 s)

**Do:** **Demo → Show the simulation's answer key** on → sidebar **Overview**.

**Show:** the banner now reads **100% of unreported suspects are real mules · 42 of 98 hidden mules found**. Optionally
open **Alerts to review**: the new *Answer key* column.

**Say:**
> "The data is synthetic, so we know the truth. Every one of those 42 unreported suspects really is a mule. The
> model found them before any victim did."

*Mention this toggle exists only in the demo.*

---

## 7. Data & model trust (≈45 s, optional for business audiences)

**Show:** KPI row (61 documented signals · 8 weekly snapshots · all quality checks passed · live model), then
**Data quality** (green calendar) and **Model record** (*pinned data snapshots*, *protected by Iceberg tag*).

**Say:**
> "No separate feature-store product: Iceberg tables and Trino. Every weekly refresh is a checked, versioned
> snapshot, and each model version points at the exact data it was trained on. That's what a model-risk auditor asks for."

---

## 8. Ask the data (≈30 s)

**Click:** *Which phones are used by accounts at more than one bank?* Show the chart, then expand **Reviewed SQL**.

**Say:**
> "Business questions answered from the lakehouse. The query is always visible, read-only, and runs under the same
> access rules as everything else."

---

## 9. Close (≈20 s)

> "Detect with ML and graphs, explain in plain language, trace the money, act in one click, and feed every decision
> back into the model. All on one governed lakehouse on Cloudera."

---

## Navigation map

```
Overview → Alerts to review → Investigate account → (See connections) Mule network
        → Follow the money → (Demo: answer key on) Overview → Data & model trust → Ask the data
```

| Segment | Time |
|---|---|
| Overview | 1:00 |
| Alerts | 1:00 |
| Investigate account | 2:00 |
| Mule network | 1:00 |
| Follow the money | 2:00 |
| Reveal | 0:30 |
| Data & model trust (optional) | 0:45 |
| Ask the data | 0:30 |
| Close | 0:20 |
| **Total** | **≈9 min** (≈8 without the trust page) |

## Recording tips
- Move the mouse slowly; hover on what you're describing before clicking.
- If a spinner appears ("Tracing the money across five banks…"), narrate what it's doing.
- To re-record from a clean state: `bash scripts/run_local.sh --reset` (laptop). On Cloudera, liens and decisions
  persist in Iceberg; rerun jobs MH 2-5 or roll the tables back to a snapshot (see `sql/03_iceberg_capabilities.sql`).
- Platform-focused version with notebooks, MLflow and Iceberg internals: [DEMO_SCRIPT.md](DEMO_SCRIPT.md).
