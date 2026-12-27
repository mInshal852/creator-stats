"""Creator Stats collector - runs every 15 minutes (GitHub Actions) and saves a snapshot of every account.

Free official APIs only:
  * YouTube Data API v3 (one free API key)            -> channel + every video's public numbers
  * Instagram API with Instagram Login (free token)   -> account + every post/Reel's numbers & insights

History is APPENDED (one row per day) to plain CSV files in /data so any AI or spreadsheet can read it.
Then build_dashboard.py turns the history into docs/data/dashboard.json for the website.
"""
import csv, json, os, re, sys, time, datetime as dt, urllib.parse, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
UA = 'creator-stats/1.0 (+github actions)'
TODAY = os.environ.get('STATS_DATE') or dt.datetime.now(dt.timezone.utc).date().isoformat()
WARN = []


def log(*a):
    print(*a, flush=True)


def get(url, params=None, tries=3):
    if params:
        url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params)
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors='ignore')[:400]
            if e.code in (429, 500, 502, 503) and k < tries - 1:
                time.sleep(3 * (k + 1)); continue
            raise RuntimeError(f'HTTP {e.code}: {body}')
        except Exception:
            if k < tries - 1:
                time.sleep(3); continue
            raise


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'account'


def write_rows(path, fields, rows, key_fields=('date',)):
    """Upsert today's rows: keep all old rows except ones with the same key (re-run safe)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = []
    if os.path.exists(path):
        with open(path, newline='', encoding='utf-8') as f:
            old = list(csv.DictReader(f))
    newkeys = {tuple(str(r.get(k, '')) for k in key_fields) for r in rows}
    keep = [r for r in old if tuple(str(r.get(k, '')) for k in key_fields) not in newkeys]
    allf = list(fields) + [k for k in (old[0].keys() if old else []) if k not in fields]
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=allf, extrasaction='ignore')
        w.writeheader()
        for r in keep + rows:
            w.writerow(r)


# ----------------------------------------------------------------------------- YouTube
def iso_dur(s):
    m = re.match(r'P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', s or '')
    if not m: return 0
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def collect_youtube(acc, key):
    base = 'https://www.googleapis.com/youtube/v3/'
    q = {'part': 'snippet,statistics,contentDetails', 'key': key}
    if acc.get('channel_id'): q['id'] = acc['channel_id']
    else: q['forHandle'] = acc['handle'].lstrip('@')
    ch = get(base + 'channels', q).get('items', [])
    if not ch: raise RuntimeError(f"YouTube channel not found: {acc.get('handle') or acc.get('channel_id')}")
    ch = ch[0]; st = ch['statistics']
    name = acc.get('name') or ch['snippet']['title']
    folder = os.path.join(DATA, 'youtube', slug(acc.get('id') or name))
    meta = {'platform': 'youtube', 'name': name, 'handle': ch['snippet'].get('customUrl', acc.get('handle', '')),
            'channel_id': ch['id'], 'url': f"https://www.youtube.com/channel/{ch['id']}",
            'avatar': ch['snippet'].get('thumbnails', {}).get('default', {}).get('url', '')}
    write_rows(os.path.join(folder, 'channel.csv'), ['date', 'subscribers', 'total_views', 'video_count'],
               [{'date': TODAY, 'subscribers': st.get('subscriberCount', ''), 'total_views': st.get('viewCount', 0),
                 'video_count': st.get('videoCount', 0)}])
    # every upload
    uploads = ch['contentDetails']['relatedPlaylists']['uploads']; ids = []; tok = None
    while True:
        p = {'part': 'contentDetails', 'playlistId': uploads, 'maxResults': 50, 'key': key}
        if tok: p['pageToken'] = tok
        r = get(base + 'playlistItems', p)
        ids += [i['contentDetails']['videoId'] for i in r.get('items', [])]
        tok = r.get('nextPageToken')
        if not tok or len(ids) >= 500: break
    rows = []
    for i in range(0, len(ids), 50):
        r = get(base + 'videos', {'part': 'snippet,statistics,contentDetails', 'id': ','.join(ids[i:i + 50]), 'key': key})
        for v in r.get('items', []):
            s = v.get('statistics', {}); dur = iso_dur(v['contentDetails'].get('duration'))
            rows.append({'date': TODAY, 'video_id': v['id'], 'title': v['snippet']['title'],
                         'published_at': v['snippet']['publishedAt'], 'duration_s': dur,
                         'is_short': int(dur <= 180),
                         'views': s.get('viewCount', 0), 'likes': s.get('likeCount', ''), 'comments': s.get('commentCount', '')})
    write_rows(os.path.join(folder, 'videos.csv'),
               ['date', 'video_id', 'title', 'published_at', 'duration_s', 'is_short', 'views', 'likes', 'comments'],
               rows, key_fields=('date', 'video_id'))
    json.dump(meta, open(os.path.join(folder, 'meta.json'), 'w'), indent=1)
    log(f'  YouTube {name}: {st.get("subscriberCount")} subs, {len(rows)} videos')
    return folder



# ----------------------------------------------------------------------------- YouTube Analytics (owner only, free, needs OAuth)
YTA = 'https://youtubeanalytics.googleapis.com/v2/reports'


def post(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={'User-Agent': UA})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'HTTP {e.code}: {e.read().decode(errors="ignore")[:300]}')


def yt_access_token(refresh):
    clean = lambda x: ''.join((x or '').split()).strip('"\'')   # remove spaces / new lines / quotes from pasted secrets
    r = post('https://oauth2.googleapis.com/token', {'client_id': clean(os.environ.get('YT_CLIENT_ID')),
             'client_secret': clean(os.environ.get('YT_CLIENT_SECRET')), 'refresh_token': clean(refresh), 'grant_type': 'refresh_token'})
    return r['access_token']


def yta(tok, **q):
    q.setdefault('ids', 'channel==MINE'); q.setdefault('endDate', TODAY)
    url = YTA + '?' + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Authorization': 'Bearer ' + tok})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'HTTP {e.code}: {e.read().decode(errors="ignore")[:300]}')
    cols = [c['name'] for c in d.get('columnHeaders', [])]
    return [dict(zip(cols, row)) for row in d.get('rows', []) or []]


ANALYTICS_EVERY_H = 6   # YouTube's detailed numbers are 2-3 days behind, so no need to ask every 15 minutes


def analytics_due(folder):
    if os.environ.get('FULL_RUN'): return True
    try:
        last = dt.datetime.fromisoformat(json.load(open(os.path.join(folder, 'analytics.json')))['updated_at'])
        return dt.datetime.now(dt.timezone.utc) - last >= dt.timedelta(hours=ANALYTICS_EVERY_H)
    except Exception:
        return True   # never collected, or the last try had a problem


def collect_youtube_analytics(acc, folder, refresh):
    """Retention, % viewed, traffic sources, search terms, who watches. Data from YouTube lags ~2 days."""
    tok = yt_access_token(refresh)
    since = '2015-01-01'; d28 = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=28)).isoformat()
    out = {'updated': TODAY}; warned = len(WARN)
    def safe(name, fn):
        try: out[name] = fn()
        except Exception as e: WARN.append(f"YouTube Analytics {acc.get('name')}: {name}: {e}")
    # per video, lifetime
    safe('videos', lambda: yta(tok, startDate=since, dimensions='video', sort='-views', maxResults=200,
         metrics='views,engagedViews,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,shares'))
    # where viewers found the videos (last 28 days)
    safe('traffic', lambda: yta(tok, startDate=d28, dimensions='insightTrafficSourceType', sort='-views', metrics='views,estimatedMinutesWatched'))
    # what people typed in YouTube search (last 28 days)
    safe('search_terms', lambda: yta(tok, startDate=d28, dimensions='insightTrafficSourceDetail', filters='insightTrafficSourceType==YT_SEARCH',
         sort='-views', maxResults=25, metrics='views'))
    # who watches
    safe('age_gender', lambda: yta(tok, startDate=d28, dimensions='ageGroup,gender', metrics='viewerPercentage'))
    safe('countries', lambda: yta(tok, startDate=d28, dimensions='country', sort='-views', maxResults=10, metrics='views'))
    safe('devices', lambda: yta(tok, startDate=d28, dimensions='deviceType', metrics='views'))
    safe('subscribed', lambda: yta(tok, startDate=d28, dimensions='subscribedStatus', metrics='views,averageViewPercentage'))
    # daily channel numbers (last 90 days)
    safe('daily', lambda: yta(tok, startDate=(dt.date.fromisoformat(TODAY) - dt.timedelta(days=90)).isoformat(), dimensions='day', sort='day',
         metrics='views,engagedViews,estimatedMinutesWatched,averageViewPercentage,subscribersGained,subscribersLost'))
    # lifetime totals before the 90-day window (so the charts can start from the right number)
    w0 = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=90))
    safe('before', lambda: yta(tok, startDate=since, endDate=(w0 - dt.timedelta(days=1)).isoformat(), metrics='views,subscribersGained,subscribersLost'))
    # retention curve (how many are still watching at each moment) for the newest 15 videos
    ret = {}
    vids = [r['video_id'] for r in rows_for(os.path.join(folder, 'videos.csv'))][:15]
    for v in vids:
        try:
            r = yta(tok, startDate=since, dimensions='elapsedVideoTimeRatio', filters=f'video=={v}',
                    metrics='audienceWatchRatio,relativeRetentionPerformance')
            if r: ret[v] = [[round(x['elapsedVideoTimeRatio'], 2), round(x['audienceWatchRatio'], 3), round(x.get('relativeRetentionPerformance') or 0, 3)] for x in r]
        except Exception:
            pass
    out['retention'] = ret
    # the same breakdowns for each recent video (shown when a video is clicked)
    d60 = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=60)).isoformat()
    pv = {}
    for v in vids:
        one = {}
        def add(name, **q):
            try: one[name] = yta(tok, **q)
            except Exception: pass
        f = f'video=={v}'
        add('traffic', startDate=since, dimensions='insightTrafficSourceType', filters=f, sort='-views', metrics='views,averageViewPercentage')
        add('search_terms', startDate=since, dimensions='insightTrafficSourceDetail', filters=f + ';insightTrafficSourceType==YT_SEARCH', sort='-views', maxResults=15, metrics='views')
        add('subscribed', startDate=since, dimensions='subscribedStatus', filters=f, metrics='views,averageViewPercentage')
        add('countries', startDate=since, dimensions='country', filters=f, sort='-views', maxResults=6, metrics='views')
        add('age_gender', startDate=since, dimensions='ageGroup,gender', filters=f, metrics='viewerPercentage')
        add('daily', startDate=d60, dimensions='day', filters=f, sort='day', metrics='views,engagedViews,averageViewPercentage,subscribersGained')
        pv[v] = one
    out['per_video'] = pv
    if len(WARN) == warned: out['updated_at'] = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')   # with problems: try again next run
    json.dump(out, open(os.path.join(folder, 'analytics.json'), 'w'), indent=0)
    # keep a daily history of the per-video numbers too (any AI can read it)
    write_rows(os.path.join(folder, 'video_analytics.csv'),
               ['date', 'video_id', 'views', 'engagedViews', 'estimatedMinutesWatched', 'averageViewDuration', 'averageViewPercentage', 'subscribersGained', 'shares'],
               [{'date': TODAY, 'video_id': r.get('video'), **{k: r.get(k, '') for k in ('views', 'engagedViews', 'estimatedMinutesWatched',
                 'averageViewDuration', 'averageViewPercentage', 'subscribersGained', 'shares')}} for r in out.get('videos', [])],
               key_fields=('date', 'video_id'))
    log(f"  YouTube Analytics {acc.get('name')}: {len(out.get('videos', []))} videos, {len(ret)} retention curves")


def rows_for(path):
    if not os.path.exists(path): return []
    with open(path, newline='', encoding='utf-8') as f:
        rs = [r for r in csv.DictReader(f) if r['date'] == TODAY]
    return sorted(rs, key=lambda r: r.get('published_at', ''), reverse=True)

# ----------------------------------------------------------------------------- Instagram
IG = 'https://graph.instagram.com/v22.0/'


def ig_insight(obj_id, metrics, token, extra=None):
    """Ask for each metric separately so one unsupported metric never breaks the rest."""
    out = {}
    for m in metrics:
        try:
            p = {'metric': m, 'access_token': token}
            if extra: p.update(extra)
            r = get(IG + f'{obj_id}/insights', p, tries=1)
            for d in r.get('data', []):
                val = d.get('total_value', {}).get('value') if 'total_value' in d else (d.get('values') or [{}])[-1].get('value')
                out[d['name']] = val
        except Exception:
            pass
    return out


def collect_instagram(acc, token):
    me = get(IG + 'me', {'fields': 'user_id,username,name,followers_count,follows_count,media_count,profile_picture_url',
                         'access_token': token})
    name = acc.get('name') or me.get('username')
    folder = os.path.join(DATA, 'instagram', slug(acc.get('id') or name))
    yday = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=1))
    since = int(dt.datetime.combine(yday, dt.time(0), dt.timezone.utc).timestamp())
    ins = ig_insight('me', ['reach', 'views', 'profile_views', 'accounts_engaged', 'total_interactions', 'follower_count'], token,
                     {'period': 'day', 'metric_type': 'total_value', 'since': since, 'until': since + 86400})
    write_rows(os.path.join(folder, 'account.csv'),
               ['date', 'followers', 'following', 'media_count', 'reach_day', 'views_day', 'profile_views_day', 'accounts_engaged_day', 'interactions_day'],
               [{'date': TODAY, 'followers': me.get('followers_count', ''), 'following': me.get('follows_count', ''),
                 'media_count': me.get('media_count', ''), 'reach_day': ins.get('reach', ''), 'views_day': ins.get('views', ''),
                 'profile_views_day': ins.get('profile_views', ''), 'accounts_engaged_day': ins.get('accounts_engaged', ''),
                 'interactions_day': ins.get('total_interactions', '')}])
    rows = []; url = IG + 'me/media'
    p = {'fields': 'id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count,thumbnail_url,media_url',
         'limit': 50, 'access_token': token}
    pages = 0
    while url and pages < 6:
        r = get(url, p); p = None; pages += 1
        for m in r.get('data', []):
            reel = m.get('media_product_type') == 'REELS'
            mets = ['views', 'reach', 'saved', 'shares', 'total_interactions', 'reposts', 'follows', 'profile_visits'] + (['ig_reels_avg_watch_time', 'ig_reels_video_view_total_time', 'reels_skip_rate'] if reel else [])
            mi = ig_insight(m['id'], mets, token)
            cap = (m.get('caption') or '').replace('\n', ' ')
            rows.append({'date': TODAY, 'media_id': m['id'], 'caption': cap[:140], 'type': m.get('media_product_type') or m.get('media_type'),
                         'published_at': m.get('timestamp', ''), 'permalink': m.get('permalink', ''),
                         'thumbnail': m.get('thumbnail_url') or m.get('media_url') or '',
                         'likes': m.get('like_count', ''), 'comments': m.get('comments_count', ''),
                         'views': mi.get('views', ''), 'reach': mi.get('reach', ''), 'saves': mi.get('saved', ''),
                         'shares': mi.get('shares', ''), 'interactions': mi.get('total_interactions', ''),
                         'avg_watch_ms': mi.get('ig_reels_avg_watch_time', ''), 'total_watch_ms': mi.get('ig_reels_video_view_total_time', ''),
                         'skip_rate': mi.get('reels_skip_rate', ''), 'reposts': mi.get('reposts', ''), 'follows': mi.get('follows', ''), 'profile_visits': mi.get('profile_visits', '')})
        url = r.get('paging', {}).get('next')
    write_rows(os.path.join(folder, 'media.csv'),
               ['date', 'media_id', 'caption', 'type', 'published_at', 'permalink', 'thumbnail', 'likes', 'comments', 'views', 'reach',
                'saves', 'shares', 'interactions', 'avg_watch_ms', 'total_watch_ms', 'skip_rate', 'reposts', 'follows', 'profile_visits'], rows, key_fields=('date', 'media_id'))
    aud = {'updated': TODAY}
    w28 = {'period': 'day', 'metric_type': 'total_value', 'since': since - 27 * 86400, 'until': since + 86400}
    for key, metric, bd in (('follow_type_views', 'views', 'follow_type'), ('follow_type_reach', 'reach', 'follow_type'),
                            ('surface_views', 'views', 'media_product_type')):
        try:
            r = get(IG + 'me/insights', {'metric': metric, 'breakdown': bd, 'access_token': token, **w28}, tries=1)
            res = (r['data'][0]['total_value'].get('breakdowns') or [{}])[0].get('results', [])
            aud[key] = {x['dimension_values'][0]: x['value'] for x in res}
        except Exception:
            pass
    for bd in ('age', 'gender', 'country', 'city'):
        try:
            r = get(IG + 'me/insights', {'metric': 'follower_demographics', 'period': 'lifetime', 'metric_type': 'total_value',
                                          'timeframe': 'this_month', 'breakdown': bd, 'access_token': token}, tries=1)
            res = (r['data'][0]['total_value'].get('breakdowns') or [{}])[0].get('results', [])
            aud['followers_' + bd] = {x['dimension_values'][0]: x['value'] for x in res}
        except Exception:
            pass   # Instagram only shows this after 100 followers
    json.dump(aud, open(os.path.join(folder, 'audience.json'), 'w'), indent=0)
    meta = {'platform': 'instagram', 'name': name, 'handle': '@' + me.get('username', ''),
            'url': f"https://www.instagram.com/{me.get('username', '')}/", 'avatar': me.get('profile_picture_url', '')}
    json.dump(meta, open(os.path.join(folder, 'meta.json'), 'w'), indent=1)
    log(f'  Instagram {name}: {me.get("followers_count")} followers, {len(rows)} posts')


def refresh_ig_token(token):
    """Long-lived Instagram tokens last 60 days; refreshing daily keeps them alive. Returns the token to keep."""
    try:
        r = get('https://graph.instagram.com/refresh_access_token', {'grant_type': 'ig_refresh_token', 'access_token': token}, tries=1)
        return r.get('access_token') or token
    except Exception as e:
        WARN.append(f'Instagram token refresh failed: {e}')
        return token


def main():
    cfg = json.load(open(os.path.join(ROOT, 'accounts.json')))
    ok = 0; new_tokens = {}
    yt_key = os.environ.get('YOUTUBE_API_KEY', '')
    for acc in cfg.get('youtube', []):
        try:
            if not yt_key: raise RuntimeError('YOUTUBE_API_KEY secret is missing')
            folder = collect_youtube(acc, yt_key); ok += 1
        except Exception as e:
            WARN.append(f"YouTube {acc.get('name') or acc.get('handle')}: {e}"); continue
        ref = os.environ.get(acc.get('analytics_secret', 'YT_REFRESH_TOKEN_1'), '')
        if ref and os.environ.get('YT_CLIENT_ID') and analytics_due(folder):
            try: collect_youtube_analytics(acc, folder, ref)
            except Exception as e: WARN.append(f"YouTube Analytics {acc.get('name')}: {e}")
    for acc in cfg.get('instagram', []):
        sec = acc.get('token_secret', 'IG_TOKEN_1'); tok = os.environ.get(sec, '')
        try:
            if not tok: raise RuntimeError(f'{sec} secret is missing')
            collect_instagram(acc, tok); ok += 1
            nt = refresh_ig_token(tok)
            if nt != tok: new_tokens[sec] = nt
        except Exception as e:
            WARN.append(f"Instagram {acc.get('name') or sec}: {e}")
    if new_tokens and os.environ.get('GITHUB_OUTPUT'):
        json.dump(new_tokens, open(os.path.join(ROOT, '.new_tokens.json'), 'w'))
    os.makedirs(DATA, exist_ok=True)
    json.dump({'date': TODAY, 'accounts_ok': ok, 'warnings': WARN}, open(os.path.join(DATA, 'last_run.json'), 'w'), indent=1)
    for w in WARN: log('WARNING:', w)
    log(f'done: {ok} account(s) saved for {TODAY}')


if __name__ == '__main__':
    main()
