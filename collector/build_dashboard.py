"""Turns the CSV history in /data into docs/data/dashboard.json (what the website shows) and smart tips."""
import csv, json, os, glob, statistics as stt, datetime as dt
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
OUT = os.path.join(ROOT, 'docs', 'data', 'dashboard.json')
DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
PKT = dt.timezone(dt.timedelta(hours=5))   # show posting times in Pakistan time


def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None


def rows(path):
    if not os.path.exists(path): return []
    with open(path, newline='', encoding='utf-8') as f: return list(csv.DictReader(f))


def at_or_before(series, dates, target):
    """value on the latest date <= target"""
    best = None
    for d, v in zip(dates, series):
        if d <= target and v is not None: best = v
    return best


def deltas(dates, vals):
    if not dates: return {}
    last_d = dates[-1]; last = vals[-1]; out = {}
    for k, n in (('d1', 1), ('d7', 7), ('d30', 30)):
        tgt = (dt.date.fromisoformat(last_d) - dt.timedelta(days=n)).isoformat()
        prev = at_or_before(vals, dates, tgt)
        if n == 1 and (tgt not in dates or vals[dates.index(tgt)] is None): prev = None
        if prev is None and n > 1 and tgt < dates[0] and vals[0] is not None and vals[0] == 0: prev = 0   # new channel: count from zero   # 'today' only when yesterday was saved
        out[k] = None if prev is None or last is None else last - prev
    return out


def fill_from_analytics(dates, subs, tv, daily, before=None):
    """YouTube Analytics gives 90 days of daily views / subscribers. Use it so the charts are full from day one.
    Days YouTube has not processed yet (it is 2-3 days behind) stay empty until the next update fills them."""
    if not daily or not dates: return dates, subs, tv, {}
    b = (before or [{}])[0] if before else {}
    base_v = b.get('views') or 0; base_s = (b.get('subscribersGained') or 0) - (b.get('subscribersLost') or 0)
    ad = {r['day']: r for r in daily}
    snap = {d: (s, t) for d, s, t in zip(dates, subs, tv)}
    start = dt.date.fromisoformat(min(min(ad), dates[0])); end = dt.date.fromisoformat(max(dates))
    nd, ns, nt, vday, sday, pct = [], [], [], [], [], []
    cv, cs = base_v, base_s; prev = None
    d = start
    while d <= end:
        k = d.isoformat(); r = ad.get(k)
        if r:
            cv += r.get('views') or 0; cs += (r.get('subscribersGained') or 0) - (r.get('subscribersLost') or 0)
        if k in snap:
            s_, t_ = snap[k]
        elif r and k < dates[0]:
            s_, t_ = max(0, cs), cv
        else:
            s_, t_ = None, None
        nd.append(k); ns.append(s_); nt.append(t_)
        if r:
            vday.append(r.get('views')); sday.append((r.get('subscribersGained') or 0) - (r.get('subscribersLost') or 0))
            pct.append(round(r.get('averageViewPercentage') or 0, 1) if r.get('views') else None)
        else:
            ok = prev is not None and nt[-1] is not None and nt[-2] is not None
            vday.append(max(0, nt[-1] - nt[-2]) if ok else None)
            sday.append(ns[-1] - ns[-2] if ok and ns[-1] is not None and ns[-2] is not None else None); pct.append(None)
        prev = k; d += dt.timedelta(days=1)
    # start the charts when the channel became active (skip a long flat line of zeros)
    first = next((i for i in range(len(nd)) if (vday[i] or 0) > 0 or (ns[i] or 0) > 0), 0)
    k = max(0, first - 2)
    return nd[k:], ns[k:], nt[k:], {'views_day': vday[k:], 'subs_day': sday[k:], 'pct_day': pct[k:]}


