import requests,json,csv,os
from datetime import datetime,timezone
from supabase import create_client
BASE='https://gamma-api.polymarket.com/markets'
def get(params):
    r=requests.get(BASE,params=params,timeout=30); r.raise_for_status(); return r.json()
def prices(m):
    o=json.loads(m['outcomes']) if isinstance(m['outcomes'],str) else m['outcomes']; p=json.loads(m['outcomePrices']) if isinstance(m['outcomePrices'],str) else m['outcomePrices']; return float(p[o.index('Yes')])
def discover():
    with open('candidates.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f); w.writerow(['id','question','deadline','volume','rules','slug'])
        for offset in range(0,2000,100):
            rows=get({'active':'true','closed':'false','limit':100,'offset':offset,'order':'volume','ascending':'false'})
            if not rows: break
            for m in rows:
                try: prices(m); w.writerow([m['id'],m['question'],m.get('endDate'),m.get('volume'),m.get('description'),m.get('slug')])
                except (ValueError,KeyError,TypeError): continue
def sync():
    s=create_client(os.environ['SUPABASE_URL'],os.environ['SUPABASE_SERVICE_KEY']); day=datetime.now(timezone.utc).date().isoformat()
    for t in s.table('topics').select('*').eq('published',True).execute().data:
        if t['result']: continue
        r=requests.get(BASE+'/'+t['id'],timeout=30); r.raise_for_status(); m=r.json()
        if m.get('closed'):
            print('Manual resolution required:',t['id']); continue
        s.table('snapshots').upsert({'topic_id':t['id'],'day':day,'probability':prices(m)}).execute()
if __name__=='__main__':
    import sys
    sync() if '--sync' in sys.argv else discover()
