# Creator Stats - free daily dashboard for all my YouTube & Instagram accounts

**Website:** `https://minshal852.github.io/creator-stats/`

3 times a day (07:17 AM, 03:17 PM, 09:17 PM Pakistan time) GitHub runs a small robot for free:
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

## If something breaks
The website shows a red box with the problem. Most common: an Instagram token expired → generate a new one and paste it into the secret again.
