# Deploying IssueLens

The IssueLens web app is a single Streamlit app (`app.py`) on top of the `issuelens` package. Pick **one** option below.
The CLI, GitHub Action and Chrome extension need no hosting: see [F](#f-cli-github-action-and-chrome-extension-no-hosting-needed).
All options need the same two secrets:

| Secret | Required? | Where to get it |
|---|---|---|
| `GEMINI_API_KEY` | Yes, for AI analysis (demo samples work without it) | https://aistudio.google.com/apikey |
| `GITHUB_TOKEN` | **Yes for a public app** (see [Capacity](#capacity-100500-users)) | https://github.com/settings/personal-access-tokens, fine-grained token, *Public repositories (read-only)*, no extra permissions |

Optional settings (defaults shown) are documented in [`.env.example`](.env.example):
`GEMMA_MODEL=gemma-4-26b-a4b-it`, `GEMMA_FALLBACK_MODELS`, `CACHE_TTL_SECONDS=3600`,
`MAX_ANALYSES_PER_SESSION_PER_HOUR=10`, `MAX_CONCURRENT_AI_CALLS=4`, `ALLOW_USER_KEYS=true`, `DEBUG=0`.

> Never commit real keys. `.env` and `.streamlit/secrets.toml` are git-ignored.

---

## A. Streamlit Community Cloud (recommended, free)

1. Push this repo to GitHub (public or private).
2. Go to **https://share.streamlit.io** and sign in with GitHub.
3. Click **Create app** (or **New app**) and choose *Deploy a public app from GitHub*.
4. Fill in: **Repository** `MAYANKKONTEY/IssueLens`, **Branch** `main`, **Main file path** `app.py`.
   Optionally pick a nice subdomain under **App URL**.
5. Open **Advanced settings**:
   - **Python version**: 3.12
   - **Secrets**: paste the contents of [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) with your real values, e.g.
     ```toml
     GEMINI_API_KEY = "AIza..."
     GITHUB_TOKEN = "github_pat_..."
     ```
6. Click **Deploy**. The first build takes a few minutes. Later pushes to `main` redeploy automatically.
   Secrets can be changed any time in the app's **Settings → Secrets**.

**About "24/7":** Community Cloud puts apps to sleep after **12 hours without traffic**
(as documented at the time of writing). The next visitor sees a
*"This app has gone to sleep"* page and can click **"Yes, get this app back up!"**;
anyone with view access can do this, and it takes roughly 30–60 seconds. With steady
daily traffic it effectively stays up. Resources are shared and limited (about 0.7–2.7 GB RAM).

## B. Render (free or always-on paid)

The repo includes a Render Blueprint, [`render.yaml`](render.yaml) (Docker runtime, health check `/_stcore/health`).

1. Sign in at **https://dashboard.render.com** with GitHub.
2. **New → Blueprint**, select this repo, and confirm the `issuelens` service.
3. Render asks for `GEMINI_API_KEY` and `GITHUB_TOKEN` (they're marked `sync: false`, so they are never stored in git). Paste them and click **Apply**.
4. Wait for the build, then open the `https://issuelens-xxxx.onrender.com` URL.

- **Free plan:** the service spins down when idle; the first visit afterwards waits about a minute while it starts. 512 MB RAM.
- **Always on:** change `plan: free` to `plan: starter` in `render.yaml` (or in the dashboard). This is a paid plan.

## C. Docker (any VPS, Railway, Fly.io, Google Cloud Run, …)

```bash
docker build -t issuelens .
docker run -d --restart unless-stopped -p 8501:8501 \
  -e GEMINI_API_KEY=your_key -e GITHUB_TOKEN=your_token \
  --name issuelens issuelens
# or: cp .env.example .env  (edit it)  &&  docker run -d -p 8501:8501 --env-file .env issuelens
```

The image runs as a non-root user, listens on `$PORT` (default 8501, so hosts that
set `PORT` such as Railway or Cloud Run just work) and has a built-in health check.
Shortcuts: `make docker-build` and `make docker-run`.
Put HTTPS in front of it (Caddy, nginx, or the platform's load balancer) and make sure it
supports **WebSockets**, which Streamlit needs.

## D. Hugging Face Spaces (Docker SDK, free)

1. **https://huggingface.co/new-space**: choose **Docker** → *Blank*, hardware *CPU basic (free)*.
2. Push this repo's files to the Space's git repo. The Space's `README.md` must start with:
   ```yaml
   ---
   title: IssueLens
   sdk: docker
   app_port: 8501
   ---
   ```
3. Space **Settings → Variables and secrets**: add `GEMINI_API_KEY` and `GITHUB_TOKEN` as **Secrets**.
4. The Space builds from the `Dockerfile`. Free Spaces sleep after a period without visitors and wake on the next visit.

## E. GitHub Pages: in-browser version (free, never sleeps, no server)

The workflow `.github/workflows/pages.yml` publishes a build that runs **entirely in the visitor's browser**
(Python via [stlite](https://github.com/whitphx/stlite)/Pyodide) to `https://<user>.github.io/<repo>/`.

**No setup needed.** Every push to `main` builds the site and force-pushes it to the `gh-pages` branch, which
GitHub Pages serves. Watch it under the **Actions** tab,
workflow *Deploy web app*. On a fork, the first push of `gh-pages` switches Pages on; if it doesn't, pick that
branch in Settings → Pages once.

How it differs from the server version:
- **No secrets, ever.** Don't try to add server keys: anything in the page would be public. Visitors who want AI
  guides paste their own free Gemini key in the sidebar; it never leaves their browser except to Google.
- **GitHub quota is per visitor** (60 requests/hour each, about 10 analyses), so it scales to any number of visitors.
- **No shared cache**: each visitor computes their own results.
- **First load takes about 10–30 seconds** while the browser downloads Python; repeat visits are faster.

Build it locally with `python scripts/build_web.py _site`, then `python -m http.server -d _site 8000`.

---

## F. CLI, GitHub Action and Chrome extension (no hosting needed)

- **CLI:** `pipx install git+https://github.com/MAYANKKONTEY/IssueLens`, then `issuelens analyze owner/repo#123`.
  Keys come from the environment or a `.env` file in the current folder.
- **GitHub Action:** copy the workflow from the README into `.github/workflows/` of any repository. Add
  `GEMINI_API_KEY` under **Settings → Secrets and variables → Actions** for AI guides; without it the comment is the
  offline guide. The workflow needs `issues: write`.
- **Chrome extension:** load `extension/` unpacked (`chrome://extensions` → Developer mode → Load unpacked). By
  default it opens the GitHub Pages build; after deploying option A, set your `*.streamlit.app` URL in the
  extension's **Options** so guides use your server keys and shared cache. Publishing to the Chrome Web Store
  needs a developer account; upload the zip from `python scripts/build_extension.py`.

---

## Capacity (100–500 users)

- **`GITHUB_TOKEN` is mandatory.** Every visitor's request comes from *your server's* single IP.
  Without a token GitHub allows **60 requests/hour per IP**, which is used up by a handful of analyses.
  With a token it's **5,000 requests/hour**.
- **Caching:** repo/issue data and results are cached for `CACHE_TTL_SECONDS` (1 hour by default), so
  popular issues cost GitHub/Gemini calls only once per hour.
- **Per-session limits:** each browser session can run `MAX_ANALYSES_PER_SESSION_PER_HOUR` AI analyses (10),
  and at most `MAX_CONCURRENT_AI_CALLS` (4) Gemini calls run at once across the server. This protects
  your key from a single heavy user. Because opening a new session is free, `MAX_ANALYSES_PER_HOUR` (200)
  caps fresh analyses that use the server keys across the whole process (users who enter both of their
  own keys are exempt). Private repositories are always refused.
- **The real bottleneck is your Gemini API quota.** Free-tier keys have per-minute and per-day request limits
  (check yours in Google AI Studio). With `ALLOW_USER_KEYS=true`, visitors can paste their own key
  (used only for their session), which takes load off yours. The demo samples need no AI calls.
- **Memory:** Streamlit uses about 50–100 MB when idle plus a few MB per active session. A 512 MB instance
  handles dozens of simultaneous users. 100–500 users *per day* is fine on any of the free options above;
  hundreds of users *at the same moment* need a bigger paid instance.

## Post-deploy checklist

- [ ] `https://<your-app>/_stcore/health` returns `ok` (Render/Docker; on Community Cloud just load the page).
- [ ] The home page loads in the dark theme with no error banner.
- [ ] Run a **demo sample**. It should work even with no keys.
- [ ] Analyze a **live issue** (e.g. a recent open issue in a popular public repo). This confirms that `GITHUB_TOKEN` and `GEMINI_API_KEY` are set.
- [ ] Open it on your phone.
- [ ] `DEBUG` is `0` (no stack traces shown to visitors).
- [ ] Your keys are not in the repo: `git grep -n "AIza\|github_pat_\|ghp_"` prints nothing.
