# How to label the rollout set (T11)

You are the evaluator. Gemini's answers are scored against **your** labels, so label from the
text alone, as an analyst would. Don't run Ceteris on these first.

Open `evals/rollout/labels.csv` in Numbers, Excel or Google Sheets. For each row, read `text`
and fill in three columns. The `id` and `text` columns must stay unchanged.

## 1. `assignment_type`: how did people end up with the change?
Write exactly one of these words:

| Word | Use it when the text says… |
|---|---|
| `randomized` | chance decided who got it (A/B test, random 50%, randomly selected) |
| `opt_in` | people chose to turn it on or use it (beta feature, preference, setting) |
| `targeted` | the team chose who got it by a rule (certain wikis, logged-in users only, newcomers, a plan or region) |
| `staggered` | different groups got it on different dates, and the text is about that sequence |
| `unknown` | the text doesn't say how people were picked |

**If a text mixes several,** pick the one that best describes how the group being compared got the change, and say what's mixed in `notes`. For example, "random 50% of users, but only on 20 chosen wikis" is mixed.

## 2. `drivers`: what decided who got it?
- Only for `opt_in` and `targeted`. Leave it blank for `randomized` and `unknown`.
- Use short snake_case words separated by `;`, for example `wiki; logged_in` or `edit_count`.
- For `opt_in`, the driver is usually the person's own choice. Write `self_selection`, plus anything else that limited who could opt in.

## 3. `confidence`: `sure` or `unsure`
`unsure` rows are reported separately, so hard cases don't hide behind easy ones.

## `notes` (optional)
Anything odd: a mixed design, missing context, or a text that is really about something else.

---

**Source and licence:** all 30 texts are verbatim paragraphs from MediaWiki.org project pages (Wikimedia Foundation teams), licensed **CC BY-SA 4.0**, from "MediaWiki.org contributors". The URL and page revision for each item are in `items.jsonl`. The only cleaning was removing link and image markup (`extract_candidates.py`).

**Known limit:** every item comes from one organisation and one product type (wikis). The results won't show how well Gemini reads a SaaS company's release notes. A second set from other openly licensed sources is a follow-up.