def build_posts(prow, idf, viewf, extra):
    by = defaultdict(list)
    for r in prow: by[r[idf]].append(r)
    posts = []
    for pid, rs in by.items():
        rs.sort(key=lambda r: r['date']); last = rs[-1]
        p = {'id': pid, 'published': last.get('published_at', ''), 'views': num(last.get(viewf)) or 0,
             'likes': num(last.get('likes')), 'comments': num(last.get('comments')),
             'hist': {'dates': [r['date'] for r in rs], 'views': [num(r.get(viewf)) for r in rs]}}
        for k, src in extra.items():
            p[k] = num(last.get(src)) if k not in ('title', 'url', 'type', 'thumb') else last.get(src, '')
        if len(rs) >= 2:
            # views gained in the last day / last 7 days
            p['gain1'] = (p['views'] - (num(rs[-2].get(viewf)) or 0))
            t7 = (dt.date.fromisoformat(rs[-1]['date']) - dt.timedelta(days=7)).isoformat()
            v7 = at_or_before(p['hist']['views'], p['hist']['dates'], t7)
            p['gain7'] = None if v7 is None else p['views'] - v7
        posts.append(p)
    posts.sort(key=lambda p: p['published'], reverse=True)
    return posts


def eng_rate(p):
    v = p.get('views') or 0
    if v < 50: return None
    e = sum(x or 0 for x in (p.get('likes'), p.get('comments'), p.get('saves'), p.get('shares')))
    return e / v


