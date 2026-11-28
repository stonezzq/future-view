import argparse
import csv
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = 'https://gamma-api.polymarket.com/markets'
SESSION = requests.Session()
SESSION.mount('https://', HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1, status_forcelist=[429,500,502,503,504], allowed_methods=['GET'])))

def get(params=None, market_id=None):
    r = SESSION.get(BASE + ('/' + str(market_id) if market_id else ''), params=params, timeout=30)
    r.raise_for_status()
    return r.json()

def prices(m):
    o = m['outcomes']; p = m['outcomePrices']
    o = json.loads(o) if isinstance(o,str) else o
    p = json.loads(p) if isinstance(p,str) else p
    v = float(p[[str(x).lower() for x in o].index('yes')])
    if not math.isfinite(v) or not 0 <= v <= 1: raise ValueError('invalid probability')
    return v

# Conservative screening hints, not a substitute for human review.
SENSITIVE = re.compile(r'\b(election|president|prime minister|senate|congress|invasion|military|ceasefire|war|missile|sanctions|assassination|referendum|tariff|government shutdown|political party|nuclear weapon)\b', re.I)
SPORT_DETAIL = re.compile(r'\b(spread|moneyline|over/under|first half|player props|total points|both teams to score)\b', re.I)

def row(m):
    p = prices(m)
    events = m.get('events') or []
    e = events[0] if events and isinstance(events[0],dict) else {}
    slug = m.get('slug') or ''
    es = e.get('slug') or slug
    q = m['question']; rules = m.get('description') or ''
    deadline = m.get('endDate') or ''
    flags = []
    if SENSITIVE.search(q+' '+str(e.get('title',''))): flags.append('sensitive_review')
    if SPORT_DETAIL.search(q): flags.append('sports_detail')
    if m.get('acceptingOrders') is not True: flags.append('not_accepting_or_unknown')
    try:
        dt = datetime.fromisoformat(deadline.replace('Z','+00:00'))
        if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
        if dt <= datetime.now(timezone.utc): flags.append('deadline_passed')
    except (ValueError,TypeError): flags.append('deadline_unknown')
    return dict(id=m['id'],question=q,deadline=deadline,volume=m.get('volumeNum',m.get('volume')),rules=rules,slug=slug,probability=p,probability_pct=round(p*100,2),volume_24h=m.get('volume24hr'),liquidity=m.get('liquidityNum',m.get('liquidity')),event_id=e.get('id'),event_title=e.get('title'),event_slug=es,category=m.get('category') or e.get('category') or '',url='https://polymarket.com/event/'+es if es else '',active=m.get('active'),closed=m.get('closed'),accepting_orders=m.get('acceptingOrders'),updated_at=datetime.now(timezone.utc).isoformat(),review_flags=';'.join(flags))

FIELDS='id question deadline volume rules slug probability probability_pct volume_24h liquidity event_id event_title event_slug category url active closed accepting_orders updated_at review_flags'.split()

def write_csv(path, rows):
    path=Path(path); tmp=path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    tmp.replace(path)

def discover(pages=30):
    found={}; failures=[]
    for order in ('volume24hr','volume','startDate'):
        for page in range(pages):
            try:
                rows=get({'active':'true','closed':'false','limit':100,'offset':page*100,'order':order,'ascending':'false'})
                if not isinstance(rows,list): raise ValueError('Unexpected API response')
            except (requests.RequestException,ValueError) as exc:
                failures.append(f'{order} page {page+1}: {exc}'); break
            if not rows: break
            new=0
            for m in rows:
                try:
                    if m.get('closed') is True or m.get('active') is False: continue
                    r=row(m); key=str(r['id']); new+=key not in found; found[key]=r
                except (ValueError,KeyError,TypeError,IndexError,AttributeError): continue
            print(f'{order} page {page+1}: {len(rows)} received, {new} new, {len(found)} total')
            if len(rows)<100: break
    if not found: raise RuntimeError('No valid markets fetched; existing CSV preserved. '+str(failures))
    all_rows=list(found.values())
    shortlist=[r for r in all_rows if not r['review_flags']]
    write_csv('candidates.csv',all_rows)
    write_csv('candidates_review.csv',shortlist)
    print(f'Exported {len(all_rows)} markets; {len(shortlist)} unflagged for manual review.')
    if failures: print('Partial coverage warnings:',*failures,sep='\n')

def sync():
    from supabase import create_client
    s=create_client(os.environ['SUPABASE_URL'],os.environ['SUPABASE_SERVICE_KEY']); day=datetime.now(timezone.utc).date().isoformat()
    for t in s.table('topics').select('*').eq('published',True).execute().data:
        if t['result']: continue
        m=get(market_id=t['id'])
        if m.get('closed'):
            print('Manual resolution required:',t['id']); continue
        s.table('snapshots').upsert({'topic_id':t['id'],'day':day,'probability':prices(m)}).execute()

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--sync',action='store_true'); parser.add_argument('--pages',type=int,default=30)
    args=parser.parse_args()
    if args.pages<1: parser.error('--pages must be positive')
    sync() if args.sync else discover(args.pages)
