import re,json,requests,concurrent.futures
from datetime import datetime,timezone
from xml.etree import ElementTree as ET
from difflib import SequenceMatcher
BASE='https://gamma-api.polymarket.com'
# Chinese labels are entity mappings, not machine translations.
KEYS=[('人工智能','AI',['人工智能','大模型','AI泡沫']),('阿里巴巴','Alibaba',['阿里','通义','千问','Qwen']),('英伟达','Nvidia',['英伟达','NVIDIA']),('特斯拉','Tesla',['特斯拉','马斯克']),('苹果','Apple',['苹果','iPhone']),('美联储','Fed',['美联储','降息','加息']),('黄金','Gold',['黄金','金价']),('比特币','Bitcoin',['比特币','BTC']),('中国','China',['中国经济','中国科技']),('DeepSeek','DeepSeek',['DeepSeek','深度求索']),('OpenAI','OpenAI',['OpenAI','ChatGPT']),('谷歌','Google',['谷歌','Gemini']),('SpaceX','SpaceX',['SpaceX','星舰']),('游戏','GTA',['GTA','侠盗猎车']),('电影','Avengers',['复仇者联盟']),('欧冠','Champions League',['欧冠']),('世界杯','World Cup',['世界杯']),('原油','Oil',['原油','油价']),('人民币','Yuan',['人民币','汇率']),('小米','Xiaomi',['小米']),('华为','Huawei',['华为']),('比亚迪','BYD',['比亚迪'])]
SOURCES={'百度热搜':'https://top.baidu.com/api/board?platform=wise&tab=realtime','36氪':'https://36kr.com/feed','IT之家':'https://www.ithome.com/rss/'}
def news(name,url):
    r=requests.get(url,timeout=12,headers={'User-Agent':'Mozilla/5.0'}); r.raise_for_status()
    if name=='百度热搜':
        data=r.json(); return list(dict.fromkeys(str(x.get('word') or x.get('query') or x.get('title')).strip() for c in data['data']['cards'] for x in c.get('content',[]) if isinstance(x,dict) and (x.get('word') or x.get('query') or x.get('title'))))
    root=ET.fromstring(r.content); return [x.text for x in root.findall('.//item/title') if x.text][:60]
def arr(x): return json.loads(x) if isinstance(x,str) else x or []
def norm(x): return re.sub(r'[^a-z0-9\u4e00-\u9fff]','',str(x).lower())
def eventkey(m):
    e=m.get('events') or []; return str(e[0].get('id') or '') if e else ''
def market(mid):
    r=requests.get(BASE+'/markets/'+str(mid),timeout=8); r.raise_for_status(); return r.json()
def search(q):
    r=requests.get(BASE+'/public-search',params={'q':q,'limit_per_type':20,'events_status':'active'},timeout=15); r.raise_for_status(); out=[]
    for e in r.json().get('events') or []:
        for m in e.get('markets') or []: out.append(dict(m,events=[{'id':e.get('id')}]))
    return out

def pick(topics):
    warnings=[]; headlines={}; existing={str(t['id']) for t in topics}; old=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        fs={ex.submit(news,k,v):k for k,v in SOURCES.items()}; ms={ex.submit(market,i):i for i in existing}
        for f,k in fs.items():
            try:
                h=f.result(); headlines[k]=h
                if not h: warnings.append(k+'：无标题')
            except Exception: warnings.append(k+'：获取失败')
        for f,i in ms.items():
            try: old.append(f.result())
            except Exception: warnings.append('已有市场 '+i+' 原文核对失败，仍执行ID去重')
    events={eventkey(m) for m in old}-{''}; questions=[norm(m.get('question','')) for m in old]; seen=set(); rows=[]
    hits=[]
    for label,q,aliases in KEYS:
        matches=[(src,h) for src,hs in headlines.items() for h in hs if any(a.lower() in h.lower() for a in aliases)]
        if matches: hits.append((label,q,matches))
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        fs=[(label,q,match,ex.submit(search,q)) for label,q,match in hits]
        for label,q,match,f in fs:
            try: markets=f.result()
            except Exception: warnings.append(q+'：市场搜索失败'); continue
            for m in markets:
                try:
                    mid=str(m['id']); question=m['question']; n=norm(question); ek=eventkey(m)
                    if mid in existing or mid in seen or (ek and ek in events) or any(SequenceMatcher(None,n,x).ratio()>=.83 for x in questions if x): continue
                    if m.get('closed') or not m.get('active') or set(arr(m.get('outcomes')))!={'Yes','No'} or not m.get('description'): continue
                    if not re.search(r'\b'+re.escape(q)+r'\b',question,re.I): continue
                    if re.search(r'war|invasion|genocide|election|assassinat|military|exact score|spread|over/under',question,re.I): continue
                    days=(datetime.fromisoformat(m['endDate'].replace('Z','+00:00'))-datetime.now(timezone.utc)).total_seconds()/86400
                    if not 2<=days<=180: continue
                    p=float(arr(m['outcomePrices'])[arr(m['outcomes']).index('Yes')]); vol=float(m.get('volume') or 0)
                    if not .2<=p<=.8: continue
                    if re.search(r'\band\b.*(?:market cap|stock price)|gross margin.*(?:under|between)|millennium|riemann',question,re.I): continue
                    score=min(40,10+3*len(set(h for s,h in match))+8*(len(set(s for s,h in match))-1))+25+(15 if .2<=p<=.8 else 7)+(10 if vol>=100000 else 5 if vol>=10000 else 0)+(5 if 7<=days<=90 else 2)
                    if score<60: continue
                    seen.add(mid); rows.append(dict(m,score=score,label=label,matches=match[:5],p=p,days=days))
                except (ValueError,KeyError,TypeError,IndexError): continue
    out=[]; used=set(); names=[]; companies=set(); groups={}
    for m in sorted(rows,key=lambda m:m['score'],reverse=True):
        ek=eventkey(m); n=norm(m['question'])
        if (ek and ek in used) or any(SequenceMatcher(None,n,x).ratio()>=.83 for x in names): continue
        q=m['question']; company=next((label for label,term,_ in KEYS if label in {'阿里巴巴','英伟达','特斯拉','苹果','DeepSeek','OpenAI','谷歌','SpaceX','小米','华为','比亚迪'} and re.search(r'\b'+re.escape(term)+r'\b',q,re.I)),None)
        group='科技' if company or m['label']=='人工智能' else m['label']
        if company in companies or groups.get(group,0)>=2: continue
        if company: companies.add(company)
        groups[group]=groups.get(group,0)+1
        used.add(ek); names.append(n); out.append(m)
    return out[:10],warnings
