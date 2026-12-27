# Creator Stats - free live dashboard for all my YouTube & Instagram accounts

**Website:** `https://minshal852.github.io/creator-stats/`

About every 15 minutes GitHub runs a small robot for free (one run stays on for about 5 hours, then starts the next; YouTube Analytics details refresh every 6 hours):
1. it reads the numbers of every account in `accounts.json` from the **official** YouTube and Instagram APIs,
2. saves today's row in the history files (each run updates today's row with the newest numbers, so every day keeps its final values) in [`data/`](data) (one row per day, kept forever),
3. rebuilds the website with charts, a table of every post and simple tips.

Everything is free: GitHub Actions + GitHub Pages + YouTube Data API + Instagram API.

## The history files (for any AI or Excel)
| File | One row per day with |
|---|---|
| `data/youtube/<channel>/channel.csv` | subscribers, total views, number of videos |
| `data/youtube/<channel>/videos.csv` | every video: views, likes, comments |
| `data/instagram/<account>/account.csv` | followers, reach, views, profile visits (yesterday) |
| `data/instagram/<account>/media.csv` | every post/Reel: views, reach, likes, comments, saves, shares, watch time |

To get an analysis from **any AI** (Claude, ChatGPT, Gemini...): give it this repo link or the `data` folder and the prompt in [`ANALYZE.md`](ANALYZE.md).

## Add another account
Edit `accounts.json`:
```json
"youtube":   [ { "name": "My 2nd channel", "handle": "@handle" } ],
"instagram": [ { "name": "my2ndinsta", "token_secret": "IG_TOKEN_2" } ]
```
YouTube needs nothing else. Each Instagram account needs its own token saved as a secret (`IG_TOKEN_2`, `IG_TOKEN_3` ... up to 5; add more lines in `.github/workflows/daily-stats.yml` for more).

## One-time setup (secrets: Settings → Secrets and variables → Actions → New repository secret)
| Secret | What | Where to get it (free) |
|---|---|---|
| `YOUTUBE_API_KEY` | key for public YouTube numbers | Google Cloud Console → new project → enable **YouTube Data API v3** → Credentials → **Create API key** |
| `IG_TOKEN_1` | token for Instagram account 1 | developers.facebook.com → My Apps → Create app → use case **"Manage messaging & content on Instagram"** (Instagram API with Instagram Login) → add your Instagram account → **Generate token** (long-lived, 60 days) |
| `GH_PAT` *(optional)* | lets the robot renew Instagram tokens itself | GitHub → Settings → Developer settings → Fine-grained token → this repo → **Secrets: Read and write** |

Instagram must be a **Professional** (Creator or Business) account. The Meta app can stay in Development mode because it only reads your own accounts.

Then: **Settings → Pages → Deploy from branch → `main` / `/docs`**, and **Actions → Daily stats → Run workflow** once.

## YouTube Analytics setup
Free, one time, about 5 minutes. It unlocks: % watched, retention graph per video, stayed vs swiped away,
where viewers find you (Shorts feed, search...), what people searched, age / gender / country, subscribers vs new people.

1. Open https://console.cloud.google.com/ and pick the **same project** you used for the YouTube API key.
2. Search **"YouTube Analytics API"** → **Enable**.
3. Left menu → **Google Auth Platform** (or "OAuth consent screen") → **Get started**.
   App name: `Creator Stats`, support email: your email, Audience: **External**, contact email: your email → Create.
4. **Audience** → **Test users → Add users** → add your own Gmail. Then press **Publish app** → Confirm
   (so the login does not expire after 7 days; only you use it, Google review is not needed).
5. **Clients → Create client** → type **Web application**, name `creator-stats`.
   Under **Authorised redirect URIs** add: `https://developers.google.com/oauthplayground` → Create.
   Keep the **Client ID** and **Client secret** window open.
6. Open https://developers.google.com/oauthplayground → gear icon ⚙ (top right) → tick **Use your own OAuth credentials** →
   paste the Client ID and Client secret.
7. In the left box "Input your own scopes" paste:
   `https://www.googleapis.com/auth/yt-analytics.readonly https://www.googleapis.com/auth/youtube.readonly`
   → **Authorize APIs** → choose your Google account → **choose the YouTube channel** (The Discovery Files) →
   if you see "Google hasn't verified this app": Advanced → Go to Creator Stats → Continue.
8. Press **Exchange authorization code for tokens** → copy the **Refresh token**.
9. In this repo: Settings → Secrets and variables → Actions → New repository secret, add three secrets:
   `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN_1` (the refresh token).
10. Actions → Daily stats → Run workflow. The new sections appear on the dashboard in ~2 minutes.

More channels: repeat step 7-8 choosing the other channel, save as `YT_REFRESH_TOKEN_2`, and put
`"analytics_secret": "YT_REFRESH_TOKEN_2"` on that channel in `accounts.json`.
Note: YouTube's analytics numbers are 2-3 days behind (same as YouTube Studio).

## If something breaks
The website shows a red box with the problem. Most common: an Instagram token expired → generate a new one and paste it into the secret again.
