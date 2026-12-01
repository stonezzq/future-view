import streamlit as st
import requests, json, io, uuid
from datetime import datetime, timezone, timedelta
from PIL import Image
TZ=timezone(timedelta(hours=8))
BASE='https://gamma-api.polymarket.com/markets'
def panel(s):
    st.header('运营后台')
    try:
        topics=s.table('topics').select('*').order('deadline').execute().data
        counts={}
        # Exact counts, without fetching voter identities.
        for t in topics:
            counts[t['id']]=s.table('votes').select('topic_id',count='exact',head=True).eq('topic_id',t['id']).execute().count or 0
    except Exception:
        st.error('后台读取失败，请检查升级SQL及权限。'); return
    st.caption(f'话题 {len(topics)} 个 · 投票记录 {sum(counts.values())} 条（不是独立访客数）')
    if st.session_state.pop('switch_to_new',False):
        st.session_state.admin_mode='新增话题'
        st.session_state.new_market_id=st.session_state.get('selected_market_id','')
    mode=st.radio('操作',['候选话题','新增话题','管理与结算'],horizontal=True,key='admin_mode')
    if mode=='候选话题':
        from topic_picker import pick
        st.caption('候选依据国内媒体关键词匹配，不代表事件本身已上热搜；评分为规则估算。')
        if st.button('获取国内热点候选'):
            with st.spinner('获取国内热点、核对已有话题并搜索海外市场…'):
                rows,warnings=pick(topics)
                st.session_state.smart_candidates=rows
                st.session_state.smart_warnings=warnings
        for w in st.session_state.get('smart_warnings',[]): st.warning(w)
        rows=[m for m in st.session_state.get('smart_candidates',[]) if str(m['id']) not in counts]
        st.caption(f'符合条件的新话题：{len(rows)} 个')
        for m in rows:
            with st.expander(f"{m['score']}分 · {m['label']} · {m['question']}"):
                st.write('海外概率：'+f"{m['p']:.1%}")
                st.write('国内媒体关键词匹配（请人工核实事件相关性）：')
                for src,h in m['matches']: st.write(src+'：'+h)
                st.write('ID: '+str(m['id'])); st.write(m.get('endDate')); st.write(m.get('description',''))
                if st.button('选用此话题',key='pick_'+str(m['id'])):
                    st.session_state.selected_market_id=str(m['id']); st.session_state.market=m
                    st.session_state.switch_to_new=True; st.rerun()
        return
    if mode=='新增话题':
        mid=st.text_input('海外市场 ID',value=st.session_state.pop('selected_market_id',''),key='new_market_id').strip()
        if st.button('核实市场并读取原始规则'):
            try:
                if not mid.isdigit(): raise ValueError()
                r=requests.get(BASE+'/'+mid,timeout=30); r.raise_for_status(); m=r.json()
                o=m['outcomes']; o=json.loads(o) if isinstance(o,str) else o
                if set(o)!={'Yes','No'} or m.get('closed') or str(m['id'])!=mid: raise ValueError()
                st.session_state.market=m
            except Exception: st.error('无法核实有效二元市场。'); st.session_state.pop('market',None)
        m=st.session_state.get('market',{})
        if str(m.get('id'))!=mid: return
        st.write(m.get('question')); st.write(m.get('description')); st.write(m.get('endDate'))
        try: deadline=datetime.fromisoformat(m['endDate'].replace('Z','+00:00')).astimezone(TZ)
        except Exception: st.error('原始截止时间缺失'); return
        with st.form('new_topic'):
            title=st.text_input('中文标题'); category=st.text_input('分类'); theme=st.text_input('唯一主题'); rules=st.text_area('中文判定规则'); day=st.date_input('截止日期（北京）',deadline.date()); clock=st.time_input('截止时间（北京）',deadline.time()); ok=st.form_submit_button('保存为未发布草稿')
        if ok:
            if mid in counts: st.error('该话题已存在。'); return
            if not all(x.strip() for x in (title,category,theme,rules)) or datetime.combine(day,clock,TZ)<=datetime.now(TZ): st.error('请完整填写且截止时间必须在未来。'); return
            try: s.table('topics').insert(dict(id=mid,title=title,category=category,theme=theme,rules=rules,deadline=datetime.combine(day,clock,TZ).isoformat(),published=False)).execute(); st.session_state.pop('market',None); st.rerun()
            except Exception: st.error('保存失败，检查ID或主题是否重复。')
        return
    if not topics: return
    t=st.selectbox('选择话题',topics,format_func=lambda t: t['title']); mid=t['id']; n=counts[mid]
    st.write(f'投票 {n} 条 · '+('已发布' if t['published'] else '未发布')+' · '+str(t.get('result') or '未结算'))
    locked=n>0 or bool(t.get('result'))
    with st.form('edit_'+mid):
        title=st.text_input('标题',t['title'],disabled=locked); category=st.text_input('分类',t['category']); rules=st.text_area('规则',t['rules'],disabled=locked); published=st.checkbox('发布',bool(t['published'])); save=st.form_submit_button('保存修改')
    if save:
        try: s.table('topics').update(dict(title=title,category=category,rules=rules,published=published)).eq('id',mid).execute(); st.rerun()
        except Exception: st.error('保存失败。')
    f=st.file_uploader('更换配图',type=['png','jpg','jpeg','webp'],key='cover_'+mid)
    if f and st.button('保存配图'):
        try:
            if f.size>10*1024*1024: raise ValueError()
            im=Image.open(f); im.thumbnail((1200,800)); buf=io.BytesIO(); im.convert('RGB').save(buf,format='WEBP',quality=82)
            path=mid+'/'+uuid.uuid4().hex+'.webp'; bucket=s.storage.from_('topic-covers'); bucket.upload(path,buf.getvalue(),{'content-type':'image/webp'}); url=bucket.get_public_url(path); s.table('topics').update({'cover_url':url}).eq('id',mid).execute(); st.rerun()
        except Exception: st.error('图片保存失败，请检查格式及Storage权限。')
    if t.get('result'): st.info('已结算：'+str(t['result'])+' · '+str(t.get('resolution_note') or '')); return
    if datetime.fromisoformat(t['deadline'].replace('Z','+00:00'))>datetime.now(timezone.utc): st.info('截止后才可结算。'); return
    with st.form('resolve_'+mid):
        result=st.radio('最终结果',['yes','no','void'],format_func=lambda x:{'yes':'发生','no':'未发生','void':'取消'}[x]); note=st.text_area('结果依据及来源链接'); confirm=st.checkbox('已核对原始判定规则，确认结算'); st.caption('结算时将自动为符合条件的注册用户发放10积分；结算结果不可直接修改。'); go=st.form_submit_button('确认结算')
    if go:
        if not confirm or not note.strip(): st.error('请填写依据并确认。'); return
        try: s.table('topics').update({'result':result,'resolution_note':note,'resolved_at':datetime.now(timezone.utc).isoformat()}).eq('id',mid).is_('result','null').execute(); st.rerun()
        except Exception: st.error('结算失败。')
