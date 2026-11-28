import streamlit as st
from supabase import create_client
from datetime import datetime, timezone
st.set_page_config(page_title='世界怎么看',page_icon='🌏')
st.title('世界怎么看')
st.caption('先留下自己的判断，再看市场怎么想。无资金交易。')
@st.cache_resource
def config():
    return dict(st.secrets['supabase'])
if 'client' not in st.session_state:
    c=config(); st.session_state.client=create_client(c['url'],c['anon_key'])
s=st.session_state.client
if 'uid' not in st.session_state:
    st.session_state.uid=None
    try:
        r=s.auth.sign_in_anonymously(); st.session_state.uid=r.user.id
    except Exception:
        st.warning('游客登录不可用，请管理员开启匿名登录，或使用邮箱登录。')
with st.sidebar:
    st.header('我的账号')
    email=st.text_input('邮箱'); pw=st.text_input('密码',type='password')
    if st.button('登录已有账号'):
        try:
            r=s.auth.sign_in_with_password({'email':email,'password':pw}); st.session_state.uid=r.user.id; st.rerun()
        except Exception: st.error('登录失败，请检查邮箱、密码及验证状态。')
    if st.button('注册 / 绑定游客记录'):
        try:
            if st.session_state.uid:
                s.auth.update_user({'email':email,'password':pw})
            else: s.auth.sign_up({'email':email,'password':pw})
            st.success('请按邮箱验证邮件完成注册。游客绑定是否成功请验证后重新登录检查。')
        except Exception: st.error('注册失败，请检查邮箱及密码，或联系管理员。')
    if st.button('退出'):
        s.auth.sign_out(); st.session_state.clear(); st.rerun()
uid=st.session_state.uid
try:
    topics=s.table('topics').select('*').eq('published',True).order('deadline').order('id').execute().data
    votes=s.table('votes').select('*').eq('user_id',uid).execute().data if uid else []
except Exception:
    st.error('数据库连接失败，请检查配置及SQL。'); st.stop()
vm={v['topic_id']:v for v in votes}; now=datetime.now(timezone.utc)
active=[t for t in topics if not t['result'] and datetime.fromisoformat(t['deadline'].replace('Z','+00:00'))>now]
a,b,c=st.tabs(['今日预测','结果揭晓','我的成绩'])
with a:
    st.caption(f'当前 {len(active)} 个有效话题')
    if not active: st.info('等待管理员审核并发布真实市场。')
    for t in active[:10]:
        with st.container(border=True):
            st.caption(t['category']); st.subheader(t['title']); st.caption('截止：'+t['deadline']); 
            with st.expander('结果判定规则'): st.write(t['rules'])
            if t['id'] not in vm:
                cols=st.columns(3)
                for col,(label,val) in zip(cols,[('会','yes'),('不会','no'),('暂不判断','unsure')]):
                    if col.button(label,key=t['id']+val,disabled=not uid):
                        try: s.table('votes').insert({'topic_id':t['id'],'user_id':uid,'choice':val}).execute(); st.rerun()
                        except Exception: st.error('投票未保存，请刷新重试。')
                st.caption('投票后揭晓')
            else:
                try:
                    r=s.rpc('reveal',{'p_id':t['id']}).execute().data
                except Exception:
                    st.warning('结果暂时无法读取，请稍后重试。'); continue
                st.caption('你的判断：'+{'yes':'会','no':'不会','unsure':'暂不判断'}[vm[t['id']]['choice']])
                h=r['history']; n=r['yes']+r['no']; x,y=st.columns(2)
                x.metric('海外市场概率',f"{h[-1]['probability']:.0%}" if h and h[-1]['probability'] is not None else '暂无')
                y.metric('本站看好比例',f"{r['yes']/n:.0%}" if n else '暂无'); st.caption(f'有效判断 {n} 人；暂不判断 {r["unsure"]} 人')
                if h:
                    import pandas as pd
                    st.caption('数据日期：'+h[-1]['day']); st.line_chart(pd.DataFrame(h).set_index('day')['probability'])
with b:
    for t in topics:
        if t['result']: st.write(t['title'],{'yes':'会','no':'不会','void':'取消'}[t['result']])
with c:
    scored=[(t,vm[t['id']]) for t in topics if t['id'] in vm and t['result'] in ('yes','no') and vm[t['id']]['choice']!='unsure']; correct=sum(t['result']==v['choice'] for t,v in scored)
    st.metric('正确率',f'{correct/len(scored):.0%}' if scored else '暂无'); st.write(f'已参与 {len(votes)} 题，已计分 {len(scored)} 题')
    for t in topics:
        if t['id'] in vm: st.write(t['title'], '待揭晓' if not t['result'] else '不计分' if t['result']=='void' or vm[t['id']]['choice']=='unsure' else '正确' if t['result']==vm[t['id']]['choice'] else '错误')
