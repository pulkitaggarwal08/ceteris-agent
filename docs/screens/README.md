# Screens, for the owner's sign-off (launch roadmap P4.6)

Taken on 18 Nov 2026 in the app's built-in browser at 1280 × 900, except the last, which is at phone width
(375 px).

**How these were made:**
- Each screen ran on a local test server that uses a **scripted AI model** (no real model call) and simulated
  data, or a small made-up workspace. So the answers shown are what the scripted model was set up to produce.
- The answer screens (02–04, 08) are the smart-search scenario, a launch to two markets on a date, which Ceteris
  refuses here.
- Review 2 in the Past reviews list (07) has the checkout question with the smart-search answer, because the
  scripted model always plays the same script.

| File | Screen | What to look at |
|---|---|---|
| 01-ask-simulated | Ask, simulated company | The three examples in order (random test, refusal, dated launch), each with a one-line note |
| 02-ask-answer | Ask, after a run | The refusal headline (no held-back number), "Saved to Past reviews", the export link, Other metrics |
| 03-ask-assumptions | Ask, lower down | What it assumed, Also found, What would settle it |
| 04-ask-other-metrics | Other metrics checked | The one line about several metrics; refused readings without numbers |
| 05-plan-form | Before you launch | The form; "No AI is used on this screen" |
| 06-plan-result | A plan's result | Answerable or not, by which comparison, smallest holdout, what to log, what would make it unanswerable |
| 07-past-reviews | Past reviews | Plans and reviews in one list |
| 08-review-open | One saved review | Export as a page, Ask this again |
| 09-analyse-step-by-step | The guided flow | Unchanged in this phase |
| 10-track-record | Track record on real data | Unchanged in this phase |
| 11-how-it-works | How it works | Taken before one fix: it still says "Gemini suggests"; the page now says "The AI model suggests" |
| 12-your-data | Your data | Workspaces, with the one in use marked |
| 13-your-data-add | 1 · Add your data | |
| 14-your-data-columns | 2 · What do these columns mean? | Suggested meanings are marked until accepted (fixed today: the marker was cut off) |
| 15-your-data-exposure-log | Which table logs who saw which feature? | Column mapping without renaming; control labels |
| 16-your-data-ready | 3 · Ready | What Ceteris can check; questions built from the schema |
| 17-ask-your-workspace | Ask on your own workspace | The workspace's own suggested question (fixed today: it showed the simulated company's) |
| 18-phone-plan-refusal | Before you launch, at phone width | A plain refusal when the data has too little history (the wording has been improved since: it now gives the number of days) |

**Not shown:**
- the "Working on it" state during a run, which a scripted run is too fast to capture;
- a run where the fallback model answered;
- an exported page;
- the random-test scenario answering with the live model.