def tips(acc):
    """Simple, honest rules. Each tip = (level, text). level: good / warn / info / idea"""
    out = []; posts = acc['posts']; plat = 'Instagram' if acc['platform'] == 'instagram' else 'YouTube'
    unit = 'followers' if acc['platform'] == 'instagram' else 'subscribers'
    d = acc['deltas']
    if d.get('d7') is not None:
        if d['d7'] > 0: out.append(('good', f"+{int(d['d7'])} {unit} in the last 7 days. Keep the same posting rhythm."))
        elif d['d7'] < 0: out.append(('warn', f"{int(d['d7'])} {unit} in the last 7 days. Check which recent post made people unfollow."))
        else: out.append(('info', f'No {unit} change in 7 days. Try a stronger hook in the first 2 seconds.'))
    now = dt.datetime.now(dt.timezone.utc)
    pub = [p for p in posts if p['published']]
    if pub:
        last = max(dt.datetime.fromisoformat(p['published'].replace('Z', '+00:00').replace('+0000', '+00:00')) for p in pub)
        gap = (now - last).days
        if gap >= 3: out.append(('warn', f'No new post for {gap} days. Daily posting grows faster: aim for 1 post a day.'))
        wk = sum(1 for p in pub if (now - dt.datetime.fromisoformat(p['published'].replace('Z', '+00:00').replace('+0000', '+00:00'))).days < 7)
        out.append(('info', f'{wk} post(s) in the last 7 days.'))
    recent = [p for p in posts[:12] if p['views']]
    if len(recent) >= 4:
        med = stt.median(p['views'] for p in recent)
        top = max(recent, key=lambda p: p['views'])
        out.append(('idea', f"Best recent post: \"{(top.get('title') or '')[:60]}\" with {int(top['views']):,} views "
                            f"({top['views'] / max(med, 1):.1f}x your usual). Make more on this topic / with this hook."))
        for p in recent[:5]:
            age = (now - dt.datetime.fromisoformat(p['published'].replace('Z', '+00:00').replace('+0000', '+00:00'))).days if p['published'] else 0
            if age >= 2 and p['views'] < 0.5 * med:
                out.append(('warn', f"Low reach: \"{(p.get('title') or '')[:50]}\" has {int(p['views']):,} views, less than half your usual "
                                    f"({int(med):,}). Check the first 2 seconds, the cover and the caption."))
                break
    ers = [(eng_rate(p), p) for p in recent if eng_rate(p) is not None]
    if len(ers) >= 4:
        avg = stt.mean(e for e, _ in ers)
        out.append(('info', f'Average engagement: {avg * 100:.1f}% (likes + comments + saves + shares per view). '
                            + ('Good.' if avg >= 0.05 else 'Ask a question in the video and pin a comment to raise it.')))
    # best day / hour to post (needs enough posts)
    if len(pub) >= 6:
        byday = defaultdict(list); byhr = defaultdict(list)
        for p in pub:
            t = dt.datetime.fromisoformat(p['published'].replace('Z', '+00:00').replace('+0000', '+00:00')).astimezone(PKT)
            byday[t.weekday()].append(p['views']); byhr[t.hour].append(p['views'])
        bd = max(byday, key=lambda k: stt.mean(byday[k]))
        bh = max(byhr, key=lambda k: stt.mean(byhr[k]))
        out.append(('idea', f'Your posts did best on {DAYS[bd]} and around {bh % 12 or 12} {"AM" if bh < 12 else "PM"} (Pakistan time).'))
    pct = [p for p in recent if p.get('avg_pct')]
    if len(pct) >= 2:
        avg = stt.mean(p['avg_pct'] for p in pct); best = max(pct, key=lambda p: p['avg_pct'])
        out.append(('good' if avg >= 70 else 'warn' if avg < 45 else 'info', f"People watch {avg:.0f}% of your videos on average. "
                    + ('Great retention.' if avg >= 70 else 'Cut slow parts and show the most surprising thing in the first 2 seconds.')))
        out.append(('idea', f"Best kept-watching video: \"{(best.get('title') or '')[:50]}\" ({best['avg_pct']:.0f}% watched). Copy its opening style."))
    sk = [p for p in recent if p.get('skip_rate') is not None]
    if sk:
        avs = stt.mean(p['skip_rate'] for p in sk)
        out.append(('good' if avs < 30 else 'warn', f"{avs:.0f}% of viewers swipe away in the first 3 seconds (skip rate). "
                    + ('Strong hooks.' if avs < 30 else 'Make the first frame and first sentence more surprising.')))
    if acc['platform'] == 'instagram':
        sv = [p for p in recent if p.get('shares') is not None and p['views']]
        if len(sv) >= 3:
            sh = sum(p['shares'] for p in sv) / max(sum(p['views'] for p in sv), 1)
            out.append(('info', f'Shares per 1,000 views: {sh * 1000:.1f}. Shares push Reels to new people: end with "send this to a friend who...".'))
        wt = [p['avg_watch_s'] for p in recent if p.get('avg_watch_s')]
        if wt: out.append(('info', f'Average watch time on recent Reels: {stt.mean(wt):.1f} s. Longer watch time = more reach.'))
    else:
        sh = [p for p in posts if p.get('is_short') == 1]; lg = [p for p in posts if p.get('is_short') == 0]
        if sh and lg:
            out.append(('info', f'Shorts average {stt.mean(p["views"] for p in sh):,.0f} views; long videos average {stt.mean(p["views"] for p in lg):,.0f}.'))
    return [{'level': l, 'text': t} for l, t in out]


