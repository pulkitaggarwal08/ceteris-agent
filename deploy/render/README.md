# Putting the web version on Render (free)

This takes about ten minutes, and you do it in your own browser. Nobody else types your key.

1. Go to render.com and sign up with **GitHub**. No card is needed for the free plan.
2. When Render asks which repositories it may see, allow **ceteris**. The repository stays private.
3. In Render, choose **New > Blueprint**, pick **ceteris**, and keep the branch **site-launch**.
4. Render reads `render.yaml` and shows one service, **ceteris**, on the **Free** plan. It asks for
   **GEMINI_API_KEY**: paste your Gemini key into Render's box.
5. Choose **Apply**. The first build takes 5 to 10 minutes.
6. When it says **Live**, open the address it shows (like `https://ceteris-xxxx.onrender.com`) and send it to Claude,
   so the site's "Try it on the web" button can point there.

## Good to know
- After 15 minutes with no visitors it sleeps; the next visitor waits about a minute.
- Settings live in the service's **Environment** tab. For example, `CETERIS_HOSTED_CALLS_PER_DAY` (500) caps model
  calls per day, and `CETERIS_HOSTED_UPLOADS` (false) keeps visitors' own files out.
- New code doesn't deploy by itself. Use **Manual Deploy > Deploy latest commit** after an update.
