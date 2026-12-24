# Running the website on Render (free)

## Put it up the first time
1. Sign up at render.com with **GitHub**. The free plan needs no card.
2. Choose **New > Blueprint**, pick the repository and branch, and paste a Gemini key when it asks for
   **GEMINI_API_KEY**. Only the made-up shop uses it; `/check` doesn't.
3. Choose **Apply**. The first build takes 5 to 10 minutes.

## Put a new version up
New code doesn't go live by itself. Push the public repository first and wait for its checks to pass (they run the
Python version the image uses), because the website links to it. Then choose **Manual Deploy > Deploy latest commit**. Then check, in this order:
1. `/healthz` answers, and `/check` opens.
2. `/check?try=picked`, then **Check my launch**: "The launch raised renewal by 5.7 points."
3. `/check?try=everybody`: "Orders came in about 10% above the usual trend, more than usual."
4. One file of your own near the limit (5 MB or 50,000 rows). Do it once straight after the site wakes: that is the
   slowest case. Time it, and look at **Events** for a restart: "Ran out
   of memory" means the limits in `check_api.py` and `check.py` are too high for the plan.

**Something is broken?** In **Deploys**, choose the last good one and **Rollback**. Nothing is stored between
versions, so there is nothing to undo.

## See whether anybody uses it (once a week)
Open **Logs** and search for one of these. Render's free plan keeps logs for 7 days, so note the numbers each week.

| Search for | It means |
|---|---|
| `"ceteris": "page_opened"` | Somebody opened `/check` (search engines and link previews count too) |
| `"ceteris": "file_opened", "example": false` | **Somebody added their own file** |
| `"ceteris": "check"` with `"example": false` | They got as far as an answer |
| `"ceteris": "useful", "yes": true` | They said it was useful |
| `"ceteris": "feedback"` | What they wrote to you |
| `"ceteris": "stopped"` | A file or answer couldn't be used; `why` says the reason. The same reason several times is the next thing to fix |
| `"ceteris": "busy"` | Somebody had to wait. The page retries by itself |
| `"ceteris": "check_failed"` | A crash: a bug to fix. The line has only the type of error, never the data |

## Good to know
- **It sleeps** after 15 minutes without visitors, and the next one waits about a minute. The free plan gives 750 hours
  a month for all your free services together, and one service that never sleeps uses up to 744. Visiting it by a timer
  to keep it awake is possible for a launch day; if you run another free service, both can be suspended.
- **Settings** are in the **Environment** tab. `CETERIS_HOSTED_CALLS_PER_DAY` (500) caps the shop's AI calls a day.
  Leave `CETERIS_HOSTED_UPLOADS` at `false`: `/check` works without it.
- **Too slow or too small?** The next plan up has more memory and never sleeps. Check its price on Render first.