def main():
    accounts = []
    for folder in sorted(glob.glob(os.path.join(DATA, 'youtube', '*'))):
        meta = json.load(open(os.path.join(folder, 'meta.json')))
        ch = sorted(rows(os.path.join(folder, 'channel.csv')), key=lambda r: r['date'])
        dates = [r['date'] for r in ch]; subs = [num(r['subscribers']) for r in ch]; tv = [num(r['total_views']) for r in ch]
        posts = build_posts(rows(os.path.join(folder, 'videos.csv')), 'video_id', 'views',
                            {'title': 'title', 'is_short': 'is_short', 'duration_s': 'duration_s'})
        for p in posts: p['url'] = f"https://www.youtube.com/{'shorts/' if p.get('is_short') == 1 else 'watch?v='}{p['id']}"
        an = {}; extra = {}
        if os.path.exists(os.path.join(folder, 'analytics.json')):
            an = json.load(open(os.path.join(folder, 'analytics.json')))
            byv = {r.get('video'): r for r in an.get('videos', [])}
            for p in posts:
                r = byv.get(p['id'])
                if r:
                    p['avg_pct'] = round(r.get('averageViewPercentage') or 0, 1); p['avg_dur'] = round(r.get('averageViewDuration') or 0, 1)
                    p['engaged'] = r.get('engagedViews'); p['subs_gained'] = r.get('subscribersGained'); p['watch_min'] = r.get('estimatedMinutesWatched')
                if p['id'] in an.get('retention', {}): p['retention'] = an['retention'][p['id']]
                if p['id'] in an.get('per_video', {}): p['an'] = an['per_video'][p['id']]
                if r and r.get('views'): p['stay_pct'] = round(min(100, (r.get('engagedViews') or 0) / r['views'] * 100), 1)
            an = {k: v for k, v in an.items() if k not in ('videos', 'retention', 'per_video')}
            done = [r['day'] for r in (an.get('daily') or []) if r.get('views') is not None]
            an['data_until'] = max(done) if done else None   # YouTube's detailed numbers are ready up to this day (US time)
            dates, subs, tv, extra = fill_from_analytics(dates, subs, tv, an.get('daily') or [], an.get('before'))
        acc = {**meta, 'analytics': an, 'key': 'yt:' + os.path.basename(folder), 'series': {'dates': dates, 'followers': subs, 'views': tv, **extra},
               'latest': {'followers': subs[-1] if subs else None, 'views': tv[-1] if tv else None, 'posts': len(posts)},
               'deltas': deltas(dates, subs), 'view_deltas': deltas(dates, tv), 'posts': posts}
        acc['tips'] = tips(acc); accounts.append(acc)
    for folder in sorted(glob.glob(os.path.join(DATA, 'instagram', '*'))):
        meta = json.load(open(os.path.join(folder, 'meta.json')))
        ac = sorted(rows(os.path.join(folder, 'account.csv')), key=lambda r: r['date'])
        dates = [r['date'] for r in ac]; fol = [num(r['followers']) for r in ac]
        posts = build_posts(rows(os.path.join(folder, 'media.csv')), 'media_id', 'views',
                            {'title': 'caption', 'url': 'permalink', 'type': 'type', 'thumb': 'thumbnail', 'reach': 'reach',
                             'saves': 'saves', 'shares': 'shares', 'avg_watch_ms': 'avg_watch_ms', 'skip_rate': 'skip_rate',
                             'reposts': 'reposts', 'follows': 'follows', 'profile_visits': 'profile_visits'})
        for p in posts:
            if p.get('avg_watch_ms'): p['avg_watch_s'] = round(p['avg_watch_ms'] / 1000, 1)
            if p.get('skip_rate') is not None: p['skip_rate'] = round(p['skip_rate'], 1)
        aud = json.load(open(os.path.join(folder, 'audience.json'))) if os.path.exists(os.path.join(folder, 'audience.json')) else {}
        tot = [sum(num(x) or 0 for x in []) for _ in dates]
        # total views over time = sum of all posts' views on each date
        vd = defaultdict(float)
        for r in rows(os.path.join(folder, 'media.csv')): vd[r['date']] += num(r.get('views')) or 0
        tot = [vd.get(d) for d in dates]
        acc = {**meta, 'audience': aud, 'key': 'ig:' + os.path.basename(folder), 'series': {'dates': dates, 'followers': fol, 'views': tot,
               'reach_day': [num(r.get('reach_day')) for r in ac], 'views_day': [num(r.get('views_day')) for r in ac]},
               'latest': {'followers': fol[-1] if fol else None, 'views': tot[-1] if tot else None, 'posts': len(posts)},
               'deltas': deltas(dates, fol), 'view_deltas': deltas(dates, tot), 'posts': posts}
        acc['tips'] = tips(acc); accounts.append(acc)
    last_run = json.load(open(os.path.join(DATA, 'last_run.json'))) if os.path.exists(os.path.join(DATA, 'last_run.json')) else {}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes'), 'last_run': last_run,
               'accounts': accounts}, open(OUT, 'w'), separators=(',', ':'))
    print('dashboard.json:', len(accounts), 'accounts')


if __name__ == '__main__':
    main()
