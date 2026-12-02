# CallInsights – Alex Voice Agent: Final Demo Plan (~25 min, Zoom)

The whole demo follows our abstract, one beat at a time:

> *What if an AI voice agent could learn from thousands of real customer conversations before taking its next call?*
> **(1)** Our system analyzes customer calls → **(2)** finds agent behaviors associated with successful resolutions →
> **(3)** uses those findings to guide Alex's responses and human handoffs → **(4)** explore dashboards, see Alex's
> decision process in AR, and our vision for a holographic prism.

Send the course staff the feature list PDF (compiled from [callinsights_feature_list.tex](callinsights_feature_list.tex)) in the Zoom chat at the start.

## Run of show

| Time | Who | Beat | What to show (screen) | TA hands-on |
|---|---|---|---|---|
| 0:00–2:00 | **Prachi** (driver) | Hook | Read the abstract question. One slide: 10,000 real SPS calls → 12 issues, 30 behaviors → coach → +7 to +10 pts. Say what changed since CS 4000 (real data, data-discovered behaviors, causal analysis, Alex focus). | – |
| 2:00–6:00 | **Prachi** | 1 · Learn from calls | The backend: ingestion and PII masking, pipeline, FastAPI. Open **http://127.0.0.1:8000/docs** (Swagger) and run `GET /api/rank1/workspace`. Click **Re-run pipeline**. Then the real-data study: 12 discovered issues, two resolution labels (SPS summary + 7-day callback; Qwen3-32B judge). | TA runs one Swagger request |
| 6:00–10:00 | **Alex Held** | 1 → 2 · Explore | Overview → Issue Explorer → Call Drilldown on a demo call (turns, issue, behaviors, sentiment, outcome). Then **Story Dashboards**: approach × issue matrix → map → comparison → click through to transcript evidence. **Rank 3: Story Dashboards.** | TA picks an issue in the matrix and follows it to a call |
| 10:00–13:00 | **Anshul** | 2 · Find what resolves | Hybrid ML retrieval + LLM rerank approaches and benchmark (shown in Abdulrahman's Model Approaches UI); his backend work with Prachi on the Triple Engine and predictive analytics (0.85 AUC). **Rank 3: hybrid approaches.** | TA switches approach in the comparison view |
| 13:00–16:00 | **Abdulrahman** | 2 → act on it | Model Approaches UI, Strategies (create an action plan with owner + deadline), **Reports → Download PDF**, Governance / AI transparency. **Rank 3: AI transparency / governance.** | TA creates a strategy and downloads the PDF |
| 16:00–20:30 | **Prachi** | 3 · Guide Alex | Causal results (one table): routing/account details +8 → +10 pts; paperwork −9 → −13 pts; replicated on March; placebo found nothing. **Alex Turn Coach** live. **Rank 3: causal study + Turn Coach.** | **TA types customer turns** (script below) and watches Do / Avoid update |
| (in 16:00–20:30) | **Prachi** | 3 · Try it | **Call Simulator**: press **Speak** (Chrome/Edge mic), say a customer line, pick an agent reply → redacted transcript, predicted outcome, risk. **Knowledge Graph**: click an issue, add a team note. **Monitoring**: dismiss an alert. | TA speaks a customer line and adds a note |
| 20:30–22:30 | **Prachi** | 4 · See Alex | **Alex Voice Agent** page: Listening → Grounded → Guardrail → Human Handoff, with narration. **AR Field Mode** and **hologram prism preview** built on the hologram/AR design system; the physical Pepper's-Ghost prism is the training vision. **Rank 3: Alex hologram + design system.** | TA clicks *Request human handoff*, opens the AR view, taps an issue node |
| 22:30–25:00 | **Prachi** + all | Wrap | Status vs design doc: every planned feature is Completed, plus Added features. Testing/CI: 144 Python + 3 web tests, GitLab CI. Limitations: observational data, estimated labels, needs a live pilot. Q&A. | – |

Each member, when they start their part: **name → components you own → status → how it connects to the rest → your Rank 3 item and why it was hard.**

## Alex Turn Coach script for the TA

Type these as customer turns, one at a time (no real customer data):

1. `Hi, I'm calling because I need the payoff amount for my loan, I'm closing next week.`
2. `Also I got charged a late fee last month and I don't understand why.`
3. `Can you just tell me where to send the wire?`

What to point out: the detected issue mix changes from *Payoff Request* to *Payoff + Late Payment Fees*; the **Do**
list (e.g. *Provide routing and account number details*, *Verify account access*) and **Avoid** list (e.g.
*Request additional paperwork*) update; behaviors already done drop off the Do list.

## What each member should say about their Rank 3 item

- **Prachi – Causal study + Alex Turn Coach.** Hard because there is no "resolved" field: built two labels (SPS summary
  + 7-day callback, and a 32B LLM judge on the SPS GPU). Behaviors are discovered from 400K agent sentences, not
  hand-written. Effects use Double ML and agent-adjusted models, found on Jan–Feb and replicated on March; a placebo
  test found 0 of 12 false effects. The coach turns this into live Do / Avoid per call type; off-policy evaluation
  estimates +7 to +10 points of resolution on unseen calls.
- **Prachi – Alex hologram & AR experience + design system.** Touch-first AR on Android tablets and phones with no
  headset; shows Alex's decision state, evidence and guardrails, with narration; prism preview for the Pepper's-Ghost
  display; one design system across the app, AR and hologram views. Also built the whole backend.
- **Alex Held – Story Dashboards.** Four linked views (matrix, map, comparison, portfolio) over every approach and
  issue, where every number links back to the transcript lines behind it.
- **Anshul – Hybrid model approaches.** ML retrieval (SVM / logistic regression top-k) + LLM rerank, benchmarked
  against pure ML and pure LLM on a shared test set; co-built the Triple Engine, predictive analytics and alerts backend.
- **Abdulrahman – AI transparency / governance.** Governance and admin pages showing each insight's sources, redaction
  and limitations; also built the Strategy, Reports and Model Approaches screens.

## Pre-flight checklist (do the morning of the demo)

- [ ] `git pull`; backend: `cd apps\api; uvicorn app.main:app` → http://127.0.0.1:8000/health/ returns OK.
- [ ] Frontend: `cd apps\web; npm run dev` → http://127.0.0.1:4173 loads Overview.
- [ ] Click every page in the side nav once; no errors in the browser console.
- [ ] Alex Turn Coach loads (first load takes ~20 s; open it before the demo to warm it up). It needs
      `data_sps/study/models/coach_llm.joblib`, which exists only on the SPS laptop, so **run the demo from that laptop.**
- [ ] Reports → Download PDF works.
- [ ] Zoom: share the **browser window**, test **Give remote control** to a teammate, turn off notifications.
- [ ] Close any window showing `data_sps/`, SQL, or real transcripts.
- [ ] Backup: a screen recording of the full run, plus the results PDF, in case anything fails live.

## Privacy rules for a recorded Zoom with people outside SPS

- Use the **demo corpus** (no `CALLINSIGHTS_DATA_DIR` in `.env`) for every transcript-level screen: drilldown, Ask CI,
  Solution Story.
- Real SPS data appears only as **aggregates** (counts, rates, effect sizes, issue and behavior names), as in the
  results report.
- The Turn Coach's **"suggested next line"** is taken from a real resolved SPS call, and regex masking does not remove
  spoken names. **Confirm with SPS before showing it**, or collapse that panel and show only the Do / Avoid lists.
- Do not open `data_sps/` files, the SQL server, or the LLM endpoint settings on screen.

## Likely questions and short answers

- **"Is this causal?"** It's adjusted observational evidence: agent habits, issue mix, call length, prior calls and
  the other behaviors are controlled for, it replicates on a later month, and the placebo test finds nothing. A live
  A/B pilot is the proposed next step.
- **"How do you know a call was resolved?"** Two independent labels that agree on ~80% of calls; results hold on both.
- **"Why is issue detection only 0.45 macro-F1?"** 12 overlapping payment topics and 45% multi-issue calls; it is still
  5× the original keyword rules (0.085), and the coach uses the issue *mix*, not a single label.
- **"Is every design-doc feature done?"** Yes. Voice-to-Insight and Call Simulation are on the **Call Simulator**
  page. Knowledge Graph and Insight Annotation are on the **Knowledge Graph** page. Smart Alerts are on
  **Monitoring**.
- **"What's AI-written vs yours?"** About half and half by our estimate: AI tools (Codex, Claude Code) drafted code,
  and we designed, reviewed, tested and integrated it. The experiments and analysis decisions are ours.
- **"Can the TA run it?"** Yes: the README builds and runs it on the demo corpus with Python 3.11+ and Node 20+.
